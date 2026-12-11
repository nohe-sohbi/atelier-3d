"""La façon de fabriquer un objet : par IA (Meshy) ou par script (Blender), dite avec son prix.

- « Par IA · 42 crédits » : les 4 images du Look, puis l'objet 3D, au tarif de l'adaptateur Meshy (jamais en dur).
- « Par script · gratuit » : un script (generators/) sait construire ce type d'objet ; Blender dessine ses versions et
  le construit, sans crédit. « Un script existe pour lui » : un script pour le type de l'objet lui-même ; celui d'une de
  ses pièces ne suffit pas.

L'app ne sait fabriquer que de ces deux façons : un objet « mixte » ou « cc0 » (des données d'avant) doit en prendre
une, par un geste de l'utilisateur, puisque changer de façon change le prix.
"""

from __future__ import annotations

from api.adapters import get_meshy
from api.adapters.meshy.base import IMAGES_REFERENCE_PAR_OBJET
from api.services import generateurs_registre as registre
from api.services.routage import GENERATEUR_IA, VOIES_PAS_CONSTRUITES

IA, SCRIPT = "ia", "code"
FACONS = (IA, SCRIPT)


def _credits(n: int) -> str:
    return "gratuit" if not n else f"{n} crédit{'s' if n > 1 else ''}"


def prix_ia(cfg: dict) -> tuple[int, int]:
    """Ce que coûte un objet fait par IA, au tarif de Meshy : ses 4 images du Look, puis l'objet 3D."""
    meshy = get_meshy(cfg)
    return meshy.credits_image * IMAGES_REFERENCE_PAR_OBJET, meshy.credits_3d


def texte(voie: str, cfg: dict) -> str | None:
    """« Par IA · 42 crédits », « Par script · gratuit » ; None pour une voie qui n'est pas une façon de fabriquer."""
    if voie == IA:
        return f"Par IA · {_credits(sum(prix_ia(cfg)))}"
    if voie == SCRIPT:
        return "Par script · gratuit"
    return None


def script_pour(o: dict, generateurs: dict | None = None) -> str | None:
    """Le script qui sait construire cet objet : celui de son type à lui, ou None."""
    return registre.trouver_pour_type(
        str(o.get("type_objet") or o.get("nom") or ""), generateurs
    )


def generateur_de(o: dict, voie: str, generateurs: dict | None = None) -> str | None:
    """Ce qui fabrique l'objet de cette façon : Meshy par IA, son script par script (None s'il n'en a pas)."""
    return GENERATEUR_IA if voie == IA else script_pour(o, generateurs)


def a_choisir(o: dict) -> bool:
    """L'objet porte une voie que l'app ne sait pas fabriquer : il lui faut l'une des deux façons."""
    return o["voie"] in VOIES_PAS_CONSTRUITES
