"""File de tâches (table taches) : création, prise atomique, relances, reprise après coupure.

Utilisée par l'API (routes) et par le worker (worker/queue.py la réexporte).

- Quatre files : gpu, meshy, blender (limites dans la config) et api (limite fixe à 4).
- Une tâche est prise par `UPDATE … WHERE etat='en_attente'` sous BEGIN IMMEDIATE, avec un
  verrou = identifiant du worker, et un horodatage `verrou_le` rafraîchi régulièrement.
- Un échec relance la tâche (backoff exponentiel) tant que tentatives < max_tentatives (4 d'office, `TENTATIVES`,
  sans lien avec les relances automatiques) ; ensuite elle passe `echouee` et une notification est écrite.
- Au démarrage du worker, les tâches `en_cours` au verrou périmé repassent `en_attente`.
- Chaque changement d'état écrit un événement.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta

from api import db
from api.services import adresses, evenements

FILES = ("gpu", "meshy", "blender", "api")
# Le nom de chaque travail, tel que l'écran le dit (la liste des travaux, son journal, la notification d'un échec) :
# jamais le nom que le code lui donne (« generer_ia »). L'écran dit « travail », jamais « tâche ».
LIBELLES = {
    "proposer_liste": "Proposition de la liste par Claude",
    "planche_style": "Planche de style (images Meshy)",
    "fabriquer_code": "Fabrication par script (Blender)",
    "references_images": "Images du look (Meshy)",
    "references_variantes": "Versions du look (Blender)",
    "generer_ia": "Objet 3D par IA (Meshy)",
    "finir_ia": "Finition d'un objet fait par IA (Blender)",
    "avis_ia": "Avis de l'IA (Claude)",
    "preparer_pack": "Préparation du pack",
    "echec": "Travail de test (échoue exprès)",
    "attendre": "Travail de test (attend)",
}
TRAVAIL_INCONNU = "Travail de l'app"
# La raison d'une tâche remise en attente quand le travail de fond s'arrête.
ARRET_DU_TRAVAIL_DE_FOND = "arrêt du travail de fond"
EN_ATTENTE_DE_SON_TOUR = "Ce travail attend son tour."
REPART_DU_DEBUT = "Ce travail était en cours quand l'app s'est arrêtée ; il repart du début."


def libelle(type_: str) -> str:
    """Le nom d'un travail en mots de l'écran."""
    return LIBELLES.get(type_, TRAVAIL_INCONNU)


def titre_au_journal(type_: str, etat: str) -> str:
    """Le titre d'un événement du journal d'un travail, dans la cloche comme dans le journal : le travail, puis ce qui
    lui arrive, au masculin du mot « travail » (« Images du look (Meshy) : impossible », « … : terminé »).
    """
    return f"{libelle(type_)} : {etat}"


# Ce qu'une tentative échouée dit, en français, d'après le nom de l'erreur que la file garde (« DelaiDepasse: … ») :
# jamais ce nom. Le texte brut reste en base (`taches.erreur`), et sur la carte d'un objet en échec, replié sous
# « Détails ».
_DEBUT = re.compile(r"^\s*([A-Za-z_][\w.]*)\s*:\s*(.*)$", re.DOTALL)
# « RuntimeError », « httpx.ConnectError », « DelaiDepasse », « MeshyEnRetard » : le nom d'une erreur, pas un mot.
_NOM_D_ERREUR = re.compile(
    r"(?:\w+\.)*(?:[A-Z]\w*(?:Error|Exception)|[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+)"
)
_ERREUR_DANS_LE_TEXTE = re.compile(
    r"\b[A-Z][A-Za-z0-9]*(?:Error|Exception)\b|\b(?:DelaiDepasse|MeshyEnRetard|EchecBlender|ErreurRapportee"
    r"|ErreurPassagere|TacheDefinitive|FichierIncomplet|CommandeIntrouvable|CommandeInconnue|RefusMeshy"
    r"|CreditsInsuffisants|ReponseIllisible|BlenderIntrouvable|ReadTimeout|ConnectTimeout)\b"
)
_EN_CLAIR = {
    "MeshyEnRetard": "Meshy n'a pas encore livré l'objet",
    "FichierIncomplet": "le fichier reçu de Meshy n'est pas entier",
    "CommandeIntrouvable": "Meshy ne retrouve pas la commande",
    "CommandeInconnue": "Meshy ne retrouve pas la commande",
    "RefusMeshy": "Meshy refuse la demande",
    "CreditsInsuffisants": "Meshy refuse : crédits insuffisants",
    "ReponseIllisible": "la réponse de Claude est illisible",
    "BlenderIntrouvable": "Blender est introuvable",
    "EchecBlender": "Blender s'est arrêté sur une erreur",
    "ErreurRapportee": "Blender s'est arrêté sur une erreur",
    "ConnectError": "le service ne répond pas",
    "ConnectTimeout": "le service ne répond pas",
    "ReadTimeout": "le service a mis trop de temps à répondre",
    "TimeoutException": "le service a mis trop de temps à répondre",
}
ERREUR_INATTENDUE = "une erreur inattendue s'est produite"


def _outil(texte: str) -> str:
    for outil in ("Blender", "Meshy", "Claude"):
        if outil.lower() in texte.lower():
            return outil
    return "Le travail"


def en_clair(erreur: str | None) -> str | None:
    """L'erreur d'une tâche dite en français, sans nom d'erreur interne : « Blender a mis trop de temps ». Un message
    que l'app a écrit elle-même (« Meshy refuse : crédits insuffisants ») passe tel quel."""
    if not erreur:
        return erreur
    texte = str(erreur).strip()
    m = _DEBUT.match(texte)
    if m and _NOM_D_ERREUR.fullmatch(m.group(1)):
        nom, message = m.group(1).rsplit(".", 1)[-1], m.group(2).strip()
    else:
        nom, message = "", texte
    if "délai dépassé" in texte or nom in ("DelaiDepasse", "TimeoutError"):
        return f"{_outil(texte)} a mis trop de temps (délai dépassé)"
    if nom in _EN_CLAIR:
        return _EN_CLAIR[nom]
    if nom and ("blender" in message.lower() or message.startswith("Error")):
        return "Blender s'est arrêté sur une erreur"
    if nom and nom not in ("RuntimeError", "TacheDefinitive", "ErreurPassagere"):
        # Une erreur de Python ou d'une bibliothèque (« KeyError: 'nom' ») : son message ne parle à personne.
        return ERREUR_INATTENDUE
    if _ERREUR_DANS_LE_TEXTE.search(message):
        return ERREUR_INATTENDUE
    return message or ERREUR_INATTENDUE


