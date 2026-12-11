"""Pendant la fabrication, la carte de chaque objet dit où il en est, parmi « Meshy », « Script », « Import »,
« Finition », « Contrôles », « Rendus », et depuis quand."""

import json

from api import db
from api.services import fabrication, generation
from tests.api.test_echecs import _carte, _objet_recu
from tests.api.test_fabrication_ia import _objet_ia_choisi

MOTS_IA = ["Meshy", "Import", "Finition", "Contrôles", "Rendus"]


def _essai(conn, oid: int) -> dict:
    return db.une(
        conn, "SELECT * FROM essais WHERE objet_id = ? ORDER BY numero DESC", (oid,)
    )


def _puces(carte: dict) -> list[tuple[str, str]]:
    return [(p["libelle"], p["etat"]) for p in carte["etapes"]]


def test_chez_meshy_puis_a_l_import_depuis_la_livraison(client, conn, cfg):
    lid, oid = _objet_ia_choisi(client, cfg)
    tid = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    # Lancé : Meshy fabrique l'objet, depuis le lancement (l'heure où son travail a été mis en file).
    carte = _carte(client, lid, oid)
    lance_le = db.une(conn, "SELECT cree_le FROM taches WHERE id = ?", (tid,))[
        "cree_le"
    ]
    assert (carte["statut"], carte["depuis"], carte["pct"]) == ("Meshy", lance_le, 0)
    assert _puces(carte) == [("Meshy", "en_cours")] + [
        (mot, "a_faire") for mot in MOTS_IA[1:]
    ]

    # Meshy a livré, la finition attend son tour : « Import », depuis la livraison.
    from tests.api.test_echecs import _generer

    finition = _generer(conn, cfg, tid)
    conn.execute(
        "UPDATE taches SET cree_le = '2031-01-01T10:00:00Z' WHERE id = ?", (finition,)
    )
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["depuis"]) == ("Import", "2031-01-01T10:00:00Z")
    assert _puces(carte)[:2] == [("Meshy", "fait"), ("Import", "en_cours")]
    assert carte["pct"] == 20


def test_la_carte_dit_controles_pendant_les_controles(client, conn, cfg, monkeypatch):
    lid, oid = _objet_recu(client, conn, cfg)
    heures = iter(
        ["2031-01-01T10:05:00Z", "2031-01-01T10:06:00Z", "2031-01-01T10:09:00Z"]
    )
    monkeypatch.setattr(db, "maintenant", lambda: next(heures))

    # La fabrication entre à la finition, puis aux contrôles : la carte dit l'étape seule, et depuis quand.
    fabrication._etape(conn, _essai(conn, oid), "finition")
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["depuis"]) == ("Finition", "2031-01-01T10:05:00Z")
    fabrication._etape(conn, _essai(conn, oid), "tests")
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["depuis"]) == ("Contrôles", "2031-01-01T10:06:00Z")
    assert _puces(carte) == [
        ("Meshy", "fait"),
        ("Import", "fait"),
        ("Finition", "fait"),
        ("Contrôles", "en_cours"),
        ("Rendus", "a_faire"),
    ]
    assert carte["pct"] == 60 and carte["ton"] == "run"
    # Une nouvelle tentative de la même étape ne remet pas son heure à zéro.
    fabrication._etape(conn, _essai(conn, oid), "tests")
    assert _carte(client, lid, oid)["depuis"] == "2031-01-01T10:06:00Z"
    # Ni « Tests » ni « … en cours » : l'étape se dit seule, sur la carte comme sur ses puces.
    carte = _carte(client, lid, oid)
    dits = [carte["statut"], *(p["libelle"] for p in carte["etapes"])]
    assert not [t for t in dits if "Tests" in t or "en cours" in t], dits


def test_le_parcours_de_chaque_facon_de_fabriquer():
    base = {"etape": "generation", "retire": False, "en_echec": False}
    script = {**base, "voie": "code"}
    assert generation._statut(script, {"source_json": None}) == ("Script", "run", 0)
    assert [p["libelle"] for p in generation._puces(script, {"source_json": None})] == [
        "Script",
        "Finition",
        "Contrôles",
        "Rendus",
    ]
    aux_rendus = {**script, "etape": "rendus"}
    assert generation._statut(aux_rendus, {"source_json": None}) == (
        "Rendus",
        "run",
        75,
    )
    # Un objet fait par IA : chez Meshy tant que rien n'est livré, à l'import ensuite.
    ia = {**base, "voie": "ia"}
    assert generation._statut(ia, {"source_json": "{}"})[0] == "Meshy"
    recu = {"source_json": json.dumps({"glb": "source/objet.glb"})}
    assert generation._statut(ia, recu) == ("Import", "run", 20)
    # Fini : plus d'étape, « Prêt à valider », et toutes ses puces faites.
    pret = {**ia, "etape": "revue"}
    assert generation._statut(pret, recu) == ("Prêt à valider", "good", 100)
    assert {p["etat"] for p in generation._puces(pret, recu)} == {"fait"}
    # En échec à l'import : la puce de l'import le dit, la carte dit « En échec ».
    echec = {**ia, "en_echec": True}
    assert generation._statut(echec, recu)[0] == "En échec"
    assert [p["etat"] for p in generation._puces(echec, recu)][:2] == ["fait", "echec"]


def test_rien_ne_se_fabrique_la_carte_ne_dit_pas_depuis(conn):
    o = {"id": 1, "etape": "generation", "voie": "ia", "retire": False}
    assert generation._depuis(conn, o, None) is None  # pas lancé
    essai = {"id": 1, "etape_le": None, "debute_le": "2031-01-01T10:00:00Z"}
    for cas in (
        {**o, "en_echec": True},
        {**o, "retire": True},
        {**o, "etape": "revue"},
        {**o, "etape": "references"},
    ):
        assert generation._depuis(conn, cas, essai) is None, cas
