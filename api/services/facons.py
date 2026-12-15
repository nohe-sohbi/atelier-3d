"""La façon de fabriquer un objet : par IA (Meshy) ou par script (Blender), dite avec son prix.

- « Par IA · 42 crédits » : les 4 images du Look, puis l'objet 3D, au tarif de l'adaptateur Meshy (jamais en dur).
- « Par script · gratuit » : un script (generators/) sait construire ce type d'objet ; Blender dessine ses versions et
  le construit, sans crédit. « Un script existe pour lui » : un script pour le type de l'objet lui-même ; celui d'une de
  ses pièces ne suffit pas.

L'app ne sait fabriquer que de ces deux façons : un objet « mixte » ou « cc0 » (des données d'avant) doit en prendre
une, par un geste de l'utilisateur, puisque changer de façon change le prix.

Changer de façon (`changer`) : un objet en échec à la Fabrication, ou jeté à la Validation, repart par l'autre façon,
au prix affiché sur son bouton et redit par sa question. Il repasse par le Look (4 images par Meshy, ou 4 versions
dessinées par Blender), puis par la Fabrication ; le projet revient au Look avec lui. Rien n'est effacé : son histoire
(`histoire`) garde chaque fabrication, avec sa façon et ce qu'elle est devenue. Un objet retiré ne change pas de
façon, et rien ne change tant qu'un travail tourne pour l'objet.
"""

from __future__ import annotations

import json
import sqlite3

from api import config as cfgmod
from api import db
from api.adapters import get_meshy
from api.adapters.meshy.base import IMAGES_REFERENCE_PAR_OBJET
from api.services import adresses, echecs, evenements, plafond
from api.services import generateurs_registre as registre
from api.services import lots as lots_svc
from api.services.routage import GENERATEUR_IA, VOIES_PAS_CONSTRUITES

IA, SCRIPT = "ia", "code"
FACONS = (IA, SCRIPT)
NOMS = {IA: "par IA", SCRIPT: "par script"}


# La façon d'un objet se choisit sur sa ligne tant que sa liste n'est pas validée ; ensuite, seulement par `changer`.
PAR_LA_CARTE = (
    "la façon d'un objet lancé ne se change plus sur sa ligne : elle se change depuis sa carte, à la Fabrication, "
    "ou depuis la Validation, au prix affiché"
)


class ChangementImpossible(RuntimeError):
    """Changer de façon est refusé (409). Sans confirmation, le message est la question à poser."""


class PrixChange(RuntimeError):
    """Le prix que portait le bouton cliqué n'est plus celui du geste (409) : rien n'est lancé."""


def verifier_prix(
    affiche: int | None, prix: int, relire: str = "Relis la carte avant de recommencer."
) -> None:
    """Le prix affiché engage le clic. `affiche` : le prix que portait le bouton cliqué, en crédits (`corps.prix` ;
    None quand le clic n'en porte pas : rien n'est vérifié) ; `prix` : ce que le geste coûterait maintenant, calculé
    par la règle qui écrit le bouton. S'ils diffèrent (une carte pas relue, un second onglet), le geste est refusé
    (PrixChange) avant que rien ne parte. `relire` : ce qu'il faut relire, sur l'écran du bouton."""
    if affiche is None or affiche == prix:
        return
    maintenant = (
        f"coûterait maintenant {lots_svc.prix_texte(prix)}" if prix else "serait maintenant gratuit"
    )
    raise PrixChange(
        f"Le prix a changé : ce geste {maintenant}, pas « {lots_svc.prix_texte(affiche)} ». {relire}"
    )


def prix_ia(cfg: dict) -> tuple[int, int]:
    """Ce que coûte un objet fait par IA, au tarif de Meshy : ses 4 images du Look, puis l'objet 3D."""
    meshy = get_meshy(cfg)
    return meshy.credits_image * IMAGES_REFERENCE_PAR_OBJET, meshy.credits_3d


def prix_de(voie: str, cfg: dict) -> int:
    """Ce que coûte un objet qui repart par cette façon, en crédits : rien par script ; par IA, ses 4 images puis
    l'objet 3D. Le bouton l'affiche et le porte (`corps.prix`), et le clic le vérifie (`changer`).
    """
    return sum(prix_ia(cfg)) if voie == IA else 0


