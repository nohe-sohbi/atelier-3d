"""Contrat interface/API : les réponses réelles de l'API, figées dans web/src/test/contrat.json.

Les tests de l'interface (Vitest) ne simulent l'API qu'avec ce fichier : si la forme d'une réponse
change côté Python, le fichier change aussi et les tests web le voient. C'est ce qui aurait évité la
page blanche de la cloche (interface codée contre un tableau, API répondant un objet).

    python -m tests.api.contrat_web --ecrire   # régénère web/src/test/contrat.json
    pytest tests/api/test_contrat_web.py        # vérifie qu'il est à jour

Les valeurs qui bougent (dates, texte de renouvellement) sont figées pour que le fichier soit stable.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parents[2]
CHEMIN_CONTRAT = RACINE / "web" / "src" / "test" / "contrat.json"
DATE_FIGEE = "2026-10-18T08:00:00Z"
# L'heure d'un dernier test, à l'horloge de la machine : figée à celle de DATE_FIGEE en temps universel.
TESTE_FIGE = "testé à 8 h 00"
RENOUVELLEMENT_FIGE = "Renouvelés le 1er novembre"
# Où la machine figée trouve Blender quand il n'est pas à son chemin enregistré.
BLENDER_AILLEURS = "/opt/blender-5.2/blender"
POIDS_ZIP_FIGE = 54_000
SERVICES_TESTES = ("meshy", "claude", "comfyui", "itchio", "blender", "gltf_validator")
# Un téléphone du réseau, par le mandataire de l'interface ouverte au réseau (api/acces.py).
TELEPHONE = "192.168.1.42"
NAVIGATEUR_TELEPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/18.2 Mobile/15E148 Safari/604.1"
)


def _remplir(conn, client) -> None:
    """Quelques lignes pour les variantes « #rempli » : des données de test, jamais montrées à l'utilisateur."""
    from api import config as cfgmod
    from api.adapters import get_meshy
    from api.services import evenements

    for nom, etat in (
        ("Lot A", "en_cours"),
        ("Lot B", "en_cours"),
        ("Lot C", "en_cours"),
        ("Lot D", "termine"),
    ):
        conn.execute(
            "INSERT INTO lots(nom, theme, etat, cree_le, maj_le) VALUES (?, 'TST', ?, ?, ?)",
            (nom, etat, DATE_FIGEE, DATE_FIGEE),
        )
        if etat == "en_cours":
            # Un look à choisir : le projet attend un geste, le badge « Projets » du menu le compte.
            conn.execute(
                "INSERT INTO objets(lot_id, nom, type_objet, etape, voie) "
                "SELECT id, 'Objet test', 'objet', 'references', 'ia' FROM lots WHERE nom = ?",
                (nom,),
            )
    for aid, nom, statut in (
        ("TST_PROP_Un_A", "Un", "garde"),
        ("TST_PROP_Deux_A", "Deux", "garde"),
        ("TST_PROP_Trois_A", "Trois", "revue"),
    ):
        conn.execute(
            "INSERT INTO assets(id, nom, theme, statut, cree_le, maj_le) VALUES (?, ?, 'TST', ?, ?, ?)",
            (aid, nom, statut, DATE_FIGEE, DATE_FIGEE),
        )
    conn.execute(
        "INSERT INTO bancs(nom, generateur_a, generateur_b, etat, cree_le) VALUES ('banc', 'a', 'b', 'termine', ?)",
        (DATE_FIGEE,),
    )
    conn.execute(
        "INSERT INTO collections(nom, couleur, epinglee) VALUES ('Collection test', '#B5582E', 1)"
    )
    conn.execute(
        "INSERT INTO collections(nom, couleur, epinglee) VALUES ('Non épinglée', '#000000', 0)"
    )
    conn.execute("INSERT INTO collections_assets VALUES (1, 'TST_PROP_Un_A')")
    conn.execute("INSERT INTO collections_assets VALUES (1, 'TST_PROP_Deux_A')")
    conn.commit()
    meshy = get_meshy(cfgmod.charger())
    meshy.image_vers_3d("reference-1.png")  # 30 crédits simulés chacun
    meshy.image_vers_3d("reference-2.png")

    n1 = evenements.ecrire(
        conn,
        evenements.REVUE_PRETE,
        "4 objets à valider · Lot test",
        "Amphore, Caisse, Lanterne et 1 autre",
        lien="/projets/1/validation",
    )
    n2 = evenements.ecrire(
        conn, evenements.BANC_TERMINE, "Banc d'essai terminé", "", lien="/generateurs"
    )
    assert n1 != n2
    evenements.marquer_lu(conn, n2)
    conn.commit()


def _image_inspiration() -> bytes:
    """Une image d'inspiration : quatre couleurs sur un fond blanc (le fond n'entre pas dans la palette)."""
    import io

    from PIL import Image, ImageDraw

    im = Image.new("RGB", (320, 200), (255, 255, 255))
    for i, c in enumerate(((46, 90, 53), (138, 95, 58), (91, 94, 99), (201, 161, 59))):
        ImageDraw.Draw(im).rectangle((20 + i * 75, 30, 80 + i * 75, 170), fill=c)
    tampon = io.BytesIO()
    im.save(tampon, "PNG")
    return tampon.getvalue()


