"""Fabrication : un objet lancé devient un fichier 3D fini, contrôlé et rendu, ou reste en échec. Pendant qu'elle
travaille, la carte de chaque objet dit où il en est, les crédits prévus suivent ce qui est commandé, et une
notification arrive dès qu'un objet est prêt. Un objet en échec ne repart que depuis sa carte, au prix affiché, et
un objet retiré ne bouge plus tant qu'il n'est pas remis. Un objet fait par IA en échec peut repartir par son script,
quand il en a un. Une relance automatique qui passerait le plafond Meshy attend qu'il le permette, et les nouvelles
tentatives d'un travail ne dépendent pas du réglage des relances automatiques."""

import hashlib
import re
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

from tests.acceptance.acceptance_banc import attendu, ko, phrase

THEME = "Fabrication"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."

# La carte d'un objet en échec, à l'écran Fabrication : « En échec », avec son motif (ce qui ne va pas · quoi
# faire) ; ses boutons de reprise disent leur prix.
EN_ECHEC = "En échec"
REFAIRE_GRATUIT = "Refaire · gratuit"
REFAIRE_30 = "Refaire · 30 crédits"
AUTRE_IMAGE = "Choisir une autre image · 30 crédits"
# Le motif d'un objet dont les contrôles bloquants ratent encore après les relances automatiques.
CONTROLES_RATENT = "Les contrôles ratent encore après 3 nouveaux objets · Choisir une autre image"


def _credits(atelier, lot_id: int) -> int:
    """Les crédits Meshy que l'écran Fabrication montre pour le projet."""
    return atelier.fabrication(lot_id)["tuiles"]["credits_utilises"]


def _au_look_avec(atelier, voie: str) -> tuple[int, dict]:
    """Un projet où seul le premier objet de la voie demandée reste coché ; sa liste validée, il
    attend au Look."""
    lot_id = atelier.creer_projet(BESOIN)["id"]
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    objet = next((o for o in coches if o["voie"] == voie), None)
    attendu(objet is not None, f"la liste proposée devrait avoir un objet en voie {voie!r}")
    for o in coches:
        if o["id"] != objet["id"]:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    return lot_id, objet


def _choisir_la_premiere(atelier, lot_id: int, objet: dict) -> None:
    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None)
    attendu(vue and vue["propositions"], f"« {objet['nom']} » devrait avoir des propositions")
    atelier.choisir_look(lot_id, objet["id"], vue["propositions"][0]["id"])


def _taches(atelier, lot_id: int, type_: str) -> list[dict]:
    return [t for t in atelier.fabrication(lot_id)["taches"] if t["type"] == type_]


def _resume(taches: list[dict]) -> str:
    """Les travaux comme l'écran Fabrication les liste : état, tentatives, erreur."""
    return (
        "; ".join(
            f"{t['type']} {t['etat']} en {t['tentatives']} tentative(s)"
            + (f" ({t['erreur']})" if t["erreur"] else "")
            for t in taches
        )
        or "aucun travail"
    )


def _ligne(atelier, lot_id: int, objet: dict) -> dict:
    """La ligne de l'objet à l'écran Fabrication."""
    return next(o for o in atelier.fabrication(lot_id)["objets"] if o["id"] == objet["id"])


def _boutons(ligne: dict) -> list[str]:
    """Les boutons de la carte d'un objet à l'écran Fabrication, tels qu'ils s'affichent
    (« Refaire · gratuit »…)."""
    return [str(a.get("texte")) for a in ligne.get("actions") or []]


def _pret_a_garder(atelier, lot_id: int, objet: dict) -> None:
    """À la Validation : à valider, verdict « Prêt à garder », 5 vues, une planche et le modèle."""
    o = next((x for x in atelier.validation(lot_id)["objets"] if x["id"] == objet["id"]), None)
    attendu(o is not None, f"« {objet['nom']} » devrait être à la Validation")
    attendu(
        o["etat"] == "a_valider",
        f"« {objet['nom']} » devrait être à valider, il est « {o['etat']} »",
    )
    verdict = o["verdict"] or {}
    defauts = [r["texte"] for r in verdict.get("raisons", []) if not r["ok"]]
    attendu(
        verdict.get("etat") == "ok",
        f"le verdict de « {objet['nom']} » devrait être « Prêt à garder » (ok), il est "
        f"{verdict.get('etat')!r} : {defauts}",
    )
    attendu(
        len(o["vues"]) == 5 and o["planche"] and o["modele"],
        f"« {objet['nom']} » devrait montrer 5 vues, une planche et son modèle 3D : "
        f"{len(o['vues'])} vue(s), planche {o['planche']!r}, modèle {o['modele']!r}",
    )


@phrase(
    "F-01",
    "Un objet fait par IA, une fois lancé, passe par Meshy puis par Blender (import, finition, "
    "rendus) et arrive à la Validation prêt à garder, pour 30 crédits de plus.",
)
def test_un_objet_ia_lance_arrive_pret_a_garder(atelier):
    lot_id, objet = _au_look_avec(atelier, "ia")
    _choisir_la_premiere(atelier, lot_id, objet)
    avant = _credits(atelier, lot_id)

    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}")
    meshy = [t for t in _taches(atelier, lot_id, "generer_ia") if t["file"] == "meshy"]
    blender = [t for t in _taches(atelier, lot_id, "finir_ia") if t["file"] == "blender"]
    attendu(
        len(meshy) == 1 and meshy[0]["etat"] == "terminee",
        f"« {objet['nom']} » devrait passer une fois par Meshy, avec succès : {_resume(meshy)}",
    )
    attendu(
        len(blender) == 1
        and blender[0]["etat"] == "terminee"
        and blender[0]["id"] > meshy[0]["id"],
        f"« {objet['nom']} » devrait passer par Blender après Meshy, avec succès : "
        f"{_resume(blender)}",
    )
    commandes = [
        a["commande"]
        for a in atelier.appels("blender")
        if a["commande"] in ("importer", "finir", "rendre")
    ]
    attendu(
        commandes == ["importer", "finir", "rendre"],
        f"Blender devrait importer, finir puis rendre « {objet['nom']} », il a reçu : {commandes}",
    )
    _pret_a_garder(atelier, lot_id, objet)
    apres = _credits(atelier, lot_id)
    attendu(
        apres - avant == 30,
        f"la fabrication de « {objet['nom']} » devrait coûter 30 crédits : "
        f"{avant} avant, {apres} après",
    )


@phrase(
    "F-02",
    "Un objet fait par script, une fois lancé, est fabriqué par Blender sans crédit et arrive à la "
    "Validation prêt à garder.",
)
def test_un_objet_par_script_lance_arrive_pret_a_garder(atelier):
    lot_id, objet = _au_look_avec(atelier, "code")
    _choisir_la_premiere(atelier, lot_id, objet)

    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}")
    blender = [t for t in _taches(atelier, lot_id, "fabriquer_code") if t["file"] == "blender"]
    attendu(
        len(blender) == 1 and blender[0]["etat"] == "terminee",
        f"« {objet['nom']} » devrait être fabriqué une fois par Blender, avec succès : "
        f"{_resume(blender)}",
    )
    attendu(
        atelier.appels("blender", "generer"),
        f"Blender devrait avoir fabriqué « {objet['nom']} » par son script "
        "(aucun appel « generer »)",
    )
    meshy = [t for t in atelier.fabrication(lot_id)["taches"] if t["file"] == "meshy"]
    attendu(
        not meshy,
        f"rien ne devrait être demandé à Meshy pour un objet fait par script : {_resume(meshy)}",
    )
    _pret_a_garder(atelier, lot_id, objet)
    credits = _credits(atelier, lot_id)
    attendu(credits == 0, f"un objet fait par script ne coûte rien : {credits} crédit(s)")


@phrase(
    "F-03",
    "Quand un contrôle bloquant échoue sur un objet fait par IA, l'app en commande un nouveau à "
    "Meshy (30 crédits) ; s'il passe les contrôles, il arrive à la Validation prêt à garder.",
    statut="validated",
)
def test_un_controle_bloquant_en_echec_recommande_un_objet_a_meshy(atelier):
    # Une seule réponse en erreur : le 1er objet reçu échoue aux contrôles, le suivant les passe.
    atelier.programmer(
        "gltf_validator", "valider", erreurs=["Accessor element out of range (erreur programmée)"]
    )
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]

    commandes = atelier.appels("meshy", "image_vers_3d")
    attendu(
        len(commandes) == 2,
        f"après l'échec des contrôles, Meshy devrait avoir reçu une 2e demande d'objet 3D pour "
        f"« {objet['nom']} » : {len(commandes)} demande(s) en tout",
    )
    generations = sorted(_taches(atelier, lot_id, "generer_ia"), key=lambda t: t["id"])
    finitions = sorted(_taches(atelier, lot_id, "finir_ia"), key=lambda t: t["id"])
    attendu(
        len(generations) == 2 and len(finitions) == 2 and generations[1]["id"] > finitions[0]["id"],
        f"la 2e commande à Meshy devrait suivre la finition du 1er objet : "
        f"{_resume(generations + finitions)}",
    )
    controles = atelier.appels("gltf_validator", "valider")
    premier = [a for a in controles if a.get("chemin") == controles[0].get("chemin")]
    attendu(
        len(premier) == 1 and finitions[0]["tentatives"] == 1,
        f"les contrôles ne devraient passer qu'une fois sur le 1er objet reçu : {len(premier)} "
        f"passage(s), finition du 1er objet : {_resume(finitions[:1])}",
    )
    essai = _ligne(atelier, lot_id, objet)["essai"] or {}
    attendu(
        essai.get("numero") == 2 and essai.get("etat") == "pret",
        f"la fabrication n° 2 de « {objet['nom']} » devrait être prête : {essai!r}",
    )
    _pret_a_garder(atelier, lot_id, objet)
    credits = _credits(atelier, lot_id)
    attendu(
        credits == 12 + 30 + 30,
        f"4 images (12 crédits) puis 2 objets 3D (30 chacun) : 72 crédits attendus, "
        f"l'écran Fabrication en compte {credits}",
    )


@phrase(
    "F-04",
    "Après une panne de Blender à la finition d'un objet fait par IA, « Refaire » reprend l'objet "
    "déjà reçu de Meshy : la fabrication n° 2 arrive à la Validation prête à garder, sans crédit de plus.",
    statut="validated",
)
def test_refaire_apres_une_panne_de_finition_reprend_l_objet_recu(atelier):
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]

    finition = _taches(atelier, lot_id, "finir_ia")
    attendu(
        len(finition) == 1 and finition[0]["etat"] == "echouee" and finition[0]["tentatives"] == 1,
        f"la finition de « {objet['nom']} » devrait échouer dès la 1re tentative : "
        f"{_resume(finition)}",
    )
    ligne = _ligne(atelier, lot_id, objet)
    attendu(
        ligne["statut"] == EN_ECHEC,
        f"l'écran Fabrication devrait dire « {EN_ECHEC} » pour « {objet['nom']} », "
        f"il dit « {ligne['statut']} »",
    )
    attendu(
        REFAIRE_GRATUIT in _boutons(ligne) and ligne["essai"],
        f"l'écran Fabrication devrait proposer « {REFAIRE_GRATUIT} » pour « {objet['nom']} » : "
        f"boutons {_boutons(ligne)}, essai {ligne['essai']!r}",
    )
    avant = _credits(atelier, lot_id)

    # « Refaire · gratuit » de l'écran Fabrication : la fabrication n° 2.
    atelier.appeler("POST", f"/lots/{lot_id}/fabriquer", 202, json={"objet_id": objet["id"]})
    atelier.travailler()
    commandes = atelier.appels("meshy", "image_vers_3d")
    attendu(
        len(commandes) == 1,
        f"« Refaire » devrait reprendre l'objet déjà reçu : Meshy devrait n'avoir reçu qu'une "
        f"demande d'objet 3D pour « {objet['nom']} », il en a reçu {len(commandes)}",
    )
    apres = _credits(atelier, lot_id)
    attendu(
        apres == avant == 42,
        f"« Refaire » ne devrait dépenser aucun crédit : {avant} avant, {apres} après "
        "(42 attendus : 4 images et 1 objet 3D)",
    )
    livre = [a["empreinte"] for a in atelier.appels("meshy", "telecharger")]
    importes = [a["empreinte"] for a in atelier.appels("blender", "importer")]
    attendu(
        len(livre) == 1 and len(importes) == 2 and all(e == livre[0] for e in importes),
        f"Blender devrait importer 2 fois l'objet reçu de Meshy (même contenu) : "
        f"{len(livre)} objet(s) livré(s), {len(importes)} import(s), "
        f"{sum(e == (livre or [None])[0] for e in importes)} de même contenu que l'objet reçu",
    )
    essai = _ligne(atelier, lot_id, objet)["essai"] or {}
    attendu(
        essai.get("numero") == 2 and essai.get("etat") == "pret",
        f"la fabrication n° 2 de « {objet['nom']} » devrait être prête : {essai!r}",
    )
    _pret_a_garder(atelier, lot_id, objet)
    valide = next(o for o in atelier.validation(lot_id)["objets"] if o["id"] == objet["id"])
    source = valide["source"] or ""
    attendu(
        "Fabrication n° 2" in source,
        f"la Validation devrait présenter « {objet['nom']} » en « Fabrication n° 2 », elle dit "
        f"« {source} »",
    )


