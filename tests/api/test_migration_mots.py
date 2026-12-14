"""La migration 022 : une base laissée par l'app d'avant parle avec les mots d'aujourd'hui.

Ses textes, ses liens et les noms que Claude simulé donnait d'office sont réécrits, le texte d'une tâche en échec se
dit en clair ; ce que l'app d'aujourd'hui écrit, et un nom choisi au crayon, ne bougent pas. Elle se rejoue sans rien
changer de plus. La 024 donne la règle d'aujourd'hui à une base qui a reçu une 22 d'essai, ce que son .sql écrivait
compris, et ne change rien ailleurs.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from api import db
from api.services import lots as lots_svc
from api.services import pack, taches

MIGRATION = 22
# La 22 rejouée telle quelle, pour une base qui a reçu une 22 d'essai : la sienne est consignée, et ne repasse jamais.
REJOUEE = 24
DEMANDE = "Des contenants et un peu de décor pour un port romain."
DEBUT = lots_svc.nom_provisoire(DEMANDE)
LONGUE = "Des tonneaux, des caisses et une lanterne pour un petit port de pêche, avec des filets"


def _lot(conn, nom: str, nom_propose: str, besoin: str = DEMANDE) -> int:
    lot_id = lots_svc.creer(conn, besoin=besoin)["id"]
    conn.execute(
        "UPDATE lots SET nom = ?, nom_propose = ? WHERE id = ?", (nom, nom_propose, lot_id)
    )
    return lot_id


def _evenement(
    conn, type_: str, titre: str, texte: str = "", lien=None, lot_id=None, notif=0
) -> int:
    return db.inserer(
        conn,
        "evenements",
        {
            "date": "2026-12-10T09:12:00Z",
            "type": type_,
            "niveau": "info",
            "titre": titre,
            "texte": texte,
            "lien": lien,
            "lot_id": lot_id,
            "notification": notif,
            "lu": 0,
        },
    )


def _objet(conn, lot_id: int, nom: str, voie: str, raison: str) -> int:
    return db.inserer(
        conn,
        "objets",
        {"lot_id": lot_id, "nom": nom, "voie": voie, "raison_voie": raison, "etape": "brief"},
    )


def _rejouer(conn) -> None:
    conn.execute("DELETE FROM migrations WHERE version = ?", (MIGRATION,))
    assert MIGRATION in db.appliquer_migrations(conn)


def _evt(conn, evt_id: int) -> dict:
    return conn.execute(
        "SELECT titre, texte, lien FROM evenements WHERE id = ?", (evt_id,)
    ).fetchone()


def _notification(conn, lot_id: int, type_: str, titre: str, texte: str = "") -> int:
    return _evenement(conn, type_, titre, texte, None, lot_id, 1)


def _nom(client, lot_id: int) -> str:
    """Le nom du projet tel que son en-tête le montre."""
    return client.get(f"/api/lots/{lot_id}").json()["nom"]


# La forme des noms que Claude simulé donnait d'office : exactement « Lot simulé » et 4 caractères hexadécimaux, suivis
# de zéro ou plusieurs « (copie) ». Un nom de cette forme laisse la place au début de la demande ; tout autre nom a été
# choisi au crayon et reste, même s'il contient la forme ; un nom proposé de cette forme s'efface.
JARRES = "Des jarres"
NOMS = {
    # (nom, nom proposé, demande) : (nom gardé, nom proposé gardé, nom affiché)
    ("Lot simulé 9cb4", "Lot simulé 9cb4", DEMANDE): ("", "", DEBUT),
    ("Lot simulé 9cb4 (copie)", "Lot simulé 9cb4", DEMANDE): (
        f"{DEBUT} (copie)",
        "",
        f"{DEBUT} (copie)",
    ),
    ("Lot simulé 9cb4 (copie) (copie)", "Lot simulé 9cb4", DEMANDE): (
        f"{DEBUT} (copie) (copie)",
        "",
        f"{DEBUT} (copie) (copie)",
    ),
    ("", "Lot simulé abcd", DEMANDE): ("", "", DEBUT),
    ("Lot simulé 77aa", "Lot simulé 77aa", LONGUE): ("", "", lots_svc.nom_provisoire(LONGUE)),
    # « Reproposer la liste » : le nom d'une première liste, le nom proposé de la seconde.
    ("Lot simulé 8ea4", "Lot simulé 8b87", LONGUE): ("", "", lots_svc.nom_provisoire(LONGUE)),
    # La seconde liste venue du vrai Claude : son nom proposé reste.
    ("Lot simulé 4444", "Jarres du port", JARRES): ("", "Jarres du port", JARRES),
    # Choisis au crayon.
    ("Port de pêche", "Lot simulé 51a0", DEMANDE): ("Port de pêche", "", "Port de pêche"),
    ("Entrepôt du port", "Lot simulé e12b", LONGUE): ("Entrepôt du port", "", "Entrepôt du port"),
    ("Lot simulé 77aa — version finale", "Lot simulé 77aa", DEMANDE): (
        "Lot simulé 77aa — version finale",
        "",
        "Lot simulé 77aa — version finale",
    ),
    ("Mon Lot simulé 2222 à moi", "Lot simulé 2222", DEMANDE): (
        "Mon Lot simulé 2222 à moi",
        "",
        "Mon Lot simulé 2222 à moi",
    ),
    ("Quai", "Quai", DEMANDE): ("Quai", "Quai", "Quai"),
    # Ce qui n'est pas exactement la forme, quelqu'un l'a tapé.
    ("Lot simulé 44444", "", JARRES): ("Lot simulé 44444", "", "Lot simulé 44444"),
    ("Lot simulé ABCD", "", JARRES): ("Lot simulé ABCD", "", "Lot simulé ABCD"),
    ("Lot simulé 4444 bis", "", JARRES): ("Lot simulé 4444 bis", "", "Lot simulé 4444 bis"),
    ("lot simulé 7777", "lot simulé 7777", JARRES): (
        "lot simulé 7777",
        "lot simulé 7777",
        "lot simulé 7777",
    ),
}


def test_un_nom_de_la_forme_du_simule_laisse_la_place_au_debut_de_la_demande(conn, client):
    ids = {cle: _lot(conn, *cle) for cle in NOMS}
    _rejouer(conn)

    for cle, attendu in NOMS.items():
        lu = conn.execute("SELECT nom, nom_propose FROM lots WHERE id = ?", (ids[cle],)).fetchone()
        assert (lu["nom"], lu["nom_propose"], _nom(client, ids[cle])) == attendu, cle
    # Le projet s'affiche par le début de sa demande partout : en-tête, Projets, recherche.
    a = ids[("Lot simulé 9cb4", "Lot simulé 9cb4", DEMANDE)]
    ligne = next(x for x in client.get("/api/lots").json()["lots"] if x["id"] == a)
    assert ligne["nom"] == DEBUT
    trouves = [
        r for r in client.get("/api/recherche?q=contenants").json()["resultats"] if r["id"] == a
    ]
    assert [r["titre"] for r in trouves] == [DEBUT]


def test_chaque_texte_d_un_projet_le_nomme_comme_il_se_nomme_aujourd_hui(conn, client):
    """Dans la cloche comme dans le journal, toute occurrence de la forme devient le nom d'aujourd'hui du projet, une
    fois, et tout .zip tiré d'elle le .zip de ce nom, quel que soit le nom du simulé que le texte porte : le nom proposé,
    le nom d'une première liste gardé après « Reproposer la liste », un nom d'avant le crayon. Un texte qui porte déjà le
    nom d'aujourd'hui ne change pas."""
    simule = _lot(conn, "Lot simulé 9cb4", "Lot simulé 9cb4")
    copie = _lot(conn, "Lot simulé 9cb4 (copie)", "Lot simulé 9cb4")
    renomme = _lot(conn, "Port de pêche", "Lot simulé 51a0")
    # Reproposé puis renommé au crayon : ses textes d'avant le crayon portent le nom de sa première liste, ni son nom
    # proposé (celui de la seconde) ni son nom.
    entrepot = _lot(conn, "Entrepôt du port", "Lot simulé e12b", besoin=LONGUE)
    # Une première liste du simulé, la seconde du vrai Claude, puis le crayon : aucun de ses noms n'a plus la forme.
    quai = _lot(conn, "Quai", "Jarres du port", besoin=JARRES)
    en_tete = _lot(conn, "Lot simulé 77aa — version finale", "Lot simulé 77aa")
    au_milieu = _lot(conn, "Mon Lot simulé 2222 à moi", "Lot simulé 2222")
    original = _lot(conn, "Lot simulé 5555", "Lot simulé 5555")
    copie_renommee = _lot(conn, "Quai du Lot simulé 5555", "Lot simulé 5555")
    tape = _lot(conn, "Lot simulé 44444", "", besoin=JARRES)
    # Reproposé puis renommé au crayon d'un nom qui n'est qu'un morceau de la forme de sa première liste.
    morceaux = [_lot(conn, nom, "Lot simulé e12b") for nom in ("Lot", "Lot simulé", "aed9")]
    for c, o in ((copie, simule), (copie_renommee, original)):
        conn.execute("UPDATE lots SET duplique_de_id = ? WHERE id = ?", (o, c))
    choisir = "1 objet : choisis une référence pour chacun"
    # (projet, type, titre, texte) d'avant : (titre, texte) d'aujourd'hui ; {nom} : le nom d'aujourd'hui du projet que
    # le texte nomme, {zip} : le .zip que son pack portera une fois refait.
    textes = {
        (simule, "references_pretes", "Looks prêts · Lot simulé 9cb4", choisir): (
            "Looks prêts · {nom}",
            "1 objet : choisis son look",
        ),
        (simule, "brief_valide", "Brief validé : Lot simulé 9cb4", "3 objets retenus."): (
            "Liste validée : {nom}",
            "3 objets retenus.",
        ),
        (simule, "objet_echec", "Amphore (Lot simulé 9cb4) a échoué", "Refaire"): (
            "Amphore ({nom}) a échoué",
            "Refaire",
        ),
        (simule, "objet_garde", "Amphore gardé", "dans Lot simulé 9cb4"): (
            "« Amphore » : objet gardé",
            "dans {nom}",
        ),
        (
            simule,
            "pack_pret",
            "Pack prêt · Lot simulé 9cb4",
            "Je ne sais pas encore · lot-simule-9cb4.zip · 16 Ko",
        ): ("Pack prêt · {nom}", "Je ne sais pas encore · {zip} · 16 Ko"),
        (
            simule,
            "pack_telecharge",
            "Pack téléchargé · Lot simulé 9cb4",
            "Godot · lot-simule-9cb4.zip",
        ): (
            "Pack téléchargé · {nom}",
            "Godot · {zip}",
        ),
        (copie, "references_pretes", "Looks prêts · Lot simulé 9cb4 (copie)", ""): (
            "Looks prêts · {nom}",
            "",
        ),
        (
            copie,
            "pack_pret",
            "Pack prêt · Lot simulé 9cb4 (copie)",
            "Unity · lot-simule-9cb4-copie.zip · 2 Ko",
        ): ("Pack prêt · {nom}", "Unity · {zip} · 2 Ko"),
        (copie, "lot_cree", "Lot Lot simulé 9cb4 (copie) créé", ""): ("Projet créé : {nom}", ""),
        (renomme, "references_pretes", "Looks prêts · Lot simulé 51a0", ""): (
            "Looks prêts · {nom}",
            "",
        ),
        (
            renomme,
            "pack_pret",
            "Pack prêt · Lot simulé 51a0",
            "Unreal · lot-simule-51a0.zip · 1 Ko",
        ): (
            "Pack prêt · {nom}",
            "Unreal · {zip} · 1 Ko",
        ),
        # Préparé après le crayon : il nomme déjà le projet et le .zip d'aujourd'hui.
        (renomme, "pack_pret", "Pack prêt · Port de pêche", "Godot · port-de-peche.zip · 19 Ko"): (
            "Pack prêt · {nom}",
            "Godot · {zip} · 19 Ko",
        ),
        (entrepot, "references_pretes", "Looks prêts · Lot simulé aed9", choisir): (
            "Looks prêts · {nom}",
            "1 objet : choisis son look",
        ),
        (
            entrepot,
            "pack_pret",
            "Pack prêt · Lot simulé aed9",
            "Je ne sais pas encore · lot-simule-aed9.zip · 16 Ko",
        ): ("Pack prêt · {nom}", "Je ne sais pas encore · {zip} · 16 Ko"),
        (entrepot, "brief_valide", "Brief validé : Lot simulé aed9", "1 objet retenu."): (
            "Liste validée : {nom}",
            "1 objet retenu.",
        ),
        (
            entrepot,
            "liste_proposee",
            "Liste proposée (simulée) : Lot simulé aed9",
            "6 objets classés et routés.",
        ): ("Liste proposée (simulée) : {nom}", "6 objets proposés."),
        (quai, "references_pretes", "Looks prêts · Lot simulé 4444", ""): (
            "Looks prêts · {nom}",
            "",
        ),
        # Un nom choisi au crayon qui contient la forme : un texte d'avant le crayon le prend, un texte qui le porte
        # déjà ne change pas.
        (en_tete, "references_pretes", "Looks prêts · Lot simulé 77aa", ""): (
            "Looks prêts · {nom}",
            "",
        ),
        (
            en_tete,
            "revue_prete",
            "1 objet à valider · Lot simulé 77aa — version finale",
            "Amphore",
        ): (
            "1 objet à valider · {nom}",
            "Amphore",
        ),
        (au_milieu, "references_pretes", "Looks prêts · Lot simulé 2222", ""): (
            "Looks prêts · {nom}",
            "",
        ),
        (au_milieu, "objet_echec", "Amphore (Mon Lot simulé 2222 à moi) a échoué", "Refaire"): (
            "Amphore ({nom}) a échoué",
            "Refaire",
        ),
        (
            au_milieu,
            "brief_valide",
            "Brief validé : Mon Lot simulé 2222 à moi",
            "3 objets retenus.",
        ): (
            "Liste validée : {nom}",
            "3 objets retenus.",
        ),
        (copie_renommee, "references_pretes", "Looks prêts · Lot simulé 5555 (copie)", ""): (
            "Looks prêts · {nom}",
            "",
        ),
        (copie_renommee, "revue_prete", "1 objet à valider · Quai du Lot simulé 5555", "Amphore"): (
            "1 objet à valider · {nom}",
            "Amphore",
        ),
        # Ce qui n'est pas exactement la forme, quelqu'un l'a tapé : rien ne change.
        (tape, "references_pretes", "Looks prêts · Lot simulé 44444", ""): (
            "Looks prêts · {nom}",
            "",
        ),
        # Un nom choisi au crayon qui n'est qu'un morceau de la forme (« Lot », « Lot simulé », « aed9 ») ne la garde
        # pas : un texte d'avant le crayon le prend aussi.
        **{
            (morceau, "references_pretes", "Looks prêts · Lot simulé aed9", choisir): (
                "Looks prêts · {nom}",
                "1 objet : choisis son look",
            )
            for morceau in morceaux
        },
    }
    # « Projet dupliqué : … » nomme le projet copié, pas sa copie.
    dupliques = {
        _evenement(conn, "lot_duplique", "Lot Lot simulé 9cb4 dupliqué", "", None, copie): simule,
        _evenement(
            conn, "lot_duplique", "Lot Lot simulé 5555 dupliqué", "", None, copie_renommee
        ): (original),
    }
    ids = {cle: _notification(conn, cle[0], cle[1], cle[2], cle[3]) for cle in textes}
    _rejouer(conn)

    for cle, (titre, texte) in textes.items():
        nom = _nom(client, cle[0])
        zip_ = f"{pack.nom_de_dossier(nom)}.zip"
        lu = _evt(conn, ids[cle])
        assert (lu["titre"], lu["texte"]) == (
            titre.format(nom=nom),
            texte.format(nom=nom, zip=zip_),
        ), cle
        # Une fois : jamais de nom doublé.
        assert "{nom}" not in titre or lu["titre"].count(nom) == 1, cle
    for evt_id, nomme in dupliques.items():
        assert _evt(conn, evt_id)["titre"] == f"Projet dupliqué : {_nom(client, nomme)}"
    assert _nom(client, original) == DEBUT
    # Le .zip d'aujourd'hui du projet reproposé puis renommé : le nom de dossier de son nom choisi.
    assert pack.nom_de_dossier(_nom(client, entrepot)) == "entrepot-du-port"
    # Rejouée, elle ne change rien de plus.
    premier = _instantane(conn)
    _rejouer(conn)
    assert _instantane(conn) == premier


def test_les_textes_et_les_liens_d_avant_disent_les_mots_d_aujourd_hui(conn):
    lot_id = _lot(conn, "Quai", "Quai")
    anciens = {
        (
            "tache_echec_final",
            "Tâche generer_ia en échec après 3 relances",
            "MeshyEnRetard: Meshy ne finit pas",
            f"/lots/{lot_id}/generation",
        ): (
            "Objet 3D par IA (Meshy) : en échec après 3 relances",
            "Meshy n'a pas encore livré l'objet",  # dit comme aujourd'hui, sans nom d'erreur
            f"/projets/{lot_id}/fabrication",
        ),
        ("tache_echec_final", "Tâche preparer_pack impossible", "RuntimeError: boom", None): (
            "Préparation du pack : impossible",
            "boom",
            None,
        ),
        ("revue_prete", "1 objet à valider · Quai", "Amphore", f"/lots/{lot_id}/revue?objet=4"): (
            "1 objet à valider · Quai",
            "Amphore",
            f"/projets/{lot_id}/validation?objet=4",
        ),
        ("revue_prete", f"Revue prête · lot {lot_id}", "", f"/lots/{lot_id}/revue"): (
            f"À valider · Projet n° {lot_id}",
            "",
            f"/projets/{lot_id}/validation",
        ),
        (
            "references_pretes",
            "Références prêtes · Quai",
            "1 objet : choisis une référence pour chacun",
            f"/lots/{lot_id}/references",
        ): ("Looks prêts · Quai", "1 objet : choisis son look", f"/projets/{lot_id}/look"),
        ("pack_pret", "Pack prêt · Quai", "Godot · quai.zip · 16 Ko", f"/lots/{lot_id}/jeu"): (
            "Pack prêt · Quai",
            "Godot · quai.zip · 16 Ko",
            f"/projets/{lot_id}/jeu",
        ),
        ("objet_retire", "Amphore retiré du projet", "", f"/lots/{lot_id}/generation?objet=4"): (
            "« Amphore » : objet retiré du projet",
            "",
            f"/projets/{lot_id}/fabrication?objet=4",
        ),
        ("tache_creee", "Tâche references_images créée", "File meshy.", None): (
            "Images du look (Meshy) : créé",
            "Ce travail attend son tour.",
            None,
        ),
        ("tache_progression", "finir_ia : prêt pour la revue", "100 %", None): (
            "Prêt à valider",
            "100 %",
            None,
        ),
        ("tache_progression", "fabriquer_code : génération : generators/amphore.py", "5 %", None): (
            "Construction par son script",
            "5 %",
            None,
        ),
        (
            "tache_progression",
            "references_variantes : Blender : 4 variantes à rendre",
            "10 %",
            None,
        ): (
            "Blender : 4 versions à dessiner",
            "10 %",
            None,
        ),
        ("tache_progression", "preparer_pack", "0 %", None): ("Préparation du pack", "0 %", None),
        (
            "tache_reprise",
            "Tâche finir_ia reprise après coupure",
            "Elle était en cours (verrou w-1) ; elle repart du début.",
            None,
        ): (
            "Finition d'un objet fait par IA (Blender) : repris après coupure",
            "Ce travail était en cours quand l'app s'est arrêtée ; il repart du début.",
            None,
        ),
        (
            "tache_remise_en_attente",
            "Tâche avis_ia remise en attente",
            "arrêt du worker avant la fin",
            None,
        ): (
            "Avis de l'IA (Claude) : remis en attente",
            "arrêt du travail de fond avant la fin",
            None,
        ),
        ("lot_cree", "Lot Quai créé", "", None): ("Projet créé : Quai", "", None),
        ("lot_duplique", "Lot Quai dupliqué", "", None): ("Projet dupliqué : Quai", "", None),
        ("brief_valide", "Brief validé : Quai", "3 objets retenus.", None): (
            "Liste validée : Quai",
            "3 objets retenus.",
            None,
        ),
        (
            "liste_proposee",
            "Liste proposée (simulée) : Quai",
            "6 objets classés et routés.",
            f"/lots/{lot_id}/brief",
        ): ("Liste proposée (simulée) : Quai", "6 objets proposés.", f"/projets/{lot_id}/objets"),
        ("objet_garde", "Amphore gardé", "dans Quai", None): (
            "« Amphore » : objet gardé",
            "dans Quai",
            None,
        ),
        ("objet_jete", "Caisse ferrée jeté", "motif : proportions", None): (
            "« Caisse ferrée » : objet jeté",
            "motif : proportions",
            None,
        ),
        (
            "script_detecte",
            "Script détecté : generators/tonneau.py",
            "Les objets « tonneau » à créer passent en voie code.",
            "/generateurs",
        ): (
            "Script détecté : generators/tonneau.py",
            "Les objets « tonneau » à créer se font maintenant par script.",
            None,
        ),
        (
            "objet_pret",
            "Prêt pour la revue : Amphore",
            "ROM_PROP_Amphore_A",
            f"/lots/{lot_id}/generation",
        ): ("Prêt à valider : Amphore", "ROM_PROP_Amphore_A", f"/projets/{lot_id}/fabrication"),
        # Ce que l'app d'aujourd'hui écrit ne bouge pas.
        ("objet_garde", "Amphore gardée", "dans Quai", f"/projets/{lot_id}/validation"): (
            "Amphore gardée",
            "dans Quai",
            f"/projets/{lot_id}/validation",
        ),
        ("tache_creee", "Préparation du pack : créé", "Ce travail attend son tour.", None): (
            "Préparation du pack : créé",
            "Ce travail attend son tour.",
            None,
        ),
    }
    ids = {cle: _evenement(conn, cle[0], cle[1], cle[2], cle[3], lot_id) for cle in anciens}
    raisons = {
        _objet(conn, lot_id, "A", "ia", "Voie choisie à la main"): "Fait par IA, à ta demande",
        _objet(
            conn,
            lot_id,
            "B",
            "a_creer",
            "Aucune règle de routage ne s'applique : à écrire avec Claude Code, ou passer en voie IA",
        ): "Aucun script ne sait le construire : fais-le écrire par Claude Code, ou passe-le par IA",
        _objet(
            conn,
            lot_id,
            "C",
            "a_creer",
            "2 pièces, dont « fût » sans générateur : à écrire avec Claude Code, ou passer en voie IA",
        ): "Aucun script ne sait construire « fût » : fais-le écrire par Claude Code, ou passe l'objet par IA",
        _objet(conn, lot_id, "D", "code", "Un script sait le construire d'un seul tenant"): (
            "Un script sait le construire"
        ),
        _objet(conn, lot_id, "E", "ia", "Fait par IA, d'un seul tenant"): "Fait par IA",
    }
    tache = db.inserer(
        conn,
        "taches",
        {
            "type": "references_images",
            "file": "meshy",
            "etat": "echouee",
            "erreur": "le lot n'a pas de style : choisis-en un dans le Brief",
            "cree_le": "2026-12-10T09:12:00Z",
        },
    )
    _rejouer(conn)

    for cle, attendu in anciens.items():
        assert tuple(_evt(conn, ids[cle]).values()) == attendu, cle
    for objet_id, raison in raisons.items():
        lue = conn.execute("SELECT raison_voie FROM objets WHERE id = ?", (objet_id,)).fetchone()
        assert lue["raison_voie"] == raison
    erreur = conn.execute("SELECT erreur FROM taches WHERE id = ?", (tache,)).fetchone()["erreur"]
    assert erreur == "le projet n'a pas de style : choisis-en un à l'étape Objets"

    # Rejouée, elle ne change plus rien.
    avant = conn.execute("SELECT id, titre, texte, lien FROM evenements ORDER BY id").fetchall()
    _rejouer(conn)
    assert (
        conn.execute("SELECT id, titre, texte, lien FROM evenements ORDER BY id").fetchall()
        == avant
    )
    # Le journal d'une tâche d'avant se lit comme celui d'un travail d'aujourd'hui : sa création, telle que l'app
    # l'écrit maintenant, sans le mot « tâche ».
    aujourd_hui = taches.creer_tache(conn, "references_images", "meshy")
    cree = conn.execute(
        "SELECT titre, texte FROM evenements WHERE tache_id = ? AND type = 'tache_creee'",
        (aujourd_hui,),
    ).fetchone()
    d_avant = anciens[("tache_creee", "Tâche references_images créée", "File meshy.", None)]
    assert (cree["titre"], cree["texte"]) == d_avant[:2]


def test_une_tache_en_echec_d_avant_se_dit_sans_nom_d_erreur(conn):
    lot_id = _lot(conn, "Quai", "Quai")
    cas = {
        ("tache_echec_final", "MeshyEnRetard: Meshy ne finit pas (délai dépassé)"): (
            "Meshy a mis trop de temps (délai dépassé)"
        ),
        (
            "tache_echec_final",
            "RuntimeError: Blender a planté",
        ): "Blender s'est arrêté sur une erreur",
        # Les mots retirés, comme dans l'erreur gardée avec la tâche.
        ("tache_echec_final", "le lot n'a pas de style : choisis-en un dans le Brief"): (
            "le projet n'a pas de style : choisis-en un à l'étape Objets"
        ),
        ("tache_echec_final", "objet 3D de Meshy introuvable : relance sa génération"): (
            "l'objet 3D reçu de Meshy est introuvable : refais l'objet"
        ),
        ("tache_echec_final", "images de référence impossibles : Meshy refuse"): (
            "images du look impossibles : Meshy refuse"
        ),
        # Au journal de la tâche, chaque tentative.
        (
            "tache_relancee",
            "Tentative 1 échouée : MeshyEnRetard: lent. Nouvelle tentative dans 5 s.",
        ): (
            "Tentative 1 échouée : Meshy n'a pas encore livré l'objet. Nouvelle tentative dans 5 s."
        ),
        (
            "tache_relancee",
            "Tentative 2 échouée : RuntimeError: Blender a planté. Nouvelle tentative dans 10 s.",
        ): (
            "Tentative 2 échouée : Blender s'est arrêté sur une erreur. Nouvelle tentative dans 10 s."
        ),
    }
    ids = {
        cle: _notification(conn, lot_id, cle[0], "Tâche generer_ia impossible", cle[1])
        for cle in cas
    }
    # Le texte brut reste avec sa tâche : le repli « Détails » d'un objet en échec le montre.
    brut = "MeshyEnRetard: Meshy ne finit pas (délai dépassé)"
    tache = db.inserer(
        conn,
        "taches",
        {
            "type": "generer_ia",
            "file": "meshy",
            "etat": "echouee",
            "erreur": brut,
            "cree_le": "2026-12-10T09:12:00Z",
        },
    )
    _rejouer(conn)

    assert {cle: _evt(conn, i)["texte"] for cle, i in ids.items()} == cas
    assert (
        conn.execute("SELECT erreur FROM taches WHERE id = ?", (tache,)).fetchone()["erreur"]
        == brut
    )


def test_le_debut_de_la_demande_se_dit_comme_l_en_tete_le_montre(conn, client):
    lot_id = _lot(conn, "Lot simulé 6666", "Lot simulé 6666")
    # Une demande qui commence et finit par des espaces insécables.
    conn.execute(
        "UPDATE lots SET besoin = ? WHERE id = ?", ("\u00a0Des jarres en terre\u202f", lot_id)
    )
    looks = _notification(conn, lot_id, "references_pretes", "Looks prêts · Lot simulé 6666")
    _rejouer(conn)

    assert _nom(client, lot_id) == "Des jarres en terre"
    assert _evt(conn, looks)["titre"] == "Looks prêts · Des jarres en terre"


def _instantane(conn) -> dict:
    """Chaque ligne de chaque table, hors la table des migrations."""
    tables = [
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "AND name <> 'migrations'"
        )
    ]
    return {
        t: sorted(repr(r) for r in conn.execute(f'SELECT * FROM "{t}"').fetchall()) for t in tables
    }


def test_un_second_passage_ne_change_rien(conn):
    simule = _lot(conn, "Lot simulé 9cb4", "Lot simulé 9cb4")
    copie = _lot(conn, "Lot simulé 9cb4 (copie)", "Lot simulé 9cb4")
    conn.execute("UPDATE lots SET duplique_de_id = ? WHERE id = ?", (simule, copie))
    au_crayon = _lot(conn, "Mon Lot simulé 2222 à moi", "Lot simulé 2222")
    en_tete = _lot(conn, "Lot simulé 77aa — version finale", "Lot simulé 77aa")
    sans_nom = _lot(conn, "", "Lot simulé abcd")
    for lot_id, nom in (
        (simule, "Lot simulé 9cb4"),
        (copie, "Lot simulé 9cb4 (copie)"),
        (au_crayon, "Lot simulé 2222"),
    ):
        _notification(
            conn,
            lot_id,
            "references_pretes",
            f"Références prêtes · {nom}",
            "1 objet : choisis une référence pour chacun",
        )
        _notification(
            conn,
            lot_id,
            "pack_pret",
            f"Pack prêt · {nom}",
            f"Godot · {pack.nom_de_dossier(nom)}.zip · 1 Ko",
        )
    _notification(
        conn, au_crayon, "revue_prete", "1 objet à valider · Mon Lot simulé 2222 à moi", "Amphore"
    )
    _notification(conn, en_tete, "references_pretes", "Looks prêts · Lot simulé 77aa")
    _notification(conn, sans_nom, "revue_prete", "Revue prête · lot 5")
    _evenement(conn, "lot_duplique", "Lot Lot simulé 9cb4 dupliqué", "", None, copie)
    _notification(
        conn, simule, "tache_echec_final", "Tâche generer_ia impossible", "MeshyEnRetard: lent"
    )
    _evenement(
        conn,
        "tache_relancee",
        "Tâche finir_ia relancée",
        "Tentative 1 échouée : RuntimeError: Blender a planté. Nouvelle tentative dans 5 s.",
        None,
        simule,
    )
    _rejouer(conn)
    premier = _instantane(conn)
    assert premier["lots"] and premier["evenements"]

    _rejouer(conn)
    assert _instantane(conn) == premier


def test_la_migration_ne_change_que_des_donnees(conn):
    """Elle passe deux fois quand le banc rouvre une base d'avant : aucune table ni colonne n'y naît, ni par son .sql
    ni par sa suite en Python."""
    sql = next(f for v, _, f in db.lister_migrations() if v == MIGRATION).read_text(
        encoding="utf-8"
    )
    instructions = [i.upper() for i in db._decouper(sql)]
    assert instructions and all(
        i.startswith(("UPDATE", "WITH"))
        and "CREATE " not in i
        and "ALTER " not in i
        and "DROP " not in i
        for i in instructions
    )
    schema = conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
    _rejouer(conn)
    assert (
        conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall() == schema
    )


def test_une_base_s_ouvre_sans_le_code_de_la_fabrication(tmp_path):
    """La migration 22 n'importe que ce dont elle a besoin : là où le code de la fabrication (`pipeline`, souvent dans
    Blender) ne s'importe pas, une base neuve s'ouvre et reçoit toutes ses migrations."""
    base = tmp_path / "atelier.db"
    code = (
        "import sys\n"
        "sys.modules['pipeline'] = None  # « import pipeline » échoue, comme sans le code de la fabrication\n"
        "from pathlib import Path\n"
        "from api import db\n"
        f"db.initialiser(Path({str(base)!r}))\n"
    )
    racine = Path(__file__).resolve().parents[2]
    r = subprocess.run(
        [sys.executable, "-c", code],
        check=False,
        cwd=racine,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stderr
    conn = db.connexion(base)
    try:
        assert MIGRATION in db.versions_appliquees(conn)
    finally:
        conn.close()


# --- La 024 : la règle de la 22 rejouée, pour une base qui a reçu une 22 d'essai ------------------------------------


def _rejouer_la_024(conn) -> list[int]:
    """La 024 repasse, comme sur une base qui ne l'a pas encore reçue ; la 22 reste consignée."""
    conn.execute("DELETE FROM migrations WHERE version = ?", (REJOUEE,))
    return db.appliquer_migrations(conn)


