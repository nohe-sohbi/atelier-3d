"""Validation : garder, jeter ou corriger chaque objet fabriqué ; le projet suit le moins avancé. Les vérifications
d'un objet et l'avis de l'IA ; un projet dont tous les objets sont jetés s'archive. Un objet fait par script, jeté,
peut repartir par IA, au prix affiché ; son histoire garde ses fabrications."""

import hashlib
import re
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

from tests.acceptance.acceptance_banc import attendu, phrase

THEME = "Validation"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."

CONFIRMER = "L'essai accepté sera à refaire. Revenir dessus ?"
REVENIR = "Revenir dessus"
AUCUN_GARDE = "Aucun objet gardé"
ARCHIVER = "Archiver ce projet"
DESARCHIVER = "Désarchiver"
# Les filtres de Projets autres que « Archivés ».
FILTRES = ("tous", "en_cours", "termines", "brouillons")
# « À toi de jouer » (l'accueil) : les projets qui attendent un geste, tels que l'API les sert.
A_TOI = "a_toi"
# Les deux premiers objets du besoin, faits par IA et déclarés symétriques : 10 contrôles exécutés (« Densité de
# texels » ne l'est pas sans texture, « Critique IA » n'est pas une vérification), dont « Dimensions », qui juge la
# ligne de taille sans en avoir une à lui, puis la taille, la pose au sol et le centrage : 12 lignes.
SANS_DEFAUT = "12 réussies sur 12"
FLOTTANT = "11 réussies sur 12"  # les mêmes 12 lignes, la pose au sol en défaut
POSE = "Posé au sol"
FLOTTE = "Flotte à 3,0 cm au-dessus du sol"
CENTRE = "Centré sur son point d'ancrage"
DEMANDER_AVIS = "Demander l'avis de l'IA · simulé, gratuit"
CONSEILS = ("Mieux vaut le garder", "Mieux vaut ne pas le garder")


def _etat(atelier, lot_id: int, objet: dict) -> str:
    return next(o["etat"] for o in atelier.validation(lot_id)["objets"] if o["id"] == objet["id"])


def _decider(atelier, lot_id: int, objet: dict, decision: str, **corps) -> None:
    r = atelier.decider(lot_id, objet["id"], decision, **corps)
    attendu(r.code == 200, f"« {decision} » sur « {objet['nom']} » devrait être accepté : {r!r}")


def _refus(r) -> str:
    """La raison d'un refus, telle que l'app la renvoie ({"erreur": …})."""
    return str(r.corps.get("erreur") or "") if isinstance(r.corps, dict) else ""


def _a_la_validation(atelier, lot_id: int, objet: dict) -> dict:
    o = next((x for x in atelier.validation(lot_id)["objets"] if x["id"] == objet["id"]), None)
    attendu(o is not None, f"« {objet['nom']} » devrait être à la Validation")
    return o


def _dans(liste: dict, lot_id: int) -> dict | None:
    """La ligne du projet dans une liste de Projets, ou None."""
    return next((x for x in liste["lots"] if x["id"] == lot_id), None)


def _filtres(atelier, lot_id: int) -> list[str]:
    """Les filtres de Projets (hors « Archivés ») et « À toi de jouer » qui listent le projet."""
    return [g for g in (*FILTRES, A_TOI) if _dans(atelier.projets(g), lot_id)]


def _action(actions: list[dict] | None, texte: str) -> dict | None:
    """L'action d'un écran qui porte ce texte, ou None."""
    return next((a for a in actions or [] if a.get("texte") == texte), None)


def _mene_a_l_essai(adresse) -> bool:
    """L'adresse mène à l'Essai, quelle que soit sa forme (« /projets/3/essai », « /lots/3/essai/ »,
    « /projets/3?etape=essai ») : un morceau de son chemin, ou la valeur d'un de ses paramètres, est « essai »."""
    morceaux = urlsplit(str(adresse or ""))
    chemin = [m.casefold() for m in morceaux.path.split("/") if m]
    valeurs = [v.casefold() for vs in parse_qs(morceaux.query).values() for v in vs]
    return "essai" in chemin or "essai" in valeurs


def _invitent_a_essayer(actions: list[dict]) -> list[dict]:
    """Les actions qui invitent à essayer : leur texte (« Essayer… », « Aller à l'Essai »), ou l'une de leurs adresses
    (vers, lien, puis, post), qui mène à l'Essai."""
    return [
        a
        for a in actions
        if re.search(r"\bessa[iy]", str(a.get("texte") or ""), re.IGNORECASE)
        or any(_mene_a_l_essai(a.get(cle)) for cle in ("vers", "lien", "puis", "post"))
    ]


