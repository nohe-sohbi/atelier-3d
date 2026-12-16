"""La façon de fabriquer un objet (par IA, par script) : dite avec son prix, choisie sur sa ligne, changée depuis sa
carte en échec ou jetée, et l'histoire de ses fabrications."""

import json
import shutil

import pytest

from api import chemins, db
from api.adapters import get_meshy
from api.adapters.meshy.simule import MeshySimule
from api.services import brief, facons, taches, validation
from tests.api.test_echecs import (
    RETIRER,
    _bouton,
    _boutons,
    _carte,
    _commandes_meshy,
    _objet_recu,
)
from tests.api.test_fabrication import BESOIN, _worker_tourne
from tests.api.test_validation import _projet
from tests.conftest import ecrire_config
from tests.fabrique_generateur import ecrire_generateur

PAR_IA = "Par IA · 42 crédits"
COTES = ("largeur", "profondeur", "hauteur")
PAR_SCRIPT = "Par script · gratuit"
REFAIRE_PAR_IA = "Refaire par IA · 42 crédits"
REFAIRE_PAR_SCRIPT = "Refaire par script · gratuit"
ENSUITE = "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus."


@pytest.fixture
def avec_scutum(atelier):
    """Le script du scutum du dépôt, dans le dossier de scripts du test."""
    shutil.copy(chemins.racine() / "generators" / "scutum.py", atelier.generateurs / "scutum.py")


def _liste(client, cfg) -> tuple[int, list[dict]]:
    """Un projet et sa liste proposée (Claude simulé) : un scutum par script, des objets par IA, « à créer »…"""
    lot = client.post("/api/lots", json={"theme": "Thème", "besoin": BESOIN}).json()
    client.post(f"/api/lots/{lot['id']}/proposition")
    _worker_tourne(cfg)
    return lot["id"], client.get(f"/api/lots/{lot['id']}/objets").json()["objets"]


# --- la ligne d'un objet dit sa façon, avec son prix -------------------------------------------------------


def test_la_ligne_d_un_objet_dit_sa_facon_et_son_prix(client, cfg, avec_scutum, monkeypatch):
    lid, objets = _liste(client, cfg)
    par_voie = {o["voie"]: o for o in objets}
    assert par_voie["code"]["voie_texte"] == PAR_SCRIPT
    assert par_voie["ia"]["voie_texte"] == PAR_IA
    # Une voie qui n'est pas une façon de fabriquer ne dit pas de prix.
    assert par_voie["a_creer"]["voie_texte"] is None
    assert par_voie["hors_perimetre"]["voie_texte"] is None
    # Aucune liste proposée ne donne « mixte » ni « cc0 ».
    assert not {"mixte", "cc0"} & set(par_voie)

    # Le prix vient du tarif de Meshy : 4 images, puis l'objet.
    monkeypatch.setattr(MeshySimule, "credits_image", 2)
    monkeypatch.setattr(MeshySimule, "credits_3d", 20)
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    assert {o["voie_texte"] for o in objets if o["voie"] == "ia"} == {"Par IA · 28 crédits"}


def test_passer_par_script_sur_sa_ligne_retrouve_le_script_de_l_objet(client, cfg, avec_scutum):
    lid, objets = _liste(client, cfg)
    scutum = next(o for o in objets if o["type_objet"] == "scutum")
    assert (scutum["voie"], scutum["generateur"]) == ("code", "scutum")

    def passer(objet_id: int, voie: str):
        r = client.patch(f"/api/lots/{lid}/objets/{objet_id}", json={"voie": voie})
        ligne = (
            next(o for o in r.json()["objets"] if o["id"] == objet_id)
            if r.status_code == 200
            else None
        )
        return r, ligne

    _, ligne = passer(scutum["id"], "ia")
    assert (ligne["voie"], ligne["generateur"], ligne["voie_texte"]) == (
        "ia",
        "meshy",
        PAR_IA,
    )
    # De retour par script : c'est son script qui le construit, pas « meshy ».
    _, ligne = passer(scutum["id"], "code")
    assert (ligne["voie"], ligne["generateur"], ligne["voie_texte"]) == (
        "code",
        "scutum",
        PAR_SCRIPT,
    )
    # Sans script pour lui, un objet ne se fait pas par script.
    autre = next(o for o in objets if o["voie"] == "ia")
    r, _ = passer(autre["id"], "code")
    assert r.status_code == 422 and "aucun script" in r.json()["erreur"]
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    assert next(o for o in objets if o["id"] == autre["id"])["voie"] == "ia"


def test_la_facon_se_change_sur_la_ligne_tant_que_l_objet_n_est_pas_parti(
    client, conn, cfg, avec_scutum
):
    """Tant qu'un objet n'est pas parti à la Fabrication, sa ligne propose l'autre façon avec son prix : à l'étape
    Objets rien ne se paie ; au Look, le clic commande sa série nouvelle au prix dit, vérifié. Parti à la Fabrication,
    sa façon se change depuis sa carte ou la Validation (décision du 11 déc., devenue « tant qu'il n'est pas parti à la
    Fabrication »)."""
    lid, objets = _liste(client, cfg)
    scutum = next(o for o in objets if o["type_objet"] == "scutum")
    for o in objets:
        if o["id"] != scutum["id"] and not o["retire"]:
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"retenu": False})
    ligne = f"/api/lots/{lid}/objets/{scutum['id']}"

    def vue() -> dict:
        return next(
            o
            for o in client.get(f"/api/lots/{lid}/objets").json()["objets"]
            if o["id"] == scutum["id"]
        )

    # À l'étape Objets, sa ligne propose l'autre façon avec son prix ; rien ne se paie au clic.
    assert vue()["facons"] == [{"texte": PAR_IA, "voie": "ia"}]
    assert client.patch(ligne, json={"voie": "ia"}).status_code == 200
    assert vue()["facons"] == [{"texte": PAR_SCRIPT, "voie": "code"}]
    assert client.patch(ligne, json={"voie": "code"}).status_code == 200
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200

    # Au Look, rien de lancé : le bouton dit ce que son clic commande, ses 4 images.
    assert vue()["facons"] == [
        {
            "texte": "Passer par IA · 12 crédits",
            "voie": "ia",
            "prix": 12,
            "corps": {"voie": "ia", "prix": 12},
            "aide": "4 images maintenant (12 crédits), puis l'objet (30 crédits) quand tu lances sa fabrication.",
            "desactive": False,
        }
    ]
    # Tant que ses versions se dessinent, sa façon attend qu'elles arrivent.
    r = client.patch(ligne, json={"voie": "ia", "prix": 12})
    assert r.status_code == 409 and r.json()["erreur"] == (
        "ses looks se préparent : attends qu'ils arrivent pour le changer"
    )
    conn.execute(
        "UPDATE taches SET etat = 'terminee' WHERE objet_id = ? AND type = 'references_variantes'",
        (scutum["id"],),
    )
    conn.commit()
    # Un prix qui n'est plus celui du geste : refusé, rien ne change.
    r = client.patch(ligne, json={"voie": "ia", "prix": 0})
    assert r.status_code == 409 and r.json()["erreur"].startswith("Le prix a changé")
    assert db.une(conn, "SELECT voie FROM objets WHERE id = ?", (scutum["id"],))["voie"] == "code"
    # Au prix dit : il passe par IA, et sa série de 4 images se commande.
    r = client.patch(ligne, json={"voie": "ia", "prix": 12})
    assert r.status_code == 200
    objet = db.une(conn, "SELECT * FROM objets WHERE id = ?", (scutum["id"],))
    assert (objet["voie"], objet["generateur"], objet["etape"]) == ("ia", "meshy", "references")
    series = db.toutes(
        conn, "SELECT type FROM taches WHERE objet_id = ? ORDER BY id", (scutum["id"],)
    )
    assert [s["type"] for s in series] == ["references_variantes", "references_images"]
    assert vue()["voie_texte"] == PAR_IA

    # Parti à la Fabrication, sa façon ne se change plus sur sa ligne.
    conn.execute("UPDATE objets SET etape = 'generation' WHERE id = ?", (scutum["id"],))
    conn.commit()
    assert vue()["facons"] == []
    r = client.patch(ligne, json={"voie": "code"})
    assert r.status_code == 409
    assert r.json()["erreur"] == (
        "la façon d'un objet lancé ne se change plus sur sa ligne : elle se change depuis sa carte, à la "
        "Fabrication, ou depuis la Validation, au prix affiché"
    )
    assert db.une(conn, "SELECT voie FROM objets WHERE id = ?", (scutum["id"],))["voie"] == "ia"


