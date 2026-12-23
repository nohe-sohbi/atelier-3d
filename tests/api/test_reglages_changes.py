"""« Enregistrer » n'écrit que les réglages changés sur la page ; un réglage changé des deux côtés est refusé sous son
champ, avec l'heure et la valeur de l'autre changement, et rien n'est écrasé. Une page envoyée entière, sans ce qu'elle
a lu, reste acceptée (tests/api/test_reglages.py)."""

from __future__ import annotations

import threading
import time

from api import config as cfgmod
from api.services import lots as lots_svc
from api.services import reglages as reglages_svc
from tests.api.test_appareils import _accepte, _telephone

ALERTE, CREDITS = "services.meshy.alerte_pct", "services.meshy.credits_mensuels"


def _relu(client, *chemins: str) -> list:
    lu = client.get("/api/reglages").json()["lu"]
    return [lu[c] for c in chemins]


def _changes(page: dict, **changements) -> dict:
    """Ce que l'écran envoie : les seuls réglages changés ({chemin : valeur}), avec ce qu'il avait lu pour eux."""
    corps: dict = {"lu": {}}
    for chemin, valeur in changements.items():
        chemin = chemin.replace("__", ".")
        *sections, champ = chemin.split(".")
        cible = corps
        for cle in sections:
            cible = cible.setdefault(cle, {})
        cible[champ] = valeur
        corps["lu"][chemin] = page["lu"][chemin]
    return corps


def _derniere_date(conn) -> str:
    return conn.execute(
        "SELECT date FROM evenements WHERE type = 'reglages_enregistres' ORDER BY id DESC LIMIT 1"
    ).fetchone()["date"]


def test_deux_appareils_n_ecrasent_pas_leurs_reglages(client, conn):
    telephone = _telephone(client)
    _accepte(client, telephone)
    # L'ordinateur a Réglages ouvert dans deux onglets, avant que le téléphone ne change rien.
    onglet, autre_onglet = client.get("/api/reglages").json(), client.get("/api/reglages").json()

    # Le téléphone : « Prévenir à 90 % », la page entière, telle qu'il l'a lue.
    page = telephone.get("/api/reglages").json()
    page["services"]["meshy"]["alerte_pct"] = 90
    assert telephone.put("/api/reglages", json=page).status_code == 200
    quand = _derniere_date(conn)

    # L'ordinateur, sur la page ouverte avant : « Crédits mensuels : 2 000 », seul changement envoyé.
    r = client.put("/api/reglages", json=_changes(onglet, services__meshy__credits_mensuels=2000))
    assert r.status_code == 200, r.text
    assert _relu(client, ALERTE, CREDITS) == [90, 2000]

    # L'autre onglet : « Ne pas prévenir », quand le téléphone a choisi 90 % : refusé sous le champ, rien d'écrasé.
    r = client.put("/api/reglages", json=_changes(autre_onglet, services__meshy__alerte_pct=0))
    assert r.status_code == 409
    attendu = f"Changé sur un autre appareil {lots_svc.a_l_heure(quand)} : 90 %"
    assert r.json() == {"erreur": attendu, "champs": {ALERTE: attendu}, "detail": None}
    assert _relu(client, ALERTE, CREDITS) == [90, 2000]
    # La page entière de l'autre onglet, ses changements faits : refusée de même.
    autre_onglet["services"]["meshy"]["alerte_pct"] = 0
    r = client.put("/api/reglages", json=autre_onglet)
    assert r.status_code == 409 and r.json()["champs"] == {ALERTE: attendu}
    assert _relu(client, ALERTE, CREDITS) == [90, 2000]


def test_le_meme_changement_des_deux_cotes_n_est_pas_un_conflit(client):
    onglet, autre = client.get("/api/reglages").json(), client.get("/api/reglages").json()
    assert (
        client.put("/api/reglages", json=_changes(onglet, files__relances_max=1)).status_code == 200
    )
    r = client.put("/api/reglages", json=_changes(autre, files__relances_max=1))
    assert r.status_code == 200 and _relu(client, "files.relances_max") == [1]


def test_une_page_qui_n_envoie_qu_un_reglage_ne_touche_pas_au_reste(client, atelier):
    avant = cfgmod.charger()
    # Une section vide (`null`) ne change rien.
    r = client.put("/api/reglages", json={"services": {"meshy": {"alerte_pct": 90}}, "files": None})
    assert r.status_code == 200, r.text
    apres = cfgmod.charger()
    assert apres["services"]["meshy"]["alerte_pct"] == 90
    apres["services"]["meshy"]["alerte_pct"] = avant["services"]["meshy"]["alerte_pct"]
    assert apres == avant


