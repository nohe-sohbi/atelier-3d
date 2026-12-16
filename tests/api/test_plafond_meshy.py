"""Le plafond Meshy : il vaut d'office les crédits mensuels, se baisse, et aucune dépense ne le franchit."""

from __future__ import annotations

import copy

from api import config as cfgmod

PLAFOND = "services.meshy.plafond_mensuel_credits"


def _page(client) -> dict:
    corps = client.get("/api/reglages").json()
    corps.pop("etat")
    return corps


def _enregistrer(client, **meshy):
    corps = _page(client)
    corps["services"]["meshy"].update(meshy)
    return client.put("/api/reglages", json=corps)


def _plafond(client) -> int:
    return client.get("/api/reglages").json()["services"]["meshy"]["plafond_mensuel_credits"]


def test_le_plafond_vaut_d_office_les_credits_mensuels_et_les_suit(client):
    assert _plafond(client) == 1000
    # Jamais réglé, il suit les crédits mensuels quand ils changent.
    assert _enregistrer(client, credits_mensuels=2000).status_code == 200
    assert _plafond(client) == 2000
    assert "plafond_mensuel_credits" not in cfgmod.charger()["services"]["meshy"]


def test_des_credits_mensuels_baisses_sous_le_plafond_le_ramenent_a_eux(client):
    assert _enregistrer(client, plafond_mensuel_credits=500).status_code == 200
    assert _plafond(client) == 500
    assert _enregistrer(client, credits_mensuels=300).status_code == 200
    assert _plafond(client) == 300
    # Les crédits remontés, le plafond reste où ils l'ont ramené.
    assert _enregistrer(client, credits_mensuels=1000).status_code == 200
    assert _plafond(client) == 300


def test_un_plafond_hors_de_0_aux_credits_mensuels_est_refuse_sous_son_champ(client):
    for credits, plafond, regle in (
        (1000, 1001, "Un nombre entre 0 et 1 000, tes crédits mensuels"),
        (1000, -1, "Un nombre entre 0 et 1 000, tes crédits mensuels"),
        # Les crédits mensuels changés dans le même envoi donnent la borne.
        (1500, 2000, "Un nombre entre 0 et 1 500, tes crédits mensuels"),
    ):
        r = _enregistrer(
            client, credits_mensuels=credits, plafond_mensuel_credits=plafond, alerte_pct=90
        )
        assert r.status_code == 422, r.text
        assert r.json()["champs"] == {PLAFOND: regle} and r.json()["erreur"] == regle
        meshy = client.get("/api/reglages").json()["services"]["meshy"]
        assert (meshy["credits_mensuels"], meshy["alerte_pct"]) == (1000, 80)


def test_une_page_d_avant_sans_plafond_le_garde(client):
    assert _enregistrer(client, plafond_mensuel_credits=400).status_code == 200
    corps = _page(client)
    vieille = copy.deepcopy(corps)
    del vieille["services"]["meshy"]["plafond_mensuel_credits"]
    vieille["services"]["meshy"]["alerte_pct"] = 90
    assert client.put("/api/reglages", json=vieille).status_code == 200
    assert _plafond(client) == 400


# --- les boutons qui commandent à Meshy : au-delà du plafond, ils le disent, ne se cliquent pas, et l'app refuse ---

DEPASSE = "dépasse ton plafond Meshy de {}"


def _regler_plafond(client, credits: int) -> None:
    assert _enregistrer(client, plafond_mensuel_credits=credits).status_code == 200


def _projet_ia(client, nombre: int) -> tuple[int, list[int]]:
    """Un projet dont les `nombre` premiers objets à fabriquer passent par IA, les autres décochés : à l'étape
    Objets, liste pas encore validée."""
    from tests.api.test_fabrication_ia import BESOIN, _worker_tourne

    lid = client.post("/api/lots", json={"theme": "Thème", "besoin": BESOIN}).json()["id"]
    client.post(f"/api/lots/{lid}/proposition")
    _worker_tourne(cfgmod.charger())
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    a_fabriquer = [o for o in objets if not o["retire"] and o["voie"] in ("ia", "code", "a_creer")]
    gardes = a_fabriquer[:nombre]
    assert len(gardes) == nombre
    for o in objets:
        if o not in gardes and not o["retire"]:
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"retenu": False})
        elif o in gardes and o["voie"] != "ia":
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"voie": "ia"})
    return lid, [o["id"] for o in gardes]


def _travaux(conn, type_: str) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM taches WHERE type = ?", (type_,)).fetchone()["n"]


