"""Doublures des programmes que l'app lance sur la machine : Blender et glTF-Validator.

Le banc d'essai met en tête du PATH deux commandes, `blender` et `gltf_validator`, qui lancent ce fichier. L'app les
appelle exactement comme les vrais : même ligne de commande, mêmes fichiers d'entrée et de sortie, même lecture du
rapport. Seul ce qui se passe derrière est doublé.

- Blender : les commandes de pipeline/bpy_principal.py (version, importer, generer, finir, rendre, apercus,
  exporter). La doublure ne sait pas modeler : l'objet qu'elle rend est toujours une boîte (pour un objet fait par
  script, autant de boîtes séparées que de pièces déclarées par son MANIFESTE), à la taille que la vraie finition
  viserait (la taille du type dans le style ; les proportions de l'objet reçu pour un objet fait par IA), découpée pour
  tenir le budget de triangles et les ratios des niveaux de détail du style, posée au sol, centrée, avec une collision.
  Ses aperçus et ses rendus dépendent d'une graine (réglages et seed d'une variante ; objet et vue d'un rendu) : deux
  variantes différentes donnent deux images bien distinctes, comme le vrai Blender. Ses « .blend » sont des GLB : seule
  la doublure les relit. Pour « exporter » (le .fbx d'un objet pour Unity ou Unreal), elle n'écrit pas un vrai FBX :
  l'en-tête d'un FBX binaire, les noms que l'app a demandés (groupe, niveaux de détail, collision, et « LodGroup » pour
  Unreal), puis « doublure du banc d'essai » ; elle rend les mesures du niveau le plus fin du « .blend », et les noms
  des objets écrits (`noeuds`), comme le vrai Blender les lit dans le .fbx rouvert.
- glTF-Validator : relit le GLB ; aucune erreur s'il se lit, une erreur sinon.

Chaque appel est noté dans <ATELIER_DOUBLURES>/appels.jsonl (« exporter » avec le moteur demandé). Un scénario peut
programmer la réponse d'un appel dans <ATELIER_DOUBLURES>/file_<outil>.json : une liste lue sous verrou, dont la
première entrée qui correspond à la commande (ou à « * ») est consommée. Sans entrée programmée, la doublure fait ce que
ferait le vrai programme. Une entrée programmée fait échouer l'appel (erreur, arrêt brutal), sauf les réglages de
« finir » et d'« exporter », qui peuvent aller ensemble. Pour « finir », l'objet est fini comme d'habitude, puis
- `pied` : soulevé de `pied` mètres au-dessus du sol (un objet qui flotte, pour un scénario qui le veut) ;
- `couleur` : peint de cette couleur (« #RRGGBB », sRGB comme la palette du style), tous ses niveaux de détail, au
  lieu de la couleur par défaut (un objet loin ou près de la palette, pour un scénario qui le veut) ;
- `proportions` : [largeur X, profondeur Y, hauteur Z], fini à ces proportions, sa plus grande dimension gardée
  (celle que la finition vise : la plus grande taille prévue). Un objet fait par IA, que le contrôle « Dimensions »
  ne juge que sur sa plus grande dimension, le passe : aussi large que haut ([1, 0.5, 1]), il est fini bien plus
  large que la liste ne le prévoit, comme un objet reçu de Meshy à d'autres proportions (un objet qui mord sur son
  voisin dans la scène de l'Essai, pour un scénario qui le veut). Une `echelle` de tout l'objet ne le ferait pas :
  au-delà de 5 % sur sa plus grande dimension, le contrôle bloque et l'app commande un nouvel objet à Meshy.
Pour « exporter », l'objet fini ne change pas : c'est le .fbx sorti qui change, avec les mesures qu'elle en rend
- `echelle` : mis à cette échelle depuis l'origine (`dimensions_m`, `bas_m` et `centre_m` multipliés par elle : un
  .fbx sorti à la mauvaise unité, pour un scénario qui le veut) ;
- `pied` : puis soulevé de `pied` mètres (`bas_m` monte, le reste ne bouge pas : un .fbx sorti au-dessus du sol).
Pour « importer », `tronque` : le fichier reçu est tronqué pour de bon, sur le disque (un téléchargement coupé, pour
un scénario qui le veut). La doublure le coupe à la moitié de ses octets avant de l'ouvrir : son en-tête de .glb
annonce toujours la longueur du fichier entier, que le disque n'a plus. Puis elle fait ce que ferait le vrai Blender
devant un tel fichier : l'import échoue, avec le message que le vrai script rapporte (`GLB_TRONQUE`). Elle n'en garde
aucune mémoire : elle le lit sur le fichier lui-même (`glb_tronque`). Tout import suivant de ce fichier échoue donc de
même, sans consommer de réponse programmée, et un autre fichier (un nouvel objet reçu) s'importe comme d'habitude. Le
journal note chaque import avec ce que le fichier pèse et ce que son en-tête annonce (`taille`, `annonce`) et
l'empreinte de son contenu, lus après la coupe : un scénario peut prouver que le fichier ouvert était tronqué, ou
intact. Une autre commande refuse `tronque`, comme les réglages.

Couleurs : la doublure écrit, comme le vrai Blender, un facteur de couleur de base glTF en valeurs linéaires (la
spécification glTF ; une texture, elle, serait en sRGB). Un objet peint « #3C78C4 » porte donc le facteur linéaire de
cette couleur, et se voit #3C78C4. La couleur par défaut, (180, 160, 130) sur 255 en facteur, se voit environ #DBD0BD.
"""

