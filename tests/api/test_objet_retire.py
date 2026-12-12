"""Aucun travail ne part pour un objet retiré du projet : décoché à l'étape Objets après le lancement, ses travaux de
fabrication en attente sont annulés, celui qui tourne est arrêté, et le travail de fond ne commence jamais la
fabrication d'un objet retiré. Rien n'est commandé pour lui, et la dépense ne dépasse jamais la prévision.
"""

import json

import pytest

from api import db
from api.adapters import get_meshy
from api.services import echecs, fabrication_ia, taches
from tests.api.test_echecs import (
    AUTRE_IMAGE,
    REFAIRE_30,
    REFAIRE_GRATUIT,
    REMETTRE,
    RETIRER,
    _boutons,
    _carte,
    _commandes_meshy,
    _credits_comptes,
    _essai,
)
from tests.api.test_fabrication_ia import (
    BESOIN,
    _objet_ia_choisi,
    _prendre,
    _worker_tourne,
)
from tests.api.test_prevision_credits import _tuile

ARRETEE = "Tu as arrêté cette fabrication · Refaire"


def _deux_objets_lances(client, conn, cfg) -> tuple[int, list[int], list[int]]:
    """Un projet de 2 objets faits par IA, leurs looks choisis, lancés : leurs 2 commandes à Meshy attendent dans la
    file. Renvoie le projet, ses objets et leurs tâches, dans le même ordre."""
    lid = client.post("/api/lots", json={"theme": "Thème", "besoin": BESOIN}).json()[
        "id"
    ]
    client.post(f"/api/lots/{lid}/proposition")
    _worker_tourne(cfg)
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    gardes = [o for o in objets if not o["retire"] and o["voie"] in ("ia", "a_creer")][
        :2
    ]
    for o in objets:
        if o not in gardes and not o["retire"]:
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"retenu": False})
    for o in gardes:
        if o["voie"] == "a_creer":
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"voie": "ia"})
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    _worker_tourne(cfg)
    for o in client.get(f"/api/lots/{lid}/references").json()["objets"]:
        client.put(
            f"/api/lots/{lid}/objets/{o['id']}/reference",
            json={"proposition_id": o["propositions"][0]["id"]},
        )
    ids = client.post(f"/api/lots/{lid}/lancer").json()["taches"]
    par_objet = {taches.lire_tache(conn, t)["objet_id"]: t for t in ids}
    oids = [o["id"] for o in gardes]
    return lid, oids, [par_objet[o] for o in oids]


def _travaux(conn) -> int:
    return db.une(conn, "SELECT COUNT(*) AS n FROM taches")["n"]


def _decocher(client, lid, oid, retenu: bool = False) -> None:
    r = client.patch(f"/api/lots/{lid}/objets/{oid}", json={"retenu": retenu})
    assert r.status_code == 200, r.text


def test_un_objet_decoche_apres_le_lancement_n_est_jamais_commande(client, conn, cfg):
    lid, (garde, decoche), (_, tache) = _deux_objets_lances(client, conn, cfg)
    # 2 séries d'images payées, 2 objets 3D commandés à venir.
    assert _tuile(client, lid) == (24, 84)

    _decocher(client, lid, decoche)
    # Sa commande, qui attendait dans la file, est annulée : la prévision ne la compte plus.
    assert taches.lire_tache(conn, tache)["etat"] == "annulee"
    assert _tuile(client, lid) == (24, 54)

    _worker_tourne(cfg)
    # Meshy n'a reçu que la demande de l'autre objet, et la dépense ne dépasse pas la prévision.
    assert _commandes_meshy(cfg) == 1
    assert _tuile(client, lid) == (54, 54)
    assert not db.une(
        conn,
        "SELECT 1 FROM taches WHERE objet_id = ? AND etat IN ('en_attente', 'en_cours')",
        (decoche,),
    )
    # Il reste visible « Retiré », avec de quoi le remettre.
    carte = _carte(client, lid, decoche)
    assert carte["statut"] == "Retiré" and _boutons(carte) == [REMETTRE]

    # « Remettre dans le projet » ne lance rien : il attend un geste, au prix d'un nouvel objet.
    avant = _travaux(conn)
    r = client.post(f"/api/lots/{lid}/objets/{decoche}/remettre")
    assert r.status_code == 200
    _worker_tourne(cfg)
    assert _travaux(conn) == avant and _commandes_meshy(cfg) == 1
    carte = _carte(client, lid, decoche)
    assert (carte["statut"], carte["detail"]) == ("En échec", ARRETEE)
    assert _boutons(carte) == [REFAIRE_30, AUTRE_IMAGE, RETIRER]
    assert _tuile(client, lid) == (54, 54)

    # Décoché puis recoché à l'étape Objets : rien ne part non plus.
    _decocher(client, lid, decoche)
    _decocher(client, lid, decoche, retenu=True)
    _worker_tourne(cfg)
    assert _travaux(conn) == avant and _commandes_meshy(cfg) == 1
    assert _tuile(client, lid) == (54, 54)
    assert garde != decoche


