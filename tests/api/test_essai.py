"""Essai : un fichier 3D disparu est nommé par le verdict sans casser l'écran, et l'écran ne coûte rien."""

from api.services import validation
from tests.api.test_validation import _decider, _projet


def _compte(conn, table):
    return conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]


def test_un_fichier_3d_disparu_est_nomme_par_le_verdict(client, conn, atelier):
    lid, oid, essai_id = _projet(client, conn, atelier)
    assert _decider(client, lid, oid, "garder").status_code == 200
    essai = conn.execute("SELECT * FROM essais WHERE id = ?", (essai_id,)).fetchone()
    validation.glb_essai(dict(essai)).unlink()

    vue = client.get(f"/api/lots/{lid}/essai").json()

    assert vue["objets"] == [
        {"id": oid, "nom": "Amphore", "modele": None, "hauteur_m": None, "triangles": None}
    ]
    assert vue["verdict"]["etat"] == "attention"
    assert vue["verdict"]["titre"] == "À regarder avant de récupérer"
    assert [r["texte"] for r in vue["verdict"]["raisons"]] == ["Fichier 3D illisible : Amphore"]
    # La décision reste la sienne.
    assert vue["peut_accepter"] is True


def test_voir_et_accepter_l_essai_ne_coute_rien(client, conn, atelier):
    lid, oid, _ = _projet(client, conn, atelier)
    assert _decider(client, lid, oid, "garder").status_code == 200
    avant = {t: _compte(conn, t) for t in ("couts", "taches")}

    assert client.get(f"/api/lots/{lid}/essai").status_code == 200
    assert client.post(f"/api/lots/{lid}/essai/accepter").status_code == 200

    assert {t: _compte(conn, t) for t in ("couts", "taches")} == avant
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] == "Étape 6 sur 6 · Jeu"
