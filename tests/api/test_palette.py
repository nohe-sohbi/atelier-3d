"""Palette tirée des images d'inspiration (Nouveau style) : couleurs dominantes nommées, fond ignoré, 8 à 12."""

import io

import numpy as np
from PIL import Image, ImageDraw

from api.services import palette


def _image(couleurs, fond=(255, 255, 255), format_="PNG") -> bytes:
    im = Image.new("RGB", (400, 300), fond)
    d = ImageDraw.Draw(im)
    for i, c in enumerate(couleurs):
        d.rectangle((40 + i * 80, 60, 100 + i * 80, 240), fill=c)
    tampon = io.BytesIO()
    im.save(tampon, format_, **({"quality": 85} if format_ == "JPEG" else {}))
    return tampon.getvalue()


def _proche(hexa: str, rgb) -> bool:
    return (
        float(
            np.linalg.norm(
                palette.lab(palette._rgb(hexa)) - palette.lab(np.array(rgb, dtype=float))
            )
        )
        < 4
    )


def test_les_couleurs_des_images_sans_leur_fond_nommees_et_au_moins_8():
    vraies = [
        (181, 88, 46),
        (140, 106, 47),
        (107, 45, 76),
        (91, 94, 99),
        (232, 227, 216),
    ]
    p = palette.depuis_images(
        [_image(vraies[:3], format_="JPEG"), _image(vraies[3:], fond=(250, 250, 250))]
    )
    assert palette.MIN_COULEURS <= len(p) <= palette.MAX_COULEURS
    for (
        rgb
    ) in vraies:  # chaque vraie couleur est là, même la très claire posée sur un fond presque blanc
        assert any(_proche(c["hex"], rgb) for c in p), rgb
    assert not any(
        _proche(c["hex"], (255, 255, 255)) or _proche(c["hex"], (250, 250, 250)) for c in p
    )  # pas le fond
    noms = [c["nom"] for c in p]
    assert len(set(noms)) == len(noms)
    assert {"terre cuite", "bronze", "fer", "marbre"} <= set(noms)  # le nom courant le plus proche


def test_une_image_toute_unie_garde_sa_couleur():
    p = palette.depuis_images([_image([], fond=(46, 90, 53))])
    assert _proche(p[0]["hex"], (46, 90, 53)) and len(p) >= palette.MIN_COULEURS


def test_route_palette(client):
    r = client.post(
        "/api/styles/palette",
        files=[
            ("fichiers", ("a.png", _image([(181, 88, 46)]), "image/png")),
            (
                "fichiers",
                ("b.jpg", _image([(107, 45, 76)], format_="JPEG"), "image/jpeg"),
            ),
        ],
    )
    assert r.status_code == 200 and r.json()["images"] == 2 and len(r.json()["palette"]) >= 8
    r = client.post(
        "/api/styles/palette",
        files=[("fichiers", ("notes.png", b"pas une image", "image/png"))],
    )
    # Refusé comme à son dépôt avec le style, sous le champ des images.
    assert r.status_code == 422 and r.json()["champs"] == {
        "fichiers": "Ce fichier n'est pas une image"
    }


def _carre(cote: int) -> bytes:
    tampon = io.BytesIO()
    Image.new("RGB", (cote, cote), (181, 88, 46)).save(tampon, "PNG")
    return tampon.getvalue()


def test_la_palette_refuse_ce_que_le_depot_refuserait_avant_que_le_style_ne_soit_cree(client):
    """Nouveau style : chaque image choisie est vérifiée à la palette comme à son dépôt avec le style, toutes, même
    au-delà des 10 que la palette lit ; une image refusée l'est avant que le style ne soit créé, sous le champ des
    images."""
    bonne = ("fichiers", ("a.png", _image([(181, 88, 46)]), "image/png"))
    r = client.post(
        "/api/styles/palette",
        files=[bonne, ("fichiers", ("petite.png", _carre(16), "image/png"))],
    )
    assert r.status_code == 422
    assert r.json()["champs"] == {
        "fichiers": "Une image de 32 × 32 px au moins (16 × 16 aujourd'hui)"
    }
    assert "petite.png" in r.json()["erreur"]
    onzieme = ("fichiers", ("vue-du-port.png", b"un texte renomme en .png", "image/png"))
    r = client.post("/api/styles/palette", files=[bonne] * palette.MAX_IMAGES + [onzieme])
    assert r.status_code == 422
    assert r.json()["champs"] == {"fichiers": "Ce fichier n'est pas une image"}
    assert "vue-du-port.png" in r.json()["erreur"]
    # Onze bonnes images : toutes vérifiées, la palette lue dans les dix premières.
    r = client.post("/api/styles/palette", files=[bonne] * (palette.MAX_IMAGES + 1))
    assert r.status_code == 200 and r.json()["images"] == palette.MAX_IMAGES


