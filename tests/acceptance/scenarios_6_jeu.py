"""Jeu : le pack du projet selon le logiciel choisi, ce qu'il contient, sa vérification finale et son téléchargement,
qui rend le projet « Terminé » ; un objet repris de la Bibliothèque y compte comme les autres."""

import hashlib
import io
import json
import re
import struct
import zipfile
from datetime import datetime
from urllib.parse import parse_qs, unquote, urlsplit

from PIL import Image

from tests.acceptance.acceptance_banc import attendu, ko, phrase

THEME = "Jeu"

# Claude simulé répond à ce besoin par 6 objets : 1 par script (une amphore), 2 « à créer », 2 par IA,
# 1 hors périmètre décoché. Le projet type en fait 3 par IA, l'amphore d'abord, en garde 2 et jette le 3e.
BESOIN = "Des contenants et un peu de décor pour un port romain."
NOM = "Port de pêche"
ZIP = "port-de-peche.zip"
DOSSIER = "port-de-peche/"  # tout le .zip est rangé sous ce dossier
LISEZ_MOI = "LISEZ-MOI.txt"
TELECHARGER = "Télécharger le pack (.zip)"
# « Pour quel logiciel ? » : le code de chaque choix dans l'API et son libellé à l'écran, dans l'ordre.
LOGICIELS = [
    ("aucun", "Je ne sais pas encore"),
    ("godot", "Godot"),
    ("unity", "Unity"),
    ("unreal", "Unreal"),
]
AMPHORE = "ROM_PROP_Amphore_A"  # le nom de l'amphore finie, l'objet que les phrases citent
AU_SOL = "Tous posés au sol, point d'ancrage au pied"
PACK_PRET = f"Pack prêt · {NOM}"
DEJA = "Déjà dans ta bibliothèque"
BLENDER_INTROUVABLE = "Blender est introuvable : règle-le dans Réglages"
SCRIPT_UNITY = "Editor/AtelierCollisions.cs"
EN_TETE_FBX = b"Kaydara FBX Binary"
# Les milliers d'un nombre (2 400) se séparent par une espace : normale, ou l'une de ces insécables.
ESPACES = ("\u00a0", "\u202f")
MOIS = (
    "janv.",
    "févr.",
    "mars",
    "avr.",
    "mai",
    "juin",
    "juil.",
    "août",
    "sept.",
    "oct.",
    "nov.",
    "déc.",
)


# --- le projet et ses écrans ---------------------------------------------------------------------------------


def _etape(atelier, lot_id: int, libelle: str) -> None:
    projet = atelier.projet(lot_id)
    attendu(
        projet["libelle_etape"] == libelle,
        f"le projet {lot_id} devrait être à « {libelle} », il est à « {projet['libelle_etape']} »",
    )


def _decider(atelier, lot_id: int, objet: dict, decision: str, **corps) -> None:
    r = atelier.decider(lot_id, objet["id"], decision, **corps)
    attendu(r.code == 200, f"« {decision} » sur « {objet['nom']} » devrait être accepté : {r!r}")


def _renommer(atelier, lot_id: int) -> None:
    """Le projet prend le nom « Port de pêche » (le crayon de son en-tête)."""
    r = atelier.appeler("PATCH", f"/lots/{lot_id}", json={"nom": NOM})
    attendu(
        r.code == 200 and isinstance(r.corps, dict) and r.corps.get("nom") == NOM,
        f"le projet {lot_id} devrait s'appeler « {NOM} » : {r!r}",
    )


def _nom_fini(atelier, lot_id: int, objet: dict) -> str:
    """Le nom de l'objet fini (<THEME>_<CATEGORIE>_<Nom>_<Variante>, « ROM_PROP_Amphore_A »), tel que l'écran
    Fabrication le montre : ses fichiers portent ce nom."""
    ligne = next((o for o in atelier.fabrication(lot_id)["objets"] if o["id"] == objet["id"]), None)
    attendu(
        ligne is not None and ligne.get("asset_id"),
        f"l'écran Fabrication devrait donner le nom de « {objet['nom']} » fini : {ligne!r}",
    )
    return ligne["asset_id"]


def _dans(liste: dict, lot_id: int) -> dict | None:
    """La ligne du projet dans une liste de Projets, ou None."""
    return next((x for x in liste["lots"] if x["id"] == lot_id), None)


def _recuperer(atelier, lot_id: int) -> None:
    """« Récupérer pour mon jeu → » de l'Essai, puis le travail de fond (le pack se prépare)."""
    r = atelier.appeler("POST", f"/lots/{lot_id}/essai/accepter")
    attendu(r.code == 200, f"« Récupérer pour mon jeu » devrait être accepté : {r!r}")
    atelier.travailler()


def _au_jeu(atelier, flottant: bool = False) -> tuple[int, list[dict], dict]:
    """Le projet type, arrivé au Jeu : « Port de pêche », 3 objets faits par IA, 2 gardés et 1 jeté, l'essai accepté
    et le travail de fond fini. Chaque objet porte le nom de ses fichiers finis (« fini »).

    `flottant` : Blender finit le premier objet 3 cm au-dessus du sol ; c'est le premier des gardés."""
    if flottant:
        atelier.programmer("blender", "finir", pied=0.03)
    lot_id, objets = atelier.projet_a_valider(BESOIN, 3)
    _renommer(atelier, lot_id)
    for o in objets:
        attendu(
            o["etat"] == "a_valider",
            f"« {o['nom']} » devrait arriver à la Validation, il est « {o['etat']} »",
        )
        o["fini"] = _nom_fini(atelier, lot_id, o)
    if flottant:
        flotte = "Flotte à 3,0 cm au-dessus du sol"
        en_l_air = [
            o
            for o in objets
            if any(r["texte"] == flotte for r in (o["verdict"] or {}).get("raisons") or [])
        ]
        attendu(
            len(en_l_air) == 1,
            f"la Validation devrait voir un objet flotter (« {flotte} ») : "
            f"{[(o['nom'], (o['verdict'] or {}).get('raisons')) for o in objets]}",
        )
        objets = en_l_air + [o for o in objets if o is not en_l_air[0]]
    gardes, jete = objets[:2], objets[2]
    # L'exemple des phrases : l'amphore est toujours gardée (la première de la liste, ou la seconde gardée derrière
    # celle qui flotte).
    attendu(
        AMPHORE in [o["fini"] for o in gardes],
        f"le projet type devrait garder l'amphore « {AMPHORE} », l'exemple des phrases : il garde "
        f"{[o['fini'] for o in gardes]}",
    )
    for o in gardes:
        _decider(atelier, lot_id, o, "garder")
    _decider(atelier, lot_id, jete, "jeter", motif="hors_style")
    _etape(atelier, lot_id, "Étape 5 sur 6 · Essai")
    _recuperer(atelier, lot_id)
    _etape(atelier, lot_id, "Étape 6 sur 6 · Jeu")
    return lot_id, gardes, jete


