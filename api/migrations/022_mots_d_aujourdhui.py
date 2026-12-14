"""022, la suite en Python : ce qui demande le code de l'app. `api/db.py` la joue juste après
022_mots_d_aujourdhui.sql, dans la même transaction (la base est copiée avant).

1. Les projets que Claude simulé avait nommés d'office (« Lot simulé 9cb4 ») se nomment par le début de leur demande,
   calculé comme l'en-tête le montre (`lots.nom_ou_numero`). Seul un nom donné par le simulé change : le nom proposé
   lui-même, ce nom suivi de « (copie) » (une copie, à l'app d'avant), un nom vide, ou un nom de la forme exacte du
   simulé, « Lot simulé » et 4 caractères hexadécimaux, suivi ou non de « (copie) », que personne ne tape : celui
   d'une première liste, qu'un projet gardait après « Reproposer la liste », l'app d'avant ne nommant qu'un projet
   sans nom. Un nom choisi au crayon reste tel quel, même quand il reprend le nom proposé. Les notifications et le
   journal d'un projet le nomment comme il se nomme aujourd'hui, une fois : un texte qui porte déjà ce nom ne change
   pas. Le .zip qu'un pack d'avant tirait du nom proposé (« lot-simule-9cb4.zip ») prend le nom que le pack portera
   une fois refait (`noms_de_fichiers.nom_de_dossier`).
2. Le texte d'une tâche en échec, et celui de ses tentatives au journal, se dit comme aujourd'hui (`taches.en_clair`) :
   ni nom d'erreur ni texte brut, qui reste dans `taches.erreur`, replié sous « Détails » sur la carte d'un objet.
3. Le journal d'un travail, notifications comprises, se dit comme aujourd'hui (`taches.titre_au_journal`) : le travail,
   puis ce qui lui arrive, sans le mot « tâche » (« Tâche generer_ia en échec après 3 relances » devient « Objet 3D par
   IA (Meshy) : en échec après 3 relances ») ; sa création et sa reprise se racontent de même.

Rejouée, elle ne change rien : le nom proposé d'office s'efface au premier passage, et un texte dit en clair le reste.
"""

from __future__ import annotations

import re
import sqlite3

# Rien de plus que ce dont elle a besoin : une base s'ouvre même là où le code de la fabrication ne s'importe pas.
from api.services import evenements, lots, noms_de_fichiers, taches

# Le nom d'une copie à l'app d'avant : « <nom> (copie) », une fois par copie.
COPIES = r"(?: \(copie\))*"
# Le nom que Claude simulé donnait d'office à un projet (« Lot simulé 9cb4 ») : personne ne le tape.
D_OFFICE = r"Lot simulé [0-9a-f]{4}"
# Ce qu'un pack écrit au journal, avec son .zip : « Je ne sais pas encore · lot-simule-9cb4.zip · 16 Ko ».
TYPES_PACK = ("pack_pret", "pack_telecharge")
# Une tentative échouée, au journal de sa tâche : « Tentative 1 échouée : <erreur>. Nouvelle tentative dans 5 s. »
TENTATIVE = re.compile(
    r"^(Tentative \d+ échouée : )(.*)(\. Nouvelle tentative dans \d+ s\.)$", re.DOTALL
)
# Le journal d'une tâche, à l'app d'avant : « Tâche generer_ia en échec après 3 relances ».
TITRE_D_AVANT = re.compile(r"Tâche (\w+) (.+)", re.DOTALL)
# Ce qui arrivait à une tâche, dit d'elle, et ce qui arrive aujourd'hui à un travail.
ETATS_D_AVANT = {
    "créée": "créé",
    "démarrée": "démarré",
    "terminée": "terminé",
    "relancée": "relancé",
    "impossible": "impossible",
    "annulée": "annulé",
    "relancée à la main": "relancé à la main",
    "reprise après coupure": "repris après coupure",
    "remise en attente": "remis en attente",
}
EN_ECHEC_D_AVANT = re.compile(r"en échec après \d+ relances?")


def migrer(conn: sqlite3.Connection) -> None:
    _noms_donnes_d_office(conn)
    _echecs_en_clair(conn)
    _journal_des_travaux(conn)


def _nommer(texte: str, ancien: re.Pattern, nouveau: str, gardes: list[str]) -> str:
    """Chaque mention du nom donné d'office devient `nouveau`, sauf dans un nom choisi au crayon qui le reprend
    (`gardes`) : celui-là est déjà le nom d'aujourd'hui."""
    if not texte:
        return texte
    morceaux = [texte]
    if gardes:
        tries = sorted(gardes, key=len, reverse=True)
        morceaux = re.split("(" + "|".join(map(re.escape, tries)) + ")", texte)
    return "".join(m if i % 2 else ancien.sub(lambda _: nouveau, m) for i, m in enumerate(morceaux))