def _scutum_seul_au_look(client, conn, cfg, voie: str) -> tuple[int, int]:
    """Le scutum seul retenu, passé `voie` à l'étape Objets, la liste validée : sa première série demandée (par IA, ses
    4 images arrivent ; par script, ses 4 versions sont posées comme Blender les rendrait). Renvoie le projet et lui.
    """
    lid, objets = _liste(client, cfg)
    scutum = next(o for o in objets if o["type_objet"] == "scutum")
    for o in objets:
        if o["id"] != scutum["id"] and not o["retire"]:
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"retenu": False})
    if voie != "code":
        r = client.patch(f"/api/lots/{lid}/objets/{scutum['id']}", json={"voie": voie})
        assert r.status_code == 200, r.text
    r = client.post(f"/api/lots/{lid}/valider-brief")
    assert r.status_code == 200, r.text
    if voie == "ia":
        _worker_tourne(cfg)
    else:
        _versions_dessinees(conn, scutum["id"])
    return lid, scutum["id"]


def _versions_dessinees(conn, oid: int) -> None:
    """La série de versions qui se prépare pour l'objet arrive : ses 4 versions, comme Blender les rendrait (pas de
    Blender dans ces tests)."""
    t = db.une(
        conn,
        "SELECT id, params_json FROM taches WHERE objet_id = ? AND type = 'references_variantes' "
        "AND etat IN ('en_attente', 'en_cours') ORDER BY id DESC LIMIT 1",
        (oid,),
    )
    serie = json.loads(t["params_json"])["serie"]
    for rang in range(4):
        db.inserer(
            conn,
            "propositions",
            {
                "objet_id": oid,
                "serie": serie,
                "rang": rang,
                "genre": "variante",
                "fichier": f"s{serie}-{rang + 1}.png",
                "legende": f"Version {rang + 1}",
                "params_json": json.dumps({"variante": "A"}),
                "credits": 0,
                "simule": 0,
                "tache_id": t["id"],
                "cree_le": db.maintenant(),
            },
        )
    conn.execute("UPDATE taches SET etat = 'terminee' WHERE id = ?", (t["id"],))
    conn.commit()


def _ligne_de(client, lid: int, oid: int) -> dict:
    return next(o for o in client.get(f"/api/lots/{lid}/objets").json()["objets"] if o["id"] == oid)


def _look_de(client, lid: int, oid: int) -> dict:
    return next(
        o for o in client.get(f"/api/lots/{lid}/references").json()["objets"] if o["id"] == oid
    )


def _depense(conn, lid: int) -> int:
    """Les crédits Meshy comptés pour le projet : ses images et ses objets."""
    return db.une(
        conn,
        "SELECT COALESCE(SUM(credits), 0) AS n FROM couts WHERE service = 'meshy' AND lot_id = ?",
        (lid,),
    )["n"]


def _series(conn, oid: int, type_: str) -> int:
    return db.une(
        conn, "SELECT COUNT(*) AS n FROM taches WHERE objet_id = ? AND type = ?", (oid, type_)
    )["n"]


def test_revenu_par_ia_a_la_meme_taille_il_retrouve_ses_images_sans_rien_payer(
    client, conn, cfg, avec_scutum
):
    """Au Look, IA → script → IA à la même taille : ses 4 images déjà payées reviennent, « Passer par IA · gratuit »,
    et le Look les lui repropose ; rien n'est commandé. Sa taille changée depuis, une série nouvelle se commande, au
    prix dit."""
    lid, oid = _scutum_seul_au_look(client, conn, cfg, "ia")
    payees = [p["id"] for p in _look_de(client, lid, oid)["propositions"]]
    assert len(payees) == 4 and _depense(conn, lid) == 12

    ligne = f"/api/lots/{lid}/objets/{oid}"
    assert client.patch(ligne, json={"voie": "code", "prix": 0}).status_code == 200
    _versions_dessinees(conn, oid)
    assert _ligne_de(client, lid, oid)["facons"] == [
        {
            "texte": "Passer par IA · gratuit",
            "voie": "ia",
            "prix": 0,
            "corps": {"voie": "ia", "prix": 0},
            "aide": "Ses 4 images, déjà payées, reviennent ; puis l'objet (30 crédits) quand tu lances sa "
            "fabrication.",
            "desactive": False,
        }
    ]
    images = _series(conn, oid, "references_images")
    assert client.patch(ligne, json={"voie": "ia", "prix": 0}).status_code == 200
    _worker_tourne(cfg)
    assert _series(conn, oid, "references_images") == images and _depense(conn, lid) == 12
    look = _look_de(client, lid, oid)
    assert [p["id"] for p in look["propositions"]] == payees and look["choix_id"] is None

    # Par script, ses versions reviennent aussi ; puis sa taille change ; revenu par IA, ses images d'avant ne sont
    # plus à sa taille : 4 nouvelles, 12 crédits.
    versions = _series(conn, oid, "references_variantes")
    assert client.patch(ligne, json={"voie": "code", "prix": 0}).status_code == 200
    assert _series(conn, oid, "references_variantes") == versions
    taille = {"largeur": 0.7, "profondeur": 0.2, "hauteur": 1.2}
    assert client.patch(ligne, json={"dimensions": taille, "prix": 0}).status_code == 200
    _versions_dessinees(conn, oid)
    assert _ligne_de(client, lid, oid)["facons"][0]["texte"] == "Passer par IA · 12 crédits"
    assert client.patch(ligne, json={"voie": "ia", "prix": 12}).status_code == 200
    _worker_tourne(cfg)
    assert _series(conn, oid, "references_images") == images + 1
    assert _depense(conn, lid) == 24
    nouvelles = [p["id"] for p in _look_de(client, lid, oid)["propositions"]]
    assert len(nouvelles) == 4 and not set(nouvelles) & set(payees)


def test_revenu_par_script_a_la_meme_taille_il_retrouve_ses_versions(
    client, conn, cfg, avec_scutum
):
    """Au Look, script → IA → script à la même taille : ses 4 versions reviennent, sans que Blender les redessine, et
    le Look les lui repropose."""
    lid, oid = _scutum_seul_au_look(client, conn, cfg, "code")
    versions = [p["id"] for p in _look_de(client, lid, oid)["propositions"]]
    assert len(versions) == 4

    ligne = f"/api/lots/{lid}/objets/{oid}"
    assert client.patch(ligne, json={"voie": "ia", "prix": 12}).status_code == 200
    _worker_tourne(cfg)
    bouton = _ligne_de(client, lid, oid)["facons"][0]
    assert (bouton["texte"], bouton["aide"]) == (
        "Passer par script · gratuit",
        "Ses 4 versions reviennent.",
    )
    dessinees = _series(conn, oid, "references_variantes")
    assert client.patch(ligne, json={"voie": "code", "prix": 0}).status_code == 200
    assert _series(conn, oid, "references_variantes") == dessinees
    assert [p["id"] for p in _look_de(client, lid, oid)["propositions"]] == versions