def ensuite(cfg: dict, par_objet: bool = False) -> str | None:
    """Ce qui peut suivre un clic qui lance la fabrication d'un objet fait par IA, dit sous le bouton : le prix d'un
    bouton est celui du clic, et si les contrôles ratent ensuite, l'app commande seule un nouvel objet. Ses nombres
    viennent du tarif de Meshy et du réglage des relances automatiques ; None quand elles sont réglées à 0 (l'app ne
    commande alors rien seule). `par_objet` : le geste fait repartir plusieurs objets, et le compte vaut pour chacun.
    """
    relances = cfgmod.relances_max(cfg)
    if not relances:
        return None
    return (
        "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : "
        f"{lots_svc.prix_texte(prix_ia(cfg)[1])}, {relances} fois au plus"
        f"{' par objet' if par_objet else ''}."
    )


def note_des_relances(cfg: dict) -> str:
    """La note de « Relances automatiques » dans Réglages : ce que coûte chaque relance, au tarif de Meshy (« Un objet
    fait par IA qui rate ses contrôles est recommandé à Meshy : 30 crédits chaque fois. »)."""
    return (
        "Un objet fait par IA qui rate ses contrôles est recommandé à Meshy : "
        f"{lots_svc.prix_texte(prix_ia(cfg)[1])} chaque fois."
    )


def texte(voie: str, cfg: dict) -> str | None:
    """« Par IA · 42 crédits », « Par script · gratuit » ; None pour une voie qui n'est pas une façon de fabriquer."""
    if voie == IA:
        return f"Par IA · {lots_svc.prix_texte(prix_de(IA, cfg))}"
    if voie == SCRIPT:
        return "Par script · gratuit"
    return None


def script_pour(o: dict, generateurs: dict | None = None) -> str | None:
    """Le script qui sait construire cet objet : celui de son type à lui, ou None."""
    return registre.trouver_pour_type(str(o.get("type_objet") or o.get("nom") or ""), generateurs)


def generateur_de(o: dict, voie: str, generateurs: dict | None = None) -> str | None:
    """Ce qui fabrique l'objet de cette façon : Meshy par IA, son script par script (None s'il n'en a pas)."""
    return GENERATEUR_IA if voie == IA else script_pour(o, generateurs)


def a_choisir(o: dict) -> bool:
    """L'objet porte une voie que l'app ne sait pas fabriquer (« mixte », « cc0 » : des données d'avant) : il lui
    faut l'une des deux façons."""
    return o["voie"] in VOIES_PAS_CONSTRUITES


def motif_a_choisir(o: dict, generateurs: dict | None = None) -> str:
    """Le motif d'un objet lancé d'une façon que l'app ne sait pas fabriquer : ce qui ne va pas · quoi faire (par son
    script quand il en a un, il est gratuit ; sinon par IA)."""
    comment = NOMS[SCRIPT if script_pour(o, generateurs) else IA]
    return f"L'app ne sait pas fabriquer cet objet ainsi · Refaire {comment}"


def choix(o: dict, cfg: dict, generateurs: dict | None = None) -> list[dict]:
    """Sur la ligne d'un objet « mixte » ou « cc0 » d'une liste pas encore validée : les façons qu'il peut prendre,
    avec leur prix ([{texte, voie}]). Vide pour tout autre objet."""
    if not a_choisir(o) or o["etape"] != "brief":
        return []
    voies = [IA] + ([SCRIPT] if script_pour(o, generateurs) else [])
    return [{"texte": texte(v, cfg), "voie": v} for v in voies]


# --- changer de façon --------------------------------------------------------------------------------------


def _au_travail(conn: sqlite3.Connection, objet_id: int) -> bool:
    """Un travail attend ou tourne pour cet objet (ses images, ses versions, sa fabrication, son avis)."""
    return (
        db.une(
            conn,
            "SELECT 1 FROM taches WHERE objet_id = ? AND etat IN ('en_attente', 'en_cours')",
            (objet_id,),
        )
        is not None
    )