def test_choisir_les_looks_qui_depasserait_le_plafond_ne_part_pas(client, conn):
    lid, _ = _projet_ia(client, 2)
    _regler_plafond(client, 20)
    bouton = client.get(f"/api/lots/{lid}/objets").json()["looks"]
    assert bouton["texte"] == "Choisir les looks · 24 crédits · " + DEPASSE.format(4)
    assert bouton["desactive"] is True and bouton["corps"] == {"prix": 24}
    for corps in ({"prix": 24}, None):
        r = client.post(f"/api/lots/{lid}/valider-brief", json=corps)
        assert r.status_code == 409 and DEPASSE.format(4) in r.json()["erreur"], r.text
    # Rien n'est demandé, la liste n'est pas validée.
    assert _travaux(conn, "references_images") == 0
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    assert {o["etape"] for o in objets if not o["retire"]} == {"brief"}
    # Le plafond relevé, le même bouton passe.
    _regler_plafond(client, 24)
    bouton = client.get(f"/api/lots/{lid}/objets").json()["looks"]
    assert bouton["texte"] == "Choisir les looks · 24 crédits" and bouton["desactive"] is False
    assert client.post(f"/api/lots/{lid}/valider-brief", json=bouton["corps"]).status_code == 200


def test_quatre_autres_qui_depasserait_le_plafond_ne_commande_rien(client, conn):
    from tests.api.test_fabrication_ia import _worker_tourne

    lid, (oid,) = _projet_ia(client, 1)
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    _worker_tourne(cfgmod.charger())  # ses 4 images : 12 crédits
    assert client.get(f"/api/lots/{lid}/references").json()["serie_depasse"] is None
    _regler_plafond(client, 20)
    look = client.get(f"/api/lots/{lid}/references").json()
    assert look["serie_depasse"] == DEPASSE.format(4)
    series = _travaux(conn, "references_images")
    for chemin in (f"/api/lots/{lid}/objets/{oid}/propositions",):
        r = client.post(chemin, json={})
        assert r.status_code == 409 and DEPASSE.format(4) in r.json()["erreur"], r.text
    assert _travaux(conn, "references_images") == series


def test_la_depense_qui_compte_est_celle_de_la_periode_dans_le_mode_en_cours(conn, atelier):
    from datetime import datetime

    import time_machine

    from api import db
    from api.services import couts, plafond, taches
    from tests.conftest import ecrire_config

    ecrire_config(atelier.config, lambda c: c["services"]["meshy"].update(renouvellement_jour=15))
    with time_machine.travel(datetime(2026, 12, 10, 10).astimezone(), tick=False):
        couts.enregistrer(conn, "meshy", "reference", simule=True, credits=100)  # période d'avant
    with time_machine.travel(datetime(2026, 12, 20, 10).astimezone(), tick=False):
        couts.enregistrer(conn, "meshy", "reference", simule=True, credits=12)
        couts.enregistrer(conn, "meshy", "generation_3d", simule=False, credits=30)
        simule = cfgmod.charger()
        reel = {
            **simule,
            "services": {
                **simule["services"],
                "meshy": {**simule["services"]["meshy"], "mode": "reel"},
            },
        }
        assert plafond.depense(conn, simule) == 12 and plafond.depense(conn, reel) == 30
        # Ce que les travaux en file paieront et n'ont pas encore payé : une série, un objet 3D pas encore commandé.
        serie = taches.creer_tache(conn, "references_images", "meshy", {"objet_id": 1})
        taches.creer_tache(conn, "generer_ia", "meshy", {"essai_id": 999})
        assert plafond.reserve(conn, simule) == 42
        assert plafond.reserve(conn, simule, sauf_tache_id=serie) == 30
        assert plafond.engage(conn, simule) == 54
        assert plafond.depassement(conn, simule, 30) == 0
        ecrire_config(
            atelier.config, lambda c: c["services"]["meshy"].update(plafond_mensuel_credits=60)
        )
        assert plafond.depassement(conn, cfgmod.charger(), 30) == 24
        assert plafond.depassement(conn, cfgmod.charger(), 0) == 0
        assert db.une(conn, "SELECT COUNT(*) AS n FROM taches")["n"] == 2


