"""Réglages : les outils se règlent sans deviner. « Tester » essaie ce qui est tapé, la pastille d'un outil dit l'état
de la valeur enregistrée, avec l'heure de son dernier test ; Blender réparé, ce qui avait échoué faute de lui repart
d'un geste ; et l'app dit d'elle-même, dès l'accueil, quand Blender manque ou qu'elle ne fabrique plus. En simulé, un
service et le compteur de crédits le disent en toutes lettres ; dans la liste des tâches, le lien d'un projet mène à
l'étape de son travail. L'argent de Meshy et de Claude est gardé : passer en réel demande une clé testée et dit le
prix avant, le plafond Meshy se baisse sans dépasser les crédits du mois, les relances automatiques s'arrêtent à 3 et
disent leur prix, et le mois de Meshy (compteur simulé, alerte) se compte depuis le jour de renouvellement réglé.
Réglages est sûr de l'ordinateur comme du téléphone : deux appareils n'écrasent pas leurs réglages, le fichier des
réglages garde ses explications et ne se lit que par le compte, le chemin d'un outil ne se change que sur
l'ordinateur, et l'app ouverte au réseau ne sert que les appareils acceptés ; ni une page d'un autre site ni un autre
nom ne la font agir, et un appareil retiré ou refusé ne revient qu'en redemandant l'accès."""

import re
import stat
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

import yaml

from tests.acceptance.acceptance_banc import RACINE, attendu, phrase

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


# --- l'argent de Meshy et de Claude : passer en réel, le plafond, les relances, le mois de Meshy ---------------

# Ce que « Enregistrer » répond sous l'interrupteur « Simulé / Réel » d'un service passé en réel sans un test réussi de
# sa clé.
TESTE_D_ABORD = {"meshy": "Teste d'abord ta clé Meshy", "claude": "Teste d'abord ta clé Claude"}
# Un autre réglage de la même page, changé en même temps que l'interrupteur : la page refusée, il ne doit pas rester.
AUTRE_REGLAGE = {"meshy": ("services.meshy.alerte_pct", 90), "claude": ("services.claude.plafond_mensuel_usd", 10.0)}
# Le prix du réel, d'après les tarifs : Meshy en crédits ; Claude en dollars, au plus, et son plafond du mois d'office.
PRIX_MESHY = "3 crédits l'image, 30 l'objet"
PLAFOND_CLAUDE = "5,00 $"
AU_PLUS = re.compile(r"\d+,\d{2} \$ au plus|au plus \d+,\d{2} \$")
# « Plafond Meshy », dans la carte de Meshy, et ce qu'en dit un refus.
PLAFOND_MESHY = "plafond_mensuel_credits"
PLAFOND_HORS_REGLE = "Un nombre entre 0 et 1 000, tes crédits mensuels"
RELANCES_HORS_REGLE = "Un nombre entre 0 et 3"
NOTE_RELANCES = "Un objet fait par IA qui rate ses contrôles est recommandé à Meshy : 30 crédits chaque fois."
JOUR_HORS_REGLE = "Un jour entre le 1er et le 28"
RENOUVELES_LE_10_JANVIER = "Renouvelés le 10 janvier"
ALERTE_80 = "Crédits Meshy à 80 % (simulé)"


def _champ(reglages: dict, chemin: str):
    """La valeur d'un champ de Réglages, par son chemin (« services.meshy.mode ») ; None s'il n'y est pas."""
    valeur = reglages
    for cle in chemin.split("."):
        valeur = valeur.get(cle) if isinstance(valeur, dict) else None
    return valeur


def _enregistrer(atelier, changements: dict):
    """Réglages : ces champs changés ({chemin : valeur}), puis « Enregistrer » ; la page part entière, telle que l'écran
    l'a lue, comme l'interface l'envoie. Renvoie la réponse de l'app, qu'elle accepte ou refuse."""
    reglages = atelier.lire("/reglages")
    for chemin, valeur in changements.items():
        *sections, champ = chemin.split(".")
        cible = reglages
        for cle in sections:
            cible = cible.setdefault(cle, {})
        cible[champ] = valeur
    return atelier.appeler("PUT", "/reglages", json=reglages)


def _relu(atelier, *chemins: str) -> list:
    """Réglages rouvert : la valeur de chacun de ces champs."""
    reglages = atelier.lire("/reglages")
    return [_champ(reglages, c) for c in chemins]


def _compteur(atelier) -> str:
    """Le compteur de crédits de l'en-tête, en toutes lettres."""
    return _sans_insecables(str((atelier.lire("/menu").get("credits") or {}).get("texte")))


def _looks_demandes(atelier, nombre: int) -> tuple[int, list[dict]]:
    """Un projet dont seuls les `nombre` premiers objets faits par IA restent cochés ; « Choisir les looks » : leurs 4
    images sont arrivées au Look, 12 crédits par objet, aucune choisie."""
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
    return lot_id, gardes


def _images_au_look(atelier, lot_id: int, objet: dict) -> set:
    """Les images que le Look montre pour l'objet."""
    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None) or {}
    return {p["id"] for p in vue.get("propositions") or []}


def _quatre_autres(atelier, lot_id: int, objet: dict) -> None:
    """« 4 autres · 12 crédits » pour l'objet, au Look ; le travail de fond fait dessiner les images."""
    r = atelier.appeler("POST", f"/lots/{lot_id}/objets/{objet['id']}/propositions", json={})
    attendu(r.code == 202, f"« 4 autres » pour « {objet['nom']} » devrait partir (202) : {r!r}")
    atelier.travailler()


def _series(atelier, lot_id: int) -> list:
    """Les travaux qui font dessiner les images du Look : leur état et leur erreur, en mots de l'écran."""
    return [(t["etat"], t["erreur"]) for t in atelier.fabrication(lot_id)["taches"] if t["type"] == "references_images"]


def _alertes(atelier) -> list[tuple[str, date]]:
    """Les alertes de crédits que la cloche a reçues, de la plus ancienne à la plus récente : leur titre, et leur jour à
    l'heure de la machine."""
    recues = [
        n
        for n in atelier.lire("/notifications")["notifications"]
        if str(n.get("titre")).startswith("Crédits Meshy à")
    ]
    return [
        (n["titre"], datetime.fromisoformat(str(n["date"])).astimezone().date())
        for n in sorted(recues, key=lambda n: str(n["date"]))
    ]


@phrase(
    "R-14",
    "Dans Réglages, « Enregistrer » avec Meshy passé en « Réel » sans un test réussi de sa clé est refusé : « Teste "
    "d'abord ta clé Meshy », sous l'interrupteur de Meshy ; Meshy reste « Simulé », et rien de la page n'est "
    "enregistré. De même pour Claude : « Teste d'abord ta clé Claude ».",
    statut="validated",
)
def test_passer_en_reel_sans_cle_testee_est_refuse(atelier):
    for service, nom in (("meshy", "Meshy"), ("claude", "Claude")):
        interrupteur = f"services.{service}.mode"
        autre, valeur = AUTRE_REGLAGE[service]
        mode, avant = _relu(atelier, interrupteur, autre)
        attendu(mode == "simule", f"{nom} devrait être en mode simulé (le réglage du banc) : mode {mode!r}")

        # L'interrupteur de la carte sur « Réel », sans clé ni test, et un autre réglage de la page changé ;
        # « Enregistrer ».
        r = _enregistrer(atelier, {interrupteur: "reel", autre: valeur})
        defauts = _pas_a_cote_du_champ(
            r, interrupteur, TESTE_D_ABORD[service], f"{nom} passé en « Réel » sans un test réussi de sa clé"
        )
        mode, apres = _relu(atelier, interrupteur, autre)
        if mode != "simule":
            defauts.append(f"{nom} devrait rester « Simulé » : Réglages rouvert, il est {mode!r}")
        if apres != avant:
            defauts.append(f"rien de la page ne devrait être enregistré : « {autre} » passe de {avant!r} à {apres!r}")
        attendu(not defauts, f"« Enregistrer » avec {nom} en « Réel », sa clé jamais testée : " + " ; ".join(defauts))


