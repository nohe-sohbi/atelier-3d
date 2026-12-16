"""Validation : l'objet fabriqué tel que l'écran le voit (verdict, fichiers), et les décisions garder, jeter, refaire, corriger."""

import json
import shutil

from api import chemins, db
from api.adapters.claude.simule import ClaudeSimule
from api.services import brief, couts, validation
from api.services import lots as lots_svc
from pipeline import validate
from tests.api.test_echecs import _objet_recu
from tests.api.test_fabrication_ia import _worker_tourne

AMPHORE = (
    chemins.racine() / "docs" / "maquette" / "modeles" / "amphore-lod0.glb"
)  # 0,35 × 0,35 × 0,90 m, posée au sol, centrée


def _controle(nom, ok=True, etat="", detail="", bloquant=True):
    return validate.Controle(
        nom=nom,
        mesure=None,
        seuil=None,
        bloquant=bloquant,
        ok=ok,
        detail=detail,
        etat=etat,
    )


def _projet(client, conn, atelier, *, voie="ia", etat_objet="revue", controles=None, glb=True):
    """Un projet avec un objet fabriqué : essai fini, asset en revue, fichiers sur le disque."""
    lot = client.post("/api/lots", json={"besoin": "Des amphores.", "nom": "Camp"}).json()
    lid = lot["id"]
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, generateur) VALUES (?, 'Amphore', 'amphore', ?, ?, ?)",
        (lid, etat_objet, voie, "amphore" if voie == "code" else "meshy"),
    )
    oid = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    dossier = f"{lid}/{oid}/essai-1"
    asset = atelier.lots / dossier / "asset"
    (asset / "rendus").mkdir(parents=True)
    if glb:
        shutil.copy(AMPHORE, asset / "ROM_PROP_Amphore_A.glb")
    (asset / "rendus" / "face.png").write_bytes(b"png")
    (asset / "rendus" / "planche.png").write_bytes(b"png")
    controles = (
        controles if controles is not None else [_controle(n) for n in validate.NOMS_CONTROLES[:8]]
    )
    validate.Rapport(id="ROM_PROP_Amphore_A", controles=controles, licence={"ok": True}).ecrire(
        asset / "rapport.json"
    )
    (asset / "meta.json").write_text(
        json.dumps(
            {
                "dimensions_m": [0.35, 0.35, 0.9],
                "tris_lod0": 3816,
                "tris_lod1": 1908,
                "tris_lod2": 954,
            }
        ),
        encoding="utf-8",
    )
    conn.execute(
        "INSERT INTO essais(objet_id, numero, generateur, etat, dossier, cout_credits) VALUES (?, 1, ?, 'pret', ?, 42)",
        (oid, "meshy" if voie == "ia" else "amphore", dossier),
    )
    essai_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    maintenant = db.maintenant()
    conn.execute(
        "INSERT INTO assets(id, lot_id, objet_id, nom, theme, voie, statut, cree_le, maj_le) VALUES "
        "('ROM_PROP_Amphore_A', ?, ?, 'Amphore', 'ROM', ?, 'revue', ?, ?)",
        (lid, oid, voie, maintenant, maintenant),
    )
    conn.commit()
    lots_svc.synchroniser_etat(conn, lid)
    return lid, oid, essai_id


def _decider(client, lid, oid, decision, **corps):
    return client.post(
        f"/api/lots/{lid}/objets/{oid}/decision", json={"decision": decision, **corps}
    )


def _depenser(conn, lid, oid, *, images_simulees=False, objet_simule=False) -> tuple[int, int]:
    """Ce que le projet a payé à Meshy pour l'objet, noté comme l'app le note : ses 4 images du Look (12 crédits),
    puis l'objet 3D (30 crédits). Renvoie les deux lignes de coût."""
    images = couts.enregistrer(
        conn,
        "meshy",
        "reference",
        simule=images_simulees,
        credits=12,
        lot_id=lid,
        detail={"objet_id": oid, "fichier": "s1-1.png"},
    )
    objet = couts.enregistrer(
        conn,
        "meshy",
        "generation_3d",
        simule=objet_simule,
        credits=30,
        lot_id=lid,
        detail={"objet_id": oid, "meshy": "commande-1"},
    )
    conn.commit()
    return images, objet


