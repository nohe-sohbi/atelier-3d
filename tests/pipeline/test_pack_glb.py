"""Les .glb du pack, en Python pur : le fichier maître, le .glb pour Godot ; et l'export .fbx de Blender pour Unity et
Unreal (tests marqués `blender`)."""

import numpy as np
import pytest
import trimesh
from PIL import Image

from api import chemins
from api.services import generateurs_registre, style_yaml
from pipeline import blender, pack_glb, validate

ID = "ROM_PROP_Amphore_A"


def _boite(cote: float, hauteur: float) -> trimesh.Trimesh:
    b = trimesh.creation.box((cote, hauteur, cote))
    b.apply_translation((0, hauteur / 2, 0))  # glTF : Y en haut, posé au sol
    return b


def _glb_range_sous_un_parent():
    """Un .glb fini dont les niveaux et la collision sont rangés sous un nœud parent déplacé de 2 m en X, avec une
    texture sur le niveau le plus fin."""
    image = trimesh.visual.material.PBRMaterial(
        baseColorTexture=Image.new("RGB", (4, 4), (200, 30, 30))
    )
    scene = trimesh.Scene()
    for i in range(3):
        m = _boite(0.5, 1.0)
        if i == 0:
            m.visual = trimesh.visual.TextureVisuals(
                uv=np.zeros((len(m.vertices), 2)), material=image
            )
        scene.add_geometry(m, node_name=f"{ID}_LOD{i}", geom_name=f"{ID}_LOD{i}")
    scene.add_geometry(_boite(0.5, 1.0), node_name=f"{ID}_COL", geom_name=f"{ID}_COL")
    gltf, binaire = pack_glb.lire(trimesh.exchange.gltf.export_glb(scene))
    # Les quatre nœuds passent sous un parent déplacé de 2 m en X.
    enfants = [
        i for i, n in enumerate(gltf["nodes"]) if str(n.get("name", "")).startswith(ID)
    ]
    gltf["nodes"].append(
        {"name": "racine", "translation": [2.0, 0.0, 0.0], "children": enfants}
    )
    gltf["scenes"] = [{"nodes": [len(gltf["nodes"]) - 1]}]
    gltf["scene"] = 0
    return pack_glb.ecrire(gltf, binaire)


def test_le_fichier_maitre_ne_montre_que_le_niveau_le_plus_fin(tmp_path):
    octets = _glb_range_sous_un_parent()
    maitre = pack_glb.fichier_maitre(octets, ID)
    gltf, _ = pack_glb.lire(maitre)
    noms = [n.get("name") for n in gltf["nodes"]]
    assert gltf["scene"] == 0
    assert [[noms[i] for i in s["nodes"]] for s in gltf["scenes"]] == [
        [f"{ID}_LOD0"],
        [f"{ID}_LOD1"],
        [f"{ID}_LOD2"],
        [f"{ID}_COL"],
    ]
    # Sorti de son parent, le niveau le plus fin reste à sa place dans le monde (2 m en X), posé au sol.
    chemin = tmp_path / "maitre.glb"
    chemin.write_bytes(maitre)
    maillages = validate.charger_maillages(chemin)
    assert list(maillages) == [f"{ID}_LOD0"]
    mini, maxi = maillages[f"{ID}_LOD0"].bounds
    assert (mini + maxi)[0] / 2 == pytest.approx(2.0) and mini[2] == pytest.approx(0.0)


