"""Écran Réglages : lecture/écriture de config.local.yaml, tests de connexion.

Chaque carte dit le dernier test de sa valeur enregistrée, daté (`derniers_tests`). Blender et le vérificateur de
fichiers sont testés par l'app d'elle-même : à l'ouverture si leur test a plus de 10 minutes, et à chaque
enregistrement. « Tester » essaie ce qui est tapé, sans l'enregistrer.

Le chemin d'un outil ne se change et ne se teste que sur l'ordinateur où tourne l'app : depuis un appareil du réseau,
« Tester » un outil et « Utiliser » sont refusés (`appareils.CHEMIN_SUR_L_ORDINATEUR`) sans rien lancer,
« Enregistrer » garde les chemins enregistrés et enregistre le reste, et la carte de l'outil le dit (`verrou`).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from api import config as cfgmod
from api import periode
from api.dependances import Appareil, Config, Db
from api.services import (
    appareils,
    couts,
    derniers_tests,
    evenements,
    facons,
    outils,
    plafond,
    refus,
    reprises,
)
from api.services import credits as credits_svc
from api.services import reglages as reglages_svc

router = APIRouter(prefix="/reglages", tags=["reglages"])

Mode = Literal["simule", "reel"]


class _Modele(BaseModel):
    model_config = ConfigDict(extra="ignore")


# Ce que dit sous son champ une valeur hors des choix de l'écran, ou d'une forme imposée.
MODE = refus.phrases(literal_error="Simulé ou réel")
JOUR_HORS_REGLE = "Un jour entre le 1er et le 28"


class MeshyIn(_Modele):
    mode: Mode = Field("simule", json_schema_extra=MODE)
    cle_api: str | None = ""
    credits_mensuels: int = Field(1000, ge=0, le=1_000_000)
    renouvellement_jour: int = Field(
        1,
        ge=periode.JOUR_MIN,
        le=periode.JOUR_MAX,
        json_schema_extra=refus.phrases(
            greater_than_equal=JOUR_HORS_REGLE, less_than_equal=JOUR_HORS_REGLE
        ),
    )
    alerte_pct: Literal[80, 90, 0] = Field(
        80, json_schema_extra=refus.phrases(literal_error="À 80 %, à 90 %, ou ne pas prévenir")
    )
    # « Plafond Meshy » : de 0 aux crédits mensuels envoyés avec lui, vérifié à l'enregistrement (`plafond.regler`).
    plafond_mensuel_credits: int | None = None


class ClaudeIn(_Modele):
    mode: Mode = Field("simule", json_schema_extra=MODE)
    cle_api: str | None = ""
    modele: Literal["claude-sonnet-5-5", "claude-haiku-5-5"] = Field(
        "claude-sonnet-5-5",
        json_schema_extra=refus.phrases(literal_error="Sonnet 5.5 ou Haiku 5.5"),
    )
    plafond_mensuel_usd: float = Field(5.0, ge=0, le=10_000)


class ComfyUIIn(_Modele):
    mode: Mode = Field("simule", json_schema_extra=MODE)
    url: str = Field(
        "http://127.0.0.1:8188",
        pattern=r"^https?://\S+$",
        json_schema_extra=refus.phrases(
            string_pattern_mismatch="Une adresse qui commence par http:// ou https://, sans espace"
        ),
    )


class ItchioIn(_Modele):
    mode: Mode = Field("simule", json_schema_extra=MODE)
    cle_api: str | None = ""
    compte: str = Field(
        "",
        max_length=100,
        pattern=r"^[A-Za-z0-9_.-]*$",
        json_schema_extra=refus.phrases(
            string_pattern_mismatch="Des lettres sans accent, des chiffres, « _ », « . » ou « - » seulement"
        ),
    )
    canal: str = Field(
        "assets",
        min_length=1,
        max_length=50,
        pattern=r"^[A-Za-z0-9_-]+$",
        json_schema_extra=refus.phrases(
            string_pattern_mismatch="Des lettres sans accent, des chiffres, « _ » ou « - » seulement"
        ),
    )


class ServicesIn(_Modele):
    meshy: MeshyIn = MeshyIn()
    claude: ClaudeIn = ClaudeIn()
    comfyui: ComfyUIIn = ComfyUIIn()
    itchio: ItchioIn = ItchioIn()


class CheminIn(_Modele):
    chemin: str = ""


class OutilsIn(_Modele):
    blender: CheminIn = CheminIn()
    gltf_validator: CheminIn = CheminIn(chemin="gltf_validator")
    butler: CheminIn = CheminIn(chemin="butler")


class BibliothequeIn(_Modele):
    dossier: str = Field("assets", min_length=1, max_length=200)
    purge_rejets_jours: int = Field(30, ge=0, le=3650)


class FilesIn(_Modele):
    gpu: int = Field(1, ge=1, le=8)
    meshy: int = Field(3, ge=1, le=10)
    blender: int = Field(2, ge=1, le=8)
    relances_max: int = Field(3, ge=0, le=cfgmod.RELANCES_MAX)


class NotificationsIn(_Modele):
    app: bool = True
    bureau: bool = False


class ReglagesIn(_Modele):
    """« Enregistrer » : les réglages changés sur la page, ou la page entière, et ce qu'elle avait lu (`lu`, chaque
    réglage par son chemin pointé, comme GET /reglages le donne)."""

    services: ServicesIn | None = None
    outils: OutilsIn | None = None
    bibliotheque: BibliothequeIn | None = None
    files: FilesIn | None = None
    notifications: NotificationsIn | None = None
    lu: dict[str, Any] | None = None


class UtiliserIn(_Modele):
    chemin: str = Field(min_length=1, max_length=1000)


class ItchioTape(ItchioIn):
    """La carte itch.io telle qu'elle est tapée : ses réglages, et le chemin de butler qu'elle porte aussi."""

    butler: str | None = None


# --- état : solde Meshy, dépense réelle de l'API Claude ce mois, outils de la machine, derniers tests -------------

OutilReparable = Literal["blender", "gltf_validator"]
NOMS_OUTILS = {"blender": "Blender", "gltf_validator": "Le vérificateur de fichiers"}


def _cartes_outils(conn, cfg: dict, appareil: dict | None) -> dict:
    """La carte de chaque outil : sa présence (sans rien lancer), le dernier test de son chemin enregistré (`test`)
    et ses boutons (`actions`). « Utiliser » : le chemin de Blender ne mène nulle part et l'app a trouvé Blender
    ailleurs sur la machine. « Relancer les N travaux en échec » : l'outil est trouvé et des objets avaient échoué
    faute de lui ; le bouton ne coûte rien, et dit dessous ce que l'app peut commander seule ensuite (`ensuite`).
    Lue d'un appareil du réseau, la carte ne se change pas, et le dit (`verrou`) : ni « Utiliser » ni « Tester ».
    """
    cartes = outils.presence_outils(cfg)
    tests = derniers_tests.pastilles(conn, cfg, derniers_tests.OUTILS)
    for nom, carte in cartes.items():
        carte["test"] = tests[nom]
        carte["actions"] = []
        carte["verrou"] = None if appareil is None else appareils.CHEMIN_SUR_L_ORDINATEUR
    suggestion = cartes["blender"].get("suggestion")
    if suggestion and appareil is None:
        cartes["blender"]["actions"].append(
            {
                "texte": "Utiliser",
                "post": "/api/reglages/utiliser/blender",
                "corps": {"chemin": suggestion},
            }
        )
    for outil in reprises.CAUSES:
        objets = reprises.a_refaire(conn, outil) if tests[outil]["ok"] else []
        if objets:
            cartes[outil]["actions"].append(
                {
                    "texte": reprises.texte(len(objets)),
                    "post": f"/api/reglages/relancer/{outil}",
                    # Sous le bouton : ce que l'app peut commander seule ensuite, et son prix.
                    "ensuite": reprises.ensuite(cfg, objets),
                }
            )
    return cartes


def _etat(conn, cfg: dict, appareil: dict | None) -> dict:
    solde = credits_svc.solde_meshy(conn, cfg)
    return {
        "meshy_solde": solde,
        "claude_depense_mois": couts.depense_claude_mois(conn),
        "outils": _cartes_outils(conn, cfg, appareil),
        "services": {
            nom: {"test": test}
            for nom, test in derniers_tests.pastilles(conn, cfg, derniers_tests.SERVICES).items()
        },
        # Ce qu'un réglage coûte, dit sous son champ (chemin pointé, comme un refus) : au tarif de l'adaptateur.
        "notes": {"files.relances_max": facons.note_des_relances(cfg)},
        # Ce que l'écran demande avant de passer un service en « Réel », d'après les tarifs de son adaptateur réel.
        "reel": derniers_tests.questions_du_reel(conn, cfg),
        # Les appareils du réseau que l'ordinateur a acceptés ; « Retirer » sur l'ordinateur seulement.
        "appareils": appareils.carte(conn, appareil is None),
    }


def _reponse(conn, cfg: dict, appareil: dict | None) -> dict:
    """La page de Réglages : les réglages, ce qu'elle lit (`lu`, renvoyé avec « Enregistrer »), et l'état."""
    return {
        **cfgmod.vers_reglages(cfg),
        "lu": cfgmod.lu(cfg),
        "etat": _etat(conn, cfg, appareil),
    }


def _ecrire(conn, avant: dict, nouveau: dict, appareil: dict | None) -> None:
    """Écrit les réglages et note au journal ceux qui ont changé, et l'appareil qui l'a fait."""
    cfgmod.enregistrer(nouveau)
    reglages_svc.noter(conn, avant, cfgmod.charger(), appareil)


def _relire(conn, appareil: dict | None) -> dict:
    """Teste aussitôt Blender et le vérificateur de fichiers tels qu'ils sont enregistrés, et répond l'écran : un
    chemin faux passe sa pastille au rouge sans clic."""
    cfg = cfgmod.charger()
    derniers_tests.rafraichir(conn, cfg, force=True)
    return _reponse(conn, cfg, appareil)


@router.get("")
def lire_reglages(conn: Db, cfg: Config, appareil: Appareil) -> dict:
    derniers_tests.rafraichir(conn, cfg)
    return _reponse(conn, cfg, appareil)


@router.put("")
def ecrire_reglages(reglages: ReglagesIn, conn: Db, appareil: Appareil) -> dict:
    """« Enregistrer » : les réglages changés sur la page, avec ce qu'elle avait lu, ou la page entière. Seuls les
    réglages changés sur la page sont écrits : ce qu'un autre appareil a enregistré entre-temps reste ; un réglage
    changé des deux côtés est refusé sous son champ (409, `reglages_svc.a_ecrire`). Une valeur refusée se dit sous son
    champ (`refus.Refus`), et rien de la page n'est enregistré. Depuis un appareil du réseau, les chemins des outils
    enregistrés restent : seul l'ordinateur les change."""
    # Les sections envoyées (une section vide, `null`, ne change rien).
    envoye = {
        section: valeurs
        for section, valeurs in reglages.model_dump(exclude_unset=True, exclude={"lu"}).items()
        if valeurs is not None
    }
    if appareil is not None:
        envoye.pop("outils", None)
    with reglages_svc.VERROU:
        cfg = cfgmod.charger()
        page = reglages_svc.a_ecrire(conn, cfg, envoye, reglages.lu)
        nouveau = plafond.regler(cfg, cfgmod.appliquer_reglages(cfg, page))
        # Passer Meshy ou Claude en « Réel » demande un test réussi de cette clé en réel.
        derniers_tests.verifier_passage_en_reel(conn, cfg, nouveau)
        _ecrire(conn, cfg, nouveau, appareil)
    return _relire(conn, appareil)