def test_la_vue_donne_le_verdict_les_fichiers_et_les_mesures_du_vrai_fichier(client, conn, atelier):
    lid, oid, essai = _projet(client, conn, atelier)
    _depenser(conn, lid, oid)
    v = client.get(f"/api/lots/{lid}/validation").json()
    assert (
        v["resume"]
        == {
            "total": 1,
            "a_valider": 1,
            "gardes": 0,
            "jetes": 0,
            "pas_prets": 0,
            "texte": "1 objet à valider",
        }
        and v["termine"] is False
        and v["fin"] is None
        and v["confirmation_retour"] is None
    )
    o = v["objets"][0]
    assert o["etat"] == "a_valider" and o["peut_corriger"] is True and o["peut_annuler"] is False
    assert o["credits_correction"] == 12  # 4 images à 3 crédits
    assert o["modele"] == f"/api/fichiers/essais/{essai}/modele.glb"
    assert [x["nom"] for x in o["vues"]] == ["face"] and o["planche"].endswith("/planche.png")
    assert o["source"] == "Fabrication n° 1 · par Meshy, d'après ton look"
    assert o["faits"] == {
        "dimensions_m": [0.35, 0.35, 0.9],
        "tris": {"lod0": 3816, "lod1": 1908, "lod2": 954},
        "credits": 42,  # ses 4 images et l'objet 3D
        "credits_simules": False,  # rien n'a été dépensé en simulé
        "nombre_essais": 1,
    }
    # 8 contrôles, dont « Dimensions » qui juge la ligne de taille sans en avoir une, puis les 3 mesures du
    # fichier : 10 lignes, toutes réussies, et le verdict dit le même compte, sans rien en plus.
    verifs = o["verifications"]
    textes = [x["texte"] for x in verifs["lignes"]]
    assert textes[-3:] == [
        "Taille : 0,35 × 0,35 × 0,90 m",
        "Posé au sol",
        "Centré sur son point d'ancrage",
    ]
    assert textes[0] == "Forme fermée, sans trou" and len(textes) == 10
    assert all(x["ok"] for x in verifs["lignes"])
    assert (verifs["compte"], verifs["reussies"], verifs["total"]) == (
        "10 réussies sur 10",
        10,
        10,
    )
    assert o["verdict"] == {"etat": "ok", "compte": "10 réussies sur 10", "raisons": []}
    assert o["decision_texte"] is None and o["motif"] is None
    # Pas d'avis tant qu'il n'est pas demandé ; sans les 5 vues, il ne se demande pas, et l'onglet dit pourquoi.
    assert o["avis"]["etat"] == "a_demander" and o["avis"]["bouton"] is None
    assert o["avis"]["erreur"].startswith("il manque des vues de l'objet : ")


def test_un_controle_en_alerte_rend_le_verdict_attentif_et_passe_en_premier(client, conn, atelier):
    controles = [
        _controle("Maillage fermé"),
        _controle("Normales", ok=False, bloquant=False, detail="12 faces inversées"),
        _controle("Polycount"),
        _controle("Critique IA", etat="non exécuté"),
    ]
    lid, _, _ = _projet(client, conn, atelier, controles=controles)
    o = client.get(f"/api/lots/{lid}/validation").json()["objets"][0]
    verdict = o["verdict"]
    assert verdict["etat"] == "attention"
    # Le défaut en mots de l'écran, le détail technique à part ; le verdict ne relève que les lignes en défaut.
    assert verdict["raisons"] == [
        {
            "texte": "Des surfaces sont à l'envers",
            "ok": False,
            "detail": "12 faces inversées",
        }
    ]
    # Maillage fermé, Normales, Polycount, puis taille, sol, ancrage : la Critique IA n'est jamais une ligne.
    assert verdict["compte"] == o["verifications"]["compte"] == "5 réussies sur 6"
    assert not any("IA" in x["texte"] for x in o["verifications"]["lignes"])


