"""Ce que l'app dit d'elle-même en tête de l'accueil : Blender introuvable, l'app qui ne fabrique plus.

Chaque bandeau : {id, texte, actions}. Celui de Blender suit le dernier test gardé de son chemin enregistré
(`derniers_tests`) : lire le menu ne lance jamais Blender. Celui du worker est son état même (`workers.etat`).
"""

from __future__ import annotations

import sqlite3

from api.services import derniers_tests, outils, workers

SANS_BLENDER = "Blender est introuvable : rien ne peut être fabriqué"
REGLER = {"texte": "Régler", "vers": "/reglages"}


def blender_introuvable(conn: sqlite3.Connection, cfg: dict) -> bool:
    """Le dernier test du chemin enregistré de Blender dit « Introuvable ». Tant que ce chemin n'a pas été testé
    (l'app démarre) : il ne mène à aucun fichier ni à aucune commande."""
    test = derniers_tests.lire(conn, cfg, "blender")
    if test is not None:
        return test["etat"] == outils.INTROUVABLE
    return not outils.blender_disponible(cfg)


def lister(conn: sqlite3.Connection, cfg: dict) -> list[dict]:
    bandeaux = []
    if blender_introuvable(conn, cfg):
        bandeaux.append(
            {
                "id": "blender_introuvable",
                "texte": SANS_BLENDER,
                "actions": [dict(REGLER)],
            }
        )
    worker = workers.etat(conn)
    if worker["texte"]:
        bandeaux.append(
            {
                "id": "ne_fabrique_plus",
                "texte": worker["texte"],
                "actions": worker["actions"],
            }
        )
    return bandeaux
