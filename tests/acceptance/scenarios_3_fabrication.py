"""Fabrication : un objet lancé devient un fichier 3D fini, contrôlé et rendu, ou reste en échec. Pendant qu'elle
travaille, la carte de chaque objet dit où il en est, les crédits prévus suivent ce qui est commandé, et une
notification arrive dès qu'un objet est prêt."""

import hashlib
import re
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

from tests.acceptance.acceptance_banc import attendu, phrase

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
    """Les tâches comme l'écran Fabrication les liste : état, tentatives, erreur."""
    return (
        "; ".join(
            f"{t['type']} {t['etat']} en {t['tentatives']} tentative(s)"
            + (f" ({t['erreur']})" if t["erreur"] else "")
            for t in taches
        )
        or "aucune tâche"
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
        "fabrication n° 2" in source,
        f"la Validation devrait présenter « {objet['nom']} » en « fabrication n° 2 », elle dit "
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
    # Le fichier reçu de Meshy est un .glb tronqué : Blender ne l'ouvre pas, ni cette fois ni les suivantes.
    atelier.programmer("blender", "importer", tronque=True)
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    ouverts = atelier.appels("blender", "importer")
    attendu(ouverts, f"Blender devrait avoir essayé d'ouvrir le fichier reçu pour « {objet['nom']} »")
    abime = ouverts[0]["empreinte"]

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
    "« Choisir une autre image · 30 crédits » ; l'objet refait, la tâche échouée de sa fabrication n° 1 n'a plus "
    "« Relancer », et l'app refuse de la relancer.",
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
        "Réglages · File de tâches": atelier.lire("/worker/taches")["taches"],
    }
    relancent = [
        ecran for ecran, ts in listes.items() if any(t["id"] == tache and t.get("peut_relancer") for t in ts)
    ]
    attendu(
        not relancent,
        f"la tâche échouée de la fabrication n° 1 (n° {tache}) ne devrait plus proposer « Relancer » : "
        f"{relancent} le proposent",
    )
    r = atelier.appeler("POST", f"/taches/{tache}/relancer")
    attendu(
        r.code == 409,
        f"l'app devrait refuser de relancer la tâche échouée de la fabrication n° 1 (409) : {r!r}",
    )
    etat = atelier.lire(f"/taches/{tache}")["etat"]
    attendu(etat == "echouee", f"refusée, la tâche n° {tache} devrait rester échouée : elle est « {etat} »")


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
        lien.path == f"/lots/{lot_id}/generation" and parse_qs(lien.query).get("objet") == [str(objet["id"])],
        f"le fichier reçu abîmé, la notification devrait ouvrir la Fabrication du projet sur « {objet['nom']} » "
        f"(/lots/{lot_id}/generation?objet={objet['id']}) : lien {note.get('lien')!r}",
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
        if urlsplit(n.get("lien") or "").path == f"/lots/{lot_id}/revue"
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
        f"(/lots/{lot_id}/revue), sans attendre l'autre : {[n['titre'] for n in recues]} l'ouvre(nt) ; les dernières "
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