def test_un_fichier_illisible_ou_absent_est_dit_sans_casser_l_ecran(client, conn, atelier):
    lid, _, essai = _projet(client, conn, atelier, glb=False)
    o = client.get(f"/api/lots/{lid}/validation").json()["objets"][0]
    assert o["modele"] is None and o["verdict"]["etat"] == "attention"
    assert o["verdict"]["raisons"][0]["texte"] == "Le fichier 3D n'a pas pu être mesuré"
    assert client.get(f"/api/fichiers/essais/{essai}/modele.glb").status_code == 404


def test_le_fichier_3d_est_servi_avec_son_type(client, conn, atelier):
    _, _, essai = _projet(client, conn, atelier)
    r = client.get(f"/api/fichiers/essais/{essai}/modele.glb")
    assert (
        r.status_code == 200
        and r.headers["content-type"] == "model/gltf-binary"
        and r.content[:4] == b"glTF"
    )
    assert client.get("/api/fichiers/essais/999/modele.glb").status_code == 404


def test_garder_range_l_objet_dans_la_collection_du_projet_et_s_annule(client, conn, atelier):
    lid, oid, _ = _projet(client, conn, atelier)
    r = _decider(client, lid, oid, "garder")
    assert r.status_code == 200 and r.json()["etat"] == "garde" and r.json()["peut_annuler"] is True
    assert r.json()["decision_texte"] == "Gardé" and r.json()["motif"] is None
    assert (
        conn.execute("SELECT statut FROM assets WHERE id = 'ROM_PROP_Amphore_A'").fetchone()[
            "statut"
        ]
        == "garde"
    )
    liens = conn.execute(
        "SELECT c.nom FROM collections c JOIN collections_assets ca ON ca.collection_id = c.id "
        "WHERE ca.asset_id = 'ROM_PROP_Amphore_A'"
    ).fetchall()
    assert [x["nom"] for x in liens] == ["Camp"]
    v = client.get(f"/api/lots/{lid}/validation").json()
    assert v["termine"] is True and v["resume"]["gardes"] == 1
    # Tous les objets sont décidés : le projet passe à l'Essai.
    assert client.get(f"/api/lots/{lid}").json()["etape_courante"] == 5

    r = _decider(client, lid, oid, "annuler")
    assert r.status_code == 200 and r.json()["etat"] == "a_valider"
    assert conn.execute("SELECT COUNT(*) AS n FROM collections_assets").fetchone()["n"] == 0
    assert (
        conn.execute("SELECT statut FROM assets WHERE id = 'ROM_PROP_Amphore_A'").fetchone()[
            "statut"
        ]
        == "revue"
    )
    assert client.get(f"/api/lots/{lid}").json()["etape_courante"] == 4


def test_jeter_garde_le_motif_et_refuse_un_motif_inconnu(client, conn, atelier):
    lid, oid, _ = _projet(client, conn, atelier)
    assert _decider(client, lid, oid, "jeter", motif="n_importe_quoi").status_code == 422
    r = _decider(client, lid, oid, "jeter", motif="proportions")
    assert r.status_code == 200 and r.json()["etat"] == "jete"
    assert (
        conn.execute("SELECT statut FROM assets WHERE id = 'ROM_PROP_Amphore_A'").fetchone()[
            "statut"
        ]
        == "archive"
    )
    notes = conn.execute("SELECT texte FROM evenements WHERE type = 'objet_jete'").fetchall()
    assert [n["texte"] for n in notes] == ["motif : proportions"]
    assert _decider(client, lid, oid, "annuler").json()["etat"] == "a_valider"


def test_une_decision_qui_ne_convient_pas_a_l_etat_de_l_objet_est_refusee(client, conn, atelier):
    lid, oid, _ = _projet(client, conn, atelier, etat_objet="generation")
    for d in ("garder", "jeter", "refaire", "annuler"):
        assert _decider(client, lid, oid, d).status_code == 409, d
    assert _decider(client, lid, oid, "n_importe_quoi").status_code == 422
    assert _decider(client, lid, 9999, "garder").status_code == 404
    assert client.get(f"/api/lots/{lid}/validation").json()["objets"][0]["etat"] == "en_fabrication"


