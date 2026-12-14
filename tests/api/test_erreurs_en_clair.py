"""L'erreur d'une tâche se dit en français, sans nom d'erreur interne : la liste des tâches, son journal et la
notification d'un échec la lisent ainsi ; le texte brut reste en base."""

import pytest

from api.services import taches


@pytest.mark.parametrize(
    ("brute", "en_clair"),
    [
        (
            "DelaiDepasse: Blender ne finit pas « finir » (délai dépassé : 900 s)",
            "Blender a mis trop de temps (délai dépassé)",
        ),
        (
            "MeshyEnRetard: Meshy ne finit pas (délai dépassé)",
            "Meshy a mis trop de temps (délai dépassé)",
        ),
        (
            "RuntimeError: Error: Bad GLB: file size doesn't match",
            "Blender s'est arrêté sur une erreur",
        ),
        ("httpx.ConnectError: [Errno 111] Connection refused", "le service ne répond pas"),
        ("KeyError: 'nom'", "une erreur inattendue s'est produite"),
        # Un message que l'app a écrit elle-même se lit tel quel, sans le nom de l'erreur.
        (
            "RuntimeError: réponse de Claude inexploitable : objet 2 : nom manquant",
            "réponse de Claude inexploitable : objet 2 : nom manquant",
        ),
        ("Meshy refuse : crédits insuffisants", "Meshy refuse : crédits insuffisants"),
        (None, None),
    ],
)
def test_une_erreur_de_tache_se_dit_en_francais(brute, en_clair):
    assert taches.en_clair(brute) == en_clair


def test_une_tentative_echouee_se_dit_sans_nom_d_erreur(conn):
    tid = taches.creer_tache(conn, "finir_ia", "blender", max_tentatives=2)
    taches.prendre_tache(conn, "blender", "test", 1)
    taches.echouer_tache(
        conn, tid, "DelaiDepasse: Blender ne finit pas « finir » (délai dépassé : 900 s)", 0
    )
    journal = conn.execute(
        "SELECT titre, texte FROM evenements WHERE tache_id = ? AND type = 'tache_relancee'", (tid,)
    ).fetchone()
    # Le journal dit le travail, puis ce qui lui arrive, sans le mot « tâche ».
    assert journal["titre"] == "Finition d'un objet fait par IA (Blender) : relancé"
    assert journal["texte"].startswith(
        "Tentative 1 échouée : Blender a mis trop de temps (délai dépassé)."
    )
    # Le texte brut reste en base, pour qui le cherche.
    assert taches.lire_tache(conn, tid)["erreur"].startswith("DelaiDepasse: ")