def _png_minimal() -> bytes:
    import io

    from PIL import Image

    tampon = io.BytesIO()
    Image.new("RGB", (64, 64), (181, 88, 46)).save(tampon, "PNG")
    return tampon.getvalue()


def _faire_tourner_le_worker() -> None:
    """Un vrai passage du worker (adaptateurs simulés) : les réponses de tâches du contrat sont réelles."""
    from api import config as cfgmod
    from worker.main import Worker

    cfg = cfgmod.charger()
    w = Worker(verrou="contrat", tick_s=0.05, backoff_base_s=0, charger_config=lambda: cfg)
    try:
        w.tour()
        assert w.attendre_fin(30)
    finally:
        w.arreter(delai_s=1)


def _planche_et_taches(client, contrat: dict, pilote: int) -> None:
    """Un style créé, sa planche simulée rangée par le worker, une tâche terminée et une tâche échouée."""
    from api import db
    from api.services import taches

    contrat["GET /api/styles/estimation-planche"] = client.get(
        "/api/styles/estimation-planche"
    ).json()
    contrat["POST /api/styles/palette"] = client.post(
        "/api/styles/palette",
        files=[("fichiers", ("inspiration.png", _image_inspiration(), "image/png"))],
    ).json()
    palette = {c["nom"]: c["hex"] for c in contrat["GET /api/styles/{id}"]["palette"]}
    cree = client.post(
        "/api/styles",
        json={
            "nom": "Médiéval stylisé",
            "description": "Formes simples.",
            "palette": palette,
            "budgets_depuis": pilote,
        },
    ).json()
    contrat["POST /api/styles"] = cree
    lance = client.post(f"/api/styles/{cree['id']}/planche").json()
    contrat["POST /api/styles/{id}/planche"] = lance
    _faire_tourner_le_worker()
    contrat["GET /api/taches/{id}"] = client.get(f"/api/taches/{lance['tache_id']}").json()
    contrat["GET /api/styles/{id}#planche"] = client.get(f"/api/styles/{cree['id']}").json()
    conn = db.connexion()
    try:
        echec = taches.creer_tache(
            conn,
            "echec",
            "api",
            {"message": "Meshy a échoué sur « caisse » : contenu refusé"},
            max_tentatives=1,
        )
    finally:
        conn.close()
    _faire_tourner_le_worker()
    contrat["GET /api/taches/{id}#echouee"] = client.get(f"/api/taches/{echec}").json()


