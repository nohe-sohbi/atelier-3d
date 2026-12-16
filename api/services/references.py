"""Références (étape 6, B4) : pour chaque objet du lot, des propositions à choisir avant la fabrication.

- Objet IA, ou pièce IA d'un objet mixte (correction 2) : 4 images Meshy dans le style du lot. La consigne est écrite
  par l'app (gabarit du style + description de l'objet) ; l'utilisateur peut la réécrire. Les images sont guidées par
  la planche du style, ou par une image que l'utilisateur a donnée (« 4 images d'après celle-ci »).
- Objet code : 4 variantes de réglages du générateur, rendues par Blender, gratuites (correction 1).
- L'utilisateur peut aussi donner sa propre image et la choisir telle quelle.

Les propositions arrivent au « Générer les références » du Brief ; « 4 autres » en redemande une série. Le choix sert
d'entrée à la fabrication : « Lancer la génération 3D » fabrique les objets code avec la variante choisie et met les
envoie l'image des objets IA à Meshy, puis la même chaîne. Un objet sans référence au lancement est mis de côté.
"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from api import chemins, db
from api import config as cfgmod
from api.adapters import get_meshy
from api.adapters.meshy.base import IMAGES_REFERENCE_PAR_OBJET
from api.services import (
    adresses,
    couts,
    echecs,
    evenements,
    fabrication,
    facons,
    generateurs_registre,
    images_meshy,
    plafond,
    refus,
    taches,
)
from api.services import lots as lots_svc
from api.services import styles as styles_svc
from api.services.routage import VOIES_SANS_FABRICATION
from api.services.taches import TacheDefinitive

TYPE_IMAGES = "references_images"
TYPE_VARIANTES = "references_variantes"
PAR_SERIE = IMAGES_REFERENCE_PAR_OBJET  # 4 propositions par série
# Ce que le Look dit du prix des images quand Meshy est simulé.
CREDITS_SIMULES = "Rien n'est payé : le compteur simulé baisse comme en réel"
MAX_MODELES_STYLE = (
    4  # images de la planche envoyées à Meshy avec la consigne (limite de l'API : 5 en tout)
)
MAX_CONSIGNE = 1000
MAX_IMAGE_OCTETS = 20 * 1024 * 1024  # limite de Meshy pour une image
MIN_IMAGE_PX = images_meshy.MIN_IMAGE_PX
TAILLE_APERCU_PX = 384
# Deux aperçus sont « la même image » quand moins de 0,4 % de leurs pixels changent nettement (réglage invisible : la
# profondeur des cannelures d'une colonne lisse). Mesuré : 0 à 0,33 % pour ces cas, 0,53 % pour un chapiteau en moins.
IDENTIQUE = 0.004
EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp")
_FICHIER = re.compile(r"^[A-Za-z0-9._-]+$")
# Les looks de chaque façon de fabriquer : les images d'un objet fait par IA (celles de Meshy, celles que tu as
# données), les versions que Blender dessine pour un objet fait par script. Un objet qui a changé de façon garde les
# looks de l'autre (rien n'est effacé), mais ils ne lui servent plus : le Look ne les propose pas, et ils ne se
# choisissent pas (`AUTRE_FACON`).
LOOKS_DE = {"images": ("image", "perso"), "variantes": ("variante",)}
# Les propositions d'une série, par genre de look : les images de Meshy, les versions de Blender (une image donnée par
# l'utilisateur, « perso », n'est d'aucune série).
SORTE_DE_SERIE = {"images": "image", "variantes": "variante"}
COTES = ("largeur", "profondeur", "hauteur")
AUTRE_FACON = {
    "images": (
        "cette version date de quand il était fait par script : il est fait par IA maintenant, choisis l'une de "
        "ses images"
    ),
    "variantes": (
        "cette image date de quand il était fait par IA : il est fait par script maintenant, choisis l'une de ses "
        "versions"
    ),
}


# Ce qui empêche de changer le look d'un objet, en mots de l'écran.
DEJA_LANCE = "déjà lancé : son look ne change plus"
PAR_SES_VERSIONS = "un objet fait par script se règle par ses versions, pas par une image"


class ReferenceImpossible(RuntimeError):
    """L'action ne peut pas se faire maintenant (objet déjà lancé, déjà en préparation, sans référence…)."""


# --- objets et dossiers ------------------------------------------------------------------------------------


def genre_de(o: dict) -> str | None:
    """« images » (voie IA ou mixte), « variantes » (voie code), ou None : pas de référence à choisir."""
    if o["retire"] or o["voie"] in VOIES_SANS_FABRICATION:
        return None
    return {"ia": "images", "mixte": "images", "code": "variantes"}.get(o["voie"])


def taille_de(o: dict) -> dict | None:
    """La taille de l'objet, ses trois côtés en mètres ; None sans taille."""
    d = o.get("dimensions")
    if not isinstance(d, dict) or any(d.get(k) is None for k in COTES):
        return None
    return {k: float(d[k]) for k in COTES}


def meme_taille(a: dict | None, b: dict | None) -> bool:
    return (
        isinstance(a, dict)
        and isinstance(b, dict)
        and all(abs(float(a.get(k) or 0) - float(b.get(k) or 0)) < 1e-9 for k in COTES)
    )


# L'état du travail d'une série : en vol (il se dessine encore), arrêtée (en échec, ou annulé).
EN_VOL = ("en_attente", "en_cours")
ARRETEE = ("echouee", "annulee")


def _travaux_du_look(conn: sqlite3.Connection, objet_id: int, genre: str) -> list[dict]:
    """Les travaux des séries de ce genre de look (« images », « variantes ») pour l'objet, de la série la plus récente
    (son numéro : une série rangée sous un numéro neuf est la plus récente) à la plus ancienne : une série se lit par
    son travail (sa taille notée, son état, ce qu'il a reçu), qu'elle ait des
    propositions ou non (une série arrêtée n'en a pas : son rangement attend la série entière)."""
    return [
        taches._charger(r)
        for r in db.toutes(
            conn,
            "SELECT * FROM taches WHERE objet_id = ? AND type = ? "
            "ORDER BY CAST(json_extract(params_json, '$.serie') AS INTEGER) DESC, id DESC",
            (objet_id, TYPE_IMAGES if genre == "images" else TYPE_VARIANTES),
        )
    ]


def _a_sa_taille(taille_notee: dict | None, o: dict) -> bool:
    """Une série (son travail) faite à la taille d'aujourd'hui de l'objet `o` : la taille notée à sa demande est la
    sienne. Une série d'avant cette version, sans taille notée, compte comme faite à sa taille tant que celle-ci n'a
    jamais été changée à la main (avant cette version, aucun geste ne la changeait) ; changée à la main, elle ne compte
    plus à aucune taille."""
    if taille_notee is None:
        return lots_svc.taille_a_la_main(o) is None
    return meme_taille(taille_notee, taille_de(o))


def tailles_des_series(conn: sqlite3.Connection, objet_id: int, genre: str) -> list[dict]:
    """Les tailles notées des séries de ce genre que l'objet a reçues ou arrêtées (pas celles en vol), chacune une
    fois, de la plus récente à la plus ancienne (une série d'avant, sans taille notée, n'en donne pas).
    """
    tailles: list[dict] = []
    for t in _travaux_du_look(conn, objet_id, genre):
        taille = t["params"].get("taille")
        if t["etat"] in EN_VOL or not isinstance(taille, dict):
            continue
        if not any(meme_taille(taille, autre) for autre in tailles):
            tailles.append({k: float(taille[k]) for k in COTES})
    return tailles


