"""Demander des images à Meshy (une image par tâche Meshy), les attendre et les télécharger.

Sert à la planche d'un style (étape 2) et aux images de référence d'un objet (étape 6). Rien n'est payé deux fois :
chaque id Meshy lancé est noté dans la tâche de l'app (taches.noter_reprise) ; une reprise (arrêt du worker, coupure,
relance) relit ceux qui existent et ne lance que les manquants.

Rien n'est recommandé sans clic : une image que Meshy dit ratée (ou annulée) arrête le travail pour de bon, sans
nouvelle tentative de la file ; elle seule est oubliée, et c'est « Réessayer », qui dit son prix (`a_recommander`),
qui la recommande. Les nouvelles tentatives de la file ne servent qu'à ce qui est passager, et relisent les mêmes
commandes.

Une image se paie à sa commande : elle compte dans les coûts dès qu'elle est passée (`cout`, dans la même transaction
que son identifiant noté avec le travail), et en sort quand Meshy la rate ; l'appelant note la série entière à son
rangement, ce qui remplace ces lignes. Le plafond Meshy ne compte donc jamais deux fois une image reçue, et un travail
ne vérifie que les images qu'il va commander. Une série commandée par une version d'avant, qui ne notait rien à la
commande, compte ses images déjà commandées dès sa reprise.
"""

from __future__ import annotations

import io
import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from api import config as cfgmod
from api import db
from api.adapters.meshy.base import RefusMeshy
from api.services import couts, plafond, taches
from api.services.taches import TacheDefinitive

EXTENSIONS_IMAGE = (".png", ".jpg", ".jpeg", ".webp")
MIN_IMAGE_PX = 32  # Meshy refuse une image de référence sous 32 × 32 px


class ImageIllisible(ValueError):
    """Le fichier n'est pas une image que Pillow sait ouvrir (un texte renommé en .png)."""


class ImageAbimee(ImageIllisible):
    """Une image qui s'ouvre (son en-tête est entier) mais ne se décode pas jusqu'au bout : coupée en route, abîmée."""


class ImageTropGrande(ImageIllisible):
    """Une image de plus de pixels que Pillow n'en décode sans risque (`Image.MAX_IMAGE_PIXELS`, 89 millions) : refusée
    avant d'être décodée. `texte` : sa limite en mots de l'app, « 89 millions de pixels au plus ».
    """

    def __init__(self, limite: int) -> None:
        self.texte = f"{limite // 1_000_000} millions de pixels au plus"
        super().__init__(f"image de plus de {limite} pixels")


def mesurer(contenu: bytes) -> tuple[int, int]:
    """La taille d'une image donnée (largeur, hauteur), une fois ouverte, vérifiée, puis décodée en entier par Pillow :
    son extension ne suffit pas, ni son en-tête (un .jpg coupé en route s'ouvre, mais ne se décode pas jusqu'au bout).
    ImageIllisible si ce n'est pas une image, ImageAbimee si elle ne se décode pas en entier, ImageTropGrande si son
    en-tête annonce plus de `Image.MAX_IMAGE_PIXELS` pixels : elle n'est alors jamais décodée."""
    from PIL import Image, UnidentifiedImageError

    erreurs = (UnidentifiedImageError, OSError, SyntaxError, ValueError)
    limite = Image.MAX_IMAGE_PIXELS
    try:
        with Image.open(io.BytesIO(contenu)) as im:
            largeur, hauteur = im.size
            trop_grande = limite is not None and largeur * hauteur > limite
            if not trop_grande:
                im.verify()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
        # Au double de sa limite, Pillow refuse de l'ouvrir ; au-delà, son avertissement peut se lever en erreur.
        raise ImageTropGrande(int(limite or 0)) from e
    except erreurs as e:
        raise ImageIllisible("ce fichier n'est pas une image") from e
    if trop_grande:
        raise ImageTropGrande(int(limite or 0))
    try:
        # verify() ne lit pas les données d'un .jpg : l'image est rouverte (verify la ferme) et décodée en entier.
        with Image.open(io.BytesIO(contenu)) as im:
            im.load()
    except erreurs as e:
        raise ImageAbimee("cette image ne se décode pas en entier") from e
    return largeur, hauteur


