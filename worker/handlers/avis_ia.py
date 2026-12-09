"""Avis de l'IA sur les 5 vues d'une fabrication (Claude, simulé par défaut), demandé depuis la Validation."""

from __future__ import annotations

from api.services import avis

TYPE = avis.TYPE_TACHE


def run(tache: dict, ctx) -> dict:
    ctx.progression(10, "les 5 vues partent à Claude")
    resultat = avis.executer(
        ctx.db, ctx.claude, tache["params"], tache_id=tache["id"], cfg=ctx.config
    )
    ctx.progression(100, "avis reçu")
    return resultat
