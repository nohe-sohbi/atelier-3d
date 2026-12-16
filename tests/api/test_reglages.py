import copy

import yaml

from api import config as cfgmod
from tests.conftest import ecrire_config

CLES_SERVICES = {"meshy", "claude", "comfyui", "itchio"}


def _cles_en_clair(obj) -> list:
    """Toute clé nommée exactement cle_api dans la réponse."""
    if isinstance(obj, dict):
        return [k for k in obj if k == "cle_api"] + [
            c for v in obj.values() for c in _cles_en_clair(v)
        ]
    if isinstance(obj, list):
        return [c for v in obj for c in _cles_en_clair(v)]
    return []


def _base(client):
    """La page entière, sans ce qu'elle a lu (`lu`) : tout ce qui est envoyé s'écrit, comme une page envoyée entière
    avant que l'écran n'envoie que ce qui a changé (tests/api/test_reglages_changes.py)."""
    r = client.get("/api/reglages")
    assert r.status_code == 200
    j = r.json()
    j.pop("etat")
    j.pop("lu")
    return j


def test_get_structure(client):
    j = client.get("/api/reglages").json()
    assert set(j["services"]) == CLES_SERVICES
    m = j["services"]["meshy"]
    assert m == {
        "mode": "simule",
        "cle_api_definie": False,
        "cle_api_apercu": "",
        "credits_mensuels": 1000,
        "plafond_mensuel_credits": 1000,
        "renouvellement_jour": 1,
        "alerte_pct": 80,
    }
    assert j["services"]["claude"]["modele"] == "claude-sonnet-5-5"
    assert j["services"]["claude"]["plafond_mensuel_usd"] == 5.0
    assert j["services"]["comfyui"] == {
        "mode": "simule",
        "url": "http://127.0.0.1:8188",
    }
    assert j["services"]["itchio"]["canal"] == "assets"
    assert set(j["outils"]) == {"blender", "gltf_validator", "butler"}
    assert j["bibliotheque"] == {"dossier": "assets", "purge_rejets_jours": 30}
    assert j["files"] == {"gpu": 1, "meshy": 3, "blender": 2, "relances_max": 3}
    assert j["notifications"] == {"app": True, "bureau": False}
    assert j["etat"]["meshy_solde"] == {
        "restants": 1000,
        "total": 1000,
        "utilises": 0,
        "mode": "simule",
        "texte": "1\u202f000 crédits (simulé)",
    }
    assert j["etat"]["claude_depense_mois"] == {
        "usd": 0.0,
        "appels": 0,
        "briefs": 0,
        "avis": 0,
        "appels_simules": 0,
        "sans_tarif": 0,
    }  # suivi des coûts (étape 4) : rien dépensé
    assert not _cles_en_clair(j)


def test_put_masque_les_cles(client, atelier):
    corps = _base(client)
    corps["services"]["meshy"]["cle_api"] = "msy-secret-ab12"
    corps["services"]["claude"]["cle_api"] = "sk-ant-secret-zz99"
    r = client.put("/api/reglages", json=corps)
    assert r.status_code == 200, r.text
    j = r.json()
    attendu = {k: v for k, v in corps["services"]["meshy"].items() if k != "cle_api"}
    assert j["services"]["meshy"] == {
        **attendu,
        "cle_api_definie": True,
        "cle_api_apercu": "••••ab12",
    }
    assert not _cles_en_clair(j)
    assert "secret" not in r.text
    assert j["services"]["claude"]["cle_api_apercu"] == "••••zz99"
    local = yaml.safe_load(atelier.config.read_text(encoding="utf-8"))
    assert local["services"]["meshy"]["cle_api"] == "msy-secret-ab12"
    assert "secret" not in client.get("/api/reglages").text


