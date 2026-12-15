"""Avis de l'IA (onglet « Avis de l'IA » de la Validation) : d'après les 5 vues d'une fabrication, ce qui va, ce qui
cloche et s'il vaut mieux garder l'objet.

Il se demande objet par objet (« Demander l'avis de l'IA »), une fois par fabrication, sans relance automatique : une
tâche de la file `api` (`avis_ia`), une seule à la fois pour une fabrication ; en échec, l'écran dit pourquoi et
propose de réessayer. Un appel coupé (arrêt du worker, coupure) ne repart pas tout seul : la tâche reprise finit en
échec, et en réel, faute de réponse, son prix au plus compte dans la dépense, noté comme une estimation. De même pour
une requête partie sans réponse (délai dépassé, connexion perdue après l'envoi) ; arrêtée avant l'envoi (connexion
refusée), elle ne coûte rien. En simulé, l'avis est marqué « simulé » et ne coûte rien.

En réel, le bouton annonce un prix au plus, calculé sans réseau : chaque vue compte ceil(l / 28) × ceil(h / 28) jetons,
le texte est compté large (un jeton par 3 caractères), la réponse au plus long (`AVIS_MAX_TOKENS`), au tarif du modèle
réglé, arrondi au centime supérieur. Sans tarif connu pour ce modèle, pas de prix : la demande réelle est refusée. La
demande est refusée avant tout appel quand ce prix pourrait faire franchir le plafond mensuel, et vérifiée de nouveau
juste avant l'appel ; les avis déjà demandés y comptent pour leur prix au plus, gardé dans leur tâche, tant qu'ils
attendent ou tournent. Toute dépense réelle s'enregistre (type « avis »), même quand la réponse ne se lit pas.
"""

from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
from typing import Any, NoReturn

import httpx

from api import config as cfgmod
from api import db
from api.adapters import _commun
from api.adapters.claude import get_claude
from api.adapters.claude.base import AVIS_MAX_TOKENS, SCHEMA_AVIS, ReponseIllisible
from api.services import adresses, couts, evenements, fabrication, taches
from api.services import lots as lots_svc
from api.services.taches import TacheDefinitive
from pipeline import validate

TYPE_TACHE = "avis_ia"
BOUTON = "Demander l'avis de l'IA"
RELANCE = "Réessayer"
CONSEILS = {True: "Mieux vaut le garder", False: "Mieux vaut ne pas le garder"}
DEJA_LA = "L'avis de l'IA est déjà là pour cette fabrication"
COUPE = "l'appel à Claude a été coupé (l'app s'est arrêtée pendant l'appel)"
PIXELS_PAR_CASE = 28  # une image coûte ceil(largeur / 28) × ceil(hauteur / 28) jetons
# Une vue de la Validation (pipeline/rendu.py, TAILLE_PX) : 512 px de côté, 361 jetons.
TAILLE_VUE_PX = 512
JETONS_IMAGE_ILLISIBLE = (
    4784  # la plus grosse image qu'un modèle lit : le compte au plus d'une vue illisible
)
CARACTERES_PAR_JETON = 3  # le texte compté large


class AvisImpossible(RuntimeError):
    """L'avis ne se demande pas maintenant (409) : avis déjà là, vues manquantes, prix inconnu, plafond."""


class AvisIllisible(ValueError):
    """La réponse de Claude ne donne pas d'avis lisible (pas un objet, listes ou conseil absents)."""


# --- ce qui part à Claude --------------------------------------------------------------------------------------


def _images(essai: dict) -> list[Path]:
    """Les 5 vues de la fabrication, celles que la Validation montre."""
    rendus = fabrication.dossier_essai(essai) / "asset" / "rendus"
    return [rendus / f"{vue}.png" for vue in validate.VUES]


def _manquantes(images: list[Path]) -> list[str]:
    return [p.stem for p in images if not p.is_file()]


def _contexte(conn: sqlite3.Connection, essai: dict) -> str:
    """Le texte qui accompagne les 5 vues : l'objet, son style, et ce qu'on attend de Claude."""
    o = db.une(
        conn,
        "SELECT o.nom, o.type_objet, o.description, s.nom AS style FROM objets o "
        "JOIN lots l ON l.id = o.lot_id LEFT JOIN styles s ON s.id = l.style_id WHERE o.id = ?",
        (essai["objet_id"],),
    ) or {"nom": "", "type_objet": "", "description": "", "style": None}
    return _texte_du_contexte(o)


