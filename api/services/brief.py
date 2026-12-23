"""Proposition de liste (B2) : Claude classe les objets du brief, les règles de routage choisissent la voie.

Claude reçoit le style (palette, catégories, dimensions connues) et le besoin, répond un JSON structuré :
objets (nom, type, description, catégorie, nature, symétrie, famille, dimensions, matériaux, pièces,
paramètres suggérés) et un nom de lot. La voie n'est jamais demandée à Claude : elle vient des règles
(api/services/routage.py). L'appel passe par la file `api` ; son coût est consigné (tokens, simulé ou non).

Reproposée, la liste remplace les objets proposés par Claude en gardant les objets ajoutés à la main et les choix faits
sur la ligne d'un objet qu'elle repropose ; quand un choix se perdrait, elle attend la réponse de l'utilisateur,
« Reproposer » ou « Annuler » (`appliquer`).
"""

from __future__ import annotations

import json
import math
import sqlite3
from typing import Any

from api import config as cfgmod
from api import db
from api.adapters.claude.reel import MAX_TOKENS
from api.services import (
    accords,
    adresses,
    avis,
    couts,
    evenements,
    generateurs_registre,
    routage,
    taches,
    validation,
)
from api.services import lots as lots_svc
from api.services import styles as styles_svc
from api.services.taches import TacheDefinitive

# La demande la plus longue que l'app accepte (Créer, l'étape Objets), en caractères.
BESOIN_MAX = 4000

TYPE_TACHE_PROPOSITION = "proposer_liste"
# Ce que l'étape Objets dit tant que Claude n'a pas répondu.
CLAUDE_ECRIT = "Claude écrit ta liste…"
NATURES = ("geometrique", "ornemental", "mixte", "personnage")
CATEGORIES = ("petit_prop", "prop_moyen", "grand_prop", "module_archi")
MAX_OBJETS = 20

SCHEMA: dict[str, Any] = {
    "title": "proposition_brief",
    "type": "object",
    "additionalProperties": False,
    "required": ["nom_lot", "objets"],
    "properties": {
        "nom_lot": {
            "type": "string",
            "description": "Nom court du projet, 2 à 5 mots, 120 caractères au plus, dans la langue du besoin.",
        },
        "objets": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_OBJETS,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "nom",
                    "genre",
                    "type_objet",
                    "description",
                    "categorie",
                    "nature",
                    "symetrique",
                    "famille",
                    "dimensions_m",
                    "materiaux",
                    "pieces",
                    "parametres_suggeres",
                ],
                "properties": {
                    "nom": {"type": "string"},
                    "genre": {
                        "type": "string",
                        "enum": list(accords.GENRES),
                        "description": "Genre du nom de l'objet en français : f (une amphore), m (un tonneau).",
                    },
                    "type_objet": {
                        "type": "string",
                        "description": "Type générique en minuscules sans accent : 'bouclier rond', 'amphore'.",
                    },
                    "description": {
                        "type": "string",
                        "description": "Une phrase : forme, usage, ce qui le distingue.",
                    },
                    "categorie": {"type": "string", "enum": list(CATEGORIES)},
                    "nature": {
                        "type": "string",
                        "enum": list(NATURES),
                        "description": "geometrique : formes simples, symétriques ou fines ; ornemental : organique, sculpté ; "
                        "mixte : une partie géométrique et une partie ornementale ; personnage : être vivant.",
                    },
                    "symetrique": {
                        "type": ["string", "null"],
                        "enum": ["X", "Y", None],
                    },
                    "famille": {
                        "type": "string",
                        "enum": list(generateurs_registre.FAMILLES),
                    },
                    "dimensions_m": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["largeur", "profondeur", "hauteur"],
                        "properties": {
                            "largeur": {"type": "number"},
                            "profondeur": {"type": "number"},
                            "hauteur": {"type": "number"},
                        },
                    },
                    "materiaux": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Noms de matériaux du style.",
                    },
                    "pieces": {
                        "type": "array",
                        "description": "Pour un objet mixte seulement : chaque pièce avec sa nature.",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["nom", "nature", "type_objet"],
                            "properties": {
                                "nom": {"type": "string"},
                                "nature": {
                                    "type": "string",
                                    "enum": ["geometrique", "ornemental"],
                                },
                                "type_objet": {"type": "string"},
                            },
                        },
                    },
                    "parametres_suggeres": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Paramètres qu'un générateur code devrait exposer.",
                    },
                },
            },
        },
    },
}


