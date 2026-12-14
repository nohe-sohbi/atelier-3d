"""Look : la liste validée, chaque objet reçoit ses propositions ; les choisies sont fabriquées. Le bouton de lancement
dit son prix, ce qui dépasserait le plafond Meshy, et ce que l'app peut commander seule ensuite."""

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


# --- un geste qui dépense, envoyé deux fois en même temps, ne se paie qu'une fois -----------------------------

# Ce que l'app répond quand le prix qu'un bouton affichait n'est plus celui du geste.
PRIX_CHANGE = "Le prix a changé"
CREDITS_3D = 30  # un objet 3D commandé à Meshy


def _au_look(atelier, nombre: int) -> tuple[int, list[dict]]:
    """Un projet dont seuls les `nombre` premiers objets faits par IA restent cochés ; sa liste validée, leurs 4
    premières images sont arrivées au Look, aucune choisie."""
    lot_id = atelier.creer_projet(BESOIN)["id"]
    ia = _ne_garder_que(atelier, lot_id, "ia")
    attendu(
        len(ia) >= nombre,
        f"la liste proposée devrait avoir {nombre} objet(s) faits par IA, elle en a {len(ia)}",
    )
    for o in ia[nombre:]:
        atelier.modifier_objet(lot_id, o["id"], retenu=False)
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    return lot_id, ia[:nombre]


def _au_look_vu(atelier, lot_id: int, objet: dict) -> dict:
    """L'objet tel que le Look le montre ; KO s'il n'y est pas."""
    vue = next((o for o in atelier.look(lot_id)["objets"] if o["id"] == objet["id"]), None)
    attendu(vue is not None, f"« {objet['nom']} » devrait être au Look")
    return vue


def _choisir_la_premiere(atelier, lot_id: int, objet: dict) -> None:
    """La première image proposée à l'objet, choisie au Look."""
    propositions = _au_look_vu(atelier, lot_id, objet)["propositions"]
    attendu(propositions, f"« {objet['nom']} » devrait avoir des images proposées au Look")
    r = atelier.choisir_look(lot_id, objet["id"], propositions[0]["id"])
    attendu(r.code == 200, f"choisir une image pour « {objet['nom']} » devrait être accepté : {r!r}")


def _solde(atelier) -> int | None:
    """Les crédits Meshy restants, tels que Réglages les montre (le solde de Meshy simulé)."""
    return ((atelier.lire("/reglages").get("etat") or {}).get("meshy_solde") or {}).get("restants")


def _commandes_3d(atelier) -> int:
    """Le nombre d'objets 3D commandés à Meshy depuis le début du scénario."""
    return len(atelier.appels("meshy", "image_vers_3d"))


def _en_erreur(reponses: list) -> list:
    """Les envois tombés en erreur : toute réponse qui n'est pas un succès (2xx), refus compris."""
    return [r for r in reponses if not 200 <= r.code < 300]


def _fabrications(atelier, lot_id: int, objet: dict) -> list:
    """Les numéros des fabrications de l'objet, telles que la Validation les raconte (son histoire)."""
    o = next((x for x in atelier.validation(lot_id)["objets"] if x["id"] == objet["id"]), None) or {}
    return [h.get("numero") for h in o.get("histoire") or [] if isinstance(h, dict)]


