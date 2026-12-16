"""Passer Meshy ou Claude en « Réel » : Réglages dit d'abord ce que coûte le service, et « Enregistrer » n'est accepté
qu'après un test réussi de cette clé en réel. Les vrais services sont remplacés par des doublures qui ne sortent pas
sur le réseau : aucun appel réel, aucune dépense."""

from __future__ import annotations

import copy
import re

import httpx
import pytest

from api.adapters import _commun
from tests.conftest import ecrire_config

CLE_MESHY = "msy-cle-de-test-0000"
CLE_CLAUDE = "sk-ant-cle-de-test-0000"
TESTE_D_ABORD = {"meshy": "Teste d'abord ta clé Meshy", "claude": "Teste d'abord ta clé Claude"}
CLES = {"meshy": CLE_MESHY, "claude": CLE_CLAUDE}


@pytest.fixture
def vrais_services(monkeypatch) -> list[str]:
    """Meshy et l'API Claude réels, doublés : le solde de Meshy et la liste des modèles de Claude pour la bonne clé,
    401 sinon. Renvoie les chemins demandés."""
    demandes: list[str] = []

    def repondre(requete: httpx.Request) -> httpx.Response:
        demandes.append(requete.url.path)
        if requete.url.path == "/openapi/v1/balance":
            if requete.headers.get("authorization") != f"Bearer {CLE_MESHY}":
                return httpx.Response(401, json={"message": "Invalid API key"})
            return httpx.Response(200, json={"balance": 958})
        if requete.url.path == "/v1/models":
            if requete.headers.get("x-api-key") != CLE_CLAUDE:
                return httpx.Response(401, json={"error": {"message": "invalid x-api-key"}})
            return httpx.Response(200, json={"data": [{"id": "claude-sonnet-5-5"}]})
        return httpx.Response(404)

    vrai = _commun.client_http
    monkeypatch.setattr(
        _commun,
        "client_http",
        lambda timeout=_commun.TIMEOUT_S, **kw: vrai(
            timeout, transport=httpx.MockTransport(repondre), **kw
        ),
    )
    return demandes


def _page(client) -> dict:
    corps = client.get("/api/reglages").json()
    corps.pop("etat")
    return corps


@pytest.mark.parametrize("service", ["meshy", "claude"])
def test_passer_en_reel_demande_un_test_reussi_de_cette_cle(client, vrais_services, service):
    page = _page(client)
    page["services"][service].update(mode="reel", cle_api=CLES[service])
    champ = f"services.{service}.mode"

    # Sans test : refusé sous l'interrupteur, et rien de la page n'est enregistré.
    r = client.put("/api/reglages", json=page)
    assert r.status_code == 422 and r.json()["champs"] == {champ: TESTE_D_ABORD[service]}, r.text
    relu = client.get("/api/reglages").json()["services"][service]
    assert (relu["mode"], relu["cle_api_definie"]) == ("simule", False)

    # Une mauvaise clé, testée en réel : ratée, elle ne vaut rien.
    mauvaise = {"mode": "reel", "cle_api": "cle-refusee"}
    assert client.post(f"/api/reglages/tester/{service}", json=mauvaise).json()["ok"] is False
    assert (
        client.put(
            "/api/reglages",
            json={
                **page,
                "services": {
                    **page["services"],
                    service: {**page["services"][service], **mauvaise},
                },
            },
        ).status_code
        == 422
    )

    # « Tester la connexion » essaie la clé tapée, dans le mode tapé, sans l'enregistrer.
    essai = client.post(
        f"/api/reglages/tester/{service}", json={"mode": "reel", "cle_api": CLES[service]}
    ).json()
    assert (essai["ok"], essai["enregistre"]) == (True, False)
    assert client.get("/api/reglages").json()["services"][service]["mode"] == "simule"

    # Une autre clé que celle testée reste refusée ; la clé testée passe.
    autre = copy.deepcopy(page)
    autre["services"][service]["cle_api"] = CLES[service] + "-autre"
    assert client.put("/api/reglages", json=autre).status_code == 422
    r = client.put("/api/reglages", json=page)
    assert r.status_code == 200, r.text
    relu = r.json()["services"][service]
    assert (relu["mode"], relu["cle_api_definie"]) == ("reel", True)

    # Déjà en réel avec la même clé : la page se réenregistre sans rien redemander ; le retour en simulé non plus.
    page = _page(client)
    page["services"]["meshy"]["alerte_pct"] = 90
    assert client.put("/api/reglages", json=page).status_code == 200
    page["services"][service]["mode"] = "simule"
    assert client.put("/api/reglages", json=page).status_code == 200
    assert client.get("/api/reglages").json()["services"][service]["mode"] == "simule"
    # Rien n'est sorti sur le réseau : seules les doublures ont répondu, au test d'une clé et au solde de Meshy.
    assert set(vrais_services) <= {"/openapi/v1/balance", "/v1/models"}


def test_reglages_dit_le_prix_du_reel_d_apres_les_tarifs_de_l_adaptateur_reel(client, atelier):
    reel = client.get("/api/reglages").json()["etat"]["reel"]
    assert "3 crédits l'image, 30 l'objet" in reel["meshy"]
    au_plus = re.compile(r"(\d+,\d{2}) \$ au plus")
    liste = next(m for m in reel["claude"].split(";") if "liste" in m)
    avis = next(m for m in reel["claude"].split(";") if "avis" in m)
    assert au_plus.search(liste) and au_plus.search(avis), reel["claude"]
    assert "plafond" in reel["claude"] and "5,00 $" in reel["claude"]

    # Les prix suivent les tarifs du modèle réglé et le plafond du mois.
    ecrire_config(
        atelier.config,
        lambda c: c["services"]["claude"].update(
            plafond_mensuel_usd=10,
            tarifs_usd_par_million={"claude-sonnet-5-5": [4.0, 20.0]},
        ),
    )
    plus_cher = client.get("/api/reglages").json()["etat"]["reel"]["claude"]
    prix = [float(p.replace(",", ".")) for p in au_plus.findall(reel["claude"])]
    double = [float(p.replace(",", ".")) for p in au_plus.findall(plus_cher)]
    assert all(b > a for a, b in zip(prix, double, strict=True)), (reel, plus_cher)
    assert "10,00 $" in plus_cher
