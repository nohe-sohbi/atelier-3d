"""Un objet en échec : sa cause décidée là où l'erreur arrive, la phrase qui la dit, ses boutons et leur prix, sa
notification, la tâche d'une fabrication remplacée, le retrait du projet."""

import json
import os
from pathlib import Path

import pytest

from api import db
from api.adapters import get_meshy
from api.adapters.meshy.base import (
    CommandeInconnue,
    CreditsInsuffisants,
    RefusMeshy,
)
from api.adapters.meshy.simule import MeshySimule
from api.services import (
    echecs,
    evenements,
    fabrication,
    fabrication_ia,
    generation,
    taches,
)
from api.services import lots as lots_svc
from pipeline import blender, pack_glb
from tests.api.test_fabrication_ia import _objet_ia_choisi, _prendre, _worker_tourne
from tests.conftest import ecrire_config
from tests.fabrique_generateur import ecrire_generateur
from worker import handlers
from worker.main import Worker

DELAI = "Blender ne finit pas « finir » (délai dépassé : 900 s)"
GLB_ABIME = "RuntimeError: Error: Bad GLB: file size doesn't match"
REFAIRE_GRATUIT = "Refaire · gratuit"
REFAIRE_30 = "Refaire · 30 crédits"
AUTRE_IMAGE = "Choisir une autre image · 30 crédits"
RETIRER = "Retirer du projet"
REMETTRE = "Remettre dans le projet"


@pytest.mark.parametrize(
    ("echec", "voie", "phrase"),
    [
        (
            {"cause": echecs.BLENDER_INTROUVABLE},
            "ia",
            "Blender est introuvable · Régler Blender",
        ),
        (
            {"cause": echecs.BLENDER_TROP_LONG, "fois": 4},
            "ia",
            "Blender a mis trop de temps, 4 fois de suite · Refaire",
        ),
        (
            {"cause": echecs.BLENDER_TROP_LONG, "fois": 1},
            "ia",
            "Blender a mis trop de temps · Refaire",
        ),
        (
            {"cause": echecs.BLENDER_ARRETE, "etape": "finition"},
            "ia",
            "Blender s'est arrêté pendant la finition · Refaire",
        ),
        (
            {"cause": echecs.BLENDER_ARRETE, "etape": "import"},
            "ia",
            "Blender s'est arrêté pendant l'import · Refaire",
        ),
        (
            {"cause": echecs.BLENDER_ARRETE, "etape": "rendus"},
            "code",
            "Blender s'est arrêté pendant les rendus · Refaire",
        ),
        (
            {"cause": echecs.BLENDER_ARRETE, "etape": "generation"},
            "code",
            "Blender s'est arrêté pendant la construction · Refaire",
        ),
        (
            {"cause": echecs.BLENDER_ARRETE},
            "code",
            "Blender s'est arrêté · Refaire",
        ),
        (
            {"cause": echecs.SCRIPT},
            "code",
            "Le script n'a pas pu construire l'objet · Choisir une autre version",
        ),
        (
            {"cause": echecs.ARRETEE},
            "ia",
            "Tu as arrêté cette fabrication · Refaire",
        ),
        (
            {"cause": echecs.FICHIER_ABIME},
            "ia",
            "Le fichier reçu de Meshy est abîmé · Refaire",
        ),
        (
            {"cause": echecs.CONTROLES, "nouveaux_objets": 3},
            "ia",
            "Les contrôles ratent encore après 3 nouveaux objets · Choisir une autre image",
        ),
        (
            {"cause": echecs.CONTROLES, "nouveaux_objets": 1},
            "ia",
            "Les contrôles ratent encore après 1 nouvel objet · Choisir une autre image",
        ),
        (
            {"cause": echecs.CONTROLES, "nouveaux_objets": 0},
            "code",
            "Les contrôles ratent · Choisir une autre version",
        ),
        (
            {"cause": echecs.MESHY_CREDITS},
            "ia",
            "Meshy refuse : crédits insuffisants · Recharger ton compte Meshy",
        ),
        (
            {"cause": echecs.MESHY_PAS_LIVRE},
            "ia",
            "Meshy n'a pas livré l'objet à temps · Refaire",
        ),
        (
            {"cause": echecs.MESHY_ECHEC},
            "ia",
            "Meshy n'a pas réussi à fabriquer l'objet · Refaire",
        ),
        (
            {"cause": echecs.VERIFICATEUR_INTROUVABLE},
            "ia",
            "Le vérificateur de fichiers est introuvable · Le régler",
        ),
        ({"cause": echecs.AUTRE}, "ia", "La fabrication a échoué · Refaire"),
        # Une fabrication échouée avant qu'on garde les causes.
        (None, "ia", "La fabrication a échoué · Refaire"),
    ],
)
def test_la_phrase_de_chaque_cause(echec, voie, phrase):
    assert echecs.motif(echec, voie) == phrase
    # « Génération » ne s'écrit dans aucun motif : Blender construit un objet par son script, ou importe l'objet reçu.
    assert "génération" not in phrase.casefold()


def test_aucune_etape_ne_se_dit_generation():
    assert "génération" not in " ".join(echecs.PENDANT.values()).casefold()


def test_le_lien_de_chaque_cause():
    for cause in (echecs.BLENDER_INTROUVABLE, echecs.VERIFICATEUR_INTROUVABLE):
        assert echecs.lien({"cause": cause}, 3, 7) == "/reglages"
    for cause in (
        echecs.BLENDER_TROP_LONG,
        echecs.BLENDER_ARRETE,
        echecs.FICHIER_ABIME,
        echecs.SCRIPT,
        echecs.CONTROLES,
        echecs.MESHY_CREDITS,
        echecs.MESHY_PAS_LIVRE,
        echecs.MESHY_ECHEC,
        echecs.ARRETEE,
        echecs.AUTRE,
    ):
        assert echecs.lien({"cause": cause}, 3, 7) == "/projets/3/fabrication?objet=7"
    assert echecs.lien(None, 3, 7) == "/projets/3/fabrication?objet=7"


# --- un projet d'un objet fait par IA, son objet 3D reçu de Meshy ------------------------------------------


def _generer(conn, cfg, tid) -> int:
    """La tâche Meshy jouée sans attente entre deux lectures ; renvoie la tâche de finition mise en file."""
    _prendre(conn, tid)
    r = fabrication_ia.executer_generation(
        conn,
        get_meshy(cfg),
        cfg,
        taches.lire_tache(conn, tid)["params"],
        tache_id=tid,
        attente_s=0,
    )
    taches.terminer_tache(conn, tid, r)
    return r["finition"]


def _objet_recu(client, conn, cfg) -> tuple[int, int]:
    """Un projet d'un objet fait par IA dont l'objet 3D est reçu de Meshy : sa finition attend dans la file."""
    lid, oid = _objet_ia_choisi(client, cfg)
    _generer(conn, cfg, client.post(f"/api/lots/{lid}/lancer").json()["taches"][0])
    return lid, oid


def _essai(conn, oid) -> dict:
    """La dernière fabrication de l'objet."""
    return db.une(
        conn,
        "SELECT * FROM essais WHERE objet_id = ? ORDER BY numero DESC LIMIT 1",
        (oid,),
    )


def _recu(conn, oid) -> Path:
    """Le fichier reçu de Meshy pour la dernière fabrication de l'objet."""
    essai = _essai(conn, oid)
    return fabrication.dossier_essai(essai) / json.loads(essai["source_json"])["glb"]


