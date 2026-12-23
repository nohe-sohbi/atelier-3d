"""La période de Meshy : du jour de renouvellement réglé (du 1er au 28) au suivant, à l'heure de la machine. Une seule
règle donne le début de la période et le prochain renouvellement ; le menu l'annonce."""

from __future__ import annotations

import os
import time
from datetime import UTC, date, datetime

import pytest

from api.routes.menu import texte_renouvellement
from tests.conftest import ecrire_config


@pytest.fixture
def a_paris():
    """La machine à l'heure de Paris : minuit y sonne une heure avant minuit UTC en hiver."""
    avant = os.environ.get("TZ")
    os.environ["TZ"] = "Europe/Paris"
    time.tzset()
    try:
        yield
    finally:
        if avant is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = avant
        time.tzset()


def test_le_menu_annonce_le_prochain_renouvellement_pour_tout_jour_du_1er_au_28():
    le_14_decembre = datetime(2026, 12, 14, 10, tzinfo=UTC)
    assert texte_renouvellement(10, le_14_decembre) == "Renouvelés le 10 janvier"
    assert texte_renouvellement(28, le_14_decembre) == "Renouvelés le 28 décembre"
    # Le jour même, les crédits sont renouvelés aujourd'hui.
    assert texte_renouvellement(14, le_14_decembre) == "Renouvelés le 14 décembre"
    assert texte_renouvellement(1, datetime(2026, 2, 3, 10, tzinfo=UTC)) == "Renouvelés le 1er mars"


def test_le_jour_se_lit_a_l_heure_de_la_machine(a_paris):
    # 23 h 30 UTC le 14 décembre : il est 0 h 30 le 15 à Paris. Renouvelés le 14, les crédits le sont donc de nouveau
    # le 14 janvier ; en UTC, l'app dirait encore « le 14 décembre ».
    minuit_et_demi = datetime(2026, 12, 14, 23, 30, tzinfo=UTC)
    assert texte_renouvellement(14, minuit_et_demi) == "Renouvelés le 14 janvier"


def test_une_seule_regle_donne_le_debut_de_la_periode_et_le_prochain_renouvellement(a_paris):
    from api import periode

    def le(jour: int, mois: int, annee: int = 2026) -> datetime:
        return datetime(annee, mois, jour, 10).astimezone()

    assert periode.debut(15, le(14, 12)) == date(2026, 11, 15)
    assert periode.debut(15, le(15, 12)) == date(2026, 12, 15)  # le jour même, une période commence
    assert periode.debut(15, le(3, 1, 2027)) == date(2026, 12, 15)
    assert periode.debut(28, le(1, 3)) == date(2026, 2, 28)
    assert periode.prochain(10, le(14, 12)) == date(2027, 1, 10)
    assert periode.prochain(15, le(15, 12)) == date(2026, 12, 15)
    # Le début de la période, comme la base écrit ses dates : minuit à Paris, 23 h UTC la veille.
    assert periode.debut_iso(15, le(20, 12)) == "2026-12-14T23:00:00Z"
    # Un jour écrit à la main hors des bornes est ramené dans 1 à 28.
    assert [periode.jour_regle(v) for v in (0, 31, "10", "abc", None)] == [1, 28, 10, 1, 1]


def test_un_renouvellement_d_avant_le_1er_ou_le_15_reste_valable(client, atelier):
    ecrire_config(atelier.config, lambda c: c["services"]["meshy"].update(renouvellement_jour=15))
    corps = client.get("/api/reglages").json()
    assert corps["services"]["meshy"]["renouvellement_jour"] == 15
    corps.pop("etat")
    assert client.put("/api/reglages", json=corps).status_code == 200
    corps["services"]["meshy"]["renouvellement_jour"] = 10
    assert client.put("/api/reglages", json=corps).status_code == 200
    assert client.get("/api/reglages").json()["services"]["meshy"]["renouvellement_jour"] == 10


