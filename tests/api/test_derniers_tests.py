"""Réglages : le dernier test de chaque outil et de chaque service, gardé et daté ; « Tester » essaie ce qui est
tapé ; « Utiliser » ; « Relancer les N travaux en échec » ; le bandeau de Blender à l'accueil.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from subprocess import CompletedProcess
from types import SimpleNamespace

import pytest

from api import db
from api.adapters import get_meshy
from api.adapters.meshy.reel import MeshyReel
from api.adapters.meshy.simule import MeshySimule
from api.resultat import resultat_test
from api.services import derniers_tests, fabrication, outils, reprises, taches
from tests.api.test_echecs import (
    _carte,
    _finition_echouee,
    _generer,
    _objet_recu,
)
from tests.api.test_fabrication_ia import BESOIN, _worker_tourne

DATE = r"testé à (\d|1\d|2[0-3]) h [0-5]\d"
UTILISER = "Utiliser"
SIMULE = "Simulé · rien n'est relié"
RELANCER_1 = "Relancer le travail en échec"
RELANCER_2 = "Relancer les 2 travaux en échec"
ENSUITE = "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus."
ENSUITE_PAR_OBJET = "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus par objet."


def _sortie(texte: str):
    def lancer(args, timeout, cwd=None):
        return CompletedProcess(args, 0, stdout=texte, stderr="")

    return lancer


@pytest.fixture
def outils_factices(atelier, monkeypatch):
    """Un Blender et un vérificateur de fichiers qui répondent sans rien lancer : un fichier à leur chemin, et leur
    version lue d'une sortie doublée. Donne leurs chemins, et le journal des tests lancés.
    """
    dossier = atelier.racine / "outils"
    dossier.mkdir()
    for nom in ("blender", "gltf_validator"):
        (dossier / nom).write_text("")
    blender, gltf = outils.tester_blender, outils.tester_gltf_validator
    lances: list[str] = []

    def tester_blender(cfg):
        lances.append("blender")
        return blender(cfg, lancer=_sortie("Blender 5.2.2 LTS"))

    def tester_gltf(cfg):
        lances.append("gltf_validator")
        return gltf(cfg, lancer=_sortie("2.0.0-dev.3.10"))

    monkeypatch.setattr(outils, "tester_blender", tester_blender)
    monkeypatch.setattr(outils, "tester_gltf_validator", tester_gltf)
    return SimpleNamespace(
        blender=str(dossier / "blender"),
        gltf_validator=str(dossier / "gltf_validator"),
        lances=lances,
    )


def _regler(client, **chemins) -> dict:
    """Réglages : ces chemins d'outils changés, puis « Enregistrer ». Renvoie l'écran tel qu'il répond."""
    corps = client.get("/api/reglages").json()
    corps.pop("etat")
    for outil, chemin in chemins.items():
        corps["outils"][outil]["chemin"] = chemin
    r = client.put("/api/reglages", json=corps)
    assert r.status_code == 200, r.text
    return r.json()


def _carte_outil(ecran: dict, outil: str) -> dict:
    return ecran["etat"]["outils"][outil]


def _boutons(ecran: dict, outil: str) -> list[str]:
    return [a["texte"] for a in _carte_outil(ecran, outil)["actions"]]


# --- le dernier test, daté ----------------------------------------------------------------------------------


def test_enregistrer_un_chemin_le_teste_aussitot(client, outils_factices):
    ecran = _regler(client, blender="/nulle/part/blender")
    test = _carte_outil(ecran, "blender")["test"]
    assert (test["etat"], test["ok"]) == ("Introuvable", False)
    assert re.fullmatch(f"Introuvable · {DATE}", test["texte"])
    assert "/nulle/part/blender" in test["message"]

    ecran = _regler(client, blender=outils_factices.blender)
    test = _carte_outil(ecran, "blender")["test"]
    assert (test["etat"], test["ok"]) == ("Trouvé", True)
    assert re.fullmatch(f"Trouvé · {DATE}", test["texte"])
    assert test["message"] == "Blender 5.2.2 LTS" and test["teste_le"].endswith("Z")
    # Le vérificateur de fichiers est testé du même geste, tel qu'il est enregistré.
    assert _carte_outil(ecran, "gltf_validator")["test"]["etat"] == "Introuvable"
    ecran = _regler(client, gltf_validator=outils_factices.gltf_validator)
    assert re.fullmatch(
        f"Trouvé · {DATE}", _carte_outil(ecran, "gltf_validator")["test"]["texte"]
    )
    # Les outils que l'app ne teste pas d'elle-même attendent un clic.
    assert _carte_outil(ecran, "git_lfs")["test"] == {
        "etat": "Non testé",
        "texte": "Non testé",
        "ok": None,
        "message": "",
        "teste_le": None,
    }