@phrase(
    "F-05",
    "Si les contrôles bloquants échouent encore après 3 nouveaux objets commandés à Meshy, l'app "
    "s'arrête : l'objet est « En échec » à la Fabrication avec « Les contrôles ratent encore après 3 "
    "nouveaux objets · Choisir une autre image ».",
    statut="validated",
)
def test_apres_3_relances_automatiques_l_objet_reste_en_echec(atelier):
    # Plus de réponses en erreur que de passages possibles : c'est l'app qui s'arrête, pas la
    # doublure.
    for _ in range(10):
        atelier.programmer(
            "gltf_validator",
            "valider",
            erreurs=["Accessor element out of range (erreur programmée)"],
        )
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]

    commandes = atelier.appels("meshy", "image_vers_3d")
    attendu(
        len(commandes) == 4,
        f"Meshy devrait avoir reçu 4 demandes d'objet 3D pour « {objet['nom']} » (la 1re, puis 3 "
        f"relances, pas de 5e) : {len(commandes)} demande(s)",
    )
    ligne = _ligne(atelier, lot_id, objet)
    essai = ligne["essai"] or {}
    attendu(
        essai.get("numero") == 4 and essai.get("etat") == "echec",
        f"la fabrication n° 4 de « {objet['nom']} » devrait être la dernière, en échec : {essai!r}",
    )
    attendu(
        ligne["statut"] == EN_ECHEC and ligne.get("detail") == CONTROLES_RATENT,
        f"l'écran Fabrication devrait dire « {EN_ECHEC} » pour « {objet['nom']} », avec "
        f"« {CONTROLES_RATENT} » : il dit « {ligne['statut']} », « {ligne.get('detail')} »",
    )
    credits = _credits(atelier, lot_id)
    attendu(
        credits == 12 + 4 * 30,
        f"4 images (12 crédits) puis 4 objets 3D (30 chacun) : 132 crédits attendus, "
        f"l'écran Fabrication en compte {credits}",
    )
    a_valider = atelier.validation(lot_id)["resume"]["a_valider"]
    attendu(a_valider == 0, f"rien ne devrait être à valider, la Validation en compte {a_valider}")


@phrase(
    "F-06",
    "Après une panne de Blender, choisir une autre image puis relancer commande un nouvel objet à "
    "Meshy (30 crédits) : l'objet reçu pour l'ancienne image n'est pas repris.",
    statut="validated",
)
def test_choisir_une_autre_image_apres_une_panne_recommande_a_meshy(atelier):
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    ligne = _ligne(atelier, lot_id, objet)
    attendu(
        AUTRE_IMAGE in _boutons(ligne),
        f"l'écran Fabrication devrait proposer « {AUTRE_IMAGE} » pour « {objet['nom']} » "
        f"après la panne : {ligne['statut']}, boutons {_boutons(ligne)}",
    )
    avant = _credits(atelier, lot_id)

    # « Choisir une autre image · 30 crédits » de l'écran Fabrication : l'objet revient au Look.
    atelier.appeler("POST", f"/lots/{lot_id}/objets/{objet['id']}/rouvrir", 200)
    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None)
    attendu(vue is not None, f"« {objet['nom']} » devrait être revenu au Look")
    ancienne = next((p for p in vue["propositions"] if p["id"] == vue["choix_id"]), None)
    nouvelle = next((p for p in vue["propositions"] if p["id"] != vue["choix_id"]), None)
    attendu(
        ancienne and nouvelle,
        f"le Look devrait montrer l'image choisie de « {objet['nom']} » et une autre",
    )
    r = atelier.choisir_look(lot_id, objet["id"], nouvelle["id"])
    attendu(r.code == 200, f"choisir une autre image devrait être accepté : {r!r}")
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se relancer : {r!r}")

    commandes = atelier.appels("meshy", "image_vers_3d")
    attendu(
        len(commandes) == 2,
        f"la nouvelle image de « {objet['nom']} » devrait partir à Meshy : {len(commandes)} "
        "demande(s) d'objet 3D en tout",
    )
    images = {
        p["id"]: hashlib.sha256(atelier.client.get(p["url"]).content).hexdigest()
        for p in (ancienne, nouvelle)
    }
    attendu(
        commandes[1]["empreinte"] == images[nouvelle["id"]] != images[ancienne["id"]],
        f"la 2e demande à Meshy devrait porter l'image nouvellement choisie de « {objet['nom']} »",
    )
    importes = [a["empreinte"] for a in atelier.appels("blender", "importer")]
    attendu(
        len(importes) == 2 and importes[1] != importes[0],
        f"Blender devrait importer le nouvel objet, pas celui reçu pour l'ancienne image : "
        f"{len(importes)} import(s), {len(set(importes))} contenu(s) différent(s)",
    )
    apres = _credits(atelier, lot_id)
    attendu(
        apres - avant == 30,
        f"le nouvel objet de « {objet['nom']} » devrait coûter 30 crédits : "
        f"{avant} avant, {apres} après",
    )
    etat = next(o["etat"] for o in atelier.validation(lot_id)["objets"] if o["id"] == objet["id"])
    attendu(
        etat == "a_valider",
        f"« {objet['nom']} » devrait arriver à la Validation, il est « {etat} »",
    )


# Le message exact du lanceur de Blender (pipeline/blender.py) quand Blender dépasse son délai :
# l'app ne reconnaît un délai dépassé qu'à ce message ; la doublure le rend comme motif d'échec de
# « finir ».
DELAI_DEPASSE = "Blender ne finit pas « finir » (délai dépassé : 900 s)"


@phrase(
    "F-07",
    "Quand Blender dépasse son délai à la finition d'un objet fait par IA, à chaque tentative, "
    "« Refaire » reprend ensuite l'objet déjà reçu de Meshy, sans crédit de plus.",
    statut="validated",
)
def test_refaire_apres_des_delais_depasses_reprend_l_objet_recu(atelier):
    # Un délai dépassé par tentative de la finition (1 + 3 reprises de la file), pas plus : l'essai
    # repris par « Refaire » trouve Blender en état de finir.
    for _ in range(4):
        atelier.programmer("blender", "finir", erreur=DELAI_DEPASSE)
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]

    finition = _taches(atelier, lot_id, "finir_ia")
    attendu(
        len(finition) == 1
        and finition[0]["etat"] == "echouee"
        and finition[0]["tentatives"] == 4
        and "délai dépassé" in (finition[0]["erreur"] or ""),
        f"la finition de « {objet['nom']} » devrait échouer après 4 tentatives, sur un délai "
        f"dépassé : {_resume(finition)}",
    )
    ligne = _ligne(atelier, lot_id, objet)
    attendu(
        REFAIRE_GRATUIT in _boutons(ligne) and ligne["essai"],
        f"l'écran Fabrication devrait proposer « {REFAIRE_GRATUIT} » pour « {objet['nom']} » : "
        f"boutons {_boutons(ligne)}, essai {ligne['essai']!r}",
    )
    avant = _credits(atelier, lot_id)

    # « Refaire · gratuit » de l'écran Fabrication.
    atelier.appeler("POST", f"/lots/{lot_id}/fabriquer", 202, json={"objet_id": objet["id"]})
    atelier.travailler()
    commandes = atelier.appels("meshy", "image_vers_3d")
    attendu(
        len(commandes) == 1,
        f"« Refaire » devrait reprendre l'objet déjà reçu : Meshy devrait n'avoir reçu qu'une "
        f"demande d'objet 3D pour « {objet['nom']} », il en a reçu {len(commandes)}",
    )
    apres = _credits(atelier, lot_id)
    attendu(
        apres == avant == 42,
        f"« Refaire » ne devrait dépenser aucun crédit : {avant} avant, {apres} après "
        "(42 attendus : 4 images et 1 objet 3D)",
    )
    livre = [a["empreinte"] for a in atelier.appels("meshy", "telecharger")]
    importes = [a["empreinte"] for a in atelier.appels("blender", "importer")]
    attendu(
        len(livre) == 1 and len(importes) == 2 and all(e == livre[0] for e in importes),
        f"Blender devrait importer de nouveau l'objet reçu de Meshy (même contenu) : "
        f"{len(livre)} objet(s) livré(s), {len(importes)} import(s), "
        f"{sum(e == (livre or [None])[0] for e in importes)} de même contenu que l'objet reçu",
    )
    essai = _ligne(atelier, lot_id, objet)["essai"] or {}
    attendu(
        essai.get("numero") == 2 and essai.get("etat") == "pret",
        f"la fabrication n° 2 de « {objet['nom']} » devrait être prête : {essai!r}",
    )
    _pret_a_garder(atelier, lot_id, objet)


@phrase(
    "F-08",
    "Les 3 relances automatiques se comptent depuis le dernier lancement à la main : après une "
    "panne de Blender et « Refaire », des contrôles qui ratent encore font commander 3 nouveaux "
    "objets à Meshy avant l'arrêt.",
    statut="validated",
)
def test_les_relances_automatiques_se_comptent_depuis_le_dernier_lancement(atelier):
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    # La fabrication n° 1 s'arrête à la finition, avant les contrôles ; la fabrication reprise et
    # toutes les suivantes ratent les contrôles. Plus de réponses en erreur que de passages
    # possibles : c'est l'app qui s'arrête, pas la doublure.
    for _ in range(10):
        atelier.programmer(
            "gltf_validator",
            "valider",
            erreurs=["Accessor element out of range (erreur programmée)"],
        )
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    ligne = _ligne(atelier, lot_id, objet)
    attendu(
        ligne["statut"] == EN_ECHEC and REFAIRE_GRATUIT in _boutons(ligne),
        f"après la panne, l'écran Fabrication devrait dire « {EN_ECHEC} » et proposer « {REFAIRE_GRATUIT} » "
        f"pour « {objet['nom']} » : « {ligne['statut']} », boutons {_boutons(ligne)}",
    )

    # « Refaire · gratuit » de l'écran Fabrication : un lancement à la main.
    atelier.appeler("POST", f"/lots/{lot_id}/fabriquer", 202, json={"objet_id": objet["id"]})
    atelier.travailler()
    commandes = atelier.appels("meshy", "image_vers_3d")
    attendu(
        len(commandes) == 4,
        f"après « Refaire », 3 nouveaux objets devraient être commandés à Meshy avant l'arrêt : "
        f"4 demandes d'objet 3D attendues en tout (1 d'origine, 3 relances), "
        f"{len(commandes)} reçue(s)",
    )
    ligne = _ligne(atelier, lot_id, objet)
    essai = ligne["essai"] or {}
    attendu(
        essai.get("numero") == 5 and essai.get("etat") == "echec",
        f"la fabrication n° 5 de « {objet['nom']} » devrait être la dernière, en échec : {essai!r}",
    )
    attendu(
        ligne.get("detail") == CONTROLES_RATENT,
        f"l'échec de « {objet['nom']} » devrait dire « {CONTROLES_RATENT} », il dit : "
        f"« {ligne.get('detail')} »",
    )
    credits = _credits(atelier, lot_id)
    attendu(
        credits == 12 + 4 * 30,
        f"4 images (12 crédits) puis 4 objets 3D (30 chacun) : 132 crédits attendus, "
        f"l'écran Fabrication en compte {credits}",
    )
    a_valider = atelier.validation(lot_id)["resume"]["a_valider"]
    attendu(a_valider == 0, f"rien ne devrait être à valider, la Validation en compte {a_valider}")


# --- un objet en échec : ce que dit sa carte, ses boutons, sa notification ------------------------

UN_ECHEC = "1 objet a échoué : il t'attend"
BLENDER_INTROUVABLE = "Blender est introuvable · Régler Blender"
TROP_LONG = "Blender a mis trop de temps, 4 fois de suite · Refaire"
ABIME = "Le fichier reçu de Meshy est abîmé · Refaire"
VERIFICATEUR_INTROUVABLE = "Le vérificateur de fichiers est introuvable · Le régler"
RETIRER = "Retirer du projet"
REMETTRE = "Remettre dans le projet"
RETIRE = "Retiré"
VALIDATION = "Étape 4 sur 6 · Validation"
NOM = "Port de pêche"
# Les étapes de la fabrication, telles que l'écran les nomme : aucune ne s'écrit deux fois sur une carte.
MESHY, SCRIPT, IMPORT, FINITION, CONTROLES, RENDUS = "Meshy", "Script", "Import", "Finition", "Contrôles", "Rendus"
ETAPES = (MESHY, SCRIPT, IMPORT, FINITION, CONTROLES, RENDUS)
# Ce qui trahit le message brut d'un outil sur une carte : les mots anglais de celui de Blender sur un fichier
# abîmé, et un nom d'erreur (« RuntimeError », « EchecBlender » : des mots collés, à majuscules).
ANGLAIS = re.compile(r"\b(?:Error|Bad|size|doesn't|match)\b|\b[A-ZÉ][a-zé]+[A-Z]\w*")


def _carte(atelier, lot_id: int, objet: dict) -> dict:
    """La carte de l'objet à l'écran Fabrication ; KO si l'écran ne la montre pas."""
    ligne = next((o for o in atelier.fabrication(lot_id)["objets"] if o["id"] == objet["id"]), None)
    attendu(ligne is not None, f"l'écran Fabrication devrait montrer « {objet['nom']} »")
    return ligne


def _dit(ligne: dict) -> str:
    """Ce que dit une carte : son état, puis son motif."""
    return f"« {ligne.get('statut')} », « {ligne.get('detail')} »"


def _bouton(ligne: dict, texte: str) -> dict | None:
    """Le bouton de la carte qui porte ce texte, ou None."""
    return next((a for a in ligne.get("actions") or [] if a.get("texte") == texte), None)


def _poster(atelier, bouton: dict, **corps):
    """Un clic sur un bouton de carte qui poste à l'API (« post » : /api/…) ; `corps`, la réponse à la question
    qu'il pose (confirme=True)."""
    return atelier.appeler("POST", str(bouton.get("post")).removeprefix("/api"), json=corps or None)


def _regler_outil(atelier, outil: str, chemin: str) -> None:
    """Réglages · Outils sur ta machine : le chemin d'un outil (« blender », « gltf_validator ») changé et
    enregistré, les autres réglages tels quels."""
    reglages = atelier.lire("/reglages")
    reglages["outils"][outil]["chemin"] = chemin
    atelier.appeler("PUT", "/reglages", 200, json=reglages)
    lu = atelier.lire("/reglages")["outils"][outil]["chemin"]
    attendu(lu == chemin, f"Réglages devrait garder le chemin de {outil} « {chemin} » : « {lu} »")


def _ia_au_look(atelier) -> tuple[int, dict]:
    """Un projet d'un objet fait par IA, sa première image choisie : prêt à lancer."""
    lot_id, objet = _au_look_avec(atelier, "ia")
    _choisir_la_premiere(atelier, lot_id, objet)
    return lot_id, objet