def _jeu(atelier, lot_id: int) -> dict:
    """L'écran Jeu du projet, tel que l'interface le lit."""
    r = atelier.appeler("GET", f"/lots/{lot_id}/jeu")
    attendu(
        r.code == 200 and isinstance(r.corps, dict),
        f"l'écran Jeu du projet {lot_id} devrait se lire : {r!r}",
    )
    return r.corps


def _libelle(logiciel: str) -> str:
    return dict(LOGICIELS).get(logiciel, logiciel)


def _pack_pret(atelier, lot_id: int, logiciel: str = "aucun") -> dict:
    """L'écran Jeu, le pack du logiciel choisi prêt à télécharger."""
    vue = _jeu(atelier, lot_id)
    pack = vue.get("pack") or {}
    attendu(
        vue.get("logiciel") == logiciel
        and pack.get("etat") == "pret"
        and (pack.get("telecharger") or {}).get("url"),
        f"le pack « {_libelle(logiciel)} » du projet {lot_id} devrait être prêt à télécharger : logiciel "
        f"{vue.get('logiciel')!r}, état {pack.get('etat')!r}, progression {pack.get('progression')!r}, "
        f"erreur {pack.get('erreur')!r}, téléchargement {pack.get('telecharger')!r}",
    )
    return vue


def _choisir(atelier, lot_id: int, logiciel: str):
    """Un choix de « Pour quel logiciel ? »."""
    return atelier.appeler("POST", f"/lots/{lot_id}/jeu/logiciel", json={"logiciel": logiciel})


def _regler_blender(atelier, chemin: str) -> None:
    """Réglages : le chemin de Blender changé et enregistré, les autres réglages tels quels."""
    reglages = atelier.lire("/reglages")
    reglages["outils"]["blender"]["chemin"] = chemin
    atelier.appeler("PUT", "/reglages", 200, json=reglages)
    lu = atelier.lire("/reglages")["outils"]["blender"]["chemin"]
    attendu(lu == chemin, f"Réglages devrait garder le chemin de Blender « {chemin} » : « {lu} »")


def _notifications(atelier, titre: str) -> list[dict]:
    return [n for n in atelier.lire("/notifications")["notifications"] if n["titre"] == titre]


def _sans_insecables(texte: str) -> str:
    for espace in ESPACES:
        texte = texte.replace(espace, " ")
    return texte


def _date_courte(d: datetime) -> str:
    """Une date en français court, comme l'app l'écrit : « 7 déc. », « 1er janv. »."""
    return f"{d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]}"


# --- les fichiers téléchargés --------------------------------------------------------------------------------


def _telecharger(atelier, url: str):
    """Un clic sur un lien de téléchargement de l'écran : la réponse, qui doit être un .zip lisible."""
    r = atelier.client.get(url)
    attendu(
        r.status_code == 200,
        f"le lien {url} devrait donner un .zip : {r.status_code} {r.text[:300]!r}",
    )
    try:
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            abime = z.testzip()
    except zipfile.BadZipFile as e:
        ko(
            f"le lien {url} devrait donner un .zip lisible : {e} (il commence par {r.content[:8]!r})"
        )
        raise AssertionError from e  # pour les vérificateurs de types
    attendu(abime is None, f"le .zip du lien {url} a un fichier abîmé : {abime}")
    return r


def _nom_telecharge(r, url: str) -> str:
    """Le nom sous lequel le navigateur enregistre un téléchargement : celui de l'en-tête Content-Disposition
    (filename*, sinon filename), sinon le dernier segment de l'adresse."""
    disposition = r.headers.get("content-disposition", "")
    m = re.search(r"filename\*\s*=\s*[^']*'[^']*'([^;]+)", disposition, re.IGNORECASE)
    if m:
        return unquote(m.group(1).strip().strip('"'))
    m = re.search(r'filename\s*=\s*"([^"]*)"', disposition, re.IGNORECASE) or re.search(
        r"filename\s*=\s*([^;]+)", disposition, re.IGNORECASE
    )
    if m:
        return m.group(1).strip()
    return unquote(urlsplit(url).path.rsplit("/", 1)[-1])


def _fichiers(contenu: bytes) -> dict[str, bytes]:
    """Les fichiers d'un .zip du pack, par chemin sous « port-de-peche/ », avec leur contenu (un dossier n'est pas
    un fichier)."""
    with zipfile.ZipFile(io.BytesIO(contenu)) as z:
        entrees = z.infolist()
        hors = [i.filename for i in entrees if not i.filename.startswith(DOSSIER)]
        attendu(
            not hors, f"tout le .zip devrait être rangé sous « {DOSSIER} » : {hors} n'y sont pas"
        )
        return {i.filename[len(DOSSIER) :]: z.read(i) for i in entrees if not i.is_dir()}


def _est_une_image(contenu: bytes) -> bool:
    try:
        with Image.open(io.BytesIO(contenu)) as image:
            image.verify()
    except (OSError, SyntaxError, ValueError):
        return False
    return True


def _gltf(contenu: bytes) -> dict:
    """Le bloc JSON d'un GLB : 12 octets d'en-tête (« glTF »), puis la longueur et le genre du premier bloc ; vide
    sinon."""
    if len(contenu) < 20 or contenu[:4] != b"glTF":
        return {}
    longueur, genre = struct.unpack_from("<I4s", contenu, 12)
    if genre != b"JSON":
        return {}
    return json.loads(contenu[20 : 20 + longueur])


def _joints(gltf: dict, racines: list) -> set[int]:
    """Les nœuds joints depuis ces racines : elles, et tous leurs enfants."""
    noeuds = gltf.get("nodes") or []
    vus: set[int] = set()
    a_voir = list(racines)
    while a_voir:
        i = a_voir.pop()
        if isinstance(i, int) and 0 <= i < len(noeuds) and i not in vus:
            vus.add(i)
            a_voir += noeuds[i].get("children") or []
    return vus


def _scenes(gltf: dict) -> list[set[int]]:
    """Pour chaque scène du fichier, les nœuds qu'elle joint."""
    return [_joints(gltf, s.get("nodes") or []) for s in gltf.get("scenes") or []]


def _scene_affichee(gltf: dict) -> int:
    """La scène qu'un logiciel affiche à l'ouverture du fichier : `scene`, sinon la première."""
    return gltf.get("scene", 0)


def _triangles(gltf: dict, noeud: dict) -> int:
    """Les triangles du maillage d'un nœud, comptés dans le fichier (par ses indices, sinon par ses sommets)."""
    maillages, accesseurs = gltf.get("meshes") or [], gltf.get("accessors") or []
    if not isinstance(noeud.get("mesh"), int) or not 0 <= noeud["mesh"] < len(maillages):
        return 0
    n = 0
    for p in maillages[noeud["mesh"]].get("primitives") or []:
        mode = p.get("mode", 4)
        cle = p["indices"] if "indices" in p else (p.get("attributes") or {}).get("POSITION")
        compte = int(accesseurs[cle]["count"]) if isinstance(cle, int) else 0
        n += compte // 3 if mode == 4 else max(0, compte - 2) if mode in (5, 6) else 0
    return n


