"""Écran Génération d'un lot (Generation.dc.html) : ce qui se fabrique, ce qui tourne, ce que ça coûte.

Tout vient de la base : étapes des objets, tâches du lot, coûts, registre des générateurs, battement du worker.
Les objets y arrivent depuis les Références (« Lancer la génération 3D ») : code par Blender, IA par Meshy puis
Blender. Un objet lancé « mixte » ou « cc0 » (des données d'avant) est en échec : l'app ne sait pas le fabriquer ainsi,
et sa carte propose de le refaire par IA ou par script (api/services/facons.py).

Un objet en échec (`lots.objets_du_lot`) dit « En échec », son motif (api/services/echecs.py : ce qui ne va pas · quoi
faire) et ses boutons, chacun avec son prix : « Refaire » est gratuit quand il reprend l'objet déjà reçu ou la
commande déjà passée (`fabrication_ia.reprend_sans_commander`, la règle que suit le lancement), sinon au tarif de
Meshy. Retiré du projet après son lancement (depuis sa carte, ou décoché à l'étape Objets), un objet reste visible
« Retiré », quel que soit son état, avec « Remettre dans le projet ». L'écran commence par l'annonce des objets en
échec, et son aide dit ce que l'app fait d'un échec : elle réessaie seule, ou l'objet attend.
"""

from __future__ import annotations

import json
import sqlite3

from api import config as cfgmod
from api import db
from api.adapters import get_meshy
from api.adapters.meshy.base import IMAGES_REFERENCE_PAR_OBJET
from api.services import (
    adresses,
    avis,
    brief,
    couts,
    echecs,
    fabrication,
    fabrication_ia,
    facons,
    generateurs_registre,
    images_meshy,
    plafond,
    styles,
    taches,
    workers,
)
from api.services import lots as lots_svc
from api.services.routage import VOIES_SANS_FABRICATION

ETAPES = ("generation", "finition", "tests", "rendus")
LIBELLES = {
    "generation": "Fabrication",
    "finition": "Finition",
    "tests": "Contrôles",
    "rendus": "Rendus",
}
# Où en est un objet pendant sa fabrication, tel que sa carte le dit. La première étape dépend de sa façon d'être
# fabriqué : Blender le construit par son script ; ou Meshy le fabrique, puis Blender ouvre le fichier reçu.
SCRIPT, MESHY, IMPORT = "Script", "Meshy", "Import"
# Le travail qui dessine les images de look d'un objet (`references.TYPE_IMAGES`) : une série payée à l'arrivée.
TYPE_IMAGES_DE_LOOK = "references_images"
FINIES = ("revue", "garde", "rejete", "archive")
FILES = {
    "gpu": "carte graphique",
    "meshy": "Meshy",
    "blender": "Blender",
    # La liste de Claude, son avis et le pack : des travaux de l'app, pas tous de Claude.
    "api": "Atelier 3D",
}
EN_ECHEC = "En échec"
RETIRE = "Retiré"


def _recu_de_meshy(essai: dict | None) -> bool:
    """Meshy a livré l'objet de cette fabrication : Blender n'a plus qu'à ouvrir le fichier reçu."""
    return bool(essai and json.loads(essai.get("source_json") or "{}").get("glb"))


def _parcours(o: dict, essai: dict | None) -> tuple[list[tuple[str, str]], int]:
    """Les étapes de la fabrication de cet objet, (clé, mot de l'écran), et le rang de celle où il en est : -1 quand
    rien n'a commencé, leur nombre quand tout est fait. Un objet fait par IA passe par « Meshy » puis « Import »,
    un objet fait par script par « Script » ; puis « Finition », « Contrôles », « Rendus » pour tous.
    """
    suite = [(cle, LIBELLES[cle]) for cle in ETAPES[1:]]
    if o["voie"] == "ia":
        etapes = [("meshy", MESHY), ("import", IMPORT), *suite]
    elif o["voie"] == "code":
        etapes = [("generation", SCRIPT), *suite]
    elif o["voie"] == "cc0":
        etapes = [("generation", IMPORT), *suite]
    else:
        etapes = [("generation", LIBELLES["generation"]), *suite]
    avant = len(etapes) - len(suite)  # les étapes d'avant la finition
    if o["etape"] in FINIES:
        rang = len(etapes)
    elif o["etape"] == "generation" and essai is None and o["voie"] != "code":
        rang = -1  # lancé sans fabrication (« mixte », « cc0 ») : aucune étape n'a commencé
    elif o["etape"] == "generation":
        rang = 1 if o["voie"] == "ia" and _recu_de_meshy(essai) else 0
    elif o["etape"] in ETAPES:
        rang = avant + ETAPES.index(o["etape"]) - 1
    else:
        rang = -1  # au brief ou aux références : rien n'a commencé
    return etapes, rang


