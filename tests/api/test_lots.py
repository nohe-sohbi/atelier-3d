"""Lots (B1) : création, liste par groupe, étape calculée, en-tête, duplication, validation du brief."""

import pytest

from api import db
from api.adapters.claude.simule import ClaudeSimule
from api.adapters.meshy.simule import MeshySimule
from api.services import brief, taches
from api.services import lots as lots_svc
from tests.api.test_styles import PALETTE


def _creer(client, **corps):
    r = client.post("/api/lots", json=corps)
    assert r.status_code == 201, r.text
    return r.json()


def _objet(conn, lot_id, nom, etape="brief", voie="ia", retire=0, **extra):
    champs = {
        "lot_id": lot_id,
        "nom": nom,
        "type_objet": nom.lower(),
        "etape": etape,
        "voie": voie,
        "retire": retire,
        **extra,
    }
    cols = ", ".join(champs)
    conn.execute(
        f"INSERT INTO objets({cols}) VALUES ({', '.join('?' for _ in champs)})",
        tuple(champs.values()),
    )
    conn.commit()
    return conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]


def test_liste_vide(client):
    assert client.get("/api/lots").json() == {
        "compteurs": {
            "tous": 0,
            "en_cours": 0,
            "termines": 0,
            "brouillons": 0,
            "archives": 0,
            "a_toi": 0,
        },
        "lots": [],
    }
    assert client.get("/api/lots/42").status_code == 404
    assert client.get("/api/lots?groupe=inconnu").status_code == 422


def test_nouveau_lot_vide_au_brief(client, atelier):
    lot = _creer(client)
    assert lot["nom"] == "" and lot["etape_courante"] == 1 and lot["etat"] == "brouillon"
    assert lot["style"]["code"] == "rome-stylise-v0"  # le seul style validé : pris par défaut
    assert (
        lot["statut"] == "Brouillon"
        and lot["detail"] == "aucun objet pour l'instant"
        and lot["lien"] == f"/projets/{lot['id']}/objets"
    )
    assert lot["libelle_etape"] == "Étape 1 sur 6 · Objets"
    assert [e["libelle"] for e in lot["etapes"]] == [
        "Objets",
        "Look",
        "Fabrication",
        "Validation",
        "Essai",
        "Jeu",
    ]
    assert [e["cle"] for e in lot["etapes"]] == [
        "brief",
        "references",
        "generation",
        "revue",
        "essai",
        "jeu",
    ]
    assert [e["atteinte"] for e in lot["etapes"]] == [
        True,
        False,
        False,
        False,
        False,
        False,
    ]
    assert [e["faite"] for e in lot["etapes"]] == [False] * 6
    # Sans liste, l'en-tête ne compte pas « 0 objet ».
    assert lot["ligne_etat"].startswith("créé le ") and "objet" not in lot["ligne_etat"]
    assert (atelier.lots / str(lot["id"])).is_dir()
    liste = client.get("/api/lots").json()
    assert liste["compteurs"] == {
        "tous": 1,
        "en_cours": 0,
        "termines": 0,
        "brouillons": 1,
        "archives": 0,
        "a_toi": 0,
    }
    assert liste["lots"][0]["nb_objets"] == 0 and liste["lots"][0]["action"] == "Reprendre"
    assert client.get("/api/lots?groupe=en_cours").json()["lots"] == []
    assert len(client.get("/api/lots?groupe=brouillons").json()["lots"]) == 1


def test_modifier_le_lot(client):
    lot = _creer(client, nom="  Camp ", theme="Rome antique", besoin="Des armes.")
    assert lot["nom"] == "Camp"
    r = client.patch(
        f"/api/lots/{lot['id']}",
        json={"nom": "Camp de légionnaires", "besoin": "Armes et mobilier."},
    )
    assert (
        r.status_code == 200
        and r.json()["nom"] == "Camp de légionnaires"
        and r.json()["besoin"] == "Armes et mobilier."
    )
    assert client.patch(f"/api/lots/{lot['id']}", json={"style_id": 999}).status_code == 422
    assert client.patch("/api/lots/999", json={"nom": "x"}).status_code == 404
    # La recherche globale voit le lot
    assert (
        client.get("/api/recherche?q=légion").json()["resultats"][0]["lien"]
        == f"/projets/{lot['id']}"
    )


