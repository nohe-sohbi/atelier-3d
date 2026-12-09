"""Fabrication : un objet lancé devient un fichier 3D fini, contrôlé et rendu, ou reste en échec."""

import hashlib

from tests.acceptance.acceptance_banc import attendu, phrase

THEME = "Fabrication"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."


def _credits(atelier, lot_id: int) -> int:
    """Les crédits Meshy que l'écran Fabrication montre pour le projet."""
    return atelier.fabrication(lot_id)["tuiles"]["credits_utilises"]


def _au_look_avec(atelier, voie: str) -> tuple[int, dict]:
    """Un projet où seul le premier objet de la voie demandée reste coché ; sa liste validée, il
    attend au Look."""
    lot_id = atelier.creer_projet(BESOIN)["id"]
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    objet = next((o for o in coches if o["voie"] == voie), None)
    attendu(
        objet is not None, f"la liste proposée devrait avoir un objet en voie {voie!r}"
    )
    for o in coches:
        if o["id"] != objet["id"]:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    return lot_id, objet


def _choisir_la_premiere(atelier, lot_id: int, objet: dict) -> None:
    vue = next(
        (o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None
    )
    attendu(
        vue and vue["propositions"],
        f"« {objet['nom']} » devrait avoir des propositions",
    )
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
    return next(
        o for o in atelier.fabrication(lot_id)["objets"] if o["id"] == objet["id"]
    )


def _pret_a_garder(atelier, lot_id: int, objet: dict) -> None:
    """À la Validation : à valider, verdict « Prêt à garder », 5 vues, une planche et le modèle."""
    o = next(
        (x for x in atelier.validation(lot_id)["objets"] if x["id"] == objet["id"]),
        None,
    )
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
    attendu(
        r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}"
    )
    meshy = [t for t in _taches(atelier, lot_id, "generer_ia") if t["file"] == "meshy"]
    blender = [
        t for t in _taches(atelier, lot_id, "finir_ia") if t["file"] == "blender"
    ]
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
    attendu(
        r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}"
    )
    blender = [
        t for t in _taches(atelier, lot_id, "fabriquer_code") if t["file"] == "blender"
    ]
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
    attendu(
        credits == 0, f"un objet fait par script ne coûte rien : {credits} crédit(s)"
    )


@phrase(
    "F-03",
    "Quand un contrôle bloquant échoue sur un objet fait par IA, l'app en commande un nouveau à "
    "Meshy (30 crédits) ; s'il passe les contrôles, il arrive à la Validation prêt à garder.",
    statut="validated",
)
def test_un_controle_bloquant_en_echec_recommande_un_objet_a_meshy(atelier):
    # Une seule réponse en erreur : le 1er objet reçu échoue aux contrôles, le suivant les passe.
    atelier.programmer(
        "gltf_validator",
        "valider",
        erreurs=["Accessor element out of range (erreur programmée)"],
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
        len(generations) == 2
        and len(finitions) == 2
        and generations[1]["id"] > finitions[0]["id"],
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
        f"l'essai n° 2 de « {objet['nom']} » devrait être prêt : {essai!r}",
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
    "déjà reçu de Meshy : l'essai n° 2 arrive à la Validation prêt à garder, sans crédit de plus.",
    statut="validated",
)
def test_refaire_apres_une_panne_de_finition_reprend_l_objet_recu(atelier):
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]

    finition = _taches(atelier, lot_id, "finir_ia")
    attendu(
        len(finition) == 1
        and finition[0]["etat"] == "echouee"
        and finition[0]["tentatives"] == 1,
        f"la finition de « {objet['nom']} » devrait échouer dès la 1re tentative : "
        f"{_resume(finition)}",
    )
    ligne = _ligne(atelier, lot_id, objet)
    attendu(
        ligne["statut"].startswith("Échec à l'étape Finition"),
        f"l'écran Fabrication devrait dire « Échec à l'étape Finition… » pour « {objet['nom']} », "
        f"il dit « {ligne['statut']} »",
    )
    attendu(
        ligne["peut_fabriquer"] and ligne["essai"],
        f"l'écran Fabrication devrait proposer « Refaire » pour « {objet['nom']} » : "
        f"peut_fabriquer {ligne['peut_fabriquer']!r}, essai {ligne['essai']!r}",
    )
    avant = _credits(atelier, lot_id)

    # « Refaire (essai 2) » de l'écran Fabrication.
    atelier.appeler(
        "POST", f"/lots/{lot_id}/fabriquer", 202, json={"objet_id": objet["id"]}
    )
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
        f"l'essai n° 2 de « {objet['nom']} » devrait être prêt : {essai!r}",
    )
    _pret_a_garder(atelier, lot_id, objet)
    valide = next(
        o for o in atelier.validation(lot_id)["objets"] if o["id"] == objet["id"]
    )
    source = valide["source"] or ""
    attendu(
        "fabrication n° 2" in source,
        f"la Validation devrait présenter « {objet['nom']} » en « fabrication n° 2 », elle dit "
        f"« {source} »",
    )