def serie_a_sa_taille(conn: sqlite3.Connection, o: dict, genre: str) -> dict | None:
    """La seule règle de ce qu'un objet a comme looks à une façon (`genre` : « images » par IA, « variantes » par
    script) et à sa taille d'aujourd'hui, pour le Look (`objet_vue`), sa ligne (`objets.ligne`, ses tailles retrouvées)
    et le changement (`objets.changer`) : ce qui est montré est ce qui revient.

    La série qui revient est la plus récente de cette façon faite à cette taille (`_a_sa_taille`) qui soit reçue en
    entier, ou arrêtée (son travail en échec, ou annulé) avec ce qu'elle a déjà reçu et payé. Une série en vol ne revient
    jamais (tout changement est refusé pendant son vol). Revenir à elle ne paie rien, et le Look montre ce qu'il
    montrait quand elle était la dernière : les images de la plus récente série reçue en entier à cette taille (les
    siennes, quand elle l'est), et, arrêtée, son « Réessayer » au prix de ce qui manque, qui ne commande que cela.

    {"tache" : son travail, "serie" : son numéro, "arretee", "recues" : ce qu'elle a reçu et payé, "montree" : la série
    dont le Look montre les images (0 : aucune)} ; None quand rien de cette façon n'a été fait à cette taille : une
    série nouvelle se demande, au prix dit. `o` peut être l'objet tel qu'il serait après un changement.
    """
    revient = None
    montree = 0
    for t in _travaux_du_look(conn, o["id"], genre):
        if t["etat"] in EN_VOL or not _a_sa_taille(t["params"].get("taille"), o):
            continue
        revient = revient or t
        if t["etat"] == "terminee":
            montree = int(t["params"].get("serie") or 0)
            break
    if revient is None:
        return None
    serie = int(revient["params"].get("serie") or 0)
    arretee = revient["etat"] != "terminee"
    if arretee:
        # Ce qu'elle a déjà reçu : les images commandées à Meshy et pas ratées, notées avec son travail.
        recues = (
            len(taches.lire_reprise(conn, revient["id"]).get("meshy") or {})
            if genre == "images"
            else 0
        )
    else:
        recues = int(
            db.une(
                conn,
                "SELECT COUNT(*) AS n FROM propositions WHERE objet_id = ? AND serie = ?",
                (o["id"], serie),
            )["n"]
        )
    return {
        "tache": revient,
        "serie": serie,
        "arretee": arretee,
        "recues": recues,
        "montree": montree,
    }


def aide_du_retour(conn: sqlite3.Connection, retour: dict, genre: str, ou: str = "") -> str:
    """Ce que dit le bouton qui fait revenir une série (`serie_a_sa_taille`), avant le clic : « Ses 4 images, déjà
    payées, reviennent. », ou, arrêtée, « Sa série reprend où elle s'était arrêtée : « Réessayer · 3 crédits »
    commandera l'image qui manque. ». `ou` : « à cette taille », pour la fenêtre de la taille."""
    lieu = f" {ou}" if ou else ""
    if not retour["arretee"]:
        if genre == "images":
            return f"Ses {retour['recues']} images{lieu}, déjà payées, reviennent."
        return f"Ses {retour['recues']} versions{lieu} reviennent."
    relancer = _erreur_de(conn, retour["tache"])["relancer"]
    if genre == "images":
        manquent = images_meshy.a_recommander(conn, retour["tache"], PAR_SERIE)
        if manquent == 0:
            # Rien ne manque : ses images, déjà payées, se récupèrent sans rien commander.
            return (
                f"Ses {retour['recues']} images{lieu}, déjà payées, reviennent sans rien commander : "
                f"« {relancer} » les range."
            )
        commande = (
            f"ses {PAR_SERIE} images"
            if manquent == PAR_SERIE
            else "l'image qui manque" if manquent == 1 else f"les {manquent} images qui manquent"
        )
        suite = f"commandera {commande}"
    else:
        suite = f"redessinera ses {PAR_SERIE} versions"
    return f"Sa série{lieu} reprend où elle s'était arrêtée : « {relancer} » {suite}."


def _objet(conn: sqlite3.Connection, lot_id: int, objet_id: int) -> dict:
    o = next((x for x in lots_svc.objets_du_lot(conn, lot_id) if x["id"] == objet_id), None)
    if o is None:
        raise lots_svc.LotIntrouvable(f"objet {objet_id} introuvable dans le projet {lot_id}")
    return o


def dossier_references(lot_id: int, objet_id: int) -> Path:
    return chemins.dossier_lots() / str(lot_id) / str(objet_id) / "references"


def _style_du_lot(conn: sqlite3.Connection, lot: dict):
    r = (
        db.une(conn, "SELECT id, code FROM styles WHERE id = ?", (lot["style_id"],))
        if lot["style_id"]
        else None
    )
    if r is None:
        raise ReferenceImpossible("le projet n'a pas de style : choisis-en un à l'étape Objets")
    return r, styles_svc.charger_style(r["code"])


def _piece_ia(o: dict) -> dict | None:
    return (
        next((p for p in o["pieces"] if p["voie"] == "ia"), None) if o["voie"] == "mixte" else None
    )


def _tache_active(conn: sqlite3.Connection, objet_id: int) -> dict | None:
    r = db.une(
        conn,
        "SELECT * FROM taches WHERE objet_id = ? AND type IN (?, ?) AND etat IN ('en_attente', 'en_cours') "
        "ORDER BY id DESC LIMIT 1",
        (objet_id, TYPE_IMAGES, TYPE_VARIANTES),
    )
    return taches._charger(r) if r else None


# --- consigne ----------------------------------------------------------------------------------------------


def consigne_par_defaut(style, o: dict) -> str:
    """Le gabarit du style (prop ou archi) rempli avec l'objet (ou sa pièce IA) et sa description ; avec ses
    proportions quand sa taille est donnée à la main (`lots.taille_a_la_main`), pour que ses images la suivent.
    """
    gabarits = style.prompts_reference
    gabarit = gabarits.get("archi" if o["categorie"] == "module_archi" else "prop") or next(
        iter(gabarits.values()), "{objet}, couleurs {palette}"
    )
    piece = _piece_ia(o)
    sujet = f"{piece['nom']} ({o['nom']})" if piece else o["nom"]
    if o["description"]:
        sujet = f"{sujet} : {o['description'].rstrip('.')}"
    taille = lots_svc.taille_a_la_main(o)
    if taille:
        cotes = " × ".join(refus.nombre(round(x, 3)) for x in taille)
        sujet = f"{sujet}, proportions {cotes} m (largeur × profondeur × hauteur)"
    palette = ", ".join(nom.replace("_", " ") for nom in style.palette)
    return gabarit.replace("{objet}", sujet).replace("{palette}", palette)


def consigne(style, o: dict) -> str:
    return o["consigne"] or consigne_par_defaut(style, o)


def modifier_consigne(
    conn: sqlite3.Connection, lot_id: int, objet_id: int, texte: str | None
) -> dict:
    """Ta consigne pour les prochaines images de cet objet ; vide : celle de l'app revient."""
    o = _objet(conn, lot_id, objet_id)
    if genre_de(o) != "images":
        raise ReferenceImpossible("seuls les objets faits par IA ont une consigne d'image")
    texte = " ".join((texte or "").split())
    if len(texte) > MAX_CONSIGNE:
        raise refus.Refus(
            {
                "consigne": f"{refus.nombre(MAX_CONSIGNE)} caractères au plus "
                f"({refus.nombre(len(texte))} aujourd'hui)"
            }
        )
    conn.execute("UPDATE objets SET consigne = ? WHERE id = ?", (texte or None, objet_id))
    conn.commit()
    return objet_vue(conn, lot_id, objet_id)


# --- variantes d'un générateur -----------------------------------------------------------------------------


# La légende d'une version : ce qui la distingue, avec les mots que son script donne à chaque réglage (`mots` du
# MANIFESTE) ; jamais un nom de réglage ni un nombre.
TELLE_QUELLE = "Telle quelle"
AUTRE_VERSION = "Autre version"


def legende(m: dict | None, params: dict) -> str:
    """Ce qui distingue le plus ces réglages de ceux par défaut du script, en deux mots au plus, avec ses mots à lui
    (« Pied plat · Col étroit ») : les choix d'abord, puis les nombres qui s'écartent le plus de leur défaut (rapporté
    à leur plage). « Telle quelle » pour les réglages par défaut ; « Autre version » quand le script n'a pas de mots
    pour ce qui change. Se calcule à la lecture, depuis les réglages gardés : les versions d'avant suivent.
    """
    if not m:
        return AUTRE_VERSION
    diffs: list[tuple[float, str | None]] = []
    for nom, schema in m["parametres"].items():
        if nom not in params or params[nom] == schema.get("defaut") or schema.get("style_dim"):
            continue
        v = params[nom]
        mots = schema.get("mots") or {}
        if schema["type"] == "choix":
            diffs.append((2.0, mots.get(str(v))))
        elif schema["type"] == "bool":
            diffs.append((2.0, mots.get("oui" if v else "non")))
        else:
            try:
                ecart = float(v) - float(schema["defaut"])
            except (TypeError, ValueError):
                continue
            plage = float(schema.get("max", 1) or 1) - float(schema.get("min", 0) or 0)
            diffs.append((abs(ecart) / (plage or 1.0), mots.get("plus" if ecart > 0 else "moins")))
    if not diffs:
        return TELLE_QUELLE
    diffs.sort(key=lambda d: -d[0])
    dits = list(dict.fromkeys(t for _, t in diffs if t))[:2]
    return " · ".join(dits) or AUTRE_VERSION