@phrase(
    "L-07",
    "Deux « 4 autres · 12 crédits » envoyés en même temps pour le même objet fait par IA (deux onglets) ne commandent "
    "qu'une série : 12 crédits débités, et le Look montre 4 nouvelles images, pas 8 ; les deux envois répondent sans "
    "erreur.",
    statut="validated",
)
def test_quatre_autres_envoye_deux_fois_ne_commande_qu_une_serie(atelier):
    lot_id, (objet,) = _au_look(atelier, 1)
    premieres = {p["id"] for p in _au_look_vu(atelier, lot_id, objet)["propositions"]}
    attendu(
        len(premieres) == 4,
        f"« {objet['nom']} » devrait avoir ses 4 premières images au Look : {len(premieres)}",
    )
    avant, solde_avant = _credits(atelier, lot_id), _solde(atelier)
    images_avant = len(atelier.demandes_meshy("image"))

    # « 4 autres · 12 crédits », cliqué au même instant dans deux onglets ouverts sur le Look.
    reponses = atelier.en_meme_temps("POST", f"/lots/{lot_id}/objets/{objet['id']}/propositions", json={})
    atelier.travailler()

    defauts = []
    if erreurs := _en_erreur(reponses):
        defauts.append(f"les deux envois devraient répondre sans erreur : {erreurs}")
    images = len(atelier.demandes_meshy("image")) - images_avant
    apres, solde_apres = _credits(atelier, lot_id), _solde(atelier)
    if images != 4 or apres - avant != 12 or solde_avant - solde_apres != 12:
        defauts.append(
            f"une seule série devrait partir, 4 images pour 12 crédits : Meshy a reçu {images} demande(s) d'image ; le "
            f"projet compte {avant} crédits avant, {apres} après ; Meshy en a {solde_avant} restants avant, "
            f"{solde_apres} après"
        )
    montrees = _au_look_vu(atelier, lot_id, objet)["propositions"]
    nouvelles = [p for p in montrees if p["id"] not in premieres]
    if len(montrees) != 4 or len(nouvelles) != 4:
        defauts.append(
            f"le Look devrait montrer les 4 nouvelles images, pas 8 : il en montre {len(montrees)}, dont "
            f"{len(nouvelles)} nouvelle(s)"
        )
    attendu(
        not defauts,
        f"« 4 autres · 12 crédits » envoyé deux fois en même temps pour « {objet['nom']} » : " + " ; ".join(defauts),
    )


@phrase(
    "L-08",
    "« Lancer la fabrication 3D », envoyé deux fois en même temps, fabrique chaque objet une seule fois : 30 crédits "
    "par objet fait par IA, une seule fabrication par objet à la Validation ; aucun des deux envois ne tombe en erreur.",
    statut="validated",
)
def test_lancer_envoye_deux_fois_fabrique_chaque_objet_une_fois(atelier):
    lot_id, objets = _au_look(atelier, 2)
    for o in objets:
        _choisir_la_premiere(atelier, lot_id, o)
    avant, solde_avant, commandes_avant = _credits(atelier, lot_id), _solde(atelier), _commandes_3d(atelier)
    prix = CREDITS_3D * len(objets)

    # « Lancer la fabrication 3D · 60 crédits », cliqué au même instant dans deux onglets ouverts sur le Look : chacun
    # envoie le prix qu'il affiche.
    reponses = atelier.en_meme_temps("POST", f"/lots/{lot_id}/lancer", json={"prix": prix})
    atelier.travailler()

    defauts = []
    if erreurs := _en_erreur(reponses):
        defauts.append(f"aucun des deux envois ne devrait tomber en erreur : {erreurs}")
    commandes = _commandes_3d(atelier) - commandes_avant
    apres, solde_apres = _credits(atelier, lot_id), _solde(atelier)
    if commandes != len(objets) or apres - avant != prix or solde_avant - solde_apres != prix:
        defauts.append(
            f"chaque objet devrait être commandé une fois, {prix} crédits pour {len(objets)} objets : Meshy a reçu "
            f"{commandes} demande(s) d'objet 3D ; le projet compte {avant} crédits avant, {apres} après ; Meshy en a "
            f"{solde_avant} restants avant, {solde_apres} après"
        )
    for o in objets:
        numeros = _fabrications(atelier, lot_id, o)
        if numeros != [1]:
            defauts.append(
                f"« {o['nom']} » devrait avoir une seule fabrication à la Validation, la n° 1 : "
                + (", ".join(f"n° {n}" for n in numeros) or "aucune")
            )
    attendu(
        not defauts,
        "« Lancer la fabrication 3D » envoyé deux fois en même temps : " + " ; ".join(defauts),
    )