def test_une_serie_d_avant_sans_taille_notee_revient_tant_que_sa_taille_n_a_pas_change_a_la_main(
    client, conn, cfg, avec_scutum
):
    """Une série demandée avant cette version (sa taille n'était pas notée) compte comme faite à la taille de l'objet
    tant que celle-ci n'a jamais été changée à la main : le Look la montre, et c'est elle qui revient sans rien payer
    (IA → script → IA). Sa taille changée à la main, elle ne compte plus à aucune taille : pendant que la série
    nouvelle se dessine, le Look ne la montre pas, et revenir à l'ancienne taille la repaie."""
    lid, oid = _scutum_seul_au_look(client, conn, cfg, "ia")
    conn.execute(
        "UPDATE taches SET params_json = json_remove(params_json, '$.taille') "
        "WHERE objet_id = ? AND type = 'references_images'",
        (oid,),
    )
    conn.commit()
    d_avant = [p["id"] for p in _look_de(client, lid, oid)["propositions"]]
    assert len(d_avant) == 4 and _depense(conn, lid) == 12

    ligne = f"/api/lots/{lid}/objets/{oid}"
    assert client.patch(ligne, json={"voie": "code", "prix": 0}).status_code == 200
    _versions_dessinees(conn, oid)
    assert _ligne_de(client, lid, oid)["facons"][0]["texte"] == "Passer par IA · gratuit"
    assert client.patch(ligne, json={"voie": "ia", "prix": 0}).status_code == 200
    _worker_tourne(cfg)
    assert [p["id"] for p in _look_de(client, lid, oid)["propositions"]] == d_avant
    assert _depense(conn, lid) == 12

    # Sa taille changée à la main au Look : pendant que sa série nouvelle se dessine, le Look ne montre pas celle
    # d'avant, et ne la rend pas gratuitement par script non plus.
    autre = {"largeur": 0.7, "profondeur": 0.2, "hauteur": 1.2}
    assert client.patch(ligne, json={"dimensions": autre, "prix": 12}).status_code == 200
    en_vol = _look_de(client, lid, oid)
    assert en_vol["propositions"] == [] and en_vol["preparation"] is not None
    assert (
        _ligne_de(client, lid, oid)["facons"][0]["aide"]
        == "Blender dessine 4 versions, sans crédit."
    )
    _worker_tourne(cfg)
    assert _depense(conn, lid) == 24
    nouvelles = [p["id"] for p in _look_de(client, lid, oid)["propositions"]]
    assert len(nouvelles) == 4 and not set(nouvelles) & set(d_avant)


def test_revenu_a_une_taille_deja_demandee_sa_serie_revient_sans_rien_payer(
    client, conn, cfg, avec_scutum
):
    """Au Look, une série reçue pour une façon et une taille revient sans rien payer, en changeant de taille comme de
    façon : de 1,10 m à 1,20 m (12 crédits), puis de retour à 1,10 m, ses 4 images reviennent (« Changer la taille ·
    gratuit »), et le Look les repropose. La fenêtre de la taille reçoit ce prix avant le clic ; le clic le porte, et
    un prix qui n'est plus le sien est refusé."""
    lid, oid = _scutum_seul_au_look(client, conn, cfg, "ia")
    depart = {k: v for k, v in _ligne_de(client, lid, oid)["dimensions"].items() if k in COTES}
    a_110 = [p["id"] for p in _look_de(client, lid, oid)["propositions"]]
    ligne = f"/api/lots/{lid}/objets/{oid}"

    haute = {**depart, "hauteur": 1.2}
    assert client.patch(ligne, json={"dimensions": haute, "prix": 12}).status_code == 200
    _worker_tourne(cfg)
    assert _depense(conn, lid) == 24
    bouton = _ligne_de(client, lid, oid)["changer_taille"]
    assert (bouton["texte"], bouton["prix"]) == ("Changer la taille · 12 crédits", 12)
    assert bouton["tailles_retrouvees"] == [
        {
            "taille": depart,
            "texte": "Changer la taille · gratuit",
            "prix": 0,
            "corps": {"prix": 0},
            "aide": "Ses 4 images à cette taille, déjà payées, reviennent.",
            "desactive": False,
        }
    ]
    # Le prix d'une taille jamais demandée n'est pas celui d'un retour : refusé, rien ne change.
    r = client.patch(ligne, json={"dimensions": depart, "prix": 12})
    assert r.status_code == 409 and r.json()["erreur"].startswith("Le prix a changé"), r.text
    images = _series(conn, oid, "references_images")
    assert client.patch(ligne, json={"dimensions": depart, "prix": 0}).status_code == 200
    _worker_tourne(cfg)
    assert _series(conn, oid, "references_images") == images and _depense(conn, lid) == 24
    look = _look_de(client, lid, oid)
    assert [p["id"] for p in look["propositions"]] == a_110 and look["choix_id"] is None
    # À 1,20 m de nouveau : ses 4 images à cette taille reviennent aussi.
    assert client.patch(ligne, json={"dimensions": haute, "prix": 0}).status_code == 200
    assert _series(conn, oid, "references_images") == images and _depense(conn, lid) == 24


def test_par_script_revenu_a_une_taille_deja_demandee_ses_versions_reviennent(
    client, conn, cfg, avec_scutum
):
    lid, oid = _scutum_seul_au_look(client, conn, cfg, "code")
    depart = {k: v for k, v in _ligne_de(client, lid, oid)["dimensions"].items() if k in COTES}
    versions = [p["id"] for p in _look_de(client, lid, oid)["propositions"]]
    ligne = f"/api/lots/{lid}/objets/{oid}"
    r = client.patch(ligne, json={"dimensions": {**depart, "hauteur": 1.2}, "prix": 0})
    assert r.status_code == 200, r.text
    _versions_dessinees(conn, oid)
    retrouvees = _ligne_de(client, lid, oid)["changer_taille"]["tailles_retrouvees"]
    assert [(r["taille"], r["texte"], r["aide"]) for r in retrouvees] == [
        (depart, "Changer la taille · gratuit", "Ses 4 versions à cette taille reviennent.")
    ]
    dessinees = _series(conn, oid, "references_variantes")
    assert client.patch(ligne, json={"dimensions": depart, "prix": 0}).status_code == 200
    assert _series(conn, oid, "references_variantes") == dessinees
    assert [p["id"] for p in _look_de(client, lid, oid)["propositions"]] == versions


# --- la règle entière d'une série qui revient : chaque état × chaque chemin de retour -----------------------------

ETATS_DE_SERIE = (
    "entiere",  # reçue en entier : 4 images, 12 crédits
    "arretee_avec_images",  # arrêtée sur sa 4e image, ratée par Meshy : 3 images reçues et payées, 9 crédits
    "arretee_sans_rien",  # arrêtée sans rien reçu : ses 4 images ratées, rien de payé
    "en_vol",  # demandée, pas encore dessinée
    "d_avant",  # reçue en entier avant la mise à jour : sa taille n'était pas notée
    "retiree_puis_remise",  # en file quand l'objet est décoché au Look, puis recoché : annulée, rien de payé
)
CHEMINS_DE_RETOUR = ("facon", "taille", "reessayer")
REPRISE_3 = "Sa série reprend où elle s'était arrêtée : « Réessayer · 3 crédits » commandera l'image qui manque."
REPRISE_12 = (
    "Sa série reprend où elle s'était arrêtée : « Réessayer · 12 crédits » commandera ses 4 images."
)


