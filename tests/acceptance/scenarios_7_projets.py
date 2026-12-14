"""Projets : chaque projet dit ce qui l'attend et propose le geste qui y mène ; « À toi de jouer » (l'accueil) montre
ceux qui attendent un geste, pas ceux où l'app travaille seule, et la pastille « Projets » du menu ne compte qu'eux.
Un projet dont tous les objets sont retirés reste à la Fabrication, où ils se remettent."""

import re
import uuid
from urllib.parse import urlsplit

from tests.acceptance.acceptance_banc import attendu, phrase
from tests.acceptance.scenarios_9_mots import ERREURS

THEME = "Projets"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."
# « À toi de jouer » (l'accueil) : les projets qui attendent un geste, tels que l'API les sert.
A_TOI = "a_toi"
JEU = "Étape 6 sur 6 · Jeu"
FABRICATION = "Étape 3 sur 6 · Fabrication"
# La carte d'un objet à l'écran Fabrication : ses boutons, et ce qu'elle dit d'un objet retiré du projet.
RETIRER, REMETTRE, RETIRE = "Retirer du projet", "Remettre dans le projet", "Retiré"
# Ce que la question de « Retirer du projet » dit du seul objet d'un projet, et ce que Projets dit ensuite du projet.
DERNIER_OBJET = "C'est le dernier objet du projet"
TOUS_RETIRES = "Tous ses objets sont retirés"


def _ligne(atelier, lot_id: int) -> dict:
    """La ligne du projet dans Projets (filtre « Tous ») ; KO si elle n'y est pas."""
    ligne = next((x for x in atelier.projets("tous")["lots"] if x["id"] == lot_id), None)
    attendu(ligne is not None, f"Projets devrait lister le projet {lot_id}")
    return ligne


def _bouton(ligne: dict, texte: str) -> dict | None:
    """Le bouton de la ligne qui porte ce texte, ou None."""
    return next((a for a in ligne.get("actions") or [] if a.get("texte") == texte), None)


def _dit_avec(ligne: dict, texte: str, bouton: str) -> bool:
    """La ligne dit ce texte (son état ou son détail) et propose ce bouton."""
    return texte in (ligne.get("statut"), ligne.get("detail")) and _bouton(ligne, bouton) is not None


def _dit(ligne: dict) -> str:
    """Ce que dit la ligne : son état, son détail et ses boutons."""
    boutons = [a.get("texte") for a in ligne.get("actions") or []]
    return f"« {ligne.get('statut')} », « {ligne.get('detail')} », boutons {boutons}"


def _a_toi(atelier, lot_id: int) -> bool:
    """Le projet est dans « À toi de jouer »."""
    return any(x["id"] == lot_id for x in atelier.projets(A_TOI)["lots"])


def _carte(atelier, lot_id: int, objet: dict) -> dict:
    """La carte de l'objet à l'écran Fabrication ; KO si l'écran ne la montre pas."""
    carte = next((o for o in atelier.fabrication(lot_id)["objets"] if o["id"] == objet["id"]), None)
    attendu(carte is not None, f"l'écran Fabrication devrait montrer « {objet['nom']} »")
    return carte


def _au_look(atelier, nombre: int) -> int:
    """Un projet dont seuls les `nombre` premiers objets faits par IA restent cochés ; sa liste validée, il attend
    au Look, aucune image choisie."""
    lot_id = atelier.creer_projet(BESOIN)["id"]
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    gardes = [o["id"] for o in coches if o["voie"] == "ia"][:nombre]
    attendu(
        len(gardes) == nombre,
        f"la liste proposée devrait avoir {nombre} objet(s) en voie IA : {[(o['nom'], o['voie']) for o in coches]}",
    )
    for o in coches:
        if o["id"] not in gardes:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    return lot_id


def _en_fabrication(atelier, nombre: int) -> int:
    """Un projet de `nombre` objets faits par IA, leurs images choisies, la fabrication lancée ; le travail de fond
    n'est pas poussé : tous ses objets sont en fabrication."""
    lot_id = _au_look(atelier, nombre)
    for o in atelier.look(lot_id)["objets"]:
        attendu(o["propositions"], f"« {o['nom']} » n'a aucune image proposée au Look")
        atelier.choisir_look(lot_id, o["id"], o["propositions"][0]["id"])
    r = atelier.appeler("POST", f"/lots/{lot_id}/lancer")
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}")
    etats = [o["etat"] for o in atelier.validation(lot_id)["objets"]]
    attendu(
        etats == ["en_fabrication"] * nombre,
        f"les {nombre} objets du projet {lot_id} devraient être en fabrication : {etats}",
    )
    return lot_id


@phrase(
    "P-01",
    "Dans Projets, un projet dont un objet est en échec dit « 1 objet en échec » avec « Réparer », qui ouvre sa "
    "Fabrication, et il est dans « À toi de jouer » ; un projet dont tous les objets sont en fabrication dit « En "
    "fabrication » avec « Suivre », et n'y est pas ; la pastille « Projets » du menu ne compte que le premier.",
    statut="validated",
)
def test_un_objet_en_echec_met_son_projet_dans_a_toi_de_jouer(atelier):
    # Le premier projet : une panne de Blender à la finition de son objet.
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    en_echec, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    carte = next((o for o in atelier.fabrication(en_echec)["objets"] if o["id"] == objet["id"]), None)
    essai = (carte or {}).get("essai") or {}
    attendu(
        essai.get("etat") == "echec",
        f"la fabrication de « {objet['nom']} » devrait avoir échoué : {essai!r}",
    )
    # Le second : ses 2 objets lancés, le travail de fond pas poussé.
    occupe = _en_fabrication(atelier, 2)

    ligne = _ligne(atelier, en_echec)
    attendu(
        _dit_avec(ligne, "1 objet en échec", "Réparer"),
        f"la ligne du projet {en_echec} devrait dire « 1 objet en échec » avec « Réparer » : elle dit {_dit(ligne)}",
    )
    vers = urlsplit(str(_bouton(ligne, "Réparer").get("vers") or "")).path
    attendu(
        vers == f"/projets/{en_echec}/fabrication",
        f"« Réparer » devrait ouvrir la Fabrication du projet {en_echec} (/projets/{en_echec}/fabrication) : il ouvre "
        f"{vers!r}",
    )
    attendu(
        _a_toi(atelier, en_echec),
        f"le projet {en_echec} devrait être dans « À toi de jouer » (groupe {A_TOI})",
    )
    ligne = _ligne(atelier, occupe)
    attendu(
        _dit_avec(ligne, "En fabrication", "Suivre"),
        f"la ligne du projet {occupe} devrait dire « En fabrication » avec « Suivre » : elle dit {_dit(ligne)}",
    )
    attendu(
        not _a_toi(atelier, occupe),
        f"le projet {occupe}, où l'app travaille seule, ne devrait pas être dans « À toi de jouer » (groupe "
        f"{A_TOI})",
    )
    # La pastille « Projets » du menu : elle ne compte que les projets « À toi de jouer ».
    pastille = (atelier.lire("/menu").get("badges") or {}).get("lots")
    a_toi = [x["id"] for x in atelier.projets(A_TOI)["lots"]]
    attendu(
        a_toi == [en_echec] and pastille == 1,
        f"la pastille « Projets » du menu devrait compter 1 : le projet {en_echec}, seul dans « À toi de jouer », "
        f"sans le projet {occupe} où l'app travaille seule ; elle compte {pastille!r}, et « À toi de jouer » "
        f"montre les projets {a_toi}",
    )


