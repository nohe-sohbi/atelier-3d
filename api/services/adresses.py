"""Les adresses des pages de l'interface, telles que le serveur les écrit dans ses liens : notifications, boutons
(`vers`, `puis`, `revoir`), lignes de Projets, liens des travaux, frise des étapes de l'en-tête, recherche.

Une page de projet s'adresse avec les mots de l'app : /projets, /projets/12, /projets/12/validation,
/projets/12/fabrication?objet=3. Une seule table relie la clé interne d'une étape (« brief », « references »,
« generation », « revue », « essai », « jeu », qui ne changent pas) au mot de son adresse ; l'interface a la même
(web/src/adresses.ts), et y renvoie les anciennes adresses /lots/… Les routes de l'API (/api/lots/…) ne changent pas :
elles ne s'affichent nulle part.
"""

from __future__ import annotations

from urllib.parse import urlencode

PROJETS = "/projets"

# La clé interne d'une étape → le mot de son adresse. Une règle, à cet endroit seulement.
MOTS_DES_ETAPES = {
    "brief": "objets",
    "references": "look",
    "generation": "fabrication",
    "revue": "validation",
    "essai": "essai",
    "jeu": "jeu",
}


def projet(lot_id: int, etape: str | None = None, **parametres: object) -> str:
    """L'adresse d'une page de projet : le projet seul (/projets/12, ouvert à son étape), ou l'une de ses étapes,
    par sa clé interne (/projets/12/validation pour « revue ») ; les paramètres non nuls suivent
    (/projets/12/fabrication?objet=3)."""
    adresse = f"{PROJETS}/{lot_id}"
    if etape is not None:
        adresse += f"/{MOTS_DES_ETAPES[etape]}"
    gardes = {cle: valeur for cle, valeur in parametres.items() if valeur is not None}
    return f"{adresse}?{urlencode(gardes)}" if gardes else adresse
