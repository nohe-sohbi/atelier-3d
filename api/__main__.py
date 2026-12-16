"""`python -m api` : lance uvicorn sur 127.0.0.1:8000.

Lancée seule (sans dev.py), l'API relance elle-même le worker quand « Relancer » est demandé depuis l'app : elle le
dit ici, par `ATELIER_RELANCE`, que dev.py fixe à « lanceur » pour la lancer lui-même.

D'où vient un appel, l'API le lit elle-même (api/acces.py) : uvicorn ne remplace pas l'adresse du client direct par
celle de X-Forwarded-For (`proxy_headers=False`).
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import uvicorn

from api.services import workers


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="API d'Atelier 3D")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--reload", action="store_true", help="rechargement automatique (développement)"
    )
    args = parser.parse_args(argv)
    os.environ.setdefault(workers.QUI_RELANCE, workers.API)
    uvicorn.run(
        "api.main:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
        reload_dirs=[str(Path(__file__).resolve().parent)] if args.reload else None,
        log_level="info",
        # L'adresse du client direct reste la sienne : api/acces.py ne croit X-Forwarded-For que d'un client direct en
        # boucle locale (le mandataire de l'interface), et n'en lit que la dernière adresse.
        proxy_headers=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
