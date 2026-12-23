"""Lots (B1) : création, liste par état, étape calculée depuis les objets, duplication, validation du brief.

L'étape d'un lot est celle de son objet le moins avancé (correction 6) ; les objets réutilisés et hors
périmètre ne comptent pas. Rien n'est inventé : un lot sans objet est à la première étape.

Six étapes pour l'utilisateur (maquette v4) : Objets, Look, Fabrication, Validation, Essai, Jeu. Les clés techniques
(brief, references, generation, revue) ne changent pas : seuls les libellés ont changé. Quand tous les objets sont
décidés, le projet passe à l'Essai (5), puis au Jeu (6) une fois l'essai accepté, puis il est Terminé (7) une fois
le pack téléchargé. Un objet repris de la Bibliothèque ne fait pas attendre l'étape : un projet qui n'a que des objets
repris passe à l'Essai dès sa liste validée.

Un projet dont aucun objet n'est gardé s'arrête à l'Essai sans rien à essayer : sa ligne dit « Aucun objet gardé » et
propose « Revenir dessus » ou « Archiver ce projet ». Archivé, un projet n'est plus que sous le filtre « Archivés » ;
« Désarchiver » le remet à l'étape où il en était.

Un objet est « en échec » quand sa dernière fabrication a échoué et qu'aucun travail ne tourne pour lui : il ne compte
jamais « en cours ». La ligne d'un projet dit ce qui l'attend, dans l'ordre : un objet en échec, des objets à valider,
un look à choisir, un pack à télécharger ; sinon l'app travaille seule (« En fabrication »). « À toi de jouer » (le
filtre `a_toi`, l'accueil, le badge du menu) : les projets en cours qui attendent un geste.

Un projet dont tous les objets sont retirés après leur lancement reste à la Fabrication, où ils se remettent :
sa ligne dit « Tous ses objets sont retirés », avec « Reprendre ».
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime

from api import chemins, db
from api.services import accords, adresses, couts, evenements, gestes, plafond, refus, styles
from api.services.routage import VOIES_PAS_CONSTRUITES, VOIES_SANS_FABRICATION

RANG = {
    "brief": 1,
    "references": 2,
    "generation": 3,
    "finition": 3,
    "tests": 3,
    "rendus": 3,
    "revue": 4,
    "garde": 5,
    "rejete": 5,
    "archive": 5,
}
ETAPES = ("brief", "references", "generation", "revue", "essai", "jeu")
LIBELLES_ETAPES = {
    "brief": "Objets",
    "references": "Look",
    "generation": "Fabrication",
    "revue": "Validation",
    "essai": "Essai",
    "jeu": "Jeu",
}
TERMINE = len(ETAPES) + 1  # 7
DEJA_BIBLIOTHEQUE = "Déjà dans ta bibliothèque"  # la marque d'un objet repris, à l'Essai et au Jeu
GROUPES = ("tous", "en_cours", "termines", "brouillons", "archives", "a_toi")
AUCUN_GARDE = "Aucun objet gardé"
TOUS_RETIRES = "Tous ses objets sont retirés"
# Ce que dit la question d'un geste qui change les objets d'un projet dont l'essai est accepté.
ESSAI_A_REFAIRE = "L'essai accepté sera à refaire."
EN_FABRICATION = "En fabrication"  # la ligne d'un projet où l'app travaille seule : rien n'attend


class LotIntrouvable(LookupError):
    pass


class BriefIncomplet(ValueError):
    pass


class ArchivageImpossible(RuntimeError):
    """Le projet ne s'archive pas (409) : un travail du projet attend ou tourne, ou il garde un objet."""


class RetraitImpossible(RuntimeError):
    """« Retirer du projet » ou « Remettre dans le projet » refusé (409). Sans confirmation, le message du retrait
    est la question à poser."""


# --- lecture ---------------------------------------------------------------------


def _ligne(conn: sqlite3.Connection, lot_id: int) -> dict:
    r = db.une(conn, "SELECT * FROM lots WHERE id = ?", (lot_id,))
    if r is None:
        raise LotIntrouvable(f"projet {lot_id} introuvable")
    return r


def _echoues(conn: sqlite3.Connection, lot_id: int) -> set[int]:
    """Les objets du lot dont la dernière fabrication a échoué, sans travail en file ni en cours pour eux."""
    return {
        r["id"]
        for r in db.toutes(
            conn,
            """
            SELECT o.id FROM objets o JOIN essais e ON e.objet_id = o.id
            WHERE o.lot_id = ? AND e.etat = 'echec'
              AND e.numero = (SELECT MAX(numero) FROM essais WHERE objet_id = o.id)
              AND NOT EXISTS (SELECT 1 FROM taches t WHERE t.objet_id = o.id
                              AND t.etat IN ('en_attente', 'en_cours'))""",
            (lot_id,),
        )
    }


def objets_du_lot(conn: sqlite3.Connection, lot_id: int) -> list[dict]:
    """Les objets du lot, dans l'ordre de sa liste. `en_echec` : l'objet est à la Fabrication, sa dernière fabrication
    a échoué et rien ne tourne pour lui ; il attend un geste (« Refaire », une autre image, « Retirer du projet »).
    Un objet lancé « mixte » ou « cc0 » (des données d'avant) l'est aussi : l'app ne sait pas le fabriquer ainsi, aucun
    travail ne part pour lui.
    """
    rows = db.toutes(conn, "SELECT * FROM objets WHERE lot_id = ? ORDER BY ordre, id", (lot_id,))
    echoues = _echoues(conn, lot_id)
    # Les objets dont un travail attend le plafond Meshy : le plafond qu'il attend de voir relevé.
    attente = {
        r["objet_id"]: int(r["plafond"])
        for r in db.toutes(
            conn,
            "SELECT objet_id, MAX(attend_plafond) AS plafond FROM taches WHERE lot_id = ? "
            "AND etat = 'en_attente' AND attend_plafond IS NOT NULL GROUP BY objet_id",
            (lot_id,),
        )
    }
    for r in rows:
        r["dimensions"] = json.loads(r.pop("dimensions_json") or "null")
        r["pieces"] = db.toutes(
            conn,
            "SELECT id, ordre, nom, nature, type_objet, voie, generateur, etape FROM pieces "
            "WHERE objet_id = ? ORDER BY ordre, id",
            (r["id"],),
        )
        r["materiaux"] = json.loads(r.pop("materiaux_json") or "[]")
        r["parametres"] = json.loads(r.pop("parametres_json") or "[]")
        r.pop("pieces_json", None)
        r["retire"] = bool(r["retire"])
        r["voie_forcee"] = bool(r["voie_forcee"])
        # Décrit par l'utilisateur (« + Ajouter un objet »), pas proposé par Claude.
        r["ajoute_a_la_main"] = bool(r["ajoute_a_la_main"])
        r["en_echec"] = (r["id"] in echoues or r["voie"] in VOIES_PAS_CONSTRUITES) and RANG.get(
            r["etape"], 1
        ) == 3
        # Sa commande à Meshy attend le plafond (`plafond.attendre_si_depasse`) : le plafond, en crédits ; sinon None.
        r["attend_plafond"] = attente.get(r["id"])
    return rows


def _fabriques(objets: list[dict]) -> list[dict]:
    """Les objets qui comptent pour l'étape : retenus, et pas réutilisés ni hors périmètre."""
    return [o for o in objets if not o["retire"] and o["voie"] not in VOIES_SANS_FABRICATION]


def _repris(objets: list[dict]) -> list[dict]:
    """Les objets repris de la Bibliothèque une fois la liste validée (étape « garde »), retenus."""
    return [
        o for o in objets if not o["retire"] and o["voie"] == "reutilise" and o["etape"] == "garde"
    ]


# D'où vient la taille d'un objet (`dimensions_json.source`), et ce que sa ligne en dit : celle de son type dans le
# style, celle que Claude propose, ou celle donnée à la main (sur sa ligne, ou par « + Ajouter un objet »).
TAILLE_A_LA_MAIN = "main"
ORIGINES_TAILLE = {
    "style": "du style",
    "claude": "proposée par Claude",
    TAILLE_A_LA_MAIN: "à la main",
}


