from api.services import lots as lots_svc


def test_recherche_fts(client, conn):
    assert client.get("/api/recherche?q=").json() == {"resultats": []}
    conn.execute(
        "INSERT INTO lots(nom, theme, besoin, cree_le, maj_le) VALUES ('Forum romain', 'ROM', 'un marché', 'x', 'x')"
    )
    conn.execute("INSERT INTO objets(lot_id, nom) VALUES (1, 'Scutum')")
    conn.execute(
        "INSERT INTO assets(id, lot_id, objet_id, nom, theme, notes, cree_le, maj_le) "
        "VALUES ('ROM_PROP_Scutum_A', 1, 1, 'Scutum', 'ROM', 'bouclier légionnaire', 'x', 'x')"
    )
    conn.execute("INSERT INTO etiquettes(nom) VALUES ('bouclier')")
    conn.execute("INSERT INTO etiquettes_assets VALUES (1, 'ROM_PROP_Scutum_A')")
    conn.execute("INSERT INTO collections(nom) VALUES ('Armes')")

    # Un objet trouvé ouvre la Validation de son projet, sur lui : jamais une page qui n'existe pas.
    r = client.get("/api/recherche?q=scut").json()["resultats"]
    assert r == [
        {
            "type": "asset",
            "id": "ROM_PROP_Scutum_A",
            "titre": "Scutum",
            "lien": "/projets/1/validation?objet=1",
        }
    ]
    # Les étiquettes et les collections attendent la Bibliothèque : elles ne sortent pas.
    types = {x["type"] for x in client.get("/api/recherche?q=bouclier").json()["resultats"]}
    assert types == {"asset"}
    assert client.get("/api/recherche?q=armes").json()["resultats"] == []
    assert client.get("/api/recherche?q=forum").json()["resultats"][0]["lien"] == "/projets/1"
    assert (
        client.get("/api/recherche?q=marche").json()["resultats"][0]["type"] == "lot"
    )  # sans accent
    assert client.get('/api/recherche?q="(').json()["resultats"] == []

    conn.execute("UPDATE assets SET nom = 'Grand bouclier' WHERE id = 'ROM_PROP_Scutum_A'")
    r = client.get("/api/recherche?q=scutum").json()["resultats"][0]
    assert (
        r["id"] == "ROM_PROP_Scutum_A" and r["titre"] == "Grand bouclier"
    )  # l'id reste indexé, le titre complet
    conn.execute("DELETE FROM assets WHERE id = 'ROM_PROP_Scutum_A'")
    assert client.get("/api/recherche?q=scutum").json()["resultats"] == []


def test_un_projet_trouve_porte_le_nom_qu_il_a_partout(client, conn):
    """Un projet sans nom (Claude écrit sa liste, ou son nom d'office a été retiré) se trouve par sa demande et se
    nomme par son début, comme dans son en-tête et dans Projets."""
    lot_id = lots_svc.creer(conn, besoin="Des amphores et des caisses pour un entrepôt du port")[
        "id"
    ]
    r = client.get("/api/recherche?q=entrepot").json()["resultats"]
    assert [(x["id"], x["titre"]) for x in r] == [(lot_id, "Des amphores et des caisses pour un…")]
    assert r[0]["titre"] == client.get(f"/api/lots/{lot_id}").json()["nom"]