from __future__ import annotations

import fcntl
import json
import math
import os
import re
import sys
from contextlib import contextmanager
from pathlib import Path

VUES = ("face", "dos", "profil", "trois_quarts", "dessus")
# app (Z en haut, face avant -Y) -> glTF (Y en haut, face avant +Z), en vecteurs ligne : v @ APP_VERS_GLTF
APP_VERS_GLTF = ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0))
GLTF_VERS_APP = ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))
CASES_UV = 3  # 6 faces dans une grille UV de 3 × 3 cases, sans chevauchement
DECOUPE_MAX = 10  # 12 × 10² = 1 200 triangles au plus pour le niveau de détail 0
# La couleur de base par défaut, en facteur glTF (linéaire) sur 255 : elle se voit #DBD0BD.
COULEUR_DEFAUT = (180, 160, 130, 255)
# Les réponses programmées qui ne sont pas des échecs : des réglages, par commande.
REGLAGES = {"finir": ("pied", "couleur", "proportions"), "exporter": ("echelle", "pied")}
# Les moteurs de jeu pour lesquels « exporter » écrit un .fbx.
MOTEURS_FBX = ("unity", "unreal")
# Ce que le vrai script (pipeline/bpy_principal.py) rapporte quand on lui fait importer un .glb tronqué : l'importeur
# glTF de Blender refuse le fichier (« Bad GLB: file size doesn't match ») et bpy.ops lève une RuntimeError.
GLB_TRONQUE = "RuntimeError: Error: Bad GLB: file size doesn't match"
# L'en-tête d'un .glb, en octets : la marque « glTF », la version, la longueur du fichier (4 octets chacune).
ENTETE_GLB = 12