@phrase(
    "P-02",
    "Un projet dont 2 objets attendent une décision dit « 2 objets à valider » avec « Valider », même quand un 3e "
    "est encore en fabrication, et il est dans « À toi de jouer ».",
    statut="validated",
)
def test_des_objets_a_valider_passent_avant_un_objet_en_fabrication(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 3)
    # « Refaire » le 3e à la Validation : il revient au Look ; une autre image choisie, sa fabrication est lancée, et
    # le travail de fond n'est pas poussé : il est encore en fabrication.
    refait = objets[2]
    r = atelier.decider(lot_id, refait["id"], "refaire")
    attendu(r.code == 200, f"« refaire » sur « {refait['nom']} » devrait être accepté : {r!r}")
    look = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == refait["id"]), None) or {}
    autre = next((p for p in look.get("propositions") or [] if p["id"] != look.get("choix_id")), None)
    attendu(autre, f"le Look devrait proposer une autre image pour « {refait['nom']} » : {look!r}")
    r = atelier.choisir_look(lot_id, refait["id"], autre["id"])
    attendu(r.code == 200, f"choisir une autre image pour « {refait['nom']} » devrait être accepté : {r!r}")
    r = atelier.appeler("POST", f"/lots/{lot_id}/lancer")
    attendu(r.code == 202, f"la fabrication de « {refait['nom']} » devrait se lancer : {r!r}")
    etats = {o["id"]: o["etat"] for o in atelier.validation(lot_id)["objets"]}
    attendu(
        [etats.get(o["id"]) for o in objets] == ["a_valider", "a_valider", "en_fabrication"],
        f"2 objets devraient attendre une décision et le 3e être en fabrication : "
        f"{[(o['nom'], etats.get(o['id'])) for o in objets]}",
    )

    ligne = _ligne(atelier, lot_id)
    attendu(
        _dit_avec(ligne, "2 objets à valider", "Valider"),
        f"la ligne du projet {lot_id} devrait dire « 2 objets à valider » avec « Valider » : elle dit {_dit(ligne)}",
    )
    attendu(
        _a_toi(atelier, lot_id),
        f"le projet {lot_id} devrait être dans « À toi de jouer » (groupe {A_TOI})",
    )


@phrase(
    "P-03",
    "Un projet dont un objet attend le choix de son image dit « 1 look à choisir » avec « Choisir » ; un projet au "
    "Jeu dont le pack n'est pas encore téléchargé dit « Pack à télécharger » avec « Récupérer ».",
    statut="validated",
)
def test_un_look_a_choisir_et_un_pack_a_telecharger(atelier):
    au_look = _au_look(atelier, 1)
    look = atelier.look(au_look)["objets"]
    attendu(
        len(look) == 1 and look[0]["propositions"] and look[0].get("choix_id") is None,
        f"un objet devrait attendre le choix de son image au Look : {[(o['nom'], o.get('choix_id')) for o in look]}",
    )
    ligne = _ligne(atelier, au_look)
    attendu(
        _dit_avec(ligne, "1 look à choisir", "Choisir"),
        f"la ligne du projet {au_look} devrait dire « 1 look à choisir » avec « Choisir » : elle dit {_dit(ligne)}",
    )

    au_jeu, objets = atelier.projet_a_valider(BESOIN, 1)
    r = atelier.decider(au_jeu, objets[0]["id"], "garder")
    attendu(r.code == 200, f"« garder » sur « {objets[0]['nom']} » devrait être accepté : {r!r}")
    r = atelier.appeler("POST", f"/lots/{au_jeu}/essai/accepter")
    attendu(r.code == 200, f"« Récupérer pour mon jeu » devrait être accepté : {r!r}")
    atelier.travailler()
    etape = atelier.projet(au_jeu)["libelle_etape"]
    attendu(etape == JEU, f"le projet {au_jeu} devrait être au Jeu (« {JEU} ») : il est à « {etape} »")
    ligne = _ligne(atelier, au_jeu)
    attendu(
        _dit_avec(ligne, "Pack à télécharger", "Récupérer"),
        f"au Jeu, la ligne du projet {au_jeu} devrait dire « Pack à télécharger » avec « Récupérer » : elle dit "
        f"{_dit(ligne)}",
    )


@phrase(
    "P-04",
    "Retirer le seul objet d'un projet le laisse à la Fabrication, où l'objet reste « Retiré » avec « Remettre dans "
    "le projet » ; la question prévient « C'est le dernier objet du projet », et Projets dit « Tous ses objets sont "
    "retirés » avec « Reprendre », qui ouvre sa Fabrication, dans « À toi de jouer ».",
    statut="validated",
)
def test_retirer_le_seul_objet_d_un_projet_le_laisse_a_la_fabrication(atelier):
    # Une panne de Blender à la finition du seul objet du projet : il est en échec, à la Fabrication.
    atelier.programmer("blender", "finir", erreur="panne de Blender programmée")
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    retirer = _bouton(_carte(atelier, lot_id, objet), RETIRER)
    etape = atelier.projet(lot_id)["libelle_etape"]
    attendu(
        retirer is not None and retirer.get("post") and etape == FABRICATION,
        f"« {objet['nom']} », en échec, devrait proposer « {RETIRER} », et le projet {lot_id} être à la Fabrication "
        f"(« {FABRICATION} ») : bouton {retirer!r}, le projet est à « {etape} »",
    )

    # La question que « Retirer du projet » pose avant le oui.
    question = str(retirer.get("confirmation") or "")
    attendu(
        DERNIER_OBJET in question,
        f"pour le seul objet du projet, la question de « {RETIRER} » devrait prévenir « {DERNIER_OBJET} » : elle "
        f"dit « {question} »",
    )

    # Confirmé, comme l'interface : le corps du bouton, avec le oui.
    r = atelier.appeler(
        "POST",
        str(retirer["post"]).removeprefix("/api"),
        json={**(retirer.get("corps") or {}), "confirme": True},
    )
    attendu(r.code == 200, f"confirmé, « {RETIRER} » sur « {objet['nom']} » devrait être accepté : {r!r}")
    etape = atelier.projet(lot_id)["libelle_etape"]
    attendu(
        etape == FABRICATION,
        f"son seul objet retiré, le projet {lot_id} devrait rester à la Fabrication (« {FABRICATION} ») : il est à "
        f"« {etape} »",
    )
    carte = _carte(atelier, lot_id, objet)
    boutons = [a.get("texte") for a in carte.get("actions") or []]
    attendu(
        carte["statut"] == RETIRE and REMETTRE in boutons,
        f"retiré, « {objet['nom']} » devrait rester à la Fabrication, « {RETIRE} » avec « {REMETTRE} » : sa carte "
        f"dit « {carte['statut']} », boutons {boutons}",
    )

    ligne = _ligne(atelier, lot_id)
    attendu(
        _dit_avec(ligne, TOUS_RETIRES, "Reprendre"),
        f"la ligne du projet {lot_id} devrait dire « {TOUS_RETIRES} » avec « Reprendre » : elle dit {_dit(ligne)}",
    )
    vers = urlsplit(str(_bouton(ligne, "Reprendre").get("vers") or "")).path
    attendu(
        vers == f"/projets/{lot_id}/fabrication",
        f"« Reprendre » devrait ouvrir la Fabrication du projet {lot_id} (/projets/{lot_id}/fabrication) : il ouvre "
        f"{vers!r}",
    )
    attendu(
        _a_toi(atelier, lot_id),
        f"le projet {lot_id}, dont tous les objets sont retirés, devrait être dans « À toi de jouer » (groupe "
        f"{A_TOI})",
    )