def _rater(monkeypatch) -> dict:
    """Meshy simulé rate des images de la prochaine série : sa 4e (`quatrieme`), ou les 4 (`toutes`)."""
    etat = {"quatrieme": False, "toutes": False, "n": 0, "ratees": set()}
    commander, lire = MeshySimule.image_vers_image, MeshySimule.etat_tache

    def image_vers_image(self, *args, **kwargs):
        tid = commander(self, *args, **kwargs)
        if etat["quatrieme"] or etat["toutes"]:
            etat["n"] += 1
            if etat["toutes"] or etat["n"] == 4:
                etat["ratees"].add(tid)
            if etat["n"] == 4:
                etat.update(quatrieme=False, toutes=False, n=0)
        return tid

    def etat_tache(self, tid):
        if tid in etat["ratees"]:
            return {"id": tid, "status": "FAILED", "task_error": {"message": "contenu refusé"}}
        return lire(self, tid)

    monkeypatch.setattr(MeshySimule, "image_vers_image", image_vers_image)
    monkeypatch.setattr(MeshySimule, "etat_tache", etat_tache)
    return etat


def _serie_dans_l_etat(client, conn, cfg, monkeypatch, etat: str) -> tuple[int, int, dict]:
    """Le scutum seul retenu, passé par IA, la liste validée : sa première série dans l'état demandé. Renvoie le
    projet, l'objet et sa taille."""
    lid, objets = _liste(client, cfg)
    scutum = next(o for o in objets if o["type_objet"] == "scutum")
    for o in objets:
        if o["id"] != scutum["id"] and not o["retire"]:
            client.patch(f"/api/lots/{lid}/objets/{o['id']}", json={"retenu": False})
    ligne = f"/api/lots/{lid}/objets/{scutum['id']}"
    assert client.patch(ligne, json={"voie": "ia"}).status_code == 200
    rater = _rater(monkeypatch)
    rater["quatrieme"] = etat == "arretee_avec_images"
    rater["toutes"] = etat == "arretee_sans_rien"
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200
    if etat == "retiree_puis_remise":
        assert client.patch(ligne, json={"retenu": False}).status_code == 200
        assert client.patch(ligne, json={"retenu": True}).status_code == 200
    if etat != "en_vol":
        _worker_tourne(cfg)
    if etat == "d_avant":
        conn.execute(
            "UPDATE taches SET params_json = json_remove(params_json, '$.taille') "
            "WHERE objet_id = ? AND type = 'references_images'",
            (scutum["id"],),
        )
        conn.commit()
    depart = {
        k: v for k, v in _ligne_de(client, lid, scutum["id"])["dimensions"].items() if k in COTES
    }
    return lid, scutum["id"], depart


def _images_commandees(cfg) -> int:
    """Les images commandées à Meshy simulé, ratées comprises."""
    taches_ = get_meshy(cfg).etat.charger().get("taches") or {}
    return sum(1 for t in taches_.values() if t["genre"] == "image")


def _ce_que_montre_le_look(client, lid: int, oid: int) -> tuple[list[int], tuple | None, bool]:
    v = _look_de(client, lid, oid)
    e = v["erreur"]
    return (
        [p["id"] for p in v["propositions"]],
        (e["relancer"], e["prix"]) if e else None,
        v["preparation"] is not None,
    )


@pytest.mark.parametrize("chemin", CHEMINS_DE_RETOUR)
@pytest.mark.parametrize("etat", ETATS_DE_SERIE)
def test_une_serie_revient_selon_son_etat_par_chaque_chemin(
    client, conn, cfg, avec_scutum, monkeypatch, etat, chemin
):
    """Pour une façon et une taille, la série qui revient est la plus récente reçue en entier, ou arrêtée avec ce
    qu'elle a déjà reçu et payé ; une série en vol ne revient jamais (tout changement est refusé pendant son vol) ; une
    série d'avant la mise à jour suit sa règle (elle ne compte plus une fois la taille changée à la main). Revenir ne
    paie rien, et le Look montre alors ce qu'il montrait : ses images, ou son « Réessayer » au prix de ce qui manque,
    qui ne commande que cela. Ce que le Look montre, ce que dit le bouton avant le clic et ce qui est payé
    concordent ; rien n'est payé deux fois."""
    lid, oid, depart = _serie_dans_l_etat(client, conn, cfg, monkeypatch, etat)
    ligne = f"/api/lots/{lid}/objets/{oid}"
    look = _ce_que_montre_le_look(client, lid, oid)
    paye, commandees = _depense(conn, lid), _images_commandees(cfg)
    attendu_avant = {
        "entiere": (4, None, False, 12),
        "arretee_avec_images": (0, ("Réessayer · 3 crédits", 3), False, 9),
        "arretee_sans_rien": (0, ("Réessayer · 12 crédits", 12), False, 0),
        "en_vol": (0, None, True, 0),
        "d_avant": (4, None, False, 12),
        "retiree_puis_remise": (0, ("Réessayer · 12 crédits", 12), False, 0),
    }[etat]
    assert (len(look[0]), look[1], look[2], paye) == attendu_avant, (look, paye)

    if chemin == "reessayer":
        if look[1] is None:
            return  # rien à réessayer : la série est entière, ou en vol
        tache = _look_de(client, lid, oid)["erreur"]["tache_id"]
        prix = look[1][1]
        assert client.post(f"/api/taches/{tache}/relancer", json={"prix": prix}).status_code == 200
        _worker_tourne(cfg)
        apres = _ce_que_montre_le_look(client, lid, oid)
        assert len(apres[0]) == 4 and apres[1] is None
        assert _depense(conn, lid) == paye + prix == 12
        assert _images_commandees(cfg) == commandees + prix // 3
        return

    # L'aller : par script (gratuit), ou à une autre taille (4 images nouvelles, 12 crédits).
    if chemin == "facon":
        r = client.patch(ligne, json={"voie": "code", "prix": 0})
        detour = 0
    else:
        r = client.patch(ligne, json={"dimensions": {**depart, "hauteur": 1.25}, "prix": 12})
        detour = 12
    if etat == "en_vol":
        # Une série en vol ne revient jamais, et rien ne change pendant son vol.
        assert r.status_code == 409 and "se préparent" in r.json()["erreur"], r.text
        assert _ce_que_montre_le_look(client, lid, oid) == look and _depense(conn, lid) == paye
        return
    assert r.status_code == 200, r.text
    if chemin == "facon":
        _versions_dessinees(conn, oid)
    else:
        _worker_tourne(cfg)
    assert _depense(conn, lid) == paye + detour

    # Le retour : le bouton dit son prix avant le clic, et le clic le porte.
    if chemin == "facon":
        bouton = next(f for f in _ligne_de(client, lid, oid)["facons"] if f["voie"] == "ia")
        corps = bouton["corps"]
    else:
        taille = _ligne_de(client, lid, oid)["changer_taille"]
        bouton = next((x for x in taille["tailles_retrouvees"] if x["taille"] == depart), taille)
        corps = {"dimensions": depart, **bouton["corps"]}
    if etat == "d_avant" and chemin == "taille":
        # Sa taille changée à la main, la série d'avant ne compte plus à aucune taille : une série nouvelle, au prix dit.
        assert (bouton["texte"], bouton["prix"]) == ("Changer la taille · 12 crédits", 12)
    else:
        aide = {
            "entiere": "Ses 4 images, déjà payées, reviennent",
            "d_avant": "Ses 4 images, déjà payées, reviennent",
            "arretee_avec_images": REPRISE_3,
            "arretee_sans_rien": REPRISE_12,
            "retiree_puis_remise": REPRISE_12,
        }[etat]
        if chemin == "taille":
            aide = aide.replace("Ses 4 images,", "Ses 4 images à cette taille,").replace(
                "Sa série reprend", "Sa série à cette taille reprend"
            )
        assert bouton["prix"] == 0 and bouton["texte"].endswith("· gratuit"), bouton
        assert bouton["aide"].startswith(aide), bouton["aide"]
    commandees_avant_retour = _images_commandees(cfg)
    assert client.patch(ligne, json=corps).status_code == 200
    _worker_tourne(cfg)
    if etat == "d_avant" and chemin == "taille":
        assert _depense(conn, lid) == paye + detour + 12
        return
    # Revenu sans rien payer, le Look montre ce qu'il montrait.
    assert _depense(conn, lid) == paye + detour
    assert _images_commandees(cfg) == commandees_avant_retour
    assert _ce_que_montre_le_look(client, lid, oid) == look

    # Son « Réessayer », revenu avec elle, ne commande que ce qui manque.
    if look[1] is not None:
        tache = _look_de(client, lid, oid)["erreur"]["tache_id"]
        prix = look[1][1]
        assert client.post(f"/api/taches/{tache}/relancer", json={"prix": prix}).status_code == 200
        _worker_tourne(cfg)
        apres = _ce_que_montre_le_look(client, lid, oid)
        assert len(apres[0]) == 4 and apres[1] is None
        assert _depense(conn, lid) == paye + detour + prix
        assert _images_commandees(cfg) == commandees_avant_retour + prix // 3