def test_refaire_et_choisir_une_autre_image_au_dela_du_plafond(client, conn, cfg, monkeypatch):
    from tests.api.test_echecs import REFAIRE_GRATUIT, _boutons, _carte, _commandes_meshy
    from tests.api.test_prix_du_clic import _choisir, _en_panne_de_blender, _images

    def bouton(debut: str) -> dict:
        return next(a for a in _carte(client, lid, oid)["actions"] if a["texte"].startswith(debut))

    # Un objet fait par IA en panne de Blender : ses 4 images et son premier objet payés, 42 crédits.
    lid, oid = _en_panne_de_blender(client, conn, cfg, monkeypatch)
    _regler_plafond(client, 50)
    # « Refaire · gratuit » reprend l'objet reçu : il ne commande rien, rien à dépasser.
    assert REFAIRE_GRATUIT in _boutons(_carte(client, lid, oid))
    autre = bouton("Choisir une autre image")
    assert autre["texte"] == "Choisir une autre image · 30 crédits · " + DEPASSE.format(22)
    assert autre["desactive"] is True
    r = client.post(autre["post"])
    assert r.status_code == 409 and DEPASSE.format(22) in r.json()["erreur"], r.text
    assert _carte(client, lid, oid)["statut"] == "En échec"  # il n'est pas revenu au Look

    # Le plafond relevé, l'autre image se choisit ; « Refaire · 30 crédits » la commanderait.
    _regler_plafond(client, 72)
    autre = bouton("Choisir une autre image")
    assert "desactive" not in autre and client.post(autre["post"]).status_code == 200
    _choisir(client, lid, oid, _images(client, lid)[1])
    _regler_plafond(client, 50)
    refaire = bouton("Refaire · 30 crédits")
    assert refaire["texte"] == "Refaire · 30 crédits · " + DEPASSE.format(22)
    assert refaire["desactive"] is True
    commandes = _commandes_meshy(cfg)
    r = client.post(refaire["post"], json=refaire["corps"])
    assert r.status_code == 409 and DEPASSE.format(22) in r.json()["erreur"], r.text
    assert _commandes_meshy(cfg) == commandes


def test_refaire_par_ia_au_dela_du_plafond(client, conn, cfg):
    from tests.api.test_echecs import _carte, _objet_recu
    from tests.api.test_facons import _lance_avant

    # Un objet lancé « mixte » avant la refonte : seules ses images sont payées, 12 crédits.
    lid, oid = _objet_recu(client, conn, cfg)
    _lance_avant(conn, lid, oid, "mixte")
    _regler_plafond(client, 50)
    par_ia = next(
        a for a in _carte(client, lid, oid)["actions"] if a["texte"].startswith("Refaire par IA")
    )
    assert par_ia["texte"] == "Refaire par IA · 42 crédits · " + DEPASSE.format(4)
    assert par_ia["desactive"] is True
    series = _travaux(conn, "references_images")
    r = client.post(par_ia["post"], json={**par_ia["corps"], "confirme": True})
    assert r.status_code == 409 and DEPASSE.format(4) in r.json()["erreur"], r.text
    assert _travaux(conn, "references_images") == series
    assert _carte(client, lid, oid)["voie"] == "mixte"


def test_reessayer_une_serie_en_partie_recue_ne_compte_que_les_images_qu_il_commande(
    client, conn, cfg, monkeypatch
):
    from api.adapters import get_meshy
    from api.services import plafond, taches
    from tests.api.test_fabrication_ia import _worker_tourne
    from tests.api.test_references import _objets, _une_image_ratee

    def paye_par_la_serie() -> int:
        return conn.execute(
            "SELECT COALESCE(SUM(credits), 0) AS n FROM couts WHERE tache_id = ?", (ratee["id"],)
        ).fetchone()["n"]

    # Meshy rate une image d'une série : son travail s'arrête. Ses 3 images reçues sont payées, et comptent dans la
    # dépense dès leur commande ; « Réessayer » ne commandera que la ratée : 3 crédits, jamais toute la série.
    lid, ratee, ratees = _une_image_ratee(client, conn, cfg, monkeypatch)
    assert paye_par_la_serie() == 9
    serie = taches.lire_tache(conn, ratee["id"])
    assert plafond.cout(conn, serie, get_meshy(cfgmod.charger())) == 3

    # Le plafond laisse 2 crédits : « Réessayer · 3 crédits » le dépasserait de 1, le bouton le dit et l'app refuse.
    _regler_plafond(client, plafond.depense(conn, cfgmod.charger()) + 2)
    erreur = _objets(client, lid)[ratee["objet_id"]]["erreur"]
    assert (erreur["relancer"], erreur["desactive"]) == (
        "Réessayer · 3 crédits · " + DEPASSE.format(1),
        True,
    )
    ligne = next(
        t for t in client.get("/api/worker/taches").json()["taches"] if t["id"] == ratee["id"]
    )
    assert ligne["relancer"] == {
        "texte": "Relancer · 3 crédits · " + DEPASSE.format(1),
        "corps": {"prix": 3},
        "desactive": True,
    }
    for corps in ({"prix": 3}, None):
        r = client.post(f"/api/taches/{ratee['id']}/relancer", json=corps)
        assert r.status_code == 409 and DEPASSE.format(1) in r.json()["erreur"], r.text
    assert taches.lire_tache(conn, ratee["id"])["etat"] == "echouee"

    # Le plafond laisse 3 crédits : la ratée seule part, et la série rangée compte ses 4 images une fois (12, pas 21).
    _regler_plafond(client, plafond.depense(conn, cfgmod.charger()) + 3)
    assert _objets(client, lid)[ratee["objet_id"]]["erreur"]["desactive"] is False
    ratees.clear()
    avant = plafond.depense(conn, cfgmod.charger())
    assert client.post(f"/api/taches/{ratee['id']}/relancer", json={"prix": 3}).status_code == 200
    # Relancée, la série ne réserve que l'image qu'elle commandera : ses images reçues sont déjà dans la dépense.
    assert plafond.engage(conn, cfgmod.charger()) == avant + 3
    _worker_tourne(cfgmod.charger())
    assert taches.lire_tache(conn, ratee["id"])["etat"] == "terminee"
    assert paye_par_la_serie() == 12
    assert plafond.depense(conn, cfgmod.charger()) <= cfgmod.plafond_meshy(cfgmod.charger())


