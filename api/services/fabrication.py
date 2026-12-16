"""Fabrication par code (étape 5) : générer → finir → contrôler → rendre, pour un objet en voie code.

Un essai (table essais) est une tentative de fabrication d'un objet, rangée dans lots/<lot>/<objet>/essai-<n>/.
La tâche `fabriquer_code` (file Blender) enchaîne les quatre étapes et l'étape de l'objet les suit (generation,
finition, tests, rendus, puis revue). Chaque étape faite est notée dans la tâche : après une coupure ou un arrêt du
worker, on reprend à la suivante. Un objet conforme devient un asset « en revue », avec sa version.

Un générateur code est rejouable (mêmes paramètres, même résultat) : un contrôle bloquant en échec ou une erreur du
script ne se corrige pas en relançant, la tâche échoue tout de suite avec le motif.

Une fabrication qui échoue garde sa cause (api/services/echecs.py), décidée ici, là où l'erreur est connue, et son
objet l'annonce : une notification par échec. Une erreur que la file retente (Blender trop long, panne passagère) met
la fabrication en échec à la dernière tentative de sa tâche : un objet ne reste jamais « en cours » sans travail.
« Annuler » sur la tâche d'une fabrication l'arrête de même (`annuler`) : l'objet est « En échec », et repart depuis
sa carte. Une fabrication ne repart que de là : sa tâche échouée ou annulée ne se relance pas (api/services/taches.py).
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any

from api import chemins, db
from api.services import (
    a_valider,
    adresses,
    echecs,
    evenements,
    facons,
    generateurs_registre,
    refus,
    taches,
)
from api.services import lots as lots_svc
from api.services import styles as styles_svc
from api.services.routage import VOIES_SANS_FABRICATION
from api.services.taches import TacheDefinitive

TYPE_TACHE = "fabriquer_code"
ETAPES = ("generation", "finition", "tests", "rendus")
LIBELLES = {
    "generation": "Génération",
    "finition": "Finition",
    "tests": "Tests",
    "rendus": "Rendus",
}
ETAPES_RELANCABLES = ("references", *ETAPES)
VARIANTE_PAR_DEFAUT = (
    "A"  # objet sans référence choisie (lot d'avant l'étape 6) : la première variante du générateur
)
FICHIERS_PUBLICS = (
    "vignette.png",
    "planche.png",
    "face.png",
    "dos.png",
    "profil.png",
    "trois_quarts.png",
    "dessus.png",
)
ARRET = "fabrication arrêtée : son travail a été annulé"
# Ce qui empêche un objet de partir, en mots de l'écran (sa carte, le refus du lancement).
VALIDE_LA_LISTE = "valide d'abord la liste d'objets"
CHOISIS_SON_LOOK = "choisis d'abord son look"
DEJA_FABRIQUE = "déjà fabriqué : il attend la Validation"


class FabricationImpossible(RuntimeError):
    pass


class ErreurPassagere(RuntimeError):
    """Une erreur que la file retente : une nouvelle tentative peut passer. `cause` : ce que la fabrication garde
    (api/services/echecs.py) quand la dernière tentative de la tâche échoue de même (`abandon`).
    """

    cause = echecs.AUTRE


class DelaiDepasse(ErreurPassagere):
    """Blender n'a pas fini dans son délai : une machine occupée, la file retente (une relance peut passer)."""

    cause = echecs.BLENDER_TROP_LONG


# --- identifiants et dossiers ---------------------------------------------------------------------------


def _mot(texte: str) -> str:
    """'bouclier rond' -> 'BouclierRond' (ASCII, pour un nom d'asset)."""
    ascii_ = unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode("ascii")
    return "".join(m.capitalize() for m in re.split(r"[^A-Za-z0-9]+", ascii_) if m) or "Objet"


def identifiant(
    conn: sqlite3.Connection, theme: str, categorie: str, type_objet: str, objet_id: int
) -> str:
    """<THEME>_<CATEGORIE>_<Nom>_<Variante> (CLAUDE.md) ; un objet garde son identifiant d'un essai à l'autre."""
    deja = db.une(conn, "SELECT id FROM assets WHERE objet_id = ?", (objet_id,))
    if deja:
        return deja["id"]
    base = f"{_mot(theme).upper()}_{'ARCHI' if categorie == 'module_archi' else 'PROP'}_{_mot(type_objet)}"
    for lettre in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if not db.une(conn, "SELECT 1 FROM assets WHERE id = ?", (f"{base}_{lettre}",)):
            return f"{base}_{lettre}"
    raise FabricationImpossible(f"plus de variante libre pour {base}")


def dossier_essai(essai: dict) -> Path:
    return chemins.dossier_lots() / essai["dossier"]


