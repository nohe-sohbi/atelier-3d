"""Routage (B3) : les règles ordonnées donnent une voie à chaque objet du brief.

Claude classe l'objet (nature : geometrique, ornemental, mixte, personnage) ; les règles, lues en base
dans l'ordre, choisissent la voie : bibliothèque d'abord, puis équivalent CC0, code si un générateur
sait le faire, mixte, IA, « à créer », hors périmètre. Une voie choisie à la main n'est jamais écrasée.

L'app ne propose pas ce qu'elle ne sait pas fabriquer : un objet que les règles classeraient « mixte » ou « cc0 »
arrive par script quand un script existe pour son type à lui (celui d'une de ses pièces ne suffit pas), sinon par IA
(`fabricable`).
"""

from __future__ import annotations

import sqlite3
from typing import Any

from api import db
from api.services import generateurs_registre as registre

CONDITIONS = (
    "deja_en_bibliotheque",
    "equivalent_cc0",
    "geometrique_avec_generateur",
    "geometrique_ornemental",
    "ornemental",
    "geometrique_sans_generateur",
    "personnage",
)
VOIES_SANS_FABRICATION = ("reutilise", "hors_perimetre")
# Les voies que l'app ne sait pas fabriquer : aucune liste proposée ne les donne plus (des données déjà là les portent).
VOIES_PAS_CONSTRUITES = ("mixte", "cc0")
GENERATEUR_IA = "meshy"
# Pourquoi un objet se fabrique ainsi, en mots de l'écran (sa ligne, à l'étape Objets) : jamais « règle de routage »,
# « générateur » ni « voie IA ».
PAR_SCRIPT = "Un script sait le construire"
PAR_IA = "Fait par IA"
SANS_SCRIPT = (
    "Aucun script ne sait le construire : fais-le écrire par Claude Code, ou passe-le par IA"
)
DEJA_EN_BIBLIOTHEQUE = "Déjà dans ta bibliothèque : rien à fabriquer"
PERSONNAGE = "Personnage ou créature : hors périmètre pour l'instant"
# La façon choisie sur la ligne de l'objet, à la main.
RAISONS_A_LA_MAIN = {
    "ia": "Fait par IA, à ta demande",
    "code": "Fait par script, à ta demande",
    "a_creer": "À créer, à ta demande",
}


def sans_script_pour(nom: str) -> str:
    """Un objet en deux pièces dont l'une n'a pas de script : laquelle, et quoi faire."""
    return (
        f"Aucun script ne sait construire « {nom} » : fais-le écrire par Claude Code, ou passe l'objet "
        "par IA"
    )


def regles(conn: sqlite3.Connection, actives_seulement: bool = True) -> list[dict]:
    sql = (
        "SELECT * FROM regles_routage"
        + (" WHERE actif = 1" if actives_seulement else "")
        + " ORDER BY ordre, id"
    )
    return db.toutes(conn, sql)


def asset_reutilisable(conn: sqlite3.Connection, type_objet: str) -> dict | None:
    """Un asset gardé du même type (par l'objet d'origine ou le nom), avec son lot d'origine."""
    cible = registre.normaliser_type(type_objet)
    if not cible:
        return None
    rows = db.toutes(
        conn,
        """
        SELECT a.id, a.nom, o.type_objet, l.nom AS lot FROM assets a
        LEFT JOIN objets o ON o.id = a.objet_id LEFT JOIN lots l ON l.id = a.lot_id
        WHERE a.statut = 'garde' ORDER BY a.maj_le DESC""",
    )
    for r in rows:
        if cible in (
            registre.normaliser_type(r["type_objet"] or ""),
            registre.normaliser_type(r["nom"]),
        ):
            return r
    return None


def catalogue_cc0(conn: sqlite3.Connection, type_objet: str) -> dict | None:
    """Catalogue CC0 : arrive avec la fabrication IA (étape 7). Aucune correspondance pour l'instant."""
    return None