def _tous_jetes(atelier) -> tuple[int, list[dict]]:
    """Un projet de 2 objets fabriqués, jetés tous les deux (hors du style)."""
    lot_id, objets = atelier.projet_a_valider(BESOIN, 2)
    for o in objets:
        _decider(atelier, lot_id, o, "jeter", motif="hors_style")
    return lot_id, objets


def _poster(atelier, action: dict):
    """Un clic sur une action d'écran qui poste à l'API (« post » : /api/…)."""
    return atelier.appeler("POST", str(action.get("post")).removeprefix("/api"))


def _sur(lignes: list[dict], mot: str) -> list[dict]:
    """Les lignes de l'onglet « Vérifications » qui parlent de ce mot (« taille », « sol », « ancrage »)."""
    return [x for x in lignes if re.search(rf"\b{mot}\b", str(x.get("texte") or ""), re.IGNORECASE)]


def _depense_claude(atelier) -> dict:
    """La dépense réelle de Claude ce mois, telle que Réglages la montre : dollars, appels réels, avis réels."""
    depense = atelier.lire("/reglages")["etat"]["claude_depense_mois"]
    return {k: depense.get(k) for k in ("usd", "appels", "avis")}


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
    attendu(r.code == 200, f"annuler le jet de « {jete['nom']} » devrait être accepté : {r!r}")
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

    r = atelier.decider(lot_id, objet["id"], "corriger", notes=[remarques[0]], texte=remarques[1])
    attendu(r.code == 200, f"corriger « {objet['nom']} » devrait être accepté : {r!r}")
    atelier.travailler()

    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None)
    attendu(
        vue is not None and vue["etape"] == "references",
        f"« {objet['nom']} » devrait être revenu au Look",
    )
    nouvelles = [p for p in vue["propositions"] if p["serie"] == 2 and p["genre"] == "image"]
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
    attendu(r.code == 200, f"corriger « {corrige['nom']} » devrait être accepté : {r!r}")
    atelier.travailler()

    _etape(atelier, lot_id, 2, "Étape 2 sur 6 · Look")
    etat = _etat(atelier, lot_id, garde)
    attendu(etat == "garde", f"« {garde['nom']} » devrait rester gardé, il est « {etat} »")
    etat = _etat(atelier, lot_id, corrige)
    attendu(etat == "look", f"« {corrige['nom']} » devrait être au Look, il est « {etat} »")


