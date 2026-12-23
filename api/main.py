"""Point d'entrée de l'API : `create_app()`.

- Toutes les routes sous /api ; les modules de api/routes/ sont découverts automatiquement.
- Si web/dist/index.html existe, l'interface construite est servie à / avec repli SPA.
- Erreurs en JSON : {"erreur": "...", "detail": ...} ; un refus qui vient de champs porte aussi `champs`, la phrase à
  afficher sous chacun (api/services/refus.py).
- Ouverte au réseau, l'API ne sert un appareil qu'une fois accepté sur l'ordinateur (api/acces.py).
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from api import VERSION, chemins, db
from api import config as cfgmod
from api import routes as paquet_routes
from api.acces import AccesDesAppareils
from api.services import refus

ORIGINES = ["http://127.0.0.1:5173", "http://localhost:5173"]
log = logging.getLogger("api")


def _modele_du_corps(request: Request):
    """Le modèle du corps de la route appelée (None sans corps ou sans modèle) : il dit la règle entière d'un champ."""
    champ = getattr(request.scope.get("route"), "body_field", None)
    return getattr(getattr(champ, "field_info", None), "annotation", None)


def decouvrir_routeurs() -> list:
    routeurs = []
    for info in sorted(pkgutil.iter_modules(paquet_routes.__path__), key=lambda i: i.name):
        if info.name.startswith("_"):
            continue
        mod = importlib.import_module(f"{paquet_routes.__name__}.{info.name}")
        routeur = getattr(mod, "router", None)
        if routeur is not None:
            routeurs.append(routeur)
    return routeurs


@asynccontextmanager
async def _cycle_de_vie(app: FastAPI):
    # Le fichier des réglages garde les clés : plus ouvert (un fichier d'avant), il ne se lit plus que par le compte.
    cfgmod.resserrer()
    db.initialiser()
    chemins.dossier_lots().mkdir(parents=True, exist_ok=True)
    conn = db.connexion()
    try:
        from api.services import styles

        styles.importer_dossier(conn)
    finally:
        conn.close()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Atelier 3D",
        version=VERSION,
        lifespan=_cycle_de_vie,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ORIGINES,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # D'où vient chaque appel : un appareil du réseau n'est servi qu'une fois accepté sur l'ordinateur.
    app.add_middleware(AccesDesAppareils)
    for routeur in decouvrir_routeurs():
        app.include_router(routeur, prefix="/api")
    # Le plan demande « une route /sante qui répond ok » : la même route, aussi hors de /api.
    from api.routes import sante as route_sante

    app.include_router(route_sante.router)

    # Enregistré sur la classe de Starlette : c'est elle qui est levée pour une route inconnue (404)
    # ou une méthode refusée (405) ; fastapi.HTTPException en hérite, donc tout passe ici.
    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            {"erreur": str(exc.detail), "detail": None},
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        # Chaque règle des modèles devient la phrase de son champ, avec sa valeur limite ; le modèle du corps de la
        # route donne la règle entière d'un champ (ses deux bornes). Rien de ce qui a été envoyé n'est répété : le
        # corps peut porter des clés d'API.
        return JSONResponse(
            refus.corps_du_refus(list(exc.errors()), _modele_du_corps(request)), status_code=422
        )

    @app.exception_handler(refus.Refus)
    async def _refus(request: Request, exc: refus.Refus):
        return JSONResponse(
            {"erreur": str(exc), "champs": exc.champs, "detail": None}, status_code=exc.code
        )

    @app.exception_handler(Exception)
    async def _interne(request: Request, exc: Exception):
        log.exception("erreur interne sur %s", request.url.path)
        # Le détail reste dans le journal : un message d'exception peut contenir un chemin ou un extrait de fichier.
        return JSONResponse(
            {
                # Ni nom d'erreur ni mot de développeur : le nom et le détail restent dans le journal.
                "erreur": "L'app a rencontré une erreur inattendue : réessaie dans un instant",
                "detail": None,
            },
            status_code=500,
        )

    dist = chemins.dossier_web_dist()
    index = dist / "index.html"
    if index.exists():
        if (dist / "statique").is_dir():
            app.mount("/statique", StaticFiles(directory=dist / "statique"), name="statique")

        @app.get("/{chemin:path}", include_in_schema=False)
        async def spa(chemin: str):
            if chemin == "api" or chemin.startswith("api/"):
                raise HTTPException(
                    404, "Not Found"
                )  # même réponse qu'en développement (sans web/dist)
            fichier = (dist / chemin).resolve() if chemin else index
            if chemin and fichier.is_file() and dist.resolve() in fichier.parents:
                return FileResponse(fichier)
            return FileResponse(index)

    else:

        @app.get("/", include_in_schema=False)
        async def racine():
            return {
                "application": "Atelier 3D",
                "version": VERSION,
                "message": "Interface non construite : lance `python dev.py` (Vite sur http://127.0.0.1:5173) "
                "ou `npm --prefix web run build`.",
                "api": "/api/sante",
            }

    return app