def test_un_chemin_vide_du_verificateur_est_introuvable_comme_a_la_fabrication(
    client, outils_factices
):
    from pipeline import validate

    ecran = _regler(client, gltf_validator="")
    assert _carte_outil(ecran, "gltf_validator")["test"]["etat"] == "Introuvable"
    assert validate.executable_gltf({"gltf_validator": {"chemin": ""}}) is None


def test_a_l_ouverture_le_test_est_refait_apres_dix_minutes(
    client, conn, outils_factices
):
    _regler(client, blender=outils_factices.blender)
    outils_factices.lances.clear()
    # Réglages rouvert tout de suite : le test gardé suffit, rien n'est relancé.
    ecran = client.get("/api/reglages").json()
    assert outils_factices.lances == []
    assert _carte_outil(ecran, "blender")["test"]["etat"] == "Trouvé"
    # Onze minutes plus tard : les deux outils sont testés de nouveau, d'eux-mêmes.
    avant = (
        (datetime.now(UTC) - timedelta(minutes=11))
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    conn.execute("UPDATE derniers_tests SET teste_le = ?", (avant,))
    ecran = client.get("/api/reglages").json()
    assert sorted(outils_factices.lances) == ["blender", "gltf_validator"]
    assert _carte_outil(ecran, "blender")["test"]["teste_le"] > avant


def test_un_test_d_un_autre_jour_dit_le_jour(monkeypatch):
    def utc(local: datetime) -> str:
        """Une heure de la machine, telle que la base la garde."""
        return (
            local.astimezone()
            .astimezone(UTC)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )

    teste_le = utc(datetime(2026, 12, 9, 9, 12))
    monkeypatch.setattr(db, "maintenant", lambda: utc(datetime(2026, 12, 9, 18, 30)))
    assert derniers_tests.quand(teste_le) == "testé à 9 h 12"
    assert (
        derniers_tests.pastille(
            {"etat": "Trouvé", "ok": True, "message": "", "teste_le": teste_le}
        )["texte"]
        == "Trouvé · testé à 9 h 12"
    )
    monkeypatch.setattr(db, "maintenant", lambda: utc(datetime(2026, 12, 10, 8, 0)))
    assert derniers_tests.quand(teste_le) == "testé le 9 déc. à 9 h 12"
    # Minuit passé de cinq minutes, le premier du mois.
    monkeypatch.setattr(db, "maintenant", lambda: utc(datetime(2027, 1, 2, 8, 0)))
    assert (
        derniers_tests.quand(utc(datetime(2027, 1, 1, 0, 5)))
        == "testé le 1er janv. à 0 h 05"
    )


# --- « Tester » : ce qui est tapé ---------------------------------------------------------------------------


def test_tester_essaie_le_chemin_tape_sans_l_enregistrer(client, conn, outils_factices):
    _regler(client, blender="/nulle/part/blender")
    # Un bon chemin tapé, pas enregistré : trouvé « à cet endroit », jamais « Trouvé ».
    r = client.post(
        "/api/reglages/tester/blender", json={"chemin": outils_factices.blender}
    ).json()
    assert (r["ok"], r["etat"], r["enregistre"]) == (
        True,
        "Trouvé à cet endroit",
        False,
    )
    assert r["message"] == "Blender 5.2.2 LTS" and "test" not in r
    # Un chemin tapé qui n'existe pas.
    r = client.post(
        "/api/reglages/tester/blender", json={"chemin": "/ailleurs/blender"}
    ).json()
    assert (r["ok"], r["etat"], r["enregistre"]) == (
        False,
        "Introuvable à cet endroit",
        False,
    )
    assert "/ailleurs/blender" in r["message"]
    # Le chemin enregistré n'a pas changé, ni sa pastille : seul son test est gardé.
    ecran = client.get("/api/reglages").json()
    assert ecran["outils"]["blender"]["chemin"] == "/nulle/part/blender"
    assert _carte_outil(ecran, "blender")["test"]["etat"] == "Introuvable"
    garde = db.une(conn, "SELECT * FROM derniers_tests WHERE nom = 'blender'")
    assert (garde["valeur"], garde["etat"]) == ("/nulle/part/blender", "Introuvable")

    # Le chemin enregistré testé au clic (tapé à l'identique, ou sans rien envoyer) : son test, gardé et daté.
    for corps in ({"chemin": "/nulle/part/blender"}, None):
        r = client.post("/api/reglages/tester/blender", json=corps).json()
        assert (r["etat"], r["enregistre"]) == ("Introuvable", True)
        assert re.fullmatch(f"Introuvable · {DATE}", r["test"]["texte"])
    # Le vérificateur de fichiers suit la même règle.
    r = client.post(
        "/api/reglages/tester/gltf_validator",
        json={"chemin": outils_factices.gltf_validator},
    ).json()
    assert (r["ok"], r["etat"], r["enregistre"]) == (
        True,
        "Trouvé à cet endroit",
        False,
    )
    r = client.post(
        "/api/reglages/tester/gltf_validator", json={"chemin": "/ailleurs/gltf"}
    ).json()
    assert (r["ok"], r["etat"]) == (False, "Introuvable à cet endroit")


def test_un_chemin_tape_et_pas_enregistre_n_est_garde_nulle_part(
    client, conn, atelier, outils_factices
):
    _regler(client, blender="/nulle/part/blender")
    tape = "/tape/jamais/enregistre/blender"

    def echecs_au_journal() -> int:
        return db.une(
            conn,
            "SELECT COUNT(*) AS n FROM evenements WHERE type = 'test_connexion_echec'",
        )["n"]

    avant = echecs_au_journal()
    r = client.post("/api/reglages/tester/blender", json={"chemin": tape})
    assert (r.json()["ok"], r.json()["enregistre"]) == (False, False)
    assert tape in r.json()["message"]  # la réponse le dit à celui qui l'a tapé
    # Ni la base (journal, derniers tests), ni le fichier de réglages, ni les écrans ne le gardent.
    for table in ("derniers_tests", "evenements"):
        lignes = json.dumps(db.toutes(conn, f"SELECT * FROM {table}"))
        assert "jamais/enregistre" not in lignes
    assert "jamais/enregistre" not in atelier.config.read_text(encoding="utf-8")
    assert "jamais/enregistre" not in client.get("/api/reglages").text
    assert "jamais/enregistre" not in client.get("/api/notifications").text
    assert echecs_au_journal() == avant

    # Le test raté du chemin enregistré, lui, reste au journal.
    r = client.post("/api/reglages/tester/blender")
    assert (r.json()["ok"], r.json()["enregistre"]) == (False, True)
    assert echecs_au_journal() == avant + 1


def test_le_dernier_test_d_un_service_est_garde_et_date(client, outils_factices):
    ecran = client.get("/api/reglages").json()
    assert ecran["etat"]["services"]["meshy"]["test"]["etat"] == "Non testé"
    # Ouvrir Réglages ne teste aucun service : seulement les deux outils gratuits à tester.
    assert sorted(outils_factices.lances) == ["blender", "gltf_validator"]

    # Meshy est simulé : rien n'est relié, et le dernier test gardé le dit aussi, daté, ni vert ni rouge.
    r = client.post("/api/reglages/tester/meshy").json()
    assert (r["ok"], r["etat"], r["enregistre"]) == (None, SIMULE, True)
    assert re.fullmatch(f"{SIMULE} · {DATE}", r["test"]["texte"])
    assert r["test"]["ok"] is None
    ecran = client.get("/api/reglages").json()
    assert ecran["etat"]["services"]["meshy"]["test"] == r["test"]
    assert ecran["etat"]["services"]["claude"]["test"]["etat"] == "Non testé"

    # Un réglage que le test n'éprouve pas change : le test reste le sien.
    corps = {k: v for k, v in ecran.items() if k != "etat"}
    corps["services"]["meshy"]["credits_mensuels"] = 2000
    ecran = client.put("/api/reglages", json=corps).json()
    assert ecran["etat"]["services"]["meshy"]["test"]["etat"] == SIMULE
    # Un réglage qu'il éprouve change : la valeur enregistrée n'a plus été testée.
    corps["services"]["meshy"]["mode"] = "reel"
    ecran = client.put("/api/reglages", json=corps).json()
    assert ecran["etat"]["services"]["meshy"]["test"]["etat"] == "Non testé"


def test_en_reel_le_dernier_test_d_un_service_dit_connecte_en_vert(client, monkeypatch):
    monkeypatch.setattr(
        MeshyReel,
        "tester_connexion",
        lambda self: resultat_test(True, "Connecté", "Meshy : 10 / 1000 crédits"),
    )
    monkeypatch.setattr(
        MeshyReel, "solde", lambda self: {"restants": 10, "total": 1000}
    )
    corps = {k: v for k, v in client.get("/api/reglages").json().items() if k != "etat"}
    corps["services"]["meshy"].update({"mode": "reel", "cle_api": "msy-cle-ab12"})
    assert client.put("/api/reglages", json=corps).status_code == 200
    r = client.post("/api/reglages/tester/meshy").json()
    assert (r["ok"], r["etat"], r["enregistre"]) == (True, "Connecté", True)
    assert re.fullmatch(f"Connecté · {DATE}", r["test"]["texte"])
    assert "imulé" not in json.dumps(r, ensure_ascii=False)


def test_une_cle_tapee_et_pas_enregistree_n_est_ecrite_nulle_part(
    client, conn, atelier, monkeypatch
):
    recues: list[str] = []

    def tester_connexion(self):
        recues.append(self._cle)
        return resultat_test(True, "Connecté", "Meshy : 10 / 1000 crédits")

    monkeypatch.setattr(MeshyReel, "tester_connexion", tester_connexion)
    r = client.post(
        "/api/reglages/tester/meshy",
        json={"mode": "reel", "cle_api": "msy-secret-zz99"},
    )
    assert r.status_code == 200 and recues == ["msy-secret-zz99"]
    j = r.json()
    assert (j["ok"], j["etat"], j["enregistre"]) == (True, "Connecté", False)
    assert "secret" not in r.text
    # Ni le fichier de réglages, ni la base, ni l'écran ne la portent ; la pastille de Meshy reste « Non testé ».
    assert "secret" not in atelier.config.read_text(encoding="utf-8")
    assert db.une(conn, "SELECT * FROM derniers_tests WHERE nom = 'meshy'") is None
    for table in ("derniers_tests", "evenements"):
        assert "secret" not in json.dumps(db.toutes(conn, f"SELECT * FROM {table}"))
    ecran = client.get("/api/reglages")
    assert "secret" not in ecran.text
    assert ecran.json()["services"]["meshy"]["mode"] == "simule"
    assert ecran.json()["etat"]["services"]["meshy"]["test"]["etat"] == "Non testé"
    # Des réglages tapés invalides sont refusés sans que la clé ressorte.
    r = client.post(
        "/api/reglages/tester/meshy",
        json={"mode": "peut-etre", "cle_api": "msy-secret-zz99"},
    )
    assert r.status_code == 422 and "secret" not in r.text


def test_la_carte_itchio_essaie_aussi_le_chemin_de_butler_tape(
    client, conn, monkeypatch
):
    from api.adapters.itchio.reel import ItchioReel

    recus: list[str] = []

    def tester_butler(self):
        recus.append(self.butler)
        return resultat_test(True, "Connecté", "butler 15.21.0")

    monkeypatch.setattr(ItchioReel, "tester_butler", tester_butler)
    r = client.post(
        "/api/reglages/tester/itchio",
        json={"mode": "reel", "compte": "mon-compte", "butler": "/opt/butler/butler"},
    ).json()
    assert recus == ["/opt/butler/butler"]
    assert (r["ok"], r["enregistre"]) == (True, False)
    # Rien n'est enregistré : butler garde son chemin, itch.io son mode, et la pastille reste « Non testé ».
    ecran = client.get("/api/reglages").json()
    assert ecran["outils"]["butler"]["chemin"] == "butler"
    assert ecran["services"]["itchio"]["mode"] == "simule"
    assert ecran["etat"]["services"]["itchio"]["test"]["etat"] == "Non testé"
    assert db.une(conn, "SELECT * FROM derniers_tests WHERE nom = 'itchio'") is None


# --- « Utiliser » -------------------------------------------------------------------------------------------


def test_utiliser_enregistre_le_chemin_trouve_et_le_teste(
    client, outils_factices, monkeypatch
):
    monkeypatch.setattr(
        outils, "detecter_blender", lambda *a, **k: outils_factices.blender
    )
    for faux in ("", "/nulle/part/blender"):  # vide, ou qui ne mène nulle part
        ecran = _regler(client, blender=faux)
        carte = _carte_outil(ecran, "blender")
        assert carte["test"]["etat"] == "Introuvable"
        assert carte["suggestion"] == outils_factices.blender
        assert carte["actions"] == [
            {
                "texte": UTILISER,
                "post": "/api/reglages/utiliser/blender",
                "corps": {"chemin": outils_factices.blender},
            }
        ]
    # Un clic : le chemin est enregistré, les autres réglages tels quels, et testé aussitôt.
    avant = {k: v for k, v in ecran.items() if k != "etat"}
    r = client.post(
        "/api/reglages/utiliser/blender", json={"chemin": outils_factices.blender}
    )
    assert r.status_code == 200, r.text
    ecran = r.json()
    assert ecran["outils"]["blender"]["chemin"] == outils_factices.blender
    carte = _carte_outil(ecran, "blender")
    assert (carte["test"]["etat"], carte["present"]) == ("Trouvé", True)
    assert carte["suggestion"] is None and carte["actions"] == []
    avant["outils"]["blender"]["chemin"] = outils_factices.blender
    assert {k: v for k, v in ecran.items() if k != "etat"} == avant
    assert client.get("/api/reglages").json()["outils"] == ecran["outils"]
    assert (
        client.post("/api/reglages/utiliser/blender", json={"chemin": ""}).status_code
        == 422
    )


# --- « Relancer les N travaux en échec » --------------------------------------------------------------------


def _projet_en_echec_faute_de_blender(client, conn, cfg, nombre: int):
    """Un projet de `nombre` objets faits par IA, reçus de Meshy, dont la finition a échoué faute de Blender (la
    config de test n'en a pas)."""
    lid = client.post("/api/lots", json={"theme": "Thème", "besoin": BESOIN}).json()[
        "id"
    ]
    client.post(f"/api/lots/{lid}/proposition")
    _worker_tourne(cfg)
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    gardes = [o for o in objets if not o["retire"] and o["voie"] in ("ia", "a_creer")][
        :nombre
    ]
    assert len(gardes) == nombre
    for o in objets:
        if o not in gardes and not o["retire"]:
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"retenu": False})
    for o in gardes:
        if o["voie"] == "a_creer":
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"voie": "ia"})
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    _worker_tourne(cfg)
    for o in client.get(f"/api/lots/{lid}/references").json()["objets"]:
        client.put(
            f"/api/lots/{lid}/objets/{o['id']}/reference",
            json={"proposition_id": o["propositions"][0]["id"]},
        )
    for tid in client.post(f"/api/lots/{lid}/lancer").json()["taches"]:
        _generer(conn, cfg, tid)
    _worker_tourne(cfg)
    ids = [o["id"] for o in gardes]
    for oid in ids:
        assert (
            _carte(client, lid, oid)["detail"]
            == "Blender est introuvable · Régler Blender"
        )
    return lid, ids


