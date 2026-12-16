"""Réglages : le dernier test de chaque outil et de chaque service, gardé par le serveur et daté.

Une pastille dit l'état de la valeur enregistrée : son test n'est le sien que s'il a porté sur cette valeur (le chemin
enregistré d'un outil ; pour un service, l'empreinte de ses réglages, jamais sa clé). Sans un tel test, elle dit
« Non testé » ; elle n'est jamais verte sans un test réussi de la valeur enregistrée.

- Blender et le vérificateur de fichiers, gratuits à tester, sont testés par l'app d'elle-même (`rafraichir`) : au
  démarrage du worker, à chaque enregistrement de Réglages, et à l'ouverture de Réglages quand leur dernier test a
  plus de 10 minutes. Un service n'est jamais testé sans clic sur « Tester ».
- « Tester » essaie ce qui est tapé (`essayer`), sans rien enregistrer. Le résultat n'est gardé que si ce qui est
  tapé est ce qui est enregistré : une clé tapée et pas enregistrée n'est écrite nulle part.
- Passer Meshy ou Claude en « Réel » (`verifier_passage_en_reel`) : « Enregistrer » n'est accepté qu'après un test
  réussi de cette clé en réel. Le succès d'un test en réel, tapé ou enregistré, est gardé avec l'empreinte de la clé et
  du mode (`<service>.reel`, jamais la clé lisible) ; sans lui, « Teste d'abord ta clé Meshy » sous l'interrupteur, et
  rien de la page n'est enregistré. Le retour en simulé ne demande rien. Avant, Réglages dit ce que coûte le service,
  d'après les tarifs de son adaptateur réel (`questions_du_reel`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
from datetime import datetime

from api import config as cfgmod
from api import db
from api.adapters import get_claude, get_comfyui, get_itchio, get_meshy
from api.adapters.meshy import MeshyReel
from api.resultat import resultat_test
from api.services import avis, brief, outils, refus
from api.services import lots as lots_svc

log = logging.getLogger("api.derniers_tests")
SERVICES = ("meshy", "claude", "comfyui", "itchio")
OUTILS = ("blender", "gltf_validator", "butler", "git_lfs")
# Gratuits à tester : l'app les teste d'elle-même.
TESTES_SEULS = ("blender", "gltf_validator")
# À l'ouverture de Réglages, un test plus vieux est refait.
PERIME_S = 600
NON_TESTE = "Non testé"
# Ce que « Tester » répond d'un chemin d'outil tapé et pas enregistré.
PAS_ICI = "Introuvable à cet endroit"
TROUVE_ICI = "Trouvé à cet endroit"
# Les réglages qu'éprouve le test de chaque service : en changer un remet sa pastille à « Non testé ».
_EPROUVE = {
    "meshy": ("cle_api",),
    "claude": ("cle_api", "modele"),
    "comfyui": ("url",),
    "itchio": ("cle_api", "compte"),
}
# Un seul test d'outil à la fois dans ce processus : deux écrans ouverts ensemble ne lancent pas Blender deux fois.
_verrou = threading.Lock()


def _chemin(cfg: dict, outil: str) -> str:
    return str((cfg.get(outil) or {}).get("chemin", "") or "")


def valeur(cfg: dict, nom: str) -> str:
    """Ce que le test de `nom` éprouve dans ces réglages : le chemin d'un outil, tel qu'il est écrit ; pour un
    service, une empreinte de ses réglages (la clé n'y est jamais lisible)."""
    if nom in TESTES_SEULS:
        return _chemin(cfg, nom)
    if nom == "git_lfs":
        return ""
    service = "itchio" if nom == "butler" else nom
    reglages = cfgmod.service(cfg, service)
    eprouve = {
        "mode": cfgmod.mode(cfg, service),
        **{k: reglages.get(k) for k in _EPROUVE[service]},
    }
    if service == "itchio":
        eprouve["butler"] = _chemin(cfg, "butler")
    brut = json.dumps(eprouve, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()[:16]


def tester(cfg: dict, nom: str) -> dict:
    """Le test de `nom` avec ces réglages. Il répond toujours : {ok, etat, message, details}."""
    try:
        if nom == "meshy":
            return get_meshy(cfg).tester_connexion()
        if nom == "claude":
            return get_claude(cfg).tester_connexion()
        if nom == "comfyui":
            return get_comfyui(cfg).tester_connexion()
        if nom in ("itchio", "butler"):
            return get_itchio(cfg).tester_butler()
        if nom == "blender":
            return outils.tester_blender(cfg)
        if nom == "gltf_validator":
            return outils.tester_gltf_validator(cfg)
        if nom == "git_lfs":
            return outils.tester_git_lfs()
    except Exception as e:  # noqa: BLE001 - un test répond toujours
        # Le test répond toujours, en français : le nom et le détail de l'erreur restent dans le journal de l'app.
        log.warning("test de %s impossible : %s: %s", nom, type(e).__name__, e)
        return resultat_test(False, "Erreur", "le test n'a pas pu se faire : une erreur inattendue")
    raise KeyError(nom)


# --- le test gardé ----------------------------------------------------------------------------------------------


def garder(conn: sqlite3.Connection, nom: str, valeur_testee: str, test: dict) -> None:
    """Le test de la valeur enregistrée de `nom`, daté de maintenant : il remplace le précédent."""
    ok = test.get("ok")
    conn.execute(
        """INSERT INTO derniers_tests(nom, valeur, ok, etat, message, details, teste_le)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(nom) DO UPDATE SET valeur = excluded.valeur, ok = excluded.ok, etat = excluded.etat,
               message = excluded.message, details = excluded.details, teste_le = excluded.teste_le""",
        (
            nom,
            valeur_testee,
            None if ok is None else int(bool(ok)),
            str(test.get("etat") or ""),
            str(test.get("message") or ""),
            json.dumps(test.get("details") or {}, ensure_ascii=False, default=str),
            db.maintenant(),
        ),
    )


def lire(conn: sqlite3.Connection, cfg: dict, nom: str) -> dict | None:
    """Le dernier test de la valeur enregistrée de `nom` ; None si elle n'a pas été testée (jamais, ou le dernier
    test portait sur une autre valeur)."""
    test = db.une(conn, "SELECT * FROM derniers_tests WHERE nom = ?", (nom,))
    if test is None or test["valeur"] != valeur(cfg, nom):
        return None
    return {
        "ok": None if test["ok"] is None else bool(test["ok"]),
        "etat": test["etat"],
        "message": test["message"],
        "details": json.loads(test["details"] or "{}"),
        "teste_le": test["teste_le"],
    }


def _instant(iso: str) -> datetime:
    """Une date de la base (ISO 8601 UTC), à l'horloge de la machine."""
    return datetime.fromisoformat(iso).astimezone()


def quand(teste_le: str) -> str:
    """« testé à 9 h 12 » : l'heure de la machine, sans zéro devant, les minutes sur deux chiffres. Un test d'un
    autre jour dit le jour : « testé le 9 déc. à 9 h 12 »."""
    t, maintenant = _instant(teste_le), _instant(db.maintenant())
    heure = f"{t.hour} h {t.minute:02d}"
    if t.date() == maintenant.date():
        return f"testé à {heure}"
    return f"testé le {lots_svc._date_courte(teste_le)} à {heure}"


def pastille(test: dict | None) -> dict:
    """La pastille de la valeur enregistrée : {etat, texte, ok, message, teste_le}. `etat` : le mot de son dernier
    test (« Trouvé », « Introuvable », « Connecté », « Erreur »…), « Non testé » sans test ; `texte` : ce mot et sa
    date (« Trouvé · testé à 9 h 12 »)."""
    if test is None:
        return {
            "etat": NON_TESTE,
            "texte": NON_TESTE,
            "ok": None,
            "message": "",
            "teste_le": None,
        }
    return {
        "etat": test["etat"],
        "texte": f"{test['etat']} · {quand(test['teste_le'])}",
        "ok": test["ok"],
        "message": test["message"],
        "teste_le": test["teste_le"],
    }


def pastilles(conn: sqlite3.Connection, cfg: dict, noms: tuple[str, ...]) -> dict:
    return {nom: pastille(lire(conn, cfg, nom)) for nom in noms}


def _perime(test: dict | None) -> bool:
    if test is None:
        return True
    age = _instant(db.maintenant()) - _instant(test["teste_le"])
    return age.total_seconds() > PERIME_S


def rafraichir(conn: sqlite3.Connection, cfg: dict, force: bool = False) -> None:
    """Blender et le vérificateur de fichiers testés par l'app d'elle-même, et leur test gardé. `force` : toujours
    (au démarrage, à l'enregistrement de Réglages) ; sinon seulement quand le chemin enregistré n'a pas de test, ou
    que son test a plus de 10 minutes (à l'ouverture de Réglages)."""
    with _verrou:
        for nom in TESTES_SEULS:
            if force or _perime(lire(conn, cfg, nom)):
                garder(conn, nom, valeur(cfg, nom), tester(cfg, nom))


# --- « Tester » : ce qui est tapé ---------------------------------------------------------------------------------


def _avec(cfg: dict, nom: str, tape: dict) -> dict:
    """Les réglages tels qu'ils seraient avec ce qui est tapé dans la carte de `nom` ; rien n'est enregistré. La
    carte d'itch.io porte aussi le chemin de butler (`butler`)."""
    if not tape or nom == "git_lfs":
        return cfg
    if nom not in SERVICES:
        return cfgmod.appliquer_reglages(cfg, {"outils": {nom: tape}})
    tape = dict(tape)
    butler = tape.pop("butler", None) if nom == "itchio" else None
    reglages: dict = {"services": {nom: tape}}
    if butler is not None:
        reglages["outils"] = {"butler": {"chemin": butler}}
    return cfgmod.appliquer_reglages(cfg, reglages)


def essayer(conn: sqlite3.Connection, cfg: dict, nom: str, tape: dict | None = None) -> dict:
    """« Tester » : éprouve ce qui est tapé dans la carte de `nom` (`tape` : son chemin, ou ses réglages de
    service), sans l'enregistrer. Le résultat dit `enregistre` : ce qui est tapé est ce qui est enregistré ; il est
    alors gardé, daté (`test` : la pastille). Sinon rien n'est gardé, et un chemin d'outil se dit « à cet endroit ».
    Le succès d'une clé de Meshy ou de Claude en réel est gardé à part, en empreinte : « Enregistrer » le demande pour
    passer en réel (`verifier_passage_en_reel`).
    """
    candidat = _avec(cfg, nom, tape or {})
    resultat = tester(candidat, nom)
    if nom in PASSAGE and cfgmod.mode(candidat, nom) == "reel" and resultat.get("ok"):
        garder(conn, f"{nom}.reel", _empreinte_reel(candidat, nom), resultat)
    if valeur(candidat, nom) == valeur(cfg, nom):
        garder(conn, nom, valeur(cfg, nom), resultat)
        return {
            **resultat,
            "enregistre": True,
            "test": pastille(lire(conn, cfg, nom)),
        }
    if nom in TESTES_SEULS and resultat.get("ok"):
        resultat = {**resultat, "etat": TROUVE_ICI}
    elif (
        nom in TESTES_SEULS
        and resultat.get("etat") == outils.INTROUVABLE
        and valeur(candidat, nom).strip()
    ):
        resultat = {**resultat, "etat": PAS_ICI}
    return {**resultat, "enregistre": False}


# --- passer en réel ---------------------------------------------------------------------------------------------

# Les services dont le réel se paie, et leur nom à l'écran.
PASSAGE = {"meshy": "Meshy", "claude": "Claude"}


def _empreinte_reel(cfg: dict, service: str) -> str:
    """La clé de ce service en mode réel, en empreinte : la clé n'y est jamais lisible."""
    cle = str(cfgmod.service(cfg, service).get("cle_api") or "")
    brut = json.dumps({"service": service, "mode": "reel", "cle_api": cle}, sort_keys=True)
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()[:16]


def verifier_passage_en_reel(conn: sqlite3.Connection, avant: dict, nouveau: dict) -> None:
    """« Enregistrer » avec Meshy ou Claude en « Réel » (`nouveau`, la config avec la page reportée) : accepté
    seulement après un test réussi de cette clé en réel ; sinon refusé sous l'interrupteur (« Teste d'abord ta clé
    Meshy »), et rien de la page n'est enregistré (`refus.Refus`). Déjà en réel avec la même clé (`avant`) : rien à
    prouver de nouveau. Le retour en simulé ne demande rien."""
    champs = {}
    for service, nom in PASSAGE.items():
        if cfgmod.mode(nouveau, service) != "reel":
            continue
        empreinte = _empreinte_reel(nouveau, service)
        if cfgmod.mode(avant, service) == "reel" and _empreinte_reel(avant, service) == empreinte:
            continue
        test = db.une(
            conn, "SELECT valeur, ok FROM derniers_tests WHERE nom = ?", (f"{service}.reel",)
        )
        if test is None or test["valeur"] != empreinte or not test["ok"]:
            champs[f"services.{service}.mode"] = f"Teste d'abord ta clé {nom}"
    if champs:
        raise refus.Refus(champs)


def questions_du_reel(conn: sqlite3.Connection, cfg: dict) -> dict[str, str]:
    """Ce que Réglages demande avant de passer un service en « Réel », d'après les tarifs de son adaptateur réel :
    pour Meshy « 3 crédits l'image, 30 l'objet » ; pour Claude, le prix au plus d'une liste et d'un avis, en dollars,
    et son plafond du mois."""

    def au_plus(usd: float | None) -> str:
        return avis.PRIX_INCONNU if usd is None else avis.au_plus(usd)

    plafond = float(cfgmod.service(cfg, "claude").get("plafond_mensuel_usd", 5.0) or 0)
    return {
        "meshy": (
            "Passer Meshy en réel : chaque commande se paie avec les crédits de ton compte Meshy, "
            f"{lots_svc.prix_texte(MeshyReel.credits_image)} l'image, {MeshyReel.credits_3d} l'objet."
        ),
        "claude": (
            "Passer l'API Claude en réel : chaque appel se paie, en dollars. "
            f"Une liste d'objets coûte {au_plus(brief.prix_au_plus_d_une_liste(conn, cfg))} ; "
            f"un avis de l'IA, {au_plus(avis.prix_au_plus_d_un_avis(cfg))} ; "
            f"ton plafond du mois est de {avis.dollars(plafond)}."
        ),
    }