def test_refaire_ramene_l_objet_au_look_sans_rien_depenser(client, conn, atelier):
    lid, oid, _ = _projet(client, conn, atelier)
    r = _decider(client, lid, oid, "refaire")
    assert r.status_code == 200 and r.json()["etat"] == "look"
    assert (
        conn.execute("SELECT etape FROM objets WHERE id = ?", (oid,)).fetchone()["etape"]
        == "references"
    )
    assert (
        conn.execute("SELECT COUNT(*) AS n FROM taches WHERE objet_id = ?", (oid,)).fetchone()["n"]
        == 0
    )
    assert client.get(f"/api/lots/{lid}").json()["etape_courante"] == 2


def test_corriger_redessine_les_looks_avec_les_remarques(client, conn, atelier):
    lid, oid, _ = _projet(client, conn, atelier)
    assert (
        _decider(client, lid, oid, "corriger").status_code == 422
    )  # sans remarque, rien à corriger
    r = _decider(
        client,
        lid,
        oid,
        "corriger",
        notes=["anse trop fine", " "],
        texte="terre cuite plus claire",
    )
    assert r.status_code == 200 and r.json()["etat"] == "look"
    o = conn.execute("SELECT etape, consigne FROM objets WHERE id = ?", (oid,)).fetchone()
    assert o["etape"] == "references" and o["consigne"].endswith(
        "Corrections demandées : 1. anse trop fine terre cuite plus claire"
    )
    tache = conn.execute("SELECT type, file FROM taches WHERE objet_id = ?", (oid,)).fetchall()
    assert [(t["type"], t["file"]) for t in tache] == [("references_images", "meshy")]


def test_corriger_est_refuse_pour_un_objet_fait_par_script(client, conn, atelier):
    lid, oid, _ = _projet(client, conn, atelier, voie="code")
    o = client.get(f"/api/lots/{lid}/validation").json()["objets"][0]
    assert o["peut_corriger"] is False
    r = _decider(client, lid, oid, "corriger", texte="plus haut")
    assert r.status_code == 409 and "Refaire" in r.json()["erreur"]
    assert (
        conn.execute("SELECT etape FROM objets WHERE id = ?", (oid,)).fetchone()["etape"] == "revue"
    )


def test_validation_d_un_projet_inconnu(client):
    assert client.get("/api/lots/42/validation").status_code == 404


# --- ce qui reste à décider : le même compte à la Validation et à l'Essai -------------------------------------


def test_le_compte_de_ce_qui_reste_nomme_chaque_cas():
    def objet(etape, voie="ia", retire=0):
        return {"etape": etape, "voie": voie, "retire": retire}

    objets = [
        objet("revue"),
        objet("revue"),
        objet("finition"),
        objet("references"),
        objet("brief"),  # sa liste n'est pas validée : il n'est jamais allé au Look
        objet("garde"),
        objet("rejete"),
        objet("revue", retire=1),  # retiré du projet : ne compte pas
        objet("garde", voie="reutilise"),  # repris de la Bibliothèque : rien à décider ici
    ]
    assert (
        validation.reste_a_decider(objets)
        == "2 objets à valider, 1 encore en fabrication, 1 encore au Look, 1 encore à l'étape Objets"
    )
    assert validation.reste_a_decider([objet("garde"), objet("rejete")]) is None