class PropositionInvalide(ValueError):
    """La réponse de Claude ne respecte pas le schéma ou n'est pas exploitable."""


# --- prompts -------------------------------------------------------------------------


def prompt_systeme(style, types_connus: list[str], jetes: list[dict] | None = None) -> str:
    """Le message système de la demande de liste. `jetes` : les objets jetés avec un motif dans ce style
    (`validation.jetes_avec_motif`), cités pour que Claude ne refasse pas leurs défauts.
    """
    cats = ", ".join(f"{c} (≤ {style.budgets_tris.get(c, '?')} tris)" for c in CATEGORIES)
    dims = "; ".join(f"{t} {d[0]}×{d[1]}×{d[2]} m" for t, d in style.dimensions_m.items())
    return (
        "Tu es l'assistant d'un atelier qui fabrique des assets 3D de jeu vidéo. À partir d'un besoin, tu proposes "
        "la liste des objets à fabriquer, chacun classé. Tu ne choisis jamais la voie de fabrication : tu décris et "
        "tu classes, les règles de routage de l'atelier décident.\n"
        f"Style : {style.brut.get('nom', style.nom)} ({style.direction}). {style.description}\n"
        f"Palette : {', '.join(style.palette)}. Matériaux disponibles : {', '.join(style.materiaux)}.\n"
        f"Catégories de budget : {cats}.\n"
        f"Dimensions réelles connues (largeur × profondeur × hauteur) : {dims}.\n"
        f"Types connus : {', '.join(types_connus) if types_connus else 'aucun'}. Quand un objet correspond à un type connu, "
        "utilise exactement ce type_objet.\n"
        "Natures : geometrique (formes simples, symétriques ou fines, faisables par un script), ornemental (organique, "
        "sculpté, mieux rendu par l'IA), mixte (une partie géométrique et une partie ornementale : liste les pièces), "
        "personnage (être vivant : hors périmètre, à signaler quand même).\n"
        "Pour chaque objet, donne le genre de son nom en français : f (une amphore) ou m (un tonneau).\n"
        "Unités : mètres. Haut = +Z, face avant = -Y. Réponds uniquement avec le JSON demandé, en français."
        + (
            "\nDans ce style, ces objets ont été jetés à la validation, avec la raison donnée ; ne refais pas ces "
            "défauts :\n" + "\n".join(f"- {j['nom']} : {j['motif']}" for j in jetes)
            if jetes
            else ""
        )
    )


def prompt_utilisateur(lot: dict) -> str:
    return (
        f"Thème : {lot['theme'] or 'non précisé'}.\nBesoin : {lot['besoin'] or 'non précisé'}.\n"
        f"Propose entre 5 et {MAX_OBJETS} objets, du plus structurant au plus décoratif, sans doublon."
    )


# --- demande (API) ----------------------------------------------------------------------


def texte_attente(etat_tache: str) -> str | None:
    """Ce que l'étape Objets dit de la liste demandée : « Claude écrit ta liste… » tant que sa tâche attend ou
    tourne ; rien une fois qu'il a répondu, ou échoué (l'erreur de la tâche le dit alors).
    """
    return CLAUDE_ECRIT if etat_tache in ("en_attente", "en_cours") else None


def _demande(conn: sqlite3.Connection, lot: dict) -> tuple[str, str]:
    """Ce que la demande de liste envoie à Claude : son message système (le style, les types connus, les objets
    jetés avec un motif dans ce style) et le message de l'utilisateur."""
    style = styles_svc.charger_style(
        db.une(conn, "SELECT code FROM styles WHERE id = ?", (lot["style_id"],))["code"]
    )
    generateurs, _ = generateurs_registre.manifestes()
    types = generateurs_registre.types_connus(generateurs)
    types += [
        generateurs_registre.normaliser_type(t)
        for t in style.dimensions_m
        if generateurs_registre.normaliser_type(t) not in types
    ]
    jetes = validation.jetes_avec_motif(conn, lot["style_id"])
    return prompt_systeme(style, types, jetes), prompt_utilisateur(lot)