def test_une_base_qui_a_recu_une_22_d_essai_prend_la_regle_d_aujourd_hui(conn, client):
    """Une 22 d'essai, consignée, ne repasse jamais : la 024 donne la règle d'aujourd'hui aux textes qu'elle a laissés,
    quelle que soit la version poussée qui les a écrits."""
    # Reproposé puis renommé au crayon : une 22 d'essai a effacé son nom proposé, et laissé ses textes d'avant le crayon
    # au nom de sa première liste.
    entrepot = _lot(conn, "Entrepôt du port", "", besoin=LONGUE)
    # Reproposé : une 22 d'essai plus ancienne ne connaissait que le nom proposé, et lui a laissé pour nom celui de sa
    # première liste.
    repropose = _lot(conn, "Lot simulé 8ea4", "")
    # Renommé au crayon d'un morceau de la forme : la 22 qui découpait les textes sur le nom y laissait la forme.
    morceau = _lot(conn, "Lot", "")
    choisir = "1 objet : choisis son look"
    textes = {
        (entrepot, "references_pretes", "Looks prêts · Lot simulé aed9", choisir): (
            "Looks prêts · Entrepôt du port",
            choisir,
        ),
        (entrepot, "brief_valide", "Liste validée : Lot simulé aed9", "1 objet retenu."): (
            "Liste validée : Entrepôt du port",
            "1 objet retenu.",
        ),
        (
            entrepot,
            "pack_pret",
            "Pack prêt · Lot simulé aed9",
            "Je ne sais pas encore · lot-simule-aed9.zip · 16 Ko",
        ): (
            "Pack prêt · Entrepôt du port",
            "Je ne sais pas encore · entrepot-du-port.zip · 16 Ko",
        ),
        (repropose, "references_pretes", "Looks prêts · Lot simulé 8ea4", choisir): (
            f"Looks prêts · {DEBUT}",
            choisir,
        ),
        (morceau, "references_pretes", "Looks prêts · Lot simulé aed9", choisir): (
            "Looks prêts · Lot",
            choisir,
        ),
    }
    ids = {cle: _notification(conn, *cle) for cle in textes}
    assert MIGRATION in db.versions_appliquees(conn)

    assert _rejouer_la_024(conn) == [REJOUEE]
    for cle, attendu in textes.items():
        lu = _evt(conn, ids[cle])
        assert (lu["titre"], lu["texte"]) == attendu, cle
    assert [_nom(client, i) for i in (entrepot, repropose, morceau)] == [
        "Entrepôt du port",
        DEBUT,
        "Lot",
    ]