def test_dessiner_la_planche_au_dela_du_plafond(client, conn):
    from tests.api.test_styles_relecture import _nouveau

    style = _nouveau(client)
    _regler_plafond(client, 10)
    assert client.get("/api/styles/estimation-planche").json()["plafond_restant"] == 10
    for chemin in (f"/api/styles/{style['id']}/planche",):
        r = client.post(chemin)
        assert r.status_code == 409 and DEPASSE.format(8) in r.json()["erreur"], r.text
    assert _travaux(conn, "planche_style") == 0


# --- une commande qui passerait le plafond attend, sans échec ni tentative, et repart seule ---------------------

ATTEINT = "Plafond Meshy atteint : {} crédits ce mois"


def test_un_objet_qui_attend_le_plafond_n_echoue_pas_et_son_projet_est_a_toi(client, conn, cfg):
    from api.services import taches, workers
    from tests.api.test_echecs import _carte, _commandes_meshy
    from tests.api.test_fabrication_ia import _objet_ia_choisi, _worker_tourne

    lid, oid = _objet_ia_choisi(client, cfg)  # ses 4 images payées, 12 crédits
    tid = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    # Le plafond baissé avant que la commande parte : 12 + 30 dépasseraient 20.
    _regler_plafond(client, 20)
    _worker_tourne(cfgmod.charger())
    t = taches.lire_tache(conn, tid)
    assert (t["etat"], t["tentatives"], t["attend_plafond"]) == ("en_attente", 0, 20)
    assert _commandes_meshy(cfg) == 0

    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En attente", ATTEINT.format(20) + " · Réglages")
    assert carte["en_echec"] is False and carte["actions"][0] == {
        "texte": "Réglages",
        "vers": "/reglages",
    }
    vue = client.get(f"/api/lots/{lid}/generation").json()
    assert vue["tuiles"]["en_cours"] == 0 and vue["tuiles"]["en_echec"] == 0
    ligne = next(x for x in vue["taches"] if x["id"] == tid)
    assert ligne["attend_plafond"] == ATTEINT.format(20) + " · Réglages"
    # Projets : dans « À toi de jouer », avec la phrase, jamais « En fabrication ».
    a_toi = client.get("/api/lots?groupe=a_toi").json()["lots"]
    projet = next(p for p in a_toi if p["id"] == lid)
    assert (projet["statut"], projet["action"], projet["lien"]) == (
        ATTEINT.format(20),
        "Réglages",
        "/reglages",
    )
    # Le travail de fond arrêté, l'app ne dit pas qu'elle ne fabrique plus : ce travail attend le plafond, pas elle.
    assert workers.etat(conn)["texte"] is None

    # Le plafond relevé : la commande part, en une tentative.
    _regler_plafond(client, 42)
    _worker_tourne(cfgmod.charger())
    t = taches.lire_tache(conn, tid)
    assert (t["etat"], t["tentatives"], t["attend_plafond"]) == ("terminee", 1, None)
    assert _commandes_meshy(cfg) == 1