def test_la_demande_et_le_style_ne_changent_plus_une_fois_la_liste_validee(client, conn):
    style = conn.execute("SELECT id FROM styles ORDER BY id LIMIT 1").fetchone()["id"]
    r = client.post(
        "/api/styles", json={"nom": "Médiéval", "palette": PALETTE, "budgets_depuis": style}
    )
    assert r.status_code == 201, r.text
    autre = r.json()["id"]
    # Avant la validation, comme avant : la demande et le style changent.
    avant = _creer(client, nom="Forge", besoin="Une enclume.")["id"]
    r = client.patch(
        f"/api/lots/{avant}", json={"besoin": "Une enclume et un soufflet.", "style_id": autre}
    )
    assert r.status_code == 200 and r.json()["besoin"] == "Une enclume et un soufflet."
    assert r.json()["style"]["id"] == autre

    lid = _creer(client, nom="Camp", besoin="Des armes.")["id"]
    _objet(conn, lid, "Amphore", voie="ia")
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200

    demande = "La liste est validée : la demande ne change plus"
    r = client.patch(f"/api/lots/{lid}", json={"besoin": "Des tentes."})
    assert r.status_code == 409
    assert r.json() == {"erreur": demande, "champs": {"besoin": demande}, "detail": None}
    r = client.patch(f"/api/lots/{lid}", json={"style_id": autre})
    assert r.status_code == 409
    assert r.json()["champs"] == {"style_id": "La liste est validée : le style ne change plus"}
    r = client.patch(
        f"/api/lots/{lid}", json={"nom": "Camp romain", "besoin": "Des tentes.", "style_id": autre}
    )
    assert r.status_code == 409 and set(r.json()["champs"]) == {"besoin", "style_id"}
    assert r.json()["erreur"] == "La liste est validée : sa demande et son style ne changent plus"
    tete = client.get(f"/api/lots/{lid}").json()
    assert (tete["nom"], tete["besoin"], tete["style"]["id"]) == ("Camp", "Des armes.", style)

    # Le nom change toujours ; la demande et le style renvoyés tels quels ne changent rien : ils passent.
    r = client.patch(
        f"/api/lots/{lid}", json={"nom": "Camp romain", "besoin": " Des armes. ", "style_id": style}
    )
    assert r.status_code == 200 and r.json()["nom"] == "Camp romain"


REPROPOSER = "La liste est validée : elle ne se repropose plus"


def _propositions(conn, lot_id: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) AS n FROM taches WHERE lot_id = ? AND type = 'proposer_liste'", (lot_id,)
    ).fetchone()["n"]


def test_la_liste_validee_ne_se_repropose_plus(client, conn):
    lid = _creer(client, nom="Camp", besoin="Des armes.")["id"]
    for nom in ("Amphore", "Tente"):
        _objet(conn, lid, nom, voie="ia")
    assert client.get(f"/api/lots/{lid}").json()["liste_validee"] is False
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    assert client.get(f"/api/lots/{lid}").json()["liste_validee"] is True
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]

    # « Reproposer la liste » : refusé, en une phrase ; rien n'est demandé à Claude, la liste ne bouge pas.
    r = client.post(f"/api/lots/{lid}/proposition")
    assert r.status_code == 409 and r.json() == {"erreur": REPROPOSER, "detail": None}
    assert _propositions(conn, lid) == 0
    assert client.get(f"/api/lots/{lid}/objets").json()["objets"] == objets
    # Après la tentative, la demande reste figée.
    r = client.patch(f"/api/lots/{lid}", json={"besoin": "Des tentes."})
    assert r.status_code == 409 and list(r.json()["champs"]) == ["besoin"]

    # Ses objets décochés depuis, l'étape du projet revient aux Objets : la liste, elle, reste validée.
    for o in objets:
        r = client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"retenu": False})
        assert r.status_code == 200, r.text
    tete = client.get(f"/api/lots/{lid}").json()
    assert tete["etape_courante"] == 1 and tete["liste_validee"] is True
    assert client.post(f"/api/lots/{lid}/proposition").status_code == 409
    assert client.patch(f"/api/lots/{lid}", json={"besoin": "Des tentes."}).status_code == 409
    assert (
        client.get(f"/api/lots/{lid}").json()["besoin"] == "Des armes."
        and _propositions(conn, lid) == 0
    )


class _ClaudeQuiCompte(ClaudeSimule):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.appels = 0

    def completer_json(self, *a, **k):
        self.appels += 1
        return super().completer_json(*a, **k)


def test_une_liste_demandee_avant_la_validation_ne_la_remplace_pas_apres(client, conn, cfg):
    lid = _creer(client, nom="Camp", besoin="Des armes.")["id"]
    _objet(conn, lid, "Amphore", voie="ia")
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    claude = _ClaudeQuiCompte(cfg)
    with pytest.raises(taches.TacheDefinitive, match=REPROPOSER):
        brief.executer_proposition(conn, claude, {"lot_id": lid}, cfg=cfg)
    assert claude.appels == 0
    assert client.get(f"/api/lots/{lid}/objets").json()["objets"] == objets


