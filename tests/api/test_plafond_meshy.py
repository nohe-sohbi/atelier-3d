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