def _texte_du_contexte(o: dict) -> str:
    """Le texte qui accompagne les 5 vues, pour cet objet ({nom, type_objet, description, style})."""
    return (
        "Voici les 5 vues (face, dos, profil, trois quarts, dessus) d'un objet 3D fabriqué pour un jeu vidéo.\n"
        f"Objet : {o['nom']}"
        + (f" ({o['type_objet']})" if o["type_objet"] else "")
        + ".\n"
        + (f"Description : {o['description']}\n" if o["description"] else "")
        + (f"Style du projet : {o['style']}.\n" if o["style"] else "")
        + "Dis en français, en phrases courtes et concrètes, ce qui va et ce qui cloche, s'il vaut mieux garder "
        "l'objet tel quel, et une phrase qui résume. Ne juge que ce que tu vois sur les vues."
    )


# --- le prix au plus -------------------------------------------------------------------------------------------


def _jetons_image(chemin: Path) -> int:
    from PIL import Image

    try:
        with Image.open(chemin) as image:
            largeur, hauteur = image.size
    except (OSError, ValueError):
        return JETONS_IMAGE_ILLISIBLE
    return math.ceil(largeur / PIXELS_PAR_CASE) * math.ceil(hauteur / PIXELS_PAR_CASE)


def prix_au_plus(cfg: dict, modele: str, images: list[Path], contexte: str) -> float | None:
    """Ce que la demande d'avis peut coûter au plus, en dollars arrondis au centime supérieur ; None quand le modèle n'a
    pas de tarif connu (jamais un prix inventé)."""
    texte = contexte + json.dumps(SCHEMA_AVIS, ensure_ascii=False)
    entree = sum(_jetons_image(p) for p in images) + math.ceil(len(texte) / CARACTERES_PAR_JETON)
    usd = couts.usd_claude(cfg, modele, entree, AVIS_MAX_TOKENS)
    return None if usd is None else math.ceil(round(usd * 100, 6)) / 100


def prix_au_plus_d_un_avis(cfg: dict) -> float | None:
    """Ce qu'un avis peut coûter au plus en réel, sans vues sous la main (Réglages, avant de passer Claude en réel) :
    les 5 vues de la Validation, à leur taille (`TAILLE_VUE_PX`), et le texte qui les accompagne, la réponse au plus
    long, au tarif du modèle réglé ; None quand il n'a pas de tarif connu."""
    texte = _texte_du_contexte({"nom": "", "type_objet": "", "description": "", "style": None})
    texte += json.dumps(SCHEMA_AVIS, ensure_ascii=False)
    vue = math.ceil(TAILLE_VUE_PX / PIXELS_PAR_CASE) ** 2
    entree = len(validate.VUES) * vue + math.ceil(len(texte) / CARACTERES_PAR_JETON)
    modele = str(cfgmod.service(cfg, "claude").get("modele") or "")
    usd = couts.usd_claude(cfg, modele, entree, AVIS_MAX_TOKENS)
    return None if usd is None else math.ceil(round(usd * 100, 6)) / 100


def dollars(usd: float) -> str:
    """Un prix en dollars comme l'écran l'écrit : « 0,12 $ »."""
    return f"{usd:.2f}".replace(".", ",") + " $"


# Le prix d'un appel à Claude, tel qu'un bouton le dit après « · » : en simulé, rien n'est payé ; en réel, son prix au
# plus ; sans tarif connu pour le modèle, pas de prix inventé.
SIMULE_GRATUIT = "simulé, gratuit"
PRIX_INCONNU = "prix inconnu (tarif du modèle absent)"


def au_plus(usd: float) -> str:
    """« 0,12 $ au plus » : le prix au plus d'un appel réel à Claude."""
    return f"{dollars(usd)} au plus"


def _sans_tarif(modele: str) -> str:
    return (
        f"pas de tarif connu pour le modèle {modele} : renseigne-le dans config.local.yaml "
        "(services.claude.tarifs_usd_par_million) pour demander un avis réel"
    )


def prix_d_un_avis(conn: sqlite3.Connection, cfg: dict, essai_id: int) -> float | None:
    """Ce qu'une demande d'avis sur cette fabrication peut coûter au plus, en réel (`prix_au_plus`) ; None quand la
    fabrication n'est plus là ou que le modèle n'a pas de tarif connu."""
    essai = db.une(conn, "SELECT * FROM essais WHERE id = ?", (essai_id,))
    if essai is None:
        return None
    return prix_au_plus(cfg, get_claude(cfg).modele, _images(essai), _contexte(conn, essai))


