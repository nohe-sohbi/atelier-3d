"""L'intergiciel « d'où vient l'appel » : l'API ne sert un appareil du réseau qu'une fois accepté sur l'ordinateur.

Chaque appel est rangé (`appareils.origine`) : l'ordinateur, ou un appareil du réseau, venu par le mandataire de
l'interface ouverte au réseau. L'ordinateur passe sans rien de plus (aucune lecture de la base). Un appareil est reconnu
à son jeton, dans un cookie `HttpOnly` (`SameSite=Strict`) ; inconnu, il en reçoit un et sa demande d'accès s'ouvre
(`appareils.reconnaitre`). Tant qu'il n'est pas accepté, toute route de l'API lui répond 403, « En attente de ton accord
sur l'ordinateur » (ou « L'ordinateur a refusé l'accès à cet appareil »), fichiers et téléchargements compris : seules
la santé de l'app et sa page d'attente (`/api/appareils/moi`) lui répondent. Hors de /api (la santé, l'interface servie
par l'API), rien n'est gardé : il n'y a pas de donnée.

Une route lit d'où vient son appel par `request.state.appareil` (api/dependances.py, `Appareil`) : None pour
l'ordinateur, sinon la ligne de l'appareil.
"""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from api import db
from api.services import appareils

# Ouvertes à tout appareil, sans le reconnaître : la santé de l'app.
LIBRES = frozenset({"/api/sante"})
# Ouverte à tout appareil, qu'elle reconnaît : ce que lit sa page d'attente.
PAGE_D_ATTENTE = frozenset({"/api/appareils/moi"})


def _gardee(chemin: str) -> bool:
    return (chemin == "/api" or chemin.startswith("/api/")) and chemin not in LIBRES


def _cookie(jeton: str) -> str:
    return (
        f"{appareils.COOKIE}={jeton}; Path=/; Max-Age={appareils.DUREE_COOKIE_S}; HttpOnly; "
        "SameSite=Strict"
    )


def _reconnaitre(jeton: str | None, adresse: str, agent: str | None) -> tuple[dict, str | None]:
    conn = db.connexion()
    try:
        return appareils.reconnaitre(conn, jeton, adresse, agent)
    finally:
        conn.close()


class AccesDesAppareils:
    """Intergiciel ASGI : range chaque appel, et ne sert un appareil qu'une fois accepté."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        requete = Request(scope)
        client = scope.get("client")
        adresse = appareils.origine(
            client[0] if client else None, requete.headers.get("x-forwarded-for")
        )
        scope.setdefault("state", {})["appareil"] = None
        if adresse is None or not _gardee(scope.get("path", "")):
            await self.app(scope, receive, send)
            return
        appareil, jeton = await run_in_threadpool(
            _reconnaitre,
            requete.cookies.get(appareils.COOKIE),
            adresse,
            requete.headers.get("user-agent"),
        )
        scope["state"]["appareil"] = appareil
        refus = appareils.refus(appareil)
        if refus is not None and scope.get("path") not in PAGE_D_ATTENTE:
            reponse = JSONResponse(refus, status_code=403)
            if jeton:
                reponse.headers.append("set-cookie", _cookie(jeton))
            await reponse(scope, receive, send)
            return
        if not jeton:
            await self.app(scope, receive, send)
            return

        async def envoyer(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).append("set-cookie", _cookie(jeton))
            await send(message)

        await self.app(scope, receive, envoyer)