def _puces(o: dict, essai: dict | None = None) -> list[dict]:
    etapes, rang = _parcours(o, essai)
    echec = bool(o.get("en_echec"))
    return [
        {
            "cle": cle,
            "libelle": libelle,
            "etat": (
                "fait"
                if i < rang
                else ("echec" if echec else "en_cours") if i == rang else "a_faire"
            ),
        }
        for i, (cle, libelle) in enumerate(etapes)
    ]


def _fournisseur(o: dict, meshy_simule: bool) -> str:
    """Qui fabrique l'objet, en mots de l'écran : « Par script · Blender », « Par IA · Meshy (simulé) »."""
    meshy = "Meshy (simulé)" if meshy_simule else "Meshy"
    if o["voie"] == "code":
        return "Par script · Blender"
    if o["voie"] == "ia":
        return f"Par IA · {meshy}"
    return "Façon à choisir"


def _statut(o: dict, essai: dict | None = None) -> tuple[str, str, int]:
    """(texte, ton, pourcentage) d'un objet, d'après son étape et son dernier essai. Pendant la fabrication, le
    texte est l'étape où il en est, seule : « Meshy », « Script », « Import », « Finition », « Contrôles »,
    « Rendus »."""
    etapes, rang = _parcours(o, essai)
    if o["retire"]:
        # Retiré du projet après son lancement, quel que soit son état (en échec, prêt, en cours) : il se remet.
        return RETIRE, "idle", round(100 * max(rang, 0) / len(etapes))
    if o.get("en_echec"):
        return EN_ECHEC, "echec", round(100 * max(rang, 0) / len(etapes))
    if o["etape"] in FINIES:
        return "Prêt à valider", "good", 100
    if o["etape"] == "generation" and essai is None and o["voie"] != "code":
        return "En attente", "idle", 0
    if o["etape"] in ETAPES:
        return etapes[rang][1], "run", round(100 * rang / len(etapes))
    if o["etape"] == "references":
        return "Attend son look", "idle", 0
    return "À l'étape Objets", "idle", 0


def _depuis(conn: sqlite3.Connection, o: dict, essai: dict | None) -> str | None:
    """Depuis quand l'objet en est à son étape : l'heure du serveur où il y est entré ; None quand rien ne se
    fabrique pour lui (fini, en échec, retiré, pas lancé). « Script » et « Meshy » datent du lancement, « Import »
    de la livraison de Meshy : l'heure où le travail de l'étape a été mis en file. « Finition », « Contrôles » et
    « Rendus » : l'heure où la fabrication y est entrée (`essais.etape_le`)."""
    if essai is None or o["etape"] not in ETAPES or o.get("en_echec") or o["retire"]:
        return None
    if o["etape"] != "generation":
        return essai.get("etape_le") or essai["debute_le"]
    if o["voie"] == "ia":
        travail = (
            fabrication_ia.TYPE_FINITION
            if _recu_de_meshy(essai)
            else fabrication_ia.TYPE_GENERATION
        )
    else:
        travail = fabrication.TYPE_TACHE
    mis_en_file = db.une(
        conn,
        "SELECT MIN(cree_le) AS le FROM taches WHERE essai_id = ? AND type = ?",
        (essai["id"], travail),
    )
    return (mis_en_file and mis_en_file["le"]) or essai["debute_le"]


def credits_a_venir(conn: sqlite3.Connection, lot_id: int, objets: list[dict], meshy) -> int:
    """Ce que coûtera ce qui est lancé ou choisi dans le projet et pas encore payé, au tarif de Meshy : les travaux
    en file ou en cours qui paieront à l'arrivée (une série d'images de look, un objet 3D commandé : au lancement,
    par « Refaire », par une relance automatique), et l'objet 3D de chaque look choisi qui n'est pas encore lancé,
    quand son lancement en commandera un (pas quand il reprendra l'objet déjà reçu : la règle du lancement,
    `fabrication_ia.reprend_sans_commander`). Un travail qui reprend une commande déjà passée à Meshy (« Refaire ·
    gratuit ») ne compte rien : cette commande est déjà dans la dépense. Une image se paie à sa commande : une série
    en cours ne compte que les images qu'elle n'a pas encore commandées. Un objet retiré ne compte plus. Ce que chaque
    travail paiera encore est la règle du plafond (`plafond.cout`). La prévision de la tuile « Crédits » est la
    dépense plus ceci : elle suit chaque commande, et la dépense ne la dépasse jamais.
    """
    en_file = sum(
        plafond.cout(conn, taches._charger(r), meshy)
        for r in db.toutes(
            conn,
            """SELECT t.* FROM taches t LEFT JOIN objets o ON o.id = t.objet_id
               WHERE t.lot_id = ? AND t.etat IN ('en_attente', 'en_cours') AND t.type IN (?, ?)
                 AND COALESCE(o.retire, 0) = 0""",
            (lot_id, TYPE_IMAGES_DE_LOOK, fabrication_ia.TYPE_GENERATION),
        )
    )
    looks_choisis = sum(
        1
        for o in objets
        if o["voie"] == "ia"
        and not o["retire"]
        and o["etape"] == "references"
        and o.get("reference_id") is not None
        and not fabrication_ia.reprend_sans_commander(conn, o)
    )
    return en_file + looks_choisis * meshy.credits_3d


