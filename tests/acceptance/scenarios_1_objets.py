"""Créer et Objets : un besoin devient un projet et sa liste d'objets, validée avant le Look."""

import re

from tests.acceptance.acceptance_banc import attendu, phrase

THEME = "Créer et Objets"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."
# Un second style, créé dans Styles d'après les budgets du style par défaut : une autre famille de styles.
AUTRE_STYLE = "Médiéval rustique"
PALETTE_MEDIEVALE = {
    "brun": "#6B4A2B",
    "ocre": "#C9A15A",
    "gris": "#7D7D7D",
    "vert": "#4F6B3A",
    "rouge": "#8C2F2B",
    "bleu": "#3C5A7D",
    "creme": "#E8DCC0",
    "noir": "#222222",
}


def _autre_style(atelier, style: dict) -> dict:
    """« Médiéval rustique », créé d'après les budgets de `style`, sa planche dessinée, une image gardée, puis
    validé : un style prêt à l'emploi, d'une autre famille que `style`."""
    r = atelier.appeler(
        "POST",
        "/styles",
        json={"nom": AUTRE_STYLE, "palette": PALETTE_MEDIEVALE, "budgets_depuis": style.get("id")},
    )
    attendu(r.code == 201, f"le style « {AUTRE_STYLE} » devrait se créer : {r!r}")
    style_id = r.corps["id"]
    atelier.appeler("POST", f"/styles/{style_id}/planche", 202)
    atelier.travailler()
    planche = atelier.lire(f"/styles/{style_id}").get("planche") or []
    attendu(
        planche, f"la planche du style « {AUTRE_STYLE} » devrait avoir ses images : {planche!r}"
    )
    atelier.appeler(
        "PUT", f"/styles/{style_id}/planche/{planche[0]['id']}", 200, json={"gardee": True}
    )
    autre = atelier.appeler("POST", f"/styles/{style_id}/valider", 200).corps
    attendu(
        autre.get("racine_id") != style.get("racine_id"),
        f"« {AUTRE_STYLE} » devrait être un autre style que « {style.get('nom')} », pas une de ses versions : "
        f"famille {autre.get('racine_id')!r} et {style.get('racine_id')!r}",
    )
    return autre


def _projet_et_sa_demande(atelier, style_id: int | None = None) -> tuple[int, str]:
    """« Créer » un projet, et la demande de liste que Claude reçoit pour lui (messages système et utilisateur)."""
    deja = len(atelier.demandes_claude("completer_json"))
    lot_id = atelier.creer_projet(BESOIN, style_id=style_id)["id"]
    demandes = atelier.demandes_claude("completer_json")[deja:]
    attendu(
        len(demandes) == 1,
        f"créer le projet {lot_id} devrait demander sa liste à Claude une fois : {len(demandes)} demande(s)",
    )
    return lot_id, f"{demandes[0]['system']}\n{demandes[0]['user']}"


def _fin(texte: str) -> str:
    """La fin d'une demande à Claude, pour un message d'échec lisible."""
    return repr(texte if len(texte) <= 600 else "…" + texte[-600:])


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
        o for o in atelier.objets(lot_id)["objets"] if not o["retire"] and o["voie"] == "a_creer"
    ]
    attendu(
        len(a_creer) >= 2,
        "la liste proposée devrait cocher au moins 2 objets « à créer », "
        f"elle en coche {len(a_creer)}",
    )

    r = atelier.valider_objets(lot_id)
    attendu(r.code == 409, f"valider la liste devrait être refusé (409), l'app répond : {r!r}")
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
    deplaces = [o["nom"] for o in atelier.objets(lot_id)["objets"] if o["etape"] != "brief"]
    attendu(not deplaces, f"après le refus, aucun objet ne devrait quitter la liste : {deplaces}")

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
        attendu(o["nom"] in message, f"le refus devrait nommer « {o['nom']} », il dit : {message}")

    # Plus aucun « à créer » coché : la liste se valide.
    for o in reste:
        atelier.modifier_objet(lot_id, o["id"], voie="ia")
    r = atelier.valider_objets(lot_id)
    attendu(
        r.code == 200,
        f"sans objet « à créer » coché, la liste du projet {lot_id} devrait se valider : {r!r}",
    )


