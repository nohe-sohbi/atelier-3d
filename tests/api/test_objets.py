"""« + Ajouter un objet » à l'étape Objets : ce que les phrases O-11 à O-13 ne jouent pas (un nom trop long, une taille
hors de ses bornes, la façon dite avant le clic, un prix changé, le plafond Meshy, un objet fait par script ajouté
une fois la liste validée, la copie d'un projet)."""

import json
import shutil

import pytest

from api import chemins, db
from api.services import taches
from tests.api.test_fabrication import _worker_tourne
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


# --- la taille d'un objet sur sa ligne -------------------------------------------------------------------------


def _consignes(conn, oid: int) -> list[str]:
    """Les consignes envoyées à Meshy pour les séries d'images de l'objet, dans l'ordre."""
    return [
        json.loads(t["params_json"])["consigne"]
        for t in db.toutes(
            conn,
            "SELECT params_json FROM taches WHERE objet_id = ? AND type = 'references_images' ORDER BY id",
            (oid,),
        )
    ]


def _credits(conn, lid: int) -> int:
    return db.une(
        conn,
        "SELECT COALESCE(SUM(credits), 0) AS n FROM couts WHERE service = 'meshy' AND lot_id = ?",
        (lid,),
    )["n"]


def test_la_taille_se_change_sur_la_ligne_et_les_images_la_suivent(client, conn, cfg):
    lid = _projet_vide(client)
    oid = _ajouter(client, lid, "Lanterne").json()["ajoute"]["objet_id"]
    ligne = f"/api/lots/{lid}/objets/{oid}"
    total = client.get(f"/api/lots/{lid}/objets").json()["resume"]["credits_estimes"]

    # À l'étape Objets : sa taille change, gardée « à la main », sans rien payer.
    assert _lignes(client, lid)["Lanterne"]["changer_taille"] == {
        "texte": "Changer la taille",
        "corps": {},
    }
    r = client.patch(
        ligne, json={"dimensions": {"largeur": 0.4, "profondeur": 0.4, "hauteur": 1.1}}
    )
    assert r.status_code == 200
    assert _lignes(client, lid)["Lanterne"]["dimensions"] == {
        "largeur": 0.4,
        "profondeur": 0.4,
        "hauteur": 1.1,
        "source": "main",
        "origine": "à la main",
    }
    assert client.get(f"/api/lots/{lid}/objets").json()["resume"]["credits_estimes"] == total
    # Hors de ses bornes : refusée sous son champ, rien ne change.
    r = client.patch(
        ligne, json={"dimensions": {"largeur": 0.4, "profondeur": 0.4, "hauteur": 150}}
    )
    assert r.status_code == 422 and r.json()["champs"] == {"dimensions.hauteur": REGLE_TAILLE}
    assert _lignes(client, lid)["Lanterne"]["dimensions"]["hauteur"] == 1.1

    # La liste validée : ses images suivent ses proportions.
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    _worker_tourne(cfg)
    assert "Lanterne, proportions 0,4 × 0,4 × 1,1 m (largeur × profondeur × hauteur)" in (
        _consignes(conn, oid)[0]
    )
    look = client.get(f"/api/lots/{lid}/references").json()["objets"][0]
    client.put(
        f"/api/lots/{lid}/objets/{oid}/reference",
        json={"proposition_id": look["propositions"][0]["id"]},
    )

    # Au Look : changer sa taille redessine ses 4 images, au prix que dit le bouton.
    bouton = _lignes(client, lid)["Lanterne"]["changer_taille"]
    assert (bouton["texte"], bouton["corps"], bouton["desactive"]) == (
        "Changer la taille · 12 crédits",
        {"prix": 12},
        False,
    )
    taille = {"largeur": 0.5, "profondeur": 0.5, "hauteur": 1.2}
    r = client.patch(ligne, json={"dimensions": taille, "prix": 0})
    assert r.status_code == 409 and r.json()["erreur"].startswith("Le prix a changé")
    credits = _credits(conn, lid)
    r = client.patch(ligne, json={"dimensions": taille, "prix": 12})
    assert r.status_code == 200
    _worker_tourne(cfg)
    assert "proportions 0,5 × 0,5 × 1,2 m" in _consignes(conn, oid)[1]
    assert _credits(conn, lid) == credits + 12
    look = client.get(f"/api/lots/{lid}/references").json()["objets"][0]
    # Le look choisi était d'une autre taille : il ne vaut plus, les 4 images nouvelles sont à choisir.
    assert look["choix_id"] is None and len(look["propositions"]) == 4
    assert {p["serie"] for p in look["propositions"]} == {2}
    # La même taille renvoyée ne commande rien.
    assert client.patch(ligne, json={"dimensions": taille, "prix": 12}).status_code == 200
    assert len(_consignes(conn, oid)) == 2

    # Parti à la Fabrication : sa taille ne se change plus.
    conn.execute("UPDATE objets SET etape = 'generation' WHERE id = ?", (oid,))
    conn.commit()
    assert _lignes(client, lid)["Lanterne"]["changer_taille"] is None
    r = client.patch(ligne, json={"dimensions": {"largeur": 1, "profondeur": 1, "hauteur": 1}})
    assert r.status_code == 409 and r.json()["erreur"].startswith(
        "la taille d'un objet lancé ne se change plus"
    )


