"""Créer et Objets : un besoin devient un projet et sa liste d'objets, validée avant le Look. Chaque objet de la liste
a une façon d'être fabriqué, par IA ou par script, avec son prix."""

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


# --- chaque objet d'une liste a une façon d'être fabriqué --------------------------------------------------

# Ce que la ligne d'un objet dit de sa façon d'être fabriqué, avec son prix : par IA, 4 images (12 crédits) puis
# l'objet 3D (30 crédits) ; par script, rien.
PAR_IA = "Par IA · 42 crédits"
PAR_SCRIPT = "Par script · gratuit"
# Les façons que l'app ne sait pas fabriquer, telles que l'API les nomme et que l'écran les écrit.
SANS_FABRICATION = {"mixte": "Mixte", "cc0": "CC0"}


def _en_deux_pieces(atelier, lot_id: int) -> dict:
    """L'objet de la liste que Claude dit fait de deux pièces, l'une géométrique, l'autre ornementale (sa nature :
    « mixte ») ; KO si la liste n'en propose pas."""
    liste = atelier.objets(lot_id)["objets"]
    objet = next((o for o in liste if o.get("nature") == "mixte"), None)
    attendu(
        objet is not None,
        f"la liste proposée devrait avoir un objet en deux pièces (nature « mixte ») : "
        f"{[(o['nom'], o.get('nature')) for o in liste]}",
    )
    return objet


def _classes_sans_fabrication(atelier, lot_id: int) -> list[str]:
    """Les objets de la liste classés « Mixte » ou « CC0 »."""
    return [
        f"« {o['nom']} » : « {SANS_FABRICATION[o['voie']]} »"
        for o in atelier.objets(lot_id)["objets"]
        if o["voie"] in SANS_FABRICATION
    ]


def _fabriquer_seul(atelier, lot_id: int, objet: dict) -> dict:
    """Seul cet objet reste coché ; la liste validée, sa première proposition choisie au Look, la fabrication lancée
    et menée au bout. Renvoie l'objet tel que la Validation le montre."""
    for o in atelier.objets(lot_id)["objets"]:
        if o["id"] != objet["id"] and not o["retire"]:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id}, avec « {objet['nom']} » seul, devrait se valider : {r!r}")
    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None)
    attendu(vue and vue["propositions"], f"« {objet['nom']} » devrait avoir des propositions au Look : {vue!r}")
    atelier.choisir_look(lot_id, objet["id"], vue["propositions"][0]["id"])
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication de « {objet['nom']} » devrait se lancer : {r!r}")
    return next((o for o in atelier.validation(lot_id)["objets"] if o["id"] == objet["id"]), None) or {}


