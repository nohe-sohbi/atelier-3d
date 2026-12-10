"""Préparation du pack d'un projet pour le logiciel choisi (écran Jeu) : file « api », ou « blender » pour Unity et
Unreal."""

from __future__ import annotations

from api.services import pack

TYPE = pack.TYPE_TACHE


def run(tache: dict, ctx) -> dict:
    return pack.executer(
        ctx.db,
        ctx.config,
        tache["params"],
        tache_id=tache["id"],
        progression=ctx.progression,
        arret=ctx.arret_demande,
    )
