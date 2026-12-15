"""Essai : ce que les phrases E-01 à E-07 ne disent pas (fichier disparu, contrôle absent, coût, objet recoché)."""

from api.services import essai, validation
from api.services import lots as lots_svc
from tests.api.test_validation import _decider, _depenser, _projet


def _compte(conn, table):
    return conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]


def test_un_fichier_3d_disparu_est_nomme_par_le_verdict(client, conn, atelier):
    lid, oid, essai_id = _projet(client, conn, atelier)
    assert _decider(client, lid, oid, "garder").status_code == 200
    essai = conn.execute("SELECT * FROM essais WHERE id = ?", (essai_id,)).fetchone()
    validation.glb_essai(dict(essai)).unlink()

    vue = client.get(f"/api/lots/{lid}/essai").json()

    assert vue["objets"] == [
        {
            "id": oid,
            "nom": "Amphore",
            "modele": None,
            "hauteur_m": None,
            "triangles": None,
            "marque": None,
            # Sa place dans la scène tient même sans fichier : le premier du rang.
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "revoir": f"/projets/{lid}/validation?objet={oid}",
        }
    ]
    assert vue["verdict"]["etat"] == "attention"
    assert vue["verdict"]["titre"] == "À regarder avant de récupérer"
    assert [r["texte"] for r in vue["verdict"]["raisons"]] == ["Fichier 3D illisible : Amphore"]
    # La raison nomme l'objet dont elle parle : la scène en texte la met sous lui.
    assert vue["verdict"]["raisons"][0]["objets"] == [oid]
    # La décision reste la sienne.
    assert vue["peut_accepter"] is True


def test_chaque_raison_du_verdict_nomme_les_objets_dont_elle_parle():
    """La scène en texte dit, sous chaque objet, ce que le verdict dit de lui : chaque raison porte les ids des objets
    gardés dont elle parle (celui qui flotte, les deux qui se chevauchent), et aucun pour ce qui vaut pour l'ensemble.
    """

    def garde(oid: int, nom: str, pied: float) -> dict:
        return {
            "id": oid,
            "nom": nom,
            "_mesure": {
                "largeur": 0.6,
                "hauteur": 0.9,
                "pied": pied,
                "triangles": 100,
                "mini": [-0.3, -0.3, pied],
                "maxi": [0.3, 0.3, 0.9 + pied],
            },
            "_controles": [{"nom": "Dimensions", "ok": True}, {"nom": "Polycount", "ok": True}],
            "_couleurs": None,
        }

    # Deux boîtes de 60 cm dont les centres sont à 40 cm : elles se chevauchent de 20 cm ; la caisse flotte à 3 cm.
    gardes = [garde(1, "Amphore", 0.0), garde(2, "Caisse", 0.03)]
    positions = [{"x": 0.0, "y": 0.0, "z": 0.0}, {"x": 0.4, "y": 0.0, "z": 0.0}]

    raisons = essai.verdict(gardes, None, positions)["raisons"]

    assert [(r["texte"], r["objets"]) for r in raisons] == [
        ("Caisse flotte à 3,0 cm au-dessus du sol", [2]),
        ("Amphore et Caisse se chevauchent de 20,0 cm", [1, 2]),
        ("Proportions réalistes : amphore 0,90 m, caisse 0,90 m, personnage 1,75 m", []),
        ("Assez léger : 200 triangles pour 2 objets, chacun dans son budget", []),
    ]


def test_revoir_cet_objet_ouvre_la_validation_sur_lui_meme_repris(client, conn, atelier):
    """« Revoir cet objet » ouvre la Validation sur l'objet touché ; un objet repris d'un autre projet se revoit dans la
    Validation du projet qui l'a fait, comme au Jeu."""
    origine, oid, _ = _projet(client, conn, atelier)
    assert _decider(client, origine, oid, "garder").status_code == 200
    lid = client.post("/api/lots", json={"besoin": "Un camp.", "nom": "Camp 2"}).json()["id"]
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, reutilise_asset_id) "
        "VALUES (?, 'Amphore', 'amphore', 'garde', 'reutilise', 'ROM_PROP_Amphore_A')",
        (lid,),
    )
    repris = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    conn.commit()

    ici = client.get(f"/api/lots/{origine}/essai").json()["objets"]
    assert [o["revoir"] for o in ici] == [f"/projets/{origine}/validation?objet={oid}"]
    ailleurs = client.get(f"/api/lots/{lid}/essai").json()["objets"]
    assert [(o["id"], o["marque"], o["revoir"]) for o in ailleurs] == [
        (repris, lots_svc.DEJA_BIBLIOTHEQUE, f"/projets/{origine}/validation?objet={oid}")
    ]


