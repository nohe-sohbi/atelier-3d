"""Réglages : les outils se règlent sans deviner. « Tester » essaie ce qui est tapé, la pastille d'un outil dit l'état
de la valeur enregistrée, avec l'heure de son dernier test ; Blender réparé, ce qui avait échoué faute de lui repart
d'un geste ; et l'app dit d'elle-même, dès l'accueil, quand Blender manque ou qu'elle ne fabrique plus. En simulé, un
service et le compteur de crédits le disent en toutes lettres ; dans la liste des tâches, le lien d'un projet mène à
l'étape de son travail."""

import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from tests.acceptance.acceptance_banc import attendu, phrase

THEME = "Réglages"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."

# La pastille d'un outil, dans Réglages : le mot de son dernier test.
TROUVE = "Trouvé"
INTROUVABLE = "Introuvable"
# Ce que « Tester » répond d'un chemin tapé qui n'existe pas.
PAS_ICI = "Introuvable à cet endroit"
# Le dernier test d'un outil, daté : « Trouvé · testé à 9 h 12 » (l'heure sans zéro devant, à l'horloge de la machine,
# puis les minutes sur deux chiffres).
TESTE_A = re.compile(r"Trouvé · testé à (\d|1\d|2[0-3]) h ([0-5]\d)")
# Les outils que l'app teste d'elle-même, tels que Réglages les sert, et leur nom à l'écran.
OUTILS = {"blender": "Blender", "gltf_validator": "le vérificateur de fichiers"}
# L'app d'un scénario vient de démarrer : son dernier test ne peut pas dater de plus longtemps (en minutes).
DEPUIS_LE_DEMARRAGE = 2
RELANCER_LES_2 = "Relancer les 2 travaux en échec"
NE_FABRIQUE_PLUS = "L'app ne fabrique plus"
RELANCER = "Relancer"
SANS_BLENDER = "Blender est introuvable : rien ne peut être fabriqué"
REGLER = "Régler"
# La carte d'un objet dont la fabrication a échoué faute de Blender, à l'écran Fabrication.
EN_ECHEC = "En échec"
BLENDER_INTROUVABLE = "Blender est introuvable · Régler Blender"


def _nulle_part(atelier) -> str:
    """Un chemin de Blender qui n'existe pas."""
    return str(atelier.dossier / "introuvable" / "blender")


def _enregistrer_blender(atelier, chemin: str) -> dict:
    """Réglages · Outils sur ta machine : le chemin de Blender changé, puis « Enregistrer », les autres réglages tels
    quels. Renvoie Réglages tel que l'écran le montre juste après (la réponse de l'enregistrement)."""
    reglages = atelier.lire("/reglages")
    reglages["outils"]["blender"]["chemin"] = chemin
    ecran = atelier.appeler("PUT", "/reglages", 200, json=reglages).corps
    lu = ecran["outils"]["blender"]["chemin"]
    attendu(lu == chemin, f"Réglages devrait garder le chemin de Blender « {chemin} » : « {lu} »")
    return ecran


def _carte(reglages: dict, outil: str) -> dict:
    """La carte d'un outil dans Réglages (« blender », « gltf_validator ») : son dernier test, ses boutons."""
    return ((reglages.get("etat") or {}).get("outils") or {}).get(outil) or {}


def _pastille(reglages: dict, outil: str) -> str | None:
    """Le mot de la pastille d'un outil : l'état de son dernier test."""
    return (_carte(reglages, outil).get("test") or {}).get("etat")


def _bouton(actions: list[dict] | None, texte: str) -> dict | None:
    """Le bouton qui porte ce texte, ou None."""
    return next((a for a in actions or [] if a.get("texte") == texte), None)


def _textes(elements: list[dict] | None) -> list:
    """Les textes de boutons ou de messages, pour dire ce que l'écran montre à la place."""
    return [e.get("texte") for e in elements or []]


def _cliquer(atelier, bouton: dict):
    """Un clic sur un bouton qui poste à l'API (« post » : /api/…, avec son « corps » s'il en a un)."""
    return atelier.appeler("POST", str(bouton.get("post")).removeprefix("/api"), json=bouton.get("corps"))


def _minutes(debut: datetime, fin: datetime) -> set[tuple[int, int]]:
    """Les heures d'horloge (heure, minute) entre deux instants."""
    instant, vues = debut.replace(second=0, microsecond=0), set()
    while instant <= fin:
        vues.add((instant.hour, instant.minute))
        instant += timedelta(minutes=1)
    return vues


def _pret_a_lancer(atelier, nombre: int) -> tuple[int, list[dict]]:
    """Un projet dont seuls les `nombre` premiers objets faits par IA restent cochés ; sa liste validée, la première
    image de chacun choisie : il n'y a plus qu'à lancer la fabrication."""
    lot_id = atelier.creer_projet(BESOIN)["id"]
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    gardes = [o for o in coches if o["voie"] == "ia"][:nombre]
    attendu(
        len(gardes) == nombre,
        f"la liste proposée devrait avoir {nombre} objet(s) en voie IA : {[(o['nom'], o['voie']) for o in coches]}",
    )
    for o in coches:
        if o not in gardes:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    for o in atelier.look(lot_id)["objets"]:
        attendu(o["propositions"], f"« {o['nom']} » n'a aucune image proposée au Look")
        atelier.choisir_look(lot_id, o["id"], o["propositions"][0]["id"])
    return lot_id, gardes


