"""Lanceur des scénarios d'Atelier 3D : joue les phrases et écrit le rapport en français.

    python -m tests.acceptance.acceptance_lanceur              # toutes les phrases : la preuve
    python -m tests.acceptance.acceptance_lanceur C-01 V-02    # quelques phrases, par identifiant exact

Le plus souvent par `make scenarios` ou `make scenarios PHRASES="C-01 V-02"`.

Isolation : pytest tourne dans un processus à part, avec sa propre configuration (acceptance_pytest.ini), sans le
conftest du projet (--noconftest), sans greffon chargé d'office (PYTEST_DISABLE_PLUGIN_AUTOLOAD), sans les variables
qui injectent des options (PYTEST_*), et avec le banc (acceptance_banc.py) pour seul greffon.

Le rapport est affiché et écrit dans reports/scenarios.md (ignoré par git). Sortie 1 si une phrase est KO, si le
registre est en erreur (un test sans phrase, une phrase deux fois, un identifiant inconnu) ou si pytest n'a pas pu
jouer.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
ICI = Path(__file__).resolve().parent
RAPPORT = RACINE / "reports" / "scenarios.md"
VARIABLES_RETIREES = (
    "PYTHONSTARTUP",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)


def _environnement() -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("PYTEST_") and k not in VARIABLES_RETIREES
    }
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("ATELIER_DB", None)  # le banc donne ses propres chemins à chaque scénario
    return env


def _cellule(texte: str) -> str:
    return texte.replace("|", "\\|").replace("\n", " ")


def rapport(
    donnees: dict | None, demandes: list[str], code_pytest: int
) -> tuple[str, bool]:
    lignes = ["# Scénarios d'Atelier 3D", ""]
    date = datetime.now().strftime("%d/%m/%Y %H:%M")
    if donnees is None:
        lignes += [
            f"{date} · pytest n'a pas pu jouer les scénarios (code {code_pytest}) : voir sa sortie ci-dessus."
        ]
        return "\n".join(lignes) + "\n", False
    if donnees["erreurs"]:
        lignes += [f"{date} · registre des phrases en erreur, rien n'a été joué :", ""]
        lignes += [f"- {e}" for e in donnees["erreurs"]]
        return "\n".join(lignes) + "\n", False
    phrases = donnees["phrases"]
    oks = sum(1 for p in phrases if p["ok"])
    kos = len(phrases) - oks
    lignes.append(f"{date} · {len(phrases)} phrases · {oks} OK · {kos} KO")
    if demandes:
        lignes += [
            "",
            (
                f"**Partiel : {len(phrases)} phrases sur {donnees['total']}.** Ce n'est pas la preuve : "
                "seule la suite complète l'est."
            ),
        ]
    themes: dict[str, list[dict]] = {}
    for p in phrases:
        themes.setdefault(p["theme"], []).append(p)
    for theme, liste in themes.items():
        lignes += [
            "",
            f"## {theme}",
            "",
            "| N° | Résultat | Phrase | Statut |",
            "|---|---|---|---|",
        ]
        lignes += [
            f"| {p['id']} | {'OK' if p['ok'] else 'KO'} | {_cellule(p['texte'])} | {p['statut']} |"
            for p in liste
        ]
    refusees = [p for p in phrases if p["statut"] == "rejected"]
    if refusees:
        lignes += ["", "## À corriger", ""]
        for p in refusees:
            lignes += [f"- **{p['id']}** {p['texte']}", f"  > {p['note']}"]
    echecs = [p for p in phrases if not p["ok"]]
    if echecs:
        lignes += ["", "## Pourquoi c'est KO"]
        for p in echecs:
            lignes += ["", f"### {p['id']}", ""]
            lignes += [f"- {m}" for m in p["messages"]] or ["- (aucun message)"]
    ok = kos == 0 and code_pytest == 0 and bool(phrases)
    if not phrases:
        lignes += ["", "Aucune phrase jouée."]
    return "\n".join(lignes) + "\n", ok


def main(argv: list[str]) -> int:
    demandes = [x for a in argv for x in a.replace(",", " ").split() if x]
    with tempfile.TemporaryDirectory(prefix="scenarios-") as dossier:
        brut = Path(dossier) / "resultats.json"
        commande = [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            str(ICI / "acceptance_pytest.ini"),
            "--rootdir",
            str(RACINE),
            "--noconftest",
            "-p",
            "tests.acceptance.acceptance_banc",
            "-p",
            "no:cacheprovider",
            "-q",
            "--basetemp",
            str(Path(dossier) / "tmp"),
            "--rapport-json",
            str(brut),
        ]
        if demandes:
            commande += ["--phrases", ",".join(demandes)]
        commande.append(str(ICI))
        fini = subprocess.run(commande, cwd=RACINE, env=_environnement(), check=False)
        donnees = (
            json.loads(brut.read_text(encoding="utf-8")) if brut.is_file() else None
        )
    texte, ok = rapport(donnees, demandes, fini.returncode)
    print()
    print(texte)
    RAPPORT.parent.mkdir(parents=True, exist_ok=True)
    RAPPORT.write_text(texte, encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