@phrase(
    "O-05",
    "Dans une liste proposée, aucun objet n'est « Mixte » ni « CC0 » : l'objet que l'app classait ainsi arrive "
    "« Par IA · 42 crédits », ou « Par script · gratuit » quand un script existe pour lui ; lancé, il est fabriqué "
    "comme les autres.",
    statut="validated",
)
def test_aucun_objet_n_est_mixte_ni_cc0(atelier):
    # Une première liste : Claude y propose un objet en deux pièces. Le script de sa pièce géométrique est écrit :
    # c'est ce qui faisait classer cet objet « Mixte » dans les listes suivantes.
    premier = atelier.creer_projet(BESOIN)["id"]
    objet = _en_deux_pieces(atelier, premier)
    piece = next((p for p in objet.get("pieces") or [] if p.get("nature") == "geometrique"), None)
    attendu(
        piece is not None and piece.get("type_objet"),
        f"« {objet['nom']} » devrait avoir une pièce géométrique, avec son type : {objet.get('pieces')!r}",
    )
    atelier.ecrire_script(piece["type_objet"])

    # La liste d'un nouveau projet, pour le même besoin.
    lot_id = atelier.creer_projet(BESOIN)["id"]
    classes = _classes_sans_fabrication(atelier, lot_id)
    attendu(
        not classes,
        f"dans une liste proposée, aucun objet ne devrait être « Mixte » ni « CC0 » : {', '.join(classes)}",
    )
    objet = _en_deux_pieces(atelier, lot_id)
    attendu(
        objet.get("voie_texte") == PAR_IA,
        f"« {objet['nom']} », que l'app classait « Mixte », devrait arriver « {PAR_IA} » : sa ligne dit "
        f"{objet.get('voie_texte')!r}",
    )
    # Lancé, il est fabriqué comme un autre objet fait par IA : 4 images, puis un objet commandé à Meshy.
    fabrique = _fabriquer_seul(atelier, lot_id, objet)
    credits = atelier.fabrication(lot_id)["tuiles"]["credits_utilises"]
    commandes = len(atelier.appels("meshy", "image_vers_3d"))
    attendu(
        fabrique.get("etat") == "a_valider" and commandes == 1 and credits == 42,
        f"lancé, « {objet['nom']} » devrait être fabriqué comme les autres objets faits par IA (un objet commandé "
        f"à Meshy, 42 crédits, puis à valider) : il est {fabrique.get('etat')!r}, {commandes} objet(s) 3D "
        f"commandé(s), {credits} crédit(s)",
    )

    # Un script est écrit pour cet objet lui-même. La liste d'un nouveau projet, pour le même besoin.
    atelier.ecrire_script(objet["type_objet"])
    lot_id = atelier.creer_projet(BESOIN)["id"]
    classes = _classes_sans_fabrication(atelier, lot_id)
    attendu(
        not classes,
        f"dans une liste proposée, aucun objet ne devrait être « Mixte » ni « CC0 » : {', '.join(classes)}",
    )
    objet = _en_deux_pieces(atelier, lot_id)
    attendu(
        objet.get("voie_texte") == PAR_SCRIPT,
        f"un script existe pour « {objet['nom']} » : il devrait arriver « {PAR_SCRIPT} » ; sa ligne dit "
        f"{objet.get('voie_texte')!r}",
    )
    # Lancé, il est fabriqué comme un autre objet fait par script : par Blender, sans crédit.
    fabrique = _fabriquer_seul(atelier, lot_id, objet)
    credits = atelier.fabrication(lot_id)["tuiles"]["credits_utilises"]
    encore = len(atelier.appels("meshy", "image_vers_3d"))
    attendu(
        fabrique.get("etat") == "a_valider" and atelier.appels("blender", "generer") and encore == commandes
        and credits == 0,
        f"lancé, « {objet['nom']} » devrait être fabriqué comme les autres objets faits par script (par Blender, "
        f"sans crédit, puis à valider) : il est {fabrique.get('etat')!r}, {len(atelier.appels('blender', 'generer'))} "
        f"objet(s) construit(s) par script, {encore - commandes} objet(s) 3D commandé(s) à Meshy, {credits} "
        f"crédit(s)",
    )


# --- le nom d'un projet créé depuis Créer ------------------------------------------------------------------

# Une demande tapée dans Créer, et le nom que tu donnes ensuite au projet, au crayon de son en-tête.
DEMANDE = "Des tonneaux, des caisses et une lanterne pour un petit port de pêche"
NOUVEAU_NOM = "Port de pêche"
# Le nom que l'app donnait d'elle-même à un projet quand Claude est simulé : il ne se lit plus nulle part.
LOT_SIMULE = "Lot simulé"
NOM_MAX = 120
# Une ponctuation qui ne finit pas un nom.
PONCTUATION_FINALE = ",;:.!?-…"


def _premiers_mots(nom, demande: str) -> bool:
    """Le nom est fait des premiers mots de la demande, mot pour mot (deux au moins), coupé entre deux mots, sans
    ponctuation finale ni « … »."""
    nom = str(nom or "")
    if len(nom.split()) < 2 or nom != nom.strip() or nom[-1] in PONCTUATION_FINALE:
        return False
    suite = demande[len(nom) :] if demande.startswith(nom) else None
    return suite is not None and not (suite and suite[0].isalnum())


def _noms_du_projet(atelier, lot_id: int) -> dict[str, str]:
    """Le nom du projet tel que l'en-tête et Projets le disent."""
    ligne = next((x for x in atelier.projets("tous")["lots"] if x["id"] == lot_id), None)
    attendu(ligne is not None, f"Projets devrait lister le projet {lot_id}")
    return {"l'en-tête du projet": atelier.projet(lot_id).get("nom"), "sa ligne dans Projets": ligne.get("nom")}