def _credits(atelier, lot_id: int) -> int:
    """Les crédits Meshy que l'écran Fabrication montre pour le projet."""
    return atelier.fabrication(lot_id)["tuiles"]["credits_utilises"]


def _solde(atelier) -> int | None:
    """Les crédits Meshy restants, tels que Réglages les montre (le solde de Meshy simulé)."""
    return ((atelier.lire("/reglages").get("etat") or {}).get("meshy_solde") or {}).get("restants")


def _pret_a_garder(atelier, lot_id: int, objet: dict) -> None:
    """À la Validation : à valider, verdict « Prêt à garder »."""
    o = next((x for x in atelier.validation(lot_id)["objets"] if x["id"] == objet["id"]), None)
    attendu(o is not None, f"« {objet['nom']} » devrait être à la Validation")
    verdict = o["verdict"] or {}
    defauts = [r["texte"] for r in verdict.get("raisons", []) if not r["ok"]]
    attendu(
        o["etat"] == "a_valider" and verdict.get("etat") == "ok",
        f"« {objet['nom']} » devrait arriver à la Validation prêt à garder : il est « {o['etat']} », verdict "
        f"{verdict.get('etat')!r} {defauts}",
    )


def _messages(atelier, lot_id: int) -> dict[str, list[dict]]:
    """Ce que disent en tête l'accueil (ses bandeaux), la Fabrication du projet et Réglages (l'état du travail de
    fond, sur leur vue) : des messages {texte, actions}."""
    return {
        "l'accueil": list(atelier.lire("/menu").get("bandeaux") or []),
        "la Fabrication": [atelier.fabrication(lot_id).get("worker") or {}],
        "Réglages": [atelier.lire("/worker/taches").get("worker") or {}],
    }


def _message(messages: list[dict], texte: str) -> dict | None:
    """Le message qui dit ce texte, ou None."""
    return next((m for m in messages if m.get("texte") == texte), None)


@phrase(
    "R-01",
    "Dans Réglages, « Tester » essaie le chemin de Blender tapé, même pas encore enregistré : un chemin qui "
    "n'existe pas répond « Introuvable à cet endroit », et le chemin enregistré ne change pas.",
    statut="validated",
)
def test_tester_essaie_le_chemin_de_blender_tape(atelier):
    enregistre = atelier.lire("/reglages")["outils"]["blender"]["chemin"]
    attendu(
        atelier.lire("/sante")["blender"] is True,
        f"au départ, le chemin de Blender enregistré (« {enregistre} ») devrait mener à Blender",
    )
    tape = _nulle_part(atelier)

    # « Tester », ce chemin tapé dans le champ : rien n'est enregistré.
    r = atelier.appeler("POST", "/reglages/tester/blender", json={"chemin": tape})
    attendu(
        r.code == 200 and isinstance(r.corps, dict),
        f"« Tester » avec un chemin de Blender tapé devrait répondre (200) : {r!r}",
    )
    etat, message = r.corps.get("etat"), r.corps.get("message")
    attendu(
        r.corps.get("ok") is False and PAS_ICI in (etat, message),
        f"« Tester » avec un chemin de Blender tapé qui n'existe pas (« {tape} ») devrait répondre « {PAS_ICI} » : "
        f"il répond ok {r.corps.get('ok')!r}, « {etat} », « {message} » (le chemin enregistré : « {enregistre} »)",
    )
    apres = atelier.lire("/reglages")["outils"]["blender"]["chemin"]
    attendu(
        apres == enregistre,
        f"« Tester » ne devrait pas changer le chemin de Blender enregistré : « {enregistre} » avant, « {apres} » "
        "après",
    )


@phrase(
    "R-02",
    "Enregistrer un chemin de Blender qui n'existe pas passe sa pastille à « Introuvable », sans cliquer "
    "« Tester » ; le bon chemin enregistré, elle dit « Trouvé ».",
    statut="validated",
)
def test_enregistrer_un_chemin_de_blender_regle_sa_pastille(atelier):
    # Aucun clic sur « Tester » de tout le scénario : seulement « Enregistrer ».
    ecran = _enregistrer_blender(atelier, _nulle_part(atelier))
    pastille = _pastille(ecran, "blender")
    attendu(
        pastille == INTROUVABLE,
        f"un chemin qui n'existe pas enregistré, la pastille de Blender devrait dire « {INTROUVABLE} » : elle dit "
        f"{pastille!r} (sa carte : {_carte(ecran, 'blender')!r})",
    )
    rouvert = _pastille(atelier.lire("/reglages"), "blender")
    attendu(
        rouvert == INTROUVABLE,
        f"Réglages rouvert, la pastille de Blender devrait dire encore « {INTROUVABLE} » : elle dit {rouvert!r}",
    )

    ecran = _enregistrer_blender(atelier, "blender")
    pastille = _pastille(ecran, "blender")
    attendu(
        pastille == TROUVE,
        f"le bon chemin enregistré, la pastille de Blender devrait dire « {TROUVE} » : elle dit {pastille!r} "
        f"(sa carte : {_carte(ecran, 'blender')!r})",
    )