def test_put_cle_absente_ou_vide_inchangee_null_efface(client, atelier):
    corps = _base(client)
    corps["services"]["itchio"]["cle_api"] = "itch-1234"
    client.put("/api/reglages", json=corps)

    sans = copy.deepcopy(corps)
    sans["services"]["itchio"].pop("cle_api")
    assert (
        client.put("/api/reglages", json=sans).json()["services"]["itchio"]["cle_api_definie"]
        is True
    )

    vide = copy.deepcopy(corps)
    vide["services"]["itchio"]["cle_api"] = ""
    assert (
        client.put("/api/reglages", json=vide).json()["services"]["itchio"]["cle_api_definie"]
        is True
    )
    assert (
        yaml.safe_load(atelier.config.read_text())["services"]["itchio"]["cle_api"] == "itch-1234"
    )

    nul = copy.deepcopy(corps)
    nul["services"]["itchio"]["cle_api"] = None
    j = client.put("/api/reglages", json=nul).json()["services"]["itchio"]
    assert j["cle_api_definie"] is False and j["cle_api_apercu"] == ""
    assert yaml.safe_load(atelier.config.read_text())["services"]["itchio"]["cle_api"] == ""


def test_put_valeurs_conservees_et_relues(client, atelier):
    corps = _base(client)
    corps["services"]["meshy"].update(
        {
            "renouvellement_jour": 15,
            "alerte_pct": 90,
            "credits_mensuels": 2000,
            "plafond_mensuel_credits": 1500,
        }
    )
    # Passer en réel demande un test réussi de la clé (tests/api/test_reel.py) : le mode reste simulé ici.
    corps["services"]["claude"].update({"modele": "claude-haiku-5-5", "plafond_mensuel_usd": 2.5})
    corps["files"].update({"gpu": 1, "meshy": 5, "blender": 1, "relances_max": 1})
    corps["notifications"]["bureau"] = True
    corps["outils"]["blender"]["chemin"] = "/opt/blender/blender"
    corps["bibliotheque"]["purge_rejets_jours"] = 7
    assert client.put("/api/reglages", json=corps).status_code == 200
    j = client.get("/api/reglages").json()
    for section in ("services", "files", "notifications", "outils", "bibliotheque"):
        attendu = copy.deepcopy(corps[section])
        for s in attendu.values() if section == "services" else []:
            s.pop("cle_api", None)
        assert (
            {
                k: {kk: vv for kk, vv in v.items() if not kk.startswith("cle_api")}
                for k, v in j[section].items()
            }
            == {
                k: {kk: vv for kk, vv in v.items() if not kk.startswith("cle_api")}
                for k, v in attendu.items()
            }
            if section == "services"
            else j[section] == attendu
        )
    # Le reste de l'app relit la config : limites de files et relances.
    cfg = cfgmod.charger()
    assert cfgmod.limites_files(cfg) == {"gpu": 1, "meshy": 5, "blender": 1, "api": 4}
    assert cfgmod.relances_max(cfg) == 1


def test_put_validation_422(client):
    """Une valeur hors règle est refusée, avec la phrase de sa règle sous son champ (chemin pointé) ; rien n'est
    écrit, et rien de ce qui a été envoyé ne ressort (une clé d'API)."""
    corps = _base(client)
    cas = [
        (
            "services.meshy.renouvellement_jour",
            lambda c: c["services"]["meshy"].update(renouvellement_jour=29),
        ),
        ("services.meshy.alerte_pct", lambda c: c["services"]["meshy"].update(alerte_pct=50)),
        ("services.claude.modele", lambda c: c["services"]["claude"].update(modele="gpt-9")),
        ("services.claude.mode", lambda c: c["services"]["claude"].update(mode="peut-etre")),
        ("services.comfyui.url", lambda c: c["services"]["comfyui"].update(url="pas une url")),
        ("services.itchio.canal", lambda c: c["services"]["itchio"].update(canal="")),
        ("files.gpu", lambda c: c["files"].update(gpu=0)),
        ("files.relances_max", lambda c: c["files"].update(relances_max=9)),
        (
            "bibliotheque.purge_rejets_jours",
            lambda c: c["bibliotheque"].update(purge_rejets_jours=-1),
        ),
    ]
    for champ, modif in cas:
        c = copy.deepcopy(corps)
        c["services"]["claude"][
            "cle_api"
        ] = "sk-ant-secret-zz99"  # une clé dans un corps refusé ne doit jamais ressortir
        modif(c)
        r = client.put("/api/reglages", json=c)
        assert r.status_code == 422, (champ, r.text)
        j = r.json()
        assert list(j["champs"]) == [champ] and j["champs"][champ], (champ, j)
        assert j["erreur"] == j["champs"][champ] and j["detail"] is None
        assert "Valeurs invalides" not in r.text and "secret" not in r.text
    # Rien n'a été écrit entre-temps.
    assert client.get("/api/reglages").json()["files"] == corps["files"]