def fabricable(decision: dict, generateur_code: str | None) -> dict:
    """La décision, sans voie que l'app ne sait pas fabriquer : « mixte » et « cc0 » deviennent « code » quand un
    script existe pour le type de l'objet (`generateur_code`), sinon « ia », l'objet fait d'un seul tenant.
    """
    if decision["voie"] not in VOIES_PAS_CONSTRUITES:
        return decision
    if generateur_code:
        return {
            **decision,
            "voie": "code",
            "generateur": generateur_code,
            "raison": PAR_SCRIPT,
        }
    return {
        **decision,
        "voie": "ia",
        "generateur": GENERATEUR_IA,
        "raison": PAR_IA,
    }


def router(
    conn: sqlite3.Connection,
    objet: dict,
    generateurs: dict[str, dict[str, Any]] | None = None,
) -> dict:
    """Décision de voie pour un objet proposé : {voie, generateur, regle_id, raison, reutilise_asset_id, pieces}."""
    if generateurs is None:
        generateurs, _ = registre.manifestes()
    nature = str(objet.get("nature") or "")
    type_objet = str(objet.get("type_objet") or objet.get("nom") or "")
    generateur_code = registre.trouver_pour_type(type_objet, generateurs)
    pieces = [dict(p) for p in (objet.get("pieces") or [])]

    for regle in regles(conn):
        c = regle["condition"]
        decision = {
            "voie": regle["voie"],
            "generateur": regle["generateur"],
            "regle_id": regle["id"],
            "raison": "",
            "reutilise_asset_id": None,
            "pieces": pieces,
        }
        if c == "deja_en_bibliotheque":
            asset = asset_reutilisable(conn, type_objet)
            if asset:
                decision.update(
                    {
                        "reutilise_asset_id": asset["id"],
                        "raison": DEJA_EN_BIBLIOTHEQUE,
                    }
                )
                return decision
        elif c == "equivalent_cc0":
            cc0 = catalogue_cc0(conn, type_objet)
            if cc0:
                return fabricable(decision, generateur_code)
        elif c == "geometrique_avec_generateur":
            if nature == "geometrique" and generateur_code:
                decision["generateur"] = generateur_code
                decision["raison"] = PAR_SCRIPT
                return decision
        elif c == "geometrique_ornemental":
            if nature == "mixte":
                for p in pieces:
                    if p.get("nature") == "ornemental":
                        p["voie"], p["generateur"] = "ia", regle["generateur"]
                    else:
                        g = registre.trouver_pour_type(
                            str(p.get("type_objet") or p.get("nom") or ""), generateurs
                        )
                        p["voie"], p["generateur"] = ("code", g) if g else ("a_creer", None)
                if generateur_code:
                    # Un script existe pour l'objet lui-même : il le construit, quelles que soient ses pièces.
                    return fabricable(decision, generateur_code)
                sans_generateur = [p for p in pieces if p["voie"] == "a_creer"]
                if sans_generateur:
                    # Honnête : tant que la pièce géométrique n'a pas de générateur, l'objet est « à créer ».
                    decision.update(
                        {
                            "voie": "a_creer",
                            "generateur": None,
                            "raison": sans_script_pour(
                                str(sans_generateur[0].get("nom", "")).lower()
                            ),
                        }
                    )
                    return decision
                return fabricable(decision, generateur_code)
        elif c == "ornemental":
            if nature == "ornemental":
                decision["raison"] = PAR_IA
                return decision
        elif c == "geometrique_sans_generateur":
            if nature == "geometrique" and not generateur_code:
                decision["raison"] = SANS_SCRIPT
                return decision
        elif c == "personnage" and nature == "personnage":
            decision["raison"] = PERSONNAGE
            return decision
    # Aucune règle : honnête, à créer.
    return {
        "voie": "a_creer",
        "generateur": None,
        "regle_id": None,
        "pieces": pieces,
        "reutilise_asset_id": None,
        "raison": SANS_SCRIPT,
    }