def _lots(client, contrat: dict, pilote: int) -> None:
    """Un lot de bout en bout : créé vide, brief rempli, liste proposée (Claude simulé, vrai worker), demande pour
    Claude Code, un objet décoché, un refus de validation, l'« À créer » passé en IA, brief validé ; puis une
    version plus récente du style, pour « Appliquer la v1 »."""
    # Créer, avant le clic : le prix de « Proposer les objets » pour la demande tapée et le style choisi.
    contrat["POST /api/lots/estimation-proposition"] = client.post(
        "/api/lots/estimation-proposition",
        json={"besoin": "Des tonneaux et des caisses.", "style_id": pilote},
    ).json()
    lot = client.post("/api/lots", json={}).json()
    contrat["POST /api/lots"] = lot
    lid = lot["id"]
    contrat["PATCH /api/lots/{id}"] = client.patch(
        f"/api/lots/{lid}",
        json={
            "theme": "Thème de test",
            "besoin": "Un besoin de test : des contenants, du mobilier et un peu de décor.",
        },
    ).json()
    contrat["GET /api/lots/{id}"] = client.get(f"/api/lots/{lid}", params={"etape": "brief"}).json()
    contrat["GET /api/lots/{id}/objets"] = client.get(f"/api/lots/{lid}/objets").json()
    contrat["POST /api/lots/{id}/proposition"] = client.post(f"/api/lots/{lid}/proposition").json()
    # Tant que Claude n'a pas répondu : l'étape Objets dit ce que l'app fait, le projet porte le début de la demande.
    contrat["GET /api/lots/{id}/objets#attente"] = client.get(f"/api/lots/{lid}/objets").json()
    contrat["GET /api/lots/{id}#attente"] = client.get(
        f"/api/lots/{lid}", params={"etape": "brief"}
    ).json()
    contrat["GET /api/lots#attente"] = client.get("/api/lots").json()
    _faire_tourner_le_worker()
    objets = client.get(f"/api/lots/{lid}/objets").json()
    contrat["GET /api/lots/{id}/objets#propose"] = objets
    contrat["GET /api/lots/{id}#propose"] = client.get(
        f"/api/lots/{lid}", params={"etape": "brief"}
    ).json()
    # Ouverte par une adresse (un vieux favori, un lien), la Validation d'un projet resté à l'étape Objets : aucun objet
    # n'est allé au Look ni n'a été fabriqué, rien à valider.
    contrat["GET /api/lots/{id}#objets_a_la_validation"] = client.get(
        f"/api/lots/{lid}", params={"etape": "revue"}
    ).json()
    contrat["GET /api/lots/{id}/validation#objets"] = client.get(
        f"/api/lots/{lid}/validation"
    ).json()
    a_creer = next(o for o in objets["objets"] if o["voie"] == "a_creer")
    autre = next(
        o for o in objets["objets"] if o["voie"] in ("code", "ia", "mixte") and not o["retire"]
    )
    contrat["GET /api/lots/{id}/objets/{oid}/demande"] = client.get(
        f"/api/lots/{lid}/objets/{a_creer['id']}/demande"
    ).json()
    contrat["POST /api/lots/{id}/objets/{oid}/demande"] = client.post(
        f"/api/lots/{lid}/objets/{a_creer['id']}/demande"
    ).json()
    contrat["PATCH /api/lots/{id}/objets/{oid}"] = client.patch(
        f"/api/lots/{lid}/objets/{autre['id']}", json={"retenu": False}
    ).json()
    contrat["GET /api/routage/regles"] = client.get("/api/routage/regles").json()
    contrat["POST /api/lots/{id}/valider-brief#409"] = client.post(
        f"/api/lots/{lid}/valider-brief"
    ).json()
    for o in objets["objets"]:
        if o["voie"] == "a_creer":
            contrat["PATCH /api/lots/{id}/objets/{oid}#ia"] = client.patch(
                f"/api/lots/{lid}/objets/{o['id']}", json={"voie": "ia"}
            ).json()
    # Une tâche Meshy à la fois : les images de référence arrivent toujours dans le même ordre (ids stables).
    from api import chemins
    from tests.conftest import ecrire_config

    ecrire_config(chemins.chemin_config(), lambda c: c["files"].update({"meshy": 1}))
    contrat["POST /api/lots/{id}/valider-brief"] = client.post(
        f"/api/lots/{lid}/valider-brief"
    ).json()
    refs_preparation = client.get(f"/api/lots/{lid}/references").json()
    contrat["GET /api/lots/{id}/references#preparation"] = refs_preparation
    for _ in refs_preparation["objets"]:  # une tâche par passage (file Meshy à 1)
        _faire_tourner_le_worker()  # les images de référence simulées arrivent
    refs = client.get(f"/api/lots/{lid}/references").json()
    contrat["GET /api/lots/{id}/references"] = refs
    premier, *autres = refs["objets"]
    contrat["PUT /api/lots/{id}/objets/{oid}/reference"] = client.put(
        f"/api/lots/{lid}/objets/{premier['id']}/reference",
        json={"proposition_id": premier["propositions"][0]["id"]},
    ).json()
    contrat["PUT /api/lots/{id}/objets/{oid}/consigne"] = client.put(
        f"/api/lots/{lid}/objets/{premier['id']}/consigne",
        json={"consigne": "Une consigne réécrite à la main."},
    ).json()
    contrat["POST /api/lots/{id}/objets/{oid}/propositions"] = client.post(
        f"/api/lots/{lid}/objets/{premier['id']}/propositions", json={}
    ).json()
    # Le même geste, renvoyé pendant la préparation (deux onglets) : la même série, rien de plus à payer.
    contrat["POST /api/lots/{id}/objets/{oid}/propositions#encore"] = client.post(
        f"/api/lots/{lid}/objets/{premier['id']}/propositions", json={}
    ).json()
    if autres:
        contrat["POST /api/lots/{id}/objets/{oid}/image"] = client.post(
            f"/api/lots/{lid}/objets/{autres[0]['id']}/image",
            files={"fichier": ("croquis.png", _png_minimal(), "image/png")},
        ).json()
    contrat["GET /api/lots/{id}/references#choix"] = client.get(
        f"/api/lots/{lid}/references"
    ).json()
    contrat["GET /api/lots/{id}#references"] = client.get(
        f"/api/lots/{lid}", params={"etape": "references"}
    ).json()
    contrat["POST /api/lots/{id}/lancer"] = client.post(f"/api/lots/{lid}/lancer").json()
    contrat["GET /api/lots/{id}/generation"] = client.get(f"/api/lots/{lid}/generation").json()
    proposition = next(
        t["id"]
        for t in contrat["GET /api/lots/{id}/generation"]["taches"]
        if t["type"] == "proposer_liste"
    )
    contrat["GET /api/taches/{id}/journal"] = client.get(
        f"/api/taches/{proposition}/journal"
    ).json()
    contrat["GET /api/worker"] = client.get("/api/worker").json()
    contrat["GET /api/worker/taches"] = client.get("/api/worker/taches").json()
    # Des travaux attendent et le worker est arrêté : l'accueil le dit, et « Relancer » enregistre sa demande.
    contrat["GET /api/menu#ne_fabrique_plus"] = client.get("/api/menu").json()
    contrat["POST /api/worker/relancer"] = client.post("/api/worker/relancer").json()
    contrat["GET /api/lots#rempli"] = client.get("/api/lots").json()
    contrat["POST /api/lots/{id}/dupliquer"] = client.post(f"/api/lots/{lid}/dupliquer").json()
    v1 = client.post(f"/api/styles/{pilote}/versions", json={"note": "Version de test"}).json()
    contrat["GET /api/lots/{id}#style_plus_recent"] = client.get(
        f"/api/lots/{lid}", params={"etape": "references"}
    ).json()
    contrat["GET /api/lots/{id}/appliquer-style"] = client.get(
        f"/api/lots/{lid}/appliquer-style", params={"style_id": v1["id"]}
    ).json()


