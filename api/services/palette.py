"""Palette tirée des images d'inspiration (Nouveau style) : les couleurs dominantes, nommées, à retoucher ensuite. Et
les couleurs de la surface d'un objet fini, comparées à la palette de son style (le verdict de l'Essai).

Calcul local avec Pillow, gratuit et instantané : chaque image est réduite, son fond uni (la couleur de ses bords,
quand ils sont unis) est écarté, puis l'ensemble est réduit à ses couleurs dominantes. Les couleurs proches sont
fusionnées ; chacune reçoit le nom de la couleur la plus proche d'une liste de noms courants. Le style exige 8 à
12 couleurs : s'il en manque, des nuances plus claires et plus foncées des couleurs principales complètent.
"""

from __future__ import annotations

import functools
import io
import re
from pathlib import Path

import numpy as np
from PIL import Image, UnidentifiedImageError

MIN_COULEURS, MAX_COULEURS = 8, 12
MAX_IMAGES = 10
COTE_PX = 160  # chaque image est réduite à ce côté avant le calcul
PART_MIN = 0.006  # une couleur sous 0,6 % des pixels ne compte pas
FUSION_LAB = (
    10.0  # deux couleurs plus proches que ça (écart perceptuel) n'en font qu'une
)
FOND_LAB = 6.0  # pixels écartés : à moins de ça de la couleur d'un fond uni (le bruit d'un JPEG en reste loin)

# Noms courants (français) et leur couleur de référence : la couleur trouvée prend le nom le plus proche.
NOMS = {
    "noir": "#1B1B1B",
    "anthracite": "#3A3D40",
    "ardoise": "#5A6470",
    "fer": "#5B5E63",
    "gris": "#8E8E8E",
    "pierre": "#A39F93",
    "gris perle": "#C9C7C2",
    "blanc cassé": "#EDEAE2",
    "ivoire": "#F4EFDC",
    "crème": "#F0E3C0",
    "lin": "#D9CBA8",
    "sable": "#D6C08E",
    "beige": "#C8B48F",
    "taupe": "#8B7D6B",
    "ocre": "#C8902A",
    "moutarde": "#D2A81E",
    "or": "#C9A13B",
    "citron": "#E8D93A",
    "abricot": "#F0A860",
    "orange": "#E07B24",
    "terre cuite": "#B5582E",
    "rouille": "#9A4A22",
    "brique": "#A2412F",
    "corail": "#E9725F",
    "saumon": "#F2A08A",
    "rouge": "#C62F2A",
    "bordeaux": "#6E1F2B",
    "pourpre": "#6B2D4C",
    "prune": "#5A2D50",
    "lavande": "#A99BD0",
    "violet": "#6F4BA0",
    "indigo": "#3B3F8C",
    "bleu nuit": "#1F2A4D",
    "bleu roi": "#2B50C8",
    "bleu": "#3C78C4",
    "ciel": "#8FC3E8",
    "turquoise": "#2FB2B2",
    "lagon": "#1F8A8C",
    "menthe": "#9FD8C0",
    "émeraude": "#1E8C5A",
    "vert forêt": "#2E5A35",
    "mousse": "#6E7F3A",
    "olive": "#7D7A3A",
    "sauge": "#9AAE8C",
    "kaki": "#8A8452",
    "vert pomme": "#7CC242",
    "bronze": "#8C6A2F",
    "cuivre": "#B0683A",
    "bois": "#8A5F3A",
    "noyer": "#5E4130",
    "chocolat": "#4A2E22",
    "cuir": "#6E4A2B",
    "rose poudré": "#E3B6B8",
    "rose": "#D9708F",
    "marbre": "#E8E3D8",
}


class ImagesIllisibles(ValueError):
    pass


def _hex(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        *(min(255, max(0, round(float(c)))) for c in rgb)
    )


def _rgb(hexa: str) -> np.ndarray:
    return np.array([int(hexa[i : i + 2], 16) for i in (1, 3, 5)], dtype=np.float64)


def lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0-255, … × 3) vers CIELAB (D65) : des distances proches de ce que l'œil perçoit."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array(
        [[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]
    )
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack(
        [
            116 * f[..., 1] - 16,
            500 * (f[..., 0] - f[..., 1]),
            200 * (f[..., 1] - f[..., 2]),
        ],
        axis=-1,
    )


_NOMS_LAB = {nom: lab(_rgb(h)) for nom, h in NOMS.items()}


def _pixels_utiles(contenu: bytes) -> np.ndarray:
    """Les pixels d'une image, sans son fond uni (la couleur de ses bords quand ils sont unis)."""
    try:
        with Image.open(io.BytesIO(contenu)) as im:
            im = im.convert("RGBA")
            im.thumbnail((COTE_PX, COTE_PX))
            a = np.asarray(im, dtype=np.float64)
    except (UnidentifiedImageError, OSError, SyntaxError) as e:
        raise ImagesIllisibles(
            "une des images n'est pas lisible (.png, .jpg, .webp attendus)"
        ) from e
    visibles = a[..., 3] > 128
    rgb = a[..., :3]
    bord = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    garder = visibles
    bord_lab = lab(bord)
    if (
        np.linalg.norm(bord_lab - bord_lab.mean(axis=0), axis=1).mean() < 6
    ):  # bords unis : un fond
        fond = bord_lab.mean(axis=0)
        loin = np.linalg.norm(lab(rgb) - fond, axis=-1) > FOND_LAB
        if (garder & loin).sum() > 0.05 * garder.sum():  # pas une image toute unie
            garder = garder & loin
    return rgb[garder]


def _nommer(couleurs: list[np.ndarray]) -> list[str]:
    """Le nom courant le plus proche ; deux couleurs du même nom : la plus claire « clair », l'autre « foncé »."""
    noms = []
    for c in couleurs:
        cl = lab(c)
        noms.append(
            min(_NOMS_LAB, key=lambda n: float(np.linalg.norm(_NOMS_LAB[n] - cl)))
        )
    final = list(noms)
    for nom in set(noms):
        idx = [i for i, n in enumerate(noms) if n == nom]
        if len(idx) < 2:
            continue
        idx.sort(key=lambda i: -float(lab(couleurs[i])[0]))
        suffixes = (
            ["clair", "foncé"]
            if len(idx) == 2
            else ["clair"] + [f"{k}" for k in range(2, len(idx))] + ["foncé"]
        )
        for i, s in zip(idx, suffixes, strict=True):
            final[i] = f"{nom} {s}"
    return final