def taille_a_la_main(o: dict) -> list[float] | None:
    """La taille donnée à la main à cet objet, [largeur, profondeur, hauteur] en mètres ; None quand elle vient du
    style ou de Claude. Elle passe avant celle du style pour sa consigne d'images, les réglages de son script, sa
    finition et ses contrôles ; le style reste la source par défaut (IN-04). `o` : une ligne de `objets_du_lot`, ou une
    ligne de la table."""
    dims = o["dimensions"] if "dimensions" in o else json.loads(o.get("dimensions_json") or "null")
    if not isinstance(dims, dict) or dims.get("source") != TAILLE_A_LA_MAIN:
        return None
    try:
        return [float(dims[k]) for k in ("largeur", "profondeur", "hauteur")]
    except (KeyError, TypeError, ValueError):
        return None


def est_lance(o: dict) -> bool:
    """L'objet est parti à la Fabrication (en fabrication, en échec, à valider ou décidé) : il a pu coûter, et le
    retirer du projet se confirme (`question_decoche`)."""
    return RANG.get(o["etape"], 1) >= 3


def tous_retires(objets: list[dict]) -> list[dict]:
    """Les objets retirés du projet après leur lancement (leur carte en échec, ou leur case à l'étape Objets), quand le
    projet n'en a plus d'autre (ni à fabriquer, ni repris de la Bibliothèque) : il reste à la Fabrication, où ils se
    remettent. Vide sinon."""
    if _fabriques(objets) or _repris(objets):
        return []
    return [o for o in objets if o["retire"] and est_lance(o)]


def dernier_objet(objets: list[dict], objet_id: int) -> bool:
    """Retirer cet objet laisserait le projet sans objet : ni à fabriquer, ni repris de la Bibliothèque."""
    return not _repris(objets) and [o["id"] for o in _fabriques(objets)] == [objet_id]


def etape_du_lot(objets: list[dict], lot: dict | None = None) -> int:
    """1 Objets, 2 Look, 3 Fabrication, 4 Validation : celle de l'objet le moins avancé. Tous décidés : 5 Essai,
    puis 6 Jeu quand l'essai est accepté, puis 7 Terminé quand le pack est téléchargé. Un objet repris de la
    Bibliothèque ne fait pas attendre l'étape : une liste validée faite seulement d'objets repris est à l'Essai.
    Un projet dont tous les objets sont retirés après leur lancement reste à la Fabrication (`tous_retires`).
    """
    fab = _fabriques(objets)
    if not fab and not _repris(objets):
        return 3 if tous_retires(objets) else 1
    rangs = [RANG.get(o["etape"], 1) for o in fab] or [5]
    if not all(r == 5 for r in rangs):
        return min(rangs)
    if lot is None or not lot.get("essai_fait"):
        return 5
    return 6 if not lot.get("jeu_fait") else TERMINE


def objets_gardes(
    conn: sqlite3.Connection, lot_id: int, objets: list[dict] | None = None
) -> list[dict]:
    """Les objets que le projet garde : ceux de l'Essai et du pack (une seule règle pour les deux). Ce sont les objets
    retenus gardés à la Validation, et les objets repris de la Bibliothèque une fois la liste validée, dont l'objet de
    la Bibliothèque est gardé ; jamais un jeté ni un retiré.

    Chacun : {"objet", "essai" (la fabrication qui porte ses fichiers, None si elle manque), "asset_id", "repris"}.
    Les fichiers d'un objet repris sont ceux de la version active de son objet de la Bibliothèque.
    """
    objets = objets if objets is not None else objets_du_lot(conn, lot_id)
    gardes = []
    for o in objets:
        if o["retire"] or o["etape"] != "garde" or o["voie"] == "hors_perimetre":
            continue
        if o["voie"] == "reutilise":
            asset = db.une(
                conn,
                "SELECT a.id, a.lot_id, a.objet_id, v.essai_id FROM assets a "
                "LEFT JOIN versions v ON v.id = a.version_active_id "
                "WHERE a.id = ? AND a.statut = 'garde'",
                (o["reutilise_asset_id"],),
            )
            if asset is None:
                continue
            essai = (
                db.une(conn, "SELECT * FROM essais WHERE id = ?", (asset["essai_id"],))
                if asset["essai_id"]
                else None
            )
            gardes.append({"objet": o, "essai": essai, "asset_id": asset["id"], "repris": True})
        else:
            essai = db.une(
                conn,
                "SELECT * FROM essais WHERE objet_id = ? AND etat = 'pret' ORDER BY numero DESC LIMIT 1",
                (o["id"],),
            )
            asset = db.une(conn, "SELECT id FROM assets WHERE objet_id = ?", (o["id"],))
            gardes.append(
                {
                    "objet": o,
                    "essai": essai,
                    "asset_id": asset["id"] if asset else None,
                    "repris": False,
                }
            )
    return gardes


def _compter(objets: list[dict]) -> dict:
    fab = _fabriques(objets)
    return {
        "total": len([o for o in objets if not o["retire"]]),
        "fabriques": len(fab),
        "reutilises": len([o for o in objets if not o["retire"] and o["voie"] == "reutilise"]),
        "hors_perimetre": len(
            [o for o in objets if not o["retire"] and o["voie"] == "hors_perimetre"]
        ),
        "a_creer": len([o for o in fab if o["voie"] == "a_creer"]),
        "references_a_choisir": len(
            [
                o
                for o in fab
                if o["etape"] == "references"
                and o["voie"] != "cc0"
                and o.get("reference_id") is None
            ]
        ),
        "references_choisies": len(
            [
                o
                for o in fab
                if o["voie"] != "cc0"
                and (o.get("reference_id") is not None or RANG.get(o["etape"], 1) > 2)
            ]
        ),
        "cc0": len([o for o in fab if o["voie"] == "cc0"]),
        # Un objet en échec n'est pas « en cours » : il attend un geste.
        "en_generation": len(
            [o for o in fab if RANG.get(o["etape"], 1) == 3 and not o.get("en_echec")]
        ),
        "en_echec": len([o for o in fab if o.get("en_echec")]),
        # Des objets dont la commande attend le plafond Meshy, et ce plafond.
        "attend_plafond": len([o for o in fab if o.get("attend_plafond") is not None]),
        "plafond_atteint": max((o.get("attend_plafond") or 0 for o in fab), default=0),
        "prets_revue": len([o for o in fab if o["etape"] == "revue"]),
        "gardes": len([o for o in fab if o["etape"] == "garde"]),
        "rejetes": len([o for o in fab if o["etape"] == "rejete"]),
        "finis": len([o for o in fab if RANG.get(o["etape"], 1) == 5]),
    }


def _pluriel(n: int, un: str, plusieurs: str) -> str:
    return f"{n} {plusieurs if n > 1 else un}"


def prix_texte(credits: int) -> str:
    """Le texte d'un prix en crédits, partout où l'app en écrit un (un bouton après « · », une question, un refus « Le
    prix a changé », ce que l'app peut commander ensuite) : « 24 crédits », « 1 crédit », « gratuit ». La seule
    fonction qui l'écrit."""
    return "gratuit" if not credits else _pluriel(credits, "crédit", "crédits")


def action_archiver(lot_id: int) -> dict:
    """« Archiver ce projet » : une action qui envoie une requête (POST), d'un écran ou d'une ligne de Projets."""
    return {"texte": "Archiver ce projet", "post": f"/api/lots/{lot_id}/archiver"}


def action_desarchiver(lot_id: int) -> dict:
    """« Désarchiver » : la même sorte d'action, pour un projet archivé."""
    return {"texte": "Désarchiver", "post": f"/api/lots/{lot_id}/desarchiver"}


