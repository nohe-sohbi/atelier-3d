"""Avis de l'IA : ce que la phrase V-09 ne dit pas. Une demande à la fois, un avis déjà là ne se redemande pas,
l'attente et l'échec ; en réel (sans réseau : un faux serveur httpx), le prix au plus, le plafond qui refuse avant
toute requête, la requête envoyée et le coût noté."""

import json
from unittest import mock

import httpx
import pytest
from PIL import Image

from api import config as cfgmod
from api import db
from api.adapters import _commun
from api.adapters.claude import get_claude
from api.adapters.claude.base import AVIS_MAX_TOKENS, SCHEMA_AVIS
from api.adapters.claude.simule import ClaudeSimule
from api.services import avis, couts, taches
from api.services.taches import TacheDefinitive
from pipeline import validate
from tests.api.test_validation import _projet
from tests.conftest import ecrire_config
from worker.main import Worker

# Le tarif réglé pour le modèle des tests, en $ par million de jetons (entrée, sortie).
TARIF = (2.0, 10.0)
AVIS_LU = {
    "va": ["Silhouette lisible de loin"],
    "cloche": ["Col trop fin vu de dos"],
    "garder": True,
    "phrase": "Une amphore juste, au col un peu fin.",
}


def _vues(atelier, lid, oid, taille=512):
    """Les 5 vues de la fabrication : de vraies images PNG de 512 × 512 px."""
    rendus = atelier.lots / f"{lid}/{oid}/essai-1" / "asset" / "rendus"
    for vue in validate.VUES:
        Image.new("RGB", (taille, taille), (181, 88, 46)).save(rendus / f"{vue}.png")


def _projet_avec_vues(client, conn, atelier):
    lid, oid, essai = _projet(client, conn, atelier)
    _vues(atelier, lid, oid)
    return lid, oid, essai


def _deuxieme_objet(conn, atelier, lid):
    """Un 2e objet fabriqué dans le même projet, à la Validation, ses 5 vues sur le disque."""
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, generateur) "
        "VALUES (?, 'Lanterne', 'lanterne', 'revue', 'ia', 'meshy')",
        (lid,),
    )
    oid = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    dossier = f"{lid}/{oid}/essai-1"
    (atelier.lots / dossier / "asset" / "rendus").mkdir(parents=True)
    conn.execute(
        "INSERT INTO essais(objet_id, numero, generateur, etat, dossier) VALUES (?, 1, 'meshy', 'pret', ?)",
        (oid, dossier),
    )
    essai = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    conn.commit()
    _vues(atelier, lid, oid)
    return oid, essai


def _reel(atelier, plafond=5.0):
    """Claude en réel : un modèle connu de l'app, son tarif réglé, une clé (jamais appelée pour de vrai ici)."""
    modele = next(iter(couts.TARIFS_CLAUDE))
    ecrire_config(
        atelier.config,
        lambda c: c["services"]["claude"].update(
            {
                "mode": "reel",
                "cle_api": "k-secret",
                "modele": modele,
                "plafond_mensuel_usd": plafond,
                "tarifs_usd_par_million": {modele: list(TARIF)},
            }
        ),
    )
    return modele


def _serveur_claude(monkeypatch, reponse: dict | None = None):
    """Un faux serveur de l'API Claude : note chaque requête reçue et répond `reponse`."""
    requetes: list[dict] = []

    def serveur(requete: httpx.Request) -> httpx.Response:
        requetes.append(json.loads(requete.content))
        return httpx.Response(200, json=reponse or {})

    monkeypatch.setattr(
        _commun,
        "client_http",
        lambda timeout=None, **kw: httpx.Client(transport=httpx.MockTransport(serveur), **kw),
    )
    return requetes


def _reponse(modele, texte, stop="end_turn", entree=2100, sortie=300):
    return {
        "model": modele,
        "stop_reason": stop,
        "content": [{"type": "text", "text": texte}],
        "usage": {"input_tokens": entree, "output_tokens": sortie},
    }


