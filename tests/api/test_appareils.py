"""Ouverte au réseau, l'app ne sert un appareil qu'une fois accepté sur l'ordinateur où elle tourne.

L'ordinateur : un appel sans adresse transmise (le client de test). Un appareil : un appel du mandataire de l'interface
(127.0.0.1) avec son adresse dans X-Forwarded-For, ou un client direct du réseau.
"""

from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient

from api import db
from api.services import appareils

IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/18.2 Mobile/15E148 Safari/604.1"
)
ANDROID = (
    "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile "
    "Safari/537.36"
)
MANDATAIRE = ("127.0.0.1", 51234)


def _telephone(client, adresse="192.168.1.42", agent=IPHONE) -> TestClient:
    """Un appareil du réseau, par le mandataire de l'interface : il garde ses cookies d'un appel à l'autre."""
    return TestClient(
        client.app,
        client=MANDATAIRE,
        headers={"X-Forwarded-For": adresse, "User-Agent": agent},
    )


def _demandes(client) -> list[dict]:
    return [
        b
        for b in client.get("/api/menu").json()["bandeaux"]
        if b["texte"].startswith(appareils.DEMANDE)
    ]


def _bouton(bandeau: dict, texte: str) -> dict:
    return next(a for a in bandeau["actions"] if a["texte"] == texte)


def _accepte(client, telephone) -> None:
    telephone.get("/api/menu")
    (demande,) = [
        d for d in _demandes(client) if telephone.headers["X-Forwarded-For"] in d["texte"]
    ]
    r = client.post(_bouton(demande, "Accepter")["post"])
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(
    ("client", "transmis", "attendu"),
    [
        # L'ordinateur : le client de test, le navigateur de l'ordinateur par le mandataire, ou sans mandataire.
        ("testclient", None, None),
        ("testclient", "192.168.1.42", None),
        ("127.0.0.1", None, None),
        ("127.0.0.1", "127.0.0.1", None),
        ("::1", "::1", None),
        ("127.0.0.1", "::ffff:127.0.0.1", None),
        (None, "192.168.1.42", None),
        # Un appareil, par le mandataire : seule la dernière adresse fait foi (il peut écrire la sienne en tête).
        ("127.0.0.1", "192.168.1.42", "192.168.1.42"),
        ("127.0.0.1", "127.0.0.1, 192.168.1.42", "192.168.1.42"),
        ("127.0.0.1", "192.168.1.42,127.0.0.1", None),
        ("127.0.0.1", "::ffff:192.168.1.42", "192.168.1.42"),
        ("127.0.0.1", "pas-une-adresse", "pas-une-adresse"),
        # Le garde-fou : un client direct du réseau est toujours un appareil, en-tête ou pas.
        ("192.168.1.50", None, "192.168.1.50"),
        ("192.168.1.50", "127.0.0.1", "192.168.1.50"),
        ("fe80::1", None, "fe80::1"),
    ],
)
def test_d_ou_vient_un_appel(client, transmis, attendu):
    assert appareils.origine(client, transmis) == attendu


def test_ce_qui_reconnait_un_appareil():
    assert appareils.navigateur(IPHONE) == "Safari sur iPhone"
    assert appareils.navigateur(ANDROID) == "Chrome sur Android"
    assert appareils.navigateur("testclient") == ""
    assert appareils.navigateur(None) == ""