def test_une_serie_et_une_planche_attendent_le_plafond_puis_repartent_au_renouvellement(
    client, conn, atelier
):
    from datetime import datetime

    import time_machine

    from api.services import taches
    from tests.api.test_fabrication_ia import _worker_tourne
    from tests.api.test_styles_relecture import _nouveau
    from tests.conftest import ecrire_config

    ecrire_config(atelier.config, lambda c: c["services"]["meshy"].update(renouvellement_jour=15))
    with time_machine.travel(datetime(2026, 12, 14, 10).astimezone(), tick=True) as voyage:
        lid, (premier, _) = _projet_ia(client, 2)
        assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
        _worker_tourne(
            cfgmod.charger()
        )  # 2 séries, 24 crédits dans la période ouverte le 15 novembre
        # « 4 autres » et une planche demandés, puis le plafond baissé à 30 avant que rien ne parte.
        serie = client.post(f"/api/lots/{lid}/objets/{premier}/propositions", json={}).json()[
            "tache_id"
        ]
        style = _nouveau(client)
        planche = client.post(f"/api/styles/{style['id']}/planche").json()["tache_id"]
        _regler_plafond(client, 30)
        _worker_tourne(cfgmod.charger())
        for tid in (serie, planche):
            t = taches.lire_tache(conn, tid)
            assert (t["etat"], t["tentatives"], t["attend_plafond"]) == ("en_attente", 0, 30)
        look = next(
            o
            for o in client.get(f"/api/lots/{lid}/references").json()["objets"]
            if o["id"] == premier
        )
        assert look["preparation"]["plafond"] == ATTEINT.format(30) + " · Réglages"
        assert taches.lire_tache(conn, serie)["etat"] == "en_attente"

        # Le 15, la période se renouvelle : la série (12) puis la planche (18) passent sous le plafond, et partent.
        voyage.move_to(datetime(2026, 12, 15, 10).astimezone())
        _worker_tourne(cfgmod.charger())
        for tid in (serie, planche):
            t = taches.lire_tache(conn, tid)
            assert (t["etat"], t["tentatives"], t["attend_plafond"]) == ("terminee", 1, None)


def test_redessiner_les_looks_au_dela_du_plafond_le_dit_et_ne_part_pas(client, conn, atelier):
    from tests.api.test_validation import _decider, _depenser, _projet

    # Un objet fait par IA à valider : ses 4 images et son objet 3D payés à Meshy simulé, 42 crédits.
    lid, oid, _ = _projet(client, conn, atelier)
    _depenser(conn, lid, oid, images_simulees=True, objet_simule=True)
    objet = client.get(f"/api/lots/{lid}/validation").json()["objets"][0]
    assert (objet["credits_correction"], objet["correction_depasse"]) == (12, None)

    # 42 + 12 dépasseraient 50 de 4 : le bouton le dit, et « Corriger » est refusé sans rien changer.
    _regler_plafond(client, 50)
    objet = client.get(f"/api/lots/{lid}/validation").json()["objets"][0]
    assert (objet["credits_correction"], objet["correction_depasse"]) == (12, DEPASSE.format(4))
    r = _decider(client, lid, oid, "corriger", texte="terre cuite plus claire")
    assert r.status_code == 409 and DEPASSE.format(4) in r.json()["erreur"], r.text
    o = conn.execute("SELECT etape, consigne FROM objets WHERE id = ?", (oid,)).fetchone()
    assert (o["etape"], o["consigne"]) == ("revue", None)
    assert _travaux(conn, "references_images") == 0


def _deux_series_echouees(
    client, conn, cfg, monkeypatch, rangs_rates=(2, 6)
) -> tuple[list[int], set[str]]:
    """Deux séries d'images échouées, sur les images que Meshy a ratées (`rangs_rates`, leurs rangs de commande ; les
    séries dessinées l'une après l'autre, 4 images chacune) : leurs travaux, et les commandes que Meshy rate (à vider
    pour qu'il n'en rate plus)."""
    from api.adapters.meshy.simule import MeshySimule
    from tests.api.test_fabrication_ia import _worker_tourne
    from tests.api.test_references import _lot_valide

    commandees: list[str] = []
    ratees: set[str] = set()
    vrai_commander, vrai_etat = MeshySimule.image_vers_image, MeshySimule.etat_tache

    def commander(self, *args, **kwargs):
        tid = vrai_commander(self, *args, **kwargs)
        commandees.append(tid)
        if len(commandees) in rangs_rates:
            ratees.add(tid)
        return tid

    def etat(self, tid):
        if tid in ratees:
            return {"id": tid, "status": "FAILED", "task_error": {"message": "contenu refusé"}}
        return vrai_etat(self, tid)

    monkeypatch.setattr(MeshySimule, "image_vers_image", commander)
    monkeypatch.setattr(MeshySimule, "etat_tache", etat)
    une_a_la_fois = copy.deepcopy(cfg)
    une_a_la_fois["files"]["meshy"] = 1
    _lot_valide(client, cfg, garder_le_code=False)
    _worker_tourne(une_a_la_fois)
    echouees = [
        r["id"]
        for r in conn.execute(
            "SELECT id FROM taches WHERE type = 'references_images' AND etat = 'echouee' ORDER BY id"
        )
    ]
    assert len(echouees) == 2, echouees
    return echouees, ratees