ETATS = ("en_attente", "en_cours", "terminee", "echouee", "annulee")
ETATS_FINAUX = ("terminee", "echouee", "annulee")
# Le nombre de tentatives d'un travail : la première, puis 3 nouvelles pour ce qui est passager (le réseau, un
# téléchargement coupé, Blender qui plante). Fixe : il ne dépend d'aucun réglage, pas même des relances automatiques,
# qui recommandent un objet à Meshy ; le pack et l'avis de l'IA n'ont qu'une tentative, que leur travail demande.
TENTATIVES = 4
BACKOFF_BASE_S = 5.0
BACKOFF_MAX_S = 300.0
VERROU_PERIME_S = 120
# Les tâches d'une fabrication : le script d'un objet (fabrication.TYPE_TACHE), la commande à Meshy et la finition
# (fabrication_ia.TYPE_GENERATION, TYPE_FINITION). Échouées ou annulées, elles ne se relancent pas : leur objet repart
# depuis sa carte, à l'écran Fabrication, au prix qu'elle affiche.
TYPES_FABRICATION = ("fabriquer_code", "generer_ia", "finir_ia")
PAR_LA_CARTE = (
    "une fabrication ne se relance pas depuis la liste des travaux : fais repartir l'objet depuis sa carte, à "
    "l'écran Fabrication, au prix qu'elle affiche"
)
# L'état d'un travail, tel qu'un refus de « Relancer » ou d'« Annuler » le dit (jamais le nom gardé en base).
ETATS_EN_MOTS = {
    "en_attente": "est en attente",
    "en_cours": "est en cours",
    "terminee": "est terminé",
    "echouee": "a échoué",
    "annulee": "est annulé",
}


