"""Rien n'est payé deux fois : un geste qui dépense, envoyé deux fois au même instant (un double clic, deux onglets,
le téléphone et l'ordinateur), ne part qu'une fois. Les gestes que les phrases ne jouent pas.

Les deux envois partent ensemble (une barrière), chacun dans son fil, par le client de l'API, comme deux onglets ; la
base attend un peu avant chaque instruction pendant les envois (un disque occupé), pour que les deux se croisent
dans l'app quel que soit l'instant où chacun y arrive.
"""

from __future__ import annotations

import sqlite3
import sys
import threading
import time

import pytest

from api import db
from api.adapters import get_meshy
from tests.api.test_derniers_tests import (
    _projet_en_echec_faute_de_blender,
    _regler,
    outils_factices,  # noqa: F401 - la fixture des outils
)
from tests.api.test_references import _worker_tourne
from tests.api.test_validation import _projet

LENT_S = 0.005  # avant chaque instruction SQL, pendant les envois


@pytest.fixture
def en_meme_temps(monkeypatch):
    """Envoie `fois` fois la même requête au même instant ; renvoie les réponses (code, corps), dans l'ordre des
    fils. Une erreur que l'app n'a pas rattrapée est une réponse 500 avec son nom."""
    lent = threading.Event()
    vrai = sqlite3.connect

    def connect(*args, **kwargs):
        conn = vrai(*args, **kwargs)
        conn.set_trace_callback(lambda _instruction: lent.is_set() and time.sleep(LENT_S))
        return conn

    monkeypatch.setattr(sqlite3, "connect", connect)

    def envoyer(client, methode: str, chemin: str, fois: int = 2, **kwargs) -> list[tuple]:
        barriere = threading.Barrier(fois)
        reponses: list[tuple | None] = [None] * fois

        def un(i: int) -> None:
            barriere.wait(30)
            try:
                r = client.request(methode, chemin, **kwargs)
                reponses[i] = (r.status_code, r.json())
            # Le client de test relance l'erreur que l'app n'a pas rattrapée : elle compte comme une réponse 500.
            except Exception as e:  # noqa: BLE001
                reponses[i] = (500, f"{type(e).__name__}: {e}")

        fils = [threading.Thread(target=un, args=(i,), daemon=True) for i in range(fois)]
        intervalle = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)
        lent.set()
        try:
            for f in fils:
                f.start()
            for f in fils:
                f.join(60)
        finally:
            lent.clear()
            sys.setswitchinterval(intervalle)
        assert all(r is not None for r in reponses), reponses
        return reponses

    return envoyer


def _sans_erreur(reponses: list[tuple]) -> None:
    assert all(code < 500 for code, _ in reponses), reponses


def _compte(conn, sql: str, params: tuple = ()) -> int:
    return db.une(conn, sql, params)["n"]


def _images_commandees(cfg) -> int:
    taches = get_meshy(cfg).etat.charger().get("taches", {})
    return sum(1 for t in taches.values() if t["genre"] == "image")


# --- « Relancer les 2 travaux en échec » ------------------------------------------------------------------------


def test_relancer_les_travaux_en_echec_deux_fois_ne_refait_chaque_objet_qu_une_fois(
    client, conn, cfg, outils_factices, en_meme_temps  # noqa: F811 - la fixture importée
):
    _, ids = _projet_en_echec_faute_de_blender(client, conn, cfg, 2)
    _regler(client, blender=outils_factices.blender)

    reponses = en_meme_temps(client, "POST", "/api/reglages/relancer/blender")

    _sans_erreur(reponses)
    lancees = [t for code, corps in reponses if code == 200 for t in corps["taches"]]
    assert len(lancees) == 2  # une fabrication par objet, quel que soit l'envoi qui l'a faite
    for oid in ids:
        assert _compte(conn, "SELECT COUNT(*) AS n FROM essais WHERE objet_id = ?", (oid,)) == 2


# --- « Refaire par IA » ------------------------------------------------------------------------------------------