def _lancer_sans(atelier, lot_id: int, outil: str) -> None:
    """« Lancer la fabrication », puis l'outil réglé sur un fichier qui n'existe pas, avant que le travail de fond
    ne fabrique."""
    atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)
    _regler_outil(atelier, outil, str(atelier.dossier / "introuvable" / outil))
    atelier.travailler()


def _solde(atelier) -> int | None:
    """Les crédits Meshy restants, tels que Réglages les montre (le solde de Meshy simulé)."""
    return ((atelier.lire("/reglages").get("etat") or {}).get("meshy_solde") or {}).get("restants")


def _renommer(atelier, lot_id: int) -> None:
    """Le projet prend le nom « Port de pêche » (le crayon de son en-tête)."""
    r = atelier.appeler("PATCH", f"/lots/{lot_id}", json={"nom": NOM})
    attendu(
        r.code == 200 and isinstance(r.corps, dict) and r.corps.get("nom") == NOM,
        f"le projet {lot_id} devrait s'appeler « {NOM} » : {r!r}",
    )


def _notifications(atelier, titre: str) -> list[dict]:
    return [n for n in atelier.lire("/notifications")["notifications"] if n["titre"] == titre]


def _titres(atelier) -> list[str]:
    """Les titres des dernières notifications : ce qui est arrivé à la place."""
    return [n["titre"] for n in atelier.lire("/notifications")["notifications"][:5]]


@phrase(
    "F-09",
    "Quand Blender est introuvable à la finition d'un objet, la Fabrication commence par « 1 objet a échoué : il "
    "t'attend » ; la carte de l'objet dit « En échec » avec « Blender est introuvable · Régler Blender », la "
    "tuile « En échec » compte 1, l'en-tête du projet dit « 1 en échec », et rien ne compte l'objet « en cours ».",
    statut="validated",
)
def test_blender_introuvable_a_la_finition_met_l_objet_en_echec(atelier):
    lot_id, objet = _ia_au_look(atelier)
    _lancer_sans(atelier, lot_id, "blender")
    lances = [a["commande"] for a in atelier.appels("blender") if a["commande"] != "--version"]
    attendu(
        not lances,
        f"Blender réglé sur un fichier qui n'existe pas ne devrait pas avoir été lancé : il a reçu {lances}",
    )

    ligne = _carte(atelier, lot_id, objet)
    attendu(
        ligne["statut"] == EN_ECHEC and ligne.get("detail") == BLENDER_INTROUVABLE,
        f"Blender introuvable, la carte de « {objet['nom']} » devrait dire « {EN_ECHEC} » avec "
        f"« {BLENDER_INTROUVABLE} » : elle dit {_dit(ligne)}",
    )
    vue = atelier.fabrication(lot_id)
    annonce = vue.get("annonce") or {}
    attendu(
        annonce.get("texte") == UN_ECHEC,
        f"l'écran Fabrication devrait commencer par « {UN_ECHEC} » : annonce {vue.get('annonce')!r}",
    )
    tuiles = vue["tuiles"]
    attendu(
        tuiles.get("en_echec") == 1 and tuiles.get("en_cours") == 0,
        f"la tuile « En échec » devrait compter 1 et la tuile « En cours » 0 : en échec "
        f"{tuiles.get('en_echec')!r}, en cours {tuiles.get('en_cours')!r}",
    )
    ligne_etat = atelier.projet(lot_id, "generation")["ligne_etat"]
    morceaux = [m.strip() for m in ligne_etat.split("·")]
    en_cours = [m for m in morceaux if re.fullmatch(r"[1-9]\d* en cours", m)]
    attendu(
        "1 en échec" in morceaux and not en_cours,
        f"l'en-tête du projet devrait dire « 1 en échec », sans compter l'objet en cours : il dit "
        f"« {ligne_etat} »",
    )
    # À la Validation aussi : l'objet y compte « en échec », pas « en fabrication ».
    validation = atelier.validation(lot_id)
    la_bas = next((o for o in validation["objets"] if o["id"] == objet["id"]), None) or {}
    compte = str(validation["resume"].get("texte"))
    attendu(
        la_bas.get("etat") == "en_echec" and "1 en échec" in compte and "en fabrication" not in compte,
        f"à la Validation, « {objet['nom']} » devrait compter « en échec », pas « en fabrication » : il y est "
        f"{la_bas.get('etat')!r}, et le compte dit « {compte} »",
    )


@phrase(
    "F-10",
    "Quand Blender dépasse son délai à chaque tentative de la finition, l'objet finit « En échec » avec « Blender "
    "a mis trop de temps, 4 fois de suite · Refaire » : il ne reste pas à « Finition ».",
    statut="validated",
)
def test_des_delais_depasses_a_chaque_tentative_mettent_l_objet_en_echec(atelier):
    # Un délai dépassé par tentative de la finition (1 + 3 reprises de la file), comme F-07.
    for _ in range(4):
        atelier.programmer("blender", "finir", erreur=DELAI_DEPASSE)
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]

    finir = atelier.appels("blender", "finir")
    attendu(
        len(finir) == 4,
        f"Blender devrait avoir dépassé son délai aux 4 tentatives de finir « {objet['nom']} » : "
        f"{len(finir)} tentative(s)",
    )
    ligne = _carte(atelier, lot_id, objet)
    attendu(
        ligne["statut"] == EN_ECHEC and ligne.get("detail") == TROP_LONG,
        f"« {objet['nom']} » devrait finir « {EN_ECHEC} » avec « {TROP_LONG} » : sa carte dit {_dit(ligne)}",
    )


@phrase(
    "F-11",
    "Quand le fichier reçu de Meshy ne s'ouvre pas dans Blender, l'objet finit « En échec » avec « Le fichier "
    "reçu de Meshy est abîmé · Refaire », sans mot anglais, nom d'erreur ni étape écrite deux fois ; « Refaire · "
    "30 crédits » commande un nouvel objet à Meshy au lieu de reprendre le fichier abîmé.",
    statut="validated",
)
def test_un_fichier_recu_abime_se_refait_avec_un_nouvel_objet(atelier):
    # Le fichier reçu de Meshy est tronqué pour de bon sur le disque, comme un téléchargement coupé : Blender ne
    # l'ouvre pas, ni cette fois ni les suivantes.
    atelier.programmer("blender", "importer", tronque=True)
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    ouverts = atelier.appels("blender", "importer")
    attendu(ouverts, f"Blender devrait avoir essayé d'ouvrir le fichier reçu pour « {objet['nom']} »")
    abime, pese, annonce = ouverts[0]["empreinte"], ouverts[0].get("taille"), ouverts[0].get("annonce")
    attendu(
        pese is not None and annonce is not None and pese < annonce,
        f"le fichier reçu pour « {objet['nom']} » devrait être tronqué pour de bon sur le disque (moins d'octets "
        f"que son en-tête n'en annonce) : il pèse {pese!r} octets, son en-tête en annonce {annonce!r}",
    )

    ligne = _carte(atelier, lot_id, objet)
    attendu(
        ligne["statut"] == EN_ECHEC and ligne.get("detail") == ABIME,
        f"« {objet['nom']} » devrait finir « {EN_ECHEC} » avec « {ABIME} » : sa carte dit {_dit(ligne)}",
    )
    textes = [str(ligne.get("statut")), str(ligne.get("detail")), *_boutons(ligne)]
    anglais = sorted({m.group(0) for t in textes for m in ANGLAIS.finditer(t)})
    attendu(
        not anglais,
        f"la carte de « {objet['nom']} » ne devrait dire ni mot anglais ni nom d'erreur : {anglais} dans {textes}",
    )
    tout = " ".join(textes).casefold()
    doubles = [e for e in ETAPES if tout.count(e.casefold()) > 1]
    attendu(
        not doubles,
        f"la carte de « {objet['nom']} » ne devrait écrire aucune étape deux fois : {doubles} dans {textes}",
    )
    attendu(
        REFAIRE_30 in _boutons(ligne),
        f"la carte de « {objet['nom']} » devrait proposer « {REFAIRE_30} » : boutons {_boutons(ligne)}",
    )
    avant = _credits(atelier, lot_id)
    deja = len(atelier.appels("meshy", "image_vers_3d"))

    # « Refaire · 30 crédits » de l'écran Fabrication.
    atelier.appeler("POST", f"/lots/{lot_id}/fabriquer", 202, json={"objet_id": objet["id"]})
    atelier.travailler()
    commandes = atelier.appels("meshy", "image_vers_3d")
    attendu(
        len(commandes) == deja + 1,
        f"« {REFAIRE_30} » devrait commander un nouvel objet à Meshy pour « {objet['nom']} » : "
        f"{deja} demande(s) d'objet 3D avant, {len(commandes)} après",
    )
    repris = [a for a in atelier.appels("blender", "importer")[len(ouverts) :] if a["empreinte"] == abime]
    attendu(
        not repris,
        f"« {REFAIRE_30} » ne devrait pas reprendre le fichier abîmé de « {objet['nom']} » : Blender l'a "
        f"rouvert {len(repris)} fois",
    )
    apres = _credits(atelier, lot_id)
    attendu(
        apres - avant == 30,
        f"le nouvel objet de « {objet['nom']} » devrait coûter 30 crédits : {avant} avant, {apres} après",
    )


@phrase(
    "F-12",
    "Après une panne de Blender à la finition d'un objet fait par IA, sa carte propose « Refaire · gratuit » et "
    "« Choisir une autre image · 30 crédits » ; l'objet refait, le travail échoué de sa fabrication n° 1 n'a plus "
    "« Relancer », et l'app refuse de le relancer.",
    statut="validated",
)
def test_la_tache_d_une_fabrication_remplacee_ne_se_relance_plus(atelier):
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]

    ligne = _carte(atelier, lot_id, objet)
    boutons = _boutons(ligne)
    attendu(
        REFAIRE_GRATUIT in boutons and AUTRE_IMAGE in boutons,
        f"après la panne, la carte de « {objet['nom']} » devrait proposer « {REFAIRE_GRATUIT} » et "
        f"« {AUTRE_IMAGE} » : elle propose {boutons}",
    )
    echouees = [t for t in _taches(atelier, lot_id, "finir_ia") if t["etat"] == "echouee"]
    attendu(
        len(echouees) == 1 and (ligne["essai"] or {}).get("numero") == 1,
        f"la finition de la fabrication n° 1 de « {objet['nom']} » devrait avoir échoué : "
        f"{_resume(_taches(atelier, lot_id, 'finir_ia'))}, essai {ligne['essai']!r}",
    )
    tache = echouees[0]["id"]

    # « Refaire · gratuit » de l'écran Fabrication : la fabrication n° 2.
    atelier.appeler("POST", f"/lots/{lot_id}/fabriquer", 202, json={"objet_id": objet["id"]})
    atelier.travailler()
    essai = _carte(atelier, lot_id, objet)["essai"] or {}
    attendu(
        essai.get("numero") == 2 and essai.get("etat") == "pret",
        f"refait, « {objet['nom']} » devrait avoir sa fabrication n° 2 prête : {essai!r}",
    )
    listes = {
        "l'écran Fabrication": atelier.fabrication(lot_id)["taches"],
        "Réglages · Travaux récents": atelier.lire("/worker/taches")["taches"],
    }
    relancent = [
        ecran for ecran, ts in listes.items() if any(t["id"] == tache and t.get("peut_relancer") for t in ts)
    ]
    attendu(
        not relancent,
        f"le travail échoué de la fabrication n° 1 (n° {tache}) ne devrait plus proposer « Relancer » : "
        f"{relancent} le proposent",
    )
    r = atelier.appeler("POST", f"/taches/{tache}/relancer")
    attendu(
        r.code == 409,
        f"l'app devrait refuser de relancer le travail échoué de la fabrication n° 1 (409) : {r!r}",
    )
    etat = atelier.lire(f"/taches/{tache}")["etat"]
    attendu(etat == "echouee", f"refusé, le travail n° {tache} devrait rester échoué : il est « {etat} »")


@phrase(
    "F-13",
    "L'échec d'un objet envoie une notification « <objet> (Port de pêche) a échoué » dont le texte est son "
    "motif ; quand Blender est introuvable, son lien ouvre Réglages ; quand le fichier reçu est abîmé, il ouvre "
    "la Fabrication du projet sur cet objet.",
    statut="validated",
)
def test_l_echec_d_un_objet_envoie_une_notification(atelier):
    lot_id, objet = _ia_au_look(atelier)
    _renommer(atelier, lot_id)
    titre = f"{objet['nom']} ({NOM}) a échoué"

    # Blender introuvable à la finition.
    _lancer_sans(atelier, lot_id, "blender")
    recues = _notifications(atelier, titre)
    attendu(
        len(recues) == 1,
        f"Blender introuvable, l'échec de « {objet['nom']} » devrait envoyer une notification « {titre} » : "
        f"{len(recues)} reçue(s), les dernières sont {_titres(atelier)}",
    )
    note = recues[0]
    motif = _carte(atelier, lot_id, objet).get("detail")
    attendu(
        note["texte"] == motif == BLENDER_INTROUVABLE,
        f"la notification devrait dire le motif de « {objet['nom']} », « {BLENDER_INTROUVABLE} » : elle dit "
        f"{note['texte']!r}, la carte {motif!r}",
    )
    lien = urlsplit(note.get("lien") or "")
    attendu(
        lien.path == "/reglages",
        f"Blender introuvable, la notification devrait ouvrir Réglages (/reglages) : lien {note.get('lien')!r}",
    )

    # Blender réglé, « Refaire » : le fichier reçu de Meshy ne s'ouvre pas, il est abîmé.
    _regler_outil(atelier, "blender", "blender")
    atelier.programmer("blender", "importer", tronque=True)
    atelier.appeler("POST", f"/lots/{lot_id}/fabriquer", 202, json={"objet_id": objet["id"]})
    atelier.travailler()
    nouvelles = [n for n in _notifications(atelier, titre) if n["id"] != note["id"]]
    attendu(
        len(nouvelles) == 1,
        f"le fichier reçu abîmé, l'échec de « {objet['nom']} » devrait envoyer une notification « {titre} » : "
        f"{len(nouvelles)} nouvelle(s), les dernières sont {_titres(atelier)}",
    )
    note = nouvelles[0]
    motif = _carte(atelier, lot_id, objet).get("detail")
    attendu(
        note["texte"] == motif == ABIME,
        f"la notification devrait dire le motif de « {objet['nom']} », « {ABIME} » : elle dit "
        f"{note['texte']!r}, la carte {motif!r}",
    )
    lien = urlsplit(note.get("lien") or "")
    attendu(
        lien.path == f"/projets/{lot_id}/fabrication" and parse_qs(lien.query).get("objet") == [str(objet["id"])],
        f"le fichier reçu abîmé, la notification devrait ouvrir la Fabrication du projet sur « {objet['nom']} » "
        f"(/projets/{lot_id}/fabrication?objet={objet['id']}) : lien {note.get('lien')!r}",
    )