def test_deux_relances_prises_ensemble_ne_depassent_jamais_le_plafond_a_la_commande(
    client, conn, cfg, monkeypatch
):
    """Deux séries relancées, puis le plafond baissé dans Réglages avant que le travail de fond ne les prenne
    ensemble : chaque commande revérifie le plafond juste avant de partir (`plafond.attendre_si_depasse`), en
    comptant ce que l'autre travail commandera. Au moment de commander, le plafond n'est jamais dépassé, et celle qui
    ne tient plus attend."""
    from api.adapters import get_meshy
    from api.services import plafond, taches
    from tests.api.test_fabrication_ia import _worker_tourne
    from tests.api.test_references import _images_commandees

    echouees, ratees = _deux_series_echouees(client, conn, cfg, monkeypatch)

    # Les deux relances passent, puis le plafond baisse : il ne laisse place qu'à une reprise.
    for tid in echouees:
        assert client.post(f"/api/taches/{tid}/relancer", json={"prix": 3}).status_code == 200
    _regler_plafond(client, plafond.depense(conn, cfgmod.charger()) + 3)
    valeur = cfgmod.plafond_meshy(cfgmod.charger())
    ratees.clear()
    images = _images_commandees(cfg)

    # Le travail de fond prend les deux ensemble (trois commandes à Meshy en même temps).
    ensemble = copy.deepcopy(cfgmod.charger())
    ensemble["files"]["meshy"] = 3
    _worker_tourne(ensemble)
    etats = sorted(
        (t["etat"], t["attend_plafond"]) for t in (taches.lire_tache(conn, i) for i in echouees)
    )
    assert etats == [("en_attente", valeur), ("terminee", None)], etats
    assert _images_commandees(cfg) == images + 1
    assert plafond.depense(conn, cfgmod.charger()) <= valeur
    assert plafond.cout(conn, taches.lire_tache(conn, echouees[0]), get_meshy(cfg)) in (0, 3)


def test_deux_relancer_cliques_ensemble_au_dela_du_plafond_n_en_relancent_qu_un(
    client, conn, cfg, monkeypatch
):
    """« Relancer » vérifie le plafond dans la transaction qui relance : deux clics en même temps (deux onglets) sur
    deux séries qui, relancées toutes deux, le dépasseraient, n'en relancent qu'une ; l'autre est refusée, et rien
    ne part pour elle."""
    import threading

    from api.services import plafond, taches

    # Meshy a raté toutes leurs images : chaque relance recommande sa série entière, 12 crédits.
    echouees, _ = _deux_series_echouees(client, conn, cfg, monkeypatch, rangs_rates=range(1, 9))
    _regler_plafond(client, plafond.depense(conn, cfgmod.charger()) + 12)

    # Chaque relance attend l'autre (2 s au plus) juste après avoir vérifié le plafond : sans transaction autour de
    # la vérification et de la relance, les deux vérifieraient avant que l'une ne relance.
    vrai_verifier = plafond.verifier
    rendez_vous = threading.Barrier(2)

    def verifier(*args, **kwargs):
        vrai_verifier(*args, **kwargs)
        try:
            rendez_vous.wait(timeout=2)
        except threading.BrokenBarrierError:
            pass

    monkeypatch.setattr(plafond, "verifier", verifier)
    codes: dict[int, int] = {}

    def relancer(tid: int) -> None:
        codes[tid] = client.post(f"/api/taches/{tid}/relancer", json={"prix": 12}).status_code

    fils = [threading.Thread(target=relancer, args=(tid,)) for tid in echouees]
    for fil in fils:
        fil.start()
    for fil in fils:
        fil.join(timeout=60)
    assert sorted(codes.values()) == [200, 409], codes
    etats = sorted(taches.lire_tache(conn, tid)["etat"] for tid in echouees)
    assert etats == ["echouee", "en_attente"], etats
    assert plafond.engage(conn, cfgmod.charger()) <= cfgmod.plafond_meshy(cfgmod.charger())


