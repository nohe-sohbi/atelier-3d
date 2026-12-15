"""Validation (étape 4 d'un projet) : ce que l'utilisateur voit d'un objet fabriqué, ses vérifications et le verdict
qui en sort, l'avis de l'IA quand il le demande, et ses décisions.

Quatre décisions, toutes réelles :
- garder : l'objet entre dans la collection du projet ; s'annule ;
- jeter : l'objet est écarté, avec un motif gardé sur l'objet (« Jeté · Proportions ») ; s'annule, et le motif
  s'efface ;
- refaire : l'objet revient au Look, pour choisir une autre image ou une autre version (gratuit) ;
- corriger : l'app redessine 4 nouveaux looks en tenant compte des remarques, puis l'objet revient au Look
  (objets faits par IA seulement : un objet fait par script se règle par ses variantes).

Revenir sur un objet d'un projet dont l'essai est accepté se confirme d'abord (`CONFIRMER_RETOUR`) : l'essai sera à
refaire.

L'onglet « Vérifications » et le verdict disent le même compte : une ligne par contrôle exécuté du cahier des
charges (rapport.json), puis la taille, la pose au sol et le centrage mesurés sur le fichier 3D lui-même ; le verdict
relève les lignes en défaut. Rien n'est inventé : sans avis de l'IA demandé, il n'y a pas d'avis.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from api import config as cfgmod
from api import db
from api.adapters import get_meshy
from api.services import (
    a_valider,
    accords,
    adresses,
    avis,
    couts,
    evenements,
    fabrication,
    facons,
    plafond,
    references,
    refus,
)
from api.services import lots as lots_svc
from pipeline import validate

DECISIONS = ("garder", "jeter", "refaire", "corriger", "annuler")
# Les motifs d'un objet jeté (clé gardée sur l'objet), avec les mots de l'écran.
MOTIFS_JET = {
    "proportions": "Proportions",
    "details_flous": "Détails flous",
    "ne_ressemble_pas": "Ne ressemble pas au look",
    "hors_style": "Hors du style",
    "inutile": "Inutile",
}
JETES_CITES = 20  # les objets jetés avec un motif qu'une demande de liste cite, les plus récents
PRECISION_M = (
    0.003  # posé au sol à 3 mm près ; deux objets de l'Essai se chevauchent au-delà de 3 mm
)
CONFIRMER_RETOUR = "L'essai accepté sera à refaire. Revenir dessus ?"
# Ce que la consigne de l'app ajoute avant les remarques de « Corriger ».
CORRECTIONS = " Corrections demandées : "

# Les mots de l'écran pour chaque contrôle du rapport. « Dimensions » n'a pas de ligne à lui : il juge la ligne de
# taille. « Critique IA » n'est jamais une vérification : l'avis de l'IA a son onglet.
_BIEN = {
    "Maillage fermé": "Forme fermée, sans trou",
    "Pièces flottantes": "Aucune pièce détachée",
    "Normales": "Surfaces bien orientées",
    "Polycount": "Assez léger pour un jeu",
    "Symétrie": "Symétrie respectée",
    "UV": "Texture bien dépliée",
    "Densité de texels": "Texture d'une netteté régulière",
    "Export": "Fichiers .glb et .fbx complets",
    "Conformité du fichier": "Fichier conforme au format glTF",
    "Rendus": "Les 5 vues et la planche sont prêtes",
}
_PAS_BIEN = {
    "Maillage fermé": "La forme a des trous",
    "Pièces flottantes": "Des pièces flottent à côté de l'objet",
    "Normales": "Des surfaces sont à l'envers",
    "Polycount": "Trop de triangles pour un jeu",
    "Symétrie": "La symétrie n'est pas respectée",
    "UV": "La texture est mal dépliée",
    "Densité de texels": "La netteté de la texture varie trop",
    "Export": "Un fichier .glb ou .fbx est incomplet",
    "Conformité du fichier": "Le fichier n'est pas conforme au format glTF",
    "Rendus": "Il manque des vues ou la planche",
}
_NON_EXECUTES = ("non exécuté", "non demandée")


class DecisionImpossible(RuntimeError):
    """La décision ne s'applique pas à l'état de l'objet (409)."""


# --- fichiers ----------------------------------------------------------------------------------------------


def _dossier_asset(essai: dict) -> Path:
    return fabrication.dossier_essai(essai) / "asset"


def glb_essai(essai: dict) -> Path | None:
    """Le fichier .glb fini d'une fabrication (niveaux de détail et collision), ou None."""
    return next(iter(sorted(_dossier_asset(essai).glob("*.glb"))), None)