def _fichier_maitre(fichiers: dict[str, bytes], objet: dict) -> None:
    """Le fichier maître d'un objet (« Je ne sais pas encore ») : un .glb dont la scène affichée ne montre que le
    niveau le plus fin ; ses 2 autres niveaux de détail et sa collision sont dans d'autres scènes du même fichier."""
    fini = objet["fini"]
    nom = f"{fini}.glb"
    attendu(
        nom in fichiers,
        f"le pack devrait contenir « {nom} », le fichier maître de « {objet['nom']} » : "
        f"il contient {sorted(fichiers)}",
    )
    gltf = _gltf(fichiers[nom])
    attendu(gltf, f"« {nom} » devrait être un .glb : il commence par {fichiers[nom][:8]!r}")
    noeuds = gltf.get("nodes") or []
    index = {n.get("name"): i for i, n in enumerate(noeuds)}
    manquants = [
        f"{fini}{s}" for s in ("_LOD0", "_LOD1", "_LOD2", "_COL") if f"{fini}{s}" not in index
    ]
    attendu(
        not manquants,
        f"« {nom} » devrait contenir ses 3 niveaux de détail et sa collision : il lui manque {manquants} "
        f"(nœuds {list(index)})",
    )
    scenes, affichee = _scenes(gltf), _scene_affichee(gltf)
    attendu(
        isinstance(affichee, int) and 0 <= affichee < len(scenes),
        f"« {nom} » devrait avoir une scène affichée à l'ouverture : scene {gltf.get('scene')!r}, "
        f"{len(scenes)} scène(s)",
    )
    lod0 = index[f"{fini}_LOD0"]
    du_lod0 = _joints(gltf, [lod0])
    en_plus = sorted(
        str(noeuds[i].get("name"))
        for i in scenes[affichee]
        if "mesh" in noeuds[i] and i not in du_lod0
    )
    attendu(
        lod0 in scenes[affichee] and not en_plus,
        f"la scène affichée de « {nom} » ne devrait montrer que « {fini}_LOD0 » : elle "
        + (f"montre aussi {en_plus}" if en_plus else f"ne le montre pas (nœuds {list(index)})"),
    )
    for suffixe in ("_LOD1", "_LOD2", "_COL"):
        i = index[f"{fini}{suffixe}"]
        joignent = [k for k, s in enumerate(scenes) if i in s]
        attendu(
            joignent and affichee not in joignent,
            f"« {fini}{suffixe} » devrait être rangé dans une autre scène de « {nom} » que la scène "
            f"affichée ({affichee}) : scènes qui le joignent {joignent}",
        )


def _fbx(fichiers: dict[str, bytes], objet: dict, noms: list[str]) -> None:
    """Le .fbx d'un objet (Unity, Unreal) : un fichier FBX binaire, à la place de son .glb, qui porte ces noms."""
    fini = objet["fini"]
    nom = f"{fini}.fbx"
    attendu(
        nom in fichiers and f"{fini}.glb" not in fichiers,
        f"dans le pack, « {objet['nom']} » devrait être « {nom} » (et non un .glb) : le pack contient "
        f"{sorted(fichiers)}",
    )
    contenu = fichiers[nom]
    attendu(
        contenu.startswith(EN_TETE_FBX),
        f"« {nom} » devrait être un FBX binaire : il commence par {contenu[:20]!r}",
    )
    manquants = [x for x in noms if x.encode("utf-8") not in contenu]
    attendu(not manquants, f"« {nom} » devrait porter {noms} : il lui manque {manquants}")


# --- les phrases ---------------------------------------------------------------------------------------------


@phrase(
    "J-01",
    "À l'étape Jeu, « Ce que contient le pack » liste chaque objet gardé avec son image, son nom de "
    "fichier (« ROM_PROP_Amphore_A.glb ») et son poids, puis « LISEZ-MOI.txt » ; l'objet jeté n'y est "
    "pas.",
    statut="validated",
)
def test_le_pack_liste_les_objets_gardes_puis_le_lisez_moi(atelier):
    lot_id, gardes, jete = _au_jeu(atelier)

    contenu = (_pack_pret(atelier, lot_id)["pack"]).get("contenu") or []
    fichiers = [str(e.get("fichier")) for e in contenu]
    attendus = sorted(f"{o['fini']}.glb" for o in gardes)
    attendu(
        sorted(fichiers[:-1]) == attendus and fichiers[-1:] == [LISEZ_MOI],
        f"« Ce que contient le pack » devrait lister {attendus}, un fichier par objet gardé, puis "
        f"« {LISEZ_MOI} » : il liste {fichiers}",
    )
    for entree in contenu[:-1]:
        fichier, image = entree["fichier"], entree.get("image")
        r = atelier.client.get(image) if image else None
        attendu(
            r is not None and r.status_code == 200 and _est_une_image(r.content),
            f"« {fichier} » devrait avoir son image dans « Ce que contient le pack » : image {image!r}"
            + (f", {r.status_code}, commence par {r.content[:8]!r}" if r is not None else ""),
        )
        poids = entree.get("poids_octets")
        attendu(
            isinstance(poids, int)
            and poids > 0
            and re.search(r"\d", str(entree.get("poids") or "")) is not None,
            f"« {fichier} » devrait avoir son poids, en octets et en texte : poids_octets {poids!r}, "
            f"poids {entree.get('poids')!r}",
        )
    textes = [str(v) for e in contenu for v in e.values() if isinstance(v, str)]
    attendu(
        not any(jete["fini"] in t or jete["nom"] in t for t in textes),
        f"« {jete['nom']} » ({jete['fini']}), jeté, ne devrait pas être dans le pack : {contenu}",
    )


@phrase(
    "J-02",
    "« Télécharger le pack (.zip) » donne « port-de-peche.zip », dont les fichiers, leur nombre, leurs "
    "poids et le poids du .zip sont exactement ceux que l'écran annonce.",
    statut="validated",
)
def test_le_zip_est_exactement_celui_que_l_ecran_annonce(atelier):
    lot_id, _, _ = _au_jeu(atelier)

    pack = _pack_pret(atelier, lot_id)["pack"]
    bouton = pack["telecharger"]
    attendu(
        bouton.get("libelle") == TELECHARGER,
        f"le bouton du pack devrait dire « {TELECHARGER} » : {bouton.get('libelle')!r}",
    )
    attendu(
        pack.get("nom_zip") == ZIP,
        f"l'écran Jeu devrait annoncer « {ZIP} » : {pack.get('nom_zip')!r}",
    )
    r = _telecharger(atelier, bouton["url"])
    nom = _nom_telecharge(r, bouton["url"])
    attendu(
        nom == ZIP, f"« {TELECHARGER} » devrait donner « {ZIP} » : le fichier s'appelle « {nom} »"
    )
    attendu(
        len(r.content) == pack.get("poids_octets"),
        f"le .zip devrait peser ce que l'écran annonce, {pack.get('poids_octets')!r} octets : "
        f"il en pèse {len(r.content)}",
    )
    fichiers = _fichiers(r.content)
    annonces = sorted(
        ((str(e.get("fichier")), e.get("poids_octets")) for e in pack.get("contenu") or []), key=str
    )
    recus = sorted(((nom, len(octets)) for nom, octets in fichiers.items()), key=str)
    attendu(
        recus == annonces,
        f"le .zip devrait contenir exactement les fichiers annoncés, avec leurs poids {annonces} : "
        f"il contient {recus}",
    )
    attendu(
        len(fichiers) == pack.get("nb_fichiers"),
        f"le .zip devrait contenir le nombre de fichiers annoncé, {pack.get('nb_fichiers')!r} : "
        f"il en contient {len(fichiers)}",
    )