def test_un_appareil_inconnu_attend_l_accord_de_l_ordinateur(client, conn):
    telephone = _telephone(client)
    r = telephone.get("/api/menu")
    assert r.status_code == 403
    assert r.json() == {"erreur": appareils.EN_ATTENTE, "detail": {"acces": "en_attente"}}
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{appareils.COOKIE}=")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Path=/" in cookie
    # Le jeton n'est gardé que haché.
    jeton = telephone.cookies[appareils.COOKIE]
    (ligne,) = conn.execute("SELECT * FROM appareils").fetchall()
    assert ligne["jeton"] == hashlib.sha256(jeton.encode()).hexdigest() != jeton
    assert ligne["etat"] == "en_attente" and ligne["adresse"] == "192.168.1.42"

    # Rien ne se lit ni ne se change, fichiers et téléchargements compris ; un second appel ne rouvre rien.
    for methode, chemin in (
        ("GET", "/api/lots"),
        ("GET", "/api/reglages"),
        ("PUT", "/api/reglages"),
        ("GET", "/api/notifications"),
        ("GET", "/api/fichiers/lots/1/rendu.png"),
        ("GET", "/api/lots/1/pack/telecharger"),
        ("POST", "/api/worker/relancer"),
        ("GET", "/api/docs"),
    ):
        r = telephone.request(methode, chemin, json={})
        assert r.status_code == 403 and r.json()["erreur"] == appareils.EN_ATTENTE, chemin
    assert conn.execute("SELECT COUNT(*) AS n FROM appareils").fetchone()["n"] == 1
    # Ce qu'il faut pour attendre : la santé, et la page d'attente.
    assert telephone.get("/api/sante").status_code == 200
    assert telephone.get("/sante").status_code == 200
    assert telephone.get("/api/appareils/moi").json() == {
        "acces": "en_attente",
        "texte": appareils.EN_ATTENTE,
        "aide": appareils.ATTENDRE,
        "adresse": "192.168.1.42",
    }
    assert client.get("/api/appareils/moi").json()["acces"] == "ordinateur"

    # L'ordinateur voit la demande, avec ce qui reconnaît l'appareil ; le téléphone, lui, ne la voit pas.
    (demande,) = _demandes(client)
    assert demande["texte"] == "Un appareil demande l'accès : 192.168.1.42 · Safari sur iPhone"
    assert [a["texte"] for a in demande["actions"]] == ["Accepter", "Refuser"]

    # Accepté : il se sert de l'app ; la demande quitte l'accueil.
    assert client.post(_bouton(demande, "Accepter")["post"]).status_code == 200
    assert telephone.get("/api/lots").status_code == 200
    assert telephone.get("/api/appareils/moi").json()["acces"] == "accepte"
    assert not _demandes(client) and not _demandes(telephone)


def test_seul_l_ordinateur_accepte_refuse_ou_retire(client, conn):
    telephone, autre = _telephone(client), _telephone(client, "192.168.1.77", ANDROID)
    _accepte(client, telephone)
    autre.get("/api/menu")
    (demande,) = _demandes(client)
    for geste in ("Accepter", "Refuser"):
        r = telephone.post(_bouton(demande, geste)["post"])
        assert r.status_code == 403 and r.json()["erreur"] == appareils.SEUL_L_ORDINATEUR
    ident = conn.execute("SELECT id FROM appareils WHERE etat = 'accepte'").fetchone()["id"]
    r = telephone.post(f"/api/appareils/{ident}/retirer")
    assert r.status_code == 403 and r.json()["erreur"] == appareils.SEUL_L_ORDINATEUR
    assert autre.get("/api/lots").status_code == 403
    assert telephone.get("/api/lots").status_code == 200


def test_reglages_dit_les_appareils_acceptes_et_retirer_ferme_l_app(client):
    carte = client.get("/api/reglages").json()["etat"]["appareils"]
    assert carte == {"texte": appareils.FERMEE, "note": appareils.POUR_OUVRIR, "appareils": []}
    telephone = _telephone(client)
    _accepte(client, telephone)

    carte = client.get("/api/reglages").json()["etat"]["appareils"]
    assert carte["texte"] == appareils.OUVERTE
    (accepte,) = carte["appareils"]
    assert accepte["texte"] == "192.168.1.42 · Safari sur iPhone"
    assert accepte["actions"] == [
        {"texte": "Retirer", "post": f"/api/appareils/{accepte['id']}/retirer"}
    ]
    # Lue du téléphone, la carte ne propose pas de retirer : seul l'ordinateur le fait.
    sur_le_telephone = telephone.get("/api/reglages").json()["etat"]["appareils"]
    assert sur_le_telephone["note"] == appareils.SEUL_L_ORDINATEUR
    assert [a["actions"] for a in sur_le_telephone["appareils"]] == [[]]

    # « Retirer » : l'app se ferme au téléphone ; il redemande l'accès, et l'ordinateur le voit.
    assert client.post(accepte["actions"][0]["post"]).json() == {
        "id": accepte["id"],
        "retire": True,
    }
    r = telephone.get("/api/lots")
    assert r.status_code == 403 and r.json()["erreur"] == appareils.EN_ATTENTE
    assert len(_demandes(client)) == 1
    assert client.get("/api/reglages").json()["etat"]["appareils"]["appareils"] == []
    # Retiré deux fois (double clic) : rien de plus.
    assert client.post(accepte["actions"][0]["post"]).status_code == 200


