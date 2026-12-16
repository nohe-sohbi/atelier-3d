"""Le fichier des réglages (config.local.yaml) : « Enregistrer » garde ses explications écrites à la main et sa mise
en forme, et n'y change que les valeurs touchées."""

from __future__ import annotations

import difflib

import yaml

from api import chemins
from api import config as cfgmod

CHEMIN_WINDOWS = r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
AUTRE_CHEMIN_WINDOWS = r"D:\Outils\Blender 5.2\blender.exe"


def _exemple() -> str:
    return chemins.chemin_config_exemple().read_text(encoding="utf-8")


def _differences(avant: str, apres: str) -> list[str]:
    """Les lignes changées, retirées (« - ») puis écrites (« + »)."""
    return [
        ligne
        for ligne in difflib.ndiff(avant.splitlines(), apres.splitlines())
        if ligne.startswith(("- ", "+ "))
    ]


def _enregistrer(client, **changements) -> None:
    page = client.get("/api/reglages").json()
    corps: dict = {"lu": {}}
    for chemin, valeur in changements.items():
        chemin = chemin.replace("__", ".")
        *sections, champ = chemin.split(".")
        cible = corps
        for cle in sections:
            cible = cible.setdefault(cle, {})
        cible[champ] = valeur
        corps["lu"][chemin] = page["lu"][chemin]
    r = client.put("/api/reglages", json=corps)
    assert r.status_code == 200, r.text


def test_enregistrer_ne_change_que_la_valeur_touchee(client, atelier):
    avant = _exemple().replace('  chemin: ""', '  chemin: "blender"', 1)
    atelier.config.write_text(avant, encoding="utf-8")
    _enregistrer(client, services__meshy__alerte_pct=90)
    apres = atelier.config.read_text(encoding="utf-8")
    # Une seule ligne change, son explication gardée ; aucune en-tête n'est ajoutée.
    assert _differences(avant, apres) == [
        "-     alerte_pct: 80 # 80, 90 ou 0 (ne pas prévenir)",
        "+     alerte_pct: 90 # 80, 90 ou 0 (ne pas prévenir)",
    ]
    # Enregistrer sans rien changer ne touche à rien.
    _enregistrer(client)
    assert atelier.config.read_text(encoding="utf-8") == apres


def test_une_valeur_nouvelle_se_range_au_bout_de_sa_section(client, atelier):
    # Un fichier d'avant, sans « Relances automatiques » ni « Plafond Meshy ».
    avant = _exemple().replace("  relances_max: 3\n", "", 1)
    atelier.config.write_text(avant, encoding="utf-8")
    _enregistrer(client, files__relances_max=1, services__meshy__plafond_mensuel_credits=500)
    apres = atelier.config.read_text(encoding="utf-8")
    assert _differences(avant, apres) == [
        "+     plafond_mensuel_credits: 500",
        "+   relances_max: 1",
    ]
    # Chacune à la fin de sa section, avant la ligne vide qui la sépare de la suivante.
    assert "  blender: 2\n  relances_max: 1\n\nnotifications:" in apres
    assert (
        "    alerte_pct: 80 # 80, 90 ou 0 (ne pas prévenir)\n    plafond_mensuel_credits: 500\n"
        in apres
    )
    assert cfgmod.relances_max(cfgmod.charger()) == 1


def test_un_chemin_windows_garde_ses_guillemets_simples(atelier):
    # Comme la consigne du fichier le demande : entre guillemets simples, pour garder les antislashs.
    avant = _exemple().replace('  chemin: ""', f"  chemin: '{CHEMIN_WINDOWS}'", 1)
    atelier.config.write_text(avant, encoding="utf-8")
    cfg = cfgmod.charger()
    assert cfg["blender"]["chemin"] == CHEMIN_WINDOWS
    cfg["blender"]["chemin"] = AUTRE_CHEMIN_WINDOWS
    cfgmod.enregistrer(cfg)
    apres = atelier.config.read_text(encoding="utf-8")
    assert _differences(avant, apres) == [
        f"-   chemin: '{CHEMIN_WINDOWS}'",
        f"+   chemin: '{AUTRE_CHEMIN_WINDOWS}'",
    ]
    assert yaml.safe_load(apres)["blender"]["chemin"] == AUTRE_CHEMIN_WINDOWS


def test_sans_fichier_l_enregistrement_part_de_l_exemple_et_de_ses_explications(atelier):
    atelier.config.unlink()
    cfg = cfgmod.charger()
    cfg["services"]["meshy"]["alerte_pct"] = 0
    cfgmod.enregistrer(cfg)
    apres = atelier.config.read_text(encoding="utf-8")
    assert _differences(_exemple(), apres) == [
        "-     alerte_pct: 80 # 80, 90 ou 0 (ne pas prévenir)",
        "+     alerte_pct: 0  # 80, 90 ou 0 (ne pas prévenir)",
    ]


def test_un_fichier_ecrit_sans_explications_reste_lisible(atelier):
    """Un fichier écrit d'un bloc, sans commentaire (une version d'avant, le banc des scénarios) : les valeurs touchées
    changent, le reste est relu tel quel."""
    atelier.config.write_text(
        yaml.safe_dump(
            {"blender": {"chemin": "blender"}, "services": {"meshy": {"mode": "simule"}}},
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    cfg = cfgmod.charger()
    cfg["services"]["meshy"]["alerte_pct"] = 90
    cfg["services"]["meshy"]["cle_api"] = "clé-é"
    cfgmod.enregistrer(cfg)
    assert yaml.safe_load(atelier.config.read_text(encoding="utf-8")) == {
        "blender": {"chemin": "blender"},
        "services": {"meshy": {"mode": "simule", "cle_api": "clé-é", "alerte_pct": 90}},
    }