class TacheIntrouvable(LookupError):
    pass


class TacheDefinitive(RuntimeError):
    """Erreur qui ne vaut aucune relance : outil absent (Blender), clé manquante, plafond atteint,
    crédits insuffisants, étape du plan pas encore construite. La tâche passe tout de suite en échec.

    `annoncee` : l'échec est déjà dit à l'utilisateur par son métier (« <objet> (<projet>) a échoué », la
    notification d'un objet en échec) ; la file l'écrit alors au journal, sans seconde notification.
    """

    def __init__(self, message: str = "", *, annoncee: bool = False) -> None:
        super().__init__(message)
        self.annoncee = annoncee


class TransitionInterdite(ValueError):
    pass


class AttendLePlafond(InterruptedError):
    """La commande du travail ferait passer la période au-dessus du plafond Meshy : rien n'est commandé, et le travail
    attend en file (`attendre_le_plafond`), sans tentative ni échec comptés. Comme une interruption, rien de ce qui la
    traverse ne la prend pour un échec. `plafond` : le plafond en crédits ; `texte` : ce que la carte de l'objet dit.
    """

    def __init__(self, plafond: int, texte: str) -> None:
        super().__init__(texte)
        self.plafond = plafond
        self.texte = texte


def _iso(d: datetime) -> str:
    return d.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _charger(row: dict | None) -> dict | None:
    if row is None:
        return None
    t = dict(row)
    t["params"] = json.loads(t.pop("params_json") or "{}")
    t["resultat"] = json.loads(t.pop("resultat_json") or "null")
    return t


def lire_tache(conn: sqlite3.Connection, tache_id: int) -> dict:
    t = _charger(db.une(conn, "SELECT * FROM taches WHERE id = ?", (tache_id,)))
    if t is None:
        raise TacheIntrouvable(f"travail {tache_id} introuvable")
    return t


def lister_taches(
    conn: sqlite3.Connection,
    etat: str | None = None,
    lot_id: int | None = None,
    file: str | None = None,
    limit: int = 200,
) -> list[dict]:
    clauses, params = [], []
    if etat:
        clauses.append("etat = ?")
        params.append(etat)
    if lot_id is not None:
        clauses.append("lot_id = ?")
        params.append(lot_id)
    if file:
        clauses.append("file = ?")
        params.append(file)
    sql = "SELECT * FROM taches"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(max(1, min(int(limit), 1000)))
    return [_charger(r) for r in db.toutes(conn, sql, tuple(params))]


def creer_tache(
    conn: sqlite3.Connection,
    type: str,
    file: str,
    params: dict | None = None,
    lot_id: int | None = None,
    objet_id: int | None = None,
    essai_id: int | None = None,
    priorite: int = 0,
    max_tentatives: int | None = None,
    cfg: dict | None = None,
) -> int:
    """Crée une tâche en attente ; renvoie son id. `max_tentatives` : `TENTATIVES` par défaut. `cfg` n'est plus lu :
    le nombre de tentatives ne dépend d'aucun réglage."""
    with db.transaction(conn):
        return inserer_tache(
            conn,
            type,
            file,
            params,
            lot_id,
            objet_id,
            essai_id,
            priorite,
            max_tentatives,
            cfg,
        )


