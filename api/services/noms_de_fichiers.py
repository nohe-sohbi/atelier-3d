"""Le nom de fichier qu'un nom de projet donne : « Port de pêche » → « port-de-peche », pour le dossier et le .zip
de son pack. Sans dépendance : la migration 22 s'en sert pour le .zip d'un pack d'avant, et une base s'ouvre même là
où le code de la fabrication (`pipeline`) ne s'importe pas.
"""

from __future__ import annotations

import re
import unicodedata


def nom_de_dossier(nom: str) -> str:
    """« Port de pêche » → « port-de-peche » : minuscules, sans accents, mots reliés par des tirets ; « pack » sinon."""
    ascii_ = unicodedata.normalize("NFKD", nom or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-") or "pack"
