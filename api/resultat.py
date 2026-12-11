"""Forme commune du résultat d'un test de connexion ou d'outil (écran Réglages).

Module sans dépendance : importable par dev.py avant que tout soit installé.
"""

from __future__ import annotations

# Ce que répond le test d'un service en mode simulé : rien n'est relié, le test n'a ni réussi ni raté.
SIMULE = "Simulé · rien n'est relié"


def resultat_test(
    ok: bool | None, etat: str, message: str, details: dict | None = None
) -> dict:
    """{"ok", "etat", "message", "details"}. `etat` : Connecté, Trouvé, Joignable, Introuvable, Erreur, ou
    « Simulé · rien n'est relié » ; `ok` vaut alors None : la pastille reste grise, ni verte ni rouge.
    """
    return {"ok": ok, "etat": etat, "message": message, "details": details or {}}


def resultat_simule(message: str, details: dict | None = None) -> dict:
    """Le test d'un service simulé : il dit ce qui est simulé, jamais « Connecté »."""
    return resultat_test(None, SIMULE, message, details)
