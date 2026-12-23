"""Chargement et validation d'un style (style/<code>/style.yaml).

C'est la seule source des seuils : budgets de triangles, tolérances, palette, matériaux,
dimensions réelles par type d'objet. Aucun code ne recopie ces valeurs en dur.

Ce module ne dépend pas de bpy : il tourne dans l'API, le worker, les tests et dans Blender. Le Python de Blender
n'a pas PyYAML : l'app y passe le style déjà lu, en JSON (`depuis_dict`), et `yaml` n'est importé que pour lire
ou écrire le fichier.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CHAMPS_OBLIGATOIRES = (
    "style",
    "theme",
    "version",
    "direction",
    "units",
    "conventions",
    "texel_density_px_per_m",
    "palette",
    "materiaux",
    "budgets_tris",
    "lod_ratios",
    "tolerances",
    "dimensions_m",
)
CATEGORIES = ("petit_prop", "prop_moyen", "grand_prop", "module_archi")
# Libellés d'écran des catégories de budget (la maquette) ; un style peut les redéfinir (`libelles_categories`).
LIBELLES_CATEGORIES = {
    "petit_prop": "Petit objet",
    "prop_moyen": "Objet moyen",
    "grand_prop": "Grand objet",
    "module_archi": "Module d'architecture",
}
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
# Le nombre de couleurs d'une palette : la règle du style.yaml, que le modèle de l'API reprend.
PALETTE_MIN, PALETTE_MAX = 8, 12
UN_NOMBRE_POSITIF = "Un nombre au-dessus de 0"


class StyleInvalide(ValueError):
    """Le style.yaml ne respecte pas le schéma. `champ` : la clé en cause, avec des points pour une clé imbriquée
    (« palette », « budgets_tris.petit_prop ») ; `phrase` : sa règle, en mots de l'écran, avec sa valeur. Les deux
    restent nuls quand le défaut ne vient pas d'un champ que l'écran règle."""

    def __init__(self, message: str, champ: str | None = None, phrase: str | None = None) -> None:
        super().__init__(message)
        self.champ = champ
        self.phrase = phrase


def phrase_palette(n: int) -> str:
    """« La palette compte 8 couleurs au moins (5 aujourd'hui) », ou « 12 couleurs au plus (14 aujourd'hui) »."""
    if n < PALETTE_MIN:
        return f"La palette compte {PALETTE_MIN} couleurs au moins ({n} aujourd'hui)"
    return f"La palette compte {PALETTE_MAX} couleurs au plus ({n} aujourd'hui)"


@dataclass
class Style:
    """Un style chargé et validé. `brut` garde le dictionnaire d'origine."""

    brut: dict[str, Any]
    chemin: Path | None = None
    _rgb: dict[str, tuple[float, float, float]] = field(default_factory=dict, repr=False)

    # --- identité -------------------------------------------------------
    @property
    def nom(self) -> str:
        return str(self.brut["style"])

    @property
    def theme(self) -> str:
        return str(self.brut["theme"])

    @property
    def version(self) -> int:
        return int(self.brut["version"])

    @property
    def direction(self) -> str:
        return str(self.brut["direction"])

    # --- valeurs numériques ----------------------------------------------
    @property
    def texel_density(self) -> float:
        return float(self.brut["texel_density_px_per_m"])

    @property
    def budgets_tris(self) -> dict[str, int]:
        return {k: int(v) for k, v in self.brut["budgets_tris"].items()}

    @property
    def textures_px(self) -> dict[str, int]:
        return {k: int(v) for k, v in self.brut.get("textures_px", {}).items()}

    @property
    def lod_ratios(self) -> list[float]:
        return [float(r) for r in self.brut["lod_ratios"]]

    @property
    def tolerances(self) -> dict[str, float]:
        return {k: float(v) for k, v in self.brut["tolerances"].items()}

    @property
    def usure(self) -> dict[str, float]:
        return {k: float(v) for k, v in self.brut.get("usure", {}).items()}

    @property
    def palette(self) -> dict[str, str]:
        return dict(self.brut["palette"])

    @property
    def materiaux(self) -> dict[str, dict[str, Any]]:
        return dict(self.brut["materiaux"])

    @property
    def dimensions_m(self) -> dict[str, list[float]]:
        return {k: [float(x) for x in v] for k, v in self.brut["dimensions_m"].items()}

    @property
    def conventions(self) -> dict[str, str]:
        return dict(self.brut["conventions"])

    @property
    def pivot(self) -> dict[str, str]:
        return dict(self.brut.get("pivot", {"defaut": "sol_centre"}))

    @property
    def prompts_reference(self) -> dict[str, str]:
        return dict(self.brut.get("prompts_reference", {}))

    @property
    def description(self) -> str:
        return str(self.brut.get("description", ""))

    @property
    def objets_planche(self) -> list[str]:
        """Les 6 objets génériques dessinés pour la planche de style ; sinon les premiers types connus."""
        objets = [str(o) for o in self.brut.get("objets_planche", [])]
        return objets or list(self.dimensions_m)[:6]

    @property
    def planche(self) -> list[str]:
        """Fichiers de la planche gardés à la validation (dans board/)."""
        return [p["fichier"] for p in self.planche_images]

    @property
    def planche_images(self) -> list[dict[str, Any]]:
        """Images gardées : [{fichier, objet, simule}]. Une entrée texte (premier format) n'a que le fichier."""
        out = []
        for p in self.brut.get("planche") or []:
            if isinstance(p, dict):
                out.append(
                    {
                        "fichier": str(p.get("fichier", "")),
                        "objet": str(p.get("objet", "")),
                        "simule": bool(p.get("simule", False)),
                    }
                )
            else:
                out.append({"fichier": str(p), "objet": "", "simule": False})
        return out

    def libelle_categorie(self, categorie: str) -> str:
        return str(
            self.brut.get("libelles_categories", {}).get(
                categorie, LIBELLES_CATEGORIES.get(categorie, categorie)
            )
        )

    # --- helpers ---------------------------------------------------------
    def budget(self, categorie: str) -> int:
        try:
            return self.budgets_tris[categorie]
        except KeyError as e:
            raise StyleInvalide(f"catégorie inconnue dans budgets_tris : {categorie}") from e

    def texture_px(self, categorie: str) -> int:
        return self.textures_px.get(categorie, 1024)

    def dimensions(self, type_objet: str) -> list[float] | None:
        return self.dimensions_m.get(type_objet)

    def couleur_rgb(self, nom: str) -> tuple[float, float, float]:
        """Couleur de la palette en RGB linéaire 0-1 (approximation sRGB -> linéaire)."""
        if nom not in self._rgb:
            hexa = self.palette.get(nom)
            if hexa is None:
                raise StyleInvalide(f"couleur inconnue dans la palette : {nom}")
            srgb = tuple(int(hexa[i : i + 2], 16) / 255.0 for i in (1, 3, 5))
            self._rgb[nom] = tuple(
                c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb
            )
        return self._rgb[nom]

    def materiau(self, nom: str) -> dict[str, Any]:
        """Paramètres d'un matériau partagé, couleur résolue en RGB linéaire."""
        try:
            m = dict(self.materiaux[nom])
        except KeyError as e:
            raise StyleInvalide(f"matériau inconnu : {nom}") from e
        m["rgb"] = self.couleur_rgb(m["base"])
        return m

    def pivot_pour(self, categorie_objet: str | None) -> str:
        return self.pivot.get(categorie_objet or "", self.pivot.get("defaut", "sol_centre"))