def test_la_validation_ne_montre_que_les_objets_qui_ont_une_fabrication(client, conn, atelier):
    # Un projet resté à l'étape Objets (ouvert par une vieille adresse ou un lien) : ses objets, « à créer » compris,
    # ne sont jamais allés au Look ni n'ont été fabriqués.
    lid = client.post("/api/lots", json={"besoin": "Des amphores.", "nom": "Quai"}).json()["id"]
    for nom, voie in (("Amphore", "ia"), ("Caisse", "code"), ("Lanterne", "a_creer")):
        conn.execute(
            "INSERT INTO objets(lot_id, nom, type_objet, etape, voie) VALUES (?, ?, 'amphore', 'brief', ?)",
            (lid, nom, voie),
        )
    v = client.get(f"/api/lots/{lid}/validation").json()
    assert (v["objets"], v["fin"], v["termine"]) == ([], None, False)
    assert v["resume"]["texte"] == "3 encore à l'étape Objets"
    e = client.get(f"/api/lots/{lid}/essai").json()
    assert e["pas_pret"]["texte"] == "3 encore à l'étape Objets" and e["peut_accepter"] is False
    # Sa liste validée, ils attendent au Look sans avoir été fabriqués : toujours rien à valider.
    conn.execute("UPDATE objets SET etape = 'references' WHERE lot_id = ?", (lid,))
    v = client.get(f"/api/lots/{lid}/validation").json()
    assert v["objets"] == [] and v["resume"]["texte"] == "3 encore au Look"

    # Un objet fabriqué puis revenu au Look y est « Retourné au Look » ; un objet ajouté au Look sans fabrication n'est
    # pas montré, mais compte dans ce qui reste.
    lid, oid, _ = _projet(client, conn, atelier)
    assert _decider(client, lid, oid, "refaire").status_code == 200
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie) VALUES (?, 'Caisse', 'caisse', 'references', 'ia')",
        (lid,),
    )
    v = client.get(f"/api/lots/{lid}/validation").json()
    assert [(o["id"], o["etat"]) for o in v["objets"]] == [(oid, "look")]
    assert v["resume"]["texte"] == "2 encore au Look" and v["termine"] is False


def test_un_objet_revenu_au_look_compte_a_la_validation_comme_a_l_essai(client, conn, atelier):
    lid, oid, _ = _projet(client, conn, atelier)
    assert _decider(client, lid, oid, "refaire").status_code == 200
    v = client.get(f"/api/lots/{lid}/validation").json()
    assert v["resume"]["texte"] == "1 encore au Look" and v["fin"] is None
    e = client.get(f"/api/lots/{lid}/essai").json()
    assert e["pas_pret"] == {
        "texte": "1 encore au Look",
        "lien": {"texte": "Aller à la Validation", "vers": f"/projets/{lid}/validation"},
    }
    assert e["peut_accepter"] is False and e["refus"] == "1 encore au Look"


# --- les motifs des objets jetés, cités dans les demandes de liste -----------------------------------------------


def _style_du_lot(conn, lid):
    return conn.execute("SELECT style_id FROM lots WHERE id = ?", (lid,)).fetchone()["style_id"]


def test_les_motifs_cites_sont_les_20_plus_recents_de_toutes_les_versions_du_style(
    client, conn, atelier
):
    pilote = client.get("/api/styles").json()["styles"][0]["id"]
    v1 = client.post(f"/api/styles/{pilote}/versions", json={"note": "v1"}).json()["id"]
    lots = []
    for nom, style in (("V0", pilote), ("V1", v1)):
        lid = client.post("/api/lots", json={"nom": nom, "besoin": "Des amphores."}).json()["id"]
        conn.execute("UPDATE lots SET style_id = ? WHERE id = ?", (style, lid))
        lots.append(lid)
    # 25 objets jetés avec un motif, d'un jour à l'autre, une version du style sur deux.
    for i in range(25):
        conn.execute(
            "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, motif_jet, jete_le) "
            "VALUES (?, ?, 'amphore', 'rejete', 'ia', 'proportions', ?)",
            (lots[i % 2], f"Objet {i:02d}", f"2026-12-{i + 1:02d}T08:00:00Z"),
        )
    # Jamais cités : un objet jeté sans motif, un objet jeté puis retiré du projet.
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, jete_le) "
        "VALUES (?, 'Sans motif', 'amphore', 'rejete', 'ia', '2026-12-30T08:00:00Z')",
        (lots[0],),
    )
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, retire, motif_jet, jete_le) "
        "VALUES (?, 'Retiré', 'amphore', 'rejete', 'ia', 1, 'inutile', '2026-12-31T08:00:00Z')",
        (lots[0],),
    )
    conn.commit()

    cites = validation.jetes_avec_motif(conn, pilote)
    assert [c["nom"] for c in cites] == [f"Objet {i:02d}" for i in range(24, 4, -1)]
    assert all(c["motif"] == "Proportions" for c in cites)
    # La famille du style : depuis l'une ou l'autre version, la même liste.
    assert validation.jetes_avec_motif(conn, v1) == cites