def test_le_glb_pour_godot_ne_garde_que_le_niveau_le_plus_fin_et_sa_collision(tmp_path):
    octets = _glb_range_sous_un_parent()
    godot = pack_glb.fichier_godot(octets, ID)
    gltf, binaire = pack_glb.lire(godot)
    assert [n["name"] for n in gltf["nodes"]] == [ID, f"{ID}_COL-colonly"]
    assert [m["name"] for m in gltf["meshes"]] == [ID, f"{ID}_COL-colonly"]
    assert gltf["scenes"] == [{"name": ID, "nodes": [0, 1]}] and gltf["scene"] == 0
    # Seul ce qui sert reste : la texture du niveau le plus fin, aucun octet des autres niveaux.
    assert len(gltf["images"]) == 1 and len(gltf["textures"]) == 1
    assert (
        gltf["buffers"][0]["byteLength"]
        <= len(binaire)
        < gltf["buffers"][0]["byteLength"] + 4
    )
    assert len(godot) < len(octets)
    chemin = tmp_path / "godot.glb"
    chemin.write_bytes(godot)
    maillages = validate.charger_maillages(chemin)
    assert sorted(maillages) == sorted([ID, f"{ID}_COL-colonly"])
    mini, maxi = maillages[ID].bounds
    assert (mini + maxi)[0] / 2 == pytest.approx(2.0) and maxi[2] == pytest.approx(1.0)


def test_sans_niveau_le_plus_fin_le_fichier_est_refuse():
    scene = trimesh.Scene()
    scene.add_geometry(_boite(0.5, 1.0), node_name="autre", geom_name="autre")
    octets = trimesh.exchange.gltf.export_glb(scene)
    with pytest.raises(pack_glb.GlbIllisible, match="_LOD0"):
        pack_glb.fichier_maitre(octets, ID)
    with pytest.raises(pack_glb.GlbIllisible):
        pack_glb.fichier_godot(b"pas un glb", ID)


@pytest.mark.blender
@pytest.mark.parametrize("moteur", ["unity", "unreal"])
def test_exporter_pour_un_moteur_ecrit_un_fbx_et_le_mesure(
    moteur, cfg_blender, tmp_path
):
    """Le vrai Blender : l'amphore générée et finie, puis « exporter » ; le .fbx rouvert a la taille de l'objet fini,
    posé au sol."""
    style = style_yaml.charger(
        chemins.racine() / "style" / "rome-stylise-v0" / "style.yaml"
    )
    m = generateurs_registre.charger(
        "amphore", chemins.racine() / "generators"
    ).MANIFESTE
    g = blender.lancer(
        "generer",
        {
            "fichier": str(chemins.racine() / "generators" / "amphore.py"),
            "params": m["variantes"]["A"],
            "seed": 0,
            "id": ID,
            "dossier": str(tmp_path),
        },
        cfg_blender,
        tmp_path,
        style=style,
    )
    asset = tmp_path / "asset"
    f = blender.lancer(
        "finir",
        {"blend": g["blend"], "dossier": str(asset), "id": ID, "infos": m},
        cfg_blender,
        tmp_path,
        style=style,
    )
    noms = {
        "lods": [f"{ID}_LOD{i}" for i in range(3)],
        "collision": f"UCX_{ID}_00" if moteur == "unreal" else f"{ID}_COL",
        "groupe": ID,
    }
    sortie = tmp_path / "pack" / f"{ID}.fbx"
    r = blender.lancer(
        "exporter",
        {
            "blend": str(asset / f"{ID}.blend"),
            "sortie": str(sortie),
            "moteur": moteur,
            "id": ID,
            "noms": noms,
        },
        cfg_blender,
        tmp_path,
    )
    contenu = sortie.read_bytes()
    assert contenu.startswith(b"Kaydara FBX Binary")
    assert all(n.encode() in contenu for n in [*noms["lods"], noms["collision"], ID])
    if moteur == "unreal":
        assert b"LodGroup" in contenu
    mesures = r["mesures"]
    assert mesures["dimensions_m"] == pytest.approx(
        f["normalisation"]["dimensions_m"], abs=2e-3
    )
    assert abs(mesures["bas_m"]) <= 0.003 and mesures["tris_lod0"] == f["tris_lod0"]
    # Les noms relus dans le .fbx rouvert, que la vérification finale juge : ceux de la règle.
    assert set(mesures["noeuds"]) >= {ID, *noms["lods"], noms["collision"]}