@phrase(
    "J-03",
    "« Pour quel logiciel ? » propose « Je ne sais pas encore » (choisi d'office), « Godot », « Unity » "
    "et « Unreal » ; d'office, chaque objet du pack est un fichier maître .glb dont la scène affichée ne "
    "montre que le niveau le plus fin, ses 2 autres niveaux de détail et sa collision rangés dans "
    "d'autres scènes du même fichier.",
    statut="validated",
)
def test_je_ne_sais_pas_encore_donne_un_fichier_maitre_par_objet(atelier):
    lot_id, gardes, _ = _au_jeu(atelier)

    vue = _pack_pret(atelier, lot_id)
    proposes = [(x.get("code"), x.get("libelle")) for x in vue.get("logiciels") or []]
    attendu(
        proposes == LOGICIELS,
        f"« Pour quel logiciel ? » devrait proposer {[x for _, x in LOGICIELS]}, dans cet ordre : "
        f"il propose {proposes}",
    )
    choisis = [x.get("libelle") for x in vue["logiciels"] if x.get("choisi")]
    attendu(
        vue.get("logiciel") == "aucun" and choisis == ["Je ne sais pas encore"],
        f"« Je ne sais pas encore » devrait être choisi d'office : logiciel {vue.get('logiciel')!r}, "
        f"choisi(s) {choisis}",
    )
    fichiers = _fichiers(_telecharger(atelier, vue["pack"]["telecharger"]["url"]).content)
    for o in gardes:
        _fichier_maitre(fichiers, o)


@phrase(
    "J-04",
    "Avec « Godot », chaque objet du pack est un .glb qui ne contient que l'objet au niveau le plus fin "
    "(« ROM_PROP_Amphore_A ») et sa collision « ROM_PROP_Amphore_A_COL-colonly » ; rouvert, l'écran Jeu "
    "garde « Godot » choisi.",
    statut="validated",
)
def test_godot_un_glb_avec_le_niveau_le_plus_fin_et_sa_collision(atelier):
    lot_id, gardes, _ = _au_jeu(atelier)
    _pack_pret(atelier, lot_id)

    r = _choisir(atelier, lot_id, "godot")
    attendu(r.code in (200, 202), f"choisir « Godot » devrait être accepté : {r!r}")
    atelier.travailler()
    vue = _pack_pret(atelier, lot_id, "godot")
    choisis = [x.get("libelle") for x in vue.get("logiciels") or [] if x.get("choisi")]
    attendu(
        choisis == ["Godot"], f"rouvert, l'écran Jeu devrait garder « Godot » choisi : {choisis}"
    )

    fichiers = _fichiers(_telecharger(atelier, vue["pack"]["telecharger"]["url"]).content)
    valides = {o["id"]: o for o in atelier.validation(lot_id)["objets"]}
    for o in gardes:
        fini = o["fini"]
        nom = f"{fini}.glb"
        attendu(
            nom in fichiers,
            f"le pack pour Godot devrait contenir « {nom} » : il contient {sorted(fichiers)}",
        )
        gltf = _gltf(fichiers[nom])
        noeuds = gltf.get("nodes") or []
        noms = sorted(str(n.get("name")) for n in noeuds)
        voulus = sorted([fini, f"{fini}_COL-colonly"])
        attendu(
            noms == voulus
            and all("mesh" in n for n in noeuds)
            and len(gltf.get("meshes") or []) == 2,
            f"« {nom} » pour Godot ne devrait contenir que {voulus}, deux maillages : nœuds {noms}, "
            f"{len(gltf.get('meshes') or [])} maillage(s)",
        )
        scenes, affichee = _scenes(gltf), _scene_affichee(gltf)
        attendu(
            isinstance(affichee, int)
            and 0 <= affichee < len(scenes)
            and len(scenes[affichee]) == len(noeuds),
            f"Godot importe la scène affichée de « {nom} » : « {fini} » et sa collision devraient y "
            f"être (scene {gltf.get('scene')!r}, {len(scenes)} scène(s))",
        )
        tris = int(valides[o["id"]]["faits"]["tris"]["lod0"])
        lus = _triangles(gltf, next(n for n in noeuds if n.get("name") == fini))
        attendu(
            lus == tris,
            f"« {fini} » dans « {nom} » devrait être le niveau le plus fin de « {o['nom']} », "
            f"{tris} triangles : il en a {lus}",
        )


@phrase(
    "J-05",
    "Choisir « Unity » lance la préparation (« Préparation du pack · 0 objet sur 2 ») ; une fois prêt, la "
    "notification « Pack prêt · Port de pêche » arrive, et chaque objet du pack est un .fbx avec ses "
    "niveaux « _LOD0 » à « _LOD2 » et sa collision « _COL », plus le script d'import "
    "« Editor/AtelierCollisions.cs » qui pose la collision.",
    statut="validated",
)
def test_unity_se_prepare_puis_se_notifie_et_donne_des_fbx(atelier):
    lot_id, gardes, _ = _au_jeu(atelier)
    _pack_pret(atelier, lot_id)
    deja = {n["id"] for n in _notifications(atelier, PACK_PRET)}

    r = _choisir(atelier, lot_id, "unity")
    tache = r.corps.get("tache_id") if isinstance(r.corps, dict) else None
    attendu(
        r.code == 202 and isinstance(tache, int),
        f"choisir « Unity » devrait lancer la préparation du pack (202, avec sa tâche) : {r!r}",
    )
    pack = _jeu(atelier, lot_id).get("pack") or {}
    progression = "Préparation du pack · 0 objet sur 2"
    attendu(
        pack.get("etat") == "preparation" and pack.get("progression") == progression,
        f"tant que le pack se prépare, l'écran Jeu devrait dire « {progression} » : état "
        f"{pack.get('etat')!r}, progression {pack.get('progression')!r}",
    )

    atelier.travailler()
    vue = _pack_pret(atelier, lot_id, "unity")
    nouvelles = [n for n in _notifications(atelier, PACK_PRET) if n["id"] not in deja]
    attendu(
        any(n["lien"] == f"/projets/{lot_id}/jeu" for n in nouvelles),
        f"une fois le pack prêt, la notification « {PACK_PRET} » devrait arriver, avec un lien vers "
        f"l'écran Jeu (/projets/{lot_id}/jeu) : {nouvelles}",
    )
    fichiers = _fichiers(_telecharger(atelier, vue["pack"]["telecharger"]["url"]).content)
    for o in gardes:
        fini = o["fini"]
        _fbx(fichiers, o, [f"{fini}_LOD0", f"{fini}_LOD1", f"{fini}_LOD2", f"{fini}_COL"])
    attendu(
        SCRIPT_UNITY in fichiers,
        f"le pack pour Unity devrait contenir le script d'import « {SCRIPT_UNITY} » : {sorted(fichiers)}",
    )
    script = fichiers[SCRIPT_UNITY].decode("utf-8", errors="replace")
    manquants = [x for x in ("AssetPostprocessor", "MeshCollider", "_COL") if x not in script]
    attendu(
        not manquants,
        f"« {SCRIPT_UNITY} » devrait poser la collision à l'import (AssetPostprocessor, MeshCollider "
        f"sur le maillage « _COL ») : il ne parle pas de {manquants}",
    )
    exportes = {
        a.get("id") for a in atelier.appels("blender", "exporter") if a.get("moteur") == "unity"
    }
    oublies = [o["fini"] for o in gardes if o["fini"] not in exportes]
    attendu(
        not oublies,
        f"Blender devrait avoir exporté chaque objet pour Unity (« exporter », moteur « unity ») : "
        f"pas {oublies}",
    )


