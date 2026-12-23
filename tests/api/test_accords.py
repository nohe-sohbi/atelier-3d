"""Les messages qui nomment un objet s'accordent avec lui quand l'app connaît le genre de son nom (Claude le donne avec
la liste) ; sinon ils se disent sans accord : « « Amphore » : objet gardé »."""

from api.adapters.claude.simule import ClaudeSimule
from api.services import accords, brief, essai
from tests.api.test_validation import _decider, _projet


def test_un_message_s_accorde_avec_le_genre_du_nom():
    assert accords.dit("Amphore", "f", "gardé", "gardée", " dans « Port de pêche »") == (
        "Amphore gardée dans « Port de pêche »"
    )
    assert accords.dit("Caisse ferrée", "f", "jeté", "jetée") == "Caisse ferrée jetée"
    assert accords.dit("Tonneau", "m", "jeté", "jetée") == "Tonneau jeté"
    # Genre inconnu (objet d'avant, objet ajouté à la main) : une tournure sans accord.
    assert accords.dit("Amphore", None, "gardé", "gardée") == "« Amphore » : objet gardé"
    assert [accords.genre(v) for v in ("f", "M", "féminin", "", None, "x")] == [
        "f",
        "m",
        "f",
        None,
        None,
        None,
    ]


def test_claude_donne_le_genre_de_chaque_objet_et_le_simule_dit_masculin():
    assert "genre" in brief.SCHEMA["properties"]["objets"]["items"]["required"]
    reponse, _ = ClaudeSimule({}).completer_json(
        "Types connus : amphore.", "Des amphores", brief.SCHEMA
    )
    proposition = brief.valider_reponse(reponse)
    assert proposition["objets"] and {o["genre"] for o in proposition["objets"]} == {"m"}
    reponse["objets"][0]["genre"] = "f"
    reponse["objets"][1].pop("genre")
    genres = [o["genre"] for o in brief.valider_reponse(reponse)["objets"]]
    assert genres[:2] == ["f", None]


def _genre(conn, oid, genre):
    conn.execute("UPDATE objets SET genre_nom = ? WHERE id = ?", (genre, oid))


def test_garder_et_jeter_s_accordent_avec_l_objet(client, conn, atelier):
    lid, oid, _essai = _projet(client, conn, atelier)
    _genre(conn, oid, "f")
    r = _decider(client, lid, oid, "garder")
    # Le nom du projet se cite entre guillemets dans la phrase.
    assert r.status_code == 200 and r.json()["annonce"] == "Amphore gardée dans « Camp »"
    journal = conn.execute(
        "SELECT titre, texte FROM evenements WHERE type = 'objet_garde'"
    ).fetchone()
    assert (journal["titre"], journal["texte"]) == ("Amphore gardée", "dans Camp")
    assert _decider(client, lid, oid, "annuler").status_code == 200
    r = _decider(client, lid, oid, "jeter", motif="proportions")
    assert r.json()["annonce"] == "Amphore jetée"


def test_sans_genre_connu_le_message_se_dit_sans_accord(client, conn, atelier):
    lid, oid, _essai = _projet(client, conn, atelier)
    r = _decider(client, lid, oid, "garder")
    assert r.json()["annonce"] == "« Amphore » : objet gardé dans « Camp »"
    assert _decider(client, lid, oid, "annuler").json()["annonce"] is None
    assert _decider(client, lid, oid, "jeter").json()["annonce"] == "« Amphore » : objet jeté"


def test_le_verdict_de_l_essai_s_accorde_avec_l_objet_enfonce():
    avec = {"nom": "Amphore", "_genre": "f"}
    sans = {"nom": "Amphore", "_genre": None}
    assert essai._enfonce(avec, "2,0 cm") == "Amphore est enfoncée de 2,0 cm sous le sol"
    assert (
        essai._enfonce({**avec, "_genre": "m"}, "2,0 cm")
        == "Amphore est enfoncé de 2,0 cm sous le sol"
    )
    assert essai._enfonce(sans, "2,0 cm") == "« Amphore » : objet enfoncé de 2,0 cm sous le sol"