def test_le_journal_qu_une_22_d_essai_ecrivait_finit_comme_la_22_d_aujourd_hui_le_dit(conn):
    """Le .sql des 22 d'essai de 450aed9, 2062fa9 et b0165dc nommait le travail dans le titre de son journal (« Tâche
    « Images du look (Meshy) » créée ») et disait sa création et sa reprise à sa façon. La 024 les dit exactement comme
    la 22 d'aujourd'hui dit les textes de l'app d'avant qu'ils remplaçaient ; rejouée, elle ne change plus rien.
    """
    lot_id = _lot(conn, "Quai", "Quai")
    # (type, (titre, texte) de l'app d'avant, (titre, texte) qu'une 22 d'essai en avait fait)
    paires = [
        (
            "tache_creee",
            ("Tâche references_images créée", "File meshy."),
            ("Tâche « Images du look (Meshy) » créée", "Elle attend son tour."),
        ),
        (
            "tache_reprise",
            (
                "Tâche finir_ia reprise après coupure",
                "Elle était en cours (verrou w-1) ; elle repart du début.",
            ),
            (
                "Tâche « Finition d'un objet fait par IA (Blender) » reprise après coupure",
                "Elle était en cours quand l'app s'est arrêtée ; elle repart du début.",
            ),
        ),
        (
            "tache_echec_final",
            ("Tâche generer_ia en échec après 3 relances", "MeshyEnRetard: Meshy ne finit pas"),
            (
                "Tâche « Objet 3D par IA (Meshy) » en échec après 3 relances",
                "MeshyEnRetard: Meshy ne finit pas",
            ),
        ),
        (
            "tache_relancee",
            ("Tâche avis_ia relancée à la main", ""),
            ("Tâche « Avis de l'IA (Claude) » relancée à la main", ""),
        ),
        (
            "tache_remise_en_attente",
            ("Tâche preparer_pack remise en attente", "arrêt du worker avant la fin"),
            (
                "Tâche « Préparation du pack » remise en attente",
                "arrêt du travail de fond avant la fin",
            ),
        ),
        # Les travaux de test, que l'essai nommait « Tâche de test ».
        (
            "tache_debutee",
            ("Tâche echec démarrée", ""),
            ("Tâche « Tâche de test (échoue exprès) » démarrée", ""),
        ),
        (
            "tache_terminee",
            ("Tâche attendre terminée", ""),
            ("Tâche « Tâche de test (attend) » terminée", ""),
        ),
    ]
    ids = [
        (_evenement(conn, t, *avant, None, lot_id), _evenement(conn, t, *essai, None, lot_id))
        for t, avant, essai in paires
    ]
    # La 22 d'aujourd'hui dit les textes de l'app d'avant ; ceux d'une 22 d'essai, elle ne les reconnaît pas.
    _rejouer(conn)
    assert all(_evt(conn, essai)["titre"].startswith("Tâche « ") for _, essai in ids)

    assert _rejouer_la_024(conn) == [REJOUEE]
    for (avant, essai), (t, _, _) in zip(ids, paires, strict=True):
        assert _evt(conn, essai) == _evt(conn, avant), t
    assert [_evt(conn, avant)["titre"] for avant, _ in ids] == [
        "Images du look (Meshy) : créé",
        "Finition d'un objet fait par IA (Blender) : repris après coupure",
        "Objet 3D par IA (Meshy) : en échec après 3 relances",
        "Avis de l'IA (Claude) : relancé à la main",
        "Préparation du pack : remis en attente",
        "Travail de test (échoue exprès) : démarré",
        "Travail de test (attend) : terminé",
    ]
    # Rejouée, elle ne change plus rien.
    apres = _instantane(conn)
    _rejouer_la_024(conn)
    assert _instantane(conn) == apres


