"""Rien n'est payé deux fois : un geste qui dépense, envoyé deux fois au même instant (un double clic, deux onglets,
le téléphone et l'ordinateur), ne part qu'une fois. Les gestes que les phrases ne jouent pas.

Les deux envois partent ensemble (une barrière), chacun dans son fil, par le client de l'API, comme deux onglets ; la
base attend un peu avant chaque instruction pendant les envois (un disque occupé), pour que les deux se croisent
dans l'app quel que soit l'instant où chacun y arrive.
"""

from __future__ import annotations

import sqlite3
import sys
import threading
import time

import pytest

from api import db
from api.adapters import get_meshy
from tests.api.test_derniers_tests import (
    _projet_en_echec_faute_de_blender,
    _regler,
    outils_factices,  # noqa: F401 - la fixture des outils
)
from tests.api.test_fabrication import _worker_tourne
from tests.api.test_validation import _projet

LENT_S = 0.005  # avant chaque instruction SQL, pendant les envois


@pytest.fixture
def en_meme_temps(monkeypatch):
    """Envoie `fois` fois la même requête au même instant ; renvoie les réponses (code, corps), dans l'ordre des
    fils. Une erreur que l'app n'a pas rattrapée est une réponse 500 avec son nom."""
    lent = threading.Event()
    vrai = sqlite3.connect

    def connect(*args, **kwargs):
        conn = vrai(*args, **kwargs)
        conn.set_trace_callback(lambda _instruction: lent.is_set() and time.sleep(LENT_S))
        return conn

    monkeypatch.setattr(sqlite3, "connect", connect)

    def envoyer(client, methode: str, chemin: str, fois: int = 2, **kwargs) -> list[tuple]:
        barriere = threading.Barrier(fois)
        reponses: list[tuple | None] = [None] * fois

        def un(i: int) -> None:
            barriere.wait(30)
            try:
                r = client.request(methode, chemin, **kwargs)
                reponses[i] = (r.status_code, r.json())
            # Le client de test relance l'erreur que l'app n'a pas rattrapée : elle compte comme une réponse 500.
            except Exception as e:  # noqa: BLE001
                reponses[i] = (500, f"{type(e).__name__}: {e}")

        fils = [threading.Thread(target=un, args=(i,), daemon=True) for i in range(fois)]
        intervalle = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)
        lent.set()
        try:
            for f in fils:
                f.start()
            for f in fils:
                f.join(60)
        finally:
            lent.clear()
            sys.setswitchinterval(intervalle)
        assert all(r is not None for r in reponses), reponses
        return reponses

    return envoyer


def _sans_erreur(reponses: list[tuple]) -> None:
    assert all(code < 500 for code, _ in reponses), reponses


def _compte(conn, sql: str, params: tuple = ()) -> int:
    return db.une(conn, sql, params)["n"]


def _images_commandees(cfg) -> int:
    taches = get_meshy(cfg).etat.charger().get("taches", {})
    return sum(1 for t in taches.values() if t["genre"] == "image")


# --- « Relancer les 2 travaux en échec » ------------------------------------------------------------------------


def test_relancer_les_travaux_en_echec_deux_fois_ne_refait_chaque_objet_qu_une_fois(
    client, conn, cfg, outils_factices, en_meme_temps  # noqa: F811 - la fixture importée
):
    _, ids = _projet_en_echec_faute_de_blender(client, conn, cfg, 2)
    _regler(client, blender=outils_factices.blender)

    reponses = en_meme_temps(client, "POST", "/api/reglages/relancer/blender")

    _sans_erreur(reponses)
    lancees = [t for code, corps in reponses if code == 200 for t in corps["taches"]]
    assert len(lancees) == 2  # une fabrication par objet, quel que soit l'envoi qui l'a faite
    for oid in ids:
        assert _compte(conn, "SELECT COUNT(*) AS n FROM essais WHERE objet_id = ?", (oid,)) == 2


# --- « Refaire par IA » ------------------------------------------------------------------------------------------


def test_refaire_par_ia_deux_fois_ne_prepare_qu_une_serie(
    client, conn, cfg, atelier, en_meme_temps
):
    lid, oid, _ = _projet(client, conn, atelier, voie="code")
    r = client.post(
        f"/api/lots/{lid}/objets/{oid}/decision", json={"decision": "jeter", "motif": "proportions"}
    )
    assert r.status_code == 200
    images = _images_commandees(cfg)

    reponses = en_meme_temps(
        client,
        "POST",
        f"/api/lots/{lid}/objets/{oid}/facon",
        json={"voie": "ia", "confirme": True, "prix": 42},
    )

    _sans_erreur(reponses)
    assert [code for code, _ in reponses].count(202) == 1, reponses
    series = "SELECT COUNT(*) AS n FROM taches WHERE objet_id = ? AND type = 'references_images'"
    assert _compte(conn, series, (oid,)) == 1
    _worker_tourne(cfg)
    assert _images_commandees(cfg) == images + 4