def _du_look_a_la_validation(lid: int, etape: int, c: dict) -> tuple:
    """La ligne d'un projet du Look à la Validation : ce qui l'attend, dans l'ordre (un objet en échec, une commande
    qui attend le plafond Meshy, des objets à valider, un look à choisir, la fabrication à lancer) ; sinon l'app
    travaille seule, et rien n'attend.
    """
    fabriques = (
        f"{c['prets_revue'] + c['finis']} sur "
        f"{_pluriel(c['fabriques'], 'fabriqué', 'fabriqués')}"
    )
    if c["en_echec"]:
        return (
            _pluriel(c["en_echec"], "objet en échec", "objets en échec"),
            "echec",
            fabriques,
            adresses.projet(lid, "generation"),
            "Réparer",
        )
    if c["attend_plafond"]:
        # Rien ne se fabrique pour lui tant que le plafond ne monte pas : c'est à toi, dans Réglages.
        return (plafond.atteint(c["plafond_atteint"]), "warn", fabriques, "/reglages", "Réglages")
    if c["prets_revue"]:
        return (
            _pluriel(c["prets_revue"], "objet à valider", "objets à valider"),
            "accent",
            fabriques,
            adresses.projet(lid, "revue"),
            "Valider",
        )
    if c["references_a_choisir"]:
        return (
            _pluriel(c["references_a_choisir"], "look à choisir", "looks à choisir"),
            "warn",
            _pluriel(c["references_choisies"], "look choisi", "looks choisis"),
            adresses.projet(lid, "references"),
            "Choisir",
        )
    if etape == 2:
        return (
            "À toi",
            "warn",
            "looks choisis : lance la fabrication",
            adresses.projet(lid, "references"),
            "Reprendre",
        )
    return (EN_FABRICATION, "run", fabriques, adresses.projet(lid, "generation"), "Suivre")


def situation(
    lot: dict,
    objets: list[dict],
    telechargement: dict | None = None,
    aucun_garde: bool = False,
) -> dict:
    """Étape, statut, ton, détail, lien et libellé d'action pour la liste des lots et l'en-tête, et les actions de la
    ligne (`actions` : {"texte", "vers"} pour un lien, {"texte", "post"} pour une requête). `a_toi` : le projet
    attend un geste (« À toi de jouer ») ; faux pour un brouillon, un projet où l'app travaille seule, terminé ou
    archivé.

    `telechargement` : le dernier téléchargement du pack d'un projet Terminé ({date, url}, `url` None quand ce .zip
    n'est plus servi), lu par `resume` et `en_tete`. `aucun_garde` : à l'Essai, aucun objet n'est gardé
    (`objets_gardes`, objets repris compris)."""
    etape = etape_du_lot(objets, lot)
    c = _compter(objets)
    lid = lot["id"]
    if etape == 1:
        detail = "liste à valider" if c["total"] else "aucun objet pour l'instant"
        s = ("Brouillon", "idle", detail, adresses.projet(lid, "brief"), "Reprendre")
    elif retires := tous_retires(objets):
        s = (
            TOUS_RETIRES,
            "warn",
            _pluriel(len(retires), "objet retiré", "objets retirés"),
            adresses.projet(lid, "generation"),
            "Reprendre",
        )
    elif etape in (2, 3, 4):
        s = _du_look_a_la_validation(lid, etape, c)
    elif etape == 5:
        s = (
            "Essai",
            "accent",
            "regarde tes objets ensemble avant de les récupérer",
            adresses.projet(lid, "essai"),
            "Essayer",
        )
    elif etape == 6:
        s = (
            "Pack à télécharger",
            "accent",
            "récupère le pack pour ton jeu",
            adresses.projet(lid, "jeu"),
            "Récupérer",
        )
    elif telechargement and telechargement.get("url"):
        # « Télécharger à nouveau » donne le même .zip que le dernier téléchargement.
        s = (
            "Terminé",
            "good",
            f"pack téléchargé le {_date_courte(telechargement['date'])}",
            telechargement["url"],
            "Télécharger à nouveau",
        )
    else:
        detail = (
            f"pack téléchargé le {_date_courte(telechargement['date'])}"
            if telechargement
            else "pack téléchargé"
        )
        s = ("Terminé", "good", detail, adresses.projet(lid, "jeu"), "Voir le pack")
    statut, ton, detail, lien, action = s
    # « À toi de jouer » : du Look au Jeu, tout projet sauf celui où l'app travaille seule.
    a_toi = 1 < etape < TERMINE and statut != EN_FABRICATION
    actions: list[dict] = [{"texte": action, "vers": lien}]
    if etape == 5 and aucun_garde:
        # Rien à essayer : revenir sur un objet jeté, ou archiver le projet.
        lien, action = adresses.projet(lid, "revue"), "Revenir dessus"
        statut, ton = AUCUN_GARDE, "warn"
        detail = _pluriel(c["rejetes"], "objet jeté", "objets jetés")
        actions = [{"texte": action, "vers": lien}, action_archiver(lid)]
    if lot.get("etat") == "archive":
        statut, ton, action = "Archivé", "idle", "Désarchiver"
        actions = [action_desarchiver(lid)]
        a_toi = False
    return {
        "etape": etape,
        "libelle_etape": (
            "Terminé"
            if etape == TERMINE
            else f"Étape {etape} sur {len(ETAPES)} · {LIBELLES_ETAPES[ETAPES[etape - 1]]}"
        ),
        "statut": statut,
        "ton": ton,
        "detail": detail,
        "lien": lien,
        "action": action,
        "actions": actions,
        "a_toi": a_toi,
        "compteurs": c,
    }


# Le nom d'un projet à qui Claude n'a pas encore proposé de nom : le début de sa demande, pas plus long que ça.
NOM_PROVISOIRE_MAX = 40
# Le nom d'un projet : 120 caractères au plus, jamais vide (au crayon de l'en-tête, proposé par Claude, d'une copie).
NOM_MAX = 120
NOM_VIDE = "Donne un nom au projet"
COPIE = " (copie)"


def couper_nom(nom: str, maximum: int = NOM_MAX) -> str:
    """Un nom de `maximum` caractères au plus : coupé entre deux mots quand il est plus long, sans espace ni
    ponctuation au bout. L'app coupe ainsi le nom que Claude propose, et celui d'une copie avant « (copie) ».
    """
    nom = nom.strip()
    if len(nom) > maximum:
        coupe = nom[: maximum + 1]
        espace = coupe.rfind(" ")
        nom = coupe[:espace] if espace > 0 else nom[:maximum]
    return nom.rstrip(" \t\n,;:.!?-…·")


def nom_provisoire(besoin: str | None) -> str:
    """Le début de la demande, mot pour mot : sa première ligne, coupée à un mot entier quand elle est longue, avec
    « … » quand il en reste. Vide sans demande."""
    demande = (besoin or "").strip()
    debut = demande.split("\n", 1)[0].rstrip()
    if len(debut) > NOM_PROVISOIRE_MAX:
        debut = debut[: NOM_PROVISOIRE_MAX + 1]
        debut = debut[: debut.rfind(" ")] if " " in debut else debut[:-1]
    debut = debut.rstrip(" ,;:.!?-")
    return f"{debut}…" if debut and len(debut) < len(demande.rstrip(" .!?")) else debut


def nom_affiche(lot: dict) -> str:
    """Le nom du projet, partout où il s'affiche : le sien ; tant qu'il n'en a pas (Claude écrit sa liste), le début
    de sa demande. Dès que Claude répond, le projet prend le nom qu'il propose (`brief.appliquer`).
    """
    return (lot["nom"] or "").strip() or nom_provisoire(lot.get("besoin"))


def nom_ou_numero(lot: dict) -> str:
    """Le nom du projet tel qu'il s'affiche, ou « Projet n° 3 » pour un projet sans nom ni demande."""
    return nom_affiche(lot) or f"Projet n° {lot['id']}"