class _ClaudeEspion(ClaudeSimule):
    """Le simulateur, qui garde le message système de chaque demande de liste."""

    def __init__(self, cfg):
        super().__init__(cfg)
        self.systemes: list[str] = []

    def completer_json(self, system, user, schema, *a, **k):
        self.systemes.append(system)
        return super().completer_json(system, user, schema, *a, **k)


def test_un_motif_efface_ne_part_plus_avec_la_demande_de_liste(client, conn, atelier, cfg):
    lid, oid, _ = _projet(client, conn, atelier)
    autre = client.post("/api/lots", json={"nom": "Autre", "besoin": "Des amphores."}).json()["id"]
    assert _style_du_lot(conn, autre) == _style_du_lot(conn, lid)
    espion = _ClaudeEspion(cfg)

    assert _decider(client, lid, oid, "jeter", motif="details_flous").status_code == 200
    brief.executer_proposition(conn, espion, {"lot_id": autre}, cfg=cfg)
    assert "- Amphore : Détails flous" in espion.systemes[-1]

    # « Revenir dessus » efface le motif : la demande suivante ne le cite plus.
    assert _decider(client, lid, oid, "annuler").status_code == 200
    assert validation.jetes_avec_motif(conn, _style_du_lot(conn, lid)) == []
    brief.executer_proposition(conn, espion, {"lot_id": autre}, cfg=cfg)
    assert "Amphore : Détails flous" not in espion.systemes[-1]
    assert "ont été jetés à la validation" not in espion.systemes[-1]


def test_une_depense_faite_en_simule_le_dit(client, conn, atelier):
    lid, oid, essai = _projet(client, conn, atelier)

    def faits() -> dict:
        vue = client.get(f"/api/lots/{lid}/validation").json()
        o = next(x for x in vue["objets"] if x["id"] == oid)
        return {"source": o["source"], **o["faits"]}

    # Rien de dépensé pour lui : rien à dire de simulé.
    vu = faits()
    assert (vu["credits"], vu["credits_simules"]) == (0, False)
    # Ses images et l'objet payés au vrai Meshy : la dépense ne dit pas « simulé ». Ce que le projet a dépensé pour
    # un autre de ses objets ne compte pas.
    images, objet = _depenser(conn, lid, oid)
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, generateur) "
        "VALUES (?, 'Caisse', 'caisse', 'references', 'ia', 'meshy')",
        (lid,),
    )
    autre = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    _depenser(conn, lid, autre, images_simulees=True, objet_simule=True)
    vu = faits()
    assert (vu["credits"], vu["credits_simules"]) == (42, False)
    assert "(simulé)" not in vu["source"]
    # L'objet fabriqué par Meshy simulé : la dépense le dit, comme sa source « … par Meshy (simulé)… ».
    conn.execute("UPDATE couts SET simule = 1 WHERE id = ?", (objet,))
    conn.execute(
        "UPDATE essais SET source_json = ? WHERE id = ?",
        (json.dumps({"simule": True}), essai),
    )
    vu = faits()
    assert (vu["credits"], vu["credits_simules"]) == (42, True)
    assert vu["source"].startswith("Fabrication n° 1 · par Meshy (simulé)")
    # Une part simulée suffit : ses images seules, l'objet payé au vrai Meshy.
    conn.execute("UPDATE couts SET simule = 0 WHERE id = ?", (objet,))
    conn.execute("UPDATE couts SET simule = 1 WHERE id = ?", (images,))
    vu = faits()
    assert (vu["credits"], vu["credits_simules"]) == (42, True)