def test_etape_calculee_depuis_l_objet_le_moins_avance(client, conn):
    lot = _creer(client, nom="L")
    lid = lot["id"]
    a = _objet(conn, lid, "Scutum", etape="references", voie="code")
    _objet(conn, lid, "Amphore", etape="generation", voie="ia")
    _objet(conn, lid, "Tente", etape="garde", voie="reutilise")  # réutilisé : ne compte pas
    _objet(conn, lid, "Oublié", etape="brief", voie="ia", retire=1)  # retiré : ne compte pas
    lots_svc.synchroniser_etat(conn, lid)
    e = client.get(f"/api/lots/{lid}?etape=references").json()
    assert (
        e["etape_courante"] == 2
        and e["statut"] == "1 look à choisir"
        and e["detail"] == "1 look choisi"
        and e["ton"] == "warn"
        and e["actions"] == [{"texte": "Choisir", "vers": f"/projets/{lid}/look"}]
    )
    # Les objets sans look à choisir se disent en clair, seulement s'il y en a.
    assert (
        e["ligne_etat"] == "3 objets · 1 look choisi · 1 objet réutilisé n'a pas de look à choisir"
    )
    conn.execute("UPDATE objets SET retire = 1 WHERE voie = 'reutilise' AND lot_id = ?", (lid,))
    assert client.get(f"/api/lots/{lid}?etape=references").json()["ligne_etat"] == (
        "2 objets · 1 look choisi"
    )
    conn.execute("UPDATE objets SET retire = 0 WHERE voie = 'reutilise' AND lot_id = ?", (lid,))
    assert [x["atteinte"] for x in e["etapes"]] == [
        True,
        True,
        False,
        False,
        False,
        False,
    ] and e[
        "etapes"
    ][0]["faite"] is True
    assert client.get("/api/lots?groupe=en_cours").json()["compteurs"]["en_cours"] == 1

    conn.execute("UPDATE objets SET etape = 'rendus' WHERE id = ?", (a,))
    conn.commit()
    e = client.get(f"/api/lots/{lid}").json()
    assert (
        e["etape_courante"] == 3
        and e["statut"] == "En fabrication"
        and e["detail"] == "0 sur 2 fabriqués"
    )

    # Un seul objet est prêt : la Validation s'ouvre, l'étape du projet reste celle de l'objet le moins avancé.
    conn.execute("UPDATE objets SET etape = 'revue' WHERE id = ?", (a,))
    conn.commit()
    e = client.get(f"/api/lots/{lid}").json()
    assert e["etape_courante"] == 3 and [x["atteinte"] for x in e["etapes"]] == [
        True,
        True,
        True,
        True,
        False,
        False,
    ]
    # Un objet à valider passe avant celui qui se fabrique encore : la ligne le dit, avec « Valider ».
    assert (
        e["statut"] == "1 objet à valider"
        and e["detail"] == "1 sur 2 fabriqués"
        and e["actions"] == [{"texte": "Valider", "vers": f"/projets/{lid}/validation"}]
    )

    conn.execute(
        "UPDATE objets SET etape = 'revue' WHERE lot_id = ? AND voie != 'reutilise' AND retire = 0",
        (lid,),
    )
    conn.commit()
    e = client.get(f"/api/lots/{lid}?etape=revue").json()
    assert (
        e["etape_courante"] == 4
        and e["statut"] == "2 objets à valider"
        and e["detail"] == "2 sur 2 fabriqués"
        and e["action"] == "Valider"
    )
    assert e["ligne_etat"] == "3 objets · 0 gardé · 2 à décider · 1 réutilisé"

    conn.execute("UPDATE objets SET etape = 'garde' WHERE id = ?", (a,))
    conn.execute(
        "UPDATE objets SET etape = 'rejete' WHERE lot_id = ? AND etape = 'revue'",
        (lid,),
    )
    conn.commit()
    lots_svc.synchroniser_etat(conn, lid)
    # Tous les objets sont décidés : le projet passe à l'Essai, il n'est pas encore terminé.
    e = client.get(f"/api/lots/{lid}").json()
    assert (
        e["etape_courante"] == 5
        and e["statut"] == "Essai"
        and e["lien"] == f"/projets/{lid}/essai"
        and e["action"] == "Essayer"
    )
    assert e["libelle_etape"] == "Étape 5 sur 6 · Essai" and e["etat"] == "en_cours"
    assert [x["faite"] for x in e["etapes"]] == [True, True, True, True, False, False]
    assert [x["atteinte"] for x in e["etapes"]] == [True, True, True, True, True, False]
    assert client.get("/api/lots?groupe=termines").json()["compteurs"]["termines"] == 0

    # L'essai accepté : le Jeu. Le pack récupéré : Terminé.
    conn.execute("UPDATE lots SET essai_fait = 1 WHERE id = ?", (lid,))
    conn.commit()
    e = client.get(f"/api/lots/{lid}?etape=jeu").json()
    assert (
        e["etape_courante"] == 6
        and e["statut"] == "Pack à télécharger"
        and e["actions"] == [{"texte": "Récupérer", "vers": f"/projets/{lid}/jeu"}]
    )
    assert e["ligne_etat"] == "3 objets · 1 gardé · 1 jeté"

    conn.execute("UPDATE lots SET jeu_fait = 1 WHERE id = ?", (lid,))
    conn.commit()
    lots_svc.synchroniser_etat(conn, lid)
    e = client.get(f"/api/lots/{lid}").json()
    assert (
        e["etape_courante"] == 7
        and e["statut"] == "Terminé"
        and e["detail"] == "pack téléchargé"
        and e["etat"] == "termine"
    )
    # Sans téléchargement noté (le pack se télécharge dans tests/api/test_pack.py), la ligne mène à l'écran Jeu.
    assert (
        e["libelle_etape"] == "Terminé"
        and e["lien"] == f"/projets/{lid}/jeu"
        and e["action"] == "Voir le pack"
    )
    assert all(x["atteinte"] and x["faite"] for x in e["etapes"])
    assert client.get("/api/lots?groupe=termines").json()["compteurs"] == {
        "tous": 1,
        "en_cours": 0,
        "termines": 1,
        "brouillons": 0,
        "archives": 0,
        "a_toi": 0,
    }