def _tirage(m: dict, rng: random.Random) -> dict:
    """Des réglages tirés au hasard (rejouable : le tirage dépend du générateur, de la série et du rang).

    Les choix et les cases varient librement ; les nombres décimaux autour de leur défaut (la moitié centrale de leur
    plage) ; les entiers (finesse, nombre d'éléments) et les dimensions (celles du style) gardent leur valeur.
    """
    params = {}
    for nom, schema in m["parametres"].items():
        if schema.get("style_dim"):
            continue
        t = schema["type"]
        if t == "choix":
            params[nom] = rng.choice(list(schema["choix"]))
        elif t == "bool":
            params[nom] = rng.random() < 0.5
        elif t == "float" and schema.get("min") is not None and schema.get("max") is not None:
            lo, hi = float(schema["min"]), float(schema["max"])
            d = float(schema["defaut"])
            ecart = (hi - lo) / 4
            params[nom] = round(min(hi, max(lo, d + rng.uniform(-ecart, ecart))), 3)
    return params


ECART_MIN = 0.2  # un tirage doit se voir : un choix différent, ou un décimal éloigné d'un cinquième de sa plage


def _ecart(m: dict, a: dict, b: dict) -> float:
    """Le plus grand écart entre deux réglages : 1 pour un choix ou une case différents, l'écart relatif à la plage pour
    un décimal (plusieurs petits écarts invisibles ne font pas une différence visible).
    """
    ecart = 0.0
    for nom, schema in m["parametres"].items():
        va, vb = a.get(nom, schema.get("defaut")), b.get(nom, schema.get("defaut"))
        if (
            schema["type"] == "float"
            and schema.get("min") is not None
            and schema.get("max") is not None
        ):
            ecart = max(
                ecart,
                abs(float(va) - float(vb)) / max(1e-9, float(schema["max"]) - float(schema["min"])),
            )
        elif va != vb:
            ecart = max(ecart, 1.0)
    return ecart


def variantes_candidates(m: dict, serie: int, n: int = 3 * PAR_SERIE) -> list[tuple[dict, str]]:
    """Jusqu'à n jeux de réglages qui se distinguent à l'œil : la 1re série commence par les variantes nommées du
    générateur (A, B, C…), puis des tirages assez éloignés de tout ce qui précède ; les séries suivantes ne sont
    que des tirages (rejouables : ils dépendent du générateur, de la série et du rang).
    """
    out: list[tuple[dict, str]] = []
    if serie == 1:
        for lettre, params in (m.get("variantes") or {}).items():
            p = {"variante": lettre, **dict(params)}
            if all(_ecart(m, p, q) > 0 for q, _ in out):
                out.append((p, legende(m, p)))
    k = 0
    while len(out) < n and k < 50 * n:
        p = _tirage(m, random.Random(f"{m['nom']}:{m['version']}:{serie}:{k}"))
        k += 1
        if all(_ecart(m, p, q) >= ECART_MIN for q, _ in out):
            out.append((p, legende(m, p)))
    return out[:n]


# --- préparer une série ------------------------------------------------------------------------------------


def _serie_suivante(conn: sqlite3.Connection, objet_id: int) -> int:
    """Le numéro de la série suivante : après celles qui ont des propositions, et après celles qui n'en ont pas encore
    (en vol, ou arrêtées : une série arrêtée garde son numéro, elle peut revenir et se ranger)."""
    propositions = db.une(
        conn,
        "SELECT COALESCE(MAX(serie), 0) AS n FROM propositions WHERE objet_id = ?",
        (objet_id,),
    )["n"]
    travaux = db.une(
        conn,
        "SELECT COALESCE(MAX(CAST(json_extract(params_json, '$.serie') AS INTEGER)), 0) AS n FROM taches "
        "WHERE objet_id = ? AND type IN (?, ?)",
        (objet_id, TYPE_IMAGES, TYPE_VARIANTES),
    )["n"]
    return 1 + max(int(propositions), int(travaux))


def _numero_de_rangement(
    conn: sqlite3.Connection, objet_id: int, tache_id: int | None, serie: int
) -> int:
    """Le numéro sous lequel une série se range : le sien, sauf quand il sert déjà aux propositions d'un autre travail
    (une base d'avant a pu donner le même numéro à deux travaux, une série arrêtée sans propositions et la suivante).
    Elle en prend alors un neuf, noté avec son travail : deux travaux ne partagent jamais un numéro, et la série qu'on
    vient de recevoir est la plus récente. Rien ne lit le numéro d'un travail avant son rangement, sauf le tirage de
    ses versions (`variantes_candidates`), qui n'en garde rien."""
    with db.transaction(conn):
        pris = db.une(
            conn,
            "SELECT 1 FROM propositions WHERE objet_id = ? AND serie = ? "
            "AND (tache_id IS NULL OR tache_id != ?)",
            (objet_id, serie, tache_id if tache_id is not None else -1),
        )
        if pris is None:
            return serie
        neuf = _serie_suivante(conn, objet_id)
        if tache_id is not None:
            params = {**taches.lire_tache(conn, tache_id)["params"], "serie": neuf}
            conn.execute(
                "UPDATE taches SET params_json = ? WHERE id = ?",
                (json.dumps(params, ensure_ascii=False), tache_id),
            )
        return neuf


DEJA_EN_PREPARATION = "des propositions sont déjà en préparation pour cet objet"


def preparer(
    conn: sqlite3.Connection,
    cfg: dict,
    lot_id: int,
    objet_id: int,
    modele_id: int | None = None,
) -> int:
    """Demande 4 propositions pour un objet (la série suivante) ; renvoie l'id de la tâche.

    modele_id : une image donnée par l'utilisateur, qui guide les 4 images à la place de la planche du style.

    Rien n'est payé deux fois : l'état de l'objet est relu et la tâche créée dans une seule transaction. Le même geste
    envoyé deux fois (deux onglets, un double clic) rend la tâche déjà demandée ; une autre demande pendant que des
    propositions se préparent (une autre image, une autre consigne) est refusée.
    """
    lot = lots_svc._ligne(conn, lot_id)
    # Le fichier du style se lit avant de prendre la main sur la base.
    _, style = _style_du_lot(conn, lot)
    with db.transaction(conn):
        return preparer_dans(conn, cfg, lot_id, _objet(conn, lot_id, objet_id), style, modele_id)


def preparer_dans(
    conn: sqlite3.Connection,
    cfg: dict,
    lot_id: int,
    o: dict,
    style,
    modele_id: int | None = None,
) -> int:
    """Comme `preparer`, dans une transaction que l'appelant a déjà ouverte et où il a lu l'objet `o` (pour changer
    l'objet et demander ses propositions d'un seul geste)."""
    objet_id = o["id"]
    genre = genre_de(o)
    if genre is None:
        raise ReferenceImpossible("cet objet n'a pas de look à choisir (réutilisé ou retiré)")
    if o["etape"] != "references":
        raise ReferenceImpossible(
            fabrication.VALIDE_LA_LISTE if o["etape"] == "brief" else DEJA_LANCE
        )
    demande: dict[str, Any] = {}
    if genre == "variantes":
        if modele_id is not None:
            raise ReferenceImpossible(PAR_SES_VERSIONS)
        if not o["generateur"]:
            raise ReferenceImpossible("aucun script ne sait construire cet objet")
    else:
        if modele_id is not None:
            p = db.une(
                conn,
                "SELECT id FROM propositions WHERE id = ? AND objet_id = ? AND genre = 'perso'",
                (modele_id, objet_id),
            )
            if p is None:
                raise lots_svc.LotIntrouvable(f"image {modele_id} introuvable pour cet objet")
            demande["modele_id"] = modele_id
        demande["consigne"] = consigne(style, o)
    active = _tache_active(conn, objet_id)
    if active is not None:
        # Le même geste, envoyé deux fois : la série déjà demandée. Une autre demande attend qu'elle arrive.
        if all(active["params"].get(k) == v for k, v in demande.items()) and (
            "modele_id" in demande or active["params"].get("modele_id") is None
        ):
            return int(active["id"])
        raise ReferenceImpossible(DEJA_EN_PREPARATION)
    params = {"objet_id": objet_id, "serie": _serie_suivante(conn, objet_id), **demande}
    # La taille de l'objet à la demande : revenu plus tard à cette façon, à cette taille, il retrouve la série.
    if taille_de(o) is not None:
        params["taille"] = taille_de(o)
    if genre == "variantes":
        return taches.inserer_tache(
            conn, TYPE_VARIANTES, "blender", params, lot_id=lot_id, objet_id=objet_id, cfg=cfg
        )
    # Une série d'images commande à Meshy : au-delà du plafond, rien n'est demandé.
    plafond.verifier(conn, cfg, PAR_SERIE * get_meshy(cfg).credits_image)
    return taches.inserer_tache(
        conn, TYPE_IMAGES, "meshy", params, lot_id=lot_id, objet_id=objet_id, cfg=cfg
    )