def _avis(client, lid):
    return client.get(f"/api/lots/{lid}/validation").json()["objets"][0]["avis"]


def _demander(client, lid, oid):
    return client.post(f"/api/lots/{lid}/objets/{oid}/avis")


def _executer(conn, tache_id, essai_id):
    cfg = cfgmod.charger()
    return avis.executer(conn, get_claude(cfg), {"essai_id": essai_id}, tache_id=tache_id, cfg=cfg)


def _worker_tourne(cfg):
    w = Worker(verrou="test", tick_s=0.05, backoff_base_s=0, charger_config=lambda: cfg)
    try:
        w.tour()
        assert w.attendre_fin(30)
    finally:
        w.arreter(delai_s=1)


def _taches_avis(conn):
    return conn.execute(
        "SELECT COUNT(*) AS n FROM taches WHERE type = ?", (avis.TYPE_TACHE,)
    ).fetchone()["n"]


# --- une demande à la fois, une fois par fabrication ---------------------------------------------------------


def test_une_seconde_demande_pendant_la_premiere_rend_la_meme_tache(client, conn, atelier):
    lid, oid, _ = _projet_avec_vues(client, conn, atelier)
    assert _avis(client, lid)["bouton"] == "Demander l'avis de l'IA · simulé, gratuit"
    premiere, seconde = _demander(client, lid, oid), _demander(client, lid, oid)
    assert premiere.status_code == seconde.status_code == 202
    assert premiere.json()["tache_id"] == seconde.json()["tache_id"]
    assert _taches_avis(conn) == 1
    attente = _avis(client, lid)
    assert attente["etat"] == "en_cours" and attente["bouton"] is None


def test_un_avis_deja_la_ne_se_redemande_pas(client, conn, atelier):
    lid, oid, essai = _projet_avec_vues(client, conn, atelier)
    tache = _demander(client, lid, oid).json()["tache_id"]
    _executer(conn, tache, essai)
    pret = _avis(client, lid)
    assert pret["etat"] == "pret" and pret["simule"] is True
    assert pret["prix"] == "simulé, gratuit" and pret["bouton"] is None
    r = _demander(client, lid, oid)
    assert r.status_code == 409 and r.json()["erreur"] == avis.DEJA_LA
    assert _taches_avis(conn) == 1


def test_sans_ses_5_vues_l_avis_ne_se_demande_pas(client, conn, atelier):
    lid, oid, _ = _projet(client, conn, atelier)  # une seule vue rendue
    a = _avis(client, lid)
    assert a["bouton"] is None and a["erreur"].startswith("il manque des vues de l'objet : ")
    r = _demander(client, lid, oid)
    assert r.status_code == 409 and "il manque des vues" in r.json()["erreur"]
    assert _taches_avis(conn) == 0


def test_l_attente_puis_l_echec_disent_ou_en_est_l_avis_et_proposent_de_reessayer(
    client, conn, atelier, cfg
):
    lid, oid, _ = _projet_avec_vues(client, conn, atelier)
    tache = _demander(client, lid, oid).json()["tache_id"]
    assert _avis(client, lid)["etat"] == "en_cours"

    with mock.patch.object(
        ClaudeSimule, "avis_rendus", side_effect=RuntimeError("Claude ne répond pas")
    ):
        _worker_tourne(cfg)
    t = conn.execute("SELECT etat, tentatives FROM taches WHERE id = ?", (tache,)).fetchone()
    assert (t["etat"], t["tentatives"]) == ("echouee", 1)  # pas de relance automatique
    echec = _avis(client, lid)
    assert echec["etat"] == "echec"
    assert echec["erreur"] == "l'avis de l'IA n'a pas pu être demandé : Claude ne répond pas"
    assert echec["bouton"] == "Réessayer · simulé, gratuit"

    # « Réessayer » : une nouvelle demande, qui aboutit.
    r = _demander(client, lid, oid)
    assert r.status_code == 202 and r.json()["tache_id"] != tache
    _worker_tourne(cfg)
    assert _avis(client, lid)["etat"] == "pret"