@phrase(
    "R-03",
    "À l'ouverture de Réglages, Blender et le vérificateur de fichiers montrent leur dernier test, daté (« Trouvé · "
    "testé à 9 h 12 »), fait par l'app d'elle-même.",
    statut="validated",
)
def test_a_l_ouverture_les_outils_montrent_leur_dernier_test(atelier):
    # L'app tourne depuis un instant (son travail de fond a fait un tour, sans rien à fabriquer), puis Réglages
    # s'ouvre : aucun clic sur « Tester » de tout le scénario.
    avant = datetime.now()
    atelier.un_tour()
    ecran = atelier.lire("/reglages")
    apres = datetime.now()
    possibles = _minutes(avant - timedelta(minutes=DEPUIS_LE_DEMARRAGE), apres)
    for outil, nom in OUTILS.items():
        texte = (_carte(ecran, outil).get("test") or {}).get("texte")
        lu = TESTE_A.fullmatch(str(texte))
        attendu(
            lu is not None,
            f"à l'ouverture de Réglages, {nom} devrait montrer son dernier test, daté (« Trouvé · testé à 9 h 12 ») : "
            f"il montre {texte!r} (sa carte : {_carte(ecran, outil)!r})",
        )
        heure = (int(lu.group(1)), int(lu.group(2)))
        attendu(
            heure in possibles,
            f"le dernier test de {nom} devrait dater de cette ouverture ou d'un peu avant (l'app vient de démarrer, "
            f"il est {apres.hour} h {apres.minute:02d}) : Réglages dit « {texte} »",
        )
        attendu(
            atelier.appels(outil),
            f"l'app devrait avoir testé {nom} d'elle-même, en le lançant : personne n'a cliqué « Tester », et il "
            "n'a jamais été lancé",
        )


@phrase(
    "R-04",
    "Blender réparé dans Réglages, sa carte propose « Relancer les 2 travaux en échec » : un clic refait les 2 "
    "objets qui avaient échoué faute de Blender, sans crédit de plus, et ils arrivent à la Validation prêts à "
    "garder.",
    statut="validated",
)
def test_blender_repare_relance_les_travaux_en_echec(atelier):
    lot_id, objets = _pret_a_lancer(atelier, 2)
    # « Lancer la fabrication », puis Blender réglé sur un fichier qui n'existe pas, avant que le travail de fond ne
    # fabrique : Meshy livre les 2 objets, Blender manque pour les finir.
    atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)
    _enregistrer_blender(atelier, _nulle_part(atelier))
    atelier.travailler()
    cartes = {o["id"]: o for o in atelier.fabrication(lot_id)["objets"]}
    dits = [(o["nom"], cartes.get(o["id"], {}).get("statut"), cartes.get(o["id"], {}).get("detail")) for o in objets]
    attendu(
        all(statut == EN_ECHEC and detail == BLENDER_INTROUVABLE for _, statut, detail in dits),
        f"faute de Blender, les 2 objets devraient être « {EN_ECHEC} » avec « {BLENDER_INTROUVABLE} » : {dits}",
    )
    commandes = len(atelier.appels("meshy", "image_vers_3d"))
    attendu(commandes == 2, f"Meshy devrait avoir reçu une demande d'objet 3D par objet : {commandes} demande(s)")
    avant, solde_avant = _credits(atelier, lot_id), _solde(atelier)

    # Blender réparé : le bon chemin, enregistré.
    ecran = _enregistrer_blender(atelier, "blender")
    boutons = _carte(ecran, "blender").get("actions")
    relancer = _bouton(boutons, RELANCER_LES_2)
    attendu(
        relancer is not None and relancer.get("post"),
        f"Blender réparé, sa carte dans Réglages devrait proposer « {RELANCER_LES_2} » : boutons "
        f"{_textes(boutons)} (sa carte : {_carte(ecran, 'blender')!r})",
    )

    # Un clic sur « Relancer les 2 travaux en échec ».
    r = _cliquer(atelier, relancer)
    attendu(200 <= r.code < 300, f"« {RELANCER_LES_2} » devrait être accepté : {r!r}")
    atelier.travailler()
    recues = len(atelier.appels("meshy", "image_vers_3d"))
    attendu(
        recues == commandes,
        f"« {RELANCER_LES_2} » devrait refaire les 2 objets avec ceux déjà reçus de Meshy : {commandes} demande(s) "
        f"d'objet 3D avant, {recues} après",
    )
    apres, solde_apres = _credits(atelier, lot_id), _solde(atelier)
    attendu(
        apres == avant and solde_apres == solde_avant,
        f"« {RELANCER_LES_2} » ne devrait dépenser aucun crédit : le projet en compte {avant} avant, {apres} après ; "
        f"Meshy en a {solde_avant} restants avant, {solde_apres} après",
    )
    for o in objets:
        _pret_a_garder(atelier, lot_id, o)