def ligne_etat(lot: dict, objets: list[dict], etape_courante: str) -> str:
    """La ligne sous le titre de l'en-tête, selon l'onglet ouvert (jamais de chiffre inventé)."""
    c = _compter(objets)
    n = _pluriel(c["total"], "objet", "objets")
    if etape_courante == "brief":
        cree = f"créé le {_date_courte(lot['cree_le'])}"
        # Sans liste (Claude l'écrit, ou rien n'est encore demandé), l'en-tête ne compte pas « 0 objet ».
        return f"{n} · {cree}" if c["total"] else cree
    if etape_courante == "references":
        choisies = _pluriel(c["references_choisies"], "look choisi", "looks choisis")
        # Les objets sans look à choisir ne se disent que s'il y en a, et en clair.
        sans = []
        for k, un, plusieurs in (
            (c["reutilises"], "objet réutilisé", "objets réutilisés"),
            (c["hors_perimetre"] + c["cc0"], "autre objet", "autres objets"),
        ):
            if k:
                verbe = "n'ont" if k > 1 else "n'a"
                sans.append(f"{_pluriel(k, un, plusieurs)} {verbe} pas de look à choisir")
        return " · ".join([n, choisies, *sans])
    if etape_courante == "generation":
        prets = _pluriel(c["prets_revue"] + c["finis"], "prêt", "prêts")
        en_echec = f" · {c['en_echec']} en échec" if c["en_echec"] else ""
        return (
            f"{n} · {prets} · {c['en_generation']} en cours{en_echec} · "
            f"{_pluriel(c['reutilises'], 'réutilisé', 'réutilisés')}"
        )
    if etape_courante in ("essai", "jeu"):
        return f"{n} · {_pluriel(c['gardes'], 'gardé', 'gardés')} · {_pluriel(c['rejetes'], 'jeté', 'jetés')}"
    return f"{n} · {_pluriel(c['gardes'], 'gardé', 'gardés')} · {c['prets_revue']} à décider · {_pluriel(c['reutilises'], 'réutilisé', 'réutilisés')}"


MOIS = [
    "janv.",
    "févr.",
    "mars",
    "avr.",
    "mai",
    "juin",
    "juil.",
    "août",
    "sept.",
    "oct.",
    "nov.",
    "déc.",
]


def _date_courte(iso: str) -> str:
    """« 7 déc. », « 1er janv. » : le jour de la machine (la base garde des dates UTC)."""
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    if d.tzinfo is not None:
        d = d.astimezone()
    return f"{d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]}"


def a_l_heure(iso: str) -> str:
    """« à 10 h 12 » : l'heure de la machine, sans zéro devant, les minutes sur deux chiffres ; un autre jour, le jour
    aussi : « le 9 déc. à 10 h 12 »."""
    t = datetime.fromisoformat(iso).astimezone()
    heure = f"à {t.hour} h {t.minute:02d}"
    if t.date() == datetime.fromisoformat(db.maintenant()).astimezone().date():
        return heure
    return f"le {_date_courte(iso)} {heure}"


def _style(conn: sqlite3.Connection, style_id: int | None) -> dict | None:
    if style_id is None:
        return None
    r = db.une(
        conn,
        "SELECT id, code, nom, version, racine_id FROM styles WHERE id = ?",
        (style_id,),
    )
    # Le style se nomme « Rome antique stylisée · v1 » : son code ne s'affiche pas.
    return {**r, "libelle": styles.libelle(r["nom"], r["version"])} if r else None


def _telechargement(conn: sqlite3.Connection, lot: dict, objets: list[dict]) -> dict | None:
    """Le dernier téléchargement du pack d'un projet Terminé, sinon None."""
    if etape_du_lot(objets, lot) != TERMINE:
        return None
    # Import local : le pack lit les projets (ce module), pas l'inverse.
    from api.services import pack

    return pack.dernier_telechargement(conn, lot["id"])


def _aucun_garde(conn: sqlite3.Connection, lot: dict, objets: list[dict]) -> bool:
    """À l'Essai, aucun objet gardé (objets repris compris) : rien à essayer."""
    return etape_du_lot(objets, lot) == 5 and not objets_gardes(conn, lot["id"], objets)


def _situation(conn: sqlite3.Connection, lot: dict, objets: list[dict]) -> dict:
    return situation(
        lot,
        objets,
        _telechargement(conn, lot, objets),
        _aucun_garde(conn, lot, objets),
    )


def _liste_en_attente(conn: sqlite3.Connection, lot: dict) -> str | None:
    """« Claude écrit ta liste… » tant que la liste demandée pour ce projet n'est pas arrivée ; None sinon."""
    if not lot.get("proposition_tache_id"):
        return None
    # Import local : le brief lit les projets (ce module), pas l'inverse.
    from api.services import brief

    tache = db.une(conn, "SELECT etat FROM taches WHERE id = ?", (lot["proposition_tache_id"],))
    return brief.texte_attente(tache["etat"]) if tache else None


def resume(conn: sqlite3.Connection, lot: dict) -> dict:
    objets = objets_du_lot(conn, lot["id"])
    sit = _situation(conn, lot, objets)
    # Un projet dont Claude écrit la liste le dit, au lieu de « aucun objet pour l'instant ».
    attente = None if objets else _liste_en_attente(conn, lot)
    if attente:
        sit = {**sit, "detail": attente}
    style = _style(conn, lot["style_id"])
    return {
        "id": lot["id"],
        "nom": nom_affiche(lot),
        "theme": lot["theme"],
        "nb_objets": sit["compteurs"]["total"],
        "style": style,
        "etat": lot["etat"],
        "cree_le": lot["cree_le"],
        "maj_le": lot["maj_le"],
        **sit,
    }


def groupe_de(etat: str) -> str:
    return {
        "brouillon": "brouillons",
        "en_cours": "en_cours",
        "termine": "termines",
        "archive": "archives",
    }.get(etat, "brouillons")


def lister(conn: sqlite3.Connection, groupe: str = "tous") -> dict:
    """Les projets d'un filtre, et le compte de chaque filtre. Un projet archivé n'est que sous « Archivés » : ni dans
    « Tous », ni dans « En cours », ni dans « À toi de jouer » (`a_toi` : les projets qui attendent un geste, ceux
    que montre l'accueil)."""
    lots = [
        resume(conn, r) for r in db.toutes(conn, "SELECT * FROM lots ORDER BY maj_le DESC, id DESC")
    ]
    compteurs = {g: 0 for g in GROUPES}
    for lot in lots:
        compteurs[groupe_de(lot["etat"])] += 1
    compteurs["tous"] = len(lots) - compteurs["archives"]
    compteurs["a_toi"] = len([lot for lot in lots if lot["a_toi"]])
    if groupe == "tous":
        lots = [lot for lot in lots if groupe_de(lot["etat"]) != "archives"]
    elif groupe == "a_toi":
        lots = [lot for lot in lots if lot["a_toi"]]
    else:
        lots = [lot for lot in lots if groupe_de(lot["etat"]) == groupe]
    return {"compteurs": compteurs, "lots": lots}


def nombre_a_toi(conn: sqlite3.Connection) -> int:
    """Combien de projets attendent un geste : le badge « Projets » du menu compte comme « À toi de jouer »."""
    return lister(conn, "a_toi")["compteurs"]["a_toi"]


def en_tete(conn: sqlite3.Connection, lot_id: int, etape_courante: str = "brief") -> dict:
    lot = _ligne(conn, lot_id)
    objets = objets_du_lot(conn, lot_id)
    sit = _situation(conn, lot, objets)
    style = _style(conn, lot["style_id"])
    version_plus_recente = None
    if style:
        r = db.une(
            conn,
            "SELECT id, code, nom, version FROM styles WHERE racine_id = ? AND version > ? "
            "AND etat = 'valide' ORDER BY version DESC LIMIT 1",
            (style["racine_id"], style["version"]),
        )
        version_plus_recente = (
            {**r, "libelle": styles.libelle(r["nom"], r["version"])} if r else None
        )
    etapes = []
    for i, cle in enumerate(ETAPES, start=1):
        c = sit["compteurs"]
        # La Validation s'ouvre dès qu'un objet est prêt à être regardé, même si d'autres sont encore en fabrication.
        un_objet_pret = cle == "revue" and (c["prets_revue"] + c["gardes"] + c["rejetes"]) > 0
        etapes.append(
            {
                "cle": cle,
                "libelle": LIBELLES_ETAPES[cle],
                "numero": i,
                "lien": adresses.projet(lot_id, cle),
                "atteinte": (
                    True if sit["etape"] >= TERMINE else i <= max(sit["etape"], 1) or un_objet_pret
                ),
                "faite": i < sit["etape"],
            }
        )
    return {
        "id": lot_id,
        "nom": nom_affiche(lot),
        "theme": lot["theme"],
        "besoin": lot["besoin"],
        "style": style,
        "style_plus_recent": version_plus_recente,
        "etat": lot["etat"],
        "cree_le": lot["cree_le"],
        "maj_le": lot["maj_le"],
        "duplique_de_id": lot["duplique_de_id"],
        "credits_prevus": lot["credits_prevus"],
        "proposition_tache_id": lot["proposition_tache_id"],
        "nom_propose": lot["nom_propose"],
        # La liste validée, l'étape Objets ne change plus la demande ni le style, et ne repropose plus la liste.
        "liste_validee": liste_validee(objets),
        "etape_courante": sit["etape"],
        "etapes": etapes,
        "ligne_etat": ligne_etat(lot, objets, etape_courante),
        **sit,
    }


