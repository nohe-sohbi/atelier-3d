"""Les adresses des pages que le serveur écrit : /projets/…, avec les mots de l'app, une seule table."""

from api.services import adresses
from api.services import lots as lots_svc


def test_chaque_etape_a_le_mot_de_son_ecran():
    attendus = {
        "brief": "/projets/3/objets",
        "references": "/projets/3/look",
        "generation": "/projets/3/fabrication",
        "revue": "/projets/3/validation",
        "essai": "/projets/3/essai",
        "jeu": "/projets/3/jeu",
    }
    assert {cle: adresses.projet(3, cle) for cle in attendus} == attendus
    # Aucune étape d'un projet n'est oubliée par la table.
    assert set(adresses.MOTS_DES_ETAPES) == set(lots_svc.ETAPES)


def test_le_projet_seul_et_les_parametres():
    assert adresses.projet(12) == "/projets/12"
    assert adresses.projet(12, "generation", objet=7) == "/projets/12/fabrication?objet=7"
    assert adresses.projet(12, "revue", objet=None) == "/projets/12/validation"
    assert adresses.projet(12, "revue", gardes=1) == "/projets/12/validation?gardes=1"


def test_la_frise_des_etapes_de_l_en_tete_mene_aux_nouvelles_adresses(client):
    lid = client.post("/api/lots", json={"besoin": "Trois amphores"}).json()["id"]
    en_tete = client.get(f"/api/lots/{lid}").json()
    assert [e["lien"] for e in en_tete["etapes"]] == [
        f"/projets/{lid}/{mot}"
        for mot in ("objets", "look", "fabrication", "validation", "essai", "jeu")
    ]
    # Aucune adresse de page n'est écrite à l'ancienne : ni la ligne, ni ses boutons.
    assert en_tete["lien"] == f"/projets/{lid}/objets"
    assert all(not a.get("vers", "").startswith("/lots") for a in en_tete["actions"])
