"""Le format des refus : ce que l'API répond quand une valeur envoyée ne suit pas sa règle.

Un refus porte `erreur`, une phrase en français qui dit ce qui ne va pas, et, quand il vient d'un ou plusieurs champs,
`champs` : un objet dont chaque clé est le chemin du champ dans la requête, avec des points pour un champ imbriqué
(« nom », « palette », « services.meshy.credits_mensuels »), et chaque valeur la phrase à afficher sous ce champ ;
`detail` reste nul, comme pour toute erreur de l'API. Jamais « Valeurs invalides ».

Deux sources :
- un service qui refuse une valeur lève `Refus` (« Donne un nom au projet », « Ce nom est déjà pris ») ;
- les règles des modèles de l'API (longueur, bornes, type, champ manquant) se traduisent ici, une à une, avec leur
  valeur limite (« 120 caractères au plus », « Un nombre entre 0 et 1 000 000 », « Indique un nombre »). Un champ peut
  dire sa règle avec ses mots (`phrases`, dans `Field(json_schema_extra=…)`) : « La palette compte 8 couleurs au moins
  (5 aujourd'hui) » ; les valeurs viennent de la règle elle-même.

Sans fastapi : le gestionnaire commun (api/main.py) appelle `corps_du_refus` avec le modèle du corps de la route.
"""

from __future__ import annotations

import types
import typing
from typing import Any

from annotated_types import Ge, Gt, Le, Lt
from pydantic import BaseModel
from pydantic.fields import FieldInfo

# L'espace des milliers, comme l'interface l'écrit (Intl.NumberFormat("fr-FR")) : « 1 000 000 ».
ESPACE_FINE = " "
# Les règles de type : la valeur envoyée n'est pas un nombre, un texte, un oui ou non…
_PAS_UN_NOMBRE = {
    "int_parsing",
    "int_type",
    "float_parsing",
    "float_type",
    "decimal_parsing",
    "decimal_type",
    "finite_number",
}
_BORNES = {"greater_than", "greater_than_equal", "less_than", "less_than_equal"}


class Refus(Exception):
    """Une valeur refusée par un service : `champs` dit, sous chaque champ en cause, la phrase à afficher ; le message
    est la phrase qui dit ce qui ne va pas (par défaut, celle du champ quand il est seul). `code` : 422 pour une
    valeur hors règle, 409 pour une valeur qui se heurte à ce qui existe déjà (un nom pris)."""

    def __init__(self, champs: dict[str, str], erreur: str | None = None, code: int = 422) -> None:
        self.champs = dict(champs)
        self.code = code
        super().__init__(erreur or resume(self.champs))


def phrases(**par_regle: str) -> dict[str, Any]:
    """Pour `Field(json_schema_extra=phrases(…))` : la phrase d'un champ pour une règle (le type d'erreur de pydantic :
    « too_short », « string_pattern_mismatch »…), à la place de la phrase commune. Elle peut citer les valeurs de la
    règle : « La palette compte {min_length} couleurs au moins ({actual_length} aujourd'hui) »."""
    return {"phrases": par_regle}


def nombre(valeur: float) -> str:
    """Un nombre comme l'écran l'écrit : « 1 000 000 », « 0,5 », « 10 000 »."""
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    if isinstance(valeur, int):
        return f"{valeur:,}".replace(",", ESPACE_FINE)
    entier, _, decimales = f"{valeur}".partition(".")
    return f"{int(entier):,}".replace(",", ESPACE_FINE) + ("," + decimales if decimales else "")


def resume(champs: dict[str, str]) -> str:
    """La phrase d'un refus qui vient de champs : celle du champ quand il est seul, sinon leur nombre."""
    if len(champs) == 1:
        return next(iter(champs.values()))
    return f"{len(champs)} valeurs ne suivent pas leur règle : chacune la dit sous son champ"


def _modele(annotation: Any) -> type[BaseModel] | None:
    """Le modèle d'une annotation (« ServicesIn », « ServicesIn | None ») ; None pour un type simple."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        for membre in typing.get_args(annotation):
            if (trouve := _modele(membre)) is not None:
                return trouve
    return None


def _champ(modele: type[BaseModel] | None, chemin: tuple) -> FieldInfo | None:
    """La règle du champ au bout du chemin, en descendant les modèles imbriqués ; None si le chemin en sort. Un
    élément de liste ou de dictionnaire (« palette.ocre », « notes.3 ») suit la règle de son champ.
    """
    info: FieldInfo | None = None
    for morceau in chemin:
        if modele is None:
            break
        info = modele.model_fields.get(str(morceau))
        if info is None:
            return None
        modele = _modele(info.annotation)
    return info


def _bornes(info: FieldInfo | None, ctx: dict) -> dict[str, float]:
    """Les bornes d'un nombre : toutes celles de sa règle (pydantic ne cite que celle qui manque), sinon celle-là."""
    bornes = {k: ctx[k] for k in ("ge", "gt", "le", "lt") if k in ctx}
    for m in info.metadata if info else []:
        for classe, cle in ((Ge, "ge"), (Gt, "gt"), (Le, "le"), (Lt, "lt")):
            if isinstance(m, classe):
                bornes[cle] = getattr(m, cle)
    return bornes