def prix_au_plus(conn: sqlite3.Connection, cfg: dict, lot: dict) -> float | None:
    """Ce que la demande de liste peut coûter au plus en réel, en dollars arrondis au centime supérieur : ses messages
    comptés large, la réponse au plus long, au tarif du modèle réglé (comme l'avis de l'IA) ; None quand le modèle n'a
    pas de tarif connu (jamais un prix inventé)."""
    systeme, utilisateur = _demande(conn, lot)
    texte = systeme + utilisateur + json.dumps(SCHEMA, ensure_ascii=False)
    entree = math.ceil(len(texte) / avis.CARACTERES_PAR_JETON)
    modele = str(cfgmod.service(cfg, "claude").get("modele") or "")
    usd = couts.usd_claude(cfg, modele, entree, MAX_TOKENS)
    return None if usd is None else math.ceil(round(usd * 100, 6)) / 100


def prix_au_plus_d_une_liste(conn: sqlite3.Connection, cfg: dict) -> float | None:
    """Ce qu'une demande de liste peut coûter au plus en réel, sans projet sous la main (Réglages, avant de passer
    Claude en réel) : la demande la plus longue que l'app accepte (`BESOIN_MAX`), dans le dernier style valide, la
    réponse au plus long, au tarif du modèle réglé ; None sans style lisible ni tarif connu."""
    style = db.une(conn, "SELECT id FROM styles WHERE etat = 'valide' ORDER BY id DESC LIMIT 1")
    if style is None:
        return None
    lot = {"style_id": style["id"], "theme": "", "besoin": "x" * BESOIN_MAX}
    try:
        return prix_au_plus(conn, cfg, lot)
    except (TypeError, OSError, ValueError):
        return None  # le fichier du style ne se lit pas


def prix_d_une_demande(conn: sqlite3.Connection, cfg: dict, lot: dict) -> str | None:
    """Ce que coûte une demande de liste, tel qu'un bouton le dit après « · » : « simulé, gratuit » quand Claude est
    simulé ; en réel, son prix au plus (« 0,12 $ au plus », `prix_au_plus`), ou « prix inconnu (tarif du modèle
    absent) ». None tant que la demande ou le style manquent, ou que le style ne se lit plus : la demande le dira au
    clic. `lot` : le projet, ou ce que Créer va en faire (sa demande et son style)."""
    if cfgmod.mode(cfg, "claude") != "reel":
        return avis.SIMULE_GRATUIT
    if lot.get("style_id") is None or not (lot.get("besoin") or "").strip():
        return None
    try:
        prix = prix_au_plus(conn, cfg, lot)
    except (TypeError, OSError, ValueError):
        # Le style n'existe plus, ou son fichier ne se lit pas.
        return None
    return avis.PRIX_INCONNU if prix is None else avis.au_plus(prix)


def bouton(
    conn: sqlite3.Connection,
    cfg: dict,
    lot: dict,
    objets: list[dict],
    geste: str | None = None,
) -> str:
    """Un bouton qui envoie une demande de liste, avec son prix avant le clic (`prix_d_une_demande`) : « Proposer la
    liste · simulé, gratuit », en réel « Proposer la liste · 0,12 $ au plus » ; « Reproposer la liste » quand une
    liste est déjà là. `geste` : les mots d'un autre bouton qui envoie la même demande (« Proposer les objets » de
    Créer, « Réessayer » après un envoi raté)."""
    geste = geste or ("Reproposer la liste" if objets else "Proposer la liste")
    prix = prix_d_une_demande(conn, cfg, lot)
    return f"{geste} · {prix}" if prix else geste