def test_refaire_par_ia_deux_fois_ne_prepare_qu_une_serie(
    client, conn, cfg, atelier, en_meme_temps
):
    lid, oid, _ = _projet(client, conn, atelier, voie="code")
    r = client.post(
        f"/api/lots/{lid}/objets/{oid}/decision", json={"decision": "jeter", "motif": "proportions"}
    )
    assert r.status_code == 200
    images = _images_commandees(cfg)

    reponses = en_meme_temps(
        client,
        "POST",
        f"/api/lots/{lid}/objets/{oid}/facon",
        json={"voie": "ia", "confirme": True, "prix": 42},
    )

    _sans_erreur(reponses)
    assert [code for code, _ in reponses].count(202) == 1, reponses
    series = "SELECT COUNT(*) AS n FROM taches WHERE objet_id = ? AND type = 'references_images'"
    assert _compte(conn, series, (oid,)) == 1
    _worker_tourne(cfg)
    assert _images_commandees(cfg) == images + 4


# --- « Choisir les looks » ---------------------------------------------------------------------------------------


def _liste_proposee(client, cfg) -> int:
    """Un projet et sa liste proposée par Claude simulé, les objets « à créer » passés par IA."""
    lid = client.post(
        "/api/lots", json={"theme": "Thème", "besoin": "Des amphores et des caisses."}
    ).json()["id"]
    client.post(f"/api/lots/{lid}/proposition")
    _worker_tourne(cfg)
    for o in client.get(f"/api/lots/{lid}/objets").json()["objets"]:
        if o["voie"] == "a_creer":
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"voie": "ia"})
    return lid


def test_choisir_les_looks_deux_fois_ne_demande_qu_une_serie_par_objet(
    client, conn, cfg, en_meme_temps
):
    lid = _liste_proposee(client, cfg)
    bouton = client.get(f"/api/lots/{lid}/objets").json()["looks"]

    reponses = en_meme_temps(client, "POST", f"/api/lots/{lid}/valider-brief", json=bouton["corps"])

    _sans_erreur(reponses)
    assert [code for code, _ in reponses] == [200, 200], reponses
    series = db.toutes(
        conn,
        "SELECT objet_id, COUNT(*) AS n FROM taches WHERE lot_id = ? AND type IN "
        "('references_images', 'references_variantes') GROUP BY objet_id",
        (lid,),
    )
    assert series and all(s["n"] == 1 for s in series), series
    validee = "SELECT COUNT(*) AS n FROM evenements WHERE type = 'brief_valide' AND lot_id = ?"
    assert _compte(conn, validee, (lid,)) == 1
    _worker_tourne(cfg)
    ia = sum(
        1
        for o in client.get(f"/api/lots/{lid}/references").json()["objets"]
        if o["genre"] == "images"
    )
    assert _images_commandees(cfg) == 4 * ia


# --- « Garder », « Corriger » ------------------------------------------------------------------------------------


def test_garder_deux_fois_ne_garde_qu_une_fois(client, conn, atelier, en_meme_temps):
    lid, oid, _ = _projet(client, conn, atelier)

    reponses = en_meme_temps(
        client, "POST", f"/api/lots/{lid}/objets/{oid}/decision", json={"decision": "garder"}
    )

    # Les deux répondent sans erreur ; le second dit que l'objet est déjà gardé, et quand.
    assert [code for code, _ in reponses] == [200, 200], reponses
    assert sorted(bool(corps["deja"]) for _, corps in reponses) == [False, True]
    assert all(corps["etat"] == "garde" for _, corps in reponses)
    deja = next(corps["annonce"] for _, corps in reponses if corps["deja"])
    assert deja.startswith("Déjà gardé à ")
    gardes = "SELECT COUNT(*) AS n FROM evenements WHERE type = 'objet_garde' AND objet_id = ?"
    assert _compte(conn, gardes, (oid,)) == 1


def test_corriger_deux_fois_ne_commande_qu_une_serie(client, conn, cfg, atelier, en_meme_temps):
    lid, oid, _ = _projet(client, conn, atelier)
    images = _images_commandees(cfg)

    reponses = en_meme_temps(
        client,
        "POST",
        f"/api/lots/{lid}/objets/{oid}/decision",
        json={"decision": "corriger", "texte": "Le col est trop large."},
    )

    _sans_erreur(reponses)
    assert sorted(code for code, _ in reponses) == [200, 409], reponses
    refus = next(corps["erreur"] for code, corps in reponses if code == 409)
    assert refus == "Corriger : cet objet est déjà reparti au Look"
    series = "SELECT COUNT(*) AS n FROM taches WHERE objet_id = ? AND type = 'references_images'"
    assert _compte(conn, series, (oid,)) == 1
    _worker_tourne(cfg)
    assert _images_commandees(cfg) == images + 4