def _commandes_meshy(cfg) -> int:
    return sum(
        1
        for x in get_meshy(cfg).etat.charger()["taches"].values()
        if x["genre"] == "3d"
    )


def _essais(conn, objet_id: int) -> int:
    return db.une(
        conn, "SELECT COUNT(*) AS n FROM essais WHERE objet_id = ?", (objet_id,)
    )["n"]


def test_relancer_les_travaux_en_echec_laisse_le_retire_et_le_payant(
    client, conn, cfg, outils_factices
):
    lid, (refait, retire, payant) = _projet_en_echec_faute_de_blender(
        client, conn, cfg, 3
    )
    # L'objet reçu de Meshy du troisième n'est plus sur le disque : « Refaire » en commanderait un autre.
    essai = db.une(conn, "SELECT * FROM essais WHERE objet_id = ?", (payant,))
    (
        fabrication.dossier_essai(essai) / json.loads(essai["source_json"])["glb"]
    ).unlink()
    assert "Refaire · 30 crédits" in [
        a["texte"] for a in _carte(client, lid, payant)["actions"]
    ]

    # Tant que Blender est introuvable, rien à relancer : ni bouton, ni geste accepté.
    ecran = client.get("/api/reglages").json()
    assert _carte_outil(ecran, "blender")["test"]["etat"] == "Introuvable"
    assert _boutons(ecran, "blender") == []
    r = client.post("/api/reglages/relancer/blender")
    assert r.status_code == 409 and "Blender est introuvable" in r.json()["erreur"]

    # Blender réparé : le bouton compte les objets que « Refaire » referait sans rien payer.
    ecran = _regler(client, blender=outils_factices.blender)
    assert _boutons(ecran, "blender") == [RELANCER_2]
    assert _boutons(ecran, "gltf_validator") == []  # ils n'ont pas échoué faute de lui
    # Un objet retiré du projet n'est pas refait.
    r = client.post(f"/api/lots/{lid}/objets/{retire}/retirer", json={"confirme": True})
    assert r.status_code == 200, r.text
    ecran = client.get("/api/reglages").json()
    bouton = _carte_outil(ecran, "blender")["actions"][0]
    assert bouton == {
        "texte": RELANCER_1,
        "post": "/api/reglages/relancer/blender",
        "ensuite": ENSUITE,
    }

    commandes = _commandes_meshy(cfg)
    r = client.post(bouton["post"])
    assert r.status_code == 200, r.text
    # Une seule fabrication repart, celle de l'objet à refaire : sa finition, avec l'objet déjà reçu.
    (tid,) = r.json()["taches"]
    tache = taches.lire_tache(conn, tid)
    assert (tache["type"], tache["objet_id"]) == ("finir_ia", refait)
    assert (_essais(conn, refait), _essais(conn, retire), _essais(conn, payant)) == (
        2,
        1,
        1,
    )
    assert _commandes_meshy(cfg) == commandes  # rien n'est commandé à Meshy
    # L'écran répond sans le bouton : il ne reste rien que le geste puisse refaire.
    assert _boutons(r.json(), "blender") == []
    assert client.post("/api/reglages/relancer/blender").json()["taches"] == []
    assert _carte(client, lid, payant)["statut"] == "En échec"
    assert _carte(client, lid, retire)["retire"] is True