@dataclass(frozen=True)
class Demande:
    consigne: str
    references: Sequence[str | Path] = ()  # 1 à 5 images qui guident l'image ; aucune : texte seul
    nom: str = ""  # ce qui est dessiné, pour les messages d'erreur


@dataclass(frozen=True)
class Image:
    rang: int
    fichier: Path  # téléchargé dans le dossier de travail, à ranger par l'appelant
    meshy_id: str
    credits: int


def _pluriel(n: int, singulier: str, pluriel: str) -> str:
    return f"{n} {pluriel if n > 1 else singulier}"


def _noter_recues(conn: sqlite3.Connection, tache_id: int, recues: int, demandees: int) -> None:
    """Combien d'images Meshy a rendues sur celles demandées, gardé avec le travail : une page rechargée dit encore
    « Planche en cours · 3 images sur 6 »."""
    with db.transaction(conn):
        t = taches.lire_tache(conn, tache_id)
        resultat = t["resultat"] if isinstance(t["resultat"], dict) else {}
        resultat["images"] = {"recues": recues, "demandees": demandees}
        conn.execute(
            "UPDATE taches SET resultat_json = ? WHERE id = ?",
            (json.dumps(resultat, ensure_ascii=False), tache_id),
        )


def a_recommander(conn: sqlite3.Connection, tache: dict, demandees: int) -> int:
    """Combien d'images « Réessayer » commandera pour ce travail : celles que Meshy n'a pas encore reçues de lui
    (jamais demandées, ou ratées) ; les autres sont relues sans rien payer."""
    lances = taches.lire_reprise(conn, tache["id"]).get("meshy") or {}
    return max(0, demandees - len(lances))


def _erreur(etat: dict) -> str:
    e = etat.get("task_error")
    if isinstance(e, dict):
        return str(e.get("message") or e)
    return str(e or etat.get("status"))