def _en_attente_ia(conn: sqlite3.Connection, o: dict) -> bool:
    return (
        o["voie"] != "code"
        and o["etape"] == "generation"
        and not db.une(conn, "SELECT 1 FROM essais WHERE objet_id = ?", (o["id"],))
    )


def prix_refaire(conn: sqlite3.Connection, o: dict, credits_3d: int) -> int:
    """Ce que coûte « Refaire » sur cet objet, en crédits : rien pour un objet fait par script, ni quand il reprend
    l'objet déjà reçu de Meshy ou la commande déjà passée (`fabrication_ia.reprend_sans_commander`, la règle que
    suit le lancement) ; sinon un objet 3D au tarif de Meshy. Le bouton l'affiche et le porte (`corps.prix`), et le
    clic le vérifie (`refaire`)."""
    gratuit = o["voie"] != "ia" or fabrication_ia.reprend_sans_commander(conn, o)
    return 0 if gratuit else credits_3d


def refaire(
    conn: sqlite3.Connection,
    cfg: dict,
    lot_id: int,
    objet_id: int,
    prix: int | None = None,
) -> list[int]:
    """« Refaire » depuis la carte d'un objet : une nouvelle fabrication, par Meshy ou par son script ; renvoie ses
    tâches. Le prix affiché engage le clic : `prix` est celui que portait le bouton cliqué, et s'il n'est plus celui
    du geste (une autre image choisie depuis, une carte pas relue), rien n'est lancé (`facons.PrixChange`). Sans
    `prix`, rien n'est vérifié. Ce qui empêche de fabriquer l'objet (retiré, déjà en cours) se dit d'abord. Tout se
    relit et se crée dans la transaction du lancement : deux clics ensemble ne commandent qu'un objet, le second
    dit « déjà en cours de fabrication ».
    """
    o = next((x for x in lots_svc.objets_du_lot(conn, lot_id) if x["id"] == objet_id), None)
    if o is not None and o["voie"] == "ia":
        return [fabrication_ia.lancer(conn, cfg, lot_id, objet_id, prix=prix)]
    return fabrication.lancer(conn, cfg, lot_id, objet_id, prix=prix)