@phrase(
    "V-04",
    "Sur un projet arrivé au Jeu, « Revenir dessus » sur un objet gardé demande d'abord « L'essai accepté sera "
    "à refaire. Revenir dessus ? » : sans confirmation, rien ne change (le projet reste au Jeu, l'objet reste "
    "gardé) ; confirmé, l'objet revient à la Validation.",
    statut="validated",
)
def test_revenir_dessus_au_jeu_se_confirme_d_abord(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    _decider(atelier, lot_id, objet, "garder")
    r = atelier.appeler("POST", f"/lots/{lot_id}/essai/accepter")
    attendu(r.code == 200, f"« Récupérer pour mon jeu » devrait être accepté : {r!r}")
    atelier.travailler()
    _etape(atelier, lot_id, 6, "Étape 6 sur 6 · Jeu")

    demande = atelier.validation(lot_id).get("confirmation_retour")
    attendu(
        demande == CONFIRMER,
        f"au Jeu, la Validation devrait demander « {CONFIRMER} » avant « {REVENIR} » sur « {objet['nom']} » : "
        f"confirmation_retour {demande!r}",
    )

    # « Revenir dessus », sans confirmer.
    r = atelier.decider(lot_id, objet["id"], "annuler")
    attendu(
        r.code == 409 and _refus(r) == CONFIRMER,
        f"sans confirmation, « {REVENIR} » sur « {objet['nom']} » devrait être refusé (409) avec « {CONFIRMER} » : "
        f"{r!r}",
    )
    _etape(atelier, lot_id, 6, "Étape 6 sur 6 · Jeu")
    etat = _etat(atelier, lot_id, objet)
    attendu(
        etat == "garde",
        f"sans confirmation, « {objet['nom']} » devrait rester gardé : il est « {etat} »",
    )
    accepte = atelier.lire(f"/lots/{lot_id}/essai")["accepte"]
    attendu(
        accepte is True, f"sans confirmation, l'essai devrait rester accepté : accepte {accepte!r}"
    )

    # « Revenir dessus », confirmé.
    r = atelier.decider(lot_id, objet["id"], "annuler", confirme=True)
    attendu(
        r.code == 200,
        f"confirmé, « {REVENIR} » sur « {objet['nom']} » devrait être accepté : {r!r}",
    )
    etat = _etat(atelier, lot_id, objet)
    attendu(
        etat == "a_valider",
        f"confirmé, « {objet['nom']} » devrait revenir à la Validation (à valider) : il est « {etat} »",
    )
    _etape(atelier, lot_id, 4, "Étape 4 sur 6 · Validation")


@phrase(
    "V-05",
    "Quand tous les objets d'un projet sont jetés, la Validation et sa ligne dans Projets disent « Aucun objet "
    "gardé » et proposent « Revenir dessus » et « Archiver ce projet » ; aucune n'invite à essayer.",
    statut="validated",
)
def test_tous_jetes_la_validation_et_projets_disent_aucun_objet_garde(atelier):
    lot_id, _ = _tous_jetes(atelier)
    archiver = f"/api/lots/{lot_id}/archiver"
    validation = f"/projets/{lot_id}/validation"

    vue = atelier.validation(lot_id)
    fin = vue.get("fin") or {}
    attendu(
        fin.get("titre") == AUCUN_GARDE,
        f"tous ses objets jetés, la Validation devrait dire « {AUCUN_GARDE} » : fin {vue.get('fin')!r}",
    )
    actions = fin.get("actions") or []
    attendu(
        (_action(actions, ARCHIVER) or {}).get("post") == archiver,
        f"la Validation devrait proposer « {ARCHIVER} » ({archiver}) : actions {actions}",
    )
    sans_retour = [o["nom"] for o in vue["objets"] if o["peut_annuler"] is not True]
    attendu(
        not sans_retour,
        f"la Validation devrait proposer « {REVENIR} » sur chaque objet jeté : pas sur {sans_retour}",
    )
    invitent = _invitent_a_essayer(actions)
    attendu(not invitent, f"la Validation ne devrait pas inviter à essayer : {invitent}")

    ligne = _dans(atelier.projets("tous"), lot_id)
    attendu(ligne is not None, f"Projets devrait lister le projet {lot_id}")
    attendu(
        ligne["statut"] == AUCUN_GARDE,
        f"la ligne du projet {lot_id} dans Projets devrait dire « {AUCUN_GARDE} » : « {ligne['statut']} »",
    )
    actions = ligne.get("actions") or []
    attendu(
        (_action(actions, REVENIR) or {}).get("vers") == validation
        and (_action(actions, ARCHIVER) or {}).get("post") == archiver,
        f"la ligne du projet {lot_id} devrait proposer « {REVENIR} » ({validation}) et « {ARCHIVER} » ({archiver}) : "
        f"actions {actions}",
    )
    invitent = _invitent_a_essayer(
        [*actions, {"texte": ligne.get("action"), "vers": ligne.get("lien")}]
    )
    attendu(
        not invitent,
        f"la ligne du projet {lot_id} ne devrait pas inviter à essayer : {invitent}",
    )


@phrase(
    "V-06",
    "« Archiver ce projet » range le projet sous le filtre « Archivés » et le sort de « À toi de jouer » et des "
    "autres filtres ; « Désarchiver » le remet à l'étape où il en était.",
    statut="validated",
)
def test_archiver_puis_desarchiver_un_projet(atelier):
    lot_id, _ = _tous_jetes(atelier)
    etape = atelier.projet(lot_id)["libelle_etape"]
    filtres = _filtres(atelier, lot_id)
    compteurs = atelier.projets("tous")["compteurs"]
    attendu(
        A_TOI in filtres,
        f"avant l'archivage, le projet {lot_id} devrait être dans « À toi de jouer » (groupe {A_TOI}) : il est "
        f"dans {filtres}",
    )

    # « Archiver ce projet ».
    r = atelier.appeler("POST", f"/lots/{lot_id}/archiver")
    attendu(
        r.code == 200,
        f"« {ARCHIVER} » (POST /api/lots/{lot_id}/archiver) devrait être accepté : {r!r}",
    )
    archives = atelier.projets("archives")
    ligne = _dans(archives, lot_id)
    attendu(
        ligne is not None,
        f"archivé, le projet {lot_id} devrait être sous le filtre « Archivés » : il liste "
        f"{[x['id'] for x in archives['lots']]}",
    )
    restes = _filtres(atelier, lot_id)
    attendu(
        not restes,
        f"archivé, le projet {lot_id} devrait sortir de « À toi de jouer » et des autres filtres : il est encore "
        f"dans {restes}",
    )
    apres = atelier.projets("tous")["compteurs"]
    voulus = {
        **{g: compteurs[g] - (1 if g in filtres else 0) for g in FILTRES},
        "archives": compteurs.get("archives", 0) + 1,
    }
    lus = {g: apres.get(g) for g in voulus}
    attendu(
        lus == voulus,
        f"archivé, le projet {lot_id} devrait compter dans « Archivés » et plus ailleurs : compteurs {voulus} "
        f"attendus, {lus} lus",
    )

    # « Désarchiver », depuis sa ligne sous « Archivés ».
    desarchiver = _action(ligne.get("actions"), DESARCHIVER) or {}
    attendu(
        desarchiver.get("post") == f"/api/lots/{lot_id}/desarchiver",
        f"sous « Archivés », la ligne du projet {lot_id} devrait proposer « {DESARCHIVER} » "
        f"(/api/lots/{lot_id}/desarchiver) : actions {ligne.get('actions')!r}",
    )
    r = _poster(atelier, desarchiver)
    attendu(r.code == 200, f"« {DESARCHIVER} » devrait être accepté : {r!r}")
    revenu = atelier.projet(lot_id)["libelle_etape"]
    attendu(
        revenu == etape,
        f"désarchivé, le projet {lot_id} devrait revenir à « {etape} » : il est à « {revenu} »",
    )
    retrouves = _filtres(atelier, lot_id)
    attendu(
        retrouves == filtres and not _dans(atelier.projets("archives"), lot_id),
        f"désarchivé, le projet {lot_id} devrait retrouver ses filtres {filtres} et quitter « Archivés » : il est "
        f"dans {retrouves}",
    )


@phrase(
    "V-07",
    "Le verdict de la Validation et l'onglet « Vérifications » disent le même compte (« 12 réussies sur 12 » pour "
    "un objet sans défaut) ; la taille, la pose au sol et le centrage sont des lignes de l'onglet, comptées une "
    "seule fois.",
    statut="validated",
)
def test_le_verdict_et_les_verifications_disent_le_meme_compte(atelier):
    # Blender finit l'un des deux objets 3 cm au-dessus du sol : l'autre est sans défaut.
    atelier.programmer("blender", "finir", pied=0.03)
    _, objets = atelier.projet_a_valider(BESOIN, 2)
    en_l_air = [
        o
        for o in objets
        if any(r["texte"] == FLOTTE for r in (o["verdict"] or {}).get("raisons") or [])
    ]
    attendu(
        len(en_l_air) == 1,
        f"la Validation devrait voir un des deux objets flotter (« {FLOTTE} ») : "
        f"{[(o['nom'], (o['verdict'] or {}).get('raisons')) for o in objets]}",
    )
    flottant = en_l_air[0]
    net = next(o for o in objets if o is not flottant)

    for o, compte, pose in ((net, SANS_DEFAUT, POSE), (flottant, FLOTTANT, FLOTTE)):
        verdict, onglet = o.get("verdict") or {}, o.get("verifications") or {}
        attendu(
            verdict.get("compte") == compte and onglet.get("compte") == compte,
            f"le verdict de « {o['nom']} » et son onglet « Vérifications » devraient dire le même compte, "
            f"« {compte} » : verdict {verdict.get('compte')!r}, onglet {onglet.get('compte')!r}",
        )
        lignes = onglet.get("lignes") or []
        reussies = sum(1 for x in lignes if x.get("ok") is True)
        attendu(
            onglet.get("total") == len(lignes) and onglet.get("reussies") == reussies,
            f"l'onglet « Vérifications » de « {o['nom']} » devrait compter ses lignes : {len(lignes)} ligne(s) "
            f"dont {reussies} réussie(s), il annonce {onglet.get('reussies')!r} sur {onglet.get('total')!r}",
        )
        tailles = _sur(lignes, "taille")
        attendu(
            len(tailles) == 1
            and str(tailles[0].get("texte")).startswith("Taille : ")
            and tailles[0].get("ok") is True,
            f"l'onglet de « {o['nom']} » devrait donner sa taille en une seule ligne « Taille : … », réussie (le "
            f"contrôle « Dimensions » la juge, sans ligne à lui) : {[x.get('texte') for x in tailles]}",
        )
        poses = _sur(lignes, "sol")
        attendu(
            len(poses) == 1
            and poses[0].get("texte") == pose
            and poses[0].get("ok") is (pose == POSE),
            f"l'onglet de « {o['nom']} » devrait dire sa pose au sol en une seule ligne, « {pose} » "
            f"({'réussie' if pose == POSE else 'en défaut'}) : {[(x.get('texte'), x.get('ok')) for x in poses]}",
        )
        centrages = _sur(lignes, "ancrage")
        attendu(
            len(centrages) == 1
            and centrages[0].get("texte") == CENTRE
            and centrages[0].get("ok") is True,
            f"l'onglet de « {o['nom']} » devrait dire son centrage en une seule ligne, « {CENTRE} » (réussie) : "
            f"{[(x.get('texte'), x.get('ok')) for x in centrages]}",
        )
        defauts = [x.get("texte") for x in lignes if x.get("ok") is not True]
        raisons = [x.get("texte") for x in verdict.get("raisons") or []]
        attendu(
            raisons == defauts and verdict.get("etat") == ("attention" if defauts else "ok"),
            f"le verdict de « {o['nom']} » devrait relever les lignes en défaut de l'onglet, et elles seules : "
            f"verdict {verdict.get('etat')!r} {raisons}, lignes en défaut {defauts}",
        )


@phrase(
    "V-08",
    "« Jeter cet objet » avec le motif « Proportions » montre l'objet « Jeté · Proportions » à la Validation ; "
    "« Revenir dessus » efface le motif.",
    statut="validated",
)
def test_le_motif_du_jet_se_montre_et_revenir_dessus_l_efface(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    _decider(atelier, lot_id, objet, "jeter", motif="proportions")
    o = _a_la_validation(atelier, lot_id, objet)
    attendu(
        o.get("decision_texte") == "Jeté · Proportions" and o.get("motif") == "proportions",
        f"jeté pour ses proportions, « {objet['nom']} » devrait se montrer « Jeté · Proportions » à la Validation : "
        f"decision_texte {o.get('decision_texte')!r}, motif {o.get('motif')!r}",
    )

    # « Revenir dessus » : de nouveau à valider, sans motif.
    _decider(atelier, lot_id, objet, "annuler")
    o = _a_la_validation(atelier, lot_id, objet)
    attendu(
        o["etat"] == "a_valider" and o.get("decision_texte") is None and o.get("motif") is None,
        f"après « {REVENIR} », « {objet['nom']} » devrait être à valider, sans motif : état « {o['etat']} », "
        f"decision_texte {o.get('decision_texte')!r}, motif {o.get('motif')!r}",
    )
    # Jeté de nouveau, sans motif : l'ancien ne revient pas.
    _decider(atelier, lot_id, objet, "jeter")
    o = _a_la_validation(atelier, lot_id, objet)
    attendu(
        o.get("decision_texte") == "Jeté" and o.get("motif") is None,
        f"jeté de nouveau sans motif, « {objet['nom']} » devrait se montrer « Jeté », le motif effacé : "
        f"decision_texte {o.get('decision_texte')!r}, motif {o.get('motif')!r}",
    )


@phrase(
    "V-09",
    "Dans l'onglet « Avis de l'IA », « Demander l'avis de l'IA · simulé, gratuit » envoie à Claude les 5 vues de "
    "l'objet et affiche ce qui va, ce qui cloche et s'il vaut mieux le garder, marqué « simulé » ; la dépense "
    "réelle de Claude ne bouge pas.",
    statut="validated",
)
def test_l_avis_de_l_ia_simule_lit_les_5_vues_et_ne_coute_rien(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = _a_la_validation(atelier, lot_id, objets[0])
    avis = objet.get("avis") or {}
    attendu(
        avis.get("etat") == "a_demander" and avis.get("bouton") == DEMANDER_AVIS,
        f"l'onglet « Avis de l'IA » de « {objet['nom']} » devrait proposer « {DEMANDER_AVIS} » : avis "
        f"{objet.get('avis')!r}",
    )
    depense = _depense_claude(atelier)
    deja = len(atelier.demandes_claude("avis_rendus"))

    r = atelier.appeler("POST", f"/lots/{lot_id}/objets/{objet['id']}/avis")
    attendu(
        r.code == 202 and isinstance(r.corps, dict) and isinstance(r.corps.get("tache_id"), int),
        f"« {DEMANDER_AVIS} » devrait lancer la demande (202, avec sa tâche) : {r!r}",
    )
    atelier.travailler()

    demandes = atelier.demandes_claude("avis_rendus")[deja:]
    attendu(
        len(demandes) == 1,
        f"Claude devrait avoir reçu une demande d'avis sur « {objet['nom']} » : {len(demandes)} demande(s)",
    )
    vues = sorted(
        (f"{v['nom']}.png", hashlib.sha256(atelier.client.get(v["url"]).content).hexdigest())
        for v in objet["vues"]
    )
    recues = sorted(zip(demandes[0]["images"], demandes[0]["empreintes"], strict=True))
    attendu(
        len(vues) == 5 and recues == vues,
        f"Claude devrait recevoir les 5 vues de « {objet['nom']} » que la Validation montre "
        f"({[n for n, _ in vues]}), telles quelles : il a reçu {demandes[0]['images']}",
    )

    avis = _a_la_validation(atelier, lot_id, objet).get("avis") or {}
    va, cloche = avis.get("va"), avis.get("cloche")
    attendu(
        avis.get("etat") == "pret"
        and all(
            isinstance(x, list) and x and all(isinstance(t, str) and t.strip() for t in x)
            for x in (va, cloche)
        )
        and avis.get("conseil") in CONSEILS,
        f"l'avis sur « {objet['nom']} » devrait dire ce qui va, ce qui cloche et s'il vaut mieux le garder "
        f"({' ou '.join(CONSEILS)}) : état {avis.get('etat')!r}, va {va!r}, cloche {cloche!r}, conseil "
        f"{avis.get('conseil')!r}",
    )
    attendu(
        avis.get("simule") is True and "simulé" in str(avis.get("prix") or ""),
        f"l'avis sur « {objet['nom']} » devrait être marqué « simulé » : simule {avis.get('simule')!r}, prix "
        f"{avis.get('prix')!r}",
    )
    apres = _depense_claude(atelier)
    attendu(
        apres == depense,
        f"la dépense réelle de Claude ne devrait pas bouger : {depense} avant l'avis, {apres} après",
    )


# Ce que la Validation dit d'un objet fait par IA quand Meshy est simulé : d'où il vient, en toutes lettres.
FAITE_PAR_MESHY_SIMULE = "Fabrication n° 1 · par Meshy (simulé), d'après ton look"


@phrase(
    "V-10",
    "En simulé, la Validation dit d'un objet fait par IA « Fabrication n° 1 · par Meshy (simulé), d'après ton "
    "look ».",
    statut="validated",
)
def test_en_simule_la_validation_dit_fabrication_par_meshy_simule(atelier):
    mode = atelier.lire("/reglages")["services"]["meshy"]["mode"]
    attendu(mode == "simule", f"Meshy devrait être en mode simulé (le réglage du banc) : mode {mode!r}")
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = _a_la_validation(atelier, lot_id, objets[0])
    attendu(
        objet["voie"] == "ia" and objet["etat"] == "a_valider",
        f"« {objet['nom']} » devrait être fait par IA et à valider : voie {objet['voie']!r}, état "
        f"{objet['etat']!r}",
    )
    source = objet.get("source")
    attendu(
        source == FAITE_PAR_MESHY_SIMULE,
        f"en simulé, la Validation devrait dire de « {objet['nom']} » « {FAITE_PAR_MESHY_SIMULE} » : elle dit "
        f"« {source} »",
    )


# --- changer de façon : un objet fait par script, jeté, repart par IA ---------------------------------------

REFAIRE_PAR_IA = "Refaire par IA · 42 crédits"
LOOK = "Étape 2 sur 6 · Look"


def _solde(atelier) -> int | None:
    """Les crédits Meshy restants, tels que Réglages les montre (le solde de Meshy simulé)."""
    return ((atelier.lire("/reglages").get("etat") or {}).get("meshy_solde") or {}).get("restants")


def _raconte(histoire: list[dict]) -> str:
    """Une histoire en clair, pour un message : « n° 1 par script (jetée), n° 2 par Meshy (à valider) »."""
    return ", ".join(f"n° {h.get('numero')} {h.get('facon')} ({h.get('devenue')})" for h in histoire) or "rien"


@phrase(
    "V-11",
    "Un objet fait par script, jeté à la Validation, propose « Refaire par IA · 42 crédits », qui demande une "
    "confirmation ; confirmé, il repasse par le Look (4 images, 12 crédits), puis par la Fabrication (30 crédits), "
    "et son histoire garde sa fabrication par script.",
    statut="validated",
)
def test_un_objet_par_script_jete_se_refait_par_ia(atelier):
    # Un projet d'un seul objet, fait par script : fabriqué, puis jeté à la Validation.
    lot_id = atelier.creer_projet(BESOIN)["id"]
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    objet = next((o for o in coches if o["voie"] == "code"), None)
    attendu(
        objet is not None,
        f"la liste proposée devrait avoir un objet fait par script : {[(o['nom'], o['voie']) for o in coches]}",
    )
    for o in coches:
        if o["id"] != objet["id"]:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None)
    attendu(vue and vue["propositions"], f"« {objet['nom']} » devrait avoir des versions au Look : {vue!r}")
    atelier.choisir_look(lot_id, objet["id"], vue["propositions"][0]["id"])
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}")
    _decider(atelier, lot_id, objet, "jeter", motif="proportions")
    jete = _a_la_validation(atelier, lot_id, objet)
    attendu(
        jete["voie"] == "code" and jete["etat"] == "jete",
        f"« {objet['nom']} » devrait être fait par script, et jeté : voie {jete['voie']!r}, état {jete['etat']!r}",
    )

    par_ia = _action(jete.get("actions"), REFAIRE_PAR_IA)
    attendu(
        par_ia is not None and par_ia.get("post"),
        f"jeté, « {objet['nom']} », fait par script, devrait proposer « {REFAIRE_PAR_IA} » : il propose "
        f"{[a.get('texte') for a in jete.get('actions') or []]}",
    )
    avant, solde_avant = _credits(atelier, lot_id), _solde(atelier)
    attendu(avant == 0, f"un objet fait par script n'a rien coûté : le projet compte {avant} crédit(s)")

    # « Refaire par IA · 42 crédits » pose d'abord sa question ; sans le oui, rien ne part et rien n'est payé.
    attendu(
        par_ia.get("confirmation"),
        f"« {REFAIRE_PAR_IA} » devrait demander une confirmation (la question que le bouton pose) : {par_ia!r}",
    )
    adresse, corps = str(par_ia["post"]).removeprefix("/api"), par_ia.get("corps") or {}
    r = atelier.appeler("POST", adresse, json=corps or None)
    atelier.travailler()
    encore, credits, solde = _a_la_validation(atelier, lot_id, objet), _credits(atelier, lot_id), _solde(atelier)
    attendu(
        r.code == 409 and encore["etat"] == "jete" and credits == avant and solde == solde_avant,
        f"sans confirmation, « {REFAIRE_PAR_IA} » devrait être refusé (409) et ne rien changer ni coûter : l'app "
        f"répond {r.code} ; « {objet['nom']} » est {encore['etat']!r} ; le projet compte {credits} crédit(s), Meshy "
        f"en a {solde} restants ({solde_avant} avant)",
    )

    # Confirmé, comme l'interface : le corps du bouton, avec le oui.
    r = atelier.appeler("POST", adresse, json={**corps, "confirme": True})
    attendu(r.code in (200, 202), f"confirmé, « {REFAIRE_PAR_IA} » devrait être accepté : {r!r}")
    atelier.travailler()
    _etape(atelier, lot_id, 2, LOOK)
    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None) or {}
    images = [p for p in vue.get("propositions") or [] if p.get("genre") == "image"]
    attendu(
        vue.get("genre") == "images" and len(images) == 4,
        f"« {objet['nom']} » devrait repasser par le Look avec 4 images : le Look en montre {len(images)} (genre "
        f"{vue.get('genre')!r})",
    )
    au_look, solde_au_look = _credits(atelier, lot_id), _solde(atelier)
    attendu(
        au_look - avant == 12 and solde_avant - solde_au_look == 12,
        f"les 4 images de « {objet['nom']} » devraient coûter 12 crédits : le projet en compte {avant} avant, "
        f"{au_look} après ; Meshy en a {solde_avant} restants avant, {solde_au_look} après",
    )

    # Une image choisie, puis « Lancer la fabrication » : Meshy fabrique l'objet.
    r = atelier.choisir_look(lot_id, objet["id"], images[0]["id"])
    attendu(r.code == 200, f"choisir une image pour « {objet['nom']} » devrait être accepté : {r!r}")
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication de « {objet['nom']} » devrait se lancer : {r!r}")
    refait = _a_la_validation(atelier, lot_id, objet)
    apres, solde_apres = _credits(atelier, lot_id), _solde(atelier)
    commandes = len(atelier.appels("meshy", "image_vers_3d"))
    attendu(
        refait["voie"] == "ia"
        and refait["etat"] == "a_valider"
        and commandes == 1
        and apres - au_look == 30
        and solde_au_look - solde_apres == 30,
        f"refait par IA, « {objet['nom']} » devrait être commandé à Meshy (30 crédits) et arriver à valider : voie "
        f"{refait['voie']!r}, état {refait['etat']!r}, {commandes} objet(s) 3D commandé(s) ; le projet compte "
        f"{au_look} crédits avant, {apres} après ; Meshy en a {solde_au_look} restants avant, {solde_apres} après",
    )

    histoire = [h for h in refait.get("histoire") or [] if isinstance(h, dict)]
    numeros = [h.get("numero") for h in histoire]
    facons = [str(h.get("facon") or "").casefold() for h in histoire]
    attendu(
        numeros == [1, 2]
        and "par script" in facons[0]
        and "par meshy" in facons[1]
        and all(h.get("devenue") for h in histoire),
        f"l'histoire de « {objet['nom']} » devrait garder sa fabrication n° 1, faite par script, avant la n° 2, "
        f"faite par Meshy, chacune avec ce qu'elle est devenue : elle dit {_raconte(histoire)}",
    )