def proposer(conn: sqlite3.Connection, cfg: dict, lot_id: int) -> int:
    """Crée la tâche `proposer_liste` (file api) et la rattache au lot ; renvoie son id. La liste validée, refusé : elle
    ne se repropose plus. La liste déjà demandée (en file ou en cours) se relit et la tâche se crée dans une seule
    transaction : le geste envoyé deux fois rend la même demande, Claude n'est appelé qu'une fois.
    """
    with db.transaction(conn):
        lot = lots_svc._ligne(conn, lot_id)
        if lots_svc.liste_validee(lots_svc.objets_du_lot(conn, lot_id)):
            raise lots_svc.BriefIncomplet(lots_svc.NE_SE_REPROPOSE_PLUS)
        if not (lot["besoin"] or "").strip():
            raise lots_svc.BriefIncomplet(
                "écris ce que tu veux (une phrase suffit) avant de demander une liste"
            )
        if (
            lot["style_id"] is None
            or db.une(conn, "SELECT 1 FROM styles WHERE id = ?", (lot["style_id"],)) is None
        ):
            raise lots_svc.BriefIncomplet(
                "choisis un style : il fixe la palette, les matériaux et les budgets du projet"
            )
        en_cours = lot["proposition_tache_id"] and db.une(
            conn,
            "SELECT 1 FROM taches WHERE id = ? AND etat IN ('en_attente', 'en_cours')",
            (lot["proposition_tache_id"],),
        )
        if en_cours:
            return int(lot["proposition_tache_id"])
        tache_id = taches.inserer_tache(
            conn, TYPE_TACHE_PROPOSITION, "api", {"lot_id": lot_id}, lot_id=lot_id, cfg=cfg
        )
        conn.execute(
            "UPDATE lots SET proposition_tache_id = ?, maj_le = ? WHERE id = ?",
            (tache_id, db.maintenant(), lot_id),
        )
    return tache_id


# --- exécution (worker) -------------------------------------------------------------------


def _nombre(v: Any, defaut: float = 0.5) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return defaut
    return x if x > 0 else defaut


def valider_reponse(reponse: Any) -> dict:
    """Normalise et vérifie la réponse de Claude : lève PropositionInvalide plutôt que d'inventer."""
    if (
        not isinstance(reponse, dict)
        or not isinstance(reponse.get("objets"), list)
        or not reponse["objets"]
    ):
        raise PropositionInvalide("réponse sans liste d'objets")
    objets = []
    vus: set[str] = set()
    for i, o in enumerate(reponse["objets"][:MAX_OBJETS], start=1):
        if not isinstance(o, dict) or not str(o.get("nom", "")).strip():
            raise PropositionInvalide(f"objet {i} : nom manquant")
        nature = str(o.get("nature", "")).strip()
        if nature not in NATURES:
            raise PropositionInvalide(f"objet {i} ({o['nom']}) : nature {nature!r} inconnue")
        categorie = str(o.get("categorie", "")).strip()
        if categorie not in CATEGORIES:
            raise PropositionInvalide(f"objet {i} ({o['nom']}) : catégorie {categorie!r} inconnue")
        type_objet = generateurs_registre.normaliser_type(o.get("type_objet") or o["nom"])
        if type_objet in vus:
            continue  # doublon : on garde le premier
        vus.add(type_objet)
        dims = o.get("dimensions_m") or {}
        if not isinstance(dims, dict):
            dims = {}
        pieces = []
        for j, p in enumerate(o.get("pieces") or [], start=1):
            if not isinstance(p, dict) or not str(p.get("nom", "")).strip():
                raise PropositionInvalide(f"objet {i} ({o['nom']}) : pièce {j} sans nom")
            pieces.append(
                {
                    "ordre": j,
                    "nom": str(p["nom"]).strip(),
                    "nature": ("ornemental" if p.get("nature") == "ornemental" else "geometrique"),
                    "type_objet": generateurs_registre.normaliser_type(
                        p.get("type_objet") or p["nom"]
                    ),
                }
            )
        if nature == "mixte" and len(pieces) < 2:
            raise PropositionInvalide(
                f"objet {i} ({o['nom']}) : un objet mixte décrit au moins 2 pièces"
            )
        sym = o.get("symetrique")
        objets.append(
            {
                "nom": str(o["nom"]).strip()[:120],
                # Le genre de son nom : les messages qui le nomment s'accordent avec lui ; inconnu, ils s'en passent.
                "genre": accords.genre(o.get("genre")),
                "type_objet": type_objet,
                "description": str(o.get("description", "")).strip()[:600],
                "categorie": categorie,
                "nature": nature,
                "symetrique": sym if sym in ("X", "Y") else None,
                "famille": (
                    o.get("famille")
                    if o.get("famille") in generateurs_registre.FAMILLES
                    else "props"
                ),
                "dimensions": {
                    "largeur": _nombre(dims.get("largeur")),
                    "profondeur": _nombre(dims.get("profondeur")),
                    "hauteur": _nombre(dims.get("hauteur")),
                },
                "materiaux": [str(m) for m in (o.get("materiaux") or []) if str(m).strip()][:8],
                "pieces": pieces,
                "parametres": [
                    str(p) for p in (o.get("parametres_suggeres") or []) if str(p).strip()
                ][:12],
            }
        )
    if not objets:
        raise PropositionInvalide("aucun objet exploitable dans la réponse")
    # Le nom proposé : 120 caractères au plus, coupé entre deux mots s'il est plus long.
    return {"nom_lot": lots_svc.couper_nom(str(reponse.get("nom_lot", ""))), "objets": objets}


