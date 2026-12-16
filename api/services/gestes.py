"""Un geste qui ne laisse pas d'état à relire (« Dupliquer le projet ») se reconnaît à la clé tirée au clic.

L'écran tire une clé à chaque clic et l'envoie avec le geste (en-tête Idempotency-Key) ; l'app garde quelques minutes
la clé et ce que le geste a rendu (table `gestes`), et un second envoi du même clic (un double clic, un envoi répété
par le navigateur) rend la même chose au lieu de refaire le geste. La clé se lit et s'écrit dans la transaction du
geste : deux envois au même instant ne font le geste qu'une fois. Sans clé (un écran d'avant), le geste se fait à
chaque envoi. Une clé plus longue que `CLE_MAX` est refusée sous son en-tête, jamais coupée : deux clés qui partagent
leurs premiers caractères ne passent pas pour le même clic.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta

from api import db
from api.services import refus

GARDEE_MIN = (
    10  # une clé sert à reconnaître un double clic, pas à rejouer un geste des heures plus tard
)
CLE_MAX = 200
EN_TETE = "Idempotency-Key"


def _cle(cle: str) -> str:
    """La clé telle qu'envoyée, jamais coupée ; plus longue que CLE_MAX, elle est refusée sous son en-tête."""
    if len(cle) > CLE_MAX:
        raise refus.Refus(
            {EN_TETE: f"{refus.nombre(CLE_MAX)} caractères au plus"},
            f"La clé du clic compte {refus.nombre(CLE_MAX)} caractères au plus",
        )
    return cle


def deja_fait(conn: sqlite3.Connection, cle: str | None, geste: str) -> dict | None:
    """Dans la transaction du geste : ce que ce clic a déjà rendu, ou None (pas de clé, ou un nouveau clic). Les clés
    de plus de quelques minutes s'oublient."""
    if not cle:
        return None
    cle = _cle(cle)
    limite = datetime.now(UTC) - timedelta(minutes=GARDEE_MIN)
    conn.execute(
        "DELETE FROM gestes WHERE cree_le < ?",
        (limite.replace(microsecond=0).isoformat().replace("+00:00", "Z"),),
    )
    r = db.une(conn, "SELECT reponse FROM gestes WHERE cle = ? AND geste = ?", (cle, geste))
    return json.loads(r["reponse"]) if r else None


def noter(conn: sqlite3.Connection, cle: str | None, geste: str, reponse: dict) -> None:
    """Dans la transaction du geste : ce que ce clic a rendu, gardé avec sa clé."""
    if cle:
        conn.execute(
            "INSERT INTO gestes(cle, geste, reponse, cree_le) VALUES (?, ?, ?, ?)",
            (_cle(cle), geste, json.dumps(reponse, ensure_ascii=False), db.maintenant()),
        )