@phrase(
    "J-06",
    "Avec « Unreal », chaque objet du pack est un .fbx avec un groupe de niveaux (« _LOD0 » à « _LOD2 ») "
    "et sa collision « UCX_ROM_PROP_Amphore_A_00 ».",
    statut="validated",
)
def test_unreal_un_fbx_avec_un_groupe_de_niveaux_et_sa_collision_ucx(atelier):
    lot_id, gardes, _ = _au_jeu(atelier)
    _pack_pret(atelier, lot_id)

    r = _choisir(atelier, lot_id, "unreal")
    attendu(r.code in (200, 202), f"choisir « Unreal » devrait être accepté : {r!r}")
    atelier.travailler()
    vue = _pack_pret(atelier, lot_id, "unreal")
    fichiers = _fichiers(_telecharger(atelier, vue["pack"]["telecharger"]["url"]).content)
    for o in gardes:
        fini = o["fini"]
        _fbx(
            fichiers,
            o,
            [f"{fini}_LOD0", f"{fini}_LOD1", f"{fini}_LOD2", "LodGroup", f"UCX_{fini}_00"],
        )
    exportes = {
        a.get("id") for a in atelier.appels("blender", "exporter") if a.get("moteur") == "unreal"
    }
    oublies = [o["fini"] for o in gardes if o["fini"] not in exportes]
    attendu(
        not oublies,
        f"Blender devrait avoir exporté chaque objet pour Unreal (« exporter », moteur « unreal ») : "
        f"pas {oublies}",
    )


@phrase(
    "J-07",
    "Pour des objets posés au sol, à leur taille et dans leur budget, « Vérification finale » coche, "
    "mesurés sur les fichiers du pack, « Noms conformes à la règle du projet », « 1 unité = 1 mètre », "
    "« Tous posés au sol, point d'ancrage au pied », « <n> triangles au total » et « Fichiers valides ».",
    statut="validated",
)
def test_la_verification_finale_coche_ce_qu_elle_a_mesure(atelier):
    lot_id, gardes, _ = _au_jeu(atelier)
    valides = {o["id"]: o for o in atelier.validation(lot_id)["objets"]}
    for o in gardes:
        verdict = valides[o["id"]]["verdict"] or {}
        attendu(
            verdict.get("etat") == "ok",
            f"« {o['nom']} » devrait être posé au sol, à sa taille et dans son budget (verdict ok à la "
            f"Validation) : {[x['texte'] for x in verdict.get('raisons') or []]}",
        )
    total = sum(int(valides[o["id"]]["faits"]["tris"]["lod0"]) for o in gardes)

    pack = _pack_pret(atelier, lot_id)["pack"]
    lignes = pack.get("verification") or []
    voulues = [
        "Noms conformes à la règle du projet",
        "1 unité = 1 mètre",
        AU_SOL,
        f"{total:,} triangles au total".replace(",", " "),
        "Fichiers valides",
    ]
    lues = [_sans_insecables(str(x.get("libelle"))) for x in lignes]
    attendu(
        sorted(lues) == sorted(voulues),
        f"« Vérification finale » devrait avoir ces 5 lignes {voulues} ({total} triangles : la somme "
        f"des niveaux les plus fins des objets du pack) : elle a {lues}",
    )
    pas_cochees = [(x.get("libelle"), x.get("detail")) for x in lignes if x.get("ok") is not True]
    attendu(
        not pas_cochees,
        f"« Vérification finale » devrait tout cocher pour des objets posés au sol, à leur taille et "
        f"dans leur budget : pas cochées {pas_cochees}",
    )
    # « Fichiers valides », mesuré sur les fichiers du pack : glTF-Validator a lu chaque .glb tel que le .zip le
    # donne, octet pour octet (le fichier maître n'est pas le .glb fini de la Fabrication).
    fichiers = _fichiers(_telecharger(atelier, pack["telecharger"]["url"]).content)
    lus = {a.get("empreinte") for a in atelier.appels("gltf_validator", "valider")}
    pas_lus = [
        f"{o['fini']}.glb"
        for o in gardes
        if hashlib.sha256(fichiers.get(f"{o['fini']}.glb", b"")).hexdigest() not in lus
    ]
    attendu(
        not pas_lus,
        f"« Fichiers valides » devrait être mesuré sur les fichiers du pack : glTF-Validator n'a pas lu "
        f"{pas_lus} tels que le .zip les donne (pack : {sorted(fichiers)})",
    )


@phrase(
    "J-08",
    "Un objet gardé qui flotte à 3 cm du sol met « Tous posés au sol, point d'ancrage au pied » en "
    "orange, avec « <nom de fichier> flotte à 3,0 cm au-dessus du sol » et « Revoir cet objet » ; le "
    "pack reste téléchargeable.",
    statut="validated",
)
def test_un_objet_qui_flotte_met_la_pose_au_sol_en_orange(atelier):
    lot_id, gardes, _ = _au_jeu(atelier, flottant=True)
    flottant = gardes[0]

    pack = _pack_pret(atelier, lot_id)["pack"]
    lignes = pack.get("verification") or []
    ligne = next((x for x in lignes if x.get("libelle") == AU_SOL), None)
    attendu(
        ligne is not None,
        f"« Vérification finale » devrait avoir la ligne « {AU_SOL} » : {[x.get('libelle') for x in lignes]}",
    )
    # Le nom de fichier de l'objet dans le pack d'office : « ROM_PROP_Amphore_A.glb » (J-01).
    detail = f"{flottant['fini']}.glb flotte à 3,0 cm au-dessus du sol"
    attendu(
        ligne.get("ok") is False,
        f"« {AU_SOL} » devrait être en orange, pas cochée : « {flottant['nom']} » flotte à 3 cm du sol "
        f"(ok {ligne.get('ok')!r})",
    )
    attendu(
        _sans_insecables(str(ligne.get("detail"))) == detail,
        f"« {AU_SOL} » devrait dire « {detail} » : « {ligne.get('detail')} »",
    )
    action = ligne.get("action") or {}
    lien = urlsplit(str(action.get("lien") or ""))
    attendu(
        action.get("libelle") == "Revoir cet objet"
        and lien.path == f"/projets/{lot_id}/validation"
        and parse_qs(lien.query).get("objet") == [str(flottant["id"])],
        f"« {AU_SOL} » devrait proposer « Revoir cet objet », qui mène à la Validation de "
        f"« {flottant['nom']} » (/projets/{lot_id}/validation?objet={flottant['id']}) : {action!r}",
    )
    _telecharger(atelier, pack["telecharger"]["url"])


