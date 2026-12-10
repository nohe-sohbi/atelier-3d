"""Export d'un objet fini pour un moteur de jeu (bpy) : le .fbx du pack pour Unity ou Unreal.

Ouvre le .blend de l'objet fini (ses niveaux « <id>_LOD0 » à « <id>_LOD2 » et sa collision « <id>_COL »), les nomme
comme l'app le demande, les range sous un Empty, exporte le .fbx (sélection seule, Empty et maillages, -Z avant, Y
en haut, textures intégrées, sans animation ni os de bout), puis le rouvre dans une scène vide et le mesure : la
taille, le bas et le centre du pied du niveau le plus fin, et ses triangles, dans le repère de l'app (Z en haut,
mètres).

- Unity : l'Empty « <id> » et ses maillages « <id>_LOD0 » à « <id>_LOD2 » (Unity en fait un LOD Group à l'import) et
  « <id>_COL » (le script d'import du pack y pose un MeshCollider) ; échelle dans le FBX (FBX_SCALE_ALL) et repère
  cuit dans les sommets (bake_space_transform), pour arriver dans Unity à l'échelle 1 sans rotation.
- Unreal : l'Empty « <id> » porte `fbx_type` = « LodGroup » (l'export FBX de Blender en fait un groupe de niveaux),
  ses enfants sont « <id>_LOD0 » à « <id>_LOD2 » ; la collision « UCX_<id>_00 », que Unreal reconnaît à son préfixe,
  reste hors du groupe, dans le même fichier. Réglages par défaut : le FBX est en centimètres.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import bpy

from pipeline._bpy import boite, compter_tris, mode_objet, scene_vide, selectionner

MOTEURS = ("unity", "unreal")


def _objet(id_asset: str, suffixe: str) -> bpy.types.Object:
    obj = bpy.data.objects.get(f"{id_asset}{suffixe}")
    if obj is None:
        obj = next(
            (
                o
                for o in bpy.data.objects
                if o.type == "MESH" and o.name.endswith(suffixe)
            ),
            None,
        )
    if obj is None or obj.type != "MESH":
        raise ValueError(f"« {id_asset}{suffixe} » introuvable dans l'objet fini")
    return obj


def exporter(
    blend: str | Path,
    sortie: str | Path,
    moteur: str,
    id_asset: str,
    noms: dict[str, Any],
) -> dict[str, Any]:
    """noms : {"lods": [3 noms], "collision": nom, "groupe": nom}, décidés par l'app."""
    if moteur not in MOTEURS:
        raise ValueError(f"moteur {moteur!r} inconnu (attendu : {', '.join(MOTEURS)})")
    noms_lods = [str(n) for n in noms["lods"]]
    if len(noms_lods) != 3:
        raise ValueError(f"3 noms de niveaux de détail attendus, reçu {noms_lods!r}")
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    mode_objet()
    lods = [_objet(id_asset, f"_LOD{i}") for i in range(3)]
    col = _objet(id_asset, "_COL")
    for obj, nom in zip(
        (*lods, col), (*noms_lods, str(noms["collision"])), strict=True
    ):
        obj.name = nom
        obj.data.name = nom
    groupe = bpy.data.objects.new(str(noms["groupe"]), None)
    bpy.context.scene.collection.objects.link(groupe)
    if moteur == "unreal":
        groupe["fbx_type"] = "LodGroup"
    for obj in (*lods, col) if moteur == "unity" else lods:
        monde = obj.matrix_world.copy()
        obj.parent = groupe
        obj.matrix_world = monde
    sortie = Path(sortie)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    selectionner([groupe, *lods, col])
    reglages: dict[str, Any] = {
        "filepath": str(sortie),
        "use_selection": True,
        "object_types": {"EMPTY", "MESH"},
        "apply_unit_scale": True,
        "axis_forward": "-Z",
        "axis_up": "Y",
        "mesh_smooth_type": "FACE",
        "add_leaf_bones": False,
        "bake_anim": False,
        "path_mode": "COPY",
        "embed_textures": True,
    }
    if moteur == "unity":
        reglages.update(apply_scale_options="FBX_SCALE_ALL", bake_space_transform=True)
    bpy.ops.export_scene.fbx(**reglages)
    return {"fichier": sortie.name, "mesures": mesurer(sortie, noms_lods[0])}


def mesurer(fbx: str | Path, nom_lod0: str) -> dict[str, Any]:
    """Rouvre le .fbx écrit dans une scène vide et mesure son niveau le plus fin (repère de l'app, mètres)."""
    scene_vide()
    if hasattr(bpy.ops.wm, "fbx_import"):
        bpy.ops.wm.fbx_import(filepath=str(fbx))
    else:  # avant Blender 5 : l'ancien importeur
        bpy.ops.import_scene.fbx(filepath=str(fbx))
    obj = bpy.data.objects.get(nom_lod0) or next(
        (
            o
            for o in bpy.data.objects
            if o.type == "MESH" and o.name.startswith(nom_lod0)
        ),
        None,
    )
    if obj is None:
        raise ValueError(f"« {nom_lod0} » absent du .fbx rouvert")
    mini, maxi = boite(obj)
    return {
        "dimensions_m": [round(float(x), 4) for x in (maxi - mini)],
        "bas_m": round(float(mini[2]), 4),
        "centre_m": [round(float(mini[i] + maxi[i]) / 2, 4) for i in (0, 1)],
        "tris_lod0": compter_tris(obj),
        "noeuds": sorted(o.name for o in bpy.data.objects),
    }
