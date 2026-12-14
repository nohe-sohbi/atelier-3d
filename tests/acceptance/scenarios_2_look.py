"""Look : la liste validée, chaque objet reçoit ses propositions ; les choisies sont fabriquées."""

import re

from tests.acceptance.acceptance_banc import attendu, phrase

THEME = "Look"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."
FABRICATIONS = ("generer_ia", "finir_ia", "fabriquer_code")


def _credits(atelier, lot_id: int) -> int:
    """Les crédits Meshy que l'écran Fabrication montre pour le projet."""
    return atelier.fabrication(lot_id)["tuiles"]["credits_utilises"]


def _ne_garder_que(atelier, lot_id: int, voie: str) -> list[dict]:
    """Décoche les objets cochés d'une autre voie ; renvoie ceux de la voie demandée."""
    gardes = []
    for o in atelier.objets(lot_id)["objets"]:
        if o["retire"]:
            continue
        if o["voie"] == voie:
            gardes.append(o)
        else:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    return gardes


@phrase(
    "L-01",
    "Valider la liste fait dessiner 4 images par Meshy pour chaque objet fait par IA, "
    "à 3 crédits l'image.",
)
def test_valider_la_liste_fait_dessiner_4_images_par_objet_ia(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    for o in atelier.objets(lot_id)["objets"]:
        if not o["retire"] and o["voie"] == "a_creer":
            atelier.modifier_objet(lot_id, o["id"], voie="ia")
    avant = _credits(atelier, lot_id)
    attendu(
        avant == 0,
        f"avant la validation, le projet ne devrait avoir dépensé aucun crédit : {avant}",
    )

    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    ia = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"] and o["voie"] == "ia"]
    attendu(ia, f"le projet {lot_id} devrait avoir des objets faits par IA")
    look = {o["id"]: o for o in atelier.look(lot_id)["objets"]}
    for o in ia:
        vue = look.get(o["id"])
        attendu(vue is not None, f"« {o['nom']} » (fait par IA) devrait être au Look")
        images = [p for p in vue["propositions"] if p["genre"] == "image"]
        attendu(
            vue["genre"] == "images" and len(images) == 4 and len(vue["propositions"]) == 4,
            f"« {o['nom']} » devrait avoir 4 images proposées au Look, il a "
            f"{len(images)} image(s) sur {len(vue['propositions'])} proposition(s) "
            f"(genre {vue['genre']!r})",
        )
    par_meshy = {
        t["objet_id"]
        for t in atelier.fabrication(lot_id)["taches"]
        if t["type"] == "references_images" and t["file"] == "meshy" and t["etat"] == "terminee"
    }
    sans = [o["nom"] for o in ia if o["id"] not in par_meshy]
    attendu(not sans, f"les images de ces objets IA devraient avoir été demandées à Meshy : {sans}")
    apres = _credits(atelier, lot_id)
    attendu(
        apres == 3 * 4 * len(ia),
        f"4 images à 3 crédits pour chacun des {len(ia)} objets IA : {3 * 4 * len(ia)} crédits "
        f"attendus, l'écran Fabrication en compte {apres}",
    )


@phrase(
    "L-02",
    "Un objet fait par script reçoit au Look 4 versions dessinées par Blender, sans crédit.",
)
def test_un_objet_par_script_recoit_4_versions_blender(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    code = _ne_garder_que(atelier, lot_id, "code")
    attendu(
        len(code) == 1,
        f"la liste proposée devrait avoir 1 objet fait par script, elle en a {len(code)}",
    )
    objet = code[0]

    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None)
    attendu(vue is not None, f"« {objet['nom']} » (fait par script) devrait être au Look")
    versions = [p for p in vue["propositions"] if p["genre"] == "variante"]
    attendu(
        vue["genre"] == "variantes" and len(versions) == 4 and len(vue["propositions"]) == 4,
        f"« {objet['nom']} » devrait avoir 4 versions au Look, il a {len(versions)} version(s) sur "
        f"{len(vue['propositions'])} proposition(s) (genre {vue['genre']!r})",
    )
    attendu(
        atelier.appels("blender", "apercus"),
        f"les versions de « {objet['nom']} » devraient être dessinées par Blender "
        "(aucun appel « apercus »)",
    )
    meshy = [t["type"] for t in atelier.fabrication(lot_id)["taches"] if t["file"] == "meshy"]
    attendu(
        not meshy, f"rien ne devrait être demandé à Meshy pour un objet fait par script : {meshy}"
    )
    credits = _credits(atelier, lot_id)
    attendu(
        credits == 0,
        f"les versions d'un objet fait par script ne coûtent rien : {credits} crédit(s)",
    )


@phrase(
    "L-03",
    "Lancer la fabrication est refusé tant qu'aucun objet n'a d'image choisie.",
)
def test_lancer_sans_image_choisie_est_refuse(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    for o in atelier.objets(lot_id)["objets"]:
        if not o["retire"] and o["voie"] == "a_creer":
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    look = atelier.look(lot_id)["objets"]
    attendu(look, f"le projet {lot_id} devrait avoir des objets au Look")
    choisis = [o["nom"] for o in look if o["choix_id"] is not None]
    attendu(not choisis, f"aucune image ne devrait être choisie au départ : {choisis}")

    r = atelier.lancer_fabrication(lot_id)
    attendu(
        r.code == 409, f"lancer sans image choisie devrait être refusé (409), l'app répond : {r!r}"
    )
    lances = [t["type"] for t in atelier.fabrication(lot_id)["taches"] if t["type"] in FABRICATIONS]
    attendu(not lances, f"après le refus, aucune fabrication ne devrait être créée : {lances}")
    partis = [o["nom"] for o in atelier.look(lot_id)["objets"] if o["etape"] != "references"]
    attendu(not partis, f"après le refus, tous les objets devraient rester au Look : {partis}")
    projet = atelier.projet(lot_id)
    attendu(
        projet["etape"] == 2,
        "après le refus, le projet devrait rester à l'étape 2 (Look), "
        f"il est à l'étape {projet['etape']}",
    )


@phrase(
    "L-04",
    "Au lancement, les objets sans image choisie sont retirés du projet sans être fabriqués.",
)
def test_au_lancement_les_objets_sans_image_sont_retires(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    ia = _ne_garder_que(atelier, lot_id, "ia")
    attendu(
        len(ia) >= 2, f"la liste proposée devrait avoir 2 objets faits par IA, elle en a {len(ia)}"
    )
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    look = {o["id"]: o for o in atelier.look(lot_id)["objets"]}
    choisi, autres = ia[0], ia[1:]
    propositions = look[choisi["id"]]["propositions"]
    attendu(propositions, f"« {choisi['nom']} » devrait avoir des images proposées au Look")
    atelier.choisir_look(lot_id, choisi["id"], propositions[0]["id"])

    r = atelier.lancer_fabrication(lot_id)
    attendu(r.code == 202, f"la fabrication du projet {lot_id} devrait se lancer : {r!r}")
    liste = {o["id"]: o for o in atelier.objets(lot_id)["objets"]}
    validation = {o["id"]: o for o in atelier.validation(lot_id)["objets"]}
    taches = atelier.fabrication(lot_id)["taches"]
    for o in autres:
        attendu(
            liste[o["id"]]["retire"] is True,
            f"« {o['nom']} », sans image choisie, devrait être retiré du projet au lancement",
        )
        attendu(
            o["id"] not in validation,
            f"« {o['nom']} », sans image choisie, ne devrait pas être à la Validation",
        )
        fabrications = [
            t["type"] for t in taches if t["objet_id"] == o["id"] and t["type"] in FABRICATIONS
        ]
        attendu(
            not fabrications,
            f"« {o['nom']} », sans image choisie, ne devrait pas être fabriqué : {fabrications}",
        )
    attendu(
        validation.get(choisi["id"], {}).get("etat") == "a_valider",
        f"« {choisi['nom']} », avec son image choisie, devrait être fabriqué et à valider : "
        f"{validation.get(choisi['id'], {}).get('etat')!r}",
    )


# Ce que le Look dit du prix des images quand Meshy est simulé.
RIEN_N_EST_PAYE = "Rien n'est payé : le compteur simulé baisse comme en réel"


@phrase(
    "L-05",
    "En simulé, le Look dit « Rien n'est payé : le compteur simulé baisse comme en réel », à côté du prix des "
    "images.",
    statut="validated",
)
def test_en_simule_le_look_dit_que_rien_n_est_paye(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    ia = _ne_garder_que(atelier, lot_id, "ia")
    attendu(ia, f"la liste proposée devrait avoir un objet fait par IA, elle en a {len(ia)}")
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")

    look = atelier.look(lot_id)
    attendu(
        look.get("meshy_simule") is True and look.get("credits_serie") == 12,
        f"le Look devrait donner le prix de 4 images (12 crédits), Meshy en mode simulé : prix "
        f"{look.get('credits_serie')!r}, simulé {look.get('meshy_simule')!r}",
    )
    note = look.get("credits_note")
    attendu(
        note == RIEN_N_EST_PAYE,
        f"en simulé, le Look devrait dire « {RIEN_N_EST_PAYE} », à côté du prix des images : il dit {note!r}",
    )


# --- les versions d'un objet fait par script, en mots simples ------------------------------------------------

# Les réglages du script de l'amphore (generators/amphore.py), tels que le code les nomme ou que l'app les écrivait
# dans une légende (« Col ratio 0,38 ») : pas des mots de tous les jours.
REGLAGES = ("hauteur_m", "diametre_m", "col_ratio", "col ratio", "ratio", "diametre", "epaule", "segments")
ACCENT = re.compile(r"[àâäéèêëîïôöùûüÿçæœ]", re.IGNORECASE)


def _pas_en_mots_simples(legende: str) -> list[str]:
    """Ce qui empêche une légende d'être en mots simples : vide, un chiffre, un signe « = », un nom de réglage (en mot
    entier, sans tenir compte de la casse)."""
    defauts = [] if legende.strip() else ["vide"]
    if re.search(r"\d", legende):
        defauts.append("un chiffre")
    if "=" in legende:
        defauts.append("un signe « = »")
    return defauts + [
        f"le réglage « {r} »" for r in REGLAGES if re.search(rf"(?<!\w){re.escape(r)}(?!\w)", legende, re.IGNORECASE)
    ]


@phrase(
    "L-06",
    "Les 4 versions d'une amphore faite par script sont légendées en mots simples, avec leurs accents, comme « Plus "
    "trapue » ou « Col étroit » : aucune légende ne porte de chiffre, de signe « = » ni de nom de réglage (« Col "
    "ratio »).",
    statut="validated",
)
def test_les_versions_d_une_amphore_sont_legendees_en_mots_simples(atelier):
    lot_id = atelier.creer_projet(BESOIN)["id"]
    code = _ne_garder_que(atelier, lot_id, "code")
    attendu(
        len(code) == 1 and code[0].get("type_objet") == "amphore",
        f"la liste proposée devrait avoir 1 objet fait par script, une amphore : "
        f"{[(o['nom'], o.get('type_objet')) for o in code]}",
    )
    objet = code[0]
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None) or {}
    versions = [p for p in vue.get("propositions") or [] if p.get("genre") == "variante"]
    attendu(len(versions) == 4, f"« {objet['nom']} » devrait avoir 4 versions au Look : {len(versions)}")

    legendes = [str(p.get("legende") or "") for p in versions]
    fautives = [f"« {legende} » ({', '.join(d)})" for legende in legendes if (d := _pas_en_mots_simples(legende))]
    attendu(
        not fautives,
        f"les versions de « {objet['nom']} » devraient être légendées en mots simples, sans chiffre, signe « = » ni "
        f"nom de réglage : {' ; '.join(fautives)}",
    )
    attendu(
        any(ACCENT.search(legende) for legende in legendes),
        f"les légendes des versions de « {objet['nom']} » devraient garder leurs accents (« Col étroit ») : aucune "
        f"n'en porte, {legendes}",
    )
