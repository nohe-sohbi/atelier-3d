"""Ce que l'app dit d'elle-même en tête de l'accueil : un appareil du réseau qui demande l'accès (sur l'ordinateur
seulement), Blender introuvable ou qui ne répond pas, l'app qui ne fabrique plus.

Chaque bandeau : {id, texte, actions}. Celui de Blender suit le dernier test gardé de son chemin enregistré
(`derniers_tests`) : lire le menu ne lance jamais Blender. Celui du worker est son état même (`workers.etat`).
"""

from __future__ import annotations

import sqlite3

from api.services import appareils, derniers_tests, outils, workers

SANS_BLENDER = "Blender est introuvable : rien ne peut être fabriqué"
BLENDER_MUET = "Blender ne répond pas : rien ne peut être fabriqué"
REGLER = {"texte": "Régler", "vers": "/reglages"}
ERREUR = "Erreur"  # l'état d'un outil trouvé qui ne répond pas (api/services/outils.py)


def blender_introuvable(conn: sqlite3.Connection, cfg: dict) -> bool:
    """Le dernier test du chemin enregistré de Blender dit « Introuvable ». Tant que ce chemin n'a pas été testé
    (l'app démarre) : il ne mène à aucun fichier ni à aucune commande."""
    test = derniers_tests.lire(conn, cfg, "blender")
    if test is not None:
        return test["etat"] == outils.INTROUVABLE
    return not outils.blender_disponible(cfg)


def blender_muet(conn: sqlite3.Connection, cfg: dict) -> bool:
    """Le dernier test du chemin enregistré de Blender dit « Erreur » : il est là, mais il n'a pas répondu, ou sans
    version lisible. Rien ne se fabriquera davantage qu'avec un Blender introuvable."""
    test = derniers_tests.lire(conn, cfg, "blender")
    return test is not None and test["etat"] == ERREUR


def lister(conn: sqlite3.Connection, cfg: dict, sur_l_ordinateur: bool = True) -> list[dict]:
    """Les bandeaux de l'accueil. `sur_l_ordinateur` : l'appel vient de l'ordinateur où tourne l'app, le seul qui voit
    les demandes d'accès des appareils du réseau (« Un appareil demande l'accès », avec « Accepter » et « Refuser »).
    """
    bandeaux = appareils.bandeaux(conn) if sur_l_ordinateur else []
    if blender_introuvable(conn, cfg):
        bandeaux.append(
            {
                "id": "blender_introuvable",
                "texte": SANS_BLENDER,
                "actions": [dict(REGLER)],
            }
        )
    elif blender_muet(conn, cfg):
        bandeaux.append(
            {
                "id": "blender_muet",
                "texte": BLENDER_MUET,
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
