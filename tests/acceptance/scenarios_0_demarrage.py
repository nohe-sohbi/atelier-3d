"""Démarrage : l'app s'ouvre et trouve ses outils."""

from tests.acceptance.acceptance_banc import attendu, phrase

THEME = "Démarrage"


@phrase(
    "D-01",
    "L'app démarre : sa santé répond « ok », sa base se lit et Blender est trouvé.",
)
def test_l_app_demarre(atelier):
    sante = atelier.lire("/sante")
    attendu(
        sante["statut"] == "ok",
        f"la santé de l'app devrait être « ok », elle est « {sante['statut']} »",
    )
    attendu(
        sante["db"] == "ok", f"la base devrait se lire, la santé dit « {sante['db']} »"
    )
    attendu(
        sante["blender"] is True,
        "Blender devrait être trouvé (la doublure est au PATH), la santé dit non",
    )