def test_le_compteur_simule_revient_a_son_total_et_garde_ses_commandes(atelier, cfg):
    import json

    import time_machine

    from api.adapters.meshy.simule import MeshySimule

    cfg["services"]["meshy"].update(credits_mensuels=100, renouvellement_jour=15)
    with time_machine.travel(datetime(2026, 12, 10, 10).astimezone(), tick=False):
        meshy = MeshySimule(cfg)
        commande = meshy.image_vers_3d("reference.png")
        assert meshy.solde() == {"restants": 70, "total": 100}
    with time_machine.travel(datetime(2026, 12, 15, 10).astimezone(), tick=False):
        meshy = MeshySimule(cfg)
        # Le 15, jour du renouvellement : le compteur revient à son total, la commande du 10 reste connue.
        assert meshy.solde() == {"restants": 100, "total": 100}
        assert meshy.etat_tache(commande)["status"] in ("IN_PROGRESS", "SUCCEEDED")
        meshy.image_vers_image("une amphore", n=4)
        assert meshy.solde() == {"restants": 88, "total": 100}
    # Un état d'avant, qui ne disait pas sa période, et dépensé jusqu'au bout : un travail simulé n'est plus refusé.
    etat = atelier.lots / ".simule" / "meshy.json"
    etat.write_text(json.dumps({"credits_utilises": 100, "taches": {}}), encoding="utf-8")
    assert MeshySimule(cfg).solde() == {"restants": 100, "total": 100}
    MeshySimule(cfg).image_vers_3d("reference.png")


def test_une_alerte_recue_en_simule_n_empeche_pas_celle_du_reel(client, atelier, conn, monkeypatch):
    """L'alerte se compte par mode : le mode se lit dans le détail de l'alerte, jamais dans son titre. Le vrai Meshy
    est remplacé par une doublure qui ne sort pas sur le réseau."""
    import httpx

    from api import config as cfgmod
    from api.adapters import _commun, get_meshy
    from api.services import credits

    def alertes() -> list[str]:
        notifications = client.get("/api/notifications").json()["notifications"]
        return sorted(n["titre"] for n in notifications if n["titre"].startswith("Crédits Meshy"))

    ecrire_config(
        atelier.config,
        lambda c: c["services"]["meshy"].update(credits_mensuels=100, alerte_pct=80),
    )
    simule = get_meshy(cfgmod.charger())
    for image in ("a.png", "b.png", "c.png"):
        simule.image_vers_3d(image)  # 90 crédits sur 100, en simulé
    client.get("/api/menu")
    assert alertes() == ["Crédits Meshy à 90 % (simulé)"]

    # Meshy passe en réel, dans la même période : le vrai Meshy (sa doublure) dit 15 crédits restants sur 100.
    lus: list[str] = []

    def vrai_meshy(requete: httpx.Request) -> httpx.Response:
        lus.append(requete.url.path)
        return httpx.Response(200, json={"balance": 15})

    vrai = _commun.client_http
    monkeypatch.setattr(
        _commun,
        "client_http",
        lambda timeout=_commun.TIMEOUT_S, **kw: vrai(
            timeout, transport=httpx.MockTransport(vrai_meshy), **kw
        ),
    )
    ecrire_config(
        atelier.config,
        lambda c: c["services"]["meshy"].update(mode="reel", cle_api="msy-cle-de-test-0000"),
    )
    credits.oublier_cache()
    for _ in range(2):  # le menu se relit souvent : une seule alerte du réel
        client.get("/api/menu")
        credits.oublier_cache()
    assert set(lus) == {"/openapi/v1/balance"}
    assert alertes() == ["Crédits Meshy à 85 %", "Crédits Meshy à 90 % (simulé)"]
    modes = [
        r["mode"]
        for r in conn.execute(
            "SELECT json_extract(detail, '$.mode') AS mode FROM evenements WHERE type = 'credits_alerte' "
            "ORDER BY id"
        )
    ]
    assert modes == ["simule", "reel"]