@phrase(
    "R-05",
    "Quand des travaux attendent et que l'app ne fabrique plus, l'accueil, la Fabrication et Réglages disent « L'app "
    "ne fabrique plus » avec « Relancer » ; dès qu'elle refabrique, le message disparaît.",
    statut="validated",
)
def test_l_app_dit_qu_elle_ne_fabrique_plus(atelier):
    # Le travail de fond a tourné jusqu'au Look ; il s'arrête, puis la fabrication de 2 objets est lancée.
    lot_id, _ = _pret_a_lancer(atelier, 2)
    atelier.arreter()
    atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)
    file = atelier.lire("/worker/taches")["worker"]
    attendu(
        file["en_attente"] >= 1 and file["actif"] is False,
        f"des travaux devraient attendre, le travail de fond arrêté : {file['en_attente']} en attente, actif "
        f"{file['actif']!r}",
    )

    boutons = {}
    for ecran, messages in _messages(atelier, lot_id).items():
        message = _message(messages, NE_FABRIQUE_PLUS)
        attendu(
            message is not None,
            f"des travaux attendent et l'app ne fabrique plus : {ecran} devrait dire « {NE_FABRIQUE_PLUS} » : on y "
            f"lit {_textes(messages)}",
        )
        boutons[ecran] = _bouton(message.get("actions"), RELANCER)
        attendu(
            boutons[ecran] is not None and boutons[ecran].get("post"),
            f"sur {ecran}, « {NE_FABRIQUE_PLUS} » devrait venir avec « {RELANCER} » : boutons "
            f"{_textes(message.get('actions'))}",
        )
    # « Relancer », sur chaque écran : la demande part et elle est acceptée (ici, rien ne la lit : le travail de fond
    # ne repart pas tout seul).
    for ecran, bouton in boutons.items():
        r = _cliquer(atelier, bouton)
        attendu(200 <= r.code < 300, f"sur {ecran}, « {RELANCER} » devrait être accepté : {r!r}")

    # L'app refabrique : le travail de fond fait un tour. Meshy livre, et la suite attend encore le tour d'après.
    atelier.un_tour()
    file = atelier.lire("/worker/taches")["worker"]
    attendu(
        file["en_attente"] >= 1,
        f"après un tour du travail de fond, la suite de la fabrication devrait attendre encore : "
        f"{file['en_attente']} en attente",
    )
    restent = [ecran for ecran, messages in _messages(atelier, lot_id).items() if _message(messages, NE_FABRIQUE_PLUS)]
    attendu(
        not restent,
        f"l'app refabrique : « {NE_FABRIQUE_PLUS} » devrait avoir disparu, même si des travaux attendent leur tour : "
        f"on le lit encore sur {restent}",
    )


@phrase(
    "R-06",
    "À l'accueil, Blender introuvable se dit dans un bandeau, « Blender est introuvable : rien ne peut être "
    "fabriqué », avec « Régler », qui ouvre Réglages ; Blender retrouvé, le bandeau n'y est plus.",
    statut="validated",
)
def test_blender_introuvable_se_dit_a_l_accueil(atelier):
    _enregistrer_blender(atelier, _nulle_part(atelier))
    bandeaux = list(atelier.lire("/menu").get("bandeaux") or [])
    bandeau = _message(bandeaux, SANS_BLENDER)
    attendu(
        bandeau is not None,
        f"Blender introuvable, l'accueil devrait dire « {SANS_BLENDER} » dans un bandeau : on y lit "
        f"{_textes(bandeaux)}",
    )
    regler = _bouton(bandeau.get("actions"), REGLER)
    vers = urlsplit(str((regler or {}).get("vers") or "")).path
    attendu(
        regler is not None and vers == "/reglages",
        f"le bandeau devrait venir avec « {REGLER} », qui ouvre Réglages (/reglages) : boutons "
        f"{_textes(bandeau.get('actions'))}, il ouvre {vers!r}",
    )

    # Blender retrouvé : le bon chemin, enregistré.
    _enregistrer_blender(atelier, "blender")
    bandeaux = list(atelier.lire("/menu").get("bandeaux") or [])
    attendu(
        _message(bandeaux, SANS_BLENDER) is None,
        f"Blender retrouvé, l'accueil ne devrait plus dire « {SANS_BLENDER} » : on y lit {_textes(bandeaux)}",
    )


# --- en simulé, ce qui vient d'un service simulé le dit ; chaque tâche mène à son étape ---------------------

# Ce que « Tester la connexion » répond d'un service en mode simulé, et ce qu'il ne répond jamais.
RIEN_N_EST_RELIE = "Simulé · rien n'est relié"
CONNECTE = "Connecté"
# Le compteur de crédits de l'en-tête, Meshy simulé, après les 4 images d'un objet (12 crédits sur 1 000).
COMPTEUR_SIMULE = "988 crédits (simulé)"
# Les étapes d'un projet, telles que l'interface les adresse : /projets/<projet>/<étape>.
OBJETS, LOOK = "objets", "look"