@phrase(
    "R-15",
    "Avant de passer un service en « Réel », Réglages dit ce qu'il coûte, d'après ses tarifs, dans un texte qui vient "
    "de l'API : pour Meshy « 3 crédits l'image, 30 l'objet » ; pour Claude, le prix au plus d'une liste et celui d'un "
    "avis, en dollars, et son plafond du mois, « 5,00 $ » d'office.",
    statut="validated",
)
def test_reglages_dit_le_prix_du_reel_avant_de_le_passer(atelier):
    # Réglages, tel que l'écran le lit en s'ouvrant : Meshy et Claude en simulé, leurs réglages d'office.
    textes = [_sans_insecables(t) for t in _tous_les_textes(atelier.lire("/reglages"))]
    # Un texte se lit par morceaux : une phrase, une ligne, ce qui sépare un « ; ».
    morceaux = [m.strip() for t in textes for m in re.split(r"\n|;|\.\s", t) if m.strip()]
    defauts = []
    if not any(PRIX_MESHY in t for t in textes):
        defauts.append(f"pour Meshy, Réglages devrait dire « {PRIX_MESHY} »")
    for quoi, mot in (("d'une liste", "liste"), ("d'un avis", "avis")):
        if not any(mot in m.casefold() and AU_PLUS.search(m) for m in morceaux):
            defauts.append(f"pour Claude, Réglages devrait dire le prix au plus {quoi}, en dollars")
    if not any("plafond" in m.casefold() and PLAFOND_CLAUDE in m for m in morceaux):
        defauts.append(f"pour Claude, Réglages devrait dire son plafond du mois, « {PLAFOND_CLAUDE} » d'office")
    prix = [t for t in textes if "crédit" in t or "$" in t or "plafond" in t.casefold()]
    attendu(
        not defauts,
        "avant de passer un service en « Réel », Réglages devrait dire ce qu'il coûte : "
        + " ; ".join(defauts)
        + (f" ; ce qu'il dit des prix : {prix}" if prix else " ; aucun de ses textes ne parle de prix"),
    )


@phrase(
    "R-16",
    "Réglages propose « Plafond Meshy », qui vaut d'office les crédits mensuels (1 000 crédits) ; il se baisse (100 est "
    "enregistré et relu) mais ne monte pas au-dessus : 1 200 est refusé avec « Un nombre entre 0 et 1 000, tes "
    "crédits mensuels » sous le champ, et rien de la page n'est enregistré.",
    statut="validated",
)
def test_le_plafond_meshy_se_baisse_sans_depasser_les_credits_du_mois(atelier):
    plafond = f"services.meshy.{PLAFOND_MESHY}"
    meshy = atelier.lire("/reglages")["services"]["meshy"]
    attendu(
        meshy.get(PLAFOND_MESHY) == meshy.get("credits_mensuels") == 1000,
        f"la carte de Meshy devrait proposer « Plafond Meshy » ({plafond}), qui vaut d'office ses crédits mensuels, "
        f"1 000 : elle porte {meshy!r}",
    )

    # « Plafond Meshy » : 100, enregistré.
    r = _enregistrer(atelier, {plafond: 100})
    attendu(r.code == 200, f"un plafond Meshy de 100 crédits devrait être enregistré : {r!r}")
    (lu,) = _relu(atelier, plafond)
    attendu(lu == 100, f"Réglages rouvert, le plafond Meshy devrait valoir 100 : {lu!r}")

    # « Plafond Meshy » : 1 200, plus que les crédits du mois, et l'alerte changée avec ; « Enregistrer ».
    (alerte,) = _relu(atelier, "services.meshy.alerte_pct")
    r = _enregistrer(atelier, {plafond: 1200, "services.meshy.alerte_pct": 90})
    defauts = _pas_a_cote_du_champ(r, plafond, PLAFOND_HORS_REGLE, "un plafond Meshy de 1 200, au-dessus des 1 000 du mois")
    lu, apres = _relu(atelier, plafond, "services.meshy.alerte_pct")
    if lu != 100 or apres != alerte:
        defauts.append(
            f"rien de la page ne devrait être enregistré : le plafond vaut {lu!r} (100 avant), l'alerte {apres!r} "
            f"({alerte!r} avant)"
        )
    attendu(not defauts, "le plafond Meshy ne monte pas au-dessus des crédits du mois : " + " ; ".join(defauts))


@phrase(
    "R-17",
    "Dans Réglages, « Relances automatiques » va de 0 à 3 et dit son prix : 4 est refusé avec « Un nombre entre 0 et "
    "3 » sous le champ, et rien de la page n'est enregistré ; la note du champ, donnée par l'API, dit « Un objet fait "
    "par IA qui rate ses contrôles est recommandé à Meshy : 30 crédits chaque fois. »",
    statut="validated",
)
def test_les_relances_automatiques_vont_de_0_a_3_et_disent_leur_prix(atelier):
    relances, alerte = _relu(atelier, "files.relances_max", "services.meshy.alerte_pct")
    attendu(relances == 3, f"les relances automatiques devraient être réglées à 3, le réglage d'origine : {relances!r}")

    # « Relances automatiques » : 4, et l'alerte changée avec ; « Enregistrer ».
    r = _enregistrer(atelier, {"files.relances_max": 4, "services.meshy.alerte_pct": 90})
    defauts = _pas_a_cote_du_champ(r, "files.relances_max", RELANCES_HORS_REGLE, "4 relances automatiques")
    lu, apres = _relu(atelier, "files.relances_max", "services.meshy.alerte_pct")
    if lu != relances or apres != alerte:
        defauts.append(
            f"rien de la page ne devrait être enregistré : les relances valent {lu!r} ({relances!r} avant), l'alerte "
            f"{apres!r} ({alerte!r} avant)"
        )
    textes = [_sans_insecables(t) for t in _tous_les_textes(atelier.lire("/reglages"))]
    if not any(NOTE_RELANCES in t for t in textes):
        dit = [t for t in textes if "relance" in t.casefold() or "recommand" in t.casefold()]
        defauts.append(
            f"la note du champ devrait dire « {NOTE_RELANCES} » : "
            + (f"Réglages dit {dit}" if dit else "aucun texte de Réglages ne parle des relances")
        )
    attendu(not defauts, "« Relances automatiques » : " + " ; ".join(defauts))


