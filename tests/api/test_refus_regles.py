"""Chaque règle se dit sous son champ, avec sa valeur, en mots de l'écran : styles, Réglages, projets, consigne,
remarques. Jamais « Valeurs invalides », jamais un nom interne."""

import copy

from api.services import style_yaml
from tests.api.test_references import _lot_valide, _objets, _worker_tourne
from tests.api.test_validation import _decider, _projet

FINE = " "
PALETTE = {
    "Chêne": "#8A6A45",
    "Fer": "#5B5F66",
    "Pierre": "#9A968D",
    "Rouge": "#A63A2E",
    "Lin": "#D9CBB0",
    "Or": "#C9A13B",
    "Bleu nuit": "#2B3A55",
    "Ivoire": "#F1EBDD",
}


def _pilote(client) -> dict:
    return client.get("/api/styles").json()["styles"][0]


def _refus(r, code: int) -> dict[str, str]:
    """Les phrases d'un refus, espaces fines ramenées à des espaces ; KO si ce n'est pas un refus au bon format."""
    assert r.status_code == code, r.text
    j = r.json()
    assert set(j) == {"erreur", "champs", "detail"} and j["erreur"] and j["detail"] is None, j
    assert "Valeurs invalides" not in r.text
    return {k: v.replace(FINE, " ") for k, v in j["champs"].items()}


def test_nouveau_style_chaque_regle_sous_son_champ(client):
    pilote = _pilote(client)
    corps = {"nom": "Médiéval rustique", "palette": PALETTE, "budgets_depuis": pilote["id"]}

    cinq = dict(list(PALETTE.items())[:5])
    r = client.post("/api/styles", json={**corps, "palette": cinq})
    assert _refus(r, 422) == {"palette": "La palette compte 8 couleurs au moins (5 aujourd'hui)"}
    treize = {**PALETTE, **{f"Gris {i}": "#777777" for i in range(5)}}
    r = client.post("/api/styles", json={**corps, "palette": treize})
    assert _refus(r, 422) == {"palette": "La palette compte 12 couleurs au plus (13 aujourd'hui)"}
    # Les nombres de la règle sont ceux du style.yaml.
    assert (style_yaml.PALETTE_MIN, style_yaml.PALETTE_MAX) == (8, 12)

    r = client.post("/api/styles", json={**corps, "nom": ""})
    assert _refus(r, 422) == {"nom": "Donne un nom au style"}
    r = client.post("/api/styles", json={**corps, "nom": "Rome antique stylisée"})
    assert _refus(r, 409) == {"nom": "Ce nom est déjà pris"}
    # Le refus ne répète pas la valeur envoyée.
    assert r.json()["erreur"] == "Ce nom est déjà pris : choisis-en un autre"
    r = client.post("/api/styles", json={**corps, "code": "rome-stylise-v0"})
    assert _refus(r, 409) == {"code": "Ce code est déjà pris"}
    r = client.post("/api/styles", json={**corps, "code": "Pas un code"})
    assert list(_refus(r, 422)) == ["code"]

    # Saisis à la main : chaque nombre sous son champ ; sans tailles d'objets, le champ des tailles le dit.
    a_la_main = {"nom": "À la main", "palette": PALETTE}
    budgets = {"petit_prop": 0, "prop_moyen": 6000, "grand_prop": 12000, "module_archi": 9000}
    r = client.post("/api/styles", json={**a_la_main, "budgets": budgets})
    assert _refus(r, 422) == {"budgets.petit_prop": "Un nombre au-dessus de 0"}
    r = client.post("/api/styles", json={**a_la_main, "texel_density": 0})
    assert _refus(r, 422) == {"texel_density": "Un nombre au-dessus de 0"}
    r = client.post("/api/styles", json=a_la_main)
    assert _refus(r, 422) == {
        "dimensions_m": "Saisis les tailles des objets, ou reprends celles d'un style"
    }
    # Rien n'a été créé.
    assert [s["nom"] for s in client.get("/api/styles").json()["styles"]] == [pilote["nom"]]


def test_un_nom_de_style_pris_se_dit_sous_le_nom_et_un_code_tire_du_nom_ne_bloque_jamais(
    client, conn
):
    pilote = _pilote(client)
    corps = {"nom": "Côte bretonne", "palette": PALETTE, "budgets_depuis": pilote["id"]}
    r = client.post("/api/styles", json=corps)
    assert r.status_code == 201, r.text
    premier = r.json()

    # Le même nom, sans code : refusé sous le nom, pas sous le code qu'on ne voit pas.
    r = client.post("/api/styles", json=corps)
    assert _refus(r, 409) == {"nom": "Ce nom est déjà pris"}
    assert r.json()["erreur"] == "Ce nom est déjà pris : choisis-en un autre"

    # Un nom libre dont le code tiré du nom est pris (un nom qui ne diffère que par sa ponctuation, ou un style renommé
    # depuis) : l'app le rend libre.
    r = client.post("/api/styles", json={**corps, "nom": "Côte bretonne !"})
    assert r.status_code == 201, r.text
    assert r.json()["code"] != premier["code"] and r.json()["libelle"] == "Côte bretonne ! · v1"
    r = client.put(f"/api/styles/{premier['id']}", json={"nom": "Bretagne"})
    assert r.status_code == 200, r.text
    r = client.post("/api/styles", json=corps)
    assert r.status_code == 201, r.text
    codes = [s["code"] for s in client.get("/api/styles").json()["styles"]]
    assert len(codes) == len(set(codes)) == 4

    # Un code tapé et pris reste refusé sous « Code ».
    r = client.post("/api/styles", json={**corps, "nom": "Bretagne nord", "code": premier["code"]})
    assert _refus(r, 409) == {"code": "Ce code est déjà pris"}