def fichier_public(essai_id: int, fichier: str) -> Path:
    """Un rendu d'un essai servi à l'interface (liste fermée de noms : aucune traversée possible)."""
    if fichier not in FICHIERS_PUBLICS:
        raise FileNotFoundError(fichier)
    conn = db.connexion()
    try:
        essai = db.une(conn, "SELECT * FROM essais WHERE id = ?", (essai_id,))
    finally:
        conn.close()
    if essai is None:
        raise FileNotFoundError(fichier)
    chemin = dossier_essai(essai) / "asset" / "rendus" / fichier
    if not chemin.is_file():
        raise FileNotFoundError(fichier)
    return chemin


# --- lancer -----------------------------------------------------------------------------------------------


def _tache_active(conn: sqlite3.Connection, objet_id: int) -> bool:
    return (
        db.une(
            conn,
            "SELECT 1 FROM taches WHERE objet_id = ? AND type = ? AND etat IN ('en_attente', 'en_cours')",
            (objet_id, TYPE_TACHE),
        )
        is not None
    )


def motif_refus(conn: sqlite3.Connection, o: dict, manifestes: dict) -> str | None:
    """Pourquoi cet objet ne peut pas être fabriqué maintenant, ou None s'il le peut."""
    if o["retire"] or o["voie"] in VOIES_SANS_FABRICATION:
        return "objet retiré, réutilisé ou hors périmètre : rien à fabriquer"
    if o["voie"] != "code":
        return (
            "l'app ne sait pas fabriquer cet objet ainsi : fais-le par IA ou par script"
            if o["voie"] != "ia"
            else "objet fait par IA : il passe par Meshy, pas par un script"
        )
    if o["etape"] == "brief":
        return VALIDE_LA_LISTE
    if o["etape"] == "references" and o.get("reference_id") is None:
        return CHOISIS_SON_LOOK
    if o["etape"] not in ETAPES_RELANCABLES:
        return DEJA_FABRIQUE
    if _tache_active(conn, o["id"]):
        return "déjà en cours de fabrication"
    if not o["generateur"] or o["generateur"] not in manifestes:
        return script_introuvable(o["generateur"])
    return None


def script_introuvable(nom: str | None) -> str:
    """Le script qui construit l'objet n'est plus là (son fichier a été retiré ou ne se lit plus)."""
    return f"le script qui le construit ({nom or 'sans nom'}) est introuvable"


def pieces_declarees(m: dict, params: dict, racine: Path | None = None) -> int:
    """Pièces attendues : `pieces(params)` du générateur quand le nombre dépend des réglages, sinon le MANIFESTE."""
    try:
        f = getattr(generateurs_registre.charger(m["nom"], racine), "pieces", None)
    except KeyError:
        f = None
    return int(f(params)) if callable(f) else int(m["pieces_declarees"])


GENERATEURS_IA = ("meshy",)


def infos_objet(objet: dict) -> dict[str, Any]:
    """Voie IA : ce que la finition et les contrôles savent de l'objet (le brief, pas un MANIFESTE)."""
    dims = json.loads(objet["dimensions_json"] or "null") or {}
    dimensions = [dims.get("largeur"), dims.get("profondeur"), dims.get("hauteur")]
    return {
        "nom": objet["nom"],
        "categorie": objet["categorie"] or "prop_moyen",
        "famille": objet["famille"] or "props",
        "dimensions_type": objet["type_objet"],
        "symetrique": (objet["symetrique"] if objet["symetrique"] in ("X", "Y") else None),
        "dimensions_m": (
            [float(x) for x in dimensions]
            if all(isinstance(x, int | float) and x > 0 for x in dimensions)
            else None
        ),
        "voie": "ia",
    }


def _echec_qualite(
    conn: sqlite3.Connection,
    cfg: dict,
    essai: dict,
    ia: bool,
    message: str,
    rapport: dict,
    tache_id: int | None = None,
) -> dict:
    """Un contrôle bloquant en échec. Voie code : échec tout de suite (un générateur rejouable redonne le même
    objet). Voie IA : nouvel essai automatique tant qu'il en reste (cahier : « relance automatique, 3 au plus ») ;
    la tâche se termine sans alerte, l'essai garde son rapport. Sans relance, l'objet est en échec : sa cause dit
    combien de nouveaux objets ont été commandés à Meshy avant l'arrêt."""
    if not ia:
        raise _echec(conn, essai, message, {"cause": echecs.CONTROLES}, rapport, tache_id)
    from api.services import fabrication_ia

    n = fabrication_ia.relances_faites(conn, essai)
    cause = {"cause": echecs.CONTROLES, "nouveaux_objets": n}
    _echec(conn, essai, message, cause, rapport, annoncer=False)
    if annulee(conn, tache_id):
        # « Annuler » pendant les contrôles : rien n'est commandé pour une fabrication arrêtée.
        raise InterruptedError(ARRET)
    suite = fabrication_ia.relancer_auto(conn, cfg, essai, message)
    if suite is None:
        final = (
            f"{message} (après {n} relance{'s' if n > 1 else ''} automatique{'s' if n > 1 else ''})"
        )
        raise _echec(conn, essai, final, cause, tache_id=tache_id)
    return {"essai": essai["id"], "relance": suite, "motif": message}