def refus(
    conn: sqlite3.Connection, o: dict, voie: str, generateurs: dict | None = None
) -> str | None:
    """Pourquoi cet objet ne repart pas de cette façon maintenant, ou None s'il le peut."""
    if voie not in FACONS:
        return "une façon de fabriquer : par IA ou par script"
    if o["retire"]:
        return "objet retiré du projet : remets-le d'abord dans le projet"
    if not (o.get("en_echec") or o["etape"] == "rejete"):
        return "seul un objet en échec, ou jeté à la Validation, change de façon ici"
    if o["voie"] == voie:
        return f"cet objet est déjà fait {NOMS[voie]}"
    if _au_travail(conn, o["id"]):
        return "un travail tourne pour cet objet : attends qu'il finisse pour changer de façon"
    if voie == SCRIPT and script_pour(o, generateurs) is None:
        return "aucun script ne sait construire cet objet : il ne se fait pas par script"
    return None


def question(o: dict, voie: str, cfg: dict, essai_a_refaire: bool = False) -> str:
    """Ce que « Refaire par IA » ou « Refaire par script » demande avant d'agir : ce qui va se passer, ce qui se
    paie quand, et ce qui est perdu (l'essai accepté du projet, comme pour « Revenir dessus »). Par IA, elle finit
    par ce que l'app peut commander seule ensuite (`ensuite`) : le prix du bouton est celui du clic.
    """
    n = IMAGES_REFERENCE_PAR_OBJET
    suite = "Le projet revient au Look."
    if essai_a_refaire:
        suite += " L'essai accepté sera à refaire."
    if voie == IA:
        images, objet = prix_ia(cfg)
        apres = ensuite(cfg)
        return (
            f"« {o['nom']} » repart par IA : {n} images maintenant ({lots_svc.prix_texte(images)}), puis l'objet "
            f"({lots_svc.prix_texte(objet)}) quand tu lances sa fabrication. {suite}"
            f"{' ' + apres if apres else ''}"
        )
    return f"« {o['nom']} » repart par script : Blender dessine {n} versions, sans crédit. {suite}"


def actions(
    conn: sqlite3.Connection,
    cfg: dict,
    lot_id: int,
    o: dict,
    generateurs: dict | None = None,
) -> list[dict]:
    """Les boutons qui font repartir l'objet par l'autre façon, chacun avec son prix et sa question : « Refaire par
    script · gratuit » pour un objet fait par IA dont le type a un script, « Refaire par IA · 42 crédits » pour un
    objet fait par script ; les deux pour un objet que l'app ne sait pas fabriquer comme il est. Aucun tant que
    l'objet ne peut pas changer de façon. Chaque bouton porte le prix qu'il affiche (`corps.prix`) : le clic est
    refusé si ce n'est plus le prix du geste."""
    boutons = []
    essai_a_refaire = lots_svc.essai_accepte(conn, lot_id)
    for voie in (SCRIPT, IA):
        if refus(conn, o, voie, generateurs) is not None:
            continue
        prix = prix_de(voie, cfg)
        # « Refaire par IA · 42 crédits » au-delà du plafond Meshy : il le dit et ne se clique pas.
        depasse = plafond.depassement(conn, cfg, prix)
        boutons.append(
            {
                "texte": f"Refaire {NOMS[voie]} · {lots_svc.prix_texte(prix)}{plafond.suffixe(depasse)}",
                "post": f"/api/lots/{lot_id}/objets/{o['id']}/facon",
                "corps": {"voie": voie, "prix": prix},
                "confirmation": question(o, voie, cfg, essai_a_refaire),
                "puis": adresses.projet(lot_id, "references"),
                **({"desactive": True} if depasse else {}),
            }
        )
    return boutons