def inserer_tache(
    conn: sqlite3.Connection,
    type: str,
    file: str,
    params: dict | None = None,
    lot_id: int | None = None,
    objet_id: int | None = None,
    essai_id: int | None = None,
    priorite: int = 0,
    max_tentatives: int | None = None,
    cfg: dict | None = None,
) -> int:
    """Comme creer_tache, dans une transaction que l'appelant a déjà ouverte (pour réserver autre chose avec)."""
    if file not in FILES:
        raise ValueError(f"file inconnue : {file} (attendu {', '.join(FILES)})")
    if max_tentatives is None:
        max_tentatives = TENTATIVES
    tache_id = db.inserer(
        conn,
        "taches",
        {
            "type": type,
            "file": file,
            "etat": "en_attente",
            "params_json": json.dumps(params or {}, ensure_ascii=False),
            "tentatives": 0,
            "max_tentatives": max(1, int(max_tentatives)),
            "priorite": int(priorite),
            "lot_id": lot_id,
            "objet_id": objet_id,
            "essai_id": essai_id,
            "cree_le": db.maintenant(),
        },
    )
    evenements.ecrire(
        conn,
        "tache_creee",
        titre_au_journal(type, "créé"),
        EN_ATTENTE_DE_SON_TOUR,
        niveau="debug",
        lot_id=lot_id,
        objet_id=objet_id,
        tache_id=tache_id,
    )
    return tache_id


def compter_en_cours(conn: sqlite3.Connection, file: str) -> int:
    r = db.une(
        conn,
        "SELECT COUNT(*) AS n FROM taches WHERE file = ? AND etat = 'en_cours'",
        (file,),
    )
    return int(r["n"])


def prendre_tache(conn: sqlite3.Connection, file: str, verrou: str, limite: int) -> dict | None:
    """Prend atomiquement la prochaine tâche en attente de la file, si la limite le permet."""
    maintenant = db.maintenant()
    with db.transaction(conn):
        if compter_en_cours(conn, file) >= max(0, int(limite)):
            return None
        row = db.une(
            conn,
            """
            SELECT id FROM taches
            WHERE etat = 'en_attente' AND file = ? AND (reprise_le IS NULL OR reprise_le <= ?)
              AND attend_plafond IS NULL
            ORDER BY priorite DESC, id LIMIT 1""",
            (file, maintenant),
        )
        if row is None:
            return None
        cur = conn.execute(
            """
            UPDATE taches SET etat = 'en_cours', verrou = ?, verrou_le = ?, debute_le = ?,
                   tentatives = tentatives + 1, erreur = NULL, reprise_le = NULL
            WHERE id = ? AND etat = 'en_attente'""",
            (verrou, maintenant, maintenant, row["id"]),
        )
        if cur.rowcount != 1:
            return None
        t = lire_tache(conn, row["id"])
        evenements.ecrire(
            conn,
            "tache_debutee",
            titre_au_journal(t["type"], "démarré"),
            f"Tentative {t['tentatives']} sur {t['max_tentatives']}.",
            niveau="debug",
            lot_id=t["lot_id"],
            objet_id=t["objet_id"],
            tache_id=t["id"],
        )
    return t


def rafraichir_verrou(conn: sqlite3.Connection, tache_ids: list[int], verrou: str) -> None:
    if not tache_ids:
        return
    marques = ",".join("?" for _ in tache_ids)
    conn.execute(
        f"UPDATE taches SET verrou_le = ? WHERE verrou = ? AND etat = 'en_cours' AND id IN ({marques})",
        (db.maintenant(), verrou, *tache_ids),
    )


def progression(conn: sqlite3.Connection, tache_id: int, pct: float, texte: str = "") -> None:
    """Écrit l'avancement dans resultat_json.progression et un événement (niveau debug)."""
    with db.transaction(conn):
        t = lire_tache(conn, tache_id)
        resultat = t["resultat"] if isinstance(t["resultat"], dict) else {}
        resultat["progression"] = {
            "pct": max(0, min(100, round(float(pct), 1))),
            "texte": texte,
        }
        conn.execute(
            "UPDATE taches SET resultat_json = ?, verrou_le = ? WHERE id = ?",
            (json.dumps(resultat, ensure_ascii=False), db.maintenant(), tache_id),
        )
        # Le journal d'une tâche dit déjà de quel travail il s'agit : l'avancement se lit tel quel.
        evenements.ecrire(
            conn,
            "tache_progression",
            (texte or "").strip(" :") or libelle(t["type"]),
            f"{resultat['progression']['pct']:.0f} %",
            niveau="debug",
            lot_id=t["lot_id"],
            objet_id=t["objet_id"],
            tache_id=tache_id,
        )


