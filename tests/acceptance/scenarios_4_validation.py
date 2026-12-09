"""Validation : garder, jeter ou corriger chaque objet fabriqué ; le projet suit le moins avancé."""

from tests.acceptance.acceptance_banc import attendu, phrase

THEME = "Validation"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."


def _etat(atelier, lot_id: int, objet: dict) -> str:
    return next(
        o["etat"]
        for o in atelier.validation(lot_id)["objets"]
        if o["id"] == objet["id"]
    )


def _etape(atelier, lot_id: int, numero: int, libelle: str) -> None:
    projet = atelier.projet(lot_id)
    attendu(
        projet["etape"] == numero and projet["libelle_etape"] == libelle,
        f"le projet {lot_id} devrait être à « {libelle} », il est à « {projet['libelle_etape']} »",
    )


def _credits(atelier, lot_id: int) -> int:
    """Les crédits Meshy que l'écran Fabrication montre pour le projet."""
    return atelier.fabrication(lot_id)["tuiles"]["credits_utilises"]


@phrase(
    "V-01",
    "Quand chaque objet fabriqué est gardé ou jeté, le projet passe à l'étape Essai ; annuler une "
    "de ces décisions le ramène à la Validation.",
)
def test_tout_decide_passe_a_l_essai_et_annuler_ramene_a_la_validation(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 2)
    garde, jete = objets[0], objets[1]

    r = atelier.decider(lot_id, garde["id"], "garder")
    attendu(r.code == 200, f"garder « {garde['nom']} » devrait être accepté : {r!r}")
    _etape(atelier, lot_id, 4, "Étape 4 sur 6 · Validation")  # un objet reste à décider

    r = atelier.decider(lot_id, jete["id"], "jeter", motif="hors_style")
    attendu(r.code == 200, f"jeter « {jete['nom']} » devrait être accepté : {r!r}")
    _etape(atelier, lot_id, 5, "Étape 5 sur 6 · Essai")
    attendu(
        atelier.validation(lot_id)["termine"] is True,
        "la Validation devrait se dire terminée quand chaque objet est gardé ou jeté",
    )

    r = atelier.decider(lot_id, jete["id"], "annuler")
    attendu(
        r.code == 200,
        f"annuler le jet de « {jete['nom']} » devrait être accepté : {r!r}",
    )
    etat = _etat(atelier, lot_id, jete)
    attendu(
        etat == "a_valider",
        f"« {jete['nom']} » devrait redevenir à valider, il est « {etat} »",
    )
    _etape(atelier, lot_id, 4, "Étape 4 sur 6 · Validation")
    attendu(
        atelier.validation(lot_id)["termine"] is False,
        "la Validation ne devrait plus se dire terminée après l'annulation",
    )


@phrase(
    "V-02",
    "Corriger un objet fait par IA le renvoie au Look avec 4 nouvelles images (12 crédits), "
    "dessinées d'après une consigne qui reprend tes remarques.",
)
def test_corriger_renvoie_au_look_avec_4_nouvelles_images(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    avant = _credits(atelier, lot_id)
    remarques = ("les anses sont trop fines", "plus de patine")
    deja = len(atelier.demandes_meshy("image"))

    r = atelier.decider(
        lot_id, objet["id"], "corriger", notes=[remarques[0]], texte=remarques[1]
    )
    attendu(r.code == 200, f"corriger « {objet['nom']} » devrait être accepté : {r!r}")
    atelier.travailler()

    vue = next(
        (o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None
    )
    attendu(
        vue is not None and vue["etape"] == "references",
        f"« {objet['nom']} » devrait être revenu au Look",
    )
    nouvelles = [
        p for p in vue["propositions"] if p["serie"] == 2 and p["genre"] == "image"
    ]
    attendu(
        vue["series"] == 2 and len(nouvelles) == 4,
        f"« {objet['nom']} » devrait avoir une 2e série de 4 images au Look : "
        f"série {vue['series']}, {len(nouvelles)} image(s) dans la série 2",
    )
    consigne = vue["consigne"] or ""
    for remarque in remarques:
        attendu(
            remarque in consigne,
            f"la consigne de « {objet['nom']} » devrait reprendre « {remarque} », "
            f"elle dit : {consigne}",
        )
    # Ce que Meshy a reçu pour la 2e série : les demandes d'images arrivées après « Corriger ».
    recues = atelier.demandes_meshy("image")[deja:]
    attendu(
        len(recues) == 4,
        f"Meshy devrait avoir reçu 4 demandes d'images après la correction de « {objet['nom']} », "
        f"il en a reçu {len(recues)}",
    )
    for i, demande in enumerate(recues, start=1):
        for remarque in remarques:
            attendu(
                remarque in demande["prompt"],
                f"la demande d'image n° {i} de la série 2 envoyée à Meshy devrait reprendre "
                f"« {remarque} », elle dit : {demande['prompt']}",
            )
    apres = _credits(atelier, lot_id)
    attendu(
        apres - avant == 12,
        f"les 4 nouvelles images de « {objet['nom']} » devraient coûter 12 crédits : "
        f"{avant} avant, {apres} après",
    )


@phrase(
    "V-03",
    "Un projet est à l'étape de son objet le moins avancé : corriger un objet ramène tout le "
    "projet au Look, même si les autres sont gardés.",
)
def test_corriger_un_objet_ramene_le_projet_au_look(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 2)
    garde, corrige = objets[0], objets[1]

    r = atelier.decider(lot_id, garde["id"], "garder")
    attendu(r.code == 200, f"garder « {garde['nom']} » devrait être accepté : {r!r}")
    r = atelier.decider(lot_id, corrige["id"], "corriger", texte="plus de patine")
    attendu(
        r.code == 200, f"corriger « {corrige['nom']} » devrait être accepté : {r!r}"
    )
    atelier.travailler()

    _etape(atelier, lot_id, 2, "Étape 2 sur 6 · Look")
    etat = _etat(atelier, lot_id, garde)
    attendu(
        etat == "garde", f"« {garde['nom']} » devrait rester gardé, il est « {etat} »"
    )
    etat = _etat(atelier, lot_id, corrige)
    attendu(
        etat == "look", f"« {corrige['nom']} » devrait être au Look, il est « {etat} »"
    )