def modele_public(essai_id: int) -> Path:
    """Le fichier .glb d'un essai, servi à l'afficheur 3D."""
    conn = db.connexion()
    try:
        essai = db.une(conn, "SELECT * FROM essais WHERE id = ?", (essai_id,))
    finally:
        conn.close()
    glb = glb_essai(essai) if essai else None
    if glb is None:
        raise FileNotFoundError(f"modèle de la fabrication {essai_id}")
    return glb


def _json(chemin: Path) -> dict:
    try:
        return json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def rapport_essai(essai: dict) -> dict:
    """Le rapport des contrôles d'une fabrication (rapport.json), vide s'il ne se lit pas."""
    return _json(_dossier_asset(essai) / "rapport.json")


# --- mesures et verdict ------------------------------------------------------------------------------------


def mesurer(glb: Path) -> dict[str, Any] | None:
    """Mesures sur le LOD0 du fichier : taille, pied au sol, écart du point d'ancrage, triangles, et la boîte qui
    l'enferme (`mini`, `maxi`, autour de son point d'ancrage). None si le fichier ne se lit pas.
    """
    try:
        mesh = validate.maillage_par_suffixe(validate.charger_maillages(glb), "_LOD0")
    # Un fichier illisible ne doit pas casser l'écran : le verdict le dit.
    except Exception:  # noqa: BLE001
        return None
    if mesh is None or len(mesh.vertices) == 0:
        return None
    mini, maxi = mesh.bounds
    taille = maxi - mini
    centre = (maxi + mini) / 2
    # Repère de l'app : Z en haut, face avant vers -Y.
    return {
        "largeur": float(taille[0]),
        "profondeur": float(taille[1]),
        "hauteur": float(taille[2]),
        "pied": float(mini[2]),
        "decalage": float((centre[0] ** 2 + centre[1] ** 2) ** 0.5),
        "triangles": len(mesh.faces),
        "mini": [float(v) for v in mini],
        "maxi": [float(v) for v in maxi],
    }


def tolerance_ancrage(largeur: float, profondeur: float) -> float:
    """L'écart toléré entre le point d'ancrage et le centre du pied d'un objet, en mètres."""
    return max(0.004, max(largeur, profondeur) * 0.03)


def cm(v: float) -> str:
    return f"{abs(v) * 100:.1f}".replace(".", ",") + " cm"


