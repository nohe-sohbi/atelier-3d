"""Les messages qui nomment un objet s'accordent avec lui : « Amphore gardée dans « Port de pêche » », « Caisse
ferrée jetée ». Claude donne le genre de chaque nom avec la liste (`objets.genre_nom`, « f » ou « m ») ; quand il est
inconnu (objets d'avant, objets ajoutés à la main), le message se tourne sans accord : « « Amphore » : objet gardé ».

Les étiquettes d'état (« Gardé », « Jeté », « Retiré ») ne passent pas par ici : elles disent l'état de l'objet.
"""

from __future__ import annotations

GENRES = ("f", "m")


def genre(valeur: object) -> str | None:
    """« f » ou « m » d'après ce que Claude répond (« f », « féminin », « M »…) ; None s'il ne dit rien d'utile."""
    texte = str(valeur or "").strip().lower()[:1]
    return texte if texte in GENRES else None


def accorde(g: str | None, masculin: str, feminin: str) -> str:
    """Le mot accordé au genre du nom ; le masculin quand il est inconnu (le mot qualifie alors « objet »)."""
    return feminin if g == "f" else masculin


def dit(nom: str, g: str | None, masculin: str, feminin: str, suite: str = "") -> str:
    """« Amphore gardée dans « Port de pêche » » ; sans genre connu, « « Amphore » : objet gardé dans « Port de
    pêche » ». `suite` : la fin de la phrase, telle quelle (« dans « Port de pêche » »)."""
    if g in GENRES:
        return f"{nom} {accorde(g, masculin, feminin)}{suite}"
    return f"« {nom} » : objet {masculin}{suite}"