# --- un style se nomme par son nom et sa version -------------------------------------------------------------

# Le style livré, enregistré en version 0 : ses versions se comptent à partir de 1.
STYLE_LIVRE = "Rome antique stylisée · v1"
# Ce qui ne s'affiche jamais tel quel : le code d'un style (son identifiant), les adresses de pages et de fichiers.
NON_AFFICHES = ("code", "lien", "vers", "puis", "post", "url")


def _textes_affiches(valeur, cle: str | None = None) -> list[str]:
    """Les textes d'une réponse de l'API qu'un écran peut afficher, à tout niveau : tout, sauf les valeurs des clés
    de NON_AFFICHES et les adresses (« /… »)."""
    if cle in NON_AFFICHES:
        return []
    if isinstance(valeur, str):
        return [] if valeur.startswith("/") else [valeur]
    if isinstance(valeur, dict):
        return [t for k, v in valeur.items() for t in _textes_affiches(v, k)]
    if isinstance(valeur, list):
        return [t for v in valeur for t in _textes_affiches(v, cle)]
    return []


@phrase(
    "P-05",
    "L'en-tête d'un projet, sa ligne dans Projets et le choix du style sur Créer nomment son style par son nom et sa "
    "version, comptée à partir de 1 : « Rome antique stylisée · v1 » pour le style livré ; aucun code de style "
    "(« rome-stylise-v0 ») ne s'affiche.",
    statut="validated",
)
def test_un_style_se_nomme_par_son_nom_et_sa_version(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    en_tete = atelier.projet(lot_id)
    style = en_tete.get("style") or {}
    code = style.get("code")
    attendu(
        style.get("nom") == "Rome antique stylisée" and style.get("version") == 0 and code,
        f"le projet {lot_id}, créé sans choisir de style, devrait suivre le style livré « Rome antique stylisée », "
        f"version 0 : son style est {style!r}",
    )
    # Créer : les styles prêts à l'emploi, parmi lesquels on choisit.
    creer = next(
        (s for s in atelier.lire("/styles")["styles"] if s.get("id") == style.get("id")), None
    )
    attendu(
        creer is not None and creer.get("etat") == "valide",
        f"Créer devrait proposer le style livré, prêt à l'emploi : {creer!r}",
    )
    ligne = _ligne(atelier, lot_id)
    ecrans = {
        "l'en-tête du projet": (en_tete, style),
        "sa ligne dans Projets": (ligne, ligne.get("style") or {}),
        "le choix du style sur Créer": (creer, creer),
    }
    for ecran, (_, vu) in ecrans.items():
        attendu(
            vu.get("libelle") == STYLE_LIVRE,
            f"{ecran} devrait nommer le style « {STYLE_LIVRE} » (son nom et sa version, comptée à partir de 1) : "
            f"libelle {vu.get('libelle')!r}, style {vu!r}",
        )
    for ecran, (reponse, _) in ecrans.items():
        codes = [t for t in _textes_affiches(reponse) if code in t]
        attendu(
            not codes,
            f"{ecran} ne devrait afficher aucun code de style (« {code} ») : il dit {codes}",
        )


# --- renommer un projet : 120 caractères au plus, jamais vide -------------------------------------------------

NOM_MAX = 120
TROP_LONG = "120 caractères au plus"
SANS_NOM = "Donne un nom au projet"


def _nom_de(longueur: int) -> str:
    """Un nom de `longueur` caractères exactement, accents compris (« ê », « à », « ô » comptent chacun pour un), sans
    espace au début ni à la fin."""
    return ("Quai des pêcheurs à Ostie · entrepôt du sel · " * 4)[: longueur - 1] + "é"


def _champ(r, champ: str) -> str | None:
    """Ce que le refus dit sous un champ de la requête ({"erreur": …, "champs": {"<champ>": …}}), ou None."""
    champs = r.corps.get("champs") if isinstance(r.corps, dict) else None
    return champs.get(champ) if isinstance(champs, dict) else None


def _noms(atelier, lot_id: int) -> tuple:
    """Le nom du projet dans son en-tête et dans Projets."""
    return atelier.projet(lot_id).get("nom"), _ligne(atelier, lot_id).get("nom")


@phrase(
    "P-06",
    "Renommer un projet avec un nom de 121 caractères est refusé avec « 120 caractères au plus » sous le champ du nom, "
    "un nom vide ou fait d'espaces avec « Donne un nom au projet » : le nom ne change pas ; un nom de 120 caractères, "
    "accents compris, passe ; la copie d'un projet au nom de 118 caractères a un nom de 120 caractères au plus.",
    statut="validated",
)
def test_renommer_un_projet_120_caracteres_au_plus_jamais_vide(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    avant = _noms(atelier, lot_id)

    for tape, refus in ((_nom_de(NOM_MAX + 1), TROP_LONG), ("", SANS_NOM), ("   ", SANS_NOM)):
        quoi = f"un nom de {len(tape)} caractères" if tape.strip() else f"le nom {tape!r}"
        r = atelier.appeler("PATCH", f"/lots/{lot_id}", json={"nom": tape})
        attendu(
            r.code in (400, 422) and _champ(r, "nom") == refus,
            f"renommer le projet {lot_id} avec {quoi} devrait être refusé (400 ou 422) avec « {refus} » sous le champ "
            f"du nom (champs.nom) : {r!r}",
        )
        attendu(
            _noms(atelier, lot_id) == avant,
            f"refusé, le renommage avec {quoi} ne devrait pas changer le nom du projet {lot_id} : {avant} avant, "
            f"{_noms(atelier, lot_id)} après",
        )

    tout_juste = _nom_de(NOM_MAX)
    r = atelier.appeler("PATCH", f"/lots/{lot_id}", json={"nom": tout_juste})
    attendu(r.code == 200, f"un nom de {NOM_MAX} caractères, accents compris, devrait passer : {r!r}")
    attendu(
        _noms(atelier, lot_id) == (tout_juste, tout_juste),
        f"renommé avec un nom de {NOM_MAX} caractères, le projet {lot_id} devrait le porter tel quel dans son en-tête "
        f"et dans Projets : {_noms(atelier, lot_id)}",
    )

    # « Dupliquer le projet » d'un projet au nom de 118 caractères.
    presque = _nom_de(NOM_MAX - 2)
    atelier.appeler("PATCH", f"/lots/{lot_id}", 200, json={"nom": presque})
    r = atelier.appeler("POST", f"/lots/{lot_id}/dupliquer")
    attendu(
        r.code == 201 and isinstance(r.corps, dict) and r.corps.get("id"),
        f"« Dupliquer le projet » {lot_id} devrait créer sa copie : {r!r}",
    )
    copie = r.corps["id"]
    for ecran, nom in zip(("son en-tête", "Projets"), _noms(atelier, copie), strict=True):
        attendu(
            nom and len(nom) <= NOM_MAX,
            f"la copie d'un projet au nom de {len(presque)} caractères devrait avoir un nom de {NOM_MAX} caractères au "
            f"plus, dans {ecran} : {len(nom or '')} caractères ({nom!r})",
        )


# --- un projet commencé avant la refonte reprend où il en était -----------------------------------------------

# Ce que l'app d'avant écrivait dans sa base : le nom que Claude simulé proposait à un projet, et des notifications
# avec les mots et les adresses d'alors.
NOM_D_AVANT = "Lot simulé 9cb4"
PROPOSE_D_AVANT = "Lot simulé 51a0"  # proposé au projet que tu as renommé ensuite au crayon
RENOMME = "Port de pêche"
# Deux noms choisis au crayon qui reprennent le nom proposé d'alors, en tête et au milieu (le nom proposé, puis le nom
# choisi) : ils restent tels quels, et « Lot simulé » y est un mot de l'utilisateur.
REPRIS_EN_TETE = ("Lot simulé 77aa", "Lot simulé 77aa — version finale")
REPRIS_AU_MILIEU = ("Lot simulé 2222", "Mon Lot simulé 2222 à moi")
# Un projet dont la demande change à l'étape Objets, puis « Reproposer la liste » : l'app d'avant ne nommait qu'un
# projet sans nom ; il gardait le nom de sa première liste, et son nom proposé était celui de la seconde. Sa copie
# prenait ce nom suivi de « (copie) », et le même nom proposé.
DEMANDE_D_ABORD = "Des tonneaux et des caisses pour un entrepôt romain."
PRECISEE = "Des tonneaux et des caisses pour un entrepôt romain, avec une lanterne pour la nuit."
NOM_DE_LA_PREMIERE, PROPOSE_ENSUITE = "Lot simulé 8ea4", "Lot simulé 8b87"
COPIE = " (copie)"
# Un autre projet reproposé de même, puis renommé au crayon : l'app d'avant lui laissait le nom choisi, et le nom
# proposé de la seconde liste. Avant le crayon, ses notifications le nommaient par le nom de sa première liste, et le
# .zip d'un pack préparé alors portait ce nom aussi.
PREMIERE_AVANT_LE_CRAYON, SECONDE_AVANT_LE_CRAYON = "Lot simulé aed9", "Lot simulé e12b"
ZIP_AVANT_LE_CRAYON = "lot-simule-aed9.zip"
CHOISI_ENSUITE = "Entrepôt du port"
ZIP_DU_NOM_CHOISI = "entrepot-du-port.zip"  # son nom de dossier, comme « Port de pêche » donne « port-de-peche.zip »
QUAND = "2026-12-10T09:12:00Z"
# D'autres notifications de l'app d'avant, telles qu'elle les écrivait : une tâche impossible, avec le texte de son
# erreur (un projet sans style) ; un pack prêt, avec le nom de son .zip, tiré du nom du projet ; des looks prêts pour
# un objet.
SANS_STYLE = ("Tâche proposer_liste impossible", "le lot n'a pas de style : choisis-en un dans le Brief")
PACK_PRET = (f"Pack prêt · {NOM_D_AVANT}", "Je ne sais pas encore · lot-simule-9cb4.zip · 16 Ko")
LOGICIEL = "Je ne sais pas encore"  # le logiciel du pack, comme le Jeu le nomme
UN_LOOK = "1 objet : choisis une référence pour chacun"
# La migration qui fait passer une base d'avant aux mots d'aujourd'hui : retirée de la liste des migrations qu'a
# reçues la base, l'app la joue à sa réouverture, sur les lignes d'avant.
MIGRATION_DES_MOTS = 22
# Ce qu'une notification ne dit plus : les mots retirés de PRODUIT.md (en mot entier, sans tenir compte de la casse),
# « tâche », que l'écran ne dit plus (« travail », « travaux »), et « essai » pour une fabrication, le nom simulé
# d'avant, les noms des travaux de l'app ; et les noms d'erreur, ceux que M-01 cherche (ERREURS).
NE_SE_DIT_PLUS = re.compile(
    r"\b(?:lots?|briefs?|r[ée]f[ée]rences?|g[ée]n[ée]rations?|revues?|t[aâ]ches?)\b|\bessai n°|\bnouvel essai\b"
    r"|Lot simulé"
    r"|\b(?:proposer_liste|planche_style|fabriquer_code|references_images|references_variantes|generer_ia|finir_ia"
    r"|avis_ia|preparer_pack)\b",
    re.IGNORECASE,
)


def _notification_d_avant(type_: str, niveau: str, titre: str, texte: str, lien: str, lot_id: int, lu: bool):
    """Une notification telle que l'app d'avant l'écrivait dans sa base."""
    colonnes = "date, type, niveau, titre, texte, lien, lot_id, notification, lu"
    return (
        f"INSERT INTO evenements ({colonnes}) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
        (QUAND, type_, niveau, titre, texte, lien, lot_id, int(lu)),
    )


def _ou_il_en_est(atelier, au_look: int, a_valider: int) -> dict:
    """Ce qui ne bouge pas quand un projet reprend : son étape, ses objets et leurs décisions, ses crédits."""
    return {
        "les étapes": [atelier.projet(i)["libelle_etape"] for i in (au_look, a_valider)],
        "le Look": [
            (o["id"], o["nom"], o.get("choix_id"), len(o.get("propositions") or []))
            for o in atelier.look(au_look)["objets"]
        ],
        "la Validation": [
            (o["id"], o["nom"], o.get("etat"), o.get("decision_texte"))
            for o in atelier.validation(a_valider)["objets"]
        ],
        "les crédits des projets": [atelier.fabrication(i)["tuiles"]["credits_utilises"] for i in (au_look, a_valider)],
        "le compteur de crédits": (atelier.lire("/menu").get("credits") or {}).get("restants"),
    }


def _debut_de(nom, demande: str) -> bool:
    """Le nom est le début de la demande : au moins ses deux premiers mots, coupé ou non (« … » à la fin)."""
    debut = str(nom or "").rstrip().removesuffix("…").removesuffix("...").rstrip()
    return len(debut.split()) >= 2 and demande.startswith(debut)


def _ne_se_dit_plus(texte, nom_choisi: str | None = None) -> list[str]:
    """Ce qu'un texte de notification dit encore et qui ne se dit plus (NE_SE_DIT_PLUS, ERREURS), espaces insécables
    ramenées à des espaces. Un nom choisi au crayon est un mot de l'utilisateur : ce qu'il contient ne compte pas, là
    seulement."""
    texte = str(texte or "").replace("\u00a0", " ").replace("\u202f", " ")
    if nom_choisi:
        texte = texte.replace(nom_choisi, " ")
    return [m.group(0) for rx in (NE_SE_DIT_PLUS, ERREURS) for m in rx.finditer(texte)]


def _nomme(titre) -> str:
    """Le projet que nomme le titre d'une notification : ce qui suit son dernier « · » (« Looks prêts · Port de
    pêche »)."""
    return str(titre or "").rpartition(" · ")[2]


def _au_look_par_script(atelier, besoin: str = BESOIN, precisee: str = "") -> int:
    """Un projet dont seul l'objet fait par script reste coché ; sa liste validée, il attend au Look. Avec `precisee`,
    sa demande devient celle-là à l'étape Objets, puis « Reproposer la liste » : il valide la nouvelle liste."""
    lot_id = atelier.creer_projet(besoin)["id"]
    if precisee:
        atelier.appeler("PATCH", f"/lots/{lot_id}", 200, json={"besoin": precisee})
        atelier.appeler("POST", f"/lots/{lot_id}/proposition", 202)
        atelier.travailler()
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    garde = next((o for o in coches if o["voie"] == "code"), None)
    attendu(
        garde is not None,
        f"la liste proposée devrait avoir un objet fait par script : {[(o['nom'], o['voie']) for o in coches]}",
    )
    for o in coches:
        if o["id"] != garde["id"]:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    return lot_id


@phrase(
    "P-07",
    "Un projet commencé avant la refonte reprend où il en était : ses objets, ses décisions et ses crédits sont les "
    "mêmes, sa ligne de Projets dit ce qui l'attend, le nom que le simulé lui avait donné (« … simulé 9cb4 ») laisse "
    "la place au début de sa demande (un nom choisi au crayon reste tel quel, même s'il reprend le nom donné par le "
    "simulé), et ses notifications se lisent sans mot retiré, nom de travail ni nom d'erreur, avec des liens "
    "/projets/….",
    statut="validated",
)
def test_un_projet_commence_avant_la_refonte_reprend_ou_il_en_etait(atelier):
    # Deux projets joués d'abord, chacun avec un objet fait par script : ses looks prêts, il est renommé au crayon d'un
    # nom qui reprend celui du simulé (en tête, au milieu), puis son objet est fabriqué et attend à la Validation.
    # (Joués avant les deux autres, leurs travaux sont les plus anciens : la liste des travaux, qui montre les 20
    # derniers, garde ceux du projet qui attend au Look.)
    repris: dict[int, tuple[str, str]] = {}
    for propose, choisi in (REPRIS_EN_TETE, REPRIS_AU_MILIEU):
        lot_id = _au_look_par_script(atelier)
        atelier.appeler("PATCH", f"/lots/{lot_id}", 200, json={"nom": choisi})
        for o in atelier.look(lot_id)["objets"]:
            attendu(o["propositions"], f"« {o['nom']} » n'a aucune version proposée au Look")
            atelier.choisir_look(lot_id, o["id"], o["propositions"][0]["id"])
        atelier.appeler("POST", f"/lots/{lot_id}/lancer", 202)
        repris[lot_id] = (propose, choisi)
    atelier.travailler()
    prets = {lot_id: atelier.validation(lot_id)["objets"] for lot_id in repris}
    etats = {lot_id: [(o["nom"], o["etat"]) for o in objets] for lot_id, objets in prets.items()}
    attendu(
        all([etat for _, etat in objets] == ["a_valider"] for objets in etats.values()),
        f"l'objet de chaque projet renommé devrait attendre à la Validation : {etats}",
    )
    # Un projet dont la demande change à l'étape Objets, puis « Reproposer la liste » : sa liste validée, il attend au
    # Look ; sa copie, sa liste validée, aussi ; et un autre reproposé de même, sa liste validée, puis renommé au
    # crayon. (Joués eux aussi avant les deux suivants : leurs travaux ne poussent pas ceux du projet qui attend au
    # Look hors de la liste des travaux.)
    repropose = _au_look_par_script(atelier, DEMANDE_D_ABORD, PRECISEE)
    copie = atelier.appeler("POST", f"/lots/{repropose}/dupliquer", 201).corps["id"]
    r = atelier.valider_objets(copie)
    attendu(r.code == 200, f"la liste de la copie {copie} du projet {repropose} devrait se valider : {r!r}")
    renomme_ensuite = _au_look_par_script(atelier, DEMANDE_D_ABORD, PRECISEE)
    atelier.appeler("PATCH", f"/lots/{renomme_ensuite}", 200, json={"nom": CHOISI_ENSUITE})

    # Deux projets joués par l'app : l'un attend au Look, ses 2 objets sans look choisi ; l'autre à la Validation, un
    # objet gardé, un jeté, un qui attend, et renommé au crayon.
    au_look = _au_look(atelier, 2)
    a_valider, objets = atelier.projet_a_valider(BESOIN, 3)
    garde, jete, attend = objets
    for objet, decision, corps in ((garde, "garder", {}), (jete, "jeter", {"motif": "proportions"})):
        r = atelier.decider(a_valider, objet["id"], decision, **corps)
        attendu(r.code == 200, f"« {decision} » sur « {objet['nom']} » devrait être accepté : {r!r}")
    atelier.appeler("PATCH", f"/lots/{a_valider}", 200, json={"nom": RENOMME})

    # La base telle que l'app d'avant l'a laissée : le nom proposé par Claude simulé, et les notifications d'alors.
    looks = (f"Looks prêts · {NOM_D_AVANT}", "2 objets : choisis une référence pour chacun")
    echec = ("Tâche generer_ia en échec après 3 relances", "MeshyEnRetard: Meshy ne finit pas (délai dépassé)")
    a_voir = (f"1 objet à valider · {RENOMME}", attend["nom"])
    d_avant = [
        ("UPDATE lots SET nom = ?, nom_propose = ? WHERE id = ?", (NOM_D_AVANT, NOM_D_AVANT, au_look)),
        ("UPDATE lots SET nom_propose = ? WHERE id = ?", (PROPOSE_D_AVANT, a_valider)),
        ("DELETE FROM evenements WHERE notification = 1 AND lot_id IN (?, ?)", (au_look, a_valider)),
        _notification_d_avant("references_pretes", "succes", *looks, f"/lots/{au_look}/references", au_look, False),
        _notification_d_avant("tache_echec_final", "erreur", *echec, f"/lots/{a_valider}/generation", a_valider, True),
        _notification_d_avant("revue_prete", "succes", *a_voir, f"/lots/{a_valider}/revue", a_valider, False),
        # Le projet nommé par le simulé : sa liste impossible tant qu'il n'avait pas de style, puis un pack prêt.
        _notification_d_avant("tache_echec_final", "erreur", *SANS_STYLE, f"/lots/{au_look}/generation", au_look, True),
        _notification_d_avant("pack_pret", "succes", *PACK_PRET, f"/lots/{au_look}/jeu", au_look, True),
    ]
    # Chaque notification d'avant : son titre d'alors, son lien d'aujourd'hui, le projet que son titre nomme (None :
    # aucun).
    attendues = [
        (looks[0], f"/projets/{au_look}/look", au_look),
        (echec[0], f"/projets/{a_valider}/fabrication", None),
        (a_voir[0], f"/projets/{a_valider}/validation", a_valider),
        (SANS_STYLE[0], f"/projets/{au_look}/fabrication", None),
        (PACK_PRET[0], f"/projets/{au_look}/jeu", au_look),
    ]
    # Les projets renommés : leurs looks prêts sous le nom proposé, avant le crayon ; leur objet à valider sous le nom
    # choisi, après.
    for lot_id, (propose, choisi) in repris.items():
        avant_le_crayon = (f"Looks prêts · {propose}", UN_LOOK)
        apres_le_crayon = (f"1 objet à valider · {choisi}", prets[lot_id][0]["nom"])
        d_avant += [
            ("UPDATE lots SET nom_propose = ? WHERE id = ?", (propose, lot_id)),
            ("DELETE FROM evenements WHERE notification = 1 AND lot_id = ?", (lot_id,)),
            _notification_d_avant(
                "references_pretes", "succes", *avant_le_crayon, f"/lots/{lot_id}/references", lot_id, True
            ),
            _notification_d_avant("revue_prete", "succes", *apres_le_crayon, f"/lots/{lot_id}/revue", lot_id, False),
        ]
        attendues += [
            (avant_le_crayon[0], f"/projets/{lot_id}/look", lot_id),
            (apres_le_crayon[0], f"/projets/{lot_id}/validation", lot_id),
        ]
    # Le projet reproposé et sa copie : le nom de la première liste (« (copie) » en plus pour la copie), le nom proposé
    # de la seconde ; leurs looks prêts sous ce nom, non lus pour le projet, lus pour sa copie.
    reproposes = {repropose: "", copie: COPIE}
    for lot_id, fin in reproposes.items():
        ancien = NOM_DE_LA_PREMIERE + fin
        looks_prets = (f"Looks prêts · {ancien}", UN_LOOK)
        d_avant += [
            ("UPDATE lots SET nom = ?, nom_propose = ? WHERE id = ?", (ancien, PROPOSE_ENSUITE, lot_id)),
            ("DELETE FROM evenements WHERE notification = 1 AND lot_id = ?", (lot_id,)),
            _notification_d_avant(
                "references_pretes", "succes", *looks_prets, f"/lots/{lot_id}/references", lot_id, bool(fin)
            ),
        ]
        attendues.append((looks_prets[0], f"/projets/{lot_id}/look", lot_id))
    # Le projet reproposé puis renommé au crayon : son nom choisi, le nom proposé de la seconde liste ; ses looks prêts,
    # non lus, et un pack prêt, lu, sous le nom de la première liste, d'avant le crayon, son .zip aussi.
    looks_avant_le_crayon = (f"Looks prêts · {PREMIERE_AVANT_LE_CRAYON}", UN_LOOK)
    pack_avant_le_crayon = (f"Pack prêt · {PREMIERE_AVANT_LE_CRAYON}", f"{LOGICIEL} · {ZIP_AVANT_LE_CRAYON} · 16 Ko")
    d_avant += [
        ("UPDATE lots SET nom_propose = ? WHERE id = ?", (SECONDE_AVANT_LE_CRAYON, renomme_ensuite)),
        ("DELETE FROM evenements WHERE notification = 1 AND lot_id = ?", (renomme_ensuite,)),
        _notification_d_avant(
            "references_pretes",
            "succes",
            *looks_avant_le_crayon,
            f"/lots/{renomme_ensuite}/references",
            renomme_ensuite,
            False,
        ),
        _notification_d_avant(
            "pack_pret", "succes", *pack_avant_le_crayon, f"/lots/{renomme_ensuite}/jeu", renomme_ensuite, True
        ),
    ]
    attendues += [
        (looks_avant_le_crayon[0], f"/projets/{renomme_ensuite}/look", renomme_ensuite),
        (pack_avant_le_crayon[0], f"/projets/{renomme_ensuite}/jeu", renomme_ensuite),
    ]
    atelier.ecrire_en_base(*d_avant)
    avant = _ou_il_en_est(atelier, au_look, a_valider)
    par_titre = {n["titre"]: n for n in atelier.lire("/notifications")["notifications"]}
    anciennes = [(par_titre.get(titre), nouveau_lien, nomme) for titre, nouveau_lien, nomme in attendues]
    attendu(
        all(n is not None for n, _, _ in anciennes),
        f"la cloche devrait montrer les {len(attendues)} notifications de l'app d'avant : elle montre "
        f"{list(par_titre)}",
    )

    # L'app reçoit la mise à jour : la migration des mots n'est pas encore passée sur cette base ; elle passe à la
    # réouverture.
    atelier.ecrire_en_base(("DELETE FROM migrations WHERE version = ?", (MIGRATION_DES_MOTS,)))
    atelier.rouvrir()

    apres = _ou_il_en_est(atelier, au_look, a_valider)
    change = [f"{quoi} : {avant[quoi]!r} avant, {apres[quoi]!r} après" for quoi in avant if apres[quoi] != avant[quoi]]
    attendu(not change, f"rouverts après la mise à jour, les projets devraient être où ils en étaient : {change}")
    for lot_id, texte, bouton in ((au_look, "2 looks à choisir", "Choisir"), (a_valider, "1 objet à valider", "Valider")):
        ligne = _ligne(atelier, lot_id)
        attendu(
            _dit_avec(ligne, texte, bouton),
            f"rouvert, la ligne du projet {lot_id} dans Projets devrait dire « {texte} » avec « {bouton} » : elle dit "
            f"{_dit(ligne)}",
        )

    defauts = []
    # Le nom que Claude simulé avait proposé ne se lit plus : le projet se nomme par le début de sa demande, partout où
    # il se nomme. Le nom choisi au crayon reste.
    recherche = atelier.lire("/recherche?q=contenants")["resultats"]
    noms = {
        "l'en-tête": atelier.projet(au_look).get("nom"),
        "Projets": _ligne(atelier, au_look).get("nom"),
        # Le résultat du projet, parmi ceux de la recherche (les objets, collections et étiquettes ont leur type).
        "la recherche": next(
            (
                x.get("titre")
                for x in recherche
                if x.get("id") == au_look and x.get("type") not in ("asset", "collection", "etiquette")
            ),
            None,
        ),
        "la liste des travaux": next(
            (
                (t.get("contexte") or {}).get("libelle")
                for t in atelier.lire("/worker/taches")["taches"]
                if t.get("lot_id") == au_look
            ),
            None,
        ),
    }
    defauts += [
        f"{ecran} ne montre pas le projet {au_look}"
        if nom is None
        else f"{ecran} nomme le projet {au_look} {nom!r}, pas par le début de sa demande (« {BESOIN} »)"
        for ecran, nom in noms.items()
        if not _debut_de(nom, BESOIN) or "Lot simulé" in str(nom)
    ]
    # Le nom de la première liste, que le projet reproposé et sa copie gardaient, ne se lit plus non plus : chacun se
    # nomme par le début de sa demande d'aujourd'hui (la précisée) ; la copie peut garder son « (copie) ».
    trouves = atelier.lire("/recherche?q=tonneaux")["resultats"]
    aujourd_hui = {}
    for lot_id, fin in reproposes.items():
        vus = {
            "l'en-tête": atelier.projet(lot_id).get("nom"),
            "Projets": _ligne(atelier, lot_id).get("nom"),
            "la recherche": next(
                (
                    x.get("titre")
                    for x in trouves
                    if x.get("id") == lot_id and x.get("type") not in ("asset", "collection", "etiquette")
                ),
                None,
            ),
        }
        aujourd_hui[lot_id] = vus["l'en-tête"]
        defauts += [
            f"{ecran} ne montre pas le projet {lot_id}"
            if nom is None
            else f"{ecran} nomme le projet {lot_id} {nom!r}, pas par le début de sa demande (« {PRECISEE} »)"
            + (f", suivi ou non de « {fin.strip()} »" if fin else "")
            for ecran, nom in vus.items()
            if not _debut_de(str(nom or "").removesuffix(fin), PRECISEE) or "Lot simulé" in str(nom)
        ]
    # Un nom choisi au crayon reste mot pour mot, même quand il reprend le nom proposé par le simulé, et même quand le
    # projet portait avant lui le nom de sa première liste.
    au_crayon = {
        a_valider: RENOMME,
        renomme_ensuite: CHOISI_ENSUITE,
        **{lot_id: choisi for lot_id, (_, choisi) in repris.items()},
    }
    for lot_id, choisi in au_crayon.items():
        renomme = {"l'en-tête": atelier.projet(lot_id).get("nom"), "Projets": _ligne(atelier, lot_id).get("nom")}
        defauts += [
            f"{ecran} nomme le projet {lot_id} {nom!r}, pas « {choisi} », le nom choisi au crayon"
            for ecran, nom in renomme.items()
            if nom != choisi
        ]
    # Les notifications d'avant sont gardées, lues ou non comme avant, et se lisent avec les mots d'aujourd'hui, sans
    # nom d'erreur ; celle qui nomme un projet le nomme comme il se nomme aujourd'hui (son en-tête, son nom choisi au
    # crayon) : une fois, mot pour mot. Dans un nom choisi au crayon, « Lot simulé » est un mot de l'utilisateur.
    nom_du_projet = {au_look: noms["l'en-tête"], **aujourd_hui, **au_crayon}
    lues = {n["id"]: n for n in atelier.lire("/notifications")["notifications"]}
    for ancienne, nouveau_lien, nomme in anciennes:
        n = lues.get(ancienne["id"])
        if n is None:
            defauts.append(f"la notification « {ancienne['titre']} » n'est plus dans la cloche")
            continue
        if (n["lu"], n["date"]) != (ancienne["lu"], ancienne["date"]):
            defauts.append(f"« {n['titre']} » n'est plus lue ou datée comme avant : {n!r}")
        nom_choisi = repris.get(nomme, ("", ""))[1]
        dits = [d for t in (n["titre"], n["texte"]) for d in _ne_se_dit_plus(t, nom_choisi)]
        if dits:
            defauts.append(f"« {n['titre']} » · « {n['texte']} » dit encore {dits}")
        if not str(n.get("texte") or "").strip():
            defauts.append(f"« {n['titre']} » ne dit plus rien : son texte est vide")
        if urlsplit(str(n.get("lien") or "")).path != nouveau_lien:
            defauts.append(f"« {n['titre']} » mène à {n.get('lien')!r}, pas à {nouveau_lien}")
        if nomme is not None and (
            _nomme(n["titre"]) != nom_du_projet[nomme] or str(n["titre"]).count(str(nom_du_projet[nomme])) != 1
        ):
            defauts.append(
                f"« {n['titre']} » devrait nommer le projet {nomme} « {nom_du_projet[nomme]} », une fois, mot pour mot"
            )
    # Elles disent toujours ce qui s'est passé : les looks prêts, pour 2 objets ; le pack prêt, pour quel logiciel.
    gardees = {ancienne["titre"]: lues.get(ancienne["id"]) or {} for ancienne, _, _ in anciennes}
    des_looks, du_pack = gardees[looks[0]], gardees[PACK_PRET[0]]
    if not (str(des_looks.get("titre")).startswith("Looks prêts") and str(des_looks.get("texte")).startswith("2 objets")):
        defauts.append(f"la notification des looks devrait encore dire « Looks prêts » et « 2 objets » : {des_looks!r}")
    texte_du_pack = str(du_pack.get("texte")).casefold()
    if not (str(du_pack.get("titre")).startswith("Pack prêt") and LOGICIEL.casefold() in texte_du_pack):
        defauts.append(f"la notification du pack devrait encore dire « Pack prêt » et « {LOGICIEL} » : {du_pack!r}")
    # Le pack prêt d'avant le crayon : son .zip porte le nom de dossier du nom choisi.
    avant_le_crayon = gardees[pack_avant_le_crayon[0]]
    if not (
        str(avant_le_crayon.get("titre")).startswith("Pack prêt")
        and ZIP_DU_NOM_CHOISI in str(avant_le_crayon.get("texte"))
    ):
        defauts.append(
            f"la notification du pack du projet {renomme_ensuite} devrait encore dire « Pack prêt » et nommer son .zip "
            f"« {ZIP_DU_NOM_CHOISI} », d'après « {CHOISI_ENSUITE} », son nom choisi au crayon : {avant_le_crayon!r}"
        )
    attendu(
        not defauts,
        "rouvert après la mise à jour, un projet commencé avant la refonte devrait se nommer et se notifier avec les "
        "mots d'aujourd'hui : " + " ; ".join(defauts),
    )


# --- « Dupliquer le projet » : un double clic, une copie -------------------------------------------------------

TAVERNE = "Taverne"
# La clé d'un clic : tirée par l'écran au clic, envoyée avec le geste dans l'en-tête « Idempotency-Key », le nom courant
# de cet en-tête ; les deux envois d'un même clic portent la même clé, un nouveau clic en tire une autre.
CLE_DU_CLIC = "Idempotency-Key"


def _clic() -> dict[str, str]:
    """Les en-têtes d'un clic : sa clé, tirée au clic."""
    return {CLE_DU_CLIC: str(uuid.uuid4())}


def _tavernes(atelier) -> list[tuple[int, str]]:
    """Les projets que Projets montre sous le nom « Taverne », copies comprises, par ordre d'arrivée."""
    return sorted(
        (x["id"], x["nom"]) for x in atelier.projets("tous")["lots"] if str(x.get("nom")).startswith(TAVERNE)
    )


def _rendu(reponses: list) -> list:
    """Ce que chaque envoi a rendu, en bref : son code, et le projet de sa réponse (son id et son nom)."""
    return [
        (r.code, r.corps.get("id"), r.corps.get("nom")) if isinstance(r.corps, dict) else (r.code, r.corps)
        for r in reponses
    ]


@phrase(
    "P-08",
    "Un double clic sur « Dupliquer le projet » (deux envois du même clic) crée une seule copie, « Taverne (copie) », "
    "que les deux envois rendent ; un nouveau clic ensuite crée « Taverne (copie 2) ». Le même clic se reconnaît à une "
    "clé tirée par l'écran au clic et envoyée avec le geste : le banc envoie la même clé deux fois.",
    statut="validated",
)
def test_un_double_clic_sur_dupliquer_le_projet_ne_cree_qu_une_copie(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    r = atelier.appeler("PATCH", f"/lots/{lot_id}", json={"nom": TAVERNE})
    attendu(r.code == 200, f"le projet {lot_id} devrait s'appeler « {TAVERNE} » : {r!r}")

    # Un double clic : le même clic part deux fois, au même instant, avec la même clé.
    clic = _clic()
    reponses = atelier.en_meme_temps("POST", f"/lots/{lot_id}/dupliquer", headers=clic)
    copies = [(i, nom) for i, nom in _tavernes(atelier) if i != lot_id]
    attendu(
        [nom for _, nom in copies] == [f"{TAVERNE} (copie)"],
        f"un double clic sur « Dupliquer le projet » (la même clé, {CLE_DU_CLIC}, dans les deux envois) devrait créer "
        f"une seule copie, « {TAVERNE} (copie) » : Projets montre {_tavernes(atelier)} ; les envois ont rendu "
        f"{_rendu(reponses)}",
    )
    rendues = [r.corps.get("id") if isinstance(r.corps, dict) else None for r in reponses]
    attendu(
        all(200 <= r.code < 300 for r in reponses) and rendues == [copies[0][0]] * 2,
        f"les deux envois du même clic devraient rendre la copie {copies[0][0]} « {TAVERNE} (copie) » : ils ont rendu "
        f"{_rendu(reponses)}",
    )

    # Un nouveau clic : une autre clé.
    r = atelier.appeler("POST", f"/lots/{lot_id}/dupliquer", headers=_clic())
    nom = r.corps.get("nom") if isinstance(r.corps, dict) else None
    attendu(
        r.code in (200, 201) and nom == f"{TAVERNE} (copie 2)",
        f"un nouveau clic sur « Dupliquer le projet » devrait créer « {TAVERNE} (copie 2) » : {r!r}",
    )
    noms = [n for _, n in _tavernes(atelier)]
    attendu(
        noms == [TAVERNE, f"{TAVERNE} (copie)", f"{TAVERNE} (copie 2)"],
        f"Projets devrait montrer « {TAVERNE} », « {TAVERNE} (copie) » et « {TAVERNE} (copie 2) » : {noms}",
    )


# --- « Appliquer la v2 » chiffre ce qu'il faudrait refaire, au juste prix ---------------------------------------

# Ce que la fenêtre d'« Appliquer la v2 » chiffre pour 2 objets faits par IA (leurs looks, 12 crédits chacun, et leur
# objet 3D, 30) et 1 objet fait par script (sans crédit).
CREDITS_V2 = 84
NOTE_V2 = "Une palette plus chaude pour le port"


@phrase(
    "P-09",
    "Pour un projet de 2 objets faits par IA et 1 par script, fabriqués, la fenêtre « Appliquer la v2 » de son style "
    "chiffre 84 crédits : par objet fait par IA, ses looks (12 crédits) et son objet (30) ; l'objet fait par script "
    "se refait sans crédit.",
    statut="validated",
)
def test_appliquer_la_v2_chiffre_les_looks_et_les_objets(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    script = [o for o in coches if o["voie"] == "code"][:1]
    ia = [o for o in coches if o["voie"] == "ia"][:2]
    attendu(
        len(script) == 1 and len(ia) == 2,
        f"la liste proposée devrait avoir 1 objet fait par script et 2 par IA : {[(o['nom'], o['voie']) for o in coches]}",
    )
    for o in coches:
        if o not in script + ia:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    for o in atelier.look(lot_id)["objets"]:
        attendu(o["propositions"], f"« {o['nom']} » devrait avoir des propositions au Look")
        atelier.choisir_look(lot_id, o["id"], o["propositions"][0]["id"])
    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}")
    prets = [o["nom"] for o in atelier.validation(lot_id)["objets"] if o["etat"] == "a_valider"]
    attendu(len(prets) == 3, f"les 3 objets devraient être fabriqués, à valider : {prets}")

    # Styles : une v2 du style du projet.
    style = atelier.projet(lot_id).get("style") or {}
    r = atelier.appeler("POST", f"/styles/{style.get('id')}/versions", 201, json={"note": NOTE_V2})
    v2 = r.corps["id"]
    plus_recent = atelier.projet(lot_id).get("style_plus_recent") or {}
    attendu(
        plus_recent.get("id") == v2,
        f"l'en-tête du projet devrait proposer d'appliquer la v2 de son style : il propose {plus_recent!r}",
    )

    # « Appliquer la v2 » : la fenêtre chiffre ce qu'il faudrait refaire.
    estimation = atelier.lire(f"/lots/{lot_id}/appliquer-style?style_id={v2}")
    attendu(
        estimation.get("credits") == CREDITS_V2
        and sorted(estimation.get("objets_ia") or []) == sorted(o["nom"] for o in ia)
        and estimation.get("objets_code") == [script[0]["nom"]],
        f"la fenêtre « Appliquer la v2 » devrait chiffrer {CREDITS_V2} crédits pour {[o['nom'] for o in ia]} (looks et "
        f"objet de chacun), et refaire « {script[0]['nom']} » sans crédit : elle chiffre {estimation.get('credits')!r} "
        f"crédits, objets par IA {estimation.get('objets_ia')!r}, par script {estimation.get('objets_code')!r}",
    )