def _chemin_sur_l_ordinateur(appareil: dict | None) -> None:
    """Changer ou tester le chemin d'un outil : sur l'ordinateur où tourne l'app seulement."""
    if appareil is not None:
        raise HTTPException(403, appareils.CHEMIN_SUR_L_ORDINATEUR)


@router.post("/utiliser/{outil}")
def utiliser(outil: Literal["blender"], corps: UtiliserIn, conn: Db, appareil: Appareil) -> dict:
    """« Utiliser » : le chemin où l'app a trouvé l'outil est enregistré, les autres réglages tels quels, et testé
    aussitôt. Répond l'écran. Refusé depuis un appareil du réseau."""
    _chemin_sur_l_ordinateur(appareil)
    with reglages_svc.VERROU:
        avant = cfgmod.charger()
        nouveau = cfgmod.appliquer_reglages(avant, {"outils": {outil: {"chemin": corps.chemin}}})
        _ecrire(conn, avant, nouveau, appareil)
    return _relire(conn, appareil)


@router.post("/relancer/{outil}")
def relancer(outil: OutilReparable, conn: Db, cfg: Config, appareil: Appareil) -> dict:
    """« Relancer les N travaux en échec » : refait, comme « Refaire », chaque objet en échec faute de cet outil,
    sans rien commander à Meshy. Répond l'écran, et les tâches créées."""
    derniers_tests.rafraichir(conn, cfg)
    if not (derniers_tests.lire(conn, cfg, outil) or {}).get("ok"):
        raise HTTPException(
            409,
            f"{NOMS_OUTILS[outil]} est introuvable : règle d'abord son chemin",
        )
    taches = reprises.relancer(conn, cfg, outil)
    return {**_reponse(conn, cfg, appareil), "taches": taches}