# --- en réel : le prix au plus, le plafond, la requête, le coût --------------------------------------------------


def test_en_reel_le_bouton_annonce_un_prix_au_plus(client, conn, atelier):
    modele = _reel(atelier)
    lid, oid, _ = _projet_avec_vues(client, conn, atelier)
    a = _avis(client, lid)
    assert a["etat"] == "a_demander" and a["simule"] is False
    # 5 vues de 512 px (361 jetons chacune), le texte, et la réponse la plus longue (4 000 jetons à 10 $ le million) :
    # un peu plus de 0,04 $, arrondi au centime supérieur.
    assert a["bouton"] == "Demander l'avis de l'IA · 0,05 $ au plus"
    rendus = atelier.lots / f"{lid}/{oid}/essai-1" / "asset" / "rendus"
    images = [rendus / f"{vue}.png" for vue in validate.VUES]
    au_moins = (5 * 361 * TARIF[0] + AVIS_MAX_TOKENS * TARIF[1]) / 1_000_000
    assert avis.prix_au_plus(cfgmod.charger(), modele, images, "") >= au_moins


def test_en_reel_sans_tarif_pas_de_prix_et_pas_de_demande(client, conn, atelier, monkeypatch):
    _reel(atelier)
    ecrire_config(
        atelier.config,
        lambda c: c["services"]["claude"].update({"modele": "modele-sans-tarif"}),
    )
    requetes = _serveur_claude(monkeypatch)
    lid, oid, _ = _projet_avec_vues(client, conn, atelier)
    a = _avis(client, lid)
    assert a["bouton"] is None and "pas de tarif connu" in a["erreur"]
    r = _demander(client, lid, oid)
    assert r.status_code == 409 and "pas de tarif connu" in r.json()["erreur"]
    assert _taches_avis(conn) == 0 and requetes == []


def test_en_reel_le_plafond_refuse_avant_toute_requete(client, conn, atelier, monkeypatch):
    _reel(atelier, plafond=0.04)  # moins que le prix au plus (0,05 $)
    requetes = _serveur_claude(monkeypatch)
    lid, oid, _ = _projet_avec_vues(client, conn, atelier)
    assert _avis(client, lid)["bouton"] == "Demander l'avis de l'IA · 0,05 $ au plus"
    r = _demander(client, lid, oid)
    assert r.status_code == 409
    assert "plafond mensuel de l'API Claude" in r.json()["erreur"]
    assert "cette demande peut coûter jusqu'à 0.05 $" in r.json()["erreur"]
    assert _taches_avis(conn) == 0 and requetes == []


def test_en_reel_le_plafond_se_reverifie_juste_avant_l_appel(client, conn, atelier, monkeypatch):
    _reel(atelier, plafond=5.0)
    requetes = _serveur_claude(monkeypatch)
    lid, oid, essai = _projet_avec_vues(client, conn, atelier)
    tache = _demander(client, lid, oid).json()["tache_id"]
    # Entre la demande et l'appel, la dépense réelle du mois a monté.
    with db.transaction(conn):
        couts.enregistrer(conn, "claude", "brief", simule=False, usd=4.97)
    with pytest.raises(TacheDefinitive, match="plafond mensuel"):
        _executer(conn, tache, essai)
    assert requetes == []


