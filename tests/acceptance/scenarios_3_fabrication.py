"""Fabrication : un objet lancé devient un fichier 3D fini, contrôlé et rendu, ou reste en échec."""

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
    "Quand un contrôle bloquant échoue sur un objet fait par IA, l'app ne le refait pas chez "
    "Meshy : elle joue les contrôles 4 fois en tout sur le même fichier, puis l'objet reste en "
    "échec à la Fabrication.",
)
def test_un_controle_bloquant_en_echec_rejoue_les_controles(atelier):
    # Plus de réponses en erreur que de passages attendus : c'est l'app qui s'arrête, pas la
    # doublure.
    for _ in range(6):
        atelier.programmer(
            "gltf_validator",
            "valider",
            erreurs=["Accessor element out of range (erreur programmée)"],
        )
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]

    controles = atelier.appels("gltf_validator", "valider")
    attendu(
        len(controles) == 4,
        f"les contrôles de « {objet['nom']} » devraient passer 4 fois, glTF-Validator a été "
        f"lancé {len(controles)} fois",
    )
    # Même chemin complet et même contenu : ni un autre fichier du même nom, ni un fichier réécrit.
    passages = {(a.get("chemin"), a.get("empreinte")) for a in controles}
    chemin, empreinte = next(iter(passages)) if len(passages) == 1 else (None, None)
    attendu(
        chemin and empreinte,
        f"les contrôles devraient relire le même fichier, inchangé ; chemins et empreintes lus : "
        f"{sorted(passages, key=str)}",
    )
    finitions = len(atelier.appels("blender", "finir"))
    attendu(
        finitions == 1,
        f"« {objet['nom']} » ne devrait passer qu'une fois par la finition de Blender (le fichier "
        f"contrôlé n'est pas refait) : {finitions} finition(s)",
    )
    meshy = _taches(atelier, lot_id, "generer_ia")
    attendu(
        len(meshy) == 1,
        f"« {objet['nom']} » ne devrait pas être refait chez Meshy : {_resume(meshy)}",
    )
    objets_3d = len(atelier.demandes_meshy("3d"))
    attendu(
        objets_3d == 1,
        f"Meshy ne devrait avoir reçu qu'une demande d'objet 3D pour « {objet['nom']} » : "
        f"{objets_3d} demande(s)",
    )
    imports = len(atelier.appels("blender", "importer"))
    attendu(
        imports == 1,
        f"un seul objet reçu de Meshy devrait être importé dans Blender : {imports} import(s)",
    )
    credits = _credits(atelier, lot_id)
    attendu(
        credits == 42,
        f"aucun crédit de plus que la première fabrication (42 en tout) : {credits}",
    )
    finition = _taches(atelier, lot_id, "finir_ia")
    attendu(
        len(finition) == 1 and finition[0]["etat"] == "echouee" and finition[0]["tentatives"] == 4,
        f"la finition de « {objet['nom']} » devrait échouer après 4 tentatives : "
        f"{_resume(finition)}",
    )
    ligne = _ligne(atelier, lot_id, objet)
    essai = ligne["essai"] or {}
    attendu(
        essai.get("numero") == 1 and essai.get("etat") == "echec",
        f"l'essai n° 1 de « {objet['nom']} » devrait être en échec : {ligne['essai']!r}",
    )
    attendu(
        ligne["statut"].startswith("Échec à l'étape Tests"),
        f"l'écran Fabrication devrait dire « Échec à l'étape Tests… » pour « {objet['nom']} », "
        f"il dit « {ligne['statut']} »",
    )
    a_valider = atelier.validation(lot_id)["resume"]["a_valider"]
    attendu(a_valider == 0, f"rien ne devrait être à valider, la Validation en compte {a_valider}")
    projet = atelier.projet(lot_id)
    attendu(
        projet["etape"] == 3,
        f"le projet devrait rester à l'étape 3 (Fabrication), il est à l'étape {projet['etape']}",
    )


@phrase(
    "F-04",
    "Après une panne de Blender à la finition d'un objet fait par IA, « Refaire » commande un "
    "nouvel objet à Meshy (30 crédits de plus) au lieu de reprendre celui déjà reçu.",
    statut="rejected",
    note="Nohé, 4 déc. 2026 : « Refaire » doit réutiliser l'objet déjà reçu de Meshy ; Blender "
    "recommence avec lui, aucun crédit dépensé.",
)
def test_refaire_apres_une_panne_de_finition_recommande_a_meshy(atelier):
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
    atelier.appeler("POST", f"/lots/{lot_id}/fabriquer", 202, json={"objet_id": objet["id"]})
    atelier.travailler()
    meshy = _taches(atelier, lot_id, "generer_ia")
    attendu(
        len(meshy) == 2 and all(t["etat"] == "terminee" for t in meshy),
        f"« Refaire » devrait commander un nouvel objet à Meshy : {_resume(meshy)}",
    )
    apres = _credits(atelier, lot_id)
    attendu(
        apres - avant == 30,
        f"le nouvel objet de « {objet['nom']} » devrait coûter 30 crédits : "
        f"{avant} avant, {apres} après",
    )
    imports = len(atelier.appels("blender", "importer"))
    attendu(
        imports == 2,
        f"le nouvel objet reçu de Meshy devrait être importé dans Blender : {imports} import(s)",
    )
    essai = _ligne(atelier, lot_id, objet)["essai"] or {}
    attendu(
        essai.get("numero") == 2 and essai.get("etat") == "pret",
        f"l'essai n° 2 de « {objet['nom']} » devrait être prêt : {essai!r}",
    )