def test_une_serie_arretee_a_qui_rien_ne_manque_le_dit_et_ne_reessaie_rien(
    client, conn, cfg, avec_scutum
):
    """Une série annulée pendant son dessin, ses 4 images déjà commandées et payées : il ne lui manque rien. Le Look ne
    dit pas « Réessayer » : « Récupérer ses 4 images · gratuit », qui les range sans rien commander ; revenue par la
    façon, son bouton le dit avant le clic. Rien n'est payé deux fois."""
    from api.services import references
    from tests.api.test_fabrication_ia import _prendre

    lid, oid = _scutum_seul_au_look(client, conn, cfg, "ia")
    tache = client.post(f"/api/lots/{lid}/objets/{oid}/propositions", json={}).json()["tache_id"]
    _prendre(conn, tache)
    # Ses 4 images commandées (et payées) chez Meshy, puis le travail s'arrête pendant le dessin et il est annulé.
    with pytest.raises(InterruptedError):
        references.executer_images(
            conn,
            get_meshy(cfg),
            taches.lire_tache(conn, tache)["params"],
            tache_id=tache,
            arret=lambda: True,
            attente_s=0,
        )
    assert client.post(f"/api/taches/{tache}/annuler").status_code == 200
    paye, commandees = _depense(conn, lid), _images_commandees(cfg)
    assert paye == 24 and commandees == 8
    recuperer = ("Récupérer ses 4 images · gratuit", 0)
    assert _ce_que_montre_le_look(client, lid, oid)[1] == recuperer

    ligne = f"/api/lots/{lid}/objets/{oid}"
    assert client.patch(ligne, json={"voie": "code", "prix": 0}).status_code == 200
    _versions_dessinees(conn, oid)
    bouton = next(f for f in _ligne_de(client, lid, oid)["facons"] if f["voie"] == "ia")
    assert bouton["texte"] == "Passer par IA · gratuit"
    assert bouton["aide"] == (
        "Ses 4 images, déjà payées, reviennent sans rien commander : « Récupérer ses 4 images · gratuit » les "
        "range."
    )
    assert client.patch(ligne, json=bouton["corps"]).status_code == 200
    assert _ce_que_montre_le_look(client, lid, oid)[1] == recuperer
    erreur = _look_de(client, lid, oid)["erreur"]
    r = client.post(f"/api/taches/{erreur['tache_id']}/relancer", json={"prix": 0})
    assert r.status_code == 200, r.text
    _worker_tourne(cfg)
    images, arretee, _ = _ce_que_montre_le_look(client, lid, oid)
    assert len(images) == 4 and arretee is None
    assert _depense(conn, lid) == paye and _images_commandees(cfg) == commandees


def test_deux_travaux_ne_partagent_jamais_un_numero_de_serie(
    client, conn, cfg, avec_scutum, monkeypatch
):
    """Dans une base d'avant, une série arrêtée (sans propositions) dont la série suivante a repris le numéro : relancée
    depuis la liste des travaux (« Relancer · 3 crédits »), elle se range sous un numéro neuf, et c'est elle que le Look
    montre, comme toute série qu'on vient de recevoir ; ses images ne se mêlent pas à celles de l'autre.
    """
    lid, oid = _scutum_seul_au_look(client, conn, cfg, "ia")
    rater = _rater(monkeypatch)
    rater["quatrieme"] = True
    arretee = client.post(f"/api/lots/{lid}/objets/{oid}/propositions", json={}).json()["tache_id"]
    _worker_tourne(cfg)
    recue = client.post(f"/api/lots/{lid}/objets/{oid}/propositions", json={}).json()["tache_id"]
    _worker_tourne(cfg)
    # Comme une version d'avant numérotait : la série reçue a repris le numéro de l'arrêtée, qui n'avait rien rangé.
    numero = taches.lire_tache(conn, arretee)["params"]["serie"]
    conn.execute(
        "UPDATE taches SET params_json = json_set(params_json, '$.serie', ?) WHERE id = ?",
        (numero, recue),
    )
    conn.execute("UPDATE propositions SET serie = ? WHERE tache_id = ?", (numero, recue))
    conn.commit()
    avant = _depense(conn, lid)

    bouton = next(
        t for t in client.get("/api/worker/taches").json()["taches"] if t["id"] == arretee
    )["relancer"]
    assert (bouton["texte"], bouton["corps"]) == ("Relancer · 3 crédits", {"prix": 3})
    assert client.post(f"/api/taches/{arretee}/relancer", json={"prix": 3}).status_code == 200
    _worker_tourne(cfg)

    # Deux travaux ne partagent jamais un numéro : chaque série a ses propositions d'un seul travail.
    series = db.toutes(
        conn,
        "SELECT serie, COUNT(DISTINCT tache_id) AS travaux, COUNT(*) AS n FROM propositions "
        "WHERE objet_id = ? AND serie > 0 GROUP BY serie",
        (oid,),
    )
    assert all(x["travaux"] == 1 and x["n"] == 4 for x in series), series
    neuf = taches.lire_tache(conn, arretee)["params"]["serie"]
    assert neuf > numero
    look = _look_de(client, lid, oid)
    ids = db.toutes(
        conn, "SELECT id FROM propositions WHERE tache_id = ? ORDER BY rang", (arretee,)
    )
    assert [p["id"] for p in look["propositions"]] == [x["id"] for x in ids]
    assert look["series"] == neuf and _depense(conn, lid) == avant + 3


def test_un_objet_mixte_d_avant_n_est_pas_converti_en_silence(client, conn, cfg, avec_scutum):
    lid, objets = _liste(client, cfg)
    ia = next(o for o in objets if o["voie"] == "ia")
    # Une liste d'avant, pas encore validée : cet objet y est resté « mixte ».
    conn.execute("UPDATE objets SET voie = 'mixte', generateur = NULL WHERE id = ?", (ia["id"],))
    conn.commit()
    # Un script apparaît, les objets « à créer » repassent par les règles : lui ne bouge pas.
    brief.rerouter_lot(conn, lid)
    objets = client.get(f"/api/lots/{lid}/objets").json()["objets"]
    ligne = next(o for o in objets if o["id"] == ia["id"])
    assert ligne["voie"] == "mixte" and ligne["voie_texte"] is None


# --- des données d'avant : un objet « mixte » ou « cc0 » -------------------------------------------------------