def _reglages_remplis(client, defaut: dict) -> dict:
    corps = copy.deepcopy({k: v for k, v in defaut.items() if k != "etat"})
    corps["services"]["meshy"]["cle_api"] = "msy-secret-ab12"
    corps["services"]["itchio"].update({"cle_api": "itch-secret-zz99", "compte": "mon-compte"})
    # Un chemin qui n'existe sur aucune machine : enregistrer un chemin le teste, et le contrat doit dire la même
    # chose partout (« Introuvable »), sans jamais lancer le Blender de la machine.
    corps["outils"]["blender"]["chemin"] = "/chemin/sans/blender/blender"
    r = client.put("/api/reglages", json=corps)
    assert r.status_code == 200, r.text
    return r.json()


def generer() -> dict:
    """Interroge une API neuve dans un dossier temporaire et renvoie le contrat normalisé."""
    from fastapi.testclient import TestClient

    from api import chemins, db

    with tempfile.TemporaryDirectory() as tmp:
        racine = Path(tmp)
        config = racine / "config.local.yaml"
        shutil.copy(chemins.chemin_config_exemple(), config)
        (racine / "lots").mkdir()
        (racine / "generators").mkdir()
        shutil.copytree(
            chemins.racine() / "style" / "rome-stylise-v0",
            racine / "style" / "rome-stylise-v0",
        )
        env = {
            "ATELIER_DB": str(racine / "atelier.db"),
            "ATELIER_CONFIG": str(config),
            "ATELIER_LOTS": str(racine / "lots"),
            "ATELIER_STYLES": str(racine / "style"),
            "ATELIER_GENERATEURS": str(racine / "generators"),
        }
        # Machine figée : git présent, aucun autre outil (Blender, glTF-Validator, butler) ; le contrat ne dépend
        # pas de ce qui est installé là où il est généré ou vérifié.
        which_fige = lambda nom, *a, **k: "/usr/bin/git" if nom == "git" else None
        with (
            mock.patch.dict(os.environ, env),
            mock.patch("api.db.maintenant", return_value=DATE_FIGEE),
            mock.patch("shutil.which", which_fige),
            mock.patch("api.services.outils.detecter_blender", lambda *a, **k: None),
        ):
            db.initialiser()
            from api.main import create_app

            contrat: dict = {}
            with TestClient(create_app()) as client:
                contrat["GET /api/sante"] = client.get("/api/sante").json()
                contrat["GET /api/menu"] = client.get("/api/menu").json()
                contrat["GET /api/notifications"] = client.get("/api/notifications").json()
                contrat["GET /api/recherche?q="] = client.get("/api/recherche?q=").json()
                contrat["GET /api/reglages"] = client.get("/api/reglages").json()
                for service in SERVICES_TESTES:
                    contrat[f"POST /api/reglages/tester/{service}"] = client.post(
                        f"/api/reglages/tester/{service}"
                    ).json()
                contrat["GET /api/nexistepas"] = client.get("/api/nexistepas").json()
                contrat["GET /api/lots"] = client.get("/api/lots").json()
                contrat["GET /api/styles"] = client.get("/api/styles").json()
                pilote = contrat["GET /api/styles"]["styles"][0]["id"]
                contrat["GET /api/styles/{id}"] = client.get(f"/api/styles/{pilote}").json()

                conn = db.connexion()
                try:
                    _remplir(conn, client)
                finally:
                    conn.close()
                contrat["GET /api/menu#rempli"] = client.get("/api/menu").json()
                contrat["GET /api/notifications#rempli"] = client.get("/api/notifications").json()
                contrat["GET /api/reglages#rempli"] = _reglages_remplis(
                    client, contrat["GET /api/reglages"]
                )
                # En dernier : la planche dépense des crédits et l'échec écrit une notification.
                _planche_et_taches(client, contrat, pilote)
                _lots(client, contrat, pilote)
                _validation(client, contrat, racine)
                _echecs(client, contrat)
                _outils(client, contrat)
                _etape_objets(client, contrat)
                _appareils(client, contrat)
    return normaliser(contrat)