def test_deux_noms_qui_ne_different_que_par_la_casse_les_accents_ou_les_espaces_sont_le_meme_nom(
    client,
):
    pilote = _pilote(client)
    corps = {"nom": "Côte bretonne", "palette": PALETTE, "budgets_depuis": pilote["id"]}
    r = client.post("/api/styles", json=corps)
    assert r.status_code == 201, r.text
    premier = r.json()
    # À la création : la casse, les accents, les espaces et les traits d'union ne font pas un autre nom.
    for nom in ("Cote bretonne", "côte  bretonne", "Côte-Bretonne", " CÔTE BRETONNE "):
        r = client.post("/api/styles", json={**corps, "nom": nom})
        assert _refus(r, 409) == {"nom": "Ce nom est déjà pris"}, nom
        assert r.json()["erreur"] == "Ce nom est déjà pris : choisis-en un autre"
    # Au renommage de même, sauf pour le style lui-même, qui peut changer la casse de son nom.
    r = client.post("/api/styles", json={**corps, "nom": "Bretagne nord"})
    assert r.status_code == 201, r.text
    autre = r.json()
    r = client.put(f"/api/styles/{autre['id']}", json={"nom": "cote-bretonne"})
    assert _refus(r, 409) == {"nom": "Ce nom est déjà pris"}
    r = client.put(f"/api/styles/{premier['id']}", json={"nom": "Côte Bretonne"})
    assert r.status_code == 200, r.text
    # Rien d'autre n'a été créé.
    noms = sorted(s["nom"] for s in client.get("/api/styles").json()["styles"])
    assert noms == sorted([pilote["nom"], "Côte Bretonne", "Bretagne nord"])


def test_modifier_un_style_chaque_regle_sous_son_champ(client):
    pilote = _pilote(client)
    sid = pilote["id"]
    budgets = {"petit_prop": 1500, "prop_moyen": 6000, "grand_prop": 12000, "module_archi": 9000}
    cas = [
        ({"nom": ""}, {"nom": "Donne un nom au style"}),
        (
            {"budgets_tris": {**budgets, "petit_prop": 0}},
            {"budgets_tris.petit_prop": "Un nombre au-dessus de 0"},
        ),
        (
            {"budgets_tris": {**budgets, "petit_prop": 1.5}},
            {"budgets_tris.petit_prop": "Indique un nombre entier"},
        ),
        ({"texel_density_px_per_m": 0}, {"texel_density_px_per_m": "Un nombre au-dessus de 0"}),
        (
            {"palette": dict(list(PALETTE.items())[:5])},
            {"palette": "La palette compte 8 couleurs au moins (5 aujourd'hui)"},
        ),
    ]
    avant = client.get(f"/api/styles/{sid}").json()
    for corps, champs in cas:
        assert _refus(client.put(f"/api/styles/{sid}", json=corps), 422) == champs, corps
    apres = client.get(f"/api/styles/{sid}").json()
    assert (apres["nom"], apres["budgets"], apres["texel_density"]) == (
        avant["nom"],
        avant["budgets"],
        avant["texel_density"],
    )


def test_reglages_chaque_regle_avec_ses_mots(client):
    corps = client.get("/api/reglages").json()
    corps.pop("etat")
    cas = [
        (("services", "meshy", "credits_mensuels"), -1, "Un nombre entre 0 et 1 000 000"),
        (("services", "meshy", "renouvellement_jour"), 29, "Un jour entre le 1er et le 28"),
        (("services", "meshy", "renouvellement_jour"), 0, "Un jour entre le 1er et le 28"),
        (("services", "meshy", "alerte_pct"), 50, "À 80 %, à 90 %, ou ne pas prévenir"),
        (("services", "claude", "modele"), "gpt-9", "Sonnet 5.5 ou Haiku 5.5"),
        (("services", "claude", "plafond_mensuel_usd"), 20000, "Un nombre entre 0 et 10 000"),
        (
            ("services", "comfyui", "url"),
            "pas une url",
            "Une adresse qui commence par http:// ou https://, sans espace",
        ),
        (
            ("services", "itchio", "compte"),
            "mon compte",
            "Des lettres sans accent, des chiffres, « _ », « . » ou « - » seulement",
        ),
        (("files", "relances_max"), 9, "Un nombre entre 0 et 3"),
        (("files", "relances_max"), 4, "Un nombre entre 0 et 3"),
        (("files", "relances_max"), "trois", "Indique un nombre"),
        (("bibliotheque", "purge_rejets_jours"), -1, "Un nombre entre 0 et 3 650"),
    ]
    for chemin, valeur, phrase in cas:
        c = copy.deepcopy(corps)
        bout = c
        for cle in chemin[:-1]:
            bout = bout[cle]
        bout[chemin[-1]] = valeur
        assert _refus(client.put("/api/reglages", json=c), 422) == {
            ".".join(chemin): phrase
        }, chemin


