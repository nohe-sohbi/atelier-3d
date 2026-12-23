"""Réglages : n'écrire que ce qui a changé sur la page, et dire un conflit avant d'écraser.

La page de Réglages porte ce qu'elle a lu (`lu`, chaque réglage par son chemin pointé, `config.lu`), et « Enregistrer »
l'envoie avec les réglages changés, ou avec la page entière. Un réglage envoyé avec la valeur lue n'a pas changé sur la
page : il n'est pas écrit, et ce qu'un autre appareil a enregistré entre-temps reste. Un réglage changé sur la page
alors qu'il a aussi bougé depuis sa lecture (un autre appareil, un autre onglet) est refusé (409), sous son champ :
« Changé sur un autre appareil à 10 h 12 : 90 % », et rien de la page n'est écrit. Sans `lu`, tout ce qui est envoyé
est écrit (une page envoyée entière, comme avant).

Chaque enregistrement note, dans le détail de son événement (`EVENEMENT`), les réglages qu'il a changés et l'appareil
qui l'a fait : l'heure d'un conflit vient de là. Vérifier et écrire se font sous un même verrou (`VERROU`) : deux
« Enregistrer » ensemble ne s'écrasent pas.
"""

from __future__ import annotations

import sqlite3
import threading
from typing import Any

from api import config as cfgmod
from api import db
from api.services import evenements, refus
from api.services import lots as lots_svc

EVENEMENT = "reglages_enregistres"
CHANGE_AILLEURS = "Changé sur un autre appareil"
# Un changement dont l'heure n'est pas notée (le fichier des réglages retouché à la main) : sa valeur seule.
CHANGE_DEPUIS = "Changé depuis l'ouverture de la page"
# « Enregistrer » vérifie et écrit sous ce verrou : l'API est un seul processus.
VERROU = threading.Lock()
# Ce que l'écran montre d'un choix, pour dire la valeur de l'autre changement.
CHOIX = {
    "mode": {"simule": "Simulé", "reel": "Réel"},
    "modele": {"claude-sonnet-5-5": "Sonnet 5.5", "claude-haiku-5-5": "Haiku 5.5"},
}


def aplatir(page: dict, prefixe: str = "") -> dict[str, Any]:
    """Les réglages d'une page envoyée, par leur chemin pointé."""
    plat: dict[str, Any] = {}
    for cle, valeur in page.items():
        chemin = f"{prefixe}.{cle}" if prefixe else cle
        if isinstance(valeur, dict):
            plat.update(aplatir(valeur, chemin))
        else:
            plat[chemin] = valeur
    return plat


def _poser(page: dict, chemin: str, valeur: Any) -> None:
    *sections, champ = chemin.split(".")
    for cle in sections:
        page = page.setdefault(cle, {})
    page[champ] = valeur


def _vu(chemin: str, valeur: Any) -> Any:
    """La valeur envoyée, comme la page la lit : une clé d'API par son empreinte (None l'efface)."""
    return cfgmod.empreinte_cle(valeur) if chemin.endswith(".cle_api") else valeur


def texte(chemin: str, valeur: Any, cfg: dict) -> str:
    """La valeur d'un réglage comme l'écran la dit : « 90 % », « Ne pas prévenir », « Réel », « 2 000 »."""
    champ = chemin.rsplit(".", 1)[-1]
    if champ == "cle_api":
        service = chemin.split(".")[1]
        return cfgmod.apercu_cle(cfgmod.service(cfg, service).get("cle_api")) or "aucune clé"
    if champ == "alerte_pct":
        return "Ne pas prévenir" if not valeur else f"{valeur} %"
    if champ in CHOIX:
        return CHOIX[champ].get(valeur, str(valeur))
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    if isinstance(valeur, int | float):
        nombre = refus.nombre(valeur)
        return f"{nombre} $" if champ == "plafond_mensuel_usd" else nombre
    return str(valeur) if valeur else "vide"


def change_le(conn: sqlite3.Connection, chemin: str) -> str | None:
    """L'heure du dernier enregistrement qui a changé ce réglage, d'après le journal ; None s'il n'y en a pas."""
    r = db.une(
        conn,
        """SELECT date FROM evenements WHERE type = ? AND detail IS NOT NULL AND json_valid(detail)
               AND EXISTS (SELECT 1 FROM json_each(evenements.detail, '$.champs') WHERE value = ?)
           ORDER BY id DESC LIMIT 1""",
        (EVENEMENT, chemin),
    )
    return r["date"] if r else None


def conflit(conn: sqlite3.Connection, chemin: str, cfg: dict) -> str:
    """Ce que dit, sous son champ, un réglage changé des deux côtés : « Changé sur un autre appareil à 10 h 12 :
    90 % »."""
    valeur = texte(chemin, cfgmod.lu(cfg).get(chemin), cfg)
    quand = change_le(conn, chemin)
    if quand is None:
        return f"{CHANGE_DEPUIS} : {valeur}"
    return f"{CHANGE_AILLEURS} {lots_svc.a_l_heure(quand)} : {valeur}"


def a_ecrire(conn: sqlite3.Connection, cfg: dict, envoye: dict, lu: dict | None) -> dict:
    """Ce qu'« Enregistrer » écrit de la page envoyée (`envoye`, ses sections telles que le modèle les a lues) : sans
    `lu`, tout ; avec, les seuls réglages changés sur la page. Un réglage changé sur la page qui a aussi bougé depuis
    sa lecture est refusé sous son champ (`refus.Refus`, 409), et rien n'est écrit. Une clé d'API vide n'a pas été
    tapée : elle ne change rien ; tapée ou effacée (None), elle change toujours."""
    if lu is None:
        return envoye
    actuel = cfgmod.lu(cfg)
    page: dict = {}
    conflits: dict[str, str] = {}
    for chemin, valeur in aplatir(envoye).items():
        cle = chemin.endswith(".cle_api")
        if cle and valeur == "":
            continue
        vu = _vu(chemin, valeur)
        # Une clé tapée ou effacée est toujours un changement de la page : elle n'y est jamais lisible.
        if not cle and chemin in lu and vu == lu[chemin]:
            continue
        if (
            chemin in lu
            and chemin in actuel
            and actuel[chemin] != lu[chemin]
            and actuel[chemin] != vu
        ):
            conflits[chemin] = conflit(conn, chemin, cfg)
            continue
        _poser(page, chemin, valeur)
    if conflits:
        erreur = (
            None
            if len(conflits) == 1
            else f"{len(conflits)} réglages ont changé sur un autre appareil : chacun le dit sous son champ"
        )
        raise refus.Refus(conflits, erreur, code=409)
    return page


def noter(conn: sqlite3.Connection, avant: dict, apres: dict, appareil: dict | None) -> list[str]:
    """Le journal de l'enregistrement : les réglages qu'il a changés (leurs chemins, jamais une clé) et l'appareil qui
    l'a fait (None : l'ordinateur). Renvoie ces chemins."""
    lu_avant, lu_apres = cfgmod.lu(avant), cfgmod.lu(apres)
    changes = sorted(c for c, v in lu_apres.items() if lu_avant.get(c) != v)
    evenements.ecrire(
        conn,
        EVENEMENT,
        "Réglages enregistrés",
        niveau="debug",
        detail={"champs": changes, "appareil": None if appareil is None else appareil["id"]},
    )
    return changes
