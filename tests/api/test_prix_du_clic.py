"""Le prix affiché engage le clic : chaque bouton qui fait repartir une fabrication porte le prix qu'il affiche, et
l'app refuse le geste, sans rien lancer, quand ce n'est plus son prix (une carte pas relue, un second onglet).
"""

from api import db
from api.adapters.meshy.simule import MeshySimule
from api.services import taches
from pipeline import blender
from tests.api.test_echecs import (
    AUTRE_IMAGE,
    REFAIRE_30,
    REFAIRE_GRATUIT,
    _blender,
    _bouton,
    _carte,
    _commandes_meshy,
    _credits_comptes,
    _objet_recu,
)
from tests.api.test_fabrication_ia import _worker_tourne
from tests.api.test_facons import REFAIRE_PAR_IA, _lance_avant

PRIX_CHANGE = (
    "Le prix a changé : ce geste coûterait maintenant 30 crédits, pas « gratuit ». "
    "Relis la carte avant de recommencer."
)


def _en_panne_de_blender(client, conn, cfg, monkeypatch) -> tuple[int, int]:
    """Un objet fait par IA, reçu de Meshy, dont la finition a échoué : sa carte propose « Refaire · gratuit »."""
    lid, oid = _objet_recu(client, conn, cfg)
    _blender(monkeypatch, {"finir": blender.ErreurRapportee("panne de Blender")})
    _worker_tourne(cfg)
    return lid, oid


def _images(client, lid) -> tuple[int, int]:
    """Au Look : l'image choisie pour l'objet, et une autre de ses propositions."""
    look = client.get(f"/api/lots/{lid}/references").json()["objets"][0]
    choisie = look["choix_id"]
    return choisie, next(p["id"] for p in look["propositions"] if p["id"] != choisie)


def _choisir(client, lid, oid, image: int) -> None:
    r = client.put(f"/api/lots/{lid}/objets/{oid}/reference", json={"proposition_id": image})
    assert r.status_code == 200


def _compte(conn, cfg, lid) -> tuple[int, int, int]:
    """Ce qu'un clic refusé ne doit pas faire bouger : les travaux, les commandes à Meshy, les crédits du projet."""
    travaux = db.une(conn, "SELECT COUNT(*) AS n FROM taches")["n"]
    return travaux, _commandes_meshy(cfg), _credits_comptes(conn, lid)


def test_un_refaire_gratuit_reste_a_l_ecran_ne_commande_rien(client, conn, cfg, monkeypatch):
    lid, oid = _en_panne_de_blender(client, conn, cfg, monkeypatch)
    carte = _carte(client, lid, oid)
    gratuit = _bouton(carte, REFAIRE_GRATUIT)
    # Le bouton porte le prix qu'il affiche.
    assert gratuit["corps"] == {"objet_id": oid, "prix": 0}

    # Une autre image est choisie (un second onglet) : la carte restée à l'écran dit toujours « gratuit ».
    assert client.post(_bouton(carte, AUTRE_IMAGE)["post"]).status_code == 200
    _choisir(client, lid, oid, _images(client, lid)[1])
    avant = _compte(conn, cfg, lid)

    r = client.post(gratuit["post"], json=gratuit["corps"])
    assert r.status_code == 409 and r.json()["erreur"] == PRIX_CHANGE
    _worker_tourne(cfg)
    assert _compte(conn, cfg, lid) == avant  # rien n'est lancé, rien n'est commandé

    # La carte relue dit le prix d'aujourd'hui, et ce bouton-là passe.
    payant = _bouton(_carte(client, lid, oid), REFAIRE_30)
    assert payant["corps"] == {"objet_id": oid, "prix": 30}
    r = client.post(payant["post"], json=payant["corps"])
    assert r.status_code == 202
    assert taches.lire_tache(conn, r.json()["taches"][0])["type"] == "generer_ia"


def test_un_prix_qui_a_baisse_est_refuse_aussi(client, conn, cfg, monkeypatch):
    lid, oid = _en_panne_de_blender(client, conn, cfg, monkeypatch)
    carte = _carte(client, lid, oid)
    assert client.post(_bouton(carte, AUTRE_IMAGE)["post"]).status_code == 200
    d_avant, autre = _images(client, lid)
    _choisir(client, lid, oid, autre)
    payant = _bouton(_carte(client, lid, oid), REFAIRE_30)
    # L'image d'avant est rechoisie : « Refaire » reprendrait l'objet déjà reçu.
    _choisir(client, lid, oid, d_avant)
    avant = _compte(conn, cfg, lid)

    r = client.post(payant["post"], json=payant["corps"])
    assert r.status_code == 409 and r.json()["erreur"] == (
        "Le prix a changé : ce geste serait maintenant gratuit, pas « 30 crédits ». "
        "Relis la carte avant de recommencer."
    )
    assert _compte(conn, cfg, lid) == avant
    gratuit = _bouton(_carte(client, lid, oid), REFAIRE_GRATUIT)
    assert client.post(gratuit["post"], json=gratuit["corps"]).status_code == 202