def noter_reprise(conn: sqlite3.Connection, tache_id: int, reprise: dict) -> None:
    """Garde dans resultat_json.reprise de quoi reprendre sans refaire ce qui est déjà payé (ids de tâches
    Meshy lancées, par exemple). Survit à une coupure, à un arrêt du worker et à une relance à la main.
    """
    with db.transaction(conn):
        ecrire_reprise(conn, tache_id, reprise)


def ecrire_reprise(conn: sqlite3.Connection, tache_id: int, reprise: dict) -> None:
    """Comme noter_reprise, dans une transaction que l'appelant a déjà ouverte (pour noter autre chose avec)."""
    t = lire_tache(conn, tache_id)
    resultat = t["resultat"] if isinstance(t["resultat"], dict) else {}
    resultat["reprise"] = reprise
    conn.execute(
        "UPDATE taches SET resultat_json = ? WHERE id = ?",
        (json.dumps(resultat, ensure_ascii=False), tache_id),
    )


def lire_reprise(conn: sqlite3.Connection, tache_id: int) -> dict:
    t = lire_tache(conn, tache_id)
    return (
        dict((t["resultat"] or {}).get("reprise") or {}) if isinstance(t["resultat"], dict) else {}
    )


def terminer_tache(conn: sqlite3.Connection, tache_id: int, resultat: dict | None = None) -> None:
    with db.transaction(conn):
        t = lire_tache(conn, tache_id)
        if t["etat"] != "en_cours":
            raise TransitionInterdite(f"tâche {tache_id} n'est pas en cours ({t['etat']})")
        res = t["resultat"] if isinstance(t["resultat"], dict) else {}
        res.update(resultat or {})
        res.pop("progression", None)
        conn.execute(
            """UPDATE taches SET etat = 'terminee', resultat_json = ?, fini_le = ?,
                        verrou = NULL, verrou_le = NULL WHERE id = ?""",
            (json.dumps(res, ensure_ascii=False), db.maintenant(), tache_id),
        )
        evenements.ecrire(
            conn,
            "tache_terminee",
            titre_au_journal(t["type"], "terminé"),
            niveau="succes",
            lot_id=t["lot_id"],
            objet_id=t["objet_id"],
            tache_id=tache_id,
        )


def delai_backoff(tentatives: int, base_s: float = BACKOFF_BASE_S) -> float:
    return min(BACKOFF_MAX_S, base_s * (2 ** max(0, tentatives - 1)))


def derniere_tentative(t: dict) -> bool:
    """La tentative en cours de cette tâche est sa dernière : si elle échoue, la file ne la relancera plus."""
    return t["tentatives"] >= t["max_tentatives"]


def echouer_tache(
    conn: sqlite3.Connection,
    tache_id: int,
    erreur: str,
    backoff_base_s: float = BACKOFF_BASE_S,
) -> str:
    """Relance (en_attente + backoff) ou marque echouee ; renvoie le nouvel état."""
    with db.transaction(conn):
        t = lire_tache(conn, tache_id)
        if t["etat"] != "en_cours":
            raise TransitionInterdite(f"tâche {tache_id} n'est pas en cours ({t['etat']})")
        erreur = (erreur or "erreur inconnue")[:4000]
        if not derniere_tentative(t):
            delai = delai_backoff(t["tentatives"], backoff_base_s)
            reprise = _iso(datetime.now(UTC) + timedelta(seconds=delai))
            conn.execute(
                """UPDATE taches SET etat = 'en_attente', erreur = ?, verrou = NULL,
                            verrou_le = NULL, reprise_le = ? WHERE id = ?""",
                (erreur, reprise, tache_id),
            )
            evenements.ecrire(
                conn,
                "tache_relancee",
                titre_au_journal(t["type"], "relancé"),
                f"Tentative {t['tentatives']} échouée : {en_clair(erreur)}. "
                f"Nouvelle tentative dans {delai:.0f} s.",
                niveau="alerte",
                lot_id=t["lot_id"],
                objet_id=t["objet_id"],
                tache_id=tache_id,
            )
            return "en_attente"
        conn.execute(
            """UPDATE taches SET etat = 'echouee', erreur = ?, fini_le = ?, verrou = NULL,
                        verrou_le = NULL WHERE id = ?""",
            (erreur, db.maintenant(), tache_id),
        )
        relances = t["tentatives"] - 1
        evenements.ecrire(
            conn,
            evenements.TACHE_ECHEC_FINAL,
            titre_au_journal(
                t["type"], f"en échec après {relances} relance{'s' if relances > 1 else ''}"
            ),
            en_clair(erreur),
            niveau="erreur",
            lien=adresses.projet(t["lot_id"], "generation") if t["lot_id"] else None,
            lot_id=t["lot_id"],
            objet_id=t["objet_id"],
            tache_id=tache_id,
        )
        return "echouee"


