"""Projets : chaque projet dit ce qui l'attend et propose le geste qui y mène ; « À toi de jouer » (l'accueil) montre
ceux qui attendent un geste, pas ceux où l'app travaille seule, et la pastille « Projets » du menu ne compte qu'eux.
Un projet dont tous les objets sont retirés reste à la Fabrication, où ils se remettent."""

import re
from urllib.parse import urlsplit

from tests.acceptance.acceptance_banc import attendu, phrase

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
QUAND = "2026-12-10T09:12:00Z"
# La migration qui fait passer une base d'avant aux mots d'aujourd'hui : retirée de la liste des migrations qu'a
# reçues la base, l'app la joue à sa réouverture, sur les lignes d'avant.
MIGRATION_DES_MOTS = 22
# Ce qu'une notification ne dit plus : les mots retirés de PRODUIT.md (en mot entier, sans tenir compte de la casse)
# et « essai » pour une fabrication, le nom simulé d'avant, les noms des travaux de l'app.
NE_SE_DIT_PLUS = re.compile(
    r"\b(?:lots?|briefs?|r[ée]f[ée]rences?|g[ée]n[ée]rations?|revues?)\b|\bessai n°|\bnouvel essai\b|Lot simulé"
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


@phrase(
    "P-07",
    "Un projet commencé avant la refonte reprend où il en était : ses objets, ses décisions et ses crédits sont les "
    "mêmes, sa ligne de Projets dit ce qui l'attend, le nom que le simulé lui avait donné (« … simulé 9cb4 ») laisse "
    "la place au début de sa demande (un nom choisi au crayon reste), et ses notifications se lisent sans mot retiré "
    "ni nom de travail, avec des liens /projets/….",
    statut="validated",
)
def test_un_projet_commence_avant_la_refonte_reprend_ou_il_en_etait(atelier):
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
    atelier.ecrire_en_base(
        ("UPDATE lots SET nom = ?, nom_propose = ? WHERE id = ?", (NOM_D_AVANT, NOM_D_AVANT, au_look)),
        ("UPDATE lots SET nom_propose = ? WHERE id = ?", (PROPOSE_D_AVANT, a_valider)),
        ("DELETE FROM evenements WHERE notification = 1 AND lot_id IN (?, ?)", (au_look, a_valider)),
        _notification_d_avant("references_pretes", "succes", *looks, f"/lots/{au_look}/references", au_look, False),
        _notification_d_avant("tache_echec_final", "erreur", *echec, f"/lots/{a_valider}/generation", a_valider, True),
        _notification_d_avant("revue_prete", "succes", *a_voir, f"/lots/{a_valider}/revue", a_valider, False),
    )
    avant = _ou_il_en_est(atelier, au_look, a_valider)
    par_titre = {n["titre"]: n for n in atelier.lire("/notifications")["notifications"]}
    anciennes = [
        (par_titre.get(titre), nouveau_lien)
        for titre, nouveau_lien in (
            (looks[0], f"/projets/{au_look}/look"),
            (echec[0], f"/projets/{a_valider}/fabrication"),
            (a_voir[0], f"/projets/{a_valider}/validation"),
        )
    ]
    attendu(
        all(n is not None for n, _ in anciennes),
        f"la cloche devrait montrer les 3 notifications de l'app d'avant : elle montre {list(par_titre)}",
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
        "la liste des tâches": next(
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
    renomme = {"l'en-tête": atelier.projet(a_valider).get("nom"), "Projets": _ligne(atelier, a_valider).get("nom")}
    defauts += [
        f"{ecran} nomme le projet {a_valider} {nom!r}, pas « {RENOMME} », le nom choisi au crayon"
        for ecran, nom in renomme.items()
        if nom != RENOMME
    ]
    # Les notifications d'avant sont gardées, lues ou non comme avant, et se lisent avec les mots d'aujourd'hui.
    lues = {n["id"]: n for n in atelier.lire("/notifications")["notifications"]}
    for ancienne, nouveau_lien in anciennes:
        n = lues.get(ancienne["id"])
        if n is None:
            defauts.append(f"la notification « {ancienne['titre']} » n'est plus dans la cloche")
            continue
        if (n["lu"], n["date"]) != (ancienne["lu"], ancienne["date"]):
            defauts.append(f"« {n['titre']} » n'est plus lue ou datée comme avant : {n!r}")
        dits = [m.group(0) for t in (n["titre"], n["texte"]) for m in NE_SE_DIT_PLUS.finditer(str(t))]
        if dits:
            defauts.append(f"« {n['titre']} » · « {n['texte']} » dit encore {dits}")
        if urlsplit(str(n.get("lien") or "")).path != nouveau_lien:
            defauts.append(f"« {n['titre']} » mène à {n.get('lien')!r}, pas à {nouveau_lien}")
    # Elle dit toujours ce qui s'est passé : les looks prêts, pour 2 objets.
    des_looks = lues.get(anciennes[0][0]["id"]) or {}
    if not (str(des_looks.get("titre")).startswith("Looks prêts") and str(des_looks.get("texte")).startswith("2 objets")):
        defauts.append(f"la notification des looks devrait encore dire « Looks prêts » et « 2 objets » : {des_looks!r}")
    attendu(
        not defauts,
        "rouvert après la mise à jour, un projet commencé avant la refonte devrait se nommer et se notifier avec les "
        "mots d'aujourd'hui : " + " ; ".join(defauts),
    )
