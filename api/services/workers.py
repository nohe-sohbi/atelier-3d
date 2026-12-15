"""Battement du worker : il note qu'il tourne toutes les quelques secondes ; l'API sait dire s'il est arrêté.

Sans ce battement, une tâche « en attente » ne dit pas si le worker est simplement occupé ou s'il ne tourne pas.

Quand le worker ne tourne pas et que des travaux attendent, ou étaient en cours quand il s'est arrêté, l'état dit
« L'app ne fabrique plus » avec « Relancer » (l'accueil, la Fabrication et Réglages le montrent tel quel). Un travail
resté « en cours » sans worker ne finira pas seul : il repart au démarrage du worker (`taches.reprendre_apres_coupure`).
« Relancer » enregistre une demande : le lanceur
(dev.py) la lit dans la boucle où il surveille ses processus et relance le worker ; l'API lancée seule
(`python -m api`) le relance elle-même. Qui relance est dit par celui qui lance l'API (`ATELIER_RELANCE`).
"""

from __future__ import annotations

import atexit
import os
import sqlite3
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta

from api import chemins, db

BATTEMENT_S = 5.0
PERIME_S = 30
NE_FABRIQUE_PLUS = "L'app ne fabrique plus"
RELANCER = {"texte": "Relancer", "post": "/api/worker/relancer"}
# Qui relance le worker quand il s'arrête. « lanceur » : dev.py, qui lit les demandes ; « api » : l'API lancée seule,
# qui le lance elle-même. Sans cette variable (l'API montée dans un autre programme), la demande est gardée pour
# qui la lira.
QUI_RELANCE = "ATELIER_RELANCE"
LANCEUR, API = "lanceur", "api"
# Le worker que cette API a lancé elle-même (mode « api ») ; un seul à la fois.
_lance: subprocess.Popen | None = None
_verrou_lance = threading.Lock()


def battre(conn: sqlite3.Connection, verrou: str, hote: str = "", pid: int | None = None) -> None:
    maintenant = db.maintenant()
    conn.execute(
        """INSERT INTO workers(verrou, hote, pid, demarre_le, battu_le) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(verrou) DO UPDATE SET battu_le = excluded.battu_le, arrete_le = NULL""",
        (verrou, hote, pid, maintenant, maintenant),
    )


def arreter(conn: sqlite3.Connection, verrou: str) -> None:
    conn.execute("UPDATE workers SET arrete_le = ? WHERE verrou = ?", (db.maintenant(), verrou))


def etat(conn: sqlite3.Connection) -> dict:
    """{"actif", "battu_le", "demarre_le", "en_cours", "en_attente", "texte", "actions"} : le worker le plus récent
    et la file. `texte` : « L'app ne fabrique plus » quand le worker ne tourne pas et qu'un travail attend ou était
    en cours (le worker arrêté en plein travail), avec « Relancer » dans `actions` ; None dès qu'elle refabrique ou
    que rien n'attend."""
    w = db.une(conn, "SELECT * FROM workers ORDER BY battu_le DESC LIMIT 1")
    limite = (
        (datetime.now(UTC) - timedelta(seconds=PERIME_S))
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    actif = bool(w and w["arrete_le"] is None and w["battu_le"] >= limite)
    # Un travail qui attend le plafond Meshy n'attend pas le travail de fond : il ne fait pas dire « L'app ne fabrique
    # plus ».
    files = db.une(
        conn,
        """SELECT COUNT(CASE WHEN etat = 'en_cours' THEN 1 END) AS en_cours,
                  COUNT(CASE WHEN etat = 'en_attente' AND attend_plafond IS NULL THEN 1 END) AS en_attente
             FROM taches""",
    )
    ne_fabrique_plus = not actif and (int(files["en_attente"]) > 0 or int(files["en_cours"]) > 0)
    return {
        "actif": actif,
        "battu_le": w["battu_le"] if w else None,
        "demarre_le": w["demarre_le"] if w else None,
        "arrete_le": w["arrete_le"] if w else None,
        "en_cours": int(files["en_cours"]),
        "en_attente": int(files["en_attente"]),
        "texte": NE_FABRIQUE_PLUS if ne_fabrique_plus else None,
        "actions": [dict(RELANCER)] if ne_fabrique_plus else [],
    }


# --- « Relancer » -------------------------------------------------------------------------------------------------


def demander_relance(conn: sqlite3.Connection) -> dict:
    """« Relancer » : la demande est enregistrée (une seule en attente à la fois), et l'API lancée seule relance
    elle-même le worker. Renvoie l'état du worker."""
    with db.transaction(conn):
        if db.une(conn, "SELECT id FROM relances_worker WHERE lue_le IS NULL LIMIT 1") is None:
            db.inserer(conn, "relances_worker", {"demandee_le": db.maintenant()})
    if os.environ.get(QUI_RELANCE) == API:
        _lancer_le_worker(conn)
        prendre_relance(conn)
    return etat(conn)


def prendre_relance(conn: sqlite3.Connection) -> bool:
    """Le lanceur lit la demande : vrai s'il y en avait une, qui est alors marquée lue. Sans demande, rien n'est
    écrit : le lanceur la cherche à chaque tour de sa boucle."""
    if db.une(conn, "SELECT id FROM relances_worker WHERE lue_le IS NULL LIMIT 1") is None:
        return False
    with db.transaction(conn):
        lues = conn.execute(
            "UPDATE relances_worker SET lue_le = ? WHERE lue_le IS NULL",
            (db.maintenant(),),
        ).rowcount
    return lues > 0


def _lancer_le_worker(conn: sqlite3.Connection) -> bool:
    """L'API lancée seule : `python -m worker` démarre à côté d'elle (dans son groupe de processus : Ctrl+C les
    arrête ensemble), sauf si un worker tourne déjà ou si celui qu'elle a lancé vit encore.
    """
    global _lance
    with _verrou_lance:
        if etat(conn)["actif"] or (_lance is not None and _lance.poll() is None):
            return False
        if _lance is None:
            atexit.register(_arreter_le_worker_lance)
        _lance = subprocess.Popen([sys.executable, "-m", "worker"], cwd=chemins.racine())
    return True


def _arreter_le_worker_lance() -> None:
    """À la fin de l'API : le worker qu'elle a lancé s'arrête avec elle."""
    if _lance is not None and _lance.poll() is None:
        _lance.terminate()
