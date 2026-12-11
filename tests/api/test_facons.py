"""La façon de fabriquer un objet (par IA, par script) : dite avec son prix, choisie sur sa ligne, changée depuis sa
carte en échec ou jetée, et l'histoire de ses fabrications."""

import shutil

import pytest

from api import chemins
from api.adapters.meshy.simule import MeshySimule
from api.services import brief
from tests.api.test_fabrication import BESOIN, _worker_tourne

PAR_IA = "Par IA · 42 crédits"
PAR_SCRIPT = "Par script · gratuit"


@pytest.fixture
def avec_scutum(atelier):
    """Le script du scutum du dépôt, dans le dossier de scripts du test."""
    shutil.copy(
        chemins.racine() / "generators" / "scutum.py", atelier.generateurs / "scutum.py"
    )


def _liste(client, cfg) -> tuple[int, list[dict]]:
    """Un projet et sa liste proposée (Claude simulé) : un scutum par script, des objets par IA, « à créer »…"""
    lot = client.post("/api/lots", json={"theme": "Thème", "besoin": BESOIN}).json()
    client.post(f"/api/lots/{lot['id']}/proposition")
    _worker_tourne(cfg)
    return lot["id"], client.get(f"/api/lots/{lot['id']}/objets").json()["objets"]


# --- la ligne d'un objet dit sa façon, avec son prix -------------------------------------------------------


def test_la_ligne_d_un_objet_dit_sa_facon_et_son_prix(
    client, cfg, avec_scutum, monkeypatch
):
    lid, objets = _liste(client, cfg)
    par_voie = {o["voie"]: o for o in objets}
    assert par_voie["code"]["voie_texte"] == PAR_SCRIPT
    assert par_voie["ia"]["voie_texte"] == PAR_IA
    # Une voie qui n'est pas une façon de fabriquer ne dit pas de prix.
    assert par_voie["a_creer"]["voie_texte"] is None
    assert par_voie["hors_perimetre"]["voie_texte"] is None
    # Aucune liste proposée ne donne « mixte » ni « cc0 ».
    assert not {"mixte", "cc0"} & set(par_voie)

    # Le prix vient du tarif de Meshy : 4 images, puis l'objet.
    monkeypatch.setattr(MeshySimule, "credits_image", 2)
    monkeypatch.setattr(MeshySimule, "credits_3d", 20)
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    assert {o["voie_texte"] for o in objets if o["voie"] == "ia"} == {
        "Par IA · 28 crédits"
    }


def test_passer_par_script_sur_sa_ligne_retrouve_le_script_de_l_objet(
    client, cfg, avec_scutum
):
    lid, objets = _liste(client, cfg)
    scutum = next(o for o in objets if o["type_objet"] == "scutum")
    assert (scutum["voie"], scutum["generateur"]) == ("code", "scutum")

    def passer(objet_id: int, voie: str):
        r = client.patch(f"/api/lots/{lid}/objets/{objet_id}", json={"voie": voie})
        ligne = (
            next(o for o in r.json()["objets"] if o["id"] == objet_id)
            if r.status_code == 200
            else None
        )
        return r, ligne

    _, ligne = passer(scutum["id"], "ia")
    assert (ligne["voie"], ligne["generateur"], ligne["voie_texte"]) == (
        "ia",
        "meshy",
        PAR_IA,
    )
    # De retour par script : c'est son script qui le construit, pas « meshy ».
    _, ligne = passer(scutum["id"], "code")
    assert (ligne["voie"], ligne["generateur"], ligne["voie_texte"]) == (
        "code",
        "scutum",
        PAR_SCRIPT,
    )
    # Sans script pour lui, un objet ne se fait pas par script.
    autre = next(o for o in objets if o["voie"] == "ia")
    r, _ = passer(autre["id"], "code")
    assert r.status_code == 422 and "aucun script" in r.json()["erreur"]
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    assert next(o for o in objets if o["id"] == autre["id"])["voie"] == "ia"


def test_un_objet_mixte_d_avant_n_est_pas_converti_en_silence(
    client, conn, cfg, avec_scutum
):
    lid, objets = _liste(client, cfg)
    ia = next(o for o in objets if o["voie"] == "ia")
    # Une liste d'avant, pas encore validée : cet objet y est resté « mixte ».
    conn.execute(
        "UPDATE objets SET voie = 'mixte', generateur = NULL WHERE id = ?", (ia["id"],)
    )
    conn.commit()
    # Un script apparaît, les objets « à créer » repassent par les règles : lui ne bouge pas.
    brief.rerouter_lot(conn, lid)
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    ligne = next(o for o in objets if o["id"] == ia["id"])
    assert ligne["voie"] == "mixte" and ligne["voie_texte"] is None
