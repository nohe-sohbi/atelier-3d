"""La notification d'un projet dont des objets attendent à la Validation : « 1 objet à valider · Port de pêche ».

Une par projet, écrite dès le premier objet prêt, sans attendre les autres : on peut fermer l'app pendant la
fabrication. À chaque objet prêt de plus, elle est remplacée par la même, à jour (« 2 objets à valider · … ») et de
nouveau non lue : jamais de doublon. Quand un objet prêt est décidé (gardé, jeté) ou repart au Look, son compte suit ;
quand plus aucun n'attend, elle est retirée : elle ne dit plus qu'un objet attend. Son lien ouvre la Validation.
"""

from __future__ import annotations

import sqlite3

from api import db
from api.services import evenements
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


def suivre(conn: sqlite3.Connection, lot_id: int, *, un_de_plus: bool = False) -> None:
    """Met la notification du projet d'accord avec ce qui attend à la Validation. `un_de_plus` : un objet vient
    d'être prêt ; la notification est alors écrite, ou remplacée, non lue. Sinon (une décision, un retour au Look)
    son compte suit, sans rien écrire de neuf ni la rendre non lue."""
    attendent = [
        o["nom"]
        for o in lots_svc.objets_du_lot(conn, lot_id)
        if not o["retire"] and o["etape"] == "revue"
    ]
    ancienne = db.une(
        conn,
        "SELECT id FROM evenements WHERE type = ? AND lot_id = ? AND notification = 1 ORDER BY id DESC LIMIT 1",
        (evenements.REVUE_PRETE, lot_id),
    )
    if not attendent:
        if ancienne:
            conn.execute("DELETE FROM evenements WHERE id = ?", (ancienne["id"],))
        return
    lot = db.une(conn, "SELECT nom, besoin FROM lots WHERE id = ?", (lot_id,))
    projet = (lots_svc.nom_affiche(lot) if lot else "") or f"projet {lot_id}"
    nouveau, texte = titre(len(attendent), projet), _texte(attendent)
    if not un_de_plus:
        if ancienne:
            conn.execute(
                "UPDATE evenements SET titre = ?, texte = ? WHERE id = ?",
                (nouveau, texte, ancienne["id"]),
            )
        return
    if ancienne:
        conn.execute("DELETE FROM evenements WHERE id = ?", (ancienne["id"],))
    evenements.ecrire(
        conn,
        evenements.REVUE_PRETE,
        nouveau,
        texte,
        niveau="succes",
        lien=f"/lots/{lot_id}/revue",
        lot_id=lot_id,
    )
