"""Projets : chaque projet dit ce qui l'attend et propose le geste qui y mène ; « À toi de jouer » (l'accueil) montre
ceux qui attendent un geste, pas ceux où l'app travaille seule."""

from urllib.parse import urlsplit

from tests.acceptance.acceptance_banc import attendu, phrase

THEME = "Projets"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."
# « À toi de jouer » (l'accueil) : les projets qui attendent un geste, tels que l'API les sert.
A_TOI = "a_toi"
JEU = "Étape 6 sur 6 · Jeu"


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
    "fabrication » avec « Suivre », et n'y est pas.",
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
        vers == f"/lots/{en_echec}/generation",
        f"« Réparer » devrait ouvrir la Fabrication du projet {en_echec} (/lots/{en_echec}/generation) : il ouvre "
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