def _dimensions_du_style(style, type_objet: str, proposees: dict) -> dict:
    """Celles du style quand le type y figure (source des tests), sinon celles proposées par Claude."""
    for t, d in style.dimensions_m.items():
        if generateurs_registre.normaliser_type(t) == type_objet:
            return {
                "largeur": d[0],
                "profondeur": d[1],
                "hauteur": d[2],
                "source": "style",
            }
    return {**proposees, "source": "claude"}


def router_objet(
    conn: sqlite3.Connection,
    objet: dict,
    generateurs: dict,
    voie_forcee: dict | None = None,
) -> dict:
    """Décision de voie : celle choisie à la main pour ce type, sinon les règles."""
    if voie_forcee:
        return {
            "voie": voie_forcee["voie"],
            "generateur": voie_forcee.get("generateur"),
            "regle_id": None,
            "raison": routage.RAISONS_A_LA_MAIN.get(voie_forcee["voie"])
            or voie_forcee.get("raison_voie")
            or "",
            "reutilise_asset_id": None,
            "pieces": objet.get("pieces") or [],
            "forcee": True,
        }
    return {**routage.router(conn, objet, generateurs), "forcee": False}


# Ce qu'un choix fait sur la ligne d'un objet devient, dit dans la question de « Reproposer la liste ».
PASSE_PAR = {"ia": "par IA", "code": "par script", "a_creer": "à créer"}
REPROPOSER, ANNULER = "Reproposer", "Annuler"
# Une liste attend, et une autre est arrivée depuis : l'écran qui montrait la première se relit.
AUTRE_LISTE = "Une autre liste est arrivée depuis : relis l'étape Objets avant de répondre"


def choix_perdus(objets: list[dict], nouveaux: list[dict]) -> list[str]:
    """Les choix faits sur la ligne d'un objet proposé par Claude que la nouvelle liste ne repropose pas (aucun objet
    du même type), et qui se perdraient avec lui : « « Tonneau » décoché », « passé par IA », « redimensionné »,
    accordés au genre de son nom. Un objet ajouté à la main n'est jamais perdu (il reste) ; un objet hors périmètre
    décoché par l'app n'est pas un choix."""
    types = {o["type_objet"] for o in nouveaux}
    perdus = []
    for o in objets:
        if o["etape"] != "brief" or o["ajoute_a_la_main"] or o["type_objet"] in types:
            continue
        g = o.get("genre_nom")
        if o["retire"] and o["voie"] != "hors_perimetre":
            perdus.append(f"« {o['nom']} » {accords.accorde(g, 'décoché', 'décochée')}")
        if o["voie_forcee"]:
            facon = PASSE_PAR.get(o["voie"], "d'une autre façon")
            perdus.append(f"« {o['nom']} » {accords.accorde(g, 'passé', 'passée')} {facon}")
        if lots_svc.taille_a_la_main(o):
            perdus.append(f"« {o['nom']} » {accords.accorde(g, 'redimensionné', 'redimensionnée')}")
    return perdus


def texte_des_perdus(perdus: list[str]) -> str:
    """« 1 choix sera perdu : « Objet simulé 6 » décoché », « 2 choix seront perdus : … »."""
    n = len(perdus)
    if not n:
        return "La nouvelle liste est prête : aucun choix ne sera perdu"
    return f"{n} choix {'sera perdu' if n == 1 else 'seront perdus'} : {', '.join(perdus)}"


def en_attente(lot: dict) -> dict | None:
    """La liste reproposée qui attend la réponse de l'utilisateur ({proposition, simule, tache_id}), ou None."""
    return json.loads(lot.get("liste_en_attente_json") or "null")