def echouer_definitivement(
    conn: sqlite3.Connection, tache_id: int, erreur: str, annoncee: bool = False
) -> str:
    """Échec sans relance (TacheDefinitive) : état echouee et notification honnête, sans « après N relances ».
    `annoncee` : l'échec a déjà sa notification (celle de l'objet en échec) ; celui de la tâche reste au journal.
    """
    with db.transaction(conn):
        t = lire_tache(conn, tache_id)
        if t["etat"] != "en_cours":
            raise TransitionInterdite(f"tâche {tache_id} n'est pas en cours ({t['etat']})")
        erreur = (erreur or "erreur inconnue")[:4000]
        conn.execute(
            """UPDATE taches SET etat = 'echouee', erreur = ?, fini_le = ?, verrou = NULL,
                        verrou_le = NULL WHERE id = ?""",
            (erreur, db.maintenant(), tache_id),
        )
        evenements.ecrire(
            conn,
            evenements.TACHE_ECHEC_FINAL,
            titre_au_journal(t["type"], "impossible"),
            en_clair(erreur),
            niveau="erreur",
            lien=adresses.projet(t["lot_id"], "generation") if t["lot_id"] else None,
            lot_id=t["lot_id"],
            objet_id=t["objet_id"],
            tache_id=tache_id,
            notification=False if annoncee else None,
        )
    return "echouee"


def annuler_tache(conn: sqlite3.Connection, tache_id: int) -> dict:
    with db.transaction(conn):
        annuler_dans(conn, tache_id)
    return lire_tache(conn, tache_id)


def annuler_dans(conn: sqlite3.Connection, tache_id: int) -> None:
    """Comme annuler_tache, dans une transaction que l'appelant a déjà ouverte (le lancement d'un projet annule les
    propositions encore en file, dans la sienne)."""
    t = lire_tache(conn, tache_id)
    if t["etat"] in ETATS_FINAUX:
        raise TransitionInterdite(f"ce travail {ETATS_EN_MOTS[t['etat']]} : il ne s'annule plus")
    conn.execute(
        """UPDATE taches SET etat = 'annulee', fini_le = ?, verrou = NULL, verrou_le = NULL
                    WHERE id = ?""",
        (db.maintenant(), tache_id),
    )
    evenements.ecrire(
        conn,
        "tache_annulee",
        titre_au_journal(t["type"], "annulé"),
        niveau="info",
        lot_id=t["lot_id"],
        objet_id=t["objet_id"],
        tache_id=tache_id,
    )


def est_annulee(conn: sqlite3.Connection, tache_id: int) -> bool:
    """« Annuler » a été demandé sur cette tâche. Elle peut encore tourner : son travail s'arrête dès qu'il le lit."""
    r = db.une(conn, "SELECT etat FROM taches WHERE id = ?", (tache_id,))
    return r is not None and r["etat"] == "annulee"


def fabrication_remplacee(conn: sqlite3.Connection, t: dict) -> bool:
    """La tâche porte une fabrication qui n'est plus la dernière de son objet (« Refaire », une relance automatique,
    une autre image l'ont remplacée) : la relancer referait tourner une fabrication dont l'objet ne veut plus.
    """
    if not t.get("essai_id"):
        return False
    return (
        db.une(
            conn,
            "SELECT 1 FROM essais e JOIN essais suivant ON suivant.objet_id = e.objet_id "
            "AND suivant.numero > e.numero WHERE e.id = ?",
            (t["essai_id"],),
        )
        is not None
    )