def _prix_reel(cfg: dict, modele: str, images: list[Path], contexte: str) -> float:
    """Le prix au plus d'une demande réelle ; AvisImpossible sans tarif, ou quand il ferait franchir le plafond."""
    prix = prix_au_plus(cfg, modele, images, contexte)
    if prix is None:
        raise AvisImpossible(_sans_tarif(modele))
    return prix


# --- lecture ---------------------------------------------------------------------------------------------------


def _lu(avis_ia: str | None) -> dict | None:
    """L'avis prêt d'une fabrication (essais.avis_ia), ou None."""
    try:
        avis = json.loads(avis_ia or "null")
    except ValueError:
        return None
    if not isinstance(avis, dict) or not isinstance(avis.get("garder"), bool):
        return None
    return avis


def _tache(conn: sqlite3.Connection, tache_id: int | None) -> dict | None:
    if not tache_id:
        return None
    return db.une(conn, "SELECT id, etat, erreur FROM taches WHERE id = ?", (tache_id,))


def _active(tache: dict | None) -> bool:
    return tache is not None and tache["etat"] in ("en_attente", "en_cours")


def _raison(erreur: str | None) -> str:
    """L'erreur d'une tâche, sans le nom de l'exception devant."""
    texte = (erreur or "").strip()
    tete, _, reste = texte.partition(": ")
    if reste and tete.replace("_", "").isalnum() and tete[:1].isupper():
        return reste
    return texte or "la demande n'a pas abouti"


def vue(conn: sqlite3.Connection, cfg: dict | None, essai: dict) -> dict[str, Any]:
    """L'onglet « Avis de l'IA » d'une fabrication : etat (a_demander, en_cours, pret, echec), le bouton avec son prix
    (« Réessayer » après un échec, la raison dans `erreur`), et l'avis quand il est là (ce qui va, ce qui cloche, le
    conseil, ce qu'il a coûté). Sans bouton, `erreur` dit pourquoi l'avis ne se demande pas.
    """
    cfg = cfg if cfg is not None else cfgmod.charger()
    claude = get_claude(cfg)
    reel = claude.mode == "reel"
    base: dict[str, Any] = {
        "etat": "a_demander",
        "bouton": None,
        "simule": not reel,
        "va": [],
        "cloche": [],
        "conseil": None,
        "phrase": None,
        "prix": None,
        "erreur": None,
    }
    pret = _lu(essai.get("avis_ia"))
    if pret is not None:
        simule = bool(pret.get("simule"))
        usd = pret.get("usd")
        return {
            **base,
            "etat": "pret",
            "simule": simule,
            "va": [str(x) for x in pret.get("va") or []],
            "cloche": [str(x) for x in pret.get("cloche") or []],
            "conseil": CONSEILS[pret["garder"]],
            "phrase": str(pret.get("phrase") or "") or None,
            "prix": (
                SIMULE_GRATUIT
                if simule
                else (
                    "prix inconnu (tarif du modèle absent)"
                    if usd is None
                    else ("moins de 0,01 $" if 0 < usd < 0.005 else dollars(float(usd)))
                )
            ),
        }
    tache = _tache(conn, essai.get("avis_tache_id"))
    if _active(tache):
        return {**base, "etat": "en_cours"}
    # Après un échec, le même bouton se dit « Réessayer », avec le même prix : rien ne repart sans le geste.
    echec = tache is not None and tache["etat"] in ("echouee", "annulee")
    images = _images(essai)
    manquantes = _manquantes(images)
    prix_texte = None
    if manquantes:
        base["erreur"] = f"il manque des vues de l'objet : {', '.join(manquantes)}"
    elif not reel:
        prix_texte = SIMULE_GRATUIT
    else:
        prix = prix_au_plus(cfg, claude.modele, images, _contexte(conn, essai))
        if prix is None:
            base["erreur"] = _sans_tarif(claude.modele)
        else:
            prix_texte = au_plus(prix)
    if prix_texte:
        base["bouton"] = f"{RELANCE if echec else BOUTON} · {prix_texte}"
    if echec:
        base["etat"] = "echec"
        base["erreur"] = (
            "la demande a été annulée" if tache["etat"] == "annulee" else _raison(tache["erreur"])
        )
    return base


# --- demande (API) ---------------------------------------------------------------------------------------------