def test_une_liste_d_avant_ne_se_valide_pas_avec_un_objet_mixte(client, conn, cfg, avec_scutum):
    lid, objets = _liste(client, cfg)
    scutum = next(o for o in objets if o["type_objet"] == "scutum")
    ia = next(o for o in objets if o["voie"] == "ia")
    # Comme une version d'avant les aurait laissés : l'un « mixte », l'autre « cc0 », dans une liste pas validée.
    conn.execute("UPDATE objets SET voie = 'mixte', generateur = NULL WHERE id = ?", (ia["id"],))
    conn.execute(
        "UPDATE objets SET voie = 'cc0', generateur = NULL WHERE id = ?",
        (scutum["id"],),
    )
    conn.execute(
        "UPDATE objets SET retire = 1 WHERE lot_id = ? AND id NOT IN (?, ?)",
        (lid, ia["id"], scutum["id"]),
    )
    conn.commit()

    lignes = {o["id"]: o for o in client.get(f"/api/lots/{lid}/objets").json()["objets"]}
    # Sa ligne offre les façons qu'il peut prendre, avec leur prix ; « par script » seulement s'il a un script.
    assert lignes[ia["id"]]["facons"] == [{"texte": PAR_IA, "voie": "ia"}]
    assert lignes[scutum["id"]]["facons"] == [
        {"texte": PAR_IA, "voie": "ia"},
        {"texte": PAR_SCRIPT, "voie": "code"},
    ]
    assert lignes[ia["id"]]["voie_texte"] is None

    # La liste ne se valide pas tant qu'il n'a pas l'une des deux : le refus nomme ces objets.
    r = client.post(f"/api/lots/{lid}/valider-brief")
    assert r.status_code == 409
    assert ia["nom"] in r.json()["erreur"] and scutum["nom"] in r.json()["erreur"]
    assert "façon de fabriquer à choisir" in r.json()["erreur"]
    assert client.get(f"/api/lots/{lid}").json()["etape"] == 1

    # La façon choisie sur sa ligne, la liste se valide.
    for objet_id, voie in ((ia["id"], "ia"), (scutum["id"], "code")):
        r = client.patch(f"/api/lots/{lid}/objets/{objet_id}", json={"voie": voie})
        assert r.status_code == 200
    lignes = {o["id"]: o for o in client.get(f"/api/lots/{lid}/objets").json()["objets"]}
    assert (lignes[ia["id"]]["voie_texte"], lignes[ia["id"]]["facons"]) == (PAR_IA, [])
    assert (lignes[scutum["id"]]["voie_texte"], lignes[scutum["id"]]["generateur"]) == (
        PAR_SCRIPT,
        "scutum",
    )
    assert client.post(f"/api/lots/{lid}/valider-brief").status_code == 200


def _lance_avant(conn, lid, oid, voie: str) -> None:
    """L'objet, comme une version d'avant l'aurait laissé une fois lancé « mixte » ou « cc0 » : à la Fabrication,
    sans fabrication ni travail."""
    conn.execute("DELETE FROM taches WHERE objet_id = ?", (oid,))
    conn.execute("DELETE FROM essais WHERE objet_id = ?", (oid,))
    conn.execute(
        "UPDATE objets SET voie = ?, generateur = NULL, etape = 'generation' WHERE id = ?",
        (voie, oid),
    )
    conn.execute("DELETE FROM couts WHERE lot_id = ? AND type = 'generation_3d'", (lid,))
    conn.commit()


@pytest.mark.parametrize("voie", ["mixte", "cc0"])
def test_un_objet_lance_mixte_ou_cc0_avant_est_en_echec(client, conn, cfg, voie):
    lid, oid = _objet_recu(client, conn, cfg)
    _lance_avant(conn, lid, oid, voie)

    vue = client.get(f"/api/lots/{lid}/generation").json()
    carte = next(o for o in vue["objets"] if o["id"] == oid)
    # Aucun travail ne part pour lui : il n'attend pas « en cours », il est en échec, avec ce qu'il faut faire.
    assert (carte["statut"], carte["detail"]) == (
        "En échec",
        "L'app ne sait pas fabriquer cet objet ainsi · Refaire par IA",
    )
    assert _boutons(carte) == [REFAIRE_PAR_IA, RETIRER]
    assert vue["tuiles"]["en_echec"] == 1 and vue["tuiles"]["en_cours"] == 0
    assert vue["annonce"]["texte"] == "1 objet a échoué : il t'attend"
    assert "fabrication" not in vue  # plus de promesse d'une fabrication à venir
    assert "étape 7" not in json.dumps(vue, ensure_ascii=False)
    ligne = client.get("/api/lots").json()["lots"][0]
    assert (ligne["statut"], ligne["a_toi"]) == ("1 objet en échec", True)
    validation_ = client.get(f"/api/lots/{lid}/validation").json()
    assert [o["etat"] for o in validation_["objets"]] == ["en_echec"]

    # « Retirer du projet », comme tout objet en échec ; remis, il est de nouveau en échec.
    retirer = _bouton(carte, RETIRER)
    assert client.post(retirer["post"], json={"confirme": True}).status_code == 200
    assert _carte(client, lid, oid)["statut"] == "Retiré"
    assert client.post(f"/api/lots/{lid}/objets/{oid}/remettre").status_code == 200
    carte = _carte(client, lid, oid)
    assert carte["statut"] == "En échec"

    # « Refaire par IA · 42 crédits » : confirmé, il repasse par le Look, où ses 4 images se préparent.
    par_ia = _bouton(carte, REFAIRE_PAR_IA)
    solde = get_meshy(cfg).solde()["restants"]
    r = client.post(par_ia["post"], json={**par_ia["corps"], "confirme": True})
    assert r.status_code == 202
    _worker_tourne(cfg)
    assert solde - get_meshy(cfg).solde()["restants"] == 12
    look = client.get(f"/api/lots/{lid}/references").json()["objets"][0]
    assert (look["genre"], look["choix_id"]) == ("images", None)
    assert len([p for p in look["propositions"] if p["genre"] == "image"]) >= 4
    objet = db.une(conn, "SELECT * FROM objets WHERE id = ?", (oid,))
    assert (objet["voie"], objet["generateur"], objet["etape"]) == (
        "ia",
        "meshy",
        "references",
    )


def test_un_objet_lance_mixte_avant_avec_un_script_propose_les_deux_facons(
    client, conn, cfg, atelier
):
    lid, oid = _objet_recu(client, conn, cfg)
    _lance_avant(conn, lid, oid, "mixte")
    type_objet = db.une(conn, "SELECT type_objet FROM objets WHERE id = ?", (oid,))["type_objet"]
    ecrire_generateur(atelier.generateurs, "colonne", types=[type_objet])
    carte = _carte(client, lid, oid)
    # Un script existe pour lui : c'est le geste que nomme son motif, et il est gratuit.
    assert carte["detail"] == ("L'app ne sait pas fabriquer cet objet ainsi · Refaire par script")
    assert _boutons(carte) == [REFAIRE_PAR_SCRIPT, REFAIRE_PAR_IA, RETIRER]
    assert carte["ensuite"] is None


# --- changer de façon : la question, les refus -----------------------------------------------------------------


def _jete(client, conn, atelier, voie: str) -> tuple[int, int]:
    """Un projet d'un objet fabriqué (une amphore) puis jeté à la Validation pour ses proportions."""
    lid, oid, _ = _projet(client, conn, atelier, voie=voie)
    r = client.post(
        f"/api/lots/{lid}/objets/{oid}/decision",
        json={"decision": "jeter", "motif": "proportions"},
    )
    assert r.status_code == 200 and r.json()["etat"] == "jete"
    return lid, oid


def _a_la_validation(client, lid, oid) -> dict:
    vue = client.get(f"/api/lots/{lid}/validation").json()
    return next(o for o in vue["objets"] if o["id"] == oid)


