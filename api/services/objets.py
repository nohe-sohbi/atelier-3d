"""Les objets d'un projet à la main, à l'étape Objets : « + Ajouter un objet » (`ajouter`), et la ligne d'un objet
pas encore parti à la Fabrication, dont la façon et la taille se changent (`changer`, `ligne`).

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

Tant qu'un objet n'est pas parti à la Fabrication, sa ligne propose l'autre façon avec son prix et change sa taille
(largeur, profondeur, hauteur, en mètres), gardée « à la main » (`lots.TAILLE_A_LA_MAIN`). À l'étape Objets, rien ne
se paie : le total prévu suit. Au Look (la liste validée, rien de lancé), ses looks suivent dans le même clic : une
série nouvelle de sa façon, au prix que dit le bouton (4 images par IA, 12 crédits ; 4 versions gratuites par script),
vérifié et sous le plafond Meshy ; le Look ne lui propose plus que les looks de cette façon. Revenu à une façon ou à
une taille dont une série existe déjà, il la retrouve sans rien payer (« Passer par IA · gratuit », « Changer la
taille · gratuit », `references.serie_a_sa_taille`, la règle de ce que le Look montre) ; sinon, une série nouvelle, au
prix dit. Parti à la
Fabrication, sa façon se change depuis sa carte (api/services/facons.py), sa taille ne se change plus.
"""

from __future__ import annotations

import json
import sqlite3