@phrase(
    "R-18",
    "En simulé, le compteur de crédits revient à son total au jour de renouvellement : Meshy réglé à 24 crédits par "
    "mois, renouvelés le 15, les 24 dépensés le 10 décembre, le compteur dit « 0 crédit (simulé) » ; le 15 décembre, "
    "il dit « 24 crédits (simulé) », et « 4 autres » se commande (12 crédits).",
    statut="validated",
)
def test_en_simule_le_compteur_revient_a_son_total_au_renouvellement(atelier):
    atelier.nous_sommes_le("2026-12-10 10:00")
    # Réglages · Meshy : 24 crédits par mois, autant de plafond, renouvelés le 15.
    r = _enregistrer(
        atelier,
        {
            "services.meshy.credits_mensuels": 24,
            f"services.meshy.{PLAFOND_MESHY}": 24,
            "services.meshy.renouvellement_jour": 15,
        },
    )
    attendu(r.code == 200, f"Meshy réglé à 24 crédits par mois, renouvelés le 15, devrait s'enregistrer : {r!r}")
    # « Choisir les looks » pour 2 objets faits par IA : 8 images, les 24 crédits du mois.
    lot_id, objets = _looks_demandes(atelier, 2)
    compteur = _compteur(atelier)
    attendu(
        compteur == "0 crédit (simulé)",
        f"le 10 décembre, les 24 crédits du mois dépensés, le compteur devrait dire « 0 crédit (simulé) » : il dit "
        f"« {compteur} »",
    )

    # Le 15 décembre, jour du renouvellement.
    atelier.nous_sommes_le("2026-12-15 10:00")
    compteur = _compteur(atelier)
    attendu(
        compteur == "24 crédits (simulé)",
        f"le 15 décembre, jour du renouvellement, le compteur simulé devrait revenir à son total, « 24 crédits "
        f"(simulé) » : il dit « {compteur} »",
    )
    objet = objets[0]
    premieres, images_avant = _images_au_look(atelier, lot_id, objet), len(atelier.demandes_meshy("image"))
    _quatre_autres(atelier, lot_id, objet)
    images = len(atelier.demandes_meshy("image")) - images_avant
    nouvelles = _images_au_look(atelier, lot_id, objet) - premieres
    compteur = _compteur(atelier)
    attendu(
        images == 4 and len(nouvelles) == 4 and compteur == "12 crédits (simulé)",
        f"le 15 décembre, « 4 autres » pour « {objet['nom']} » devrait se commander, 4 images pour 12 crédits : Meshy "
        f"a reçu {images} demande(s) d'image, le Look montre {len(nouvelles)} nouvelle(s) image(s), le compteur dit "
        f"« {compteur} » ; les séries d'images : {_series(atelier, lot_id)}",
    )


@phrase(
    "R-19",
    "L'alerte « Crédits Meshy à 80 % » se compte par période de renouvellement : Meshy réglé à 15 crédits par mois, "
    "renouvelés le 15, l'alerte « Crédits Meshy à 80 % (simulé) » reçue le 20 novembre ne revient pas le 10 décembre, "
    "dans la même période, et n'empêche pas une nouvelle alerte le 16 décembre, une fois 12 crédits dépensés depuis "
    "le 15.",
    statut="validated",
)
def test_l_alerte_des_credits_se_compte_par_periode_de_renouvellement(atelier):
    atelier.nous_sommes_le("2026-11-20 10:00")
    # Réglages · Meshy : 15 crédits par mois, autant de plafond, renouvelés le 15 ; l'alerte d'office, à 80 %.
    r = _enregistrer(
        atelier,
        {
            "services.meshy.credits_mensuels": 15,
            f"services.meshy.{PLAFOND_MESHY}": 15,
            "services.meshy.renouvellement_jour": 15,
        },
    )
    attendu(r.code == 200, f"Meshy réglé à 15 crédits par mois, renouvelés le 15, devrait s'enregistrer : {r!r}")
    # « Choisir les looks » pour un objet fait par IA : 12 crédits sur 15, 80 % ; l'en-tête relit le compteur.
    lot_id, (objet,) = _looks_demandes(atelier, 1)
    atelier.lire("/menu")
    alertes = _alertes(atelier)
    attendu(
        alertes == [(ALERTE_80, date(2026, 11, 20))],
        f"le 20 novembre, 12 crédits dépensés sur 15, la cloche devrait recevoir « {ALERTE_80} » : elle a {alertes}",
    )

    # Le 10 décembre, toujours dans la période ouverte le 15 novembre : l'en-tête relit le compteur.
    atelier.nous_sommes_le("2026-12-10 10:00")
    atelier.lire("/menu")
    alertes = _alertes(atelier)
    attendu(
        len(alertes) == 1,
        f"le 10 décembre, dans la période renouvelée le 15 novembre, l'alerte du 20 novembre compte encore : aucune "
        f"nouvelle alerte ne devrait venir ; la cloche en a reçu {len(alertes)} : {alertes}",
    )

    # Le 16 décembre, dans la période ouverte le 15 : « 4 autres » pour l'objet, 12 crédits ; l'en-tête relit.
    atelier.nous_sommes_le("2026-12-16 10:00")
    atelier.lire("/menu")
    _quatre_autres(atelier, lot_id, objet)
    atelier.lire("/menu")
    alertes = _alertes(atelier)
    attendu(
        alertes == [(ALERTE_80, date(2026, 11, 20)), (ALERTE_80, date(2026, 12, 16))],
        f"le 16 décembre, 12 crédits dépensés depuis le renouvellement du 15, une nouvelle alerte « {ALERTE_80} » "
        f"devrait venir : la cloche a {alertes} ; le compteur dit « {_compteur(atelier)} » ; les séries d'images : "
        f"{_series(atelier, lot_id)}",
    )


@phrase(
    "R-20",
    "« Renouvellement » se règle sur n'importe quel jour du 1er au 28 : le 10 est enregistré, et le 14 décembre le "
    "menu dit « Renouvelés le 10 janvier » ; le 29 est refusé avec « Un jour entre le 1er et le 28 » sous le champ, et "
    "rien de la page n'est enregistré.",
    statut="validated",
)
def test_le_renouvellement_se_regle_du_1er_au_28(atelier):
    atelier.nous_sommes_le("2026-12-14 10:00")
    jour = "services.meshy.renouvellement_jour"

    # « Renouvellement » : le 10, enregistré.
    r = _enregistrer(atelier, {jour: 10})
    attendu(r.code == 200, f"un renouvellement le 10 devrait être enregistré (200) : {r!r}")
    (lu,) = _relu(atelier, jour)
    attendu(lu == 10, f"Réglages rouvert, le renouvellement devrait tomber le 10 : {lu!r}")
    renouvellement = (atelier.lire("/menu").get("credits") or {}).get("renouvellement")
    attendu(
        renouvellement == RENOUVELES_LE_10_JANVIER,
        f"le 14 décembre, renouvelés le 10, le menu devrait dire « {RENOUVELES_LE_10_JANVIER} » : il dit "
        f"{renouvellement!r}",
    )

    # « Renouvellement » : le 29, et l'alerte changée avec ; « Enregistrer ».
    (alerte,) = _relu(atelier, "services.meshy.alerte_pct")
    r = _enregistrer(atelier, {jour: 29, "services.meshy.alerte_pct": 90})
    defauts = _pas_a_cote_du_champ(r, jour, JOUR_HORS_REGLE, "un renouvellement le 29")
    lu, apres = _relu(atelier, jour, "services.meshy.alerte_pct")
    if lu != 10 or apres != alerte:
        defauts.append(
            f"rien de la page ne devrait être enregistré : le renouvellement tombe le {lu!r} (le 10 avant), l'alerte "
            f"vaut {apres!r} ({alerte!r} avant)"
        )
    attendu(not defauts, "« Renouvellement » du 1er au 28 : " + " ; ".join(defauts))


# --- Réglages sûrs, de l'ordinateur comme du téléphone ---------------------------------------------------------