def test_la_question_dit_ce_qui_va_se_passer_et_ce_qui_se_paie(client, conn, atelier, monkeypatch):
    lid, oid = _jete(client, conn, atelier, "code")
    par_ia = _bouton(_a_la_validation(client, lid, oid), REFAIRE_PAR_IA)
    # Le prix du bouton est celui du clic : la question finit par ce que l'app peut commander seule ensuite.
    question = (
        "« Amphore » repart par IA : 4 images maintenant (12 crédits), puis l'objet (30 crédits) quand tu "
        f"lances sa fabrication. Le projet revient au Look. {ENSUITE}"
    )
    assert par_ia == {
        "texte": REFAIRE_PAR_IA,
        "post": f"/api/lots/{lid}/objets/{oid}/facon",
        # Le bouton porte le prix qu'il affiche : le clic est refusé si ce n'est plus le sien.
        "corps": {"voie": "ia", "prix": 42},
        "confirmation": question,
        "puis": f"/projets/{lid}/look",
    }
    # À la Fabrication, sa carte ne le propose pas : l'autre façon d'un objet jeté se prend à la Validation.
    assert REFAIRE_PAR_IA not in _boutons(_carte(client, lid, oid))
    # Sans le oui : refusé avec la question, et rien ne change ni ne se paie.
    for corps in ({"voie": "ia"}, {"voie": "ia", "confirme": False}):
        r = client.post(par_ia["post"], json=corps)
        assert r.status_code == 409 and r.json()["erreur"] == question
    assert _a_la_validation(client, lid, oid)["etat"] == "jete"
    assert not db.une(conn, "SELECT 1 FROM taches WHERE objet_id = ?", (oid,))

    # Le bouton et la question suivent le tarif de Meshy.
    monkeypatch.setattr(MeshySimule, "credits_image", 2)
    monkeypatch.setattr(MeshySimule, "credits_3d", 20)
    par_ia = _a_la_validation(client, lid, oid)["actions"][0]
    assert par_ia["texte"] == "Refaire par IA · 28 crédits"
    assert "4 images maintenant (8 crédits), puis l'objet (20 crédits)" in par_ia["confirmation"]
    assert par_ia["confirmation"].endswith(
        "l'app commande seule un nouvel objet : 20 crédits, 3 fois au plus."
    )
    # Les relances automatiques réglées à 0, l'app ne commande rien seule : la question ne le promet pas.
    ecrire_config(atelier.config, lambda c: c["files"].update({"relances_max": 0}))
    par_ia = _a_la_validation(client, lid, oid)["actions"][0]
    assert par_ia["confirmation"].endswith("Le projet revient au Look.")


def test_la_question_dit_que_l_essai_accepte_sera_a_refaire(client, conn, atelier):
    # Refaire un objet jeté par l'autre façon ramène le projet au Look : son essai accepté sera à refaire. La question
    # le dit avant le oui, comme celle de « Revenir dessus ». (L'essai est marqué accepté à la main : seule la
    # question est lue ici.)
    lid, oid = _jete(client, conn, atelier, "code")
    conn.execute("UPDATE lots SET essai_fait = 1 WHERE id = ?", (lid,))
    par_ia = _bouton(_a_la_validation(client, lid, oid), REFAIRE_PAR_IA)
    assert par_ia["confirmation"].endswith(
        f"Le projet revient au Look. L'essai accepté sera à refaire. {ENSUITE}"
    )
    r = client.post(par_ia["post"], json={"voie": "ia"})
    assert r.status_code == 409 and r.json()["erreur"] == par_ia["confirmation"]
    assert _a_la_validation(client, lid, oid)["etat"] == "jete"


