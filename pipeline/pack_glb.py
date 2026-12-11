"""Les .glb du pack d'un projet, tirés du .glb fini d'un objet, en Python pur (hors de Blender).

Le .glb fini porte les niveaux de détail « <id>_LOD0 » (le plus fin) à « <id>_LOD2 » et la collision « <id>_COL ».

- Fichier maître (« Je ne sais pas encore ») : le même fichier, dont la scène affichée à l'ouverture ne montre que le
  niveau le plus fin ; « <id>_LOD1 », « <id>_LOD2 » et « <id>_COL » sont rangés chacun dans une autre scène du même
  fichier. Le binaire n'est pas réécrit.
- Godot : un .glb qui ne garde que deux nœuds, « <id> » (le niveau le plus fin) et « <id>_COL-colonly » (la collision,
  que Godot change à l'import en corps statique invisible), et seulement ce qu'ils servent : les maillages, accesseurs
  et octets des autres niveaux sont retirés. Godot fait lui-même ses niveaux de détail.

Un niveau rangé sous un autre nœud devient une racine, avec sa position dans le monde.

`est_entier` dit si un .glb est arrivé en entier (l'objet reçu de Meshy), sans l'ouvrir dans Blender.
"""

from __future__ import annotations

import copy
import json
import os
import struct
from pathlib import Path
from typing import Any

import numpy as np

MAGIE = b"glTF"
BLOC_JSON = 0x4E4F534A
BLOC_BIN = 0x004E4942
NIVEAUX = ("_LOD0", "_LOD1", "_LOD2")
COLLISION = "_COL"
SUFFIXE_GODOT = "-colonly"


class GlbIllisible(ValueError):
    """Le fichier n'est pas un .glb lisible, ou il lui manque son niveau le plus fin."""


# --- lire et écrire --------------------------------------------------------------------------------------------


def lire(octets: bytes) -> tuple[dict[str, Any], bytes]:
    """Le JSON et le binaire d'un .glb (glTF 2)."""
    if len(octets) < 20 or octets[:4] != MAGIE:
        raise GlbIllisible("ce n'est pas un fichier .glb")
    version, longueur = struct.unpack_from("<II", octets, 4)
    if version != 2:
        raise GlbIllisible(f"glTF {version} : seul glTF 2 se lit")
    gltf: dict[str, Any] | None = None
    binaire = b""
    pos, fin = 12, min(longueur, len(octets))
    while pos + 8 <= fin:
        taille, genre = struct.unpack_from("<II", octets, pos)
        morceau = octets[pos + 8 : pos + 8 + taille]
        if genre == BLOC_JSON and gltf is None:
            gltf = json.loads(morceau)
        elif genre == BLOC_BIN and not binaire:
            binaire = bytes(morceau)
        pos += 8 + taille
    if gltf is None:
        raise GlbIllisible("le .glb n'a pas de bloc JSON")
    return gltf, binaire


def est_entier(chemin: str | Path) -> bool:
    """Un .glb entier : la marque « glTF », la version 2, la longueur que son en-tête annonce égale à ce que le
    fichier pèse sur le disque, et un premier bloc JSON qui se lit. Un téléchargement coupé en route ne passe pas : il
    lui manque des octets. Seuls l'en-tête et ce premier bloc sont lus, pas le binaire.
    """
    try:
        with Path(chemin).open("rb") as f:
            taille = os.fstat(f.fileno()).st_size
            entete = f.read(20)
            if len(entete) < 20 or entete[:4] != MAGIE:
                return False
            version, longueur, taille_bloc, genre = struct.unpack_from(
                "<IIII", entete, 4
            )
            if version != 2 or longueur != taille or genre != BLOC_JSON:
                return False
            if 20 + taille_bloc > taille:
                return False
            return isinstance(json.loads(f.read(taille_bloc)), dict)
    except (OSError, ValueError):  # illisible, ou un JSON coupé ou mal encodé
        return False


def ecrire(gltf: dict[str, Any], binaire: bytes) -> bytes:
    """Un .glb : en-tête, bloc JSON (complété d'espaces), bloc binaire (complété de zéros)."""
    texte = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    texte += b" " * (-len(texte) % 4)
    blocs = [struct.pack("<II", len(texte), BLOC_JSON), texte]
    if binaire:
        donnees = binaire + b"\0" * (-len(binaire) % 4)
        blocs += [struct.pack("<II", len(donnees), BLOC_BIN), donnees]
    corps = b"".join(blocs)
    return MAGIE + struct.pack("<II", 2, 12 + len(corps)) + corps


def noms_des_noeuds(octets: bytes) -> list[str]:
    gltf, _ = lire(octets)
    return [str(n.get("name", "")) for n in gltf.get("nodes") or []]


# --- nœuds -----------------------------------------------------------------------------------------------------