# Les axes d'une dimension du style dans les réglages d'un script (`style_dim`), et ceux de la taille d'un objet.
AXES = {"x": 0, "y": 1, "z": 2}


def params_de_taille(m: dict, o: dict) -> dict:
    """Les réglages d'un script qui suivent la taille de l'objet (`style_dim` de son MANIFESTE : la largeur en x, la
    profondeur en y, la hauteur en z) quand elle est donnée à la main (`lots.taille_a_la_main`) : elle passe avant
    celle du style, qui reste la source par défaut (IN-04). Vide sinon."""
    taille = lots_svc.taille_a_la_main(o)
    if taille is None:
        return {}
    return {
        nom: taille[AXES[schema["style_dim"]]]
        for nom, schema in (m.get("parametres") or {}).items()
        if schema.get("style_dim") in AXES
    }


# Le côté de la taille que suit chaque axe d'un script (`style_dim`).
COTE_DE_L_AXE = {"x": "largeur", "y": "profondeur", "z": "hauteur"}


def taille_hors_script(m: dict, taille: dict) -> list[tuple[str, str]]:
    """Ce qu'une taille donnée à la main a de trop pour un script, d'après son MANIFESTE : [(côté, règle)], vide quand
    il sait la faire. Un côté qu'un de ses réglages suit (`style_dim`) reste dans les bornes de ce réglage (« entre
    0,4 et 1,4 mètres ») ; sans réglage pour la profondeur, elle suit la largeur (une amphore, une colonne : « largeur
    et profondeur égales »). Hors de là, le script ramène son réglage dans ses bornes, la finition met l'objet à
    l'échelle en gardant ses proportions, et le contrôle « Dimensions » le bloque : refaite, la fabrication
    échouerait de même. La taille se refuse donc avant de rien dépenser."""
    bornes: dict[str, tuple[float, float]] = {}
    for schema in (m.get("parametres") or {}).values():
        cote = COTE_DE_L_AXE.get(schema.get("style_dim"))
        if cote is None or schema.get("min") is None or schema.get("max") is None:
            continue
        bas, haut = float(schema["min"]), float(schema["max"])
        if cote in bornes:
            bas, haut = max(bas, bornes[cote][0]), min(haut, bornes[cote][1])
        bornes[cote] = (bas, haut)
    hors = []
    for cote in ("largeur", "profondeur", "hauteur"):
        if cote in bornes:
            bas, haut = bornes[cote]
            if not bas - 1e-9 <= float(taille[cote]) <= haut + 1e-9:
                hors.append((cote, f"entre {refus.nombre(bas)} et {refus.nombre(haut)} mètres"))
        elif (
            cote == "profondeur"
            and "largeur" in bornes
            and abs(float(taille["profondeur"]) - float(taille["largeur"])) > 0.0005
        ):
            hors.append((cote, "largeur et profondeur égales"))
    return hors


def params_choisis(conn: sqlite3.Connection, o: dict, m: dict) -> dict:
    """Les réglages de la variante choisie aux Références ; sans choix, la première variante du générateur. La taille
    donnée à la main à l'objet passe avant ses réglages de taille (`params_de_taille`)."""
    if o.get("reference_id") is not None:
        p = db.une(
            conn,
            "SELECT params_json FROM propositions WHERE id = ? AND genre = 'variante'",
            (o["reference_id"],),
        )
        if p is not None:
            return {**dict(json.loads(p["params_json"] or "{}")), **params_de_taille(m, o)}
    return {
        "variante": VARIANTE_PAR_DEFAUT,
        **dict((m.get("variantes") or {}).get(VARIANTE_PAR_DEFAUT) or {}),
        **params_de_taille(m, o),
    }


def lancer(
    conn: sqlite3.Connection, cfg: dict, lot_id: int, objet_id: int, prix: int | None = None
) -> list[int]:
    """Un essai et sa tâche (file Blender) pour un objet fait par script ; renvoie [id de la tâche]. Ce qui empêche de
    le fabriquer, le prix du clic (`prix` : un script ne coûte rien) et le numéro de la fabrication se relisent, et
    la fabrication se crée avec sa tâche, dans une seule transaction (`lancer_dans`) : le même clic envoyé deux fois
    ne fabrique qu'une fois."""
    lot = lots_svc._ligne(conn, lot_id)
    if lot["style_id"] is None:
        raise FabricationImpossible("le projet n'a pas de style")
    manifestes, _ = (
        generateurs_registre.manifestes()
    )  # les scripts se lisent avant de prendre la main
    with db.transaction(conn):
        o = next((x for x in lots_svc.objets_du_lot(conn, lot_id) if x["id"] == objet_id), None)
        if o is None:
            raise lots_svc.LotIntrouvable(f"objet {objet_id} introuvable dans le projet {lot_id}")
        tid = lancer_dans(conn, cfg, lot, o, manifestes, prix)
        lots_svc.synchroniser_etat(conn, lot_id)
    return [tid]