@phrase(
    "J-09",
    "Une fois le pack téléchargé, le projet est « Terminé » : il quitte « À toi de jouer », compte dans "
    "le filtre « Terminés », et sa ligne dit « Terminé » et « pack téléchargé le <date du jour> » avec "
    "« Télécharger à nouveau ».",
    statut="validated",
)
def test_le_pack_telecharge_rend_le_projet_termine(atelier):
    lot_id, _, _ = _au_jeu(atelier)
    url = _pack_pret(atelier, lot_id)["pack"]["telecharger"]["url"]
    attendu(
        _dans(atelier.projets("a_toi"), lot_id),
        f"avant le téléchargement, le projet {lot_id} devrait être dans « À toi de jouer » (groupe "
        "a_toi, celui que lit l'accueil)",
    )
    termines = atelier.projets("tous")["compteurs"]["termines"]

    jours = {_date_courte(datetime.now())}
    zip_ = _telecharger(atelier, url).content
    jours.add(_date_courte(datetime.now()))

    _etape(atelier, lot_id, "Terminé")
    attendu(
        not _dans(atelier.projets("a_toi"), lot_id),
        f"le pack téléchargé, le projet {lot_id} devrait quitter « À toi de jouer » (groupe a_toi)",
    )
    compte = atelier.projets("tous")["compteurs"]["termines"]
    attendu(
        compte == termines + 1,
        f"le filtre « Terminés » devrait compter le projet {lot_id} : {termines} avant le "
        f"téléchargement, {compte} après",
    )
    ligne = _dans(atelier.projets("termines"), lot_id)
    attendu(ligne, f"le filtre « Terminés » devrait lister le projet {lot_id}")
    details = sorted(f"pack téléchargé le {j}" for j in jours)
    attendu(
        ligne["statut"] == "Terminé"
        and _sans_insecables(ligne["detail"]) in details
        and ligne["action"] == "Télécharger à nouveau",
        f"la ligne du projet {lot_id} devrait dire « Terminé », « {details[-1]} » et « Télécharger à "
        f"nouveau » : « {ligne['statut']} », « {ligne['detail']} », « {ligne['action']} »",
    )
    r = atelier.client.get(ligne["lien"])
    attendu(
        r.status_code == 200 and r.content == zip_,
        f"« Télécharger à nouveau » ({ligne['lien']}) devrait donner le même .zip : {r.status_code}, "
        f"{len(r.content)} octets (le .zip téléchargé en a {len(zip_)})",
    )


@phrase(
    "J-10",
    "Après le téléchargement du pack, revenir sur un objet à la Validation puis le garder de nouveau "
    "ramène le projet à l'Essai : il n'est plus « Terminé ».",
    statut="validated",
)
def test_revenir_sur_un_objet_apres_le_telechargement_ramene_a_l_essai(atelier):
    lot_id, gardes, _ = _au_jeu(atelier)
    _telecharger(atelier, _pack_pret(atelier, lot_id)["pack"]["telecharger"]["url"])
    _etape(atelier, lot_id, "Terminé")
    attendu(
        _dans(atelier.projets("termines"), lot_id),
        f"le pack téléchargé, le projet {lot_id} devrait être dans le filtre « Terminés »",
    )

    # « Revenir dessus » à la Validation, confirmé (l'essai accepté sera à refaire), puis garder de nouveau.
    objet = gardes[0]
    _decider(atelier, lot_id, objet, "annuler", confirme=True)
    _decider(atelier, lot_id, objet, "garder")
    _etape(atelier, lot_id, "Étape 5 sur 6 · Essai")
    attendu(
        not _dans(atelier.projets("termines"), lot_id),
        f"après être revenu sur « {objet['nom']} », le projet {lot_id} ne devrait plus être dans le "
        "filtre « Terminés »",
    )


@phrase(
    "J-11",
    "Si Blender est introuvable pendant la préparation pour « Unreal », aucun .zip n'est donné : l'écran "
    "nomme l'objet, dit « Blender est introuvable : règle-le dans Réglages » et propose « Réessayer », "
    "et le pack « Je ne sais pas encore », déjà prêt, reste téléchargeable ; Blender réglé, "
    "« Réessayer » donne le pack.",
    statut="validated",
)
def test_blender_introuvable_pendant_la_preparation_pour_unreal(atelier):
    lot_id, gardes, _ = _au_jeu(atelier)
    _pack_pret(atelier, lot_id)
    _regler_blender(atelier, str(atelier.dossier / "introuvable" / "blender"))

    r = _choisir(atelier, lot_id, "unreal")
    attendu(
        r.code == 202, f"choisir « Unreal » devrait lancer la préparation du pack (202) : {r!r}"
    )
    atelier.travailler()
    vue = _jeu(atelier, lot_id)
    pack = vue.get("pack") or {}
    attendu(
        vue.get("logiciel") == "unreal" and pack.get("etat") == "echec",
        f"Blender introuvable, la préparation pour « Unreal » devrait échouer : logiciel "
        f"{vue.get('logiciel')!r}, état {pack.get('etat')!r}",
    )
    attendu(
        not pack.get("telecharger"),
        f"aucun .zip ne devrait être donné pour « Unreal » : {pack.get('telecharger')!r}",
    )
    erreur = pack.get("erreur") or {}
    fbx = sorted(f"{o['fini']}.fbx" for o in gardes)
    attendu(
        erreur.get("fichier") in fbx,
        f"l'écran devrait nommer l'objet en échec par son nom de fichier (l'un de {fbx}) : {erreur!r}",
    )
    attendu(
        erreur.get("message") == BLENDER_INTROUVABLE,
        f"l'écran devrait dire « {BLENDER_INTROUVABLE} » : {erreur.get('message')!r}",
    )
    attendu(
        (erreur.get("action") or {}).get("libelle") == "Réessayer",
        f"l'écran devrait proposer « Réessayer » : {erreur.get('action')!r}",
    )
    autres = vue.get("autres_packs") or []
    attendu(
        not any(p.get("logiciel") == "unreal" for p in autres),
        f"aucun pack « Unreal » ne devrait se télécharger : {autres}",
    )
    deja_pret = next(
        (
            p
            for p in autres
            if p.get("logiciel") == "aucun" and p.get("libelle") == "Je ne sais pas encore"
        ),
        None,
    )
    attendu(
        deja_pret is not None and deja_pret.get("url"),
        f"le pack « Je ne sais pas encore », déjà prêt, devrait rester téléchargeable : {autres}",
    )
    fichiers = _fichiers(_telecharger(atelier, deja_pret["url"]).content)
    glb = sorted(f"{o['fini']}.glb" for o in gardes)
    attendu(
        set(glb) <= set(fichiers),
        f"le pack « Je ne sais pas encore » devrait donner {glb} : il contient {sorted(fichiers)}",
    )

    # Blender réglé, « Réessayer ».
    _regler_blender(atelier, "blender")
    r = atelier.appeler("POST", f"/lots/{lot_id}/jeu/preparer")
    attendu(r.code == 202, f"« Réessayer » devrait relancer la préparation du pack (202) : {r!r}")
    atelier.travailler()
    vue = _pack_pret(atelier, lot_id, "unreal")
    fichiers = _fichiers(_telecharger(atelier, vue["pack"]["telecharger"]["url"]).content)
    attendu(
        set(fbx) <= set(fichiers),
        f"Blender réglé, « Réessayer » devrait donner le pack pour Unreal, avec {fbx} : il contient "
        f"{sorted(fichiers)}",
    )