def test_un_projet_dit_la_regle_de_son_style(client):
    lid = client.post("/api/lots", json={"besoin": "Trois amphores"}).json()["id"]
    r = client.patch(f"/api/lots/{lid}", json={"style_id": 999, "besoin": "Autre chose"})
    assert _refus(r, 422) == {"style_id": "Ce style n'existe plus : choisis-en un autre"}
    # Refusé, rien ne change, pas même la demande envoyée avec lui.
    assert client.get(f"/api/lots/{lid}").json()["besoin"] == "Trois amphores"


def test_une_consigne_trop_longue_dit_sa_regle(client, cfg):
    lid = _lot_valide(client, cfg, garder_le_code=False)
    _worker_tourne(cfg)
    o = next(iter(_objets(client, lid).values()))
    chemin = f"/api/lots/{lid}/objets/{o['id']}/consigne"
    r = client.put(chemin, json={"consigne": "x" * 1004})
    assert _refus(r, 422) == {"consigne": "1 000 caractères au plus (1 004 aujourd'hui)"}
    # Au-delà de ce que la requête accepte : la même règle.
    r = client.put(chemin, json={"consigne": "x" * 2001})
    assert _refus(r, 422) == {"consigne": "1 000 caractères au plus"}


def _maximum(phrase: str) -> int:
    """Le nombre de « N caractères au plus » dans la phrase d'un refus."""
    return int(phrase.split(" caractères au plus")[0].rsplit(" ", 1)[-1])


def test_des_remarques_trop_longues_disent_leur_regle(client, conn, atelier):
    lid, oid, _ = _projet(client, conn, atelier)
    # Les remarques s'ajoutent à la consigne de l'app : la place qui reste est la règle, dite avec ce qui est tapé.
    r = _decider(client, lid, oid, "corriger", texte="x" * 600, notes=["y" * 500])
    champs = _refus(r, 422)
    assert list(champs) == ["texte"], champs
    assert champs["texte"].split(" ", 1)[0].isdigit() and champs["texte"].endswith("aujourd'hui)")
    assert "caractères au plus (" in champs["texte"]
    r = _decider(client, lid, oid, "corriger", notes=[f"défaut {i}" for i in range(21)])
    assert _refus(r, 422) == {"notes": "20 défauts pointés au plus (21 aujourd'hui)"}
    # Refusé, l'objet attend toujours sa décision.
    assert client.get(f"/api/lots/{lid}/validation").json()["objets"][0]["etat"] == "a_valider"


def test_la_regle_dite_sous_les_remarques_est_la_vraie(client, conn, atelier):
    # Sous « Tes remarques » : la place que laissent la consigne de l'app et les défauts pointés, et ce que le champ
    # compte, lui seul, comme son compteur.
    lid, oid, _ = _projet(client, conn, atelier)
    notes = ["y" * 300]
    champs = _refus(_decider(client, lid, oid, "corriger", texte="x" * 600, notes=notes), 422)
    maximum = _maximum(champs["texte"])
    assert champs == {"texte": f"{maximum} caractères au plus (600 aujourd'hui)"}
    assert 0 < maximum < 600
    r = _decider(client, lid, oid, "corriger", texte="x" * (maximum + 1), notes=notes)
    assert _refus(r, 422) == {"texte": f"{maximum} caractères au plus ({maximum + 1} aujourd'hui)"}
    r = _decider(client, lid, oid, "corriger", texte="x" * maximum, notes=notes)
    assert r.status_code == 200, r.text


def test_des_defauts_pointes_qui_depassent_seuls_disent_leur_regle(client, conn, atelier):
    # La règle se dit sous eux : ce qu'ils peuvent compter, eux seuls.
    lid, oid, _ = _projet(client, conn, atelier)
    r = _decider(client, lid, oid, "corriger", texte="Plus clair", notes=["y" * 990])
    champs = _refus(r, 422)
    maximum = _maximum(champs["notes"])
    assert champs == {
        "notes": f"Les défauts pointés comptent {maximum} caractères au plus (990 aujourd'hui)"
    }
    assert _refus(_decider(client, lid, oid, "corriger", notes=["y" * (maximum + 1)]), 422)
    r = _decider(client, lid, oid, "corriger", notes=["y" * maximum])
    assert r.status_code == 200, r.text