def lancer_dans(
    conn: sqlite3.Connection,
    cfg: dict,
    lot: dict,
    o: dict,
    manifestes: dict,
    prix: int | None = None,
) -> int:
    """Comme `lancer`, dans une transaction que l'appelant a déjà ouverte et où il a relu l'objet `o` (le lancement de
    tout un projet, depuis le Look)."""
    motif = motif_refus(conn, o, manifestes)
    if motif:
        raise FabricationImpossible(motif)
    facons.verifier_prix(prix, 0)
    numero = 1 + int(
        db.une(
            conn,
            "SELECT COALESCE(MAX(numero), 0) AS n FROM essais WHERE objet_id = ?",
            (o["id"],),
        )["n"]
    )
    essai_id = db.inserer(
        conn,
        "essais",
        {
            "objet_id": o["id"],
            "numero": numero,
            "generateur": o["generateur"],
            "params_json": json.dumps(
                params_choisis(conn, o, manifestes[o["generateur"]]), ensure_ascii=False
            ),
            "etat": "en_attente",
            "dossier": f"{lot['id']}/{o['id']}/essai-{numero}",
        },
    )
    conn.execute("UPDATE objets SET etape = 'generation' WHERE id = ?", (o["id"],))
    # Il repart : ses échecs d'avant ne sont plus des nouvelles.
    echecs.marquer_lues(conn, o["id"])
    return taches.inserer_tache(
        conn,
        TYPE_TACHE,
        "blender",
        {"essai_id": essai_id},
        lot_id=lot["id"],
        objet_id=o["id"],
        essai_id=essai_id,
        cfg=cfg,
    )


# --- exécuter (worker) --------------------------------------------------------------------------------------


def _etape(conn: sqlite3.Connection, essai: dict, nom: str) -> None:
    """La fabrication entre dans une étape : l'objet la suit, et l'heure est gardée (`etape_le`) pour que sa carte
    dise depuis quand. Une étape reprise après une nouvelle tentative garde l'heure de sa première entrée.
    """
    maintenant = db.maintenant()
    conn.execute("UPDATE objets SET etape = ? WHERE id = ?", (nom, essai["objet_id"]))
    conn.execute(
        "UPDATE essais SET etape_le = CASE WHEN etat = ? THEN etape_le ELSE ? END, etat = ?, "
        "debute_le = COALESCE(debute_le, ?) WHERE id = ?",
        (nom, maintenant, nom, maintenant, essai["id"]),
    )
    conn.commit()


def _echec(
    conn: sqlite3.Connection,
    essai: dict,
    message: str,
    cause: dict | None = None,
    rapport: dict | None = None,
    tache_id: int | None = None,
    annoncer: bool = True,
) -> TacheDefinitive:
    """La fabrication est en échec : `message` est le texte brut de l'outil, `cause` ce qui ne va pas
    (api/services/echecs.py ; sans cause connue, « autre »), `rapport` celui des contrôles s'ils ont jugé l'objet.
    L'objet l'annonce, une notification par échec, sauf quand une relance automatique va suivre (`annoncer` faux) :
    il n'est alors pas en échec."""
    echec = {"cause": echecs.AUTRE, **(cause or {})}
    with db.transaction(conn):
        conn.execute(
            "UPDATE essais SET etat = 'echec', erreur = ?, echec_json = ?, fini_le = ?, "
            "rapport_tests_json = COALESCE(?, rapport_tests_json) WHERE id = ?",
            (
                message[:2000],
                json.dumps(echec, ensure_ascii=False),
                db.maintenant(),
                json.dumps(rapport, ensure_ascii=False) if rapport else None,
                essai["id"],
            ),
        )
        if annoncer:
            echecs.annoncer(conn, essai, echec, tache_id)
    return TacheDefinitive(message, annoncee=annoncer)


def abandon(
    conn: sqlite3.Connection, essai: dict, tache_id: int | None, erreur: Exception
) -> TacheDefinitive | None:
    """Ce que devient une erreur que la file retente (Blender trop long, panne passagère) à la dernière tentative
    de la tâche : la fabrication est en échec, pour que l'objet ne reste pas « en cours » sans travail. None tant
    qu'il reste une tentative (l'erreur repart telle quelle), et hors de la file."""
    if tache_id is None:
        return None
    t = taches.lire_tache(conn, tache_id)
    if not taches.derniere_tentative(t):
        return None
    actuel = db.une(conn, "SELECT etat FROM essais WHERE id = ?", (essai["id"],))
    if actuel is None or actuel["etat"] == "pret":
        return None  # l'objet est rangé : l'erreur est celle de la tâche, pas de sa fabrication
    if isinstance(erreur, ErreurPassagere):
        cause = {"cause": erreur.cause}
        if isinstance(erreur, DelaiDepasse):
            cause["fois"] = t["tentatives"]
        return _echec(conn, essai, str(erreur), cause, tache_id=tache_id)
    return _echec(conn, essai, f"{type(erreur).__name__}: {erreur}", tache_id=tache_id)


def annulee(conn: sqlite3.Connection, tache_id: int | None) -> bool:
    """« Annuler » a été demandé sur la tâche de cette fabrication."""
    return tache_id is not None and taches.est_annulee(conn, tache_id)