def _derniere_fabrication(conn: sqlite3.Connection, objet_id: int) -> dict | None:
    return db.une(
        conn,
        "SELECT * FROM essais WHERE objet_id = ? AND etat = 'pret' ORDER BY numero DESC LIMIT 1",
        (objet_id,),
    )


def demander(conn: sqlite3.Connection, cfg: dict, lot_id: int, objet_id: int) -> int:
    """« Demander l'avis de l'IA » sur la fabrication que la Validation montre : la tâche qui le demande, ou celle qui
    le demande déjà. AvisImpossible (409) : avis déjà là, vues manquantes, prix inconnu ou plafond franchi en réel.
    """
    lots_svc._ligne(conn, lot_id)
    objet = next((o for o in lots_svc.objets_du_lot(conn, lot_id) if o["id"] == objet_id), None)
    if objet is None:
        raise lots_svc.LotIntrouvable(f"objet {objet_id} introuvable dans le projet {lot_id}")
    essai = _derniere_fabrication(conn, objet_id)
    if essai is None or objet["etape"] not in ("revue", "garde", "rejete"):
        raise AvisImpossible(
            "cet objet n'a pas encore de fabrication prête : son avis se demande à la Validation"
        )
    images = _images(essai)
    manquantes = _manquantes(images)
    if manquantes:
        raise AvisImpossible(f"il manque des vues de l'objet : {', '.join(manquantes)}")
    claude = get_claude(cfg)
    # Une seule transaction (BEGIN IMMEDIATE) pour relire la fabrication, créer la tâche et la réserver : deux demandes
    # à la fois (deux onglets) ne lancent qu'un appel.
    with db.transaction(conn):
        e = db.une(
            conn,
            "SELECT avis_ia, avis_tache_id FROM essais WHERE id = ?",
            (essai["id"],),
        )
        if _lu(e["avis_ia"]) is not None:
            raise AvisImpossible(DEJA_LA)
        if _active(_tache(conn, e["avis_tache_id"])):
            return int(e["avis_tache_id"])
        params: dict[str, Any] = {"essai_id": essai["id"]}
        if claude.mode == "reel":
            prix = _prix_reel(cfg, claude.modele, images, _contexte(conn, essai))
            try:
                couts.verifier_plafond_claude(conn, cfg, prix)
            except couts.PlafondAtteint as err:
                raise AvisImpossible(str(err)) from err
            # Réservé sur le plafond tant que la tâche attend ou tourne (couts.reserve_claude).
            params["prix_au_plus"] = prix
        tache_id = taches.inserer_tache(
            conn,
            TYPE_TACHE,
            "api",
            params,
            lot_id=lot_id,
            objet_id=objet_id,
            essai_id=essai["id"],
            max_tentatives=1,  # « Réessayer » est à l'utilisateur, avec la raison de l'échec sous les yeux
            cfg=cfg,
        )
        conn.execute("UPDATE essais SET avis_tache_id = ? WHERE id = ?", (tache_id, essai["id"]))
    return tache_id


# --- exécution (worker) ----------------------------------------------------------------------------------------


def _valider(reponse: Any) -> dict:
    """L'avis lu dans la réponse de Claude ; AvisIllisible s'il ne se lit pas."""
    if not isinstance(reponse, dict):
        raise AvisIllisible("la réponse n'est pas un objet JSON")

    def points(cle: str) -> list[str]:
        valeur = reponse.get(cle)
        if not isinstance(valeur, list):
            raise AvisIllisible(f"« {cle} » n'est pas une liste")
        return [x.strip() for x in valeur if isinstance(x, str) and x.strip()]

    va, cloche = points("va"), points("cloche")
    if not isinstance(reponse.get("garder"), bool):
        raise AvisIllisible("« garder » n'est ni vrai ni faux")
    if not va and not cloche:
        raise AvisIllisible("ni ce qui va, ni ce qui cloche")
    return {
        "va": va,
        "cloche": cloche,
        "garder": reponse["garder"],
        "phrase": str(reponse.get("phrase") or "").strip(),
    }


def _noter_cout(
    conn: sqlite3.Connection,
    cfg: dict,
    usage: dict,
    *,
    simule: bool,
    essai: dict,
    lot_id: int | None,
    tache_id: int | None,
    lisible: bool,
) -> None:
    couts.enregistrer_claude(
        conn,
        cfg,
        "avis",
        usage,
        simule=simule,
        lot_id=lot_id,
        tache_id=tache_id,
        detail={
            "essai_id": essai["id"],
            "objet_id": essai["objet_id"],
            "lisible": lisible,
        },
    )