@phrase(
    "F-14",
    "« Retirer du projet » sur un objet en échec demande une confirmation ; confirmé, sans crédit, le projet "
    "passe à la Validation dès que ses autres objets sont prêts, et l'objet reste visible « Retiré » avec "
    "« Remettre dans le projet », qui le remet « En échec ».",
    statut="validated",
)
def test_retirer_du_projet_un_objet_en_echec(atelier):
    # Une seule panne de Blender : l'un des deux objets échoue à sa finition, l'autre arrive à la Validation.
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id, _ = atelier.projet_a_valider(BESOIN, 2)
    lignes = atelier.fabrication(lot_id)["objets"]
    echouees = [o for o in lignes if (o.get("essai") or {}).get("etat") == "echec"]
    attendu(
        len(echouees) == 1,
        f"un des deux objets devrait avoir échoué : {[(o['nom'], o['statut']) for o in lignes]}",
    )
    objet = {"id": echouees[0]["id"], "nom": echouees[0]["nom"]}
    autres = [o["etat"] for o in atelier.validation(lot_id)["objets"] if o["id"] != objet["id"]]
    attendu(autres == ["a_valider"], f"l'autre objet devrait être prêt, à valider : {autres}")
    etape = atelier.projet(lot_id)["libelle_etape"]
    attendu(
        etape != VALIDATION,
        f"un objet en échec, le projet {lot_id} ne devrait pas être à la Validation : il est à « {etape} »",
    )

    ligne = _carte(atelier, lot_id, objet)
    retirer = _bouton(ligne, RETIRER)
    attendu(
        retirer is not None and retirer.get("post"),
        f"la carte de « {objet['nom']} », en échec, devrait proposer « {RETIRER} » : boutons {_boutons(ligne)}",
    )
    avant = _credits(atelier, lot_id)

    # « Retirer du projet », sans confirmer.
    r = _poster(atelier, retirer)
    attendu(
        r.code == 409 and isinstance(r.corps, dict) and r.corps.get("erreur"),
        f"sans confirmation, « {RETIRER} » sur « {objet['nom']} » devrait être refusé (409) avec sa question : "
        f"{r!r}",
    )
    ligne = _carte(atelier, lot_id, objet)
    reste = atelier.projet(lot_id)["libelle_etape"]
    attendu(
        ligne["statut"] == EN_ECHEC and reste == etape,
        f"sans confirmation, rien ne devrait changer : « {objet['nom']} » dit « {ligne['statut']} », le projet "
        f"est à « {reste} » (« {etape} » avant)",
    )

    # « Retirer du projet », confirmé.
    r = _poster(atelier, retirer, confirme=True)
    attendu(r.code == 200, f"confirmé, « {RETIRER} » sur « {objet['nom']} » devrait être accepté : {r!r}")
    apres = _credits(atelier, lot_id)
    attendu(apres == avant, f"le retrait ne devrait coûter aucun crédit : {avant} avant, {apres} après")
    etape = atelier.projet(lot_id)["libelle_etape"]
    attendu(
        etape == VALIDATION,
        f"« {objet['nom']} » retiré, le projet {lot_id} devrait passer à la Validation (« {VALIDATION} ») : "
        f"il est à « {etape} »",
    )
    ligne = _carte(atelier, lot_id, objet)
    remettre = _bouton(ligne, REMETTRE)
    attendu(
        ligne["statut"] == RETIRE and remettre is not None and remettre.get("post"),
        f"retiré, « {objet['nom']} » devrait rester visible « {RETIRE} » avec « {REMETTRE} » : il dit "
        f"« {ligne['statut']} », boutons {_boutons(ligne)}",
    )

    # « Remettre dans le projet ».
    r = _poster(atelier, remettre)
    attendu(r.code == 200, f"« {REMETTRE} » sur « {objet['nom']} » devrait être accepté : {r!r}")
    ligne = _carte(atelier, lot_id, objet)
    attendu(
        ligne["statut"] == EN_ECHEC,
        f"remis dans le projet, « {objet['nom']} » devrait être de nouveau « {EN_ECHEC} » : il dit "
        f"« {ligne['statut']} »",
    )


@phrase(
    "F-15",
    "Quand le vérificateur de fichiers est introuvable, un objet fait par IA finit « En échec » avec « Le "
    "vérificateur de fichiers est introuvable · Le régler » : l'app ne commande aucun nouvel objet à Meshy, et "
    "aucun crédit de plus ne part.",
    statut="validated",
)
def test_verificateur_introuvable_rien_n_est_recommande_a_meshy(atelier):
    lot_id, objet = _ia_au_look(atelier)
    avant, solde_avant = _credits(atelier, lot_id), _solde(atelier)
    _lancer_sans(atelier, lot_id, "gltf_validator")

    commandes = atelier.appels("meshy", "image_vers_3d")
    attendu(
        len(commandes) == 1,
        f"le vérificateur de fichiers introuvable, l'app ne devrait commander aucun nouvel objet à Meshy pour "
        f"« {objet['nom']} » : {len(commandes)} demande(s) d'objet 3D (1 attendue, celle du lancement)",
    )
    apres, solde_apres = _credits(atelier, lot_id), _solde(atelier)
    attendu(
        apres - avant == 30 and solde_avant - solde_apres == 30,
        f"seul l'objet du lancement devrait coûter des crédits (30) : le projet en compte {avant} avant, "
        f"{apres} après ; Meshy en a {solde_avant} restants avant, {solde_apres} après",
    )
    ligne = _carte(atelier, lot_id, objet)
    attendu(
        ligne["statut"] == EN_ECHEC and ligne.get("detail") == VERIFICATEUR_INTROUVABLE,
        f"« {objet['nom']} » devrait finir « {EN_ECHEC} » avec « {VERIFICATEUR_INTROUVABLE} » : sa carte dit "
        f"{_dit(ligne)}",
    )


# --- pendant la fabrication : les crédits prévus, l'étape de chaque objet, la notification d'un objet prêt ----

PRET_A_VALIDER = "Prêt à valider"
# Le même message du lanceur de Blender que DELAI_DEPASSE, pour les rendus.
DELAI_DEPASSE_AUX_RENDUS = "Blender ne finit pas « rendre » (délai dépassé : 900 s)"
UN_A_VALIDER = "1 objet à valider · Port de pêche"
DEUX_A_VALIDER = "2 objets à valider · Port de pêche"


def _tuile_credits(atelier, lot_id: int) -> tuple[int, int]:
    """La tuile « Crédits » de l'écran Fabrication : les crédits utilisés, les crédits prévus."""
    tuiles = atelier.fabrication(lot_id)["tuiles"]
    return tuiles["credits_utilises"], tuiles["credits_prevus"]


def _script_et_ia_au_look(atelier) -> tuple[int, dict, dict]:
    """Un projet de deux objets, l'un fait par script, l'autre par IA, la première proposition de chacun choisie :
    prêt à lancer. Renvoie le projet, l'objet fait par script, l'objet fait par IA."""
    lot_id = atelier.creer_projet(BESOIN)["id"]
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    script = next((o for o in coches if o["voie"] == "code"), None)
    ia = next((o for o in coches if o["voie"] == "ia"), None)
    attendu(
        script is not None and ia is not None,
        f"la liste proposée devrait avoir un objet fait par script et un objet fait par IA : "
        f"{[(o['nom'], o['voie']) for o in coches]}",
    )
    for o in coches:
        if o["id"] not in (script["id"], ia["id"]):
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    for o in (script, ia):
        _choisir_la_premiere(atelier, lot_id, o)
    return lot_id, script, ia


def _heure(texte) -> datetime | None:
    """Une heure donnée par le serveur (ISO 8601 avec son fuseau, « 2026-12-10T15:47:18Z »), ou None."""
    try:
        heure = datetime.fromisoformat(str(texte))
    except ValueError:
        return None
    return heure if heure.tzinfo else None


def _ou_en_est(atelier, lot_id: int, objet: dict, etape: str, lancement: datetime) -> datetime:
    """La carte de l'objet dit cette étape, et depuis quand : une heure du serveur, entre le lancement et maintenant.
    Renvoie cette heure."""
    carte = _carte(atelier, lot_id, objet)
    attendu(
        carte["statut"] == etape,
        f"pendant la fabrication, la carte de « {objet['nom']} » devrait dire « {etape} » (parmi "
        f"{', '.join(ETAPES)}) : elle dit « {carte['statut']} »",
    )
    depuis, maintenant = _heure(carte.get("depuis")), datetime.now(UTC)
    attendu(
        depuis is not None and lancement <= depuis <= maintenant,
        f"à « {etape} », la carte de « {objet['nom']} » devrait dire depuis quand : une heure entre le lancement "
        f"({lancement:%H:%M:%S}) et maintenant ({maintenant:%H:%M:%S}) ; elle donne {carte.get('depuis')!r}",
    )
    return depuis


def _vers_la_validation(atelier, lot_id: int) -> list[dict]:
    """Les notifications qui ouvrent la Validation du projet."""
    return [
        n
        for n in atelier.lire("/notifications")["notifications"]
        if urlsplit(n.get("lien") or "").path == f"/projets/{lot_id}/validation"
    ]


@phrase(
    "F-16",
    "Après une relance automatique sur un objet fait par IA, la tuile « Crédits » du projet compte 72 utilisés sur "
    "72 prévus : la prévision a suivi le nouvel objet commandé, et la dépense ne la dépasse jamais.",
    statut="validated",
)
def test_la_prevision_des_credits_suit_une_relance_automatique(atelier):
    # Comme F-03 : le 1er objet reçu échoue aux contrôles, le suivant les passe.
    atelier.programmer(
        "gltf_validator", "valider", erreurs=["Accessor element out of range (erreur programmée)"]
    )
    lot_id, objet = _ia_au_look(atelier)
    atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)
    vus = []

    def tuile(moment: str) -> tuple[int, int]:
        utilises, prevus = _tuile_credits(atelier, lot_id)
        vus.append((moment, utilises, prevus))
        return utilises, prevus

    lance = tuile("au lancement")
    attendu(
        lance == (12, 42),
        f"au lancement, la tuile « Crédits » devrait compter 12 utilisés (4 images) sur 42 prévus (4 images et "
        f"1 objet 3D) : {lance[0]} utilisés sur {lance[1]} prévus",
    )

    # Un tour du travail de fond : Meshy livre le 1er objet. Un autre : Blender le finit, les contrôles ratent, et
    # l'app commande un nouvel objet à Meshy, qui ne l'a pas encore reçu.
    atelier.un_tour()
    tuile("le 1er objet reçu de Meshy")
    atelier.un_tour()
    essai = _carte(atelier, lot_id, objet)["essai"] or {}
    recues = len(atelier.appels("meshy", "image_vers_3d"))
    attendu(
        essai.get("numero") == 2 and recues == 1,
        f"après l'échec des contrôles, l'app devrait avoir commandé un nouvel objet pour « {objet['nom']} » "
        f"(fabrication n° 2), que Meshy n'a pas encore reçu : essai {essai!r}, {recues} demande(s) d'objet 3D "
        "reçue(s)",
    )
    commande = tuile("le nouvel objet commandé")
    attendu(
        commande == (42, 72),
        f"un nouvel objet commandé à Meshy, la prévision devrait le suivre : 42 utilisés sur 72 prévus (4 images "
        f"et 2 objets 3D) ; la tuile « Crédits » compte {commande[0]} utilisés sur {commande[1]} prévus",
    )

    # Les tours suivants : Meshy livre le nouvel objet, Blender le finit, il passe les contrôles.
    for n in range(3, 10):
        if not atelier.un_tour():
            break
        tuile(f"au tour {n} du travail de fond")
    atelier.travailler()
    _pret_a_garder(atelier, lot_id, objet)
    fin = tuile("à la fin")
    attendu(
        fin == (72, 72),
        f"après la relance automatique, la tuile « Crédits » devrait compter 72 utilisés sur 72 prévus (4 images "
        f"et 2 objets 3D) : {fin[0]} utilisés sur {fin[1]} prévus",
    )
    depasse = [
        f"{moment} : {utilises} utilisés sur {prevus} prévus"
        for moment, utilises, prevus in vus
        if utilises > prevus
    ]
    attendu(not depasse, f"la dépense ne devrait jamais dépasser la prévision : {depasse}")


