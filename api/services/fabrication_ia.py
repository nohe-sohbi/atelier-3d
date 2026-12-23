"""Fabrication par IA (étape 7) : l'image choisie aux Références devient un objet 3D, puis la chaîne commune.

Deux tâches par essai, chacune dans sa file :
1. `generer_ia` (file Meshy) : l'image part à Meshy (image vers 3D, remaillée au budget du style, texturée), on attend
   l'objet, on télécharge le GLB dans le dossier de l'essai. Rien n'est payé deux fois : l'id de la commande est noté
   dans la tâche et gardé avec la fabrication (`source_json.meshy_id`) ; une reprise relit la commande au lieu d'en
   passer une autre. La commande compte dans les crédits du projet dès qu'elle est passée, une seule fois (la ligne de
   coût est tenue par commande). Une commande que Meshy dit ratée ou annulée est remboursée par Meshy, et l'app n'en
   repasse jamais une d'elle-même : l'objet est en échec, et « Refaire » en commande une autre, au prix affiché. Les
   nouvelles tentatives de la file sont pour ce qui est passager (le réseau, un téléchargement coupé, Meshy lent) :
   elles relisent la même commande.
2. `finir_ia` (file Blender) : import du GLB, puis la même chaîne que la voie code (fabrication.executer) : finition
   (échelle, débris, fissures, textures à la taille du style, LOD, collision, export), contrôles, rendus, revue.

Un contrôle bloquant en échec relance un nouvel essai, 3 fois au plus (Réglages : relances automatiques).
« Refaire » après une panne de la machine (l'objet reçu n'a pas été jugé par les contrôles) reprend l'objet déjà reçu
de Meshy pour la même image : rien n'est payé deux fois. Un fichier reçu abîmé ne se reprend pas : « Refaire » en
commande un autre, et l'app ne le recommande jamais d'elle-même. « Abîmé » se décide sur le fichier lui-même
(`pipeline.pack_glb.est_entier` : il lui manque des octets), à la réception puis quand Blender ne l'ouvre pas ; un
fichier entier que Blender n'ouvre pas est une panne de Blender, et se reprend. « Refaire » ne commande jamais un
nouvel objet tant que la commande déjà passée peut encore livrer : quand son objet n'est pas arrivé (Meshy trop lent,
téléchargement coupé, fabrication arrêtée), il reprend cette commande. La même règle (`_a_reprendre`, lue par
`reprend_sans_commander`) dit le prix affiché sur le bouton et ce que fait le clic.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from api import chemins, db
from api import config as cfgmod
from api.adapters import get_meshy
from api.adapters.meshy.base import (
    CommandeInconnue,
    CreditsInsuffisants,
    RefusMeshy,
)
from api.services import adresses, couts, echecs, evenements, fabrication, facons, plafond, taches
from api.services import lots as lots_svc
from api.services import references as references_svc
from api.services import styles as styles_svc
from api.services.taches import TacheDefinitive

TYPE_GENERATION = "generer_ia"
TYPE_FINITION = "finir_ia"
ETAPES_RELANCABLES = ("generation", "finition", "tests", "rendus")


class FichierIncomplet(fabrication.ErreurPassagere):
    """Le fichier téléchargé n'est pas entier : il n'est pas gardé, et la file retente (la nouvelle tentative
    retélécharge la même commande, sans rien payer). Toujours pas entier à la dernière tentative : il est abîmé.
    """

    cause = echecs.FICHIER_ABIME


class MeshyEnRetard(fabrication.ErreurPassagere):
    """La commande est passée, son objet n'est pas arrivé : Meshy fabrique encore, ou le téléchargement a échoué. La
    file retente en relisant la même commande ; à la dernière tentative, l'objet attend avec « Refaire · gratuit »,
    qui la reprend."""

    cause = echecs.MESHY_PAS_LIVRE


class CommandeIntrouvable(fabrication.ErreurPassagere):
    """Meshy ne connaît pas, ou plus, la commande (expirée, introuvable). La file la relit, sans en passer une autre :
    toujours inconnue à la dernière tentative, elle est perdue, et « Refaire » en commande une nouvelle, au prix
    affiché."""

    cause = echecs.MESHY_ECHEC


def options_meshy(style, categorie: str) -> dict[str, Any]:
    """Ce qu'on demande à Meshy : objet texturé (PBR, 2K, le moins cher qui soit texturé), remaillé en triangles au
    budget du style pour la catégorie (la finition n'a presque rien à réduire)."""
    return {
        "ai_model": "latest",
        "should_texture": True,
        "enable_pbr": True,
        "texture_resolution": "2k",
        "should_remesh": True,
        "topology": "triangle",
        "target_polycount": int(style.budget(categorie)),
    }


def _reference(conn: sqlite3.Connection, o: dict) -> dict | None:
    if o.get("reference_id") is None:
        return None
    p = db.une(
        conn,
        "SELECT * FROM propositions WHERE id = ? AND objet_id = ?",
        (o["reference_id"], o["id"]),
    )
    if p is None or p["genre"] not in ("image", "perso"):
        return None
    return {
        "proposition_id": p["id"],
        "genre": p["genre"],
        "fichier": p["fichier"],
        "simule": bool(p["simule"]),
    }


def _tache_active(conn: sqlite3.Connection, objet_id: int, sauf_essai: int | None = None) -> bool:
    """Une tâche Meshy ou Blender en file ou en cours pour cet objet ; celles de l'essai `sauf_essai` ne comptent pas
    (la relance automatique part de la tâche de cet essai, encore en cours)."""
    return (
        db.une(
            conn,
            "SELECT 1 FROM taches WHERE objet_id = ? AND type IN (?, ?) AND etat IN ('en_attente', 'en_cours') "
            "AND (? IS NULL OR essai_id IS NULL OR essai_id != ?)",
            (objet_id, TYPE_GENERATION, TYPE_FINITION, sauf_essai, sauf_essai),
        )
        is not None
    )


def motif_refus(conn: sqlite3.Connection, o: dict, sauf_essai: int | None = None) -> str | None:
    """Pourquoi cet objet IA ne peut pas être fabriqué maintenant, ou None s'il le peut."""
    if o["voie"] != "ia":
        return "pas un objet fait par IA"
    if o["retire"]:
        return "objet retiré du projet : remets-le d'abord dans le projet"
    if o["etape"] == "brief":
        return fabrication.VALIDE_LA_LISTE
    if o["etape"] not in ("references", *ETAPES_RELANCABLES):
        return fabrication.DEJA_FABRIQUE
    if _tache_active(conn, o["id"], sauf_essai):
        return "déjà en cours de fabrication"
    if _reference(conn, o) is None:
        return fabrication.CHOISIS_SON_LOOK
    return None


def lancer(
    conn: sqlite3.Connection,
    cfg: dict,
    lot_id: int,
    objet_id: int,
    relance_de: int | None = None,
    prix: int | None = None,
) -> int:
    """Un essai et sa tâche pour un objet IA ; renvoie l'id de la tâche. Une tâche Meshy qui commande un objet, sauf
    quand la dernière fabrication laisse de quoi repartir sans rien commander (`_a_reprendre`) : l'objet déjà reçu
    part à la finition, la commande déjà passée est attendue par une tâche Meshy qui ne commande rien.

    Rien n'est payé deux fois : ce qui empêche de le fabriquer, le prix du clic (`prix`, celui que le bouton
    affichait) et le numéro de la fabrication se relisent, et la fabrication se crée avec sa tâche, dans une seule
    transaction (`lancer_dans`). Le même clic envoyé deux fois ne fabrique qu'une fois : le second dit « déjà en cours
    de fabrication ».
    """
    lot = lots_svc._ligne(conn, lot_id)
    style = style_du_lot(conn, lot)
    o = next((x for x in lots_svc.objets_du_lot(conn, lot_id) if x["id"] == objet_id), None)
    if o is None:
        raise lots_svc.LotIntrouvable(f"objet {objet_id} introuvable dans le projet {lot_id}")
    copie = None if relance_de is not None else copier_l_objet_recu(conn, o)
    try:
        with db.transaction(conn):
            o = next(x for x in lots_svc.objets_du_lot(conn, lot_id) if x["id"] == objet_id)
            tid = lancer_dans(conn, cfg, lot, o, style, relance_de, copie, prix)
            lots_svc.synchroniser_etat(conn, lot_id)
    finally:
        oublier_la_copie(copie)
    return tid


def style_du_lot(conn: sqlite3.Connection, lot: dict):
    """Le style du projet, lu dans son fichier : avant de prendre la main sur la base."""
    return styles_svc.charger_style(
        db.une(conn, "SELECT code FROM styles WHERE id = ?", (lot["style_id"],))["code"]
    )


def copier_l_objet_recu(conn: sqlite3.Connection, o: dict) -> tuple[int, Path] | None:
    """L'objet déjà reçu de Meshy que le lancement de `o` reprendra, recopié à part avant de prendre la main sur la
    base (une copie de fichier ne fait pas attendre le travail de fond) : (fabrication reprise, copie) ; None quand
    le lancement n'en reprend pas."""
    repris = _a_reprendre(conn, o["id"], _reference(conn, o))
    if repris is None or not repris["recu"]:
        return None
    dossier = fabrication.dossier_essai(repris["essai"])
    ancien = dossier / repris["source"]["glb"]
    # À côté des fabrications de l'objet : la copie se range ensuite dans la nouvelle, d'un simple renommage.
    copie = dossier.parent / f".repris-{repris['essai']['id']}-{uuid.uuid4().hex}{ancien.suffix}"
    shutil.copy2(ancien, copie)
    return repris["essai"]["id"], copie


def oublier_la_copie(copie: tuple[int, Path] | None) -> None:
    """La copie qu'aucun lancement n'a prise (refusé, ou déjà fait par un autre envoi) s'efface."""
    if copie is not None:
        copie[1].unlink(missing_ok=True)


def lancer_dans(
    conn: sqlite3.Connection,
    cfg: dict,
    lot: dict,
    o: dict,
    style,
    relance_de: int | None = None,
    copie: tuple[int, Path] | None = None,
    prix: int | None = None,
) -> int:
    """Comme `lancer`, dans une transaction que l'appelant a déjà ouverte et où il a relu l'objet `o` (le lancement de
    tout un projet, depuis le Look). `copie` : l'objet déjà reçu, recopié avant (`copier_l_objet_recu`) ; il est pris
    s'il est encore celui que la fabrication reprend, sinon l'objet reçu est recopié ici."""
    objet_id, lot_id = o["id"], lot["id"]
    motif = motif_refus(conn, o, sauf_essai=relance_de)
    if motif:
        raise fabrication.FabricationImpossible(motif)
    reference = _reference(conn, o)
    repris = None if relance_de is not None else _a_reprendre(conn, objet_id, reference)
    recu = repris is not None and repris["recu"]
    if prix is not None:
        # Le prix affiché engage le clic : rien quand il reprend sans commander, sinon un objet 3D au tarif de Meshy.
        facons.verifier_prix(prix, 0 if repris is not None else get_meshy(cfg).credits_3d)
    if relance_de is None and repris is None:
        # Un clic qui commandera un objet 3D ne passe pas le plafond Meshy ; une relance automatique, elle, attendra
        # le plafond au moment de commander (`plafond.attendre_si_depasse`).
        plafond.verifier(conn, cfg, get_meshy(cfg).credits_3d)
    numero = 1 + int(
        db.une(
            conn,
            "SELECT COALESCE(MAX(numero), 0) AS n FROM essais WHERE objet_id = ?",
            (objet_id,),
        )["n"]
    )
    source: dict[str, Any] = {"reference": reference, "relance_de": relance_de}
    dossier = f"{lot_id}/{objet_id}/essai-{numero}"
    if recu:
        # L'objet déjà reçu, dans le dossier du nouvel essai : la finition repart de lui, sans Meshy.
        ancien = fabrication.dossier_essai(repris["essai"]) / repris["source"]["glb"]
        glb = Path("source") / ancien.name
        cible = chemins.dossier_lots() / dossier / glb
        cible.parent.mkdir(parents=True, exist_ok=True)
        if copie is not None and copie[0] == repris["essai"]["id"] and copie[1].is_file():
            os.replace(copie[1], cible)
        else:
            shutil.copy2(ancien, cible)
        source.update(
            {
                "repris_de": repris["essai"]["id"],
                "glb": glb.as_posix(),
                "meshy_id": repris["source"].get("meshy_id"),
                "simule": repris["source"].get("simule"),
            }
        )
    elif repris is not None:
        # La commande déjà passée, dont l'objet n'est pas arrivé : cette fabrication l'attend à son tour.
        source.update(
            {
                "repris_de": repris["essai"]["id"],
                "meshy_id": repris["source"]["meshy_id"],
            }
        )
    essai_id = db.inserer(
        conn,
        "essais",
        {
            "objet_id": objet_id,
            "numero": numero,
            "generateur": "meshy",
            "params_json": json.dumps(
                options_meshy(style, o["categorie"] or "prop_moyen"),
                ensure_ascii=False,
            ),
            "source_json": json.dumps(source, ensure_ascii=False),
            "etat": "en_attente",
            "dossier": dossier,
            **({"cout_credits": 0} if recu else {}),
        },
    )
    conn.execute("UPDATE objets SET etape = 'generation' WHERE id = ?", (objet_id,))
    conn.execute("UPDATE pieces SET etape = 'generation' WHERE objet_id = ?", (objet_id,))
    # Il repart : ses échecs d'avant ne sont plus des nouvelles.
    echecs.marquer_lues(conn, objet_id)
    return taches.inserer_tache(
        conn,
        TYPE_FINITION if recu else TYPE_GENERATION,
        "blender" if recu else "meshy",
        {"essai_id": essai_id},
        lot_id=lot_id,
        objet_id=objet_id,
        essai_id=essai_id,
        cfg=cfg,
    )


def _a_reprendre(conn: sqlite3.Connection, objet_id: int, reference: dict | None) -> dict | None:
    """Ce que « Refaire » reprend de la dernière fabrication de l'objet, pour la même image, au lieu de commander un
    nouvel objet à Meshy ; None quand il faut en commander un. La seule règle : `lancer` la suit, et le bouton en
    tire son prix (`reprend_sans_commander`).

    - L'objet reçu (`recu` vrai), arrivé entier, que les contrôles n'ont pas jugé : il repart à la finition.
    - La commande passée (`recu` faux) dont l'objet n'est pas arrivé : elle peut encore livrer, elle est attendue.

    On regarde ce que l'essai contient, pas son état : une fabrication arrêtée par une coupure garde l'étape où elle
    en était. Un essai jugé par les contrôles (rapport en échec) ou réussi ne se reprend pas : il faut un autre
    objet. Un fichier reçu qui n'est pas entier non plus : le reprendre le retrouverait abîmé. Une commande que Meshy
    a ratée, qu'il ne connaît plus, ou qui n'a livré qu'un fichier abîmé, n'est plus gardée avec la fabrication
    (`_oublier_commande`).
    """
    from pipeline import pack_glb

    dernier = db.une(
        conn,
        "SELECT * FROM essais WHERE objet_id = ? ORDER BY numero DESC LIMIT 1",
        (objet_id,),
    )
    if dernier is None or dernier["etat"] == "pret" or dernier["rapport_tests_json"]:
        return None
    source = json.loads(dernier["source_json"] or "{}")
    avant = (source.get("reference") or {}).get("proposition_id")
    if reference is None or avant != reference["proposition_id"]:
        return None
    if source.get("glb"):
        # Absent du disque, ou abîmé : il lui manque des octets.
        entier = pack_glb.est_entier(fabrication.dossier_essai(dernier) / source["glb"])
        return {"essai": dernier, "source": source, "recu": True} if entier else None
    if source.get("meshy_id"):
        return {"essai": dernier, "source": source, "recu": False}
    return None


def reprend_sans_commander(conn: sqlite3.Connection, o: dict) -> bool:
    """« Refaire » sur cet objet reprendrait l'objet déjà reçu de Meshy, ou la commande déjà passée, sans rien
    commander : il est gratuit. La règle même que suit `lancer` ; le bouton en tire son prix.
    """
    return _a_reprendre(conn, o["id"], _reference(conn, o)) is not None


def relances_faites(conn: sqlite3.Connection, essai: dict) -> int:
    """Les relances automatiques qui ont mené à cet essai depuis le dernier lancement à la main (« Lancer »,
    « Refaire », une autre image) : la chaîne de ses `relance_de`."""
    n, courant = 0, essai
    while courant is not None:
        avant = json.loads(courant["source_json"] or "{}").get("relance_de")
        if not avant:
            break
        n += 1
        courant = db.une(conn, "SELECT * FROM essais WHERE id = ?", (avant,))
    return n


def relancer_auto(conn: sqlite3.Connection, cfg: dict, essai: dict, motif: str) -> int | None:
    """Un nouvel essai après un contrôle en échec, s'il reste des relances ; None sinon."""
    objet = db.une(conn, "SELECT * FROM objets WHERE id = ?", (essai["objet_id"],))
    if relances_faites(conn, essai) >= cfgmod.relances_max(cfg):
        return None
    evenements.ecrire(
        conn,
        "relance_auto",
        f"Relance automatique : {objet['nom']}",
        motif[:500],
        niveau="alerte",
        lien=adresses.projet(objet["lot_id"], "generation"),
        lot_id=objet["lot_id"],
        objet_id=objet["id"],
    )
    return lancer(conn, cfg, objet["lot_id"], objet["id"], relance_de=essai["id"])


def _erreur_meshy(etat: dict) -> str:
    e = etat.get("task_error")
    if isinstance(e, dict):
        return str(e.get("message") or e)
    return str(e or etat.get("status"))


def executer_generation(
    conn: sqlite3.Connection,
    meshy,
    cfg: dict,
    params: dict,
    tache_id: int | None = None,
    progression=None,
    arret=None,
    attente_s: float = 3.0,
    max_lectures: int = 1200,
) -> dict:
    """Corps de la tâche `generer_ia` (file Meshy) : image → objet 3D, GLB téléchargé, finition mise en file."""
    essai = db.une(conn, "SELECT * FROM essais WHERE id = ?", (int(params["essai_id"]),))
    if essai is None:
        raise TacheDefinitive(f"fabrication {params['essai_id']} introuvable")
    try:
        return _generer(
            conn,
            meshy,
            cfg,
            essai,
            tache_id,
            progression,
            fabrication.arret_demande(conn, tache_id, arret),
            attente_s,
            max_lectures,
        )
    except InterruptedError:
        if fabrication.annulee(conn, tache_id):
            fabrication.arreter(conn, essai["id"], tache_id)
        raise
    except TacheDefinitive:
        raise
    except Exception as e:
        echec = fabrication.abandon(conn, essai, tache_id, e)
        if echec is None:
            raise
        if isinstance(e, (FichierIncomplet, CommandeIntrouvable)):
            # La commande n'a livré qu'un fichier abîmé, à chaque tentative, ou Meshy ne la connaît plus : elle ne
            # livrera pas, « Refaire » en commande un autre.
            _oublier_commande(conn, essai["id"])
        raise echec from e


def _oublier_commande(conn: sqlite3.Connection, essai_id: int, tache_id: int | None = None) -> None:
    """La commande de cette fabrication ne livrera pas : elle n'est plus gardée, ni avec la fabrication ni avec sa
    tâche. Dans la transaction de l'appelant quand il en a ouvert une."""
    essai = db.une(conn, "SELECT source_json FROM essais WHERE id = ?", (essai_id,))
    source = json.loads((essai or {}).get("source_json") or "{}")
    if source.pop("meshy_id", None) is not None:
        conn.execute(
            "UPDATE essais SET source_json = ? WHERE id = ?",
            (json.dumps(source, ensure_ascii=False), essai_id),
        )
    if tache_id is not None:
        reprise = taches.lire_reprise(conn, tache_id)
        if reprise.pop("meshy_id", None) is not None:
            taches.ecrire_reprise(conn, tache_id, reprise)


def _decompter(conn: sqlite3.Connection, meshy_id: str) -> None:
    """La ligne de coût de cette commande est retirée : Meshy rembourse une fabrication qu'il rate, et une commande
    ne compte qu'une fois."""
    conn.execute(
        "DELETE FROM couts WHERE service = 'meshy' AND type = 'generation_3d' "
        "AND json_extract(detail, '$.meshy') = ?",
        (meshy_id,),
    )


def _compter(
    conn: sqlite3.Connection,
    objet: dict,
    essai: dict,
    tache_id: int | None,
    meshy_id: str,
    credits: int,
    simule: bool,
) -> None:
    """La commande compte dans les crédits du projet, une seule fois : dès qu'elle est passée (Meshy la débite
    alors), puis à la réception pour ce que Meshy a vraiment consommé, y compris quand une autre fabrication a repris
    la commande. Dans la transaction de l'appelant."""
    _decompter(conn, meshy_id)
    couts.enregistrer(
        conn,
        "meshy",
        "generation_3d",
        simule=simule,
        credits=credits,
        lot_id=objet["lot_id"],
        tache_id=tache_id,
        detail={"objet_id": objet["id"], "essai_id": essai["id"], "meshy": meshy_id},
    )


def _generer(
    conn: sqlite3.Connection,
    meshy,
    cfg: dict,
    essai: dict,
    tache_id: int | None,
    progression,
    arret,
    attente_s: float,
    max_lectures: int,
) -> dict:
    from pipeline import pack_glb

    objet = db.une(conn, "SELECT * FROM objets WHERE id = ?", (essai["objet_id"],))
    source = json.loads(essai["source_json"] or "{}")
    reference = source.get("reference") or {}
    image = references_svc.dossier_references(objet["lot_id"], objet["id"]) / str(
        reference.get("fichier") or ""
    )
    if not reference.get("fichier") or not image.is_file():
        raise fabrication._echec(
            conn,
            essai,
            "l'image du look est introuvable : choisis-en une autre au Look",
            tache_id=tache_id,
        )
    simule = getattr(meshy, "mode", "") == "simule"
    service = "Meshy simulé" if simule else "Meshy"
    reprise = taches.lire_reprise(conn, tache_id) if tache_id is not None else {}

    def noter(**valeurs) -> None:
        reprise.update(valeurs)
        if tache_id is not None:
            taches.noter_reprise(conn, tache_id, reprise)

    def avancer(pct: float, texte: str) -> None:
        if progression:
            progression(pct, f"{service} : {texte}")

    if not (reprise.get("meshy_id") or source.get("meshy_id")):
        # La commande vérifie le plafond Meshy juste avant de partir : au-delà, rien n'est commandé ni changé, et le
        # travail attend (une relance automatique comme un lancement d'avant un plafond baissé).
        plafond.attendre_si_depasse(conn, cfg, meshy.credits_3d, tache_id)
    conn.execute(
        "UPDATE essais SET etat = 'generation', debute_le = COALESCE(debute_le, ?) WHERE id = ?",
        (db.maintenant(), essai["id"]),
    )
    conn.commit()
    # La commande déjà passée : notée dans la tâche, ou gardée avec la fabrication (« Refaire » qui la reprend).
    meshy_id = reprise.get("meshy_id") or source.get("meshy_id")
    if not meshy_id:
        if fabrication.annulee(conn, tache_id):
            # « Annuler » avant la commande : rien n'est demandé à Meshy.
            raise InterruptedError(fabrication.ARRET)
        try:
            meshy_id = meshy.image_vers_3d(image, json.loads(essai["params_json"] or "{}"))
        except RefusMeshy as e:
            cause = {"cause": echecs.MESHY_CREDITS} if isinstance(e, CreditsInsuffisants) else None
            raise fabrication._echec(
                conn, essai, f"{service} refuse : {e}", cause, tache_id=tache_id
            ) from e
        # La commande est passée : son identifiant est noté dans la tâche et gardé avec la fabrication, et elle
        # compte dans les crédits du projet, d'un seul geste.
        with db.transaction(conn):
            reprise["meshy_id"] = source["meshy_id"] = meshy_id
            if tache_id is not None:
                taches.ecrire_reprise(conn, tache_id, reprise)
            conn.execute(
                "UPDATE essais SET source_json = ? WHERE id = ?",
                (json.dumps(source, ensure_ascii=False), essai["id"]),
            )
            _compter(conn, objet, essai, tache_id, meshy_id, meshy.credits_3d, simule)
    elif source.get("meshy_id") != meshy_id:
        # Une commande notée dans la tâche seulement (une tâche d'avant qu'elle soit gardée avec la fabrication).
        source["meshy_id"] = meshy_id
        conn.execute(
            "UPDATE essais SET source_json = ? WHERE id = ?",
            (json.dumps(source, ensure_ascii=False), essai["id"]),
        )
        conn.commit()
    avancer(5, "objet 3D demandé")
    etat: dict = {}
    for _ in range(max_lectures):
        if arret is not None and arret():
            raise InterruptedError(f"arrêt du travail de fond pendant l'attente de {service}")
        try:
            etat = meshy.etat_tache(meshy_id)
        except CommandeInconnue as e:
            raise CommandeIntrouvable(f"{service} : {e}") from e
        statut = etat.get("status")
        if statut == "SUCCEEDED":
            break
        if statut in ("FAILED", "CANCELED"):
            # Meshy dit que sa fabrication a échoué ou a été annulée : la commande est perdue (Meshy la rembourse),
            # et l'app n'en repasse jamais une d'elle-même. L'objet est en échec, sans nouvelle tentative de la
            # file : « Refaire » en commandera une autre, au prix affiché. La fabrication est marquée avant que la
            # commande soit oubliée : coupée entre les deux, la tâche relirait la même commande.
            echec = fabrication._echec(
                conn,
                essai,
                f"{service} n'a pas pu faire l'objet : {_erreur_meshy(etat)}",
                {"cause": echecs.MESHY_ECHEC},
                tache_id=tache_id,
            )
            with db.transaction(conn):
                _oublier_commande(conn, essai["id"], tache_id)
                _decompter(conn, meshy_id)
            raise echec
        avancer(
            5 + 0.85 * float(etat.get("progress") or 0),
            f"objet 3D · {int(etat.get('progress') or 0)} %",
        )
        time.sleep(attente_s)
    else:
        raise MeshyEnRetard(f"{service} ne finit pas (délai dépassé)")

    dossier = fabrication.dossier_essai(essai) / "source"
    try:
        glb = Path(meshy.telecharger(meshy_id, dossier))
    except CommandeInconnue as e:
        raise CommandeIntrouvable(f"{service} : {e}") from e
    except Exception as e:
        # L'objet est prêt chez Meshy, son téléchargement a échoué : la commande reste gardée, elle peut livrer.
        raise MeshyEnRetard(
            f"le téléchargement de l'objet a échoué ({type(e).__name__}: {e})"
        ) from e
    if not pack_glb.est_entier(glb):
        # Un téléchargement coupé en route : le fichier n'est pas gardé, la commande reste notée dans la tâche.
        glb.unlink(missing_ok=True)
        raise FichierIncomplet(
            f"le fichier reçu de {service} n'est pas entier : son téléchargement est à refaire"
        )
    credits = int(etat.get("consumed_credits") or meshy.credits_3d)
    with db.transaction(conn):
        _compter(conn, objet, essai, tache_id, meshy_id, credits, simule)
        source.update(
            {
                "glb": str(glb.relative_to(fabrication.dossier_essai(essai))),
                "meshy_id": meshy_id,
                "simule": simule,
            }
        )
        conn.execute(
            "UPDATE essais SET source_json = ?, cout_credits = ? WHERE id = ?",
            (json.dumps(source, ensure_ascii=False), credits, essai["id"]),
        )
    avancer(95, "objet 3D reçu")
    suite = reprise.get("finition_tache")
    if not suite:
        if fabrication.annulee(conn, tache_id):
            # « Annuler » pendant la réception : l'objet reçu est gardé, sa finition ne part pas.
            raise InterruptedError(fabrication.ARRET)
        suite = taches.creer_tache(
            conn,
            TYPE_FINITION,
            "blender",
            {"essai_id": essai["id"]},
            lot_id=objet["lot_id"],
            objet_id=objet["id"],
            essai_id=essai["id"],
            cfg=cfg,
        )
        noter(finition_tache=suite)
    avancer(100, "objet 3D reçu, la finition suit")
    return {
        "essai": essai["id"],
        "meshy": meshy_id,
        "credits": credits,
        "simule": simule,
        "finition": suite,
    }