def test_dupliquer_copie_le_brief_et_les_choix_sans_taches(client, conn):
    lot = _creer(client, nom="Camp", theme="Rome", besoin="Armes.")
    lid = lot["id"]
    _objet(
        conn,
        lid,
        "Scutum",
        etape="revue",
        voie="code",
        generateur="scutum",
        description="Bouclier",
    )
    _objet(conn, lid, "Amphore", etape="generation", voie="ia", retire=1)
    oid = _objet(
        conn,
        lid,
        "Ratelier",
        etape="brief",
        voie="ia",
        voie_forcee=1,
        raison_voie="Voie choisie à la main",
    )
    conn.execute(
        "INSERT INTO pieces(objet_id, ordre, nom, nature, voie, etape) VALUES (?, 1, 'Pied', 'geometrique', 'code', 'brief')",
        (oid,),
    )
    conn.execute(
        "INSERT INTO taches(type, file, etat, lot_id, cree_le) VALUES ('x', 'api', 'terminee', ?, 'x')",
        (lid,),
    )
    conn.commit()
    r = client.post(f"/api/lots/{lid}/dupliquer")
    assert r.status_code == 201, r.text
    copie = r.json()
    assert (
        copie["nom"] == "Camp (copie)"
        and copie["duplique_de_id"] == lid
        and copie["etape_courante"] == 1
    )
    objets = client.get(f"/api/lots/{copie['id']}/objets").json()["objets"]
    assert [o["nom"] for o in objets] == ["Scutum", "Amphore", "Ratelier"]
    assert all(o["etape"] == "brief" for o in objets)  # les choix sont copiés, pas l'avancement
    assert (
        objets[1]["retire"] is True
        and objets[2]["voie_forcee"] is True
        and objets[2]["raison_voie"] == "Voie choisie à la main"
    )
    # Ses pièces sont copiées ; fait par IA, il ne s'en dit plus rien sur sa ligne.
    pieces = conn.execute(
        "SELECT nom FROM pieces WHERE objet_id = ?", (objets[2]["id"],)
    ).fetchall()
    assert objets[0]["generateur"] == "scutum" and [p["nom"] for p in pieces] == ["Pied"]
    assert objets[2]["pieces"] == []
    assert (
        conn.execute(
            "SELECT COUNT(*) AS n FROM taches WHERE lot_id = ?", (copie["id"],)
        ).fetchone()["n"]
        == 0
    )
    assert client.get("/api/lots").json()["compteurs"]["tous"] == 2


def test_valider_le_brief(client, conn):
    lot = _creer(client, nom="Camp")
    lid = lot["id"]
    r = client.post(f"/api/lots/{lid}/valider-brief")
    assert r.status_code == 409 and "aucun objet retenu" in r.json()["erreur"]
    a = _objet(conn, lid, "Scutum", voie="code", generateur="scutum")
    b = _objet(conn, lid, "Amphore", voie="ia")
    c = _objet(conn, lid, "Ratelier", voie="a_creer")
    d = _objet(conn, lid, "Legionnaire", voie="hors_perimetre")
    e = _objet(conn, lid, "Tente", voie="reutilise", reutilise_asset_id="ROM_PROP_Tente_A")
    f = _objet(conn, lid, "Colonne", voie="mixte", retire=1)
    r = client.post(f"/api/lots/{lid}/valider-brief")
    assert (
        r.status_code == 409
        and "Ratelier" in r.json()["erreur"]
        and "Claude Code" in r.json()["erreur"]
    )

    client.patch(f"/api/lots/{lid}/objets/{c}", json={"voie": "ia"})
    objets = client.get(f"/api/lots/{lid}/objets").json()
    assert objets["resume"] == {
        "retenus": 5,
        "a_fabriquer": 3,
        "cc0": 0,
        "reutilises": 1,
        "hors_perimetre": 1,
        "a_creer": 0,
        "credits_estimes": 2 * 42,
        "credits_par_objet_ia": 42,
    }
    r = client.post(f"/api/lots/{lid}/valider-brief")
    assert r.status_code == 200, r.text
    tete = r.json()
    assert (
        tete["etape_courante"] == 2 and tete["etat"] == "en_cours" and tete["credits_prevus"] == 84
    )
    etapes = {
        o["id"]: (o["etape"], o["retire"])
        for o in client.get(f"/api/lots/{lid}/objets").json()["objets"]
    }
    assert (
        etapes[a] == ("references", False)
        and etapes[b] == ("references", False)
        and etapes[c] == ("references", False)
    )
    assert etapes[d] == ("brief", True)  # hors périmètre : retiré, rien à fabriquer
    assert etapes[e] == ("garde", False)  # réutilisé : déjà fait
    assert etapes[f] == ("brief", True)
    assert conn.execute(
        "SELECT type FROM evenements WHERE type = 'brief_valide' AND lot_id = ?", (lid,)
    ).fetchone()
    assert client.get("/api/menu").json()["badges"]["lots"] == 1