def a_demander(conn: sqlite3.Connection, o: dict) -> bool:
    """L'objet attend sa première série de looks : retenu, pas encore lancé, aucune série reçue ni demandée. C'est ce
    que « Choisir les looks » demande pour lui (`preparer_lot_dans`), et ce que son bouton compte. Une série déjà
    demandée qui a échoué n'en fait pas partie : elle repart par « Réessayer », qui dit son prix, au Look.
    """
    return (
        not o["retire"]
        and o["etape"] in ("brief", "references")
        and genre_de(o) is not None
        and not db.une(
            conn,
            "SELECT 1 FROM taches WHERE objet_id = ? AND type IN (?, ?)",
            (o["id"], TYPE_IMAGES, TYPE_VARIANTES),
        )
        and not db.une(
            conn, "SELECT 1 FROM propositions WHERE objet_id = ? AND serie > 0", (o["id"],)
        )
    )


def preparer_lot_dans(conn: sqlite3.Connection, cfg: dict, lot_id: int, style) -> list[int]:
    """Après « Choisir les looks », dans sa transaction : une première série pour chaque objet du Look qui n'en a
    encore ni reçu ni demandé (`a_demander`)."""
    ids = []
    for o in lots_svc.objets_du_lot(conn, lot_id):
        if o["etape"] != "references" or not a_demander(conn, o):
            continue
        try:
            ids.append(preparer_dans(conn, cfg, lot_id, o, style))
        except ReferenceImpossible:
            continue
    return ids


CHOISIR_LES_LOOKS = "Choisir les looks"
# Ce que l'étape Objets propose à la place de « Choisir les looks » une fois les looks demandés : rien ne se repaie.
LOOKS_DEMANDES = "Looks déjà demandés · Les voir"


def prix_des_looks(conn: sqlite3.Connection, objets: list[dict], credits_image: int) -> int:
    """Ce que coûte « Choisir les looks », en crédits : une série de 4 images au tarif de Meshy pour chaque objet
    fait par IA qui n'a pas encore ses images (`a_demander`) ; les versions d'un script sont gratuites.
    """
    return sum(
        credits_image * PAR_SERIE for o in objets if genre_de(o) == "images" and a_demander(conn, o)
    )


def bouton_looks(conn: sqlite3.Connection, cfg: dict, lot_id: int, objets: list[dict]) -> dict:
    """Le bouton de l'étape Objets, tel que l'API le donne : « Choisir les looks · 24 crédits » (« · gratuit » quand
    rien n'est payé), avec le prix que son clic porte (`corps.prix`, vérifié par `choisir_les_looks`) ; s'il ferait
    passer le plafond Meshy, il le dit (« · dépasse ton plafond Meshy de 6 ») et ne se clique pas (`desactive`) ; une
    fois la liste validée et rien de plus à demander, « Looks déjà demandés · Les voir », vers le Look.
    """
    if (
        lots_svc.liste_validee(objets)
        and not lots_svc.a_l_etape_objets(objets)
        and not any(a_demander(conn, o) for o in objets)
    ):
        return {"texte": LOOKS_DEMANDES, "vers": adresses.projet(lot_id, "references")}
    prix = prix_des_looks(conn, objets, get_meshy(cfg).credits_image)
    depasse = plafond.depassement(conn, cfg, prix)
    return {
        "texte": f"{CHOISIR_LES_LOOKS} · {lots_svc.prix_texte(prix)}{plafond.suffixe(depasse)}",
        "prix": prix,
        "corps": {"prix": prix},
        "desactive": bool(depasse),
    }


def choisir_les_looks(
    conn: sqlite3.Connection, cfg: dict, lot_id: int, prix: int | None = None
) -> list[int]:
    """« Choisir les looks » : la liste vérifiée et validée (les objets retenus passent au Look), puis une première
    série pour chaque objet qui n'en a pas encore ; renvoie les travaux demandés.

    Rien n'est payé deux fois : la liste se relit, le prix du clic se vérifie (`prix`, celui que le bouton
    affichait ; sans lui, rien n'est vérifié), et la liste se valide avec ses séries, dans une seule transaction. Le
    geste envoyé deux fois, ou recliqué une fois les looks demandés, ne change rien et ne demande rien.
    """
    lot = lots_svc._ligne(conn, lot_id)
    try:
        # Le fichier du style se lit avant de prendre la main sur la base.
        _, style = _style_du_lot(conn, lot)
    except ReferenceImpossible:
        style = None  # sans style, la liste se valide, et ses looks attendront un style
    credits_image = get_meshy(cfg).credits_image
    with db.transaction(conn):
        objets = lots_svc.objets_du_lot(conn, lot_id)
        lots_svc.verifier_la_liste(objets)
        if not lots_svc.a_l_etape_objets(objets) and not any(a_demander(conn, o) for o in objets):
            return []  # tout est déjà demandé : rien ne change, rien ne se paie
        cout = prix_des_looks(conn, objets, credits_image)
        facons.verifier_prix(prix, cout, relire="Relis l'étape Objets avant de recommencer.")
        plafond.verifier(conn, cfg, cout)
        lots_svc.valider_la_liste(conn, lot, objets, facons.prix_de(facons.IA, cfg))
        return [] if style is None else preparer_lot_dans(conn, cfg, lot_id, style)


# --- exécuter (worker) -------------------------------------------------------------------------------------


def _contexte(conn: sqlite3.Connection, params: dict) -> tuple[dict, dict, Any]:
    objet = db.une(conn, "SELECT lot_id FROM objets WHERE id = ?", (int(params["objet_id"]),))
    if objet is None:
        raise TacheDefinitive(f"objet {params['objet_id']} introuvable")
    lot = lots_svc._ligne(conn, objet["lot_id"])
    o = _objet(conn, lot["id"], int(params["objet_id"]))
    if o["etape"] != "references" or o["retire"]:
        raise TacheDefinitive(
            "objet déjà lancé ou mis de côté : ces propositions ne serviraient plus"
        )
    try:
        _, style = _style_du_lot(conn, lot)
    except ReferenceImpossible as e:
        raise TacheDefinitive(str(e)) from e
    return lot, o, style


def _modeles_du_style(conn: sqlite3.Connection, lot: dict) -> list[Path]:
    """Les images gardées de la planche du style ; à défaut ses images d'inspiration."""
    r, _ = _style_du_lot(conn, lot)
    board = styles_svc.dossier_style(r["code"]) / "board"
    gardees = [
        board / i["fichier"]
        for i in db.toutes(
            conn,
            "SELECT fichier FROM planche_images WHERE style_id = ? AND gardee = 1 AND remplacee = 0 ORDER BY id",
            (r["id"],),
        )
    ]
    return [p for p in gardees if p.is_file()] or styles_svc.inspirations(r["code"])


def _ranger(
    conn: sqlite3.Connection,
    lot: dict,
    o: dict,
    tache_id: int | None,
    serie: int,
    lignes: list[dict],
    credits_simules: bool | None = None,
) -> list[int]:
    """Remplace les propositions de cette tâche (le refaire ne double rien) et note les crédits Meshy."""
    with db.transaction(conn):
        if tache_id is not None:
            conn.execute("DELETE FROM propositions WHERE tache_id = ?", (tache_id,))
            conn.execute(
                "DELETE FROM couts WHERE tache_id = ? AND service = 'meshy'",
                (tache_id,),
            )
        ids = []
        for ligne in lignes:
            if ligne["credits"]:
                couts.enregistrer(
                    conn,
                    "meshy",
                    "reference",
                    simule=bool(credits_simules),
                    credits=ligne["credits"],
                    lot_id=lot["id"],
                    tache_id=tache_id,
                    detail={"objet_id": o["id"], "fichier": ligne["fichier"]},
                )
            ids.append(
                db.inserer(
                    conn,
                    "propositions",
                    {
                        "objet_id": o["id"],
                        "serie": serie,
                        "rang": ligne["rang"],
                        "genre": ligne["genre"],
                        "fichier": ligne["fichier"],
                        "legende": ligne["legende"],
                        "params_json": json.dumps(ligne["params"], ensure_ascii=False),
                        "credits": ligne["credits"],
                        "simule": 1 if ligne.get("simule") else 0,
                        "tache_id": tache_id,
                        "cree_le": db.maintenant(),
                    },
                )
            )
    _signaler_si_pret(conn, lot, tache_id)
    return ids