def _amphore_gardee(atelier) -> dict:
    """Un premier projet garde son amphore (faite par IA) : elle entre dans la Bibliothèque."""
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    amphore = objets[0]
    amphore["fini"] = _nom_fini(atelier, lot_id, amphore)
    _decider(atelier, lot_id, amphore, "garder")
    return amphore


def _repris(atelier, lot_id: int, amphore: dict) -> dict:
    """L'objet que la liste du projet reprend de la Bibliothèque : l'amphore gardée, en voie « réutilisé » (règle
    « Déjà dans ta bibliothèque »)."""
    repris = [
        o for o in atelier.objets(lot_id)["objets"] if not o["retire"] and o["voie"] == "reutilise"
    ]
    attendu(
        len(repris) == 1 and repris[0]["reutilise_asset_id"] == amphore["fini"],
        f"la liste du projet {lot_id} devrait reprendre « {amphore['fini']} » de la Bibliothèque "
        f"(voie réutilisé) : {[(o['nom'], o['reutilise_asset_id']) for o in repris]}",
    )
    return {**repris[0], "fini": amphore["fini"]}


@phrase(
    "J-12",
    "Un objet repris de la Bibliothèque est dans la scène de l'Essai et dans le pack de son nouveau "
    "projet, marqué « Déjà dans ta bibliothèque ».",
    statut="validated",
)
def test_un_objet_repris_est_dans_l_essai_et_dans_le_pack(atelier):
    amphore = _amphore_gardee(atelier)
    lot_id, objets = atelier.projet_a_valider(BESOIN, 1)
    _renommer(atelier, lot_id)
    repris = _repris(atelier, lot_id, amphore)
    fabrique = objets[0]
    fabrique["fini"] = _nom_fini(atelier, lot_id, fabrique)
    _decider(atelier, lot_id, fabrique, "garder")
    _etape(atelier, lot_id, "Étape 5 sur 6 · Essai")

    scene = {o["id"]: o for o in atelier.lire(f"/lots/{lot_id}/essai")["objets"]}
    attendu(
        set(scene) == {repris["id"], fabrique["id"]},
        f"la scène de l'Essai devrait montrer « {fabrique['nom']} », fabriqué pour ce projet, et "
        f"« {repris['nom']} », repris de la Bibliothèque : elle montre "
        f"{[o['nom'] for o in scene.values()]}",
    )
    attendu(
        scene[repris["id"]].get("marque") == DEJA,
        f"dans l'Essai, « {repris['nom']} » devrait être marqué « {DEJA} » : "
        f"{scene[repris['id']].get('marque')!r}",
    )
    attendu(
        not scene[fabrique["id"]].get("marque"),
        f"dans l'Essai, « {fabrique['nom']} », fabriqué pour ce projet, ne devrait pas être marqué : "
        f"{scene[fabrique['id']].get('marque')!r}",
    )
    # Son fichier 3D, celui de son objet de la Bibliothèque : ses nœuds portent son nom (« ROM_PROP_Amphore_A… »).
    modele = scene[repris["id"]].get("modele")
    r = atelier.client.get(modele) if modele else None
    noeuds = [str(n.get("name")) for n in _gltf(r.content).get("nodes") or []] if r else []
    attendu(
        r is not None
        and r.status_code == 200
        and any(n == repris["fini"] or n.startswith(f"{repris['fini']}_") for n in noeuds),
        f"l'Essai devrait montrer le fichier 3D de « {repris['nom']} » ({repris['fini']}) : "
        f"modèle {modele!r}, nœuds {noeuds}",
    )

    _recuperer(atelier, lot_id)
    pack = _pack_pret(atelier, lot_id)["pack"]
    contenu = {str(e.get("fichier")): e for e in pack.get("contenu") or []}
    nom = f"{repris['fini']}.glb"
    entree = contenu.get(nom) or {}
    attendu(
        entree.get("deja_bibliotheque") is True and entree.get("marque") == DEJA,
        f"le pack devrait contenir « {nom} », repris de la Bibliothèque, marqué « {DEJA} » : "
        f"{entree or sorted(contenu)}",
    )
    autre = contenu.get(f"{fabrique['fini']}.glb") or {}
    attendu(
        autre and not autre.get("deja_bibliotheque") and not autre.get("marque"),
        f"le pack devrait contenir « {fabrique['fini']}.glb », fabriqué pour ce projet, sans marque : "
        f"{autre or sorted(contenu)}",
    )
    fichiers = _fichiers(_telecharger(atelier, pack["telecharger"]["url"]).content)
    attendu(nom in fichiers, f"le .zip devrait contenir « {nom} » : il contient {sorted(fichiers)}")


@phrase(
    "J-13",
    "Un projet fait seulement d'objets repris de la Bibliothèque passe à l'Essai dès sa liste validée, "
    "puis au Jeu, et finit « Terminé » une fois son pack téléchargé.",
    statut="validated",
)
def test_un_projet_fait_d_objets_repris_va_jusqu_a_termine(atelier):
    amphore = _amphore_gardee(atelier)
    lot_id = atelier.creer_projet(BESOIN)["id"]
    _renommer(atelier, lot_id)
    repris = _repris(atelier, lot_id, amphore)
    for o in atelier.objets(lot_id)["objets"]:
        if not o["retire"] and o["id"] != repris["id"]:
            atelier.modifier_objet(lot_id, o["id"], retenu=False)

    r = atelier.valider_objets(lot_id)
    attendu(
        r.code == 200,
        f"la liste du projet {lot_id}, faite de « {repris['nom']} » repris, devrait se valider : {r!r}",
    )
    _etape(atelier, lot_id, "Étape 5 sur 6 · Essai")
    r = atelier.appeler("POST", f"/lots/{lot_id}/essai/accepter")
    attendu(r.code == 200, f"« Récupérer pour mon jeu » devrait être accepté : {r!r}")
    atelier.travailler()
    _etape(atelier, lot_id, "Étape 6 sur 6 · Jeu")

    pack = _pack_pret(atelier, lot_id)["pack"]
    fichiers = _fichiers(_telecharger(atelier, pack["telecharger"]["url"]).content)
    nom = f"{repris['fini']}.glb"
    attendu(nom in fichiers, f"le .zip devrait contenir « {nom} » : il contient {sorted(fichiers)}")
    _etape(atelier, lot_id, "Terminé")
    ligne = _dans(atelier.projets("termines"), lot_id)
    attendu(
        ligne is not None and ligne["statut"] == "Terminé",
        f"le pack téléchargé, le projet {lot_id} devrait être « Terminé » dans le filtre « Terminés » : "
        f"{ligne!r}",
    )


