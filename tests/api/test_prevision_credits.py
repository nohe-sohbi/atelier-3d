"""La tuile « Crédits » du projet : la prévision suit ce qui se passe (la dépense, plus ce qui est lancé ou choisi et
pas encore payé), et la dépense ne la dépasse jamais."""

import json

from api import db
from api.adapters import get_meshy
from api.services import fabrication
from api.services import lots as lots_svc
from tests.api.test_derniers_tests import _projet_en_echec_faute_de_blender
from tests.api.test_echecs import (
    PAS_LIVRE,
    REFAIRE_GRATUIT,
    _bouton,
    _carte,
    _commandes_meshy,
    _generer,
    _meshy_ne_livre_pas,
    _worker_presse,
)
from tests.api.test_fabrication_ia import BESOIN, _objet_ia_choisi, _worker_tourne


def _demandes_a_meshy(cfg) -> int:
    """Tout ce qui a été demandé à Meshy simulé : images et objets 3D."""
    return len(get_meshy(cfg).etat.charger()["taches"])


def _tuile(client, lid: int) -> tuple[int, int]:
    """(utilisés, prévus) de la tuile « Crédits », et jamais plus d'utilisés que de prévus."""
    t = client.get(f"/api/lots/{lid}/generation").json()["tuiles"]
    assert t["credits_utilises"] <= t["credits_prevus"], t
    return t["credits_utilises"], t["credits_prevus"]


def test_la_prevision_suit_les_images_les_looks_choisis_et_le_lancement(
    client, conn, cfg
):
    lid = client.post("/api/lots", json={"theme": "T", "besoin": BESOIN}).json()["id"]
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
    # Les images de look des 2 objets sont demandées, pas encore dessinées : rien de payé, 2 séries prévues.
    assert _tuile(client, lid) == (0, 24)
    _worker_tourne(cfg)
    assert _tuile(client, lid) == (24, 24)

    # Un look choisi : son objet 3D sera commandé au lancement. L'autre aussi.
    a, b = client.get(f"/api/lots/{lid}/references").json()["objets"]
    for objet, prevus in ((a, 54), (b, 84)):
        client.put(
            f"/api/lots/{lid}/objets/{objet['id']}/reference",
            json={"proposition_id": objet["propositions"][0]["id"]},
        )
        assert _tuile(client, lid) == (24, prevus)
    # Lancés : toujours 84 prévus, les deux objets sont commandés. Meshy livre le premier : 30 de payés.
    taches = client.post(f"/api/lots/{lid}/lancer").json()["taches"]
    assert _tuile(client, lid) == (24, 84)
    _generer(conn, cfg, taches[0])
    assert _tuile(client, lid) == (54, 84)
    _generer(conn, cfg, taches[1])
    assert _tuile(client, lid) == (84, 84)


def test_la_prevision_suit_un_refaire_payant_une_autre_image_et_un_objet_retire(
    client, conn, cfg
):
    lid, (refait, autre_image, retire) = _projet_en_echec_faute_de_blender(
        client, conn, cfg, 3
    )
    # 3 objets : 4 images et 1 objet 3D chacun, tout est payé, plus rien n'est lancé.
    assert _tuile(client, lid) == (126, 126)

    # « Refaire · 30 crédits » (l'objet reçu n'est plus là) : un nouvel objet est commandé, la prévision le suit.
    essai = db.une(conn, "SELECT * FROM essais WHERE objet_id = ?", (refait,))
    (
        fabrication.dossier_essai(essai) / json.loads(essai["source_json"])["glb"]
    ).unlink()
    r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": refait})
    assert r.status_code == 202
    assert _tuile(client, lid) == (126, 156)

    # « Choisir une autre image · 30 crédits » : revenu au Look avec la même image, relancer reprendrait l'objet
    # déjà reçu, rien de plus n'est prévu ; une autre image choisie, son objet 3D l'est.
    assert (
        client.post(f"/api/lots/{lid}/objets/{autre_image}/rouvrir").status_code == 200
    )
    assert _tuile(client, lid) == (126, 156)
    look = next(
        o
        for o in client.get(f"/api/lots/{lid}/references").json()["objets"]
        if o["id"] == autre_image
    )
    client.put(
        f"/api/lots/{lid}/objets/{autre_image}/reference",
        json={"proposition_id": look["propositions"][1]["id"]},
    )
    assert _tuile(client, lid) == (126, 186)
    # « 4 autres » images pour lui : une série de plus est prévue tant qu'elle n'est pas dessinée, puis payée.
    r = client.post(f"/api/lots/{lid}/objets/{autre_image}/propositions", json={})
    assert r.status_code in (200, 202), r.text
    assert _tuile(client, lid) == (126, 198)

    # Un objet retiré du projet ne compte plus pour ce qui n'est pas encore payé : ni sa série, ni son objet 3D.
    lots_svc.retenir_objet(conn, lid, autre_image, retenu=False)
    assert _tuile(client, lid) == (126, 156)
    # Ce qu'il a déjà coûté reste dépensé.
    r = client.post(f"/api/lots/{lid}/objets/{retire}/retirer", json={"confirme": True})
    assert r.status_code == 200, r.text
    assert _tuile(client, lid) == (126, 156)

    # L'objet refait est décoché à son tour, sa commande encore dans la file : elle est annulée, et la prévision ne
    # la compte plus.
    lots_svc.retenir_objet(conn, lid, refait, retenu=False)
    assert _tuile(client, lid) == (126, 126)

    # Le travail de fond va au bout : rien n'est commandé à Meshy pour un objet décoché (ni objet 3D, ni série
    # d'images), et la dépense ne dépasse pas la prévision annoncée.
    avant = _demandes_a_meshy(cfg)
    _worker_tourne(cfg)
    assert _demandes_a_meshy(cfg) == avant
    assert _tuile(client, lid) == (126, 126)
    assert not db.une(
        conn,
        "SELECT 1 FROM taches WHERE lot_id = ? AND etat IN ('en_attente', 'en_cours')",
        (lid,),
    )


def test_un_refaire_gratuit_qui_reprend_une_commande_ne_gonfle_pas_la_prevision(
    client, conn, cfg, monkeypatch
):
    # Une commande passée à Meshy, pas livrée à temps : elle est comptée (4 images, 1 objet 3D), rien n'est à venir.
    lid, oid = _objet_ia_choisi(client, cfg)
    panne = _meshy_ne_livre_pas(monkeypatch, "lent")
    client.post(f"/api/lots/{lid}/lancer")
    _worker_presse(cfg)
    carte = _carte(client, lid, oid)
    assert carte["detail"] == PAS_LIVRE
    assert _tuile(client, lid) == (42, 42)

    # « Refaire · gratuit » reprend cette commande : tant que son travail attend, la prévision ne bouge pas.
    refaire = _bouton(carte, REFAIRE_GRATUIT)
    assert client.post(refaire["post"], json=refaire["corps"]).status_code == 202
    assert _tuile(client, lid) == (42, 42)
    # Livrée, toujours une seule commande, payée une fois.
    panne["dure"] = False
    _worker_presse(cfg)
    assert _commandes_meshy(cfg) == 1
    assert _tuile(client, lid) == (42, 42)
