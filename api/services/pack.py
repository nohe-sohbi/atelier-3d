"""Pack (étape 6 d'un projet, l'écran Jeu) : les fichiers des objets gardés, prêts pour le logiciel choisi, vérifiés et
rangés dans un .zip ; son téléchargement rend le projet « Terminé ».

- « Pour quel logiciel ? » : « Je ne sais pas encore » (d'office) donne un fichier maître .glb par objet (ses 3
  niveaux de détail et sa collision) ; Godot, un .glb avec le niveau le plus fin et sa collision « -colonly » ; Unity,
  un .fbx par objet (exporté par Blender) et le script d'import qui pose la collision ; Unreal, un .fbx avec un groupe
  de niveaux et sa collision « UCX_ » (`pipeline/pack_glb.py`, `pipeline/export_moteur.py`).
- Les objets du pack sont ceux de l'Essai (`lots.objets_gardes`) : les objets gardés et les objets repris de la
  Bibliothèque, marqués « Déjà dans ta bibliothèque ».
- Préparer un pack est toujours une tâche (`preparer_pack`), sur la file « blender » pour Unity et Unreal, « api »
  sinon. Elle part à « Récupérer pour mon jeu », au choix d'un logiciel dont le pack n'est pas prêt, et à
  « Réessayer ». Une seule à la fois par projet et logiciel. Le .zip s'écrit à part et ne prend sa place qu'une fois
  tout réussi : jamais de .zip à moitié. Un échec nomme l'objet et dit quoi faire ; les packs des autres logiciels,
  prêts, restent servis.
- L'empreinte d'un pack : son logiciel et les fichiers de ses objets. Un pack dont l'empreinte n'est plus celle du
  projet n'est ni montré prêt ni servi.
- « Vérification finale » : cinq lignes mesurées sur les fichiers du pack, cochées seulement quand la mesure tient,
  aux tolérances du style (la pose au sol et le point d'ancrage : les mêmes qu'à la Validation et à l'Essai).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from api import chemins, db
from api.services import evenements, styles, taches, validation
from api.services import lots as lots_svc
from api.services.taches import TacheDefinitive

TYPE_TACHE = "preparer_pack"
LOGICIELS = (
    ("aucun", "Je ne sais pas encore"),
    ("godot", "Godot"),
    ("unity", "Unity"),
    ("unreal", "Unreal"),
)
LIBELLES = dict(LOGICIELS)
DETAILS = {
    "aucun": "Un fichier maître .glb par objet : il s'ouvre partout",
    "godot": "Un .glb par objet, avec sa collision",
    "unity": "Un .fbx par objet, et le script qui pose sa collision",
    "unreal": "Un .fbx par objet, niveaux de détail et collision",
}
FILES = {"aucun": "api", "godot": "api", "unity": "blender", "unreal": "blender"}
EXTENSIONS = {"aucun": ".glb", "godot": ".glb", "unity": ".fbx", "unreal": ".fbx"}
LISEZ_MOI = "LISEZ-MOI.txt"
SCRIPT_UNITY = "Editor/AtelierCollisions.cs"
TELECHARGER = "Télécharger le pack (.zip)"
REESSAYER = "Réessayer"
REVOIR = "Revoir cet objet"
AU_SOL = "Tous posés au sol, point d'ancrage au pied"
# <THEME>_<CATEGORIE>_<Nom>_<Variante> (CLAUDE.md), comme `fabrication.identifiant` le construit.
REGLE_DES_NOMS = re.compile(r"^[A-Z0-9]+_(PROP|ARCHI)_[A-Za-z0-9]+_[A-Z]$")
# « Pour l'importer », en 3 gestes au plus : le LISEZ-MOI et l'écran Jeu disent la même chose.
EMPLOI = {
    "aucun": [
        "Dézippe le pack.",
        (
            "Ouvre ou importe un fichier .glb dans ton logiciel : c'est le format standard de la 3D, que les "
            "moteurs de jeu récents savent lire."
        ),
        (
            "Pour des fichiers prêts pour Godot, Unity ou Unreal, choisis ton logiciel à l'étape Jeu de l'app : "
            "le pack se prépare pour lui."
        ),
    ],
    "godot": [
        "Dézippe le pack dans le dossier de ton projet Godot.",
        "Retourne dans Godot : les objets apparaissent dans le panneau « Système de fichiers ».",
        "Glisse un fichier .glb dans ta scène : l'objet arrive avec sa collision.",
    ],
    "unity": [
        "Dézippe le pack dans le dossier « Assets » de ton projet Unity, avec son dossier « Editor ».",
        (
            "Unity importe chaque .fbx : ses niveaux de détail forment un LOD Group, et le script "
            "« AtelierCollisions » pose sa collision."
        ),
        "Glisse un objet dans ta scène.",
    ],
    "unreal": [
        "Dans le « Content Browser », fais « Import » et choisis les fichiers .fbx du pack.",
        "Coche « Import Mesh LODs » : la collision « UCX_ » est reconnue d'office.",
        "Clique « Import All », puis glisse l'objet dans le niveau.",
    ],
}
NIVEAUX = {
    "aucun": "Chaque .glb est un fichier maître : à l'ouverture, il montre le niveau de détail le plus fin (_LOD0) ; "
    "les niveaux _LOD1 et _LOD2 et la collision (_COL) sont rangés dans d'autres scènes du même fichier.",
    "godot": "Chaque .glb contient l'objet au niveau de détail le plus fin et sa collision « _COL-colonly », que "
    "Godot change en corps statique invisible ; Godot fait lui-même ses niveaux de détail.",
    "unity": "Chaque .fbx contient les niveaux de détail _LOD0 (le plus fin) à _LOD2, dont Unity fait un LOD Group, "
    "et la collision _COL.",
    "unreal": "Chaque .fbx contient un groupe de niveaux de détail (_LOD0, le plus fin, à _LOD2) et la collision "
    "« UCX_ », que Unreal reconnaît à son nom.",
}


class PackImpossible(RuntimeError):
    """Le pack ne peut pas se préparer dans l'état du projet (409)."""