@phrase(
    "F-17",
    "Pendant la fabrication, la carte de chaque objet dit où il en est, parmi « Meshy », « Script », « Import », "
    "« Finition », « Contrôles », « Rendus », et depuis quand.",
    statut="validated",
)
def test_pendant_la_fabrication_chaque_carte_dit_ou_en_est_l_objet(atelier):
    lot_id, script, ia = _script_et_ia_au_look(atelier)
    # Les heures du serveur sont données à la seconde.
    lancement = datetime.now(UTC).replace(microsecond=0)
    atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)

    # Lancés, le travail de fond pas encore poussé : Blender construit l'un par son script, Meshy fabrique l'autre.
    _ou_en_est(atelier, lot_id, script, SCRIPT, lancement)
    chez_meshy = _ou_en_est(atelier, lot_id, ia, MESHY, lancement)

    # Un tour : l'objet fait par script est fini ; Meshy a livré le sien, que Blender doit ouvrir.
    atelier.un_tour()
    fini = _carte(atelier, lot_id, script)["statut"]
    attendu(
        fini == PRET_A_VALIDER,
        f"fabriqué, « {script['nom']} » devrait dire « {PRET_A_VALIDER} » : sa carte dit « {fini} »",
    )
    a_l_import = _ou_en_est(atelier, lot_id, ia, IMPORT, lancement)
    attendu(
        a_l_import > chez_meshy,
        f"passé de « {MESHY} » à « {IMPORT} », « {ia['nom']} » devrait y être depuis une heure plus tardive : "
        f"depuis {chez_meshy:%H:%M:%S} chez Meshy, depuis {a_l_import:%H:%M:%S} à l'import",
    )

    # Un tour : Blender ouvre le fichier reçu, puis dépasse son délai à la finition (une fois, comme dans F-10) :
    # une nouvelle tentative attend.
    atelier.programmer("blender", "finir", erreur=DELAI_DEPASSE)
    atelier.un_tour()
    a_la_finition = _ou_en_est(atelier, lot_id, ia, FINITION, lancement)

    # Un tour : la finition passe, les contrôles aussi, puis Blender dépasse son délai aux rendus (avec ses deux
    # moteurs de rendu) : une nouvelle tentative attend.
    for _ in range(2):
        atelier.programmer("blender", "rendre", erreur=DELAI_DEPASSE_AUX_RENDUS)
    atelier.un_tour()
    aux_rendus = _ou_en_est(atelier, lot_id, ia, RENDUS, lancement)
    attendu(
        a_l_import <= a_la_finition <= aux_rendus,
        f"d'une étape à la suivante, l'heure de « {ia['nom']} » ne devrait pas reculer : {a_l_import:%H:%M:%S} à "
        f"l'import, {a_la_finition:%H:%M:%S} à la finition, {aux_rendus:%H:%M:%S} aux rendus",
    )

    # Le dernier tour : les rendus passent.
    atelier.travailler()
    fini = _carte(atelier, lot_id, ia)["statut"]
    attendu(
        fini == PRET_A_VALIDER,
        f"fabriqué, « {ia['nom']} » devrait dire « {PRET_A_VALIDER} » : sa carte dit « {fini} »",
    )


@phrase(
    "F-18",
    "Dès qu'un objet est prêt, une notification « 1 objet à valider · Port de pêche » ouvre la Validation, sans "
    "attendre les autres ; quand le 2e est prêt, la même notification dit « 2 objets à valider · Port de pêche », "
    "sans doublon.",
    statut="validated",
)
def test_une_notification_des_qu_un_objet_est_pret(atelier):
    lot_id, script, ia = _script_et_ia_au_look(atelier)
    _renommer(atelier, lot_id)
    atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)

    # Un tour du travail de fond : l'objet fait par script est prêt, l'objet fait par IA attend encore Blender.
    atelier.un_tour()
    resume = atelier.validation(lot_id)["resume"]
    attendu(
        resume["a_valider"] == 1 and resume["pas_prets"] == 1,
        f"après un tour, « {script['nom']} » devrait être prêt et « {ia['nom']} » encore en fabrication : "
        f"« {resume['texte']} »",
    )
    recues = _vers_la_validation(atelier, lot_id)
    attendu(
        [n["titre"] for n in recues] == [UN_A_VALIDER],
        f"dès qu'un objet est prêt, une notification « {UN_A_VALIDER} » devrait ouvrir la Validation du projet "
        f"(/projets/{lot_id}/validation), sans attendre l'autre : {[n['titre'] for n in recues]} l'ouvre(nt) ; les dernières "
        f"notifications sont {_titres(atelier)}",
    )
    attendu(recues[0]["lu"] is False, f"la notification « {UN_A_VALIDER} » devrait arriver non lue")
    # La notification est lue.
    r = atelier.appeler("POST", f"/notifications/{recues[0]['id']}/lu")
    attendu(r.code == 200, f"lire la notification « {UN_A_VALIDER} » devrait être accepté : {r!r}")

    # Le 2e objet est prêt.
    atelier.travailler()
    resume = atelier.validation(lot_id)["resume"]
    attendu(resume["a_valider"] == 2, f"les 2 objets devraient être prêts, à valider : « {resume['texte']} »")
    recues = _vers_la_validation(atelier, lot_id)
    attendu(
        [n["titre"] for n in recues] == [DEUX_A_VALIDER],
        f"le 2e objet prêt, la même notification devrait dire « {DEUX_A_VALIDER} », sans doublon : "
        f"{[n['titre'] for n in recues]} ouvre(nt) la Validation du projet",
    )
    attendu(
        recues[0]["lu"] is False,
        f"un objet de plus à valider, la notification « {DEUX_A_VALIDER} » devrait être de nouveau non lue",
    )


# --- une panne se répare depuis la carte de l'objet, au prix affiché ------------------------------------------

# Le motif d'une panne de Blender à l'import d'un fichier reçu intact, et ceux d'un objet fait par script : son
# script échoue, ou Blender s'arrête pendant qu'il le construit.
ARRETE_A_L_IMPORT = "Blender s'est arrêté pendant l'import · Refaire"
SCRIPT_EN_ECHEC = "Le script n'a pas pu construire l'objet · Choisir une autre version"
ARRETE_A_LA_CONSTRUCTION = "Blender s'est arrêté pendant la construction · Refaire"
AUTRE_VERSION = "Choisir une autre version · gratuit"
# Ce que la carte d'un objet fait par IA en échec dit sous ses boutons : ce qui peut suivre le clic.
ENSUITE = "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus."
# Un bouton qui fait repartir un objet dit son prix (« Refaire · gratuit », « Choisir une autre image · 30 crédits »).
REPART = re.compile(r".+ · (?:gratuit|[1-9]\d* crédits?)")
# Les tâches d'une fabrication, telles que l'API les nomme : le script, la finition, la commande à Meshy.
SCRIPT_D_UN_OBJET, FINITION_D_UN_OBJET, COMMANDE_A_MESHY = "fabriquer_code", "finir_ia", "generer_ia"
ERREUR_DU_SCRIPT = "ValueError: paramètre hors bornes (erreur programmée)"


def _cliquer(atelier, bouton: dict, **reponse):
    """Un clic sur un bouton de carte, comme l'interface : il poste à l'adresse du bouton (« post » : /api/…) le corps
    que le bouton porte (« corps »), avec la réponse à sa question s'il en pose une (confirme=True)."""
    corps = {**(bouton.get("corps") or {}), **reponse}
    return atelier.appeler("POST", str(bouton.get("post")).removeprefix("/api"), json=corps or None)


def _commandes(atelier) -> int:
    """Le nombre d'objets 3D commandés à Meshy depuis le début du scénario."""
    return len(atelier.appels("meshy", "image_vers_3d"))


def _regler_credits_meshy(atelier, credits_du_mois: int) -> None:
    """Réglages · Meshy : les crédits du mois changés et enregistrés, les autres réglages tels quels."""
    reglages = atelier.lire("/reglages")
    reglages["services"]["meshy"]["credits_mensuels"] = credits_du_mois
    atelier.appeler("PUT", "/reglages", 200, json=reglages)


def _toujours_retire(atelier, lot_id: int, objet: dict, quand: str) -> dict:
    """La carte de l'objet dit « Retiré » et propose « Remettre dans le projet », sans bouton pour le faire repartir,
    à sa fabrication n° 1 : il n'a pas bougé. Renvoie sa carte."""
    ligne = _carte(atelier, lot_id, objet)
    essai, boutons = ligne.get("essai") or {}, _boutons(ligne)
    attendu(
        ligne["statut"] == RETIRE
        and REMETTRE in boutons
        and not [b for b in boutons if REPART.fullmatch(b)]
        and essai.get("numero") == 1,
        f"{quand}, « {objet['nom']} » devrait rester « {RETIRE} » avec « {REMETTRE} », sans bouton pour le faire "
        f"repartir, à sa fabrication n° 1 : sa carte dit « {ligne['statut']} », boutons {boutons}, essai {essai!r}",
    )
    return ligne


@phrase(
    "F-19",
    "Quand Blender s'arrête à l'import d'un fichier reçu intact, l'objet est « En échec » avec « Blender s'est "
    "arrêté pendant l'import · Refaire » ; « Refaire · gratuit » reprend l'objet reçu : aucun nouvel objet n'est "
    "commandé à Meshy, et aucun crédit ne part.",
    statut="validated",
)
def test_une_panne_de_blender_a_l_import_reprend_l_objet_recu(atelier):
    # Blender rapporte une erreur à l'import ; le fichier reçu de Meshy, lui, est entier.
    atelier.programmer("blender", "importer", erreur="panne de Blender programmée")
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    livres, ouverts = atelier.appels("meshy", "telecharger"), atelier.appels("blender", "importer")
    attendu(
        len(livres) == 1 and ouverts,
        f"Meshy devrait avoir livré un objet pour « {objet['nom']} », et Blender avoir essayé de l'ouvrir : "
        f"{len(livres)} objet(s) livré(s), {len(ouverts)} import(s)",
    )
    recu, ouvert = livres[0]["empreinte"], ouverts[0]
    attendu(
        ouvert["empreinte"] == recu
        and ouvert.get("annonce") is not None
        and ouvert.get("taille") == ouvert.get("annonce"),
        f"le fichier que Blender a essayé d'ouvrir pour « {objet['nom']} » devrait être celui que Meshy a livré, "
        f"intact (autant d'octets que son en-tête en annonce) : il pèse {ouvert.get('taille')!r} octets, son "
        f"en-tête en annonce {ouvert.get('annonce')!r}",
    )

    ligne = _carte(atelier, lot_id, objet)
    attendu(
        ligne["statut"] == EN_ECHEC and ligne.get("detail") == ARRETE_A_L_IMPORT,
        f"Blender arrêté à l'import d'un fichier intact, « {objet['nom']} » devrait être « {EN_ECHEC} » avec "
        f"« {ARRETE_A_L_IMPORT} » : sa carte dit {_dit(ligne)}",
    )
    refaire = _bouton(ligne, REFAIRE_GRATUIT)
    attendu(
        refaire is not None and refaire.get("post"),
        f"la carte de « {objet['nom']} » devrait proposer « {REFAIRE_GRATUIT} » : boutons {_boutons(ligne)}",
    )
    avant, solde_avant, deja = _credits(atelier, lot_id), _solde(atelier), _commandes(atelier)

    # « Refaire · gratuit ».
    r = _cliquer(atelier, refaire)
    attendu(r.code == 202, f"« {REFAIRE_GRATUIT} » sur « {objet['nom']} » devrait être accepté (202) : {r!r}")
    atelier.travailler()
    commandes = _commandes(atelier)
    attendu(
        commandes == deja,
        f"« {REFAIRE_GRATUIT} » ne devrait commander aucun nouvel objet à Meshy pour « {objet['nom']} » : "
        f"{deja} demande(s) d'objet 3D avant, {commandes} après",
    )
    rouverts = atelier.appels("blender", "importer")[len(ouverts) :]
    autres = [a for a in rouverts if a["empreinte"] != recu]
    attendu(
        rouverts and not autres,
        f"« {REFAIRE_GRATUIT} » devrait reprendre l'objet reçu de Meshy pour « {objet['nom']} » : Blender a "
        f"rouvert {len(rouverts)} fichier(s), dont {len(autres)} autre(s) que l'objet reçu",
    )
    apres, solde_apres = _credits(atelier, lot_id), _solde(atelier)
    attendu(
        apres == avant and solde_apres == solde_avant,
        f"aucun crédit ne devrait partir : le projet en compte {avant} avant, {apres} après ; Meshy en a "
        f"{solde_avant} restants avant, {solde_apres} après",
    )


@phrase(
    "F-20",
    "Le travail échoué d'une fabrication n'a « Relancer » ni à la Fabrication ni dans Réglages, et l'app refuse de "
    "le relancer : l'objet ne repart que depuis sa carte, au prix affiché.",
    statut="validated",
)
def test_la_tache_echouee_d_une_fabrication_ne_se_relance_pas(atelier):
    # Trois fabrications échouent, une par sorte de travail. Un premier projet : le script d'un objet échoue, et
    # Blender tombe en panne à la finition d'un objet fait par IA.
    atelier.programmer("blender", "generer", erreur=ERREUR_DU_SCRIPT)
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    premier, script, ia = _script_et_ia_au_look(atelier)
    atelier.appeler("POST", f"/lots/{premier}/lancer", 202)
    atelier.travailler()
    # Un second projet : Meshy refuse la commande de son objet, faute de crédits (les crédits du mois ramenés à ce
    # qui est déjà dépensé). Puis le compte est rechargé : relancée, la commande passerait, pour 30 crédits.
    second, commande = _ia_au_look(atelier)
    depense = ((atelier.lire("/reglages").get("etat") or {}).get("meshy_solde") or {}).get("utilises")
    attendu(isinstance(depense, int), f"Réglages devrait dire les crédits Meshy déjà dépensés : {depense!r}")
    _regler_credits_meshy(atelier, depense)
    atelier.appeler("POST", f"/lots/{second}/lancer", 202)
    atelier.travailler()
    _regler_credits_meshy(atelier, 1000)

    echouees = []
    for lot_id, objet, type_, quoi in (
        (premier, script, SCRIPT_D_UN_OBJET, "du script"),
        (premier, ia, FINITION_D_UN_OBJET, "de la finition"),
        (second, commande, COMMANDE_A_MESHY, "de la commande à Meshy"),
    ):
        taches = [t for t in _taches(atelier, lot_id, type_) if t["etat"] == "echouee"]
        ligne = _carte(atelier, lot_id, objet)
        attendu(
            len(taches) == 1 and ligne["statut"] == EN_ECHEC,
            f"le travail {quoi} de « {objet['nom']} » devrait avoir échoué, et l'objet être « {EN_ECHEC} » : "
            f"{_resume(_taches(atelier, lot_id, type_))} ; sa carte dit {_dit(ligne)}",
        )
        echouees.append((lot_id, objet, taches[0]["id"], f"le travail échoué {quoi} de « {objet['nom']} »"))
    solde_avant, deja = _solde(atelier), _commandes(atelier)

    # Ni l'écran Fabrication ni la liste des travaux de Réglages ne proposent « Relancer » sur ces travaux.
    reglages = atelier.lire("/worker/taches")["taches"]
    relancent = []
    for lot_id, _, tache, nom in echouees:
        listes = {"l'écran Fabrication": atelier.fabrication(lot_id)["taches"], "Réglages": reglages}
        ecrans = [e for e, ts in listes.items() if any(t["id"] == tache and t.get("peut_relancer") for t in ts)]
        if ecrans:
            relancent.append(f"{nom} : {' et '.join(ecrans)}")
    attendu(
        not relancent,
        f"le travail échoué d'une fabrication ne devrait proposer « Relancer » ni à la Fabrication ni dans "
        f"Réglages : {' ; '.join(relancent)} le proposent",
    )
    # Demandé quand même (un écran resté ouvert) : l'app refuse.
    for _, _, tache, nom in echouees:
        r = atelier.appeler("POST", f"/taches/{tache}/relancer")
        attendu(r.code == 409, f"l'app devrait refuser de relancer {nom} (409) : {r!r}")
    atelier.travailler()
    for _, _, tache, nom in echouees:
        etat = atelier.lire(f"/taches/{tache}")["etat"]
        attendu(etat == "echouee", f"refusé, {nom} devrait rester échoué : il est « {etat} »")
    solde_apres, commandes = _solde(atelier), _commandes(atelier)
    attendu(
        commandes == deja and solde_apres == solde_avant,
        f"aucun travail relancé, rien ne devrait être commandé à Meshy ni dépensé : {deja} demande(s) d'objet 3D "
        f"avant, {commandes} après ; {solde_avant} crédits restants avant, {solde_apres} après",
    )

    # Chaque objet repart depuis sa carte, par un bouton qui dit son prix.
    for lot_id, objet, _, _ in echouees:
        ligne = _carte(atelier, lot_id, objet)
        repartent = [b for b in _boutons(ligne) if REPART.fullmatch(b)]
        attendu(
            ligne["statut"] == EN_ECHEC and repartent,
            f"« {objet['nom']} » devrait rester « {EN_ECHEC} » et ne repartir que depuis sa carte, par un bouton "
            f"qui dit son prix : elle dit « {ligne['statut']} » et propose {_boutons(ligne)}",
        )


