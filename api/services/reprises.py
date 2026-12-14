"""Réglages : un outil réparé, ce qui avait échoué faute de lui repart d'un geste.

« Relancer les N travaux en échec », sur la carte de Blender ou du vérificateur de fichiers : chaque objet en échec
faute de cet outil (la cause gardée avec sa fabrication) est refait comme « Refaire » le ferait, par la même règle
(`fabrication.lancer`, `fabrication_ia.lancer` : l'objet déjà reçu de Meshy est repris).

Le geste est gratuit par construction : un objet dont « Refaire » commanderait un objet à Meshy est laissé à sa
carte, et le bouton compte les autres. Un objet retiré du projet n'est pas refait ; un projet archivé non plus.

Gratuit au clic, pas forcément après : si les contrôles ratent ensuite sur un objet fait par IA, l'app en commande
seule un nouveau, comme après « Refaire ». Le bouton le dit dessous (`ensuite`), par la phrase de la carte d'un objet.
"""

from __future__ import annotations

import sqlite3

from api import db
from api.services import (
    echecs,
    fabrication,
    fabrication_ia,
    facons,
    generateurs_registre,
)
from api.services import lots as lots_svc

# L'outil dont le manque a fait échouer la fabrication, et la cause gardée avec elle.
CAUSES = {
    "blender": echecs.BLENDER_INTROUVABLE,
    "gltf_validator": echecs.VERIFICATEUR_INTROUVABLE,
}


def _refaire_est_gratuit(conn: sqlite3.Connection, o: dict, manifestes: dict) -> bool:
    """« Refaire » peut repartir pour cet objet, sans rien commander à Meshy."""
    if o["voie"] == "ia":
        return fabrication_ia.motif_refus(
            conn, o
        ) is None and fabrication_ia.reprend_sans_commander(conn, o)
    return fabrication.motif_refus(conn, o, manifestes) is None


def a_refaire(conn: sqlite3.Connection, outil: str) -> list[dict]:
    """Les objets en échec faute de cet outil que le geste groupé refait : ni retirés, ni d'un projet archivé, et
    dont « Refaire » ne coûte rien."""
    cause = CAUSES[outil]
    projets = db.toutes(
        conn,
        """SELECT DISTINCT o.lot_id FROM essais e
           JOIN objets o ON o.id = e.objet_id JOIN lots l ON l.id = o.lot_id
           WHERE e.etat = 'echec' AND l.etat != 'archive'
             AND CASE WHEN json_valid(e.echec_json) THEN json_extract(e.echec_json, '$.cause') END = ?
           ORDER BY o.lot_id""",
        (cause,),
    )
    manifestes, _ = generateurs_registre.manifestes()
    objets = []
    for projet in projets:
        for o in lots_svc.objets_du_lot(conn, projet["lot_id"]):
            if not o["en_echec"] or o["retire"]:
                continue
            essai = db.une(
                conn,
                "SELECT * FROM essais WHERE objet_id = ? ORDER BY numero DESC LIMIT 1",
                (o["id"],),
            )
            if echecs.cause(essai) == cause and _refaire_est_gratuit(conn, o, manifestes):
                objets.append(o)
    return objets


def texte(nombre: int) -> str:
    """Le bouton, accordé au nombre."""
    if nombre == 1:
        return "Relancer le travail en échec"
    return f"Relancer les {nombre} travaux en échec"


def ensuite(cfg: dict, objets: list[dict]) -> str | None:
    """Ce que le bouton dit dessous : le clic ne coûte rien, mais si les contrôles ratent ensuite, l'app commande
    seule un nouvel objet pour chaque objet repris. Aux conditions de la carte d'un objet (`facons.ensuite`) :
    seulement si l'un des objets repris est fait par IA, et rien quand les relances automatiques sont réglées à 0.
    """
    if not any(o["voie"] == "ia" for o in objets):
        return None
    return facons.ensuite(cfg, par_objet=len(objets) > 1)


def relancer(conn: sqlite3.Connection, cfg: dict, outil: str) -> list[int]:
    """Refait chaque objet de `a_refaire`, comme « Refaire » ; renvoie les tâches créées. Un objet qui ne peut plus
    repartir (il a changé entre-temps, ou un autre envoi du même geste l'a déjà refait) est laissé à sa carte ; un
    objet dont la reprise coûterait maintenant des crédits aussi : chaque lancement relit l'objet et vérifie dans sa
    transaction qu'il est gratuit (`prix=0`). Le geste envoyé deux fois ne refait chaque objet qu'une fois.
    """
    taches: list[int] = []
    for o in a_refaire(conn, outil):
        try:
            if o["voie"] == "ia":
                taches.append(fabrication_ia.lancer(conn, cfg, o["lot_id"], o["id"], prix=0))
            else:
                taches += fabrication.lancer(conn, cfg, o["lot_id"], o["id"], prix=0)
        except (fabrication.FabricationImpossible, facons.PrixChange, lots_svc.LotIntrouvable):
            continue
    return taches