# --- écriture ----------------------------------------------------------------------


def _touch(conn: sqlite3.Connection, lot_id: int) -> None:
    conn.execute("UPDATE lots SET maj_le = ? WHERE id = ?", (db.maintenant(), lot_id))


def oublier_essai(conn: sqlite3.Connection, lot_id: int) -> None:
    """L'essai accepté (et le pack récupéré) ne valent plus : le projet repasse par l'Essai avant le Jeu."""
    conn.execute(
        "UPDATE lots SET essai_fait = 0, jeu_fait = 0, essai_accepte_le = NULL WHERE id = ?",
        (lot_id,),
    )


def _suivre_a_valider(conn: sqlite3.Connection, lot_id: int, revient: bool = False) -> None:
    """La notification « N objets à valider » du projet suit ce qui change son compte ici : un objet décoché ou
    retiré, le projet archivé ; `revient` : un objet recoché ou remis, le projet désarchivé (elle est écrite de
    nouveau si des objets attendent). Hors de toute transaction : sa mise à jour ouvre la sienne.
    """
    # Import local : la notification lit les projets, pas l'inverse.
    from api.services import a_valider

    a_valider.suivre(conn, lot_id, revient=revient)


def synchroniser_etat(conn: sqlite3.Connection, lot_id: int) -> str:
    """etat (brouillon, en_cours, termine) déduit de l'étape calculée ; relu par le badge du menu."""
    lot = _ligne(conn, lot_id)
    if lot["etat"] == "archive":
        return "archive"
    etape = etape_du_lot(objets_du_lot(conn, lot_id), lot)
    if etape < 5 and (lot.get("essai_fait") or lot.get("jeu_fait")):
        # Un objet fabriqué n'est plus décidé (décision défaite, objet ajouté ou recoché) : l'essai accepté valait pour
        # les objets gardés d'alors, il se refait avant le Jeu (fiches/essai.md, R7).
        oublier_essai(conn, lot_id)
    etat = "brouillon" if etape == 1 else "termine" if etape == TERMINE else "en_cours"
    conn.execute("UPDATE lots SET etat = ? WHERE id = ?", (etat, lot_id))
    return etat


def archiver(conn: sqlite3.Connection, lot_id: int) -> dict:
    """« Archiver ce projet » : il quitte les autres filtres de Projets (et « À toi de jouer ») pour « Archivés ».
    Refusé (ArchivageImpossible, 409) tant qu'un travail du projet attend ou tourne, et pour l'instant pour un projet
    qui garde un objet (`objets_gardes`). Rien n'est effacé.
    """
    lot = _ligne(conn, lot_id)
    if lot["etat"] != "archive":
        with db.transaction(conn):
            actives = db.une(
                conn,
                "SELECT COUNT(*) AS n FROM taches WHERE lot_id = ? AND etat IN ('en_attente', 'en_cours')",
                (lot_id,),
            )
            if actives["n"]:
                raise ArchivageImpossible(
                    "un travail du projet est encore en cours : attends qu'il finisse pour l'archiver"
                )
            gardes = objets_gardes(conn, lot_id)
            if gardes:
                raise ArchivageImpossible(
                    f"ce projet garde {_pluriel(len(gardes), 'objet', 'objets')} : pour l'instant, seul un projet "
                    "sans objet gardé s'archive"
                )
            conn.execute(
                "UPDATE lots SET etat = 'archive', maj_le = ? WHERE id = ?",
                (db.maintenant(), lot_id),
            )
            evenements.ecrire(
                conn,
                "lot_archive",
                f"Projet archivé : {nom_ou_numero(lot)}",
                niveau="info",
                lot_id=lot_id,
            )
        # Archivé, le projet n'attend plus rien : sa notification « N objets à valider » part.
        _suivre_a_valider(conn, lot_id)
    return resume(conn, _ligne(conn, lot_id))


def desarchiver(conn: sqlite3.Connection, lot_id: int) -> dict:
    """« Désarchiver » : le projet reprend l'état de l'étape où il en était (`synchroniser_etat`)."""
    lot = _ligne(conn, lot_id)
    if lot["etat"] == "archive":
        with db.transaction(conn):
            # synchroniser_etat laisse un projet archivé tel quel : il sort d'abord de l'archive.
            conn.execute(
                "UPDATE lots SET etat = 'en_cours', maj_le = ? WHERE id = ?",
                (db.maintenant(), lot_id),
            )
            synchroniser_etat(conn, lot_id)
            evenements.ecrire(
                conn,
                "lot_desarchive",
                f"Projet désarchivé : {nom_ou_numero(lot)}",
                niveau="info",
                lot_id=lot_id,
            )
        # Désarchivé avec des objets qui attendent à la Validation : sa notification revient.
        _suivre_a_valider(conn, lot_id, revient=True)
    return resume(conn, _ligne(conn, lot_id))


def style_par_defaut(conn: sqlite3.Connection) -> int | None:
    r = db.une(conn, "SELECT id FROM styles WHERE etat = 'valide' ORDER BY id LIMIT 1") or db.une(
        conn, "SELECT id FROM styles ORDER BY id LIMIT 1"
    )
    return r["id"] if r else None


def creer(
    conn: sqlite3.Connection,
    nom: str = "",
    theme: str = "",
    besoin: str = "",
    style_id: int | None = None,
) -> dict:
    """Un lot vide, au Brief, avec son dossier lots/<id>/ (audit : « Nouveau lot crée un lot vide »)."""
    maintenant = db.maintenant()
    with db.transaction(conn):
        lot_id = db.inserer(
            conn,
            "lots",
            {
                "nom": nom.strip(),
                "theme": theme.strip(),
                "besoin": besoin.strip(),
                "direction": "",
                "style_id": (style_id if style_id is not None else style_par_defaut(conn)),
                "etat": "brouillon",
                "cree_le": maintenant,
                "maj_le": maintenant,
                "dossier": "",
            },
        )
        dossier = chemins.dossier_lots() / str(lot_id)
        dossier.mkdir(parents=True, exist_ok=True)
        conn.execute("UPDATE lots SET dossier = ? WHERE id = ?", (f"lots/{lot_id}", lot_id))
        evenements.ecrire(
            conn,
            "lot_cree",
            f"Projet créé : {nom.strip() or nom_provisoire(besoin) or f'Projet n° {lot_id}'}",
            niveau="info",
            lot_id=lot_id,
        )
    return en_tete(conn, lot_id)


CHAMPS_MODIFIABLES = ("nom", "theme", "besoin", "style_id")
# Une fois la liste validée, la demande et le style d'un projet ne changent plus : ses looks et ses objets en viennent.
FIGES_APRES_LA_LISTE = {
    "besoin": "La liste est validée : la demande ne change plus",
    "style_id": "La liste est validée : le style ne change plus",
}
FIGES_ENSEMBLE = "La liste est validée : sa demande et son style ne changent plus"
# Sa liste non plus : « Reproposer la liste » est refusé.
NE_SE_REPROPOSE_PLUS = "La liste est validée : elle ne se repropose plus"


def liste_validee(objets: list[dict]) -> bool:
    """La liste d'un projet est validée dès qu'un de ses objets a quitté l'étape Objets, même retiré ou repris depuis :
    sa demande, son style et sa liste proposée ne changent plus. L'étape du projet ne le dit pas : elle ne compte que
    ses objets à fabriquer."""
    return any(o["etape"] != "brief" for o in objets)


