"""Recherche globale (barre du haut) sur la table FTS5 `recherche`.

Un résultat ne mène jamais à une page qui n'existe pas : un projet ouvre le projet, sous son nom tel qu'il s'affiche
partout (`lots.nom_affiche`) ; un objet fabriqué ouvre la Validation de son projet, sur lui. Les collections et les
étiquettes attendent la Bibliothèque : elles ne sortent pas encore.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Query

from api import db
from api.dependances import Db
from api.services import adresses
from api.services import lots as lots_svc

router = APIRouter(tags=["recherche"])
_MOT = re.compile(r"[\w'-]+", re.UNICODE)


def requete_fts(q: str) -> str:
    """Chaque mot devient un préfixe entre guillemets : `scut lot` → `"scut"* "lot"*`."""
    mots = [m.replace('"', "") for m in _MOT.findall(q)]
    return " ".join(f'"{m}"*' for m in mots if m)


def _resultat(conn, r: dict) -> dict | None:
    """Ce qu'un résultat dit et où il mène ; None quand sa page n'existe pas (encore)."""
    if r["type"] == "lot":
        lot = db.une(conn, "SELECT id, nom, besoin FROM lots WHERE id = ?", (r["ref_id"],))
        if lot is None:
            return None
        return {
            "type": "lot",
            "id": lot["id"],
            "titre": lots_svc.nom_ou_numero(lot),
            "lien": adresses.projet(lot["id"]),
        }
    if r["type"] == "asset":
        a = db.une(conn, "SELECT lot_id, objet_id FROM assets WHERE id = ?", (r["ref_id"],))
        if a is None or a["lot_id"] is None or a["objet_id"] is None:
            return None
        return {
            "type": "asset",
            "id": r["ref_id"],
            "titre": r["nom"].rsplit(" ", 1)[0],  # l'id est collé en dernier
            "lien": adresses.projet(a["lot_id"], "revue", objet=a["objet_id"]),
        }
    return None


@router.get("/recherche")
def rechercher(
    conn: Db, q: str = Query("", max_length=200), limit: int = Query(20, ge=1, le=100)
) -> dict:
    requete = requete_fts(q)
    if not requete:
        return {"resultats": []}
    rows = db.toutes(
        conn,
        """
        SELECT type, ref_id, nom, lot FROM recherche WHERE recherche MATCH ? AND type IN ('lot', 'asset')
        ORDER BY rank LIMIT ?""",
        (requete, limit),
    )
    return {"resultats": [x for r in rows if (x := _resultat(conn, r)) is not None]}