@phrase(
    "O-06",
    "Après la réponse de Claude, un projet créé depuis Créer porte un nom tiré de sa demande : en simulé, ses premiers "
    "mots, sans ponctuation finale ni « … » (« Des tonneaux, des caisses et une lanterne pour un petit port de "
    "pêche » donne un nom qui commence par « Des tonneaux »), jamais le nom que le simulé donnait d'office (« … "
    "simulé 9cb4 ») ; renommé au crayon, il garde son nouveau nom, même quand Claude repropose la liste.",
    statut="validated",
)
def test_un_projet_cree_porte_un_nom_tire_de_sa_demande(atelier):
    # Créer : la demande seule, sans nom ; le travail de fond demande la liste à Claude, qui répond.
    lot_id = atelier.creer_projet(DEMANDE)["id"]
    attendu(
        atelier.objets(lot_id)["objets"],
        f"Claude devrait avoir répondu : la liste du projet {lot_id} devrait s'afficher",
    )
    for ecran, nom in _noms_du_projet(atelier, lot_id).items():
        attendu(
            _premiers_mots(nom, DEMANDE) and len(nom) <= NOM_MAX,
            f"après la réponse de Claude, {ecran} devrait nommer le projet par les premiers mots de sa demande "
            f"(« {DEMANDE} »), sans ponctuation finale ni « … », {NOM_MAX} caractères au plus : il s'appelle {nom!r}",
        )

    # Partout où un projet se nomme : son en-tête, sa liste, Projets, la liste des tâches, les notifications.
    ecrans = {
        "l'en-tête du projet": atelier.projet(lot_id),
        "l'étape Objets": atelier.objets(lot_id),
        "Projets": atelier.projets("tous"),
        "la liste des tâches": atelier.lire("/worker/taches"),
        "les notifications": atelier.lire("/notifications"),
    }
    dits = {ecran: [t for t in _textes(reponse) if LOT_SIMULE in t] for ecran, reponse in ecrans.items()}
    attendu(
        not any(dits.values()),
        f"aucun nom de projet ne devrait dire « {LOT_SIMULE} » : "
        + " ; ".join(f"{ecran} dit {textes}" for ecran, textes in dits.items() if textes),
    )

    # Le crayon de l'en-tête : le projet prend le nom tapé. Claude repropose la liste : le nom reste.
    r = atelier.appeler("PATCH", f"/lots/{lot_id}", json={"nom": NOUVEAU_NOM})
    attendu(r.code == 200, f"renommer le projet {lot_id} « {NOUVEAU_NOM} » au crayon devrait être accepté : {r!r}")
    atelier.appeler("POST", f"/lots/{lot_id}/proposition", 202)
    atelier.travailler()
    for ecran, nom in _noms_du_projet(atelier, lot_id).items():
        attendu(
            nom == NOUVEAU_NOM,
            f"renommé au crayon puis la liste reproposée par Claude, {ecran} devrait garder le nom « {NOUVEAU_NOM} » : "
            f"il dit {nom!r}",
        )


# --- un objet en deux pièces, passé par IA ------------------------------------------------------------------

PIECE = re.compile(r"\bpi[eè]ces?\b", re.IGNORECASE)