def _figes(conn: sqlite3.Connection, lot: dict, champs: dict) -> dict[str, str]:
    """Les champs que la requête changerait alors que la liste du projet est validée, avec leur phrase ; {} avant la
    validation. Une valeur renvoyée telle quelle ne change rien : elle passe."""
    if not liste_validee(objets_du_lot(conn, lot["id"])):
        return {}
    actuels = {"besoin": (lot["besoin"] or "").strip(), "style_id": lot["style_id"]}
    return {
        k: phrase
        for k, phrase in FIGES_APRES_LA_LISTE.items()
        if champs.get(k) is not None
        and (champs[k].strip() if isinstance(champs[k], str) else champs[k]) != actuels[k]
    }


def modifier(conn: sqlite3.Connection, lot_id: int, champs: dict) -> dict:
    """Le crayon de l'en-tête (le nom), l'étape Objets (la demande, le thème, le style). Un nom vide ou fait d'espaces
    est refusé (« Donne un nom au projet ») : rien ne change ; sa longueur, le modèle de la route la vérifie. La
    liste validée, la demande et le style sont refusés (409, `FIGES_APRES_LA_LISTE`) : rien ne change non plus.
    """
    lot = _ligne(conn, lot_id)
    if "nom" in champs and champs["nom"] is not None and not str(champs["nom"]).strip():
        raise refus.Refus({"nom": NOM_VIDE})
    if figes := _figes(conn, lot, champs):
        raise refus.Refus(figes, FIGES_ENSEMBLE if len(figes) > 1 else None, code=409)
    style_id = champs.get("style_id")
    if (
        style_id is not None
        and db.une(conn, "SELECT 1 FROM styles WHERE id = ?", (style_id,)) is None
    ):
        raise refus.Refus({"style_id": "Ce style n'existe plus : choisis-en un autre"})
    for k, v in champs.items():
        if k not in CHAMPS_MODIFIABLES or v is None:
            continue
        conn.execute(
            f"UPDATE lots SET {k} = ? WHERE id = ?",
            (v.strip() if isinstance(v, str) else v, lot_id),
        )
    _touch(conn, lot_id)
    return en_tete(conn, lot_id)


_NOM_DE_COPIE = re.compile(r"^(?P<nom>.*?) \(copie(?: \d+)?\)$")


def nom_de_copie(conn: sqlite3.Connection, nom: str) -> str:
    """Le nom d'une copie, d'après les copies existantes : « Taverne (copie) », puis « Taverne (copie 2) », « (copie
    3) »… ; la copie d'une copie suit la même suite. 120 caractères au plus : le nom est coupé avant son suffixe.
    """
    m = _NOM_DE_COPIE.match(nom.strip())
    base = m.group("nom") if m else nom.strip()
    pris = {r["nom"] for r in db.toutes(conn, "SELECT nom FROM lots WHERE nom IS NOT NULL")}
    n = 1
    while True:
        suffixe = COPIE if n == 1 else f" (copie {n})"
        candidat = f"{couper_nom(base, NOM_MAX - len(suffixe))}{suffixe}"
        if candidat not in pris:
            return candidat
        n += 1


def dupliquer(conn: sqlite3.Connection, lot_id: int, cle: str | None = None) -> dict:
    """Copie le brief et les choix (objets retenus, voies forcées), sans essai ni tâche ; renvoie l'en-tête de la
    copie. `cle` : la clé du clic (`gestes`) ; le même clic envoyé deux fois rend la même copie, faite une fois.
    """
    geste = f"dupliquer:{lot_id}"  # la clé d'un clic ne vaut que pour le projet dupliqué
    with db.transaction(conn):
        deja = gestes.deja_fait(conn, cle, geste)
        if deja is not None:
            nouveau = int(deja["lot_id"])
        else:
            nouveau = _dupliquer_dans(conn, lot_id)
            gestes.noter(conn, cle, geste, {"lot_id": nouveau})
    return en_tete(conn, nouveau)


def _dupliquer_dans(conn: sqlite3.Connection, lot_id: int) -> int:
    """La copie du projet, dans la transaction de l'appelant ; renvoie son id."""
    lot = _ligne(conn, lot_id)
    objets = objets_du_lot(conn, lot_id)
    maintenant = db.maintenant()
    nouveau = db.inserer(
        conn,
        "lots",
        {
            # Le nom suit les copies existantes, 120 caractères au plus (« Taverne (copie 2) »).
            "nom": nom_de_copie(conn, lot["nom"]) if lot["nom"] else "",
            "theme": lot["theme"],
            "besoin": lot["besoin"],
            "direction": lot["direction"],
            "style_id": lot["style_id"],
            "etat": "brouillon",
            "cree_le": maintenant,
            "maj_le": maintenant,
            "dossier": "",
            "duplique_de_id": lot_id,
            "nom_propose": lot["nom_propose"],
        },
    )
    (chemins.dossier_lots() / str(nouveau)).mkdir(parents=True, exist_ok=True)
    conn.execute("UPDATE lots SET dossier = ? WHERE id = ?", (f"lots/{nouveau}", nouveau))
    for o in objets:
        oid = db.inserer(
            conn,
            "objets",
            {
                "lot_id": nouveau,
                "nom": o["nom"],
                "genre_nom": o["genre_nom"],
                "type_objet": o["type_objet"],
                "description": o["description"],
                "categorie": o["categorie"],
                "nature": o["nature"],
                "dimensions_json": json.dumps(o["dimensions"]),
                "voie": o["voie"],
                "voie_forcee": 1 if o["voie_forcee"] else 0,
                "raison_voie": o["raison_voie"],
                "regle_id": o["regle_id"],
                "generateur": o["generateur"],
                "etape": "brief",
                "retire": 1 if o["retire"] else 0,
                "reutilise_asset_id": o["reutilise_asset_id"],
                "symetrique": o["symetrique"],
                "famille": o["famille"],
                "materiaux_json": json.dumps(o["materiaux"], ensure_ascii=False),
                "parametres_json": json.dumps(o["parametres"], ensure_ascii=False),
                "cc0_ref": o["cc0_ref"],
                "ordre": o["ordre"],
                "ajoute_a_la_main": 1 if o["ajoute_a_la_main"] else 0,
            },
        )
        for p in o["pieces"]:
            db.inserer(
                conn,
                "pieces",
                {
                    "objet_id": oid,
                    "ordre": p["ordre"],
                    "nom": p["nom"],
                    "nature": p["nature"],
                    "type_objet": p["type_objet"],
                    "voie": p["voie"],
                    "generateur": p["generateur"],
                    "etape": "brief",
                },
            )
    evenements.ecrire(
        conn,
        "lot_duplique",
        f"Projet dupliqué : {nom_ou_numero(lot)}",
        niveau="info",
        lot_id=nouveau,
    )
    return nouveau


def estimation_credits(objets: list[dict], par_objet_ia: int) -> int:
    """Ce que coûteront les objets retenus faits par IA (ou « mixte », une liste d'avant) : chacun ses 4 images du Look
    puis son objet 3D, `par_objet_ia` crédits au tarif de l'adaptateur Meshy, que l'appelant lit par `facons.prix_de`
    (la seule règle, jamais un nombre écrit ici). Par script : des variantes Blender, gratuites (correction 1).
    """
    return sum(par_objet_ia for o in objets if not o["retire"] and o["voie"] in ("ia", "mixte"))


def resume_brief(objets: list[dict], par_objet_ia: int) -> dict:
    """Le pied de l'étape Objets : ce qui est retenu, et son prix au tarif de Meshy (`estimation_credits`)."""
    retenus = [o for o in objets if not o["retire"]]
    return {
        "retenus": len(retenus),
        "a_fabriquer": len([o for o in retenus if o["voie"] in ("code", "ia", "mixte", "a_creer")]),
        "cc0": len([o for o in retenus if o["voie"] == "cc0"]),
        "reutilises": len([o for o in retenus if o["voie"] == "reutilise"]),
        "hors_perimetre": len([o for o in retenus if o["voie"] == "hors_perimetre"]),
        "a_creer": len([o for o in retenus if o["voie"] == "a_creer"]),
        "credits_estimes": estimation_credits(objets, par_objet_ia),
        "credits_par_objet_ia": par_objet_ia,
    }


