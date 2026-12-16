"""« Relances automatiques » va de 0 à 3 et dit son prix ; les nouvelles tentatives d'un travail n'en dépendent pas."""

from __future__ import annotations

from api import config as cfgmod
from api.adapters.meshy.simule import MeshySimule
from api.services import taches
from tests.conftest import ecrire_config

NOTE = (
    "Un objet fait par IA qui rate ses contrôles est recommandé à Meshy : 30 crédits chaque fois."
)


def test_un_reglage_d_avant_a_4_ou_5_se_lit_comme_3(client, atelier):
    for avant in (4, 5):
        ecrire_config(atelier.config, lambda c, n=avant: c["files"].update(relances_max=n))
        corps = client.get("/api/reglages").json()
        assert corps["files"]["relances_max"] == 3
        assert cfgmod.relances_max(cfgmod.charger()) == 3
        # La page, réenregistrée telle que l'écran l'a lue, passe sans migration : elle n'y a rien changé, le réglage
        # d'avant reste tel quel dans le fichier, et se lit toujours comme 3.
        corps.pop("etat")
        assert client.put("/api/reglages", json=corps).status_code == 200
        assert cfgmod.relances_max(cfgmod.charger()) == 3
        assert cfgmod.charger()["files"]["relances_max"] == avant
        # La page entière, sans ce qu'elle a lu : elle écrit ce qu'elle montre.
        corps.pop("lu")
        assert client.put("/api/reglages", json=corps).status_code == 200
        assert cfgmod.charger()["files"]["relances_max"] == 3


def test_les_tentatives_d_un_travail_ne_dependent_pas_des_relances(conn, atelier):
    for relances in (0, 1, 3, 5):
        ecrire_config(atelier.config, lambda c, n=relances: c["files"].update(relances_max=n))
        tid = taches.creer_tache(conn, "attendre", "api", cfg=cfgmod.charger())
        assert taches.lire_tache(conn, tid)["max_tentatives"] == 4, relances


def test_la_note_des_relances_dit_leur_prix_au_tarif_de_meshy(client, monkeypatch):
    assert client.get("/api/reglages").json()["etat"]["notes"]["files.relances_max"] == NOTE
    monkeypatch.setattr(MeshySimule, "credits_3d", 1)
    assert client.get("/api/reglages").json()["etat"]["notes"]["files.relances_max"] == (
        "Un objet fait par IA qui rate ses contrôles est recommandé à Meshy : 1 crédit chaque fois."
    )