def test_une_cle_tapee_ou_effacee_des_deux_cotes(client, conn):
    page = client.get("/api/reglages").json()
    assert page["lu"]["services.meshy.cle_api"] == ""
    # Un autre appareil enregistre une clé de Meshy.
    assert (
        client.put(
            "/api/reglages", json={"services": {"meshy": {"cle_api": "msy-voisine-ab12"}}}
        ).status_code
        == 200
    )
    attendu = f"Changé sur un autre appareil {lots_svc.a_l_heure(_derniere_date(conn))} : ••••ab12"
    # La page ouverte avant tape une autre clé, ou efface la sienne : refusé, sans rien dire de la clé enregistrée.
    for cle in ("msy-mienne-zz99", None):
        r = client.put("/api/reglages", json=_changes(page, services__meshy__cle_api=cle))
        assert r.status_code == 409, r.text
        assert r.json()["champs"] == {"services.meshy.cle_api": attendu}
        assert "voisine" not in r.text and "mienne" not in r.text
    assert cfgmod.charger()["services"]["meshy"]["cle_api"] == "msy-voisine-ab12"
    # La même clé tapée des deux côtés passe ; une clé vide n'a pas été tapée.
    r = client.put(
        "/api/reglages", json=_changes(page, services__meshy__cle_api="msy-voisine-ab12")
    )
    assert r.status_code == 200
    r = client.put("/api/reglages", json=_changes(page, services__meshy__cle_api=""))
    assert r.status_code == 200
    assert cfgmod.charger()["services"]["meshy"]["cle_api"] == "msy-voisine-ab12"


def test_un_changement_sans_heure_dit_sa_valeur(client, atelier):
    """Le fichier des réglages retouché à la main : l'app ne sait pas quand, elle dit la valeur."""
    from tests.conftest import ecrire_config

    page = client.get("/api/reglages").json()
    ecrire_config(atelier.config, lambda c: c["services"]["meshy"].update(credits_mensuels=2000))
    r = client.put("/api/reglages", json=_changes(page, services__meshy__credits_mensuels=1500))
    assert r.status_code == 409
    assert r.json()["champs"] == {CREDITS: "Changé depuis l'ouverture de la page : 2 000"}


def test_plusieurs_conflits_chacun_sous_son_champ(client):
    page = client.get("/api/reglages").json()
    autre = {"services": {"meshy": {"alerte_pct": 90}, "claude": {"plafond_mensuel_usd": 2.5}}}
    assert client.put("/api/reglages", json=autre).status_code == 200
    r = client.put(
        "/api/reglages",
        json=_changes(
            page,
            services__meshy__alerte_pct=0,
            services__claude__plafond_mensuel_usd=3,
            files__gpu=2,
        ),
    )
    assert r.status_code == 409
    corps = r.json()
    assert corps["erreur"] == (
        "2 réglages ont changé sur un autre appareil : chacun le dit sous son champ"
    )
    assert set(corps["champs"]) == {ALERTE, "services.claude.plafond_mensuel_usd"}
    assert corps["champs"]["services.claude.plafond_mensuel_usd"].endswith(" : 2,5 $")
    # Rien de la page n'est écrit, pas même ce qui n'était pas en conflit.
    assert _relu(client, "files.gpu") == [1]


def test_le_journal_note_les_reglages_changes_et_qui_les_a_changes(client, conn):
    telephone = _telephone(client)
    _accepte(client, telephone)
    page = telephone.get("/api/reglages").json()
    r = telephone.put(
        "/api/reglages",
        json=_changes(
            page, services__meshy__credits_mensuels=2000, services__itchio__cle_api="itch-zz99"
        ),
    )
    assert r.status_code == 200
    ident = conn.execute("SELECT id FROM appareils").fetchone()["id"]
    detail = conn.execute(
        "SELECT detail FROM evenements WHERE type = 'reglages_enregistres' ORDER BY id DESC LIMIT 1"
    ).fetchone()["detail"]
    import json

    assert json.loads(detail) == {
        # Le plafond Meshy suit les crédits mensuels tant qu'il n'est pas réglé : il a changé aussi.
        "champs": [
            "services.itchio.cle_api",
            CREDITS,
            "services.meshy.plafond_mensuel_credits",
        ],
        "appareil": ident,
    }
    assert "zz99" not in detail
    assert reglages_svc.change_le(conn, CREDITS) is not None


def test_deux_enregistrer_ensemble_ne_s_ecrasent_pas(client, monkeypatch):
    """Vérifier et écrire se font sous un même verrou : deux pages ouvertes avant changent le même réglage en même
    temps, l'une passe, l'autre est refusée."""
    page = client.get("/api/reglages").json()
    ecrire = cfgmod.enregistrer

    def ecrire_lentement(cfg):
        time.sleep(0.2)
        ecrire(cfg)

    monkeypatch.setattr(cfgmod, "enregistrer", ecrire_lentement)
    codes: list[int] = []

    def enregistrer(valeur: int) -> None:
        r = client.put("/api/reglages", json=_changes(page, services__meshy__alerte_pct=valeur))
        codes.append(r.status_code)

    fils = [threading.Thread(target=enregistrer, args=(v,)) for v in (90, 0)]
    for f in fils:
        f.start()
    for f in fils:
        f.join(10)
    assert sorted(codes) == [200, 409]
    assert _relu(client, ALERTE)[0] in (90, 0)
