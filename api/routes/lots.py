"""Écrans Lots et Brief : lots, objets proposés, voies, demande pour Claude Code, validation du brief."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from api.dependances import Config, Db
from api.services import (
    avis,
    brief,
    demandes,
    essai,
    fabrication,
    facons,
    generateurs_registre,
    pack,
    plafond,
    references,
    refus,
    validation,
)
from api.services import generation as generation_svc
from api.services import lots as lots_svc
from api.services import objets as objets_svc

router = APIRouter(prefix="/lots", tags=["lots"])
# Les façons où un objet se dit par ses pièces : à créer (laquelle manque d'un script), « mixte » (une liste d'avant).
VOIES_EN_PIECES = ("a_creer", "mixte")
Groupe = Literal["tous", "en_cours", "termines", "brouillons", "archives", "a_toi"]
Etape = Literal["brief", "references", "generation", "revue", "essai", "jeu"]


class _Modele(BaseModel):
    model_config = ConfigDict(extra="ignore")


class LotIn(_Modele):
    nom: str = Field("", max_length=lots_svc.NOM_MAX)
    theme: str = Field("", max_length=80)
    besoin: str = Field("", max_length=brief.BESOIN_MAX)
    style_id: int | None = None


class DemandeEnvisagee(_Modele):
    # Ce que Créer va envoyer : la demande tapée et le style choisi.
    besoin: str = Field("", max_length=brief.BESOIN_MAX)
    style_id: int | None = None


class LotModif(_Modele):
    # 120 caractères au plus ; vide ou fait d'espaces, le service le refuse (« Donne un nom au projet »).
    nom: str | None = Field(None, max_length=lots_svc.NOM_MAX)
    theme: str | None = Field(None, max_length=80)
    besoin: str | None = Field(None, max_length=brief.BESOIN_MAX)
    style_id: int | None = None


class FabricationIn(_Modele):
    objet_id: int
    # Le prix que le bouton cliqué affichait, en crédits : le geste est refusé si ce n'est plus le sien.
    prix: int | None = Field(None, ge=0)


class PrixIn(_Modele):
    # Le prix que le bouton cliqué affichait, en crédits : le geste est refusé si ce n'est plus le sien.
    prix: int | None = Field(None, ge=0)


class DecisionIn(_Modele):
    decision: Literal["garder", "jeter", "refaire", "corriger", "annuler"]
    motif: str | None = Field(None, max_length=40)
    notes: list[str] = Field(
        default_factory=list,
        max_length=20,
        json_schema_extra=refus.phrases(
            too_long="{max_length} défauts pointés au plus ({actual_length} aujourd'hui)"
        ),
    )
    texte: str | None = Field(None, max_length=600)
    # « Revenir dessus » sur un projet dont l'essai est accepté : la confirmation de la question de l'écran.
    confirme: bool = False


# La taille d'un objet, en mètres : chaque côté d'un centimètre à cent mètres (« Un nombre entre 0,01 et 100 mètres »).
_COTE = {
    "ge": objets_svc.TAILLE_MIN,
    "le": objets_svc.TAILLE_MAX,
    "json_schema_extra": refus.phrases(
        greater_than_equal=objets_svc.REGLE_TAILLE, less_than_equal=objets_svc.REGLE_TAILLE
    ),
}


class TailleIn(_Modele):
    largeur: float = Field(..., **_COTE)
    profondeur: float = Field(..., **_COTE)
    hauteur: float = Field(..., **_COTE)


class ObjetModif(_Modele):
    retenu: bool | None = None
    # Sa façon et sa taille, en mètres, tant qu'il n'est pas parti à la Fabrication.
    voie: Literal["ia", "code", "a_creer"] | None = None
    dimensions: TailleIn | None = None
    # La case qui pose sa question (un objet lancé décoché, l'essai accepté) : la confirmation de l'écran.
    confirme: bool = False
    # Au Look, le prix que portait le bouton (la série nouvelle de ses looks) : refusé si ce n'est plus le sien.
    prix: int | None = Field(None, ge=0)


class AjoutIn(_Modele):
    # 120 caractères au plus ; vide ou fait d'espaces, le service le refuse (« Donne un nom à l'objet »).
    nom: str = Field("", max_length=objets_svc.NOM_MAX)
    dimensions: TailleIn
    # Le prix que le bouton cliqué affichait, en crédits : le geste est refusé si ce n'est plus le sien.
    prix: int | None = Field(None, ge=0)
    # Dans un projet dont l'essai est accepté : la confirmation de la question de l'écran.
    confirme: bool = False


class PropositionIn(_Modele):
    # La demande dont venait la liste reproposée que l'écran montrait (l'id de sa tâche).
    proposition: int | None = None


class NomIn(_Modele):
    nom: str = Field("", max_length=objets_svc.NOM_MAX)


class RetraitIn(_Modele):
    # « Retirer du projet », « Remettre dans le projet » : la confirmation de la question de l'écran.
    confirme: bool = False


class FaconIn(_Modele):
    # « Refaire par IA », « Refaire par script » : la façon voulue, et la confirmation de la question de l'écran.
    voie: Literal["ia", "code"]
    confirme: bool = False
    # Le prix que le bouton cliqué affichait, en crédits : le geste est refusé si ce n'est plus le sien.
    prix: int | None = Field(None, ge=0)


class LogicielIn(_Modele):
    logiciel: Literal["aucun", "godot", "unity", "unreal"]


def _erreurs(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except lots_svc.LotIntrouvable as e:
        raise HTTPException(404, str(e)) from e
    except (
        lots_svc.BriefIncomplet,
        lots_svc.ArchivageImpossible,
        lots_svc.RetraitImpossible,
        facons.ChangementImpossible,
        facons.PrixChange,
        objets_svc.AjoutImpossible,
        plafond.PlafondDepasse,
        avis.AvisImpossible,
        validation.DecisionImpossible,
        references.ReferenceImpossible,
        essai.EssaiImpossible,
        pack.PackImpossible,
    ) as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.get("")
def lister(conn: Db, groupe: Groupe = "tous") -> dict:
    return lots_svc.lister(conn, groupe)


@router.post("", status_code=201)
def creer(lot: LotIn, conn: Db) -> dict:
    return _erreurs(lots_svc.creer, conn, lot.nom, lot.theme, lot.besoin, lot.style_id)


@router.post("/estimation-proposition")
def estimation_proposition(corps: DemandeEnvisagee, conn: Db, cfg: Config) -> dict:
    """Créer : le prix de « Proposer les objets » avant le clic, par la règle de « Proposer la liste » (en simulé « ·
    simulé, gratuit », en réel le prix au plus d'un appel à Claude pour cette demande dans ce style), et celui de
    « Réessayer » après un envoi raté, qui renvoie la même demande. Rien n'est enregistré ni demandé à Claude.
    """
    lot = {"style_id": corps.style_id, "besoin": corps.besoin, "theme": ""}
    return {
        "proposer": brief.bouton(conn, cfg, lot, [], "Proposer les objets"),
        "reessayer": brief.bouton(conn, cfg, lot, [], "Réessayer"),
    }


@router.get("/{lot_id}")
def lire(lot_id: int, conn: Db, etape: Etape = "brief") -> dict:
    return _erreurs(lots_svc.en_tete, conn, lot_id, etape)


@router.patch("/{lot_id}")
def modifier(lot_id: int, champs: LotModif, conn: Db) -> dict:
    return _erreurs(lots_svc.modifier, conn, lot_id, champs.model_dump(exclude_none=True))


@router.post("/{lot_id}/dupliquer", status_code=201)
def dupliquer(
    lot_id: int,
    conn: Db,
    cle: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict:
    """« Dupliquer le projet » : la copie (« Taverne (copie) », puis « Taverne (copie 2) »…). La clé du clic, tirée par
    l'écran, part dans l'en-tête Idempotency-Key : le même clic envoyé deux fois rend la même copie, faite une fois ;
    sans clé, chaque envoi fait sa copie."""
    return _erreurs(lots_svc.dupliquer, conn, lot_id, cle)


@router.post("/{lot_id}/archiver")
def archiver(lot_id: int, conn: Db) -> dict:
    """« Archiver ce projet » : sous le filtre « Archivés » seulement (409 tant qu'un travail du projet tourne, ou
    quand il garde un objet)."""
    return _erreurs(lots_svc.archiver, conn, lot_id)


@router.post("/{lot_id}/desarchiver")
def desarchiver(lot_id: int, conn: Db) -> dict:
    """« Désarchiver » : le projet revient à l'étape où il en était."""
    return _erreurs(lots_svc.desarchiver, conn, lot_id)


@router.post("/{lot_id}/proposition", status_code=202)
def proposition(lot_id: int, conn: Db, cfg: Config) -> dict:
    tache_id = _erreurs(brief.proposer, conn, cfg, lot_id)
    return {"tache_id": tache_id}


@router.post("/{lot_id}/proposition/appliquer")
def appliquer_proposition(
    lot_id: int, conn: Db, cfg: Config, corps: PropositionIn | None = None
) -> dict:
    """« Reproposer » : la liste reproposée qui attendait remplace celle de l'étape Objets ; les choix qu'elle
    annonçait se perdent. Renvoie l'étape Objets relue."""
    _erreurs(brief.appliquer_en_attente, conn, lot_id, corps.proposition if corps else None)
    return _erreurs(_objets, conn, cfg, lot_id)


@router.post("/{lot_id}/proposition/oublier")
def oublier_proposition(
    lot_id: int, conn: Db, cfg: Config, corps: PropositionIn | None = None
) -> dict:
    """« Annuler » : la liste reproposée qui attendait est laissée ; rien ne change. Renvoie l'étape Objets relue."""
    _erreurs(brief.oublier_en_attente, conn, lot_id, corps.proposition if corps else None)
    return _erreurs(_objets, conn, cfg, lot_id)


def _objets(conn, cfg: dict, lot_id: int) -> dict:
    lot = lots_svc._ligne(conn, lot_id)
    objets = lots_svc.objets_du_lot(conn, lot_id)
    generateurs, _ = generateurs_registre.manifestes()
    for o in objets:
        # La façon de fabriquer l'objet, avec son prix : « Par IA · 42 crédits », « Par script · gratuit ».
        o["voie_texte"] = facons.texte(o["voie"], cfg)
        # Ses pièces ne comptent que tant qu'il est à créer (ou « mixte », d'une liste d'avant) : fait par IA ou par
        # script, il se fabrique d'un seul tenant, et sa ligne n'en parle plus. Elles restent en base.
        if o["voie"] not in VOIES_EN_PIECES:
            o["pieces"] = []
        # Tant qu'il n'est pas parti à la Fabrication : les autres façons qu'il peut prendre, et sa taille, chacune avec
        # ce que son clic commande (au Look, la série nouvelle de ses looks).
        o.update(objets_svc.ligne(conn, cfg, o, generateurs))
        if o["dimensions"]:
            # D'où vient sa taille, dit à l'écran : « du style », « proposée par Claude », « à la main ».
            o["dimensions"] = {
                **o["dimensions"],
                "origine": lots_svc.ORIGINES_TAILLE.get(o["dimensions"].get("source")),
            }
        # Décrit par l'utilisateur (« + Ajouter un objet ») : sa ligne le dit.
        o["marque"] = objets_svc.MARQUE if o["ajoute_a_la_main"] else None
        # Recocher un objet retiré d'un projet dont l'essai est accepté : la question à poser d'abord.
        o["confirmation_remise"] = (
            lots_svc.question_remise(conn, lot_id, o["nom"]) if o["retire"] else None
        )
        # Le décocher : un objet lancé sort du projet, et la question dit ce qui est perdu (« 42 crédits dépensés pour
        # lui ne reviennent pas ») ; dans un projet dont l'essai est accepté, qu'il sera à refaire.
        o["confirmation_retrait"] = (
            None if o["retire"] else lots_svc.question_decoche(conn, lot_id, o)
        )
    tache = None
    if lot["proposition_tache_id"]:
        from api.services import taches

        try:
            t = taches.lire_tache(conn, lot["proposition_tache_id"])
            tache = {
                "id": t["id"],
                "etat": t["etat"],
                "erreur": taches.en_clair(t["erreur"]),
                # « Claude écrit ta liste… » tant qu'il n'a pas répondu : l'écran le dit tel quel.
                "texte": brief.texte_attente(t["etat"]),
            }
        except taches.TacheIntrouvable:
            tache = None
    # La liste affichée vient de la dernière proposition : simulée si son appel à Claude l'était.
    derniere = conn.execute(
        "SELECT simule FROM couts WHERE service = 'claude' AND type = 'brief' AND lot_id = ? "
        "ORDER BY id DESC LIMIT 1",
        (lot_id,),
    ).fetchone()
    simule = bool(derniere and derniere["simule"])
    return {
        "lot_id": lot_id,
        "objets": objets,
        # Le prix d'un objet fait par IA, au tarif de Meshy : la même règle que ses boutons.
        "resume": lots_svc.resume_brief(objets, facons.prix_de(facons.IA, cfg)),
        "proposition": tache,
        "simule": bool(simule) and bool(objets),
        # « Choisir les looks · 24 crédits », ou « Looks déjà demandés · Les voir » une fois tout demandé.
        "looks": references.bouton_looks(conn, cfg, lot_id, objets),
        # « Proposer la liste · simulé, gratuit » ; en réel, son prix au plus (« · 0,12 $ au plus »).
        "proposer": brief.bouton(conn, cfg, lot, objets),
        # « + Ajouter un objet » : le bouton de sa fenêtre, par façon, avec son prix (« Ajouter · 12 crédits »).
        "ajout": objets_svc.bouton(conn, cfg, lot_id, objets),
        # Une liste reproposée qui ferait perdre un choix attend : « 1 choix sera perdu : … », « Reproposer », « Annuler ».
        "reproposition": brief.reproposition(lot, objets),
    }


@router.get("/{lot_id}/objets")
def objets(lot_id: int, conn: Db, cfg: Config) -> dict:
    return _erreurs(_objets, conn, cfg, lot_id)


@router.patch("/{lot_id}/objets/{objet_id}")
def modifier_objet(lot_id: int, objet_id: int, corps: ObjetModif, conn: Db, cfg: Config) -> dict:
    """La ligne d'un objet à l'étape Objets : sa façon et sa taille, tant qu'il n'est pas parti à la Fabrication (au
    Look, la série nouvelle de ses looks part au prix du bouton, `prix`) ; sa case, qui le retire du projet ou l'y
    remet (sa question confirmée, `confirme`). Renvoie l'étape Objets relue."""
    if corps.voie is not None or corps.dimensions is not None:
        _erreurs(
            objets_svc.changer,
            conn,
            cfg,
            lot_id,
            objet_id,
            corps.voie,
            corps.dimensions.model_dump() if corps.dimensions else None,
            corps.prix,
        )
    if corps.retenu is not None:
        _erreurs(lots_svc.retenir_objet, conn, lot_id, objet_id, corps.retenu, corps.confirme)
    return _erreurs(_objets, conn, cfg, lot_id)


@router.post("/{lot_id}/objets", status_code=201)
def ajouter_objet(
    lot_id: int,
    corps: AjoutIn,
    conn: Db,
    cfg: Config,
    cle: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict:
    """« + Ajouter un objet » : un nom et une taille en mètres. Avant la validation de la liste, l'objet la rejoint ;
    ensuite, il entre au Look et sa première série de looks se commande, au prix que portait le bouton (`prix`, refusé
    s'il a changé). Dans un projet dont l'essai est accepté, sans confirmation : 409 avec la question. La clé du clic
    (Idempotency-Key) : le même clic envoyé deux fois n'ajoute qu'un objet. Renvoie l'étape Objets et `ajoute`.
    """
    ajoute = _erreurs(
        objets_svc.ajouter,
        conn,
        cfg,
        lot_id,
        corps.nom,
        corps.dimensions.model_dump(),
        corps.prix,
        corps.confirme,
        cle,
    )
    return {**_erreurs(_objets, conn, cfg, lot_id), "ajoute": ajoute}


@router.post("/{lot_id}/estimation-ajout")
def estimation_ajout(lot_id: int, corps: NomIn, conn: Db, cfg: Config) -> dict:
    """La fenêtre d'ajout, le nom tapé : la façon que l'objet prendra, avec son prix (« Par IA · 42 crédits »). Rien
    n'est enregistré."""
    _erreurs(lots_svc._ligne, conn, lot_id)
    return objets_svc.estimation(cfg, corps.nom)


@router.post("/{lot_id}/objets/{objet_id}/retirer")
def retirer_objet(lot_id: int, objet_id: int, conn: Db, corps: RetraitIn | None = None) -> dict:
    """« Retirer du projet » un objet en échec : le projet avance sans lui, rien n'est dépensé. Sans confirmation,
    409 avec la question à poser."""
    return _erreurs(
        lots_svc.retirer_objet,
        conn,
        lot_id,
        objet_id,
        corps.confirme if corps else False,
    )


@router.post("/{lot_id}/objets/{objet_id}/remettre")
def remettre_objet(lot_id: int, objet_id: int, conn: Db, corps: RetraitIn | None = None) -> dict:
    """« Remettre dans le projet » un objet retiré depuis la Fabrication : il y revient en échec. Dans un projet dont
    l'essai est accepté, sans confirmation : 409 avec la question à poser."""
    return _erreurs(
        lots_svc.remettre_objet,
        conn,
        lot_id,
        objet_id,
        corps.confirme if corps else False,
    )


@router.post("/{lot_id}/objets/{objet_id}/facon", status_code=202)
def changer_de_facon(lot_id: int, objet_id: int, corps: FaconIn, conn: Db, cfg: Config) -> dict:
    """« Refaire par IA », « Refaire par script » : un objet en échec ou jeté repart par l'autre façon, au prix
    affiché. Il revient au Look, où ses 4 propositions se préparent (202 avec leur tâche). Sans confirmation, 409
    avec la question à poser ; 409 aussi pour un objet retiré, ou pendant qu'un travail tourne pour lui.
    """
    tache_id = _erreurs(
        facons.changer,
        conn,
        cfg,
        lot_id,
        objet_id,
        corps.voie,
        corps.confirme,
        corps.prix,
    )
    return {"tache_id": tache_id}


@router.get("/{lot_id}/objets/{objet_id}/demande")
def demande(lot_id: int, objet_id: int, conn: Db) -> dict:
    return _erreurs(demandes.etat, conn, lot_id, objet_id)


@router.post("/{lot_id}/objets/{objet_id}/demande", status_code=201)
def ecrire_demande(lot_id: int, objet_id: int, conn: Db) -> dict:
    return _erreurs(demandes.ecrire, conn, lot_id, objet_id)


@router.post("/{lot_id}/valider-brief")
def valider_brief(lot_id: int, conn: Db, cfg: Config, corps: PrixIn | None = None) -> dict:
    """« Choisir les looks » : les objets passent au Look et leurs 4 premières propositions se préparent ; renvoie
    l'en-tête du projet. Le prix du bouton part avec le clic (`prix`) : 409 « Le prix a changé » s'il n'est plus le
    sien ; sans prix, rien n'est vérifié. Recliqué une fois les looks demandés, rien ne change ni ne se paie.
    """
    _erreurs(references.choisir_les_looks, conn, cfg, lot_id, corps.prix if corps else None)
    return _erreurs(lots_svc.en_tete, conn, lot_id, "references")


@router.post("/{lot_id}/fabriquer", status_code=202)
def fabriquer(lot_id: int, corps: FabricationIn, conn: Db, cfg: Config) -> dict:
    """« Refaire » un objet depuis sa carte, à la Fabrication : une nouvelle fabrication avec le look choisi (le
    lancement du projet se fait depuis le Look). 409 quand l'objet ne peut pas être fabriqué, et quand le bouton
    cliqué affichait un autre prix (`prix`) que celui du geste : rien n'est lancé."""
    try:
        return {
            "taches": _erreurs(
                generation_svc.refaire, conn, cfg, lot_id, corps.objet_id, corps.prix
            )
        }
    except fabrication.FabricationImpossible as e:
        raise HTTPException(409, str(e)) from e


@router.get("/{lot_id}/generation")
def generation(lot_id: int, conn: Db, cfg: Config) -> dict:
    return _erreurs(generation_svc.vue, conn, cfg, lot_id)


@router.get("/{lot_id}/appliquer-style")
def appliquer_style(lot_id: int, conn: Db, cfg: Config, style_id: int = Query(...)) -> dict:
    """« Appliquer la v2 » : ce qu'il faudrait refaire, et son prix au tarif de Meshy (rien n'est appliqué)."""
    return _erreurs(lots_svc.estimation_appliquer_style, conn, cfg, lot_id, style_id)


@router.get("/{lot_id}/validation")
def valider(lot_id: int, conn: Db, cfg: Config) -> dict:
    """Validation : les objets fabriqués, leurs vérifications et leur verdict, leurs fichiers, l'avis de l'IA, et ce
    qui reste à décider."""
    return _erreurs(validation.vue, conn, lot_id, cfg)


@router.get("/{lot_id}/essai")
def voir_essai(lot_id: int, conn: Db) -> dict:
    """Essai : les objets gardés ensemble, le verdict de l'app sur l'ensemble, et si l'essai peut être accepté."""
    return _erreurs(essai.vue, conn, lot_id)


@router.post("/{lot_id}/essai/accepter")
def accepter_essai(lot_id: int, conn: Db, cfg: Config) -> dict:
    """« Récupérer pour mon jeu » : l'essai est accepté, le projet passe à l'étape Jeu et son pack se prépare (409 avec
    la raison sinon)."""
    return _erreurs(essai.accepter, conn, cfg, lot_id)


@router.get("/{lot_id}/jeu")
def jeu(lot_id: int, conn: Db) -> dict:
    """Jeu : le logiciel choisi, son pack (contenu, vérification finale, téléchargement), les autres packs prêts."""
    return _erreurs(pack.vue, conn, lot_id)


@router.post("/{lot_id}/jeu/logiciel")
def choisir_logiciel(
    lot_id: int, corps: LogicielIn, conn: Db, cfg: Config, response: Response
) -> dict:
    """« Pour quel logiciel ? » : 202 avec la tâche quand son pack se prépare, 200 avec l'écran sinon."""
    tache_id = _erreurs(pack.choisir_logiciel, conn, cfg, lot_id, corps.logiciel)
    if tache_id is None:
        return _erreurs(pack.vue, conn, lot_id)
    response.status_code = 202
    return {"tache_id": tache_id}


@router.post("/{lot_id}/jeu/preparer", status_code=202)
def preparer_pack(lot_id: int, conn: Db, cfg: Config) -> dict:
    """« Préparer le pack » ou « Réessayer » : la préparation du pack du logiciel choisi."""
    return {"tache_id": _erreurs(pack.preparer, conn, cfg, lot_id)}


@router.post("/{lot_id}/objets/{objet_id}/decision")
def decision(lot_id: int, objet_id: int, corps: DecisionIn, conn: Db, cfg: Config) -> dict:
    """Garder, jeter, refaire, corriger (ou annuler la dernière décision). Renvoie l'objet relu."""
    return _erreurs(
        validation.decider,
        conn,
        cfg,
        lot_id,
        objet_id,
        corps.decision,
        motif=corps.motif,
        notes=corps.notes,
        texte=corps.texte,
        confirme=corps.confirme,
    )


@router.post("/{lot_id}/objets/{objet_id}/avis", status_code=202)
def demander_avis(lot_id: int, objet_id: int, conn: Db, cfg: Config) -> dict:
    """« Demander l'avis de l'IA » sur la fabrication montrée : 202 avec la tâche (la même si une demande tourne déjà),
    409 avec la raison (avis déjà là, prix inconnu ou plafond franchi en réel)."""
    return {"tache_id": _erreurs(avis.demander, conn, cfg, lot_id, objet_id)}
