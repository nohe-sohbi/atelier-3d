"""Lecture et écriture de config.local.yaml.

Valeurs par défaut = config.local.example.yaml. Les clés API ne sortent jamais d'ici en clair :
`vers_reglages()` les remplace par un aperçu (`••••ab12`), et `lu()` par leur empreinte.

La lecture reste sûre (`yaml.safe_load`). L'écriture (`enregistrer`) garde les explications écrites à la main dans le
fichier et sa mise en forme : elle le relit « aller-retour » (ruamel.yaml), n'y change que les valeurs touchées, et le
réécrit tel quel autour d'elles. Un fichier qui n'existe pas encore part de l'exemple, avec ses explications.

Le fichier garde les clés de Meshy, de Claude et d'itch.io : sous Linux et macOS, il ne se lit que par le compte de
l'utilisateur (droits 600). Il s'écrit par un fichier temporaire créé directement avec ces droits, puis renommé, et un
fichier plus ouvert se resserre au démarrage (`resserrer`, appelé par l'API et par dev.py). Sous Windows, les droits
d'un fichier ne s'écrivent pas ainsi : rien n'est fait, la preuve se fait sur la machine de Nohé.
"""

from __future__ import annotations

import copy
import hashlib
import os
import stat
import threading
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.scalarstring import ScalarString

from api import chemins, periode

MODES = ("simule", "reel")
MODELES_CLAUDE = ("claude-sonnet-5-5", "claude-haiku-5-5")
ALERTES_PCT = (80, 90, 0)
FILES = ("gpu", "meshy", "blender")
LIMITE_FILE_API = 4
# « Relances automatiques » ne dépasse pas 3 (décision du 7 déc. 2026).
RELANCES_MAX = 3
_verrou = threading.Lock()
# Le fichier des réglages ne se lit que par le compte de l'utilisateur (Linux et macOS).
DROITS = 0o600
# Une valeur retirée de la config (`_changements`).
_RETIREE = object()