# --- tests de connexion ----------------------------------------------------

Service = Literal[
    "meshy",
    "claude",
    "comfyui",
    "itchio",
    "blender",
    "gltf_validator",
    "butler",
    "git_lfs",
]
# Ce qui se tape dans la carte de chacun, validé comme à l'enregistrement.
TAPE = {
    "meshy": MeshyIn,
    "claude": ClaudeIn,
    "comfyui": ComfyUIIn,
    "itchio": ItchioTape,
    "blender": CheminIn,
    "gltf_validator": CheminIn,
    "butler": CheminIn,
}


def _tape(service: str, corps: dict | None) -> dict:
    """Les champs tapés dans la carte (seuls ceux qui sont envoyés comptent) ; 422 s'ils sont invalides."""
    if not corps or service not in TAPE:
        return {}
    try:
        return TAPE[service].model_validate(corps).model_dump(exclude_unset=True)
    except ValidationError as e:
        # Comme un refus du corps : chaque règle sous son champ (de la carte), avec sa valeur.
        erreurs = [{**x, "loc": ("body", *x["loc"])} for x in e.errors()]
        raise refus.Refus(refus.champs_des_erreurs(erreurs, TAPE[service])) from e


@router.post("/tester/{service}")
def tester(
    service: Service,
    conn: Db,
    cfg: Config,
    appareil: Appareil,
    corps: Annotated[dict | None, Body()] = None,
) -> dict:
    """« Tester » : essaie ce qui est tapé dans la carte (`corps` : son chemin, ou ses réglages de service), sans
    l'enregistrer ; sans corps, la valeur enregistrée. Le test de la valeur enregistrée est gardé, daté, et son
    échec écrit au journal. Ce qui est tapé et pas enregistré (un chemin, une clé) n'est gardé nulle part : son test
    raté n'écrit aucun événement. Depuis un appareil du réseau, tester un outil, ou un chemin de butler tapé avec
    la carte d'itch.io, est refusé, sans rien lancer.
    """
    tape = _tape(service, corps)
    if service in derniers_tests.OUTILS or (
        service == "itchio"
        and tape.get("butler") is not None
        and tape["butler"] != str((cfg.get("butler") or {}).get("chemin", "") or "")
    ):
        _chemin_sur_l_ordinateur(appareil)
    res = derniers_tests.essayer(conn, cfg, service, tape)
    if res.get("ok") is False and res.get("enregistre"):
        evenements.ecrire(
            conn,
            "test_connexion_echec",
            f"Test {service} : {res.get('message', '')}"[:200],
            niveau="alerte",
            lien="/reglages",
        )
    return res