def test_en_reel_un_avis_demande_reserve_son_prix_au_plus_sous_le_plafond(
    client, conn, atelier, monkeypatch
):
    modele = _reel(atelier, plafond=1.0)
    requetes = _serveur_claude(
        monkeypatch, _reponse(modele, json.dumps(AVIS_LU, ensure_ascii=False))
    )
    lid, oid, _ = _projet_avec_vues(client, conn, atelier)
    autre, _ = _deuxieme_objet(conn, atelier, lid)
    with db.transaction(conn):
        couts.enregistrer(conn, "claude", "brief", simule=False, usd=0.95)

    # 0,95 $ dépensés, 0,05 $ au plus par avis : le premier tient sous 1 $ et réserve son prix au plus…
    premiere = _demander(client, lid, oid)
    assert premiere.status_code == 202
    tache = premiere.json()["tache_id"]
    assert taches.lire_tache(conn, tache)["params"]["prix_au_plus"] == 0.05
    assert couts.reserve_claude(conn) == pytest.approx(0.05)
    # … le second pourrait franchir le plafond : refusé avant la file, sans requête.
    seconde = _demander(client, lid, autre)
    assert seconde.status_code == 409
    assert "0.05 $ réservés par les avis déjà demandés" in seconde.json()["erreur"]
    assert _taches_avis(conn) == 1 and requetes == []

    # Le worker n'envoie que le premier ; noté, il ne réserve plus rien.
    _worker_tourne(cfgmod.charger())
    assert len(requetes) == 1
    assert couts.reserve_claude(conn) == 0


def test_en_reel_juste_avant_l_appel_les_autres_avis_demandes_comptent(
    client, conn, atelier, monkeypatch
):
    modele = _reel(atelier, plafond=1.10)
    requetes = _serveur_claude(
        monkeypatch, _reponse(modele, json.dumps(AVIS_LU, ensure_ascii=False))
    )
    lid, oid, essai = _projet_avec_vues(client, conn, atelier)
    autre, essai_autre = _deuxieme_objet(conn, atelier, lid)
    with db.transaction(conn):
        couts.enregistrer(conn, "claude", "brief", simule=False, usd=0.95)
    # Sous 1,10 $, les deux avis tiennent : deux tâches en file.
    premiere = _demander(client, lid, oid).json()["tache_id"]
    seconde = _demander(client, lid, autre).json()["tache_id"]
    assert premiere != seconde

    # Le plafond baisse à 1 $ avant que le worker les prenne : les deux ne tiennent plus ensemble.
    ecrire_config(
        atelier.config,
        lambda c: c["services"]["claude"].update({"plafond_mensuel_usd": 1.0}),
    )
    with pytest.raises(TacheDefinitive, match="réservés par les avis déjà demandés"):
        _executer(conn, premiere, essai)
    assert requetes == []
    # Le premier a échoué : le second, seul en file, ne compte son prix au plus qu'une fois et part.
    conn.execute("UPDATE taches SET etat = 'echouee' WHERE id = ?", (premiere,))
    conn.commit()
    _executer(conn, seconde, essai_autre)
    assert len(requetes) == 1


def test_en_reel_la_requete_envoie_les_5_vues_le_schema_et_l_effort(
    client, conn, atelier, monkeypatch
):
    modele = _reel(atelier)
    requetes = _serveur_claude(
        monkeypatch, _reponse(modele, json.dumps(AVIS_LU, ensure_ascii=False))
    )
    lid, oid, essai = _projet_avec_vues(client, conn, atelier)
    tache = _demander(client, lid, oid).json()["tache_id"]
    _executer(conn, tache, essai)

    assert len(requetes) == 1
    corps = requetes[0]
    assert corps["model"] == modele and corps["max_tokens"] == AVIS_MAX_TOKENS == 4000
    assert corps["output_config"] == {
        "format": {"type": "json_schema", "schema": SCHEMA_AVIS},
        "effort": "low",
    }
    assert "thinking" not in corps  # jamais désactivé : les modèles récents le refusent
    (message,) = corps["messages"]
    images = [b for b in message["content"] if b["type"] == "image"]
    textes = [b for b in message["content"] if b["type"] == "text"]
    assert len(images) == 5 and len(textes) == 1
    assert all(
        b["source"]["type"] == "base64" and b["source"]["media_type"] == "image/png" for b in images
    )
    assert "Amphore" in textes[0]["text"]