def _validation(client, contrat: dict, racine: Path) -> None:
    """Un projet avec deux objets fabriqués (un net, un à regarder) : la Validation, puis les décisions."""
    from api import chemins, db
    from api.services import couts
    from pipeline import validate

    amphore = chemins.racine() / "docs" / "maquette" / "modeles" / "amphore-lod0.glb"
    lot = client.post("/api/lots", json={"nom": "Projet validé", "besoin": "Des amphores."}).json()
    lid = lot["id"]
    conn = db.connexion()
    try:
        for nom, controles in (
            (
                "Amphore nette",
                [validate.Controle(n, None, None, True, True) for n in validate.NOMS_CONTROLES[:8]],
            ),
            (
                "Amphore à regarder",
                [
                    validate.Controle("Maillage fermé", None, None, True, True),
                    validate.Controle("Normales", None, None, False, False, "12 faces inversées"),
                ],
            ),
        ):
            conn.execute(
                "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, generateur) VALUES (?, ?, 'amphore', 'revue', 'ia', 'meshy')",
                (lid, nom),
            )
            oid = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
            dossier = f"{lid}/{oid}/essai-1"
            asset = racine / "lots" / dossier / "asset"
            (asset / "rendus").mkdir(parents=True)
            shutil.copy(amphore, asset / f"ASSET_{oid}.glb")
            # L'objet fini, que Blender rouvre pour un pack Unity ou Unreal.
            (asset / f"ASSET_{oid}.blend").write_bytes(b"BLENDER")
            for vue in ("face", "dos", "planche"):
                (asset / "rendus" / f"{vue}.png").write_bytes(b"png")
            validate.Rapport(id=f"ASSET_{oid}", controles=controles, licence={"ok": True}).ecrire(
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
                "INSERT INTO essais(objet_id, numero, generateur, etat, dossier, cout_credits) VALUES (?, 1, 'meshy', 'pret', ?, 42)",
                (oid, dossier),
            )
            # Ce que le projet a payé pour lui, comme l'app le note : ses 4 images du Look, puis l'objet 3D.
            for type_, credits in (("reference", 12), ("generation_3d", 30)):
                couts.enregistrer(
                    conn,
                    "meshy",
                    type_,
                    simule=False,
                    credits=credits,
                    lot_id=lid,
                    detail={"objet_id": oid},
                )
            conn.execute(
                "INSERT INTO assets(id, lot_id, objet_id, nom, theme, voie, statut, cree_le, maj_le) VALUES (?, ?, ?, ?, 'ROM', 'ia', 'revue', ?, ?)",
                (f"ASSET_{oid}", lid, oid, nom, DATE_FIGEE, DATE_FIGEE),
            )
        conn.commit()
    finally:
        conn.close()
    contrat["GET /api/lots/{id}/validation"] = client.get(f"/api/lots/{lid}/validation").json()
    nette, a_regarder = (o["id"] for o in contrat["GET /api/lots/{id}/validation"]["objets"])
    contrat["POST /api/lots/{id}/essai/accepter#409"] = client.post(
        f"/api/lots/{lid}/essai/accepter"
    ).json()
    contrat["POST /api/lots/{id}/objets/{oid}/decision#garder"] = client.post(
        f"/api/lots/{lid}/objets/{nette}/decision", json={"decision": "garder"}
    ).json()
    # Déjà gardé dans un autre onglet : la même décision répond sans erreur, avec l'heure ; la contraire est refusée.
    contrat["POST /api/lots/{id}/objets/{oid}/decision#deja"] = client.post(
        f"/api/lots/{lid}/objets/{nette}/decision", json={"decision": "garder"}
    ).json()
    contrat["POST /api/lots/{id}/objets/{oid}/decision#409"] = client.post(
        f"/api/lots/{lid}/objets/{nette}/decision", json={"decision": "jeter"}
    ).json()
    # L'Essai tant qu'un objet reste à valider : l'objet gardé, et le compte de la Validation.
    contrat["GET /api/lots/{id}/essai#pas_pret"] = client.get(f"/api/lots/{lid}/essai").json()
    contrat["POST /api/lots/{id}/objets/{oid}/decision#jeter"] = client.post(
        f"/api/lots/{lid}/objets/{a_regarder}/decision",
        json={"decision": "jeter", "motif": "proportions"},
    ).json()
    contrat["GET /api/lots/{id}/validation#termine"] = client.get(
        f"/api/lots/{lid}/validation"
    ).json()
    contrat["GET /api/lots/{id}#validation"] = client.get(
        f"/api/lots/{lid}", params={"etape": "revue"}
    ).json()
    # L'Essai : l'amphore gardée, la caisse jetée ; puis « Récupérer pour mon jeu ».
    contrat["GET /api/lots/{id}/essai"] = client.get(f"/api/lots/{lid}/essai").json()
    contrat["GET /api/lots/{id}#essai"] = client.get(
        f"/api/lots/{lid}", params={"etape": "essai"}
    ).json()
    contrat["POST /api/lots/{id}/essai/accepter"] = client.post(
        f"/api/lots/{lid}/essai/accepter"
    ).json()
    _jeu(client, contrat, lid)
    _avis_et_archivage(client, contrat, racine, lid, nette, a_regarder)


def _avis_et_archivage(
    client, contrat: dict, racine: Path, lid: int, nette: int, a_regarder: int
) -> None:
    """Le même projet, terminé : l'avis de l'IA demandé (simulé) sur l'objet gardé, puis en échec sur l'objet jeté ;
    « Revenir dessus » confirmé puis tout jeté : « Aucun objet gardé », et le projet archivé.
    """
    from api.adapters.claude.simule import ClaudeSimule
    from pipeline import validate

    # Les 5 vues de chaque objet, que l'avis lit.
    for oid in (nette, a_regarder):
        rendus = racine / "lots" / f"{lid}/{oid}/essai-1" / "asset" / "rendus"
        for vue in validate.VUES:
            if not (rendus / f"{vue}.png").exists():
                (rendus / f"{vue}.png").write_bytes(b"png")
    contrat["GET /api/lots/{id}/validation#jeu"] = client.get(f"/api/lots/{lid}/validation").json()
    contrat["POST /api/lots/{id}/objets/{oid}/avis"] = client.post(
        f"/api/lots/{lid}/objets/{nette}/avis"
    ).json()
    contrat["GET /api/lots/{id}/validation#avis_en_cours"] = client.get(
        f"/api/lots/{lid}/validation"
    ).json()
    _faire_tourner_le_worker()
    contrat["GET /api/lots/{id}/validation#avis"] = client.get(f"/api/lots/{lid}/validation").json()
    contrat["POST /api/lots/{id}/objets/{oid}/avis#409"] = client.post(
        f"/api/lots/{lid}/objets/{nette}/avis"
    ).json()
    assert client.post(f"/api/lots/{lid}/objets/{a_regarder}/avis").is_success
    with mock.patch.object(
        ClaudeSimule, "avis_rendus", side_effect=RuntimeError("Claude ne répond pas")
    ):
        _faire_tourner_le_worker()
    contrat["GET /api/lots/{id}/validation#avis_echec"] = client.get(
        f"/api/lots/{lid}/validation"
    ).json()
    # « Revenir dessus » sur l'objet gardé, confirmé (l'essai accepté sera à refaire), puis jeté : rien n'est gardé.
    assert client.post(
        f"/api/lots/{lid}/objets/{nette}/decision",
        json={"decision": "annuler", "confirme": True},
    ).is_success
    assert client.post(
        f"/api/lots/{lid}/objets/{nette}/decision",
        json={"decision": "jeter", "motif": "hors_style"},
    ).is_success
    contrat["GET /api/lots/{id}/validation#aucun_garde"] = client.get(
        f"/api/lots/{lid}/validation"
    ).json()
    contrat["GET /api/lots#aucun_garde"] = client.get("/api/lots").json()
    contrat["POST /api/lots/{id}/archiver"] = client.post(f"/api/lots/{lid}/archiver").json()
    contrat["GET /api/lots#archives"] = client.get(
        "/api/lots", params={"groupe": "archives"}
    ).json()


