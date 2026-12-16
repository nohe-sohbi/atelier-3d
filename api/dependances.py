"""Dépendances FastAPI : connexion SQLite par requête, config relue à chaque requête, et d'où vient l'appel."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request

from api import config as cfgmod
from api import db


def get_db() -> Iterator[sqlite3.Connection]:
    conn = db.connexion()
    try:
        yield conn
    finally:
        conn.close()


def get_config() -> dict:
    return cfgmod.charger()


def get_appareil(request: Request) -> dict | None:
    """D'où vient l'appel (api/acces.py) : None pour l'ordinateur où tourne l'app, sinon l'appareil du réseau."""
    return getattr(request.state, "appareil", None)


Db = Annotated[sqlite3.Connection, Depends(get_db)]
Config = Annotated[dict, Depends(get_config)]
Appareil = Annotated[dict | None, Depends(get_appareil)]