@phrase(
    "O-07",
    "Un objet en deux pièces passé « Par IA » sur sa ligne dit « Par IA · 42 crédits », comme les autres objets faits "
    "par IA, et plus rien de ses pièces : aucun texte de sa ligne ne dit « pièce ».",
    statut="validated",
)
def test_un_objet_en_deux_pieces_passe_par_ia_ne_parle_plus_de_ses_pieces(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    # L'objet que Claude dit fait de deux pièces, dont l'une sans script : il arrive « à créer », avec ses pièces.
    objet = _en_deux_pieces(atelier, lot_id)
    attendu(
        objet["voie"] == "a_creer" and len(objet.get("pieces") or []) == 2,
        f"« {objet['nom']} » devrait arriver « à créer », avec ses 2 pièces : voie {objet['voie']!r}, pièces "
        f"{objet.get('pieces')!r}",
    )

    # « Par IA », sur sa ligne.
    r = atelier.modifier_objet(lot_id, objet["id"], voie="ia")
    attendu(r.code == 200, f"passer « {objet['nom']} » « {PAR_IA} » sur sa ligne devrait être accepté : {r!r}")
    ligne = next((o for o in atelier.objets(lot_id)["objets"] if o["id"] == objet["id"]), None) or {}
    attendu(
        ligne.get("voie_texte") == PAR_IA,
        f"passé par IA, « {objet['nom']} » devrait dire « {PAR_IA} », comme les autres objets faits par IA : sa "
        f"ligne dit {ligne.get('voie_texte')!r}",
    )
    # L'écran montre les pièces d'un objet (« 2 pièces : … ») tant que sa ligne en porte.
    pieces = ligne.get("pieces") or []
    dits = [t for t in _textes(ligne) if PIECE.search(t)]
    attendu(
        not pieces and not dits,
        f"passé par IA, « {objet['nom']} » ne devrait plus rien dire de ses pièces : sa ligne en porte {len(pieces)} "
        f"({[p.get('nom') for p in pieces]}) et dit {dits}",
    )


# --- le prix de « Choisir les looks » et de « Lancer la fabrication 3D », dit avant le clic ---------------------

CHOISIR_LES_LOOKS, LANCER = "Choisir les looks", "Lancer la fabrication 3D"
# « Aller plus loin » : un bouton primaire porte « → » au bout ; son prix se lit avant la flèche.
FLECHE = "→"
LOOKS_DEJA_DEMANDES = "Looks déjà demandés · Les voir"
DEJA_LANCE = "Déjà lancé"
CHOISIS_D_ABORD = "choisis d'abord un look"  # le refus d'un lancement sans aucune image choisie (L-03)


def _libelles(reponse) -> list[str]:
    """Les textes d'une réponse de l'API (_textes), comme l'écran les affiche : les espaces insécables lues comme des
    espaces, sans la flèche qu'un bouton « aller plus loin » porte au bout (« Choisir les looks · 24 crédits → »)."""
    libelles = []
    for t in _textes(reponse):
        t = " ".join(t.replace("\u00a0", " ").replace("\u202f", " ").split())
        libelles.append(t.removesuffix(FLECHE).rstrip())
    return libelles


def _ne_propose_pas(reponse, libelle: str, ecran: str) -> list[str]:
    """Ce qui manque quand un écran ne propose pas ce libellé (rien s'il le propose) : ce qu'il propose à la place."""
    libelles = _libelles(reponse)
    if libelle in libelles:
        return []
    debut = libelle.split(" · ")[0]
    proches = sorted({t for t in libelles if t.startswith(debut)})
    ailleurs = f"l'app donne {proches}" if proches else f"l'app ne donne aucun libellé « {debut} … »"
    return [f"{ecran} devrait proposer « {libelle} » : {ailleurs}"]


def _seuls(atelier, lot_id: int, voie: str, nombre: int) -> list[dict]:
    """Ne laisse cochés que les `nombre` premiers objets de la voie demandée ; renvoie ceux-là."""
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    gardes = [o for o in coches if o["voie"] == voie][:nombre]
    attendu(
        len(gardes) == nombre,
        f"la liste proposée devrait avoir {nombre} objet(s) en voie {voie!r} : {[(o['nom'], o['voie']) for o in coches]}",
    )
    for o in coches:
        if o not in gardes:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    return gardes


def _choisir_au_look(atelier, lot_id: int, objets: list[dict]) -> None:
    """Au Look, la première proposition de chaque objet choisie."""
    vus = {o["id"]: o for o in atelier.look(lot_id)["objets"]}
    for o in objets:
        propositions = (vus.get(o["id"]) or {}).get("propositions") or []
        attendu(propositions, f"« {o['nom']} » devrait avoir des propositions au Look")
        r = atelier.choisir_look(lot_id, o["id"], propositions[0]["id"])
        attendu(r.code == 200, f"choisir un look pour « {o['nom']} » devrait être accepté : {r!r}")


def _valider(atelier, lot_id: int) -> None:
    """« Choisir les looks » : la liste validée, les looks demandés ; le travail de fond les prépare."""
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")


@phrase(
    "O-08",
    "L'étape Objets d'un projet de 2 objets faits par IA propose « Choisir les looks · 24 crédits » ; le Look, une "
    "image choisie pour chacun, « Lancer la fabrication 3D · 60 crédits » ; pour un projet fait tout par script, "
    "« Choisir les looks · gratuit » puis « Lancer la fabrication 3D · gratuit ». Les libellés viennent de l'API, "
    "comme « Refaire · 30 crédits » à la Fabrication.",
    statut="validated",
)
def test_choisir_les_looks_et_lancer_disent_leur_prix_avant_le_clic(atelier):
    defauts = []
    # Un projet de 2 objets faits par IA : 4 images à 3 crédits pour chacun, puis un objet 3D à 30 crédits chacun.
    lot_id = atelier.creer_projet(BESOIN)["id"]
    ia = _seuls(atelier, lot_id, "ia", 2)
    defauts += _ne_propose_pas(
        atelier.objets(lot_id),
        f"{CHOISIR_LES_LOOKS} · 24 crédits",
        "l'étape Objets d'un projet de 2 objets faits par IA",
    )
    _valider(atelier, lot_id)
    _choisir_au_look(atelier, lot_id, ia)
    defauts += _ne_propose_pas(
        atelier.look(lot_id), f"{LANCER} · 60 crédits", "le Look de ce projet (une image choisie pour chacun)"
    )

    # Un projet fait tout par script : ses versions sont dessinées par Blender, et il se fabrique sans crédit.
    lot_id = atelier.creer_projet(BESOIN)["id"]
    code = _seuls(atelier, lot_id, "code", 1)
    defauts += _ne_propose_pas(
        atelier.objets(lot_id), f"{CHOISIR_LES_LOOKS} · gratuit", "l'étape Objets d'un projet fait tout par script"
    )
    _valider(atelier, lot_id)
    _choisir_au_look(atelier, lot_id, code)
    defauts += _ne_propose_pas(
        atelier.look(lot_id), f"{LANCER} · gratuit", "le Look de ce projet (une version choisie)"
    )
    attendu(not defauts, "un bouton qui dépense devrait dire son prix avant le clic : " + " ; ".join(defauts))


def _solde(atelier) -> int | None:
    """Les crédits Meshy restants, tels que Réglages les montre (le solde de Meshy simulé)."""
    return ((atelier.lire("/reglages").get("etat") or {}).get("meshy_solde") or {}).get("restants")


def _depense(atelier, lot_id: int) -> tuple:
    """Ce que le projet a dépensé : les crédits de la tuile de la Fabrication, le solde de Meshy dans Réglages, les
    objets 3D commandés à Meshy, et les fabrications de chaque objet que la Validation raconte."""
    fabrications = {
        o["nom"]: [h.get("numero") for h in o.get("histoire") or [] if isinstance(h, dict)]
        for o in atelier.validation(lot_id)["objets"]
    }
    return (
        atelier.fabrication(lot_id)["tuiles"]["credits_utilises"],
        _solde(atelier),
        len(atelier.appels("meshy", "image_vers_3d")),
        fabrications,
    )


@phrase(
    "O-09",
    "Revenu à l'étape Objets une fois les looks demandés, l'app propose « Looks déjà demandés · Les voir » à la place "
    "de « Choisir les looks » ; une fois tout lancé, un « Lancer la fabrication 3D » d'un écran resté ouvert répond "
    "« Déjà lancé » (et non « choisis d'abord un look… »), sans rien commander.",
    statut="validated",
)
def test_revenir_en_arriere_puis_recliquer_ne_repaie_rien(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    ia = _seuls(atelier, lot_id, "ia", 1)
    defauts = []

    # « Choisir les looks » : les 4 images de l'objet arrivent au Look. Puis l'étape Objets, rouverte.
    _valider(atelier, lot_id)
    libelles = _libelles(atelier.objets(lot_id))
    if LOOKS_DEJA_DEMANDES not in libelles:
        defauts.append(
            f"revenue à l'étape Objets, les looks demandés, l'app devrait proposer « {LOOKS_DEJA_DEMANDES} » : elle ne "
            "le propose pas"
        )
    if encore := sorted({t for t in libelles if t.startswith(CHOISIR_LES_LOOKS)}):
        defauts.append(
            f"revenue à l'étape Objets, les looks demandés, l'app ne devrait plus proposer « {CHOISIR_LES_LOOKS} » : "
            f"{encore}"
        )

    # Un second onglet ouvre le Look : l'image choisie, il affiche « Lancer la fabrication 3D · 30 crédits ». Le premier
    # lance, et le travail de fond fabrique.
    _choisir_au_look(atelier, lot_id, ia)
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}")
    avant = _depense(atelier, lot_id)

    # Le second onglet, pas relu, clique : il envoie le prix qu'il affiche.
    r = atelier.appeler("POST", f"/lots/{lot_id}/lancer", json={"prix": 30})
    dit = _libelles(r.corps)
    if r.code >= 500 or not any(DEJA_LANCE in t for t in dit) or any(CHOISIS_D_ABORD in t for t in dit):
        defauts.append(
            f"une fois tout lancé, « {LANCER} » d'un écran resté ouvert devrait répondre « {DEJA_LANCE} », et non "
            f"« {CHOISIS_D_ABORD}… » : l'app répond {r.code} {r.corps!r}"
        )
    atelier.travailler()
    apres = _depense(atelier, lot_id)
    if apres != avant:
        defauts.append(
            "recliqué une fois tout lancé, « Lancer la fabrication 3D » ne devrait rien commander : crédits du projet, "
            f"solde de Meshy, objets 3D commandés et fabrications de chaque objet avant {avant}, après {apres}"
        )
    attendu(not defauts, "revenir en arrière ne devrait rien faire payer de plus : " + " ; ".join(defauts))
