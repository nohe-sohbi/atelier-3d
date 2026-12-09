"""Essai : les objets gardés vus ensemble, le verdict de l'app sur l'ensemble, et « Récupérer pour mon jeu »."""

import json
import struct

import yaml

from tests.acceptance.acceptance_banc import attendu, ko, phrase
from tests.acceptance.acceptance_doublures import facteur_lineaire

THEME = "Essai"

# Claude simulé répond à ce besoin par 6 objets : 1 par script, 2 « à créer », 2 par IA,
# 1 hors périmètre décoché.
BESOIN = "Des contenants et un peu de décor pour un port romain."

TOUT_VA_BIEN = "Ça tient bien ensemble"
A_REGARDER = "À regarder avant de récupérer"
AUCUN_GARDE = "Aucun objet gardé : rien à essayer ni à récupérer"
A_DECIDER = "Décide d'abord chaque objet à la Validation"
# Les milliers d'un nombre (1 820) se séparent par une espace : normale, ou l'une de ces insécables.
ESPACES = ("\u00a0", "\u202f")

# Le style du banc : la copie de style/rome-stylise-v0, celui d'un projet créé sans en choisir un.
STYLE = "Rome antique stylisée"
STYLE_YAML = ("style", "rome-stylise-v0", "style.yaml")
PIERRE = "#A39F93"  # « pierre » dans la palette du style
# Loin de la palette : sa couleur la plus proche est « fer », à 43,7 d'écart perceptuel (CIELAB).
BLEU = "#3C78C4"


def _etape(atelier, lot_id: int, numero: int, libelle: str) -> None:
    projet = atelier.projet(lot_id)
    attendu(
        projet["etape"] == numero and projet["libelle_etape"] == libelle,
        f"le projet {lot_id} devrait être à « {libelle} », il est à « {projet['libelle_etape']} »",
    )


def _essai(atelier, lot_id: int) -> dict:
    """L'écran Essai du projet, tel que l'interface le lit."""
    r = atelier.appeler("GET", f"/lots/{lot_id}/essai")
    attendu(r.code == 200, f"l'écran Essai du projet {lot_id} devrait se lire : {r!r}")
    return r.corps


def _recuperer(atelier, lot_id: int):
    """« Récupérer pour mon jeu → » de l'écran Essai."""
    return atelier.appeler("POST", f"/lots/{lot_id}/essai/accepter")


def _refus(r) -> str:
    """La raison d'un refus, telle que l'app la renvoie ({"erreur": …})."""
    return str(r.corps.get("erreur") or "") if isinstance(r.corps, dict) else ""


def _decider(atelier, lot_id: int, objet: dict, decision: str, **corps) -> None:
    r = atelier.decider(lot_id, objet["id"], decision, **corps)
    attendu(
        r.code == 200,
        f"« {decision} » sur « {objet['nom']} » devrait être accepté : {r!r}",
    )


def _a_la_validation(atelier, lot_id: int, objet: dict) -> dict:
    o = next(
        (x for x in atelier.validation(lot_id)["objets"] if x["id"] == objet["id"]),
        None,
    )
    attendu(o is not None, f"« {objet['nom']} » devrait être à la Validation")
    return o


def _raison(verdict: dict, debut: str) -> dict | None:
    return next(
        (r for r in verdict.get("raisons") or [] if r["texte"].startswith(debut)), None
    )


def _textes(verdict: dict) -> list[str]:
    return [
        ("✓ " if r["ok"] else "✗ ") + r["texte"] for r in verdict.get("raisons") or []
    ]


def _json_glb(contenu: bytes) -> dict:
    """Le bloc JSON d'un GLB : 12 octets d'en-tête, puis la longueur et le genre du premier bloc ; vide sinon."""
    if len(contenu) < 20:
        return {}
    longueur, genre = struct.unpack_from("<I4s", contenu, 12)
    if genre != b"JSON":
        return {}
    return json.loads(contenu[20 : 20 + longueur])


def _noeuds_glb(contenu: bytes) -> list[str]:
    """Les noms des nœuds d'un GLB, lus dans son bloc JSON."""
    return [str(n.get("name") or "") for n in _json_glb(contenu).get("nodes", [])]


