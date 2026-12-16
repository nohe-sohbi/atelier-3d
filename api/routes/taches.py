from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from api.dependances import Config, Db
from api.services import fabrication, facons, generation, plafond, taches

router = APIRouter(prefix="/taches", tags=["taches"])
Etat = Literal["en_attente", "en_cours", "terminee", "echouee", "annulee"]


def _vue(t: dict) -> dict:
    """Une tâche telle que l'écran la lit : son erreur en français, sans nom d'erreur interne (le texte brut reste en
    base)."""
    return {**t, "erreur": taches.en_clair(t["erreur"])}


@router.get("")
def lister(
    conn: Db,
    etat: Etat | None = None,
    lot_id: int | None = None,
    file: str | None = None,
    limit: int = Query(200, ge=1, le=1000),
) -> dict:
    return {
        "taches": [
            _vue(t)
            for t in taches.lister_taches(conn, etat=etat, lot_id=lot_id, file=file, limit=limit)
        ]
    }


@router.get("/{tache_id}")
def lire(tache_id: int, conn: Db) -> dict:
    try:
        return _vue(taches.lire_tache(conn, tache_id))
    except taches.TacheIntrouvable as e:
        raise HTTPException(404, str(e)) from e


@router.get("/{tache_id}/journal")
def journal(tache_id: int, conn: Db) -> dict:
    """Les événements d'une tâche, du plus ancien au plus récent : ses traces, lisibles depuis l'écran."""
    try:
        taches.lire_tache(conn, tache_id)
    except taches.TacheIntrouvable as e:
        raise HTTPException(404, str(e)) from e
    rows = conn.execute(
        "SELECT id, date, type, niveau, titre, texte FROM evenements WHERE tache_id = ? "
        "ORDER BY id DESC LIMIT 200",
        (tache_id,),
    ).fetchall()
    return {"tache_id": tache_id, "evenements": list(reversed(rows))}


class RelanceIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    # Le prix que le bouton cliqué affichait (en crédits, ou en dollars pour un appel à Claude) : la relance est
    # refusée si ce n'est plus le sien.
    prix: float | None = Field(None, ge=0)


@router.post("/{tache_id}/relancer")
def relancer(tache_id: int, conn: Db, cfg: Config, corps: RelanceIn | None = None) -> dict:
    """« Relancer » un travail échoué ou annulé ; 409 quand il ne se relance pas, et quand le bouton cliqué affichait
    un autre prix (`prix`) que celui de la relance (« Le prix a changé ») : rien ne part. Sans prix, rien n'est
    vérifié."""
    try:
        return generation.relancer(conn, cfg, tache_id, corps.prix if corps else None)
    except taches.TacheIntrouvable as e:
        raise HTTPException(404, str(e)) from e
    except (taches.TransitionInterdite, facons.PrixChange, plafond.PlafondDepasse) as e:
        raise HTTPException(409, str(e)) from e


@router.post("/{tache_id}/annuler")
def annuler(tache_id: int, conn: Db) -> dict:
    """« Annuler » : la tâche s'arrête ; celle d'une fabrication met son objet « En échec », d'où il repart."""
    try:
        return fabrication.annuler(conn, tache_id)
    except taches.TacheIntrouvable as e:
        raise HTTPException(404, str(e)) from e
    except taches.TransitionInterdite as e:
        raise HTTPException(409, str(e)) from e