# Deux téléphones du réseau, qui ouvrent l'app par l'interface ouverte au réseau (Atelier.telephone).
TELEPHONE, AUTRE_TELEPHONE = "192.168.1.42", "192.168.1.77"
EN_ATTENTE = "En attente de ton accord sur l'ordinateur"
DEMANDE_D_ACCES = "Un appareil demande l'accès"
ACCEPTER, REFUSER, RETIRER = "Accepter", "Refuser", "Retirer"
OUVERTE_AU_RESEAU = "Ouverte aux appareils de ton réseau"
SUR_L_ORDINATEUR = "Le chemin d'un outil se change sur l'ordinateur où tourne l'app"
# Sous le champ d'un réglage que l'autre appareil a changé depuis que la page est ouverte.
CHANGE_AILLEURS = "Changé sur un autre appareil à 10 h 12 : 90 %"


def _boutons_de(reponse, texte: str) -> list[dict]:
    """Les boutons d'une réponse de l'API, à tout niveau, qui portent ce texte (« texte ») et disent où ils envoient."""
    trouves = []

    def parcourir(valeur) -> None:
        if isinstance(valeur, dict):
            if _sans_insecables(str(valeur.get("texte") or "")) == texte and valeur.get("post"):
                trouves.append(valeur)
            for v in valeur.values():
                parcourir(v)
        elif isinstance(valeur, list):
            for v in valeur:
                parcourir(v)

    parcourir(reponse)
    return trouves


def _lignes_de(reponse, texte: str) -> list[dict]:
    """Les lignes d'une réponse de l'API qui portent un bouton à ce texte : chaque objet dont le bouton est l'une des
    valeurs, ou dans l'une de ses listes (la ligne d'un appareil et son « Retirer »)."""
    lignes = []

    def bouton(valeur) -> bool:
        return (
            isinstance(valeur, dict)
            and _sans_insecables(str(valeur.get("texte") or "")) == texte
            and bool(valeur.get("post"))
        )

    def parcourir(valeur) -> None:
        if isinstance(valeur, dict):
            if any(bouton(v) or (isinstance(v, list) and any(map(bouton, v))) for v in valeur.values()):
                lignes.append(valeur)
            for v in valeur.values():
                parcourir(v)
        elif isinstance(valeur, list):
            for v in valeur:
                parcourir(v)

    parcourir(reponse)
    return lignes


def _dit(reponse, texte: str) -> bool:
    """Un texte de la réponse dit ceci."""
    return any(texte in _sans_insecables(t) for t in _tous_les_textes(reponse))


def _demande_d_acces(atelier) -> dict | None:
    """Sur l'ordinateur, la demande d'accès d'un appareil, à l'accueil (un bandeau « Un appareil demande l'accès… »)."""
    bandeaux = atelier.lire("/menu").get("bandeaux") or []
    return next((b for b in bandeaux if _sans_insecables(str(b.get("texte") or "")).startswith(DEMANDE_D_ACCES)), None)


def _telephone_accepte(atelier, adresse: str = TELEPHONE):
    """Le téléphone ouvre l'app ; si elle le fait attendre l'accord de l'ordinateur, l'ordinateur l'accepte
    (« Accepter » de sa demande d'accès). Renvoie le téléphone, que l'app sert."""
    telephone = atelier.telephone(adresse)
    if telephone.appeler("GET", "/menu").code != 200:
        demande = _demande_d_acces(atelier) or {}
        accepter = next((b for b in _boutons_de(demande, ACCEPTER)), None)
        attendu(
            accepter is not None,
            f"le téléphone attend : l'ordinateur devrait recevoir « {DEMANDE_D_ACCES} » avec « {ACCEPTER} » : {demande!r}",
        )
        r = _cliquer(atelier, accepter)
        attendu(200 <= r.code < 300, f"« {ACCEPTER} » le téléphone devrait être accepté : {r!r}")
    r = telephone.appeler("GET", "/menu")
    attendu(r.code == 200, f"accepté, le téléphone devrait se servir de l'app : {r!r}")
    return telephone


def _explications(texte: str) -> list[str]:
    """Les explications écrites à la main dans un fichier de réglages : chaque commentaire, depuis son « # »."""
    return [ligne[ligne.index("#") :].strip() for ligne in texte.splitlines() if "#" in ligne]


def _au_dessus_de_blender(texte: str) -> list[str]:
    """Les lignes d'explication entre « blender: » et son « chemin: », dans un fichier de réglages."""
    lignes = [ligne.strip() for ligne in texte.splitlines()]
    if "blender:" not in lignes:
        return []
    dessus = []
    for ligne in lignes[lignes.index("blender:") + 1 :]:
        if ligne.startswith("chemin:"):
            return dessus
        if ligne.startswith("#"):
            dessus.append(ligne)
    return []


@phrase(
    "R-21",
    "Le téléphone enregistre « Prévenir à 90 % » ; l'ordinateur, dont Réglages était ouvert avant, enregistre ensuite "
    "« Crédits mensuels : 2 000 » : les deux restent. Quand les deux ont changé le même réglage, le second est refusé, "
    "avec sous le champ « Changé sur un autre appareil à 10 h 12 : 90 % », et rien n'est écrasé.",
    statut="validated",
)
def test_deux_appareils_n_ecrasent_pas_leurs_reglages(atelier):
    atelier.nous_sommes_le("2026-12-14 10:10")
    telephone = _telephone_accepte(atelier)
    # À 10 h 10, l'ordinateur a Réglages ouvert, dans deux onglets, avant que le téléphone ne change rien.
    page, autre_onglet = atelier.lire("/reglages"), atelier.lire("/reglages")

    # À 10 h 12, le téléphone : « Prévenir à 90 % », enregistré.
    atelier.nous_sommes_le("2026-12-14 10:12")
    sur_le_telephone = telephone.lire("/reglages")
    sur_le_telephone["services"]["meshy"]["alerte_pct"] = 90
    r = telephone.appeler("PUT", "/reglages", json=sur_le_telephone)
    attendu(r.code == 200, f"depuis le téléphone, « Prévenir à 90 % » devrait s'enregistrer : {r!r}")

    # À 10 h 13, l'ordinateur, sur la page ouverte avant : « Crédits mensuels : 2 000 ».
    atelier.nous_sommes_le("2026-12-14 10:13")
    page["services"]["meshy"]["credits_mensuels"] = 2000
    r = atelier.appeler("PUT", "/reglages", json=page)
    alerte, credits = _relu(atelier, "services.meshy.alerte_pct", "services.meshy.credits_mensuels")
    attendu(
        r.code == 200 and alerte == 90 and credits == 2000,
        f"« Prévenir à 90 % » du téléphone et « Crédits mensuels : 2 000 » de l'ordinateur devraient rester tous les "
        f"deux : l'ordinateur reçoit {r.code} ; relus, l'alerte vaut {alerte!r} (90 attendu), les crédits mensuels "
        f"{credits!r} (2 000 attendus)",
    )

    # À 10 h 14, l'ordinateur, dans l'autre onglet ouvert avant : « Prévenir » sur « Ne pas prévenir ».
    atelier.nous_sommes_le("2026-12-14 10:14")
    autre_onglet["services"]["meshy"]["alerte_pct"] = 0
    r = atelier.appeler("PUT", "/reglages", json=autre_onglet)
    defauts = _pas_a_cote_du_champ(
        r, "services.meshy.alerte_pct", CHANGE_AILLEURS, "« Ne pas prévenir », quand le téléphone a choisi 90 % à 10 h 12"
    )
    alerte, credits = _relu(atelier, "services.meshy.alerte_pct", "services.meshy.credits_mensuels")
    if alerte != 90 or credits != 2000:
        defauts.append(
            f"rien ne devrait être écrasé : l'alerte vaut {alerte!r} (90 attendu), les crédits mensuels {credits!r} "
            "(2 000 attendus)"
        )
    attendu(not defauts, "le même réglage changé sur deux appareils : " + " ; ".join(defauts))