def executer_images(
    conn: sqlite3.Connection,
    meshy,
    params: dict,
    tache_id: int | None = None,
    progression=None,
    arret=None,
    attente_s: float = 0.5,
    max_lectures: int = 600,
) -> dict:
    """Corps de la tâche `references_images` (file meshy) : 4 images d'après la consigne, rangées avec l'objet."""
    lot, o, _style = _contexte(conn, params)
    serie = int(params["serie"])
    modeles = _modeles_du_style(conn, lot)[:MAX_MODELES_STYLE]
    if params.get("modele_id") is not None:
        p = db.une(
            conn,
            "SELECT fichier FROM propositions WHERE id = ? AND objet_id = ?",
            (int(params["modele_id"]), o["id"]),
        )
        if p is None:
            raise TacheDefinitive("l'image modèle a disparu : redonne-la")
        # L'image donnée guide ; la planche du style n'accompagne que pour la couleur (une image, pas plus).
        modeles = [dossier_references(lot["id"], o["id"]) / p["fichier"], *modeles[:1]]
    texte = str(params["consigne"])
    simule = getattr(meshy, "mode", "") == "simule"
    dossier = dossier_references(lot["id"], o["id"])
    dossier.mkdir(parents=True, exist_ok=True)
    tmp = dossier / f".tmp-{tache_id if tache_id is not None else 'direct'}"
    shutil.rmtree(tmp, ignore_errors=True)
    demandes = [
        images_meshy.Demande(texte, modeles, f"{o['nom']} · image {i + 1}")
        for i in range(PAR_SERIE)
    ]
    try:
        recues = images_meshy.generer(
            conn,
            meshy,
            demandes,
            tmp,
            tache_id=tache_id,
            progression=progression,
            arret=arret,
            quoi="images du look",
            attente_s=attente_s,
            max_lectures=max_lectures,
            # Chaque image compte dans les crédits du projet, et de l'objet, dès sa commande.
            cout={"type": "reference", "lot_id": lot["id"], "detail": {"objet_id": o["id"]}},
        )
        serie = _numero_de_rangement(conn, o["id"], tache_id, serie)
        lignes = []
        for image in recues:
            nom = f"s{serie}-{image.rang + 1}-{image.meshy_id[-8:]}{image.fichier.suffix.lower()}"
            os.replace(image.fichier, dossier / nom)
            lignes.append(
                {
                    "rang": image.rang,
                    "genre": "image",
                    "fichier": nom,
                    "legende": "",
                    "params": {"consigne": texte, "modele_id": params.get("modele_id")},
                    "credits": image.credits,
                    "simule": simule,
                }
            )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ids = _ranger(conn, lot, o, tache_id, serie, lignes, credits_simules=simule)
    if progression:
        progression(100, "images rangées")
    return {
        "propositions": ids,
        "credits": sum(x["credits"] for x in lignes),
        "simule": simule,
    }


def _apercus(cfg: dict, fichier: Path, variantes: list[dict], style, travail: Path, arret) -> dict:
    """EEVEE d'abord ; Cycles sur le processeur si EEVEE n'a pas de carte graphique utilisable."""
    from pipeline import blender

    entree = {
        "fichier": str(fichier),
        "variantes": variantes,
        "taille_px": TAILLE_APERCU_PX,
    }
    try:
        return blender.lancer(
            "apercus",
            {**entree, "moteur": "eevee"},
            cfg,
            travail,
            style=style,
            arret=arret,
        )
    except blender.EchecBlender as e:
        if "délai dépassé" in str(e):
            raise
        return blender.lancer(
            "apercus",
            {**entree, "moteur": "cycles"},
            cfg,
            travail,
            style=style,
            arret=arret,
        )


def _signature(chemin: Path):
    """L'aperçu réduit en 192 × 192 niveaux de gris, pour reconnaître deux images identiques."""
    import numpy as np
    from PIL import Image

    with Image.open(chemin) as im:
        return np.asarray(im.convert("L").resize((192, 192)), dtype=np.float32)


def _meme_image(a, b) -> bool:
    return float((abs(a - b) > 8).mean()) < IDENTIQUE


def executer_variantes(
    conn: sqlite3.Connection,
    cfg: dict,
    params: dict,
    tache_id: int | None = None,
    progression=None,
    arret=None,
) -> dict:
    """Corps de la tâche `references_variantes` (file blender) : 4 réglages du générateur, une image chacun."""
    from pipeline import blender

    lot, o, style = _contexte(conn, params)
    serie = int(params["serie"])
    manifestes, _ = generateurs_registre.manifestes()
    m = manifestes.get(o["generateur"] or "")
    if m is None:
        raise TacheDefinitive(fabrication.script_introuvable(o["generateur"]))
    fichier = generateurs_registre.dossier() / f"{m['nom']}.py"
    dossier = dossier_references(lot["id"], o["id"])
    travail = dossier / f".tmp-{tache_id if tache_id is not None else 'direct'}"
    shutil.rmtree(travail, ignore_errors=True)
    # Sa taille donnée à la main passe avant celle du style : chaque version est dessinée à cette taille.
    taille = fabrication.params_de_taille(m, o)
    candidates = [({**p, **taille}, texte) for p, texte in variantes_candidates(m, serie)]
    gardees: list[tuple[dict, str, Path]] = []
    signatures: list[Any] = []
    erreurs: list[str] = []
    identiques = 0
    try:
        curseur = 0
        while len(gardees) < PAR_SERIE and curseur < len(candidates):
            essai = candidates[curseur : curseur + PAR_SERIE - len(gardees)]
            if progression:
                progression(
                    10 + 80 * curseur / len(candidates),
                    f"Blender : {lots_svc._pluriel(len(essai), 'version', 'versions')} à dessiner",
                )
            entree = [
                {"params": p, "seed": 0, "sortie": str(travail / f"v{curseur + i}.png")}
                for i, (p, _) in enumerate(essai)
            ]
            curseur += len(essai)
            try:
                r = _apercus(cfg, fichier, entree, style, travail, arret)
            except blender.BlenderIntrouvable as e:
                raise TacheDefinitive(str(e)) from e
            except blender.EchecBlender as e:
                if "délai dépassé" in str(e):
                    raise RuntimeError(
                        str(e)
                    ) from e  # une machine occupée : une relance peut passer
                raise TacheDefinitive(f"versions impossibles à dessiner : {e}") from e
            for (p, texte), v, e in zip(essai, r["variantes"], entree, strict=True):
                if not v.get("ok"):
                    erreurs.append(str(v.get("erreur")))
                    continue
                sig = _signature(Path(e["sortie"]))
                if any(_meme_image(sig, autre) for autre in signatures):
                    identiques += 1  # un réglage qui ne change rien à l'image : une autre variante prend sa place
                    continue
                signatures.append(sig)
                gardees.append((p, texte, Path(e["sortie"])))
        if not gardees:
            raise TacheDefinitive(
                "aucune version ne se construit : " + (erreurs[0] if erreurs else "motif inconnu")
            )
        serie = _numero_de_rangement(conn, o["id"], tache_id, serie)
        lignes = []
        for rang, (p, texte, chemin) in enumerate(gardees[:PAR_SERIE]):
            nom = f"s{serie}-{rang + 1}.png"
            os.replace(chemin, dossier / nom)
            lignes.append(
                {
                    "rang": rang,
                    "genre": "variante",
                    "fichier": nom,
                    "legende": texte,
                    "params": p,
                    "credits": 0,
                }
            )
    finally:
        shutil.rmtree(travail, ignore_errors=True)
    ids = _ranger(conn, lot, o, tache_id, serie, lignes)
    if progression:
        progression(100, "versions dessinées")
    return {
        "propositions": ids,
        "variantes": len(lignes),
        "refusees": len(erreurs),
        "identiques": identiques,
    }