from api import db
from api.services import (
    accords,
    adresses,
    evenements,
    fabrication,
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
# La marque de la ligne d'un objet ajouté à la main.
MARQUE = "Ajouté à la main"
AJOUTER = "+ Ajouter un objet"
# Une catégorie de budget pour un objet fait par IA qu'aucun script ne décrit : celle que sa finition prend d'office.
CATEGORIE_PAR_DEFAUT = "prop_moyen"


class AjoutImpossible(RuntimeError):
    """L'ajout est refusé (409). Sans confirmation, le message est la question à poser."""


def _titre(m: dict) -> str:
    return str(m.get("titre") or m.get("nom") or "")


def refus_de_taille(m: dict, taille: dict) -> dict[str, str]:
    """Sous chaque côté qu'un script ne sait pas faire, sa règle (`fabrication.taille_hors_script`) : « Entre 0,4 et
    1,4 mètres pour le script « Amphore » », « Largeur et profondeur égales pour le script « Amphore » ». Vide quand
    il sait faire cette taille."""
    return {
        f"dimensions.{cote}": f"{regle[0].upper()}{regle[1:]} pour le script « {_titre(m)} »"
        for cote, regle in fabrication.taille_hors_script(m, taille)
    }


def _taille_pour_le_script(m: dict, taille: dict) -> None:
    """Passer par script un objet dont la taille donnée à la main n'est pas une taille que son script sait faire :
    refusé avec sa règle (ValueError), avant de rien dépenser."""
    hors = fabrication.taille_hors_script(m, taille)
    if hors:
        regles = " ; ".join(
            regle if regle.startswith("largeur") else f"{cote} {regle}" for cote, regle in hors
        )
        raise ValueError(
            f"sa taille ne se fait pas par le script « {_titre(m)} » : {regles} ; change d'abord sa taille"
        )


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
    # Fait par son script, une taille qu'il ne sait pas faire est refusée sous son champ, avant de rien dépenser.
    if manifeste is not None:
        champs = refus_de_taille(manifeste, dimensions)
        if champs:
            raise refus.Refus(champs)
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
                        "source": lots_svc.TAILLE_A_LA_MAIN,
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


# --- la ligne d'un objet : sa façon et sa taille, tant qu'il n'est pas parti à la Fabrication -------------------

TAILLE_FIGEE = (
    "la taille d'un objet lancé ne se change plus : il est fabriqué à celle-ci (refais-le depuis sa carte pour "
    "repartir du Look)"
)
AU_LOOK_PAR_IA_OU_SCRIPT = "au Look, un objet se fait par IA ou par script"
DECOCHE_AU_LOOK = "coche-le d'abord : il n'est pas dans le projet, ses looks ne se redessinent pas"
EN_PREPARATION = "ses looks se préparent : attends qu'ils arrivent pour le changer"


def _au_look(o: dict) -> bool:
    """L'objet est au Look : sa liste validée, il n'est pas parti à la Fabrication. Ses looks suivent ce qui change."""
    return o["etape"] == "references"


def prix_au_look(cfg: dict, voie: str) -> int:
    """Ce que commande une série nouvelle de looks pour un objet de cette façon : 4 images au tarif de Meshy par IA,
    rien par script (Blender dessine ses versions)."""
    return facons.prix_ia(cfg)[0] if voie == facons.IA else 0


def _autres_facons(o: dict, generateurs: dict | None) -> list[str]:
    """Les façons que sa ligne propose à l'objet, à part la sienne : par IA, et par script quand un script existe pour
    son type ; un objet « à créer » passe par IA ; un objet réutilisé ou hors périmètre n'en a pas.
    """
    if o["voie"] in (facons.IA, facons.SCRIPT, "a_creer", *routage.VOIES_PAS_CONSTRUITES):
        possibles = [facons.IA] + ([facons.SCRIPT] if facons.script_pour(o, generateurs) else [])
        return [v for v in possibles if v != o["voie"]]
    return []


def ligne(conn: sqlite3.Connection, cfg: dict, o: dict, generateurs: dict | None = None) -> dict:
    """Ce que la ligne d'un objet propose de changer, avec ce que chaque clic commande. `facons` : les autres façons
    qu'il peut prendre ; à l'étape Objets, la façon et son prix (« Par IA · 42 crédits »), rien ne se paie au clic ; au
    Look, le clic commande sa série nouvelle (« Passer par IA · 12 crédits », « Passer par script · gratuit »), qu'il
    porte (`corps.prix`). `changer_taille` : le bouton qui enregistre sa taille (« Changer la taille », au Look
    « Changer la taille · 12 crédits » pour un objet fait par IA), avec, au Look, les tailles où une série de sa façon
    l'attend déjà et leur bouton gratuit (`tailles_retrouvees`) ; None quand elle ne se change plus. Un bouton qui
    ferait passer le plafond Meshy le dit et ne se clique pas (`desactive`). Rien pour un objet parti à la
    Fabrication, ni pour un objet décoché au Look."""
    if o["etape"] == "brief":
        facons_ = [
            {"texte": facons.texte(v, cfg), "voie": v} for v in _autres_facons(o, generateurs)
        ]
        return {"facons": facons_, "changer_taille": {"texte": "Changer la taille", "corps": {}}}
    if not _au_look(o) or o["retire"]:
        return {"facons": [], "changer_taille": None}
    images, objet_3d = facons.prix_ia(cfg)
    facons_ = []
    for v in _autres_facons(o, generateurs):
        # Une série de cette façon existe déjà à sa taille : elle revient, sans rien payer.
        retrouvee = _serie_retrouvee(conn, o, v)
        cout = 0 if retrouvee else prix_au_look(cfg, v)
        depasse = plafond.depassement(conn, cfg, cout)
        if retrouvee:
            aide = (
                f"Ses {retrouvee['n']} images, déjà payées, reviennent ; puis l'objet "
                f"({lots_svc.prix_texte(objet_3d)}) quand tu lances sa fabrication."
                if v == facons.IA
                else f"Ses {retrouvee['n']} versions reviennent."
            )
        else:
            aide = (
                f"{references.PAR_SERIE} images maintenant ({lots_svc.prix_texte(images)}), puis l'objet "
                f"({lots_svc.prix_texte(objet_3d)}) quand tu lances sa fabrication."
                if v == facons.IA
                else f"Blender dessine {references.PAR_SERIE} versions, sans crédit."
            )
        facons_.append(
            {
                "texte": f"Passer {facons.NOMS[v]} · {lots_svc.prix_texte(cout)}{plafond.suffixe(depasse)}",
                "voie": v,
                "prix": cout,
                "corps": {"voie": v, "prix": cout},
                "aide": aide,
                "desactive": bool(depasse),
            }
        )
    cout = prix_au_look(cfg, o["voie"])
    depasse = plafond.depassement(conn, cfg, cout)
    taille = {
        "texte": f"Changer la taille · {lots_svc.prix_texte(cout)}{plafond.suffixe(depasse)}",
        "prix": cout,
        "corps": {"prix": cout},
        "aide": (
            f"Ses {references.PAR_SERIE} images se redessinent à cette taille."
            if o["voie"] == facons.IA
            else f"Ses {references.PAR_SERIE} versions se redessinent à cette taille, sans crédit."
        ),
        "desactive": bool(depasse),
        # Les tailles où une série de sa façon l'attend déjà : la fenêtre prend ce bouton quand la taille tapée est
        # l'une d'elles, et le clic porte ce prix.
        "tailles_retrouvees": _tailles_retrouvees(conn, o),
    }
    return {"facons": facons_, "changer_taille": taille}


def _a_cette_taille(o: dict, taille: dict) -> dict:
    """L'objet tel qu'il serait, sa taille changée à la main pour `taille`."""
    return {**o, "dimensions": {**taille, "source": lots_svc.TAILLE_A_LA_MAIN}}


def _tailles_retrouvees(conn: sqlite3.Connection, o: dict) -> list[dict]:
    """Les autres tailles où l'objet retrouverait sans rien payer une série de sa façon (`references.serie_a_sa_taille`,
    la règle de ce que le Look montre), chacune avec le bouton de la fenêtre : « Changer la taille · gratuit ».
    """
    genre = references.genre_de(o)
    if genre is None:
        return []
    retrouvees = []
    for t in references.tailles_des_series(conn, o["id"], genre):
        if references.meme_taille(t, references.taille_de(o)):
            continue
        s = references.serie_a_sa_taille(conn, _a_cette_taille(o, t), genre)
        if s is None:
            continue
        retrouvees.append(
            {
                "taille": t,
                "texte": "Changer la taille · gratuit",
                "prix": 0,
                "corps": {"prix": 0},
                "aide": (
                    f"Ses {s['n']} images à cette taille, déjà payées, reviennent."
                    if genre == "images"
                    else f"Ses {s['n']} versions à cette taille reviennent."
                ),
                "desactive": False,
            }
        )
    return retrouvees


def _serie_retrouvee(conn: sqlite3.Connection, o: dict, voie: str) -> dict | None:
    """La série de looks que l'objet retrouverait en passant par cette façon, au Look, à sa taille d'aujourd'hui
    (`references.serie_a_sa_taille` : ce que le Look lui montrerait), ou None."""
    apres = {**o, "voie": voie}
    genre = references.genre_de(apres)
    return references.serie_a_sa_taille(conn, apres, genre) if genre else None


def changer(
    conn: sqlite3.Connection,
    cfg: dict,
    lot_id: int,
    objet_id: int,
    voie: str | None = None,
    dimensions: dict | None = None,
    prix_affiche: int | None = None,
) -> int | None:
    """La ligne d'un objet pas encore parti à la Fabrication : sa façon (`voie`) et sa taille (`dimensions`, en mètres,
    gardée « à la main »), voir en tête. À l'étape Objets, rien ne se paie. Au Look, ses looks suivent : une série
    nouvelle de sa façon, au prix que portait le bouton (`prix_affiche` ; sans lui, rien n'est vérifié), sous le
    plafond Meshy ; le look choisi, qui ne vaut plus, est oublié. Refusé (`facons.ChangementImpossible`) pour un objet
    parti à la Fabrication, décoché au Look, ou dont les looks se préparent ; par script, refusé quand aucun script ne
    sait le construire. L'objet se relit, change et sa série se demande dans une seule transaction : un double clic
    ne commande qu'une série. Renvoie la série demandée, ou None."""
    lot = lots_svc._ligne(conn, lot_id)
    # Les fichiers (les scripts, le style) se lisent avant de prendre la main sur la base.
    generateurs, _ = registre.manifestes()
    try:
        _, style = references._style_du_lot(conn, lot)
    except references.ReferenceImpossible:
        style = None
    with db.transaction(conn):
        o = next((x for x in lots_svc.objets_du_lot(conn, lot_id) if x["id"] == objet_id), None)
        if o is None:
            raise lots_svc.LotIntrouvable(f"objet {objet_id} introuvable dans le projet {lot_id}")
        if lots_svc.est_lance(o) or o["etape"] not in ("brief", "references"):
            raise facons.ChangementImpossible(
                facons.PAR_LA_CARTE if voie is not None else TAILLE_FIGEE
            )
        au_look = _au_look(o)
        if au_look and o["retire"]:
            raise facons.ChangementImpossible(DECOCHE_AU_LOOK)
        if au_look and voie == "a_creer":
            raise facons.ChangementImpossible(AU_LOOK_PAR_IA_OU_SCRIPT)
        champs: dict = {}
        if voie is not None and (voie != o["voie"] or not au_look):
            # Par script, c'est le script du type de l'objet qui le construit (pas ce qui le fabriquait avant).
            generateur = None if voie == "a_creer" else facons.generateur_de(o, voie, generateurs)
            if voie == facons.SCRIPT and generateur is None:
                raise ValueError(
                    "aucun script ne sait construire cet objet : il ne se fait pas par script"
                )
            champs.update(
                voie=voie,
                voie_forcee=1,
                raison_voie=routage.RAISONS_A_LA_MAIN[voie],
                generateur=generateur,
            )
        if dimensions is not None and not (
            au_look and references.meme_taille(o["dimensions"], dimensions)
        ):
            champs["dimensions_json"] = json.dumps(
                {
                    "largeur": float(dimensions["largeur"]),
                    "profondeur": float(dimensions["profondeur"]),
                    "hauteur": float(dimensions["hauteur"]),
                    "source": lots_svc.TAILLE_A_LA_MAIN,
                }
            )
        if not champs:
            return None
        # Fait par son script, sa taille donnée à la main doit être une taille que son script sait faire : refusée
        # sous son champ au changement de taille, avec sa règle au passage par script.
        manifeste = (
            generateurs.get(champs.get("generateur", o["generateur"]) or "")
            if champs.get("voie", o["voie"]) == facons.SCRIPT
            else None
        )
        if manifeste is not None and dimensions is not None:
            refuses = refus_de_taille(manifeste, dimensions)
            if refuses:
                raise refus.Refus(refuses)
        elif manifeste is not None and "voie" in champs:
            a_la_main = lots_svc.taille_a_la_main(o)
            if a_la_main is not None:
                _taille_pour_le_script(
                    manifeste, dict(zip(("largeur", "profondeur", "hauteur"), a_la_main))
                )
        relooke = au_look and style is not None
        # Revenu à une façon et à une taille dont une série existe déjà, l'objet la retrouve sans rien payer (la règle
        # de ce que le Look montre) ; sinon, une série nouvelle, au prix dit.
        apres = {**o, "voie": champs.get("voie", o["voie"])}
        if dimensions is not None and "dimensions_json" in champs:
            apres = _a_cette_taille(apres, {k: float(dimensions[k]) for k in references.COTES})
        genre_apres = references.genre_de(apres)
        retrouvee = (
            references.serie_a_sa_taille(conn, apres, genre_apres)
            if relooke and genre_apres
            else None
        )
        if relooke:
            if references._tache_active(conn, objet_id) is not None:
                raise facons.ChangementImpossible(EN_PREPARATION)
            cout = 0 if retrouvee else prix_au_look(cfg, champs.get("voie", o["voie"]))
            facons.verifier_prix(
                prix_affiche, cout, relire="Relis l'étape Objets avant de recommencer."
            )
            plafond.verifier(conn, cfg, cout)
            # Le look choisi était d'une autre façon ou d'une autre taille : il ne vaut plus.
            champs["reference_id"] = None
        colonnes = ", ".join(f"{k} = ?" for k in champs)
        conn.execute(f"UPDATE objets SET {colonnes} WHERE id = ?", (*champs.values(), objet_id))
        lots_svc._touch(conn, lot_id)
        tache_id = None
        if relooke:
            o = next(x for x in lots_svc.objets_du_lot(conn, lot_id) if x["id"] == objet_id)
            if not retrouvee:
                tache_id = references.preparer_dans(conn, cfg, lot_id, o, style)
            evenements.ecrire(
                conn,
                "ligne_changee",
                f"{o['nom']} : ses looks {'reviennent' if retrouvee else 'se redessinent'}",
                (
                    f"Il passe {facons.NOMS[voie]}."
                    if "voie" in champs
                    else "Sa taille a changé sur sa ligne."
                ),
                lien=adresses.projet(lot_id, "references"),
                lot_id=lot_id,
                objet_id=objet_id,
            )
        lots_svc.synchroniser_etat(conn, lot_id)
    return tache_id