# --- La planche d'un style ---------------------------------------------------------------------------------------


def test_dessiner_la_planche_deux_fois_ne_dessine_qu_une_planche(client, conn, cfg, en_meme_temps):
    from tests.api.test_styles_relecture import _nouveau

    style = _nouveau(client)

    reponses = en_meme_temps(client, "POST", f"/api/styles/{style['id']}/planche")

    assert [code for code, _ in reponses] == [202, 202], reponses
    assert len({corps["tache_id"] for _, corps in reponses}) == 1
    planches = "SELECT COUNT(*) AS n FROM taches WHERE type = 'planche_style'"
    assert _compte(conn, planches) == 1
    _worker_tourne(cfg)
    assert _images_commandees(cfg) == len(style["objets_planche"][:6])


def test_refaire_une_image_de_la_planche_deux_fois_ne_la_commande_qu_une_fois(
    client, conn, cfg, en_meme_temps
):
    from tests.api.test_styles_relecture import _nouveau

    style = _nouveau(client)
    client.post(f"/api/styles/{style['id']}/planche")
    _worker_tourne(cfg)
    image = client.get(f"/api/styles/{style['id']}").json()["planche"][0]
    images = _images_commandees(cfg)

    reponses = en_meme_temps(
        client, "POST", f"/api/styles/{style['id']}/planche/{image['id']}/refaire"
    )

    assert [code for code, _ in reponses] == [202, 202], reponses
    assert len({corps["tache_id"] for _, corps in reponses}) == 1
    _worker_tourne(cfg)
    assert _images_commandees(cfg) == images + 1


# --- « Proposer la liste » ---------------------------------------------------------------------------------------


def test_proposer_la_liste_deux_fois_n_appelle_claude_qu_une_fois(client, conn, en_meme_temps):
    lid = client.post("/api/lots", json={"theme": "Thème", "besoin": "Des amphores."}).json()["id"]

    reponses = en_meme_temps(client, "POST", f"/api/lots/{lid}/proposition")

    assert [code for code, _ in reponses] == [202, 202], reponses
    assert len({corps["tache_id"] for _, corps in reponses}) == 1
    demandes = "SELECT COUNT(*) AS n FROM taches WHERE type = 'proposer_liste' AND lot_id = ?"
    assert _compte(conn, demandes, (lid,)) == 1


# --- « + Ajouter un objet » ---------------------------------------------------------------------------------------


def test_ajouter_un_objet_deux_fois_n_ajoute_qu_un_objet(client, conn, cfg, atelier, en_meme_temps):
    """Le même clic sur « Ajouter · 12 crédits » parti deux fois (sa clé, Idempotency-Key) : un seul objet, une seule
    série de 4 images ; les deux envois rendent le même objet. Un autre clic (une autre clé) en ajoute un autre.
    """
    lid, _, _ = _projet(client, conn, atelier)
    corps = {"nom": "Lanterne", "dimensions": {"largeur": 0.35, "profondeur": 0.35, "hauteur": 0.9}}
    images = _images_commandees(cfg)

    reponses = en_meme_temps(
        client,
        "POST",
        f"/api/lots/{lid}/objets",
        json={**corps, "prix": 12},
        headers={"Idempotency-Key": "clic-1"},
    )

    _sans_erreur(reponses)
    assert [code for code, _ in reponses] == [201, 201], reponses
    assert len({corps_["ajoute"]["objet_id"] for _, corps_ in reponses}) == 1
    lanternes = "SELECT COUNT(*) AS n FROM objets WHERE lot_id = ? AND nom = 'Lanterne'"
    assert _compte(conn, lanternes, (lid,)) == 1
    series = "SELECT COUNT(*) AS n FROM taches WHERE lot_id = ? AND type = 'references_images'"
    assert _compte(conn, series, (lid,)) == 1
    _worker_tourne(cfg)
    assert _images_commandees(cfg) == images + 4

    autre = client.post(
        f"/api/lots/{lid}/objets",
        json={**corps, "prix": 12},
        headers={"Idempotency-Key": "clic-2"},
    )
    assert autre.status_code == 201 and _compte(conn, lanternes, (lid,)) == 2