def test_voir_et_accepter_l_essai_ne_coute_rien(client, conn, atelier):
    """Accepter l'essai ne coûte rien : la seule tâche lancée prépare le pack (gratuite), une fois."""
    lid, oid, _ = _projet(client, conn, atelier)
    assert _decider(client, lid, oid, "garder").status_code == 200
    couts = _compte(conn, "couts")

    assert client.get(f"/api/lots/{lid}/essai").status_code == 200
    assert client.post(f"/api/lots/{lid}/essai/accepter").status_code == 200
    assert client.post(f"/api/lots/{lid}/essai/accepter").status_code == 200

    assert _compte(conn, "couts") == couts
    taches = conn.execute("SELECT type, file FROM taches").fetchall()
    assert taches == [{"type": "preparer_pack", "file": "api"}]
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] == "Étape 6 sur 6 · Jeu"


def test_un_controle_absent_n_est_pas_une_mesure(client, conn, atelier):
    """Sans les contrôles « Dimensions » et « Polycount » dans le rapport de l'objet, le verdict ne dit ni
    « Proportions réalistes » ni « Assez léger » : rien ne les a mesurés."""
    lid, oid, _ = _projet(client, conn, atelier, controles=[])
    assert _decider(client, lid, oid, "garder").status_code == 200

    raisons = [
        r["texte"] for r in client.get(f"/api/lots/{lid}/essai").json()["verdict"]["raisons"]
    ]

    assert raisons == [
        "Même palette : terre cuite, tirée du style Rome antique stylisée",
        "Rien ne flotte et rien ne se chevauche",
    ]


def test_un_objet_recoche_apres_l_essai_fait_repasser_par_l_essai(client, conn, atelier):
    """Projet au Jeu ; on recoche à l'écran Objets un objet retiré, puis on le fabrique et on le garde : le projet
    revient à l'Essai, pas au Jeu (l'essai accepté valait pour les objets gardés d'alors).
    """
    lid, oid, _ = _projet(client, conn, atelier)
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, generateur, retire) "
        "VALUES (?, 'Caisse', 'caisse', 'brief', 'ia', 'meshy', 1)",
        (lid,),
    )
    caisse = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    conn.commit()
    assert _decider(client, lid, oid, "garder").status_code == 200
    assert client.post(f"/api/lots/{lid}/essai/accepter").status_code == 200
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] == "Étape 6 sur 6 · Jeu"

    # Recocher un objet retiré d'un projet dont l'essai est accepté se confirme d'abord : sans le oui, rien ne change.
    r = client.patch(f"/api/lots/{lid}/objets/{caisse}", json={"retenu": True})
    assert r.status_code == 409
    assert r.json()["erreur"].endswith("L'essai accepté sera à refaire.")
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] == "Étape 6 sur 6 · Jeu"
    assert (
        client.patch(
            f"/api/lots/{lid}/objets/{caisse}", json={"retenu": True, "confirme": True}
        ).status_code
        == 200
    )
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] != "Étape 6 sur 6 · Jeu"
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] != "Étape 6 sur 6 · Jeu"

    conn.execute("UPDATE objets SET etape = 'garde' WHERE id = ?", (caisse,))
    conn.commit()
    lots_svc.synchroniser_etat(conn, lid)
    conn.commit()
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] == "Étape 5 sur 6 · Essai"