def retenir_objet(
    conn: sqlite3.Connection,
    lot_id: int,
    objet_id: int,
    retenu: bool | None = None,
    confirme: bool = False,
) -> dict:
    """La case de l'objet à l'étape Objets : elle le retire du projet, ou l'y remet (sa façon et sa taille se changent
    par api/services/objets.py). Décocher un objet lancé, c'est le retirer du projet : la case se confirme d'abord,
    avec ce qui est perdu (`question_decoche`), et plus aucun travail ne part pour sa fabrication
    (`_arreter_sa_fabrication`). Dans un projet dont l'essai est accepté, la case cochée se confirme aussi, comme
    « Remettre dans le projet » (`question_remise`). Sans `confirme`, refusé avec la question, et rien ne change. La
    question se décide dans la transaction qui coche ou décoche : un lancement qui arrive au même instant passe avant
    (l'objet est lancé, la case pose sa question) ou après (l'objet retiré ne part pas). Hors de toute transaction.
    """
    with db.transaction(conn):
        avant = next((x for x in objets_du_lot(conn, lot_id) if x["id"] == objet_id), None)
        # La case change vraiment quelque chose : l'objet est retiré du projet, ou y revient.
        change = retenu is not None and avant is not None and bool(avant["retire"]) == retenu
        if change and not confirme:
            question = (
                question_remise(conn, lot_id, avant["nom"])
                if retenu
                else question_decoche(conn, lot_id, avant)
            )
            if question:
                raise RetraitImpossible(question)
        o = _retenir(conn, lot_id, objet_id, retenu)
    if retenu is False:
        o = _arreter_sa_fabrication(conn, lot_id, objet_id)
    if change:
        # Un objet qui attendait à la Validation ne compte plus, ou compte de nouveau : la notification suit.
        _suivre_a_valider(conn, lot_id, revient=bool(retenu))
    return o


def _arreter_sa_fabrication(conn: sqlite3.Connection, lot_id: int, objet_id: int) -> dict:
    """Un objet vient d'être retiré du projet, par sa case de l'étape Objets ou par « Retirer du projet » : ses
    travaux de fabrication en attente sont annulés (rien n'est commandé), et celui qui tourne est arrêté comme par
    « Annuler » (`fabrication.annuler_pour`). L'objet reste « Retiré » ; le recocher ou le remettre ne lance rien.
    Une commande déjà passée à Meshy reste comptée : remis, l'objet la reprend. Renvoie l'objet relu.
    """
    # Import local : la fabrication lit les projets, pas l'inverse.
    from api.services import fabrication

    if fabrication.annuler_pour(conn, objet_id):
        synchroniser_etat(conn, lot_id)
    return _objet(conn, lot_id, objet_id)


def _retenir(
    conn: sqlite3.Connection,
    lot_id: int,
    objet_id: int,
    retenu: bool | None = None,
) -> dict:
    """Ce que `retenir_objet` écrit, dans la transaction de l'appelant quand il en a ouvert une."""
    o = db.une(conn, "SELECT * FROM objets WHERE id = ? AND lot_id = ?", (objet_id, lot_id))
    if o is None:
        raise LotIntrouvable(f"objet {objet_id} introuvable dans le projet {lot_id}")
    if retenu is not None:
        conn.execute("UPDATE objets SET retire = ? WHERE id = ?", (0 if retenu else 1, objet_id))
        if bool(o["retire"]) == retenu:
            # Les objets du projet changent : l'essai accepté ne vaut plus pour eux (fiches/essai.md, R7).
            oublier_essai(conn, lot_id)
    _touch(conn, lot_id)
    synchroniser_etat(conn, lot_id)
    return next(x for x in objets_du_lot(conn, lot_id) if x["id"] == objet_id)


def essai_accepte(conn: sqlite3.Connection, lot_id: int) -> bool:
    """L'essai du projet est accepté (il est au Jeu, ou « Terminé ») : y faire revenir un objet le fera refaire."""
    lot = conn.execute("SELECT essai_fait FROM lots WHERE id = ?", (lot_id,)).fetchone()
    return bool(lot and lot["essai_fait"])


def question_remise(conn: sqlite3.Connection, lot_id: int, nom: str) -> str | None:
    """Ce que « Remettre dans le projet » (ou la case recochée de l'étape Objets) demande avant d'agir, quand l'essai
    du projet est accepté : l'objet remis n'est pas décidé, le projet revient en arrière et son essai sera à
    refaire. None quand l'essai n'est pas accepté : l'objet se remet sans question."""
    if not essai_accepte(conn, lot_id):
        return None
    return f"Remettre « {nom} » dans le projet ? {ESSAI_A_REFAIRE}"


def ce_qui_est_perdu(conn: sqlite3.Connection, lot_id: int, o: dict) -> str:
    """Ce que dit la question de retirer un objet lancé : ce qu'il a coûté chez Meshy (ses images et ses
    fabrications, `couts.credits_meshy_objet`), qui ne revient pas, ou « Rien n'est dépensé » ; et qu'il se remet sans
    rien payer. Accordé au genre de son nom quand l'app le connaît."""
    credits = couts.credits_meshy_objet(conn, lot_id, o["id"])["credits"]
    lui = accords.accorde(o.get("genre_nom"), "lui", "elle")
    le = accords.accorde(o.get("genre_nom"), "le", "la")
    if credits:
        un = credits == 1
        perdu = (
            f"{prix_texte(credits)} {'dépensé' if un else 'dépensés'} pour {lui} ne "
            f"{'revient' if un else 'reviennent'} pas"
        )
    else:
        perdu = f"Rien n'est dépensé pour {lui}"
    return f"{perdu} ; tu peux {le} remettre sans rien payer."


def question_decoche(conn: sqlite3.Connection, lot_id: int, o: dict) -> str | None:
    """Ce que la case décochée de l'étape Objets demande avant d'agir. Un objet lancé (`est_lance`) sort du projet :
    la question dit ce qui est perdu (`ce_qui_est_perdu`). Dans un projet dont l'essai est accepté, l'objet, gardé ou
    non, sort aussi du projet, et l'essai accepté valait pour les objets d'alors : la question le dit. None quand
    l'objet se décoche sans question (pas encore lancé, l'essai pas accepté)."""
    essai = essai_accepte(conn, lot_id)
    if not (est_lance(o) or essai):
        return None
    question = f"Retirer « {o['nom']} » du projet ?"
    if est_lance(o):
        question += f" {ce_qui_est_perdu(conn, lot_id, o)}"
    if essai:
        question += f" {ESSAI_A_REFAIRE}"
    return question


def _demander_avant_de_remettre(
    conn: sqlite3.Connection, lot_id: int, nom: str, confirme: bool
) -> None:
    """Remettre un objet retiré dans un projet dont l'essai est accepté se confirme d'abord : sans le oui, refusé
    avec la question (RetraitImpossible), et rien ne change."""
    question = None if confirme else question_remise(conn, lot_id, nom)
    if question:
        raise RetraitImpossible(question)


def question_retrait(nom: str, dernier: bool = False, essai: bool = False) -> str:
    """Ce que « Retirer du projet » demande avant d'agir. `dernier` : c'est le dernier objet du projet
    (`dernier_objet`), et la question le dit ; `essai` : l'essai du projet est accepté (`essai_accepte`), il sera à
    refaire, et la question le dit aussi."""
    suite = (
        "C'est le dernier objet du projet : il n'aura plus rien à fabriquer."
        if dernier
        else "Le projet avance sans lui."
    )
    if essai:
        suite += f" {ESSAI_A_REFAIRE}"
    return f"Retirer « {nom} » du projet ? {suite} Rien n'est dépensé, et tu peux le remettre."


def _objet(conn: sqlite3.Connection, lot_id: int, objet_id: int) -> dict:
    o = next((x for x in objets_du_lot(conn, lot_id) if x["id"] == objet_id), None)
    if o is None:
        raise LotIntrouvable(f"objet {objet_id} introuvable dans le projet {lot_id}")
    return o


