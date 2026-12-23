"""Les appareils du réseau : la page d'attente d'un appareil, et ce que l'ordinateur décide de lui.

Seul l'ordinateur où tourne l'app accepte, refuse ou retire un appareil (`appareils.SEUL_L_ORDINATEUR`, 403 depuis un
appareil). La demande d'accès arrive à l'accueil de l'ordinateur (`appareils.bandeaux`), les appareils acceptés dans
Réglages (`appareils.carte`).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api.dependances import Appareil, Db
from api.services import appareils

router = APIRouter(prefix="/appareils", tags=["appareils"])

INTROUVABLE = "Cet appareil n'est plus là : il redemandera l'accès s'il revient"


def _sur_l_ordinateur(appareil: dict | None) -> None:
    if appareil is not None:
        raise HTTPException(403, appareils.SEUL_L_ORDINATEUR)


@router.get("/moi")
def moi(appareil: Appareil) -> dict:
    """Ce que lit la page d'attente d'un appareil : accepté, en attente de l'ordinateur, ou refusé ; l'ordinateur."""
    return appareils.moi(appareil)


def _decider(conn, appareil_id: int, appareil: dict | None, decision) -> dict:
    _sur_l_ordinateur(appareil)
    try:
        return appareils.vue(decision(conn, appareil_id))
    except appareils.AppareilIntrouvable:
        raise HTTPException(404, INTROUVABLE) from None
    except appareils.DecisionImpossible as e:
        raise HTTPException(409, str(e)) from None


@router.post("/{appareil_id}/accepter")
def accepter(appareil_id: int, conn: Db, appareil: Appareil) -> dict:
    """« Accepter » : l'appareil qui attend se sert de l'app."""
    return _decider(conn, appareil_id, appareil, appareils.accepter)


@router.post("/{appareil_id}/refuser")
def refuser(appareil_id: int, conn: Db, appareil: Appareil) -> dict:
    """« Refuser » : l'appareil qui attend reste dehors."""
    return _decider(conn, appareil_id, appareil, appareils.refuser)


@router.post("/{appareil_id}/retirer")
def retirer(appareil_id: int, conn: Db, appareil: Appareil) -> dict:
    """« Retirer », dans Réglages : l'app se ferme à cet appareil ; s'il revient, il redemande l'accès."""
    _sur_l_ordinateur(appareil)
    appareils.retirer(conn, appareil_id)
    return {"id": appareil_id, "retire": True}