def generer(
    conn: sqlite3.Connection,
    meshy,
    demandes: Sequence[Demande],
    dossier: Path,
    *,
    tache_id: int | None = None,
    progression: Callable[[float, str], None] | None = None,
    arret: Callable[[], bool] | None = None,
    quoi: str = "images",
    attente_s: float = 0.5,
    max_lectures: int = 600,
    cout: dict | None = None,
) -> list[Image]:
    """Une tâche Meshy par demande ; renvoie les images téléchargées dans `dossier/<rang>/`, dans l'ordre.

    Progression de 0 à 90 % (le rangement est à l'appelant). Lève TacheDefinitive si Meshy refuse (crédits, clé),
    RuntimeError si une image échoue (une relance ne redemande que celle-là), InterruptedError à l'arrêt du worker.
    `cout` : comment noter dans les coûts ce que paie chaque commande ({"type", "lot_id", "detail"}) ; sans lui, rien
    n'est noté avant le rangement.
    """
    simule = getattr(meshy, "mode", "") == "simule"
    service = "Meshy simulé" if simule else "Meshy"
    reprise = taches.lire_reprise(conn, tache_id) if tache_id is not None else {}
    lances = {
        int(k): str(v) for k, v in (reprise.get("meshy") or {}).items() if int(k) < len(demandes)
    }

    def compter(commandee: str, cout: dict) -> None:
        """La ligne de coût d'une image commandée, dans la transaction de l'appelant."""
        couts.enregistrer(
            conn,
            "meshy",
            cout["type"],
            simule=simule,
            credits=meshy.credits_image,
            lot_id=cout.get("lot_id"),
            tache_id=tache_id,
            detail={**(cout.get("detail") or {}), "meshy": commandee},
        )

    def noter(commandee: str | None = None, ratees: tuple[str, ...] = ()) -> None:
        """Les commandes du travail, notées avec lui ; une image `commandee` compte dans les coûts dès maintenant, et
        les `ratees` (Meshy les rembourse) en sortent, d'un seul geste."""
        if tache_id is None:
            return
        with db.transaction(conn):
            taches.ecrire_reprise(
                conn,
                tache_id,
                {
                    **taches.lire_reprise(conn, tache_id),
                    "meshy": {str(k): v for k, v in sorted(lances.items())},
                },
            )
            if cout is None:
                return
            if commandee is not None:
                compter(commandee, cout)
            for mid in ratees:
                conn.execute(
                    "DELETE FROM couts WHERE service = 'meshy' AND tache_id = ? "
                    "AND json_extract(detail, '$.meshy') = ?",
                    (tache_id, mid),
                )

    def avancer(pct: float, texte: str) -> None:
        if progression:
            progression(pct, f"{service} : {texte}")

    if tache_id is not None and cout is not None and lances:
        # Une série commandée par une version d'avant, qui ne notait rien à la commande : ses images déjà commandées
        # n'ont pas de ligne de coût. Elles comptent dès la reprise, avant que le plafond ne vérifie la suite et que
        # Meshy ne soit relu (une image rendue reste comptée si une autre rate). Jamais deux fois : une image qui a sa
        # ligne n'en reçoit pas d'autre, et une série déjà rangée (ses lignes sont celles du rangement) est comptée.
        with db.transaction(conn):
            lignes = conn.execute(
                "SELECT json_extract(detail, '$.meshy') AS meshy FROM couts "
                "WHERE service = 'meshy' AND tache_id = ?",
                (tache_id,),
            ).fetchall()
            if all(ligne["meshy"] is not None for ligne in lignes):
                comptees = {ligne["meshy"] for ligne in lignes}
                for mid in lances.values():
                    if mid not in comptees:
                        compter(mid, cout)

    a_commander = [i for i in range(len(demandes)) if i not in lances]
    if a_commander:
        # Les images à commander vérifient le plafond Meshy juste avant de partir ; celles déjà commandées sont dans la
        # dépense. Au-delà, rien n'est commandé, et le travail attend.
        plafond.attendre_si_depasse(
            conn, cfgmod.charger(), len(a_commander) * meshy.credits_image, tache_id
        )
    for i in a_commander:
        d = demandes[i]
        try:
            lances[i] = meshy.image_vers_image(d.consigne, list(d.references) or None)
        except RefusMeshy as e:
            raise TacheDefinitive(
                f"{e} : {quoi} impossibles ({_pluriel(len(demandes), 'image', 'images')})"
            ) from e
        noter(commandee=lances[i])
    avancer(10, _pluriel(len(demandes), "image demandée", "images demandées"))

    etats: dict[int, dict] = {}
    recues_notees = -1
    for _ in range(max_lectures):
        if arret is not None and arret():
            raise InterruptedError(f"arrêt du travail de fond pendant l'attente de {service}")
        for i, mid in lances.items():
            if etats.get(i, {}).get("status") != "SUCCEEDED":
                etats[i] = meshy.etat_tache(mid)
        echecs = [i for i, e in sorted(etats.items()) if e.get("status") in ("FAILED", "CANCELED")]
        if echecs:
            message = _erreur(etats[echecs[0]])
            # Les images réussies sont gardées ; les ratées ne se recommandent qu'au clic sur « Réessayer ».
            ratees = tuple(lances.pop(i) for i in echecs)
            noter(ratees=ratees)
            nom = demandes[echecs[0]].nom or f"image {echecs[0] + 1}"
            raise TacheDefinitive(f"{service} a échoué sur « {nom} » : {message}")
        finies = sum(1 for e in etats.values() if e.get("status") == "SUCCEEDED")
        if tache_id is not None and finies != recues_notees:
            _noter_recues(conn, tache_id, finies, len(demandes))
            recues_notees = finies
        if finies == len(demandes):
            break
        pct = sum(float(e.get("progress") or 0) for e in etats.values()) / len(demandes)
        avancer(
            10 + 0.8 * pct,
            f"{finies} sur {_pluriel(len(demandes), 'image', 'images')} · {round(pct)} %",
        )
        time.sleep(attente_s)
    else:
        raise RuntimeError(f"{service} ne finit pas (délai dépassé)")

    images = []
    for i, d in enumerate(demandes):
        sous = dossier / str(i)
        meshy.telecharger(lances[i], sous)
        fichiers = sorted(p for p in sous.iterdir() if p.suffix.lower() in EXTENSIONS_IMAGE)
        if not fichiers:
            raise RuntimeError(
                f"{service} n'a rendu aucune image pour « {d.nom or f'image {i + 1}'} »"
            )
        images.append(
            Image(
                i,
                fichiers[0],
                lances[i],
                int(etats[i].get("consumed_credits") or meshy.credits_image),
            )
        )
    avancer(90, _pluriel(len(images), "image reçue", "images reçues"))
    return images