def test_cocher_decocher_et_choisir_la_voie(client, conn):
    lot = _creer(client, nom="Camp")
    lid = lot["id"]
    oid = _objet(conn, lid, "Ratelier", voie="a_creer")
    r = client.patch(f"/api/lots/{lid}/objets/{oid}", json={"retenu": False})
    assert (
        r.status_code == 200
        and r.json()["objets"][0]["retire"] is True
        and r.json()["resume"]["retenus"] == 0
    )
    r = client.patch(f"/api/lots/{lid}/objets/{oid}", json={"retenu": True, "voie": "ia"})
    o = r.json()["objets"][0]
    assert (
        o["retire"] is False
        and o["voie"] == "ia"
        and o["voie_forcee"] is True
        and o["generateur"] == "meshy"
    )
    assert r.json()["resume"]["credits_estimes"] == 42
    assert client.patch(f"/api/lots/{lid}/objets/{oid}", json={"voie": "cc0"}).status_code == 422
    assert client.patch(f"/api/lots/{lid}/objets/999", json={"retenu": True}).status_code == 404


def test_appliquer_une_nouvelle_version_du_style_estimation_seulement(client, conn, monkeypatch):
    lot = _creer(client, nom="Camp")
    lid = lot["id"]
    assert client.get(f"/api/lots/{lid}").json()["style_plus_recent"] is None
    _objet(conn, lid, "Scutum", etape="revue", voie="code")
    _objet(conn, lid, "Amphore", etape="revue", voie="ia")
    _objet(conn, lid, "Brasero", etape="garde", voie="mixte")
    _objet(conn, lid, "Nouveau", etape="brief", voie="ia")  # pas encore fabriqué : rien à refaire
    v1 = client.post(f"/api/styles/{lot['style']['id']}/versions", json={"note": "v1"}).json()
    assert client.get(f"/api/lots/{lid}").json()["style_plus_recent"] == {
        "id": v1["id"],
        "code": "rome-stylise-v1",
        "nom": "Rome antique stylisée",
        "version": 1,
        "libelle": "Rome antique stylisée · v2",
    }
    r = client.get(f"/api/lots/{lid}/appliquer-style?style_id={v1['id']}")
    assert r.status_code == 200
    # Chaque objet fait par IA repasse par le Look et par Meshy : ses looks (12 crédits) et son objet (30).
    assert r.json() == {
        "objets_code": ["Scutum"],
        "objets_ia": ["Amphore", "Brasero"],
        "credits": 84,
        "lancement_possible": False,
        # Elle chiffre, sans promettre une « étape du plan ».
        "raison": "L'app ne sait pas encore appliquer une nouvelle version du style à un projet",
    }
    # Le prix vient du tarif de l'adaptateur Meshy, jamais d'un nombre écrit dans l'app.
    monkeypatch.setattr(MeshySimule, "credits_image", 2)
    monkeypatch.setattr(MeshySimule, "credits_3d", 20)
    r = client.get(f"/api/lots/{lid}/appliquer-style?style_id={v1['id']}")
    assert r.json()["credits"] == 2 * (4 * 2 + 20)
    assert client.get(f"/api/lots/{lid}/appliquer-style?style_id=999").status_code == 422
    assert client.get(f"/api/lots/{lid}/appliquer-style").status_code == 422