def _couleurs_lod0(contenu: bytes) -> list[list[float]]:
    """Les couleurs de base (facteurs glTF, linéaires) des matériaux du niveau de détail le plus fin d'un GLB (nœuds
    « …_LOD0 »), telles que la scène les affiche ; un matériau sans facteur est blanc.
    """
    gltf = _json_glb(contenu)
    meshes, materiaux = gltf.get("meshes", []), gltf.get("materials", [])
    couleurs = []
    for n in gltf.get("nodes", []):
        if not str(n.get("name") or "").endswith("_LOD0") or "mesh" not in n:
            continue
        for p in meshes[n["mesh"]].get("primitives", []):
            m = materiaux[p["material"]] if "material" in p else {}
            pbr = m.get("pbrMetallicRoughness") or {}
            couleurs.append(
                [float(x) for x in pbr.get("baseColorFactor") or (1, 1, 1, 1)]
            )
    return couleurs


def _sans_insecables(texte: str) -> str:
    for espace in ESPACES:
        texte = texte.replace(espace, " ")
    return texte


def _dit(verdict: dict, texte: str, ok: bool) -> bool:
    """Le verdict donne-t-il cette raison (ok ou défaut) ? Une espace insécable vaut une espace."""
    return any(
        r["ok"] is ok and _sans_insecables(r["texte"]) == texte
        for r in verdict.get("raisons") or []
    )


