"""« + Ajouter un objet » à l'étape Objets : ce que les phrases O-11 à O-13 ne jouent pas (un nom trop long, une taille
hors de ses bornes, la façon dite avant le clic, un prix changé, le plafond Meshy, un objet fait par script ajouté
une fois la liste validée, la copie d'un projet)."""

import shutil

import pytest

from api import chemins, db
from api.services import taches
from tests.api.test_plafond_meshy import _regler_plafond
from tests.api.test_validation import _projet

TAILLE = {"largeur": 0.35, "profondeur": 0.35, "hauteur": 0.9}
REGLE_TAILLE = "Un nombre entre 0,01 et 100 mètres"


@pytest.fixture
def avec_amphore(atelier):
    """Le script de l'amphore du dépôt, dans le dossier de scripts du test."""
    shutil.copy(chemins.racine() / "generators" / "amphore.py", atelier.generateurs / "amphore.py")


def _projet_vide(client) -> int:
    return client.post("/api/lots", json={"besoin": "Un petit port.", "nom": "Port"}).json()["id"]


def _ajouter(
    client, lid: int, nom: str, taille: dict | None = None, cle: str | None = None, **corps
):
    return client.post(
        f"/api/lots/{lid}/objets",
        json={"nom": nom, "dimensions": taille or TAILLE, **corps},
        headers={"Idempotency-Key": cle} if cle else {},
    )


def _lignes(client, lid: int) -> dict:
    return {o["nom"]: o for o in client.get(f"/api/lots/{lid}/objets").json()["objets"]}


def test_un_nom_vide_ou_trop_long_et_une_taille_hors_bornes_se_refusent_sous_leur_champ(client):
    lid = _projet_vide(client)
    r = _ajouter(client, lid, "   ")
    assert r.status_code == 422
    assert r.json()["champs"] == {"nom": "Donne un nom à l'objet"}
    assert r.json()["erreur"] == "Donne un nom à l'objet"
    r = _ajouter(client, lid, "x" * 121)
    assert r.status_code == 422 and r.json()["champs"] == {"nom": "120 caractères au plus"}
    for cote, valeur in (("largeur", 0), ("profondeur", -1), ("hauteur", 101)):
        r = _ajouter(client, lid, "Lanterne", {**TAILLE, cote: valeur})
        assert r.status_code == 422, r.text
        assert r.json()["champs"] == {f"dimensions.{cote}": REGLE_TAILLE}
    r = _ajouter(client, lid, "Lanterne", {**TAILLE, "largeur": "large"})
    assert r.json()["champs"] == {"dimensions.largeur": "Indique un nombre"}
    assert _lignes(client, lid) == {}
    # 120 caractères pile, et chaque côté à ses bornes : accepté.
    taille = {"largeur": 0.01, "profondeur": 100, "hauteur": 1}
    assert _ajouter(client, lid, "x" * 120, taille).status_code == 201
    assert _lignes(client, lid)["x" * 120]["dimensions"]["profondeur"] == 100


def test_la_fenetre_dit_la_facon_avant_le_clic_et_rien_ne_se_paie_avant_la_validation(
    client, avec_amphore
):
    lid = _projet_vide(client)
    estimer = f"/api/lots/{lid}/estimation-ajout"
    assert client.post(estimer, json={"nom": "Amphore"}).json() == {
        "voie": "code",
        "voie_texte": "Par script · gratuit",
    }
    assert client.post(estimer, json={"nom": "Lanterne"}).json() == {
        "voie": "ia",
        "voie_texte": "Par IA · 42 crédits",
    }
    assert client.post(estimer, json={"nom": "  "}).json() == {"voie": None, "voie_texte": None}
    # Tant que la liste n'est pas validée, « Ajouter » ne commande rien : l'objet rejoint la liste.
    ajout = client.get(f"/api/lots/{lid}/objets").json()["ajout"]
    gratuit = {"texte": "Ajouter", "prix": 0, "corps": {"prix": 0}, "desactive": False}
    assert ajout == {
        "texte": "+ Ajouter un objet",
        "boutons": {"ia": gratuit, "code": gratuit},
        "confirmation": None,
        "aide": None,
    }
    r = _ajouter(client, lid, "Amphore", prix=0)
    assert r.status_code == 201 and r.json()["ajoute"]["tache_id"] is None
    amphore = _lignes(client, lid)["Amphore"]
    assert (amphore["etape"], amphore["generateur"], amphore["marque"]) == (
        "brief",
        "amphore",
        "Ajouté à la main",
    )
    assert amphore["dimensions"]["source"] == "main"