def test_en_reel_le_cout_de_l_avis_est_note_et_affiche(client, conn, atelier, monkeypatch):
    modele = _reel(atelier)
    _serveur_claude(
        monkeypatch,
        _reponse(modele, json.dumps(AVIS_LU, ensure_ascii=False), entree=2100, sortie=300),
    )
    lid, oid, essai = _projet_avec_vues(client, conn, atelier)
    tache = _demander(client, lid, oid).json()["tache_id"]
    _executer(conn, tache, essai)

    ligne = conn.execute(
        "SELECT * FROM couts WHERE service = 'claude' AND type = 'avis'"
    ).fetchone()
    attendu = (2100 * TARIF[0] + 300 * TARIF[1]) / 1_000_000  # 0,0072 $
    assert ligne["simule"] == 0 and ligne["usd"] == pytest.approx(attendu)
    assert (ligne["tokens_entree"], ligne["tokens_sortie"]) == (2100, 300)
    assert (ligne["lot_id"], ligne["tache_id"]) == (lid, tache)
    depense = couts.depense_claude_mois(conn)
    assert depense["avis"] == 1 and depense["usd"] == pytest.approx(attendu, abs=1e-4)

    pret = _avis(client, lid)
    assert pret["etat"] == "pret" and pret["simule"] is False
    assert (pret["va"], pret["cloche"]) == (AVIS_LU["va"], AVIS_LU["cloche"])
    assert pret["conseil"] == "Mieux vaut le garder" and pret["prix"] == "0,01 $"


def test_en_reel_un_modele_date_dans_la_reponse_se_paie_au_tarif_du_modele_demande(
    client, conn, atelier, monkeypatch
):
    modele = _reel(atelier)
    # L'identifiant daté que l'API peut renvoyer pour l'alias demandé : il n'a pas de tarif à lui.
    date = f"{modele}-20261001"
    assert couts.usd_claude(cfgmod.charger(), date, 1_000, 1_000) is None
    _serveur_claude(
        monkeypatch,
        _reponse(date, json.dumps(AVIS_LU, ensure_ascii=False), entree=2100, sortie=300),
    )
    lid, oid, essai = _projet_avec_vues(client, conn, atelier)
    tache = _demander(client, lid, oid).json()["tache_id"]
    _executer(conn, tache, essai)

    ligne = conn.execute("SELECT usd, detail FROM couts WHERE type = 'avis'").fetchone()
    attendu = (2100 * TARIF[0] + 300 * TARIF[1]) / 1_000_000  # au tarif du modèle demandé
    assert ligne["usd"] == pytest.approx(attendu)
    detail = json.loads(ligne["detail"])
    assert (detail["modele"], detail["tarif_connu"], detail["tarif_de"]) == (
        date,
        True,
        modele,
    )
    depense = couts.depense_claude_mois(conn)
    assert depense["usd"] == pytest.approx(attendu, abs=1e-4)
    assert depense["sans_tarif"] == 0
    assert _avis(client, lid)["prix"] == "0,01 $"


def test_en_reel_une_reponse_illisible_se_paie_et_se_note_quand_meme(
    client, conn, atelier, monkeypatch
):
    modele = _reel(atelier)
    _serveur_claude(monkeypatch, _reponse(modele, "", stop="refusal", sortie=20))
    lid, oid, essai = _projet_avec_vues(client, conn, atelier)
    tache = _demander(client, lid, oid).json()["tache_id"]
    with pytest.raises(TacheDefinitive, match="l'avis de l'IA ne se lit pas"):
        _executer(conn, tache, essai)
    ligne = conn.execute("SELECT usd, simule, detail FROM couts WHERE type = 'avis'").fetchone()
    assert ligne["simule"] == 0 and ligne["usd"] > 0
    assert json.loads(ligne["detail"])["lisible"] is False
    assert _avis(client, lid)["etat"] != "pret"


# --- un appel coupé ne repart pas tout seul ------------------------------------------------------------------