def test_sans_prix_dans_le_corps_le_clic_part_comme_avant(client, conn, cfg, monkeypatch):
    lid, oid = _en_panne_de_blender(client, conn, cfg, monkeypatch)
    carte = _carte(client, lid, oid)
    assert client.post(_bouton(carte, AUTRE_IMAGE)["post"]).status_code == 200
    _choisir(client, lid, oid, _images(client, lid)[1])
    r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": oid})
    assert r.status_code == 202


def test_ce_qui_empeche_de_fabriquer_se_dit_avant_le_prix(client, conn, cfg, monkeypatch):
    lid, oid = _en_panne_de_blender(client, conn, cfg, monkeypatch)
    gratuit = _bouton(_carte(client, lid, oid), REFAIRE_GRATUIT)
    assert client.post(gratuit["post"], json=gratuit["corps"]).status_code == 202
    # Un second clic sur le même bouton : l'objet se fabrique déjà, c'est ce que dit le refus.
    r = client.post(gratuit["post"], json={**gratuit["corps"], "prix": 30})
    assert r.status_code == 409
    assert r.json()["erreur"] == "déjà en cours de fabrication"


def test_refaire_par_ia_refuse_quand_son_prix_a_change(client, conn, cfg, monkeypatch):
    lid, oid = _objet_recu(client, conn, cfg)
    _lance_avant(conn, lid, oid, "mixte")
    par_ia = _bouton(_carte(client, lid, oid), REFAIRE_PAR_IA)
    assert par_ia["corps"] == {"voie": "ia", "prix": 42}
    avant = _compte(conn, cfg, lid)

    # Le tarif change pendant que la carte reste à l'écran : 4 images à 3 crédits, puis l'objet à 40.
    monkeypatch.setattr(MeshySimule, "credits_3d", 40)
    r = client.post(par_ia["post"], json={**par_ia["corps"], "confirme": True})
    assert r.status_code == 409 and r.json()["erreur"] == (
        "Le prix a changé : ce geste coûterait maintenant 52 crédits, pas « 42 crédits ». "
        "Relis la carte avant de recommencer."
    )
    assert _compte(conn, cfg, lid) == avant
    assert db.une(conn, "SELECT voie FROM objets WHERE id = ?", (oid,))["voie"] == ("mixte")

    # La carte relue dit 52 crédits, et ce bouton-là passe.
    par_ia = _bouton(_carte(client, lid, oid), "Refaire par IA · 52 crédits")
    assert par_ia["corps"] == {"voie": "ia", "prix": 52}
    r = client.post(par_ia["post"], json={**par_ia["corps"], "confirme": True})
    assert r.status_code == 202


def test_une_seule_fonction_ecrit_le_texte_d_un_prix(client, conn, cfg, monkeypatch):
    """Chaque prix en crédits que l'app écrit (un bouton après « · », la question de « Refaire par IA », un refus « Le
    prix a changé », ce que l'app peut commander ensuite, l'aide de la Fabrication) vient de `lots.prix_texte` :
    remplacée par une marque, la marque est partout."""
    from api.services import facons, generation
    from api.services import lots as lots_svc

    monkeypatch.setattr(lots_svc, "prix_texte", lambda credits: f"<{credits}>")
    assert lots_svc.prix_texte(0) == "<0>"
    assert facons.texte("ia", cfg) == "Par IA · <42>"
    o = {"nom": "Amphore"}
    assert "maintenant (<12>), puis l'objet (<30>)" in facons.question(o, "ia", cfg)
    assert "<30>, 3 fois au plus" in facons.ensuite(cfg)
    try:
        facons.verifier_prix(0, 30)
    except facons.PrixChange as e:
        assert str(e).startswith(
            "Le prix a changé : ce geste coûterait maintenant <30>, pas « <0> »"
        )
    else:
        raise AssertionError("le prix changé devait être refusé")
    lid, oid = _en_panne_de_blender(client, conn, cfg, monkeypatch)
    vue = generation.vue(conn, cfg, lid)
    assert "Refaire · <0>" in [a["texte"] for a in _carte(client, lid, oid)["actions"]]
    assert "<30> par nouvel objet commandé à Meshy" in vue["aide"]