def _fusionner(defaut: dict, surcharge: dict) -> dict:
    out = copy.deepcopy(defaut)
    for k, v in (surcharge or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _fusionner(out[k], v)
        elif v is None and isinstance(out.get(k), dict):
            continue  # section laissée vide à la main (`blender:` sans rien dessous) : on garde les défauts
        else:
            out[k] = v
    return out


def defauts() -> dict:
    with open(chemins.chemin_config_exemple(), encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def charger() -> dict:
    """Config complète (défauts + fichier local). Lue à chaque appel : toujours à jour."""
    chemin = chemins.chemin_config()
    local: dict = {}
    if chemin.exists():
        with open(chemin, encoding="utf-8") as f:
            local = yaml.safe_load(f) or {}
    return _fusionner(defauts(), local)


def _aller_retour() -> YAML:
    """Le lecteur et l'écrivain « aller-retour » du fichier : commentaires, guillemets, retraits et ordre gardés."""
    y = YAML()
    y.preserve_quotes = True
    y.indent(mapping=2, sequence=4, offset=2)
    y.width = 4096  # une longue valeur (un chemin) reste sur sa ligne
    return y


def _meme(avant: Any, apres: Any) -> bool:
    return avant == apres and isinstance(avant, bool) == isinstance(apres, bool)


def _changements(avant: Any, apres: Any, chemin: tuple = ()) -> list[tuple[tuple, Any]]:
    """Les valeurs touchées entre deux configs : (chemin, nouvelle valeur), `_RETIREE` pour une valeur retirée."""
    if not (isinstance(avant, dict) and isinstance(apres, dict)):
        return [] if _meme(avant, apres) else [(chemin, apres)]
    touchees = []
    for cle, valeur in apres.items():
        touchees += _changements(avant.get(cle, _RETIREE), valeur, (*chemin, cle))
    touchees += [((*chemin, cle), _RETIREE) for cle in avant if cle not in apres]
    return touchees


def _ajouter(carte: CommentedMap, cle: str, valeur: Any) -> None:
    """Une clé de plus au bout d'une section : les lignes vides qui suivaient la dernière (avant la section suivante)
    restent après la nouvelle."""
    derniere = next(reversed(carte), None) if len(carte) else None
    carte[cle] = valeur
    jetons = carte.ca.items.get(derniere) if derniere is not None else None
    jeton = jetons[2] if jetons and len(jetons) > 2 else None
    texte = getattr(jeton, "value", None)
    if not isinstance(texte, str):
        return
    ligne, saut, vides = texte.partition("\n")
    if saut and vides and not vides.strip():
        suite = copy.copy(jeton)
        jeton.value = ligne + saut
        suite.value = saut + vides
        carte.ca.items[cle] = [None, None, suite, None]


def _poser(doc: CommentedMap, chemin: tuple, valeur: Any) -> None:
    """Change une valeur du fichier lu « aller-retour », à sa place, son commentaire et ses guillemets gardés."""
    carte = doc
    for cle in chemin[:-1]:
        suite = carte.get(cle)
        if not isinstance(suite, dict):
            suite = CommentedMap()
            if cle in carte:
                carte[cle] = suite
            else:
                _ajouter(carte, cle, suite)
        carte = suite
    cle = chemin[-1]
    if valeur is _RETIREE:
        carte.pop(cle, None)
        return
    ancienne = carte.get(cle)
    if isinstance(valeur, str) and isinstance(ancienne, ScalarString):
        valeur = type(ancienne)(valeur)  # entre les mêmes guillemets qu'avant
    if cle in carte:
        carte[cle] = valeur
    else:
        _ajouter(carte, cle, valeur)


def enregistrer(cfg: dict) -> None:
    """Écrit la config `cfg` (complète : défauts et fichier local, ses changements faits) dans config.local.yaml, en
    n'y changeant que les valeurs touchées : les explications écrites à la main, leur place et la mise en forme du
    fichier restent."""
    chemin = chemins.chemin_config()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with _verrou:
        source = chemin if chemin.exists() else chemins.chemin_config_exemple()
        y = _aller_retour()
        doc = y.load(source.read_text(encoding="utf-8")) or CommentedMap()
        for cle_chemin, valeur in _changements(charger(), cfg):
            _poser(doc, cle_chemin, valeur)
        _ecrire_a_l_abri(chemin, lambda f: y.dump(doc, f))


def _ecrire_a_l_abri(chemin: Path, ecrire: Callable[[IO[str]], None]) -> None:
    """Écrit le fichier des réglages par un fichier temporaire créé directement avec les droits 600, puis renommé : il
    n'est jamais lisible par un autre compte, ni à moitié écrit."""
    tmp = chemin.with_suffix(".yaml.tmp")
    tmp.unlink(missing_ok=True)
    # O_BINARY sous Windows : les fins de ligne ne se traduisent qu'une fois, par l'écriture du texte, comme open().
    drapeaux = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    descripteur = os.open(tmp, drapeaux, DROITS)
    with os.fdopen(descripteur, "w", encoding="utf-8") as f:
        ecrire(f)
    os.replace(tmp, chemin)


def creer(texte: str) -> Path:
    """Crée le fichier des réglages avec ce texte (au premier lancement, la copie de l'exemple), lisible par le seul
    compte de l'utilisateur."""
    chemin = chemins.chemin_config()
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with _verrou:
        _ecrire_a_l_abri(chemin, lambda f: f.write(texte))
    return chemin


def resserrer(chemin: Path | None = None) -> bool:
    """Un fichier des réglages lisible par d'autres comptes (ses droits d'avant, 644) se resserre à 600. Vrai s'il l'a
    été. Sous Windows, rien : ses droits ne s'y écrivent pas ainsi."""
    if os.name == "nt":
        return False
    chemin = chemin or chemins.chemin_config()
    try:
        droits = stat.S_IMODE(chemin.stat().st_mode)
    except FileNotFoundError:
        return False
    if not droits & 0o077:
        return False
    chemin.chmod(DROITS)
    return True


def apercu_cle(cle: str | None) -> str:
    cle = (cle or "").strip()
    if not cle:
        return ""
    return "••••" + cle[-4:] if len(cle) > 4 else "••••"


def service(cfg: dict, nom: str) -> dict:
    return cfg.get("services", {}).get(nom, {})


def mode(cfg: dict, nom: str) -> str:
    return "reel" if service(cfg, nom).get("mode") == "reel" else "simule"


def limites_files(cfg: dict) -> dict[str, int]:
    files = cfg.get("files", {})
    out = {f: max(1, int(files.get(f, 1))) for f in FILES}
    out["api"] = LIMITE_FILE_API
    return out


def plafond_meshy(cfg: dict) -> int:
    """« Plafond Meshy » : ce que l'app peut dépenser chez Meshy par période, en crédits. Absent, il vaut les crédits
    mensuels ; réglé, jamais plus qu'eux (des crédits mensuels baissés sous lui le ramènent à eux), ni moins que 0.
    """
    meshy = service(cfg, "meshy")
    credits = max(0, int(meshy.get("credits_mensuels", 1000)))
    regle = meshy.get("plafond_mensuel_credits")
    return credits if regle is None else max(0, min(int(regle), credits))


def relances_max(cfg: dict) -> int:
    """« Relances automatiques » : combien de fois un objet fait par IA qui rate ses contrôles est recommandé à Meshy,
    de 0 à 3 ; une config d'avant à 4 ou 5 se lit comme 3."""
    return min(RELANCES_MAX, max(0, int(cfg.get("files", {}).get("relances_max", RELANCES_MAX))))


# --- Contrat de l'écran Réglages --------------------------------------------


def vers_reglages(cfg: dict) -> dict[str, Any]:
    """Structure renvoyée par GET /api/reglages (sans "etat"). Jamais de clé en clair."""
    s = cfg.get("services", {})
    meshy, claude, comfy, itch = (s.get(k, {}) for k in ("meshy", "claude", "comfyui", "itchio"))
    outils = cfg
    return {
        "services": {
            "meshy": {
                "mode": mode(cfg, "meshy"),
                "cle_api_definie": bool(meshy.get("cle_api")),
                "cle_api_apercu": apercu_cle(meshy.get("cle_api")),
                "credits_mensuels": int(meshy.get("credits_mensuels", 1000)),
                "plafond_mensuel_credits": plafond_meshy(cfg),
                "renouvellement_jour": periode.jour_de(cfg),
                "alerte_pct": int(meshy.get("alerte_pct", 80)),
            },
            "claude": {
                "mode": mode(cfg, "claude"),
                "cle_api_definie": bool(claude.get("cle_api")),
                "cle_api_apercu": apercu_cle(claude.get("cle_api")),
                "modele": str(claude.get("modele", MODELES_CLAUDE[0])),
                "plafond_mensuel_usd": float(claude.get("plafond_mensuel_usd", 5.0)),
            },
            "comfyui": {
                "mode": mode(cfg, "comfyui"),
                "url": str(comfy.get("url", "http://127.0.0.1:8188")),
            },
            "itchio": {
                "mode": mode(cfg, "itchio"),
                "cle_api_definie": bool(itch.get("cle_api")),
                "cle_api_apercu": apercu_cle(itch.get("cle_api")),
                "compte": str(itch.get("compte", "") or ""),
                "canal": str(itch.get("canal", "assets") or "assets"),
            },
        },
        "outils": {
            "blender": {
                "chemin": str(outils.get("blender", {}).get("chemin", "") or ""),
            },
            "gltf_validator": {
                "chemin": str(outils.get("gltf_validator", {}).get("chemin", "") or "")
            },
            "butler": {"chemin": str(outils.get("butler", {}).get("chemin", "") or "")},
        },
        "bibliotheque": {
            "dossier": str(cfg.get("bibliotheque", {}).get("dossier", "assets")),
            "purge_rejets_jours": int(cfg.get("bibliotheque", {}).get("purge_rejets_jours", 30)),
        },
        "files": {
            **{f: int(cfg.get("files", {}).get(f, 1)) for f in FILES},
            "relances_max": relances_max(cfg),
        },
        "notifications": {
            "app": bool(cfg.get("notifications", {}).get("app", True)),
            "bureau": bool(cfg.get("notifications", {}).get("bureau", False)),
        },
    }


def empreinte_cle(cle: str | None) -> str:
    """Ce que la page de Réglages lit d'une clé d'API : son empreinte (la clé n'y est jamais lisible), vide sans clé."""
    cle = (cle or "").strip()
    return hashlib.sha256(cle.encode("utf-8")).hexdigest()[:16] if cle else ""


def lu(cfg: dict) -> dict[str, Any]:
    """Chaque réglage de la page, par son chemin pointé (`services.meshy.alerte_pct`), tel que l'écran le lit : ce que
    la page envoie avec « Enregistrer » pour dire ce qu'elle avait lu (api/services/reglages.py). Une clé d'API par
    son empreinte, `services.<service>.cle_api`."""
    plat: dict[str, Any] = {}

    def poser(chemin: str, valeur: Any) -> None:
        if isinstance(valeur, dict):
            for k, v in valeur.items():
                poser(f"{chemin}.{k}" if chemin else k, v)
        elif chemin.endswith(".cle_api_definie"):
            nom = chemin.split(".")[1]
            plat[f"services.{nom}.cle_api"] = empreinte_cle(service(cfg, nom).get("cle_api"))
        elif not chemin.endswith(".cle_api_apercu"):
            plat[chemin] = valeur

    poser("", vers_reglages(cfg))
    return plat


_ABSENT = object()


def appliquer_reglages(cfg: dict, reglages: dict) -> dict:
    """Reporte un PUT /api/reglages (déjà validé) dans la config.

    Pour chaque service, `cle_api` : chaîne non vide → remplace ; absente ou "" → inchangée ;
    None → effacée.
    """
    cfg = copy.deepcopy(cfg)
    services = cfg.setdefault("services", {})
    for nom, champs in reglages.get("services", {}).items():
        cible = services.setdefault(nom, {})
        for k, v in champs.items():
            if k == "cle_api":
                if v is None:
                    cible["cle_api"] = ""
                elif isinstance(v, str) and v.strip():
                    cible["cle_api"] = v.strip()
            elif k not in ("cle_api_definie", "cle_api_apercu"):
                cible[k] = v
    for outil, champs in reglages.get("outils", {}).items():
        if not isinstance(cfg.get(outil), dict):
            cfg[outil] = {}
        cfg[outil].update(champs)
    for section in ("bibliotheque", "files", "notifications"):
        if section in reglages:
            if not isinstance(cfg.get(section), dict):
                cfg[section] = {}
            cfg[section].update(reglages[section])
    return cfg