@phrase(
    "L-09",
    "« Lancer la fabrication 3D » envoyé avec un prix qui n'est plus le bon (le projet a changé entre-temps) est "
    "refusé : « Le prix a changé », et rien n'est commandé. Sans prix dans l'envoi, le lancement reste accepté (le "
    "banc et les anciens écrans lancent sans corps).",
    statut="validated",
)
def test_lancer_avec_un_prix_qui_n_est_plus_le_bon_est_refuse(atelier):
    lot_id, (choisi, ensuite) = _au_look(atelier, 2)
    # Un premier onglet : l'image de « choisi » est choisie, « ensuite » n'en a pas et serait mis de côté au lancement.
    # Son bouton dit le prix d'un seul objet commandé : « Lancer la fabrication 3D · 30 crédits ».
    _choisir_la_premiere(atelier, lot_id, choisi)
    lu = CREDITS_3D
    # Un second onglet choisit l'image de « ensuite » : lancer commanderait maintenant les deux objets, 60 crédits.
    _choisir_la_premiere(atelier, lot_id, ensuite)
    avant, solde_avant, commandes_avant = _credits(atelier, lot_id), _solde(atelier), _commandes_3d(atelier)

    # Le premier onglet, pas relu, clique : il envoie le prix qu'il affiche.
    r = atelier.appeler("POST", f"/lots/{lot_id}/lancer", json={"prix": lu})
    refus = str(r.corps.get("erreur") or "") if isinstance(r.corps, dict) else ""
    attendu(
        r.code == 409 and PRIX_CHANGE in refus,
        f"« Lancer la fabrication 3D » envoyé avec le prix que l'onglet affichait, {lu} crédits, alors qu'il en "
        f"coûterait maintenant {2 * CREDITS_3D}, devrait être refusé (409) avec « {PRIX_CHANGE} » : l'app répond "
        f"{r.code} {r.corps!r}"[:900],
    )
    atelier.travailler()
    commandes = _commandes_3d(atelier) - commandes_avant
    apres, solde_apres = _credits(atelier, lot_id), _solde(atelier)
    partis = [o["nom"] for o in atelier.look(lot_id)["objets"] if o["etape"] != "references"]
    attendu(
        commandes == 0 and apres == avant and solde_apres == solde_avant and not partis,
        f"refusé, le lancement ne devrait rien commander : Meshy a reçu {commandes} demande(s) d'objet 3D ; le projet "
        f"compte {avant} crédits avant, {apres} après ; Meshy en a {solde_avant} restants avant, {solde_apres} après ; "
        f"objets partis du Look : {partis}",
    )

    # Le banc, comme un écran d'avant, lance sans corps : aucun prix à vérifier.
    r = atelier.appeler("POST", f"/lots/{lot_id}/lancer")
    attendu(r.code == 202, f"« Lancer la fabrication 3D » envoyé sans prix devrait être accepté (202) : {r!r}")
    atelier.travailler()
    commandes = _commandes_3d(atelier) - commandes_avant
    attendu(
        commandes == 2,
        f"lancé sans prix, le projet devrait commander ses 2 objets à Meshy : {commandes} demande(s) d'objet 3D",
    )


# --- le lancement dit ce qui dépasserait le plafond Meshy, et ce que l'app peut commander seule ensuite ---------

# « Plafond Meshy », dans la carte de Meshy de Réglages.
PLAFOND_MESHY = "plafond_mensuel_credits"
LANCER = "Lancer la fabrication 3D"
# 3 objets faits par IA : 36 crédits d'images déjà dépensés, plus 90 au lancement, moins un plafond de 100.
DEPASSE_DE_26 = "dépasse ton plafond Meshy de 26"
LANCER_90_DEPASSE = f"{LANCER} · 90 crédits · {DEPASSE_DE_26}"
LANCER_60 = f"{LANCER} · 60 crédits"
# Ce qui peut suivre le clic, au tarif de Meshy et au réglage d'origine des relances automatiques (3).
ENSUITE = "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus."
ENSUITE_DEBUT = "Ensuite, si les contrôles ratent"
# « Aller plus loin » : un bouton primaire porte « → » au bout ; son prix se lit avant la flèche.
FLECHE = "→"


def _textes(valeur) -> list[str]:
    """Tous les textes d'une réponse de l'API, à tout niveau : ce qu'un écran peut en afficher."""
    if isinstance(valeur, str):
        return [valeur]
    if isinstance(valeur, dict):
        return [t for v in valeur.values() for t in _textes(v)]
    if isinstance(valeur, list):
        return [t for v in valeur for t in _textes(v)]
    return []