@phrase(
    "F-21",
    "Un objet « Retiré » ne se refait pas, ne retourne pas au Look et n'est pas repris par « Lancer la "
    "fabrication » tant qu'il n'est pas remis ; « Remettre dans le projet » ne commande rien à Meshy et ne coûte "
    "aucun crédit.",
    statut="validated",
)
def test_un_objet_retire_ne_bouge_plus_tant_qu_il_n_est_pas_remis(atelier):
    # Deux pannes de Blender : les deux objets du projet échouent à leur finition.
    for _ in range(2):
        atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id, objets = atelier.projet_a_valider(BESOIN, 2)
    retire, autre = objets
    cartes = {o["id"]: _carte(atelier, lot_id, o) for o in objets}
    attendu(
        all(c["statut"] == EN_ECHEC for c in cartes.values()),
        f"les 2 objets devraient être « {EN_ECHEC} » : {[(c['nom'], c['statut']) for c in cartes.values()]}",
    )
    # Les boutons de sa carte, tels qu'un écran les montre avant le retrait.
    carte = cartes[retire["id"]]
    refaire, autre_image, retirer = (_bouton(carte, t) for t in (REFAIRE_GRATUIT, AUTRE_IMAGE, RETIRER))
    attendu(
        all(b is not None and b.get("post") for b in (refaire, autre_image, retirer)),
        f"en échec, la carte de « {retire['nom']} » devrait proposer « {REFAIRE_GRATUIT} », « {AUTRE_IMAGE} » et "
        f"« {RETIRER} » : elle propose {_boutons(carte)}",
    )

    # « Retirer du projet », confirmé.
    r = _cliquer(atelier, retirer, confirme=True)
    attendu(r.code == 200, f"confirmé, « {RETIRER} » sur « {retire['nom']} » devrait être accepté : {r!r}")
    _toujours_retire(atelier, lot_id, retire, "retiré")
    avant, solde_avant, deja = _credits(atelier, lot_id), _solde(atelier), _commandes(atelier)

    # Sur un écran resté ouvert, ses anciens boutons : « Refaire · gratuit », puis « Choisir une autre image ».
    r = _cliquer(atelier, refaire)
    attendu(
        r.code == 409,
        f"« {REFAIRE_GRATUIT} » sur « {retire['nom']} », retiré, devrait être refusé (409) : il ne se refait pas "
        f"tant qu'il n'est pas remis ; {r!r}",
    )
    r = _cliquer(atelier, autre_image)
    attendu(
        r.code == 409,
        f"« {AUTRE_IMAGE} » sur « {retire['nom']} », retiré, devrait être refusé (409) : il ne retourne pas au "
        f"Look tant qu'il n'est pas remis ; l'app répond {r.code}",
    )
    atelier.travailler()
    _toujours_retire(atelier, lot_id, retire, "après ces deux refus")
    au_look = [o["nom"] for o in atelier.look(lot_id)["objets"] if o["id"] == retire["id"]]
    attendu(not au_look, f"retiré, « {retire['nom']} » ne devrait pas être au Look : le Look montre {au_look}")

    # L'autre objet retourne au Look, une autre image est choisie, puis « Lancer la fabrication ».
    r = _cliquer(atelier, _bouton(cartes[autre["id"]], AUTRE_IMAGE))
    attendu(r.code == 200, f"« {AUTRE_IMAGE} » sur « {autre['nom']} » devrait être accepté : {r!r}")
    look = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == autre["id"]), None) or {}
    image = next((p for p in look.get("propositions") or [] if p["id"] != look.get("choix_id")), None)
    attendu(image, f"le Look devrait proposer une autre image pour « {autre['nom']} » : {look!r}")
    r = atelier.choisir_look(lot_id, autre["id"], image["id"])
    attendu(r.code == 200, f"choisir une autre image pour « {autre['nom']} » devrait être accepté : {r!r}")
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication de « {autre['nom']} » devrait se lancer : {r!r}")
    _toujours_retire(atelier, lot_id, retire, "après « Lancer la fabrication »")
    lance, solde_lance, commandes = _credits(atelier, lot_id), _solde(atelier), _commandes(atelier)
    attendu(
        commandes == deja + 1 and lance - avant == 30 and solde_avant - solde_lance == 30,
        f"« Lancer la fabrication » ne devrait commander qu'un objet à Meshy, celui de « {autre['nom']} » "
        f"(30 crédits), sans reprendre « {retire['nom']} » : {commandes - deja} demande(s) d'objet 3D de plus ; le "
        f"projet compte {avant} crédits avant, {lance} après ; Meshy en a {solde_avant} restants avant, "
        f"{solde_lance} après",
    )

    # « Remettre dans le projet ».
    remettre = _bouton(_carte(atelier, lot_id, retire), REMETTRE)
    r = _cliquer(atelier, remettre)
    attendu(r.code == 200, f"« {REMETTRE} » sur « {retire['nom']} » devrait être accepté : {r!r}")
    atelier.travailler()
    ligne = _carte(atelier, lot_id, retire)
    attendu(
        ligne["statut"] == EN_ECHEC and (ligne.get("essai") or {}).get("numero") == 1,
        f"remis dans le projet, « {retire['nom']} » devrait être de nouveau « {EN_ECHEC} », à sa fabrication "
        f"n° 1 : sa carte dit « {ligne['statut']} », essai {ligne.get('essai')!r}",
    )
    apres, solde_apres, encore = _credits(atelier, lot_id), _solde(atelier), _commandes(atelier)
    attendu(
        encore == commandes and apres == lance and solde_apres == solde_lance,
        f"« {REMETTRE} » ne devrait rien commander à Meshy ni coûter aucun crédit : {encore - commandes} "
        f"demande(s) d'objet 3D de plus ; le projet compte {lance} crédits avant, {apres} après ; Meshy en a "
        f"{solde_lance} restants avant, {solde_apres} après",
    )


@phrase(
    "F-22",
    "La carte d'un objet fait par IA en échec prévient, sous ses boutons : « Ensuite, si les contrôles ratent, "
    "l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus. » ; elle ne le dit pas quand les relances "
    "automatiques sont réglées à 0, ni pour un objet fait par script.",
    statut="validated",
)
def test_la_carte_d_un_objet_ia_en_echec_previent_de_ce_qui_peut_suivre(atelier):
    # Le script d'un objet échoue, et Blender tombe en panne à la finition d'un objet fait par IA.
    atelier.programmer("blender", "generer", erreur=ERREUR_DU_SCRIPT)
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id, script, ia = _script_et_ia_au_look(atelier)
    atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)
    atelier.travailler()
    cartes = {o["id"]: _carte(atelier, lot_id, o) for o in (script, ia)}
    attendu(
        all(c["statut"] == EN_ECHEC for c in cartes.values()),
        f"les 2 objets devraient être « {EN_ECHEC} » : {[(c['nom'], c['statut']) for c in cartes.values()]}",
    )
    relances = atelier.lire("/reglages")["files"]["relances_max"]
    attendu(relances == 3, f"les relances automatiques devraient être réglées à 3, le réglage d'origine : {relances!r}")

    ensuite = cartes[ia["id"]].get("ensuite")
    attendu(
        ensuite == ENSUITE,
        f"la carte de « {ia['nom']} », fait par IA et en échec, devrait prévenir sous ses boutons « {ENSUITE} » : "
        f"elle dit {ensuite!r}",
    )
    ensuite = cartes[script["id"]].get("ensuite")
    attendu(
        not ensuite,
        f"la carte de « {script['nom']} », fait par script, ne devrait prévenir de rien sous ses boutons (rien "
        f"n'est commandé pour lui) : elle dit {ensuite!r}",
    )

    # Réglages · Relances automatiques : 0.
    reglages = atelier.lire("/reglages")
    reglages["files"]["relances_max"] = 0
    atelier.appeler("PUT", "/reglages", 200, json=reglages)
    ensuite = _carte(atelier, lot_id, ia).get("ensuite")
    attendu(
        not ensuite,
        f"les relances automatiques réglées à 0, la carte de « {ia['nom']} » ne devrait plus prévenir d'un nouvel "
        f"objet commandé : elle dit {ensuite!r}",
    )


@phrase(
    "F-23",
    "Quand le script d'un objet échoue, l'objet est « En échec » avec « Le script n'a pas pu construire l'objet · "
    "Choisir une autre version » ; sa carte propose « Choisir une autre version · gratuit », et pas « Refaire ». "
    "Quand Blender s'arrête sans rien rapporter pendant qu'il construit l'objet, elle dit « Blender s'est arrêté "
    "pendant la construction · Refaire ».",
    statut="validated",
)
def test_le_script_d_un_objet_qui_echoue_le_dit(atelier):
    # Le script de l'objet échoue : Blender tourne, et rapporte l'erreur du script.
    atelier.programmer("blender", "generer", erreur=ERREUR_DU_SCRIPT)
    lot_id, objet = _au_look_avec(atelier, "code")
    _choisir_la_premiere(atelier, lot_id, objet)
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}")
    ligne = _carte(atelier, lot_id, objet)
    attendu(
        ligne["statut"] == EN_ECHEC and ligne.get("detail") == SCRIPT_EN_ECHEC,
        f"son script échoué, « {objet['nom']} » devrait être « {EN_ECHEC} » avec « {SCRIPT_EN_ECHEC} » : sa carte "
        f"dit {_dit(ligne)}",
    )
    boutons = _boutons(ligne)
    refaire = [b for b in boutons if b == "Refaire" or b.startswith("Refaire ·")]
    attendu(
        AUTRE_VERSION in boutons and not refaire,
        f"la carte de « {objet['nom']} » devrait proposer « {AUTRE_VERSION} », et pas « Refaire » (le même "
        f"script, avec les mêmes réglages, échouerait de même) : elle propose {boutons}",
    )

    # Un autre projet : Blender s'arrête net pendant qu'il construit l'objet, sans rien rapporter.
    atelier.programmer("blender", "generer", plante=True)
    lot_id, objet = _au_look_avec(atelier, "code")
    _choisir_la_premiere(atelier, lot_id, objet)
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}")
    ligne = _carte(atelier, lot_id, objet)
    attendu(
        ligne["statut"] == EN_ECHEC and ligne.get("detail") == ARRETE_A_LA_CONSTRUCTION,
        f"Blender arrêté sans rien rapporter pendant qu'il construit « {objet['nom']} », sa carte devrait dire "
        f"« {EN_ECHEC} » avec « {ARRETE_A_LA_CONSTRUCTION} » : elle dit {_dit(ligne)}",
    )


# --- changer de façon : un objet fait par IA en échec repart par son script ---------------------------------

REFAIRE_PAR_SCRIPT = "Refaire par script · gratuit"


def _histoire(atelier, lot_id: int, objet: dict) -> list[dict]:
    """L'histoire de l'objet, telle que la Validation la donne : ses fabrications, de la n° 1 à la dernière, chacune
    avec sa façon (« par Meshy », « par script ») et ce qu'elle est devenue."""
    o = next((x for x in atelier.validation(lot_id)["objets"] if x["id"] == objet["id"]), None) or {}
    return [h for h in o.get("histoire") or [] if isinstance(h, dict)]


def _raconte(histoire: list[dict]) -> str:
    """Une histoire en clair, pour un message : « n° 1 par Meshy (remplacée), n° 2 par script (à valider) »."""
    return ", ".join(f"n° {h.get('numero')} {h.get('facon')} ({h.get('devenue')})" for h in histoire) or "rien"