def changer(
    conn: sqlite3.Connection,
    cfg: dict,
    lot_id: int,
    objet_id: int,
    voie: str,
    confirme: bool = False,
    prix: int | None = None,
) -> int:
    """L'objet repart par l'autre façon : il revient au Look, sans look choisi, et ses 4 propositions se préparent
    (la tâche renvoyée : 4 images par Meshy, payées maintenant, ou 4 versions dessinées par Blender, sans crédit).
    Sa façon est désormais choisie à la main. Refusé (ChangementImpossible) pour un objet retiré, pendant qu'un
    travail tourne pour lui, et sans confirmation (le message est alors la question) ; refusé aussi (PrixChange)
    quand le bouton cliqué affichait un autre prix (`prix`) que celui du geste. L'état est relu, changé et la série
    demandée dans une seule transaction : un double clic ne prépare pas deux séries."""
    # Import local : le Look lit les façons (`facons.script_pour`), pas l'inverse.
    from api.services import references

    # Le fichier du style se lit avant de prendre la main sur la base.
    _, style = references._style_du_lot(conn, lots_svc._ligne(conn, lot_id))
    with db.transaction(conn):
        o = next(
            (x for x in lots_svc.objets_du_lot(conn, lot_id) if x["id"] == objet_id),
            None,
        )
        if o is None:
            raise lots_svc.LotIntrouvable(f"objet {objet_id} introuvable dans le projet {lot_id}")
        motif = refus(conn, o, voie)
        if motif:
            raise ChangementImpossible(motif)
        verifier_prix(prix, prix_de(voie, cfg))
        plafond.verifier(conn, cfg, prix_de(voie, cfg))
        if not confirme:
            raise ChangementImpossible(question(o, voie, cfg, lots_svc.essai_accepte(conn, lot_id)))
        conn.execute(
            "UPDATE objets SET voie = ?, generateur = ?, voie_forcee = 1, raison_voie = ?, reference_id = NULL, "
            "consigne = NULL, etape = 'references' WHERE id = ?",
            (voie, generateur_de(o, voie), "Façon changée à la main", objet_id),
        )
        conn.execute("UPDATE pieces SET etape = 'references' WHERE objet_id = ?", (objet_id,))
        # Il repart : ses échecs d'avant ne sont plus des nouvelles.
        echecs.marquer_lues(conn, objet_id)
        evenements.ecrire(
            conn,
            "facon_changee",
            f"{o['nom']} repart {NOMS[voie]}",
            "Il repasse par le Look, puis par la Fabrication.",
            lien=adresses.projet(lot_id, "references"),
            lot_id=lot_id,
            objet_id=objet_id,
        )
        lots_svc.synchroniser_etat(conn, lot_id)
        o = next(x for x in lots_svc.objets_du_lot(conn, lot_id) if x["id"] == objet_id)
        return references.preparer_dans(conn, cfg, lot_id, o, style)


# --- l'histoire d'un objet ---------------------------------------------------------------------------------


def _facon(essai: dict) -> str:
    """« par Meshy », « par Meshy (simulé) », « par script »."""
    if essai["generateur"] != GENERATEUR_IA:
        return "par script"
    simule = json.loads(essai["source_json"] or "{}").get("simule")
    return "par Meshy (simulé)" if simule else "par Meshy"


def _devenue(essai: dict, o: dict, derniere: bool, motifs_jet: dict) -> str:
    """Ce qu'une fabrication est devenue : jetée ou en échec avec son motif, gardée, à valider, remplacée."""
    jet = json.loads(essai.get("jet_json") or "null")
    if isinstance(jet, dict):
        motif = motifs_jet.get(jet.get("motif"))
        return f"jetée · {motif}" if motif else "jetée"
    if essai["etat"] == "echec":
        # Ce qui ne va pas, sans le geste proposé alors (la carte de l'objet le propose).
        raison = echecs.motif(echecs.lire(essai), o["voie"]).split(" · ")[0]
        return f"en échec · {raison}"
    if not derniere:
        return "remplacée"
    if essai["etat"] != "pret":
        return "en cours"
    return {"revue": "à valider", "garde": "gardée", "rejete": "jetée"}.get(o["etape"], "remplacée")


def histoire(conn: sqlite3.Connection, o: dict) -> list[dict]:
    """Les fabrications de l'objet, de la n° 1 à la dernière : [{numero, facon, devenue}]. Changer de façon n'efface
    rien : la fabrication d'avant reste, la suivante prend le numéro d'après."""
    # Import local : la Validation lit les façons, pas l'inverse.
    from api.services.validation import MOTIFS_JET

    essais = db.toutes(conn, "SELECT * FROM essais WHERE objet_id = ? ORDER BY numero", (o["id"],))
    return [
        {
            "numero": e["numero"],
            "facon": _facon(e),
            "devenue": _devenue(e, o, i == len(essais) - 1, MOTIFS_JET),
        }
        for i, e in enumerate(essais)
    ]
