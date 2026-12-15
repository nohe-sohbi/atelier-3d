"""Les objets d'un projet à la main, à l'étape Objets : « + Ajouter un objet » (`ajouter`).

Un objet ajouté se décrit par son nom et sa taille, en mètres. Son type se tire de son nom, et sa façon de ce type,
comme pour un objet de la liste de Claude : « Par script · gratuit » quand un script existe pour lui, sinon « Par IA ·
42 crédits » ; elle se change ensuite sur sa ligne. Il porte la marque « Ajouté à la main » (`objets.ajoute_a_la_main`,
migration 026) : « Reproposer la liste » ne l'efface jamais.

Avant que la liste soit validée, il la rejoint, et rien ne se paie : le total prévu suit. La liste validée, il entre
au Look avec sa première série de looks, commandée au clic : « Ajouter · 12 crédits » pour un objet fait par IA (ses 4
images), « Ajouter · gratuit » par script (4 versions dessinées par Blender) ; le clic porte son prix (refusé s'il a
changé) et suit le plafond Meshy. Le projet revient au Look avec lui seul, et les autres objets gardent leur état ;
dans un projet dont l'essai est accepté, l'ajout se confirme d'abord (« L'essai accepté sera à refaire. »).

Rien n'est ajouté deux fois : le même clic envoyé deux fois (la clé du clic, `gestes`) rend l'objet déjà ajouté, et
tout se relit et se crée dans une seule transaction.
"""

from __future__ import annotations

import json
import sqlite3

from api import db
from api.services import (
    accords,
    adresses,
    evenements,
    facons,
    gestes,
    plafond,
    references,
    refus,
    routage,
)
from api.services import generateurs_registre as registre
from api.services import lots as lots_svc

# Le nom d'un objet : 120 caractères au plus, comme celui d'un projet, jamais vide.
NOM_MAX = 120
NOM_VIDE = "Donne un nom à l'objet"
# Sa taille, en mètres, sur chaque côté : d'un centimètre à cent mètres.
TAILLE_MIN, TAILLE_MAX = 0.01, 100.0
REGLE_TAILLE = f"Un nombre entre {refus.nombre(TAILLE_MIN)} et {refus.nombre(TAILLE_MAX)} mètres"
# La taille d'un objet donnée à la main (`dimensions_json.source`), et ce que sa ligne en dit.
A_LA_MAIN = "main"
# La marque de la ligne d'un objet ajouté à la main.
MARQUE = "Ajouté à la main"
AJOUTER = "+ Ajouter un objet"
# Une catégorie de budget pour un objet fait par IA qu'aucun script ne décrit : celle que sa finition prend d'office.
CATEGORIE_PAR_DEFAUT = "prop_moyen"


class AjoutImpossible(RuntimeError):
    """L'ajout est refusé (409). Sans confirmation, le message est la question à poser."""


def facon(nom: str, generateurs: dict | None = None) -> dict:
    """La façon d'un objet ajouté, d'après le type tiré de son nom : par son script quand un script existe pour ce
    type, sinon par IA. {type_objet, voie, generateur, raison}."""
    type_objet = registre.normaliser_type(nom)
    script = registre.trouver_pour_type(type_objet, generateurs)
    if script:
        return {
            "type_objet": type_objet,
            "voie": facons.SCRIPT,
            "generateur": script,
            "raison": routage.PAR_SCRIPT,
        }
    return {
        "type_objet": type_objet,
        "voie": facons.IA,
        "generateur": routage.GENERATEUR_IA,
        "raison": routage.PAR_IA,
    }


def prix(cfg: dict, voie: str, lance: bool) -> int:
    """Ce que commande le clic d'« Ajouter », en crédits : rien tant que la liste n'est pas validée (l'objet la
    rejoint) ; ensuite sa première série de looks, 4 images au tarif de Meshy pour un objet fait par IA, rien par
    script."""
    return facons.prix_ia(cfg)[0] if lance and voie == facons.IA else 0


def question(nom: str | None = None) -> str:
    """Ce que l'ajout demande avant d'agir dans un projet dont l'essai est accepté : l'objet ajouté n'est pas décidé,
    le projet revient en arrière et son essai sera à refaire."""
    quoi = f"« {nom} »" if nom else "cet objet"
    return f"Ajouter {quoi} au projet ? {lots_svc.ESSAI_A_REFAIRE}"


def bouton(conn: sqlite3.Connection, cfg: dict, lot_id: int, objets: list[dict]) -> dict:
    """« + Ajouter un objet » à l'étape Objets, tel que l'API le donne : le bouton de sa fenêtre pour chaque façon que
    le nom tapé peut donner (`boutons`, par IA et par script ; la fenêtre prend celui de `estimation`), chacun avec
    le prix que son clic porte (`corps.prix`) : « Ajouter » avant la validation de la liste, rien ne se paie ;
    ensuite « Ajouter · 12 crédits » par IA, « Ajouter · gratuit » par script, qui le dit quand il dépasserait le
    plafond Meshy et ne se clique pas (`desactive`). `confirmation` : la question à poser d'abord, dans un projet dont
    l'essai est accepté ; `aide` : ce que l'ajout fait, une fois la liste validée."""
    lance = lots_svc.liste_validee(objets)
    boutons = {}
    for voie in (facons.IA, facons.SCRIPT):
        cout = prix(cfg, voie, lance)
        depasse = plafond.depassement(conn, cfg, cout)
        boutons[voie] = {
            "texte": (
                f"Ajouter · {lots_svc.prix_texte(cout)}{plafond.suffixe(depasse)}"
                if lance
                else "Ajouter"
            ),
            "prix": cout,
            "corps": {"prix": cout},
            "desactive": bool(depasse),
        }
    return {
        "texte": AJOUTER,
        "boutons": boutons,
        "confirmation": question() if lance and lots_svc.essai_accepte(conn, lot_id) else None,
        "aide": (
            "La liste est validée : il passe seul par le Look puis la Fabrication, et les autres objets gardent leur "
            "état."
            if lance
            else None
        ),
    }