def _actions(
    conn: sqlite3.Connection,
    lot_id: int,
    o: dict,
    essai: dict | None,
    peut_fabriquer: bool,
    peut_rechoisir: bool,
    credits_3d: int,
    dernier: bool = False,
    autres_facons: list[dict] | None = None,
    depasse_3d: int = 0,
) -> list[dict]:
    """Les boutons de la carte d'un objet, le geste que nomme son motif en premier. Les boutons de reprise disent
    leur prix : « Refaire » est gratuit pour un objet fait par script et quand il reprend l'objet déjà reçu de
    Meshy, ou la commande déjà passée ; une autre image commande un nouvel objet, une autre version du script est
    gratuite. Pas de « Refaire »
    quand le script de l'objet a échoué : avec les mêmes réglages, il échouerait de même. `depasse_3d` : de combien
    un objet 3D de plus ferait passer le plafond Meshy ; un bouton qui en commanderait un le dit
    (« · dépasse ton plafond Meshy de 10 ») et ne se clique pas (`desactive`).
    """
    objet = f"/api/lots/{lot_id}/objets/{o['id']}"
    if o["retire"]:
        remettre = {"texte": "Remettre dans le projet", "post": f"{objet}/remettre"}
        # Dans un projet dont l'essai est accepté, le remettre se confirme : l'essai sera à refaire.
        question = lots_svc.question_remise(conn, lot_id, o["nom"])
        if question:
            remettre["confirmation"] = question
        return [remettre]
    ia = o["voie"] == "ia"
    cause = echecs.cause(essai) if o["en_echec"] else None
    reprises = []
    if peut_fabriquer and essai is not None and cause != echecs.SCRIPT:
        prix = prix_refaire(conn, o, credits_3d)
        depasse = depasse_3d if prix else 0
        reprises.append(
            {
                "texte": f"Refaire · {lots_svc.prix_texte(prix)}{plafond.suffixe(depasse)}",
                "post": f"/api/lots/{lot_id}/fabriquer",
                # Le prix affiché part avec le clic : il est refusé si ce n'est plus celui du geste.
                "corps": {"objet_id": o["id"], "prix": prix},
                **({"desactive": True} if depasse else {}),
            }
        )
    if peut_rechoisir:
        autre = {
            "texte": (
                f"Choisir une autre image · {lots_svc.prix_texte(credits_3d)}"
                f"{plafond.suffixe(depasse_3d)}"
                if ia
                else f"Choisir une autre version · {lots_svc.prix_texte(0)}"
            ),
            "post": f"{objet}/rouvrir",
            "puis": adresses.projet(lot_id, "references"),
            **({"desactive": True} if ia and depasse_3d else {}),
        }
        # Des contrôles qui ratent encore : refaire redonnerait un objet du même look, le motif dit d'en changer.
        reprises.insert(0 if cause == echecs.CONTROLES else len(reprises), autre)
    actions = []
    if cause in echecs.OUTILS:
        actions.append({"texte": echecs.OUTILS[cause], "vers": echecs.REGLAGES})
    actions += reprises
    # Repartir par l'autre façon (« Refaire par script · gratuit », « Refaire par IA · 42 crédits »).
    actions += autres_facons or []
    if o["en_echec"]:
        actions.append(
            {
                "texte": "Retirer du projet",
                "post": f"{objet}/retirer",
                # `dernier` : c'est le dernier objet du projet, et la question le dit ; l'essai accepté aussi.
                "confirmation": lots_svc.question_retrait(
                    o["nom"], dernier, lots_svc.essai_accepte(conn, lot_id)
                ),
            }
        )
    return actions


def _annonce(lignes: list[dict], tous_retires: bool = False) -> dict | None:
    """Ce que l'écran dit d'abord quand des objets sont en échec : ils attendent un geste. Pour un seul, avec le
    geste que nomme son motif (le premier bouton de sa carte). Quand tous les objets du projet sont retirés, il le
    dit à la place : le projet n'a plus rien à fabriquer tant qu'aucun n'est remis."""
    if tous_retires:
        retires = [x for x in lignes if x["retire"]]
        return {
            "texte": "Tous les objets du projet sont retirés : remets-en un pour continuer",
            "actions": retires[0]["actions"][:1] if len(retires) == 1 else [],
        }
    echoues = [x for x in lignes if x["en_echec"] and not x["retire"]]
    if not echoues:
        return None
    if len(echoues) == 1:
        return {
            "texte": "1 objet a échoué : il t'attend",
            "actions": echoues[0]["actions"][:1],
        }
    return {
        "texte": f"{len(echoues)} objets ont échoué : ils t'attendent",
        "actions": [],
    }


def _aide(cfg: dict, credits_3d: int) -> str:
    """Ce que l'app fait d'un objet qui échoue, avec ses vrais nombres : le réglage des relances, le tarif de Meshy."""
    relances = cfgmod.relances_max(cfg)
    if not relances:
        return "Si un objet échoue, il t'attend ici avec « Refaire »."
    prix = lots_svc.prix_texte(credits_3d)
    return (
        "Si un objet échoue, l'app réessaie seule quand une nouvelle fabrication peut réussir "
        f"({relances} fois au plus, {prix} par nouvel objet commandé à Meshy) ; "
        "sinon l'objet t'attend ici avec « Refaire »."
    )


# Les travaux dont la relance commande à Meshy (des images qu'il n'a pas encore rendues) ou à Claude (un appel).
TRAVAUX_MESHY = (TYPE_IMAGES_DE_LOOK, styles.TYPE_TACHE_PLANCHE)
TRAVAUX_CLAUDE = ("proposer_liste", "avis_ia")
RELIRE = "Relis l'écran avant de recommencer."