def reproposition(lot: dict, objets: list[dict]) -> dict | None:
    """Ce que l'étape Objets dit d'une liste reproposée qui attend : les choix qui se perdraient, d'après la liste
    d'aujourd'hui, avec « Reproposer » (elle remplace la liste) et « Annuler » (rien ne change), chacun avec ce qu'il
    envoie (`post`, `corps` : la demande dont elle vient). None quand rien n'attend."""
    attente = en_attente(lot)
    if attente is None:
        return None
    corps = {"proposition": attente.get("tache_id")}
    base = f"/api/lots/{lot['id']}/proposition"
    return {
        "texte": texte_des_perdus(choix_perdus(objets, attente["proposition"]["objets"])),
        "actions": [
            {"texte": REPROPOSER, "post": f"{base}/appliquer", "corps": corps},
            {"texte": ANNULER, "post": f"{base}/oublier", "corps": corps},
        ],
    }


def _remplacer_dans(
    conn: sqlite3.Connection, lot: dict, style, generateurs: dict, proposition: dict
) -> list[int]:
    """Dans la transaction de l'appelant : la liste proposée remplace les objets de l'étape Objets proposés par Claude.
    Les objets ajoutés à la main restent, après elle ; un objet qu'elle repropose (même type) garde les choix faits
    sur sa ligne : sa case, sa façon choisie à la main, sa taille donnée à la main. Le projet prend le nom proposé
    s'il n'en a pas. Renvoie les objets créés."""
    lot_id = lot["id"]
    objets = lots_svc.objets_du_lot(conn, lot_id)
    anciens = {
        o["type_objet"]: o for o in objets if o["etape"] == "brief" and not o["ajoute_a_la_main"]
    }
    a_la_main = [o for o in objets if o["etape"] == "brief" and o["ajoute_a_la_main"]]
    conn.execute(
        "DELETE FROM objets WHERE lot_id = ? AND etape = 'brief' AND ajoute_a_la_main = 0",
        (lot_id,),
    )
    ids = []
    for ordre, o in enumerate(proposition["objets"], start=1):
        ancien = anciens.get(o["type_objet"])
        decision = router_objet(
            conn,
            o,
            generateurs,
            ancien if ancien and ancien["voie_forcee"] else None,
        )
        dims = (
            ancien["dimensions"]
            if ancien and lots_svc.taille_a_la_main(ancien)
            else _dimensions_du_style(style, o["type_objet"], o["dimensions"])
        )
        oid = db.inserer(
            conn,
            "objets",
            {
                "lot_id": lot_id,
                "nom": o["nom"],
                "genre_nom": o.get("genre"),
                "type_objet": o["type_objet"],
                "description": o["description"],
                "categorie": o["categorie"],
                "nature": o["nature"],
                "dimensions_json": json.dumps(dims),
                "voie": decision["voie"],
                "voie_forcee": 1 if decision["forcee"] else 0,
                "raison_voie": decision["raison"],
                "regle_id": decision["regle_id"],
                "generateur": decision["generateur"],
                "etape": "brief",
                "retire": (
                    1
                    if (ancien and ancien["retire"]) or decision["voie"] == "hors_perimetre"
                    else 0
                ),
                "reutilise_asset_id": decision["reutilise_asset_id"],
                "symetrique": o["symetrique"],
                "famille": o["famille"],
                "materiaux_json": json.dumps(o["materiaux"], ensure_ascii=False),
                "parametres_json": json.dumps(o["parametres"], ensure_ascii=False),
                "ordre": ordre,
            },
        )
        for p in decision["pieces"]:
            db.inserer(
                conn,
                "pieces",
                {
                    "objet_id": oid,
                    "ordre": p.get("ordre", 0),
                    "nom": p["nom"],
                    "nature": p["nature"],
                    "type_objet": p.get("type_objet", ""),
                    "voie": p.get("voie", "a_creer"),
                    "generateur": p.get("generateur"),
                    "etape": "brief",
                },
            )
        ids.append(oid)
    # Les objets ajoutés à la main restent, après la liste, dans leur ordre.
    for ordre, o in enumerate(a_la_main, start=len(ids) + 1):
        conn.execute("UPDATE objets SET ordre = ? WHERE id = ?", (ordre, o["id"]))
    nom_propose = proposition["nom_lot"]
    conn.execute(
        "UPDATE lots SET nom_propose = ?, nom = CASE WHEN nom = '' THEN ? ELSE nom END, "
        "liste_en_attente_json = NULL, maj_le = ? WHERE id = ?",
        (nom_propose, nom_propose, db.maintenant(), lot_id),
    )
    return ids


