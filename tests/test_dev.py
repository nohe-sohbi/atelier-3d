"""dev.py : la config du premier lancement est un YAML valide, même avec un chemin Windows ; ports déjà pris ; le
worker qui s'arrête est relancé, 3 fois au plus en 5 minutes, puis attend « Relancer ».
"""

import importlib
import socket
import sqlite3
import threading

import yaml

from api import config as cfgmod
from api.services import outils, workers

CHEMIN_WINDOWS = r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"


def test_preparer_config_chemin_windows(atelier, monkeypatch):
    atelier.config.unlink()
    dev = importlib.import_module("dev")
    monkeypatch.setattr(outils, "detecter_blender", lambda *a, **k: CHEMIN_WINDOWS)
    chemin = dev.preparer_config()
    assert chemin == atelier.config
    assert (
        yaml.safe_load(chemin.read_text(encoding="utf-8"))["blender"]["chemin"]
        == CHEMIN_WINDOWS
    )
    assert cfgmod.charger()["blender"]["chemin"] == CHEMIN_WINDOWS
    assert "# Copie ce fichier" in chemin.read_text(
        encoding="utf-8"
    )  # les commentaires de l'exemple sont gardés


def test_preparer_config_sans_blender(atelier, monkeypatch):
    atelier.config.unlink()
    dev = importlib.import_module("dev")
    monkeypatch.setattr(outils, "detecter_blender", lambda *a, **k: None)
    chemin = dev.preparer_config()
    assert yaml.safe_load(chemin.read_text(encoding="utf-8"))["blender"]["chemin"] == ""
    assert dev.preparer_config() == chemin  # déjà là : rien n'est réécrit