def _signaler_si_pret(conn: sqlite3.Connection, lot: dict, tache_finie: int | None = None) -> None:
    """« Références prêtes » quand chaque objet à choisir a ses propositions et que plus rien ne se prépare.

    Une tâche qui a déjà rangé ses propositions compte comme finie même si le worker ne l'a pas encore close : deux
    préparations qui finissent ensemble ne s'attendent pas l'une l'autre."""
    a_choisir = [
        o
        for o in lots_svc.objets_du_lot(conn, lot["id"])
        if o["etape"] == "references" and genre_de(o)
    ]
    if not a_choisir:
        return
    for o in a_choisir:
        if not db.une(conn, "SELECT 1 FROM propositions WHERE objet_id = ?", (o["id"],)):
            return
        active = _tache_active(conn, o["id"])
        if (
            active
            and active["id"] != tache_finie
            and not db.une(conn, "SELECT 1 FROM propositions WHERE tache_id = ?", (active["id"],))
        ):
            return
    if db.une(
        conn,
        "SELECT 1 FROM evenements WHERE type = ? AND lot_id = ?",
        (evenements.REFERENCES_PRETES, lot["id"]),
    ):
        return  # une fois par lot : « 4 autres » se demande depuis l'écran, inutile de re-prévenir
    n = len(a_choisir)
    evenements.ecrire(
        conn,
        evenements.REFERENCES_PRETES,
        f"Looks prêts · {lots_svc.nom_ou_numero(lot)}",
        f"{n} objets : choisis un look pour chacun" if n > 1 else "1 objet : choisis son look",
        niveau="succes",
        lien=adresses.projet(lot["id"], "references"),
        lot_id=lot["id"],
    )
    conn.commit()


# --- choisir, donner son image -----------------------------------------------------------------------------


def choisir(conn: sqlite3.Connection, lot_id: int, objet_id: int, proposition_id: int) -> dict:
    o = _objet(conn, lot_id, objet_id)
    if o["etape"] != "references":
        raise ReferenceImpossible(DEJA_LANCE)
    p = db.une(
        conn,
        "SELECT genre FROM propositions WHERE id = ? AND objet_id = ?",
        (proposition_id, objet_id),
    )
    if p is None:
        raise lots_svc.LotIntrouvable(f"proposition {proposition_id} introuvable pour cet objet")
    genre = genre_de(o)
    if genre is not None and p["genre"] not in LOOKS_DE[genre]:
        # Un look de son ancienne façon : il ne partirait pas (une version à Meshy, une image à son script).
        raise ReferenceImpossible(AUTRE_FACON[genre])
    conn.execute("UPDATE objets SET reference_id = ? WHERE id = ?", (proposition_id, objet_id))
    conn.commit()
    return objet_vue(conn, lot_id, objet_id)


def ajouter_image(
    conn: sqlite3.Connection,
    lot_id: int,
    objet_id: int,
    nom_fichier: str,
    contenu: bytes,
) -> dict:
    """Ton image pour cet objet : elle rejoint ses propositions et devient la référence choisie."""
    o = _objet(conn, lot_id, objet_id)
    if genre_de(o) != "images":
        raise ReferenceImpossible(PAR_SES_VERSIONS)
    if o["etape"] != "references":
        raise ReferenceImpossible(DEJA_LANCE)
    extension = Path(nom_fichier or "").suffix.lower()
    if extension not in EXTENSIONS:
        raise ValueError("image attendue (.png, .jpg, .webp)")
    if len(contenu) > MAX_IMAGE_OCTETS:
        raise ValueError("image trop lourde (20 Mo au plus)")
    try:
        largeur, hauteur = images_meshy.mesurer(contenu)
    except images_meshy.ImageTropGrande as e:
        raise ValueError(f"cette image est trop grande : {e.texte}") from e
    except images_meshy.ImageAbimee as e:
        raise ValueError("cette image est abîmée : elle ne s'ouvre pas en entier") from e
    except images_meshy.ImageIllisible as e:
        raise ValueError("ce fichier n'est pas une image lisible") from e
    if min(largeur, hauteur) < MIN_IMAGE_PX:  # Meshy refuse une image de référence plus petite
        raise ValueError(
            f"image trop petite ({largeur} × {hauteur} px) : {MIN_IMAGE_PX} × {MIN_IMAGE_PX} px au moins"
        )
    dossier = dossier_references(lot_id, objet_id)
    dossier.mkdir(parents=True, exist_ok=True)
    rang = int(
        db.une(
            conn,
            "SELECT COUNT(*) AS n FROM propositions WHERE objet_id = ? AND genre = 'perso'",
            (objet_id,),
        )["n"]
    )
    nom = f"perso-{rang + 1}{'.jpg' if extension == '.jpeg' else extension}"
    (dossier / nom).write_bytes(contenu)
    with db.transaction(conn):
        pid = db.inserer(
            conn,
            "propositions",
            {
                "objet_id": objet_id,
                "serie": 0,
                "rang": rang,
                "genre": "perso",
                "fichier": nom,
                "legende": "Ton image",
                "params_json": json.dumps(
                    {"nom_origine": Path(nom_fichier).name}, ensure_ascii=False
                ),
                "credits": 0,
                "simule": 0,
                "tache_id": None,
                "cree_le": db.maintenant(),
            },
        )
        conn.execute("UPDATE objets SET reference_id = ? WHERE id = ?", (pid, objet_id))
    return objet_vue(conn, lot_id, objet_id)


def fichier_public(proposition_id: int) -> Path:
    """Le fichier d'une proposition, servi à l'interface (chemin lu en base : aucune traversée possible)."""
    conn = db.connexion()
    try:
        p = db.une(
            conn,
            "SELECT p.fichier, o.lot_id, o.id AS objet_id FROM propositions p JOIN objets o ON o.id = p.objet_id "
            "WHERE p.id = ?",
            (proposition_id,),
        )
    finally:
        conn.close()
    if p is None or not _FICHIER.match(p["fichier"]) or p["fichier"].startswith("."):
        raise FileNotFoundError(str(proposition_id))
    chemin = dossier_references(p["lot_id"], p["objet_id"]) / p["fichier"]
    if not chemin.is_file():
        raise FileNotFoundError(str(proposition_id))
    return chemin


def rouvrir(conn: sqlite3.Connection, lot_id: int, objet_id: int, cfg: dict | None = None) -> dict:
    """« Choisir une autre référence » depuis Génération : un objet dont la fabrication a échoué revient aux Références
    (un générateur refait toujours le même objet ; pour l'IA, une autre image change tout). Un objet retiré du projet
    ne bouge pas tant qu'il n'est pas remis. « Choisir une autre image · 30 crédits » dit le prix de l'objet que son
    lancement commandera : au-delà du plafond Meshy, il est refusé (`plafond.PlafondDepasse`).
    """
    from api.services import fabrication_ia

    o = _objet(conn, lot_id, objet_id)
    if o["retire"]:
        raise ReferenceImpossible("objet retiré du projet : remets-le d'abord dans le projet")
    if o["voie"] not in ("code", "ia") or o["etape"] not in fabrication.ETAPES:
        raise ReferenceImpossible("seul un objet en échec de fabrication revient au Look")
    essai = db.une(
        conn,
        "SELECT etat FROM essais WHERE objet_id = ? ORDER BY numero DESC LIMIT 1",
        (objet_id,),
    )
    actif = fabrication._tache_active(conn, objet_id) or fabrication_ia._tache_active(
        conn, objet_id
    )
    if essai is None or essai["etat"] != "echec" or actif:
        raise ReferenceImpossible("sa fabrication n'a pas échoué : rien à rechoisir")
    cfg = cfg if cfg is not None else cfgmod.charger()
    with db.transaction(conn):
        if o["voie"] == "ia":
            plafond.verifier(conn, cfg, get_meshy(cfg).credits_3d)
        conn.execute("UPDATE objets SET etape = 'references' WHERE id = ?", (objet_id,))
        conn.execute("UPDATE pieces SET etape = 'references' WHERE objet_id = ?", (objet_id,))
        # Il repart : son échec n'est plus une nouvelle.
        echecs.marquer_lues(conn, objet_id)
    lots_svc.synchroniser_etat(conn, lot_id)
    conn.commit()
    return objet_vue(conn, lot_id, objet_id)


# --- lancer la génération ----------------------------------------------------------------------------------


LANCER = "Lancer la fabrication 3D"
# Ce que « Lancer » répond, et ce que le Look propose à sa place, quand tout est déjà parti à la Fabrication.
DEJA_LANCE_TOUT = "Déjà lancé"
LANCEE = "Fabrication lancée · La suivre"
CHOISIS_D_ABORD = "choisis d'abord un look pour au moins un objet"
# Sous le bouton, quand Blender est introuvable : le lancement reste possible, Meshy fabrique déjà.
SANS_BLENDER_IA = "Blender est introuvable : Meshy fabriquera ; la finition attendra Blender"
SANS_BLENDER = "Blender est introuvable : la fabrication attendra Blender"