def test_la_serie_en_cours_d_un_objet_decoche_reste_reservee(client, conn):
    from api.services import plafond, taches
    from tests.api.test_fabrication_ia import _worker_tourne

    lid, (a, b) = _projet_ia(client, 2)
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    _worker_tourne(cfgmod.charger())  # leurs 4 images : 24 crédits
    _regler_plafond(client, 36)

    # « 4 autres » sur A : le travail de fond prend sa série, rien n'est encore commandé.
    assert client.post(f"/api/lots/{lid}/objets/{a}/propositions", json={}).status_code == 202
    serie = taches.prendre_tache(conn, "meshy", "test", 3)
    assert serie is not None and serie["objet_id"] == a
    assert client.get(f"/api/lots/{lid}/references").json()["serie_depasse"] == DEPASSE.format(12)

    # A décoché pendant que sa série tourne : elle finira ses commandes, et sera payée. Elle reste réservée.
    assert client.patch(f"/api/lots/{lid}/objets/{a}", json={"retenu": False}).status_code == 200
    assert plafond.reserve(conn, cfgmod.charger()) == 12
    assert client.get(f"/api/lots/{lid}/references").json()["serie_depasse"] == DEPASSE.format(12)
    r = client.post(f"/api/lots/{lid}/objets/{b}/propositions", json={})
    assert r.status_code == 409 and DEPASSE.format(12) in r.json()["erreur"], r.text


def test_la_serie_encore_en_file_d_un_objet_decoche_ne_reserve_rien(client, conn):
    from api.services import plafond, taches
    from tests.api.test_fabrication_ia import _worker_tourne
    from tests.api.test_references import _images_commandees

    lid, (a, b) = _projet_ia(client, 2)
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    _worker_tourne(cfgmod.charger())  # 24 crédits
    _regler_plafond(client, 36)

    # « 4 autres » sur A, puis A décoché avant que sa série parte : son départ la refusera sans rien commander.
    tid = client.post(f"/api/lots/{lid}/objets/{a}/propositions", json={}).json()["tache_id"]
    assert client.patch(f"/api/lots/{lid}/objets/{a}", json={"retenu": False}).status_code == 200
    assert plafond.reserve(conn, cfgmod.charger()) == 0
    assert client.post(f"/api/lots/{lid}/objets/{b}/propositions", json={}).status_code == 202
    images = _images_commandees(cfgmod.charger())
    _worker_tourne(cfgmod.charger())
    assert taches.lire_tache(conn, tid)["etat"] == "echouee"
    assert _images_commandees(cfgmod.charger()) == images + 4
    assert plafond.depense(conn, cfgmod.charger()) == 36


def test_une_serie_ratee_compte_ses_images_rendues_et_le_plafond_tient(client, conn, monkeypatch):
    from api.adapters.meshy.simule import MeshySimule
    from api.services import plafond, taches
    from tests.api.test_fabrication_ia import _worker_tourne
    from tests.api.test_references import _images_commandees, _objets

    lid, (a, b) = _projet_ia(client, 2)
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    _worker_tourne(cfgmod.charger())  # 24 crédits
    _regler_plafond(client, 36)

    # Meshy rate la 4e image de la série suivante : « 4 autres » sur A s'arrête, 3 images rendues.
    commandees: list[str] = []
    ratees: set[str] = set()
    vrai_commander, vrai_etat = MeshySimule.image_vers_image, MeshySimule.etat_tache

    def commander(self, *args, **kwargs):
        tid = vrai_commander(self, *args, **kwargs)
        commandees.append(tid)
        if len(commandees) == 4:
            ratees.add(tid)
        return tid

    def etat(self, tid):
        if tid in ratees:
            return {"id": tid, "status": "FAILED", "task_error": {"message": "contenu refusé"}}
        return vrai_etat(self, tid)

    monkeypatch.setattr(MeshySimule, "image_vers_image", commander)
    monkeypatch.setattr(MeshySimule, "etat_tache", etat)
    serie = client.post(f"/api/lots/{lid}/objets/{a}/propositions", json={}).json()["tache_id"]
    _worker_tourne(cfgmod.charger())
    assert taches.lire_tache(conn, serie)["etat"] == "echouee"

    # Ses 3 images rendues sont payées : elles comptent dans la dépense (33), une fois.
    assert plafond.depense(conn, cfgmod.charger()) == 33
    erreur = _objets(client, lid)[a]["erreur"]
    assert (erreur["relancer"], erreur["desactive"]) == ("Réessayer · 3 crédits", False)
    # « Réessayer » passe (33 + 3), puis « 4 autres » sur B dépasserait le plafond de 12 : refusé.
    assert client.post(f"/api/taches/{serie}/relancer", json={"prix": 3}).status_code == 200
    r = client.post(f"/api/lots/{lid}/objets/{b}/propositions", json={})
    assert r.status_code == 409 and DEPASSE.format(12) in r.json()["erreur"], r.text

    # La reprise ne commande que l'image ratée ; la série rangée compte ses 4 images une fois : 36, le plafond.
    ratees.clear()
    images = _images_commandees(cfgmod.charger())
    _worker_tourne(cfgmod.charger())
    assert taches.lire_tache(conn, serie)["etat"] == "terminee"
    assert _images_commandees(cfgmod.charger()) == images + 1
    assert plafond.depense(conn, cfgmod.charger()) == 36