def phrase_des_bornes(bornes: dict[str, float]) -> str:
    """« Un nombre entre 0 et 1 000 000 », « Un nombre au-dessus de 0 », « Un nombre de 5 au plus »…"""
    bas = (
        ("ge", bornes["ge"]) if "ge" in bornes else ("gt", bornes["gt"]) if "gt" in bornes else None
    )
    haut = (
        ("le", bornes["le"]) if "le" in bornes else ("lt", bornes["lt"]) if "lt" in bornes else None
    )
    if bas and haut and bas[0] == "ge" and haut[0] == "le":
        return f"Un nombre entre {nombre(bas[1])} et {nombre(haut[1])}"
    morceaux = []
    if bas:
        morceaux.append(
            f"de {nombre(bas[1])} ou plus" if bas[0] == "ge" else f"au-dessus de {nombre(bas[1])}"
        )
    if haut:
        morceaux.append(
            f"de {nombre(haut[1])} au plus"
            if haut[0] == "le"
            else f"en dessous de {nombre(haut[1])}"
        )
    return "Un nombre " + " et ".join(morceaux) if morceaux else "Indique un nombre"


def phrase(erreur: dict, info: FieldInfo | None = None) -> str:
    """La phrase à afficher sous le champ d'une erreur de validation de pydantic ({type, loc, ctx}), avec la valeur
    limite de sa règle ; celle du champ (`phrases`) quand il en a une pour cette règle."""
    type_ = str(erreur.get("type") or "")
    ctx = dict(erreur.get("ctx") or {})
    if type_ in ("too_long", "too_short") and ctx.get("actual_length") is None:
        # pydantic ne compte pas toujours ce qu'il a reçu (un dictionnaire trop long) : on le compte.
        recu = erreur.get("input")
        ctx["actual_length"] = len(recu) if hasattr(recu, "__len__") else 0
    extra = info.json_schema_extra if info is not None else None
    propres = extra.get("phrases", {}) if isinstance(extra, dict) else {}
    if type_ in propres:
        valeurs = {k: nombre(v) if isinstance(v, (int, float)) else v for k, v in ctx.items()}
        return str(propres[type_]).format(**valeurs)
    if type_ in _PAS_UN_NOMBRE:
        return "Indique un nombre"
    if type_ == "int_from_float":
        return "Indique un nombre entier"
    if type_ in _BORNES:
        return phrase_des_bornes(_bornes(info, ctx))
    if type_ == "string_too_long":
        return f"{nombre(ctx.get('max_length', 0))} caractères au plus"
    if type_ == "string_too_short":
        n = int(ctx.get("min_length", 1))
        return "Ce champ ne peut pas rester vide" if n <= 1 else f"{nombre(n)} caractères au moins"
    if type_ == "too_long":
        return f"{nombre(ctx.get('max_length', 0))} au plus ({nombre(ctx.get('actual_length', 0))} aujourd'hui)"
    if type_ == "too_short":
        return f"{nombre(ctx.get('min_length', 0))} au moins ({nombre(ctx.get('actual_length', 0))} aujourd'hui)"
    if type_ == "missing":
        return "Ce champ est à remplir"
    if type_ in ("bool_parsing", "bool_type"):
        return "Indique oui ou non"
    if type_ in ("string_type", "string_unicode"):
        return "Indique un texte"
    if type_ in ("literal_error", "enum"):
        return "Choisis l'une des valeurs proposées"
    if type_ == "refus":
        return str(erreur.get("msg") or "Cette valeur n'est pas acceptée")
    return "Cette valeur n'est pas acceptée"


def _chemin(loc: tuple) -> tuple:
    """Le chemin du champ dans la requête : sans « body », « query » ni « path » devant."""
    return tuple(loc[1:]) if loc and loc[0] in ("body", "query", "path") else tuple(loc)


def champs_des_erreurs(
    erreurs: list[dict], modele: type[BaseModel] | None = None
) -> dict[str, str]:
    """{chemin pointé du champ : sa phrase} pour les erreurs de validation de pydantic ; la première erreur d'un champ
    compte. `modele` : le modèle du corps de la requête, qui donne la règle entière d'un champ (ses deux bornes) et
    ses phrases."""
    champs: dict[str, str] = {}
    for e in erreurs:
        chemin = _chemin(tuple(e.get("loc") or ()))
        if e.get("type") == "json_invalid" or not chemin:
            continue
        cle = ".".join(str(m) for m in chemin)
        # La règle entière d'un champ se lit dans le modèle du corps ; un paramètre d'adresse n'y est pas.
        info = _champ(modele, chemin) if e["loc"][0] == "body" else None
        champs.setdefault(cle, phrase(e, info))
    return champs


def corps_du_refus(erreurs: list[dict], modele: type[BaseModel] | None = None) -> dict:
    """Le corps d'une réponse de refus pour des erreurs de validation : {erreur, champs, detail}."""
    champs = champs_des_erreurs(erreurs, modele)
    if not champs:
        return {
            "erreur": "Ce qui a été envoyé ne se lit pas : recharge la page",
            "champs": {},
            "detail": None,
        }
    return {"erreur": resume(champs), "champs": champs, "detail": None}
