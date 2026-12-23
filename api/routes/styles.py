"""Écran Styles : lister, créer, modifier, versionner un style ; planche de référence ; validation."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from api import config as cfgmod
from api.adapters import get_meshy
from api.dependances import Config, Db
from api.services import palette, plafond, refus, style_yaml, styles

router = APIRouter(prefix="/styles", tags=["styles"])


class _Modele(BaseModel):
    model_config = ConfigDict(extra="ignore")


# Les règles d'un style, dites sous leur champ avec leur valeur (api/services/refus.py) : celles du style.yaml
# (api/services/style_yaml.py, `valider`), vérifiées dès la requête.
NOM = refus.phrases(string_too_short=styles.NOM_VIDE)
PALETTE = refus.phrases(
    too_short="La palette compte {min_length} couleurs au moins ({actual_length} aujourd'hui)",
    too_long="La palette compte {max_length} couleurs au plus ({actual_length} aujourd'hui)",
)
Positif = Annotated[int, Field(gt=0)]
PositifOuNul = Annotated[float, Field(ge=0)]


class StyleIn(_Modele):
    nom: str = Field(min_length=1, max_length=120, json_schema_extra=NOM)
    code: str | None = Field(None, max_length=80)
    description: str = Field("", max_length=2000)
    direction: Literal["stylise", "semi_realiste"] | None = None
    theme: str | None = Field(None, max_length=12)
    palette: dict[str, str] = Field(
        min_length=style_yaml.PALETTE_MIN,
        max_length=style_yaml.PALETTE_MAX,
        json_schema_extra=PALETTE,
    )
    budgets_depuis: int | None = None
    budgets: dict[str, Positif] | None = None
    textures_px: dict[str, Positif] | None = None
    texel_density: float | None = Field(None, gt=0)
    tolerances: dict[str, PositifOuNul] | None = None
    dimensions_m: dict[str, list[float]] | None = None


class ModifIn(_Modele):
    nom: str | None = Field(None, min_length=1, max_length=120, json_schema_extra=NOM)
    description: str | None = Field(None, max_length=2000)
    palette: dict[str, str] | None = Field(
        None,
        min_length=style_yaml.PALETTE_MIN,
        max_length=style_yaml.PALETTE_MAX,
        json_schema_extra=PALETTE,
    )
    materiaux: dict[str, dict] | None = None
    budgets_tris: dict[str, Positif] | None = None
    textures_px: dict[str, Positif] | None = None
    texel_density_px_per_m: float | None = Field(None, gt=0)
    tolerances: dict[str, PositifOuNul] | None = None
    dimensions_m: dict[str, list[float]] | None = None
    objets_planche: list[str] | None = None
    prompts_reference: dict[str, str] | None = None


class VersionIn(_Modele):
    note: str = Field("", max_length=500)


class ImageIn(_Modele):
    gardee: bool


# Une clé du style.yaml qui porte un autre nom dans le corps de « Nouveau style ».
CHAMPS_DE_CREATION = {"budgets_tris": "budgets", "texel_density_px_per_m": "texel_density"}
# Le nom à l'écran des réglages d'un style que les fenêtres ne montrent pas tous : le refus en une phrase les nomme.
LIBELLES = {
    "budgets_tris": "Budgets",
    "textures_px": "Textures",
    "tolerances": "Tolérances",
    "dimensions_m": "Dimensions réelles par type",
    "materiaux": "Matériaux",
    "texel_density_px_per_m": "Finesse des textures",
}


def _phrase_du_refus(e: style_yaml.StyleInvalide) -> str:
    """Le refus en une phrase : celle du champ, précédée du nom du réglage quand la phrase ne le dit pas."""
    libelle = LIBELLES.get(str(e.champ).partition(".")[0])
    phrase = str(e.phrase)
    return f"{libelle} : {phrase[:1].lower()}{phrase[1:]}" if libelle else phrase


def _champ_refuse(e: style_yaml.StyleInvalide, creation: bool) -> str:
    """Le chemin du champ en cause dans la requête : celui du style.yaml, sauf à la création (`CHAMPS_DE_CREATION`)."""
    tete, point, reste = str(e.champ).partition(".")
    return (CHAMPS_DE_CREATION.get(tete, tete) if creation else tete) + point + reste


def _erreurs(fn, *args, creation: bool = False):
    try:
        return fn(*args)
    except styles.StyleIntrouvable as e:
        raise HTTPException(404, str(e)) from e
    except (
        styles.ConflitCode,
        styles.StyleUtilise,
        styles.AucuneImageGardee,
        styles.PlancheEnCours,
        plafond.PlafondDepasse,
    ) as e:
        raise HTTPException(409, str(e)) from e
    except style_yaml.StyleInvalide as e:
        # Une règle d'un champ se dit sous lui, avec sa valeur ; les autres défauts du fichier restent en une phrase.
        if e.champ and e.phrase:
            raise refus.Refus({_champ_refuse(e, creation): e.phrase}, _phrase_du_refus(e)) from e
        raise HTTPException(422, f"Style invalide : {e}") from e
    except ValueError as e:
        raise HTTPException(422, f"Style invalide : {e}") from e


@router.get("")
def lister(conn: Db) -> dict:
    return {"styles": styles.lister(conn)}


@router.get("/estimation-planche")
def estimation_planche(conn: Db, cfg: Config) -> dict:
    """Tarif de l'adaptateur Meshy (réel ou simulé) : l'interface n'affiche que ces chiffres ; et ce que le plafond
    Meshy laisse à dépenser dans la période (`plafond_restant` : le plafond moins ce qui est engagé, négatif quand la
    dépense le dépasse déjà, jamais ramené à 0) : une planche plus chère dit de combien elle le dépasserait, son prix
    moins ce reste (engagé + prix − plafond, la règle du serveur), et ne se demande pas.
    """
    meshy = get_meshy(cfg)
    return {
        "credits_par_image": meshy.credits_image,
        "images_max": styles.NB_IMAGES_PLANCHE,
        "simule": meshy.mode == "simule",
        "plafond_restant": cfgmod.plafond_meshy(cfg) - plafond.engage(conn, cfg),
    }


@router.get("/{style_id}")
def lire(style_id: int, conn: Db) -> dict:
    return _erreurs(styles.detail, conn, style_id)


@router.post("", status_code=201)
def creer(style: StyleIn, conn: Db) -> dict:
    r = _erreurs(styles.creer, conn, style.model_dump(), creation=True)
    return styles.detail(conn, r["id"])


@router.put("/{style_id}")
def modifier(style_id: int, champs: ModifIn, conn: Db) -> dict:
    return _erreurs(styles.modifier, conn, style_id, champs.model_dump(exclude_none=True))


@router.post("/{style_id}/versions", status_code=201)
def dupliquer(style_id: int, corps: VersionIn, conn: Db) -> dict:
    return _erreurs(styles.dupliquer, conn, style_id, corps.note)


@router.post("/{style_id}/planche", status_code=202)
def planche(style_id: int, conn: Db, cfg: Config) -> dict:
    """« Dessiner la planche » : 202 avec son travail ; redemandée pendant son dessin, la planche en cours, sans rien
    commander de plus."""
    tache_id, n = _erreurs(styles.demander_planche, conn, cfg, style_id)
    return {"tache_id": tache_id, "credits_estimes": n * get_meshy(cfg).credits_image}


@router.post("/{style_id}/planche/{image_id}/refaire", status_code=202)
def refaire(style_id: int, image_id: int, conn: Db, cfg: Config) -> dict:
    tache_id, n = _erreurs(styles.demander_planche, conn, cfg, style_id, image_id)
    return {"tache_id": tache_id, "credits_estimes": n * get_meshy(cfg).credits_image}


@router.put("/{style_id}/planche/{image_id}")
def garder(style_id: int, image_id: int, corps: ImageIn, conn: Db) -> dict:
    return _erreurs(styles.garder_image, conn, style_id, image_id, corps.gardee)


@router.post("/{style_id}/valider")
def valider(style_id: int, conn: Db) -> dict:
    return _erreurs(styles.valider, conn, style_id)


@router.post("/palette")
async def palette_depuis_images(fichiers: Annotated[list[UploadFile], File()]) -> dict:
    """Nouveau style : la palette tirée des images d'inspiration (rien n'est enregistré ; on la retouche ensuite).
    Chaque image choisie est vérifiée ici comme à son dépôt avec le style (`styles.verifier_inspiration`), toutes, même
    au-delà des 10 que la palette lit : une image refusée l'est avant que le style ne soit créé."""
    contenus = []
    for f in fichiers:
        contenu = await f.read()
        if len(contenu) > 20 * 1024 * 1024:
            raise HTTPException(413, f"{f.filename} dépasse 20 Mo")
        styles.verifier_inspiration(f.filename or "image", contenu)
        if len(contenus) < palette.MAX_IMAGES:
            contenus.append(contenu)
    try:
        return {"palette": palette.depuis_images(contenus), "images": len(contenus)}
    except palette.ImagesIllisibles as e:
        raise HTTPException(422, str(e)) from e


@router.post("/{style_id}/inspirations", status_code=201)
async def inspirations(
    style_id: int, conn: Db, fichiers: Annotated[list[UploadFile], File()]
) -> dict:
    """Les images d'inspiration d'un style : chacune est ouverte et vérifiée avant qu'aucune ne s'écrive ; un fichier
    qui n'est pas une image est refusé sous le champ des images (« Ce fichier n'est pas une image »).
    """
    recus: list[tuple[str, bytes]] = []
    for f in fichiers:
        contenu = await f.read()
        if len(contenu) > 20 * 1024 * 1024:
            raise HTTPException(413, f"{f.filename} dépasse 20 Mo")
        styles.verifier_inspiration(f.filename or "image", contenu)
        recus.append((f.filename or "image", contenu))
    noms: list[str] = []
    for nom, contenu in recus:
        noms = _erreurs(styles.ajouter_inspiration, conn, style_id, nom, contenu)
    return {"inspirations": noms}