def _style_et_scripts(conn: sqlite3.Connection, lot: dict) -> tuple:
    """Le style du projet et les scripts : des fichiers, lus avant de prendre la main sur la base."""
    style = styles_svc.charger_style(
        db.une(conn, "SELECT code FROM styles WHERE id = ?", (lot["style_id"],))["code"]
    )
    generateurs, _ = generateurs_registre.manifestes()
    return style, generateurs


def appliquer(
    conn: sqlite3.Connection,
    lot_id: int,
    proposition: dict,
    usage: dict,
    simule: bool,
    tache_id: int | None = None,
    cfg: dict | None = None,
) -> dict:
    """La liste que Claude propose. Son appel est noté (il est payé, quoi que devienne la liste). Elle remplace les
    objets de l'étape Objets proposés par Claude (`_remplacer_dans`) : les objets ajoutés à la main restent, et un
    objet qu'elle repropose garde les choix faits sur sa ligne. Quand un choix se perdrait (`choix_perdus`), elle
    attend la réponse de l'utilisateur (`lots.liste_en_attente_json`) : l'étape Objets le dit d'abord, avec
    « Reproposer » et « Annuler » (`reproposition`), et rien ne change avant. Rien à perdre : elle s'applique sans
    question."""
    lot = lots_svc._ligne(conn, lot_id)
    style, generateurs = _style_et_scripts(conn, lot)
    with db.transaction(conn):
        couts.enregistrer_claude(
            conn,
            cfg if cfg is not None else cfgmod.charger(),
            "brief",
            usage,
            simule=simule,
            lot_id=lot_id,
            tache_id=tache_id,
            detail={"objets": len(proposition["objets"])},
        )
        perdus = choix_perdus(lots_svc.objets_du_lot(conn, lot_id), proposition["objets"])
        ids: list[int] = []
        if perdus:
            conn.execute(
                "UPDATE lots SET liste_en_attente_json = ?, maj_le = ? WHERE id = ?",
                (
                    json.dumps(
                        {"proposition": proposition, "simule": simule, "tache_id": tache_id},
                        ensure_ascii=False,
                    ),
                    db.maintenant(),
                    lot_id,
                ),
            )
        else:
            ids = _remplacer_dans(conn, lot, style, generateurs, proposition)
        proposes = lots_svc._pluriel(len(proposition["objets"]), "objet proposé", "objets proposés")
        evenements.ecrire(
            conn,
            "liste_proposee",
            f"Liste proposée{' (simulée)' if simule else ''} : "
            f"{lots_svc.nom_ou_numero({**lot, 'nom': lot['nom'] or proposition['nom_lot']})}",
            (
                f"{proposes} ; {texte_des_perdus(perdus)} · Réponds à l'étape Objets."
                if perdus
                else f"{proposes}."
            ),
            niveau="succes",
            lien=adresses.projet(lot_id, "brief"),
            lot_id=lot_id,
            tache_id=tache_id,
        )
    lots_svc.synchroniser_etat(conn, lot_id)
    return {
        "objets": ids,
        "proposes": len(proposition["objets"]),
        "en_attente": bool(perdus),
        "nom_lot": proposition["nom_lot"],
        "simule": simule,
    }


def appliquer_en_attente(
    conn: sqlite3.Connection, lot_id: int, proposition_id: int | None = None
) -> list[int]:
    """« Reproposer » : la liste qui attendait remplace celle de l'étape Objets, comme si elle s'était appliquée seule
    (`_remplacer_dans`) ; les choix annoncés se perdent. `proposition_id` : la demande dont venait la liste que l'écran
    montrait ; une autre arrivée depuis est refusée (409). Plus rien n'attend (déjà reproposée, annulée) : rien ne
    change. La liste validée entre-temps, refusé : elle ne se repropose plus."""
    lot = lots_svc._ligne(conn, lot_id)
    style, generateurs = _style_et_scripts(conn, lot)
    with db.transaction(conn):
        lot = lots_svc._ligne(conn, lot_id)
        attente = en_attente(lot)
        if attente is None:
            return []
        if proposition_id is not None and attente.get("tache_id") != proposition_id:
            raise lots_svc.BriefIncomplet(AUTRE_LISTE)
        if lots_svc.liste_validee(lots_svc.objets_du_lot(conn, lot_id)):
            raise lots_svc.BriefIncomplet(lots_svc.NE_SE_REPROPOSE_PLUS)
        ids = _remplacer_dans(conn, lot, style, generateurs, attente["proposition"])
    lots_svc.synchroniser_etat(conn, lot_id)
    return ids