def test_le_cout_est_tout_ce_que_l_objet_a_coute(client, conn, cfg):
    # Un objet fait par IA, Meshy simulé : ses 4 images du Look (12 crédits), puis sa fabrication n° 1, l'objet
    # commandé (30 crédits) puis arrêté faute de Blender ; « Refaire · gratuit » reprend l'objet reçu, sans rien
    # commander, à la fabrication n° 2.
    lid, oid = _objet_recu(client, conn, cfg)
    _worker_tourne(cfg)  # la config de test n'a pas de Blender
    r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": oid, "prix": 0})
    assert r.status_code == 202
    # Sa finition faite (Blender n'est pas là : la fabrication n° 2 est mise prête à la main), l'objet attend.
    conn.execute("UPDATE taches SET etat = 'terminee' WHERE id = ?", (r.json()["taches"][0],))
    conn.execute("UPDATE essais SET etat = 'pret' WHERE objet_id = ? AND numero = 2", (oid,))
    conn.execute("UPDATE objets SET etape = 'revue' WHERE id = ?", (oid,))

    vue = client.get(f"/api/lots/{lid}/validation").json()
    o = next(x for x in vue["objets"] if x["id"] == oid)
    assert o["etat"] == "a_valider"
    assert o["source"] == "Fabrication n° 2 · par Meshy (simulé), d'après ton look"
    # Le coût est celui de l'objet entier, pas celui de sa dernière fabrication (0 crédit) : ses images et ses deux
    # fabrications, ce que le projet a dépensé pour lui, et c'est du simulé.
    assert (
        o["faits"]["credits"],
        o["faits"]["credits_simules"],
        o["faits"]["nombre_essais"],
    ) == (42, True, 2)


def test_la_source_dit_simule_quand_la_fabrication_l_etait_et_jamais_en_reel():
    objet = {"voie": "ia", "generateur": None}
    simule = {"numero": 1, "source_json": json.dumps({"simule": True})}
    assert (
        validation._source(objet, simule)
        == "Fabrication n° 1 · par Meshy (simulé), d'après ton look"
    )
    # En réel : aucun « simulé ». Une fabrication qui n'a rien noté n'est pas dite simulée non plus.
    for source in ({"simule": False}, {}, None):
        essai = {"numero": 2, "source_json": json.dumps(source) if source else None}
        assert validation._source(objet, essai) == "Fabrication n° 2 · par Meshy, d'après ton look"
    script = {"voie": "code", "generateur": "amphore"}
    assert validation._source(script, simule) == ("Fabrication n° 1 · par script (amphore)")


def test_la_migration_073_garde_l_heure_des_decisions_deja_prises(tmp_path):
    """Une base d'avant la 073 : un objet gardé prend l'heure de son dernier « gardé » du journal, un objet jeté celle
    de son jet ; un objet à valider n'en a pas."""
    conn = db.connexion(tmp_path / "avant.db")
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS migrations ("
            " version INTEGER PRIMARY KEY, nom TEXT NOT NULL, applique_le TEXT NOT NULL)"
        )
        for version, nom, fichier in db.lister_migrations():
            if version >= 73:
                break
            with db.transaction(conn):
                db._executer_script(conn, fichier.read_text(encoding="utf-8"))
                db.executer_suite_en_python(conn, fichier)
                conn.execute(
                    "INSERT INTO migrations VALUES (?, ?, ?)", (version, nom, db.maintenant())
                )
        lid = db.inserer(
            conn,
            "lots",
            {"nom": "Camp", "theme": "", "etat": "en_cours", "cree_le": "x", "maj_le": "x"},
        )
        ids = {}
        for nom, etape, jete_le in (
            ("Amphore", "garde", None),
            ("Caisse", "rejete", "2026-12-09T08:05:00Z"),
            ("Tonneau", "revue", None),
        ):
            ids[nom] = db.inserer(
                conn,
                "objets",
                {"lot_id": lid, "nom": nom, "etape": etape, "voie": "ia", "jete_le": jete_le},
            )
        for date in ("2026-12-09T08:00:00Z", "2026-12-10T09:12:00Z"):
            db.inserer(
                conn,
                "evenements",
                {
                    "date": date,
                    "type": "objet_garde",
                    "titre": "Amphore gardée",
                    "objet_id": ids["Amphore"],
                    "lot_id": lid,
                },
            )

        assert 73 in db.appliquer_migrations(conn)

        decide = {
            r["nom"]: r["decide_le"]
            for r in db.toutes(conn, "SELECT nom, decide_le FROM objets WHERE lot_id = ?", (lid,))
        }
        assert decide == {
            "Amphore": "2026-12-10T09:12:00Z",
            "Caisse": "2026-12-09T08:05:00Z",
            "Tonneau": None,
        }
    finally:
        conn.close()
