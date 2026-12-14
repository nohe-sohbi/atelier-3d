"""022, la suite en Python : ce qui demande le code de l'app. `api/db.py` la joue juste après
022_mots_d_aujourdhui.sql, dans la même transaction (la base est copiée avant).

1. Les noms que Claude simulé donnait d'office, une seule règle pour tous. Leur forme : exactement « Lot simulé » et
   4 caractères hexadécimaux, suivis de zéro ou plusieurs « (copie) » (une par copie, à l'app d'avant) ; personne ne
   la tape. Le nom d'aujourd'hui d'un projet est le nom choisi au crayon s'il en a un (un nom qui n'a pas la forme
   exacte, même s'il la contient, reste tel quel), sinon le début de sa demande, avec ses « (copie) », calculé comme
   l'en-tête le montre (`lots.nom_ou_numero`). Dans tous les textes d'un projet (titres et textes de ses événements :
   la cloche et le journal), toute occurrence de la forme, la plus longue d'abord, devient son nom d'aujourd'hui, et
   tout .zip tiré d'un tel nom (« lot-simule-9cb4-copie.zip ») prend le nom de dossier de ce nom, celui que le pack
   portera une fois refait (`noms_de_fichiers.nom_de_dossier`). Une occurrence de la forme contenue dans une
   occurrence du nom d'aujourd'hui ne change pas : un nom choisi au crayon qui contient la forme (« Mon Lot simulé 2222
   à moi ») n'est jamais doublé, et un nom qui n'en est qu'un morceau (« Lot », « aed9 ») ne la garde pas.
   Le texte de « Projet dupliqué : … » nomme le projet copié, pas sa copie. Un nom proposé de la forme s'efface.
   La règle vaut pour chaque nom du simulé que les textes portent : le nom proposé, le nom d'une première liste gardé
   après « Reproposer la liste », un nom d'avant un renommage au crayon.
2. Le texte d'une tâche en échec, et celui de ses tentatives au journal, se dit comme aujourd'hui (`taches.en_clair`) :
   ni nom d'erreur ni texte brut, qui reste dans `taches.erreur`, replié sous « Détails » sur la carte d'un objet.
3. Le journal d'un travail, notifications comprises, se dit comme aujourd'hui (`taches.titre_au_journal`) : le travail,
   puis ce qui lui arrive, sans le mot « tâche » (« Tâche generer_ia en échec après 3 relances » devient « Objet 3D par
   IA (Meshy) : en échec après 3 relances ») ; sa création et sa reprise se racontent de même.

Rejouée, elle ne change rien : un nom de la forme laisse la place au début de la demande au premier passage, et un
texte ne porte plus la forme que dans un nom choisi au crayon, qu'il garde ; un texte dit en clair le reste.
"""

from __future__ import annotations

import re
import sqlite3

# Rien de plus que ce dont elle a besoin : une base s'ouvre même là où le code de la fabrication ne s'importe pas.
from api.services import evenements, lots, noms_de_fichiers, taches

# La forme du nom que Claude simulé donnait d'office à un projet (« Lot simulé 9cb4 »), suivie d'une « (copie) » par
# copie à l'app d'avant (le groupe 1) : personne ne la tape.
FORME_DU_SIMULE = re.compile(r"(?<!\w)Lot simulé [0-9a-f]{4}(?!\w)((?: \(copie\))*)")
# Le .zip qu'un pack d'avant tirait d'un tel nom : « Je ne sais pas encore · lot-simule-9cb4-copie.zip · 16 Ko ».
ZIP_DU_SIMULE = re.compile(r"(?<![\w.-])lot-simule-[0-9a-f]{4}(?:-copie)*\.zip(?![\w-])")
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
    _noms_du_simule(conn)
    _echecs_en_clair(conn)
    _journal_des_travaux(conn)


def _nommer(texte: str, nom: str) -> str:
    """Chaque .zip tiré de la forme du simulé devient le .zip de `nom`, chaque occurrence de la forme devient `nom`,
    sauf celle qui est contenue dans une occurrence de `nom` (un nom choisi au crayon qui contient la forme ne change
    pas). Un nom qui n'est qu'un morceau de la forme (« Lot », « aed9 ») ne la garde pas."""
    if not texte:
        return texte
    zip_ = f"{noms_de_fichiers.nom_de_dossier(nom)}.zip"
    texte = ZIP_DU_SIMULE.sub(lambda _: zip_, texte)
    # Où le texte porte déjà `nom`, chaque occurrence comprise.
    places = []
    debut = texte.find(nom)
    while debut >= 0:
        places.append((debut, debut + len(nom)))
        debut = texte.find(nom, debut + 1)

    def nommer(forme: re.Match) -> str:
        dans_le_nom = any(d <= forme.start() and forme.end() <= f for d, f in places)
        return forme[0] if dans_le_nom else nom

    return FORME_DU_SIMULE.sub(nommer, texte)


def _noms_du_simule(conn: sqlite3.Connection) -> None:
    projets = {
        p["id"]: p
        for p in conn.execute(
            "SELECT id, nom, nom_propose, besoin, duplique_de_id FROM lots"
        ).fetchall()
    }
    # Le nom d'aujourd'hui de chaque projet : un nom de la forme laisse la place au début de sa demande, une copie garde
    # ses « (copie) » ; tout autre nom a été choisi au crayon, il reste.
    aujourd_hui: dict[int, str] = {}
    for p in projets.values():
        nom = p["nom"] or ""
        if forme := FORME_DU_SIMULE.fullmatch(nom):
            debut = lots.nom_ou_numero({"id": p["id"], "nom": "", "besoin": p["besoin"]})
            nom = debut + forme[1] if forme[1] else ""
            if nom != p["nom"]:
                conn.execute("UPDATE lots SET nom = ? WHERE id = ?", (nom, p["id"]))
        # Le nom proposé de la forme s'en va : plus rien ne le montre.
        if FORME_DU_SIMULE.fullmatch(p["nom_propose"] or ""):
            conn.execute("UPDATE lots SET nom_propose = '' WHERE id = ?", (p["id"],))
        aujourd_hui[p["id"]] = lots.nom_ou_numero(
            {"id": p["id"], "nom": nom, "besoin": p["besoin"]}
        )

    # Chaque texte d'un projet qui porte la forme, ou un .zip tiré d'elle : il le nomme comme il se nomme aujourd'hui.
    for e in conn.execute(
        "SELECT id, type, titre, texte, lot_id FROM evenements WHERE lot_id IS NOT NULL AND ("
        "instr(titre, 'Lot simulé ') OR instr(texte, 'Lot simulé ') "
        "OR instr(titre, 'lot-simule-') OR instr(texte, 'lot-simule-'))"
    ).fetchall():
        nomme = e["lot_id"]
        if nomme not in projets:
            continue
        # « Projet dupliqué : … » nomme le projet copié, pas sa copie.
        if e["type"] == "lot_duplique" and projets[nomme]["duplique_de_id"] in projets:
            nomme = projets[nomme]["duplique_de_id"]
        titre = _nommer(e["titre"], aujourd_hui[nomme])
        texte = _nommer(e["texte"], aujourd_hui[nomme])
        if (titre, texte) != (e["titre"], e["texte"]):
            conn.execute(
                "UPDATE evenements SET titre = ?, texte = ? WHERE id = ?", (titre, texte, e["id"])
            )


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
