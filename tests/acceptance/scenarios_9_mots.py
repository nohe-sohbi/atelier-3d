"""Les mots : de Créer au pack téléchargé, l'app dit les choses avec les mots d'aujourd'hui. Aucun mot retiré
(« lot », « brief », « référence », « revue », « tâche », « essai » pour une fabrication), ni nom de travail ou d'erreur
interne, dans ce qu'elle montre ou envoie ; seul le repli « Détails » d'un objet en échec garde le texte brut de
l'outil."""

import io
import re
import zipfile

from tests.acceptance.acceptance_banc import attendu, phrase

THEME = "Les mots"

# Une demande tapée dans Créer.
DEMANDE = "Des tonneaux, des caisses et une lanterne pour un petit port de pêche"
# Ce que Blender répond quand il n'a pas fini dans son délai : la file retente (une machine occupée, ça passe).
DELAI_DEPASSE = "Blender ne finit pas « finir » (délai dépassé : 900 s)"

# Les mots retirés (PRODUIT.md, « Mots retirés »), cherchés en mot entier, sans tenir compte de la casse : « lot »,
# « brief », « référence », « génération », « revue » ; « tâche », le mot du code, que l'écran ne dit plus depuis le
# 14 déc. 2026 (il dit « travail », « travaux » : PRODUIT.md, « Les mots ») ; et « essai » pour une fabrication
# (« essai n° 2 », « nouvel essai »), que la règle du mot « Essai » réserve à l'étape.
MOTS_RETIRES = re.compile(
    r"\b(?:lots?|briefs?|r[ée]f[ée]rences?|g[ée]n[ée]rations?|revues?|t[aâ]ches?)\b|\bessai n°|\bnouvel essai\b",
    re.IGNORECASE,
)
# Les noms des travaux de l'app, tels que le code les écrit (le type de chaque tâche).
TRAVAUX = re.compile(
    r"\b(?:proposer_liste|planche_style|fabriquer_code|references_images|references_variantes|generer_ia|finir_ia"
    r"|avis_ia|preparer_pack)\b"
)
# Les noms d'erreur : tout nom en « …Error » ou « …Exception » (« RuntimeError », « KeyError », « ConnectError »), et
# ceux des erreurs de l'app (« MeshyEnRetard », « EchecBlender »…).
ERREURS = re.compile(
    r"\b[A-Z][A-Za-z0-9]*(?:Error|Exception)\b|\b(?:ArchivageImpossible|AucuneImageGardee|AvisIllisible"
    r"|AvisImpossible|BlenderAbsent|BlenderIntrouvable|BriefIncomplet|ChangementImpossible|CommandeInconnue"
    r"|CommandeIntrouvable|ConflitCode|CreditsInsuffisants|DecisionImpossible|DelaiDepasse|EchecBlender"
    r"|ErreurPassagere|ErreurRapportee|EssaiImpossible|FTS5Absent|FabricationImpossible|FichierIncomplet"
    r"|GlbIllisible|ImagesIllisibles|LotIntrouvable|ManifesteInvalide|MateriauHorsStyle|MeshyEnRetard"
    r"|NormalisationImpossible|PackImpossible|ParametresInvalides|PlafondAtteint|PrixChange|PropositionInvalide"
    r"|ReferenceImpossible|RefusMeshy|ReponseIllisible|RetraitImpossible|StyleIntrouvable|StyleInvalide"
    r"|StyleUtilise|TacheDefinitive|TacheIntrouvable|TransitionInterdite|ReadTimeout|ConnectTimeout)\b"
)
# Ce qu'un écran ne montre pas tel quel, et que le test ne lit donc pas comme un texte : les identifiants (« id »,
# « …_id »), les codes que l'écran traduit (« type », « cle », « etape », « etat », « code »), les adresses de pages
# (« lien », « vers », « puis », « revoir »), d'appels et de fichiers (« post », « url », toute valeur en « /api/ »),
# et les chemins de fichiers (« chemin », « suggestion »).
CLES_INTERNES = frozenset(
    {"id", "type", "cle", "etape", "etat", "code", "lien", "vers", "puis", "revoir", "post", "url", "chemin", "suggestion"}
)
# Le texte brut de l'outil, replié sous « Détails » sur la carte d'un objet en échec (objets[].essai.erreur de la
# Fabrication) : il reste là pour qui le cherche.
DETAILS = ("essai", "erreur")
MONTRES = 15  # au-delà, le message d'échec compte les textes au lieu de les citer