def au_look(conn: sqlite3.Connection, lot_id: int) -> tuple[list[dict], list[dict], list[dict]]:
    """Ce que « Lancer la fabrication 3D » prendrait : les objets du Look à fabriquer, ceux qui partent (un look
    choisi, ou rien à choisir) et ceux qui seraient mis de côté (sans look choisi)."""
    objets = [
        o
        for o in lots_svc.objets_du_lot(conn, lot_id)
        if o["etape"] == "references"
        and not o["retire"]
        and o["voie"] not in VOIES_SANS_FABRICATION
    ]
    a_lancer = [o for o in objets if genre_de(o) is None or o["reference_id"] is not None]
    return objets, a_lancer, [o for o in objets if o not in a_lancer]


def prix_du_lancement(conn: sqlite3.Connection, a_lancer: list[dict], credits_3d: int) -> int:
    """Ce que coûte le lancement, en crédits : un objet 3D au tarif de Meshy pour chaque objet fait par IA dont le
    lancement en commandera un ; rien pour un objet qui reprend sans commander (l'objet déjà reçu, la commande déjà
    passée : `fabrication_ia.reprend_sans_commander`), ni pour un objet fait par script."""
    from api.services import fabrication_ia

    return sum(
        credits_3d
        for o in a_lancer
        if o["voie"] == "ia" and not fabrication_ia.reprend_sans_commander(conn, o)
    )


def _deja_lances(objets: list[dict]) -> list[str]:
    """Les objets du projet partis du Look vers la Fabrication et au-delà (à fabriquer, retenus)."""
    return [
        o["nom"]
        for o in objets
        if not o["retire"]
        and o["voie"] not in VOIES_SANS_FABRICATION
        and o["etape"] not in ("brief", "references")
    ]


def lancer(conn: sqlite3.Connection, cfg: dict, lot_id: int, prix: int | None = None) -> dict:
    """« Lancer la fabrication 3D » : chaque objet du Look part avec son look choisi.

    Code : fabrication par Blender avec la variante choisie. IA : l'image choisie part à Meshy, puis la même chaîne.
    Un objet « mixte » ou « cc0 » (des données d'avant) passe à la Fabrication sans travail : il y est en échec, et sa
    carte propose de le refaire par IA ou par script. Sans look choisi : mis de côté.

    Rien n'est payé deux fois : les objets se relisent, le prix du clic se vérifie (`prix`, celui que le bouton
    affichait ; sans lui, rien n'est vérifié) et chaque fabrication se crée avec sa tâche, dans une seule
    transaction. Un second envoi (deux onglets, un écran pas relu) qui ne trouve plus rien au Look répond « Déjà
    lancé » (`deja_lance`), sans rien commander.
    """
    from api.services import fabrication_ia

    lot = lots_svc._ligne(conn, lot_id)
    # Les fichiers (le style, les scripts, l'objet déjà reçu à reprendre) se lisent avant de prendre la main.
    _, style = _style_du_lot(conn, lot)
    manifestes, _ = generateurs_registre.manifestes()
    credits_3d = get_meshy(cfg).credits_3d
    copies = {
        o["id"]: fabrication_ia.copier_l_objet_recu(conn, o)
        for o in au_look(conn, lot_id)[1]
        if o["voie"] == "ia"
    }
    try:
        with db.transaction(conn):
            objets, a_lancer, mis_de_cote = au_look(conn, lot_id)
            if not a_lancer:
                lances = _deja_lances(lots_svc.objets_du_lot(conn, lot_id))
                if lances and not objets:
                    return {
                        "deja_lance": True,
                        "message": f"{DEJA_LANCE_TOUT} : {', '.join(lances)}",
                        "taches": [],
                        "lances": 0,
                        "par_code": 0,
                        "par_ia": 0,
                        "en_attente": 0,
                        "mis_de_cote": [],
                    }
                raise ReferenceImpossible(CHOISIS_D_ABORD)
            code = [o for o in a_lancer if o["voie"] == "code"]
            ia = [o for o in a_lancer if o["voie"] == "ia"]
            refus = [
                f"{o['nom']} ({motif})"
                for o in code
                if (motif := fabrication.motif_refus(conn, o, manifestes))
            ]
            refus += [
                f"{o['nom']} ({motif})"
                for o in ia
                if (motif := fabrication_ia.motif_refus(conn, o))
            ]
            if refus:
                raise ReferenceImpossible(
                    "rien n'est lancé, ces objets ne peuvent pas partir : " + " ; ".join(refus)
                )
            cout = prix_du_lancement(conn, a_lancer, credits_3d)
            facons.verifier_prix(prix, cout, relire="Relis le Look avant de relancer.")
            plafond.verifier(conn, cfg, cout)
            for o in mis_de_cote:
                conn.execute("UPDATE objets SET retire = 1 WHERE id = ?", (o["id"],))
            for o in a_lancer:
                if o["voie"] not in ("code", "ia"):
                    conn.execute("UPDATE objets SET etape = 'generation' WHERE id = ?", (o["id"],))
                    conn.execute(
                        "UPDATE pieces SET etape = 'generation' WHERE objet_id = ?",
                        (o["id"],),
                    )
            if mis_de_cote:
                evenements.ecrire(
                    conn,
                    "objets_mis_de_cote",
                    "Objets mis de côté au lancement",
                    ", ".join(o["nom"] for o in mis_de_cote),
                    niveau="info",
                    lot_id=lot_id,
                )
            for o in objets:  # des propositions encore en file ne serviraient plus à rien
                t = _tache_active(conn, o["id"])
                if t and t["etat"] == "en_attente":
                    taches.annuler_dans(conn, t["id"])
            taches_ids = [fabrication.lancer_dans(conn, cfg, lot, o, manifestes) for o in code]
            taches_ids += [
                fabrication_ia.lancer_dans(conn, cfg, lot, o, style, copie=copies.get(o["id"]))
                for o in ia
            ]
            lots_svc.synchroniser_etat(conn, lot_id)
    finally:
        for copie in copies.values():
            fabrication_ia.oublier_la_copie(copie)
    return {
        "deja_lance": False,
        "message": None,
        "taches": taches_ids,
        "lances": len(a_lancer),
        "par_code": len(code),
        "par_ia": len(ia),
        "en_attente": len(a_lancer) - len(code) - len(ia),
        "mis_de_cote": [o["nom"] for o in mis_de_cote],
    }


def bouton_lancer(conn: sqlite3.Connection, cfg: dict, lot_id: int) -> dict:
    """Le bouton de lancement du Look, tel que l'API le donne : son texte avec son prix (« Lancer la fabrication 3D ·
    60 crédits », « · gratuit »), le prix que son clic porte (`corps.prix`, vérifié par `lancer`), sous lui ce que
    Blender introuvable change, et ce que l'app peut commander seule ensuite quand il lance un objet fait par IA
    (`ensuite`, `facons.ensuite` : rien pour un projet fait tout par script, ni quand les relances valent 0). S'il
    ferait passer le plafond Meshy, il le dit (« · dépasse ton plafond Meshy de 26 ») et ne se clique pas
    (`desactive`). Tout lancé, il devient « Fabrication lancée · La suivre », vers la Fabrication.
    """
    from api.services import bandeaux

    objets, a_lancer, _ = au_look(conn, lot_id)
    if not objets and _deja_lances(lots_svc.objets_du_lot(conn, lot_id)):
        return {"texte": LANCEE, "vers": adresses.projet(lot_id, "generation"), "note": None}
    if not a_lancer:
        return {"texte": LANCER, "prix": None, "corps": None, "note": None}
    prix = prix_du_lancement(conn, a_lancer, get_meshy(cfg).credits_3d)
    ia = any(o["voie"] == "ia" for o in a_lancer)
    note = None
    if bandeaux.blender_introuvable(conn, cfg):
        note = SANS_BLENDER_IA if ia else SANS_BLENDER
    depasse = plafond.depassement(conn, cfg, prix)
    return {
        "texte": f"{LANCER} · {lots_svc.prix_texte(prix)}{plafond.suffixe(depasse)}",
        "prix": prix,
        "corps": {"prix": prix},
        "note": note,
        "ensuite": facons.ensuite(cfg) if ia else None,
        "desactive": bool(depasse),
    }


# --- vue de l'écran ----------------------------------------------------------------------------------------