def test_la_liste_validee_un_prix_change_ou_le_plafond_refusent_l_ajout(client, conn, atelier):
    lid, _, _ = _projet(client, conn, atelier)
    boutons = client.get(f"/api/lots/{lid}/objets").json()["ajout"]["boutons"]
    assert (boutons["ia"]["texte"], boutons["ia"]["corps"]) == (
        "Ajouter · 12 crédits",
        {"prix": 12},
    )
    assert (boutons["code"]["texte"], boutons["code"]["corps"]) == (
        "Ajouter · gratuit",
        {"prix": 0},
    )

    # Un écran pas relu, qui affichait « Ajouter » d'avant la validation : le prix a changé, rien n'est ajouté.
    r = _ajouter(client, lid, "Lanterne", prix=0)
    assert r.status_code == 409
    assert r.json()["erreur"] == (
        "Le prix a changé : ce geste coûterait maintenant 12 crédits, pas « gratuit ». Relis l'étape Objets avant "
        "de recommencer."
    )
    # Au-delà du plafond Meshy : le bouton le dit et ne se clique pas, et l'ajout est refusé sans rien commander.
    _regler_plafond(client, 10)
    bouton = client.get(f"/api/lots/{lid}/objets").json()["ajout"]["boutons"]["ia"]
    assert bouton["texte"] == "Ajouter · 12 crédits · dépasse ton plafond Meshy de 2"
    assert bouton["desactive"] is True
    r = _ajouter(client, lid, "Lanterne", prix=12)
    assert r.status_code == 409 and "dépasse ton plafond Meshy de 2" in r.json()["erreur"]
    assert "Lanterne" not in _lignes(client, lid)
    assert not db.une(conn, "SELECT 1 FROM taches WHERE type = 'references_images'")


def test_un_objet_fait_par_script_ajoute_la_liste_validee_a_ses_versions_sans_credit(
    client, conn, atelier, avec_amphore
):
    lid, _, _ = _projet(client, conn, atelier)
    couts = db.une(conn, "SELECT COUNT(*) AS n FROM couts")["n"]

    r = _ajouter(client, lid, "Amphore", prix=0)

    assert r.status_code == 201, r.text
    tache = taches.lire_tache(conn, r.json()["ajoute"]["tache_id"])
    assert (tache["type"], tache["file"]) == ("references_variantes", "blender")
    amphore = _lignes(client, lid)["Amphore"]
    assert (amphore["etape"], amphore["voie_texte"], amphore["marque"]) == (
        "references",
        "Par script · gratuit",
        "Ajouté à la main",
    )
    assert db.une(conn, "SELECT COUNT(*) AS n FROM couts")["n"] == couts
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] == "Étape 2 sur 6 · Look"


def test_la_copie_d_un_projet_garde_les_objets_ajoutes_a_la_main(client):
    lid = _projet_vide(client)
    assert _ajouter(client, lid, "Lanterne").status_code == 201
    copie = client.post(f"/api/lots/{lid}/dupliquer").json()["id"]
    lanterne = _lignes(client, copie)["Lanterne"]
    assert (lanterne["marque"], lanterne["voie_texte"], lanterne["dimensions"]["hauteur"]) == (
        "Ajouté à la main",
        "Par IA · 42 crédits",
        0.9,
    )