def _textes_affiches(valeur, chemin: tuple = ()) -> list[tuple[str, str]]:
    """Chaque texte qu'un écran peut afficher, à tout niveau d'une réponse de l'API, avec le chemin de sa clé."""
    if isinstance(valeur, str):
        return [] if valeur.startswith("/api/") else [(".".join(chemin), valeur)]
    if isinstance(valeur, dict):
        return [
            t
            for k, v in valeur.items()
            if k not in CLES_INTERNES and not k.endswith("_id") and (chemin[-1:] + (k,)) != DETAILS
            for t in _textes_affiches(v, chemin + (k,))
        ]
    if isinstance(valeur, list):
        return [t for v in valeur for t in _textes_affiches(v, chemin)]
    return []


def _ce_qui_ne_se_dit_plus(texte: str) -> list[str]:
    """Les mots retirés, noms de travaux et noms d'erreur qu'un texte affiché contient."""
    texte = texte.replace("\u00a0", " ").replace("\u202f", " ")
    return [m.group(0) for rx in (MOTS_RETIRES, TRAVAUX, ERREURS) for m in rx.finditer(texte)]


class _Vu:
    """Ce que l'app montre ou envoie pendant le scénario : chaque réponse de ses écrans, avec l'écran qui la lit."""

    def __init__(self, atelier) -> None:
        self.atelier = atelier
        self.reponses: list[tuple[str, object]] = []

    def lire(self, ecran: str, chemin: str):
        reponse = self.atelier.lire(chemin)
        self.reponses.append((ecran, reponse))
        return reponse

    def appeler(self, ecran: str, methode: str, chemin: str, attendu_code: int, **kwargs):
        """Un geste sur un écran : ce que l'app répond (refus compris) compte aussi."""
        r = self.atelier.appeler(methode, chemin, attendu_code, **kwargs)
        self.reponses.append((ecran, r.corps))
        return r.corps

    def garder(self, ecran: str, valeur) -> None:
        self.reponses.append((ecran, valeur))

    def taches(self, lot_id: int) -> None:
        """La liste des travaux (celle du projet à la Fabrication, celle de Réglages), et le journal de chaque travail
        du projet, que son bouton « Journal » déplie."""
        du_projet = self.lire("la liste des travaux de la Fabrication", f"/lots/{lot_id}/generation")["taches"]
        self.lire("la liste des travaux de Réglages", "/worker/taches")
        for t in du_projet:
            self.lire(f"le journal du travail « {t.get('libelle')} »", f"/taches/{t['id']}/journal")

    def tout(self, lot_id: int, etape: str) -> None:
        """L'en-tête du projet à cette étape, Projets, le menu, la cloche, la liste des travaux."""
        self.lire(f"l'en-tête du projet ({etape})", f"/lots/{lot_id}?etape={etape}")
        for groupe in ("tous", "a_toi"):
            self.lire(f"Projets ({groupe})", f"/lots?groupe={groupe}")
        self.lire("le menu", "/menu")
        self.lire("les notifications", "/notifications")
        self.taches(lot_id)


def _pack(atelier, url: str) -> tuple[str, str]:
    """Le nom du fichier téléchargé et le texte de son « LISEZ-MOI.txt »."""
    r = atelier.client.get(url)
    attendu(r.status_code == 200, f"le pack devrait se télécharger ({url}) : {r.status_code}")
    nom = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', r.headers.get("content-disposition", ""))
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        lisez_moi = next((n for n in z.namelist() if n.endswith("LISEZ-MOI.txt")), None)
        attendu(lisez_moi, f"le pack devrait contenir « LISEZ-MOI.txt » : {z.namelist()}")
        return (nom.group(1) if nom else ""), z.read(lisez_moi).decode("utf-8")