def test_un_appareil_refuse_reste_dehors(client):
    autre = _telephone(client, "192.168.1.77", ANDROID)
    autre.get("/api/menu")
    (demande,) = _demandes(client)
    assert client.post(_bouton(demande, "Refuser")["post"]).status_code == 200
    # Le second clic ne change rien.
    assert client.post(_bouton(demande, "Refuser")["post"]).status_code == 200
    for chemin in ("/api/menu", "/api/lots", "/api/reglages"):
        r = autre.get(chemin)
        assert r.status_code == 403
        assert r.json() == {"erreur": appareils.REFUSE, "detail": {"acces": "refuse"}}
    assert autre.get("/api/appareils/moi").json()["acces"] == "refuse"
    # Sa demande ne revient pas à l'accueil ; refusé, il ne s'accepte plus.
    assert not _demandes(client)
    r = client.post(_bouton(demande, "Accepter")["post"])
    assert r.status_code == 409


def test_les_demandes_en_attente_sont_bornees(client, conn):
    # Un appareil qui oublie son cookie à chaque appel (mille appels) : une seule demande, celle de son adresse.
    for _ in range(20):
        with _telephone(client, "192.168.1.66") as sans_cookie:
            assert sans_cookie.get("/api/menu").status_code == 403
    assert conn.execute("SELECT COUNT(*) AS n FROM appareils").fetchone()["n"] == 1
    # Des appareils d'adresses différentes : trois demandes au plus, les plus récentes.
    for fin in range(10, 16):
        _telephone(client, f"192.168.1.{fin}").get("/api/menu")
    adresses = [d["texte"].split(" : ")[1].split(" · ")[0] for d in _demandes(client)]
    assert adresses == ["192.168.1.13", "192.168.1.14", "192.168.1.15"]
    assert conn.execute("SELECT COUNT(*) AS n FROM appareils").fetchone()["n"] == 3


def test_un_client_direct_du_reseau_est_toujours_un_appareil(client):
    direct = TestClient(client.app, client=("192.168.1.50", 40000))
    r = direct.get("/api/lots", headers={"X-Forwarded-For": "127.0.0.1"})
    assert r.status_code == 403 and r.json()["erreur"] == appareils.EN_ATTENTE
    # Le navigateur de l'ordinateur par le mandataire, même avec une adresse écrite en tête : l'ordinateur.
    ordinateur = TestClient(client.app, client=MANDATAIRE)
    r = ordinateur.get("/api/lots", headers={"X-Forwarded-For": "192.168.1.42, 127.0.0.1"})
    assert r.status_code == 200


def test_le_jeton_d_un_appareil_retire_ne_sert_plus(client, conn):
    telephone = _telephone(client)
    _accepte(client, telephone)
    ancien = telephone.cookies[appareils.COOKIE]
    ident = conn.execute("SELECT id FROM appareils").fetchone()["id"]
    client.post(f"/api/appareils/{ident}/retirer")
    # Il revient avec son ancien jeton : une demande neuve, un jeton neuf.
    assert telephone.get("/api/lots").status_code == 403
    assert telephone.cookies[appareils.COOKIE] != ancien
    (ligne,) = conn.execute("SELECT * FROM appareils").fetchall()
    assert ligne["etat"] == "en_attente" and ligne["id"] != ident
    assert (
        db.une(conn, "SELECT 1 FROM appareils WHERE jeton = ?", (appareils.hacher(ancien),)) is None
    )