@phrase(
    "O-03",
    "Un objet jeté avec un motif part avec la prochaine demande de liste à Claude pour un projet du même style : la "
    "demande cite son nom et son motif (« <nom> : Proportions ») ; un projet d'un autre style ne le reçoit pas.",
    statut="validated",
)
def test_un_objet_jete_avec_un_motif_part_avec_la_demande_de_liste_du_meme_style(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    jete = objets[0]
    r = atelier.decider(lot_id, jete["id"], "jeter", motif="proportions")
    attendu(
        r.code == 200, f"jeter « {jete['nom']} » pour ses proportions devrait être accepté : {r!r}"
    )
    style = atelier.projet(lot_id)["style"] or {}
    autre = _autre_style(atelier, style)
    cite = f"{jete['nom']} : Proportions"

    meme, demande = _projet_et_sa_demande(atelier)
    style_meme = atelier.projet(meme)["style"] or {}
    attendu(
        style_meme.get("id") == style.get("id"),
        f"le projet {meme}, créé sans choisir de style, devrait suivre « {style.get('nom')} » comme le projet "
        f"{lot_id} : il suit « {style_meme.get('nom')} »",
    )
    attendu(
        cite in demande,
        f"la demande de liste du projet {meme}, du même style (« {style.get('nom')} »), devrait citer « {cite} » : "
        f"elle dit {_fin(demande)}",
    )

    ailleurs, demande = _projet_et_sa_demande(atelier, style_id=autre["id"])
    attendu(
        jete["nom"] not in demande,
        f"la demande de liste du projet {ailleurs}, d'un autre style (« {autre.get('nom')} »), ne devrait pas citer "
        f"« {jete['nom']} », jeté dans un projet « {style.get('nom')} » : elle dit {_fin(demande)}",
    )


# --- en attendant la liste de Claude ----------------------------------------------------------------------

# Ce que l'étape Objets dit tant que Claude n'a pas répondu.
CLAUDE_ECRIT = "Claude écrit ta liste…"
# Ce que rien ne doit dire d'un projet dont la liste est en train de s'écrire.
SANS_NOM, AUCUNE_LISTE = "Projet sans nom", "Aucune liste pour l'instant"
ZERO_OBJET = re.compile(r"(?<!\d)0 objet")


def _textes(valeur) -> list[str]:
    """Tous les textes d'une réponse de l'API, à tout niveau : ce qu'un écran peut en afficher."""
    if isinstance(valeur, str):
        return [valeur]
    if isinstance(valeur, dict):
        return [t for v in valeur.values() for t in _textes(v)]
    if isinstance(valeur, list):
        return [t for v in valeur for t in _textes(v)]
    return []


def _debut_de(nom, demande: str) -> bool:
    """Le nom est le début de la demande : au moins ses deux premiers mots, coupé ou non (« … » à la fin)."""
    debut = str(nom or "").rstrip().removesuffix("…").removesuffix("...").rstrip()
    return len(debut.split()) >= 2 and demande.startswith(debut)


@phrase(
    "O-04",
    "Juste après « Proposer les objets », tant que Claude n'a pas répondu, l'étape Objets dit « Claude écrit ta "
    "liste… » et le projet porte le début de ta demande pour nom ; rien ne dit « Projet sans nom », « 0 objet » ni "
    "« Aucune liste pour l'instant ».",
    statut="validated",
)
def test_en_attendant_claude_l_etape_objets_dit_ce_que_l_app_fait(atelier):
    # L'app tourne : son travail de fond est en marche, sans rien à faire.
    atelier.un_tour()
    # « Proposer les objets » : le projet est créé et sa liste demandée. Le travail de fond n'a pas encore fait son
    # tour : Claude n'a rien reçu, il n'a pas répondu.
    lot_id = atelier.appeler("POST", "/lots", 201, json={"besoin": BESOIN, "theme": "", "nom": ""}).corps["id"]
    atelier.appeler("POST", f"/lots/{lot_id}/proposition", 202)
    liste = atelier.objets(lot_id)
    proposition = liste.get("proposition") or {}
    attendu(
        proposition.get("etat") in ("en_attente", "en_cours")
        and not liste["objets"]
        and not atelier.demandes_claude("completer_json"),
        f"Claude ne devrait pas encore avoir répondu pour le projet {lot_id} : proposition {proposition!r}, "
        f"{len(liste['objets'])} objet(s), {len(atelier.demandes_claude('completer_json'))} demande(s) reçue(s)",
    )

    attendu(
        proposition.get("texte") == CLAUDE_ECRIT,
        f"tant que Claude n'a pas répondu, l'étape Objets devrait dire « {CLAUDE_ECRIT} » : elle dit "
        f"{proposition.get('texte')!r} (sa proposition : {proposition!r})",
    )
    projet = atelier.projet(lot_id)
    ligne = next((x for x in atelier.projets("tous")["lots"] if x["id"] == lot_id), None)
    attendu(ligne is not None, f"Projets devrait lister le projet {lot_id}")
    for ecran, nom in (("l'étape Objets", projet.get("nom")), ("Projets", ligne.get("nom"))):
        attendu(
            _debut_de(nom, BESOIN),
            f"en attendant Claude, {ecran} devrait nommer le projet par le début de ta demande (« {BESOIN} ») : "
            f"le projet s'y appelle {nom!r}",
        )
    provisoire = projet["nom"]
    for ecran, reponse in (("l'étape Objets", [projet, liste]), ("Projets", ligne)):
        dits = _textes(reponse)
        interdits = [
            t
            for t in dits
            if SANS_NOM.casefold() in t.casefold() or AUCUNE_LISTE.casefold() in t.casefold() or ZERO_OBJET.search(t)
        ]
        attendu(
            not interdits,
            f"en attendant Claude, rien ne devrait dire « {SANS_NOM} », « 0 objet » ni « {AUCUNE_LISTE} » : "
            f"{ecran} dit {interdits}",
        )

    # Claude répond : la liste s'affiche, et le projet prend le nom qu'il propose.
    atelier.travailler()
    liste = atelier.objets(lot_id)
    proposition = liste.get("proposition") or {}
    attendu(
        liste["objets"] and proposition.get("texte") != CLAUDE_ECRIT,
        f"Claude a répondu : la liste du projet {lot_id} devrait s'afficher à la place de « {CLAUDE_ECRIT} » : "
        f"{len(liste['objets'])} objet(s), proposition {proposition!r}",
    )
    projet = atelier.projet(lot_id)
    attendu(
        projet["nom"] and projet["nom"] == projet.get("nom_propose") and projet["nom"] != provisoire,
        f"Claude a répondu : le projet {lot_id} devrait porter le nom qu'il propose "
        f"(« {projet.get('nom_propose')} ») à la place de « {provisoire} » : il s'appelle « {projet['nom']} »",
    )