def _noms_donnes_d_office(conn: sqlite3.Connection) -> None:
    projets = {
        p["id"]: p
        for p in conn.execute(
            "SELECT id, nom, nom_propose, besoin, duplique_de_id, "
            "nom_propose LIKE 'Lot simulé %' AS propose_d_office FROM lots "
            "WHERE nom_propose LIKE 'Lot simulé %' OR nom LIKE 'Lot simulé %'"
        ).fetchall()
    }
    # Pour chaque projet : les noms donnés d'office tels que ses textes les disent, ce qu'ils deviennent, et son .zip
    # d'avant.
    donnes: dict[int, list[str]] = {}
    noms: dict[int, tuple[re.Pattern, str]] = {}
    zips: dict[int, tuple[re.Pattern, str]] = {}
    # Les noms choisis au crayon qui reprennent un nom proposé (le projet, ses copies, qui ont le même nom proposé).
    gardes: dict[str, list[str]] = {}
    for p in projets.values():
        propose, nom = p["nom_propose"], p["nom"] or ""
        # Les noms que le simulé lui a donnés : celui qu'il propose, et celui d'une première liste, gardé pour nom.
        d_office = [propose] if p["propose_d_office"] else []
        if (premier := re.fullmatch(f"({D_OFFICE}){COPIES}", nom)) and premier[1] not in d_office:
            d_office.append(premier[1])
        if not d_office:
            continue  # un nom choisi au crayon, sans nom donné par le simulé : rien ne change
        donnes[p["id"]] = d_office
        donne = re.fullmatch("(" + "|".join(map(re.escape, d_office)) + ")" + COPIES, nom)
        if not nom.strip() or donne:
            # Donné par le simulé : le début de la demande prend sa place ; une copie garde ses « (copie) ».
            debut = lots.nom_ou_numero({"id": p["id"], "nom": "", "besoin": p["besoin"]})
            nom = debut + nom[len(donne[1]) :] if donne and nom != donne[1] else ""
            if nom != p["nom"]:
                conn.execute("UPDATE lots SET nom = ? WHERE id = ?", (nom, p["id"]))
            noms[p["id"]] = (re.compile("|".join(map(re.escape, d_office))), debut)
        else:
            noms[p["id"]] = (re.compile(re.escape(propose) + COPIES), nom)
            if propose in nom:
                gardes.setdefault(propose, []).append(nom)
        aujourd_hui = lots.nom_ou_numero({"id": p["id"], "nom": nom, "besoin": p["besoin"]})
        dossiers = "|".join(re.escape(noms_de_fichiers.nom_de_dossier(n)) for n in d_office)
        zips[p["id"]] = (
            re.compile(rf"(?<= · )(?:{dossiers})(?:-copie)*\.zip(?= · |$)"),
            f"{noms_de_fichiers.nom_de_dossier(aujourd_hui)}.zip",
        )

    for e in conn.execute(
        "SELECT id, type, titre, texte, lot_id FROM evenements WHERE lot_id IN "
        f"({', '.join('?' * len(noms))})",
        tuple(noms),
    ).fetchall():
        nomme = e["lot_id"]
        # « Projet dupliqué : … » nomme le projet copié, pas sa copie.
        if e["type"] == "lot_duplique" and projets[nomme]["duplique_de_id"] in noms:
            nomme = projets[nomme]["duplique_de_id"]
        ancien, nouveau = noms[nomme]
        a_garder = [g for n in donnes[nomme] for g in gardes.get(n, [])]
        titre = _nommer(e["titre"], ancien, nouveau, a_garder)
        texte = _nommer(e["texte"], ancien, nouveau, a_garder)
        if e["type"] in TYPES_PACK and texte:
            zip_d_avant, zip_d_aujourd_hui = zips[e["lot_id"]]
            texte = zip_d_avant.sub(lambda _, z=zip_d_aujourd_hui: z, texte)
        if (titre, texte) != (e["titre"], e["texte"]):
            conn.execute(
                "UPDATE evenements SET titre = ?, texte = ? WHERE id = ?", (titre, texte, e["id"])
            )
    # Le nom proposé d'office s'en va : plus rien ne le montre.
    conn.execute("UPDATE lots SET nom_propose = '' WHERE nom_propose LIKE 'Lot simulé %'")


def _echecs_en_clair(conn: sqlite3.Connection) -> None:
    for e in conn.execute(
        "SELECT id, type, texte FROM evenements WHERE type IN (?, 'tache_relancee') AND texte <> ''",
        (evenements.TACHE_ECHEC_FINAL,),
    ).fetchall():
        texte = e["texte"]
        if e["type"] == evenements.TACHE_ECHEC_FINAL:
            clair = taches.en_clair(texte)
        elif m := TENTATIVE.match(texte):
            clair = f"{m[1]}{taches.en_clair(m[2])}{m[3]}"
        else:
            clair = texte
        if clair != texte:
            conn.execute("UPDATE evenements SET texte = ? WHERE id = ?", (clair, e["id"]))


def _journal_des_travaux(conn: sqlite3.Connection) -> None:
    for e in conn.execute(
        "SELECT id, titre FROM evenements WHERE substr(titre, 1, 6) = 'Tâche '"
    ).fetchall():
        m = TITRE_D_AVANT.fullmatch(e["titre"])
        if not m or m[1] not in taches.LIBELLES:
            continue  # un titre d'aujourd'hui, ou qui ne vient pas du journal d'une tâche
        etat = ETATS_D_AVANT.get(m[2]) or (m[2] if EN_ECHEC_D_AVANT.fullmatch(m[2]) else None)
        if etat is not None:
            conn.execute(
                "UPDATE evenements SET titre = ? WHERE id = ?",
                (taches.titre_au_journal(m[1], etat), e["id"]),
            )
    # Sa création et sa reprise après une coupure, comme le journal les dit aujourd'hui.
    conn.execute(
        "UPDATE evenements SET texte = ? WHERE type = 'tache_creee' AND texte LIKE 'File %.'",
        (taches.EN_ATTENTE_DE_SON_TOUR,),
    )
    conn.execute(
        "UPDATE evenements SET texte = ? WHERE type = 'tache_reprise' "
        "AND texte LIKE 'Elle était en cours (verrou %) ; elle repart du début.'",
        (taches.REPART_DU_DEBUT,),
    )