def test_la_024_ne_change_rien_a_une_base_neuve_ni_a_une_base_passee_par_la_22_d_aujourd_hui(conn):
    # Neuve : toutes ses migrations viennent de passer, la 024 comprise.
    assert REJOUEE in db.versions_appliquees(conn)
    neuve = _instantane(conn)
    assert _rejouer_la_024(conn) == [REJOUEE]
    assert _instantane(conn) == neuve
    # Une base d'avant, chaque forme de nom avec ses textes, passée par la 22 d'aujourd'hui : aucune cellule ne change.
    for nom, propose, demande in NOMS:
        lot_id = _lot(conn, nom, propose, demande)
        for d_avant in {nom, propose} - {""}:
            _notification(
                conn,
                lot_id,
                "references_pretes",
                f"Références prêtes · {d_avant}",
                "1 objet : choisis une référence pour chacun",
            )
            _notification(
                conn,
                lot_id,
                "pack_pret",
                f"Pack prêt · {d_avant}",
                f"Godot · {pack.nom_de_dossier(d_avant)}.zip · 1 Ko",
            )
        _notification(
            conn, lot_id, "tache_echec_final", "Tâche generer_ia impossible", "MeshyEnRetard: lent"
        )
    _rejouer(conn)
    migree = _instantane(conn)
    assert _rejouer_la_024(conn) == [REJOUEE]
    assert _instantane(conn) == migree