@phrase(
    "R-22",
    "Le fichier des réglages tel que l'app le crée au premier lancement, copie de config.local.example.yaml avec ses "
    "explications écrites à la main, les garde après « Enregistrer » : la consigne des chemins sous Windows (« Sous "
    "Windows, entre guillemets simples… ») est toujours juste au-dessus du chemin de Blender, et la valeur changée est "
    "écrite.",
    statut="validated",
)
def test_enregistrer_garde_les_explications_du_fichier_des_reglages(atelier):
    # Le premier lancement de l'app : le fichier des réglages n'existe pas encore ; son lanceur le crée, avec le chemin
    # de Blender qu'il trouve sur la machine (la doublure du banc, par son chemin complet), puis l'app démarre.
    atelier.premier_lancement()
    exemple = (RACINE / "config.local.example.yaml").read_text(encoding="utf-8")
    consigne = _au_dessus_de_blender(exemple)
    attendu(
        any("Sous Windows" in ligne for ligne in consigne),
        f"le fichier d'exemple devrait porter la consigne des chemins sous Windows au-dessus du chemin de Blender : "
        f"{consigne}",
    )
    fichier = atelier.dossier / "config.local.yaml"
    attendu(fichier.is_file(), "au premier lancement, l'app devrait créer le fichier des réglages : il n'existe pas")
    cree = fichier.read_text(encoding="utf-8")
    manquent = [e for e in _explications(exemple) if e not in _explications(cree)]
    attendu(
        not manquent,
        f"au premier lancement, le fichier des réglages devrait être la copie de l'exemple, avec ses explications : "
        f"{len(manquent)} sur {len(_explications(exemple))} manquent, dont {manquent[:3]}",
    )
    # Le chemin de Blender que le fichier créé porte : « Enregistrer » ne devrait pas le changer.
    blender_cree = ((yaml.safe_load(cree) or {}).get("blender") or {}).get("chemin")

    # « Prévenir à 90 % », enregistré.
    r = _enregistrer(atelier, {"services.meshy.alerte_pct": 90})
    attendu(r.code == 200, f"« Prévenir à 90 % » devrait s'enregistrer : {r!r}")
    texte = fichier.read_text(encoding="utf-8")
    defauts = []
    if perdues := [e for e in _explications(exemple) if e not in _explications(texte)]:
        defauts.append(
            f"les explications du fichier devraient rester : {len(perdues)} sur {len(_explications(exemple))} sont "
            f"perdues, dont {perdues[:3]} ; il en reste {_explications(texte)}"
        )
    if _au_dessus_de_blender(texte) != consigne:
        defauts.append(
            f"la consigne des chemins sous Windows devrait rester juste au-dessus du chemin de Blender : il y a "
            f"{_au_dessus_de_blender(texte)}"
        )
    relu = yaml.safe_load(texte) or {}
    alerte = ((relu.get("services") or {}).get("meshy") or {}).get("alerte_pct")
    blender = (relu.get("blender") or {}).get("chemin")
    if alerte != 90 or blender != blender_cree:
        defauts.append(
            f"le fichier devrait porter la valeur changée et le reste : alerte {alerte!r} (90 attendu), chemin de "
            f"Blender {blender!r} ({blender_cree!r}, celui du fichier créé, attendu)"
        )
    attendu(not defauts, "le fichier des réglages après « Enregistrer » : " + " ; ".join(defauts))


@phrase(
    "R-23",
    "Après « Enregistrer », le fichier des réglages, qui garde les clés de Meshy, de Claude et d'itch.io, ne se lit que "
    "par le compte de l'utilisateur (droits 600), même s'il était lisible par tous avant.",
    statut="validated",
)
def test_le_fichier_des_reglages_ne_se_lit_que_par_le_compte(atelier):
    fichier = atelier.dossier / "config.local.yaml"
    fichier.chmod(0o644)
    # La clé de Meshy tapée, et « Enregistrer ».
    r = _enregistrer(atelier, {"services.meshy.cle_api": "cle-de-meshy-abcd"})
    attendu(r.code == 200, f"la clé de Meshy devrait s'enregistrer : {r!r}")
    droits = stat.S_IMODE(fichier.stat().st_mode)
    attendu(
        droits == 0o600 and "cle-de-meshy-abcd" in fichier.read_text(encoding="utf-8"),
        f"le fichier des réglages, qui garde la clé, ne devrait se lire que par le compte de l'utilisateur (droits "
        f"600) : droits {oct(droits)[2:]}",
    )


@phrase(
    "R-24",
    "Depuis un téléphone accepté, « Tester » et « Utiliser » sur le chemin de Blender sont refusés avec « Le chemin "
    "d'un outil se change sur l'ordinateur où tourne l'app », et rien n'est lancé ; « Enregistrer » depuis le téléphone "
    "garde le chemin enregistré ; la carte de Blender, lue depuis le téléphone, le dit avec cette phrase ; « Relancer » "
    "marche depuis le téléphone.",
    statut="validated",
)
def test_le_chemin_d_un_outil_se_change_sur_l_ordinateur(atelier):
    telephone = _telephone_accepte(atelier)
    # Un programme qui existe, que « Tester » lancerait : la doublure de Blender, par son chemin complet.
    autre = str(atelier.dossier / "bin" / "blender")
    (enregistre,) = _relu(atelier, "outils.blender.chemin")
    lances = len(atelier.appels("blender"))
    defauts = []
    for geste, chemin in (("« Tester »", "/reglages/tester/blender"), ("« Utiliser »", "/reglages/utiliser/blender")):
        r = telephone.appeler("POST", chemin, json={"chemin": autre})
        refus = _sans_insecables(str(r.corps.get("erreur") or "")) if isinstance(r.corps, dict) else str(r.corps)
        if not 400 <= r.code < 500 or SUR_L_ORDINATEUR not in refus:
            defauts.append(
                f"{geste} sur le chemin de Blender devrait être refusé avec « {SUR_L_ORDINATEUR} » : l'app répond "
                f"{r.code} {r.corps!r}"[:400]
            )
    if lances := len(atelier.appels("blender")) - lances:
        defauts.append(f"rien ne devrait être lancé : Blender l'a été {lances} fois")

    # « Enregistrer » depuis le téléphone, le chemin de Blender changé dans la page.
    page = telephone.lire("/reglages")
    page["outils"]["blender"]["chemin"] = autre
    telephone.appeler("PUT", "/reglages", json=page)
    if (chemin := _relu(atelier, "outils.blender.chemin")[0]) != enregistre:
        defauts.append(
            f"« Enregistrer » depuis le téléphone devrait garder le chemin de Blender enregistré, « {enregistre} » : il "
            f"devient « {chemin} »"
        )
    carte = _carte(telephone.lire("/reglages"), "blender")
    if not _dit(carte, SUR_L_ORDINATEUR):
        defauts.append(
            f"lue depuis le téléphone, la carte de Blender devrait dire « {SUR_L_ORDINATEUR} » : elle dit "
            f"{_tous_les_textes(carte)}"
        )
    r = telephone.appeler("POST", "/worker/relancer")
    if not 200 <= r.code < 300:
        defauts.append(f"« Relancer » devrait marcher depuis le téléphone : {r!r}")
    attendu(not defauts, "le chemin d'un outil, depuis le téléphone : " + " ; ".join(defauts))