def _couper(chemin: Path) -> None:
    """Un téléchargement arrêté en route : il reste la moitié des octets, et l'en-tête annonce toujours le fichier
    entier."""
    os.truncate(chemin, chemin.stat().st_size // 2)


def _blender(monkeypatch, pannes: dict) -> list[str]:
    """Blender doublé : chaque commande rend un rapport minimal, ou lève la panne prévue pour elle. Renvoie le
    journal des commandes reçues."""
    recues: list[str] = []

    def lancer(commande, entree, cfg, dossier, **_):
        recues.append(commande)
        if commande in pannes:
            raise pannes[commande]
        return {"blend": str(Path(dossier) / "objet.blend"), "tris": 12}

    monkeypatch.setattr(blender, "lancer", lancer)
    return recues


def _carte(client, lid, oid) -> dict:
    vue = client.get(f"/api/lots/{lid}/generation").json()
    return next(o for o in vue["objets"] if o["id"] == oid)


def _boutons(carte: dict) -> list[str]:
    return [a["texte"] for a in carte["actions"]]


def _bouton(carte: dict, texte: str) -> dict:
    return next(a for a in carte["actions"] if a["texte"] == texte)


def _notifications(client, type_: str | None = None) -> list[dict]:
    notes = client.get("/api/notifications").json()["notifications"]
    return [n for n in notes if type_ is None or n["type"] == type_]


def _commandes_meshy(cfg) -> int:
    """Les objets 3D demandés à Meshy simulé."""
    return sum(1 for x in get_meshy(cfg).etat.charger()["taches"].values() if x["genre"] == "3d")


def test_blender_introuvable_l_objet_est_en_echec_partout(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    _worker_tourne(cfg)  # la config de test n'a pas de Blender

    vue = client.get(f"/api/lots/{lid}/generation").json()
    carte = next(o for o in vue["objets"] if o["id"] == oid)
    assert carte["statut"] == "En échec" and carte["ton"] == "echec"
    assert carte["en_echec"] is True and carte["retire"] is False
    assert carte["detail"] == "Blender est introuvable · Régler Blender"
    # Le texte brut de l'outil reste lisible, à part : l'écran le replie sous « Détails ».
    assert "Blender est introuvable" in carte["essai"]["erreur"]
    assert _boutons(carte) == ["Régler Blender", REFAIRE_GRATUIT, AUTRE_IMAGE, RETIRER]
    assert carte["actions"][0] == {"texte": "Régler Blender", "vers": "/reglages"}
    # Le bouton porte le prix qu'il affiche : le clic est refusé si ce n'est plus le sien.
    assert _bouton(carte, REFAIRE_GRATUIT) == {
        "texte": REFAIRE_GRATUIT,
        "post": f"/api/lots/{lid}/fabriquer",
        "corps": {"objet_id": oid, "prix": 0},
    }
    assert _bouton(carte, AUTRE_IMAGE) == {
        "texte": AUTRE_IMAGE,
        "post": f"/api/lots/{lid}/objets/{oid}/rouvrir",
        "puis": f"/projets/{lid}/look",
    }
    # Meshy a livré : c'est à l'import, faute de Blender, que la fabrication s'est arrêtée.
    assert [(e["libelle"], e["etat"]) for e in carte["etapes"]][:2] == [
        ("Meshy", "fait"),
        ("Import", "echec"),
    ]
    assert carte["depuis"] is None  # rien ne se fabrique : la carte ne dit pas « depuis »
    # L'écran commence par l'annonce, avec le geste que nomme le motif ; l'objet ne compte plus « en cours ».
    assert vue["annonce"] == {
        "texte": "1 objet a échoué : il t'attend",
        "actions": [{"texte": "Régler Blender", "vers": "/reglages"}],
    }
    assert vue["tuiles"]["en_echec"] == 1 and vue["tuiles"]["en_cours"] == 0
    en_tete = client.get(f"/api/lots/{lid}?etape=generation").json()
    assert en_tete["ligne_etat"] == "1 objet · 0 prêt · 0 en cours · 1 en échec · 0 réutilisé"
    assert en_tete["compteurs"]["en_echec"] == 1
    assert en_tete["compteurs"]["en_generation"] == 0

    # Une notification, celle de l'objet : son motif, et Réglages pour un outil introuvable. L'échec de la tâche
    # reste au journal, sans seconde notification.
    notes = _notifications(client)
    projet = client.get(f"/api/lots/{lid}").json()["nom"]
    assert [(n["type"], n["titre"]) for n in notes if n["niveau"] == "erreur"] == [
        (evenements.OBJET_ECHEC, f"{carte['nom']} ({projet}) a échoué")
    ]
    note = next(n for n in notes if n["type"] == evenements.OBJET_ECHEC)
    assert note["texte"] == carte["detail"] and note["lien"] == "/reglages"
    journal = db.une(
        conn,
        "SELECT titre, notification FROM evenements WHERE type = ?",
        (evenements.TACHE_ECHEC_FINAL,),
    )
    assert (journal["titre"], journal["notification"]) == (
        "Finition d'un objet fait par IA (Blender) : impossible",
        0,
    )

    # Projets : la ligne dit ce qui attend, « Réparer » ouvre la Fabrication, et le projet est à toi.
    ligne = client.get("/api/lots").json()["lots"][0]
    assert (ligne["statut"], ligne["ton"]) == ("1 objet en échec", "echec")
    assert ligne["actions"] == [{"texte": "Réparer", "vers": f"/projets/{lid}/fabrication"}]
    a_toi = client.get("/api/lots?groupe=a_toi").json()
    assert [x["id"] for x in a_toi["lots"]] == [lid]
    assert a_toi["compteurs"]["a_toi"] == 1
    assert client.get("/api/menu").json()["badges"]["lots"] == 1

    # La Validation ne le compte pas « en fabrication ».
    validation = client.get(f"/api/lots/{lid}/validation").json()
    assert [o["etat"] for o in validation["objets"]] == ["en_echec"]
    assert validation["resume"]["texte"] == "1 en échec"
    assert validation["resume"]["pas_prets"] == 1


def test_le_nom_du_projet_est_dans_la_notification(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    assert client.patch(f"/api/lots/{lid}", json={"nom": "Port de pêche"}).is_success
    _worker_tourne(cfg)
    nom = _carte(client, lid, oid)["nom"]
    assert [n["titre"] for n in _notifications(client, evenements.OBJET_ECHEC)] == [
        f"{nom} (Port de pêche) a échoué"
    ]
    # Un projet sans nom se dit par le début de sa demande, comme dans son en-tête et dans Projets ; sans
    # demande non plus, par son numéro.
    conn.execute("UPDATE lots SET nom = '' WHERE id = ?", (lid,))
    essai = db.une(conn, "SELECT * FROM essais WHERE objet_id = ?", (oid,))
    echecs.annoncer(conn, essai, echecs.lire(essai))
    debut = client.get(f"/api/lots/{lid}").json()["nom"]
    assert debut and _notifications(client, evenements.OBJET_ECHEC)[0]["titre"] == (
        f"{nom} ({debut}) a échoué"
    )
    conn.execute("UPDATE lots SET besoin = '' WHERE id = ?", (lid,))
    echecs.annoncer(conn, essai, echecs.lire(essai))
    assert _notifications(client, evenements.OBJET_ECHEC)[0]["titre"] == (
        f"{nom} (Projet n° {lid}) a échoué"
    )


@pytest.mark.parametrize("geste", ["refaire", "autre_image", "autre_facon"])
def test_un_objet_qui_repart_n_a_plus_d_echec_nouveau(client, conn, cfg, atelier, geste):
    lid, oid = _objet_recu(client, conn, cfg)
    _worker_tourne(cfg)  # sans Blender, sa finition échoue

    def echecs_vus() -> list[tuple[int, bool]]:
        return [(n["id"], n["lu"]) for n in _notifications(client, evenements.OBJET_ECHEC)]

    ((note, lu),) = echecs_vus()
    assert lu is False
    # Un geste refusé ne fait rien repartir : l'échec reste une nouvelle.
    r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": oid, "prix": 30})
    assert r.status_code == 409 and "Le prix a changé" in r.json()["erreur"]
    assert echecs_vus() == [(note, False)]

    # L'objet repart, par « Refaire · gratuit », une autre image, ou par l'autre façon : son échec est lu, et reste
    # dans la cloche.
    if geste == "refaire":
        r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": oid, "prix": 0})
    elif geste == "autre_image":
        r = client.post(_bouton(_carte(client, lid, oid), AUTRE_IMAGE)["post"])
    else:
        type_objet = db.une(conn, "SELECT type_objet FROM objets WHERE id = ?", (oid,))[
            "type_objet"
        ]
        ecrire_generateur(atelier.generateurs, "colonne", types=[type_objet])
        par_script = _bouton(_carte(client, lid, oid), "Refaire par script · gratuit")
        r = client.post(par_script["post"], json={**par_script["corps"], "confirme": True})
    assert r.is_success, r.text
    assert echecs_vus() == [(note, True)]


def test_un_fichier_recu_abime_ne_se_reprend_pas(client, conn, cfg, monkeypatch):
    lid, oid = _objet_recu(client, conn, cfg)
    # Le fichier est coupé sur le disque : Blender rapporte qu'il ne l'ouvre pas, et l'app le lit sur le fichier.
    _couper(_recu(conn, oid))
    _blender(monkeypatch, {"importer": blender.ErreurRapportee(GLB_ABIME)})
    _worker_tourne(cfg)

    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec"
    assert carte["detail"] == "Le fichier reçu de Meshy est abîmé · Refaire"
    assert carte["essai"]["erreur"] == GLB_ABIME  # le texte brut, pour « Détails »
    # Refaire commande un nouvel objet : son prix est celui de Meshy. L'app ne l'a pas recommandé d'elle-même.
    assert _boutons(carte) == [REFAIRE_30, AUTRE_IMAGE, RETIRER]
    assert _commandes_meshy(cfg) == 1
    note = _notifications(client, evenements.OBJET_ECHEC)[0]
    assert note["texte"] == carte["detail"]
    assert note["lien"] == f"/projets/{lid}/fabrication?objet={oid}"

    r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": oid})
    assert r.status_code == 202
    tache = taches.lire_tache(conn, r.json()["taches"][0])
    assert tache["type"] == "generer_ia"  # un nouvel objet demandé à Meshy
    essai = db.une(conn, "SELECT * FROM essais WHERE id = ?", (tache["essai_id"],))
    assert "repris_de" not in json.loads(essai["source_json"])


@pytest.mark.parametrize(
    ("commande", "panne", "phrase"),
    [
        (
            "importer",
            blender.EchecBlender("Blender s'est arrêté sans rapport (code -11) : …"),
            "Blender s'est arrêté pendant l'import · Refaire",
        ),
        (
            "finir",
            blender.EchecBlender("Blender s'est arrêté sans rapport (code -11) : …"),
            "Blender s'est arrêté pendant la finition · Refaire",
        ),
        (
            "finir",
            blender.ErreurRapportee("panne de Blender"),
            "Blender s'est arrêté pendant la finition · Refaire",
        ),
        # Une erreur que le script d'import rapporte sur un fichier entier : la machine, pas le fichier.
        (
            "importer",
            blender.ErreurRapportee("OSError: [Errno 28] No space left on device"),
            "Blender s'est arrêté pendant l'import · Refaire",
        ),
        # Le message de Blender ne décide rien : c'est le fichier qui est lu, et il est entier.
        (
            "importer",
            blender.ErreurRapportee(GLB_ABIME),
            "Blender s'est arrêté pendant l'import · Refaire",
        ),
    ],
)
def test_blender_s_arrete_refaire_reprend_l_objet_recu(
    client, conn, cfg, monkeypatch, commande, panne, phrase
):
    lid, oid = _objet_recu(client, conn, cfg)
    _blender(monkeypatch, {commande: panne})
    _worker_tourne(cfg)

    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", phrase)
    assert carte["essai"]["erreur"] == str(panne)
    assert _boutons(carte) == [REFAIRE_GRATUIT, AUTRE_IMAGE, RETIRER]
    assert _notifications(client, evenements.OBJET_ECHEC)[0]["lien"] == (
        f"/projets/{lid}/fabrication?objet={oid}"
    )
    # « Refaire · gratuit » dit vrai : la finition repart de l'objet reçu, sans Meshy.
    r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": oid})
    assert taches.lire_tache(conn, r.json()["taches"][0])["type"] == "finir_ia"
    assert _commandes_meshy(cfg) == 1
    assert pack_glb.est_entier(_recu(conn, oid))


# --- à la réception : un fichier qui n'est pas entier n'est pas gardé ----------------------------------------


def _telechargements_coupes(monkeypatch, combien: int) -> list[str]:
    """Meshy simulé finit sa commande à la première lecture, puis livre `combien` fois un fichier coupé en route
    avant de livrer le fichier entier. Renvoie les commandes téléchargées, dans l'ordre.
    """
    monkeypatch.setattr("api.adapters.meshy.simule.PAS_PROGRESSION", 100)
    vrai, recus = MeshySimule.telecharger, []

    def telecharger(self, task_id, dossier):
        chemin = vrai(self, task_id, dossier)
        recus.append(task_id)
        if len(recus) <= combien:
            _couper(chemin)
        return chemin

    monkeypatch.setattr(MeshySimule, "telecharger", telecharger)
    return recus


def _credits_comptes(conn, lid) -> int:
    """Les crédits Meshy que le projet compte pour ses objets 3D."""
    return db.une(
        conn,
        "SELECT COALESCE(SUM(credits), 0) AS n FROM couts WHERE lot_id = ? AND type = 'generation_3d'",
        (lid,),
    )["n"]


def test_un_telechargement_coupe_se_refait_sans_rien_payer(client, conn, cfg, monkeypatch):
    lid, oid = _objet_ia_choisi(client, cfg)
    recus = _telechargements_coupes(monkeypatch, 1)
    tid = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    _worker_tourne(cfg)

    # La file a retenté, et la nouvelle tentative a retéléchargé la même commande : une seule demande à Meshy.
    t = taches.lire_tache(conn, tid)
    assert (t["etat"], t["tentatives"]) == ("terminee", 2)
    assert len(recus) == 2 and len(set(recus)) == 1
    assert _commandes_meshy(cfg) == 1 and _credits_comptes(conn, lid) == 30
    assert pack_glb.est_entier(_recu(conn, oid))
    # L'objet a continué : sans Blender (la config de test), c'est Blender qui manque, pas le fichier.
    carte = _carte(client, lid, oid)
    assert carte["detail"] == "Blender est introuvable · Régler Blender"
    assert REFAIRE_GRATUIT in _boutons(carte)


# --- la commande passée à Meshy dont l'objet n'est pas arrivé : « Refaire » la reprend ------------------------

PAS_LIVRE = "Meshy n'a pas livré l'objet à temps · Refaire"


def _worker_presse(cfg) -> None:
    """Le worker, dont la tâche Meshy ne lit sa commande que 2 fois par tentative, sans attendre entre deux."""

    def generer(tache, ctx):
        return fabrication_ia.executer_generation(
            ctx.db,
            ctx.meshy,
            ctx.config,
            tache["params"],
            tache_id=tache["id"],
            progression=ctx.progression,
            arret=ctx.arret_demande,
            attente_s=0,
            max_lectures=2,
        )

    w = Worker(
        verrou="test",
        tick_s=0.05,
        backoff_base_s=0,
        charger_config=lambda: cfg,
        handlers_={**handlers.HANDLERS, fabrication_ia.TYPE_GENERATION: generer},
    )
    try:
        for _ in range(20):
            w.tour()
            assert w.attendre_fin(120)
            autre = db.connexion()
            try:
                if not db.une(autre, "SELECT 1 FROM taches WHERE etat = 'en_attente'"):
                    break
            finally:
                autre.close()
    finally:
        w.arreter(delai_s=1)


def _meshy_ne_livre_pas(monkeypatch, comment: str) -> dict:
    """Meshy simulé reçoit la commande mais ne livre pas, tant que `panne["dure"]` : il fabrique sans finir
    (« lent »), ou le téléchargement de l'objet fini échoue (« telechargement »)."""
    panne = {"dure": True}
    monkeypatch.setattr("api.adapters.meshy.simule.PAS_PROGRESSION", 100)
    vrai_etat, vrai_telecharger = MeshySimule.etat_tache, MeshySimule.telecharger

    def etat_tache(self, task_id):
        if panne["dure"] and comment == "lent":
            return {"id": task_id, "status": "IN_PROGRESS", "progress": 10}
        return vrai_etat(self, task_id)

    def telecharger(self, task_id, dossier):
        if panne["dure"] and comment == "telechargement":
            raise OSError("connexion coupée pendant le téléchargement")
        return vrai_telecharger(self, task_id, dossier)

    monkeypatch.setattr(MeshySimule, "etat_tache", etat_tache)
    monkeypatch.setattr(MeshySimule, "telecharger", telecharger)
    return panne


def _credits_du_projet(client, lid) -> int:
    """Les crédits Meshy que l'écran Fabrication montre pour le projet."""
    return client.get(f"/api/lots/{lid}/generation").json()["tuiles"]["credits_utilises"]


@pytest.mark.parametrize("comment", ["lent", "telechargement"])
def test_refaire_reprend_la_commande_dont_l_objet_n_est_pas_arrive(
    client, conn, cfg, monkeypatch, comment
):
    lid, oid = _objet_ia_choisi(client, cfg)
    avant_la_commande = _credits_du_projet(client, lid)
    panne = _meshy_ne_livre_pas(monkeypatch, comment)
    tache = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    _worker_presse(cfg)

    # Chaque tentative de la file a relu la même commande ; à la dernière, l'objet est en échec.
    t = taches.lire_tache(conn, tache)
    assert (t["etat"], t["tentatives"]) == ("echouee", t["max_tentatives"])
    assert _commandes_meshy(cfg) == 1
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", PAS_LIVRE)
    assert [n["texte"] for n in _notifications(client, evenements.OBJET_ECHEC)] == [PAS_LIVRE]
    # La commande est gardée avec la fabrication : elle peut encore livrer, et refaire ne commande rien.
    premiere = _essai(conn, oid)
    commande = json.loads(premiere["source_json"])["meshy_id"]
    assert commande and "glb" not in json.loads(premiere["source_json"])
    assert _boutons(carte) == [REFAIRE_GRATUIT, AUTRE_IMAGE, RETIRER]
    # Meshy l'a débitée : elle compte déjà dans les crédits du projet.
    credits, solde = _credits_du_projet(client, lid), get_meshy(cfg).solde()
    assert credits == avant_la_commande + 30 and _credits_comptes(conn, lid) == 30

    # « Refaire · gratuit » dit vrai : la fabrication n° 2 attend la même commande, rien n'est commandé ni débité.
    panne["dure"] = False
    refaire = _bouton(carte, REFAIRE_GRATUIT)
    r = client.post(refaire["post"], json=refaire["corps"])
    assert r.status_code == 202
    assert taches.lire_tache(conn, r.json()["taches"][0])["type"] == "generer_ia"
    seconde = _essai(conn, oid)
    source = json.loads(seconde["source_json"])
    assert (seconde["numero"], source["repris_de"], source["meshy_id"]) == (
        2,
        premiere["id"],
        commande,
    )
    _worker_presse(cfg)
    assert _commandes_meshy(cfg) == 1
    assert get_meshy(cfg).solde() == solde
    assert _credits_du_projet(client, lid) == credits
    assert _credits_comptes(conn, lid) == 30
    # L'objet est arrivé, entier : il continue (sans Blender dans la config de test, c'est Blender qui manque).
    assert pack_glb.est_entier(_recu(conn, oid))
    carte = _carte(client, lid, oid)
    assert carte["essai"]["numero"] == 2
    assert carte["detail"] == "Blender est introuvable · Régler Blender"


def test_une_commande_notee_dans_la_tache_seule_est_gardee_avec_la_fabrication(
    client, conn, cfg, monkeypatch
):
    lid, oid = _objet_ia_choisi(client, cfg)
    tache = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    # Une tâche d'avant ce changement : sa commande est passée, notée dans la tâche et pas avec la fabrication.
    commande = get_meshy(cfg).image_vers_3d("image.png", {})
    taches.noter_reprise(conn, tache, {"meshy_id": commande})
    assert "meshy_id" not in json.loads(_essai(conn, oid)["source_json"])
    _meshy_ne_livre_pas(monkeypatch, "lent")
    _worker_presse(cfg)

    # Elle n'a pas été passée une seconde fois, et « Refaire » la reprend.
    assert _commandes_meshy(cfg) == 1
    assert json.loads(_essai(conn, oid)["source_json"])["meshy_id"] == commande
    carte = _carte(client, lid, oid)
    assert carte["detail"] == PAS_LIVRE and REFAIRE_GRATUIT in _boutons(carte)


MESHY_A_RATE = "Meshy n'a pas réussi à fabriquer l'objet · Refaire"


def _meshy_oublie_la_commande(monkeypatch, fois: int | None = None) -> dict:
    """Meshy simulé ne connaît plus la commande qu'on lui relit (expirée, introuvable) : `fois` fois, ou toujours."""
    oubli = {"lectures": 0}
    monkeypatch.setattr("api.adapters.meshy.simule.PAS_PROGRESSION", 100)
    vrai = MeshySimule.etat_tache

    def etat_tache(self, task_id):
        oubli["lectures"] += 1
        if fois is None or oubli["lectures"] <= fois:
            raise CommandeInconnue(f"commande {task_id} inconnue de Meshy simulé")
        return vrai(self, task_id)

    monkeypatch.setattr(MeshySimule, "etat_tache", etat_tache)
    return oubli


def test_une_commande_que_meshy_ne_connait_plus_est_perdue(client, conn, cfg, monkeypatch):
    lid, oid = _objet_ia_choisi(client, cfg)
    oubli = _meshy_oublie_la_commande(monkeypatch)
    tache = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    _worker_presse(cfg)

    # La file a relu la même commande à chaque tentative, sans en passer une autre.
    t = taches.lire_tache(conn, tache)
    assert (t["etat"], t["tentatives"]) == ("echouee", t["max_tentatives"])
    assert oubli["lectures"] == 4 and _commandes_meshy(cfg) == 1
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", MESHY_A_RATE)
    assert "inconnue de Meshy" in carte["essai"]["erreur"]
    # Elle ne livrera pas : elle n'est plus gardée, et refaire en commande une autre, au prix affiché.
    assert "meshy_id" not in json.loads(_essai(conn, oid)["source_json"])
    assert _boutons(carte) == [REFAIRE_30, AUTRE_IMAGE, RETIRER]
    # Meshy l'avait débitée : elle reste comptée.
    assert _credits_comptes(conn, lid) == 30

    refaire = _bouton(carte, REFAIRE_30)
    assert client.post(refaire["post"], json=refaire["corps"]).status_code == 202
    assert taches.lire_tache(conn, _derniere_tache(conn, oid))["type"] == "generer_ia"


def _derniere_tache(conn, oid) -> int:
    return db.une(
        conn,
        "SELECT id FROM taches WHERE objet_id = ? ORDER BY id DESC LIMIT 1",
        (oid,),
    )["id"]


def test_une_commande_reprise_que_meshy_ne_connait_plus_ne_reste_pas_gratuite(
    client, conn, cfg, monkeypatch
):
    lid, oid = _objet_ia_choisi(client, cfg)
    panne = _meshy_ne_livre_pas(monkeypatch, "lent")
    client.post(f"/api/lots/{lid}/lancer")
    _worker_presse(cfg)
    carte = _carte(client, lid, oid)
    assert carte["detail"] == PAS_LIVRE and REFAIRE_GRATUIT in _boutons(carte)

    # « Refaire · gratuit » reprend la commande ; entre-temps, Meshy ne la connaît plus.
    panne["dure"] = False
    _meshy_oublie_la_commande(monkeypatch)
    refaire = _bouton(carte, REFAIRE_GRATUIT)
    assert client.post(refaire["post"], json=refaire["corps"]).status_code == 202
    _worker_presse(cfg)

    # Le bouton ne tourne pas en rond : la commande est perdue, et la carte dit le prix d'un nouvel objet.
    assert _commandes_meshy(cfg) == 1
    carte = _carte(client, lid, oid)
    assert (carte["essai"]["numero"], carte["detail"]) == (2, MESHY_A_RATE)
    assert _boutons(carte) == [REFAIRE_30, AUTRE_IMAGE, RETIRER]


def test_une_commande_inconnue_un_instant_n_est_pas_repassee(client, conn, cfg, monkeypatch):
    lid, oid = _objet_ia_choisi(client, cfg)
    # Meshy ne retrouve pas la commande à la première lecture, puis la retrouve.
    _meshy_oublie_la_commande(monkeypatch, fois=1)
    tache = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    _worker_presse(cfg)
    t = taches.lire_tache(conn, tache)
    assert (t["etat"], t["tentatives"]) == ("terminee", 2)
    assert _commandes_meshy(cfg) == 1 and _credits_comptes(conn, lid) == 30
    assert pack_glb.est_entier(_recu(conn, oid))


def test_une_autre_image_commande_un_autre_objet(client, conn, cfg, monkeypatch):
    lid, oid = _objet_ia_choisi(client, cfg)
    panne = _meshy_ne_livre_pas(monkeypatch, "lent")
    client.post(f"/api/lots/{lid}/lancer")
    _worker_presse(cfg)
    carte = _carte(client, lid, oid)
    assert carte["detail"] == PAS_LIVRE and REFAIRE_GRATUIT in _boutons(carte)

    # « Choisir une autre image · 30 crédits » : la commande passée était pour l'ancienne image, elle ne sert plus.
    autre = _bouton(carte, AUTRE_IMAGE)
    assert client.post(autre["post"]).status_code == 200
    look = client.get(f"/api/lots/{lid}/references").json()["objets"][0]
    image = next(p for p in look["propositions"] if p["id"] != look["choix_id"])
    r = client.put(f"/api/lots/{lid}/objets/{oid}/reference", json={"proposition_id": image["id"]})
    assert r.status_code == 200
    panne["dure"] = False
    assert client.post(f"/api/lots/{lid}/lancer").status_code == 202
    _worker_presse(cfg)
    assert _commandes_meshy(cfg) == 2 and _credits_comptes(conn, lid) == 60
    assert "repris_de" not in json.loads(_essai(conn, oid)["source_json"])


def test_annuler_pendant_que_meshy_fabrique_garde_la_commande(client, conn, cfg, monkeypatch):
    lid, oid = _objet_ia_choisi(client, cfg)
    panne = _meshy_ne_livre_pas(monkeypatch, "lent")
    tache = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    lente = MeshySimule.etat_tache

    def etat_tache(self, task_id):
        # « Annuler » arrive pendant que Meshy fabrique : l'attente s'arrête à la lecture suivante.
        autre = db.connexion()
        try:
            if taches.lire_tache(autre, tache)["etat"] == "en_cours":
                fabrication.annuler(autre, tache)
        finally:
            autre.close()
        return lente(self, task_id)

    monkeypatch.setattr(MeshySimule, "etat_tache", etat_tache)
    _worker_presse(cfg)

    assert taches.lire_tache(conn, tache)["etat"] == "annulee"
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", ARRETEE)
    # La commande était passée : elle est gardée, et refaire la reprend sans rien commander.
    assert _commandes_meshy(cfg) == 1
    assert _boutons(carte) == [REFAIRE_GRATUIT, AUTRE_IMAGE, RETIRER]
    assert _peut_relancer(client, lid, tache) == [False, False]
    solde = get_meshy(cfg).solde()
    panne["dure"] = False
    monkeypatch.setattr(MeshySimule, "etat_tache", lente)
    refaire = _bouton(carte, REFAIRE_GRATUIT)
    assert client.post(refaire["post"], json=refaire["corps"]).status_code == 202
    _worker_presse(cfg)
    assert _commandes_meshy(cfg) == 1 and get_meshy(cfg).solde() == solde
    assert _credits_comptes(conn, lid) == 30
    assert pack_glb.est_entier(_recu(conn, oid))


def test_une_commande_ne_compte_qu_une_fois_des_qu_elle_est_passee(client, conn, cfg, monkeypatch):
    lid, oid = _objet_ia_choisi(client, cfg)
    monkeypatch.setattr("api.adapters.meshy.simule.PAS_PROGRESSION", 100)
    tache = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    essai = _essai(conn, oid)
    meshy = get_meshy(cfg)
    _prendre(conn, tache)
    # Le worker s'arrête juste après la commande : elle compte déjà, Meshy l'a débitée.
    with pytest.raises(InterruptedError):
        fabrication_ia.executer_generation(
            conn,
            meshy,
            cfg,
            {"essai_id": essai["id"]},
            tache_id=tache,
            arret=lambda: True,
            attente_s=0,
        )
    assert _credits_comptes(conn, lid) == 30 and _commandes_meshy(cfg) == 1
    commande = json.loads(_essai(conn, oid)["source_json"])["meshy_id"]
    # Reçue, puis reçue encore (la tâche rejouée) : toujours une seule ligne, celle de la commande.
    for _ in range(2):
        fabrication_ia.executer_generation(
            conn, meshy, cfg, {"essai_id": essai["id"]}, tache_id=tache, attente_s=0
        )
    lignes = db.toutes(conn, "SELECT * FROM couts WHERE type = 'generation_3d'")
    assert [(x["credits"], json.loads(x["detail"])["meshy"]) for x in lignes] == [(30, commande)]
    assert _commandes_meshy(cfg) == 1


def test_un_fichier_jamais_recu_entier_est_abime(client, conn, cfg, monkeypatch):
    lid, oid = _objet_ia_choisi(client, cfg)
    recus = _telechargements_coupes(monkeypatch, 99)
    tid = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    _worker_tourne(cfg)

    # Chaque tentative de la file a retéléchargé la même commande ; à la dernière, l'objet est en échec.
    t = taches.lire_tache(conn, tid)
    assert (t["etat"], t["tentatives"]) == ("echouee", t["max_tentatives"])
    assert len(recus) == 4 and len(set(recus)) == 1 and _commandes_meshy(cfg) == 1
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec"
    assert carte["detail"] == "Le fichier reçu de Meshy est abîmé · Refaire"
    assert _boutons(carte) == [REFAIRE_30, AUTRE_IMAGE, RETIRER]
    notes = _notifications(client, evenements.OBJET_ECHEC)
    assert [n["texte"] for n in notes] == [carte["detail"]]
    # Le fichier coupé n'est pas gardé : rien à reprendre, rien à importer.
    essai = _essai(conn, oid)
    source = json.loads(essai["source_json"])
    assert "glb" not in source
    assert not list((fabrication.dossier_essai(essai) / "source").glob("*.glb"))
    assert not db.une(conn, "SELECT 1 FROM taches WHERE type = 'finir_ia'")
    # La commande n'a livré qu'un fichier abîmé : elle n'est plus gardée, mais Meshy l'a débitée.
    assert "meshy_id" not in source and _credits_comptes(conn, lid) == 30

    # « Refaire · 30 crédits » dit vrai : un nouvel objet est commandé à Meshy.
    r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": oid})
    assert taches.lire_tache(conn, r.json()["taches"][0])["type"] == "generer_ia"
    _worker_tourne(cfg)
    assert _commandes_meshy(cfg) == 2 and len(set(recus)) == 2
    assert _credits_comptes(conn, lid) == 60


def test_blender_trop_long_a_chaque_tentative(client, conn, cfg, monkeypatch):
    lid, oid = _objet_recu(client, conn, cfg)
    recues = _blender(monkeypatch, {"finir": blender.EchecBlender(DELAI)})
    _worker_tourne(cfg)

    # La file a retenté : 1 tentative et 3 reprises (Réglages), puis la fabrication est en échec.
    assert recues.count("finir") == 4
    tache = db.une(conn, "SELECT * FROM taches WHERE type = 'finir_ia'")
    assert (tache["etat"], tache["tentatives"]) == ("echouee", 4)
    assert "délai dépassé" in tache["erreur"]
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec"
    assert carte["detail"] == "Blender a mis trop de temps, 4 fois de suite · Refaire"
    assert carte["essai"]["etat"] == "echec" and carte["essai"]["erreur"] == DELAI
    assert _boutons(carte) == [REFAIRE_GRATUIT, AUTRE_IMAGE, RETIRER]
    # Une notification pour l'échec de l'objet, pas une par tentative ni une pour sa tâche.
    assert [n["type"] for n in _notifications(client) if n["niveau"] == "erreur"] == [
        evenements.OBJET_ECHEC
    ]


def test_tant_que_la_file_retente_l_objet_n_est_pas_en_echec(client, conn, cfg, monkeypatch):
    lid, oid = _objet_recu(client, conn, cfg)
    _blender(monkeypatch, {"finir": blender.EchecBlender(DELAI)})
    tid = db.une(conn, "SELECT id FROM taches WHERE type = 'finir_ia'")["id"]
    conn.execute("UPDATE taches SET etat = 'en_cours', tentatives = 1 WHERE id = ?", (tid,))
    with pytest.raises(fabrication.DelaiDepasse):
        fabrication.executer(conn, cfg, taches.lire_tache(conn, tid)["params"], tache_id=tid)
    taches.echouer_tache(conn, tid, DELAI, backoff_base_s=0)
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "Finition" and carte["en_echec"] is False
    assert carte["detail"] is None and _notifications(client, evenements.OBJET_ECHEC) == []


MESHY_A_RATE = "Meshy n'a pas réussi à fabriquer l'objet · Refaire"


def _meshy_rate(monkeypatch, statut: str = "FAILED") -> None:
    """Meshy simulé dit de chaque commande qu'elle a échoué (FAILED), ou qu'elle a été annulée (CANCELED)."""

    def rate(self, task_id):
        return {"status": statut, "task_error": {"message": "contenu refusé"}}

    monkeypatch.setattr(MeshySimule, "etat_tache", rate)


@pytest.mark.parametrize("statut", ["FAILED", "CANCELED"])
def test_une_commande_que_meshy_rate_n_est_jamais_repassee_par_l_app(
    client, conn, cfg, monkeypatch, statut
):
    lid, oid = _objet_ia_choisi(client, cfg)
    _meshy_rate(monkeypatch, statut)
    client.post(f"/api/lots/{lid}/lancer")
    _worker_tourne(cfg)

    # La file ne retente pas : une nouvelle tentative passerait une autre commande, sans clic.
    tache = db.une(conn, "SELECT * FROM taches WHERE type = 'generer_ia'")
    assert (tache["etat"], tache["tentatives"]) == ("echouee", 1)
    assert _commandes_meshy(cfg) == 1  # celle du clic, et aucune autre
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec"
    assert carte["detail"] == MESHY_A_RATE
    assert "contenu refusé" in carte["essai"]["erreur"]
    # Meshy dit lui-même que sa fabrication a échoué : la commande est perdue, elle n'est plus gardée ni comptée
    # (Meshy la rembourse). Refaire en passe une autre, et le bouton le dit.
    assert "meshy_id" not in json.loads(_essai(conn, oid)["source_json"])
    assert _credits_comptes(conn, lid) == 0
    assert _boutons(carte) == [REFAIRE_30, AUTRE_IMAGE, RETIRER]
    assert len(_notifications(client, evenements.OBJET_ECHEC)) == 1


def test_un_refaire_gratuit_ne_commande_rien_quand_meshy_rate_la_commande_reprise(
    client, conn, cfg, monkeypatch
):
    # Une commande passée, que Meshy n'a pas livrée à temps : « Refaire · gratuit » la reprend.
    lid, oid = _objet_ia_choisi(client, cfg)
    _meshy_ne_livre_pas(monkeypatch, "lent")
    client.post(f"/api/lots/{lid}/lancer")
    _worker_presse(cfg)
    carte = _carte(client, lid, oid)
    assert carte["detail"] == PAS_LIVRE
    refaire = _bouton(carte, REFAIRE_GRATUIT)
    assert _commandes_meshy(cfg) == 1 and _credits_comptes(conn, lid) == 30

    # Meshy dit alors que cette commande a raté : le clic « gratuit » n'en passe pas une autre.
    _meshy_rate(monkeypatch)
    assert client.post(refaire["post"], json=refaire["corps"]).status_code == 202
    _worker_presse(cfg)

    assert _commandes_meshy(cfg) == 1
    tache = taches.lire_tache(conn, _derniere_tache(conn, oid))
    assert (tache["type"], tache["etat"], tache["tentatives"]) == (
        "generer_ia",
        "echouee",
        1,
    )
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", MESHY_A_RATE)
    # La commande ratée n'est plus comptée (Meshy la rembourse), et recommander se dit à son prix.
    assert _credits_comptes(conn, lid) == 0
    assert _boutons(carte) == [REFAIRE_30, AUTRE_IMAGE, RETIRER]
    assert _bouton(carte, REFAIRE_30)["corps"] == {"objet_id": oid, "prix": 30}


@pytest.mark.parametrize(
    ("refus", "phrase"),
    [
        (
            CreditsInsuffisants("crédits Meshy insuffisants"),
            "Meshy refuse : crédits insuffisants · Recharger ton compte Meshy",
        ),
        (RefusMeshy("clé API Meshy refusée"), "La fabrication a échoué · Refaire"),
    ],
)
def test_meshy_refuse(client, conn, cfg, monkeypatch, refus, phrase):
    def refuser(self, *a, **k):
        raise refus

    monkeypatch.setattr(MeshySimule, "image_vers_3d", refuser)
    lid, oid = _objet_ia_choisi(client, cfg)
    client.post(f"/api/lots/{lid}/lancer")
    _worker_tourne(cfg)
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", phrase)
    assert str(refus) in carte["essai"]["erreur"]
    assert _boutons(carte) == [REFAIRE_30, AUTRE_IMAGE, RETIRER]


def test_meshy_simule_a_court_de_credits_dit_que_c_est_le_solde(cfg, tmp_path):
    meshy = get_meshy(cfg)
    meshy.credits_mensuels = 10
    with pytest.raises(CreditsInsuffisants):
        meshy.image_vers_3d(tmp_path / "image.png")


def _finition_echouee(conn, erreur: taches.TacheDefinitive) -> None:
    """La tâche de finition finit comme le worker la finirait sur cette erreur."""
    tid = db.une(conn, "SELECT id FROM taches WHERE type = 'finir_ia'")["id"]
    _prendre(conn, tid)
    taches.echouer_definitivement(conn, tid, str(erreur), erreur.annoncee)


def test_sans_verificateur_rien_n_est_juge_ni_recommande(client, conn, cfg, tmp_path):
    lid, oid = _objet_recu(client, conn, cfg)
    essai = db.une(conn, "SELECT * FROM essais WHERE objet_id = ?", (oid,))
    sans = {**cfg, "gltf_validator": {"chemin": str(tmp_path / "introuvable")}}
    with pytest.raises(taches.TacheDefinitive) as e:
        fabrication._controler(conn, sans, essai, tmp_path, None, {}, None)
    _finition_echouee(conn, e.value)

    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec"
    assert carte["detail"] == "Le vérificateur de fichiers est introuvable · Le régler"
    # L'objet reçu n'a pas été jugé : « Refaire » le reprend, gratuitement, et rien n'est recommandé à Meshy.
    assert _boutons(carte) == [
        "Régler le vérificateur",
        REFAIRE_GRATUIT,
        AUTRE_IMAGE,
        RETIRER,
    ]
    assert carte["actions"][0]["vers"] == "/reglages"
    assert _notifications(client, evenements.OBJET_ECHEC)[0]["lien"] == "/reglages"
    assert db.une(conn, "SELECT COUNT(*) AS n FROM essais")["n"] == 1
    assert _commandes_meshy(cfg) == 1


def test_les_controles_ratent_encore_apres_les_relances(client, conn, cfg):
    lid, oid = _objet_ia_choisi(client, cfg)
    client.post(f"/api/lots/{lid}/lancer")
    essai = db.une(conn, "SELECT * FROM essais WHERE objet_id = ?", (oid,))
    for _ in range(3):
        conn.execute("UPDATE taches SET etat = 'annulee' WHERE etat = 'en_attente'")
        fabrication._echec_qualite(
            conn, cfg, essai, True, "contrôles en échec : Maillage fermé", {"x": 1}
        )
        essai = db.une(
            conn,
            "SELECT * FROM essais WHERE objet_id = ? ORDER BY numero DESC LIMIT 1",
            (oid,),
        )
        # Une relance automatique suit : l'objet n'est pas en échec, rien n'est annoncé.
        assert _carte(client, lid, oid)["statut"] != "En échec"
        assert _notifications(client, evenements.OBJET_ECHEC) == []
    conn.execute("UPDATE taches SET etat = 'annulee' WHERE etat = 'en_attente'")
    with pytest.raises(taches.TacheDefinitive) as e:
        fabrication._echec_qualite(
            conn, cfg, essai, True, "contrôles en échec : Maillage fermé", {"x": 1}
        )
    assert e.value.annoncee and "après 3 relances automatiques" in str(e.value)

    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec" and carte["essai"]["numero"] == 4
    assert carte["detail"] == (
        "Les contrôles ratent encore après 3 nouveaux objets · Choisir une autre image"
    )
    # Le geste que nomme le motif passe en premier ; refaire commanderait un objet de plus, et le bouton le dit.
    assert _boutons(carte) == [AUTRE_IMAGE, REFAIRE_30, RETIRER]
    vue = client.get(f"/api/lots/{lid}/generation").json()
    assert vue["annonce"]["actions"] == [carte["actions"][0]]
    assert len(_notifications(client, evenements.OBJET_ECHEC)) == 1


def test_les_boutons_d_un_objet_fait_par_script(conn):
    o = {"id": 7, "nom": "Scutum", "voie": "code", "retire": False, "en_echec": True}
    essai = {"etat": "echec", "echec_json": json.dumps({"cause": echecs.CONTROLES})}
    actions = generation._actions(conn, 3, o, essai, True, True, 30)
    assert [a["texte"] for a in actions] == [
        "Choisir une autre version · gratuit",
        REFAIRE_GRATUIT,
        RETIRER,
    ]


def test_le_prix_vient_du_tarif_de_meshy(client, conn, cfg, monkeypatch):
    lid, oid = _objet_recu(client, conn, cfg)
    _couper(_recu(conn, oid))
    _blender(monkeypatch, {"importer": blender.ErreurRapportee(GLB_ABIME)})
    _worker_tourne(cfg)
    monkeypatch.setattr(MeshySimule, "credits_3d", 1)
    assert _boutons(_carte(client, lid, oid))[:2] == [
        "Refaire · 1 crédit",
        "Choisir une autre image · 1 crédit",
    ]


ENSUITE = "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus."


def test_la_carte_dit_ce_qui_peut_suivre_le_clic(client, conn, cfg, atelier, monkeypatch):
    lid, oid = _objet_recu(client, conn, cfg)
    # Tant qu'il se fabrique, la carte ne prévient de rien.
    assert _carte(client, lid, oid)["ensuite"] is None
    _worker_tourne(cfg)
    carte = _carte(client, lid, oid)
    # Le prix du bouton est celui du clic ; ce que l'app peut commander ensuite, seule, se dit sous les boutons.
    assert REFAIRE_GRATUIT in _boutons(carte) and carte["ensuite"] == ENSUITE

    # Ses nombres viennent du tarif de Meshy et du réglage des relances automatiques.
    monkeypatch.setattr(MeshySimule, "credits_3d", 1)
    ecrire_config(atelier.config, lambda c: c["files"].update({"relances_max": 1}))
    assert _carte(client, lid, oid)["ensuite"] == (
        "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 1 crédit, 1 fois au plus."
    )
    # Réglées à 0, l'app ne commande rien seule : la carte ne le promet pas.
    ecrire_config(atelier.config, lambda c: c["files"].update({"relances_max": 0}))
    assert _carte(client, lid, oid)["ensuite"] is None
    ecrire_config(atelier.config, lambda c: c["files"].update({"relances_max": 3}))
    monkeypatch.setattr(MeshySimule, "credits_3d", 30)
    assert _carte(client, lid, oid)["ensuite"] == ENSUITE

    # Retiré du projet, l'objet ne repart pas : rien à prévenir.
    r = client.post(f"/api/lots/{lid}/objets/{oid}/retirer", json={"confirme": True})
    assert r.status_code == 200
    assert _carte(client, lid, oid)["ensuite"] is None


def test_l_avertissement_suit_le_bouton_d_un_objet_revenu_au_look(
    client, conn, cfg, atelier, monkeypatch
):
    lid, oid = _objet_recu(client, conn, cfg)
    _blender(monkeypatch, {"finir": blender.ErreurRapportee("panne de Blender")})
    _worker_tourne(cfg)
    carte = _carte(client, lid, oid)
    assert carte["en_echec"] is True and carte["ensuite"] == ENSUITE

    # « Choisir une autre image » : revenu au Look, l'objet n'est plus « En échec », mais sa carte garde « Refaire ».
    assert client.post(_bouton(carte, AUTRE_IMAGE)["post"]).status_code == 200
    carte = _carte(client, lid, oid)
    assert carte["en_echec"] is False and REFAIRE_GRATUIT in _boutons(carte)
    # Ce bouton peut lancer sa fabrication : ce que l'app peut commander seule ensuite se dit toujours dessous.
    assert carte["ensuite"] == ENSUITE
    look = client.get(f"/api/lots/{lid}/references").json()["objets"][0]
    image = next(p for p in look["propositions"] if p["id"] != look["choix_id"])
    client.put(f"/api/lots/{lid}/objets/{oid}/reference", json={"proposition_id": image["id"]})
    carte = _carte(client, lid, oid)
    assert REFAIRE_30 in _boutons(carte) and carte["ensuite"] == ENSUITE
    # Aux mêmes conditions : rien quand les relances automatiques sont réglées à 0.
    ecrire_config(atelier.config, lambda c: c["files"].update({"relances_max": 0}))
    carte = _carte(client, lid, oid)
    assert REFAIRE_30 in _boutons(carte) and carte["ensuite"] is None


def test_choisir_une_autre_image_ne_se_propose_qu_a_la_fabrication(client, conn, cfg, monkeypatch):
    lid, oid = _objet_recu(client, conn, cfg)
    _blender(monkeypatch, {"finir": blender.ErreurRapportee("panne de Blender")})
    _worker_tourne(cfg)
    carte = _carte(client, lid, oid)
    autre = _bouton(carte, AUTRE_IMAGE)
    assert carte["peut_rechoisir"] is True
    assert client.post(autre["post"]).status_code == 200

    # Déjà revenu au Look : sa carte ne propose plus d'y retourner (le clic serait refusé), elle garde « Refaire ».
    carte = _carte(client, lid, oid)
    assert _boutons(carte) == [REFAIRE_GRATUIT]
    assert carte["peut_rechoisir"] is False
    r = client.post(autre["post"])
    assert r.status_code == 409
    assert r.json()["erreur"] == ("seul un objet en échec de fabrication revient au Look")


def test_l_aide_dit_ce_que_l_app_fait_d_un_echec(client, conn, cfg):
    lid, _oid = _objet_recu(client, conn, cfg)
    assert client.get(f"/api/lots/{lid}/generation").json()["aide"] == (
        "Si un objet échoue, l'app réessaie seule quand une nouvelle fabrication peut réussir (3 fois au plus, "
        "30 crédits par nouvel objet commandé à Meshy) ; sinon l'objet t'attend ici avec « Refaire »."
    )
    # Ses nombres viennent du réglage des relances et du tarif de Meshy.
    assert generation._aide({"files": {"relances_max": 1}}, 20) == (
        "Si un objet échoue, l'app réessaie seule quand une nouvelle fabrication peut réussir (1 fois au plus, "
        "20 crédits par nouvel objet commandé à Meshy) ; sinon l'objet t'attend ici avec « Refaire »."
    )
    # « Essai » ne désigne que l'étape du projet : l'aide ne parle pas d'un « nouvel essai ».
    aide = generation._aide({"files": {"relances_max": 3}}, 30)
    assert "essai" not in aide.replace("réessaie", "").casefold()
    # Sans relance réglée, l'app ne réessaie pas seule : elle ne le promet pas.
    assert generation._aide({"files": {"relances_max": 0}}, 20) == (
        "Si un objet échoue, il t'attend ici avec « Refaire »."
    )


def test_une_fabrication_echouee_avant_les_causes(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    _worker_tourne(cfg)
    conn.execute("UPDATE essais SET echec_json = NULL")
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec"
    assert carte["detail"] == "La fabrication a échoué · Refaire"
    assert _boutons(carte) == [REFAIRE_GRATUIT, AUTRE_IMAGE, RETIRER]


# --- la tâche d'une fabrication : elle ne se relance pas, l'objet repart depuis sa carte ---------------------


def _peut_relancer(client, lid, tid) -> list[bool]:
    """« Relancer » sur cette tâche, à la Fabrication du projet puis dans Réglages · File de tâches."""
    listes = (
        client.get(f"/api/lots/{lid}/generation").json()["taches"],
        client.get("/api/worker/taches").json()["taches"],
    )
    return [next(t for t in ts if t["id"] == tid)["peut_relancer"] for ts in listes]


def _refuse_de_relancer(client, tid, raison: str = taches.PAR_LA_CARTE) -> None:
    avant = client.get(f"/api/taches/{tid}").json()["etat"]
    r = client.post(f"/api/taches/{tid}/relancer")
    assert r.status_code == 409 and r.json()["erreur"] == raison
    assert client.get(f"/api/taches/{tid}").json()["etat"] == avant


def test_les_taches_d_une_fabrication_sont_celles_de_ses_modules():
    assert set(taches.TYPES_FABRICATION) == {
        fabrication.TYPE_TACHE,
        fabrication_ia.TYPE_GENERATION,
        fabrication_ia.TYPE_FINITION,
    }


@pytest.mark.parametrize("etat", ["echouee", "annulee"])
@pytest.mark.parametrize("type_", taches.TYPES_FABRICATION)
def test_la_tache_d_une_fabrication_ne_se_relance_pas(conn, type_, etat):
    tid = taches.creer_tache(conn, type_, "blender", max_tentatives=1)
    conn.execute("UPDATE taches SET etat = ? WHERE id = ?", (etat, tid))
    assert not taches.peut_relancer(conn, taches.lire_tache(conn, tid))
    with pytest.raises(taches.TransitionInterdite) as refus:
        taches.relancer_tache(conn, tid)
    assert str(refus.value) == taches.PAR_LA_CARTE
    assert "depuis sa carte" in taches.PAR_LA_CARTE
    assert taches.lire_tache(conn, tid)["etat"] == etat


@pytest.mark.parametrize("etat", ["echouee", "annulee"])
@pytest.mark.parametrize(
    "type_",
    [
        "proposer_liste",
        "references_images",
        "references_variantes",
        "planche_style",
        "preparer_pack",
        "avis_ia",
    ],
)
def test_les_autres_travaux_gardent_relancer(conn, type_, etat):
    tid = taches.creer_tache(conn, type_, "api", max_tentatives=1)
    conn.execute("UPDATE taches SET etat = ? WHERE id = ?", (etat, tid))
    assert taches.peut_relancer(conn, taches.lire_tache(conn, tid))
    assert taches.relancer_tache(conn, tid)["etat"] == "en_attente"
    assert not taches.peut_relancer(conn, taches.lire_tache(conn, tid))


def test_un_objet_en_echec_ne_repart_que_depuis_sa_carte(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    _worker_tourne(cfg)  # sans Blender, la finition échoue
    tache = db.une(conn, "SELECT id FROM taches WHERE type = 'finir_ia'")["id"]
    assert client.get(f"/api/taches/{tache}").json()["etat"] == "echouee"
    assert _peut_relancer(client, lid, tache) == [False, False]
    _refuse_de_relancer(client, tache)

    # Sa carte le fait repartir, au prix qu'elle affiche.
    refaire = _bouton(_carte(client, lid, oid), REFAIRE_GRATUIT)
    r = client.post(refaire["post"], json=refaire["corps"])
    assert r.status_code == 202
    assert taches.lire_tache(conn, r.json()["taches"][0])["type"] == "finir_ia"
    # Sa fabrication remplacée, la tâche ne se relance pas davantage.
    assert _peut_relancer(client, lid, tache) == [False, False]
    _refuse_de_relancer(client, tache)
    assert _commandes_meshy(cfg) == 1


def test_la_commande_refusee_par_meshy_ne_se_relance_pas(client, conn, cfg, monkeypatch):
    lid, oid = _objet_ia_choisi(client, cfg)
    vraie = MeshySimule.image_vers_3d

    def refus(self, *a, **k):
        raise CreditsInsuffisants("crédits Meshy insuffisants")

    monkeypatch.setattr(MeshySimule, "image_vers_3d", refus)
    tache = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    _worker_tourne(cfg)
    # Le compte rechargé : relancée, la tâche commanderait l'objet sans qu'aucun bouton n'ait dit son prix.
    monkeypatch.setattr(MeshySimule, "image_vers_3d", vraie)
    assert client.get(f"/api/taches/{tache}").json()["etat"] == "echouee"
    assert _peut_relancer(client, lid, tache) == [False, False]
    _refuse_de_relancer(client, tache)
    _worker_tourne(cfg)
    assert _commandes_meshy(cfg) == 0

    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec"
    assert _boutons(carte) == [REFAIRE_30, AUTRE_IMAGE, RETIRER]
    refaire = _bouton(carte, REFAIRE_30)
    assert client.post(refaire["post"], json=refaire["corps"]).status_code == 202
    _worker_tourne(cfg)
    assert _commandes_meshy(cfg) == 1


def test_le_travail_d_une_fabrication_remplacee_ne_se_relance_plus(client, conn, cfg):
    # Un travail qui porte une fabrication sans la fabriquer (l'avis de l'IA sur elle).
    lid, oid = _objet_recu(client, conn, cfg)
    _worker_tourne(cfg)
    essai = _essai(conn, oid)
    tid = taches.creer_tache(
        conn, "avis_ia", "api", lot_id=lid, objet_id=oid, essai_id=essai["id"], cfg=cfg
    )
    conn.execute("UPDATE taches SET etat = 'echouee' WHERE id = ?", (tid,))
    assert _peut_relancer(client, lid, tid) == [True, True]

    r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": oid})  # « Refaire »
    assert r.status_code == 202
    assert _peut_relancer(client, lid, tid) == [False, False]
    _refuse_de_relancer(
        client,
        tid,
        "cette fabrication a été remplacée par une plus récente : son travail ne se relance plus",
    )


def test_une_tache_sans_fabrication_se_relance_comme_avant(conn):
    tid = taches.creer_tache(conn, "echec", "api", max_tentatives=1)
    _prendre(conn, tid)
    taches.echouer_definitivement(conn, tid, "raté")
    tache = taches.lire_tache(conn, tid)
    assert taches.peut_relancer(conn, tache)
    assert taches.relancer_tache(conn, tid)["etat"] == "en_attente"
    assert not taches.peut_relancer(conn, taches.lire_tache(conn, tid))


# --- « Annuler » sur la tâche d'une fabrication : l'objet est en échec, il repart depuis sa carte -----------

ARRETEE = "Tu as arrêté cette fabrication · Refaire"


def _annuler(client, tid) -> None:
    r = client.post(f"/api/taches/{tid}/annuler")
    assert r.status_code == 200 and r.json()["etat"] == "annulee"


def test_annuler_la_finition_en_file_met_l_objet_en_echec(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    tache = db.une(conn, "SELECT id FROM taches WHERE type = 'finir_ia'")["id"]
    _annuler(client, tache)

    vue = client.get(f"/api/lots/{lid}/generation").json()
    carte = next(o for o in vue["objets"] if o["id"] == oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", ARRETEE)
    # L'objet reçu de Meshy n'a pas été jugé : il se reprend, sans rien commander.
    assert _boutons(carte) == [REFAIRE_GRATUIT, AUTRE_IMAGE, RETIRER]
    assert vue["tuiles"]["en_cours"] == 0 and vue["tuiles"]["en_echec"] == 1
    assert vue["annonce"]["texte"] == "1 objet a échoué : il t'attend"
    # C'est son geste : aucune notification d'échec.
    assert _notifications(client, evenements.OBJET_ECHEC) == []
    assert client.post(f"/api/taches/{tache}/annuler").status_code == 409
    assert _peut_relancer(client, lid, tache) == [False, False]
    _refuse_de_relancer(client, tache)
    _worker_tourne(cfg)
    assert _carte(client, lid, oid)["detail"] == ARRETEE

    r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": oid})
    assert taches.lire_tache(conn, r.json()["taches"][0])["type"] == "finir_ia"
    assert _commandes_meshy(cfg) == 1
    assert _carte(client, lid, oid)["statut"] != "En échec"


def test_annuler_la_commande_avant_qu_elle_parte(client, conn, cfg):
    lid, oid = _objet_ia_choisi(client, cfg)
    tache = client.post(f"/api/lots/{lid}/lancer").json()["taches"][0]
    _annuler(client, tache)
    _worker_tourne(cfg)

    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", ARRETEE)
    # Rien n'a été commandé : refaire commande l'objet, et le bouton le dit.
    assert _commandes_meshy(cfg) == 0
    assert _boutons(carte) == [REFAIRE_30, AUTRE_IMAGE, RETIRER]
    en_tete = client.get(f"/api/lots/{lid}?etape=generation").json()
    assert "0 en cours · 1 en échec" in en_tete["ligne_etat"]


def test_annuler_pendant_que_blender_tourne_arrete_la_fabrication(client, conn, cfg, monkeypatch):
    lid, oid = _objet_recu(client, conn, cfg)
    tache = db.une(conn, "SELECT id FROM taches WHERE type = 'finir_ia'")["id"]
    recues: list[str] = []

    def lancer(commande, entree, cfg_, dossier, *, arret=None, **_):
        recues.append(commande)
        if commande == "finir":
            # « Annuler » arrive pendant que Blender finit l'objet : le lanceur le lit et arrête Blender.
            autre = db.connexion()
            try:
                assert fabrication.annuler(autre, tache)["etat"] == "annulee"
            finally:
                autre.close()
            assert arret()
            raise InterruptedError("Blender arrêté pendant « finir »")
        return {"blend": str(Path(dossier) / "objet.blend"), "tris": 12}

    monkeypatch.setattr(blender, "lancer", lancer)
    _worker_tourne(cfg)

    assert recues == ["importer", "finir"]
    # La tâche reste annulée (elle ne repart pas en file), et l'objet n'est pas « en cours » sans travail.
    assert taches.lire_tache(conn, tache)["etat"] == "annulee"
    assert not db.une(conn, "SELECT 1 FROM taches WHERE etat = 'en_attente'")
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", ARRETEE)
    assert _boutons(carte) == [REFAIRE_GRATUIT, AUTRE_IMAGE, RETIRER]
    assert _notifications(client, evenements.OBJET_ECHEC) == []


def test_une_fabrication_arretee_avant_une_etape_ne_la_commence_pas(client, conn, cfg, monkeypatch):
    lid, oid = _objet_recu(client, conn, cfg)
    tache = db.une(conn, "SELECT id FROM taches WHERE type = 'finir_ia'")["id"]
    recues: list[str] = []

    def lancer(commande, entree, cfg_, dossier, **_):
        recues.append(commande)
        # « Annuler » arrive à la fin de l'import, que Blender mène au bout.
        taches.annuler_tache(conn, tache)
        return {"blend": str(Path(dossier) / "objet.blend"), "tris": 12}

    monkeypatch.setattr(blender, "lancer", lancer)
    _prendre(conn, tache)
    with pytest.raises(InterruptedError):
        fabrication.executer(conn, cfg, {"essai_id": _essai(conn, oid)["id"]}, tache)
    assert recues == ["importer"]
    carte = _carte(client, lid, oid)
    assert (carte["statut"], carte["detail"]) == ("En échec", ARRETEE)


def test_une_fabrication_arretee_pendant_les_controles_ne_commande_rien(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    tache = db.une(conn, "SELECT id FROM taches WHERE type = 'finir_ia'")["id"]
    _prendre(conn, tache)
    essai = _essai(conn, oid)
    # « Annuler » pendant que les contrôles jugent l'objet ; ils ratent.
    assert fabrication.annuler(conn, tache)["etat"] == "annulee"
    with pytest.raises(InterruptedError):
        fabrication._echec_qualite(
            conn,
            cfg,
            essai,
            True,
            "contrôles en échec : Maillage fermé",
            {"controles": []},
            tache,
        )
    # Aucune relance automatique : pas de nouvelle fabrication, rien de commandé à Meshy.
    assert db.une(conn, "SELECT COUNT(*) AS n FROM essais WHERE objet_id = ?", (oid,))["n"] == 1
    assert not db.une(conn, "SELECT 1 FROM taches WHERE etat = 'en_attente'")
    assert _commandes_meshy(cfg) == 1
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec"
    # Les contrôles ont jugé l'objet reçu : le refaire en commande un autre, et le bouton le dit.
    assert REFAIRE_30 in _boutons(carte) and REFAIRE_GRATUIT not in _boutons(carte)


def test_annuler_un_autre_travail_ne_touche_a_aucune_fabrication(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    tid = taches.creer_tache(conn, "attendre", "api", lot_id=lid, objet_id=oid, cfg=cfg)
    _annuler(client, tid)
    assert _essai(conn, oid)["etat"] != "echec"
    assert client.post("/api/taches/999/annuler").status_code == 404


# --- retirer du projet, remettre ---------------------------------------------------------------------------


def _second_objet(conn, lid, etape="revue") -> int:
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, generateur) "
        "VALUES (?, 'Caisse', 'caisse', ?, 'ia', 'meshy')",
        (lid, etape),
    )
    return conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]


def test_retirer_du_projet_puis_remettre(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    autre = _second_objet(conn, lid)
    _worker_tourne(cfg)
    carte = _carte(client, lid, oid)
    question = (
        f"Retirer « {carte['nom']} » du projet ? Le projet avance sans lui. "
        "Rien n'est dépensé, et tu peux le remettre."
    )
    retirer = _bouton(carte, RETIRER)
    assert retirer == {
        "texte": RETIRER,
        "post": f"/api/lots/{lid}/objets/{oid}/retirer",
        "confirmation": question,
    }
    etape = client.get(f"/api/lots/{lid}").json()["libelle_etape"]
    assert etape == "Étape 3 sur 6 · Fabrication"
    credits = client.get(f"/api/lots/{lid}/generation").json()["tuiles"]

    # Sans confirmation : refusé avec la question, et rien ne change.
    url = retirer["post"].removeprefix("/api")
    for corps in (None, {"confirme": False}):
        r = client.post(f"/api{url}", json=corps)
        assert r.status_code == 409 and r.json()["erreur"] == question
    assert _carte(client, lid, oid)["statut"] == "En échec"

    # Confirmé : le projet avance sans lui, rien n'est dépensé, et l'objet reste visible, « Retiré ».
    r = client.post(f"/api{url}", json={"confirme": True})
    assert r.status_code == 200 and r.json()["retire"] is True
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] == "Étape 4 sur 6 · Validation"
    vue = client.get(f"/api/lots/{lid}/generation").json()
    carte = next(o for o in vue["objets"] if o["id"] == oid)
    assert (carte["statut"], carte["detail"]) == ("Retiré", "Le projet avance sans lui")
    assert carte["retire"] is True and carte["ton"] == "idle"
    assert carte["actions"] == [
        {"texte": REMETTRE, "post": f"/api/lots/{lid}/objets/{oid}/remettre"}
    ]
    assert vue["annonce"] is None and vue["tuiles"]["en_echec"] == 0
    assert vue["tuiles"]["credits_utilises"] == credits["credits_utilises"]
    assert vue["tuiles"]["fabriques"] == 1
    ligne = client.get("/api/lots").json()["lots"][0]
    assert ligne["statut"] == "1 objet à valider" and ligne["nb_objets"] == 1
    assert [o["id"] for o in client.get(f"/api/lots/{lid}/validation").json()["objets"]] == [autre]
    # Retiré, il ne se refait pas, ne retourne pas au Look et ne se retire pas une seconde fois.
    r = client.post(f"/api/lots/{lid}/fabriquer", json={"objet_id": oid})
    assert r.status_code == 409 and "retiré" in r.json()["erreur"]
    r = client.post(f"/api/lots/{lid}/objets/{oid}/rouvrir")
    assert r.status_code == 409
    assert r.json()["erreur"] == ("objet retiré du projet : remets-le d'abord dans le projet")
    assert _carte(client, lid, oid)["statut"] == "Retiré"
    assert client.post(f"/api{url}", json={"confirme": True}).status_code == 409

    # « Remettre dans le projet » : il revient en échec, comme avant, et le projet l'attend de nouveau.
    r = client.post(f"/api/lots/{lid}/objets/{oid}/remettre")
    assert r.status_code == 200 and r.json()["retire"] is False
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec"
    assert carte["detail"] == "Blender est introuvable · Régler Blender"
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] == etape
    assert client.post(f"/api/lots/{lid}/objets/{oid}/remettre").status_code == 409


def test_le_travail_d_un_objet_retire_ne_se_relance_pas(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    _second_objet(conn, lid)
    _worker_tourne(cfg)
    # Un travail de l'objet qui n'est pas sa fabrication, en échec. (Pas une série de son Look : l'objet est à la
    # Fabrication, et une série du Look d'un objet parti du Look ne se relance jamais, retiré ou non.)
    tache = taches.creer_tache(conn, "echec", "api", lot_id=lid, objet_id=oid, cfg=cfg)
    conn.execute("UPDATE taches SET etat = 'echouee' WHERE id = ?", (tache,))
    assert _peut_relancer(client, lid, tache) == [True, True]
    commandes = _commandes_meshy(cfg)

    # Retiré : le projet avance sans lui, et aucun bouton ni appel ne refait tourner son travail.
    r = client.post(f"/api/lots/{lid}/objets/{oid}/retirer", json={"confirme": True})
    assert r.status_code == 200
    assert _peut_relancer(client, lid, tache) == [False, False]
    _refuse_de_relancer(
        client,
        tache,
        "cet objet a été retiré du projet : remets-le dans le projet pour relancer son travail",
    )
    assert _commandes_meshy(cfg) == commandes

    # Remis dans le projet, ce travail se relance de nouveau ; sa fabrication, elle, repart depuis sa carte.
    assert client.post(f"/api/lots/{lid}/objets/{oid}/remettre").status_code == 200
    assert _peut_relancer(client, lid, tache) == [True, True]
    finition = db.une(conn, "SELECT id FROM taches WHERE type = 'finir_ia'")["id"]
    assert _peut_relancer(client, lid, finition) == [False, False]


def test_un_objet_retire_ne_bouge_plus_tant_qu_il_n_est_pas_remis(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    autre = _second_objet(conn, lid, etape="references")
    _worker_tourne(cfg)
    r = client.post(f"/api/lots/{lid}/objets/{oid}/retirer", json={"confirme": True})
    assert r.status_code == 200
    avant = (
        _essai(conn, oid),
        db.une(conn, "SELECT * FROM objets WHERE id = ?", (oid,)),
    )
    commandes = _commandes_meshy(cfg)
    credits = client.get(f"/api/lots/{lid}/generation").json()["tuiles"]

    # « Lancer la fabrication » : l'autre objet part avec son image, l'objet retiré n'est pas repris.
    image = db.inserer(
        conn,
        "propositions",
        {
            "objet_id": autre,
            "serie": 1,
            "rang": 0,
            "genre": "perso",
            "fichier": "perso-1.png",
            "legende": "Ton image",
            "params_json": "{}",
            "credits": 0,
            "simule": 0,
            "cree_le": db.maintenant(),
        },
    )
    conn.execute("UPDATE objets SET reference_id = ? WHERE id = ?", (image, autre))
    r = client.post(f"/api/lots/{lid}/lancer")
    assert r.status_code == 202 and r.json()["lances"] == 1
    lancees = [taches.lire_tache(conn, t)["objet_id"] for t in r.json()["taches"]]
    assert lancees == [autre]
    assert (
        _essai(conn, oid),
        db.une(conn, "SELECT * FROM objets WHERE id = ?", (oid,)),
    ) == avant
    assert _carte(client, lid, oid)["statut"] == "Retiré"
    assert oid not in [o["id"] for o in client.get(f"/api/lots/{lid}/references").json()["objets"]]

    # « Remettre dans le projet » : aucun travail, aucune commande, aucun crédit.
    taches_avant = _nb_taches(conn)
    assert client.post(f"/api/lots/{lid}/objets/{oid}/remettre").status_code == 200
    assert _nb_taches(conn) == taches_avant and _commandes_meshy(cfg) == commandes
    apres = client.get(f"/api/lots/{lid}/generation").json()["tuiles"]
    assert apres["credits_utilises"] == credits["credits_utilises"]
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec" and carte["essai"]["numero"] == 1


def _nb_taches(conn) -> int:
    return db.une(conn, "SELECT COUNT(*) AS n FROM taches")["n"]


def test_retirer_le_dernier_objet_laisse_le_projet_a_la_fabrication(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    _worker_tourne(cfg)
    carte = _carte(client, lid, oid)
    # La question prévient : c'est le dernier objet du projet.
    question = (
        f"Retirer « {carte['nom']} » du projet ? C'est le dernier objet du projet : il n'aura plus rien à "
        "fabriquer. Rien n'est dépensé, et tu peux le remettre."
    )
    retirer = _bouton(carte, RETIRER)
    assert retirer["confirmation"] == question
    r = client.post(retirer["post"])
    assert r.status_code == 409 and r.json()["erreur"] == question
    assert client.post(retirer["post"], json={"confirme": True}).status_code == 200

    # Le projet reste à la Fabrication, en cours : il ne retombe pas en brouillon, à l'étape Objets.
    en_tete = client.get(f"/api/lots/{lid}?etape=generation").json()
    assert en_tete["libelle_etape"] == "Étape 3 sur 6 · Fabrication"
    assert en_tete["etat"] == "en_cours"
    vue = client.get(f"/api/lots/{lid}/generation").json()
    carte = next(o for o in vue["objets"] if o["id"] == oid)
    remettre = {"texte": REMETTRE, "post": f"/api/lots/{lid}/objets/{oid}/remettre"}
    assert (carte["statut"], carte["detail"], carte["actions"]) == (
        "Retiré",
        "Le projet n'a plus rien à fabriquer",
        [remettre],
    )
    # L'écran le dit en tête, à la place de l'annonce d'échec, avec le geste qui le répare.
    assert vue["annonce"] == {
        "texte": "Tous les objets du projet sont retirés : remets-en un pour continuer",
        "actions": [remettre],
    }
    assert vue["tuiles"]["en_echec"] == 0 and vue["tuiles"]["en_cours"] == 0

    # Projets le dit, avec « Reprendre » qui ouvre sa Fabrication ; il attend un geste.
    ligne = client.get("/api/lots").json()["lots"][0]
    assert (ligne["statut"], ligne["ton"], ligne["detail"]) == (
        "Tous ses objets sont retirés",
        "warn",
        "1 objet retiré",
    )
    assert ligne["actions"] == [{"texte": "Reprendre", "vers": f"/projets/{lid}/fabrication"}]
    a_toi = client.get("/api/lots?groupe=a_toi").json()
    assert [x["id"] for x in a_toi["lots"]] == [lid]
    assert client.get("/api/lots?groupe=brouillons").json()["lots"] == []
    assert client.get("/api/menu").json()["badges"]["lots"] == 1

    # Remis, il est de nouveau en échec, et le projet l'attend.
    assert client.post(remettre["post"]).status_code == 200
    vue = client.get(f"/api/lots/{lid}/generation").json()
    assert vue["annonce"]["texte"] == "1 objet a échoué : il t'attend"
    assert client.get("/api/lots").json()["lots"][0]["statut"] == "1 objet en échec"


def test_plusieurs_objets_tous_retires(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    _worker_tourne(cfg)
    autre = _second_objet(conn, lid, etape="finition")
    conn.execute(
        "INSERT INTO essais(objet_id, numero, generateur, etat, dossier, erreur, echec_json) "
        "VALUES (?, 1, 'meshy', 'echec', ?, 'panne', ?)",
        (
            autre,
            f"{lid}/{autre}/essai-1",
            json.dumps({"cause": echecs.BLENDER_ARRETE, "etape": "finition"}),
        ),
    )
    # Le premier retiré : le projet avance avec l'autre, et la question le dit.
    premier = _bouton(_carte(client, lid, oid), RETIRER)
    assert "Le projet avance sans lui." in premier["confirmation"]
    assert client.post(premier["post"], json={"confirme": True}).status_code == 200
    assert _carte(client, lid, oid)["detail"] == "Le projet avance sans lui"
    # Le second est alors le dernier.
    second = _bouton(_carte(client, lid, autre), RETIRER)
    assert "C'est le dernier objet du projet" in second["confirmation"]
    assert client.post(second["post"], json={"confirme": True}).status_code == 200

    vue = client.get(f"/api/lots/{lid}/generation").json()
    assert [o["statut"] for o in vue["objets"]] == ["Retiré", "Retiré"]
    assert {o["detail"] for o in vue["objets"]} == {"Le projet n'a plus rien à fabriquer"}
    assert vue["annonce"] == {
        "texte": "Tous les objets du projet sont retirés : remets-en un pour continuer",
        "actions": [],
    }
    ligne = client.get("/api/lots").json()["lots"][0]
    assert (ligne["statut"], ligne["detail"]) == (
        "Tous ses objets sont retirés",
        "2 objets retirés",
    )
    assert ligne["libelle_etape"] == "Étape 3 sur 6 · Fabrication"


def test_seul_un_objet_en_echec_se_retire_depuis_la_fabrication(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    # Sa finition attend dans la file : il n'est pas en échec.
    r = client.post(f"/api/lots/{lid}/objets/{oid}/retirer", json={"confirme": True})
    assert r.status_code == 409
    assert r.json()["erreur"] == (
        "seul un objet en échec se retire du projet depuis la Fabrication"
    )
    assert client.post(f"/api/lots/{lid}/objets/{oid}/remettre").status_code == 409
    assert client.post(f"/api/lots/{lid}/objets/999/retirer").status_code == 404
    assert client.post("/api/lots/999/objets/1/remettre").status_code == 404


def test_plusieurs_objets_en_echec(client, conn, cfg):
    lid, oid = _objet_recu(client, conn, cfg)
    _worker_tourne(cfg)
    autre = _second_objet(conn, lid, etape="finition")
    conn.execute(
        "INSERT INTO essais(objet_id, numero, generateur, etat, dossier, erreur, echec_json) "
        "VALUES (?, 1, 'meshy', 'echec', ?, 'panne', ?)",
        (
            autre,
            f"{lid}/{autre}/essai-1",
            json.dumps({"cause": echecs.BLENDER_ARRETE, "etape": "finition"}),
        ),
    )
    vue = client.get(f"/api/lots/{lid}/generation").json()
    assert vue["annonce"] == {
        "texte": "2 objets ont échoué : ils t'attendent",
        "actions": [],
    }
    assert sorted(o["id"] for o in vue["objets"] if o["en_echec"]) == [oid, autre]
    assert vue["tuiles"]["en_echec"] == 2
    ligne = client.get("/api/lots").json()["lots"][0]
    assert ligne["statut"] == "2 objets en échec"
    assert "2 en échec" in client.get(f"/api/lots/{lid}?etape=generation").json()[
        "ligne_etat"
    ].split(" · ")
    assert client.get(f"/api/lots/{lid}/validation").json()["resume"]["texte"] == ("2 en échec")


# --- Projets : ce qui attend, dans l'ordre -----------------------------------------------------------------


def _o(etape: str, **champs) -> dict:
    return {"retire": False, "voie": "ia", "etape": etape, **champs}


def _ligne(objets: list[dict], **lot) -> dict:
    return lots_svc.situation({"id": 5, "etat": "en_cours", **lot}, objets)


def test_la_ligne_d_un_projet_dit_ce_qui_l_attend_dans_l_ordre():
    echec = _o("finition", en_echec=True)
    pret = _o("revue")
    look = _o("references", reference_id=None)
    choisi = _o("references", reference_id=12)
    en_cours = _o("generation")

    def dit(objets, **lot):
        s = _ligne(objets, **lot)
        return s["statut"], s["actions"], s["a_toi"]

    # Un objet en échec passe avant tout le reste.
    assert dit([echec, pret, look, en_cours]) == (
        "1 objet en échec",
        [{"texte": "Réparer", "vers": "/projets/5/fabrication"}],
        True,
    )
    assert _ligne([echec, echec, pret])["statut"] == "2 objets en échec"
    # Puis les objets à valider, même si d'autres se fabriquent ou attendent leur look.
    assert dit([pret, pret, look, en_cours]) == (
        "2 objets à valider",
        [{"texte": "Valider", "vers": "/projets/5/validation"}],
        True,
    )
    # Puis les looks à choisir.
    assert dit([look, choisi, en_cours]) == (
        "1 look à choisir",
        [{"texte": "Choisir", "vers": "/projets/5/look"}],
        True,
    )
    # Les looks choisis, la fabrication attend d'être lancée.
    assert dit([choisi]) == (
        "À toi",
        [{"texte": "Reprendre", "vers": "/projets/5/look"}],
        True,
    )
    # L'app travaille seule : rien n'attend.
    assert dit([en_cours, en_cours]) == (
        "En fabrication",
        [{"texte": "Suivre", "vers": "/projets/5/fabrication"}],
        False,
    )
    # Au Jeu, le pack attend d'être téléchargé.
    garde = _o("garde")
    assert dit([garde], essai_fait=1) == (
        "Pack à télécharger",
        [{"texte": "Récupérer", "vers": "/projets/5/jeu"}],
        True,
    )
    # L'Essai et « Aucun objet gardé » attendent un geste ; un brouillon, un projet terminé ou archivé, non.
    assert dit([garde])[::2] == ("Essai", True)
    aucun = lots_svc.situation({"id": 5, "etat": "en_cours"}, [_o("rejete")], None, True)
    assert (aucun["statut"], aucun["a_toi"]) == ("Aucun objet gardé", True)
    assert dit([_o("brief")])[::2] == ("Brouillon", False)
    assert dit([garde], essai_fait=1, jeu_fait=1)[::2] == ("Terminé", False)
    assert dit([echec], etat="archive")[::2] == ("Archivé", False)


def test_un_projet_dont_tous_les_objets_sont_retires_reste_a_la_fabrication():
    retire = _o("finition", id=1, en_echec=True, retire=True)
    decoche = _o("brief", id=2, retire=True)  # décoché de la liste, jamais fabriqué
    repris = _o("garde", id=3, voie="reutilise")
    echec = _o("finition", id=4, en_echec=True)

    assert lots_svc.tous_retires([retire, decoche]) == [retire]
    assert lots_svc.etape_du_lot([retire, decoche]) == 3
    s = _ligne([retire, decoche])
    assert (s["statut"], s["a_toi"], s["libelle_etape"]) == (
        "Tous ses objets sont retirés",
        True,
        "Étape 3 sur 6 · Fabrication",
    )
    assert s["actions"] == [{"texte": "Reprendre", "vers": "/projets/5/fabrication"}]
    # Archivé, il n'attend plus rien.
    assert _ligne([retire], etat="archive")["a_toi"] is False
    # Un autre objet à fabriquer, ou un objet repris de la Bibliothèque : le projet avance avec lui.
    assert lots_svc.tous_retires([retire, echec]) == []
    assert lots_svc.tous_retires([retire, repris]) == []
    assert lots_svc.etape_du_lot([retire, repris]) == 5
    # Une liste dont tout est décoché, sans objet retiré depuis la Fabrication, reste un brouillon.
    assert lots_svc.etape_du_lot([decoche]) == 1
    assert _ligne([decoche])["statut"] == "Brouillon"

    # Le dernier objet : le retirer laisserait le projet sans objet.
    assert lots_svc.dernier_objet([echec, retire, decoche], 4)
    assert not lots_svc.dernier_objet([echec, repris], 4)
    assert not lots_svc.dernier_objet([echec, _o("revue", id=6)], 4)
    assert "C'est le dernier objet du projet" in lots_svc.question_retrait("Amphore", True)
    assert "Le projet avance sans lui" in lots_svc.question_retrait("Amphore")


def test_un_objet_en_echec_ne_compte_pas_en_cours():
    c = lots_svc._compter([_o("finition", en_echec=True), _o("tests"), _o("revue")])
    assert (c["en_echec"], c["en_generation"], c["prets_revue"]) == (1, 1, 1)
    # Retiré du projet, il ne compte plus nulle part.
    c = lots_svc._compter([_o("finition", en_echec=True, retire=True), _o("revue")])
    assert (c["en_echec"], c["en_generation"], c["fabriques"]) == (0, 0, 1)