def prix_de_la_relance(conn: sqlite3.Connection, cfg: dict, t: dict) -> dict | None:
    """Ce que « Relancer » ce travail commanderait, tel que son bouton le dit après « · » (`texte`), et le prix que son
    clic porte (`prix`) : pour des images, celles que Meshy n'a pas encore rendues pour lui, en crédits (« 3 crédits »,
    « gratuit » quand il reprend ce qui est déjà reçu) ; pour un appel à Claude (la liste, l'avis de l'IA), « simulé,
    gratuit » en simulé, son prix au plus en réel, en dollars. None pour un travail qui ne commande rien à Meshy ni à
    Claude (Blender, la file) : son bouton dit « Relancer » tout court."""
    params = t["params"] if isinstance(t.get("params"), dict) else {}
    if t["type"] in TRAVAUX_MESHY:
        demandees = (
            len(params.get("objets") or [])
            if t["type"] == styles.TYPE_TACHE_PLANCHE
            else IMAGES_REFERENCE_PAR_OBJET
        )
        credits = images_meshy.a_recommander(conn, t, demandees) * get_meshy(cfg).credits_image
        return {"monnaie": "credits", "prix": credits, "texte": lots_svc.prix_texte(credits)}
    if t["type"] not in TRAVAUX_CLAUDE:
        return None
    if cfgmod.mode(cfg, "claude") != "reel":
        return {"monnaie": "usd", "prix": 0, "texte": avis.SIMULE_GRATUIT}
    usd = None
    try:
        if t["type"] == "proposer_liste" and t["lot_id"]:
            usd = brief.prix_au_plus(conn, cfg, lots_svc._ligne(conn, t["lot_id"]))
        elif t["type"] == "avis_ia" and (t.get("essai_id") or params.get("essai_id")):
            usd = avis.prix_d_un_avis(conn, cfg, int(t.get("essai_id") or params["essai_id"]))
    except (LookupError, TypeError, OSError, ValueError):
        usd = None  # le projet, son style ou la fabrication ne se lisent plus : pas de prix inventé
    if usd is None:
        return {"monnaie": "usd", "prix": None, "texte": avis.PRIX_INCONNU}
    return {"monnaie": "usd", "prix": usd, "texte": avis.au_plus(usd)}


def bouton_relancer(conn: sqlite3.Connection, cfg: dict, t: dict) -> dict | None:
    """Le bouton « Relancer » d'un travail échoué ou annulé, tel que la liste des travaux le montre : avec son prix
    quand il commande à Meshy ou à Claude (« Relancer · 3 crédits », « Relancer · simulé, gratuit »), et le prix que
    son clic porte (`corps.prix`, vérifié par `relancer`) ; « Relancer » tout court sinon. None quand le travail ne
    se relance pas."""
    if not taches.peut_relancer(conn, t):
        return None
    prix = prix_de_la_relance(conn, cfg, t)
    if prix is None:
        return {"texte": "Relancer"}
    # Des images que Meshy n'a pas rendues : au-delà du plafond, le bouton le dit et ne se clique pas.
    depasse = (
        plafond.depassement(conn, cfg, plafond.cout(conn, t, get_meshy(cfg))) if prix["prix"] else 0
    )
    bouton = {"texte": f"Relancer · {prix['texte']}{plafond.suffixe(depasse)}"}
    if prix["prix"] is not None:
        bouton["corps"] = {"prix": prix["prix"]}
    if depasse:
        bouton["desactive"] = True
    return bouton


def relancer(conn: sqlite3.Connection, cfg: dict, tache_id: int, prix: float | None = None) -> dict:
    """« Relancer » un travail échoué ou annulé, au prix que son bouton affichait (`prix` ; sans lui, rien n'est
    vérifié). S'il n'est plus celui de la relance (une autre fenêtre l'a relancé et il a reçu ses images, le mode de
    Claude a changé), rien ne part (`facons.PrixChange`, « Le prix a changé »). Le prix se lit avant la relance : un
    travail échoué ou annulé ne bouge pas entre les deux. La relance elle-même se décide dans sa transaction (un
    double clic ne relance qu'une fois), avec le plafond Meshy : deux relances passées ensemble ne le franchissent
    pas."""
    t = taches.lire_tache(conn, tache_id)
    if prix is not None and taches.peut_relancer(conn, t):
        _verifier_le_prix(prix, prix_de_la_relance(conn, cfg, t))
    with db.transaction(conn):
        t = taches.lire_tache(conn, tache_id)
        if t["type"] in TRAVAUX_MESHY and taches.peut_relancer(conn, t):
            # Ce que la relance commandera à Meshy (les images que Meshy n'a pas encore rendues pour elle) ne passe
            # pas le plafond.
            plafond.verifier(conn, cfg, plafond.cout(conn, t, get_meshy(cfg)))
        taches.relancer_dans(conn, tache_id)
    return taches.lire_tache(conn, tache_id)


def _verifier_le_prix(affiche: float, actuel: dict | None) -> None:
    """Le prix que portait le bouton cliqué, comparé à celui de la relance : en crédits comme les autres boutons
    (`facons.verifier_prix`), en dollars au centime près pour un appel à Claude."""
    if actuel is None:
        return  # rien à payer : le clic part
    if actuel["monnaie"] == "credits":
        facons.verifier_prix(round(affiche), actuel["prix"], relire=RELIRE)
        return
    if actuel["prix"] is not None and round(affiche, 2) == round(float(actuel["prix"]), 2):
        return
    lu = avis.au_plus(affiche) if affiche else avis.SIMULE_GRATUIT
    raise facons.PrixChange(
        f"Le prix a changé : ce geste coûterait maintenant {actuel['texte']}, pas « {lu} ». {RELIRE}"
    )