def test_relancer_les_travaux_marque_lus_leurs_echecs(
    client, conn, cfg, outils_factices
):
    # Deux objets en échec faute de Blender : deux notifications « … a échoué », nouvelles dans la cloche.
    _projet_en_echec_faute_de_blender(client, conn, cfg, 2)

    def notifications(type_: str) -> list[tuple[str, bool]]:
        notes = client.get("/api/notifications").json()["notifications"]
        return sorted((n["titre"], n["lu"]) for n in notes if n["type"] == type_)

    echecs = notifications("objet_echec")
    assert len(echecs) == 2 and not any(lu for _, lu in echecs)
    looks = notifications("references_pretes")
    # Blender réparé, « Relancer les 2 travaux en échec » : les deux objets repartent. Leurs échecs ne sont plus des
    # nouvelles : lus, ils restent dans la cloche. Les autres notifications ne bougent pas.
    ecran = _regler(client, blender=outils_factices.blender)
    bouton = _carte_outil(ecran, "blender")["actions"][0]
    assert bouton["texte"] == RELANCER_2
    r = client.post(bouton["post"])
    assert r.status_code == 200 and len(r.json()["taches"]) == 2
    assert notifications("objet_echec") == [(titre, True) for titre, _ in echecs]
    assert notifications("references_pretes") == looks


