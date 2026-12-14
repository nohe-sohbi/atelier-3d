"""024, la suite en Python de 024_mots_d_aujourdhui_rejoues.sql : la règle de la 022, rejouée telle quelle.

Une base qui a reçu une version antérieure de la 022, essayée avant d'être fusionnée, a la version 22 consignée :
`db.appliquer_migrations` choisit par numéro et ne la lui rejouerait jamais. La 024 appelle la part en Python de la 022
d'aujourd'hui (`migrer`), sans la copier : les noms que Claude simulé donnait, les échecs dits en clair et le journal
des travaux y suivent la règle d'aujourd'hui. Sur une base neuve ou passée par la 22 d'aujourd'hui, elle ne change
rien : rejouée, la 022 ne change rien.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from api import db

# La 022, à côté : sa part en Python passe comme `api/db.py` la fait passer après son .sql.
LA_022 = Path(__file__).with_name("022_mots_d_aujourdhui.sql")


def migrer(conn: sqlite3.Connection) -> None:
    db._executer_suite_en_python(conn, LA_022)