def _manifeste_de(o: dict) -> dict | None:
    """Le MANIFESTE du script de l'objet, pour légender ses versions ; None s'il n'est plus là."""
    if not o.get("generateur"):
        return None
    try:
        return getattr(generateurs_registre.charger(o["generateur"]), "MANIFESTE", None)
    except Exception:  # noqa: BLE001 - un script disparu ou bancal : la légende le dit sans lui
        return None


def _legende_de(p: dict, m: dict | None) -> str:
    """Une version se légende depuis ses réglages gardés, avec les mots de son script ; une image garde la sienne."""
    if p["genre"] != "variante":
        return p["legende"]
    params = json.loads(p.get("params_json") or "{}")
    return legende(m, params if isinstance(params, dict) else {})


def _proposition_vue(p: dict, choix_id: int | None, m: dict | None = None) -> dict:
    return {
        "id": p["id"],
        "genre": p["genre"],
        "serie": p["serie"],
        "rang": p["rang"],
        "legende": _legende_de(p, m),
        "url": f"/api/fichiers/references/{p['id']}",
        "simule": bool(p["simule"]),
        "choisie": p["id"] == choix_id,
    }


def _erreur_de(conn: sqlite3.Connection, t: dict) -> dict:
    """Le « Réessayer » d'une série arrêtée (`t` : son travail, en échec ou annulé), avec son prix : celui de la
    relance de son travail (`generation.prix_de_la_relance`) : les images que Meshy n'a pas encore rendues pour elle
    (une image ratée n'est jamais recommandée sans ce clic) ; les versions d'un script sont gratuites. Son clic porte ce
    prix."""
    from api.services import generation  # la Fabrication lit le Look, pas l'inverse

    cfg = cfgmod.charger()
    relance = generation.prix_de_la_relance(conn, cfg, t)
    prix = relance["prix"] if relance else 0
    # Au-delà du plafond Meshy, « Réessayer » le dit et ne se clique pas.
    depasse = plafond.depassement(conn, cfg, plafond.cout(conn, t, get_meshy(cfg))) if prix else 0
    # Le bouton dit ce que son clic fait : « Réessayer · 3 crédits » commande ce qui manque ; une série d'images à qui
    # rien ne manque (toutes commandées et payées, arrêtée pendant leur dessin) ne réessaie rien, elle les récupère.
    rien_ne_manque = (
        t["type"] == TYPE_IMAGES and images_meshy.a_recommander(conn, t, PAR_SERIE) == 0
    )
    geste = f"Récupérer ses {PAR_SERIE} images" if rien_ne_manque else "Réessayer"
    return {
        "tache_id": t["id"],
        "message": taches.en_clair(t["erreur"])
        or ("annulée" if t["etat"] == "annulee" else "échec"),
        "peut_relancer": True,
        "relancer": f"{geste} · {lots_svc.prix_texte(prix)}{plafond.suffixe(depasse)}",
        "prix": prix,
        "desactive": bool(depasse),
    }


def objet_vue(conn: sqlite3.Connection, lot_id: int, objet_id: int, style=None) -> dict:
    lot = lots_svc._ligne(conn, lot_id)
    o = _objet(conn, lot_id, objet_id)
    if style is None:
        _, style = _style_du_lot(conn, lot)
    genre = genre_de(o)
    toutes = db.toutes(
        conn,
        "SELECT * FROM propositions WHERE objet_id = ? ORDER BY serie, rang, id",
        (objet_id,),
    )
    retour = serie_a_sa_taille(conn, o, genre) if genre is not None else None
    derniere = (
        (retour["montree"] if retour else 0)
        if genre is not None
        else max((p["serie"] for p in toutes), default=0)
    )
    visibles = [p for p in toutes if p["serie"] == derniere and derniere > 0]
    visibles += [p for p in toutes if p["genre"] == "perso"]
    choisie = next((p for p in toutes if p["id"] == o["reference_id"]), None)
    if choisie is not None and choisie not in visibles:
        visibles.insert(0, choisie)
    if genre is not None:
        # Un objet qui a changé de façon garde les looks de l'autre : ils ne lui servent plus (`LOOKS_DE`).
        visibles = [p for p in visibles if p["genre"] in LOOKS_DE[genre]]
    active = _tache_active(conn, objet_id)
    progression = (
        (active["resultat"] or {}).get("progression")
        if active and isinstance(active["resultat"], dict)
        else None
    )
    piece = _piece_ia(o)
    manifeste = _manifeste_de(o) if any(p["genre"] == "variante" for p in visibles) else None
    return {
        "id": o["id"],
        "nom": o["nom"],
        "voie": o["voie"],
        "genre": genre,
        "etape": o["etape"],
        "piece_ia": piece["nom"] if piece else None,
        "consigne": consigne(style, o) if genre == "images" else None,
        "consigne_modifiee": bool(o["consigne"]) if genre == "images" else False,
        "peut_changer": o["etape"] == "references" and genre is not None,
        "choix_id": o["reference_id"],
        "propositions": [_proposition_vue(p, o["reference_id"], manifeste) for p in visibles],
        "series": derniere,
        "preparation": (
            {
                "tache_id": active["id"],
                "etat": active["etat"],
                "pct": (progression or {}).get("pct"),
                "texte": (progression or {}).get("texte"),
                # La série attend le plafond Meshy : « Plafond Meshy atteint : 50 crédits ce mois · Réglages ».
                "plafond": (
                    plafond.texte_atteint(active["attend_plafond"])
                    if active.get("attend_plafond") is not None
                    else None
                ),
            }
            if active
            else None
        ),
        # Une série arrêtée : son « Réessayer », au prix de ce qui manque (la même règle que ce qui revient).
        "erreur": (
            _erreur_de(conn, retour["tache"])
            if not active and retour is not None and retour["arretee"]
            else None
        ),
    }


def vue(conn: sqlite3.Connection, cfg: dict, lot_id: int) -> dict:
    lot = lots_svc._ligne(conn, lot_id)
    r, style = _style_du_lot(conn, lot)
    tous = [
        o
        for o in lots_svc.objets_du_lot(conn, lot_id)
        if not o["retire"] and o["voie"] not in VOIES_SANS_FABRICATION
    ]
    objets = [objet_vue(conn, lot_id, o["id"], style) for o in tous if genre_de(o)]
    a_choisir = [o for o in objets if o["peut_changer"]]
    meshy = get_meshy(cfg)
    detail = styles_svc.detail(conn, r["id"])
    lancer = bouton_lancer(conn, cfg, lot_id)
    serie = plafond.depassement(conn, cfg, meshy.credits_image * PAR_SERIE)
    return {
        "lot_id": lot_id,
        "objets": objets,
        "choisies": sum(1 for o in a_choisir if o["choix_id"] is not None),
        "a_choisir": len(a_choisir),
        "sans_choix": [o["nom"] for o in a_choisir if o["choix_id"] is None],
        "sans_reference": [
            o["nom"] for o in tous if not genre_de(o) and o["etape"] == "references"
        ],
        "deja_lances": sum(1 for o in objets if not o["peut_changer"]),
        "peut_lancer": not lancer.get("desactive")
        and (
            any(o["choix_id"] is not None for o in a_choisir)
            or any(not genre_de(o) and o["etape"] == "references" for o in tous)
        ),
        # « Lancer la fabrication 3D · 60 crédits », ou « Fabrication lancée · La suivre » une fois tout lancé.
        "lancer": lancer,
        "credits_serie": meshy.credits_image * PAR_SERIE,
        # Une série de 4 images de plus (« 4 autres », la consigne, ton image) ferait passer le plafond Meshy : ses
        # boutons le disent (« dépasse ton plafond Meshy de 6 ») et ne se cliquent pas ; None sinon.
        "serie_depasse": plafond.texte_depasse(serie) if serie else None,
        "meshy_simule": cfgmod.mode(cfg, "meshy") == "simule",
        # À côté du prix des images : en simulé, rien n'est payé, et le compteur baisse quand même.
        "credits_note": (CREDITS_SIMULES if cfgmod.mode(cfg, "meshy") == "simule" else None),
        "style": {
            "id": detail["id"],
            "code": detail["code"],
            "nom": detail["nom"],
            "libelle": detail["libelle"],
            "palette": detail["palette"],
            "materiaux": [m["nom"] for m in detail["materiaux"]],
            "budgets": [{"libelle": b["libelle"], "tris": b["tris"]} for b in detail["budgets"]],
            "texel_density": detail["texel_density"],
            "unite": detail["unite"],
        },
    }
