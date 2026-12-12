"""« L'app ne fabrique plus » : le message de l'état du worker, « Relancer » et sa demande, qui relance le worker."""

import sys

from api import __main__ as api_main
from api import db
from api.services import taches, workers
from worker.main import Worker

NE_FABRIQUE_PLUS = "L'app ne fabrique plus"
RELANCER = {"texte": "Relancer", "post": "/api/worker/relancer"}


def _un_travail_attend(client) -> int:
    lid = client.post(
        "/api/lots", json={"theme": "T", "besoin": "Des caisses."}
    ).json()["id"]
    assert client.post(f"/api/lots/{lid}/proposition").status_code == 202
    return lid


def _messages(client, lid: int) -> list[dict]:
    """Le message du worker là où il se montre : l'accueil, la Fabrication du projet, Réglages."""
    bandeaux = client.get("/api/menu").json()["bandeaux"]
    return [
        next((b for b in bandeaux if b["id"] == "ne_fabrique_plus"), {}),
        client.get(f"/api/lots/{lid}/generation").json()["worker"],
        client.get("/api/worker/taches").json()["worker"],
        client.get("/api/worker").json(),
    ]


def test_le_message_ne_se_montre_que_si_des_travaux_attendent(client, conn):
    # Le worker ne tourne pas, mais rien n'attend : l'app n'a rien à dire.
    etat = client.get("/api/worker").json()
    assert (etat["actif"], etat["en_attente"]) == (False, 0)
    assert etat["texte"] is None and etat["actions"] == []
    assert [b["id"] for b in client.get("/api/menu").json()["bandeaux"]] == [
        "blender_introuvable"
    ]

    lid = _un_travail_attend(client)
    for message in _messages(client, lid):
        assert message["texte"] == NE_FABRIQUE_PLUS
        assert message["actions"] == [RELANCER]

    # Elle refabrique : le message disparaît, même si le travail attend encore son tour.
    workers.battre(conn, "test")
    for message in _messages(client, lid):
        assert message.get("texte") is None and not message.get("actions")
    assert client.get("/api/worker").json()["en_attente"] == 1
    # Arrêté de nouveau : il revient.
    workers.arreter(conn, "test")
    assert client.get("/api/worker").json()["texte"] == NE_FABRIQUE_PLUS


def test_le_message_se_montre_aussi_quand_un_travail_etait_en_cours(client, conn):
    lid = _un_travail_attend(client)
    # Le worker prend le travail, puis il est tué en plein travail : plus de battement, et rien d'autre n'attend.
    workers.battre(conn, "tue")
    pris = taches.prendre_tache(conn, "api", "tue", 4)
    assert pris is not None
    conn.execute(
        "UPDATE workers SET battu_le = '2026-01-01T00:00:00Z' WHERE verrou = 'tue'"
    )
    etat = client.get("/api/worker").json()
    assert (etat["actif"], etat["en_attente"], etat["en_cours"]) == (False, 0, 1)
    # L'app le dit partout, avec « Relancer » : ce travail ne finira pas seul.
    for message in _messages(client, lid):
        assert message["texte"] == NE_FABRIQUE_PLUS
        assert message["actions"] == [RELANCER]

    # Relancé, le worker reprend ce travail : il repart en attente, puis il est repris ; le message disparaît.
    relance = Worker(verrou="relance", tick_s=0.05, handlers_={})
    try:
        assert relance.demarrer() == [pris["id"]]
        assert taches.lire_tache(conn, pris["id"])["etat"] == "en_attente"
        for message in _messages(client, lid):
            assert message.get("texte") is None and not message.get("actions")
    finally:
        relance.arreter(delai_s=1)


def test_relancer_enregistre_une_demande_lue_une_fois(client, conn, monkeypatch):
    monkeypatch.delenv(workers.QUI_RELANCE, raising=False)
    lances = []
    monkeypatch.setattr(workers.subprocess, "Popen", lambda *a, **k: lances.append(a))
    _un_travail_attend(client)
    r = client.post("/api/worker/relancer")
    assert r.status_code == 202
    assert r.json()["worker"]["texte"] == NE_FABRIQUE_PLUS  # rien n'a encore relancé
    # Cliquée deux fois, la demande reste une seule demande en attente.
    assert client.post("/api/worker/relancer").status_code == 202
    demandes = db.toutes(conn, "SELECT * FROM relances_worker")
    assert len(demandes) == 1 and demandes[0]["lue_le"] is None
    # Sans personne qui se dise chargé de relancer, l'API ne lance rien elle-même.
    assert lances == []
    # Le lanceur la lit, une fois ; une nouvelle demande pourra suivre.
    assert workers.prendre_relance(conn) is True
    assert workers.prendre_relance(conn) is False
    assert db.une(conn, "SELECT lue_le FROM relances_worker")["lue_le"] is not None
    client.post("/api/worker/relancer")
    assert db.une(conn, "SELECT COUNT(*) AS n FROM relances_worker")["n"] == 2