# --- la vérification mesure les fichiers de chaque pack (J-14, J-15) -----------------------------------------

UNITE = "1 unité = 1 mètre"


def _ligne(pack: dict, libelle: str) -> dict:
    """La ligne de « Vérification finale » qui porte ce libellé."""
    lignes = pack.get("verification") or []
    ligne = next((x for x in lignes if x.get("libelle") == libelle), None)
    attendu(
        ligne is not None,
        f"« Vérification finale » devrait avoir la ligne « {libelle} » : "
        f"{[x.get('libelle') for x in lignes]}",
    )
    return ligne


def _cochee_d_office(atelier, lot_id: int, libelle: str, quand: str) -> None:
    """Le pack « Je ne sais pas encore » (ses .glb tirés de l'objet fini) coche cette ligne : les objets finis, eux,
    sont posés au sol et à leur taille."""
    ligne = _ligne(_pack_pret(atelier, lot_id)["pack"], libelle)
    attendu(
        ligne.get("ok") is True,
        f"{quand}, le pack « Je ne sais pas encore » devrait cocher « {libelle} » : ses fichiers sont ceux des "
        f"objets finis, posés au sol et à leur taille (ok {ligne.get('ok')!r}, detail {ligne.get('detail')!r})",
    )


def _exporte_en_premier(atelier, moteur: str, reglage: str) -> None:
    """La réponse programmée à « exporter » touche le premier objet exporté : ce doit être l'amphore, la première
    de la liste du projet."""
    ids = [a.get("id") for a in atelier.appels("blender", "exporter") if a.get("moteur") == moteur]
    attendu(
        ids[:1] == [AMPHORE],
        f"Blender devrait exporter l'amphore « {AMPHORE} » en premier pour {_libelle(moteur)}, celle que "
        f"touche la réponse programmée ({reglage}) : il a exporté {ids}",
    )


def _ne_nomme_que_l_amphore(ligne: dict, gardes: list[dict]) -> None:
    """Seul le .fbx de l'amphore est sorti de travers : la ligne ne nomme pas le fichier de l'autre objet gardé."""
    autres = [f"{o['fini']}.fbx" for o in gardes if o["fini"] != AMPHORE]
    nommes = [f for f in autres if f in str(ligne.get("detail"))]
    attendu(
        not nommes,
        f"« {ligne.get('libelle')} » ne devrait nommer que « {AMPHORE}.fbx », le seul .fbx sorti de travers : "
        f"elle nomme aussi {nommes} (« {ligne.get('detail')} »)",
    )


@phrase(
    "J-14",
    "Pour « Unity », la « Vérification finale » mesure les .fbx du pack eux-mêmes : un .fbx sorti 3 cm "
    "au-dessus du sol met « Tous posés au sol, point d'ancrage au pied » en orange, avec "
    "« ROM_PROP_Amphore_A.fbx flotte à 3,0 cm au-dessus du sol ».",
    statut="validated",
)
def test_unity_la_verification_mesure_les_fbx_du_pack(atelier):
    lot_id, gardes, _ = _au_jeu(atelier)
    _cochee_d_office(atelier, lot_id, AU_SOL, "Avant le choix de « Unity »")

    # Blender sort le .fbx de l'amphore 3 cm au-dessus du sol ; l'objet fini, lui, reste posé au sol.
    atelier.programmer("blender", "exporter", pied=0.03)
    r = _choisir(atelier, lot_id, "unity")
    attendu(r.code == 202, f"choisir « Unity » devrait lancer la préparation du pack (202) : {r!r}")
    atelier.travailler()
    _exporte_en_premier(atelier, "unity", "pied=0.03")
    pack = _pack_pret(atelier, lot_id, "unity")["pack"]
    ligne = _ligne(pack, AU_SOL)
    detail = f"{AMPHORE}.fbx flotte à 3,0 cm au-dessus du sol"
    attendu(
        ligne.get("ok") is False,
        f"pour Unity, « {AU_SOL} » devrait être en orange : le .fbx « {AMPHORE}.fbx » est sorti 3 cm "
        f"au-dessus du sol (ok {ligne.get('ok')!r}, detail {ligne.get('detail')!r})",
    )
    attendu(
        detail in _sans_insecables(str(ligne.get("detail"))),
        f"pour Unity, « {AU_SOL} » devrait dire « {detail} » : « {ligne.get('detail')} »",
    )
    _ne_nomme_que_l_amphore(ligne, gardes)

    # Revenir à « Je ne sais pas encore » : ce pack mesure ses propres fichiers, posés au sol.
    r = _choisir(atelier, lot_id, "aucun")
    attendu(
        r.code in (200, 202), f"revenir à « Je ne sais pas encore » devrait être accepté : {r!r}"
    )
    atelier.travailler()
    _cochee_d_office(atelier, lot_id, AU_SOL, "Après le pack pour Unity")


@phrase(
    "J-15",
    "Pour « Unreal », un .fbx sorti 100 fois trop grand met « 1 unité = 1 mètre » en orange, en nommant "
    "« ROM_PROP_Amphore_A.fbx » ; le pack reste téléchargeable.",
    statut="validated",
)
def test_unreal_un_fbx_cent_fois_trop_grand_met_l_unite_en_orange(atelier):
    lot_id, gardes, _ = _au_jeu(atelier)
    _cochee_d_office(atelier, lot_id, UNITE, "Avant le choix de « Unreal »")

    # Blender sort le .fbx de l'amphore 100 fois trop grand ; l'objet fini, lui, garde sa taille.
    atelier.programmer("blender", "exporter", echelle=100)
    r = _choisir(atelier, lot_id, "unreal")
    attendu(
        r.code == 202, f"choisir « Unreal » devrait lancer la préparation du pack (202) : {r!r}"
    )
    atelier.travailler()
    _exporte_en_premier(atelier, "unreal", "echelle=100")
    pack = _pack_pret(atelier, lot_id, "unreal")["pack"]
    ligne = _ligne(pack, UNITE)
    attendu(
        ligne.get("ok") is False,
        f"pour Unreal, « {UNITE} » devrait être en orange : le .fbx « {AMPHORE}.fbx » est sorti 100 fois "
        f"trop grand (ok {ligne.get('ok')!r}, detail {ligne.get('detail')!r})",
    )
    attendu(
        f"{AMPHORE}.fbx" in str(ligne.get("detail")),
        f"pour Unreal, « {UNITE} » devrait nommer « {AMPHORE}.fbx » : « {ligne.get('detail')} »",
    )
    _ne_nomme_que_l_amphore(ligne, gardes)
    fichiers = _fichiers(_telecharger(atelier, pack["telecharger"]["url"]).content)
    attendu(
        f"{AMPHORE}.fbx" in fichiers,
        f"le pack pour Unreal devrait rester téléchargeable, avec « {AMPHORE}.fbx » : il contient "
        f"{sorted(fichiers)}",
    )