def _jeu(client, contrat: dict, lid: int) -> None:
    """Le Jeu : le pack se prépare dès l'essai accepté, le worker le range ; « Unity » échoue (pas de Blender sur la
    machine figée) ; revenu au pack prêt, son téléchargement rend le projet « Terminé ».
    """
    contrat["GET /api/lots/{id}/jeu#preparation"] = client.get(f"/api/lots/{lid}/jeu").json()
    _faire_tourner_le_worker()
    contrat["GET /api/lots/{id}/jeu"] = client.get(f"/api/lots/{lid}/jeu").json()
    contrat["GET /api/lots/{id}#jeu"] = client.get(
        f"/api/lots/{lid}", params={"etape": "jeu"}
    ).json()
    contrat["POST /api/lots/{id}/jeu/logiciel"] = client.post(
        f"/api/lots/{lid}/jeu/logiciel", json={"logiciel": "unity"}
    ).json()
    _faire_tourner_le_worker()
    contrat["GET /api/lots/{id}/jeu#echec"] = client.get(f"/api/lots/{lid}/jeu").json()
    contrat["POST /api/lots/{id}/jeu/preparer"] = client.post(
        f"/api/lots/{lid}/jeu/preparer"
    ).json()
    _faire_tourner_le_worker()
    contrat["POST /api/lots/{id}/jeu/logiciel#pret"] = client.post(
        f"/api/lots/{lid}/jeu/logiciel", json={"logiciel": "aucun"}
    ).json()
    assert client.get(contrat["GET /api/lots/{id}/jeu"]["pack"]["telecharger"]["url"]).is_success
    contrat["GET /api/lots/{id}/jeu#termine"] = client.get(f"/api/lots/{lid}/jeu").json()
    contrat["GET /api/lots/{id}#termine"] = client.get(
        f"/api/lots/{lid}", params={"etape": "jeu"}
    ).json()
    contrat["GET /api/lots#termine"] = client.get("/api/lots").json()


def _echecs(client, contrat: dict) -> None:
    """Le projet lancé par `_lots`, une fois le worker passé : sans Blender (machine figée), ses deux objets sont
    en échec. La Fabrication, l'en-tête, Projets, « À toi de jouer » et la Validation le disent ; l'un est retiré
    du projet puis remis ; l'autre est refait depuis sa carte, et l'API refuse de relancer la tâche de sa première
    fabrication (une fabrication ne repart que depuis la carte de son objet). Pas la cloche : ces échecs sont arrivés
    pendant d'autres travaux du worker, et l'ordre de leurs notifications en dépend.
    """
    lid = contrat["GET /api/lots/{id}/generation"]["lot_id"]
    echecs = client.get(f"/api/lots/{lid}/generation").json()
    reste, retire = (o["id"] for o in echecs["objets"])
    assert all(o["en_echec"] for o in echecs["objets"]), echecs["objets"]
    contrat["GET /api/lots/{id}/generation#echecs"] = echecs
    contrat["POST /api/lots/{id}/objets/{oid}/retirer#409"] = client.post(
        f"/api/lots/{lid}/objets/{retire}/retirer"
    ).json()
    contrat["POST /api/lots/{id}/objets/{oid}/retirer"] = client.post(
        f"/api/lots/{lid}/objets/{retire}/retirer", json={"confirme": True}
    ).json()
    contrat["GET /api/lots/{id}/generation#echec"] = client.get(
        f"/api/lots/{lid}/generation"
    ).json()
    contrat["GET /api/lots/{id}#echec"] = client.get(
        f"/api/lots/{lid}", params={"etape": "generation"}
    ).json()
    contrat["GET /api/lots#echec"] = client.get("/api/lots").json()
    contrat["GET /api/lots#a_toi"] = client.get("/api/lots", params={"groupe": "a_toi"}).json()
    contrat["GET /api/lots/{id}/validation#echec"] = client.get(
        f"/api/lots/{lid}/validation"
    ).json()
    contrat["POST /api/lots/{id}/objets/{oid}/remettre"] = client.post(
        f"/api/lots/{lid}/objets/{retire}/remettre"
    ).json()
    # « Refaire » : une fabrication n° 2. La tâche de la première, comme toute tâche de fabrication, ne se relance pas.
    premiere = next(
        t["id"] for t in echecs["taches"] if t["type"] == "finir_ia" and t["objet_id"] == reste
    )
    contrat["POST /api/lots/{id}/fabriquer"] = client.post(
        f"/api/lots/{lid}/fabriquer", json={"objet_id": reste}
    ).json()
    contrat["GET /api/lots/{id}/generation#refait"] = client.get(
        f"/api/lots/{lid}/generation"
    ).json()
    contrat["POST /api/taches/{id}/relancer#409"] = client.post(
        f"/api/taches/{premiere}/relancer"
    ).json()