@phrase(
    "R-25",
    "Ouverte au réseau, l'app ne sert un nouvel appareil qu'une fois accepté depuis l'ordinateur : le téléphone voit "
    "« En attente de ton accord sur l'ordinateur » et ne lit ni ne change rien ; l'ordinateur reçoit « Un appareil "
    "demande l'accès » avec « Accepter » et « Refuser » ; accepté, le téléphone se sert de l'app ; Réglages dit "
    "« Ouverte aux appareils de ton réseau » avec cet appareil, et « Retirer » lui ferme l'app de nouveau. Un appareil "
    "refusé reste dehors.",
    statut="validated",
)
def test_l_app_ne_sert_que_les_appareils_acceptes(atelier):
    telephone = atelier.telephone(TELEPHONE)
    # Le téléphone ouvre l'app, puis tente de lire les projets et de changer un réglage.
    accueil = telephone.appeler("GET", "/menu")
    projets = telephone.appeler("GET", "/lots")
    page = atelier.lire("/reglages")
    page["services"]["meshy"]["alerte_pct"] = 90
    change = telephone.appeler("PUT", "/reglages", json=page)
    (alerte,) = _relu(atelier, "services.meshy.alerte_pct")
    attendu(
        400 <= accueil.code < 500
        and _dit(accueil.corps, EN_ATTENTE)
        and 400 <= projets.code < 500
        and 400 <= change.code < 500
        and alerte == 80,
        f"pas encore accepté, le téléphone devrait voir « {EN_ATTENTE} », sans rien lire ni changer : l'accueil lui "
        f"répond {accueil.code} {accueil.corps!r}"[:300]
        + f" ; les projets, {projets.code} ; « Enregistrer », {change.code} ; l'alerte vaut {alerte!r} (80 avant)",
    )

    # L'ordinateur reçoit la demande ; « Accepter ».
    demande = _demande_d_acces(atelier) or {}
    accepter, refuser = _boutons_de(demande, ACCEPTER), _boutons_de(demande, REFUSER)
    attendu(
        demande and accepter and refuser,
        f"l'ordinateur devrait recevoir « {DEMANDE_D_ACCES} » avec « {ACCEPTER} » et « {REFUSER} » : l'accueil dit "
        f"{_textes(atelier.lire('/menu').get('bandeaux'))}",
    )
    r = _cliquer(atelier, accepter[0])
    accueil, projets = telephone.appeler("GET", "/menu"), telephone.appeler("GET", "/lots")
    attendu(
        200 <= r.code < 300 and accueil.code == 200 and projets.code == 200,
        f"accepté, le téléphone devrait se servir de l'app : « {ACCEPTER} » reçoit {r.code} ; le téléphone lit "
        f"l'accueil ({accueil.code}) et les projets ({projets.code})",
    )
    reglages = atelier.lire("/reglages")
    retirer = _boutons_de(reglages, RETIRER)
    # La ligne de l'appareil, celle qui porte son « Retirer » : elle dit son adresse.
    lignes = _lignes_de(reglages, RETIRER)
    attendu(
        _dit(reglages, OUVERTE_AU_RESEAU) and len(retirer) == 1 and lignes and _dit(lignes[0], TELEPHONE),
        f"Réglages devrait dire « {OUVERTE_AU_RESEAU} », avec cet appareil ({TELEPHONE}) et « {RETIRER} » sur sa "
        f"ligne : il dit "
        f"{[t for t in _tous_les_textes(reglages) if 'appareil' in t.casefold() or 'réseau' in t.casefold()]}, "
        f"{len(retirer)} bouton(s) « {RETIRER} », sur la ligne {[_tous_les_textes(ligne) for ligne in lignes]}",
    )

    # Un autre appareil demande l'accès ; « Refuser ».
    autre = atelier.telephone(AUTRE_TELEPHONE)
    attente = autre.appeler("GET", "/menu")
    refuser = _boutons_de(_demande_d_acces(atelier) or {}, REFUSER)
    attendu(
        400 <= attente.code < 500 and refuser,
        f"un autre appareil devrait attendre, et l'ordinateur pouvoir le refuser : il reçoit {attente.code} ; boutons "
        f"« {REFUSER} » : {len(refuser)}",
    )
    _cliquer(atelier, refuser[0])
    dehors = [autre.appeler("GET", chemin).code for chemin in ("/menu", "/lots")]
    attendu(
        all(400 <= code < 500 for code in dehors),
        f"refusé, l'autre appareil devrait rester dehors : l'accueil et les projets lui répondent {dehors}",
    )

    # « Retirer » le téléphone accepté.
    r = _cliquer(atelier, retirer[0])
    projets = telephone.appeler("GET", "/lots")
    attendu(
        200 <= r.code < 300 and 400 <= projets.code < 500,
        f"« {RETIRER} » devrait fermer l'app au téléphone de nouveau : « {RETIRER} » reçoit {r.code}, le téléphone lit "
        f"les projets ({projets.code})",
    )


# --- ni une page d'un autre site ni un autre nom ; un appareil retiré ou refusé redemande l'accès ----------------

# Une page d'un autre site, ouverte dans le navigateur de l'ordinateur : ce que le navigateur ajoute à ce qu'elle envoie
# à l'app, s'il est d'aujourd'hui, ou ancien (l'origine seule). Le client du banc, sans ces en-têtes, est l'app.
AUTRE_SITE = "http://autre-site.example"
DEPUIS_UN_AUTRE_SITE = {
    "un navigateur d'aujourd'hui": {"Origin": AUTRE_SITE, "Sec-Fetch-Site": "cross-site"},
    "un navigateur ancien, qui n'envoie que l'origine": {"Origin": AUTRE_SITE},
}
# Ce que la page de l'autre site envoie aussi, comme les boutons de l'app : « Tester » sur le chemin de Blender, sans
# chemin tapé (il essaie le chemin enregistré), et « Relancer ».
TESTER_BLENDER = {"post": "/api/reglages/tester/blender"}
RELANCER_LE_TRAVAIL = {"post": "/api/worker/relancer"}
# Le nom d'un autre site, qu'il fait pointer vers l'ordinateur (« DNS rebinding ») : l'en-tête Host que le navigateur
# de l'ordinateur envoie alors à l'API, sur le port de l'API.
SOUS_UN_AUTRE_NOM = "autre-site.example:8000"
# Les noms sous lesquels l'app s'ouvre : l'API sur l'ordinateur, l'interface sur l'ordinateur, et l'adresse de
# l'ordinateur sur le réseau, par laquelle le téléphone ouvre l'app.
NOMS_DE_L_APP = ("127.0.0.1:8000", "localhost:5173", "192.168.1.10:5173")
RETIRE = "L'ordinateur a retiré l'accès à cet appareil"
REFUSE = "L'ordinateur a refusé l'accès à cet appareil"
REDEMANDER = "Redemander l'accès"
# Un appareil retiré ou refusé revient, plusieurs fois : il rouvre l'app, et sa page d'attente relit toutes les 3 s.
VENUES = 3