def tache_vue(conn: sqlite3.Connection, cfg: dict, t: dict) -> dict:
    progression = (
        (t["resultat"] or {}).get("progression") if isinstance(t["resultat"], dict) else None
    )
    return {
        "id": t["id"],
        "type": t["type"],
        "libelle": taches.libelle(t["type"]),
        "file": t["file"],
        "libelle_file": FILES.get(t["file"], t["file"]),
        "etat": t["etat"],
        "tentatives": t["tentatives"],
        "max_tentatives": t["max_tentatives"],
        # En français, sans nom d'erreur : le texte brut reste en base (et sous « Détails » sur la carte d'un objet).
        "erreur": taches.en_clair(t["erreur"]),
        "progression": progression,
        "cree_le": t["cree_le"],
        "debute_le": t["debute_le"],
        "fini_le": t["fini_le"],
        "reprise_le": t["reprise_le"],
        "lot_id": t["lot_id"],
        "objet_id": t["objet_id"],
        # Il attend le plafond Meshy : « Plafond Meshy atteint : 50 crédits ce mois · Réglages ».
        "attend_plafond": (
            plafond.texte_atteint(t["attend_plafond"])
            if t.get("attend_plafond") is not None and t["etat"] == "en_attente"
            else None
        ),
        # Pas « Relancer » sur la tâche d'une fabrication remplacée (taches.fabrication_remplacee).
        "peut_relancer": taches.peut_relancer(conn, t),
        # « Relancer · 3 crédits » quand il commande à Meshy ou à Claude ; son clic porte ce prix.
        "relancer": bouton_relancer(conn, cfg, t),
        "peut_annuler": t["etat"] in ("en_attente", "en_cours"),
    }


def generateurs_branches(cfg: dict) -> list[dict]:
    """Ce qui fabrique les objets du projet, en mots de l'écran : les scripts (par Blender, gratuits) et Meshy (par
    IA, à son tarif). La carte graphique (ComfyUI) n'y est pas : aucun objet ne passe encore par elle.
    """
    manifestes, _ = generateurs_registre.manifestes()
    meshy = get_meshy(cfg)
    n = len(manifestes)
    return [
        {
            "nom": "Scripts",
            "detail": (
                f"Par script · {lots_svc._pluriel(n, 'script', 'scripts')}, "
                f"{'gratuits' if n > 1 else 'gratuit'}"
                if n
                else "Par script · aucun script pour l'instant"
            ),
            "etat": "Actif" if n else "Aucun script",
            "ton": "good" if n else "idle",
        },
        {
            "nom": "Meshy",
            "detail": f"Par IA · {lots_svc.prix_texte(meshy.credits_3d)} par objet",
            "etat": "Simulé" if meshy.mode == "simule" else "Réel",
            "ton": "idle" if meshy.mode == "simule" else "good",
        },
    ]


