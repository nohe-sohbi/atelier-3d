"""Pack (écran Jeu) : ce que les phrases J-01 à J-13 ne disent pas. Le nom du .zip, un pack périmé, un échec qui ne
laisse aucun .zip à moitié, un choix déjà prêt, le LISEZ-MOI, la vérification sans glTF-Validator, et un pack
téléchargé avant le Jeu."""

import io
import zipfile

from api import config as cfgmod
from api.services import pack, validation
from tests.api.test_validation import _decider, _projet
from tests.conftest import ecrire_config
from worker.main import Worker

ID = "ROM_PROP_Amphore_A"


def _travailler(timeout: float = 60) -> None:
    """Le worker, poussé jusqu'à ce que la file soit vide."""
    cfg = cfgmod.charger()
    w = Worker(verrou="test", tick_s=0.05, backoff_base_s=0, charger_config=lambda: cfg)
    try:
        for _ in range(10):
            if not w.tour():
                break
            assert w.attendre_fin(timeout)
    finally:
        w.arreter(delai_s=1)


def _sans_validateur(atelier) -> None:
    """glTF-Validator introuvable, quelle que soit la machine."""
    ecrire_config(
        atelier.config,
        lambda c: c["gltf_validator"].update({"chemin": str(atelier.racine / "absent")}),
    )


def _au_jeu(client, conn, atelier) -> tuple[int, int, int]:
    """Un projet « Port de pêche » au Jeu, son objet gardé, l'essai accepté : le pack se prépare."""
    _sans_validateur(atelier)
    lid, oid, essai_id = _projet(client, conn, atelier)
    assert client.patch(f"/api/lots/{lid}", json={"nom": "Port de pêche"}).status_code == 200
    assert _decider(client, lid, oid, "garder").status_code == 200
    assert client.post(f"/api/lots/{lid}/essai/accepter").status_code == 200
    return lid, oid, essai_id


def _glb(conn, essai_id: int):
    essai = conn.execute("SELECT * FROM essais WHERE id = ?", (essai_id,)).fetchone()
    return validation.glb_essai(dict(essai))


def test_le_nom_du_zip_vient_du_nom_du_projet():
    assert pack.nom_de_dossier("Port de pêche") == "port-de-peche"
    assert pack.nom_de_dossier("  Été 2026 : forge !! ") == "ete-2026-forge"
    assert pack.nom_de_dossier("") == "pack"
    assert pack.poids(1300) == "1 Ko" and pack.poids(5 * 1024 * 1024 + 300_000) == "5,3 Mo"


def test_le_pack_se_prepare_et_dit_ce_qu_il_a_verifie(client, conn, atelier):
    lid, _, _ = _au_jeu(client, conn, atelier)
    assert client.get(f"/api/lots/{lid}/jeu").json()["pack"]["etat"] == "preparation"
    _travailler()

    vue = client.get(f"/api/lots/{lid}/jeu").json()
    p = vue["pack"]
    assert p["etat"] == "pret" and p["nom_zip"] == "port-de-peche.zip"
    assert [e["fichier"] for e in p["contenu"]] == [f"{ID}.glb", pack.LISEZ_MOI]
    assert vue["emploi"] == {"logiciel": "ton logiciel", "etapes": pack.EMPLOI["aucun"]}
    lignes = {x["code"]: x for x in p["verification"]}
    # Sans glTF-Validator, « Fichiers valides » n'est pas coché : rien ne l'a mesuré.
    assert lignes["fichiers"]["ok"] is False and "glTF-Validator" in lignes["fichiers"]["detail"]
    assert lignes["fichiers"]["action"] == {"libelle": "Ouvrir les Réglages", "lien": "/reglages"}
    # Le fichier de test n'a pas de catégorie : son budget est inconnu, la ligne n'est pas cochée.
    assert lignes["triangles"]["ok"] is False and "budget" in lignes["triangles"]["detail"]
    assert lignes["noms"]["ok"] is True and lignes["sol"]["ok"] is True

    r = client.get(p["telecharger"]["url"])
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        lisez_moi = z.read(f"port-de-peche/{pack.LISEZ_MOI}").decode("utf-8")
    assert lisez_moi.startswith("PORT DE PÊCHE : pack d'objets 3D")
    assert f"- {ID}.glb : Amphore," in lisez_moi and "1 unité = 1 mètre" in lisez_moi
    assert "Pour l'importer dans ton logiciel :\n1. Dézippe le pack." in lisez_moi


