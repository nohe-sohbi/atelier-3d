"""La notification d'un projet dont des objets attendent à la Validation : « 1 objet à valider · Port de pêche ».

Une par projet, écrite dès le premier objet prêt, sans attendre les autres : on peut fermer l'app pendant la
fabrication. À chaque objet prêt de plus, elle est remplacée par la même, à jour (« 2 objets à valider · … ») et de
nouveau non lue : jamais de doublon, même quand deux objets finissent au même instant (sa mise à jour prend la main
avant de lire). Elle suit tout ce qui change son compte : un objet prêt décidé (gardé, jeté) ou reparti au Look,
décoché à l'étape Objets ou retiré du projet ; quand plus aucun n'attend, ou que le projet est archivé, elle est
retirée : elle ne dit plus qu'un objet attend. Un objet recoché, le projet désarchivé : elle revient. Son lien
ouvre la Validation.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from api import db
from api.services import adresses, evenements
from api.services import lots as lots_svc

# Au-delà, le texte de la notification ne nomme plus chaque objet.
NOMS_CITES = 3


def titre(nombre: int, projet: str) -> str:
    return f"{nombre} objet{'s' if nombre > 1 else ''} à valider · {projet}"


def _texte(noms: list[str]) -> str:
    """Les objets qui attendent, par leur nom : les premiers, puis combien d'autres."""
    cites, reste = noms[:NOMS_CITES], len(noms) - NOMS_CITES
    if reste <= 0:
        return ", ".join(cites)
    return f"{', '.join(cites)} et {reste} autre{'s' if reste > 1 else ''}"


@contextmanager
def _prendre_la_main(conn: sqlite3.Connection) -> Iterator[None]:
    """La mise à jour de la notification est atomique : la main est prise avant de lire (BEGIN IMMEDIATE), pour que
    deux fabrications qui finissent au même instant ne lisent pas chacune « aucune notification » avant d'écrire la
    leur. Dans la transaction de l'appelant quand il en a déjà ouvert une."""
    if conn.in_transaction:
        yield
        return
    with db.transaction(conn):
        yield


def suivre(
    conn: sqlite3.Connection,
    lot_id: int,
    *,
    un_de_plus: bool = False,
    revient: bool = False,
) -> None:
    """Met la notification du projet d'accord avec ce qui attend à la Validation. `un_de_plus` : un objet vient
    d'être prêt ; la notification est alors écrite, ou remplacée, non lue. `revient` : des objets attendent de
    nouveau sans qu'aucun vienne d'être prêt (le projet désarchivé, un objet recoché ou remis) ; elle est écrite
    si elle n'existe plus, sinon son compte suit. Sinon (une décision, un retour au Look, un objet décoché ou
    retiré, le projet archivé) son compte suit, sans rien écrire de neuf ni la rendre non lue. Un projet archivé
    n'attend rien : elle part. Une seule par projet : s'il en existe plusieurs, il n'en reste qu'une.
    """
    with _prendre_la_main(conn):
        _suivre(conn, lot_id, un_de_plus, revient)


def _suivre(conn: sqlite3.Connection, lot_id: int, un_de_plus: bool, revient: bool) -> None:
    lot = db.une(conn, "SELECT nom, besoin, etat FROM lots WHERE id = ?", (lot_id,))
    archive = bool(lot and lot["etat"] == "archive")
    attendent = [
        o["nom"]
        for o in ([] if archive else lots_svc.objets_du_lot(conn, lot_id))
        if not o["retire"] and o["etape"] == "revue"
    ]
    # La plus récente d'abord : c'est elle qui reste ; les autres, s'il y en a, sont retirées.
    anciennes = db.toutes(
        conn,
        "SELECT id FROM evenements WHERE type = ? AND lot_id = ? AND notification = 1 ORDER BY id DESC",
        (evenements.REVUE_PRETE, lot_id),
    )
    garder = not un_de_plus and bool(attendent)
    ancienne = anciennes[0] if anciennes and garder else None
    for autre in anciennes[1 if ancienne else 0 :]:
        conn.execute("DELETE FROM evenements WHERE id = ?", (autre["id"],))
    if not attendent:
        return
    projet = (lots_svc.nom_affiche(lot) if lot else "") or f"projet {lot_id}"
    nouveau, texte = titre(len(attendent), projet), _texte(attendent)
    if ancienne:
        conn.execute(
            "UPDATE evenements SET titre = ?, texte = ? WHERE id = ?",
            (nouveau, texte, ancienne["id"]),
        )
        return
    if not (un_de_plus or revient):
        return
    evenements.ecrire(
        conn,
        evenements.REVUE_PRETE,
        nouveau,
        texte,
        niveau="succes",
        lien=adresses.projet(lot_id, "revue"),
        lot_id=lot_id,
    )