def _message(e: Exception) -> str:
    """Une erreur d'appel lisible (HTTP, réseau), sans jamais la clé ni nom d'erreur ; une erreur que l'app a écrite
    elle-même se lit telle quelle."""
    return _commun.erreur_http(e) if isinstance(e, httpx.HTTPError) else str(e)


# Un appel en vol se note dans la reprise de la tâche (`appel_parti`), qui survit à un arrêt du worker et à une coupure.


def _appel_parti(
    conn: sqlite3.Connection,
    tache_id: int | None,
    *,
    simule: bool,
    prix: float | None,
    modele: str,
) -> None:
    """Noté juste avant l'appel : si la tâche est reprise avant son retour, elle ne rappelle pas Claude."""
    if tache_id is not None:
        taches.noter_reprise(
            conn,
            tache_id,
            {
                "appel_parti": {
                    "le": db.maintenant(),
                    "simule": simule,
                    "prix_au_plus": prix,
                    "modele": modele,
                }
            },
        )


def _appel_revenu(conn: sqlite3.Connection, tache_id: int | None) -> None:
    """Dans la transaction qui note ce que l'appel a donné : il n'est plus en vol, et une relance à la main (File de
    tâches) redemandera l'avis. Une tâche que l'arrêt du worker a remise en attente pendant l'appel garde sa marque :
    reprise, elle finit en échec sans rappeler Claude."""
    if tache_id is not None and taches.lire_tache(conn, tache_id)["etat"] == "en_cours":
        taches.ecrire_reprise(conn, tache_id, {})


def _noter_estimation(
    conn: sqlite3.Connection,
    essai: dict,
    lot_id: int | None,
    tache_id: int | None,
    prix: float,
    modele: str | None,
) -> str:
    """Une requête partie dont rien n'est revenu : on ne sait pas si elle a été facturée, son prix au plus compte donc
    dans la dépense, noté comme une estimation (`detail.estimation`). Dans la transaction de l'appelant ; renvoie la fin
    de la raison que l'écran affiche.
    """
    couts.enregistrer(
        conn,
        "claude",
        "avis",
        simule=False,
        usd=float(prix),
        lot_id=lot_id,
        tache_id=tache_id,
        detail={
            "modele": modele,
            "estimation": True,
            "essai_id": essai["id"],
            "objet_id": essai["objet_id"],
        },
    )
    return f" ; faute de réponse, son prix au plus ({dollars(float(prix))}) compte dans la dépense du mois"


def _appel_coupe(
    conn: sqlite3.Connection,
    essai: dict,
    lot_id: int | None,
    tache_id: int,
    parti: dict,
) -> NoReturn:
    """La tâche est reprise (arrêt du worker, coupure) alors que son appel était parti : il ne repart pas tout seul, la
    tâche finit en échec et « Réessayer » est à l'utilisateur. Quand rien n'est revenu de l'appel, en réel, son prix au
    plus compte dans la dépense (`_noter_estimation`).
    """
    prix = parti.get("prix_au_plus")
    fin = ""
    with db.transaction(conn):
        revenu = db.une(
            conn,
            "SELECT 1 AS oui FROM couts WHERE tache_id = ? AND date >= ?",
            (tache_id, str(parti.get("le") or "")),
        )
        if not parti.get("simule") and prix is not None and revenu is None:
            fin = _noter_estimation(conn, essai, lot_id, tache_id, prix, parti.get("modele"))
        taches.ecrire_reprise(conn, tache_id, {})
    raise TacheDefinitive(COUPE + fin)