@phrase(
    "R-07",
    "En simulé, « Tester la connexion » de Meshy et de Claude répond « Simulé · rien n'est relié », jamais "
    "« Connecté ».",
    statut="validated",
)
def test_tester_la_connexion_d_un_service_simule(atelier):
    services = atelier.lire("/reglages")["services"]
    for service, nom in (("meshy", "Meshy"), ("claude", "Claude")):
        mode = services[service]["mode"]
        attendu(mode == "simule", f"{nom} devrait être en mode simulé (le réglage du banc) : mode {mode!r}")

        # « Tester la connexion ».
        r = atelier.appeler("POST", f"/reglages/tester/{service}")
        attendu(
            r.code == 200 and isinstance(r.corps, dict),
            f"« Tester la connexion » de {nom} devrait répondre (200) : {r!r}",
        )
        etat, message, ok = r.corps.get("etat"), r.corps.get("message"), r.corps.get("ok")
        attendu(
            etat == RIEN_N_EST_RELIE,
            f"en simulé, « Tester la connexion » de {nom} devrait répondre « {RIEN_N_EST_RELIE} » : il répond "
            f"« {etat} » (« {message} »)",
        )
        attendu(
            CONNECTE not in f"{etat} {message}",
            f"en simulé, « Tester la connexion » de {nom} ne devrait jamais dire « {CONNECTE} » : il dit "
            f"« {etat} », « {message} »",
        )
        # Rien n'est relié : le test n'a ni réussi ni raté, la pastille reste neutre (grise), ni verte ni rouge.
        attendu(
            ok is None,
            f"en simulé, « Tester la connexion » de {nom} ne devrait dire ni réussi ni raté (ok : null, la pastille "
            f"est neutre) : ok {ok!r}",
        )


@phrase(
    "R-08",
    "En simulé, le compteur de l'en-tête dit « 988 crédits (simulé) » et le solde de Meshy dans Réglages le dit "
    "aussi, en toutes lettres.",
    statut="validated",
)
def test_en_simule_le_compteur_de_credits_le_dit(atelier):
    # Les 4 images d'un objet fait par IA, dessinées par Meshy simulé : 12 crédits de moins sur ses 1 000.
    _pret_a_lancer(atelier, 1)
    credits = atelier.lire("/menu").get("credits") or {}
    attendu(
        credits.get("mode") == "simule" and credits.get("restants") == 988,
        f"après 4 images, Meshy simulé devrait avoir 988 crédits restants : {credits!r}",
    )
    attendu(
        credits.get("texte") == COMPTEUR_SIMULE,
        f"en simulé, le compteur de l'en-tête devrait dire « {COMPTEUR_SIMULE} » : il dit {credits.get('texte')!r} "
        f"(ses crédits : {credits!r})",
    )
    solde = (atelier.lire("/reglages").get("etat") or {}).get("meshy_solde") or {}
    texte = str(solde.get("texte") or "")
    attendu(
        re.search(r"(?<!\d)988(?!\d)", texte) and "simulé" in texte,
        f"dans Réglages, le solde de Meshy devrait dire aussi ses 988 crédits et « simulé », en toutes lettres : "
        f"il dit {solde.get('texte')!r} (son solde : {solde!r})",
    )


@phrase(
    "R-09",
    "Dans la liste des travaux de Réglages, le lien du projet sur une proposition de liste ouvre ses Objets, et sur "
    "des images de look, son Look.",
    statut="validated",
)
def test_le_lien_d_une_tache_ouvre_l_etape_de_son_travail(atelier):
    # Un projet dont Claude a proposé la liste, puis dont Meshy a dessiné les images de look.
    lot_id, _ = _pret_a_lancer(atelier, 1)
    taches = atelier.lire("/worker/taches")["taches"]
    for type_, quoi, etape, ecran in (
        ("proposer_liste", "la proposition de liste", OBJETS, "ses Objets"),
        ("references_images", "les images de look", LOOK, "son Look"),
    ):
        tache = next((t for t in taches if t["type"] == type_ and t["lot_id"] == lot_id), None)
        attendu(
            tache is not None,
            f"la liste des travaux de Réglages devrait montrer {quoi} du projet {lot_id} : elle montre "
            f"{[(t['type'], t['lot_id']) for t in taches]}",
        )
        lien = urlsplit(str((tache.get("contexte") or {}).get("lien") or "")).path
        attendu(
            lien == f"/projets/{lot_id}/{etape}",
            f"dans la liste des travaux de Réglages, le lien du projet sur {quoi} devrait ouvrir {ecran} "
            f"(/projets/{lot_id}/{etape}) : il ouvre {lien!r}",
        )


# --- ce qui peut suivre « Relancer les 2 travaux en échec » se dit sous le bouton ------------------------------

# Ce que la carte de Blender dit sous « Relancer les 2 travaux en échec » : le tarif d'un objet 3D (30 crédits) et le
# réglage des relances automatiques (3), pour chaque objet relancé.
ENSUITE_PAR_OBJET = (
    "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus par objet."
)


