"""Essai (étape 5 d'un projet) : les objets gardés ensemble, le verdict de l'app sur l'ensemble, et l'acceptation
(« Récupérer pour mon jeu »), qui fait passer le projet à l'étape Jeu.

Le verdict ne dit que ce que l'app mesure sur les fichiers, comme celui de la Validation : la hauteur de chaque objet
face au personnage de 1,75 m et son contrôle « Dimensions », la pose au sol, les triangles du niveau le plus fin et
le contrôle « Polycount » (budgets du style). La palette et un budget de la scène ne sont pas mesurés : rien n'est
affiché à leur sujet (questions ouvertes, fiches/essai.md, R11 et R12).

L'essai accepté vaut pour les objets gardés à ce moment : revenir sur une décision à la Validation, ou changer les
objets du projet, l'efface (`lots.synchroniser_etat`, `lots.oublier_essai`), et le projet repasse par l'Essai avant le
Jeu. Un contrôle absent du rapport d'un objet n'est pas une mesure : sa raison ne s'affiche pas.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from api import db
from api.services import lots as lots_svc
from api.services import validation
from api.services.routage import VOIES_SANS_FABRICATION

PERSONNAGE_M = 1.75  # l'étalon de la scène, le même que celui de la Validation


class EssaiImpossible(RuntimeError):
    """« Récupérer pour mon jeu » ne s'applique pas à l'état du projet (409)."""


def _nombre(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _controle(controles: list[dict], nom: str) -> dict | None:
    return next((c for c in controles if c.get("nom") == nom), None)


def _garde(conn: sqlite3.Connection, o: dict) -> dict[str, Any]:
    """Un objet gardé : son fichier 3D, ses mesures et les contrôles qui servent au verdict d'ensemble."""
    essai = db.une(
        conn,
        "SELECT * FROM essais WHERE objet_id = ? AND etat = 'pret' ORDER BY numero DESC LIMIT 1",
        (o["id"],),
    )
    glb = validation.glb_essai(essai) if essai else None
    mesure = validation.mesurer(glb) if glb else None
    rapport = validation.rapport_essai(essai) if essai else {}
    return {
        "id": o["id"],
        "nom": o["nom"],
        "modele": f"/api/fichiers/essais/{essai['id']}/modele.glb" if glb else None,
        "hauteur_m": round(mesure["hauteur"], 4) if mesure else None,
        "triangles": mesure["triangles"] if mesure else None,
        "_mesure": mesure,
        "_controles": [c for c in rapport.get("controles", []) if isinstance(c, dict)],
    }


def verdict(gardes: list[dict]) -> dict:
    """« Ça tient bien ensemble » ou « À regarder avant de récupérer », avec ses raisons : les défauts d'abord, objet
    par objet, puis ce qui va bien."""
    if not gardes:
        return {"etat": "vide", "titre": "Aucun objet gardé", "raisons": []}
    pas_bien: list[dict] = []
    illisibles = [g for g in gardes if g["_mesure"] is None]
    lisibles = [g for g in gardes if g["_mesure"] is not None]
    for g in illisibles:
        pas_bien.append({"ok": False, "texte": f"Fichier 3D illisible : {g['nom']}"})

    # Une raison qui va bien ne s'affiche que si chaque objet a été contrôlé : un contrôle absent n'a rien mesuré.
    tailles_ok = all(_controle(g["_controles"], "Dimensions") for g in lisibles)
    for g in lisibles:
        c = _controle(g["_controles"], "Dimensions")
        if c is not None and not c.get("ok"):
            tailles_ok = False
            detail = f" ({c['detail']})" if c.get("detail") else ""
            pas_bien.append({"ok": False, "texte": f"{g['nom']} n'a pas la taille prévue{detail}"})

    au_sol = True
    for g in lisibles:
        pied = g["_mesure"]["pied"]
        if abs(pied) > validation.PRECISION_M:
            au_sol = False
            pas_bien.append(
                {
                    "ok": False,
                    "texte": (
                        f"{g['nom']} flotte à {validation.cm(pied)} au-dessus du sol"
                        if pied > 0
                        else f"{g['nom']} est enfoncé de {validation.cm(pied)} sous le sol"
                    ),
                }
            )

    legers = all(_controle(g["_controles"], "Polycount") for g in lisibles)
    for g in lisibles:
        c = _controle(g["_controles"], "Polycount")
        if c is not None and not c.get("ok"):
            legers = False
            detail = f" ({c['detail']})" if c.get("detail") else ""
            pas_bien.append(
                {"ok": False, "texte": f"{g['nom']} dépasse son budget de triangles{detail}"}
            )

    bien: list[dict] = []
    if lisibles and tailles_ok:
        hauteurs = ", ".join(
            f"{g['nom'].lower()} {validation.metre(g['_mesure']['hauteur'])} m" for g in lisibles
        )
        bien.append(
            {
                "ok": True,
                "texte": f"Proportions réalistes : {hauteurs}, personnage {validation.metre(PERSONNAGE_M)} m",
            }
        )
    if lisibles and au_sol:
        bien.append({"ok": True, "texte": "Rien ne flotte et rien ne se chevauche"})
    if lisibles and legers:
        total = sum(int(g["_mesure"]["triangles"]) for g in lisibles)
        n = len(lisibles)
        bien.append(
            {
                "ok": True,
                "texte": f"Assez léger : {_nombre(total)} triangles pour {n} objet{'s' if n > 1 else ''}, "
                f"chacun dans son budget",
            }
        )
    attention = bool(pas_bien)
    return {
        "etat": "attention" if attention else "ok",
        "titre": "À regarder avant de récupérer" if attention else "Ça tient bien ensemble",
        "raisons": pas_bien + bien,
    }


def _refus(objets: list[dict], gardes: list[dict]) -> str | None:
    """Pourquoi l'essai ne peut pas être accepté maintenant, ou None."""
    fab = [o for o in objets if not o["retire"] and o["voie"] not in VOIES_SANS_FABRICATION]
    restants = [o for o in fab if o["etape"] not in ("garde", "rejete")]
    if restants:
        n = len(restants)
        return f"Décide d'abord chaque objet à la Validation ({n} reste{'nt' if n > 1 else ''} à décider)."
    if not gardes:
        return "Aucun objet gardé : rien à essayer ni à récupérer"
    return None


def vue(conn: sqlite3.Connection, lot_id: int) -> dict:
    lot = lots_svc._ligne(conn, lot_id)
    objets = lots_svc.objets_du_lot(conn, lot_id)
    gardes = [
        _garde(conn, o)
        for o in objets
        if not o["retire"] and o["voie"] not in VOIES_SANS_FABRICATION and o["etape"] == "garde"
    ]
    refus = _refus(objets, gardes)
    return {
        "lot_id": lot_id,
        "objets": [{k: v for k, v in g.items() if not k.startswith("_")} for g in gardes],
        "verdict": verdict(gardes),
        "personnage_m": PERSONNAGE_M,
        "accepte": bool(lot.get("essai_fait")),
        "peut_accepter": refus is None,
        "refus": refus,
    }


def accepter(conn: sqlite3.Connection, lot_id: int) -> dict:
    """« Récupérer pour mon jeu » : l'essai est accepté, le projet passe à l'étape Jeu. Quel que soit le verdict : la
    décision est à l'utilisateur."""
    v = vue(conn, lot_id)
    if v["refus"]:
        raise EssaiImpossible(v["refus"])
    if not v["accepte"]:
        with db.transaction(conn):
            conn.execute("UPDATE lots SET essai_fait = 1 WHERE id = ?", (lot_id,))
    return vue(conn, lot_id)