def metre(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def _ligne(texte: str, ok: bool, detail: str = "") -> dict:
    return {"texte": texte, "ok": ok, "detail": detail}


def verifications(controles: list[dict], mesure: dict | None) -> dict:
    """L'onglet « Vérifications » : une ligne par contrôle exécuté du rapport, en mots de l'écran (le détail technique à
    part), puis la taille, la pose au sol et le centrage mesurés sur le fichier ; et leur compte, que le verdict
    reprend tel quel."""
    lignes: list[dict] = []
    dimensions = None
    for c in controles:
        nom = c.get("nom")
        if c.get("etat") in _NON_EXECUTES or nom == "Critique IA":
            continue
        if nom == "Dimensions":
            dimensions = c
            continue
        ok = bool(c.get("ok"))
        texte = (_BIEN if ok else _PAS_BIEN).get(nom) or (str(nom) if ok else f"{nom} : à revoir")
        lignes.append(_ligne(texte, ok, str(c.get("detail") or "")))
    if mesure is None:
        lignes.append(
            _ligne(
                "Le fichier 3D n'a pas pu être mesuré",
                False,
                "son niveau de détail le plus fin (LOD0) ne se lit pas",
            )
        )
    else:
        taille = (
            f"Taille : {metre(mesure['largeur'])} × {metre(mesure['profondeur'])} × "
            f"{metre(mesure['hauteur'])} m"
        )
        # Mesurée sur le fichier, jugée par le contrôle « Dimensions » quand il a tourné.
        ok = dimensions is None or bool(dimensions.get("ok"))
        lignes.append(
            _ligne(
                taille if ok else f"{taille}, hors de la fourchette du style",
                ok,
                str((dimensions or {}).get("detail") or ""),
            )
        )
        pied = mesure["pied"]
        tolere = f"à {cm(PRECISION_M)} près"
        if abs(pied) <= PRECISION_M:
            lignes.append(_ligne("Posé au sol", True, tolere))
        elif pied > 0:
            lignes.append(_ligne(f"Flotte à {cm(pied)} au-dessus du sol", False, tolere))
        else:
            lignes.append(_ligne(f"Enfoncé de {cm(pied)} sous le sol", False, tolere))
        tolerance = tolerance_ancrage(mesure["largeur"], mesure["profondeur"])
        tolere = f"écart toléré : {cm(tolerance)}"
        if mesure["decalage"] <= tolerance:
            lignes.append(_ligne("Centré sur son point d'ancrage", True, tolere))
        else:
            lignes.append(
                _ligne(f"Point d'ancrage décalé de {cm(mesure['decalage'])}", False, tolere)
            )
    reussies = sum(1 for x in lignes if x["ok"])
    return {
        "compte": f"{reussies} réussie{'s' if reussies > 1 else ''} sur {len(lignes)}",
        "reussies": reussies,
        "total": len(lignes),
        "lignes": lignes,
    }


def verdict(verifs: dict) -> dict:
    """« Prêt à garder » ou « À regarder avant de garder » : le compte de l'onglet « Vérifications », et ses lignes en
    défaut, dans l'ordre de l'onglet."""
    raisons = [x for x in verifs["lignes"] if not x["ok"]]
    return {
        "etat": "attention" if raisons else "ok",
        "compte": verifs["compte"],
        "raisons": raisons,
    }


# --- lecture -----------------------------------------------------------------------------------------------


def _etat(o: dict) -> str:
    if o.get("en_echec"):
        # Sa dernière fabrication a échoué et rien ne tourne pour lui : il attend un geste à la Fabrication.
        return "en_echec"
    if o["etape"] == "brief":
        # Sa liste n'est pas validée : il n'est jamais allé au Look.
        return "objets"
    return {"revue": "a_valider", "garde": "garde", "rejete": "jete"}.get(
        o["etape"], "en_fabrication" if o["etape"] in fabrication.ETAPES else "look"
    )


def _jamais_lances(conn: sqlite3.Connection, objets: list[dict]) -> set[int]:
    """Les objets qui ne sont jamais passés par la fabrication : à l'étape Objets, ou au Look sans aucune fabrication.
    La Validation ne les montre pas ; un objet au Look après une fabrication y est « Retourné au Look ».
    """
    avant = [o["id"] for o in objets if o["etape"] in ("brief", "references")]
    if not avant:
        return set()
    fabriques = {
        r["objet_id"]
        for r in db.toutes(
            conn,
            f"SELECT DISTINCT objet_id FROM essais WHERE objet_id IN ({', '.join('?' * len(avant))})",
            tuple(avant),
        )
    }
    return set(avant) - fabriques


def _nombre(n: int, un: str, plusieurs: str) -> str:
    return f"{n} {plusieurs if n > 1 else un}"


def reste_a_decider(objets: list[dict]) -> str | None:
    """Le compte de ce qui reste à décider, le même à la Validation et à l'Essai : « 2 objets à valider, 1 en échec,
    1 encore en fabrication, 1 encore au Look », ou None quand chaque objet fabriqué est gardé ou jeté. `objets` :
    ceux du projet (`lots.objets_du_lot`) ; les objets repris de la Bibliothèque ne se décident pas ici. Un objet en
    échec ne compte pas « en fabrication » : rien ne tourne pour lui ; un objet dont la liste n'est pas validée est
    « encore à l'étape Objets », jamais au Look.
    """
    etats = [_etat(o) for o in lots_svc._fabriques(objets)]
    parties = []
    if n := etats.count("a_valider"):
        parties.append(_nombre(n, "objet à valider", "objets à valider"))
    if n := etats.count("en_echec"):
        parties.append(f"{n} en échec")
    if n := etats.count("en_fabrication"):
        parties.append(f"{n} encore en fabrication")
    if n := etats.count("look"):
        parties.append(f"{n} encore au Look")
    if n := etats.count("objets"):
        parties.append(f"{n} encore à l'étape Objets")
    return ", ".join(parties) or None


def _decision_texte(etat: str, motif: str | None) -> str | None:
    if etat == "garde":
        return "Gardé"
    if etat == "jete":
        return f"Jeté · {MOTIFS_JET[motif]}" if motif in MOTIFS_JET else "Jeté"
    return None


def _faite_en_simule(o: dict, essai: dict) -> bool:
    """La fabrication a été faite par Meshy simulé : c'est elle qui le note (`source_json`), pas le mode du jour.
    Un objet fait par script n'a rien de simulé."""
    return o["voie"] == "ia" and bool(json.loads(essai.get("source_json") or "{}").get("simule"))


def _source(o: dict, essai: dict) -> str:
    """D'où vient l'objet, en toutes lettres et sans accord avec son nom : « Fabrication n° 1 · par Meshy, d'après
    ton look ». Fait par Meshy simulé, il le dit (`_faite_en_simule`)."""
    fabrication = f"Fabrication n° {essai['numero']}"
    if o["voie"] == "ia":
        meshy = "Meshy (simulé)" if _faite_en_simule(o, essai) else "Meshy"
        return f"{fabrication} · par {meshy}, d'après ton look"
    return f"{fabrication} · par script ({o['generateur'] or 'sans nom'})"


def _objet_vue(conn: sqlite3.Connection, cfg: dict | None, o: dict) -> dict:
    cfg = cfg if cfg is not None else cfgmod.charger()
    etat = _etat(o)
    # « Redessiner les looks · 12 crédits » : les 4 images que « Corriger » commande, au tarif de Meshy. Au-delà du
    # plafond Meshy, le bouton le dit (« dépasse ton plafond Meshy de 6 ») et ne se clique pas ; le refus du serveur
    # suit la même règle (`references.preparer_dans`).
    correction = get_meshy(cfg).credits_image * references.PAR_SERIE if o["voie"] == "ia" else 0
    depasse = plafond.depassement(conn, cfg, correction)
    motif = o.get("motif_jet") if etat == "jete" and o.get("motif_jet") in MOTIFS_JET else None
    vue: dict[str, Any] = {
        "id": o["id"],
        "nom": o["nom"],
        "voie": o["voie"],
        "etat": etat,
        "decision_texte": _decision_texte(etat, motif),
        "motif": motif,
        "peut_annuler": etat in ("garde", "jete"),
        "peut_corriger": o["voie"] == "ia",
        "credits_correction": correction,
        "correction_depasse": plafond.texte_depasse(depasse) if depasse else None,
        "modele": None,
        "reference": None,
        "vues": [],
        "planche": None,
        "verifications": None,
        "verdict": None,
        "faits": None,
        "source": None,
        "avis": None,
        "essai_id": None,
        # Jeté, il peut repartir par l'autre façon, au prix affiché (« Refaire par IA · 42 crédits »).
        "actions": (
            facons.actions(conn, cfg, o["lot_id"], o) if etat == "jete" and cfg is not None else []
        ),
        # Ses fabrications, de la n° 1 à la dernière : leur façon, et ce qu'elles sont devenues.
        "histoire": facons.histoire(conn, o),
    }
    if o.get("reference_id"):
        vue["reference"] = f"/api/fichiers/references/{o['reference_id']}"
    if etat not in ("a_valider", "garde", "jete"):
        return vue
    essai = db.une(
        conn,
        "SELECT * FROM essais WHERE objet_id = ? AND etat = 'pret' ORDER BY numero DESC LIMIT 1",
        (o["id"],),
    )
    if essai is None:
        return vue
    asset = _dossier_asset(essai)
    glb = glb_essai(essai)
    rapport = rapport_essai(essai)
    meta = _json(asset / "meta.json")
    controles = [c for c in rapport.get("controles", []) if isinstance(c, dict)]
    rendus = asset / "rendus"
    verifs = verifications(controles, mesurer(glb) if glb else None)
    cout = couts.credits_meshy_objet(conn, o["lot_id"], o["id"])
    vue.update(
        {
            "essai_id": essai["id"],
            "source": _source(o, essai),
            "modele": f"/api/fichiers/essais/{essai['id']}/modele.glb" if glb else None,
            "vues": [
                {"nom": n, "url": f"/api/fichiers/essais/{essai['id']}/{n}.png"}
                for n in validate.VUES
                if (rendus / f"{n}.png").is_file()
            ],
            "planche": (
                f"/api/fichiers/essais/{essai['id']}/planche.png"
                if (rendus / "planche.png").is_file()
                else None
            ),
            "verifications": verifs,
            "verdict": verdict(verifs),
            "faits": {
                "dimensions_m": meta.get("dimensions_m"),
                "tris": {
                    "lod0": meta.get("tris_lod0"),
                    "lod1": meta.get("tris_lod1"),
                    "lod2": meta.get("tris_lod2"),
                },
                # Tout ce que l'objet a coûté, pas sa dernière fabrication seule : ses images du Look et toutes ses
                # fabrications. Dès qu'une part en a été dépensée en simulé, le coût le dit : « 42 crédits (simulé) ».
                "credits": cout["credits"],
                "credits_simules": cout["simule"],
                "nombre_essais": int(essai["numero"]),
            },
            "avis": avis.vue(conn, cfg, essai),
        }
    )
    return vue


def vue(conn: sqlite3.Connection, lot_id: int, cfg: dict | None = None) -> dict:
    """L'écran Validation : chaque objet fabriqué, ce qui reste à décider (le compte que l'Essai reprend), et la fin
    quand tout est décidé (essayer les objets gardés, ou archiver un projet qui n'en garde aucun).
    """
    lot = lots_svc._ligne(conn, lot_id)
    cfg = cfg if cfg is not None else cfgmod.charger()
    tous = lots_svc.objets_du_lot(conn, lot_id)
    # Seuls les objets qui ont au moins une fabrication : un objet jamais lancé n'a rien à valider.
    jamais_lances = _jamais_lances(conn, tous)
    objets = [
        _objet_vue(conn, cfg, o) for o in lots_svc._fabriques(tous) if o["id"] not in jamais_lances
    ]
    compte = {
        e: sum(1 for o in objets if o["etat"] == e)
        for e in ("a_valider", "garde", "jete", "en_fabrication", "en_echec", "look")
    }
    texte = reste_a_decider(tous)
    gardes = lots_svc.objets_gardes(conn, lot_id, tous)
    fin = None
    if texte is None and (objets or gardes):
        fin = (
            {
                "titre": "Tout est validé",
                "actions": [
                    {
                        "texte": "Essayer les objets ensemble →",
                        "vers": adresses.projet(lot_id, "essai"),
                    }
                ],
            }
            if gardes
            else {
                "titre": lots_svc.AUCUN_GARDE,
                # Archivé depuis cet écran, le projet se désarchive d'ici aussi.
                "actions": [
                    (
                        lots_svc.action_desarchiver(lot_id)
                        if lot["etat"] == "archive"
                        else lots_svc.action_archiver(lot_id)
                    )
                ],
            }
        )
    return {
        "lot_id": lot_id,
        "objets": objets,
        "resume": {
            "total": len(objets),
            "a_valider": compte["a_valider"],
            "gardes": compte["garde"],
            "jetes": compte["jete"],
            "pas_prets": compte["en_fabrication"] + compte["en_echec"] + compte["look"],
            "texte": texte,
        },
        # Tout est décidé, objets jamais lancés compris.
        "termine": bool(objets) and texte is None,
        "fin": fin,
        "confirmation_retour": CONFIRMER_RETOUR if lot.get("essai_fait") else None,
        "collection": _nom_collection(lot),
    }


def jetes_avec_motif(
    conn: sqlite3.Connection, style_id: int | None, limite: int = JETES_CITES
) -> list[dict]:
    """Les objets jetés avec un motif dans les projets du même style (sa famille : toutes ses versions), les plus
    récents d'abord : [{"nom", "motif"}], le motif en mots de l'écran. Un motif effacé (« Revenir dessus ») n'y est
    plus. Un objet jeté puis refait d'une autre façon y reste tant qu'il n'est pas gardé.
    """
    if style_id is None:
        return []
    cles = list(MOTIFS_JET)
    rows = db.toutes(
        conn,
        "SELECT o.nom, o.motif_jet FROM objets o JOIN lots l ON l.id = o.lot_id JOIN styles s ON s.id = l.style_id "
        "WHERE COALESCE(s.racine_id, s.id) = (SELECT COALESCE(racine_id, id) FROM styles WHERE id = ?) "
        f"AND o.etape != 'garde' AND o.retire = 0 AND o.motif_jet IN ({', '.join('?' for _ in cles)}) "
        "ORDER BY o.jete_le DESC, o.id DESC LIMIT ?",
        (style_id, *cles, limite),
    )
    return [{"nom": r["nom"], "motif": MOTIFS_JET[r["motif_jet"]]} for r in rows]


# --- décisions ---------------------------------------------------------------------------------------------


def _nom_collection(lot: dict) -> str:
    return lots_svc.nom_ou_numero(lot)


def _objet(conn: sqlite3.Connection, lot_id: int, objet_id: int) -> dict:
    for o in lots_svc.objets_du_lot(conn, lot_id):
        if o["id"] == objet_id:
            return o
    raise lots_svc.LotIntrouvable(f"objet {objet_id} introuvable dans le projet {lot_id}")


def _asset(conn: sqlite3.Connection, objet_id: int) -> dict | None:
    return db.une(conn, "SELECT * FROM assets WHERE objet_id = ?", (objet_id,))


def _collection(conn: sqlite3.Connection, lot: dict) -> int:
    nom = _nom_collection(lot)
    existante = db.une(conn, "SELECT id FROM collections WHERE nom = ?", (nom,))
    return int(existante["id"]) if existante else db.inserer(conn, "collections", {"nom": nom})


def _a_l_heure(iso: str) -> str:
    """« à 10 h 12 » : l'heure de la machine, sans zéro devant, les minutes sur deux chiffres ; une décision d'un autre
    jour dit le jour : « le 9 déc. à 10 h 12 »."""
    t = datetime.fromisoformat(iso).astimezone()
    heure = f"à {t.hour} h {t.minute:02d}"
    if t.date() == datetime.fromisoformat(db.maintenant()).astimezone().date():
        return heure
    return f"le {lots_svc._date_courte(iso)} {heure}"


def deja_decide(o: dict) -> str | None:
    """Ce qu'un second onglet entend d'un objet déjà décidé : « Déjà gardé à 10 h 12 », « Déjà jeté à 10 h 12 ·
    Proportions » (l'heure de la décision, gardée avec l'objet : `decide_le`) ; None pour un objet qui n'est ni gardé
    ni jeté."""
    if o["etape"] not in ("garde", "rejete"):
        return None
    texte = "Déjà gardé" if o["etape"] == "garde" else "Déjà jeté"
    if o.get("decide_le"):
        texte += f" {_a_l_heure(o['decide_le'])}"
    if o["etape"] == "rejete" and o.get("motif_jet") in MOTIFS_JET:
        texte += f" · {MOTIFS_JET[o['motif_jet']]}"
    return texte


# Ce que répond « Revenir dessus » sur un objet qu'un autre onglet a déjà remis à valider.
DEJA_A_VALIDER = "Déjà remis à valider"


def _exiger(o: dict, *etapes: str, action: str) -> None:
    """La décision ne vaut que pour un objet à l'une de ces étapes ; sinon refusée (409) en disant où il en est :
    déjà gardé ou jeté, et quand, ou déjà reparti au Look."""
    if o["etape"] in etapes:
        return
    if deja := deja_decide(o):
        verbe = {"Garder": "le garder", "Jeter": "le jeter"}.get(action)
        raise DecisionImpossible(
            f"{deja} : reviens dessus pour {verbe}" if verbe else f"{action} : {deja}"
        )
    if o["etape"] == "references":
        raise DecisionImpossible(f"{action} : cet objet est déjà reparti au Look")
    raise DecisionImpossible(f"{action} : cet objet n'est pas à valider")


def _remarques_trop_longues(place: int, notes: list[str] | None, texte: str | None) -> refus.Refus:
    """Le refus de « Corriger » quand la consigne dépasserait sa limite : la règle vraie pour le champ qui la dit. Les
    défauts pointés passent avant tes remarques (« 1. … 2. … », un espace entre chacun) : sous « Tes remarques », la
    place qu'ils laissent, et ce que le champ compte (comme son compteur) ; quand ils dépassent seuls, sous les défauts
    pointés, ce qu'ils peuvent compter."""
    defauts = [
        (i, " ".join(n.split())) for i, n in enumerate(notes or [], start=1) if n and n.strip()
    ]
    pointes = " ".join(f"{i}. {n}" for i, n in defauts)
    if len(pointes) > place:
        ecrits = sum(len(n) for _, n in defauts)
        maximum = refus.nombre(max(0, place - (len(pointes) - ecrits)))
        return refus.Refus(
            {
                "notes": f"Les défauts pointés comptent {maximum} caractères au plus "
                f"({refus.nombre(ecrits)} aujourd'hui)"
            },
            f"Tes défauts pointés sont trop longs : {maximum} caractères au plus",
        )
    maximum = refus.nombre(max(0, place - len(pointes) - (1 if pointes else 0)))
    return refus.Refus(
        {"texte": f"{maximum} caractères au plus ({refus.nombre(len(texte or ''))} aujourd'hui)"},
        f"Tes remarques sont trop longues : {maximum} caractères au plus",
    )


def decider(
    conn: sqlite3.Connection,
    cfg: dict,
    lot_id: int,
    objet_id: int,
    decision: str,
    *,
    motif: str | None = None,
    notes: list[str] | None = None,
    texte: str | None = None,
    confirme: bool = False,
) -> dict:
    """Applique une décision et renvoie l'objet relu. DecisionImpossible (409) si elle ne convient pas à son état, ou,
    pour revenir sur un objet d'un projet dont l'essai est accepté, tant que ce n'est pas confirmé (`confirme`) :
    l'essai sera à refaire, et rien ne change sans confirmation.

    Un objet déjà décidé ailleurs (un autre onglet, un autre appareil) : l'état se relit et la décision s'écrit dans
    une seule transaction. La même décision répond sans erreur, l'objet relu, avec ce qui a été décidé et quand
    (« Déjà gardé à 10 h 12 », `deja`) et sans rien écrire de nouveau ; une décision contraire est refusée en le
    disant (« Déjà gardé à 10 h 12 : reviens dessus pour le jeter »). « Corriger » envoyé deux fois ne commande
    qu'une série."""
    if decision not in DECISIONS:
        raise ValueError(f"décision inconnue : {decision} (attendu : {', '.join(DECISIONS)})")
    lot = lots_svc._ligne(conn, lot_id)
    _objet(conn, lot_id, objet_id)
    style = None
    if decision == "corriger":
        _, style = references._style_du_lot(
            conn, lot
        )  # le fichier du style, avant de prendre la main
    maintenant = db.maintenant()
    annonce = None
    deja = False

    with db.transaction(conn):
        o = _objet(conn, lot_id, objet_id)
        meme_sens = {"garder": "garde", "jeter": "rejete", "annuler": "revue"}.get(decision)
        if o["etape"] == meme_sens:
            # Déjà décidé ainsi, ailleurs : rien ne s'écrit de nouveau, l'écran se relit.
            deja = True
            annonce = deja_decide(o) or DEJA_A_VALIDER
        elif decision == "garder":
            _garder(conn, lot, o, maintenant)
            # Le nom du projet se cite entre guillemets : « Amphore gardée dans « Port de pêche » ».
            annonce = accords.dit(
                o["nom"], o["genre_nom"], "gardé", "gardée", f" dans « {_nom_collection(lot)} »"
            )
        elif decision == "jeter":
            annonce = _jeter(conn, o, motif, maintenant)
        elif decision == "annuler":
            _exiger(o, "garde", "rejete", action="Annuler")
            if lot.get("essai_fait") and not confirme:
                raise DecisionImpossible(CONFIRMER_RETOUR)
            _annuler(conn, lot, o, maintenant)
        else:  # refaire, corriger : l'objet revient au Look
            _refaire(conn, cfg, lot, o, decision, style, notes, texte)
        if not deja:
            lots_svc.synchroniser_etat(conn, lot_id)
            # Un objet décidé, ou reparti au Look, n'attend plus ; revenu d'une décision, il attend de nouveau : la
            # notification du projet (« 2 objets à valider · … ») suit le compte.
            a_valider.suivre(conn, lot_id)
    # Ce que l'écran dit de la décision, accordé avec l'objet : « Amphore gardée dans « Port de pêche » ».
    return {
        **_objet_vue(conn, cfg, _objet(conn, lot_id, objet_id)),
        "annonce": annonce,
        "deja": deja,
    }


def _garder(conn: sqlite3.Connection, lot: dict, o: dict, maintenant: str) -> None:
    _exiger(o, "revue", action="Garder")
    asset = _asset(conn, o["id"])
    conn.execute(
        "UPDATE objets SET etape = 'garde', decide_le = ? WHERE id = ?", (maintenant, o["id"])
    )
    if asset:
        conn.execute(
            "UPDATE assets SET statut = 'garde', maj_le = ? WHERE id = ?",
            (maintenant, asset["id"]),
        )
        conn.execute(
            "INSERT OR IGNORE INTO collections_assets(collection_id, asset_id) VALUES (?, ?)",
            (_collection(conn, lot), asset["id"]),
        )
    evenements.ecrire(
        conn,
        "objet_garde",
        accords.dit(o["nom"], o["genre_nom"], "gardé", "gardée"),
        f"dans {_nom_collection(lot)}",
        niveau="info",
        lot_id=lot["id"],
        objet_id=o["id"],
    )


def _jeter(conn: sqlite3.Connection, o: dict, motif: str | None, maintenant: str) -> str:
    _exiger(o, "revue", action="Jeter")
    if motif is not None and motif not in MOTIFS_JET:
        raise ValueError(f"motif inconnu : {motif} (attendu : {', '.join(MOTIFS_JET)})")
    asset = _asset(conn, o["id"])
    conn.execute(
        "UPDATE objets SET etape = 'rejete', motif_jet = ?, jete_le = ?, decide_le = ? WHERE id = ?",
        (motif, maintenant, maintenant, o["id"]),
    )
    if asset:
        conn.execute(
            "UPDATE assets SET statut = 'archive', maj_le = ? WHERE id = ?",
            (maintenant, asset["id"]),
        )
    # Le jet est gardé avec la fabrication jetée : l'histoire de l'objet le relit s'il est refait.
    conn.execute(
        "UPDATE essais SET jet_json = ? WHERE id = (SELECT id FROM essais WHERE objet_id = ? "
        "AND etat = 'pret' ORDER BY numero DESC LIMIT 1)",
        (json.dumps({"le": maintenant, "motif": motif}), o["id"]),
    )
    annonce = accords.dit(o["nom"], o["genre_nom"], "jeté", "jetée")
    evenements.ecrire(
        conn,
        "objet_jete",
        annonce,
        f"motif : {motif}" if motif else "",
        niveau="info",
        lot_id=o["lot_id"],
        objet_id=o["id"],
    )
    return annonce


def _annuler(conn: sqlite3.Connection, lot: dict, o: dict, maintenant: str) -> None:
    asset = _asset(conn, o["id"])
    # L'objet n'est plus décidé : synchroniser_etat (en fin de décision) fait refaire l'essai avant le Jeu. Le motif
    # d'un objet jeté s'efface avec la décision, et son heure.
    conn.execute(
        "UPDATE objets SET etape = 'revue', motif_jet = NULL, jete_le = NULL, decide_le = NULL "
        "WHERE id = ?",
        (o["id"],),
    )
    conn.execute(
        "UPDATE essais SET jet_json = NULL WHERE id = (SELECT id FROM essais WHERE objet_id = ? "
        "AND etat = 'pret' ORDER BY numero DESC LIMIT 1)",
        (o["id"],),
    )
    if asset:
        conn.execute(
            "UPDATE assets SET statut = 'revue', maj_le = ? WHERE id = ?",
            (maintenant, asset["id"]),
        )
        conn.execute(
            "DELETE FROM collections_assets WHERE asset_id = ? AND collection_id IN "
            "(SELECT id FROM collections WHERE nom = ?)",
            (asset["id"], _nom_collection(lot)),
        )


def _refaire(
    conn: sqlite3.Connection,
    cfg: dict,
    lot: dict,
    o: dict,
    decision: str,
    style,
    notes: list[str] | None,
    texte: str | None,
) -> None:
    """« Refaire » et « Corriger » : l'objet revient au Look ; « Corriger » y demande 4 nouvelles images d'après tes
    remarques, dans la même transaction (envoyé deux fois, il ne commande qu'une série)."""
    _exiger(o, "revue", action="Refaire" if decision == "refaire" else "Corriger")
    if decision == "corriger":
        if o["voie"] != "ia":
            raise DecisionImpossible(
                "Corriger : un objet fait par script se règle par ses versions, utilise « Refaire »"
            )
        remarques = " ".join(
            " ".join(
                [
                    *(
                        f"{i}. {n.strip()}"
                        for i, n in enumerate(notes or [], start=1)
                        if n and n.strip()
                    ),
                    (texte or "").strip(),
                ]
            ).split()
        )
        if not remarques:
            raise ValueError(
                "Corriger : dis ce qui ne va pas (pointe un défaut ou écris une phrase)"
            )
        defaut = references.consigne_par_defaut(style, o)
        consigne = f"{defaut}{CORRECTIONS}{remarques}"
        if len(consigne) > references.MAX_CONSIGNE:
            # La consigne de l'app passe d'abord ; la place qui reste va aux défauts pointés, puis à tes remarques.
            raise _remarques_trop_longues(
                references.MAX_CONSIGNE - len(defaut) - len(CORRECTIONS), notes, texte
            )
        conn.execute("UPDATE objets SET consigne = ? WHERE id = ?", (consigne, o["id"]))
    conn.execute("UPDATE objets SET etape = 'references' WHERE id = ?", (o["id"],))
    conn.execute("UPDATE pieces SET etape = 'references' WHERE objet_id = ?", (o["id"],))
    evenements.ecrire(
        conn,
        "objet_refait",
        f"{o['nom']} : retour au Look",
        "avec tes remarques" if decision == "corriger" else "",
        niveau="info",
        lot_id=lot["id"],
        objet_id=o["id"],
    )
    if decision == "corriger":
        relu = _objet(conn, lot["id"], o["id"])
        references.preparer_dans(conn, cfg, lot["id"], relu, style)