def _regler_style(atelier, **tolerances) -> None:
    """Change des tolérances dans le style du banc (la copie de style/ du scénario), comme on les change dans son
    fichier, avant de créer le projet : l'app le relit à chaque usage."""
    chemin = atelier.dossier.joinpath(*STYLE_YAML)
    attendu(chemin.is_file(), f"le style du banc devrait être copié dans {chemin}")
    brut = yaml.safe_load(chemin.read_text(encoding="utf-8"))
    attendu(
        brut.get("nom") == STYLE,
        f"le style du banc devrait s'appeler « {STYLE} » : « {brut.get('nom')} »",
    )
    brut.setdefault("tolerances", {}).update(tolerances)
    chemin.write_text(
        yaml.safe_dump(brut, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def _peint(atelier, couleur: str) -> tuple[int, dict]:
    """Un projet d'un objet fait par IA, peint de `couleur` par Blender à la finition (tous ses niveaux de détail),
    arrivé à la Validation puis gardé : le projet est à l'Essai, et sa scène montre l'objet de cette couleur.
    """
    atelier.programmer("blender", "finir", couleur=couleur)
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    if objet["etat"] != "a_valider":
        ligne = next(
            o for o in atelier.fabrication(lot_id)["objets"] if o["id"] == objet["id"]
        )
        ko(
            f"« {objet['nom']} », peint {couleur}, devrait arriver à la Validation : il est "
            f"« {objet['etat']} », la Fabrication dit « {ligne['statut']} »"
        )
    _decider(atelier, lot_id, objet, "garder")
    _etape(atelier, lot_id, 5, "Étape 5 sur 6 · Essai")

    vue = _essai(atelier, lot_id)
    modele = next((o["modele"] for o in vue["objets"] if o["id"] == objet["id"]), None)
    attendu(
        modele,
        f"l'Essai devrait montrer le fichier 3D de « {objet['nom']} » : {vue['objets']}",
    )
    r = atelier.client.get(modele)
    attendu(
        r.status_code == 200,
        f"le fichier 3D de « {objet['nom']} » ({modele}) devrait se télécharger : {r.status_code}",
    )
    # Le facteur glTF est linéaire, écrit sur 8 bits : à 1/255 près de celui de la couleur voulue.
    voulu = facteur_lineaire(couleur)
    couleurs = _couleurs_lod0(r.content)
    attendu(
        couleurs
        and all(
            all(abs(a - b) <= 1 / 255 for a, b in zip(c, voulu, strict=True))
            for c in couleurs
        ),
        f"le niveau le plus fin de « {objet['nom']} » devrait être peint {couleur} (facteur linéaire "
        f"{[round(x, 4) for x in voulu]}) : facteurs {couleurs}",
    )
    return lot_id, objet


def _flottant(atelier) -> tuple[int, dict]:
    """Un projet d'un objet fait par IA, fini à 3 cm au-dessus du sol par Blender, arrivé à la Validation (qui
    le voit flotter), puis gardé : le projet est à l'Essai."""
    atelier.programmer("blender", "finir", pied=0.03)
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    if objet["etat"] != "a_valider":
        ligne = next(
            o for o in atelier.fabrication(lot_id)["objets"] if o["id"] == objet["id"]
        )
        ko(
            f"« {objet['nom']} », fini à 3 cm du sol, devrait arriver à la Validation : il est "
            f"« {objet['etat']} », la Fabrication dit « {ligne['statut']} »"
        )
    flotte = "Flotte à 3,0 cm au-dessus du sol"
    attendu(
        any(r["texte"] == flotte for r in (objet["verdict"] or {}).get("raisons", [])),
        f"la Validation devrait voir « {objet['nom']} » flotter (« {flotte} ») : "
        f"{_textes(objet['verdict'] or {})}",
    )
    _decider(atelier, lot_id, objet, "garder")
    _etape(atelier, lot_id, 5, "Étape 5 sur 6 · Essai")
    return lot_id, objet


@phrase(
    "E-01",
    "Quand chaque objet fabriqué est gardé ou jeté, l'Essai montre les objets gardés, et pas les "
    "jetés, chacun avec son fichier 3D.",
    statut="validated",
)
def test_l_essai_montre_les_objets_gardes_et_pas_les_jetes(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 2)
    garde, jete = objets[0], objets[1]
    _decider(atelier, lot_id, garde, "garder")
    _decider(atelier, lot_id, jete, "jeter", motif="hors_style")
    modele_valide = _a_la_validation(atelier, lot_id, garde)["modele"]

    vue = _essai(atelier, lot_id)
    montres = [(o["id"], o["nom"]) for o in vue["objets"]]
    attendu(
        (jete["id"], jete["nom"]) not in montres,
        f"l'Essai ne devrait pas montrer « {jete['nom']} », jeté : il montre {montres}",
    )
    attendu(
        montres == [(garde["id"], garde["nom"])],
        f"l'Essai devrait montrer « {garde['nom']} », seul gardé, et rien d'autre : il montre {montres}",
    )
    modele = vue["objets"][0]["modele"]
    attendu(
        modele and modele == modele_valide,
        f"l'Essai devrait montrer le fichier 3D de « {garde['nom']} » que montre la Validation "
        f"({modele_valide!r}) : il donne {modele!r}",
    )
    r = atelier.client.get(modele)
    attendu(
        r.status_code == 200 and r.content[:4] == b"glTF",
        f"le fichier 3D de « {garde['nom']} » ({modele}) devrait se télécharger en GLB : "
        f"{r.status_code}, commence par {r.content[:4]!r}",
    )
    noeuds = _noeuds_glb(r.content)
    attendu(
        any(n.endswith("_LOD0") for n in noeuds),
        f"le fichier 3D de « {garde['nom']} » devrait contenir son niveau de détail le plus fin "
        f"(un nœud « …_LOD0 ») : nœuds {noeuds}",
    )


@phrase(
    "E-02",
    "Des objets gardés posés au sol, à leur taille et dans leur budget donnent le verdict "
    "« Ça tient bien ensemble », avec « Proportions réalistes » et le personnage de 1,75 m, "
    "« Rien ne flotte et rien ne se chevauche » et « Assez léger ».",
    statut="validated",
)
def test_des_objets_gardes_au_sol_tiennent_bien_ensemble(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 2)
    hauteurs: list[tuple[str, str]] = []
    triangles = 0
    for objet in objets:
        o = _a_la_validation(atelier, lot_id, objet)
        attendu(
            (o["verdict"] or {}).get("etat") == "ok",
            f"« {o['nom']} » devrait arriver à la Validation posé au sol, à sa taille et dans son "
            f"budget (verdict ok) : {_textes(o['verdict'] or {})}",
        )
        taille = _raison(o["verdict"], "Taille : ")
        attendu(taille, f"la Validation devrait donner la taille de « {o['nom']} »")
        # « Taille : l × p × h m » : la hauteur est la dernière valeur.
        hauteurs.append((o["nom"], taille["texte"].removesuffix(" m").split(" × ")[-1]))
        triangles += int(o["faits"]["tris"]["lod0"])
        _decider(atelier, lot_id, o, "garder")

    vue = _essai(atelier, lot_id)
    verdict = vue["verdict"] or {}
    attendu(
        verdict.get("etat") == "ok" and verdict.get("titre") == TOUT_VA_BIEN,
        f"le verdict de l'Essai devrait être « {TOUT_VA_BIEN} » (ok) : « {verdict.get('titre')} » "
        f"({verdict.get('etat')!r}), raisons {_textes(verdict)}",
    )
    attendu(
        vue.get("personnage_m") == 1.75,
        f"l'Essai devrait montrer un personnage de 1,75 m : {vue.get('personnage_m')!r}",
    )
    defauts = [r["texte"] for r in verdict.get("raisons") or [] if not r["ok"]]
    attendu(
        not defauts,
        f"le verdict de l'Essai ne devrait relever aucun défaut : {defauts}",
    )

    proportions = _raison(verdict, "Proportions réalistes : ")
    attendu(
        proportions and proportions["ok"],
        f"le verdict devrait dire « Proportions réalistes : … » (ok) : {_textes(verdict)}",
    )
    texte = proportions["texte"]
    attendu(
        texte.endswith(", personnage 1,75 m"),
        f"« Proportions réalistes » devrait finir par le personnage de 1,75 m : « {texte} »",
    )
    for nom, hauteur in hauteurs:
        morceau = f"{nom.lower()} {hauteur} m"
        attendu(
            morceau in texte,
            f"« Proportions réalistes » devrait donner « {morceau} », la hauteur que la Validation "
            f"mesure pour « {nom} » : « {texte} »",
        )

    pose = "Rien ne flotte et rien ne se chevauche"
    attendu(
        any(r["texte"] == pose and r["ok"] for r in verdict.get("raisons") or []),
        f"le verdict devrait dire « {pose} » (ok) : {_textes(verdict)}",
    )

    leger = _raison(verdict, "Assez léger")
    nombre = len(hauteurs)
    milliers = f"{triangles:,}".replace(",", " ")
    attendu_texte = (
        f"Assez léger : {milliers} triangles pour {nombre} {'objets' if nombre > 1 else 'objet'}, "
        "chacun dans son budget"
    )
    lu = leger["texte"] if leger else ""
    for espace in ESPACES:
        lu = lu.replace(espace, " ")
    attendu(
        leger and leger["ok"] and lu == attendu_texte,
        f"le verdict devrait dire « {attendu_texte} » (ok), la somme des triangles des objets "
        f"gardés à la Validation : {_textes(verdict)}",
    )


@phrase(
    "E-03",
    "Un objet gardé qui flotte à 3 cm du sol fait dire au verdict « À regarder avant de "
    "récupérer », avec la raison « <nom> flotte à 3,0 cm au-dessus du sol ».",
    statut="validated",
)
def test_un_objet_garde_qui_flotte_est_a_regarder(atelier):
    lot_id, objet = _flottant(atelier)

    verdict = _essai(atelier, lot_id)["verdict"] or {}
    attendu(
        verdict.get("etat") == "attention" and verdict.get("titre") == A_REGARDER,
        f"le verdict de l'Essai devrait être « {A_REGARDER} » (attention) : "
        f"« {verdict.get('titre')} » ({verdict.get('etat')!r}), raisons {_textes(verdict)}",
    )
    flotte = f"{objet['nom']} flotte à 3,0 cm au-dessus du sol"
    attendu(
        any(r["texte"] == flotte and not r["ok"] for r in verdict.get("raisons") or []),
        f"le verdict devrait relever « {flotte} » : {_textes(verdict)}",
    )
    attendu(
        not any(
            r["ok"] and r["texte"].startswith("Rien ne flotte")
            for r in verdict.get("raisons") or []
        ),
        f"le verdict ne devrait pas dire « Rien ne flotte » quand « {objet['nom']} » flotte : "
        f"{_textes(verdict)}",
    )


@phrase(
    "E-04",
    "« Récupérer pour mon jeu » fait passer le projet à l'étape Jeu, même quand le verdict dit "
    "« À regarder avant de récupérer ».",
    statut="validated",
)
def test_recuperer_pour_mon_jeu_passe_au_jeu_meme_a_regarder(atelier):
    lot_id, objet = _flottant(atelier)
    verdict = _essai(atelier, lot_id)["verdict"] or {}
    attendu(
        verdict.get("titre") == A_REGARDER,
        f"le verdict de l'Essai devrait dire « {A_REGARDER} » (« {objet['nom']} » flotte) : "
        f"« {verdict.get('titre')} », raisons {_textes(verdict)}",
    )

    r = _recuperer(atelier, lot_id)
    attendu(
        r.code == 200 and isinstance(r.corps, dict) and r.corps.get("accepte") is True,
        f"« Récupérer pour mon jeu » devrait être accepté malgré le verdict : {r!r}",
    )
    _etape(atelier, lot_id, 6, "Étape 6 sur 6 · Jeu")
    accepte = _essai(atelier, lot_id)["accepte"]
    attendu(accepte is True, f"l'Essai devrait se dire accepté : accepte {accepte!r}")


@phrase(
    "E-05",
    "Après « Récupérer pour mon jeu », revenir sur une décision à la Validation puis la reprendre "
    "ramène le projet à l'Essai, pas au Jeu.",
    statut="validated",
)
def test_revenir_sur_une_decision_apres_l_essai_ramene_a_l_essai(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    objet = objets[0]
    _decider(atelier, lot_id, objet, "garder")
    r = _recuperer(atelier, lot_id)
    attendu(r.code == 200, f"« Récupérer pour mon jeu » devrait être accepté : {r!r}")
    _etape(atelier, lot_id, 6, "Étape 6 sur 6 · Jeu")

    # « Revenir dessus » à la Validation, puis garder de nouveau.
    _decider(atelier, lot_id, objet, "annuler")
    _etape(atelier, lot_id, 4, "Étape 4 sur 6 · Validation")
    _decider(atelier, lot_id, objet, "garder")
    _etape(atelier, lot_id, 5, "Étape 5 sur 6 · Essai")
    accepte = _essai(atelier, lot_id)["accepte"]
    attendu(
        accepte is False,
        f"l'Essai ne devrait plus se dire accepté après être revenu sur « {objet['nom']} » : "
        f"accepte {accepte!r}",
    )


@phrase(
    "E-06",
    "Quand tous les objets sont jetés, l'Essai ne montre aucun objet et refuse « Récupérer pour "
    "mon jeu » avec « Aucun objet gardé : rien à essayer ni à récupérer » ; le projet reste à "
    "l'Essai.",
    statut="validated",
)
def test_tous_jetes_rien_a_essayer_ni_a_recuperer(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 2)
    for objet in objets:
        _decider(atelier, lot_id, objet, "jeter", motif="hors_style")
    _etape(atelier, lot_id, 5, "Étape 5 sur 6 · Essai")

    vue = _essai(atelier, lot_id)
    attendu(
        vue["objets"] == [],
        f"l'Essai ne devrait montrer aucun objet, tous sont jetés : {[o['nom'] for o in vue['objets']]}",
    )
    etat = (vue["verdict"] or {}).get("etat")
    attendu(
        etat == "vide", f"le verdict de l'Essai devrait être vide (« vide ») : {etat!r}"
    )
    attendu(
        vue["refus"] == AUCUN_GARDE and vue["peut_accepter"] is False,
        f"l'Essai devrait refuser « Récupérer pour mon jeu » avec « {AUCUN_GARDE} » : refus "
        f"{vue['refus']!r}, peut_accepter {vue['peut_accepter']!r}",
    )

    r = _recuperer(atelier, lot_id)
    attendu(
        r.code == 409 and _refus(r) == AUCUN_GARDE,
        f"« Récupérer pour mon jeu » devrait être refusé (409) avec « {AUCUN_GARDE} » : {r!r}",
    )
    _etape(atelier, lot_id, 5, "Étape 5 sur 6 · Essai")


@phrase(
    "E-07",
    "Tant qu'un objet fabriqué reste à valider, « Récupérer pour mon jeu » est refusé avec "
    "« Décide d'abord chaque objet à la Validation » et le projet reste à la Validation.",
    statut="validated",
)
def test_un_objet_a_valider_bloque_recuperer_pour_mon_jeu(atelier):
    lot_id, objets = atelier.projet_a_valider(BESOIN, 2)
    _decider(atelier, lot_id, objets[0], "garder")

    r = _recuperer(atelier, lot_id)
    attendu(
        r.code == 409 and A_DECIDER in _refus(r),
        f"« Récupérer pour mon jeu » devrait être refusé (409) avec « {A_DECIDER} », "
        f"« {objets[1]['nom']} » restant à valider : {r!r}",
    )
    _etape(atelier, lot_id, 4, "Étape 4 sur 6 · Validation")


@phrase(
    "E-08",
    "Un objet gardé couleur pierre (#A39F93), une couleur de la palette du style, fait dire au "
    "verdict « Même palette : pierre, tirée du style Rome antique stylisée ».",
    statut="validated",
)
def test_un_objet_garde_couleur_pierre_est_dans_la_meme_palette(atelier):
    lot_id, objet = _peint(atelier, PIERRE)

    verdict = _essai(atelier, lot_id)["verdict"] or {}
    palette = f"Même palette : pierre, tirée du style {STYLE}"
    attendu(
        _dit(verdict, palette, ok=True),
        f"le verdict de l'Essai devrait dire « {palette} » (ok), « {objet['nom']} » étant couleur "
        f"pierre ({PIERRE}) : {_textes(verdict)}",
    )


@phrase(
    "E-09",
    "Un objet gardé peint en bleu (#3C78C4), loin de la palette du style, fait dire au verdict "
    "« À regarder avant de récupérer », avec la raison « <nom> sort de la palette du style : "
    "100 % de sa surface en bleu ».",
    statut="validated",
)
def test_un_objet_garde_bleu_sort_de_la_palette(atelier):
    lot_id, objet = _peint(atelier, BLEU)

    verdict = _essai(atelier, lot_id)["verdict"] or {}
    attendu(
        verdict.get("etat") == "attention" and verdict.get("titre") == A_REGARDER,
        f"le verdict de l'Essai devrait être « {A_REGARDER} » (attention), « {objet['nom']} » étant "
        f"peint en bleu ({BLEU}) : « {verdict.get('titre')} » ({verdict.get('etat')!r}), "
        f"raisons {_textes(verdict)}",
    )
    hors = f"{objet['nom']} sort de la palette du style : 100 % de sa surface en bleu"
    attendu(
        _dit(verdict, hors, ok=False),
        f"le verdict devrait relever « {hors} » : {_textes(verdict)}",
    )
    attendu(
        not any(
            r["ok"] and r["texte"].startswith("Même palette")
            for r in verdict.get("raisons") or []
        ),
        f"le verdict ne devrait pas dire « Même palette » quand « {objet['nom']} » sort de la "
        f"palette : {_textes(verdict)}",
    )


@phrase(
    "E-10",
    "Le même objet bleu, avec un écart de couleur toléré porté à 50 dans le style, fait dire au "
    "verdict « Même palette : fer, tirée du style Rome antique stylisée ».",
    statut="validated",
)
def test_un_ecart_tolere_de_50_garde_le_bleu_dans_la_palette(atelier):
    _regler_style(atelier, palette_delta_e=50)
    lot_id, objet = _peint(atelier, BLEU)
    style = atelier.projet(lot_id).get("style") or {}
    tolerances = atelier.lire(f"/styles/{style.get('id')}").get("tolerances") or {}
    attendu(
        style.get("nom") == STYLE and tolerances.get("palette_delta_e") == 50,
        f"le projet {lot_id} devrait suivre le style « {STYLE} », l'écart de couleur toléré porté à "
        f"50 : style « {style.get('nom')} », palette_delta_e {tolerances.get('palette_delta_e')!r}",
    )

    verdict = _essai(atelier, lot_id)["verdict"] or {}
    palette = f"Même palette : fer, tirée du style {STYLE}"
    attendu(
        _dit(verdict, palette, ok=True),
        f"le verdict de l'Essai devrait dire « {palette} » (ok), le bleu ({BLEU}) de "
        f"« {objet['nom']} » étant à 43,7 du fer, sous l'écart toléré de 50 : {_textes(verdict)}",
    )
    attendu(
        not any(
            not r["ok"] and "sort de la palette" in r["texte"]
            for r in verdict.get("raisons") or []
        ),
        f"le verdict ne devrait pas dire que « {objet['nom']} » sort de la palette, l'écart toléré "
        f"étant de 50 : {_textes(verdict)}",
    )