def test_le_depassement_de_la_planche_se_compte_meme_quand_la_depense_depasse_deja(client, conn):
    from tests.api.test_fabrication_ia import _worker_tourne
    from tests.api.test_styles_relecture import _nouveau

    lid, _ = _projet_ia(client, 2)
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    _worker_tourne(cfgmod.charger())  # 24 crédits
    style = _nouveau(client)
    _regler_plafond(client, 10)

    # La dépense dépasse déjà le plafond de 14 : l'estimation le dit, sans le ramener à 0.
    estimation = client.get("/api/styles/estimation-planche").json()
    assert estimation["plafond_restant"] == -14
    # La planche (6 images, 18 crédits) le dépasserait de 32 : son prix moins ce reste, comme le serveur le refuse.
    images = style["images_planche"] * estimation["credits_par_image"]
    assert images - estimation["plafond_restant"] == 32
    r = client.post(f"/api/styles/{style['id']}/planche")
    assert r.status_code == 409 and DEPASSE.format(32) in r.json()["erreur"], r.text
    # Une série de 12 crédits au Look : « de 26 », par la même règle.
    assert client.get(f"/api/lots/{lid}/references").json()["serie_depasse"] == DEPASSE.format(26)


def test_une_serie_commandee_par_la_version_d_avant_compte_ses_images_rendues(
    client, conn, monkeypatch
):
    """Une série commandée par la version d'avant le plafond, qui ne notait rien à la commande, encore en dessin à la
    mise à jour : ses commandes sont notées avec son travail (sa reprise), sans ligne de coût. Reprise, elle les compte
    avant de lire Meshy ; Meshy rate ensuite une image : les 3 rendues restent comptées, et le plafond tient. Rangée
    après « Réessayer », la série compte ses 4 images une fois."""
    from api.adapters import get_meshy
    from api.adapters.meshy.simule import MeshySimule
    from api.services import plafond, taches
    from tests.api.test_fabrication_ia import _worker_tourne
    from tests.api.test_references import _images_commandees, _objets

    lid, (a, b) = _projet_ia(client, 2)
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    _worker_tourne(cfgmod.charger())  # 24 crédits
    _regler_plafond(client, 36)

    # « 4 autres » sur A, ses 4 images commandées par la version d'avant : notées avec le travail, aucune ligne de coût.
    serie = client.post(f"/api/lots/{lid}/objets/{a}/propositions", json={}).json()["tache_id"]
    meshy = get_meshy(cfgmod.charger())
    commandees = [meshy.image_vers_image("série de la version d'avant") for _ in range(4)]
    taches.noter_reprise(conn, serie, {"meshy": {str(i): m for i, m in enumerate(commandees)}})
    assert plafond.depense(conn, cfgmod.charger()) == 24

    # Meshy rate la 4e : le travail s'arrête, et ses 3 images rendues comptent dans la dépense (33), une fois.
    ratees = {commandees[3]}
    vrai_etat = MeshySimule.etat_tache

    def etat(self, tid):
        if tid in ratees:
            return {"id": tid, "status": "FAILED", "task_error": {"message": "contenu refusé"}}
        return vrai_etat(self, tid)

    monkeypatch.setattr(MeshySimule, "etat_tache", etat)
    _worker_tourne(cfgmod.charger())
    assert taches.lire_tache(conn, serie)["etat"] == "echouee"
    assert plafond.depense(conn, cfgmod.charger()) == 33

    # « Réessayer » passe (33 + 3) ; « 4 autres » sur B dépasserait le plafond de 12 : refusé, rien n'est commandé.
    assert _objets(client, lid)[a]["erreur"]["relancer"] == "Réessayer · 3 crédits"
    assert client.post(f"/api/taches/{serie}/relancer", json={"prix": 3}).status_code == 200
    r = client.post(f"/api/lots/{lid}/objets/{b}/propositions", json={})
    assert r.status_code == 409 and DEPASSE.format(12) in r.json()["erreur"], r.text

    # La reprise ne commande que la ratée ; rangée, la série compte ses 4 images une fois : 36, le plafond, jamais plus.
    ratees.clear()
    images = _images_commandees(cfgmod.charger())
    _worker_tourne(cfgmod.charger())
    assert taches.lire_tache(conn, serie)["etat"] == "terminee"
    assert _images_commandees(cfgmod.charger()) == images + 1
    assert plafond.depense(conn, cfgmod.charger()) == 36