def executer(
    conn: sqlite3.Connection,
    claude,
    params: dict,
    tache_id: int | None = None,
    cfg: dict | None = None,
) -> dict:
    """Corps de la tâche `avis_ia` : les 5 vues partent à Claude (sous le plafond en réel), l'avis lu se garde sur la
    fabrication, et l'appel se note dans les coûts. Tout échec est définitif : « Réessayer » est à l'utilisateur. Reprise
    alors que son appel était parti, la tâche ne le refait pas (`_appel_coupe`).
    """
    cfg = cfg if cfg is not None else cfgmod.charger()
    essai = db.une(conn, "SELECT * FROM essais WHERE id = ?", (params["essai_id"],))
    if essai is None:
        raise TacheDefinitive("cette fabrication n'existe plus")
    if _lu(essai.get("avis_ia")) is not None:
        return {"essai_id": essai["id"], "deja_la": True}
    objet = db.une(conn, "SELECT id, nom, lot_id FROM objets WHERE id = ?", (essai["objet_id"],))
    lot_id = objet["lot_id"] if objet else None
    if tache_id is not None:
        parti = taches.lire_reprise(conn, tache_id).get("appel_parti")
        if parti:
            _appel_coupe(conn, essai, lot_id, tache_id, parti)
    images = _images(essai)
    manquantes = _manquantes(images)
    if manquantes:
        raise TacheDefinitive(f"il manque des vues de l'objet : {', '.join(manquantes)}")
    contexte = _contexte(conn, essai)
    simule = getattr(claude, "mode", "") != "reel"
    prix = None
    if not simule:
        # Revérifié juste avant l'appel : la dépense a pu bouger depuis la demande. Les autres avis demandés comptent
        # pour leur prix au plus, celui-ci pour le sien.
        try:
            prix = _prix_reel(cfg, claude.modele, images, contexte)
            couts.verifier_plafond_claude(conn, cfg, prix, sauf_tache_id=tache_id)
        except (AvisImpossible, couts.PlafondAtteint) as e:
            raise TacheDefinitive(str(e)) from e
    demande = str(getattr(claude, "modele", "") or "")
    _appel_parti(conn, tache_id, simule=simule, prix=prix, modele=demande)
    try:
        reponse, usage = claude.avis_rendus(images, contexte)
    except ReponseIllisible as e:
        with db.transaction(conn):
            _noter_cout(
                conn,
                cfg,
                e.usage,
                simule=simule,
                essai=essai,
                lot_id=lot_id,
                tache_id=tache_id,
                lisible=False,
            )
            _appel_revenu(conn, tache_id)
        raise TacheDefinitive(f"l'avis de l'IA ne se lit pas : {e}") from e
    # L'échec se dit à l'écran, sans relance automatique.
    except Exception as e:
        # Partie sans réponse (délai dépassé, connexion perdue après l'envoi), la requête a pu être traitée et facturée :
        # son prix au plus compte, comme pour un appel coupé. Arrêtée avant l'envoi, elle ne coûte rien.
        raison = None if simule or prix is None else _commun.sans_reponse(e, "Claude")
        with db.transaction(conn):
            fin = _noter_estimation(conn, essai, lot_id, tache_id, prix, demande) if raison else ""
            _appel_revenu(conn, tache_id)
        if raison:
            raise TacheDefinitive(raison + fin) from e
        raise TacheDefinitive(f"l'avis de l'IA n'a pas pu être demandé : {_message(e)}") from e
    try:
        lu = _valider(reponse)
    except AvisIllisible as e:
        with db.transaction(conn):
            _noter_cout(
                conn,
                cfg,
                usage,
                simule=simule,
                essai=essai,
                lot_id=lot_id,
                tache_id=tache_id,
                lisible=False,
            )
            _appel_revenu(conn, tache_id)
        raise TacheDefinitive(f"l'avis de l'IA ne se lit pas : {e}") from e
    modele = str(usage.get("modele") or getattr(claude, "modele", "") or "")
    usd = 0.0 if simule else couts.usd_appel_claude(cfg, usage)[0]
    with db.transaction(conn):
        _noter_cout(
            conn,
            cfg,
            usage,
            simule=simule,
            essai=essai,
            lot_id=lot_id,
            tache_id=tache_id,
            lisible=True,
        )
        _appel_revenu(conn, tache_id)
        conn.execute(
            "UPDATE essais SET avis_ia = ? WHERE id = ?",
            (
                json.dumps(
                    {**lu, "simule": simule, "usd": usd, "modele": modele},
                    ensure_ascii=False,
                ),
                essai["id"],
            ),
        )
        evenements.ecrire(
            conn,
            "avis_ia_pret",
            f"Avis de l'IA{' (simulé)' if simule else ''} : {objet['nom'] if objet else essai['id']}",
            CONSEILS[lu["garder"]],
            niveau="info",
            lien=(adresses.projet(lot_id, "revue", objet=essai["objet_id"]) if lot_id else None),
            lot_id=lot_id,
            objet_id=essai["objet_id"],
            tache_id=tache_id,
        )
    return {
        "essai_id": essai["id"],
        "simule": simule,
        "conseil": CONSEILS[lu["garder"]],
    }