# --- un objet déjà décidé ailleurs -------------------------------------------------------------------------------

# Ce que l'app dit d'un objet déjà gardé : l'heure de la décision, à l'horloge de la machine, sans zéro devant, puis
# les minutes sur deux chiffres (« Déjà gardé à 10 h 12 »).
DEJA_GARDE = re.compile(r"Déjà gardé à (\d|1\d|2[0-3]) h ([0-5]\d)")


def _heures(debut: datetime, fin: datetime) -> set[tuple[int, int]]:
    """Les heures d'horloge (heure, minute) entre deux instants."""
    instant, vues = debut.replace(second=0, microsecond=0), set()
    while instant <= fin:
        vues.add((instant.hour, instant.minute))
        instant += timedelta(minutes=1)
    return vues


def _deja_garde(valeur) -> set[tuple[int, int]]:
    """Les heures que disent les « Déjà gardé à 10 h 12 » d'une réponse, à tout niveau."""
    if isinstance(valeur, str):
        texte = valeur.replace("\u00a0", " ").replace("\u202f", " ")
        return {(int(m.group(1)), int(m.group(2))) for m in DEJA_GARDE.finditer(texte)}
    if isinstance(valeur, dict):
        return {h for v in valeur.values() for h in _deja_garde(v)}
    if isinstance(valeur, list):
        return {h for v in valeur for h in _deja_garde(v)}
    return set()


