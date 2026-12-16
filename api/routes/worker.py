"""État du worker (battement en base) : actif ou arrêté, et ce qui attend dans la file ; « Relancer »."""

from __future__ import annotations

from fastapi import APIRouter

from api.dependances import Config, Db
from api.services import generation, workers

router = APIRouter(prefix="/worker", tags=["worker"])


@router.get("")
def etat(conn: Db) -> dict:
    return workers.etat(conn)


@router.get("/taches")
def taches_recentes(conn: Db, cfg: Config) -> dict:
    """Réglages · File de tâches : l'état du worker et les tâches actives ou récentes, tous lots et styles confondus ;
    « Relancer » dit son prix quand il commande à Meshy ou à Claude."""
    return {"worker": workers.etat(conn), "taches": generation.taches_recentes(conn, cfg)}


@router.post("/relancer", status_code=202)
def relancer(conn: Db) -> dict:
    """« Relancer », sous « L'app ne fabrique plus » : la demande est enregistrée pour le lanceur, qui relance le
    worker ; l'API lancée seule le relance elle-même. Répond l'état du worker."""
    return {"worker": workers.demander_relance(conn)}