class Coupure(BaseException):
    """Le courant coupe pendant l'appel : rien ne revient, ni réponse ni erreur."""


def test_en_reel_un_appel_coupe_ne_repart_pas_tout_seul_et_compte_son_prix_au_plus(
    client, conn, atelier, monkeypatch
):
    _reel(atelier)
    requetes: list[dict] = []

    def serveur(requete: httpx.Request) -> httpx.Response:
        requetes.append(json.loads(requete.content))
        raise Coupure()

    monkeypatch.setattr(
        _commun,
        "client_http",
        lambda timeout=None, **kw: httpx.Client(transport=httpx.MockTransport(serveur), **kw),
    )
    lid, oid, _ = _projet_avec_vues(client, conn, atelier)
    tache = _demander(client, lid, oid).json()["tache_id"]
    cfg = cfgmod.charger()

    # L'appel part, puis tout s'arrête : la tâche reste « en cours », rien n'est revenu.
    avant = Worker(verrou="avant", tick_s=0.05, backoff_base_s=0, charger_config=lambda: cfg)
    try:
        avant.tour()
        assert avant.attendre_fin(30)
    finally:
        avant.arreter(delai_s=1)
    assert len(requetes) == 1
    assert taches.lire_tache(conn, tache)["etat"] == "en_cours"
    assert couts.depense_claude_mois(conn)["avis"] == 0

    # Au redémarrage, la tâche est reprise : elle ne rappelle pas Claude, elle finit en échec.
    _worker_tourne(cfg)
    assert len(requetes) == 1
    assert taches.lire_tache(conn, tache)["etat"] == "echouee"
    echec = _avis(client, lid)
    assert echec["etat"] == "echec"
    assert echec["bouton"] == "Réessayer · 0,05 $ au plus"
    assert echec["erreur"] == (
        "l'appel à Claude a été coupé (l'app s'est arrêtée pendant l'appel) ; faute de réponse, son prix au plus "
        "(0,05 $) compte dans la dépense du mois"
    )
    # Faute de réponse, on ne sait pas s'il a été facturé : son prix au plus compte, noté comme une estimation.
    ligne = conn.execute(
        "SELECT usd, simule, tache_id, detail FROM couts WHERE type = 'avis'"
    ).fetchone()
    assert (ligne["usd"], ligne["simule"], ligne["tache_id"]) == (0.05, 0, tache)
    assert json.loads(ligne["detail"])["estimation"] is True
    depense = couts.depense_claude_mois(conn)
    assert depense["avis"] == 1 and depense["usd"] == pytest.approx(0.05)


# --- une requête partie sans réponse compte comme un appel coupé ; arrêtée avant l'envoi, elle ne coûte rien ---


def _reseau_qui_leve(monkeypatch, erreur: type[httpx.TransportError]) -> list:
    """Un faux réseau vers l'API Claude qui lève `erreur` à chaque requête, sans jamais répondre."""
    tentatives: list[httpx.Request] = []

    def serveur(requete: httpx.Request) -> httpx.Response:
        tentatives.append(requete)
        raise erreur("simulée", request=requete)

    monkeypatch.setattr(
        _commun,
        "client_http",
        lambda timeout=None, **kw: httpx.Client(transport=httpx.MockTransport(serveur), **kw),
    )
    return tentatives