def valider(brut: dict[str, Any]) -> None:
    """Lève StyleInvalide si le dictionnaire ne respecte pas le schéma."""
    if not isinstance(brut, dict):
        raise StyleInvalide("le style doit être un dictionnaire")
    manquants = [c for c in CHAMPS_OBLIGATOIRES if c not in brut]
    if manquants:
        raise StyleInvalide(f"champs manquants : {', '.join(manquants)}")
    if brut["units"] != "meters":
        raise StyleInvalide("units doit valoir 'meters' (1 unité = 1 m)")
    if brut["direction"] not in ("stylise", "semi_realiste"):
        raise StyleInvalide("direction doit valoir 'stylise' ou 'semi_realiste'")
    conv = brut["conventions"]
    if conv.get("haut") != "+Z" or conv.get("face_avant") != "-Y":
        raise StyleInvalide("conventions : haut doit être +Z et face_avant -Y")
    palette = brut["palette"]
    if not (PALETTE_MIN <= len(palette) <= PALETTE_MAX):
        raise StyleInvalide(
            f"la palette doit avoir {PALETTE_MIN} à {PALETTE_MAX} couleurs (ici {len(palette)})",
            "palette",
            phrase_palette(len(palette)),
        )
    for nom, hexa in palette.items():
        if not isinstance(hexa, str) or not _HEX.match(hexa):
            raise StyleInvalide(
                f"couleur {nom} : attendu '#RRGGBB', reçu {hexa!r}",
                f"palette.{nom}",
                "Une couleur s'écrit #RRGGBB, par exemple #8A6A45",
            )
    for nom, m in brut["materiaux"].items():
        if m.get("base") not in palette:
            # Une couleur retirée de la palette alors qu'un matériau la prend pour base : le refus se dit sous la
            # palette, avec les deux noms en mots de l'écran.
            raise StyleInvalide(
                f"matériau {nom} : base {m.get('base')!r} absente de la palette",
                "palette",
                f"La couleur « {str(m.get('base')).replace('_', ' ')} » sert au matériau "
                f"« {str(nom).replace('_', ' ')} » : garde-la dans la palette",
            )
        for champ in ("roughness", "metallic"):
            v = m.get(champ)
            if not isinstance(v, (int, float)) or not 0 <= v <= 1:
                raise StyleInvalide(
                    f"matériau {nom} : {champ} doit être entre 0 et 1",
                    f"materiaux.{nom}.{champ}",
                    "Un nombre entre 0 et 1",
                )
    for cat in CATEGORIES:
        if cat not in brut["budgets_tris"]:
            raise StyleInvalide(
                f"budgets_tris : catégorie manquante {cat}",
                f"budgets_tris.{cat}",
                "Indique un nombre",
            )
        if int(brut["budgets_tris"][cat]) <= 0:
            raise StyleInvalide(
                f"budgets_tris : {cat} doit être positif", f"budgets_tris.{cat}", UN_NOMBRE_POSITIF
            )
    ratios = brut["lod_ratios"]
    if len(ratios) != 3 or ratios[0] != 1.0 or any(ratios[i] <= ratios[i + 1] for i in range(2)):
        raise StyleInvalide("lod_ratios doit être [1.0, r1, r2] décroissant")
    tol = brut["tolerances"]
    for champ in ("dimensions_pct", "texel_pct", "symetrie_m", "lod_pct"):
        if champ not in tol:
            raise StyleInvalide(
                f"tolerances : {champ} manquant", f"tolerances.{champ}", "Indique un nombre"
            )
    for champ, v in tol.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            raise StyleInvalide(
                f"tolerances : {champ} doit être un nombre positif ou nul",
                f"tolerances.{champ}",
                "Un nombre de 0 ou plus",
            )
    for cat, px in (brut.get("textures_px") or {}).items():
        if isinstance(px, bool) or not isinstance(px, int) or px <= 0:
            raise StyleInvalide(
                f"textures_px : {cat} doit être un nombre entier de pixels positif",
                f"textures_px.{cat}",
                "Un nombre entier de pixels au-dessus de 0",
            )
    for t, dims in brut["dimensions_m"].items():
        if len(dims) != 3 or any(float(d) <= 0 for d in dims):
            raise StyleInvalide(
                f"dimensions_m.{t} : attendu [x, y, z] positifs",
                f"dimensions_m.{t}",
                "Trois nombres au-dessus de 0 : largeur, profondeur et hauteur en mètres",
            )
    if float(brut["texel_density_px_per_m"]) <= 0:
        raise StyleInvalide(
            "texel_density_px_per_m doit être positif", "texel_density_px_per_m", UN_NOMBRE_POSITIF
        )


def charger(chemin: str | Path) -> Style:
    """Charge et valide un style.yaml."""
    import yaml

    chemin = Path(chemin)
    with chemin.open("r", encoding="utf-8") as f:
        brut = yaml.safe_load(f)
    valider(brut)
    return Style(brut=brut, chemin=chemin)


def depuis_dict(brut: dict[str, Any]) -> Style:
    valider(brut)
    return Style(brut=brut)


def ecrire(brut: dict[str, Any], chemin: str | Path) -> Path:
    """Valide puis écrit un style.yaml (écriture atomique, clés dans l'ordre du dictionnaire)."""
    import yaml

    valider(brut)
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_suffix(".yaml.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        f.write(
            "# Moodboard exécutable : ce fichier est la seule source des couleurs, matériaux, budgets et tolérances.\n"
        )
        yaml.safe_dump(brut, f, allow_unicode=True, sort_keys=False)
    tmp.replace(chemin)
    return chemin