def test_un_objet_fait_par_ia_jete_repart_par_script(client, conn, cfg, atelier):
    lid, oid = _jete(client, conn, atelier, "ia")
    # Sans script pour son type, rien à proposer ; le script écrit, il peut repartir par lui.
    assert _a_la_validation(client, lid, oid)["actions"] == []
    ecrire_generateur(atelier.generateurs, "amphore")
    # Il avait reçu une image de l'utilisateur, quand il était fait par IA.
    perso = db.inserer(
        conn,
        "propositions",
        {
            "objet_id": oid,
            "serie": 0,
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
    conn.commit()
    par_script = _bouton(_a_la_validation(client, lid, oid), REFAIRE_PAR_SCRIPT)
    assert par_script["confirmation"] == (
        "« Amphore » repart par script : Blender dessine 4 versions, sans crédit. Le projet revient au Look."
    )
    solde = get_meshy(cfg).solde()
    r = client.post(par_script["post"], json={**par_script["corps"], "confirme": True})
    assert r.status_code == 202
    tache = taches.lire_tache(conn, r.json()["tache_id"])
    assert (tache["type"], tache["objet_id"]) == ("references_variantes", oid)
    objet = db.une(conn, "SELECT * FROM objets WHERE id = ?", (oid,))
    assert (objet["voie"], objet["generateur"], objet["etape"]) == (
        "code",
        "amphore",
        "references",
    )
    assert objet["reference_id"] is None and objet["voie_forcee"] == 1
    # Au Look, fait par script, il ne montre que ses versions : pas l'image donnée quand il était fait par IA.
    look = client.get(f"/api/lots/{lid}/references").json()["objets"][0]
    assert look["genre"] == "variantes"
    assert [p["genre"] for p in look["propositions"] if p["genre"] != "variante"] == []
    # Elle ne se choisit pas non plus : son script ne s'en servirait pas. Refusé, rien ne change, rien n'est effacé.
    r = client.put(f"/api/lots/{lid}/objets/{oid}/reference", json={"proposition_id": perso})
    assert r.status_code == 409
    assert r.json()["erreur"] == (
        "cette image date de quand il était fait par IA : il est fait par script maintenant, choisis l'une de ses "
        "versions"
    )
    assert (
        db.une(conn, "SELECT reference_id FROM objets WHERE id = ?", (oid,))["reference_id"] is None
    )
    assert db.une(conn, "SELECT 1 FROM propositions WHERE id = ?", (perso,))
    # Le projet revient au Look avec lui, et rien n'est commandé ni payé.
    assert client.get(f"/api/lots/{lid}").json()["libelle_etape"] == ("Étape 2 sur 6 · Look")
    assert get_meshy(cfg).solde() == solde
    # Son histoire garde la fabrication jetée, avec sa façon et son motif.
    histoire = _a_la_validation(client, lid, oid)["histoire"]
    assert histoire == [{"numero": 1, "facon": "par Meshy", "devenue": "jetée · Proportions"}]
    # Le motif du jet continue de partir avec les demandes de liste, tant que l'objet n'est pas gardé.
    style_id = db.une(conn, "SELECT style_id FROM lots WHERE id = ?", (lid,))["style_id"]
    assert validation.jetes_avec_motif(conn, style_id) == [
        {"nom": "Amphore", "motif": "Proportions"}
    ]
    conn.execute("UPDATE objets SET etape = 'garde' WHERE id = ?", (oid,))
    assert validation.jetes_avec_motif(conn, style_id) == []


def test_changer_de_facon_est_refuse_pendant_un_travail_et_un_double_clic_ne_commande_rien(
    client, conn, cfg, atelier
):
    lid, oid = _jete(client, conn, atelier, "code")
    adresse = f"/api/lots/{lid}/objets/{oid}/facon"
    oui = {"voie": "ia", "confirme": True}
    # Un travail attend pour l'objet (l'avis de l'IA sur lui, par exemple) : refusé, avec la raison.
    travail = taches.creer_tache(conn, "attendre", "api", lot_id=lid, objet_id=oid, cfg=cfg)
    r = client.post(adresse, json=oui)
    assert r.status_code == 409
    assert r.json()["erreur"] == (
        "un travail tourne pour cet objet : attends qu'il finisse pour changer de façon"
    )
    assert _a_la_validation(client, lid, oid)["actions"] == []
    taches.annuler_tache(conn, travail)

    # Le premier clic part ; le second, pendant que les images se préparent, est refusé : une seule série.
    assert client.post(adresse, json=oui).status_code == 202
    r = client.post(adresse, json=oui)
    assert r.status_code == 409
    assert (
        db.une(
            conn,
            "SELECT COUNT(*) AS n FROM taches WHERE objet_id = ? AND type = 'references_images'",
            (oid,),
        )["n"]
        == 1
    )
    _worker_tourne(cfg)
    images = db.une(
        conn,
        "SELECT COUNT(*) AS n, SUM(credits) AS credits FROM propositions WHERE objet_id = ? AND genre = 'image'",
        (oid,),
    )
    assert (images["n"], images["credits"]) == (4, 12)
    # Il n'est plus jeté : la façon ne se change plus d'ici, ni par l'une ni par l'autre.
    for voie in ("ia", "code"):
        r = client.post(adresse, json={"voie": voie, "confirme": True})
        assert r.status_code == 409
    assert client.post(adresse, json={"voie": "mixte", "confirme": True}).status_code == 422
    assert client.post(f"/api/lots/{lid}/objets/999/facon", json=oui).status_code == 404


def test_refait_par_ia_la_carte_previent_sous_refaire(client, conn, cfg, atelier):
    # Un objet fait par script, jeté, repart par IA : au Look, une image choisie, sa carte propose « Refaire · 30
    # crédits » sans qu'il soit « En échec ». L'avertissement suit le bouton.
    lid, oid = _jete(client, conn, atelier, "code")
    par_ia = _bouton(_a_la_validation(client, lid, oid), REFAIRE_PAR_IA)
    r = client.post(par_ia["post"], json={**par_ia["corps"], "confirme": True})
    assert r.status_code == 202
    _worker_tourne(cfg)
    look = client.get(f"/api/lots/{lid}/references").json()["objets"][0]
    r = client.put(
        f"/api/lots/{lid}/objets/{oid}/reference",
        json={"proposition_id": look["propositions"][0]["id"]},
    )
    assert r.status_code == 200
    carte = _carte(client, lid, oid)
    assert carte["en_echec"] is False
    assert "Refaire · 30 crédits" in _boutons(carte)
    assert carte["ensuite"] == ENSUITE


def test_refait_par_ia_le_look_ne_propose_plus_sa_version_par_script(client, conn, cfg, atelier):
    # Un objet fait par script d'après sa version « Réglages par défaut », jeté, repart par IA. Sa version reste dans
    # ses données, mais elle ne lui sert plus : Meshy ne fabrique pas d'après elle, et le lancement la refuserait.
    lid, oid = _jete(client, conn, atelier, "code")
    version = db.inserer(
        conn,
        "propositions",
        {
            "objet_id": oid,
            "serie": 1,
            "rang": 0,
            "genre": "variante",
            "fichier": "s1-1.png",
            "legende": "Réglages par défaut",
            "params_json": "{}",
            "credits": 0,
            "simule": 0,
            "cree_le": db.maintenant(),
        },
    )
    conn.execute("UPDATE objets SET reference_id = ? WHERE id = ?", (version, oid))
    conn.commit()
    par_ia = _bouton(_a_la_validation(client, lid, oid), REFAIRE_PAR_IA)
    r = client.post(par_ia["post"], json={**par_ia["corps"], "confirme": True})
    assert r.status_code == 202

    def look() -> dict:
        return client.get(f"/api/lots/{lid}/references").json()

    # Le Look ne la propose pas, ni pendant que ses 4 images se préparent, ni après.
    assert look()["objets"][0]["propositions"] == []
    _worker_tourne(cfg)
    images = look()["objets"][0]["propositions"]
    assert [p["genre"] for p in images] == ["image"] * 4
    # Choisie quand même (un écran pas relu) : refusé, rien ne change, et rien n'est effacé.
    adresse = f"/api/lots/{lid}/objets/{oid}/reference"
    r = client.put(adresse, json={"proposition_id": version})
    assert r.status_code == 409
    assert r.json()["erreur"] == (
        "cette version date de quand il était fait par script : il est fait par IA maintenant, choisis l'une de "
        "ses images"
    )
    vue = look()
    assert (vue["objets"][0]["choix_id"], vue["choisies"], vue["peut_lancer"]) == (
        None,
        0,
        False,
    )
    assert db.une(conn, "SELECT 1 FROM propositions WHERE id = ?", (version,))
    # L'une de ses images choisie, il part.
    r = client.put(adresse, json={"proposition_id": images[0]["id"]})
    assert r.status_code == 200
    assert client.post(f"/api/lots/{lid}/lancer").status_code == 202


def test_un_objet_retire_ne_change_pas_de_facon(client, conn, cfg, atelier):
    lid, oid = _objet_recu(client, conn, cfg)
    _worker_tourne(cfg)  # sans Blender, sa finition échoue
    type_objet = db.une(conn, "SELECT type_objet FROM objets WHERE id = ?", (oid,))["type_objet"]
    ecrire_generateur(atelier.generateurs, "colonne", types=[type_objet])
    carte = _carte(client, lid, oid)
    par_script = _bouton(carte, REFAIRE_PAR_SCRIPT)
    # Le bouton est à sa place : après les reprises, avant « Retirer du projet ».
    assert _boutons(carte)[-2:] == [REFAIRE_PAR_SCRIPT, RETIRER]
    r = client.post(_bouton(carte, RETIRER)["post"], json={"confirme": True})
    assert r.status_code == 200
    assert _boutons(_carte(client, lid, oid)) == ["Remettre dans le projet"]

    # Un écran resté ouvert : le bouton d'avant le retrait est refusé, et l'objet ne bouge pas.
    r = client.post(par_script["post"], json={**par_script["corps"], "confirme": True})
    assert r.status_code == 409
    assert r.json()["erreur"] == ("objet retiré du projet : remets-le d'abord dans le projet")
    objet = db.une(conn, "SELECT voie, etape FROM objets WHERE id = ?", (oid,))
    assert (objet["voie"], objet["etape"]) == ("ia", "generation")
    assert _commandes_meshy(cfg) == 1


# --- l'histoire d'un objet -------------------------------------------------------------------------------------


def test_l_histoire_dit_la_facon_de_chaque_fabrication_et_ce_qu_elle_est_devenue(
    client, conn, atelier
):
    lid, oid, _ = _projet(client, conn, atelier, voie="code")

    def histoire() -> list[tuple]:
        o = next(x for x in lots_objets(conn, lid) if x["id"] == oid)
        return [(h["numero"], h["facon"], h["devenue"]) for h in facons.histoire(conn, o)]

    def lots_objets(conn, lid):
        from api.services import lots as lots_svc

        return lots_svc.objets_du_lot(conn, lid)

    assert histoire() == [(1, "par script", "à valider")]
    # Jetée sans motif, puis la décision défaite, puis gardée.
    decider = f"/api/lots/{lid}/objets/{oid}/decision"
    assert client.post(decider, json={"decision": "jeter"}).status_code == 200
    assert histoire() == [(1, "par script", "jetée")]
    assert client.post(decider, json={"decision": "annuler"}).status_code == 200
    assert histoire() == [(1, "par script", "à valider")]
    assert client.post(decider, json={"decision": "garder"}).status_code == 200
    assert histoire() == [(1, "par script", "gardée")]

    # Des fabrications de plus, comme les aurait laissées la suite : par Meshy simulé, en échec, puis en cours.
    conn.execute("UPDATE objets SET etape = 'finition', voie = 'ia' WHERE id = ?", (oid,))
    conn.execute(
        "INSERT INTO essais(objet_id, numero, generateur, etat, dossier, source_json, echec_json) "
        "VALUES (?, 2, 'meshy', 'echec', 'x', ?, ?)",
        (
            oid,
            json.dumps({"simule": True}),
            json.dumps({"cause": "blender_arrete", "etape": "finition"}),
        ),
    )
    conn.execute(
        "INSERT INTO essais(objet_id, numero, generateur, etat, dossier) VALUES (?, 3, 'meshy', 'finition', 'y')",
        (oid,),
    )
    assert histoire() == [
        (1, "par script", "remplacée"),
        (
            2,
            "par Meshy (simulé)",
            "en échec · Blender s'est arrêté pendant la finition",
        ),
        (3, "par Meshy", "en cours"),
    ]