@pytest.mark.parametrize(
    ("erreur", "raison"),
    [
        (httpx.ReadTimeout, "Claude n'a pas répondu à temps"),
        (httpx.ReadError, "la connexion à Claude s'est coupée avant sa réponse"),
        (
            httpx.RemoteProtocolError,
            "la connexion à Claude s'est coupée avant sa réponse",
        ),
        (httpx.WriteError, "la connexion à Claude s'est coupée avant sa réponse"),
    ],
)
def test_en_reel_une_requete_partie_sans_reponse_compte_son_prix_au_plus(
    client, conn, atelier, monkeypatch, erreur, raison
):
    _reel(atelier)
    tentatives = _reseau_qui_leve(monkeypatch, erreur)
    lid, oid, _ = _projet_avec_vues(client, conn, atelier)
    tache = _demander(client, lid, oid).json()["tache_id"]
    _worker_tourne(cfgmod.charger())

    assert len(tentatives) == 1  # sans relance automatique
    assert taches.lire_tache(conn, tache)["etat"] == "echouee"
    echec = _avis(client, lid)
    assert echec["etat"] == "echec"
    assert echec["bouton"] == "Réessayer · 0,05 $ au plus"
    assert echec["erreur"] == (
        f"{raison} ; faute de réponse, son prix au plus (0,05 $) compte dans la dépense du mois"
    )
    # Claude a pu la traiter et la facturer : son prix au plus compte, noté comme une estimation.
    ligne = conn.execute(
        "SELECT usd, simule, tache_id, detail FROM couts WHERE type = 'avis'"
    ).fetchone()
    assert (ligne["usd"], ligne["simule"], ligne["tache_id"]) == (0.05, 0, tache)
    assert json.loads(ligne["detail"])["estimation"] is True
    assert couts.depense_claude_mois(conn)["usd"] == pytest.approx(0.05)


@pytest.mark.parametrize(
    ("erreur", "raison"),
    [
        (httpx.ConnectError, "injoignable (la connexion n'aboutit pas)"),
        (httpx.ConnectTimeout, "délai dépassé"),
        (httpx.ProxyError, "injoignable (la connexion n'aboutit pas)"),
    ],
)
def test_en_reel_une_requete_arretee_avant_l_envoi_ne_coute_rien(
    client, conn, atelier, monkeypatch, erreur, raison
):
    _reel(atelier)
    tentatives = _reseau_qui_leve(monkeypatch, erreur)
    lid, oid, _ = _projet_avec_vues(client, conn, atelier)
    tache = _demander(client, lid, oid).json()["tache_id"]
    _worker_tourne(cfgmod.charger())

    assert len(tentatives) == 1  # sans relance automatique
    assert taches.lire_tache(conn, tache)["etat"] == "echouee"
    echec = _avis(client, lid)
    assert echec["etat"] == "echec"
    assert echec["bouton"] == "Réessayer · 0,05 $ au plus"
    assert echec["erreur"] == f"l'avis de l'IA n'a pas pu être demandé : {raison}"
    # Rien n'est parti : rien n'est noté.
    assert conn.execute("SELECT COUNT(*) AS n FROM couts").fetchone()["n"] == 0
    assert couts.depense_claude_mois(conn)["usd"] == 0


def test_relancer_un_avis_dit_son_prix_comme_son_reessayer(client, conn, atelier):
    """Relancer, depuis la liste des travaux, une demande d'avis échouée rappelle Claude : son bouton dit le même prix
    que « Réessayer » à la Validation (« simulé, gratuit », ou en réel son prix au plus), et son clic le porte.
    """
    lid, oid, _ = _projet_avec_vues(client, conn, atelier)
    tid = _demander(client, lid, oid).json()["tache_id"]
    conn.execute("UPDATE taches SET etat = 'echouee', erreur = 'panne' WHERE id = ?", (tid,))
    conn.commit()

    def relancer() -> dict:
        return next(t for t in client.get("/api/worker/taches").json()["taches"] if t["id"] == tid)[
            "relancer"
        ]

    assert relancer() == {"texte": "Relancer · simulé, gratuit", "corps": {"prix": 0}}
    assert _avis(client, lid)["bouton"] == "Réessayer · simulé, gratuit"
    _reel(atelier)
    prix = avis.prix_d_un_avis(conn, cfgmod.charger(), db.une(conn, "SELECT id FROM essais")["id"])
    assert _avis(client, lid)["bouton"] == f"Réessayer · {avis.au_plus(prix)}"
    assert relancer() == {"texte": f"Relancer · {avis.au_plus(prix)}", "corps": {"prix": prix}}
