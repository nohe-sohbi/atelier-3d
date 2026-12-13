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


# --- remettre un objet dans un projet dont l'essai est accepté ----------------------------------------------

REMISE = "L'essai accepté sera à refaire."


def _retire_d_un_projet_a_l_essai_accepte(client, conn, cfg) -> tuple[int, int]:
    """Un objet en échec, retiré de son projet, dont l'essai est accepté. (L'essai est marqué accepté à la main :
    le parcours entier est joué par le scénario F-27.)"""
    lid, oid = _objet_ia_choisi(client, cfg)
    client.post(f"/api/lots/{lid}/lancer")
    _worker_tourne(cfg)  # sans Blender, sa finition échoue
    r = client.post(f"/api/lots/{lid}/objets/{oid}/retirer", json={"confirme": True})
    assert r.status_code == 200, r.text
    conn.execute("UPDATE lots SET essai_fait = 1 WHERE id = ?", (lid,))
    conn.commit()
    return lid, oid


def _essai_fait(conn, lid) -> int:
    return db.une(conn, "SELECT essai_fait FROM lots WHERE id = ?", (lid,))[
        "essai_fait"
    ]


def test_remettre_dans_le_projet_demande_d_abord_quand_l_essai_est_accepte(
    client, conn, cfg
):
    lid, oid = _retire_d_un_projet_a_l_essai_accepte(client, conn, cfg)
    carte = _carte(client, lid, oid)
    (remettre,) = carte["actions"]
    question = f"Remettre « {carte['nom']} » dans le projet ? {REMISE}"
    assert remettre == {
        "texte": REMETTRE,
        "post": f"/api/lots/{lid}/objets/{oid}/remettre",
        "confirmation": question,
    }

    # Sans le oui : refusé avec la question, et rien ne change.
    for corps in (None, {"confirme": False}):
        r = client.post(remettre["post"], json=corps)
        assert r.status_code == 409 and r.json()["erreur"] == question
    assert (
        _carte(client, lid, oid)["statut"] == "Retiré" and _essai_fait(conn, lid) == 1
    )

    # Confirmé : l'objet revient, en échec, et l'essai accepté est à refaire.
    r = client.post(remettre["post"], json={"confirme": True})
    assert r.status_code == 200
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec" and _essai_fait(conn, lid) == 0
    # L'essai n'est plus accepté : retiré de nouveau, il se remet sans question.
    r = client.post(f"/api/lots/{lid}/objets/{oid}/retirer", json={"confirme": True})
    assert r.status_code == 200
    assert _carte(client, lid, oid)["actions"] == [
        {"texte": REMETTRE, "post": f"/api/lots/{lid}/objets/{oid}/remettre"}
    ]
    assert client.post(remettre["post"]).status_code == 200


def test_recocher_un_objet_retire_suit_la_meme_regle(client, conn, cfg):
    lid, oid = _retire_d_un_projet_a_l_essai_accepte(client, conn, cfg)
    ligne = f"/api/lots/{lid}/objets/{oid}"

    def lignes() -> dict:
        objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
        return {o["id"]: o for o in objets}

    # À l'étape Objets, la ligne de chaque objet retiré porte la question à poser avant de le recocher.
    question = lignes()[oid]["confirmation_remise"]
    assert question.endswith(REMISE)
    for o in lignes().values():
        assert o["retire"] and o["confirmation_remise"] == (
            f"Remettre « {o['nom']} » dans le projet ? {REMISE}"
        )
    # Recoché sans le oui : refusé avec la question, rien ne change.
    r = client.patch(ligne, json={"retenu": True})
    assert r.status_code == 409 and r.json()["erreur"] == question
    assert lignes()[oid]["retire"] is True and _essai_fait(conn, lid) == 1
    # Avec le oui : il revient dans le projet, et l'essai accepté est à refaire.
    r = client.patch(ligne, json={"retenu": True, "confirme": True})
    assert r.status_code == 200
    assert lignes()[oid]["retire"] is False and _essai_fait(conn, lid) == 0
    # Un objet dans le projet ne porte pas de question ; l'essai n'est plus accepté : plus aucune ligne n'en porte.
    assert {o["confirmation_remise"] for o in lignes().values()} == {None}
    _decocher(client, lid, oid)
    assert lignes()[oid]["confirmation_remise"] is None
    _decocher(client, lid, oid, retenu=True)


def test_retirer_du_projet_dit_aussi_que_l_essai_accepte_sera_a_refaire(
    client, conn, cfg
):
    # Un objet en échec dans un projet dont l'essai est accepté (marqué à la main : seule la question est lue ici).
    # « Retirer du projet » le sort du projet comme la case décochée : sa question le dit aussi.
    lid, oid = _objet_ia_choisi(client, cfg)
    client.post(f"/api/lots/{lid}/lancer")
    _worker_tourne(cfg)  # sans Blender, sa finition échoue
    conn.execute("UPDATE lots SET essai_fait = 1 WHERE id = ?", (lid,))
    carte = _carte(client, lid, oid)
    retirer = next(a for a in carte["actions"] if a["texte"] == RETIRER)
    question = (
        f"Retirer « {carte['nom']} » du projet ? C'est le dernier objet du projet : il n'aura plus rien à "
        f"fabriquer. {REMISE} Rien n'est dépensé, et tu peux le remettre."
    )
    assert retirer["confirmation"] == question
    # Sans le oui : refusé avec la même question, et rien ne change.
    r = client.post(retirer["post"], json={})
    assert r.status_code == 409 and r.json()["erreur"] == question
    assert _carte(client, lid, oid)["statut"] == "En échec"
    assert _essai_fait(conn, lid) == 1
    # Confirmé : retiré, et l'essai accepté est à refaire.
    r = client.post(retirer["post"], json={"confirme": True})
    assert r.status_code == 200
    assert _carte(client, lid, oid)["statut"] == "Retiré"
    assert _essai_fait(conn, lid) == 0