def _envoyer(atelier, bouton: dict, entetes: dict[str, str]):
    """Le geste d'un bouton (« post » : /api/…, avec son « corps » s'il en a un), envoyé par le navigateur de
    l'ordinateur avec ces en-têtes."""
    chemin = str(bouton.get("post")).removeprefix("/api")
    return atelier.appeler("POST", chemin, json=bouton.get("corps"), headers=entetes)


def _cliquer_depuis(appareil, bouton: dict):
    """Un clic, sur l'appareil, sur un bouton qui poste à l'API (« post » : /api/…, avec son « corps » s'il en a un)."""
    return appareil.appeler("POST", str(bouton.get("post")).removeprefix("/api"), json=bouton.get("corps"))


def _en_bref(r) -> str:
    """Ce qu'une réponse de l'API dit, en bref : son code, et la phrase d'un refus."""
    phrase_du_refus = r.corps.get("erreur") if isinstance(r.corps, dict) else str(r.corps)[:100]
    return f"{r.code} « {phrase_du_refus} »" if phrase_du_refus else str(r.code)


def _demande_de(atelier, adresse: str) -> dict | None:
    """Sur l'ordinateur, la demande d'accès de l'appareil à cette adresse, à l'accueil (« Un appareil demande
    l'accès : 192.168.1.42… »)."""
    for bandeau in atelier.lire("/menu").get("bandeaux") or []:
        texte = _sans_insecables(str(bandeau.get("texte") or ""))
        if texte.startswith(DEMANDE_D_ACCES) and adresse in texte:
            return bandeau
    return None


def _demandes_sur_l_ordinateur(atelier) -> list[str]:
    """Ce que l'ordinateur montre d'une demande d'accès, à l'accueil et dans Réglages : chaque texte qui la dit (« Un
    appareil demande l'accès… ») et chaque bouton « Accepter »."""
    vues = []
    for ecran, reponse in (("l'accueil", atelier.lire("/menu")), ("Réglages", atelier.lire("/reglages"))):
        vues += [f"{ecran} dit « {t} »" for t in _tous_les_textes(reponse) if DEMANDE_D_ACCES in _sans_insecables(t)]
        vues += [f"{ecran} porte « {ACCEPTER} » ({b['post']})" for b in _boutons_de(reponse, ACCEPTER)]
    return vues


def _de_reglages(reponse, page: dict) -> list[str]:
    """Ce qu'une réponse de l'API montre de Réglages (`page`, tel que l'app elle-même le sert) : ses sections et ses
    réglages par leur chemin (« services », « services.meshy.alerte_pct »), comme clés à tout niveau, et la valeur
    écrite en toutes lettres de chacun de ses réglages (« claude-sonnet-5-5 », « http://127.0.0.1:8188 »)."""
    reglages = page.get("lu") or {}
    cles = set(page) | set(reglages)
    valeurs = {v for v in reglages.values() if isinstance(v, str) and len(v) > 3}
    vus: list[str] = []

    def parcourir(valeur) -> None:
        if isinstance(valeur, dict):
            vus.extend(str(k) for k in valeur if k in cles)
            for v in valeur.values():
                parcourir(v)
        elif isinstance(valeur, list):
            for v in valeur:
                parcourir(v)
        elif isinstance(valeur, str) and valeur in valeurs:
            vus.append(valeur)

    parcourir(reponse)
    return vus


@phrase(
    "R-30",
    "Une page d'un autre site, ouverte sur l'ordinateur, envoie « Accepter » pour un appareil en attente, puis "
    "« Tester » sur le chemin de Blender et « Relancer » : l'app refuse les trois, l'appareil attend toujours et rien "
    "n'est lancé.",
    statut="validated",
)
def test_une_page_d_un_autre_site_ne_fait_rien_faire_a_l_app(atelier):
    # Le téléphone ouvre l'app et attend ; l'ordinateur voit sa demande, avec « Accepter ».
    telephone = atelier.telephone(TELEPHONE)
    attente = telephone.appeler("GET", "/menu")
    accepter = _boutons_de(_demande_de(atelier, TELEPHONE) or {}, ACCEPTER)
    attendu(
        400 <= attente.code < 500 and accepter,
        f"le téléphone devrait attendre, et l'ordinateur voir sa demande avec « {ACCEPTER} » : le téléphone reçoit "
        f"{_en_bref(attente)} ; l'accueil dit {_textes(atelier.lire('/menu').get('bandeaux'))}",
    )
    gestes = (
        (f"« {ACCEPTER} »", accepter[0]),
        ("« Tester » sur le chemin de Blender", TESTER_BLENDER),
        (f"« {RELANCER} »", RELANCER_LE_TRAVAIL),
    )

    # La page de l'autre site envoie les trois gestes, depuis un navigateur d'aujourd'hui, puis depuis un ancien.
    lances = len(atelier.appels("blender"))
    passes = []
    for navigateur, entetes in DEPUIS_UN_AUTRE_SITE.items():
        for geste, bouton in gestes:
            r = _envoyer(atelier, bouton, entetes)
            if not 400 <= r.code < 500:
                passes.append(f"{geste} depuis {navigateur} ({r.code})")
    lances = len(atelier.appels("blender")) - lances
    relance = atelier.relance_demandee()

    defauts = []
    if passes:
        defauts.append(
            f"l'app devrait refuser (4xx) chaque geste de la page de l'autre site : passent {', '.join(passes)}"
        )
    accueil, projets = telephone.appeler("GET", "/menu"), telephone.appeler("GET", "/lots")
    if not (400 <= accueil.code < 500 and _dit(accueil.corps, EN_ATTENTE) and 400 <= projets.code < 500):
        defauts.append(
            f"l'appareil devrait attendre toujours (« {EN_ATTENTE} »), sans lire les projets : l'accueil lui répond "
            f"{_en_bref(accueil)}, les projets {projets.code}"
        )
    if not _boutons_de(_demande_de(atelier, TELEPHONE) or {}, ACCEPTER):
        defauts.append(
            f"l'ordinateur devrait voir toujours la demande du téléphone, avec « {ACCEPTER} » : l'accueil dit "
            f"{_textes(atelier.lire('/menu').get('bandeaux'))}"
        )
    if lances:
        defauts.append(f"rien ne devrait être lancé : Blender l'a été {lances} fois")
    if relance:
        defauts.append(
            f"rien ne devrait être lancé : le lanceur de l'app reçoit « {RELANCER} », et relance le travail de fond"
        )
    attendu(not defauts, "une page d'un autre site, ouverte sur l'ordinateur : " + " ; ".join(defauts))

    # Le même « Accepter », envoyé par l'app elle-même : il passe.
    r = _cliquer(atelier, accepter[0])
    accueil, projets = telephone.appeler("GET", "/menu"), telephone.appeler("GET", "/lots")
    attendu(
        200 <= r.code < 300 and accueil.code == 200 and projets.code == 200,
        f"le même « {ACCEPTER} », envoyé par l'app elle-même, devrait passer : il reçoit {_en_bref(r)} ; le téléphone "
        f"lit l'accueil ({accueil.code}) et les projets ({projets.code})",
    )