def objet_retire(conn: sqlite3.Connection, t: dict) -> bool:
    """L'objet de la tâche a été retiré du projet : le projet avance sans lui, et relancer son travail le ferait
    fabriquer (ou payer) pour rien. Remis dans le projet, son travail se relance de nouveau.
    """
    if not t.get("objet_id"):
        return False
    o = db.une(conn, "SELECT retire FROM objets WHERE id = ?", (t["objet_id"],))
    return bool(o and o["retire"])


# Les travaux qui préparent les looks d'un objet (`references.TYPE_IMAGES`, `references.TYPE_VARIANTES`).
TYPES_DU_LOOK = ("references_images", "references_variantes")


def look_depasse(conn: sqlite3.Connection, t: dict) -> bool:
    """La tâche prépare des looks pour un objet qui n'est plus au Look (lancé depuis, ou revenu à l'étape Objets) :
    la relancer ne servirait à rien, et son bouton dirait un prix qui ne se paierait pas."""
    if t["type"] not in TYPES_DU_LOOK or not t.get("objet_id"):
        return False
    o = db.une(conn, "SELECT etape FROM objets WHERE id = ?", (t["objet_id"],))
    return bool(o and o["etape"] != "references")


def peut_relancer(conn: sqlite3.Connection, t: dict) -> bool:
    """« Relancer » : une tâche échouée ou annulée qui n'est pas celle d'une fabrication (son objet repart depuis sa
    carte, au prix affiché), dont la fabrication n'a pas été remplacée, dont l'objet est toujours dans le projet, et
    qui ne prépare pas les looks d'un objet parti du Look.
    """
    return (
        t["etat"] in ("echouee", "annulee")
        and t["type"] not in TYPES_FABRICATION
        and not fabrication_remplacee(conn, t)
        and not objet_retire(conn, t)
        and not look_depasse(conn, t)
    )


def relancer_tache(conn: sqlite3.Connection, tache_id: int) -> dict:
    """Remet une tâche échouée ou annulée en attente, compteur de tentatives à zéro (la reprise est gardée).
    Refusé pour la tâche d'une fabrication (l'objet repart depuis sa carte), pour celle d'une fabrication remplacée,
    et pour celle d'un objet retiré du projet.
    """
    with db.transaction(conn):
        relancer_dans(conn, tache_id)
    return lire_tache(conn, tache_id)


def relancer_dans(conn: sqlite3.Connection, tache_id: int) -> None:
    """Comme relancer_tache, dans une transaction que l'appelant a déjà ouverte (pour vérifier le plafond Meshy avec,
    `generation.relancer`)."""
    t = lire_tache(conn, tache_id)
    if t["etat"] not in ("echouee", "annulee"):
        raise TransitionInterdite(
            f"ce travail {ETATS_EN_MOTS[t['etat']]} : seul un travail échoué ou annulé se relance"
        )
    if t["type"] in TYPES_FABRICATION:
        raise TransitionInterdite(PAR_LA_CARTE)
    if fabrication_remplacee(conn, t):
        raise TransitionInterdite(
            "cette fabrication a été remplacée par une plus récente : son travail ne se relance plus"
        )
    if objet_retire(conn, t):
        raise TransitionInterdite(
            "cet objet a été retiré du projet : remets-le dans le projet pour relancer son travail"
        )
    if look_depasse(conn, t):
        raise TransitionInterdite(
            "cet objet n'est plus au Look : ces looks ne serviraient plus, rien n'est relancé"
        )
    reprise = (t["resultat"] or {}).get("reprise") if isinstance(t["resultat"], dict) else None
    conn.execute(
        """UPDATE taches SET etat = 'en_attente', tentatives = 0, erreur = NULL, fini_le = NULL,
                    resultat_json = ?, reprise_le = NULL, attend_plafond = NULL WHERE id = ?""",
        (
            (json.dumps({"reprise": reprise}, ensure_ascii=False) if reprise else None),
            tache_id,
        ),
    )
    evenements.ecrire(
        conn,
        "tache_relancee",
        titre_au_journal(t["type"], "relancé à la main"),
        niveau="info",
        lot_id=t["lot_id"],
        objet_id=t["objet_id"],
        tache_id=tache_id,
    )


