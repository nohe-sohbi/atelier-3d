"""Essai (étape 5 d'un projet) : les objets gardés ensemble, le verdict de l'app sur l'ensemble, et l'acceptation
(« Récupérer pour mon jeu »), qui fait passer le projet à l'étape Jeu.

Le verdict ne dit que ce que l'app mesure sur les fichiers, comme celui de la Validation : la hauteur de chaque objet
face au personnage de 1,75 m et son contrôle « Dimensions », la pose au sol, les triangles du niveau le plus fin et
le contrôle « Polycount » (chaque objet dans son propre budget : pas de budget pour toute la scène, R12), et les
couleurs de la surface de chaque objet face à la palette du style, aux tolérances du style (R11).

L'essai accepté vaut pour les objets gardés à ce moment : revenir sur une décision à la Validation, ou changer les
objets du projet, l'efface (`lots.synchroniser_etat`, `lots.oublier_essai`), et le projet repasse par l'Essai avant le
Jeu. Un contrôle absent du rapport d'un objet n'est pas une mesure : sa raison ne s'affiche pas.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

import yaml

from api import db
from api.services import lots as lots_svc
from api.services import palette, style_yaml, styles, validation
from api.services.routage import VOIES_SANS_FABRICATION

log = logging.getLogger("api.essai")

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
        "_couleurs": palette.couleurs_de_surface(glb) if mesure else None,
        "_controles": [c for c in rapport.get("controles", []) if isinstance(c, dict)],
    }


def _style(conn: sqlite3.Connection, lot: dict) -> Any | None:
    """Le style du projet (nom, palette, tolérances), ou None s'il n'en a pas ou qu'il ne se lit pas."""
    r = (
        db.une(conn, "SELECT code FROM styles WHERE id = ?", (lot["style_id"],))
        if lot.get("style_id")
        else None
    )
    if r is None:
        return None
    try:
        return styles.charger_style(r["code"])
    except (OSError, yaml.YAMLError, style_yaml.StyleInvalide) as e:
        # Sans style lisible, les couleurs ne sont pas vérifiées et rien ne s'affiche à leur sujet.
        log.warning(
            "Essai : style %s illisible, couleurs non vérifiées : %s", r["code"], e
        )
        return None


def _liste(noms: list[str]) -> str:
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


def _palette(gardes: list[dict], style: Any | None) -> tuple[list[dict], dict | None]:
    """Les couleurs face à la palette du style : un défaut par objet qui en sort, et la raison « Même palette » quand
    chaque objet a été mesuré et qu'aucun n'en sort. Rien sans les tolérances de couleur dans le style.
    """
    tol = style.tolerances if style is not None else {}
    if (
        not gardes
        or "palette_delta_e" not in tol
        or "palette_hors_pct" not in tol
        or not style.palette
    ):
        return [], None
    defauts: list[dict] = []
    tout_mesure = True
    aires_par_couleur: dict[str, float] = {}
    for g in gardes:
        if g["_couleurs"] is None:
            tout_mesure = False
            continue
        couleurs, aires = g["_couleurs"]
        c = palette.comparer_a_la_palette(
            couleurs, aires, style.palette, tol["palette_delta_e"]
        )
        hors = c["hors"] * 100
        if hors > tol["palette_hors_pct"]:
            defauts.append(
                {
                    "ok": False,
                    "texte": f"{g['nom']} sort de la palette du style : {round(hors)} % de sa surface "
                    f"en {c['hors_nom']}",
                }
            )
        aire = float(aires.sum())
        for nom, part in c["parts"].items():
            aires_par_couleur[nom] = aires_par_couleur.get(nom, 0.0) + part * aire
    if defauts or not tout_mesure or not aires_par_couleur:
        return defauts, None
    # Les couleurs de la palette qui couvrent le plus de surface : au moins une, trois au plus, 10 % au moins chacune.
    total = sum(aires_par_couleur.values())
    rangees = sorted(aires_par_couleur, key=lambda n: -aires_par_couleur[n])
    citees = [n for n in rangees if aires_par_couleur[n] >= 0.1 * total][:3] or rangees[
        :1
    ]
    noms = [n.replace("_", " ") for n in citees]
    return [], {
        "ok": True,
        "texte": f"Même palette : {_liste(noms)}, {'tirée' if len(noms) == 1 else 'tirées'} "
        f"du style {style.brut.get('nom') or style.nom}",
    }


def verdict(gardes: list[dict], style: Any | None = None) -> dict:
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
            pas_bien.append(
                {"ok": False, "texte": f"{g['nom']} n'a pas la taille prévue{detail}"}
            )

    hors_palette, meme_palette = _palette(lisibles, style)
    pas_bien += hors_palette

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
                {
                    "ok": False,
                    "texte": f"{g['nom']} dépasse son budget de triangles{detail}",
                }
            )

    bien: list[dict] = []
    if lisibles and tailles_ok:
        hauteurs = ", ".join(
            f"{g['nom'].lower()} {validation.metre(g['_mesure']['hauteur'])} m"
            for g in lisibles
        )
        bien.append(
            {
                "ok": True,
                "texte": f"Proportions réalistes : {hauteurs}, personnage {validation.metre(PERSONNAGE_M)} m",
            }
        )
    if meme_palette:
        bien.append(meme_palette)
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
        "titre": (
            "À regarder avant de récupérer" if attention else "Ça tient bien ensemble"
        ),
        "raisons": pas_bien + bien,
    }


def _refus(objets: list[dict], gardes: list[dict]) -> str | None:
    """Pourquoi l'essai ne peut pas être accepté maintenant, ou None."""
    fab = [
        o for o in objets if not o["retire"] and o["voie"] not in VOIES_SANS_FABRICATION
    ]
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
        if not o["retire"]
        and o["voie"] not in VOIES_SANS_FABRICATION
        and o["etape"] == "garde"
    ]
    refus = _refus(objets, gardes)
    return {
        "lot_id": lot_id,
        "objets": [
            {k: v for k, v in g.items() if not k.startswith("_")} for g in gardes
        ],
        "verdict": verdict(gardes, _style(conn, lot)),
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
