"""Suivi des coûts (A6) : une ligne par appel payant, dans la table `couts`.

- Meshy : les crédits de chaque tâche (images de planche, plus tard 3D) ; la jauge, elle, lit le solde de l'adaptateur.
- API Claude : les tokens de chaque appel, convertis en dollars avec les tarifs de la config
  (`services.claude.tarifs_usd_par_million`). Un appel simulé ne coûte rien et le dit (`simule = 1`).
- Le plafond mensuel Claude (Réglages) se compare à la dépense réelle du mois, plus ce que réservent les avis de l'IA
  déjà demandés (leur prix au plus, tant que leur tâche attend ou tourne).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime

from api import config as cfgmod
from api import db

# Tarifs de l'API Claude, en dollars par million de tokens (entrée, sortie), relevés sur la documentation
# d'Anthropic le 6 octobre 2026. Haiku 5.5 : ce tarif vaut jusqu'à 100 000 tokens d'entrée par requête.
# Modifiables dans config.local.yaml si Anthropic les change.
TARIFS_CLAUDE = {"claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}


class PlafondAtteint(RuntimeError):
    """La dépense réelle du mois a atteint le plafond réglé : aucun appel réel de plus ce mois-ci."""


def tarifs_claude(cfg: dict) -> dict[str, tuple[float, float]]:
    reglage = cfgmod.service(cfg, "claude").get("tarifs_usd_par_million") or {}
    tarifs = dict(TARIFS_CLAUDE)
    for modele, (entree, sortie) in reglage.items():
        tarifs[str(modele)] = (float(entree), float(sortie))
    return tarifs


def usd_claude(
    cfg: dict, modele: str, tokens_entree: int, tokens_sortie: int
) -> float | None:
    """Le prix d'un appel, ou None quand le modèle n'a pas de tarif connu (jamais un prix inventé)."""
    tarif = tarifs_claude(cfg).get(modele)
    if tarif is None:
        return None
    return round((tokens_entree * tarif[0] + tokens_sortie * tarif[1]) / 1_000_000, 6)


def usd_appel_claude(cfg: dict, usage: dict) -> tuple[float | None, str]:
    """Le prix d'un appel d'après son usage, et le modèle dont le tarif a servi. D'abord le modèle qui a répondu
    (`usage["modele"]`) ; sans tarif pour lui (un identifiant daté pour l'alias demandé), celui du modèle demandé, le
    modèle réglé. (None, modèle qui a répondu) quand ni l'un ni l'autre n'a de tarif : jamais un prix inventé.
    """
    demande = str(cfgmod.service(cfg, "claude").get("modele") or "")
    repondu = str(usage.get("modele") or demande)
    entree, sortie = int(usage.get("tokens_entree", 0)), int(
        usage.get("tokens_sortie", 0)
    )
    for modele in dict.fromkeys(m for m in (repondu, demande) if m):
        usd = usd_claude(cfg, modele, entree, sortie)
        if usd is not None:
            return usd, modele
    return None, repondu


def enregistrer(
    conn: sqlite3.Connection,
    service: str,
    type: str,
    *,
    simule: bool,
    credits: int = 0,
    usd: float = 0.0,
    tokens_entree: int = 0,
    tokens_sortie: int = 0,
    lot_id: int | None = None,
    tache_id: int | None = None,
    detail: dict | None = None,
) -> int:
    return db.inserer(
        conn,
        "couts",
        {
            "date": db.maintenant(),
            "service": service,
            "type": type,
            "tache_id": tache_id,
            "lot_id": lot_id,
            "credits": int(credits),
            "usd": 0.0 if simule else float(usd),
            "tokens_entree": int(tokens_entree),
            "tokens_sortie": int(tokens_sortie),
            "simule": 1 if simule else 0,
            "detail": json.dumps(detail or {}, ensure_ascii=False),
        },
    )


def enregistrer_claude(
    conn: sqlite3.Connection,
    cfg: dict,
    type: str,
    usage: dict,
    *,
    simule: bool,
    lot_id: int | None = None,
    tache_id: int | None = None,
    detail: dict | None = None,
) -> int:
    modele = str(
        usage.get("modele") or cfgmod.service(cfg, "claude").get("modele") or ""
    )
    entree, sortie = int(usage.get("tokens_entree", 0)), int(
        usage.get("tokens_sortie", 0)
    )
    usd, tarif = usd_appel_claude(cfg, usage)
    return enregistrer(
        conn,
        "claude",
        type,
        simule=simule,
        usd=usd or 0.0,
        tokens_entree=entree,
        tokens_sortie=sortie,
        lot_id=lot_id,
        tache_id=tache_id,
        detail={
            "modele": modele,
            "tarif_connu": usd is not None,
            # Le modèle qui a répondu n'a pas de tarif : celui du modèle demandé a servi.
            **({"tarif_de": tarif} if usd is not None and tarif != modele else {}),
            **(detail or {}),
        },
    )


def _debut_du_mois() -> str:
    d = datetime.now(UTC)
    return f"{d.year:04d}-{d.month:02d}-01T00:00:00Z"


def depense_claude_mois(conn: sqlite3.Connection) -> dict:
    """La dépense réelle du mois (appels simulés comptés à part, à 0 $)."""
    r = db.une(
        conn,
        """
        SELECT COALESCE(SUM(CASE WHEN simule = 0 THEN usd END), 0) AS usd,
               COUNT(CASE WHEN simule = 0 THEN 1 END) AS appels,
               COUNT(CASE WHEN simule = 0 AND type = 'brief' THEN 1 END) AS briefs,
               COUNT(CASE WHEN simule = 0 AND type = 'avis' THEN 1 END) AS avis,
               COUNT(CASE WHEN simule = 1 THEN 1 END) AS simules,
               COUNT(CASE WHEN simule = 0 AND detail LIKE '%"tarif_connu": false%' THEN 1 END) AS sans_tarif
          FROM couts WHERE service = 'claude' AND date >= ?""",
        (_debut_du_mois(),),
    )
    return {
        "usd": round(float(r["usd"]), 4),
        "appels": int(r["appels"]),
        "briefs": int(r["briefs"]),
        "avis": int(r["avis"]),
        "appels_simules": int(r["simules"]),
        "sans_tarif": int(r["sans_tarif"]),
    }


def reserve_claude(conn: sqlite3.Connection, sauf_tache_id: int | None = None) -> float:
    """Ce que les tâches en attente ou en cours réservent sur le plafond : le prix au plus qu'elles portent dans leurs
    paramètres (`prix_au_plus`, posé par la demande d'avis de l'IA), la tâche `sauf_tache_id` mise à part.
    """
    r = db.une(
        conn,
        """
        SELECT COALESCE(SUM(json_extract(params_json, '$.prix_au_plus')), 0) AS usd
          FROM taches WHERE etat IN ('en_attente', 'en_cours') AND id != ?""",
        (sauf_tache_id or 0,),
    )
    return round(float(r["usd"]), 4)


def verifier_plafond_claude(
    conn: sqlite3.Connection,
    cfg: dict,
    prevu_usd: float = 0.0,
    sauf_tache_id: int | None = None,
) -> None:
    """Lève PlafondAtteint avant un appel réel quand la dépense du mois atteint le plafond réglé, ou le dépasserait
    avec `prevu_usd`, le prix au plus de l'appel quand il se connaît d'avance (l'avis de l'IA). La dépense compte ce que
    réservent les avis déjà demandés (`reserve_claude`) ; la tâche qui vérifie (`sauf_tache_id`) n'y compte pas deux
    fois.
    """
    plafond = float(cfgmod.service(cfg, "claude").get("plafond_mensuel_usd", 0) or 0)
    if plafond <= 0:
        return
    depense = depense_claude_mois(conn)["usd"]
    reserve = reserve_claude(conn, sauf_tache_id)
    engage = depense + reserve
    if engage >= plafond or engage + prevu_usd > plafond:
        raise PlafondAtteint(
            f"plafond mensuel de l'API Claude atteint ({depense:.2f} $ sur {plafond:.2f} $"
            + (
                f", {reserve:.2f} $ réservés par les avis déjà demandés"
                if reserve > 0
                else ""
            )
            + (
                f", et cette demande peut coûter jusqu'à {prevu_usd:.2f} $"
                if prevu_usd > 0
                else ""
            )
            + ") : relève-le dans Réglages, ou attends le mois prochain"
        )


def credits_meshy_lot(conn: sqlite3.Connection, lot_id: int) -> dict:
    r = db.une(
        conn,
        """SELECT COALESCE(SUM(credits), 0) AS credits, COUNT(CASE WHEN simule = 1 THEN 1 END) AS simules,
                               COUNT(*) AS lignes
                          FROM couts WHERE service = 'meshy' AND lot_id = ?""",
        (lot_id,),
    )
    return {
        "credits": int(r["credits"]),
        "simule": int(r["lignes"]) > 0 and int(r["simules"]) == int(r["lignes"]),
    }


def credits_meshy_objet(conn: sqlite3.Connection, lot_id: int, objet_id: int) -> dict:
    """Ce que le projet a dépensé chez Meshy pour un objet, d'après les coûts enregistrés : les images de son Look
    (toutes ses séries) et chacune de ses fabrications (une commande que Meshy rate n'y est plus). `simule` : une part
    au moins de cette dépense vient de Meshy simulé."""
    r = db.une(
        conn,
        """SELECT COALESCE(SUM(credits), 0) AS credits,
                  COUNT(CASE WHEN simule = 1 AND credits > 0 THEN 1 END) AS simules
             FROM couts
            WHERE service = 'meshy' AND lot_id = ?
              AND CASE WHEN json_valid(detail) THEN json_extract(detail, '$.objet_id') END = ?""",
        (lot_id, objet_id),
    )
    return {"credits": int(r["credits"]), "simule": int(r["simules"]) > 0}