def _occuper_un_port() -> socket.socket:
    """Un port déjà écouté par « un autre programme », comme 8000 quand un autre service local le tient."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    s.listen()
    return s


def test_port_api_pris_par_un_autre_programme(monkeypatch):
    dev = importlib.import_module("dev")
    with _occuper_un_port() as occupe:
        port = occupe.getsockname()[1]
        monkeypatch.setattr(dev, "PORT_API", port)
        assert not dev.port_libre(port)
        choisi = dev.choisir_port_api(None)
        assert choisi != port and dev.port_libre(choisi)


def test_port_api_demande_deja_pris(atelier, capsys):
    dev = importlib.import_module("dev")
    with _occuper_un_port() as occupe:
        port = occupe.getsockname()[1]
        assert dev.choisir_port_api(port) is None
        assert dev.main(["--port", str(port), "--sans-navigateur"]) == 2
    assert f"le port {port} est déjà pris" in capsys.readouterr().out


def test_port_web_deja_pris(atelier, capsys):
    dev = importlib.import_module("dev")
    with _occuper_un_port() as occupe:
        port = occupe.getsockname()[1]
        assert dev.main(["--port-web", str(port), "--sans-navigateur"]) == 2
    assert f"le port {port} de l'interface est déjà pris" in capsys.readouterr().out


def test_le_worker_se_relance_quand_le_code_change(tmp_path):
    dev = importlib.import_module("dev")
    changement, arret = threading.Event(), threading.Event()
    t = threading.Thread(
        target=dev.surveiller_code, args=(changement, arret, (tmp_path,)), daemon=True
    )
    t.start()
    try:
        (tmp_path / "notes.txt").write_text("rien", encoding="utf-8")
        assert not changement.wait(2.5)  # un fichier qui n'est pas du Python : rien
        (tmp_path / "handler.py").write_text("TYPE = 'x'\n", encoding="utf-8")
        assert changement.wait(10)
    finally:
        arret.set()
        t.join(5)


def test_reseau_port_pris_sur_toutes_les_interfaces_et_adresse():
    dev = importlib.import_module("dev")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupe:
        occupe.bind(("0.0.0.0", 0))
        occupe.listen()
        port = occupe.getsockname()[1]
        assert not dev.port_libre(port, "0.0.0.0")
    ip = dev.adresse_reseau()
    assert ip is None or (ip.count(".") == 3 and not ip.startswith("127."))


def test_port_web_pris_par_un_autre_projet_le_suivant_libre(monkeypatch):
    dev = importlib.import_module("dev")
    with _occuper_un_port() as occupe:
        port = occupe.getsockname()[1]
        monkeypatch.setattr(dev, "PORT_WEB", port)
        choisi = dev.choisir_port_web(None)
        assert choisi is not None and choisi > port and dev.port_libre(choisi)
        assert (
            dev.choisir_port_web(port) is None
        )  # demandé explicitement : pris, on le dit


# --- le worker qui s'arrête ------------------------------------------------------------------------------


def test_le_worker_arrete_est_relance_trois_fois_en_cinq_minutes_puis_attend_une_demande():
    dev = importlib.import_module("dev")
    garde = dev.GardeDuWorker()
    assert garde.decider(True, False, 0.0) == dev.RIEN  # il tourne : rien à faire
    # Il s'arrête trois fois en moins de 5 minutes : relancé chaque fois.
    assert [garde.decider(False, False, t) for t in (10.0, 60.0, 120.0)] == [
        dev.RELANCER
    ] * 3
    # La quatrième fois : il n'est plus relancé. Le lanceur le dit une fois, puis attend, même bien plus tard.
    assert garde.decider(False, False, 200.0) == dev.ABANDONNER
    assert garde.decider(False, False, 201.0) == dev.RIEN
    assert garde.decider(False, False, 5000.0) == dev.RIEN
    # « Relancer », demandé depuis l'app : il repart, et le compteur repart de zéro.
    assert garde.decider(False, True, 5001.0) == dev.RELANCER
    assert [garde.decider(False, False, t) for t in (5002.0, 5003.0, 5004.0)] == [
        dev.RELANCER
    ] * 3
    assert garde.decider(False, False, 5005.0) == dev.ABANDONNER


def test_des_arrets_espaces_sont_toujours_relances():
    """3 fois au plus en 5 minutes : un arrêt de temps en temps ne compte plus une fois ses 5 minutes passées."""
    dev = importlib.import_module("dev")
    garde = dev.GardeDuWorker()
    instants = (0.0, 100.0, 200.0, 301.0, 402.0, 503.0)
    assert [garde.decider(False, False, t) for t in instants] == [dev.RELANCER] * 6
    # Une demande alors qu'il tourne ne relance rien, et remet le compteur à zéro.
    assert garde.decider(True, True, 504.0) == dev.RIEN
    assert garde.relances == []


class _Processus:
    """Un processus doublé : en vie tant que son code de sortie est None."""

    def __init__(self, code: int | None = None) -> None:
        self.returncode = code

    def poll(self) -> int | None:
        return self.returncode


def test_au_dela_de_trois_relances_l_app_reste_ouverte_et_repart_sur_une_demande(
    capsys,
):
    dev = importlib.import_module("dev")
    api, web = _Processus(), _Processus()
    procs = {"api": api, "worker": _Processus(code=1), "web": web}
    garde, lances = dev.GardeDuWorker(), []

    def lancer_worker():
        lances.append(_Processus(code=1))  # relancé, il s'arrête aussitôt
        return lances[-1]

    for t in range(10):
        dev.garder_le_worker(procs, garde, lancer_worker, False, float(t))
    # Trois relances, pas une de plus ; l'API et l'interface n'ont pas été touchées, rien n'est levé.
    assert len(lances) == 3 and procs["worker"] is lances[-1]
    assert procs["api"] is api and procs["web"] is web
    sortie = capsys.readouterr().out
    assert sortie.count("il est relancé") == 3
    assert sortie.count("il n'est plus relancé") == 1 and "Relancer" in sortie

    # « Relancer » demandé depuis l'app : le worker repart, cette fois pour de bon.
    def lancer_worker_qui_tient():
        lances.append(_Processus())
        return lances[-1]

    assert (
        dev.garder_le_worker(procs, garde, lancer_worker_qui_tient, True, 60.0)
        == dev.RELANCER
    )
    assert len(lances) == 4 and procs["worker"].poll() is None
    assert "« Relancer » demandé depuis l'app" in capsys.readouterr().out
    assert (
        dev.garder_le_worker(procs, garde, lancer_worker_qui_tient, False, 61.0)
        == dev.RIEN
    )
    assert len(lances) == 4


def test_le_lanceur_lit_la_demande_de_relance_enregistree_par_l_app(atelier, conn):
    dev = importlib.import_module("dev")
    assert dev.relance_demandee() is False  # rien n'est demandé
    workers.demander_relance(conn)
    assert dev.relance_demandee() is True
    assert dev.relance_demandee() is False  # lue une fois


def test_sans_base_le_lanceur_ne_lit_aucune_demande(atelier, monkeypatch, tmp_path):
    dev = importlib.import_module("dev")
    monkeypatch.setenv("ATELIER_DB", str(tmp_path / "pas-encore" / "atelier.db"))
    assert dev.relance_demandee() is False
    assert not (tmp_path / "pas-encore").exists()  # la lire ne crée rien
    # Une base toute neuve, que l'API n'a pas encore préparée : pas de demande non plus.
    neuve = tmp_path / "neuve.db"
    sqlite3.connect(neuve).close()
    monkeypatch.setenv("ATELIER_DB", str(neuve))
    assert dev.relance_demandee() is False