def test_les_totaux_de_l_etape_objets_et_meshy_simule_suivent_le_tarif_de_l_adaptateur(
    client, conn, cfg, monkeypatch
):
    """Une seule règle pour le prix d'un objet fait par IA : le tarif de l'adaptateur Meshy, partout, jamais un nombre
    écrit dans l'app. Le tarif changé (2 crédits l'image, 20 l'objet 3D), l'étape Objets compte 28 crédits par objet
    fait par IA ou mixte, la prévision du projet validé aussi, et Meshy simulé fait payer ce tarif.
    """
    from api.adapters import get_meshy

    monkeypatch.setattr(MeshySimule, "credits_image", 2)
    monkeypatch.setattr(MeshySimule, "credits_3d", 20)
    lid = _creer(client, nom="Tarif")["id"]
    _objet(conn, lid, "Scutum", voie="code", generateur="scutum")
    _objet(conn, lid, "Amphore", voie="ia")
    _objet(conn, lid, "Caisse", voie="ia")
    resume = client.get(f"/api/lots/{lid}/objets").json()["resume"]
    assert (resume["credits_estimes"], resume["credits_par_objet_ia"]) == (2 * 28, 28)
    r = client.post(f"/api/lots/{lid}/valider-brief")
    assert r.status_code == 200 and r.json()["credits_prevus"] == 2 * 28, r.text

    meshy = get_meshy(cfg)
    images = meshy.image_vers_image("une amphore", n=4)
    objet = meshy.image_vers_3d("amphore.png")
    for _ in range(3):
        consommes = (
            meshy.etat_tache(images)["consumed_credits"],
            meshy.etat_tache(objet)["consumed_credits"],
        )
    assert consommes == (4 * 2, 20)


# --- archiver un projet ---------------------------------------------------------------------------------------


def test_archiver_est_refuse_pendant_un_travail_du_projet_puis_range_le_projet(client, conn):
    lid = _creer(client, nom="Camp", besoin="Des amphores.")["id"]
    _objet(conn, lid, "Amphore", etape="rejete")
    with db.transaction(conn):
        tache = taches.inserer_tache(conn, "avis_ia", "api", {}, lot_id=lid)
    r = client.post(f"/api/lots/{lid}/archiver")
    assert r.status_code == 409 and "travail du projet" in r.json()["erreur"]
    assert client.get(f"/api/lots/{lid}").json()["statut"] != "Archivé"

    conn.execute("UPDATE taches SET etat = 'terminee' WHERE id = ?", (tache,))
    conn.commit()
    r = client.post(f"/api/lots/{lid}/archiver")
    assert r.status_code == 200
    ligne = r.json()
    assert (ligne["statut"], ligne["ton"], ligne["etat"]) == (
        "Archivé",
        "idle",
        "archive",
    )
    assert ligne["actions"] == [{"texte": "Désarchiver", "post": f"/api/lots/{lid}/desarchiver"}]
    assert client.get(f"/api/lots/{lid}").json()["statut"] == "Archivé"
    # Archiver de nouveau ne change rien.
    assert client.post(f"/api/lots/{lid}/archiver").json()["statut"] == "Archivé"
    assert client.post("/api/lots/999/archiver").status_code == 404

    r = client.post(f"/api/lots/{lid}/desarchiver")
    assert r.status_code == 200 and r.json()["statut"] != "Archivé"
    assert r.json()["etat"] != "archive"


def test_un_projet_qui_garde_un_objet_ne_s_archive_pas(client, conn):
    lid = _creer(client, nom="Camp", besoin="Des amphores.")["id"]
    _objet(conn, lid, "Amphore", etape="garde")
    _objet(conn, lid, "Lanterne", etape="rejete")
    avant = client.get(f"/api/lots/{lid}").json()
    r = client.post(f"/api/lots/{lid}/archiver")
    assert r.status_code == 409
    assert r.json()["erreur"] == (
        "ce projet garde 1 objet : pour l'instant, seul un projet sans objet gardé s'archive"
    )
    apres = client.get(f"/api/lots/{lid}").json()
    assert apres["statut"] == avant["statut"] != "Archivé"
    assert all(a["texte"] != "Archiver ce projet" for a in apres["actions"])


def test_le_nom_provisoire_est_le_debut_de_la_demande():
    n = lots_svc.nom_provisoire
    assert (
        n("Des contenants et un peu de décor pour un port romain.")
        == "Des contenants et un peu de décor pour…"
    )
    # Une demande courte tient en entier, sans son point final ni « … ».
    assert n("Des caisses.") == "Des caisses" and n("Tonneaux") == "Tonneaux"
    assert n("  Des amphores !  ") == "Des amphores"
    # La première ligne seulement ; un mot sans fin est coupé à la longueur.
    assert n("Une ligne\nune autre") == "Une ligne…"
    assert n("x" * 60) == "x" * lots_svc.NOM_PROVISOIRE_MAX + "…"
    assert n("") == "" and n(None) == ""
    for demande in ("Des tonneaux, des caisses et une lanterne pour un petit port de pêche",):
        nom = n(demande)
        assert len(nom) <= lots_svc.NOM_PROVISOIRE_MAX + 1
        assert demande.startswith(nom.removesuffix("…")) and nom.endswith("…")