# --- Les couleurs d'un objet fini face à la palette ------------------------------------------------------------------


def _lineaire(hexa: str) -> list[int]:
    """Le facteur de couleur glTF (linéaire, 0-255 comme trimesh le donne) qui se voit `hexa` à l'écran."""
    c = palette._rgb(hexa) / 255.0
    return [round(float(x) * 255) for x in palette._vers_lineaire(c)] + [255]


def _glb(tmp_path, noeuds: dict, nom="objet.glb"):
    import trimesh

    scene = trimesh.Scene()
    for n, m in noeuds.items():
        scene.add_geometry(m, node_name=n, geom_name=n)
    chemin = tmp_path / nom
    chemin.write_bytes(trimesh.exchange.gltf.export_glb(scene))
    return chemin


def _boite(facteur=None, texture=None):
    import trimesh

    m = trimesh.creation.box(extents=(1, 1, 1))
    uv = np.tile([[0.5, 0.5]], (len(m.vertices), 1))
    m.visual = trimesh.visual.TextureVisuals(
        uv=uv,
        material=trimesh.visual.material.PBRMaterial(
            baseColorFactor=facteur, baseColorTexture=texture
        ),
    )
    return m


PALETTE = {"pierre": "#A39F93", "fer": "#5B5E63", "terre_cuite": "#B5582E"}


def test_la_couleur_de_base_est_lineaire_et_se_voit_en_srgb(tmp_path):
    glb = _glb(tmp_path, {"Caisse_LOD0": _boite(facteur=_lineaire("#A39F93"))})
    couleurs, aires = palette.couleurs_de_surface(glb)
    assert _proche("#A39F93", couleurs[0]) and aires.sum() > 0
    c = palette.comparer_a_la_palette(couleurs, aires, PALETTE, 25)
    assert c == {"parts": {"pierre": 1.0}, "hors": 0.0, "hors_nom": None}


def test_une_texture_compte_avec_son_facteur(tmp_path):
    texture = Image.new(
        "RGB", (8, 8), (60, 120, 196)
    )  # #3C78C4, en sRGB comme toute texture de couleur
    glb = _glb(tmp_path, {"Caisse_LOD0": _boite(facteur=[255, 255, 255, 255], texture=texture)})
    couleurs, aires = palette.couleurs_de_surface(glb)
    assert _proche("#3C78C4", couleurs[0])
    c = palette.comparer_a_la_palette(couleurs, aires, PALETTE, 25)
    assert c["hors"] == 1.0 and c["hors_nom"] == "bleu" and c["parts"] == {}
    # Avec un écart toléré plus large, le bleu compte pour le fer, la couleur la plus proche de la palette.
    assert palette.comparer_a_la_palette(couleurs, aires, PALETTE, 50)["parts"] == {"fer": 1.0}


def test_seul_le_niveau_le_plus_fin_compte_jamais_la_collision(tmp_path):
    glb = _glb(
        tmp_path,
        {
            "Caisse_LOD0": _boite(facteur=_lineaire("#A39F93")),
            "Caisse_LOD1": _boite(facteur=_lineaire("#3C78C4")),
            "Caisse_COL": _boite(facteur=_lineaire("#3C78C4")),
        },
    )
    couleurs, aires = palette.couleurs_de_surface(glb)
    assert palette.comparer_a_la_palette(couleurs, aires, PALETTE, 25)["parts"] == {"pierre": 1.0}


def test_un_fichier_illisible_n_a_pas_de_couleurs(tmp_path):
    faux = tmp_path / "faux.glb"
    faux.write_bytes(b"pas un glb")
    assert palette.couleurs_de_surface(faux) is None
    assert palette.couleurs_de_surface(tmp_path / "absent.glb") is None


def test_les_couleurs_par_sommet_sont_lineaires(tmp_path):
    import trimesh

    m = trimesh.creation.box(extents=(1, 1, 1))
    m.visual = trimesh.visual.ColorVisuals(m, vertex_colors=_lineaire("#A39F93"))
    couleurs, _ = palette.couleurs_de_surface(_glb(tmp_path, {"Caisse_LOD0": m}))
    assert _proche("#A39F93", couleurs[0])