@phrase(
    "R-31",
    "Appelée sous un nom de domaine qui pointe vers l'ordinateur (« autre-site.example »), l'app ne montre ni ne "
    "change Réglages.",
    statut="validated",
)
def test_sous_un_autre_nom_l_app_ne_montre_ni_ne_change_reglages(atelier):
    # Réglages tel que l'app elle-même le lit : l'alerte d'office, à 80 %.
    page = atelier.lire("/reglages")
    (alerte,) = _relu(atelier, "services.meshy.alerte_pct")
    attendu(alerte == 80, f"l'alerte devrait valoir 80, le réglage d'origine : {alerte!r}")

    # Le navigateur de l'ordinateur, sur la page de l'autre site, appelle l'API sous ce nom, de la boucle locale et sans
    # X-Forwarded-For, comme l'ordinateur : il lit Réglages, puis y enregistre une alerte à 90.
    sous_ce_nom = {"Host": SOUS_UN_AUTRE_NOM}
    defauts = []
    lu = atelier.appeler("GET", "/reglages", headers=sous_ce_nom)
    if not 400 <= lu.code < 500:
        defauts.append(f"lire Réglages devrait être refusé (4xx) : l'app répond {lu.code}")
    if montre := sorted(set(_de_reglages(lu.corps, page))):
        defauts.append(
            f"la réponse ne devrait montrer aucune valeur de Réglages : elle en montre {len(montre)}, dont {montre[:6]}"
        )
    changee = atelier.lire("/reglages")
    changee["services"]["meshy"]["alerte_pct"] = 90
    ecrit = atelier.appeler("PUT", "/reglages", json=changee, headers=sous_ce_nom)
    (alerte,) = _relu(atelier, "services.meshy.alerte_pct")
    if not 400 <= ecrit.code < 500 or alerte != 80:
        defauts.append(
            f"« Enregistrer » une alerte à 90 devrait être refusé (4xx) : l'app répond {ecrit.code}, et l'alerte, "
            f"relue par l'app elle-même, vaut {alerte!r} (80 attendu)"
        )

    # Les mêmes lectures, sous les noms de l'app : servies.
    for nom in NOMS_DE_L_APP:
        r = atelier.appeler("GET", "/reglages", headers={"Host": nom})
        if r.code != 200 or not isinstance(r.corps, dict) or not set(page) <= set(r.corps):
            defauts.append(f"sous « {nom} », un nom de l'app, Réglages devrait être servi (200) : {_en_bref(r)}")
    attendu(not defauts, f"l'app appelée sous « {SOUS_UN_AUTRE_NOM} » : " + " ; ".join(defauts))


@phrase(
    "R-32",
    "Retiré ou refusé, un appareil voit « L'ordinateur a retiré l'accès à cet appareil » ou « L'ordinateur a refusé "
    "l'accès à cet appareil », et l'ordinateur ne reçoit plus sa demande, même quand il revient ; « Redemander "
    "l'accès », sur l'appareil, la lui renvoie.",
    statut="validated",
)
def test_un_appareil_retire_ou_refuse_redemande_l_acces(atelier):
    # Le téléphone, accepté, puis retiré depuis Réglages : « Retirer », sur sa ligne.
    retire = _telephone_accepte(atelier, TELEPHONE)
    lignes = [ligne for ligne in _lignes_de(atelier.lire("/reglages"), RETIRER) if _dit(ligne, TELEPHONE)]
    attendu(lignes, f"Réglages devrait montrer le téléphone accepté ({TELEPHONE}), avec « {RETIRER} » sur sa ligne")
    r = _cliquer(atelier, _boutons_de(lignes[0], RETIRER)[0])
    attendu(200 <= r.code < 300, f"le clic sur « {RETIRER} » devrait passer : {r!r}")
    # Un autre appareil ouvre l'app ; l'ordinateur refuse sa demande : « Refuser ».
    refuse = atelier.telephone(AUTRE_TELEPHONE)
    refuse.appeler("GET", "/menu")
    refuser = _boutons_de(_demande_de(atelier, AUTRE_TELEPHONE) or {}, REFUSER)
    attendu(
        refuser, f"l'ordinateur devrait recevoir la demande de l'autre appareil ({AUTRE_TELEPHONE}), avec « {REFUSER} »"
    )
    r = _cliquer(atelier, refuser[0])
    attendu(200 <= r.code < 300, f"le clic sur « {REFUSER} » devrait passer : {r!r}")

    appareils = ((retire, "retiré", RETIRE), (refuse, "refusé", REFUSE))
    sur_l_ordinateur, sur_l_appareil = [], {}
    # Chacun revient, plusieurs fois : il rouvre l'app, et sa page d'attente relit.
    for venue in range(1, VENUES + 1):
        for appareil, etat, message in appareils:
            accueil, projets = appareil.appeler("GET", "/menu"), appareil.appeler("GET", "/lots")
            if not (400 <= accueil.code < 500 and _dit(accueil.corps, message) and 400 <= projets.code < 500):
                sur_l_appareil.setdefault(
                    (etat, "l'app"),
                    f"{etat}, l'appareil {appareil.adresse} devrait recevoir « {message} » (4xx), sans lire les "
                    f"projets : à sa venue n° {venue}, l'accueil lui répond {_en_bref(accueil)}, les projets "
                    f"{projets.code}",
                )
            attente = appareil.appeler("GET", "/appareils/moi")
            if not (attente.code == 200 and _dit(attente.corps, message) and _boutons_de(attente.corps, REDEMANDER)):
                sur_l_appareil.setdefault(
                    (etat, "sa page d'attente"),
                    f"la page d'attente de l'appareil {etat} ({appareil.adresse}) devrait dire « {message} », avec "
                    f"« {REDEMANDER} » : à sa venue n° {venue}, elle lit {attente.code} {str(attente.corps)[:200]}",
                )
        if not sur_l_ordinateur and (vues := _demandes_sur_l_ordinateur(atelier)):
            sur_l_ordinateur.append(
                f"l'ordinateur ne devrait recevoir aucune demande d'accès pendant ces venues : à la venue n° {venue}, "
                f"{', '.join(vues)}"
            )

    # « Redemander l'accès », sur chaque appareil : sa demande revient à l'ordinateur ; accepté, il se sert de l'app.
    renvois = []
    for appareil, etat, _ in appareils:
        redemander = _boutons_de(appareil.appeler("GET", "/appareils/moi").corps, REDEMANDER)
        if not redemander:
            renvois.append(f"l'appareil {etat} ({appareil.adresse}) n'a pas de « {REDEMANDER} » à cliquer")
            continue
        clic = _cliquer_depuis(appareil, redemander[0])
        accepter = _boutons_de(_demande_de(atelier, appareil.adresse) or {}, ACCEPTER)
        if not (200 <= clic.code < 300 and accepter):
            renvois.append(
                f"« {REDEMANDER} », cliqué sur l'appareil {etat} ({appareil.adresse}), devrait renvoyer sa demande à "
                f"l'ordinateur, « {DEMANDE_D_ACCES} » avec « {ACCEPTER} » : le clic reçoit {_en_bref(clic)}, "
                f"l'accueil dit {_textes(atelier.lire('/menu').get('bandeaux'))}"
            )
            continue
        oui = _cliquer(atelier, accepter[0])
        accueil, projets = appareil.appeler("GET", "/menu"), appareil.appeler("GET", "/lots")
        if not (200 <= oui.code < 300 and accueil.code == 200 and projets.code == 200):
            renvois.append(
                f"accepté de nouveau, l'appareil {etat} ({appareil.adresse}) devrait se servir de l'app : "
                f"« {ACCEPTER} » reçoit {oui.code}, l'appareil lit l'accueil ({accueil.code}) et les projets "
                f"({projets.code})"
            )
    defauts = sur_l_ordinateur + list(sur_l_appareil.values()) + renvois
    attendu(not defauts, "retiré ou refusé, un appareil revient : " + " ; ".join(defauts))