def test_un_projet_sans_nom_porte_le_debut_de_sa_demande_puis_le_nom_propose(client, conn, cfg):
    from tests.api.test_fabrication_ia import _worker_tourne

    demande = "Des contenants et un peu de décor pour un port romain."
    lot = client.post("/api/lots", json={"besoin": demande, "nom": ""}).json()
    provisoire = "Des contenants et un peu de décor pour…"
    assert lot["nom"] == provisoire and not lot["nom_propose"]
    lid = lot["id"]
    assert client.post(f"/api/lots/{lid}/proposition").status_code == 202
    # En attendant Claude : l'en-tête, Projets et la liste des tâches le nomment par le début de la demande.
    assert client.get(f"/api/lots/{lid}").json()["nom"] == provisoire
    ligne = client.get("/api/lots").json()["lots"][0]
    assert ligne["nom"] == provisoire
    # Projets dit ce que l'app fait, pas « aucun objet pour l'instant ».
    assert (ligne["statut"], ligne["detail"]) == ("Brouillon", "Claude écrit ta liste…")
    tache = client.get("/api/worker/taches").json()["taches"][0]
    assert tache["contexte"]["libelle"] == provisoire
    attente = client.get(f"/api/lots/{lid}/objets").json()["proposition"]
    assert (attente["etat"], attente["texte"]) == (
        "en_attente",
        "Claude écrit ta liste…",
    )
    # Rien n'est écrit dans la base : le nom reste à prendre.
    assert db.une(conn, "SELECT nom FROM lots WHERE id = ?", (lid,))["nom"] == ""

    # Claude répond : le projet prend le nom qu'il propose, et l'étape Objets ne dit plus qu'il écrit.
    _worker_tourne(cfg)
    assert client.get("/api/lots").json()["lots"][0]["detail"] == "liste à valider"
    projet = client.get(f"/api/lots/{lid}").json()
    assert projet["nom"] == projet["nom_propose"] != provisoire
    assert client.get(f"/api/lots/{lid}/objets").json()["proposition"]["texte"] is None

    # Un nom donné à la main n'est jamais remplacé, ni par le début de la demande ni par Claude.
    autre = client.post("/api/lots", json={"besoin": demande, "nom": "Port de pêche"}).json()
    assert autre["nom"] == "Port de pêche"
    client.post(f"/api/lots/{autre['id']}/proposition")
    _worker_tourne(cfg)
    assert client.get(f"/api/lots/{autre['id']}").json()["nom"] == "Port de pêche"
    # Un projet sans nom ni demande n'a pas de nom : l'écran dit alors qu'il n'en a pas.
    assert client.post("/api/lots", json={}).json()["nom"] == ""


def test_un_objet_inconnu_se_dit_introuvable_dans_le_projet(client):
    # « Lot » est un mot retiré : retirer, remettre ou refaire autrement un objet inconnu le dit « dans le projet ».
    lid = client.post("/api/lots", json={"besoin": "Des caisses."}).json()["id"]
    attendu = f"objet 999 introuvable dans le projet {lid}"
    for chemin, corps in (
        ("retirer", {"confirme": True}),
        ("remettre", None),
        ("facon", {"voie": "ia", "confirme": True}),
    ):
        r = client.post(f"/api/lots/{lid}/objets/999/{chemin}", json=corps)
        assert r.status_code == 404, chemin
        assert r.json()["erreur"] == attendu, chemin


def _nom_de(longueur: int) -> str:
    """Un nom de `longueur` caractères, accents compris, sans espace au bout."""
    return ("Quai des pêcheurs à Ostie · entrepôt du sel · " * 4)[: longueur - 1] + "é"


def test_renommer_un_projet_120_caracteres_au_plus_jamais_vide(client):
    lot = _creer(client, nom="Camp", besoin="Des armes.")
    lid = lot["id"]
    for nom, phrase in ((_nom_de(121), "120 caractères au plus"), ("", "Donne un nom au projet")):
        r = client.patch(f"/api/lots/{lid}", json={"nom": nom})
        assert r.status_code == 422, r.text
        assert r.json()["champs"] == {"nom": phrase} and r.json()["erreur"] == phrase
    r = client.patch(f"/api/lots/{lid}", json={"nom": "   "})
    assert r.status_code == 422 and r.json()["champs"] == {"nom": "Donne un nom au projet"}
    # Refusé, le nom ne change pas ; la demande envoyée avec lui non plus.
    r = client.patch(f"/api/lots/{lid}", json={"nom": " ", "besoin": "Autre chose."})
    assert r.status_code == 422
    assert [client.get(f"/api/lots/{lid}").json()[k] for k in ("nom", "besoin")] == [
        "Camp",
        "Des armes.",
    ]
    # 120 caractères, accents compris : la limite compte des caractères, pas des octets.
    r = client.patch(f"/api/lots/{lid}", json={"nom": _nom_de(120)})
    assert r.status_code == 200 and r.json()["nom"] == _nom_de(120)
    # Les autres champs de l'étape Objets s'enregistrent sans le nom.
    assert client.patch(f"/api/lots/{lid}", json={"besoin": "Des boucliers."}).status_code == 200