def facteur_lineaire(hexa: str) -> tuple[float, float, float, float]:
    """Le facteur de couleur de base glTF (RGBA linéaire, 0-1) d'une couleur « #RRGGBB » en sRGB : ce que le vrai
    Blender écrit pour un matériau de cette couleur. Courbe sRGB standard ; ValueError si `hexa` n'est pas une
    couleur."""
    if not isinstance(hexa, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", hexa):
        raise ValueError(f"couleur attendue sous la forme « #RRGGBB », reçu {hexa!r}")
    srgb = [int(hexa[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb)
    return (r, g, b, 1.0)


# --- journal et réponses programmées ------------------------------------------------------------------------


def _dossier() -> Path:
    d = Path(os.environ.get("ATELIER_DOUBLURES") or ".")
    d.mkdir(parents=True, exist_ok=True)
    return d


@contextmanager
def _verrou():
    with (_dossier() / ".verrou").open("a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def noter(outil: str, appel: dict) -> None:
    with _verrou(), (_dossier() / "appels.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"outil": outil, **appel}, ensure_ascii=False) + "\n")


def empreinte(chemin: str | Path) -> str | None:
    """L'empreinte SHA-256 du contenu d'un fichier, ou None s'il ne se lit pas : deux passages qui notent la même
    empreinte ont lu le même contenu, quel que soit le chemin."""
    import hashlib

    try:
        return hashlib.sha256(Path(chemin).read_bytes()).hexdigest()
    except OSError:
        return None


def reponse_programmee(outil: str, commande: str) -> dict | None:
    fichier = _dossier() / f"file_{outil}.json"
    with _verrou():
        if not fichier.is_file():
            return None
        file = json.loads(fichier.read_text(encoding="utf-8") or "[]")
        for i, r in enumerate(file):
            if r.get("commande") in (commande, "*"):
                del file[i]
                fichier.write_text(json.dumps(file, ensure_ascii=False), encoding="utf-8")
                return r
    return None


def mesure_glb(chemin: str | Path) -> tuple[int | None, int | None]:
    """Ce qu'un .glb pèse sur le disque et ce que son en-tête annonce : (taille, annonce), en octets. L'en-tête d'un
    .glb tient en 12 octets : la marque « glTF », la version, puis la longueur du fichier entier. `annonce` vaut None
    si le fichier ne porte pas cette marque ; les deux valent None s'il ne se lit pas."""
    try:
        with Path(chemin).open("rb") as f:
            entete = f.read(ENTETE_GLB)
            taille = os.fstat(f.fileno()).st_size
    except OSError:
        return None, None
    if entete[:4] != b"glTF":
        return taille, None
    # Un en-tête coupé avant la fin de sa longueur annonce ce qu'il en reste : jamais la taille du fichier.
    return taille, int.from_bytes(entete[8:ENTETE_GLB], "little")


def glb_tronque(chemin: str | Path) -> bool:
    """Un .glb coupé (un téléchargement qui s'est arrêté avant la fin) : il porte la marque « glTF », mais son en-tête
    annonce une autre longueur que celle du fichier. Lu sur le fichier lui-même, à chaque fois : le vrai Blender
    refuse un tel fichier (`GLB_TRONQUE`)."""
    taille, annonce = mesure_glb(chemin)
    return annonce is not None and annonce != taille


def _tronquer(chemin: str | Path) -> bool:
    """Coupe le fichier à la moitié de ses octets, sur le disque, comme un téléchargement arrêté en route : le début
    reste, en-tête compris. Renvoie False s'il ne se lit pas ou n'est pas un .glb entier (rien n'est alors coupé)."""
    taille, annonce = mesure_glb(chemin)
    if taille is None or annonce != taille:
        return False
    os.truncate(chemin, taille // 2)
    return True


# --- géométrie ---------------------------------------------------------------------------------------------


def _produit(points, matrice):
    import numpy as np

    return np.asarray(points, dtype=float) @ np.asarray(matrice, dtype=float)


def _boite(dims, n: int):
    """Boîte posée au sol et centrée (repère de l'app), faces séparées découpées en n × n, chacune dans sa case UV."""
    import numpy as np

    dx, dy, dz = (d / 2 for d in dims)
    # Chaque face : un coin et deux côtés, dans le sens trigonométrique vu de l'extérieur.
    reperes = (
        ((1, -1, -1), (0, 2, 0), (0, 0, 2)),
        ((-1, 1, -1), (0, -2, 0), (0, 0, 2)),
        ((1, 1, -1), (-2, 0, 0), (0, 0, 2)),
        ((-1, -1, -1), (2, 0, 0), (0, 0, 2)),
        ((-1, -1, 1), (2, 0, 0), (0, 2, 0)),
        ((-1, 1, -1), (2, 0, 0), (0, -2, 0)),
    )
    sommets, faces, uv = [], [], []
    marge = 0.08 / CASES_UV
    for k, (o, a, b) in enumerate(reperes):
        u0, v0 = (k % CASES_UV) / CASES_UV, (k // CASES_UV) / CASES_UV
        base = len(sommets)
        for j in range(n + 1):
            for i in range(n + 1):
                s, t = i / n, j / n
                x, y, z = (o[c] + a[c] * s + b[c] * t for c in range(3))
                sommets.append((x * dx, y * dy, z * dz + dz))
                uv.append(
                    (
                        u0 + marge + s * (1 / CASES_UV - 2 * marge),
                        v0 + marge + t * (1 / CASES_UV - 2 * marge),
                    )
                )
        for j in range(n):
            for i in range(n):
                q = base + j * (n + 1) + i
                faces += [(q, q + 1, q + n + 2), (q, q + n + 2, q + n + 1)]
    return np.array(sommets), np.array(faces), np.array(uv)


def _maillage(dims, n: int, pieces: int = 1, facteur=COULEUR_DEFAUT):
    """`pieces` boîtes côte à côte le long de X (séparées d'un écart), qui remplissent ensemble `dims` ; chaque
    pièce a sa bande de la grille UV. `facteur` : la couleur de base du matériau, en facteur glTF (linéaire), sur 255
    ou entre 0 et 1."""
    import numpy as np
    import trimesh

    largeur, profondeur, hauteur = (float(x) for x in dims)
    ecart = largeur * 0.1 / pieces if pieces > 1 else 0.0
    cote = (largeur - ecart * (pieces - 1)) / pieces
    sommets, faces, uvs = [], [], []
    for k in range(pieces):
        s, f, uv = _boite((cote, profondeur, hauteur), n)
        s[:, 0] += -largeur / 2 + cote / 2 + k * (cote + ecart)
        faces.append(f + sum(len(x) for x in sommets))
        sommets.append(s)
        uvs.append(np.column_stack([uv[:, 0], (uv[:, 1] + k) / pieces]))
    m = trimesh.Trimesh(
        vertices=_produit(np.vstack(sommets), APP_VERS_GLTF), faces=np.vstack(faces), process=False
    )
    m.visual = trimesh.visual.TextureVisuals(
        uv=np.vstack(uvs),
        material=trimesh.visual.material.PBRMaterial(
            baseColorFactor=facteur, metallicFactor=0.0, roughnessFactor=0.8
        ),
    )
    return m


def _ecrire_glb(chemin: Path, noeuds: dict) -> None:
    import trimesh

    scene = trimesh.Scene()
    for nom, m in noeuds.items():
        scene.add_geometry(m, node_name=nom, geom_name=nom)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(trimesh.exchange.gltf.export_glb(scene))


def _lire(chemin: str | Path):
    """Les morceaux d'un GLB (ou d'un « .blend » de la doublure), dans le repère de l'app."""
    import trimesh

    scene = trimesh.load(str(chemin), file_type="glb", force="scene", process=False)
    morceaux = []
    for noeud in scene.graph.nodes_geometry:
        transform, nom_geom = scene.graph[noeud]
        g = scene.geometry.get(nom_geom)
        if isinstance(g, trimesh.Trimesh) and len(g.faces):
            g = g.copy()
            g.apply_transform(transform)
            g.vertices = _produit(g.vertices, GLTF_VERS_APP)
            morceaux.append(g)
    return morceaux


def _niveau_le_plus_fin(chemin: str | Path):
    """Le niveau de détail le plus fin (le nœud « …_LOD0 ») d'un « .blend » de la doublure, dans le repère de l'app ;
    ValueError s'il n'en a pas."""
    import trimesh

    scene = trimesh.load(str(chemin), file_type="glb", force="scene", process=False)
    for noeud in scene.graph.nodes_geometry:
        if str(noeud).endswith("_LOD0"):
            transform, nom_geom = scene.graph[noeud]
            g = scene.geometry[nom_geom].copy()
            g.apply_transform(transform)
            g.vertices = _produit(g.vertices, GLTF_VERS_APP)
            return g
    raise ValueError(f"aucun niveau de détail « _LOD0 » dans {chemin}")


def _composantes(morceaux):
    """Les morceaux reliés par des sommets partagés (sans scipy ni networkx, absents de l'app)."""
    import numpy as np
    import trimesh

    tout = trimesh.util.concatenate(morceaux)
    tout.merge_vertices(merge_tex=True, merge_norm=True)
    etiquettes = np.arange(len(tout.vertices))
    aretes = tout.edges_unique
    while True:
        mini = np.minimum(etiquettes[aretes[:, 0]], etiquettes[aretes[:, 1]])
        nouvelles = etiquettes.copy()
        np.minimum.at(nouvelles, aretes[:, 0], mini)
        np.minimum.at(nouvelles, aretes[:, 1], mini)
        nouvelles = nouvelles[nouvelles]
        if np.array_equal(nouvelles, etiquettes):
            break
        etiquettes = nouvelles
    par_face = etiquettes[tout.faces[:, 0]]
    return [tout.submesh([np.flatnonzero(par_face == e)], append=True) for e in np.unique(par_face)]


def _dims(m) -> list[float]:
    mini, maxi = m.bounds
    return [round(float(x), 4) for x in (maxi - mini)]


def _style(entree: dict) -> dict:
    return entree.get("style") or {}


# --- Blender -----------------------------------------------------------------------------------------------


def _version(entree: dict) -> dict:
    return {"version": "5.2.2 LTS"}


def _importer(entree: dict) -> dict:
    morceaux = _lire(entree["glb"])
    dossier = Path(entree["dossier"])
    dossier.mkdir(parents=True, exist_ok=True)
    blend = dossier / "generation.blend"
    blend.write_bytes(Path(entree["glb"]).read_bytes())
    import trimesh

    tout = trimesh.util.concatenate(morceaux)
    return {
        "blend": str(blend),
        "objet": entree["id"],
        "tris": len(tout.faces),
        "dimensions_m": _dims(tout),
        "materiaux": [],
        "images": [],
    }


def _dimensions_type(style: dict, type_objet: str | None, defaut=(0.5, 0.5, 0.5)) -> list[float]:
    d = (style.get("dimensions_m") or {}).get(type_objet or "")
    return [float(x) for x in d] if d else list(defaut)


def _generer(entree: dict) -> dict:
    nom = Path(entree["fichier"]).stem
    dims = _dimensions_type(_style(entree), nom)
    dossier = Path(entree["dossier"])
    blend = dossier / "generation.blend"
    m = _maillage(dims, 4)
    _ecrire_glb(blend, {entree["id"]: m})
    return {
        "blend": str(blend),
        "objet": entree["id"],
        "tris": len(m.faces),
        "dimensions_m": [round(float(x), 4) for x in dims],
        "materiaux": [],
        "generateur": {"nom": nom, "version": "doublure"},
        "params": {
            k: v
            for k, v in (entree.get("params") or {}).items()
            if isinstance(v, int | float | str)
        },
    }


def _finir(
    entree: dict,
    pied: float = 0.0,
    couleur: str | None = None,
    proportions: list[float] | None = None,
) -> dict:
    style = _style(entree)
    infos = entree.get("infos") or {}
    voie = entree.get("voie", "code")
    id_asset = entree["id"]
    categorie = infos.get("categorie")
    morceaux = _composantes(_lire(entree["blend"]))
    tris_generation = int(sum(len(m.faces) for m in morceaux))
    attendu = infos.get("dimensions_m") or _dimensions_type(
        style, infos.get("dimensions_type"), (0, 0, 0)
    )
    normalisation: dict = {"dimensions_type": infos.get("dimensions_type")}
    if voie == "code":
        dims = (
            [float(x) for x in attendu]
            if all(attendu)
            else _dims(max(morceaux, key=lambda m: m.area))
        )
        pieces = int(infos.get("pieces_declarees") or 1)
    else:
        # Comme la vraie finition d'un objet reçu : les débris partent, l'échelle se fait sur la plus grande taille.
        corps = max(morceaux, key=lambda m: m.area)
        mesure = _dims(corps)
        echelle = (max(attendu) / max(mesure)) if all(attendu) and max(mesure) > 0 else 1.0
        dims = [x * echelle for x in mesure]
        pieces = 1
        normalisation["reparation"] = {"pieces": 1, "debris_retires": len(morceaux) - 1}
        normalisation["echelle"] = round(echelle, 5)
    if proportions:
        # Réponse programmée : l'objet est fini à ces proportions, sa plus grande dimension gardée (voir en tête).
        grande = max(dims)
        dims = [grande * float(p) / max(proportions) for p in proportions]
    budget = int((style.get("budgets_tris") or {}).get(categorie, 12 * DECOUPE_MAX**2))
    ratios = list(style.get("lod_ratios") or [1.0, 0.5, 0.25])
    n0 = max(2, min(DECOUPE_MAX, int(math.sqrt(budget / (12 * pieces)))))
    decoupes = [n0] + [max(1, round(n0 * math.sqrt(r))) for r in ratios[1:3]]
    # Réponse programmée `couleur` : tous les niveaux de détail sont peints de cette couleur (la collision, jamais
    # montrée, garde la couleur par défaut).
    facteur = facteur_lineaire(couleur) if couleur else COULEUR_DEFAUT
    lods = [_maillage(dims, n, pieces, facteur) for n in decoupes]
    collision = _maillage(dims, 1)
    if pied:
        # Réponse programmée : tout l'objet (ses niveaux de détail et sa collision) flotte à `pied` mètres du sol.
        # Le haut est Z dans le repère de l'app, Y dans celui du glTF où sont déjà les maillages.
        for m in (*lods, collision):
            m.apply_translation((0.0, float(pied), 0.0))
    dossier = Path(entree["dossier"])
    dossier.mkdir(parents=True, exist_ok=True)
    glb, fbx, blend = (dossier / f"{id_asset}{ext}" for ext in (".glb", ".fbx", ".blend"))
    noeuds = {f"{id_asset}_LOD{i}": m for i, m in enumerate(lods)}
    noeuds[f"{id_asset}_COL"] = collision
    _ecrire_glb(glb, noeuds)
    fbx.write_bytes(b"Kaydara FBX Binary  \x00\x1a\x00" + b"doublure du banc d'essai")
    blend.write_bytes(glb.read_bytes())
    normalisation["dimensions_m"] = [round(float(x), 4) for x in dims]
    normalisation["dimensions_attendues_m"] = list(attendu) if all(attendu) else None
    rapport = {
        "id": id_asset,
        "voie": voie,
        "categorie": categorie,
        "dimensions_type": infos.get("dimensions_type"),
        "symetrique": infos.get("symetrique"),
        "pieces_declarees": pieces,
        "tris_generation": tris_generation,
        "normalisation": normalisation,
        "materiaux": {"images": []},
        "tris_lod0": len(lods[0].faces),
        "tris_lod1": len(lods[1].faces),
        "tris_lod2": len(lods[2].faces),
        "tris_collision": len(collision.faces),
        "fichiers": {"glb": glb.name, "fbx": fbx.name, "blend": blend.name},
        "textures": [],
    }
    (dossier / "rapport_interne.json").write_text(
        json.dumps(rapport, ensure_ascii=False), encoding="utf-8"
    )
    return rapport


def _image(chemin: str | Path, taille: int, graine: str) -> None:
    """Une image qui dépend de sa graine : forme et couleurs bien distinctes d'une graine à l'autre."""
    import hashlib

    from PIL import Image, ImageDraw

    h = hashlib.sha1(graine.encode()).digest()
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (taille, taille), (h[0], h[1], h[2]))
    dessin = ImageDraw.Draw(image)
    for i in range(4):
        x0, y0 = h[3 + i] % (taille // 2), h[7 + i] % (taille // 2)
        cote = taille // 4 + h[11 + i] % (taille // 3)
        dessin.rectangle(
            (x0, y0, x0 + cote, y0 + cote), fill=(h[15 + i], h[(16 + i) % 20], 255 - h[i])
        )
    image.save(chemin, "PNG")


def _rendre(entree: dict) -> dict:
    taille = int(entree.get("taille_px") or 512)
    dossier = Path(entree["dossier"])
    for vue in VUES:
        _image(dossier / f"{vue}.png", taille, f"{entree.get('id')}-{vue}")
    return {"moteur": entree.get("moteur", "eevee"), "vues": list(VUES), "taille_px": taille}


def _apercus(entree: dict) -> dict:
    nom = Path(entree["fichier"]).stem
    dims = _dimensions_type(_style(entree), nom)
    resultats = []
    for v in entree.get("variantes") or []:
        graine = json.dumps([v.get("params"), v.get("seed")], sort_keys=True)
        _image(v["sortie"], int(entree.get("taille_px") or 384), graine)
        resultats.append(
            {
                "ok": True,
                "sortie": v["sortie"],
                "tris": 48,
                "dimensions_m": [round(float(x), 4) for x in dims],
            }
        )
    return {"variantes": resultats, "moteur": entree.get("moteur", "eevee")}


def _exporter(entree: dict, echelle: float = 1.0, pied: float = 0.0) -> dict:
    """Le .fbx d'un objet pour Unity ou Unreal. entree : blend (le « .blend » de l'objet fini), sortie (le .fbx à
    écrire), moteur (unity | unreal), id, noms {lods : 3 noms, collision, groupe}, que l'app décide.

    Pas un vrai FBX : l'en-tête d'un FBX binaire (le même que le .fbx de « finir »), puis les noms reçus (groupe,
    niveaux de détail, collision), et « LodGroup » pour Unreal, séparés par un octet nul, puis « doublure du banc
    d'essai ». Le vrai Blender rouvre le .fbx écrit pour le mesurer ; la doublure mesure le niveau le plus fin du
    « .blend » : le même objet, dans le repère de l'app (Z en haut, mètres). Elle rend aussi, dans « noeuds », les
    noms des objets écrits (groupe, niveaux de détail, collision ; « LodGroup » est un réglage du groupe, pas un
    objet), triés comme le vrai Blender les lit dans le .fbx rouvert.

    Réponses programmées (pas des échecs) : `echelle` met le .fbx sorti à cette échelle depuis l'origine, puis
    `pied` le soulève ; le .fbx écrit en garde la trace (« echelle=100 », « pied=0.03 ») et ses mesures les suivent. L'objet
    fini, lui, ne change pas."""
    moteur = entree.get("moteur")
    if moteur not in MOTEURS_FBX:
        raise ValueError(f"moteur {moteur!r} inconnu (attendu : {', '.join(MOTEURS_FBX)})")
    noms = entree["noms"]
    lods = [str(n) for n in noms["lods"]]
    if len(lods) != 3:
        raise ValueError(f"3 noms de niveaux de détail attendus, reçu {lods!r}")
    objets = [str(noms["groupe"]), *lods, str(noms["collision"])]
    ecrits = [*objets, "LodGroup"] if moteur == "unreal" else list(objets)
    lod0 = _niveau_le_plus_fin(entree["blend"])
    if echelle != 1.0:
        lod0.apply_scale(echelle)
        ecrits.append(f"echelle={echelle:g}")
    if pied:
        lod0.apply_translation((0.0, 0.0, pied))
        ecrits.append(f"pied={pied:g}")
    sortie = Path(entree["sortie"])
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_bytes(
        b"Kaydara FBX Binary  \x00\x1a\x00"
        + b"\x00".join(n.encode("utf-8") for n in ecrits)
        + b"\x00doublure du banc d'essai"
    )
    mini, maxi = lod0.bounds
    return {
        "fichier": sortie.name,
        "mesures": {
            "dimensions_m": [round(float(x), 4) for x in (maxi - mini)],
            "bas_m": round(float(mini[2]), 4),
            "centre_m": [round(float(mini[i] + maxi[i]) / 2, 4) for i in (0, 1)],
            "tris_lod0": len(lod0.faces),
            "noeuds": sorted(objets),
        },
    }


COMMANDES = {
    "version": _version,
    "importer": _importer,
    "generer": _generer,
    "finir": _finir,
    "rendre": _rendre,
    "apercus": _apercus,
    "exporter": _exporter,
}


def _ecrire(chemin: str, contenu: dict) -> None:
    Path(chemin).write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")


def blender(args: list[str]) -> int:
    if "--version" in args:
        noter("blender", {"commande": "--version"})
        print("Blender 5.2.2 LTS (doublure du banc d'essai)")
        return 0
    apres = args[args.index("--") + 1 :] if "--" in args else []
    if len(apres) < 2:
        print("doublure de Blender : attendu « -- <entree.json> <sortie.json> »", file=sys.stderr)
        return 2
    chemin_entree, chemin_sortie = apres[:2]
    entree = json.loads(Path(chemin_entree).read_text(encoding="utf-8"))
    commande = str(entree.get("commande"))
    appel = {"commande": commande, "id": entree.get("id")}
    programmee = None
    if commande == "importer":
        glb = str(entree.get("glb") or "")
        # Un fichier déjà tronqué le reste, sans consommer de réponse programmée. Sinon, la réponse programmée
        # `tronque` le coupe pour de bon, sur le disque, avant qu'il soit ouvert.
        if not glb_tronque(glb):
            programmee = reponse_programmee("blender", commande)
            if programmee is not None and programmee.get("tronque"):
                _tronquer(glb)
        # Le GLB importé, l'empreinte de son contenu, ce qu'il pèse et ce que son en-tête annonce, lus après la
        # coupe : un scénario peut prouver que Blender reprend l'objet déjà reçu de Meshy (même contenu) ou en
        # importe un nouveau, et que le fichier ouvert était tronqué (taille ≠ annonce) ou intact.
        taille, annonce = mesure_glb(glb)
        appel.update(
            {
                "glb": os.path.abspath(glb) if glb else "",
                "empreinte": empreinte(glb),
                "taille": taille,
                "annonce": annonce,
            }
        )
    elif commande == "exporter":
        # Le moteur demandé : un scénario peut prouver que l'app exporte chaque objet pour Unity ou pour Unreal.
        appel["moteur"] = entree.get("moteur")
    noter("blender", appel)
    if commande == "importer":
        if glb_tronque(glb):
            # Comme le vrai Blender devant un .glb coupé, que la doublure vienne de le couper ou qu'il l'ait été avant.
            _ecrire(chemin_sortie, {"ok": False, "erreur": GLB_TRONQUE})
            return 1
        if programmee is not None and programmee.get("tronque"):
            _ecrire(
                chemin_sortie,
                {
                    "ok": False,
                    "erreur": f"« tronque » programmé, mais le fichier à importer n'est pas un .glb entier : {glb!r} "
                    f"({taille!r} octets, {annonce!r} annoncés)",
                },
            )
            return 1
    else:
        programmee = reponse_programmee("blender", commande)
        if programmee is not None and programmee.get("tronque"):
            _ecrire(
                chemin_sortie,
                {
                    "ok": False,
                    "erreur": f"« tronque » ne se programme que pour « importer », pas « {commande} »",
                },
            )
            return 1
    reglages: dict = {}
    connus = sorted({k for ks in REGLAGES.values() for k in ks})
    if programmee is not None and any(k in programmee for k in connus):
        # Pas un échec : « finir » rend un objet qui flotte, d'une autre couleur ou d'autres proportions (voir _finir),
        # « exporter » un .fbx sorti au-dessus du sol ou à une autre échelle (voir _exporter) ; une autre commande ne
        # sait pas le faire.
        refuses = [k for k in connus if k in programmee and k not in REGLAGES.get(commande, ())]
        if refuses:
            _ecrire(
                chemin_sortie,
                {
                    "ok": False,
                    "erreur": " ; ".join(
                        f"« {k} » ne se programme que pour "
                        + " ou ".join(f"« {c} »" for c, ks in REGLAGES.items() if k in ks)
                        + f", pas « {commande} »"
                        for k in refuses
                    ),
                },
            )
            return 1
        if "pied" in programmee:
            reglages["pied"] = float(programmee["pied"])
        if "echelle" in programmee:
            reglages["echelle"] = float(programmee["echelle"])
            if not reglages["echelle"] > 0:
                _ecrire(
                    chemin_sortie,
                    {
                        "ok": False,
                        "erreur": f"« echelle » programmée : {programmee['echelle']!r} (> 0 attendu)",
                    },
                )
                return 1
        if "couleur" in programmee:
            try:
                facteur_lineaire(programmee["couleur"])
            except ValueError as e:
                _ecrire(chemin_sortie, {"ok": False, "erreur": f"« couleur » programmée : {e}"})
                return 1
            reglages["couleur"] = programmee["couleur"]
        if "proportions" in programmee:
            brut = programmee["proportions"]
            try:
                valeurs = [float(x) for x in brut]
            except (TypeError, ValueError):
                valeurs = []
            if len(valeurs) != 3 or not all(x > 0 for x in valeurs):
                _ecrire(
                    chemin_sortie,
                    {
                        "ok": False,
                        "erreur": f"« proportions » programmées : {brut!r} (3 nombres > 0 attendus : "
                        "largeur, profondeur, hauteur)",
                    },
                )
                return 1
            reglages["proportions"] = valeurs
        programmee = None
    if programmee is not None:
        if programmee.get("plante"):
            print(
                f"doublure de Blender : arrêt brutal programmé pendant « {commande} »",
                file=sys.stderr,
            )
            return 134
        _ecrire(
            chemin_sortie, {"ok": False, "erreur": programmee.get("erreur") or "échec programmé"}
        )
        return 1
    fn = COMMANDES.get(commande)
    if fn is None:
        _ecrire(
            chemin_sortie,
            {"ok": False, "erreur": f"commande inconnue de la doublure : {commande!r}"},
        )
        return 1
    try:
        _ecrire(chemin_sortie, {"ok": True, **fn(entree, **reglages)})
    except Exception as e:  # noqa: BLE001 - comme bpy_principal : tout échec part dans le rapport
        _ecrire(chemin_sortie, {"ok": False, "erreur": f"{type(e).__name__}: {e}"})
        return 1
    return 0


# --- glTF-Validator ----------------------------------------------------------------------------------------


def gltf_validator(args: list[str]) -> int:
    if "--version" in args:
        noter("gltf_validator", {"commande": "--version"})
        print("gltf_validator 2.0.0-dev.3.10 (doublure du banc d'essai)")
        return 0
    glb = args[-1] if args else ""
    # Le chemin complet et l'empreinte du contenu : un scénario peut ainsi prouver que plusieurs passages relisent
    # le même fichier, inchangé (un nom seul ne distingue ni un autre dossier ni un fichier réécrit).
    noter(
        "gltf_validator",
        {
            "commande": "valider",
            "fichier": Path(glb).name,
            "chemin": os.path.abspath(glb) if glb else "",
            "empreinte": empreinte(glb),
        },
    )
    programmee = reponse_programmee("gltf_validator", "valider")
    if programmee is not None:
        messages = [{"severity": 0, "message": m} for m in programmee.get("erreurs", [])]
        print(
            json.dumps(
                {"issues": {"numErrors": len(messages), "numWarnings": 0, "messages": messages}}
            )
        )
        return 0
    try:
        _lire(glb)
        issues = {"numErrors": 0, "numWarnings": 0, "messages": []}
    except Exception as e:  # noqa: BLE001 - un fichier illisible est une erreur du rapport
        issues = {
            "numErrors": 1,
            "numWarnings": 0,
            "messages": [{"severity": 0, "message": str(e)}],
        }
    print(json.dumps({"issues": issues}))
    return 0


if __name__ == "__main__":
    outil, *reste = sys.argv[1:] or [""]
    if outil == "blender":
        sys.exit(blender(reste))
    if outil == "gltf_validator":
        sys.exit(gltf_validator(reste))
    print(f"doublure inconnue : {outil!r}", file=sys.stderr)
    sys.exit(2)