class _Enfant:
    """Le worker que l'API a lancé, doublé : en vie tant que `code` vaut None."""

    def __init__(self) -> None:
        self.code: int | None = None

    def poll(self) -> int | None:
        return self.code

    def terminate(self) -> None:
        self.code = -15


def test_l_api_lancee_seule_relance_elle_meme_le_worker(client, conn, monkeypatch):
    lances: list[tuple] = []

    def popen(commande, **options):
        lances.append((commande, options))
        return _Enfant()

    monkeypatch.setattr(workers.subprocess, "Popen", popen)
    monkeypatch.setattr(workers, "_lance", None)
    monkeypatch.setattr(workers.atexit, "register", lambda f: None)
    monkeypatch.setenv(workers.QUI_RELANCE, workers.API)
    _un_travail_attend(client)

    assert client.post("/api/worker/relancer").status_code == 202
    assert [commande for commande, _ in lances] == [[sys.executable, "-m", "worker"]]
    # La demande est prise par l'API elle-même : rien ne reste à lire.
    assert workers.prendre_relance(conn) is False
    # Tant que le worker qu'elle a lancé vit, un second clic n'en lance pas un autre.
    client.post("/api/worker/relancer")
    assert len(lances) == 1
    # Il s'est arrêté : le clic suivant en relance un.
    workers._lance.code = 1
    client.post("/api/worker/relancer")
    assert len(lances) == 2
    # Un worker qui tourne déjà (lancé à côté) : rien à lancer.
    workers._lance.code = 1
    workers.battre(conn, "ailleurs")
    client.post("/api/worker/relancer")
    assert len(lances) == 2


def test_lancee_par_le_lanceur_l_api_lui_laisse_la_demande(client, conn, monkeypatch):
    lances = []
    monkeypatch.setattr(workers.subprocess, "Popen", lambda *a, **k: lances.append(a))
    monkeypatch.setenv(workers.QUI_RELANCE, workers.LANCEUR)
    _un_travail_attend(client)
    assert client.post("/api/worker/relancer").status_code == 202
    assert lances == [] and workers.prendre_relance(conn) is True


def test_python_m_api_se_dit_chargee_de_relancer_sauf_sous_le_lanceur(monkeypatch):
    appels = []
    monkeypatch.setattr(api_main.uvicorn, "run", lambda *a, **k: appels.append(k))
    # La variable est remise comme avant à la fin du test, quoi qu'en fasse `main`.
    monkeypatch.setenv(workers.QUI_RELANCE, "à retirer")
    monkeypatch.delenv(workers.QUI_RELANCE)
    assert api_main.main([]) == 0
    assert api_main.os.environ[workers.QUI_RELANCE] == workers.API
    monkeypatch.setenv(workers.QUI_RELANCE, workers.LANCEUR)
    assert api_main.main([]) == 0
    assert api_main.os.environ[workers.QUI_RELANCE] == workers.LANCEUR
    assert len(appels) == 2


def test_au_demarrage_le_worker_teste_les_outils_et_garde_leur_test(atelier, conn, cfg):
    assert db.toutes(conn, "SELECT * FROM derniers_tests") == []
    w = Worker(verrou="test", charger_config=lambda: cfg, handlers_={})
    try:
        w.demarrer()
    finally:
        w.arreter(delai_s=1)
    tests = {t["nom"]: t for t in db.toutes(conn, "SELECT * FROM derniers_tests")}
    # La config de test n'a pas de Blender : son chemin vide est testé, et dit introuvable.
    assert set(tests) == {"blender", "gltf_validator"}
    assert (tests["blender"]["valeur"], tests["blender"]["etat"]) == ("", "Introuvable")
    assert tests["blender"]["teste_le"].endswith("Z")