def test_la_copie_d_un_projet_garde_un_nom_de_120_caracteres_au_plus(client):
    lot = _creer(client, nom=_nom_de(118), besoin="Des armes.")
    copie = client.post(f"/api/lots/{lot['id']}/dupliquer").json()
    assert len(copie["nom"]) <= lots_svc.NOM_MAX and copie["nom"].endswith(" (copie)")
    # Coupé entre deux mots, avant « (copie) ».
    assert _nom_de(118).startswith(copie["nom"].removesuffix(" (copie)"))
    assert client.get("/api/lots").json()["lots"][0]["nom"] == copie["nom"]


def test_une_cle_de_clic_trop_longue_est_refusee_jamais_coupee(client):
    """Une clé de clic de plus de 200 caractères est refusée sous son en-tête, jamais coupée : deux clics dont les
    clés partagent leurs 200 premiers caractères ne passent plus pour le même clic. Rien n'est copié.
    """
    lot = _creer(client, nom="Taverne", besoin="Des tonneaux.")
    debut = "k" * 200
    for fin in ("1", "2"):
        r = client.post(
            f"/api/lots/{lot['id']}/dupliquer", headers={"Idempotency-Key": debut + fin}
        )
        assert r.status_code == 422
        assert r.json()["champs"] == {"Idempotency-Key": "200 caractères au plus"}
        assert r.json()["erreur"] == "La clé du clic compte 200 caractères au plus"
    assert [x["nom"] for x in client.get("/api/lots").json()["lots"]] == ["Taverne"]
    # Une clé de 200 caractères tout juste vaut pour un clic : envoyé deux fois, une copie.
    a = client.post(f"/api/lots/{lot['id']}/dupliquer", headers={"Idempotency-Key": debut})
    b = client.post(f"/api/lots/{lot['id']}/dupliquer", headers={"Idempotency-Key": debut})
    assert (a.status_code, b.status_code) == (201, 201) and a.json()["id"] == b.json()["id"]


def test_une_copie_par_clic_et_les_noms_des_copies_suivent_les_copies(client, conn):
    lot = _creer(client, nom="Taverne", besoin="Des tonneaux.")
    lid = lot["id"]
    clic = {"Idempotency-Key": "clic-1"}
    # Le même clic, envoyé deux fois : une copie, rendue aux deux envois.
    a = client.post(f"/api/lots/{lid}/dupliquer", headers=clic)
    b = client.post(f"/api/lots/{lid}/dupliquer", headers=clic)
    assert (a.status_code, b.status_code) == (201, 201)
    assert a.json()["id"] == b.json()["id"] and a.json()["nom"] == "Taverne (copie)"
    # La clé d'un clic ne vaut que pour son projet : la même, sur un autre projet, en fait la copie.
    forge = _creer(client, nom="Forge", besoin="Des enclumes.")
    assert client.post(f"/api/lots/{forge['id']}/dupliquer", headers=clic).json()["nom"] == (
        "Forge (copie)"
    )
    # Sans clé (un écran d'avant), chaque envoi fait sa copie ; la suivante prend le numéro d'après.
    sans_cle = client.post(f"/api/lots/{lid}/dupliquer").json()
    assert sans_cle["nom"] == "Taverne (copie 2)"
    # La copie d'une copie suit la même suite.
    copie_de_copie = client.post(
        f"/api/lots/{a.json()['id']}/dupliquer", headers={"Idempotency-Key": "clic-2"}
    ).json()
    assert copie_de_copie["nom"] == "Taverne (copie 3)"
    # Une clé de plus de quelques minutes est oubliée : ce n'est plus un double clic.
    conn.execute("UPDATE gestes SET cree_le = '2026-01-01T00:00:00Z'")
    conn.commit()
    plus_tard = client.post(f"/api/lots/{lid}/dupliquer", headers=clic).json()
    assert plus_tard["id"] != a.json()["id"] and plus_tard["nom"] == "Taverne (copie 4)"
    # Un nom de 118 caractères : sa deuxième copie garde 120 caractères au plus, coupée avant son suffixe.
    long = _creer(client, nom=_nom_de(118), besoin="Des armes.")
    client.post(f"/api/lots/{long['id']}/dupliquer")
    deuxieme = client.post(f"/api/lots/{long['id']}/dupliquer").json()["nom"]
    assert len(deuxieme) <= lots_svc.NOM_MAX and deuxieme.endswith(" (copie 2)")
    assert _nom_de(118).startswith(deuxieme.removesuffix(" (copie 2)"))


def test_un_nom_trop_long_est_coupe_entre_deux_mots():
    c = lots_svc.couper_nom
    assert c("Port de pêche") == "Port de pêche" and c("  Port de pêche.  ") == "Port de pêche"
    assert c("Des tonneaux, des caisses", 15) == "Des tonneaux"
    assert c("x" * 130) == "x" * 120
    assert all(len(c(_nom_de(n))) <= 120 for n in (119, 120, 121, 200))