def vue(conn: sqlite3.Connection, cfg: dict, lot_id: int) -> dict:
    lots_svc._ligne(conn, lot_id)  # un projet inconnu le dit (LotIntrouvable)
    tous = lots_svc.objets_du_lot(conn, lot_id)
    objets = [o for o in tous if not o["retire"]]
    fabriques = [o for o in objets if o["voie"] not in VOIES_SANS_FABRICATION]
    # Un objet retiré du projet après son lancement (sa carte en échec, sa case à l'étape Objets) reste visible,
    # « Retiré », quel que soit son état : on peut le remettre.
    retires = [o for o in tous if o["retire"] and lots_svc.est_lance(o)]
    # Tous retirés : le projet reste à la Fabrication, où ils se remettent.
    tous_retires = bool(lots_svc.tous_retires(tous))
    meshy_simule = cfgmod.mode(cfg, "meshy") == "simule"
    meshy = get_meshy(cfg)
    credits_3d = meshy.credits_3d
    # Un objet 3D de plus ferait-il passer le plafond Meshy ? « Refaire » et « Choisir une autre image » le disent.
    depasse_3d = plafond.depassement(conn, cfg, credits_3d)
    manifestes, _ = generateurs_registre.manifestes()
    lignes = []
    for o in sorted(fabriques + retires, key=lambda x: (x["ordre"], x["id"])):
        essai = db.une(
            conn,
            "SELECT * FROM essais WHERE objet_id = ? ORDER BY numero DESC LIMIT 1",
            (o["id"],),
        )
        rendus = fabrication.dossier_essai(essai) / "asset" / "rendus" if essai else None
        texte, ton, pct = _statut(o, essai)
        # Sa commande attend le plafond Meshy : rien ne se fabrique, il n'est pas en échec.
        attend = o.get("attend_plafond") is not None and not o["retire"]
        if attend:
            texte, ton = "En attente", "warn"
        if rendus is None or not (rendus / "vignette.png").is_file():
            vignette = (
                f"/api/fichiers/references/{o['reference_id']}" if o.get("reference_id") else None
            )
        else:
            vignette = f"/api/fichiers/essais/{essai['id']}/vignette.png"
        motif = (
            fabrication_ia.motif_refus(conn, o)
            if o["voie"] == "ia"
            else fabrication.motif_refus(conn, o, manifestes)
        )
        asset = db.une(conn, "SELECT id FROM assets WHERE objet_id = ?", (o["id"],))
        # Un objet en échec peut repartir d'une autre référence (variante, image), choisie aux Références. Seulement
        # tant qu'il est à la Fabrication : déjà revenu au Look, il y choisit son image, et le clic serait refusé.
        peut_rechoisir = (
            o["voie"] in ("code", "ia")
            and o["etape"] in fabrication.ETAPES
            and essai is not None
            and essai["etat"] == "echec"
            and motif is None
        )
        if o["retire"]:
            detail = (
                "Le projet n'a plus rien à fabriquer"
                if tous_retires
                else "Le projet avance sans lui"
            )
        elif o["en_echec"] and facons.a_choisir(o):
            detail = facons.motif_a_choisir(o, manifestes)
        elif o["en_echec"]:
            detail = echecs.motif(echecs.lire(essai), o["voie"])
        elif attend:
            detail = plafond.texte_atteint(o["attend_plafond"])
        else:
            detail = None
        actions = _actions(
            conn,
            lot_id,
            o,
            essai,
            motif is None,
            peut_rechoisir,
            credits_3d,
            lots_svc.dernier_objet(tous, o["id"]),
            # L'autre façon se propose ici pour un objet en échec ; pour un objet jeté, à la Validation.
            facons.actions(conn, cfg, lot_id, o, manifestes) if o["en_echec"] else [],
            depasse_3d,
        )
        if attend:
            # « Plafond Meshy atteint : 50 crédits ce mois · Réglages » : le plafond se relève dans Réglages.
            actions = [{"texte": "Réglages", "vers": echecs.REGLAGES}, *actions]
        # Un objet fait par IA qui repart peut encore rater ses contrôles : l'app en commande alors un autre, seule.
        # L'avertissement suit le bouton, quel que soit l'état de l'objet : en échec, ou revenu au Look avec
        # « Refaire » sur sa carte.
        repart = (
            not o["retire"]
            and o["voie"] == "ia"
            and any("corps" in a or "puis" in a for a in actions)
        )
        lignes.append(
            {
                "id": o["id"],
                "nom": o["nom"],
                "voie": o["voie"],
                "fournisseur": _fournisseur(o, meshy_simule),
                "etapes": _puces(o, essai),
                "statut": texte,
                # Pendant la fabrication : depuis quand l'objet en est à cette étape (l'heure du serveur).
                "depuis": None if attend else _depuis(conn, o, essai),
                "ton": ton,
                "pct": pct,
                "en_echec": o["en_echec"],
                "retire": o["retire"],
                # En échec : ce qui ne va pas · quoi faire. Le texte brut de l'outil reste dans essai.erreur.
                "detail": detail,
                "actions": actions,
                # Sous les boutons : ce qui peut suivre le clic, et son prix.
                "ensuite": facons.ensuite(cfg) if repart else None,
                "essai": (
                    {
                        "id": essai["id"],
                        "numero": essai["numero"],
                        "etat": essai["etat"],
                        "erreur": essai["erreur"],
                    }
                    if essai
                    else None
                ),
                # Le rendu de l'objet fabriqué ; avant, la référence choisie aux Références.
                "vignette": vignette,
                "planche": (
                    f"/api/fichiers/essais/{essai['id']}/planche.png"
                    if rendus and (rendus / "planche.png").is_file()
                    else None
                ),
                "asset_id": asset["id"] if asset else None,
                "peut_fabriquer": motif is None,
                "motif": motif,
                "peut_rechoisir": peut_rechoisir,
            }
        )
    liste = [
        taches._charger(r)
        for r in db.toutes(
            conn, "SELECT * FROM taches WHERE lot_id = ? ORDER BY id DESC", (lot_id,)
        )
    ]
    credits = couts.credits_meshy_lot(conn, lot_id)
    prets = sum(1 for o in fabriques if o["etape"] in FINIES)
    return {
        "lot_id": lot_id,
        "annonce": _annonce(lignes, tous_retires),
        "aide": _aide(cfg, credits_3d),
        "tuiles": {
            "prets_revue": prets,
            "fabriques": len(fabriques),
            # Un objet en échec n'est pas « en cours » : rien ne tourne pour lui, il attend un geste.
            "en_cours": sum(
                1
                for o in fabriques
                if o["etape"] in ETAPES
                and not o["en_echec"]
                and o.get("attend_plafond") is None
                and not _en_attente_ia(conn, o)
            ),
            "en_echec": sum(1 for o in fabriques if o["en_echec"]),
            # Relances de la file (une tâche refaite) et relances automatiques (un nouvel essai IA après un contrôle).
            "relances": sum(max(0, t["tentatives"] - 1) for t in liste)
            + int(
                db.une(
                    conn,
                    "SELECT COUNT(*) AS n FROM essais e JOIN objets o ON o.id = e.objet_id WHERE o.lot_id = ? "
                    "AND json_extract(e.source_json, '$.relance_de') IS NOT NULL",
                    (lot_id,),
                )["n"]
            ),
            "credits_utilises": credits["credits"],
            "credits_simules": credits["simule"],
            # La prévision suit ce qui se passe : la dépense, plus ce qui est lancé ou choisi et pas encore payé.
            "credits_prevus": credits["credits"] + credits_a_venir(conn, lot_id, tous, meshy),
        },
        "objets": lignes,
        "reutilises": [o["nom"] for o in objets if o["voie"] == "reutilise"],
        "taches": [tache_vue(conn, cfg, t) for t in liste],
        "generateurs": generateurs_branches(cfg),
        "worker": workers.etat(conn),
        "limites_files": {f: int(v) for f, v in cfgmod.limites_files(cfg).items()},
    }