def _refaire(atelier, vu: _Vu, lot_id: int) -> int:
    """« Refaire » sur la carte de chaque objet en échec, tel que l'écran le propose ; renvoie le nombre de clics."""
    clics = 0
    for carte in atelier.fabrication(lot_id)["objets"]:
        refaire = [a for a in carte.get("actions") or [] if str(a.get("texte") or "").startswith("Refaire")]
        if refaire and refaire[0].get("post"):
            chemin = str(refaire[0]["post"]).removeprefix("/api")
            vu.appeler("la carte de l'objet", "POST", chemin, 202, json=refaire[0].get("corps"))
            clics += 1
    return clics


@phrase(
    "M-01",
    "Sur un projet mené de Créer au pack téléchargé, Blender introuvable puis réparé et une finition passée à sa "
    "deuxième tentative compris, rien de ce que l'app montre ou envoie ne dit un mot retiré, ni « essai n° » ou "
    "« nouvel essai » pour une fabrication, ni un nom de travail ou d'erreur interne (« generer_ia », "
    "« RuntimeError ») : seul le repli « Détails » d'un objet en échec garde le texte brut de l'outil.",
    statut="validated",
)
def test_de_creer_au_pack_l_app_ne_dit_que_les_mots_d_aujourd_hui(atelier):
    vu = _Vu(atelier)

    # Créer : la demande et le style ; Claude écrit la liste.
    styles = vu.lire("Créer", "/styles")["styles"]
    style = next((s for s in styles if s.get("etat") == "valide"), None)
    attendu(style is not None, f"Créer devrait proposer un style prêt à l'emploi : {styles}")
    lot_id = vu.appeler("Créer", "POST", "/lots", 201, json={"besoin": DEMANDE, "style_id": style["id"]})["id"]
    vu.appeler("Créer", "POST", f"/lots/{lot_id}/proposition", 202)
    vu.lire("l'étape Objets", f"/lots/{lot_id}/objets")
    vu.tout(lot_id, "brief")
    atelier.travailler()

    # La liste : refusée tant qu'un objet « à créer » est coché ; puis les 2 objets faits par IA, seuls.
    liste = vu.lire("l'étape Objets", f"/lots/{lot_id}/objets")["objets"]
    vu.tout(lot_id, "brief")
    vu.appeler("l'étape Objets", "POST", f"/lots/{lot_id}/valider-brief", 409)
    gardes = [o for o in liste if not o["retire"] and o["voie"] == "ia"][:2]
    attendu(
        len(gardes) == 2,
        f"la liste proposée devrait avoir 2 objets faits par IA : {[(o['nom'], o['voie']) for o in liste]}",
    )
    for o in liste:
        if not o["retire"] and o not in gardes:
            vu.appeler("l'étape Objets", "PATCH", f"/lots/{lot_id}/objets/{o['id']}", 200, json={"retenu": False})
    vu.appeler("l'étape Objets", "POST", f"/lots/{lot_id}/valider-brief", 200)
    atelier.travailler()

    # Le Look : « Lancer » refusé sans look choisi ; puis la première image de chaque objet.
    look = vu.lire("le Look", f"/lots/{lot_id}/references")["objets"]
    vu.tout(lot_id, "references")
    vu.appeler("le Look", "POST", f"/lots/{lot_id}/lancer", 409)
    for o in look:
        attendu(o["propositions"], f"« {o['nom']} » devrait avoir des images au Look")
        choix = {"proposition_id": o["propositions"][0]["id"]}
        vu.appeler("le Look", "PUT", f"/lots/{lot_id}/objets/{o['id']}/reference", 200, json=choix)

    # La Fabrication, Blender introuvable : les objets échouent ; la notification, la carte, les travaux le disent.
    reglages = atelier.lire("/reglages")
    reglages["outils"]["blender"]["chemin"] = str(atelier.dossier / "introuvable" / "blender")
    vu.appeler("le Look", "POST", f"/lots/{lot_id}/lancer", 202)
    vu.appeler("Réglages", "PUT", "/reglages", 200, json=reglages)
    atelier.travailler()
    vu.lire("la Fabrication", f"/lots/{lot_id}/generation")
    vu.tout(lot_id, "generation")

    # Blender réparé dans Réglages ; « Refaire » sur chaque carte. Blender dépasse une fois son délai à la finition :
    # la file retente seule, et l'objet passe à la tentative suivante.
    reglages = atelier.lire("/reglages")
    reglages["outils"]["blender"]["chemin"] = "blender"
    vu.appeler("Réglages", "PUT", "/reglages", 200, json=reglages)
    vu.lire("la Fabrication", f"/lots/{lot_id}/generation")
    atelier.programmer("blender", "finir", erreur=DELAI_DEPASSE)
    attendu(_refaire(atelier, vu, lot_id) == 2, "chaque objet en échec devrait proposer « Refaire » sur sa carte")
    atelier.travailler()
    vu.lire("la Fabrication", f"/lots/{lot_id}/generation")
    vu.tout(lot_id, "generation")

    # La Validation : « Récupérer pour mon jeu » refusé tant qu'un objet attend ; un objet gardé, l'autre jeté.
    objets = vu.lire("la Validation", f"/lots/{lot_id}/validation")["objets"]
    vu.tout(lot_id, "revue")
    attendu(
        [o["etat"] for o in objets] == ["a_valider", "a_valider"],
        f"les 2 objets refaits devraient attendre à la Validation : {[(o['nom'], o['etat']) for o in objets]}",
    )
    vu.appeler("l'Essai", "POST", f"/lots/{lot_id}/essai/accepter", 409)
    garde, jete = (f"/lots/{lot_id}/objets/{o['id']}/decision" for o in objets)
    vu.appeler("la Validation", "POST", garde, 200, json={"decision": "garder"})
    vu.appeler("la Validation", "POST", jete, 200, json={"decision": "jeter", "motif": "proportions"})
    vu.lire("la Validation", f"/lots/{lot_id}/validation")

    # L'Essai, accepté ; le Jeu, le pack téléchargé.
    vu.lire("l'Essai", f"/lots/{lot_id}/essai")
    vu.tout(lot_id, "essai")
    vu.appeler("l'Essai", "POST", f"/lots/{lot_id}/essai/accepter", 200)
    atelier.travailler()
    vu.lire("l'Essai", f"/lots/{lot_id}/essai")
    jeu = vu.lire("le Jeu", f"/lots/{lot_id}/jeu")
    url = ((jeu.get("pack") or {}).get("telecharger") or {}).get("url")
    attendu(url, f"le Jeu devrait proposer le pack à télécharger : {jeu.get('pack')!r}")
    nom_du_fichier, lisez_moi = _pack(atelier, url)
    vu.garder("le fichier téléchargé", nom_du_fichier)
    vu.garder("le « LISEZ-MOI.txt » du pack", lisez_moi)
    vu.lire("le Jeu", f"/lots/{lot_id}/jeu")
    vu.tout(lot_id, "jeu")
    vu.lire("Projets (terminés)", "/lots?groupe=termines")
    vu.lire("la recherche", "/recherche?q=tonneaux")

    # Ce que l'app a montré ou envoyé, texte par texte : chaque texte fautif, là où il s'est lu la première fois.
    dits: dict[str, list[str]] = {}
    for ecran, reponse in vu.reponses:
        for cle, texte in _textes_affiches(reponse):
            if _ce_qui_ne_se_dit_plus(texte):
                dits.setdefault(texte, []).append(f"{ecran}{' · ' + cle if cle else ''}")
    fautifs = [
        f"« {texte[:160]} » ({lieux[0]}{f', et {len(lieux) - 1} fois ailleurs' if len(lieux) > 1 else ''} : "
        f"{', '.join(sorted(set(_ce_qui_ne_se_dit_plus(texte))))})"
        for texte, lieux in dits.items()
    ]
    attendu(
        not fautifs,
        "rien de ce que l'app montre ou envoie ne devrait dire un mot retiré, un nom de travail ou d'erreur interne : "
        f"{len(fautifs)} texte(s) le font : "
        + " ; ".join(fautifs[:MONTRES])
        + (f" ; et {len(fautifs) - MONTRES} autre(s)" if len(fautifs) > MONTRES else ""),
    )