def test_tester_services_simules(client, conn):
    """En simulé, rien n'est relié : le test le dit, pastille grise, jamais « Connecté » ni un échec au journal."""
    for service in ("meshy", "claude", "comfyui", "itchio", "butler"):
        j = client.post(f"/api/reglages/tester/{service}").json()
        assert j["ok"] is None and j["etat"] == "Simulé · rien n'est relié", (
            service,
            j,
        )
        assert j["message"] and isinstance(j["details"], dict)
        assert "Connecté" not in j["message"] and "Joignable" not in j["message"]
    assert not conn.execute(
        "SELECT 1 FROM evenements WHERE type = 'test_connexion_echec'"
    ).fetchall()
    assert client.post("/api/reglages/tester/meshy").json()["details"]["solde"] == {
        "restants": 1000,
        "total": 1000,
    }
    assert (
        "claude-sonnet-5-5"
        in client.post("/api/reglages/tester/claude").json()["details"]["modeles"]
    )
    assert client.post("/api/reglages/tester/comfyui").json()["details"]["vram_total_mo"] > 0
    assert client.post("/api/reglages/tester/inconnu").status_code == 422


def test_tester_blender_sans_chemin(client):
    j = client.post("/api/reglages/tester/blender").json()
    assert j["ok"] is False and j["etat"] == "Introuvable" and "suggestion" in j["details"]
    assert client.get("/api/sante").json()["blender"] is False
    etat = client.get("/api/reglages").json()["etat"]["outils"]
    assert set(etat) == {"blender", "gltf_validator", "butler", "git_lfs"}
    assert etat["blender"]["present"] is False and "suggestion" in etat["blender"]


def test_tester_gltf_validator_introuvable(client):
    corps = _base(client)
    corps["outils"]["gltf_validator"]["chemin"] = "/chemin/qui/nexiste/pas"
    client.put("/api/reglages", json=corps)
    j = client.post("/api/reglages/tester/gltf_validator").json()
    assert j["ok"] is False and j["etat"] == "Introuvable" and "introuvable" in j["message"]


def test_reel_sans_cle_ne_casse_pas_la_route(client, conn, atelier):
    # Une config d'avant, passée en réel sans clé (« Enregistrer » le refuse aujourd'hui sans test réussi de la clé).
    ecrire_config(atelier.config, lambda c: c["services"]["meshy"].update(mode="reel"))
    j = client.get("/api/reglages").json()
    assert j["etat"]["meshy_solde"] is None
    assert client.post("/api/reglages/tester/meshy").json()["ok"] is False
    assert conn.execute("SELECT 1 FROM evenements WHERE type = 'meshy_injoignable'").fetchall()
    assert client.get("/api/menu").json()["credits"] is None  # même source que la jauge du menu


def test_section_vide_dans_le_yaml_ne_casse_rien(client, atelier):
    """`blender:` laissé sans rien dessous à la main : les défauts s'appliquent, l'API répond."""
    texte = atelier.config.read_text(encoding="utf-8").replace('  chemin: ""\n', "", 1)
    assert "blender:\n\ngltf" in texte or "blender:\n" in texte
    atelier.config.write_text(texte, encoding="utf-8")
    assert client.get("/api/sante").status_code == 200
    r = client.get("/api/reglages")
    assert r.status_code == 200 and r.json()["outils"]["blender"] == {"chemin": ""}
    corps = _base(client)
    assert client.put("/api/reglages", json=corps).status_code == 200