def retirer_objet(
    conn: sqlite3.Connection, lot_id: int, objet_id: int, confirme: bool = False
) -> dict:
    """« Retirer du projet » un objet en échec : le projet avance sans lui. Rien n'est dépensé ni effacé : l'objet
    garde sa fabrication, et « Remettre dans le projet » le retrouve tel quel. Sans confirmation, refusé avec la
    question à poser. Le dernier objet du projet retiré, le projet reste à la Fabrication (`tous_retires`).
    """
    with db.transaction(conn):
        # La question se décide dans la transaction qui retire, comme pour la case de l'étape Objets.
        objets = objets_du_lot(conn, lot_id)
        o = next((x for x in objets if x["id"] == objet_id), None)
        if o is None:
            raise LotIntrouvable(f"objet {objet_id} introuvable dans le projet {lot_id}")
        if o["retire"] or not o["en_echec"]:
            raise RetraitImpossible(
                "seul un objet en échec se retire du projet depuis la Fabrication"
            )
        dernier = dernier_objet(objets, objet_id)
        if not confirme:
            raise RetraitImpossible(
                question_retrait(o["nom"], dernier, essai_accepte(conn, lot_id))
            )
        _retenir(conn, lot_id, objet_id, retenu=False)
        evenements.ecrire(
            conn,
            "objet_retire",
            accords.dit(o["nom"], o["genre_nom"], "retiré", "retirée", " du projet"),
            ("Le projet n'a plus rien à fabriquer." if dernier else "Le projet avance sans lui."),
            lien=adresses.projet(lot_id, "generation", objet=objet_id),
            lot_id=lot_id,
            objet_id=objet_id,
        )
    o = _arreter_sa_fabrication(conn, lot_id, objet_id)
    _suivre_a_valider(conn, lot_id)
    return o


def remettre_objet(
    conn: sqlite3.Connection, lot_id: int, objet_id: int, confirme: bool = False
) -> dict:
    """« Remettre dans le projet » un objet retiré après son lancement (depuis sa carte en échec, ou décoché à l'étape
    Objets) : il revient là où il en était, sans rien payer ni rien lancer (en échec, ou prêt : à valider). Dans un
    projet dont l'essai est accepté, le projet revient en arrière et son essai sera à refaire : sans confirmation,
    refusé avec la question à poser (`question_remise`), et rien ne change.
    """
    with db.transaction(conn):
        # La question se décide dans la transaction qui remet, comme pour la case de l'étape Objets.
        o = _objet(conn, lot_id, objet_id)
        if not o["retire"] or not est_lance(o):
            raise RetraitImpossible("seul un objet retiré du projet après son lancement s'y remet")
        _demander_avant_de_remettre(conn, lot_id, o["nom"], confirme)
        _retenir(conn, lot_id, objet_id, retenu=True)
        evenements.ecrire(
            conn,
            "objet_remis",
            accords.dit(o["nom"], o["genre_nom"], "remis", "remise", " dans le projet"),
            lien=adresses.projet(lot_id, "generation", objet=objet_id),
            lot_id=lot_id,
            objet_id=objet_id,
        )
    _suivre_a_valider(conn, lot_id, revient=True)
    return _objet(conn, lot_id, objet_id)


def verifier_la_liste(objets: list[dict]) -> None:
    """« Choisir les looks » est refusé (BriefIncomplet) sans objet retenu, et tant qu'un objet coché n'a aucun moyen
    d'être fabriqué (« À créer »), ou porte une façon que l'app ne sait pas fabriquer (une liste d'avant).
    """
    retenus = [o for o in objets if not o["retire"]]
    if not retenus:
        raise BriefIncomplet(
            "aucun objet retenu : demande une liste à Claude et coche ce que tu veux fabriquer"
        )
    a_creer = [o["nom"] for o in retenus if o["voie"] == "a_creer"]
    if a_creer:
        raise BriefIncomplet(
            "aucun script ne sait encore construire : "
            + ", ".join(a_creer)
            + " (fais-le écrire par Claude Code, ou passe l'objet par IA)"
        )
    # Une liste d'avant : l'app ne sait pas fabriquer un objet « mixte » ou « cc0 », et n'en change pas la façon seule.
    a_choisir = [o["nom"] for o in retenus if o["voie"] in VOIES_PAS_CONSTRUITES]
    if a_choisir:
        raise BriefIncomplet(
            "façon de fabriquer à choisir avant de lancer : "
            + ", ".join(a_choisir)
            + " (par IA ou par script, sur sa ligne)"
        )


def a_l_etape_objets(objets: list[dict]) -> list[dict]:
    """Les objets retenus encore à l'étape Objets : « Choisir les looks » les fait avancer (au Look, repris de la
    Bibliothèque, ou retirés s'ils sont hors périmètre)."""
    return [o for o in objets if not o["retire"] and o["etape"] == "brief"]


def valider_la_liste(
    conn: sqlite3.Connection, lot: dict, objets: list[dict], par_objet_ia: int
) -> None:
    """« Choisir les looks », dans la transaction de l'appelant, la liste vérifiée (`verifier_la_liste`) : les objets
    retenus de l'étape Objets passent au Look ; les réutilisés sont déjà faits ; les hors périmètre sont retirés. Rien
    n'est réécrit qui ne change pas : recliqué une fois tout passé, ni « Liste validée » ni prévision de nouveau. La
    prévision du projet compte `par_objet_ia` crédits par objet fait par IA, au tarif de Meshy (`facons.prix_de`).
    """
    passes = a_l_etape_objets(objets)
    if not passes:
        return
    for o in passes:
        if o["voie"] == "hors_perimetre":
            conn.execute("UPDATE objets SET retire = 1 WHERE id = ?", (o["id"],))
        elif o["voie"] == "reutilise":
            conn.execute("UPDATE objets SET etape = 'garde' WHERE id = ?", (o["id"],))
        else:
            conn.execute("UPDATE objets SET etape = 'references' WHERE id = ?", (o["id"],))
            conn.execute("UPDATE pieces SET etape = 'references' WHERE objet_id = ?", (o["id"],))
    # La liste validée ne se repropose plus : une liste reproposée qui attendait une réponse ne vaut plus.
    conn.execute(
        "UPDATE lots SET credits_prevus = ?, liste_en_attente_json = NULL WHERE id = ?",
        (estimation_credits(objets, par_objet_ia), lot["id"]),
    )
    _touch(conn, lot["id"])
    evenements.ecrire(
        conn,
        "brief_valide",
        f"Liste validée : {nom_ou_numero(lot)}",
        f"{len([o for o in objets if not o['retire']])} objets retenus.",
        niveau="info",
        lot_id=lot["id"],
    )
    synchroniser_etat(conn, lot["id"])


def estimation_appliquer_style(
    conn: sqlite3.Connection, cfg: dict, lot_id: int, style_id: int
) -> dict:
    """Correction 11 : « Appliquer la vN » dit ce qu'il faudrait refaire et son prix. Un objet fait par script se refait
    sans crédit ; un objet fait par IA repasse par le Look puis par Meshy : ses looks et son objet, au tarif de
    l'adaptateur Meshy (`facons.prix_de`), jamais un nombre écrit ici."""
    # Import local : les façons lisent les projets, pas l'inverse.
    from api.services import facons

    _ligne(conn, lot_id)
    if db.une(conn, "SELECT 1 FROM styles WHERE id = ?", (style_id,)) is None:
        raise ValueError(f"style {style_id} introuvable")
    objets = [
        o for o in objets_du_lot(conn, lot_id) if not o["retire"] and RANG.get(o["etape"], 1) >= 3
    ]
    code = [o["nom"] for o in objets if o["voie"] == "code"]
    ia = [o["nom"] for o in objets if o["voie"] in ("ia", "mixte")]
    return {
        "objets_code": code,
        "objets_ia": ia,
        "credits": len(ia) * facons.prix_de(facons.IA, cfg),
        "lancement_possible": False,
        # Ce que la fenêtre ne fait pas, dit tel quel : elle chiffre, elle n'applique rien.
        "raison": "L'app ne sait pas encore appliquer une nouvelle version du style à un projet",
    }
