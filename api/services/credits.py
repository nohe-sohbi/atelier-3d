"""Solde Meshy : une seule source de vérité, l'adaptateur.

En mode réel il lit GET /openapi/v1/balance ; en mode simulé l'état local du simulateur.
Si Meshy est injoignable, on renvoie None et on écrit un événement (au plus un toutes les 10 min) :
l'interface affiche alors « solde non lu », jamais un chiffre inventé.
Quand la part utilisée atteint le seuil réglé (80 % ou 90 %), une notification « crédits » s'écrit, une fois par
période de renouvellement (api/periode.py) et par mode : une alerte reçue en simulé n'empêche pas celle du réel.
"""

from __future__ import annotations

import sqlite3
import time

from api import config as cfgmod
from api import periode
from api.adapters import get_meshy
from api.services import evenements, taches

MESHY_INJOIGNABLE = "meshy_injoignable"
DUREE_CACHE_S = 60.0
_cache: dict = {"cle": None, "lu_a": 0.0, "solde": None}


def oublier_cache() -> None:
    _cache.update({"cle": None, "lu_a": 0.0, "solde": None})


def solde_meshy(conn: sqlite3.Connection, cfg: dict) -> dict | None:
    """{"restants", "total", "utilises", "mode", "texte"} ou None si le solde n'a pas pu être lu.

    En mode réel, le solde est gardé une minute (le menu et Réglages le lisent à chaque ouverture), sauf quand
    une dépense Meshy vient d'être notée : il est alors relu.
    """
    mode = cfgmod.mode(cfg, "meshy")
    meshy = cfgmod.service(cfg, "meshy")
    # La dernière dépense Meshy notée fait partie de la clé : dès qu'une dépense part (le worker la note dans la
    # base), le solde gardé ne vaut plus et le compteur la suit, sans attendre la minute.
    depense = conn.execute(
        "SELECT COALESCE(MAX(id), 0) AS n FROM couts WHERE service = 'meshy'"
    ).fetchone()["n"]
    cle = (
        mode,
        cfgmod.apercu_cle(meshy.get("cle_api")),
        meshy.get("credits_mensuels"),
        depense,
    )
    if (
        mode == "reel"
        and _cache["cle"] == cle
        and time.monotonic() - _cache["lu_a"] < DUREE_CACHE_S
    ):
        s = _cache["solde"]
    else:
        try:
            s = get_meshy(cfg).solde()
        except Exception as e:  # noqa: BLE001
            # l'écran ne doit pas tomber si Meshy est injoignable
            if not evenements.recent_existe(conn, MESHY_INJOIGNABLE, minutes=10):
                evenements.ecrire(
                    conn,
                    MESHY_INJOIGNABLE,
                    "Solde Meshy non lu",
                    taches.en_clair(f"{type(e).__name__}: {e}"[:300]),
                    niveau="alerte",
                )
            return None
        _cache.update({"cle": cle, "lu_a": time.monotonic(), "solde": s})
    total = int(s.get("total") or 0)
    restants = int(s.get("restants") or 0)
    mode = cfgmod.mode(cfg, "meshy")
    solde = {
        "restants": restants,
        "total": total,
        "utilises": max(0, total - restants),
        "mode": mode,
        # Le compteur, en toutes lettres : en simulé, il le dit (« 988 crédits (simulé) »).
        "texte": texte_solde(restants, mode),
    }
    _alerter_si_besoin(conn, cfg, solde)
    return solde


def texte_solde(restants: int, mode: str) -> str:
    """« 988 crédits », et « 988 crédits (simulé) » quand Meshy est simulé : rien n'est payé, et l'écran le dit."""
    # Les milliers séparés par une espace fine insécable, comme l'écran écrit ses nombres.
    nombre = f"{restants:,}".replace(",", "\u202f")
    texte = f"{nombre} crédit{'s' if restants > 1 else ''}"
    return f"{texte} (simulé)" if mode == "simule" else texte


def _alerter_si_besoin(conn: sqlite3.Connection, cfg: dict, solde: dict) -> None:
    """Notification « crédits » quand la part utilisée atteint le seuil de Réglages ; une seule par période de
    renouvellement et par mode. Le mode se lit dans le détail de l'alerte, jamais dans son titre : une alerte d'une
    autre période, de l'autre mode, ou d'avant (sans détail) n'empêche pas la nouvelle."""
    seuil = int(cfgmod.service(cfg, "meshy").get("alerte_pct", 80) or 0)
    if seuil <= 0 or solde["total"] <= 0:
        return
    pct = 100 * solde["utilises"] / solde["total"]
    if pct < seuil:
        return
    jour = periode.jour_de(cfg)
    if conn.execute(
        "SELECT 1 FROM evenements WHERE type = ? AND date >= ? AND json_valid(detail) "
        "AND json_extract(detail, '$.mode') = ?",
        (evenements.CREDITS_ALERTE, periode.debut_iso(jour), solde["mode"]),
    ).fetchone():
        return
    simule = " (simulé)" if solde["mode"] == "simule" else ""
    evenements.ecrire(
        conn,
        evenements.CREDITS_ALERTE,
        f"Crédits Meshy à {round(pct)} %{simule}",
        f"{solde['restants']} crédits restants sur {solde['total']} ce mois-ci.",
        niveau="alerte",
        lien="/reglages",
        detail={"mode": solde["mode"], "periode": periode.debut(jour).isoformat()},
    )
    conn.commit()