@phrase(
    "F-24",
    "Un objet fait par IA en échec, pour lequel un script existe, propose « Refaire par script · gratuit », qui "
    "demande une confirmation ; confirmé, il repasse par le Look, où Blender dessine 4 versions sans crédit, puis "
    "par la Fabrication ; son histoire garde la fabrication n° 1, faite par Meshy.",
    statut="validated",
)
def test_un_objet_ia_en_echec_se_refait_par_script(atelier):
    # Un objet que l'app donne à un script (une amphore), passé « par IA » sur sa ligne avant de valider la liste.
    # Blender tombe en panne à sa finition.
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id = atelier.creer_projet(BESOIN)["id"]
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    objet = next((o for o in coches if o["voie"] == "code"), None)
    attendu(
        objet is not None,
        f"la liste proposée devrait avoir un objet fait par script : {[(o['nom'], o['voie']) for o in coches]}",
    )
    r = atelier.modifier_objet(lot_id, objet["id"], voie="ia")
    attendu(r.code == 200, f"passer « {objet['nom']} » par IA sur sa ligne devrait être accepté : {r!r}")
    for o in coches:
        if o["id"] != objet["id"]:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    _choisir_la_premiere(atelier, lot_id, objet)
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}")

    ligne = _carte(atelier, lot_id, objet)
    attendu(
        ligne["voie"] == "ia" and ligne["statut"] == EN_ECHEC and _commandes(atelier) == 1,
        f"« {objet['nom']} », fait par IA, devrait être « {EN_ECHEC} » après un objet commandé à Meshy : voie "
        f"{ligne['voie']!r}, sa carte dit {_dit(ligne)}, {_commandes(atelier)} objet(s) 3D commandé(s)",
    )
    par_script = _bouton(ligne, REFAIRE_PAR_SCRIPT)
    attendu(
        par_script is not None and par_script.get("post"),
        f"un script existe pour « {objet['nom']} » : sa carte devrait proposer « {REFAIRE_PAR_SCRIPT} » ; elle "
        f"propose {_boutons(ligne)}",
    )
    avant, solde_avant = _credits(atelier, lot_id), _solde(atelier)
    dessines = len(atelier.appels("blender", "apercus"))

    # « Refaire par script · gratuit » pose d'abord sa question ; sans le oui, rien ne part.
    attendu(
        par_script.get("confirmation"),
        f"« {REFAIRE_PAR_SCRIPT} » devrait demander une confirmation (la question que le bouton pose) : "
        f"{par_script!r}",
    )
    r = _cliquer(atelier, par_script)
    atelier.travailler()
    ligne = _carte(atelier, lot_id, objet)
    attendu(
        r.code == 409 and ligne["voie"] == "ia" and ligne["statut"] == EN_ECHEC,
        f"sans confirmation, « {REFAIRE_PAR_SCRIPT} » devrait être refusé (409) et ne rien changer : l'app "
        f"répond {r.code} ; « {objet['nom']} » est en voie {ligne['voie']!r}, sa carte dit {_dit(ligne)}",
    )

    # Confirmé : l'objet repasse par le Look, où Blender dessine ses versions.
    r = _cliquer(atelier, par_script, confirme=True)
    attendu(r.code in (200, 202), f"confirmé, « {REFAIRE_PAR_SCRIPT} » devrait être accepté : {r!r}")
    atelier.travailler()
    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None) or {}
    versions = [p for p in vue.get("propositions") or [] if p.get("genre") == "variante"]
    attendu(
        vue.get("genre") == "variantes" and len(versions) == 4,
        f"« {objet['nom']} » devrait repasser par le Look avec 4 versions : le Look en montre {len(versions)} "
        f"(genre {vue.get('genre')!r})",
    )
    au_look, solde_au_look = _credits(atelier, lot_id), _solde(atelier)
    attendu(
        len(atelier.appels("blender", "apercus")) > dessines and au_look == avant and solde_au_look == solde_avant,
        f"les 4 versions de « {objet['nom']} » devraient être dessinées par Blender, sans crédit : "
        f"{len(atelier.appels('blender', 'apercus')) - dessines} dessin(s) de Blender ; le projet compte {avant} "
        f"crédits avant, {au_look} après ; Meshy en a {solde_avant} restants avant, {solde_au_look} après",
    )

    # Une version choisie, puis « Lancer la fabrication » : Blender construit l'objet par son script.
    r = atelier.choisir_look(lot_id, objet["id"], versions[0]["id"])
    attendu(r.code == 200, f"choisir une version pour « {objet['nom']} » devrait être accepté : {r!r}")
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication de « {objet['nom']} » devrait se lancer : {r!r}")
    _pret_a_garder(atelier, lot_id, objet)
    apres, solde_apres = _credits(atelier, lot_id), _solde(atelier)
    attendu(
        atelier.appels("blender", "generer")
        and _commandes(atelier) == 1
        and apres == avant
        and solde_apres == solde_avant,
        f"refait par script, « {objet['nom']} » devrait être construit par Blender, sans objet commandé à Meshy "
        f"ni crédit de plus : {len(atelier.appels('blender', 'generer'))} construction(s) par script, "
        f"{_commandes(atelier) - 1} objet(s) 3D de plus ; le projet compte {avant} crédits avant, {apres} après ; "
        f"Meshy en a {solde_avant} restants avant, {solde_apres} après",
    )

    histoire = _histoire(atelier, lot_id, objet)
    numeros = [h.get("numero") for h in histoire]
    facons = [str(h.get("facon") or "").casefold() for h in histoire]
    attendu(
        numeros == [1, 2]
        and "par meshy" in facons[0]
        and "par script" in facons[1]
        and all(h.get("devenue") for h in histoire),
        f"l'histoire de « {objet['nom']} » devrait garder sa fabrication n° 1, faite par Meshy, avant la n° 2, "
        f"faite par script, chacune avec ce qu'elle est devenue : elle dit {_raconte(histoire)}",
    )


# --- le prix d'un bouton est celui du clic ; un objet décoché n'est pas commandé ; l'essai accepté se garde -----

PRIX_CHANGE = "Le prix a changé"
AU_JEU = "Étape 6 sur 6 · Jeu"
A_LA_FABRICATION = "Étape 3 sur 6 · Fabrication"
ESSAI_A_REFAIRE = "L'essai accepté sera à refaire."


def _deux_ia_au_look(atelier) -> tuple[int, list[dict]]:
    """Un projet de deux objets faits par IA, la première image de chacun choisie : prêt à lancer."""
    lot_id = atelier.creer_projet(BESOIN)["id"]
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    ia = [o for o in coches if o["voie"] == "ia"][:2]
    attendu(
        len(ia) == 2,
        f"la liste proposée devrait avoir 2 objets faits par IA : {[(o['nom'], o['voie']) for o in coches]}",
    )
    for o in coches:
        if o not in ia:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    for o in ia:
        _choisir_la_premiere(atelier, lot_id, o)
    return lot_id, ia


@phrase(
    "F-25",
    "Un bouton « Refaire · gratuit » resté à l'écran après le choix d'une autre image est refusé au clic : l'app "
    "répond « Le prix a changé » avec le nouveau prix, 30 crédits, et rien n'est commandé à Meshy ; la carte relue "
    "propose « Refaire · 30 crédits ».",
    statut="validated",
)
def test_un_ancien_bouton_refaire_gratuit_est_refuse_quand_le_prix_a_change(atelier):
    # Une panne de Blender à la finition : la carte de l'objet propose « Refaire · gratuit ». L'écran garde ce bouton
    # tel qu'il l'a reçu.
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    ligne = _carte(atelier, lot_id, objet)
    ancien, autre_image = _bouton(ligne, REFAIRE_GRATUIT), _bouton(ligne, AUTRE_IMAGE)
    attendu(
        ancien is not None and ancien.get("post") and autre_image is not None and autre_image.get("post"),
        f"après la panne, la carte de « {objet['nom']} » devrait proposer « {REFAIRE_GRATUIT} » et "
        f"« {AUTRE_IMAGE} » : elle propose {_boutons(ligne)}",
    )

    # « Choisir une autre image · 30 crédits », puis une autre image choisie au Look : refaire l'objet demande
    # maintenant un nouvel objet à Meshy.
    r = _cliquer(atelier, autre_image)
    attendu(r.code == 200, f"« {AUTRE_IMAGE} » sur « {objet['nom']} » devrait être accepté : {r!r}")
    look = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None) or {}
    image = next((p for p in look.get("propositions") or [] if p["id"] != look.get("choix_id")), None)
    attendu(image, f"le Look devrait proposer une autre image pour « {objet['nom']} » : {look!r}")
    r = atelier.choisir_look(lot_id, objet["id"], image["id"])
    attendu(r.code == 200, f"choisir une autre image pour « {objet['nom']} » devrait être accepté : {r!r}")
    avant, solde_avant, deja = _credits(atelier, lot_id), _solde(atelier), _commandes(atelier)

    # L'ancien bouton « Refaire · gratuit », resté à l'écran, est cliqué.
    r = _cliquer(atelier, ancien)
    refus = str(r.corps.get("erreur") or "") if isinstance(r.corps, dict) else ""
    attendu(
        r.code == 409 and PRIX_CHANGE in refus and "30 crédits" in refus,
        f"l'ancien bouton « {REFAIRE_GRATUIT} » de « {objet['nom']} » devrait être refusé (409) avec « {PRIX_CHANGE} » "
        f"et le nouveau prix, 30 crédits : l'app répond {r.code}, « {refus} »",
    )
    atelier.travailler()
    apres, solde_apres, commandes = _credits(atelier, lot_id), _solde(atelier), _commandes(atelier)
    attendu(
        commandes == deja and apres == avant and solde_apres == solde_avant,
        f"refusé, l'ancien bouton ne devrait rien commander à Meshy ni rien coûter : {commandes - deja} demande(s) "
        f"d'objet 3D de plus ; le projet compte {avant} crédits avant, {apres} après ; Meshy en a {solde_avant} "
        f"restants avant, {solde_apres} après",
    )

    # La carte relue : « Refaire · 30 crédits », qui porte son prix. Cliqué, il commande l'objet, pour 30 crédits.
    ligne = _carte(atelier, lot_id, objet)
    refaire = _bouton(ligne, REFAIRE_30)
    attendu(
        refaire is not None and (refaire.get("corps") or {}).get("prix") == 30,
        f"relue, la carte de « {objet['nom']} » devrait proposer « {REFAIRE_30} », son prix (30) dans le corps du "
        f"bouton : elle propose {_boutons(ligne)}, bouton {refaire!r}",
    )
    r = _cliquer(atelier, refaire)
    attendu(r.code == 202, f"« {REFAIRE_30} » sur « {objet['nom']} » devrait être accepté (202) : {r!r}")
    atelier.travailler()
    paye, solde_paye, encore = _credits(atelier, lot_id), _solde(atelier), _commandes(atelier)
    attendu(
        encore == commandes + 1 and paye - apres == 30 and solde_apres - solde_paye == 30,
        f"« {REFAIRE_30} » devrait commander un objet à Meshy, pour 30 crédits : {encore - commandes} demande(s) "
        f"d'objet 3D de plus ; le projet compte {apres} crédits avant, {paye} après ; Meshy en a {solde_apres} "
        f"restants avant, {solde_paye} après",
    )


@phrase(
    "F-26",
    "Un objet décoché à l'étape Objets après le lancement, pendant que sa commande attend, n'est pas commandé à "
    "Meshy : il est « Retiré », aucun crédit ne part pour lui, et la dépense du projet ne dépasse jamais la "
    "prévision de la tuile « Crédits ».",
    statut="validated",
)
def test_un_objet_decoche_apres_le_lancement_n_est_pas_commande(atelier):
    lot_id, (decoche, autre) = _deux_ia_au_look(atelier)
    atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)
    vus = []

    def tuile(moment: str) -> tuple[int, int]:
        utilises, prevus = _tuile_credits(atelier, lot_id)
        vus.append((moment, utilises, prevus))
        return utilises, prevus

    lance = tuile("au lancement")
    attendu(
        lance[0] == 24 and _commandes(atelier) == 0,
        f"au lancement, rien ne devrait être encore commandé à Meshy, et le projet compter 24 crédits (2 séries de "
        f"4 images) : {_commandes(atelier)} demande(s) d'objet 3D, {lance[0]} crédits",
    )

    # À l'étape Objets, l'un des deux est décoché, avant que le travail de fond ait fait un tour : sa commande attend.
    r = atelier.modifier_objet(lot_id, decoche["id"], retenu=False)
    attendu(r.code == 200, f"décocher « {decoche['nom']} » à l'étape Objets devrait être accepté : {r!r}")
    tuile("l'objet décoché")
    for n in range(1, 10):
        if not atelier.un_tour():
            break
        tuile(f"au tour {n} du travail de fond")
    atelier.travailler()
    fin = tuile("à la fin")

    commandes = _commandes(atelier)
    attendu(
        commandes == 1,
        f"décoché pendant que sa commande attendait, « {decoche['nom']} » ne devrait pas être commandé à Meshy : "
        f"Meshy a reçu {commandes} demande(s) d'objet 3D (1 attendue, celle de « {autre['nom']} »)",
    )
    ligne = _carte(atelier, lot_id, decoche)
    remettre = _bouton(ligne, REMETTRE)
    attendu(
        ligne["statut"] == RETIRE and remettre is not None and remettre.get("post"),
        f"décoché après le lancement, « {decoche['nom']} » devrait être « {RETIRE} » à la Fabrication, avec "
        f"« {REMETTRE} » : sa carte dit « {ligne['statut']} », boutons {_boutons(ligne)}",
    )
    en_file = [
        t
        for t in atelier.fabrication(lot_id)["taches"]
        if t.get("objet_id") == decoche["id"] and t["etat"] in ("en_attente", "en_cours")
    ]
    attendu(
        not en_file,
        f"la commande de « {decoche['nom']} » ne devrait plus attendre ni tourner : {_resume(en_file)}",
    )
    attendu(
        fin[0] == 54,
        f"aucun crédit ne devrait partir pour « {decoche['nom']} » : 54 crédits attendus (2 séries de 4 images à 12, "
        f"l'objet de « {autre['nom']} » à 30), la tuile « Crédits » en compte {fin[0]}",
    )
    depasse = [f"{moment} : {utilises} utilisés sur {prevus} prévus" for moment, utilises, prevus in vus if utilises > prevus]
    attendu(not depasse, f"la dépense du projet ne devrait jamais dépasser la prévision : {depasse}")

    # « Remettre dans le projet » ne lance rien.
    r = _cliquer(atelier, remettre)
    attendu(r.code == 200, f"« {REMETTRE} » sur « {decoche['nom']} » devrait être accepté : {r!r}")
    atelier.un_tour()
    encore = _commandes(atelier)
    attendu(
        encore == 1,
        f"« {REMETTRE} » ne devrait rien commander à Meshy pour « {decoche['nom']} » : {encore} demande(s) d'objet "
        f"3D après un tour de plus (1 attendue)",
    )


