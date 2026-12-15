"""Le plafond Meshy : il vaut d'office les crédits mensuels, se baisse, et aucune dépense ne le franchit."""

from __future__ import annotations

import copy

from api import config as cfgmod

PLAFOND = "services.meshy.plafond_mensuel_credits"


def _page(client) -> dict:
    corps = client.get("/api/reglages").json()
    corps.pop("etat")
    return corps


def _enregistrer(client, **meshy):
    corps = _page(client)
    corps["services"]["meshy"].update(meshy)
    return client.put("/api/reglages", json=corps)


def _plafond(client) -> int:
    return client.get("/api/reglages").json()["services"]["meshy"]["plafond_mensuel_credits"]


def test_le_plafond_vaut_d_office_les_credits_mensuels_et_les_suit(client):
    assert _plafond(client) == 1000
    # Jamais réglé, il suit les crédits mensuels quand ils changent.
    assert _enregistrer(client, credits_mensuels=2000).status_code == 200
    assert _plafond(client) == 2000
    assert "plafond_mensuel_credits" not in cfgmod.charger()["services"]["meshy"]


def test_des_credits_mensuels_baisses_sous_le_plafond_le_ramenent_a_eux(client):
    assert _enregistrer(client, plafond_mensuel_credits=500).status_code == 200
    assert _plafond(client) == 500
    assert _enregistrer(client, credits_mensuels=300).status_code == 200
    assert _plafond(client) == 300
    # Les crédits remontés, le plafond reste où ils l'ont ramené.
    assert _enregistrer(client, credits_mensuels=1000).status_code == 200
    assert _plafond(client) == 300


def test_un_plafond_hors_de_0_aux_credits_mensuels_est_refuse_sous_son_champ(client):
    for credits, plafond, regle in (
        (1000, 1001, "Un nombre entre 0 et 1 000, tes crédits mensuels"),
        (1000, -1, "Un nombre entre 0 et 1 000, tes crédits mensuels"),
        # Les crédits mensuels changés dans le même envoi donnent la borne.
        (1500, 2000, "Un nombre entre 0 et 1 500, tes crédits mensuels"),
    ):
        r = _enregistrer(
            client, credits_mensuels=credits, plafond_mensuel_credits=plafond, alerte_pct=90
        )
        assert r.status_code == 422, r.text
        assert r.json()["champs"] == {PLAFOND: regle} and r.json()["erreur"] == regle
        meshy = client.get("/api/reglages").json()["services"]["meshy"]
        assert (meshy["credits_mensuels"], meshy["alerte_pct"]) == (1000, 80)


def test_une_page_d_avant_sans_plafond_le_garde(client):
    assert _enregistrer(client, plafond_mensuel_credits=400).status_code == 200
    corps = _page(client)
    vieille = copy.deepcopy(corps)
    del vieille["services"]["meshy"]["plafond_mensuel_credits"]
    vieille["services"]["meshy"]["alerte_pct"] = 90
    assert client.put("/api/reglages", json=vieille).status_code == 200
    assert _plafond(client) == 400


# --- les boutons qui commandent à Meshy : au-delà du plafond, ils le disent, ne se cliquent pas, et l'app refuse ---

DEPASSE = "dépasse ton plafond Meshy de {}"


def _regler_plafond(client, credits: int) -> None:
    assert _enregistrer(client, plafond_mensuel_credits=credits).status_code == 200


def _projet_ia(client, nombre: int) -> tuple[int, list[int]]:
    """Un projet dont les `nombre` premiers objets à fabriquer passent par IA, les autres décochés : à l'étape
    Objets, liste pas encore validée."""
    from tests.api.test_fabrication_ia import BESOIN, _worker_tourne

    lid = client.post("/api/lots", json={"theme": "Thème", "besoin": BESOIN}).json()["id"]
    client.post(f"/api/lots/{lid}/proposition")
    _worker_tourne(cfgmod.charger())
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    a_fabriquer = [o for o in objets if not o["retire"] and o["voie"] in ("ia", "code", "a_creer")]
    gardes = a_fabriquer[:nombre]
    assert len(gardes) == nombre
    for o in objets:
        if o not in gardes and not o["retire"]:
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"retenu": False})
        elif o in gardes and o["voie"] != "ia":
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"voie": "ia"})
    return lid, [o["id"] for o in gardes]