def test_le_chemin_d_un_outil_ne_se_change_et_ne_se_teste_que_sur_l_ordinateur(client, monkeypatch):
    from api.services import derniers_tests, outils

    lances = []
    tester = derniers_tests.tester

    def tester_note(cfg, nom):
        lances.append(nom)
        return tester(cfg, nom)

    monkeypatch.setattr(derniers_tests, "tester", tester_note)
    monkeypatch.setattr(outils, "detecter_blender", lambda *a, **k: "/opt/blender/blender")
    telephone = _telephone(client)
    _accepte(client, telephone)
    page = telephone.get("/api/reglages").json()
    enregistres = {o: page["outils"][o]["chemin"] for o in ("blender", "gltf_validator", "butler")}

    # La carte de chaque outil, lue du téléphone, le dit et ne propose pas « Utiliser » ; sur l'ordinateur, si.
    for nom, carte in page["etat"]["outils"].items():
        assert carte["verrou"] == appareils.CHEMIN_SUR_L_ORDINATEUR, nom
        assert not [a for a in carte["actions"] if a["texte"] == "Utiliser"], nom
    sur_l_ordinateur = client.get("/api/reglages").json()["etat"]["outils"]
    assert {carte["verrou"] for carte in sur_l_ordinateur.values()} == {None}
    assert [a["texte"] for a in sur_l_ordinateur["blender"]["actions"]] == ["Utiliser"]

    # « Tester », « Utiliser », un chemin de butler tapé avec la carte d'itch.io : refusés, rien n'est lancé.
    lances.clear()
    gestes = [
        ("/api/reglages/tester/blender", {"chemin": "/ailleurs/blender"}),
        ("/api/reglages/tester/blender", None),
        ("/api/reglages/tester/gltf_validator", {"chemin": "/ailleurs/gltf_validator"}),
        ("/api/reglages/tester/butler", {"chemin": "/ailleurs/butler"}),
        ("/api/reglages/tester/git_lfs", None),
        ("/api/reglages/tester/itchio", {"butler": "/ailleurs/butler"}),
        ("/api/reglages/utiliser/blender", {"chemin": "/opt/blender/blender"}),
    ]
    for chemin, corps in gestes:
        r = telephone.post(chemin, json=corps)
        assert r.status_code == 403, (chemin, r.text)
        assert r.json()["erreur"] == appareils.CHEMIN_SUR_L_ORDINATEUR, chemin
    assert lances == []
    # Tester la connexion d'itch.io avec le chemin de butler enregistré, lui, se fait.
    r = telephone.post("/api/reglages/tester/itchio", json={"butler": enregistres["butler"]})
    assert r.status_code == 200 and lances == ["itchio"]

    # « Enregistrer » depuis le téléphone : les chemins enregistrés restent, le reste s'enregistre.
    page["outils"] = {o: {"chemin": f"/ailleurs/{o}"} for o in enregistres}
    page["services"]["meshy"]["alerte_pct"] = 90
    r = telephone.put("/api/reglages", json=page)
    assert r.status_code == 200, r.text
    relu = client.get("/api/reglages").json()
    assert {o: relu["outils"][o]["chemin"] for o in enregistres} == enregistres
    assert relu["services"]["meshy"]["alerte_pct"] == 90

    # Sur l'ordinateur, tout cela se fait.
    r = client.post("/api/reglages/tester/blender", json={"chemin": "/ailleurs/blender"})
    assert r.status_code == 200
    r = client.post("/api/reglages/utiliser/blender", json={"chemin": "/opt/blender/blender"})
    assert (
        r.status_code == 200 and r.json()["outils"]["blender"]["chemin"] == "/opt/blender/blender"
    )


def test_l_api_servie_seule_n_ecoute_que_l_ordinateur_et_lit_elle_meme_d_ou_vient_l_appel(
    monkeypatch,
):
    """`python -m api` écoute 127.0.0.1, et uvicorn ne remplace pas le client direct par l'adresse de
    X-Forwarded-For : seul api/acces.py la lit, et seulement d'un client direct en boucle locale."""
    import api.__main__ as principal
    from api.services import workers

    lance = {}
    monkeypatch.setattr(principal.uvicorn, "run", lambda *a, **k: lance.update(k))
    # `main` dit qui relance le worker (os.environ) : la variable revient comme avant, pour les tests suivants.
    monkeypatch.setenv(workers.QUI_RELANCE, "lanceur")
    assert principal.main([]) == 0
    assert lance["host"] == "127.0.0.1" and lance["proxy_headers"] is False