def _relances(client, combien: int) -> dict:
    """Réglages : « Relances automatiques » réglé à `combien`, puis « Enregistrer ». Renvoie l'écran."""
    corps = client.get("/api/reglages").json()
    corps.pop("etat")
    corps["files"]["relances_max"] = combien
    r = client.put("/api/reglages", json=corps)
    assert r.status_code == 200, r.text
    return r.json()


def test_relancer_les_travaux_dit_ce_que_l_app_peut_commander_ensuite(
    client, conn, cfg, outils_factices, monkeypatch
):
    lid, (_, retire) = _projet_en_echec_faute_de_blender(client, conn, cfg, 2)
    ecran = _regler(client, blender=outils_factices.blender)
    bouton = _carte_outil(ecran, "blender")["actions"][0]
    # Le clic ne coûte rien ; ce que l'app peut commander seule ensuite, pour chaque objet repris, se dit dessous.
    assert (bouton["texte"], bouton["ensuite"]) == (RELANCER_2, ENSUITE_PAR_OBJET)

    # Ses nombres viennent du tarif de Meshy et du réglage des relances automatiques.
    monkeypatch.setattr(MeshySimule, "credits_3d", 1)
    bouton = _carte_outil(_relances(client, 1), "blender")["actions"][0]
    assert bouton["ensuite"] == (
        "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 1 crédit, 1 fois au plus par objet."
    )
    # Réglées à 0, l'app ne commande rien seule : le bouton ne le promet pas.
    bouton = _carte_outil(_relances(client, 0), "blender")["actions"][0]
    assert bouton["texte"] == RELANCER_2 and not bouton["ensuite"]
    monkeypatch.setattr(MeshySimule, "credits_3d", 30)
    bouton = _carte_outil(_relances(client, 3), "blender")["actions"][0]
    assert bouton["ensuite"] == ENSUITE_PAR_OBJET

    # Un seul objet à reprendre : la phrase de sa carte, mot pour mot.
    r = client.post(f"/api/lots/{lid}/objets/{retire}/retirer", json={"confirme": True})
    assert r.status_code == 200, r.text
    bouton = _carte_outil(client.get("/api/reglages").json(), "blender")["actions"][0]
    assert (bouton["texte"], bouton["ensuite"]) == (RELANCER_1, ENSUITE)