# L'étape du projet où compte chaque travail : le lien de sa tâche y mène. Une règle, à cet endroit seulement.
ETAPE_DU_TRAVAIL = {
    "proposer_liste": "brief",  # la proposition de liste : Objets
    "references_images": "references",  # les images de look : Look
    "references_variantes": "references",
    "fabriquer_code": "generation",  # fabrication, finition, contrôles : Fabrication
    "generer_ia": "generation",
    "finir_ia": "generation",
    "avis_ia": "revue",  # l'avis de l'IA : Validation
    "preparer_pack": "jeu",  # le pack : Jeu
}


def lien_du_travail(tache: dict) -> str | None:
    """Où le lien d'une tâche ouvre son projet : l'étape où ce travail compte (la Fabrication pour un travail
    qu'aucune étape ne réclame) ; None pour une tâche sans projet."""
    if not tache["lot_id"]:
        return None
    ecran = ETAPE_DU_TRAVAIL.get(tache["type"], "generation")
    return adresses.projet(tache["lot_id"], ecran)


def taches_recentes(conn: sqlite3.Connection, cfg: dict, limite: int = 20) -> list[dict]:
    """Pour Réglages · File de tâches : les tâches actives d'abord, puis les plus récentes."""
    rows = db.toutes(
        conn,
        """SELECT * FROM taches ORDER BY CASE etat WHEN 'en_cours' THEN 0 WHEN 'en_attente' THEN 1
                              WHEN 'echouee' THEN 2 ELSE 3 END, id DESC LIMIT ?""",
        (limite,),
    )
    out = []
    for r in rows:
        t = taches._charger(r)
        vue_t = tache_vue(conn, cfg, t)
        if t["lot_id"]:
            lot = db.une(conn, "SELECT nom, besoin FROM lots WHERE id = ?", (t["lot_id"],))
            # Le nom du projet tel qu'il s'affiche partout : le début de sa demande tant que Claude écrit sa liste.
            nom = (lots_svc.nom_affiche(lot) if lot else "") or f"Projet n° {t['lot_id']}"
            vue_t["contexte"] = {"libelle": nom, "lien": lien_du_travail(t)}
        elif t["type"] == "planche_style" and isinstance(t["params"], dict):
            code = t["params"].get("code", "")
            # Le style se nomme par son nom et sa version (« Rome antique stylisée · v1 ») ; son code reste dans le
            # lien, qui l'ouvre dans Styles.
            style = styles.par_code(conn, code)
            vue_t["contexte"] = {
                "libelle": (
                    f"Style {styles.libelle(style['nom'], style['version'])}" if style else "Style"
                ),
                "lien": f"/styles?style={code}",
            }
        else:
            vue_t["contexte"] = None
        out.append(vue_t)
    return out