def _travaux(conn, type_: str) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM taches WHERE type = ?", (type_,)).fetchone()["n"]


def test_choisir_les_looks_qui_depasserait_le_plafond_ne_part_pas(client, conn):
    lid, _ = _projet_ia(client, 2)
    _regler_plafond(client, 20)
    bouton = client.get(f"/api/lots/{lid}/objets").json()["looks"]
    assert bouton["texte"] == "Choisir les looks · 24 crédits · " + DEPASSE.format(4)
    assert bouton["desactive"] is True and bouton["corps"] == {"prix": 24}
    for corps in ({"prix": 24}, None):
        r = client.post(f"/api/lots/{lid}/valider-brief", json=corps)
        assert r.status_code == 409 and DEPASSE.format(4) in r.json()["erreur"], r.text
    # Rien n'est demandé, la liste n'est pas validée.
    assert _travaux(conn, "references_images") == 0
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    assert {o["etape"] for o in objets if not o["retire"]} == {"brief"}
    # Le plafond relevé, le même bouton passe.
    _regler_plafond(client, 24)
    bouton = client.get(f"/api/lots/{lid}/objets").json()["looks"]
    assert bouton["texte"] == "Choisir les looks · 24 crédits" and bouton["desactive"] is False
    assert client.post(f"/api/lots/{lid}/valider-brief", json=bouton["corps"]).status_code == 200


def test_quatre_autres_qui_depasserait_le_plafond_ne_commande_rien(client, conn):
    from tests.api.test_fabrication_ia import _worker_tourne

    lid, (oid,) = _projet_ia(client, 1)
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    _worker_tourne(cfgmod.charger())  # ses 4 images : 12 crédits
    assert client.get(f"/api/lots/{lid}/references").json()["serie_depasse"] is None
    _regler_plafond(client, 20)
    look = client.get(f"/api/lots/{lid}/references").json()
    assert look["serie_depasse"] == DEPASSE.format(4)
    series = _travaux(conn, "references_images")
    for chemin in (f"/api/lots/{lid}/objets/{oid}/propositions",):
        r = client.post(chemin, json={})
        assert r.status_code == 409 and DEPASSE.format(4) in r.json()["erreur"], r.text
    assert _travaux(conn, "references_images") == series


def test_la_depense_qui_compte_est_celle_de_la_periode_dans_le_mode_en_cours(conn, atelier):
    from datetime import datetime

    import time_machine

    from api import db
    from api.services import couts, plafond, taches
    from tests.conftest import ecrire_config

    ecrire_config(atelier.config, lambda c: c["services"]["meshy"].update(renouvellement_jour=15))
    with time_machine.travel(datetime(2026, 12, 10, 10).astimezone(), tick=False):
        couts.enregistrer(conn, "meshy", "reference", simule=True, credits=100)  # période d'avant
    with time_machine.travel(datetime(2026, 12, 20, 10).astimezone(), tick=False):
        couts.enregistrer(conn, "meshy", "reference", simule=True, credits=12)
        couts.enregistrer(conn, "meshy", "generation_3d", simule=False, credits=30)
        simule = cfgmod.charger()
        reel = {
            **simule,
            "services": {
                **simule["services"],
                "meshy": {**simule["services"]["meshy"], "mode": "reel"},
            },
        }
        assert plafond.depense(conn, simule) == 12 and plafond.depense(conn, reel) == 30
        # Ce que les travaux en file paieront et n'ont pas encore payé : une série, un objet 3D pas encore commandé.
        serie = taches.creer_tache(conn, "references_images", "meshy", {"objet_id": 1})
        taches.creer_tache(conn, "generer_ia", "meshy", {"essai_id": 999})
        assert plafond.reserve(conn, simule) == 42
        assert plafond.reserve(conn, simule, sauf_tache_id=serie) == 30
        assert plafond.engage(conn, simule) == 54
        assert plafond.depassement(conn, simule, 30) == 0
        ecrire_config(
            atelier.config, lambda c: c["services"]["meshy"].update(plafond_mensuel_credits=60)
        )
        assert plafond.depassement(conn, cfgmod.charger(), 30) == 24
        assert plafond.depassement(conn, cfgmod.charger(), 0) == 0
        assert db.une(conn, "SELECT COUNT(*) AS n FROM taches")["n"] == 2