def arret_demande(conn: sqlite3.Connection, tache_id: int | None, arret):
    """Ce qui arrête une fabrication pendant qu'elle travaille (Blender tourne, Meshy fabrique) : l'arrêt du worker
    (`arret`), ou « Annuler » sur sa tâche."""

    def demande() -> bool:
        return bool(arret is not None and arret()) or annulee(conn, tache_id)

    return demande


def arreter(
    conn: sqlite3.Connection,
    essai_id: int | None,
    tache_id: int | None = None,
    cause: str = echecs.ARRETEE,
) -> None:
    """La fabrication arrêtée par « Annuler » (`cause` : `echecs.ARRETEE`), ou par le retrait de son objet du projet
    (`echecs.RETIRE`) : en échec, sans notification (c'est le geste de l'utilisateur). Une fabrication prête ou déjà
    en échec ne change pas."""
    essai = db.une(conn, "SELECT * FROM essais WHERE id = ?", (essai_id,)) if essai_id else None
    if essai is None or essai["etat"] in ("pret", "echec"):
        return
    _echec(
        conn,
        essai,
        ARRET,
        {"cause": cause},
        tache_id=tache_id,
        annoncer=False,
    )


def annuler(conn: sqlite3.Connection, tache_id: int, cause: str = echecs.ARRETEE) -> dict:
    """« Annuler » sur une tâche. Celle d'une fabrication (le script d'un objet, la commande à Meshy, la finition)
    arrête la fabrication : son objet ne reste pas « en cours » sans travail, il est « En échec » (« Tu as arrêté cette
    fabrication ») et repart depuis sa carte, au prix affiché. La fabrication est marquée avant la tâche : coupée entre
    les deux, la tâche reste en file et la fabrication reprend, sans objet laissé sans issue. Une tâche en cours
    s'arrête dès que son travail lit l'annulation (`arret_demande`, et avant chaque étape). `cause` : celle que la
    fabrication garde, « Annuler » d'office, le retrait de l'objet pour `annuler_pour` et `ne_part_pas`.
    """
    t = taches.lire_tache(conn, tache_id)
    if t["type"] in taches.TYPES_FABRICATION and t["etat"] not in taches.ETATS_FINAUX:
        arreter(conn, t["essai_id"], tache_id, cause)
    return taches.annuler_tache(conn, tache_id)


def annuler_pour(conn: sqlite3.Connection, objet_id: int) -> list[int]:
    """Plus aucun travail ne part pour la fabrication de cet objet (il vient d'être retiré du projet) : ses tâches de
    fabrication en attente sont annulées, rien n'est commandé, sa série de looks en attente aussi, et celle qui tourne
    est arrêtée, comme par
    « Annuler » (`annuler`), avec la cause du retrait (« Retiré du projet pendant sa fabrication »). Renvoie les tâches
    arrêtées. Hors de toute transaction : chaque arrêt ouvre la sienne.
    """
    marques = ", ".join("?" for _ in taches.TYPES_FABRICATION)
    arretees = []
    for t in db.toutes(
        conn,
        f"SELECT id FROM taches WHERE objet_id = ? AND etat IN ('en_attente', 'en_cours') "
        f"AND type IN ({marques}) ORDER BY id",
        (objet_id, *taches.TYPES_FABRICATION),
    ):
        try:
            annuler(conn, t["id"], echecs.RETIRE)
        except taches.TransitionInterdite:
            continue  # finie entre-temps : plus rien à arrêter
        arretees.append(t["id"])
    # Au Look, sa série de looks qui attend dans la file ne part pas non plus : annulée, elle n'a rien reçu ni rien
    # payé ; l'objet remis, elle revient avec son « Réessayer », qui dit ce qu'il commandera. Une série qui se dessine
    # déjà va au bout : ses images sont commandées.
    for t in db.toutes(
        conn,
        "SELECT id FROM taches WHERE objet_id = ? AND etat = 'en_attente' AND type IN (?, ?) "
        "ORDER BY id",
        (objet_id, *taches.TYPES_DU_LOOK),
    ):
        try:
            taches.annuler_tache(conn, t["id"])
        except taches.TransitionInterdite:
            continue  # partie entre-temps : elle va au bout
        arretees.append(t["id"])
    return arretees


def ne_part_pas(conn: sqlite3.Connection, t: dict) -> bool:
    """Ceinture et bretelles, quand le travail de fond prend une tâche : la fabrication d'un objet retiré du projet
    ne commence jamais. Sa tâche est arrêtée comme par « Annuler », avant que rien ne soit commandé. Vrai quand la
    tâche ne doit pas partir."""
    if t["type"] not in taches.TYPES_FABRICATION or not taches.objet_retire(conn, t):
        return False
    annuler(conn, t["id"], echecs.RETIRE)
    return True