def depuis_images(contenus: list[bytes]) -> list[dict]:
    """8 à 12 couleurs nommées [{nom, hex}], des plus présentes aux moins présentes."""
    if not contenus:
        raise ImagesIllisibles("aucune image")
    pixels = np.concatenate([_pixels_utiles(c) for c in contenus[:MAX_IMAGES]])
    if len(pixels) == 0:
        raise ImagesIllisibles("aucune couleur trouvée dans ces images")
    cote = int(np.ceil(np.sqrt(len(pixels))))
    tableau = np.zeros((cote * cote, 3), dtype=np.uint8)
    tableau[: len(pixels)] = pixels.astype(np.uint8)
    im = Image.fromarray(tableau.reshape(cote, cote, 3), "RGB")
    reduite = im.quantize(colors=24, method=Image.Quantize.MEDIANCUT)
    pal = np.array(reduite.getpalette()[: 24 * 3], dtype=np.float64).reshape(-1, 3)
    comptes = np.bincount(
        np.asarray(reduite).ravel()[: len(pixels)], minlength=len(pal)
    ).astype(np.float64)
    # Les couleurs proches fusionnent (moyenne pondérée), des plus présentes aux moins présentes.
    groupes: list[list[float | np.ndarray]] = []  # [rgb, compte]
    for i in np.argsort(-comptes):
        if comptes[i] == 0:
            continue
        for g in groupes:
            if np.linalg.norm(lab(g[0]) - lab(pal[i])) < FUSION_LAB:
                n = g[1] + comptes[i]
                g[0] = (g[0] * g[1] + pal[i] * comptes[i]) / n
                g[1] = n
                break
        else:
            groupes.append([pal[i].copy(), comptes[i]])
    total = float(comptes.sum())
    groupes.sort(key=lambda g: -g[1])
    couleurs = [g[0] for g in groupes if g[1] / total >= PART_MIN][:MAX_COULEURS]
    # Moins de 8 couleurs : des nuances graduées des couleurs principales (plus claires, plus foncées), puis des gris.
    nuances = [c + (255 - c) * f for f in (0.35, 0.6, 0.8) for c in couleurs[:3]]
    nuances += [c * f for f in (0.65, 0.4) for c in couleurs[:3]]
    nuances += [
        _rgb(NOMS[n])
        for n in (
            "gris perle",
            "pierre",
            "gris",
            "ardoise",
            "anthracite",
            "ivoire",
            "noir",
        )
    ]
    for variante in nuances:
        if len(couleurs) >= MIN_COULEURS:
            break
        if all(np.linalg.norm(lab(variante) - lab(x)) >= FUSION_LAB for x in couleurs):
            couleurs.append(variante)
    return [
        {"nom": nom, "hex": _hex(c)}
        for nom, c in zip(_nommer(couleurs), couleurs, strict=True)
    ]


# --- Les couleurs d'un objet fini face à la palette du style --------------------------------------------------------

_NIVEAU = re.compile(r"_(LOD[0-2]|COL)$")


def couleurs_de_surface(glb: Path) -> tuple[np.ndarray, np.ndarray] | None:
    """Les couleurs de la surface du niveau le plus fin (`_LOD0`) d'un .glb : une couleur sRGB (0-255) par face, et
    l'aire de chaque face. La couleur de base du matériau, multipliée par sa texture au centre de la face quand il en a
    une (comme le moteur l'affiche, sans lumière). Un fichier sans niveaux de détail compte entier, sans sa collision.
    None si le fichier ne se lit pas."""
    try:
        etat = Path(glb).stat()
    except OSError:
        return None
    return _couleurs_de_surface(str(glb), etat.st_mtime_ns, etat.st_size)


@functools.lru_cache(maxsize=64)
def _couleurs_de_surface(chemin: str, _mtime: int, _taille: int):
    import trimesh

    try:
        scene = trimesh.load(chemin, force="scene", process=False)
    except Exception:  # noqa: BLE001 : un fichier illisible ne doit pas casser l'écran
        return None
    parents = scene.graph.transforms.parents
    geometries = set(scene.graph.nodes_geometry)
    morceaux: list[tuple[str, trimesh.Trimesh]] = []
    for noeud in scene.graph.nodes_geometry:
        transform, nom_geom = scene.graph[noeud]
        geom = scene.geometry.get(nom_geom)
        if not isinstance(geom, trimesh.Trimesh) or not len(geom.faces):
            continue
        # trimesh découpe un objet en un morceau par matériau, rangés sous le nœud de l'objet.
        parent = parents.get(noeud)
        nom = (
            str(parent)
            if parent and parent != scene.graph.base_frame and parent not in geometries
            else str(noeud)
        )
        m = geom.copy()
        m.apply_transform(transform)
        morceaux.append((nom, m))
    niveaux = [(nom, m) for nom, m in morceaux if _NIVEAU.search(nom)]
    if niveaux:
        morceaux = [(nom, m) for nom, m in niveaux if nom.endswith("_LOD0")]
    else:
        morceaux = [(nom, m) for nom, m in morceaux if not nom.endswith("_COL")]
    if not morceaux:
        return None
    couleurs, aires = [], []
    for _, m in morceaux:
        couleurs.append(_couleurs_des_faces(m))
        aires.append(m.area_faces)
    return np.vstack(couleurs), np.concatenate(aires)