def test_une_taille_donnee_a_la_main_passe_avant_celle_du_style_pour_un_script(atelier, conn):
    """Les réglages d'un script qui suivent la taille (`style_dim`) prennent la taille donnée à la main ; sans elle, le
    style reste la source (IN-04) : rien n'est imposé à ses réglages."""
    from api.services import fabrication
    from generators.amphore import MANIFESTE

    a_la_main = {
        "dimensions": {"largeur": 0.5, "profondeur": 0.5, "hauteur": 1.2, "source": "main"}
    }
    du_style = {
        "dimensions": {"largeur": 0.35, "profondeur": 0.35, "hauteur": 0.9, "source": "style"}
    }
    assert fabrication.params_de_taille(MANIFESTE, a_la_main) == {
        "hauteur_m": 1.2,
        "diametre_m": 0.5,
    }
    assert fabrication.params_de_taille(MANIFESTE, du_style) == {}
    choisis = fabrication.params_choisis(conn, {**a_la_main, "reference_id": None}, MANIFESTE)
    assert (choisis["variante"], choisis["hauteur_m"], choisis["diametre_m"]) == ("A", 1.2, 0.5)


def test_une_taille_que_son_script_ne_sait_pas_faire_est_refusee_avant_de_rien_depenser(
    client, avec_amphore
):
    """Pour un objet fait par script, une taille hors de ce que son script sait faire est refusée sous son champ, avec
    la règle tirée de son MANIFESTE (ses bornes ; largeur et profondeur égales pour l'amphore, qui ne règle que son
    diamètre) : à l'ajout, au changement de taille et au passage par script. Par IA, toute taille bornée passe.
    """
    lid = _projet_vide(client)
    plate = {"largeur": 0.5, "profondeur": 0.3, "hauteur": 1.2}
    haute = {"largeur": 0.35, "profondeur": 0.35, "hauteur": 2.0}

    # À l'ajout : refusée sous le champ en cause, rien n'est ajouté.
    r = _ajouter(client, lid, "Amphore", plate)
    assert r.status_code == 422 and r.json()["champs"] == {
        "dimensions.profondeur": "Largeur et profondeur égales pour le script « Amphore »"
    }, r.text
    r = _ajouter(client, lid, "Amphore", haute)
    assert r.status_code == 422 and r.json()["champs"] == {
        "dimensions.hauteur": "Entre 0,4 et 1,4 mètres pour le script « Amphore »"
    }, r.text
    assert _lignes(client, lid) == {}
    # Dans ses bornes (celles de O-16) : ajoutée, par script.
    r = _ajouter(client, lid, "Amphore", {"largeur": 0.5, "profondeur": 0.5, "hauteur": 1.2})
    assert r.status_code == 201, r.text
    oid = r.json()["ajoute"]["objet_id"]
    assert _lignes(client, lid)["Amphore"]["voie"] == "code"

    # Au changement de taille, de même ; la taille reste celle d'avant.
    ligne = f"/api/lots/{lid}/objets/{oid}"
    r = client.patch(ligne, json={"dimensions": haute})
    assert r.status_code == 422 and r.json()["champs"] == {
        "dimensions.hauteur": "Entre 0,4 et 1,4 mètres pour le script « Amphore »"
    }, r.text
    assert _lignes(client, lid)["Amphore"]["dimensions"]["hauteur"] == 1.2

    # Par IA, toute taille bornée passe ; repassée par script, cette taille est refusée avec la règle du script.
    assert client.patch(ligne, json={"voie": "ia"}).status_code == 200
    assert client.patch(ligne, json={"dimensions": haute}).status_code == 200
    r = client.patch(ligne, json={"voie": "code"})
    assert r.status_code == 422 and r.json()["erreur"] == (
        "sa taille ne se fait pas par le script « Amphore » : hauteur entre 0,4 et 1,4 mètres ; change d'abord sa "
        "taille"
    ), r.text
    assert _lignes(client, lid)["Amphore"]["voie"] == "ia"