def _controler(
    conn: sqlite3.Connection,
    cfg: dict,
    essai: dict,
    asset: Path,
    style,
    infos: dict,
    tache_id: int | None,
):
    """Les contrôles du cahier des charges sur l'objet fini. Sans le vérificateur de fichiers (glTF-Validator),
    rien n'est jugé : la fabrication est en échec faute d'outil, pas faute de qualité, et rien n'est recommandé.
    """
    from pipeline import validate

    if validate.executable_gltf(cfg) is None:
        raise _echec(
            conn,
            essai,
            validate.GLTF_INTROUVABLE,
            {"cause": echecs.VERIFICATEUR_INTROUVABLE},
            tache_id=tache_id,
        )
    return validate.valider(asset, style, infos, cfg)


def _rendre(
    cfg: dict, blend: Path, dossier: Path, id_asset: str, style, travail: Path, arret
) -> dict:
    """EEVEE d'abord ; Cycles sur le processeur si EEVEE n'a pas de carte graphique utilisable."""
    from pipeline import blender

    entree = {"blend": str(blend), "dossier": str(dossier), "id": id_asset}
    try:
        return blender.lancer(
            "rendre",
            {**entree, "moteur": "eevee"},
            cfg,
            travail,
            style=style,
            arret=arret,
        )
    except blender.EchecBlender as e:
        r = blender.lancer(
            "rendre",
            {**entree, "moteur": "cycles"},
            cfg,
            travail,
            style=style,
            arret=arret,
        )
        r["repli"] = f"EEVEE indisponible ({str(e)[:200]}) : rendu par Cycles"
        return r


def executer(
    conn: sqlite3.Connection,
    cfg: dict,
    params: dict,
    tache_id: int | None = None,
    progression=None,
    arret=None,
) -> dict[str, Any]:
    """Corps des tâches `fabriquer_code` et `finir_ia` : la fabrication d'un essai, de l'étape où elle en est
    jusqu'à la revue."""
    essai = db.une(conn, "SELECT * FROM essais WHERE id = ?", (int(params["essai_id"]),))
    if essai is None:
        raise TacheDefinitive(f"fabrication {params['essai_id']} introuvable")
    try:
        return _fabriquer(
            conn,
            cfg,
            essai,
            tache_id,
            progression,
            arret_demande(conn, tache_id, arret),
        )
    except InterruptedError:
        if annulee(conn, tache_id):
            arreter(conn, essai["id"], tache_id)
        raise
    except TacheDefinitive:
        raise
    except Exception as e:
        echec = abandon(conn, essai, tache_id, e)
        if echec is None:
            raise
        raise echec from e