def test_rien_ne_peut_suivre_quand_aucun_objet_repris_n_est_fait_par_ia(cfg):
    # Un objet fait par script ne se commande pas : seul un objet fait par IA fait dire ce qui peut suivre.
    assert reprises.ensuite(cfg, [{"voie": "code"}, {"voie": "code"}]) is None
    assert reprises.ensuite(cfg, [{"voie": "code"}, {"voie": "ia"}]) == (
        ENSUITE_PAR_OBJET
    )
    assert reprises.ensuite(cfg, [{"voie": "ia"}]) == ENSUITE


def test_un_projet_archive_n_est_pas_relance(client, conn, cfg, outils_factices):
    lid, (oid,) = _projet_en_echec_faute_de_blender(client, conn, cfg, 1)
    ecran = _regler(client, blender=outils_factices.blender)
    assert _boutons(ecran, "blender") == [RELANCER_1]
    conn.execute("UPDATE lots SET etat = 'archive' WHERE id = ?", (lid,))
    assert _boutons(client.get("/api/reglages").json(), "blender") == []
    assert client.post("/api/reglages/relancer/blender").json()["taches"] == []
    assert _essais(conn, oid) == 1


def test_la_carte_du_verificateur_relance_ce_qui_a_echoue_faute_de_lui(
    client, conn, cfg, tmp_path, outils_factices
):
    lid, oid = _objet_recu(client, conn, cfg)
    essai = db.une(conn, "SELECT * FROM essais WHERE objet_id = ?", (oid,))
    sans = {**cfg, "gltf_validator": {"chemin": str(tmp_path / "introuvable")}}
    with pytest.raises(taches.TacheDefinitive) as e:
        fabrication._controler(conn, sans, essai, tmp_path, None, {}, None)
    _finition_echouee(conn, e.value)
    assert (
        _carte(client, lid, oid)["detail"]
        == "Le vérificateur de fichiers est introuvable · Le régler"
    )

    # Le vérificateur introuvable : pas de bouton ; Blender trouvé n'en a pas non plus (ce n'est pas sa panne).
    ecran = _regler(
        client,
        blender=outils_factices.blender,
        gltf_validator=str(tmp_path / "introuvable"),
    )
    assert _boutons(ecran, "gltf_validator") == [] and _boutons(ecran, "blender") == []
    r = client.post("/api/reglages/relancer/gltf_validator")
    assert r.status_code == 409
    assert "Le vérificateur de fichiers est introuvable" in r.json()["erreur"]

    # Réparé : sa carte propose de relancer, et l'objet repart avec celui déjà reçu de Meshy.
    ecran = _regler(client, gltf_validator=outils_factices.gltf_validator)
    assert _carte_outil(ecran, "gltf_validator")["actions"] == [
        {
            "texte": RELANCER_1,
            "post": "/api/reglages/relancer/gltf_validator",
            "ensuite": ENSUITE,
        }
    ]
    r = client.post("/api/reglages/relancer/gltf_validator")
    assert r.status_code == 200, r.text
    (tid,) = r.json()["taches"]
    tache = taches.lire_tache(conn, tid)
    assert (tache["type"], tache["objet_id"]) == ("finir_ia", oid)
    assert _boutons(r.json(), "gltf_validator") == []


