"""Un objet en échec : la cause de sa fabrication, la phrase qui la dit, où l'on répare, et sa notification.

La cause se décide là où l'erreur est connue (le type de l'exception, l'étape, le nombre de tentatives) et se garde
avec la fabrication (`essais.echec_json` : {"cause": …, et ses précisions}). L'écran Fabrication et la notification
en tirent la même phrase : ce qui ne va pas · quoi faire. Le texte brut de l'outil reste dans `essais.erreur` (replié
sous « Détails » à l'écran) et au journal.
"""

from __future__ import annotations

import json
import sqlite3

from api import db
from api.services import adresses, evenements

BLENDER_INTROUVABLE = "blender_introuvable"
BLENDER_TROP_LONG = "blender_trop_long"  # précision : fois (les tentatives de la file)
BLENDER_ARRETE = "blender_arrete"  # précision : etape (une clé de PENDANT)
FICHIER_ABIME = "fichier_abime"
SCRIPT = "script"  # le script de l'objet rapporte une erreur : le refaire tel quel la redonnerait
CONTROLES = "controles"  # précision : nouveaux_objets (commandés à Meshy avant l'arrêt)
MESHY_CREDITS = "meshy_credits"
MESHY_PAS_LIVRE = "meshy_pas_livre"  # la commande est passée, son objet n'est pas arrivé : elle peut encore livrer
MESHY_ECHEC = (
    "meshy_echec"  # Meshy dit que sa fabrication a échoué ou a été annulée : la commande est perdue
)
VERIFICATEUR_INTROUVABLE = "verificateur_introuvable"
ARRETEE = "arretee"  # « Annuler » sur la tâche de la fabrication
# L'objet retiré du projet pendant sa fabrication (sa case de l'étape Objets, « Retirer du projet ») : remis, il
# revient la refaire, au prix que dit son bouton (gratuit quand l'objet de Meshy est déjà commandé ou reçu).
RETIRE = "retire"
AUTRE = "autre"

# Un outil de la machine manque : il se règle dans Réglages (le texte du bouton qui y mène).
OUTILS = {
    BLENDER_INTROUVABLE: "Régler Blender",
    VERIFICATEUR_INTROUVABLE: "Régler le vérificateur",
}
REGLAGES = "/reglages"
# Où Blender s'est arrêté, tel que la phrase le dit. « generation » : l'étape où Blender construit un objet par son
# script (l'objet reçu de Meshy, lui, s'importe).
PENDANT = {
    "import": "l'import",
    "generation": "la construction",
    "finition": "la finition",
    "tests": "les contrôles",
    "rendus": "les rendus",
}


def lire(essai: dict | None) -> dict | None:
    """La cause gardée avec une fabrication en échec ; None quand elle n'en a pas (une fabrication qui n'a pas
    échoué, ou qui a échoué avant qu'on garde les causes)."""
    if essai is None or essai.get("etat") != "echec" or not essai.get("echec_json"):
        return None
    echec = json.loads(essai["echec_json"])
    return echec if isinstance(echec, dict) else None


def cause(essai: dict | None) -> str | None:
    return (lire(essai) or {}).get("cause")


def motif(echec: dict | None, voie: str = "ia") -> str:
    """La phrase d'un objet en échec : ce qui ne va pas · quoi faire. `voie` : celle de l'objet (une autre image
    pour un objet fait par IA, une autre version pour un objet fait par script)."""
    echec = echec or {}
    quoi = echec.get("cause")
    if quoi == BLENDER_INTROUVABLE:
        return "Blender est introuvable · Régler Blender"
    if quoi == VERIFICATEUR_INTROUVABLE:
        return "Le vérificateur de fichiers est introuvable · Le régler"
    if quoi == BLENDER_TROP_LONG:
        fois = int(echec.get("fois") or 0)
        return (
            f"Blender a mis trop de temps{f', {fois} fois de suite' if fois > 1 else ''} · Refaire"
        )
    if quoi == BLENDER_ARRETE:
        ou = PENDANT.get(str(echec.get("etape")))
        return f"Blender s'est arrêté{f' pendant {ou}' if ou else ''} · Refaire"
    if quoi == FICHIER_ABIME:
        return "Le fichier reçu de Meshy est abîmé · Refaire"
    if quoi == SCRIPT:
        return "Le script n'a pas pu construire l'objet · Choisir une autre version"
    if quoi == CONTROLES:
        n = int(echec.get("nouveaux_objets") or 0)
        apres = f" encore après {n} {'nouveaux objets' if n > 1 else 'nouvel objet'}" if n else ""
        autre = "Choisir une autre image" if voie == "ia" else "Choisir une autre version"
        return f"Les contrôles ratent{apres} · {autre}"
    if quoi == MESHY_CREDITS:
        return "Meshy refuse : crédits insuffisants · Recharger ton compte Meshy"
    if quoi == MESHY_PAS_LIVRE:
        return "Meshy n'a pas livré l'objet à temps · Refaire"
    if quoi == MESHY_ECHEC:
        return "Meshy n'a pas réussi à fabriquer l'objet · Refaire"
    if quoi == ARRETEE:
        return "Tu as arrêté cette fabrication · Refaire"
    if quoi == RETIRE:
        return "Retiré du projet pendant sa fabrication · Refaire"
    return "La fabrication a échoué · Refaire"


def lien(echec: dict | None, lot_id: int, objet_id: int) -> str:
    """Où l'on répare : Réglages pour un outil introuvable, sinon la Fabrication du projet, sur l'objet."""
    if (echec or {}).get("cause") in OUTILS:
        return REGLAGES
    return adresses.projet(lot_id, "generation", objet=objet_id)


def annoncer(
    conn: sqlite3.Connection,
    essai: dict,
    echec: dict | None,
    tache_id: int | None = None,
) -> None:
    """La notification d'un objet en échec, une par échec : « <objet> (<projet>) a échoué », son motif, et le lien
    où l'on répare. C'est l'objet qui échoue, pas la file : aucun nom de tâche."""
    o = db.une(
        conn,
        "SELECT o.id, o.nom, o.voie, o.lot_id, l.nom AS projet, l.besoin FROM objets o "
        "JOIN lots l ON l.id = o.lot_id WHERE o.id = ?",
        (essai["objet_id"],),
    )
    if o is None:
        return
    # Import local : les projets lisent les échecs, pas l'inverse.
    from api.services import lots as lots_svc

    projet = lots_svc.nom_ou_numero({"id": o["lot_id"], "nom": o["projet"], "besoin": o["besoin"]})
    evenements.ecrire(
        conn,
        evenements.OBJET_ECHEC,
        f"{o['nom']} ({projet}) a échoué",
        motif(echec, o["voie"]),
        niveau="erreur",
        lien=lien(echec, o["lot_id"], o["id"]),
        lot_id=o["lot_id"],
        objet_id=o["id"],
        tache_id=tache_id,
    )


def marquer_lues(conn: sqlite3.Connection, objet_id: int) -> None:
    """L'objet repart (une nouvelle fabrication : « Refaire », la relance groupée ; une autre image ou version ; un
    changement de façon) : ses notifications d'échec encore non lues ne sont plus des nouvelles. Elles sont marquées
    lues et restent dans la liste. Dans la transaction de l'appelant."""
    conn.execute(
        "UPDATE evenements SET lu = 1 WHERE type = ? AND objet_id = ? AND notification = 1 AND lu = 0",
        (evenements.OBJET_ECHEC, objet_id),
    )