def test_un_pack_perime_n_est_ni_montre_pret_ni_servi(client, conn, atelier):
    lid, _, essai_id = _au_jeu(client, conn, atelier)
    _travailler()
    url = client.get(f"/api/lots/{lid}/jeu").json()["pack"]["telecharger"]["url"]

    # Le fichier fini de l'objet change (une nouvelle finition) : le pack ne vaut plus.
    glb = _glb(conn, essai_id)
    glb.write_bytes(glb.read_bytes() + b"\0" * 4)

    p = client.get(f"/api/lots/{lid}/jeu").json()["pack"]
    assert p["etat"] == "a_preparer" and p["telecharger"] is None
    assert client.get(url).status_code == 404
    r = client.post(f"/api/lots/{lid}/jeu/preparer")
    assert r.status_code == 202 and isinstance(r.json()["tache_id"], int)


def test_un_echec_ne_laisse_aucun_zip_a_moitie(client, conn, atelier):
    lid, _, essai_id = _au_jeu(client, conn, atelier)
    _travailler()
    zip_pret = atelier.lots / str(lid) / "pack" / "aucun.zip"
    avant = zip_pret.read_bytes()

    # Le fichier fini ne se lit plus : la préparation échoue sur cet objet.
    _glb(conn, essai_id).write_bytes(b"pas un glb")
    assert client.post(f"/api/lots/{lid}/jeu/preparer").status_code == 202
    _travailler()

    p = client.get(f"/api/lots/{lid}/jeu").json()["pack"]
    assert p["etat"] == "echec" and p["telecharger"] is None
    assert p["erreur"]["objet"] == "Amphore" and p["erreur"]["fichier"] == f"{ID}.glb"
    assert p["erreur"]["message"].startswith("Le fichier de cet objet n'a pas pu être préparé")
    assert p["erreur"]["action"] == {"libelle": "Réessayer"}
    # L'ancien .zip n'a pas été remplacé, et rien d'écrit à moitié ne traîne.
    assert zip_pret.read_bytes() == avant
    assert not list(zip_pret.parent.glob("*.partiel"))


def test_choisir_un_logiciel_dont_le_pack_est_pret_ne_relance_rien(client, conn, atelier):
    lid, _, _ = _au_jeu(client, conn, atelier)
    _travailler()
    r = client.post(f"/api/lots/{lid}/jeu/logiciel", json={"logiciel": "godot"})
    assert r.status_code == 202
    _travailler()
    taches = conn.execute("SELECT COUNT(*) AS n FROM taches").fetchone()["n"]

    r = client.post(f"/api/lots/{lid}/jeu/logiciel", json={"logiciel": "aucun"})

    assert r.status_code == 200 and r.json()["pack"]["etat"] == "pret"
    assert [p["logiciel"] for p in r.json()["autres_packs"]] == ["godot"]
    assert conn.execute("SELECT COUNT(*) AS n FROM taches").fetchone()["n"] == taches
    assert (
        client.post(f"/api/lots/{lid}/jeu/logiciel", json={"logiciel": "blender"}).status_code
        == 422
    )


def test_un_pack_telecharge_avant_le_jeu_ne_termine_pas_le_projet(client, conn, atelier):
    """À l'Essai, « Préparer le pack » marche ; le télécharger ne rend pas le projet « Terminé » : l'essai n'est pas
    accepté."""
    _sans_validateur(atelier)
    lid, oid, _ = _projet(client, conn, atelier)
    assert _decider(client, lid, oid, "garder").status_code == 200
    assert client.post(f"/api/lots/{lid}/jeu/preparer").status_code == 202
    _travailler()

    url = client.get(f"/api/lots/{lid}/jeu").json()["pack"]["telecharger"]["url"]
    assert client.get(url).status_code == 200

    e = client.get(f"/api/lots/{lid}").json()
    assert e["libelle_etape"] == "Étape 5 sur 6 · Essai" and e["etat"] == "en_cours"


def test_sans_objet_garde_pas_de_pack(client, conn, atelier):
    lid, _, _ = _projet(client, conn, atelier)
    r = client.post(f"/api/lots/{lid}/jeu/preparer")
    assert r.status_code == 409 and "Aucun objet gardé" in r.json()["erreur"]
    assert client.get(f"/api/lots/{lid}/jeu").json()["pack"]["etat"] == "a_preparer"
    assert client.get("/api/fichiers/packs/999/pack.zip").status_code == 404