@phrase(
    "V-12",
    "« Garder » sur un objet déjà gardé dans un autre onglet répond sans erreur « Déjà gardé à <heure> » (l'heure de la "
    "première décision, « 10 h 12 »), avec l'objet relu ; « Jeter » sur ce même objet est refusé (409) avec « Déjà "
    "gardé à <heure> ».",
    statut="validated",
)
def test_un_objet_deja_garde_dans_un_autre_onglet(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    # Un premier onglet garde l'objet : sa décision date de cette minute-là.
    debut = datetime.now()
    _decider(atelier, lot_id, objet, "garder")
    fin = datetime.now()
    heures = _heures(debut, fin)
    a_l_heure = " ou ".join(f"« Déjà gardé à {h} h {m:02d} »" for h, m in sorted(heures))
    defauts = []

    # Un second onglet, resté sur l'objet à valider, clique « ✓ Garder », puis « Jeter ».
    r = atelier.decider(lot_id, objet["id"], "garder")
    relu = r.corps if isinstance(r.corps, dict) else {}
    dit = _deja_garde(r.corps)
    if not (r.code == 200 and dit and dit <= heures and relu.get("id") == objet["id"] and relu.get("etat") == "garde"):
        objet_relu = (
            f"l'objet {relu.get('id')} « {relu.get('etat')} »" if relu.get("id") is not None else "aucun objet relu"
        )
        heure_dite = " ou ".join(f"{h} h {m:02d}" for h, m in sorted(dit)) or "aucune heure"
        defauts.append(
            f"« Garder » devrait répondre sans erreur (200) {a_l_heure}, avec l'objet relu, gardé : l'app répond "
            f"{r.code}, {heure_dite}, {objet_relu}" + (f", « {_refus(r)} »" if _refus(r) else "")
        )
    r = atelier.decider(lot_id, objet["id"], "jeter")
    dit = _deja_garde(_refus(r))
    if not (r.code == 409 and dit and dit <= heures):
        defauts.append(f"« Jeter » devrait être refusé (409) avec {a_l_heure} : l'app répond {r.code} « {_refus(r)} »")
    etat = _etat(atelier, lot_id, objet)
    if etat != "garde":
        defauts.append(f"l'objet devrait rester gardé à la Validation : il est « {etat} »")
    attendu(
        not defauts,
        f"« {objet['nom']} », déjà gardé dans un autre onglet : " + " ; ".join(defauts),
    )