def reprendre_apres_coupure(
    conn: sqlite3.Connection, verrou_courant: str | None = None, delai_s: float = 0
) -> list[int]:
    """Remet en attente les tâches en_cours dont le verrou est périmé ; renvoie leurs ids.

    delai_s = 0 : tout verrou étranger est périmé (au démarrage, un seul worker tourne).
    La tentative entamée n'est pas comptée deux fois (tentatives - 1).
    """
    limite = _iso(datetime.now(UTC) - timedelta(seconds=delai_s))
    with db.transaction(conn):
        rows = db.toutes(
            conn,
            """
            SELECT * FROM taches WHERE etat = 'en_cours'
              AND (verrou IS NULL OR verrou != ?) AND (verrou_le IS NULL OR verrou_le <= ?)""",
            (verrou_courant or "", limite),
        )
        ids = []
        for t in rows:
            conn.execute(
                """UPDATE taches SET etat = 'en_attente', verrou = NULL, verrou_le = NULL,
                            tentatives = MAX(0, tentatives - 1), reprise_le = NULL WHERE id = ?""",
                (t["id"],),
            )
            evenements.ecrire(
                conn,
                "tache_reprise",
                titre_au_journal(t["type"], "repris après coupure"),
                REPART_DU_DEBUT,
                niveau="alerte",
                lot_id=t["lot_id"],
                objet_id=t["objet_id"],
                tache_id=t["id"],
            )
            ids.append(t["id"])
    return ids


def attendre_le_plafond(conn: sqlite3.Connection, tache_id: int, plafond: int, texte: str) -> None:
    """Le travail en cours attend le plafond Meshy (AttendLePlafond) : il repasse en file sans compter sa tentative,
    marqué (`attend_plafond`), et la file ne le prend plus tant que `plafond.liberer` ne l'a pas libéré. Son journal
    le dit, avec ce que dit la carte de son objet (« Plafond Meshy atteint : 50 crédits ce mois · Réglages »).
    """
    with db.transaction(conn):
        t = lire_tache(conn, tache_id)
        if t["etat"] != "en_cours":
            return
        conn.execute(
            """UPDATE taches SET etat = 'en_attente', verrou = NULL, verrou_le = NULL,
                        tentatives = MAX(0, tentatives - 1), reprise_le = NULL, attend_plafond = ?
                        WHERE id = ?""",
            (int(plafond), tache_id),
        )
        evenements.ecrire(
            conn,
            "tache_attend_plafond",
            titre_au_journal(t["type"], "attend le plafond Meshy"),
            texte,
            niveau="alerte",
            lien="/reglages",
            lot_id=t["lot_id"],
            objet_id=t["objet_id"],
            tache_id=tache_id,
        )


def remettre_en_attente(
    conn: sqlite3.Connection, tache_id: int, raison: str = ARRET_DU_TRAVAIL_DE_FOND
) -> None:
    """Arrêt propre : une tâche en cours non finie repart en attente sans compter la tentative."""
    with db.transaction(conn):
        t = lire_tache(conn, tache_id)
        if t["etat"] != "en_cours":
            return
        conn.execute(
            """UPDATE taches SET etat = 'en_attente', verrou = NULL, verrou_le = NULL,
                        tentatives = MAX(0, tentatives - 1), reprise_le = NULL WHERE id = ?""",
            (tache_id,),
        )
        evenements.ecrire(
            conn,
            "tache_remise_en_attente",
            titre_au_journal(t["type"], "remis en attente"),
            raison,
            niveau="info",
            lot_id=t["lot_id"],
            objet_id=t["objet_id"],
            tache_id=tache_id,
        )