def _fabriquer(
    conn: sqlite3.Connection,
    cfg: dict,
    essai: dict,
    tache_id: int | None,
    progression,
    arret,
) -> dict[str, Any]:
    from pipeline import blender, meta, pack_glb, planche

    objet = db.une(conn, "SELECT * FROM objets WHERE id = ?", (essai["objet_id"],))
    lot = lots_svc._ligne(conn, objet["lot_id"])
    style_row = db.une(conn, "SELECT code FROM styles WHERE id = ?", (lot["style_id"],))
    style = styles_svc.charger_style(style_row["code"])
    ia = essai["generateur"] in GENERATEURS_IA
    params_essai = json.loads(essai["params_json"] or "{}")
    source = json.loads(essai["source_json"] or "{}")
    if ia:
        m = infos_objet(objet)
    else:
        manifestes, _ = generateurs_registre.manifestes()
        m = manifestes.get(essai["generateur"])
        if m is None:
            raise _echec(
                conn,
                essai,
                script_introuvable(essai["generateur"]),
                tache_id=tache_id,
            )
        m = {
            **m,
            "pieces_declarees": pieces_declarees(m, params_essai),
        }  # selon les réglages (amphore sans anses)
        taille = lots_svc.taille_a_la_main(objet)
        if taille:
            # Sa taille donnée à la main passe avant celle du style : la finition la vise, les contrôles la mesurent.
            m["dimensions_m"] = taille
    voie = "ia" if ia else "code"
    reprise = taches.lire_reprise(conn, tache_id) if tache_id is not None else {}
    faites: list[str] = list(reprise.get("faites") or [])
    id_asset = reprise.get("id") or identifiant(
        conn, style.theme, m["categorie"], objet["type_objet"] or m["nom"], objet["id"]
    )
    dossier = dossier_essai(essai)
    asset = dossier / "asset"
    infos = {**m, "id": id_asset}
    # Voie IA : l'objet 3D reçu de Meshy, que Blender importe.
    recu = dossier / str(source.get("glb") or "")

    def noter(nom: str, donnees: dict | None = None) -> None:
        faites.append(nom)
        reprise.update({"faites": faites, "id": id_asset, nom: donnees or {}})
        if tache_id is not None:
            taches.noter_reprise(conn, tache_id, reprise)

    def avancer(pct: float, texte: str) -> None:
        if progression:
            progression(pct, texte)

    def continuer() -> None:
        """« Annuler » sur la tâche arrête la fabrication avant l'étape suivante."""
        if annulee(conn, tache_id):
            raise InterruptedError(ARRET)

    etape_courante = "generation"
    try:
        if "generation" not in faites:
            continuer()
            _etape(conn, essai, etape_courante := "generation")
            if ia:
                avancer(5, "Import de l'objet 3D reçu de Meshy")
                if not source.get("glb") or not recu.is_file():
                    raise _echec(
                        conn,
                        essai,
                        "l'objet 3D reçu de Meshy est introuvable : refais l'objet",
                        tache_id=tache_id,
                    )
                r = blender.lancer(
                    "importer",
                    {"glb": str(recu), "id": id_asset, "dossier": str(dossier)},
                    cfg,
                    dossier,
                    style=style,
                    arret=arret,
                )
            else:
                avancer(5, "Construction par son script")
                fichier = generateurs_registre.dossier() / f"{m['nom']}.py"
                r = blender.lancer(
                    "generer",
                    {
                        "fichier": str(fichier),
                        "params": params_essai,
                        "seed": 0,
                        "id": id_asset,
                        "dossier": str(dossier),
                    },
                    cfg,
                    dossier,
                    style=style,
                    arret=arret,
                )
            noter("generation", {"blend": r["blend"], "tris": r["tris"]})
        if "finition" not in faites:
            continuer()
            _etape(conn, essai, etape_courante := "finition")
            avancer(
                30,
                (
                    "Finition : échelle, nettoyage, textures, niveaux de détail, collision, fichiers"
                    if ia
                    else "Finition : échelle, matériaux du style, niveaux de détail, collision, fichiers"
                ),
            )
            if asset.exists():
                shutil.rmtree(asset)
            r = blender.lancer(
                "finir",
                {
                    "blend": reprise["generation"]["blend"],
                    "dossier": str(asset),
                    "id": id_asset,
                    "infos": m,
                    "voie": voie,
                },
                cfg,
                dossier,
                style=style,
                arret=arret,
            )
            noter(
                "finition",
                {k: r.get(k) for k in ("tris_lod0", "tris_lod1", "tris_lod2", "tris_collision")},
            )
            interne = json.loads((asset / "rapport_interne.json").read_text(encoding="utf-8"))
            if ia:
                provenance = {
                    "generateur": f"meshy:{params_essai.get('ai_model', 'latest')}",
                    "parametres": {
                        **params_essai,
                        "reference": source.get("reference"),
                    },
                    "sources": [
                        {
                            "nom": "Meshy image-to-3d",
                            "outil": "meshy",
                            "licence": "Meshy-Pro",
                            "tache": source.get("meshy_id"),
                            "simule": bool(source.get("simule")),
                        }
                    ],
                    "outils_ia": {
                        "geometrie": "Meshy image-to-3d",
                        "textures": "Meshy",
                    },
                    "pieces_declarees": interne.get("pieces_declarees"),
                    "textures": interne.get("textures") or None,
                }
            else:
                provenance = {
                    "generateur": meta.reference_generateur(m["nom"]),
                    "parametres": params_essai,
                    "pieces_declarees": m["pieces_declarees"],
                    "variante": params_essai.get("variante"),
                }
            (asset / "meta.json").write_text(
                json.dumps(
                    meta.construire_meta(
                        id=id_asset,
                        categorie=m["categorie"],
                        voie=voie,
                        dimensions_m=interne["normalisation"]["dimensions_m"],
                        tris_lod0=interne["tris_lod0"],
                        tris_lod1=interne["tris_lod1"],
                        tris_lod2=interne["tris_lod2"],
                        tris_collision=interne["tris_collision"],
                        style=style.nom,
                        version_style=style.version,
                        seed=0,
                        symetrique=m["symetrique"],
                        dimensions_type=m["dimensions_type"],
                        **provenance,
                    ),
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        if "tests" not in faites:
            continuer()
            _etape(conn, essai, etape_courante := "tests")
            avancer(55, "Contrôles : les vérifications du cahier des charges")
            rapport = _controler(conn, cfg, essai, asset, style, infos, tache_id)
            rates = [
                f"{c.nom} ({c.detail})"
                for c in rapport.controles
                if c.bloquant and not c.ok and c.nom != "Rendus"
            ]
            if rates or not rapport.licence.get("ok", False):
                motifs = rates + (
                    [] if rapport.licence.get("ok") else [rapport.licence.get("detail", "licence")]
                )
                return _echec_qualite(
                    conn,
                    cfg,
                    essai,
                    ia,
                    "contrôles en échec : " + " ; ".join(motifs),
                    rapport.to_dict(),
                    tache_id,
                )
            noter("tests")
        if "rendus" not in faites:
            continuer()
            _etape(conn, essai, etape_courante := "rendus")
            avancer(75, "Rendus : 5 vues et planche de contact")
            r = _rendre(
                cfg,
                asset / f"{id_asset}.blend",
                asset / "rendus",
                id_asset,
                style,
                dossier,
                arret,
            )
            planche.assembler(asset / "rendus", f"{id_asset} · {objet['nom']}")
            noter("rendus", {"moteur": r["moteur"], "repli": r.get("repli")})
        rapport = _controler(conn, cfg, essai, asset, style, infos, tache_id)
        (asset / "rapport.json").write_text(rapport.to_json(), encoding="utf-8")
        if not rapport.bloquants_ok:
            return _echec_qualite(
                conn,
                cfg,
                essai,
                ia,
                "contrôles en échec : "
                + " ; ".join(
                    f"{c.nom} ({c.detail})" for c in rapport.controles if c.bloquant and not c.ok
                ),
                rapport.to_dict(),
                tache_id,
            )
    except blender.BlenderIntrouvable as e:
        raise _echec(
            conn,
            essai,
            str(e),
            {"cause": echecs.BLENDER_INTROUVABLE},
            tache_id=tache_id,
        ) from e
    except blender.EchecBlender as e:
        if "délai dépassé" in str(e):
            # Une machine occupée : une relance peut passer (`abandon` à la dernière tentative).
            raise DelaiDepasse(str(e)) from e
        importe = ia and etape_courante == "generation"
        if importe and isinstance(e, blender.ErreurRapportee) and not pack_glb.est_entier(recu):
            # « Abîmé » se décide sur le fichier lui-même : il lui manque des octets, le reprendre le retrouverait
            # tel quel. Un fichier entier que Blender n'a pas ouvert, c'est une panne de Blender à l'import.
            cause = {"cause": echecs.FICHIER_ABIME}
        elif not ia and etape_courante == "generation" and isinstance(e, blender.ErreurRapportee):
            # Blender a tourné et le script de l'objet rapporte son erreur : avec les mêmes réglages, il la
            # redonnerait. Une autre version peut passer.
            cause = {"cause": echecs.SCRIPT}
        else:
            cause = {
                "cause": echecs.BLENDER_ARRETE,
                "etape": "import" if importe else etape_courante,
            }
        raise _echec(conn, essai, str(e), cause, tache_id=tache_id) from e
    continuer()
    _ranger(conn, essai, objet, lot, style, id_asset, m, asset, rapport, voie)
    avancer(100, "Prêt à valider")
    return {
        "asset": id_asset,
        "essai": essai["id"],
        "rendus": reprise.get("rendus", {}).get("moteur"),
    }


def _ranger(
    conn: sqlite3.Connection,
    essai: dict,
    objet: dict,
    lot: dict,
    style,
    id_asset: str,
    m: dict,
    asset: Path,
    rapport,
    voie: str = "code",
) -> None:
    """L'objet passe en revue ; l'asset et sa nouvelle version entrent en base ; « revue prête » si le lot l'est."""
    maintenant = db.maintenant()
    meta_json = (asset / "meta.json").read_text(encoding="utf-8")
    with db.transaction(conn):
        if db.une(conn, "SELECT 1 FROM assets WHERE id = ?", (id_asset,)) is None:
            db.inserer(
                conn,
                "assets",
                {
                    "id": id_asset,
                    "lot_id": lot["id"],
                    "objet_id": objet["id"],
                    "nom": objet["nom"],
                    "theme": style.theme,
                    "categorie": m["categorie"],
                    "voie": voie,
                    "statut": "revue",
                    "cree_le": maintenant,
                    "maj_le": maintenant,
                },
            )
        numero = 1 + int(
            db.une(
                conn,
                "SELECT COALESCE(MAX(numero), 0) AS n FROM versions WHERE asset_id = ?",
                (id_asset,),
            )["n"]
        )
        version_id = db.inserer(
            conn,
            "versions",
            {
                "asset_id": id_asset,
                "essai_id": essai["id"],
                "numero": numero,
                "meta_json": meta_json,
                "dossier": str(Path(essai["dossier"]) / "asset"),
                "tris_lod0": json.loads(meta_json)["tris_lod0"],
                "cree_le": maintenant,
            },
        )
        conn.execute(
            "UPDATE assets SET version_active_id = ?, maj_le = ?, statut = 'revue' WHERE id = ?",
            (version_id, maintenant, id_asset),
        )
        conn.execute(
            "UPDATE essais SET etat = 'pret', fini_le = ?, erreur = NULL, rapport_tests_json = ? WHERE id = ?",
            (
                maintenant,
                json.dumps(rapport.to_dict(), ensure_ascii=False),
                essai["id"],
            ),
        )
        conn.execute("UPDATE objets SET etape = 'revue' WHERE id = ?", (objet["id"],))
        evenements.ecrire(
            conn,
            "objet_pret",
            f"Prêt à valider : {objet['nom']}",
            id_asset,
            niveau="succes",
            lien=adresses.projet(lot["id"], "generation"),
            lot_id=lot["id"],
            objet_id=objet["id"],
        )
    lots_svc.synchroniser_etat(conn, lot["id"])
    # Dès qu'un objet est prêt, sans attendre les autres : la notification du projet le dit, à jour et non lue.
    a_valider.suivre(conn, lot["id"], un_de_plus=True)
    conn.commit()
