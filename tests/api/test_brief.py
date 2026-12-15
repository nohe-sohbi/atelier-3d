"""Proposition de liste (B2) : tâche `proposer_liste`, Claude simulé, validation du JSON, re-proposition."""

import json

import pytest

from api.adapters.claude.simule import ClaudeSimule, proposition_brief_simulee
from api.services import brief, taches
from api.services import generateurs_registre as reg
from api.services import styles as styles_svc
from api.services.taches import TacheDefinitive
from tests.fabrique_generateur import ecrire_generateur
from worker import handlers
from worker.main import Worker

BESOIN = "Un camp de légionnaires : armes, mobilier, contenants et un peu de décor."


def _lot(client, **corps):
    r = client.post(
        "/api/lots",
        json={"nom": "", "theme": "Rome antique", "besoin": BESOIN, **corps},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _worker_tourne(cfg):
    w = Worker(verrou="test", tick_s=0.05, backoff_base_s=0, charger_config=lambda: cfg)
    try:
        w.tour()
        assert w.attendre_fin(30)
    finally:
        w.arreter(delai_s=1)


def _proposer(client, conn, cfg, lot_id):
    r = client.post(f"/api/lots/{lot_id}/proposition")
    assert r.status_code == 202, r.text
    tid = r.json()["tache_id"]
    assert taches.lire_tache(conn, tid)["file"] == "api"
    _worker_tourne(cfg)
    t = client.get(f"/api/taches/{tid}").json()
    assert t["etat"] == "terminee", t
    return client.get(f"/api/lots/{lot_id}/objets").json()


def test_le_handler_est_enregistre():
    assert handlers.HANDLERS["proposer_liste"].__module__ == "worker.handlers.proposer_liste"


def test_le_schema_ne_demande_jamais_la_voie():
    props = brief.SCHEMA["properties"]["objets"]["items"]["properties"]
    assert "voie" not in props and "generateur" not in props
    assert set(props["nature"]["enum"]) == set(brief.NATURES)


def test_proposer_exige_un_besoin_et_un_style(client, conn):
    lot = _lot(client, besoin="")
    r = client.post(f"/api/lots/{lot['id']}/proposition")
    assert r.status_code == 409 and "écris ce que tu veux" in r.json()["erreur"]
    conn.execute("UPDATE lots SET besoin = 'x', style_id = NULL WHERE id = ?", (lot["id"],))
    conn.commit()
    r = client.post(f"/api/lots/{lot['id']}/proposition")
    assert r.status_code == 409 and "style" in r.json()["erreur"]
    assert client.post("/api/lots/999/proposition").status_code == 404


def test_proposition_simulee_classee_et_routee(client, conn, cfg, atelier):
    ecrire_generateur(atelier.generateurs, "caisse", types=["caisse", "coffre"])
    lot = _lot(client)
    r = _proposer(client, conn, cfg, lot["id"])
    objets = r["objets"]
    assert r["simule"] is True and r["proposition"]["etat"] == "terminee"
    assert 6 <= len(objets) <= 8 and all(o["nom"].startswith("Objet simulé") for o in objets)
    # Des noms simples, « Objet simulé 4 » : la nature de chaque objet est une donnée, que ni son nom ni sa
    # description ne redisent ; « mixte » n'est plus une façon de fabriquer et ne s'écrit nulle part, et l'objet en
    # deux pièces ne parle pas de ses pièces (passé par IA, il n'en a plus).
    assert [o["nom"] for o in objets] == [f"Objet simulé {i}" for i in range(1, len(objets) + 1)]
    assert not any(mot in o["description"] for o in objets for mot in ("mixte", "pièce", "(", ")"))
    natures = {o["nature"] for o in objets}
    assert natures == {"geometrique", "ornemental", "mixte", "personnage"}
    par_nature = {}
    for o in objets:
        par_nature.setdefault(o["nature"], []).append(o)
    # géométrique sur un type connu du générateur → code ; sur un type inconnu → à créer
    code = [o for o in par_nature["geometrique"] if o["voie"] == "code"]
    assert (
        code
        and code[0]["type_objet"] == "caisse"
        and code[0]["generateur"] == "caisse"
        and code[0]["regle_id"] == 3
    )
    # Sa taille vient du style, et sa ligne le dit.
    assert code[0]["dimensions"] == {
        "largeur": 0.6,
        "profondeur": 0.4,
        "hauteur": 0.4,
        "source": "style",
        "origine": "du style",
    }
    a_creer = [o for o in par_nature["geometrique"] if o["voie"] == "a_creer"]
    assert (
        a_creer
        and a_creer[0]["dimensions"]["source"] == "claude"
        and a_creer[0]["dimensions"]["origine"] == "proposée par Claude"
        and "Claude Code" in a_creer[0]["raison_voie"]
    )
    assert all(o["voie"] == "ia" and o["generateur"] == "meshy" for o in par_nature["ornemental"])
    mixte = par_nature["mixte"][0]
    assert (
        mixte["voie"] == "a_creer" and len(mixte["pieces"]) == 2
    )  # aucun générateur pour le fût simulé
    assert [p["voie"] for p in mixte["pieces"]] == ["a_creer", "ia"]
    perso = par_nature["personnage"][0]
    assert perso["voie"] == "hors_perimetre" and perso["retire"] is True
    assert all(o["voie_forcee"] is False for o in objets)
    assert r["resume"]["hors_perimetre"] == 0 and r["resume"]["a_creer"] >= 2
    assert r["resume"]["credits_estimes"] == 42 * len(par_nature["ornemental"])

    tete = client.get(f"/api/lots/{lot['id']}").json()
    # Claude simulé nomme le projet par les premiers mots de sa demande : sa première phrase, sans son point.
    assert (
        tete["nom"] == BESOIN.split(".")[0]
        and tete["nom_propose"] == tete["nom"]
        and tete["etape_courante"] == 1
    )
    cout = conn.execute("SELECT * FROM couts WHERE service = 'claude'").fetchone()
    assert (
        cout["type"] == "brief"
        and cout["simule"] == 1
        and cout["lot_id"] == lot["id"]
        and cout["usd"] == 0
    )
    assert json.loads(cout["detail"])["modele"] == "claude-sonnet-5-5"
    assert (
        cout["tokens_entree"] > 0
        and cout["tokens_sortie"] > 0
        and cout["tache_id"] == r["proposition"]["id"]
    )
    ev = conn.execute("SELECT * FROM evenements WHERE type = 'liste_proposee'").fetchone()
    assert "(simulée)" in ev["titre"] and ev["lien"] == f"/projets/{lot['id']}/objets"


def test_reproposer_garde_les_decisions_et_le_nom(client, conn, cfg, atelier):
    ecrire_generateur(atelier.generateurs, "caisse")
    lot = _lot(client)
    lid = lot["id"]
    r = _proposer(client, conn, cfg, lid)
    a_creer = next(
        o for o in r["objets"] if o["voie"] == "a_creer" and o["nature"] == "geometrique"
    )
    decoche = next(o for o in r["objets"] if o["voie"] == "ia")
    client.patch(f"/api/lots/{lid}/objets/{a_creer['id']}", json={"voie": "ia"})
    client.patch(f"/api/lots/{lid}/objets/{decoche['id']}", json={"retenu": False})
    client.patch(f"/api/lots/{lid}", json={"nom": "Mon camp"})

    r2 = _proposer(client, conn, cfg, lid)
    assert len(r2["objets"]) == len(r["objets"])  # même besoin : même liste simulée
    par_type = {o["type_objet"]: o for o in r2["objets"]}
    assert (
        par_type[a_creer["type_objet"]]["voie"] == "ia"
        and par_type[a_creer["type_objet"]]["voie_forcee"] is True
    )
    assert par_type[decoche["type_objet"]]["retire"] is True
    assert (
        client.get(f"/api/lots/{lid}").json()["nom"] == "Mon camp"
    )  # un nom saisi n'est pas écrasé
    assert (
        conn.execute("SELECT COUNT(*) AS n FROM couts WHERE service = 'claude'").fetchone()["n"]
        == 2
    )
    # Les anciens objets au brief ont été remplacés, pas empilés
    assert conn.execute("SELECT COUNT(*) AS n FROM objets WHERE lot_id = ?", (lid,)).fetchone()[
        "n"
    ] == len(r2["objets"])


def test_une_proposition_en_cours_n_est_pas_doublee(client, conn, cfg):
    lot = _lot(client)
    t1 = client.post(f"/api/lots/{lot['id']}/proposition").json()["tache_id"]
    t2 = client.post(f"/api/lots/{lot['id']}/proposition").json()["tache_id"]
    assert t1 == t2
    assert client.get(f"/api/lots/{lot['id']}/objets").json()["proposition"] == {
        "id": t1,
        "etat": "en_attente",
        "erreur": None,
        "texte": "Claude écrit ta liste…",
    }


def test_le_prompt_systeme_donne_le_style_et_les_types_connus(conn, atelier):
    ecrire_generateur(atelier.generateurs, "caisse", types=["caisse", "coffre"])
    style = styles_svc.charger_style("rome-stylise-v0")
    gens, _ = reg.manifestes()
    types = reg.types_connus(gens) + ["scutum"]
    p = brief.prompt_systeme(style, types)
    assert "Types connus : caisse, coffre, scutum" in p
    assert "terre_cuite" in p and "petit_prop (≤ 2000 tris)" in p and "scutum 0.65×0.2×1.1 m" in p
    assert "voie" not in p.lower().replace(
        "voie de fabrication", ""
    )  # Claude ne choisit pas la voie


def test_simule_deterministe_et_honnete():
    system = "Types connus : caisse, coffre.\nMatériaux disponibles : bois, fer, cuir.\n"
    a = proposition_brief_simulee(system, "Besoin A")
    b = proposition_brief_simulee(system, "Besoin A")
    c = proposition_brief_simulee(system, "Besoin B")
    assert a == b and a["objets"] != c["objets"]
    assert all("simulé" in o["nom"] and "simulée" in o["description"] for o in a["objets"])
    assert a["objets"][0]["type_objet"] == "caisse" and a["objets"][0]["materiaux"] == [
        "bois",
        "fer",
    ]
    reponse, usage = ClaudeSimule({}).completer_json(system, "Besoin A", brief.SCHEMA)
    assert reponse == a and usage["tokens_sortie"] > 0
    brief.valider_reponse(a)  # conforme au schéma de l'app


@pytest.mark.parametrize(
    "reponse, attendu",
    [
        ({}, "sans liste"),
        ({"objets": []}, "sans liste"),
        ({"objets": [{"nom": ""}]}, "nom manquant"),
        (
            {"objets": [{"nom": "X", "nature": "bizarre", "categorie": "petit_prop"}]},
            "nature 'bizarre'",
        ),
        (
            {"objets": [{"nom": "X", "nature": "ornemental", "categorie": "xl"}]},
            "catégorie 'xl'",
        ),
        (
            {
                "objets": [
                    {
                        "nom": "X",
                        "nature": "mixte",
                        "categorie": "petit_prop",
                        "pieces": [{"nom": "a", "nature": "geometrique"}],
                    }
                ]
            },
            "au moins 2 pièces",
        ),
    ],
)
def test_reponse_invalide_refusee(reponse, attendu):
    with pytest.raises(brief.PropositionInvalide, match=attendu):
        brief.valider_reponse(reponse)


def test_valider_reponse_normalise_et_dedoublonne():
    r = brief.valider_reponse(
        {
            "nom_lot": " Camp ",
            "objets": [
                {
                    "nom": "Bouclier",
                    "type_objet": "Bouclier_Rond",
                    "nature": "geometrique",
                    "categorie": "petit_prop",
                    "dimensions_m": {
                        "largeur": "0.6",
                        "profondeur": 0,
                        "hauteur": None,
                    },
                    "symetrique": "Z",
                    "famille": "???",
                },
                {
                    "nom": "Bouclier bis",
                    "type_objet": "bouclier rond",
                    "nature": "geometrique",
                    "categorie": "petit_prop",
                },
            ],
        }
    )
    assert r["nom_lot"] == "Camp" and len(r["objets"]) == 1
    o = r["objets"][0]
    assert (
        o["type_objet"] == "bouclier rond" and o["symetrique"] is None and o["famille"] == "props"
    )
    assert o["dimensions"] == {"largeur": 0.6, "profondeur": 0.5, "hauteur": 0.5}


class _ClaudeCasse:
    mode = "reel"

    def __init__(self, reponse=None, erreur=None):
        self.reponse, self.erreur = reponse, erreur

    def completer_json(self, system, user, schema):
        if self.erreur:
            raise self.erreur
        return self.reponse, {"tokens_entree": 1, "tokens_sortie": 1, "modele": "test"}


def test_reponse_inexploitable_echoue_clairement(client, conn):
    lot = _lot(client)
    with pytest.raises(
        RuntimeError, match="réponse de Claude inexploitable : objet 1 : nom manquant"
    ):
        brief.executer_proposition(
            conn, _ClaudeCasse({"objets": [{"nom": ""}]}), {"lot_id": lot["id"]}
        )
    assert client.get(f"/api/lots/{lot['id']}/objets").json()["objets"] == []


def test_cle_absente_est_definitive(client, conn):
    lot = _lot(client)
    with pytest.raises(TacheDefinitive, match="clé API Claude absente"):
        brief.executer_proposition(
            conn,
            _ClaudeCasse(
                erreur=RuntimeError("clé API Claude absente : renseigne-la dans Réglages")
            ),
            {"lot_id": lot["id"]},
        )


def test_reponse_reelle_non_simulee_n_est_pas_marquee(client, conn):
    lot = _lot(client)
    reponse = {
        "nom_lot": "Camp",
        "objets": [
            {
                "nom": "Amphore",
                "type_objet": "amphore",
                "nature": "ornemental",
                "categorie": "prop_moyen",
                "description": "Contenant",
                "dimensions_m": {"largeur": 0.4, "profondeur": 0.4, "hauteur": 0.9},
                "materiaux": ["terre_cuite"],
            }
        ],
    }
    brief.executer_proposition(conn, _ClaudeCasse(reponse), {"lot_id": lot["id"]})
    r = client.get(f"/api/lots/{lot['id']}/objets").json()
    assert r["simule"] is False and r["objets"][0]["voie"] == "ia"
    # amphore est dans dimensions_m du style : ce sont ses dimensions qui font foi
    assert r["objets"][0]["dimensions"] == {
        "largeur": 0.35,
        "profondeur": 0.35,
        "hauteur": 0.9,
        "source": "style",
        "origine": "du style",
    }


def test_claude_simule_nomme_le_projet_par_les_premiers_mots_de_sa_demande():
    from api.adapters.claude.simule import nom_tire_de

    def nom(besoin):
        return nom_tire_de(brief.prompt_utilisateur({"theme": "", "besoin": besoin}))

    demande = "Des tonneaux, des caisses et une lanterne pour un petit port de pêche"
    assert nom(demande) == demande
    assert (
        nom("Des contenants pour un port romain. Et du décor !")
        == "Des contenants pour un port romain"
    )
    assert nom("Trois amphores…\nUn banc.") == "Trois amphores"
    # Jamais le nom d'office d'avant.
    assert "simulé" not in nom(demande)
    # Le nom que reçoit l'app : 120 caractères au plus, coupé entre deux mots.
    longue = "Des caisses " * 20
    reponse = proposition_brief_simulee(
        "", brief.prompt_utilisateur({"theme": "", "besoin": longue})
    )
    nom_lot = brief.valider_reponse(reponse)["nom_lot"]
    assert len(nom_lot) <= 120 and longue.startswith(nom_lot) and not nom_lot.endswith(" ")


def test_proposer_la_liste_dit_son_prix_avant_le_clic(client, conn, atelier):
    """En simulé : « Proposer la liste · simulé, gratuit ». En réel, le prix au plus d'un appel à Claude (ses messages
    comptés large, la réponse au plus long, au tarif du modèle réglé), comme l'avis de l'IA ; sans tarif connu pour le
    modèle, le bouton le dit. Rien n'est appelé pour le dire."""
    from api import config as cfgmod
    from api.services import couts
    from tests.conftest import ecrire_config

    lot = _lot(client)
    assert (
        client.get(f"/api/lots/{lot['id']}/objets").json()["proposer"]
        == "Proposer la liste · simulé, gratuit"
    )
    modele = next(iter(couts.TARIFS_CLAUDE))
    ecrire_config(
        atelier.config,
        lambda c: c["services"]["claude"].update(
            {"mode": "reel", "cle_api": "k-secret", "modele": modele}
        ),
    )
    prix = brief.prix_au_plus(conn, cfgmod.charger(), lot | {"style_id": lot["style"]["id"]})
    assert prix is not None and prix > 0
    texte = client.get(f"/api/lots/{lot['id']}/objets").json()["proposer"]
    assert texte == f"Proposer la liste · {prix:.2f}".replace(".", ",") + " $ au plus"
    ecrire_config(atelier.config, lambda c: c["services"]["claude"].update({"modele": "inconnu"}))
    assert (
        client.get(f"/api/lots/{lot['id']}/objets").json()["proposer"]
        == "Proposer la liste · prix inconnu (tarif du modèle absent)"
    )


def test_creer_dit_le_prix_de_proposer_les_objets_avant_le_clic(client, conn, atelier):
    """Créer n'a pas encore de projet : l'API dit le prix de « Proposer les objets » (et de « Réessayer » après un envoi
    raté) pour la demande tapée et le style choisi, par la même fonction que « Proposer la liste ». Rien n'est
    enregistré ni demandé à Claude."""
    from api import db
    from api.services import couts
    from tests.conftest import ecrire_config

    style_id = client.get("/api/styles").json()["styles"][0]["id"]
    demande = {"besoin": BESOIN, "style_id": style_id}
    projets = db.une(conn, "SELECT COUNT(*) AS n FROM lots")["n"]
    assert client.post("/api/lots/estimation-proposition", json=demande).json() == {
        "proposer": "Proposer les objets · simulé, gratuit",
        "reessayer": "Réessayer · simulé, gratuit",
    }
    modele = next(iter(couts.TARIFS_CLAUDE))
    ecrire_config(
        atelier.config,
        lambda c: c["services"]["claude"].update(
            {"mode": "reel", "cle_api": "k-secret", "modele": modele}
        ),
    )
    estime = client.post("/api/lots/estimation-proposition", json=demande).json()
    # Le même prix que « Proposer la liste » d'un projet de cette demande dans ce style.
    lot = _lot(client, theme="", style_id=style_id)
    proposer = client.get(f"/api/lots/{lot['id']}/objets").json()["proposer"]
    prix = proposer.removeprefix("Proposer la liste · ")
    assert prix.endswith(" $ au plus") and proposer != prix
    assert estime == {
        "proposer": f"Proposer les objets · {prix}",
        "reessayer": f"Réessayer · {prix}",
    }
    # Sans demande tapée, rien à chiffrer : le bouton attend la phrase.
    vide = client.post(
        "/api/lots/estimation-proposition", json={"besoin": " ", "style_id": style_id}
    )
    assert vide.json()["proposer"] == "Proposer les objets"
    assert (
        db.une(conn, "SELECT COUNT(*) AS n FROM lots")["n"] == projets + 1
    )  # le seul créé ici, par le test
    assert not db.une(conn, "SELECT 1 FROM taches WHERE type = 'proposer_liste'")


def test_relancer_une_demande_de_liste_dit_son_prix_et_le_verifie(client, conn, atelier):
    """Relancer une demande de liste rappelle Claude : la liste des travaux dit son prix, « Relancer · simulé, gratuit »
    en simulé, son prix au plus en réel (celui de « Proposer la liste »), et le clic le porte ; un écran resté sur
    l'ancien prix est refusé, rien ne part."""
    from api import config as cfgmod
    from api.services import avis, couts
    from api.services import lots as lots_svc
    from tests.conftest import ecrire_config

    lot = _lot(client)
    tid = client.post(f"/api/lots/{lot['id']}/proposition").json()["tache_id"]
    conn.execute("UPDATE taches SET etat = 'echouee' WHERE id = ?", (tid,))
    conn.commit()

    def bouton() -> dict:
        lignes = {t["id"]: t for t in client.get("/api/worker/taches").json()["taches"]}
        return lignes[tid]["relancer"]

    assert bouton() == {"texte": "Relancer · simulé, gratuit", "corps": {"prix": 0}}
    modele = next(iter(couts.TARIFS_CLAUDE))
    ecrire_config(
        atelier.config,
        lambda c: c["services"]["claude"].update(
            {"mode": "reel", "cle_api": "k-secret", "modele": modele}
        ),
    )
    prix = brief.prix_au_plus(conn, cfgmod.charger(), lots_svc._ligne(conn, lot["id"]))
    assert bouton() == {"texte": f"Relancer · {avis.au_plus(prix)}", "corps": {"prix": prix}}
    # L'écran d'avant disait « simulé, gratuit » : Claude est passé en réel entre-temps.
    r = client.post(f"/api/taches/{tid}/relancer", json={"prix": 0})
    assert r.status_code == 409
    assert r.json()["erreur"] == (
        f"Le prix a changé : ce geste coûterait maintenant {avis.au_plus(prix)}, pas « simulé, gratuit ». "
        "Relis l'écran avant de recommencer."
    )
    assert taches.lire_tache(conn, tid)["etat"] == "echouee"
    assert client.post(f"/api/taches/{tid}/relancer", json={"prix": prix}).status_code == 200