@phrase(
    "F-27",
    "Dans un projet dont l'essai est accepté, « Remettre dans le projet » sur un objet retiré demande d'abord "
    "« L'essai accepté sera à refaire. » ; sans le oui, rien ne change ; confirmé, le projet revient à la "
    "Fabrication.",
    statut="validated",
)
def test_remettre_un_objet_retire_quand_l_essai_est_accepte_se_confirme(atelier):
    # Une panne de Blender : l'un des deux objets échoue à sa finition et est retiré du projet ; l'autre est fabriqué,
    # gardé, et l'essai du projet est accepté : le projet est au Jeu.
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id, _ = atelier.projet_a_valider(BESOIN, 2)
    lignes = atelier.fabrication(lot_id)["objets"]
    echouees = [o for o in lignes if (o.get("essai") or {}).get("etat") == "echec"]
    attendu(
        len(echouees) == 1 and len(lignes) == 2,
        f"un des deux objets devrait avoir échoué : {[(o['nom'], o['statut']) for o in lignes]}",
    )
    retire = {"id": echouees[0]["id"], "nom": echouees[0]["nom"]}
    garde = next(o for o in lignes if o["id"] != retire["id"])
    r = _cliquer(atelier, _bouton(echouees[0], RETIRER), confirme=True)
    attendu(r.code == 200, f"confirmé, « {RETIRER} » sur « {retire['nom']} » devrait être accepté : {r!r}")
    r = atelier.decider(lot_id, garde["id"], "garder")
    attendu(r.code == 200, f"« garder » sur « {garde['nom']} » devrait être accepté : {r!r}")
    r = atelier.appeler("POST", f"/lots/{lot_id}/essai/accepter")
    attendu(r.code == 200, f"« Récupérer pour mon jeu » devrait être accepté : {r!r}")
    atelier.travailler()
    etape = atelier.projet(lot_id)["libelle_etape"]
    attendu(etape == AU_JEU, f"l'essai accepté, le projet {lot_id} devrait être au Jeu (« {AU_JEU} ») : « {etape} »")

    ligne = _carte(atelier, lot_id, retire)
    remettre = _bouton(ligne, REMETTRE)
    attendu(
        ligne["statut"] == RETIRE and remettre is not None and remettre.get("post"),
        f"« {retire['nom']} » devrait être « {RETIRE} » avec « {REMETTRE} » : sa carte dit « {ligne['statut']} », "
        f"boutons {_boutons(ligne)}",
    )
    question = str(remettre.get("confirmation") or "")
    attendu(
        ESSAI_A_REFAIRE in question,
        f"dans un projet dont l'essai est accepté, « {REMETTRE} » devrait demander d'abord « {ESSAI_A_REFAIRE} » : "
        f"sa question dit « {question} »",
    )

    # Sans le oui : refusé, rien ne change.
    r = _cliquer(atelier, remettre)
    etape, ligne = atelier.projet(lot_id)["libelle_etape"], _carte(atelier, lot_id, retire)
    attendu(
        r.code == 409 and etape == AU_JEU and ligne["statut"] == RETIRE,
        f"sans le oui, « {REMETTRE} » devrait être refusé (409) et ne rien changer : l'app répond {r.code}, le "
        f"projet est à « {etape} », la carte de « {retire['nom']} » dit « {ligne['statut']} »",
    )

    # Confirmé : l'objet revient dans le projet, en échec, et le projet à la Fabrication.
    r = _cliquer(atelier, remettre, confirme=True)
    attendu(r.code == 200, f"confirmé, « {REMETTRE} » sur « {retire['nom']} » devrait être accepté : {r!r}")
    etape, ligne = atelier.projet(lot_id)["libelle_etape"], _carte(atelier, lot_id, retire)
    attendu(
        etape == A_LA_FABRICATION and ligne["statut"] == EN_ECHEC,
        f"confirmé, le projet {lot_id} devrait revenir à la Fabrication (« {A_LA_FABRICATION} ») et « {retire['nom']} » "
        f"être de nouveau « {EN_ECHEC} » : le projet est à « {etape} », sa carte dit « {ligne['statut']} »",
    )


# --- « Refaire · 30 crédits » envoyé deux fois en même temps ne se paie qu'une fois ----------------------------

# Ce que l'écran dit d'une erreur que l'app n'a pas rattrapée (une réponse 500).
ERREUR_INATTENDUE = "L'app a rencontré une erreur inattendue"


@phrase(
    "F-28",
    "Sur un objet en échec, deux « Refaire · 30 crédits » envoyés en même temps ne commandent qu'un objet : 30 crédits, "
    "une seule fabrication n° 2 ; aucun des deux envois ne répond « L'app a rencontré une erreur inattendue ».",
    statut="validated",
)
def test_refaire_30_credits_envoye_deux_fois_ne_commande_qu_un_objet(atelier):
    # Le fichier reçu de Meshy est tronqué pour de bon : l'objet finit en échec, et le refaire commande un autre objet.
    atelier.programmer("blender", "importer", tronque=True)
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    ligne = _carte(atelier, lot_id, objet)
    refaire = _bouton(ligne, REFAIRE_30)
    attendu(
        ligne["statut"] == EN_ECHEC and refaire is not None and refaire.get("post"),
        f"« {objet['nom']} » devrait être « {EN_ECHEC} » avec « {REFAIRE_30} » : sa carte dit {_dit(ligne)}, boutons "
        f"{_boutons(ligne)}",
    )
    avant, solde_avant, deja = _credits(atelier, lot_id), _solde(atelier), _commandes(atelier)

    # « Refaire · 30 crédits », cliqué au même instant dans deux onglets : chacun poste le bouton tel qu'il l'a reçu.
    reponses = atelier.en_meme_temps(
        "POST", str(refaire["post"]).removeprefix("/api"), json=refaire.get("corps") or None
    )
    atelier.travailler()

    defauts = []
    # Un refus clair (« déjà en cours de fabrication ») reste possible pour l'un des deux ; une erreur inattendue, non.
    if inattendues := [r for r in reponses if r.code >= 500]:
        defauts.append(f"aucun des deux envois ne devrait répondre « {ERREUR_INATTENDUE} » : {inattendues}")
    commandes, apres, solde_apres = _commandes(atelier), _credits(atelier, lot_id), _solde(atelier)
    histoire = _histoire(atelier, lot_id, objet)
    numeros = [h.get("numero") for h in histoire]
    if not (commandes == deja + 1 and apres - avant == 30 and solde_avant - solde_apres == 30 and numeros == [1, 2]):
        defauts.append(
            f"un seul objet devrait être commandé, 30 crédits, une seule fabrication n° 2 : Meshy a reçu "
            f"{commandes - deja} demande(s) d'objet 3D ; le projet compte {avant} crédits avant, {apres} après ; Meshy "
            f"en a {solde_avant} restants avant, {solde_apres} après ; son histoire dit {_raconte(histoire)} (les "
            f"envois : {reponses})"
        )
    attendu(
        not defauts,
        f"« {REFAIRE_30} » envoyé deux fois en même temps sur « {objet['nom']} » : " + " ; ".join(defauts),
    )


# --- une relance automatique attend sous le plafond Meshy ; les nouvelles tentatives d'un travail ---------------

# « Plafond Meshy », dans la carte de Meshy de Réglages.
PLAFOND_MESHY = "plafond_mensuel_credits"
# La carte d'un objet dont le nouvel objet à commander passerait le plafond Meshy du mois.
PLAFOND_ATTEINT = "Plafond Meshy atteint : 50 crédits ce mois · Réglages"
CONTROLE_RATE = "Accessor element out of range (erreur programmée)"
# Assez de tours du travail de fond pour mener deux fois un objet fait par IA de Meshy aux rendus.
TOURS = 20


def _regler_plafond_meshy(atelier, credits: int) -> None:
    """Réglages · Meshy · « Plafond Meshy » : ce nombre de crédits, enregistré, les autres réglages tels quels."""
    reglages = atelier.lire("/reglages")
    reglages["services"]["meshy"][PLAFOND_MESHY] = credits
    atelier.appeler("PUT", "/reglages", 200, json=reglages)


def _tant_qu_il_y_a_a_prendre(atelier) -> None:
    """Le travail de fond tourne tant qu'il prend quelque chose ; ce qui reste en file y attend (un plafond relevé), et
    le scénario regarde l'app sans exiger, comme travailler(), que tout soit fini."""
    for _ in range(TOURS):
        if not atelier.un_tour():
            return
    ko(f"le travail de fond prend encore des travaux après {TOURS} tours : il tourne en rond")


@phrase(
    "F-29",
    "Plafond Meshy à 50 crédits : un objet fait par IA, ses images et son premier objet payés (42 crédits), rate ses "
    "contrôles ; le nouvel objet ferait passer le mois au-dessus du plafond, alors rien n'est commandé : sa carte dit "
    "« Plafond Meshy atteint : 50 crédits ce mois · Réglages », sans être « En échec » ni compter de tentative, même "
    "dix minutes plus tard ; le plafond relevé à 100, l'app commande seule le nouvel objet (30 crédits), et il arrive "
    "à la Validation prêt à garder.",
    statut="validated",
)
def test_une_relance_automatique_attend_sous_le_plafond_meshy(atelier):
    atelier.nous_sommes_le("2026-12-14 10:00")
    # Comme F-03 : le 1er objet reçu rate ses contrôles, le suivant les passe.
    atelier.programmer("gltf_validator", "valider", erreurs=[CONTROLE_RATE])
    _regler_plafond_meshy(atelier, 50)
    lot_id, objet = _ia_au_look(atelier)
    atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)
    _tant_qu_il_y_a_a_prendre(atelier)

    def attend(quand: str) -> None:
        """Le nouvel objet attend le plafond : rien de plus n'est commandé, la carte le dit, rien n'a échoué."""
        commandes, credits, ligne = _commandes(atelier), _credits(atelier, lot_id), _carte(atelier, lot_id, objet)
        taches = atelier.fabrication(lot_id)["taches"]
        defauts = []
        if commandes != 1 or credits != 42:
            defauts.append(
                f"rien ne devrait être commandé : Meshy a reçu {commandes} demande(s) d'objet 3D, le projet compte "
                f"{credits} crédits (42 attendus : 4 images et le premier objet)"
            )
        if PLAFOND_ATTEINT not in (ligne.get("statut"), ligne.get("detail")):
            defauts.append(f"sa carte devrait dire « {PLAFOND_ATTEINT} » : elle dit {_dit(ligne)}")
        if ligne.get("statut") == EN_ECHEC or ligne.get("en_echec"):
            defauts.append(f"il ne devrait pas être « {EN_ECHEC} » : sa carte dit {_dit(ligne)}")
        if comptees := [t for t in taches if t["etat"] == "echouee" or t["tentatives"] > 1]:
            defauts.append(f"aucune tentative ne devrait être comptée : {_resume(comptees)}")
        attendu(
            not defauts,
            f"{quand}, le nouvel objet de « {objet['nom']} » passerait le plafond Meshy de 50 crédits (42 dépensés, 30 "
            "de plus) : " + " ; ".join(defauts),
        )

    attend("les contrôles ratés")
    # Dix minutes plus tard, le travail de fond a tourné encore.
    atelier.nous_sommes_le("2026-12-14 10:10")
    _tant_qu_il_y_a_a_prendre(atelier)
    attend("dix minutes plus tard")

    # Réglages · « Plafond Meshy » : 100. Un peu plus tard, le travail de fond a fini ce qu'il avait à faire.
    _regler_plafond_meshy(atelier, 100)
    atelier.nous_sommes_le("2026-12-14 10:20")
    atelier.travailler()
    commandes, credits = _commandes(atelier), _credits(atelier, lot_id)
    essai = _carte(atelier, lot_id, objet)["essai"] or {}
    attendu(
        commandes == 2 and credits == 72 and essai.get("numero") == 2 and essai.get("etat") == "pret",
        f"le plafond relevé à 100, l'app devrait commander seule le nouvel objet (30 crédits), sa fabrication n° 2 : "
        f"Meshy a reçu {commandes} demande(s) d'objet 3D, le projet compte {credits} crédits (72 attendus), "
        f"fabrication {essai!r}",
    )
    _pret_a_garder(atelier, lot_id, objet)
    taches = atelier.fabrication(lot_id)["taches"]
    comptees = [t for t in taches if t["etat"] == "echouee" or (t["etat"] == "terminee" and t["tentatives"] != 1)]
    attendu(
        not comptees,
        f"l'attente du plafond ne devrait compter aucune tentative : chaque travail du projet tourne une fois, "
        f"{_resume(comptees)}",
    )


@phrase(
    "F-30",
    "Les nouvelles tentatives d'un travail ne dépendent pas des relances automatiques : réglées à 0, un Blender qui "
    "dépasse son délai à chaque tentative de la finition d'un objet fait par IA le fait quand même finir « En échec » "
    "avec « Blender a mis trop de temps, 4 fois de suite · Refaire ».",
    statut="validated",
)
def test_les_nouvelles_tentatives_d_un_travail_ne_dependent_pas_des_relances_automatiques(atelier):
    # Réglages · Relances automatiques : 0, enregistré.
    reglages = atelier.lire("/reglages")
    reglages["files"]["relances_max"] = 0
    atelier.appeler("PUT", "/reglages", 200, json=reglages)
    # Un délai dépassé par tentative de la finition (1 + 3 reprises de la file), comme F-10.
    for _ in range(4):
        atelier.programmer("blender", "finir", erreur=DELAI_DEPASSE)
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]

    finir = atelier.appels("blender", "finir")
    ligne = _carte(atelier, lot_id, objet)
    attendu(
        len(finir) == 4 and ligne["statut"] == EN_ECHEC and ligne.get("detail") == TROP_LONG,
        f"les relances automatiques réglées à 0, la finition de « {objet['nom']} » devrait garder ses 4 tentatives et "
        f"finir « {EN_ECHEC} » avec « {TROP_LONG} » : Blender a dépassé son délai {len(finir)} fois ; sa carte dit "
        f"{_dit(ligne)}",
    )
