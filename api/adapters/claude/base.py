"""Interface API Claude : liste du brief (JSON structuré) et avis de l'IA sur les rendus d'un objet.

L'usage renvoyé : {"tokens_entree": int, "tokens_sortie": int, "modele": str}.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

# L'avis sur les rendus d'un objet : ce qui va, ce qui cloche, s'il vaut mieux le garder, et une phrase qui résume.
SCHEMA_AVIS: dict = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "va": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Ce qui va bien, une phrase courte et concrète par point",
        },
        "cloche": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Ce qui cloche, une phrase courte et concrète par point",
        },
        "garder": {
            "type": "boolean",
            "description": "Vrai s'il vaut mieux garder l'objet tel quel",
        },
        "phrase": {"type": "string", "description": "Une phrase qui résume l'avis"},
    },
    "required": ["va", "cloche", "garder", "phrase"],
}
AVIS_MAX_TOKENS = (
    4000  # la réponse d'un avis au plus long (réflexion comprise) : ce que le prix au plus compte
)


class ReponseIllisible(RuntimeError):
    """Claude a répondu, et l'appel se paie, mais sa réponse ne se lit pas : refus, réponse coupée, JSON invalide.
    `usage` : ce que l'appel a consommé, pour l'enregistrer quand même."""

    def __init__(self, message: str, usage: dict | None = None) -> None:
        super().__init__(message)
        self.usage = usage or {}


class Claude(ABC):
    mode: str = ""
    modele: str = ""

    @abstractmethod
    def tester_connexion(self) -> dict:
        """{"ok", "etat": "Connecté|Erreur", "message", "details": {"modeles": [...]}}"""

    @abstractmethod
    def completer_json(self, system: str, user: str, schema: dict) -> tuple[dict, dict]:
        """Réponse JSON conforme au schéma + usage."""

    @abstractmethod
    def avis_rendus(self, images: list[str | Path], contexte: str) -> tuple[dict, dict]:
        """Avis sur les rendus d'un objet, conforme à SCHEMA_AVIS ({"va", "cloche", "garder", "phrase"}) + usage.
        ReponseIllisible (avec son usage) quand Claude répond sans avis lisible."""