@phrase(
    "R-10",
    "Sous « Relancer les 2 travaux en échec », la carte de Blender prévient : « Ensuite, si les contrôles ratent, "
    "l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus par objet. » ; elle ne le dit pas quand les "
    "relances automatiques sont réglées à 0.",
    statut="validated",
)
def test_relancer_les_travaux_en_echec_previent_de_ce_qui_peut_suivre(atelier):
    # Comme R-04 : 2 objets faits par IA échouent faute de Blender, puis Blender est réparé.
    lot_id, objets = _pret_a_lancer(atelier, 2)
    atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)
    _enregistrer_blender(atelier, _nulle_part(atelier))
    atelier.travailler()
    cartes = {o["id"]: o for o in atelier.fabrication(lot_id)["objets"]}
    dits = [(o["nom"], cartes.get(o["id"], {}).get("statut"), cartes.get(o["id"], {}).get("detail")) for o in objets]
    attendu(
        all(statut == EN_ECHEC and detail == BLENDER_INTROUVABLE for _, statut, detail in dits),
        f"faute de Blender, les 2 objets devraient être « {EN_ECHEC} » avec « {BLENDER_INTROUVABLE} » : {dits}",
    )
    relances = atelier.lire("/reglages")["files"]["relances_max"]
    attendu(relances == 3, f"les relances automatiques devraient être réglées à 3, le réglage d'origine : {relances!r}")

    ecran = _enregistrer_blender(atelier, "blender")
    boutons = _carte(ecran, "blender").get("actions")
    relancer = _bouton(boutons, RELANCER_LES_2)
    attendu(
        relancer is not None and relancer.get("post"),
        f"Blender réparé, sa carte dans Réglages devrait proposer « {RELANCER_LES_2} » : boutons {_textes(boutons)}",
    )
    attendu(
        relancer.get("ensuite") == ENSUITE_PAR_OBJET,
        f"sous « {RELANCER_LES_2} », la carte de Blender devrait prévenir « {ENSUITE_PAR_OBJET} » : elle dit "
        f"{relancer.get('ensuite')!r}",
    )

    # Réglages · Relances automatiques : 0, enregistré.
    reglages = atelier.lire("/reglages")
    reglages["files"]["relances_max"] = 0
    ecran = atelier.appeler("PUT", "/reglages", 200, json=reglages).corps
    boutons = _carte(ecran, "blender").get("actions")
    relancer = _bouton(boutons, RELANCER_LES_2)
    attendu(
        relancer is not None,
        f"les 2 objets toujours en échec, la carte de Blender devrait encore proposer « {RELANCER_LES_2} » : "
        f"boutons {_textes(boutons)}",
    )
    attendu(
        not relancer.get("ensuite"),
        f"les relances automatiques réglées à 0, la carte de Blender ne devrait plus prévenir d'un nouvel objet "
        f"commandé : elle dit {relancer.get('ensuite')!r}",
    )


# --- une valeur refusée se dit à côté de son champ, avec la règle ---------------------------------------------

# Une palette de 5 couleurs (un style en compte 8 au moins), et une de 8.
CINQ_COULEURS = {"brun": "#6B4A2B", "ocre": "#C9A15A", "gris": "#7D7D7D", "vert": "#4F6B3A", "rouge": "#8C2F2B"}
HUIT_COULEURS = {**CINQ_COULEURS, "bleu": "#3C5A7D", "creme": "#E8DCC0", "noir": "#222222"}
NOUVEAU_STYLE = "Médiéval rustique"
STYLE_LIVRE = "Rome antique stylisée"
# Un style à soi, créé pendant le scénario : ensuite, son nom est pris, comme celui du style livré.
STYLE_A_SOI = "Côte bretonne"
# Ce que l'app dit sous le champ refusé : la règle, en mots de l'écran.
PALETTE_COURTE = "La palette compte 8 couleurs au moins (5 aujourd'hui)"
CREDITS_HORS_REGLE = "Un nombre entre 0 et 1 000 000"
NOM_PRIS = "Ce nom est déjà pris"
# Ce qu'un refus ne dit plus jamais.
VALEURS_INVALIDES = "Valeurs invalides"


def _tous_les_textes(valeur) -> list[str]:
    """Tous les textes d'une réponse de l'API, à tout niveau."""
    if isinstance(valeur, str):
        return [valeur]
    if isinstance(valeur, dict):
        return [t for v in valeur.values() for t in _tous_les_textes(v)]
    if isinstance(valeur, list):
        return [t for v in valeur for t in _tous_les_textes(v)]
    return []


def _sans_insecables(texte: str) -> str:
    """Les espaces insécables (fines ou non, comme dans « 1 000 000 ») ramenées à des espaces."""
    return texte.replace("\u00a0", " ").replace("\u202f", " ")


def _pas_a_cote_du_champ(r, champ: str, regle: str, geste: str) -> list[str]:
    """Ce qui manque au refus d'une valeur : être un refus (400, 409 ou 422), dire la règle sous son champ (« champs » :
    {chemin du champ dans la requête : la phrase}), dire en une phrase ce qui ne va pas (« erreur »), jamais « Valeurs
    invalides »."""
    corps = r.corps if isinstance(r.corps, dict) else {}
    champs = corps.get("champs") if isinstance(corps.get("champs"), dict) else {}
    erreur = str(corps.get("erreur") or "")
    defauts = []
    if r.code not in (400, 409, 422) or _sans_insecables(str(champs.get(champ) or "")) != regle:
        defauts.append(
            f"pour {geste}, la valeur devrait être refusée (400, 409 ou 422) avec « {regle} » sous son champ (champs "
            f"« {champ} ») : {r.code}, champs {corps.get('champs')!r}"
        )
    invalides = [t for t in _tous_les_textes(corps) if VALEURS_INVALIDES.casefold() in t.casefold()]
    if not erreur.strip() or invalides:
        defauts.append(
            f"pour {geste}, le refus devrait dire en une phrase ce qui ne va pas, jamais « {VALEURS_INVALIDES} » : "
            f"erreur {erreur!r}"
        )
    return defauts