# --- le bandeau de l'accueil ---------------------------------------------------------------------------------


def _bandeaux(client) -> list[dict]:
    return [
        b
        for b in client.get("/api/menu").json()["bandeaux"]
        if b["id"].startswith("blender")
    ]


def test_le_bandeau_de_blender_suit_le_dernier_test_garde(
    client, conn, outils_factices
):
    # L'app démarre, son chemin de Blender est vide : il ne mène nulle part, le bandeau le dit sans rien lancer.
    assert _bandeaux(client) == [
        {
            "id": "blender_introuvable",
            "texte": "Blender est introuvable : rien ne peut être fabriqué",
            "actions": [{"texte": "Régler", "vers": "/reglages"}],
        }
    ]
    assert outils_factices.lances == []
    # Blender réglé et trouvé : plus de bandeau.
    _regler(client, blender=outils_factices.blender)
    outils_factices.lances.clear()
    assert _bandeaux(client) == []
    # Le bandeau suit le test gardé, pas le disque : lire le menu ne lance jamais Blender.
    conn.execute(
        "UPDATE derniers_tests SET ok = 0, etat = 'Introuvable' WHERE nom = 'blender'"
    )
    assert len(_bandeaux(client)) == 1
    for _ in range(3):
        client.get("/api/menu")
    assert outils_factices.lances == []
    # Un Blender trouvé qui ne répond pas empêche aussi de fabriquer : l'accueil le dit, avec ses mots à lui.
    conn.execute(
        "UPDATE derniers_tests SET ok = 0, etat = 'Erreur' WHERE nom = 'blender'"
    )
    assert _bandeaux(client) == [
        {
            "id": "blender_muet",
            "texte": "Blender ne répond pas : rien ne peut être fabriqué",
            "actions": [{"texte": "Régler", "vers": "/reglages"}],
        }
    ]
    assert outils_factices.lances == []