def _couleurs_des_faces(m) -> np.ndarray:
    import trimesh

    visuel = m.visual
    n = len(m.faces)
    if isinstance(visuel, trimesh.visual.ColorVisuals):
        # Couleurs par sommet (COLOR_0) : linéaires en glTF, comme le facteur ; trimesh les donne de 0 à 255.
        return _vers_srgb(
            np.asarray(visuel.face_colors, dtype=np.float64)[:, :3] / 255.0
        )
    matiere = getattr(visuel, "material", None)
    if (
        matiere is not None
        and not hasattr(matiere, "baseColorFactor")
        and hasattr(matiere, "to_pbr")
    ):
        matiere = matiere.to_pbr()
    facteur = getattr(matiere, "baseColorFactor", None)
    # glTF : le facteur est en valeurs linéaires (trimesh le donne de 0 à 255) ; sans facteur, la base est le blanc.
    facteur = (
        np.asarray(facteur, dtype=np.float64)[:3] / 255.0
        if facteur is not None
        else np.ones(3)
    )
    texture = getattr(matiere, "baseColorTexture", None)
    uv = getattr(visuel, "uv", None)
    if texture is None or uv is None or len(uv) != len(m.vertices):
        return np.tile(_vers_srgb(facteur), (n, 1))
    # La texture est en sRGB : le moteur la passe en linéaire, la multiplie par le facteur, et l'écran la revoit en sRGB.
    centres = np.asarray(uv, dtype=np.float64)[m.faces].mean(axis=1)
    texels = (
        trimesh.visual.color.uv_to_color(centres, texture)[:, :3].astype(np.float64)
        / 255.0
    )
    return _vers_srgb(_vers_lineaire(texels) * facteur)


def _vers_lineaire(c: np.ndarray) -> np.ndarray:
    """sRGB (0-1) vers linéaire (0-1)."""
    return np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)


def _vers_srgb(c: np.ndarray) -> np.ndarray:
    """Linéaire (0-1) vers sRGB (0-255)."""
    c = np.clip(c, 0.0, 1.0)
    return 255.0 * np.where(c > 0.0031308, 1.055 * c ** (1 / 2.4) - 0.055, 12.92 * c)


def comparer_a_la_palette(
    couleurs: np.ndarray, aires: np.ndarray, palette: dict[str, str], ecart_max: float
) -> dict:
    """Les couleurs d'une surface face à une palette nommée : la part de la surface proche de chaque couleur de la
    palette (à `ecart_max` près, en écart perceptuel CIELAB), la part hors palette, et le nom courant de la couleur hors
    palette la plus étendue."""
    noms = list(palette)
    pal = lab(np.array([_rgb(h) for h in palette.values()]))
    cl = lab(couleurs)
    ecarts = np.linalg.norm(cl[:, None, :] - pal[None, :, :], axis=-1)
    proche = ecarts.argmin(axis=1)
    dedans = ecarts.min(axis=1) <= ecart_max
    total = float(aires.sum()) or 1.0
    parts = {
        noms[i]: float(aires[dedans & (proche == i)].sum()) / total
        for i in range(len(noms))
        if (dedans & (proche == i)).any()
    }
    hors = float(aires[~dedans].sum()) / total
    hors_nom = None
    if (~dedans).any():
        courants = list(_NOMS_LAB)
        ref = np.array([_NOMS_LAB[x] for x in courants])
        nommes = np.linalg.norm(
            cl[~dedans][:, None, :] - ref[None, :, :], axis=-1
        ).argmin(axis=1)
        par_nom = np.bincount(nommes, weights=aires[~dedans], minlength=len(courants))
        hors_nom = courants[int(par_nom.argmax())]
    return {"parts": parts, "hors": hors, "hors_nom": hors_nom}