@phrase(
    "R-11",
    "Une valeur refusée se dit à côté de son champ, avec la règle : un nouveau style de 5 couleurs est refusé avec « La "
    "palette compte 8 couleurs au moins (5 aujourd'hui) » sous la palette ; dans Réglages, des crédits mensuels de "
    "Meshy à -1, avec « Un nombre entre 0 et 1 000 000 » sous leur champ ; un nouveau style au nom déjà pris, avec "
    "« Ce nom est déjà pris » sous son nom ; jamais « Valeurs invalides ».",
    statut="validated",
)
def test_une_valeur_refusee_se_dit_a_cote_de_son_champ(atelier):
    defauts = []
    # « Nouveau style » reprend les budgets et les tailles d'un style de référence : le style livré. Seule la valeur
    # en cause est refusée.
    livre = next((s for s in atelier.lire("/styles")["styles"] if s.get("nom") == STYLE_LIVRE), None)
    attendu(livre is not None, f"Styles devrait montrer le style livré « {STYLE_LIVRE} »")

    # Styles · « Nouveau style », une palette de 5 couleurs.
    corps = {"nom": NOUVEAU_STYLE, "palette": CINQ_COULEURS, "budgets_depuis": livre["id"]}
    r = atelier.appeler("POST", "/styles", json=corps)
    defauts += _pas_a_cote_du_champ(r, "palette", PALETTE_COURTE, "un nouveau style de 5 couleurs")
    styles = [s.get("nom") for s in atelier.lire("/styles")["styles"]]
    attendu(NOUVEAU_STYLE not in styles, f"refusé, le style « {NOUVEAU_STYLE} » ne devrait pas exister : {styles}")

    # Réglages · Meshy · « Crédits mensuels » : -1, enregistré.
    reglages = atelier.lire("/reglages")
    avant = reglages["services"]["meshy"]["credits_mensuels"]
    reglages["services"]["meshy"]["credits_mensuels"] = -1
    r = atelier.appeler("PUT", "/reglages", json=reglages)
    defauts += _pas_a_cote_du_champ(
        r, "services.meshy.credits_mensuels", CREDITS_HORS_REGLE, "des crédits mensuels de Meshy à -1"
    )
    apres = atelier.lire("/reglages")["services"]["meshy"]["credits_mensuels"]
    attendu(apres == avant, f"refusés, les crédits mensuels de Meshy devraient rester {avant} : {apres}")

    # Styles · « Nouveau style » au nom du style livré, avec une palette de 8 couleurs.
    corps = {"nom": STYLE_LIVRE, "palette": HUIT_COULEURS, "budgets_depuis": livre["id"]}
    r = atelier.appeler("POST", "/styles", json=corps)
    defauts += _pas_a_cote_du_champ(r, "nom", NOM_PRIS, f"un nouveau style nommé « {STYLE_LIVRE} », un nom déjà pris")
    homonymes = [s for s in atelier.lire("/styles")["styles"] if s.get("nom") == STYLE_LIVRE]
    attendu(len(homonymes) == 1, f"refusé, aucun second style « {STYLE_LIVRE} » ne devrait exister : {homonymes}")

    # Styles · « Nouveau style », un style à soi : un nom neuf, 8 couleurs, sans code ; il est créé. Puis « Nouveau
    # style » au même nom, sans code non plus.
    corps = {"nom": STYLE_A_SOI, "palette": HUIT_COULEURS, "budgets_depuis": livre["id"]}
    r = atelier.appeler("POST", "/styles", json=corps)
    attendu(r.code == 201, f"un nouveau style « {STYLE_A_SOI} », un nom neuf, devrait être créé : {r!r}")
    r = atelier.appeler("POST", "/styles", json=corps)
    defauts += _pas_a_cote_du_champ(
        r, "nom", NOM_PRIS, f"un second style nommé « {STYLE_A_SOI} », le nom d'un style à soi déjà créé"
    )
    homonymes = [s for s in atelier.lire("/styles")["styles"] if s.get("nom") == STYLE_A_SOI]
    attendu(len(homonymes) == 1, f"refusé, aucun second style « {STYLE_A_SOI} » ne devrait exister : {homonymes}")

    attendu(not defauts, "une valeur refusée devrait se dire à côté de son champ, avec la règle : " + " ; ".join(defauts))


# --- la planche d'un style ne se paie qu'une fois ; une fausse image d'inspiration est refusée -----------------