# --- petits outils ---------------------------------------------------------------------------------------------


def _logiciel(code: str) -> str:
    if code not in LIBELLES:
        raise ValueError(f"logiciel inconnu : {code} (attendu : {', '.join(LIBELLES)})")
    return code


def _nom_projet(lot: dict) -> str:
    return (lot["nom"] or "").strip() or f"Projet {lot['id']}"


def nom_de_dossier(nom: str) -> str:
    """« Port de pêche » → « port-de-peche » : minuscules, sans accents, mots reliés par des tirets ; « pack » sinon."""
    ascii_ = (
        unicodedata.normalize("NFKD", nom or "")
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    return re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-") or "pack"


def _nombre(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def poids(octets: int) -> str:
    """« 1,2 Mo », « 34 Ko »."""
    if octets >= 1024 * 1024:
        return f"{octets / (1024 * 1024):.1f}".replace(".", ",") + " Mo"
    return f"{max(1, round(octets / 1024))} Ko"


def _metres(valeurs: list[float]) -> str:
    return " × ".join(f"{v:.2f}".replace(".", ",") for v in valeurs) + " m"


def _date_du_jour() -> str:
    """Le jour de la préparation, à l'heure de la machine (l'horloge de l'app est en UTC)."""
    d = datetime.fromisoformat(db.maintenant()).astimezone()
    return f"{d.day}{'er' if d.day == 1 else ''} {lots_svc.MOIS[d.month - 1]} {d.year}"


def _dossier(lot_id: int) -> Path:
    return chemins.dossier_lots() / str(lot_id) / "pack"


def _chemin_zip(p: dict) -> Path:
    return chemins.dossier_lots() / p["zip"]


def _url(p: dict) -> str:
    return f"/api/fichiers/packs/{p['id']}/{p['nom_zip']}"


def _progression(faits: int, total: int) -> str:
    return f"Préparation du pack · {faits} objet{'s' if faits > 1 else ''} sur {total}"


def _json(texte: str | None, defaut: Any) -> Any:
    return json.loads(texte) if texte else defaut


# --- les objets du pack et leur empreinte -----------------------------------------------------------------------


def _dossier_asset(g: dict) -> Path | None:
    return validation._dossier_asset(g["essai"]) if g["essai"] else None


def _identifiant(g: dict) -> str:
    """Le nom des fichiers de l'objet (son identifiant <THEME>_<CATEGORIE>_<Nom>_<Variante>)."""
    if g["asset_id"]:
        return g["asset_id"]
    glb = validation.glb_essai(g["essai"]) if g["essai"] else None
    return glb.stem if glb else f"objet-{g['objet']['id']}"


def _empreinte(logiciel: str, gardes: list[dict]) -> str:
    morceaux = [logiciel]
    for g in sorted(gardes, key=lambda x: x["objet"]["id"]):
        glb = validation.glb_essai(g["essai"]) if g["essai"] else None
        etat = glb.stat() if glb is not None and glb.is_file() else None
        morceaux.append(
            ":".join(
                str(x)
                for x in (
                    g["objet"]["id"],
                    g["asset_id"],
                    g["essai"]["id"] if g["essai"] else "",
                    etat.st_size if etat else "",
                    etat.st_mtime_ns if etat else "",
                )
            )
        )
    return hashlib.sha256("|".join(morceaux).encode("utf-8")).hexdigest()


def _pack(conn: sqlite3.Connection, lot_id: int, logiciel: str) -> dict | None:
    return db.une(
        conn,
        "SELECT * FROM packs WHERE lot_id = ? AND logiciel = ?",
        (lot_id, logiciel),
    )


def _tache_active(conn: sqlite3.Connection, tache_id: int | None) -> bool:
    if not tache_id:
        return False
    r = db.une(conn, "SELECT etat FROM taches WHERE id = ?", (tache_id,))
    return r is not None and r["etat"] in ("en_attente", "en_cours")


def _servi(p: dict | None, empreinte: str) -> bool:
    """Un pack prêt, à jour, dont le .zip est sur le disque : le seul qui se télécharge."""
    return bool(
        p is not None
        and p["etat"] == "pret"
        and p["empreinte"] == empreinte
        and p["zip"]
        and _chemin_zip(p).is_file()
    )


# --- lancer la préparation --------------------------------------------------------------------------------------


def preparer(
    conn: sqlite3.Connection, cfg: dict, lot_id: int, logiciel: str | None = None
) -> int:
    """« Préparer le pack » ou « Réessayer » : lance la préparation du pack du logiciel (celui du projet d'office) et
    renvoie l'id de sa tâche, ou de celle qui le prépare déjà. PackImpossible sans objet gardé.
    """
    lot = lots_svc._ligne(conn, lot_id)
    logiciel = _logiciel(logiciel or lot["logiciel"])
    gardes = lots_svc.objets_gardes(conn, lot_id)
    if not gardes:
        raise PackImpossible("Aucun objet gardé : rien à mettre dans le pack")
    # Une seule transaction (BEGIN IMMEDIATE) pour lire le pack, créer la tâche et réserver la ligne : deux demandes à
    # la fois (deux onglets, le téléphone et l'ordinateur) ne lancent qu'une préparation.
    with db.transaction(conn):
        p = _pack(conn, lot_id, logiciel)
        if (
            p is not None
            and p["etat"] == "preparation"
            and _tache_active(conn, p["tache_id"])
        ):
            return int(p["tache_id"])
        tache_id = taches.inserer_tache(
            conn,
            TYPE_TACHE,
            FILES[logiciel],
            {"lot_id": lot_id, "logiciel": logiciel},
            lot_id=lot_id,
            max_tentatives=1,  # « Réessayer » est à l'utilisateur, avec la raison de l'échec sous les yeux
            cfg=cfg,
        )
        maintenant = db.maintenant()
        if p is None:
            db.inserer(
                conn,
                "packs",
                {
                    "lot_id": lot_id,
                    "logiciel": logiciel,
                    "empreinte": _empreinte(logiciel, gardes),
                    "etat": "preparation",
                    "tache_id": tache_id,
                    "objets_total": len(gardes),
                    "cree_le": maintenant,
                    "maj_le": maintenant,
                },
            )
        else:
            conn.execute(
                "UPDATE packs SET etat = 'preparation', tache_id = ?, objets_faits = 0, objets_total = ?, "
                "erreur_json = NULL, maj_le = ? WHERE id = ?",
                (tache_id, len(gardes), maintenant, p["id"]),
            )
    return tache_id


def preparer_si_besoin(
    conn: sqlite3.Connection, cfg: dict, lot_id: int, logiciel: str | None = None
) -> int | None:
    """La préparation du pack du logiciel (celui du projet d'office), sauf s'il est prêt et à jour : l'id de la tâche
    qui le prépare, ou None. Rien sans objet gardé."""
    lot = lots_svc._ligne(conn, lot_id)
    logiciel = _logiciel(logiciel or lot["logiciel"])
    gardes = lots_svc.objets_gardes(conn, lot_id)
    if not gardes or _servi(
        _pack(conn, lot_id, logiciel), _empreinte(logiciel, gardes)
    ):
        return None
    return preparer(conn, cfg, lot_id, logiciel)


def choisir_logiciel(
    conn: sqlite3.Connection, cfg: dict, lot_id: int, logiciel: str
) -> int | None:
    """« Pour quel logiciel ? » : le choix est gardé sur le projet. Son pack se prépare s'il n'est ni prêt et à jour,
    ni en échec sur les mêmes objets (l'écran montre alors l'échec et « Réessayer ») : l'id de la tâche qui le
    prépare, ou None."""
    logiciel = _logiciel(logiciel)
    lots_svc._ligne(conn, lot_id)
    with db.transaction(conn):
        conn.execute(
            "UPDATE lots SET logiciel = ?, maj_le = ? WHERE id = ?",
            (logiciel, db.maintenant(), lot_id),
        )
    gardes = lots_svc.objets_gardes(conn, lot_id)
    p = _pack(conn, lot_id, logiciel)
    if not gardes or (
        p is not None
        and p["etat"] == "echec"
        and p["empreinte"] == _empreinte(logiciel, gardes)
    ):
        return None
    return preparer_si_besoin(conn, cfg, lot_id, logiciel)


# --- préparer (worker) ------------------------------------------------------------------------------------------


def _avancer(
    conn: sqlite3.Connection, pack_id: int, faits: int, total: int, progression=None
) -> None:
    with db.transaction(conn):
        conn.execute(
            "UPDATE packs SET objets_faits = ?, objets_total = ?, maj_le = ? WHERE id = ?",
            (faits, total, db.maintenant(), pack_id),
        )
    if progression is not None:
        progression(100 * faits / max(1, total), _progression(faits, total))


def _echouer(
    conn: sqlite3.Connection,
    pack_id: int,
    empreinte: str,
    message: str,
    objet: dict | None = None,
    fichier: str | None = None,
) -> None:
    erreur = {
        "objet": objet["nom"] if objet else None,
        "objet_id": objet["id"] if objet else None,
        "fichier": fichier,
        "message": message,
        "action": {"libelle": REESSAYER},
    }
    with db.transaction(conn):
        conn.execute(
            "UPDATE packs SET etat = 'echec', empreinte = ?, erreur_json = ?, maj_le = ? WHERE id = ?",
            (
                empreinte,
                json.dumps(erreur, ensure_ascii=False),
                db.maintenant(),
                pack_id,
            ),
        )


def _mesurer_glb(chemin: Path, id_asset: str) -> dict[str, Any]:
    """Le niveau le plus fin d'un .glb du pack, mesuré dans le fichier (repère de l'app, mètres)."""
    from pipeline import pack_glb, validate

    maillages = validate.charger_maillages(chemin)
    m = (
        maillages.get(f"{id_asset}_LOD0")
        or maillages.get(id_asset)
        or validate.maillage_par_suffixe(maillages, "_LOD0")
    )
    if m is None or len(m.vertices) == 0:
        raise pack_glb.GlbIllisible(f"{chemin.name} : aucun niveau de détail lisible")
    mini, maxi = m.bounds
    return {
        "dimensions_m": [round(float(x), 4) for x in (maxi - mini)],
        "bas_m": round(float(mini[2]), 4),
        "centre_m": [round(float(mini[i] + maxi[i]) / 2, 4) for i in (0, 1)],
        "tris_lod0": len(m.faces),
        "noeuds": pack_glb.noms_des_noeuds(chemin.read_bytes()),
    }


def _preparer_objet(
    cfg: dict, logiciel: str, g: dict, id_asset: str, sortie: Path, traces: Path, arret
) -> dict[str, Any]:
    """Écrit le fichier de l'objet dans le pack et rend ses mesures."""
    from pipeline import blender, pack_glb

    asset = _dossier_asset(g)
    if logiciel in ("aucun", "godot"):
        glb = validation.glb_essai(g["essai"]) if g["essai"] else None
        if glb is None or not glb.is_file():
            raise FileNotFoundError("le fichier fini de cet objet est introuvable")
        octets = glb.read_bytes()
        faire = (
            pack_glb.fichier_maitre if logiciel == "aucun" else pack_glb.fichier_godot
        )
        sortie.write_bytes(faire(octets, id_asset))
        return _mesurer_glb(sortie, id_asset)
    blend = asset / f"{id_asset}.blend" if asset else None
    if blend is None or not blend.is_file():
        blend = next(iter(sorted(asset.glob("*.blend"))), None) if asset else None
    if blend is None:
        raise FileNotFoundError("le fichier .blend fini de cet objet est introuvable")
    noms = {
        "lods": [f"{id_asset}_LOD{i}" for i in range(3)],
        "collision": (
            f"UCX_{id_asset}_00" if logiciel == "unreal" else f"{id_asset}_COL"
        ),
        "groupe": id_asset,
    }
    r = blender.lancer(
        "exporter",
        {
            "blend": str(blend),
            "sortie": str(sortie),
            "moteur": logiciel,
            "id": id_asset,
            "noms": noms,
        },
        cfg,
        traces,
        arret=arret,
    )
    return dict(
        r["mesures"]
    )  # ses « noeuds » sont lus dans le .fbx rouvert, pas dans ce qu'on a demandé


def executer(
    conn: sqlite3.Connection,
    cfg: dict,
    params: dict,
    tache_id: int | None = None,
    progression=None,
    arret=None,
) -> dict[str, Any]:
    """Prépare le pack d'un projet pour un logiciel : un fichier par objet, les fichiers communs, le LISEZ-MOI, la
    vérification finale, puis le .zip. Un échec laisse le pack en échec, avec l'objet en cause et quoi faire.
    """
    from pipeline import blender

    lot_id, logiciel = int(params["lot_id"]), _logiciel(params["logiciel"])
    try:
        lot = lots_svc._ligne(conn, lot_id)
    except lots_svc.LotIntrouvable as e:
        raise TacheDefinitive(str(e)) from e
    gardes = lots_svc.objets_gardes(conn, lot_id)
    empreinte = _empreinte(logiciel, gardes)
    p = _pack(conn, lot_id, logiciel)
    if p is None:  # tâche relancée à la main depuis la liste des tâches
        maintenant = db.maintenant()
        with db.transaction(conn):
            if _pack(conn, lot_id, logiciel) is None:
                db.inserer(
                    conn,
                    "packs",
                    {
                        "lot_id": lot_id,
                        "logiciel": logiciel,
                        "empreinte": empreinte,
                        "etat": "preparation",
                        "tache_id": tache_id,
                        "objets_total": len(gardes),
                        "cree_le": maintenant,
                        "maj_le": maintenant,
                    },
                )
        p = _pack(conn, lot_id, logiciel)
    pack_id = int(p["id"])
    if not gardes:
        message = "Aucun objet gardé : rien à mettre dans le pack"
        _echouer(conn, pack_id, empreinte, message)
        raise TacheDefinitive(message)
    with db.transaction(conn):
        conn.execute(
            "UPDATE packs SET etat = 'preparation', tache_id = ?, erreur_json = NULL WHERE id = ?",
            (tache_id, pack_id),
        )

    racine = _dossier(lot_id)
    travail = racine / logiciel
    fichiers = travail / "fichiers"
    shutil.rmtree(travail, ignore_errors=True)
    fichiers.mkdir(parents=True)
    objets: list[dict] = []
    _avancer(conn, pack_id, 0, len(gardes), progression)
    for g in gardes:
        if arret is not None and arret():
            raise InterruptedError("préparation du pack arrêtée (arrêt du worker)")
        o, id_asset = g["objet"], _identifiant(g)
        fichier = f"{id_asset}{EXTENSIONS[logiciel]}"
        try:
            mesures = _preparer_objet(
                cfg,
                logiciel,
                g,
                id_asset,
                fichiers / fichier,
                travail / "blender" / id_asset,
                arret,
            )
        except InterruptedError:
            raise
        except blender.BlenderIntrouvable as e:
            _echouer(conn, pack_id, empreinte, str(e), o, fichier)
            raise TacheDefinitive(str(e)) from e
        except blender.EchecBlender as e:
            message = f"Blender n'a pas pu exporter cet objet : {e}"
            _echouer(conn, pack_id, empreinte, message, o, fichier)
            raise TacheDefinitive(message) from e
        except Exception as e:  # tout échec d'un objet se dit sur l'écran, avec l'objet
            message = f"Le fichier de cet objet n'a pas pu être préparé : {e}"
            _echouer(conn, pack_id, empreinte, message, o, fichier)
            raise TacheDefinitive(message) from e
        objets.append(
            {**g, "id_asset": id_asset, "fichier": fichier, "mesures": mesures}
        )
        _avancer(conn, pack_id, len(objets), len(gardes), progression)

    try:
        resultat = _finir(
            conn, cfg, lot, logiciel, objets, fichiers, racine, empreinte, pack_id
        )
    except Exception as e:  # le pack ne reste jamais « en préparation » après sa tâche
        message = f"Le pack n'a pas pu être préparé : {e}"
        _echouer(conn, pack_id, empreinte, message)
        raise TacheDefinitive(message) from e
    evenements.ecrire(
        conn,
        evenements.PACK_PRET,
        f"Pack prêt · {_nom_projet(lot)}",
        f"{LIBELLES[logiciel]} · {resultat['nom_zip']} · {poids(resultat['poids_octets'])}",
        niveau="succes",
        lien=f"/lots/{lot_id}/jeu",
        lot_id=lot_id,
        tache_id=tache_id,
    )
    conn.commit()
    return resultat


def _finir(
    conn: sqlite3.Connection,
    cfg: dict,
    lot: dict,
    logiciel: str,
    objets: list[dict],
    fichiers: Path,
    racine: Path,
    empreinte: str,
    pack_id: int,
) -> dict[str, Any]:
    """Les fichiers communs, le LISEZ-MOI, la vérification finale, puis le .zip, qui ne prend sa place qu'ici."""
    if logiciel == "unity":
        script = fichiers / SCRIPT_UNITY
        script.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(
            chemins.racine() / "pipeline" / "modeles" / Path(SCRIPT_UNITY).name, script
        )
    (fichiers / LISEZ_MOI).write_text(
        _lisez_moi(lot, logiciel, objets), encoding="utf-8"
    )
    verification = _verifier(conn, cfg, lot, logiciel, objets, fichiers)

    contenu = []
    for x in objets:
        o, asset = x["objet"], _dossier_asset(x)
        vignette = asset / "rendus" / "vignette.png" if asset else None
        taille = (fichiers / x["fichier"]).stat().st_size
        contenu.append(
            {
                "fichier": x["fichier"],
                "role": "objet",
                "objet": o["nom"],
                "objet_id": o["id"],
                "image": (
                    f"/api/fichiers/essais/{x['essai']['id']}/vignette.png"
                    if vignette is not None and vignette.is_file()
                    else None
                ),
                "poids_octets": taille,
                "poids": poids(taille),
                "deja_bibliotheque": bool(x["repris"]),
                "marque": lots_svc.DEJA_BIBLIOTHEQUE if x["repris"] else None,
            }
        )
    communs = [(SCRIPT_UNITY, "script")] if logiciel == "unity" else []
    for fichier, role in [*communs, (LISEZ_MOI, "lisez_moi")]:
        taille = (fichiers / fichier).stat().st_size
        contenu.append(
            {
                "fichier": fichier,
                "role": role,
                "objet": None,
                "objet_id": None,
                "image": None,
                "poids_octets": taille,
                "poids": poids(taille),
                "deja_bibliotheque": False,
                "marque": None,
            }
        )

    dossier = nom_de_dossier(lot["nom"])
    nom_zip = f"{dossier}.zip"
    partiel = racine / f"{logiciel}.zip.partiel"
    with zipfile.ZipFile(partiel, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for e in contenu:
            z.write(fichiers / e["fichier"], f"{dossier}/{e['fichier']}")
    final = racine / f"{logiciel}.zip"
    os.replace(partiel, final)
    taille_zip = final.stat().st_size
    maintenant = db.maintenant()
    with db.transaction(conn):
        conn.execute(
            "UPDATE packs SET etat = 'pret', empreinte = ?, objets_faits = ?, objets_total = ?, contenu_json = ?, "
            "verification_json = ?, zip = ?, nom_zip = ?, nb_fichiers = ?, poids_octets = ?, erreur_json = NULL, "
            "pret_le = ?, maj_le = ? WHERE id = ?",
            (
                empreinte,
                len(objets),
                len(objets),
                json.dumps(contenu, ensure_ascii=False),
                json.dumps(verification, ensure_ascii=False),
                str(final.relative_to(chemins.dossier_lots())),
                nom_zip,
                len(contenu),
                taille_zip,
                maintenant,
                maintenant,
                pack_id,
            ),
        )
    return {
        "pack_id": pack_id,
        "nom_zip": nom_zip,
        "nb_fichiers": len(contenu),
        "poids_octets": taille_zip,
    }


def _lisez_moi(lot: dict, logiciel: str, objets: list[dict]) -> str:
    pour = (
        "n'importe quel logiciel (fichiers maîtres .glb)"
        if logiciel == "aucun"
        else LIBELLES[logiciel]
    )
    lignes = [
        f"{_nom_projet(lot).upper()} : pack d'objets 3D",
        "",
        f"Préparé par Atelier 3D le {_date_du_jour()}, pour {pour}.",
        "",
        "Contenu :",
    ]
    for x in objets:
        m = x["mesures"]
        repris = " (déjà dans ta bibliothèque)" if x["repris"] else ""
        lignes.append(
            f"- {x['fichier']} : {x['objet']['nom']}{repris}, {_metres(m['dimensions_m'])}, "
            f"{_nombre(int(m['tris_lod0']))} triangles"
        )
    if logiciel == "unity":
        lignes.append(
            f"- {SCRIPT_UNITY} : le script d'import qui pose la collision de chaque objet"
        )
    lignes += [
        "",
        "Conventions :",
        "- 1 unité = 1 mètre.",
        "- Chaque objet est posé au sol, son point d'ancrage au pied, au centre.",
        "- Haut vers +Z et face avant vers -Y, comme dans Blender.",
        f"- {NIVEAUX[logiciel]}",
        "",
        f"Pour l'importer dans {'ton logiciel' if logiciel == 'aucun' else LIBELLES[logiciel]} :",
        *(f"{i}. {t}" for i, t in enumerate(EMPLOI[logiciel], start=1)),
    ]
    return "\n".join(lignes) + "\n"


# --- vérification finale ---------------------------------------------------------------------------------------


def _lien_revue(conn: sqlite3.Connection, lot_id: int, x: dict) -> str | None:
    """« Revoir cet objet » : sa Validation ; pour un objet repris, celle du projet qui l'a fait."""
    if not x["repris"]:
        return f"/lots/{lot_id}/revue?objet={x['objet']['id']}"
    a = db.une(
        conn, "SELECT lot_id, objet_id FROM assets WHERE id = ?", (x["asset_id"],)
    )
    if a is None or a["lot_id"] is None or a["objet_id"] is None:
        return None
    return f"/lots/{a['lot_id']}/revue?objet={a['objet_id']}"


def _ligne_verif(
    conn: sqlite3.Connection,
    lot_id: int,
    code: str,
    libelle: str,
    defauts: list[tuple[dict | None, str]],
    detail_ok: str | None,
    mesure: bool = True,
) -> dict[str, Any]:
    """Une ligne de la vérification : cochée seulement si elle a été mesurée et ne trouve aucun défaut. Un défaut nomme
    le fichier du pack ; le premier objet en défaut se revoit à la Validation."""
    ok = mesure and not defauts
    premier = next((x for x, _ in defauts if x is not None), None)
    lien = _lien_revue(conn, lot_id, premier) if premier is not None else None
    return {
        "code": code,
        "libelle": libelle,
        "ok": ok,
        "detail": detail_ok if ok else "; ".join(t for _, t in defauts) or None,
        "objet": premier["objet"]["id"] if premier is not None else None,
        "action": {"libelle": REVOIR, "lien": lien} if lien else None,
    }


def _noeud_conforme(nom: str, id_asset: str) -> bool:
    """« <id> », « <id>_LOD0 »…, « <id>_COL-colonly » ; pour Unreal, la collision « UCX_<id>_00 »."""
    return (
        nom.startswith(id_asset)
        or re.fullmatch(rf"UCX_{re.escape(id_asset)}_\d\d", nom) is not None
    )


def _meta(x: dict) -> dict:
    asset = _dossier_asset(x)
    try:
        return (
            json.loads((asset / "meta.json").read_text(encoding="utf-8"))
            if asset
            else {}
        )
    except (OSError, ValueError):
        return {}


def _verifier(
    conn: sqlite3.Connection,
    cfg: dict,
    lot: dict,
    logiciel: str,
    objets: list[dict],
    fichiers: Path,
) -> list[dict[str, Any]]:
    """« Vérification finale », mesurée sur les fichiers du pack, aux tolérances du style du projet."""
    from pipeline import validate

    lot_id = lot["id"]
    style = styles.style_du_lot(conn, lot)
    ext = EXTENSIONS[logiciel]

    # Noms conformes à la règle du projet : l'identifiant, le nom du fichier et les nœuds qu'il porte, lus dans le
    # fichier du pack ; un fichier dont les noms n'ont pas été lus n'est pas coché.
    noms = [
        (x, f"{x['fichier']} : ses noms n'ont pas pu être lus dans le fichier")
        for x in objets
        if x["mesures"].get("noeuds") is None
    ] + [
        (x, f"{x['fichier']} ne suit pas la règle <THEME>_<CATEGORIE>_<Nom>_<Variante>")
        for x in objets
        if x["mesures"].get("noeuds") is not None
        and (
            not REGLE_DES_NOMS.match(x["id_asset"])
            or x["fichier"] != f"{x['id_asset']}{ext}"
            or not all(
                _noeud_conforme(str(n), x["id_asset"]) for n in x["mesures"]["noeuds"]
            )
        )
    ]
    lignes = [
        _ligne_verif(
            conn,
            lot_id,
            "noms",
            "Noms conformes à la règle du projet",
            noms,
            " · ".join(x["id_asset"] for x in objets),
        )
    ]

    # 1 unité = 1 mètre : la taille du niveau le plus fin, lue dans le fichier, est celle de l'objet fini.
    tolerance = style.tolerances.get("dimensions_pct") if style else None
    unite: list[tuple[dict | None, str]] = []
    mesure_unite = tolerance is not None
    if tolerance is None:
        unite.append(
            (None, "le style du projet ne se lit pas : la taille n'est pas vérifiée")
        )
    for x in objets:
        attendu = _meta(x).get("dimensions_m")
        lu = x["mesures"]["dimensions_m"]
        if not attendu or len(attendu) != 3:
            mesure_unite = False
            unite.append((x, f"{x['fichier']} : sa taille attendue manque"))
            continue
        if tolerance is not None and any(
            abs(float(a) - float(b)) > float(a) * tolerance / 100 + 1e-4
            for a, b in zip(attendu, lu, strict=True)
        ):
            unite.append(
                (
                    x,
                    f"{x['fichier']} mesure {_metres(lu)} au lieu de {_metres(attendu)}",
                )
            )
    lignes.append(
        _ligne_verif(
            conn,
            lot_id,
            "unite",
            "1 unité = 1 mètre",
            unite,
            "la taille de chaque objet, lue dans son fichier",
            mesure_unite,
        )
    )

    # Posés au sol, point d'ancrage au pied : les tolérances de la Validation et de l'Essai.
    sol: list[tuple[dict | None, str]] = []
    for x in objets:
        m = x["mesures"]
        bas = float(m["bas_m"])
        if abs(bas) > validation.PRECISION_M:
            sol.append(
                (
                    x,
                    (
                        f"{x['fichier']} flotte à {validation.cm(bas)} au-dessus du sol"
                        if bas > 0
                        else f"{x['fichier']} est enfoncé de {validation.cm(bas)} sous le sol"
                    ),
                )
            )
        largeur, profondeur = (float(v) for v in m["dimensions_m"][:2])
        decalage = math.hypot(*(float(v) for v in m["centre_m"]))
        if decalage > validation.tolerance_ancrage(largeur, profondeur):
            sol.append(
                (
                    x,
                    f"{x['fichier']} a son point d'ancrage décalé de {validation.cm(decalage)}",
                )
            )
    lignes.append(_ligne_verif(conn, lot_id, "sol", AU_SOL, sol, None))

    # Triangles : la somme des niveaux les plus fins, chaque objet dans son budget du style.
    total = sum(int(x["mesures"]["tris_lod0"]) for x in objets)
    budgets: list[tuple[dict | None, str]] = []
    mesure_budgets = style is not None
    if style is None:
        budgets.append(
            (
                None,
                "le style du projet ne se lit pas : les budgets ne sont pas vérifiés",
            )
        )
    for x in objets:
        categorie = _meta(x).get("categorie")
        budget = (
            style.budgets_tris.get(categorie) if style and categorie else None
        ) or None
        tris = int(x["mesures"]["tris_lod0"])
        if budget is None:
            mesure_budgets = False
            budgets.append((x, f"{x['fichier']} : son budget de triangles est inconnu"))
        elif tris > budget:
            budgets.append(
                (
                    x,
                    f"{x['fichier']} : {_nombre(tris)} triangles pour un budget de {_nombre(budget)}",
                )
            )
    lignes.append(
        _ligne_verif(
            conn,
            lot_id,
            "triangles",
            f"{_nombre(total)} triangles au total",
            budgets,
            "chaque objet dans son budget",
            mesure_budgets,
        )
    )

    # Fichiers valides : glTF-Validator sur chaque .glb, tel que le .zip le donne ; un .fbx, Blender l'a rouvert.
    valides: list[tuple[dict | None, str]] = []
    mesure_valides = True
    if ext == ".glb":
        for x in objets:
            c = validate.conformite_gltf(fichiers / x["fichier"], cfg)
            if c.etat == "non exécuté":
                mesure_valides = False
                valides.append((None, c.detail))
                break
            if not c.ok:
                valides.append((x, f"{x['fichier']} : {c.detail}"))
        detail_ok = "glTF-Validator : aucune erreur"
    else:
        detail_ok = "rouverts par Blender après l'export"
    ligne = _ligne_verif(
        conn, lot_id, "fichiers", "Fichiers valides", valides, detail_ok, mesure_valides
    )
    if not mesure_valides:
        ligne["action"] = {"libelle": "Ouvrir les Réglages", "lien": "/reglages"}
    lignes.append(ligne)
    return lignes


# --- l'écran Jeu ------------------------------------------------------------------------------------------------


def _vue_pack(
    conn: sqlite3.Connection, p: dict | None, empreinte: str
) -> dict[str, Any]:
    vue: dict[str, Any] = {
        "id": None,
        "etat": "a_preparer",
        "progression": None,
        "tache_id": None,
        "contenu": [],
        "nom_zip": None,
        "nb_fichiers": 0,
        "nb_objets": 0,
        "poids_octets": 0,
        "poids": None,
        "telecharger": None,
        "verification": [],
        "erreur": None,
    }
    if p is None:
        return vue
    vue["id"] = p["id"]
    if p["etat"] == "preparation" and _tache_active(conn, p["tache_id"]):
        vue.update(
            etat="preparation",
            tache_id=p["tache_id"],
            progression=_progression(p["objets_faits"], p["objets_total"]),
        )
    elif p["empreinte"] != empreinte:
        pass  # les objets ont changé depuis : le pack est à refaire
    elif p["etat"] == "echec":
        vue.update(
            etat="echec", tache_id=p["tache_id"], erreur=_json(p["erreur_json"], None)
        )
    elif _servi(p, empreinte):
        contenu = _json(p["contenu_json"], [])
        vue.update(
            etat="pret",
            tache_id=p["tache_id"],
            contenu=contenu,
            nom_zip=p["nom_zip"],
            nb_fichiers=p["nb_fichiers"],
            nb_objets=sum(1 for e in contenu if e.get("role") == "objet"),
            poids_octets=p["poids_octets"],
            poids=poids(p["poids_octets"]),
            telecharger={"libelle": TELECHARGER, "url": _url(p)},
            verification=_json(p["verification_json"], []),
        )
    return vue


def vue(conn: sqlite3.Connection, lot_id: int) -> dict[str, Any]:
    """L'écran Jeu : le logiciel choisi, son pack (à préparer, en préparation, prêt ou en échec), les packs prêts des
    autres logiciels, le mode d'emploi, et « Terminé » quand le pack a été téléchargé.
    """
    lot = lots_svc._ligne(conn, lot_id)
    objets = lots_svc.objets_du_lot(conn, lot_id)
    gardes = lots_svc.objets_gardes(conn, lot_id, objets)
    logiciel = lot["logiciel"]
    packs = {
        p["logiciel"]: p
        for p in db.toutes(conn, "SELECT * FROM packs WHERE lot_id = ?", (lot_id,))
    }
    empreintes = {code: _empreinte(code, gardes) for code in LIBELLES}
    autres = [
        {
            "logiciel": code,
            "libelle": libelle,
            "nom_zip": packs[code]["nom_zip"],
            "poids": poids(packs[code]["poids_octets"]),
            "url": _url(packs[code]),
        }
        for code, libelle in LOGICIELS
        if code != logiciel and _servi(packs.get(code), empreintes[code])
    ]
    termine = None
    if lots_svc.etape_du_lot(objets, lot) == lots_svc.TERMINE:
        t = dernier_telechargement(conn, lot_id, gardes)
        if t is not None:
            date = lots_svc._date_courte(t["date"])
            termine = {
                "date": t["date"],
                "texte": f"Terminé · pack téléchargé le {date}",
                "url": t["url"],
            }
    return {
        "lot_id": lot_id,
        "logiciel": logiciel,
        "logiciels": [
            {
                "code": code,
                "libelle": libelle,
                "detail": DETAILS[code],
                "choisi": code == logiciel,
            }
            for code, libelle in LOGICIELS
        ],
        "objets": len(gardes),
        "pack": _vue_pack(conn, packs.get(logiciel), empreintes[logiciel]),
        "autres_packs": autres,
        "emploi": {
            "logiciel": "ton logiciel" if logiciel == "aucun" else LIBELLES[logiciel],
            "etapes": EMPLOI[logiciel],
        },
        "termine": termine,
    }


# --- télécharger : « Terminé » --------------------------------------------------------------------------------


def dernier_telechargement(
    conn: sqlite3.Connection, lot_id: int, gardes: list[dict] | None = None
) -> dict[str, Any] | None:
    """Le dernier pack téléchargé du projet : {date, url} (`url` None quand ce .zip n'est plus servi), ou None."""
    p = db.une(
        conn,
        "SELECT * FROM packs WHERE lot_id = ? AND telecharge_le IS NOT NULL "
        "ORDER BY telecharge_le DESC, id DESC LIMIT 1",
        (lot_id,),
    )
    if p is None:
        return None
    gardes = gardes if gardes is not None else lots_svc.objets_gardes(conn, lot_id)
    servi = _servi(p, _empreinte(p["logiciel"], gardes))
    return {"date": p["telecharge_le"], "url": _url(p) if servi else None}


def telecharger(conn: sqlite3.Connection, pack_id: int, nom: str) -> tuple[Path, str]:
    """Le .zip d'un pack prêt et à jour, et son nom. Le télécharger rend « Terminé » le projet qui est au Jeu.
    FileNotFoundError pour un pack inconnu, pas prêt ou plus à jour."""
    p = db.une(conn, "SELECT * FROM packs WHERE id = ?", (pack_id,))
    if p is None or p["nom_zip"] != nom:
        raise FileNotFoundError(nom)
    lot = lots_svc._ligne(conn, p["lot_id"])
    if not _servi(
        p, _empreinte(p["logiciel"], lots_svc.objets_gardes(conn, p["lot_id"]))
    ):
        raise FileNotFoundError(nom)
    maintenant = db.maintenant()
    with db.transaction(conn):
        conn.execute(
            "UPDATE packs SET telecharge_le = ? WHERE id = ?", (maintenant, pack_id)
        )
        if lot["essai_fait"]:
            conn.execute(
                "UPDATE lots SET jeu_fait = 1, maj_le = ? WHERE id = ?",
                (maintenant, lot["id"]),
            )
        evenements.ecrire(
            conn,
            "pack_telecharge",
            f"Pack téléchargé · {_nom_projet(lot)}",
            f"{LIBELLES[p['logiciel']]} · {p['nom_zip']}",
            niveau="info",
            lien=f"/lots/{lot['id']}/jeu",
            lot_id=lot["id"],
        )
    lots_svc.synchroniser_etat(conn, lot["id"])
    conn.commit()
    return _chemin_zip(p), p["nom_zip"]
