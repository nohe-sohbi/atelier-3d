"""Créer et Objets : un besoin devient un projet et sa liste d'objets, validée avant le Look."""

from tests.acceptance.acceptance_banc import attendu, phrase

THEME = "Créer et Objets"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."


@phrase(
    "O-01",
    "Créer un projet à partir d'un besoin l'ouvre à l'étape Objets avec la liste d'objets "
    "proposée par Claude, marquée simulée tant que Claude est en mode simulé.",
)
def test_creer_un_projet_ouvre_la_liste_proposee(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    projet = atelier.projet(lot_id)
    attendu(
        projet["etape"] == 1,
        f"le projet {lot_id} devrait être à l'étape 1 (Objets), il est à l'étape {projet['etape']}",
    )
    attendu(
        projet["libelle_etape"] == "Étape 1 sur 6 · Objets",
        "l'en-tête du projet devrait dire « Étape 1 sur 6 · Objets », "
        f"il dit « {projet['libelle_etape']} »",
    )
    liste = atelier.objets(lot_id)
    attendu(
        (liste["proposition"] or {}).get("etat") == "terminee",
        f"la proposition de Claude pour le projet {lot_id} devrait être terminée : "
        f"{liste['proposition']!r}",
    )
    attendu(
        liste["objets"],
        f"la liste du projet {lot_id} devrait contenir les objets proposés, elle est vide",
    )
    attendu(
        liste["simule"] is True,
        f"la liste du projet {lot_id} devrait être marquée simulée (Claude est en mode simulé), "
        f"elle ne l'est pas : simule = {liste['simule']!r}",
    )


@phrase(
    "O-02",
    "La liste ne se valide pas tant qu'un objet coché est « à créer » (aucun script ne sait "
    "le fabriquer) : l'app refuse et nomme ces objets.",
)
def test_la_liste_refuse_un_objet_coche_a_creer(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    a_creer = [
        o
        for o in atelier.objets(lot_id)["objets"]
        if not o["retire"] and o["voie"] == "a_creer"
    ]
    attendu(
        len(a_creer) >= 2,
        "la liste proposée devrait cocher au moins 2 objets « à créer », "
        f"elle en coche {len(a_creer)}",
    )

    r = atelier.valider_objets(lot_id)
    attendu(
        r.code == 409,
        f"valider la liste devrait être refusé (409), l'app répond : {r!r}",
    )
    message = str(r.corps)
    for o in a_creer:
        attendu(
            o["nom"] in message,
            f"le refus devrait nommer l'objet « à créer » « {o['nom']} », il dit : {message}",
        )
    projet = atelier.projet(lot_id)
    attendu(
        projet["etape"] == 1,
        "après le refus, le projet devrait rester à l'étape 1 (Objets), "
        f"il est à l'étape {projet['etape']}",
    )
    deplaces = [
        o["nom"] for o in atelier.objets(lot_id)["objets"] if o["etape"] != "brief"
    ]
    attendu(
        not deplaces,
        f"après le refus, aucun objet ne devrait quitter la liste : {deplaces}",
    )

    # Décoché, un objet « à créer » ne bloque plus et n'est plus nommé ;
    # le refus tient tant qu'il en reste un coché.
    decoche, reste = a_creer[0], a_creer[1:]
    atelier.modifier_objet(lot_id, decoche["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(
        r.code == 409,
        f"avec encore {len(reste)} objet(s) « à créer » coché(s), "
        f"valider devrait être refusé (409) : {r!r}",
    )
    message = str(r.corps)
    attendu(
        decoche["nom"] not in message,
        f"le refus ne devrait plus nommer « {decoche['nom']} », décoché ; il dit : {message}",
    )
    for o in reste:
        attendu(
            o["nom"] in message,
            f"le refus devrait nommer « {o['nom']} », il dit : {message}",
        )

    # Plus aucun « à créer » coché : la liste se valide.
    for o in reste:
        atelier.modifier_objet(lot_id, o["id"], voie="ia")
    r = atelier.valider_objets(lot_id)
    attendu(
        r.code == 200,
        f"sans objet « à créer » coché, la liste du projet {lot_id} devrait se valider : {r!r}",
    )
