"""024, la suite en Python de 024_mots_d_aujourdhui_rejoues.sql : une base qui a reçu une 22 d'essai finit comme une
base passée par la 22 d'aujourd'hui.

La 022 a été poussée dans des versions antérieures avant d'être celle d'aujourd'hui (450aed9 et 2062fa9, b0165dc,
7fe31a1, b441965). Une base qui en a reçu une a la version 22 consignée : `db.appliquer_migrations` choisit par numéro
et ne la lui rejouerait jamais. La 024 :

1. défait ce que le .sql des 22 d'essai de 450aed9, 2062fa9 et b0165dc écrivait et que la 22 d'aujourd'hui ne
   reconnaît pas. Le titre du journal d'un travail, « Tâche « Images du look (Meshy) » créée », redevient celui de
   l'app d'avant, « Tâche references_images créée », que la 22 d'aujourd'hui dit à son tour « Images du look (Meshy) :
   créé » (avec ses états, `ETATS_D_AVANT`, et « en échec après 3 relances » tel quel ; un travail de test, que l'essai
   nommait « Tâche de test », se dit comme aujourd'hui). La création « Elle attend son tour. » et la reprise « Elle
   était en cours quand l'app s'est arrêtée ; elle repart du début. » se disent comme aujourd'hui ;
2. puis appelle la part en Python de la 022 d'aujourd'hui (`migrer`), telle quelle, sans la copier : les noms que
   Claude simulé donnait, les échecs dits en clair, le journal des travaux.

UPDATE seulement. Rejouée, ou sur une base neuve ou passée par la 22 d'aujourd'hui, elle ne change rien : aucun texte
n'y a plus la forme d'une 22 d'essai, et la 022 rejouée ne change rien.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from api import db
from api.services import taches

# La 022 d'aujourd'hui, à côté : sa part en Python passe comme `api/db.py` la fait passer après son .sql.
LA_022 = Path(__file__).with_name("022_mots_d_aujourdhui.sql")

# Ce que le .sql des 22 d'essai écrivait à la place du type d'un travail, dans le titre de son journal : « Tâche
# « Images du look (Meshy) » créée » pour « Tâche references_images créée ». Une copie de ce qu'il a écrit, figée.
TYPES_D_ESSAI = {
    "Proposition de la liste par Claude": "proposer_liste",
    "Planche de style (images Meshy)": "planche_style",
    "Fabrication par script (Blender)": "fabriquer_code",
    "Images du look (Meshy)": "references_images",
    "Versions du look (Blender)": "references_variantes",
    "Objet 3D par IA (Meshy)": "generer_ia",
    "Finition d'un objet fait par IA (Blender)": "finir_ia",
    "Avis de l'IA (Claude)": "avis_ia",
    "Préparation du pack": "preparer_pack",
    "Tâche de test (échoue exprès)": "echec",
    "Tâche de test (attend)": "attendre",
}
TITRE_D_ESSAI = re.compile(
    "Tâche « (" + "|".join(map(re.escape, TYPES_D_ESSAI)) + ") » (.*)", re.DOTALL
)
# Ce qu'il écrivait à la création et à la reprise d'un travail.
CREATION_D_ESSAI = "Elle attend son tour."
REPRISE_D_ESSAI = "Elle était en cours quand l'app s'est arrêtée ; elle repart du début."


def migrer(conn: sqlite3.Connection) -> None:
    _defaire_les_22_d_essai(conn)
    db.executer_suite_en_python(conn, LA_022)


def _defaire_les_22_d_essai(conn: sqlite3.Connection) -> None:
    for e in conn.execute(
        "SELECT id, titre FROM evenements WHERE substr(titre, 1, 8) = 'Tâche « '"
    ).fetchall():
        if m := TITRE_D_ESSAI.fullmatch(e["titre"]):
            conn.execute(
                "UPDATE evenements SET titre = ? WHERE id = ?",
                (f"Tâche {TYPES_D_ESSAI[m[1]]} {m[2]}", e["id"]),
            )
    conn.execute(
        "UPDATE evenements SET texte = ? WHERE type = 'tache_creee' AND texte = ?",
        (taches.EN_ATTENTE_DE_SON_TOUR, CREATION_D_ESSAI),
    )
    conn.execute(
        "UPDATE evenements SET texte = ? WHERE type = 'tache_reprise' AND texte = ?",
        (taches.REPART_DU_DEBUT, REPRISE_D_ESSAI),
    )