def _libelles(reponse) -> list[str]:
    """Les textes d'une réponse comme l'écran les affiche : les espaces insécables lues comme des espaces, sans la
    flèche qu'un bouton « aller plus loin » porte au bout."""
    return [
        " ".join(t.replace("\u00a0", " ").replace("\u202f", " ").split()).removesuffix(FLECHE).rstrip()
        for t in _textes(reponse)
    ]


def _regler_plafond_meshy(atelier, credits: int) -> None:
    """Réglages · Meshy · « Plafond Meshy » : ce nombre de crédits, enregistré, les autres réglages tels quels."""
    reglages = atelier.lire("/reglages")
    reglages["services"]["meshy"][PLAFOND_MESHY] = credits
    atelier.appeler("PUT", "/reglages", 200, json=reglages)


def _au_look_par_ia(atelier, nombre: int) -> tuple[int, list[dict]]:
    """Un projet de `nombre` objets faits par IA : les premiers de la liste proposée qui se fabriquent, ceux d'une autre
    façon passés par IA sur leur ligne avant la validation ; les autres décochés. Sa liste validée, leurs 4 premières
    images sont arrivées au Look, aucune choisie."""
    lot_id = atelier.creer_projet(BESOIN)["id"]
    coches = [o for o in atelier.objets(lot_id)["objets"] if not o["retire"]]
    a_fabriquer = sorted((o for o in coches if o["voie"] in ("ia", "code", "a_creer")), key=lambda o: o["voie"] != "ia")
    attendu(
        len(a_fabriquer) >= nombre,
        f"la liste proposée devrait avoir {nombre} objets à fabriquer : {[(o['nom'], o['voie']) for o in coches]}",
    )
    gardes = a_fabriquer[:nombre]
    for o in coches:
        if o not in gardes:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)
    for o in gardes:
        if o["voie"] != "ia":
            r = atelier.modifier_objet(lot_id, o["id"], voie="ia")
            attendu(r.code == 200, f"« {o['nom']} » devrait passer par IA sur sa ligne : {r!r}")
    r = atelier.valider_objets(lot_id)
    attendu(r.code == 200, f"la liste du projet {lot_id} devrait se valider : {r!r}")
    return lot_id, gardes


@phrase(
    "L-10",
    "Plafond Meshy baissé à 100 crédits, au Look d'un projet de 3 objets faits par IA dont les images ont coûté 36 "
    "crédits, le bouton dit « Lancer la fabrication 3D · 90 crédits · dépasse ton plafond Meshy de 26 » (36 dépensés "
    "depuis le renouvellement, plus 90, moins 100) et ne se clique pas ; envoyé quand même, le lancement est refusé "
    "avec « dépasse ton plafond Meshy de 26 », et rien n'est commandé.",
    statut="validated",
)
def test_un_lancement_qui_depasserait_le_plafond_meshy_le_dit_avant_le_clic(atelier):
    # Un jour loin du renouvellement (le 1er) : tout ce que le scénario dépense compte dans le même mois.
    atelier.nous_sommes_le("2026-12-14 10:00")
    _regler_plafond_meshy(atelier, 100)
    lot_id, objets = _au_look_par_ia(atelier, 3)
    for o in objets:
        _choisir_la_premiere(atelier, lot_id, o)
    avant, solde_avant, commandes_avant = _credits(atelier, lot_id), _solde(atelier), _commandes_3d(atelier)
    attendu(avant == 36, f"les images des 3 objets devraient avoir coûté 36 crédits : le projet en compte {avant}")

    defauts = []
    look = atelier.look(lot_id)
    libelles = _libelles(look)
    if LANCER_90_DEPASSE not in libelles:
        proches = sorted({t for t in libelles if t.startswith(LANCER)})
        defauts.append(f"le Look devrait proposer « {LANCER_90_DEPASSE} » : il propose {proches}")
    if look.get("peut_lancer") is not False:
        defauts.append(
            f"le bouton ne devrait pas se cliquer : le Look le donne cliquable (peut_lancer {look.get('peut_lancer')!r})"
        )

    # Envoyé quand même : un onglet qui affichait « · 90 crédits » envoie ce prix ; un écran d'avant, rien.
    for corps, comment in (({"prix": 90}, "avec le prix affiché, 90 crédits"), (None, "sans prix")):
        r = atelier.appeler("POST", f"/lots/{lot_id}/lancer", json=corps)
        refus = str(r.corps.get("erreur") or "") if isinstance(r.corps, dict) else ""
        if r.code != 409 or DEPASSE_DE_26 not in refus:
            defauts.append(
                f"envoyé quand même, {comment}, le lancement devrait être refusé (409) avec « {DEPASSE_DE_26} » : "
                f"l'app répond {r.code} {r.corps!r}"[:500]
            )
    atelier.travailler()
    commandes = _commandes_3d(atelier) - commandes_avant
    apres, solde_apres = _credits(atelier, lot_id), _solde(atelier)
    partis = [o["nom"] for o in atelier.look(lot_id)["objets"] if o["etape"] != "references"]
    if commandes or apres != avant or solde_apres != solde_avant or partis:
        defauts.append(
            f"rien ne devrait être commandé : Meshy a reçu {commandes} demande(s) d'objet 3D ; le projet compte {avant} "
            f"crédits avant, {apres} après ; Meshy en a {solde_avant} restants avant, {solde_apres} après ; objets "
            f"partis du Look : {partis}"
        )
    attendu(
        not defauts,
        "plafond Meshy à 100 crédits, 36 dépensés, un lancement de 90 crédits : " + " ; ".join(defauts),
    )