def oublier_en_attente(
    conn: sqlite3.Connection, lot_id: int, proposition_id: int | None = None
) -> None:
    """« Annuler » : la liste qui attendait est laissée, la liste de l'étape Objets ne change pas. Une autre liste
    arrivée depuis reste (409) : l'écran se relit."""
    with db.transaction(conn):
        attente = en_attente(lots_svc._ligne(conn, lot_id))
        if attente is None:
            return
        if proposition_id is not None and attente.get("tache_id") != proposition_id:
            raise lots_svc.BriefIncomplet(AUTRE_LISTE)
        conn.execute("UPDATE lots SET liste_en_attente_json = NULL WHERE id = ?", (lot_id,))


def executer_proposition(
    conn: sqlite3.Connection,
    claude,
    params: dict,
    tache_id: int | None = None,
    cfg: dict | None = None,
) -> dict:
    """Corps de la tâche `proposer_liste` : appelle Claude (sous le plafond mensuel en réel), valide, applique."""
    cfg = cfg if cfg is not None else cfgmod.charger()
    lot_id = int(params["lot_id"])
    lot = lots_svc._ligne(conn, lot_id)
    # Demandée avant que la liste soit validée, elle ne la remplace plus après : rien n'est demandé à Claude.
    if lots_svc.liste_validee(lots_svc.objets_du_lot(conn, lot_id)):
        raise TacheDefinitive(lots_svc.NE_SE_REPROPOSE_PLUS)
    if lot["style_id"] is None:
        raise TacheDefinitive("le projet n'a pas de style : choisis-en un à l'étape Objets")
    systeme, utilisateur = _demande(conn, lot)
    if getattr(claude, "mode", "") == "reel":
        try:
            couts.verifier_plafond_claude(conn, cfg)
        except couts.PlafondAtteint as e:
            raise TacheDefinitive(str(e)) from e
    try:
        reponse, usage = claude.completer_json(systeme, utilisateur, SCHEMA)
    except RuntimeError as e:
        if "clé" in str(e) or "plafond" in str(e):
            raise TacheDefinitive(str(e)) from e
        raise
    try:
        proposition = valider_reponse(reponse)
    except PropositionInvalide as e:
        raise RuntimeError(f"réponse de Claude inexploitable : {e}") from e
    simule = getattr(claude, "mode", "") == "simule"
    return appliquer(conn, lot_id, proposition, usage, simule, tache_id=tache_id, cfg=cfg)


def rerouter_lot(
    conn: sqlite3.Connection, lot_id: int, generateurs: dict | None = None
) -> list[int]:
    """Refait passer les règles sur les objets « à créer » non forcés (un script est apparu) ; renvoie les objets
    changés. Un objet « mixte » ou « cc0 » d'une liste d'avant n'est pas converti ici : changer de façon change le
    prix, c'est le geste de l'utilisateur, sur sa ligne."""
    if generateurs is None:
        generateurs, _ = generateurs_registre.manifestes()
    changes = []
    for o in lots_svc.objets_du_lot(conn, lot_id):
        if o["voie_forcee"] or o["etape"] != "brief" or o["voie"] != "a_creer":
            continue
        decision = routage.router(conn, o, generateurs)
        if decision["voie"] == o["voie"] and decision["generateur"] == o["generateur"]:
            continue
        conn.execute(
            "UPDATE objets SET voie = ?, generateur = ?, regle_id = ?, raison_voie = ? WHERE id = ?",
            (
                decision["voie"],
                decision["generateur"],
                decision["regle_id"],
                decision["raison"],
                o["id"],
            ),
        )
        for p, q in zip(decision["pieces"], o["pieces"], strict=False):
            conn.execute(
                "UPDATE pieces SET voie = ?, generateur = ? WHERE id = ?",
                (p.get("voie", "a_creer"), p.get("generateur"), q["id"]),
            )
        changes.append(o["id"])
    if changes:
        conn.commit()
    return changes