def _outils(client, contrat: dict) -> None:
    """Réglages quand Blender n'est pas à son chemin enregistré mais ailleurs sur la machine : sa carte le propose
    (« Utiliser »), et « Tester » essaie un chemin tapé sans l'enregistrer. Puis la machine figée a un Blender à
    cet endroit, qui répond sa version : « Utiliser » l'enregistre et le trouve, et sa carte propose de relancer
    l'objet du projet de `_echecs` resté en échec faute de lui."""
    from subprocess import CompletedProcess

    from api.services import outils

    resoudre, tester = outils.resoudre_chemin, outils.tester_blender

    def resoudre_fige(chemin, which=None):
        return chemin if chemin == BLENDER_AILLEURS else resoudre(chemin, which)

    def version(args, timeout, cwd=None):
        return CompletedProcess(args, 0, stdout="Blender 5.2.2 LTS", stderr="")

    with mock.patch("api.services.outils.detecter_blender", lambda *a, **k: BLENDER_AILLEURS):
        contrat["GET /api/reglages#blender_ailleurs"] = client.get("/api/reglages").json()
        contrat["POST /api/reglages/tester/blender#tape"] = client.post(
            "/api/reglages/tester/blender", json={"chemin": "/ailleurs/blender"}
        ).json()
        with (
            mock.patch("api.services.outils.resoudre_chemin", resoudre_fige),
            mock.patch(
                "api.services.outils.tester_blender",
                lambda cfg: tester(cfg, lancer=version),
            ),
        ):
            contrat["POST /api/reglages/tester/blender#tape_trouve"] = client.post(
                "/api/reglages/tester/blender", json={"chemin": BLENDER_AILLEURS}
            ).json()
            contrat["POST /api/reglages/utiliser/blender"] = client.post(
                "/api/reglages/utiliser/blender", json={"chemin": BLENDER_AILLEURS}
            ).json()
            contrat["POST /api/reglages/relancer/blender"] = client.post(
                "/api/reglages/relancer/blender"
            ).json()


def _appareils(client, contrat: dict) -> None:
    """Ouverte au réseau : un téléphone attend l'accord de l'ordinateur (sa page d'attente), l'ordinateur voit sa
    demande à l'accueil et l'accepte ; Réglages le montre, lu de l'ordinateur (« Retirer ») comme du téléphone. Un
    autre appareil, refusé, reste dehors."""
    from fastapi.testclient import TestClient

    def appareil(adresse: str) -> TestClient:
        return TestClient(
            client.app,
            client=("127.0.0.1", 51234),
            headers={"X-Forwarded-For": adresse, "User-Agent": NAVIGATEUR_TELEPHONE},
        )

    telephone = appareil(TELEPHONE)
    contrat["GET /api/appareils/moi"] = client.get("/api/appareils/moi").json()
    contrat["GET /api/menu#en_attente"] = telephone.get("/api/menu").json()
    contrat["GET /api/appareils/moi#en_attente"] = telephone.get("/api/appareils/moi").json()
    menu = client.get("/api/menu").json()
    contrat["GET /api/menu#demande_acces"] = menu
    demande = next(b for b in menu["bandeaux"] if b["id"].startswith("demande_acces_"))
    accepter = next(a for a in demande["actions"] if a["texte"] == "Accepter")
    contrat["POST /api/appareils/{id}/accepter"] = client.post(accepter["post"]).json()
    contrat["GET /api/appareils/moi#accepte"] = telephone.get("/api/appareils/moi").json()
    contrat["GET /api/reglages#appareil_accepte"] = client.get("/api/reglages").json()
    contrat["GET /api/reglages#telephone"] = telephone.get("/api/reglages").json()
    autre = appareil("192.168.1.77")
    autre.get("/api/menu")
    demande = next(
        b
        for b in client.get("/api/menu").json()["bandeaux"]
        if b["id"].startswith("demande_acces_")
    )
    refuser = next(a for a in demande["actions"] if a["texte"] == "Refuser")
    contrat["POST /api/appareils/{id}/refuser"] = client.post(refuser["post"]).json()
    contrat["GET /api/appareils/moi#refuse"] = autre.get("/api/appareils/moi").json()
    retirer = contrat["GET /api/reglages#appareil_accepte"]["etat"]["appareils"]["appareils"][0]
    contrat["POST /api/appareils/{id}/retirer"] = client.post(retirer["actions"][0]["post"]).json()