def test_decocher_un_objet_garde_d_un_projet_au_jeu_demande_d_abord(client, conn, atelier):
    """Deux objets gardés ; on décoche l'un d'eux à l'écran Objets : lancé, il sort du projet, et la case le demande
    d'abord en disant ce qui est perdu, accordé à son nom (« Rien n'est dépensé pour elle ; tu peux la remettre ») ;
    au Jeu, la question dit aussi que l'essai accepté sera à refaire. Sans le oui, rien ne change.
    """
    lid, oid, _ = _projet(client, conn, atelier)
    _depenser(conn, lid, oid)  # ses images (12 crédits) et son objet 3D (30)
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, generateur, genre_nom) "
        "VALUES (?, 'Caisse', 'caisse', 'garde', 'ia', 'meshy', 'f')",
        (lid,),
    )
    conn.commit()
    ligne = f"/api/lots/{lid}/objets/{oid}"
    amphore = (
        "Retirer « Amphore » du projet ? 42 crédits dépensés pour lui ne reviennent pas ; tu peux le remettre sans "
        "rien payer."
    )
    caisse = "Retirer « Caisse » du projet ? Rien n'est dépensé pour elle ; tu peux la remettre sans rien payer."

    def lignes() -> dict:
        objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
        return {o["nom"]: o for o in objets}

    def etape() -> str:
        return client.get(f"/api/lots/{lid}").json()["libelle_etape"]

    # Lancés, les deux objets se décochent après une question qui dit ce qui est perdu.
    assert {n: o["confirmation_retrait"] for n, o in lignes().items()} == {
        "Amphore": amphore,
        "Caisse": caisse,
    }
    assert _decider(client, lid, oid, "garder").status_code == 200
    assert client.post(f"/api/lots/{lid}/essai/accepter").status_code == 200
    assert etape() == "Étape 6 sur 6 · Jeu"

    # Au Jeu, la question de chaque ligne dit aussi que l'essai accepté sera à refaire.
    question = f"{amphore} L'essai accepté sera à refaire."
    assert {n: o["confirmation_retrait"] for n, o in lignes().items()} == {
        "Amphore": question,
        "Caisse": f"{caisse} L'essai accepté sera à refaire.",
    }
    # Décoché sans le oui : refusé avec la question, et rien ne change.
    for corps in ({"retenu": False}, {"retenu": False, "confirme": False}):
        r = client.patch(ligne, json=corps)
        assert r.status_code == 409 and r.json()["erreur"] == question
    assert lignes()["Amphore"]["retire"] is False
    assert etape() == "Étape 6 sur 6 · Jeu"
    # Avec le oui : il sort du projet, et l'essai accepté est à refaire.
    r = client.patch(ligne, json={"retenu": False, "confirme": True})
    assert r.status_code == 200
    assert lignes()["Amphore"]["retire"] is True
    assert etape() == "Étape 5 sur 6 · Essai"
    # L'essai n'est plus accepté : la question de la caisse ne le dit plus, et elle se décoche encore après son oui.
    assert lignes()["Caisse"]["confirmation_retrait"] == caisse
    caisse_id = lignes()["Caisse"]["id"]
    assert (
        client.patch(f"/api/lots/{lid}/objets/{caisse_id}", json={"retenu": False}).status_code
        == 409
    )
    r = client.patch(
        f"/api/lots/{lid}/objets/{caisse_id}", json={"retenu": False, "confirme": True}
    )
    assert r.status_code == 200


def _raisons(client, lid):
    return [r["texte"] for r in client.get(f"/api/lots/{lid}/essai").json()["verdict"]["raisons"]]


def test_la_vraie_amphore_de_la_maquette_est_dans_la_palette_du_style(client, conn, atelier):
    """L'amphore de la maquette (couleur de base linéaire, vue #B5582E) : « terre cuite », la couleur du style."""
    lid, oid, _ = _projet(client, conn, atelier)
    assert _decider(client, lid, oid, "garder").status_code == 200

    assert "Même palette : terre cuite, tirée du style Rome antique stylisée" in _raisons(
        client, lid
    )


def test_un_style_sans_tolerances_de_couleur_ne_fait_pas_verifier_les_couleurs(
    client, conn, atelier
):
    yaml = atelier.styles / "rome-stylise-v0" / "style.yaml"
    yaml.write_text(
        "".join(
            ligne
            for ligne in yaml.read_text(encoding="utf-8").splitlines(keepends=True)
            if not ligne.lstrip().startswith(("palette_delta_e", "palette_hors_pct"))
        ),
        encoding="utf-8",
    )
    lid, oid, _ = _projet(client, conn, atelier)
    assert _decider(client, lid, oid, "garder").status_code == 200

    raisons = _raisons(client, lid)
    assert not [r for r in raisons if "palette" in r]
    assert "Rien ne flotte et rien ne se chevauche" in raisons