@phrase(
    "F-05",
    "Si les contrôles bloquants échouent encore après 3 nouveaux objets commandés à Meshy, l'app "
    "s'arrête : l'objet reste en échec à la Fabrication, avec le motif « après 3 relances "
    "automatiques ».",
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
    motif = "après 3 relances automatiques"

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
        f"l'essai n° 4 de « {objet['nom']} » devrait être le dernier, en échec : {essai!r}",
    )
    attendu(
        motif in (essai.get("erreur") or ""),
        f"l'échec de « {objet['nom']} » devrait dire « {motif} », il dit : {essai.get('erreur')!r}",
    )
    finitions = sorted(_taches(atelier, lot_id, "finir_ia"), key=lambda t: t["id"])
    derniere = finitions[-1] if finitions else {}
    attendu(
        derniere.get("etat") == "echouee" and motif in (derniere.get("erreur") or ""),
        f"la dernière finition de « {objet['nom']} » devrait échouer avec « {motif} » : "
        f"{_resume(finitions[-1:])}",
    )
    attendu(
        ligne["statut"].startswith("Échec"),
        f"l'écran Fabrication devrait montrer « {objet['nom']} » en échec : « {ligne['statut']} »",
    )
    credits = _credits(atelier, lot_id)
    attendu(
        credits == 12 + 4 * 30,
        f"4 images (12 crédits) puis 4 objets 3D (30 chacun) : 132 crédits attendus, "
        f"l'écran Fabrication en compte {credits}",
    )
    a_valider = atelier.validation(lot_id)["resume"]["a_valider"]
    attendu(
        a_valider == 0,
        f"rien ne devrait être à valider, la Validation en compte {a_valider}",
    )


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
        ligne["peut_rechoisir"],
        f"l'écran Fabrication devrait proposer « Choisir une autre image » pour « {objet['nom']} » "
        f"après la panne : {ligne['statut']}",
    )
    avant = _credits(atelier, lot_id)

    # « Choisir une autre image » de l'écran Fabrication : l'objet revient au Look.
    atelier.appeler("POST", f"/lots/{lot_id}/objets/{objet['id']}/rouvrir", 200)
    vue = next(
        (o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None
    )
    attendu(vue is not None, f"« {objet['nom']} » devrait être revenu au Look")
    ancienne = next(
        (p for p in vue["propositions"] if p["id"] == vue["choix_id"]), None
    )
    nouvelle = next(
        (p for p in vue["propositions"] if p["id"] != vue["choix_id"]), None
    )
    attendu(
        ancienne and nouvelle,
        f"le Look devrait montrer l'image choisie de « {objet['nom']} » et une autre",
    )
    r = atelier.choisir_look(lot_id, objet["id"], nouvelle["id"])
    attendu(r.code == 200, f"choisir une autre image devrait être accepté : {r!r}")
    r = atelier.lancer_fabrication(lot_id)
    attendu(
        r.code == 202, f"la fabrication du projet {lot_id} devrait se relancer : {r!r}"
    )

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
    etat = next(
        o["etat"]
        for o in atelier.validation(lot_id)["objets"]
        if o["id"] == objet["id"]
    )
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
        ligne["peut_fabriquer"] and ligne["essai"],
        f"l'écran Fabrication devrait proposer « Refaire » pour « {objet['nom']} » : "
        f"peut_fabriquer {ligne['peut_fabriquer']!r}, essai {ligne['essai']!r}",
    )
    avant = _credits(atelier, lot_id)

    # « Refaire » de l'écran Fabrication.
    atelier.appeler(
        "POST", f"/lots/{lot_id}/fabriquer", 202, json={"objet_id": objet["id"]}
    )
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
        f"l'essai n° 2 de « {objet['nom']} » devrait être prêt : {essai!r}",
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
    # L'essai 1 s'arrête à la finition, avant les contrôles ; l'essai repris et tous les suivants
    # ratent les contrôles. Plus de réponses en erreur que de passages possibles : c'est l'app qui
    # s'arrête, pas la doublure.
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
        ligne["statut"].startswith("Échec à l'étape Finition")
        and ligne["peut_fabriquer"],
        f"après la panne, l'écran Fabrication devrait proposer « Refaire » pour "
        f"« {objet['nom']} » : « {ligne['statut']} », peut_fabriquer {ligne['peut_fabriquer']!r}",
    )

    # « Refaire » de l'écran Fabrication : un lancement à la main.
    atelier.appeler(
        "POST", f"/lots/{lot_id}/fabriquer", 202, json={"objet_id": objet["id"]}
    )
    atelier.travailler()
    motif = "après 3 relances automatiques"
    commandes = atelier.appels("meshy", "image_vers_3d")
    attendu(
        len(commandes) == 4,
        f"après « Refaire », 3 nouveaux objets devraient être commandés à Meshy avant l'arrêt : "
        f"4 demandes d'objet 3D attendues en tout (1 d'origine, 3 relances), "
        f"{len(commandes)} reçue(s)",
    )
    essai = _ligne(atelier, lot_id, objet)["essai"] or {}
    attendu(
        essai.get("numero") == 5 and essai.get("etat") == "echec",
        f"l'essai n° 5 de « {objet['nom']} » devrait être le dernier, en échec : {essai!r}",
    )
    attendu(
        motif in (essai.get("erreur") or ""),
        f"l'échec de « {objet['nom']} » devrait dire « {motif} », il dit : {essai.get('erreur')!r}",
    )
    credits = _credits(atelier, lot_id)
    attendu(
        credits == 12 + 4 * 30,
        f"4 images (12 crédits) puis 4 objets 3D (30 chacun) : 132 crédits attendus, "
        f"l'écran Fabrication en compte {credits}",
    )
    a_valider = atelier.validation(lot_id)["resume"]["a_valider"]
    attendu(
        a_valider == 0,
        f"rien ne devrait être à valider, la Validation en compte {a_valider}",
    )