def estimation(cfg: dict, nom: str) -> dict:
    """La façon que prendra l'objet au nom tapé, avant le clic (la fenêtre d'ajout la dit, et prend le bouton de cette
    façon) : {voie, voie_texte}. Rien n'est enregistré. Sans nom, rien à dire."""
    if not nom.strip():
        return {"voie": None, "voie_texte": None}
    f = facon(nom)
    return {"voie": f["voie"], "voie_texte": facons.texte(f["voie"], cfg)}


def ajouter(
    conn: sqlite3.Connection,
    cfg: dict,
    lot_id: int,
    nom: str,
    dimensions: dict,
    prix_affiche: int | None = None,
    confirme: bool = False,
    cle: str | None = None,
) -> dict:
    """« + Ajouter un objet » : l'objet rejoint la liste, ou, la liste validée, entre au Look avec sa première série
    (voir en tête). Un nom vide est refusé sous son champ (`refus.Refus`) ; le prix que portait le bouton (`prix_affiche`)
    est vérifié (`facons.PrixChange`), le plafond Meshy aussi (`plafond.PlafondDepasse`) ; dans un projet dont l'essai
    est accepté, sans `confirme`, refusé avec la question (`AjoutImpossible`). `cle` : la clé du clic ; envoyé deux
    fois, il rend l'objet ajouté la première fois. Renvoie {objet_id, tache_id} (la série demandée, ou None).
    """
    nom = (nom or "").strip()
    if not nom:
        raise refus.Refus({"nom": NOM_VIDE})
    lot = lots_svc._ligne(conn, lot_id)
    # Les fichiers (les scripts, le style) se lisent avant de prendre la main sur la base.
    generateurs, _ = registre.manifestes()
    f = facon(nom, generateurs)
    manifeste = generateurs.get(f["generateur"] or "") if f["voie"] == facons.SCRIPT else None
    try:
        _, style = references._style_du_lot(conn, lot)
    except references.ReferenceImpossible:
        style = None  # sans style, l'objet rejoint la liste ; ses looks attendront un style
    geste = f"ajouter:{lot_id}"  # la clé d'un clic ne vaut que pour l'ajout dans ce projet
    with db.transaction(conn):
        deja = gestes.deja_fait(conn, cle, geste)
        if deja is not None:
            return deja
        objets = lots_svc.objets_du_lot(conn, lot_id)
        lance = lots_svc.liste_validee(objets)
        cout = prix(cfg, f["voie"], lance)
        facons.verifier_prix(
            prix_affiche, cout, relire="Relis l'étape Objets avant de recommencer."
        )
        plafond.verifier(conn, cfg, cout)
        if lance and lots_svc.essai_accepte(conn, lot_id) and not confirme:
            raise AjoutImpossible(question(nom))
        ordre = db.une(
            conn, "SELECT COALESCE(MAX(ordre), 0) + 1 AS n FROM objets WHERE lot_id = ?", (lot_id,)
        )["n"]
        objet_id = db.inserer(
            conn,
            "objets",
            {
                "lot_id": lot_id,
                "nom": nom,
                "type_objet": f["type_objet"],
                "categorie": (manifeste or {}).get("categorie") or CATEGORIE_PAR_DEFAUT,
                "famille": (manifeste or {}).get("famille") or "props",
                "symetrique": (manifeste or {}).get("symetrique"),
                "dimensions_json": json.dumps(
                    {
                        "largeur": float(dimensions["largeur"]),
                        "profondeur": float(dimensions["profondeur"]),
                        "hauteur": float(dimensions["hauteur"]),
                        "source": A_LA_MAIN,
                    }
                ),
                "voie": f["voie"],
                "raison_voie": f["raison"],
                "generateur": f["generateur"],
                "etape": "references" if lance else "brief",
                "materiaux_json": "[]",
                "parametres_json": "[]",
                "ordre": ordre,
                "ajoute_a_la_main": 1,
            },
        )
        tache_id = None
        if lance and style is not None:
            o = next(x for x in lots_svc.objets_du_lot(conn, lot_id) if x["id"] == objet_id)
            tache_id = references.preparer_dans(conn, cfg, lot_id, o, style)
        evenements.ecrire(
            conn,
            "objet_ajoute",
            accords.dit(nom, None, "ajouté", "ajoutée", " au projet"),
            (
                "Il passe seul par le Look puis la Fabrication."
                if lance
                else "Il rejoint la liste de l'étape Objets."
            ),
            lien=adresses.projet(lot_id, "references" if lance else "brief"),
            lot_id=lot_id,
            objet_id=objet_id,
        )
        lots_svc._touch(conn, lot_id)
        lots_svc.synchroniser_etat(conn, lot_id)
        ajoute = {"objet_id": objet_id, "tache_id": tache_id}
        gestes.noter(conn, cle, geste, ajoute)
    return ajoute