def _noeud(gltf: dict[str, Any], id_asset: str, suffixe: str) -> int | None:
    """Le nœud « <id><suffixe> », sinon le premier dont le nom finit par ce suffixe (un .glb d'un autre nom)."""
    noeuds = gltf.get("nodes") or []
    for i, n in enumerate(noeuds):
        if n.get("name") == f"{id_asset}{suffixe}":
            return i
    for i, n in enumerate(noeuds):
        if str(n.get("name", "")).endswith(suffixe):
            return i
    return None


def _locale(n: dict[str, Any]) -> np.ndarray:
    """La transformation d'un nœud (matrice 4 × 4, colonnes à la glTF)."""
    if "matrix" in n:
        return np.array(n["matrix"], dtype=float).reshape(4, 4).T
    x, y, z, w = n.get("rotation", (0.0, 0.0, 0.0, 1.0))
    rotation = np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )
    m = np.eye(4)
    m[:3, :3] = rotation * np.array(n.get("scale", (1.0, 1.0, 1.0)), dtype=float)
    m[:3, 3] = n.get("translation", (0.0, 0.0, 0.0))
    return m


def _parents(gltf: dict[str, Any]) -> dict[int, int]:
    return {
        c: p
        for p, n in enumerate(gltf.get("nodes") or [])
        for c in n.get("children") or []
    }


def _en_racine(gltf: dict[str, Any], indices: list[int]) -> None:
    """Ces nœuds deviennent des racines, à la même place dans le monde."""
    noeuds = gltf.get("nodes") or []
    parents = _parents(gltf)
    for i in indices:
        if i not in parents:
            continue
        monde = _locale(noeuds[i])
        p = parents.get(i)
        while p is not None:
            monde = _locale(noeuds[p]) @ monde
            p = parents.get(p)
        parent = noeuds[parents[i]]
        parent["children"] = [c for c in parent["children"] if c != i]
        if not parent["children"]:
            del parent["children"]
        for cle in ("translation", "rotation", "scale"):
            noeuds[i].pop(cle, None)
        noeuds[i]["matrix"] = [float(v) for v in monde.T.reshape(-1)]
        parents = _parents(gltf)


# --- fichier maître --------------------------------------------------------------------------------------------


def fichier_maitre(octets: bytes, id_asset: str) -> bytes:
    """Le fichier maître d'un objet : sa scène affichée ne montre que « <id>_LOD0 », chacun de ses autres niveaux et
    sa collision est rangé dans une autre scène du même fichier. GlbIllisible sans niveau le plus fin.
    """
    gltf, binaire = lire(octets)
    trouves = {s: _noeud(gltf, id_asset, s) for s in (*NIVEAUX, COLLISION)}
    if trouves["_LOD0"] is None:
        raise GlbIllisible(f"le niveau le plus fin « {id_asset}_LOD0 » manque")
    presents = {s: i for s, i in trouves.items() if i is not None}
    _en_racine(gltf, list(presents.values()))
    for suffixe, i in presents.items():
        gltf["nodes"][i]["name"] = f"{id_asset}{suffixe}"
    gltf["scenes"] = [{"name": id_asset, "nodes": [presents["_LOD0"]]}] + [
        {"name": f"{id_asset}{s}", "nodes": [i]}
        for s, i in presents.items()
        if s != "_LOD0"
    ]
    gltf["scene"] = 0
    return ecrire(gltf, binaire)


# --- Godot -----------------------------------------------------------------------------------------------------


def fichier_godot(octets: bytes, id_asset: str) -> bytes:
    """Le .glb d'un objet pour Godot : « <id> » (le niveau le plus fin) et « <id>_COL-colonly », rien d'autre.
    GlbIllisible sans niveau le plus fin."""
    gltf, binaire = lire(octets)
    lod0 = _noeud(gltf, id_asset, "_LOD0")
    if lod0 is None:
        raise GlbIllisible(f"le niveau le plus fin « {id_asset}_LOD0 » manque")
    col = _noeud(gltf, id_asset, COLLISION)
    gardes = [(lod0, id_asset)]
    if col is not None:
        gardes.append((col, f"{id_asset}{COLLISION}{SUFFIXE_GODOT}"))
    _en_racine(gltf, [i for i, _ in gardes])
    noeuds = []
    for i, nom in gardes:
        n = {
            k: copy.deepcopy(v)
            for k, v in gltf["nodes"][i].items()
            if k in ("mesh", "matrix", "translation", "rotation", "scale", "extras")
        }
        n["name"] = nom
        noeuds.append(n)
    nouveau, octets_gardes = _elaguer(gltf, binaire, noeuds)
    for n, (_, nom) in zip(noeuds, gardes, strict=True):
        if "mesh" in n:
            nouveau["meshes"][n["mesh"]]["name"] = nom
    nouveau["scenes"] = [{"name": id_asset, "nodes": list(range(len(noeuds)))}]
    nouveau["scene"] = 0
    return ecrire(nouveau, octets_gardes)