PLANCHE_EN_COURS = "Planche en cours · 3 images sur 6"
IMAGES_PLANCHE = 6  # la planche d'un nouveau style : une image par objet à dessiner, 3 crédits l'image
PAS_UNE_IMAGE = "Ce fichier n'est pas une image"
# Le champ des images d'inspiration d'un style, tel que l'écran l'envoie (« Nouveau style »).
CHAMP_DES_IMAGES = "fichiers"
# Un fichier texte, renommé comme une image.
TEXTE_RENOMME = ("vue-du-port.png", b"Ceci n'est pas une image : un texte renomme en .png.\n" * 10, "image/png")


def _nouveau_style(atelier) -> int:
    """Styles · « Nouveau style » : « Médiéval rustique », 8 couleurs, les budgets du style livré. Sans planche ni
    image d'inspiration."""
    livre = next((s for s in atelier.lire("/styles")["styles"] if s.get("nom") == STYLE_LIVRE), None)
    attendu(livre is not None, f"Styles devrait montrer le style livré « {STYLE_LIVRE} »")
    corps = {"nom": NOUVEAU_STYLE, "palette": HUIT_COULEURS, "budgets_depuis": livre["id"]}
    r = atelier.appeler("POST", "/styles", json=corps)
    attendu(r.code == 201, f"le style « {NOUVEAU_STYLE} » devrait se créer : {r!r}")
    return r.corps["id"]


@phrase(
    "R-12",
    "« Dessiner la planche » demandé deux fois pendant que la planche d'un style se dessine ne commande rien de plus "
    "(18 crédits pour 6 images, pas 36), et la fiche du style, relue, dit « Planche en cours » avec les images reçues "
    "sur 6 (« Planche en cours · 3 images sur 6 »).",
    statut="validated",
)
def test_la_planche_d_un_style_ne_se_paie_qu_une_fois(atelier):
    style_id = _nouveau_style(atelier)
    solde_avant, images_avant = _solde(atelier), len(atelier.demandes_meshy("image"))

    # « Dessiner la planche » ; Meshy dessine lentement : il rend 3 images, les 3 autres restent en cours chez lui.
    atelier.retenir_images(3)
    r = atelier.appeler("POST", f"/styles/{style_id}/planche")
    attendu(r.code == 202, f"« Dessiner la planche » du style « {NOUVEAU_STYLE} » devrait partir (202) : {r!r}")
    atelier.pendant_le_dessin()
    # Pendant le dessin, la fenêtre fermée, la fiche du style se rouvre ; « Dessiner la planche » est cliqué encore.
    fiche = atelier.lire(f"/styles/{style_id}")
    encore = atelier.appeler("POST", f"/styles/{style_id}/planche")
    atelier.rendre_images()
    atelier.travailler()

    defauts = []
    images = len(atelier.demandes_meshy("image")) - images_avant
    debit = solde_avant - _solde(atelier)
    planche = atelier.lire(f"/styles/{style_id}").get("planche") or []
    if images != IMAGES_PLANCHE or debit != 3 * IMAGES_PLANCHE or len(planche) != IMAGES_PLANCHE:
        defauts.append(
            f"redemandée pendant le dessin, la planche ne devrait rien commander de plus, {IMAGES_PLANCHE} images pour "
            f"{3 * IMAGES_PLANCHE} crédits : Meshy a reçu {images} demande(s) d'image et débité {debit} crédits, la "
            f"planche a {len(planche)} image(s) (le second clic : {encore!r})"
        )
    textes = [_sans_insecables(t) for t in _tous_les_textes(fiche)]
    if PLANCHE_EN_COURS not in textes:
        dit = [t for t in textes if "planche" in t.casefold() or "cours" in t.casefold()]
        defauts.append(
            f"relue pendant le dessin, 3 images reçues de Meshy sur 6, la fiche du style devrait dire « "
            f"{PLANCHE_EN_COURS} » : "
            + (f"elle dit {dit}" if dit else "elle ne dit rien d'une planche en cours")
        )
    attendu(not defauts, f"la planche du style « {NOUVEAU_STYLE} » : " + " ; ".join(defauts))


@phrase(
    "R-13",
    "Un texte renommé « vue-du-port.png », déposé comme image d'inspiration d'un style, est refusé avec « Ce fichier "
    "n'est pas une image » sous le champ des images ; le style n'a toujours aucune inspiration.",
    statut="validated",
)
def test_une_fausse_image_d_inspiration_est_refusee(atelier):
    style_id = _nouveau_style(atelier)
    r = atelier.appeler("POST", f"/styles/{style_id}/inspirations", files={CHAMP_DES_IMAGES: TEXTE_RENOMME})
    defauts = _pas_a_cote_du_champ(
        r, CHAMP_DES_IMAGES, PAS_UNE_IMAGE, f"un texte renommé « {TEXTE_RENOMME[0]} » déposé comme image d'inspiration"
    )
    inspirations = atelier.lire(f"/styles/{style_id}").get("inspirations")
    if inspirations:
        defauts.append(f"refusé, le fichier ne devrait pas devenir une inspiration du style : il en a {inspirations}")
    attendu(not defauts, f"une fausse image d'inspiration pour « {NOUVEAU_STYLE} » : " + " ; ".join(defauts))