def _etape_objets(client, contrat: dict) -> None:
    """L'étape Objets ne défait rien. Un projet neuf dont la liste reproposée ferait perdre un choix (un objet décoché
    que Claude ne repropose pas) : elle attend, avec « Reproposer » et « Annuler ». Puis le projet de `_echecs`, lancé :
    son étape Objets (la question de la case d'un objet lancé, « Ajouter · 12 crédits »), la façon d'un nom tapé, et un
    objet ajouté, ou refusé sans nom."""
    lot = client.post("/api/lots", json={"besoin": "Du matériel de pêche pour une barque."}).json()
    neuf = lot["id"]
    client.post(f"/api/lots/{neuf}/proposition")
    _faire_tourner_le_worker()
    objets = client.get(f"/api/lots/{neuf}/objets").json()["objets"]
    decor = next(o for o in objets if o["type_objet"].startswith("decor"))
    client.patch(f"/api/lots/{neuf}/objets/{decor['id']}", json={"retenu": False})
    client.patch(
        f"/api/lots/{neuf}",
        json={"besoin": "Des amphores et des caisses pour un entrepôt du port."},
    )
    client.post(f"/api/lots/{neuf}/proposition")
    _faire_tourner_le_worker()
    contrat["GET /api/lots/{id}/objets#reproposition"] = client.get(
        f"/api/lots/{neuf}/objets"
    ).json()

    lid = contrat["GET /api/lots/{id}/generation"]["lot_id"]
    contrat["GET /api/lots/{id}/objets#lance"] = client.get(f"/api/lots/{lid}/objets").json()
    contrat["POST /api/lots/{id}/estimation-ajout"] = client.post(
        f"/api/lots/{lid}/estimation-ajout", json={"nom": "Lanterne"}
    ).json()
    taille = {"largeur": 0.35, "profondeur": 0.35, "hauteur": 0.9}
    contrat["POST /api/lots/{id}/objets#422"] = client.post(
        f"/api/lots/{lid}/objets", json={"nom": " ", "dimensions": taille}
    ).json()
    contrat["POST /api/lots/{id}/objets"] = client.post(
        f"/api/lots/{lid}/objets", json={"nom": "Lanterne", "dimensions": taille, "prix": 12}
    ).json()


def _figer_les_tests(valeur) -> None:
    """Le texte daté d'un dernier test (« Introuvable · testé à 10 h 00 ») dépend du fuseau de la machine : figé."""
    if isinstance(valeur, list):
        for element in valeur:
            _figer_les_tests(element)
    elif isinstance(valeur, dict):
        if valeur.get("teste_le") and "texte" in valeur and "etat" in valeur:
            valeur["texte"] = f"{valeur['etat']} · {TESTE_FIGE}"
        for element in valeur.values():
            _figer_les_tests(element)


# L'heure d'une décision déjà prise (« Déjà gardé à 8 h 00 »), à l'horloge de la machine : figée comme TESTE_FIGE.
_DECISION_DATEE = re.compile(r"(Déjà (?:gardé|jeté)) (?:le [^·:]+? )?à \d{1,2} h \d{2}")
DECISION_FIGEE = r"\1 à 8 h 00"


def _figer_les_decisions(valeur):
    """« Déjà gardé à 10 h 12 » dépend du fuseau de la machine : figé."""
    if isinstance(valeur, str):
        return _DECISION_DATEE.sub(DECISION_FIGEE, valeur)
    if isinstance(valeur, list):
        return [_figer_les_decisions(v) for v in valeur]
    if isinstance(valeur, dict):
        return {k: _figer_les_decisions(v) for k, v in valeur.items()}
    return valeur


def normaliser(contrat: dict) -> dict:
    """Fige ce qui dépend du jour (texte de renouvellement de la jauge) et de la machine (durée d'une tâche, poids
    d'un .zip : sa compression dépend de la zlib de la machine ; l'heure locale d'un dernier test).
    """
    from api.services import pack

    contrat = _figer_les_decisions(copy.deepcopy(contrat))
    _figer_les_tests(contrat)
    for cle, valeur in contrat.items():
        if isinstance(valeur, dict) and isinstance(valeur.get("pack"), dict):
            if valeur["pack"].get("poids_octets"):
                valeur["pack"]["poids_octets"] = POIDS_ZIP_FIGE
                valeur["pack"]["poids"] = pack.poids(POIDS_ZIP_FIGE)
            for autre in valeur.get("autres_packs") or []:
                autre["poids"] = pack.poids(POIDS_ZIP_FIGE)
        if (
            cle.startswith("GET /api/taches/")
            and isinstance(valeur.get("resultat"), dict)
            and "duree_s" in valeur["resultat"]
        ):
            valeur["resultat"]["duree_s"] = 1.0
        if (
            cle.startswith("GET /api/menu")
            and isinstance(valeur.get("credits"), dict)
            and valeur["credits"].get("renouvellement")
        ):
            valeur["credits"]["renouvellement"] = RENOUVELLEMENT_FIGE
    return contrat


def ecrire(chemin: Path = CHEMIN_CONTRAT) -> Path:
    chemin.write_text(json.dumps(generer(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return chemin


if __name__ == "__main__":
    if "--ecrire" in sys.argv:
        print(f"écrit : {ecrire()}")
    else:
        print(json.dumps(generer(), ensure_ascii=False, indent=2))