def _elaguer(
    gltf: dict[str, Any], binaire: bytes, noeuds: list[dict[str, Any]]
) -> tuple[dict[str, Any], bytes]:
    """Un glTF qui ne garde que ces nœuds et ce qu'ils servent : maillages, matériaux, textures, images,
    échantillonneurs, accesseurs, vues et leurs octets, renumérotés dans l'ordre où ils servent.
    """
    listes = {
        k: gltf.get(k) or []
        for k in (
            "meshes",
            "materials",
            "textures",
            "images",
            "samplers",
            "accessors",
            "bufferViews",
        )
    }
    nums: dict[str, dict[int, int]] = {k: {} for k in listes}

    def num(genre: str, ancien: int) -> int:
        return nums[genre].setdefault(ancien, len(nums[genre]))

    for n in noeuds:
        if "mesh" in n:
            n["mesh"] = num("meshes", n["mesh"])
    maillages = []
    for ancien in list(nums["meshes"]):
        m = copy.deepcopy(listes["meshes"][ancien])
        for p in m.get("primitives") or []:
            p["attributes"] = {
                k: num("accessors", v) for k, v in p.get("attributes", {}).items()
            }
            if "indices" in p:
                p["indices"] = num("accessors", p["indices"])
            if "targets" in p:
                p["targets"] = [
                    {k: num("accessors", v) for k, v in t.items()} for t in p["targets"]
                ]
            if "material" in p:
                p["material"] = num("materials", p["material"])
            draco = (p.get("extensions") or {}).get("KHR_draco_mesh_compression")
            if draco and "bufferView" in draco:
                draco["bufferView"] = num("bufferViews", draco["bufferView"])
        maillages.append(m)

    def textures_de(objet: Any) -> None:
        if isinstance(objet, dict):
            for cle, valeur in objet.items():
                if (
                    cle.endswith("Texture")
                    and isinstance(valeur, dict)
                    and isinstance(valeur.get("index"), int)
                ):
                    valeur["index"] = num("textures", valeur["index"])
                textures_de(valeur)
        elif isinstance(objet, list):
            for x in objet:
                textures_de(x)

    materiaux = []
    for ancien in list(nums["materials"]):
        m = copy.deepcopy(listes["materials"][ancien])
        textures_de(m)
        materiaux.append(m)
    textures = []
    for ancien in list(nums["textures"]):
        t = copy.deepcopy(listes["textures"][ancien])
        if "source" in t:
            t["source"] = num("images", t["source"])
        if "sampler" in t:
            t["sampler"] = num("samplers", t["sampler"])
        for ext in (t.get("extensions") or {}).values():
            if isinstance(ext, dict) and isinstance(ext.get("source"), int):
                ext["source"] = num("images", ext["source"])
        textures.append(t)
    images = []
    for ancien in list(nums["images"]):
        im = copy.deepcopy(listes["images"][ancien])
        if "bufferView" in im:
            im["bufferView"] = num("bufferViews", im["bufferView"])
        images.append(im)
    echantillonneurs = [copy.deepcopy(listes["samplers"][a]) for a in nums["samplers"]]
    accesseurs = []
    for ancien in list(nums["accessors"]):
        a = copy.deepcopy(listes["accessors"][ancien])
        if "bufferView" in a:
            a["bufferView"] = num("bufferViews", a["bufferView"])
        for partie in ("indices", "values"):
            creux = (a.get("sparse") or {}).get(partie)
            if creux and "bufferView" in creux:
                creux["bufferView"] = num("bufferViews", creux["bufferView"])
        accesseurs.append(a)
    vues, morceaux, decalage = [], [], 0
    for ancien in list(nums["bufferViews"]):
        v = copy.deepcopy(listes["bufferViews"][ancien])
        debut = int(v.get("byteOffset", 0))
        donnees = binaire[debut : debut + int(v["byteLength"])]
        v["buffer"], v["byteOffset"] = 0, decalage
        morceaux.append(donnees + b"\0" * (-len(donnees) % 4))
        decalage += len(morceaux[-1])
        vues.append(v)
    octets_gardes = b"".join(morceaux)

    nouveau: dict[str, Any] = {
        k: copy.deepcopy(gltf[k])
        for k in ("asset", "extensionsUsed", "extensionsRequired")
        if k in gltf
    }
    nouveau["nodes"] = noeuds
    for cle, valeurs in (
        ("meshes", maillages),
        ("materials", materiaux),
        ("textures", textures),
        ("images", images),
        ("samplers", echantillonneurs),
        ("accessors", accesseurs),
        ("bufferViews", vues),
    ):
        if valeurs:
            nouveau[cle] = valeurs
    if octets_gardes:
        nouveau["buffers"] = [{"byteLength": len(octets_gardes)}]
    return nouveau, octets_gardes