def test_decocher_un_objet_arrete_son_travail_en_cours_et_garde_la_commande_passee(
    client, conn, cfg
):
    lid, oid = _objet_ia_choisi(client, cfg)
    tache = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    _prendre(conn, tache)
    lectures = {"n": 0}

    def arret() -> bool:
        # Le travail de fond ne s'arrête pas : seul le retrait de l'objet arrête sa fabrication.
        lectures["n"] += 1
        if lectures["n"] == 2:
            _decocher(client, lid, oid)
        return False

    # La commande est passée, Meshy fabrique : l'objet est décoché pendant l'attente.
    with pytest.raises(InterruptedError):
        fabrication_ia.executer_generation(
            conn,
            get_meshy(cfg),
            cfg,
            {"essai_id": _essai(conn, oid)["id"]},
            tache_id=tache,
            arret=arret,
            attente_s=0,
        )
    assert taches.lire_tache(conn, tache)["etat"] == "annulee"
    essai = _essai(conn, oid)
    assert essai["etat"] == "echec"
    assert echecs.cause(essai) == echecs.ARRETEE
    # Rien n'a suivi : pas de finition en file. La commande déjà passée reste gardée et comptée.
    assert not db.une(conn, "SELECT 1 FROM taches WHERE type = 'finir_ia'")
    assert _commandes_meshy(cfg) == 1 and _credits_comptes(conn, lid) == 30
    assert json.loads(essai["source_json"])["meshy_id"]
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "Retiré" and _boutons(carte) == [REMETTRE]

    # Remis, l'objet reprend cette commande : « Refaire · gratuit ».
    assert client.post(f"/api/lots/{lid}/objets/{oid}/remettre").status_code == 200
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", ARRETEE)
    assert _boutons(carte) == [REFAIRE_GRATUIT, AUTRE_IMAGE, RETIRER]
    assert _commandes_meshy(cfg) == 1


def test_le_travail_de_fond_ne_commence_pas_la_fabrication_d_un_objet_retire(
    client, conn, cfg
):
    lid, oid = _objet_ia_choisi(client, cfg)
    tache = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    # L'objet est retiré sans que sa commande en file soit annulée (ce que rien ne doit plus laisser arriver).
    conn.execute("UPDATE objets SET retire = 1 WHERE id = ?", (oid,))
    conn.commit()

    _worker_tourne(cfg)
    # Pris par le travail de fond, le travail est arrêté avant de commencer : rien n'est commandé.
    assert _commandes_meshy(cfg) == 0 and _credits_comptes(conn, lid) == 0
    assert taches.lire_tache(conn, tache)["etat"] == "annulee"
    essai = _essai(conn, oid)
    assert (essai["etat"], echecs.cause(essai)) == ("echec", echecs.ARRETEE)
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "Retiré" and _boutons(carte) == [REMETTRE]