@phrase(
    "L-11",
    "Au Look d'un projet de 2 objets faits par IA, sous « Lancer la fabrication 3D · 60 crédits », l'app prévient : "
    "« Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus. » ; elle "
    "ne le dit pas pour un projet fait tout par script, ni quand les relances automatiques sont réglées à 0.",
    statut="validated",
)
def test_le_lancement_previent_de_ce_que_l_app_peut_commander_seule(atelier):
    lot_id, objets = _au_look(atelier, 2)
    for o in objets:
        _choisir_la_premiere(atelier, lot_id, o)
    # Un projet fait tout par script : la première version de son objet choisie au Look.
    lot_script = atelier.creer_projet(BESOIN)["id"]
    scripts = _ne_garder_que(atelier, lot_script, "code")
    attendu(len(scripts) == 1, f"la liste proposée devrait avoir 1 objet fait par script, elle en a {len(scripts)}")
    r = atelier.valider_objets(lot_script)
    attendu(r.code == 200, f"la liste du projet {lot_script} devrait se valider : {r!r}")
    _choisir_la_premiere(atelier, lot_script, scripts[0])

    defauts = []
    bouton = atelier.look(lot_id).get("lancer") or {}
    sous_le_bouton = _libelles(bouton)
    if LANCER_60 not in sous_le_bouton:
        defauts.append(f"le Look devrait proposer « {LANCER_60} » : son bouton de lancement dit {sous_le_bouton}")
    if not any(ENSUITE in t for t in sous_le_bouton):
        defauts.append(f"sous « {LANCER_60} », le Look devrait prévenir « {ENSUITE} » : le bouton porte {bouton!r}")
    if dit := [t for t in _libelles(atelier.look(lot_script)) if ENSUITE_DEBUT in t]:
        defauts.append(f"le Look d'un projet fait tout par script ne devrait prévenir de rien : il dit {dit}")

    # Réglages · Relances automatiques : 0, enregistré.
    reglages = atelier.lire("/reglages")
    reglages["files"]["relances_max"] = 0
    atelier.appeler("PUT", "/reglages", 200, json=reglages)
    if dit := [t for t in _libelles(atelier.look(lot_id)) if ENSUITE_DEBUT in t]:
        defauts.append(
            f"les relances automatiques réglées à 0, le Look ne devrait plus prévenir d'un nouvel objet commandé : il "
            f"dit {dit}"
        )
    attendu(not defauts, "ce que l'app peut commander seule après le lancement : " + " ; ".join(defauts))
