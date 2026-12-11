from datetime import UTC, datetime

from api.adapters import get_meshy
from api.routes.menu import texte_renouvellement


def test_menu_vide(client):
    j = client.get("/api/menu").json()
    assert j["badges"] == {"lots": 0, "bibliotheque": 0, "generateurs": 0}
    assert j["collections"] == []
    assert j["credits"] == {
        "utilises": 0,
        "total": 1000,
        "restants": 1000,
        "mode": "simule",
        # Le compteur de l'en-tête, en toutes lettres : simulé, il le dit.
        "texte": "1\u202f000 crédits (simulé)",
        "renouvellement": j["credits"]["renouvellement"],
    }
    assert j["credits"]["renouvellement"].startswith("Renouvelés le 1er ")


def test_menu_depuis_la_base(client, conn, cfg):
    # Deux projets en cours : « A » attend un geste (un look à choisir), « C » se fabrique tout seul. Le badge
    # « Projets » compte comme « À toi de jouer » : 1.
    for nom, etat in (("A", "en_cours"), ("B", "termine"), ("C", "en_cours")):
        conn.execute(
            "INSERT INTO lots(nom, theme, etat, cree_le, maj_le) VALUES (?, 'ROM', ?, 'x', 'x')",
            (nom, etat),
        )
    for lot_id, etape in ((1, "references"), (3, "generation")):
        conn.execute(
            "INSERT INTO objets(lot_id, nom, type_objet, etape, voie) VALUES (?, 'Amphore', 'amphore', ?, 'ia')",
            (lot_id, etape),
        )
    conn.execute(
        "INSERT INTO assets(id, nom, theme, statut, cree_le, maj_le) VALUES ('ROM_PROP_Scutum_A', 'Scutum', 'ROM', 'garde', 'x', 'x')"
    )
    conn.execute(
        "INSERT INTO assets(id, nom, theme, statut, cree_le, maj_le) VALUES ('ROM_PROP_Pilum_A', 'Pilum', 'ROM', 'revue', 'x', 'x')"
    )
    conn.execute(
        "INSERT INTO bancs(nom, generateur_a, generateur_b, etat, cree_le) VALUES ('b', 'x', 'y', 'termine', 'x')"
    )
    conn.execute(
        "INSERT INTO collections(nom, couleur, epinglee) VALUES ('Armes', '#112233', 1)"
    )
    conn.execute(
        "INSERT INTO collections(nom, couleur, epinglee) VALUES ('Brouillon', '#000000', 0)"
    )
    conn.execute("INSERT INTO collections_assets VALUES (1, 'ROM_PROP_Scutum_A')")
    get_meshy(cfg).image_vers_3d(
        "reference.png"
    )  # 30 crédits simulés, même source que le menu
    j = client.get("/api/menu").json()
    assert j["badges"] == {"lots": 1, "bibliotheque": 1, "generateurs": 1}
    a_toi = client.get("/api/lots?groupe=a_toi").json()
    assert [x["nom"] for x in a_toi["lots"]] == ["A"]
    assert a_toi["compteurs"]["a_toi"] == 1 and a_toi["compteurs"]["en_cours"] == 2
    assert j["collections"] == [
        {"id": 1, "nom": "Armes", "couleur": "#112233", "nombre": 1}
    ]
    assert j["credits"]["utilises"] == 30 and j["credits"]["restants"] == 970


def test_texte_renouvellement_le_jour_meme():
    assert (
        texte_renouvellement(15, datetime(2026, 11, 15, 10, tzinfo=UTC))
        == "Renouvelés le 15 novembre"
    )
    assert (
        texte_renouvellement(15, datetime(2026, 11, 16, 10, tzinfo=UTC))
        == "Renouvelés le 15 décembre"
    )
    assert (
        texte_renouvellement(1, datetime(2026, 12, 2, 10, tzinfo=UTC))
        == "Renouvelés le 1er janvier"
    )


def test_le_compteur_dit_simule_en_simule_et_jamais_en_reel():
    from api.services.credits import texte_solde

    assert texte_solde(988, "simule") == "988 crédits (simulé)"
    assert texte_solde(1, "simule") == "1 crédit (simulé)"
    assert texte_solde(0, "simule") == "0 crédit (simulé)"
    assert texte_solde(12500, "simule") == "12\u202f500 crédits (simulé)"
    # En réel : aucun « simulé ».
    assert texte_solde(988, "reel") == "988 crédits"
    assert texte_solde(1000, "reel") == "1\u202f000 crédits"


def test_le_menu_dit_quand_l_app_travaille(client, conn):
    """L'en-tête relit le menu plus souvent tant qu'un travail tourne ou attend et que l'app le prend : son
    compteur de crédits suit chaque dépense sans recharger la page."""
    from api.services import workers

    assert client.get("/api/menu").json()["travail_en_cours"] is False
    lid = client.post("/api/lots", json={"besoin": "Des caisses."}).json()["id"]
    client.post(f"/api/lots/{lid}/proposition")
    # Un travail attend, mais rien ne le prend : l'app ne travaille pas (elle dit qu'elle ne fabrique plus).
    assert client.get("/api/menu").json()["travail_en_cours"] is False
    workers.battre(conn, "test")
    assert client.get("/api/menu").json()["travail_en_cours"] is True
    conn.execute("UPDATE taches SET etat = 'terminee'")
    assert client.get("/api/menu").json()["travail_en_cours"] is False


def test_en_reel_le_solde_garde_est_relu_des_qu_une_depense_part(
    client, conn, atelier, monkeypatch
):
    """Le solde de Meshy réel est gardé une minute ; une dépense notée entre-temps le fait relire : le compteur de
    l'en-tête suit chaque dépense, sans attendre."""
    from api import config as cfgmod
    from api.adapters.meshy.reel import MeshyReel
    from api.services import couts, credits
    from tests.conftest import ecrire_config

    soldes = iter([{"restants": 500, "total": 1000}, {"restants": 470, "total": 1000}])
    lectures = []

    def solde(self):
        lectures.append(1)
        return next(soldes)

    monkeypatch.setattr(MeshyReel, "solde", solde)
    ecrire_config(
        atelier.config,
        lambda c: c["services"]["meshy"].update({"mode": "reel", "cle_api": "msy-cle"}),
    )
    credits.oublier_cache()
    cfg = cfgmod.charger()
    for _ in range(3):  # lu une fois, puis gardé
        assert credits.solde_meshy(conn, cfg)["texte"] == "500 crédits"
    assert len(lectures) == 1
    # Un objet 3D payé : le solde gardé ne vaut plus.
    couts.enregistrer(conn, "meshy", "generation_3d", simule=False, credits=30)
    assert client.get("/api/menu").json()["credits"]["texte"] == "470 crédits"
    assert credits.solde_meshy(conn, cfg)["restants"] == 470
    assert len(lectures) == 2
    credits.oublier_cache()
