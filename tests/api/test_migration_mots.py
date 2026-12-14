"""La migration 022 : une base laissée par l'app d'avant parle avec les mots d'aujourd'hui.

Ses textes, ses liens et les noms que Claude simulé donnait d'office sont réécrits ; ce que l'app d'aujourd'hui écrit,
et le texte brut d'une erreur d'avant, ne bougent pas. Elle se rejoue sans rien changer de plus.
"""

from __future__ import annotations

from api import db
from api.services import lots as lots_svc

MIGRATION = 22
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


def test_les_noms_donnes_d_office_par_le_simule_laissent_la_place_a_la_demande(conn, client):
    a = _lot(conn, "Lot simulé 9cb4", "Lot simulé 9cb4")
    b = _lot(conn, "Port de pêche", "Lot simulé 51a0")
    copie = _lot(conn, "Lot simulé 9cb4 (copie)", "Lot simulé 9cb4")
    longue = _lot(conn, "Lot simulé 77aa", "Lot simulé 77aa", besoin=LONGUE)
    choisi = _lot(conn, "Quai", "Quai")
    looks = _evenement(
        conn,
        "references_pretes",
        "Looks prêts · Lot simulé 9cb4",
        "2 objets : choisis une référence pour chacun",
        f"/lots/{a}/references",
        a,
        1,
    )
    ancien_nom_de_b = _evenement(
        conn, "references_pretes", "Looks prêts · Lot simulé 51a0", "", None, b, 1
    )
    copie_creee = _evenement(conn, "lot_cree", "Lot Lot simulé 9cb4 (copie) créé", "", None, copie)
    pack_pret = _evenement(
        conn,
        "pack_pret",
        "Pack prêt · Lot simulé 9cb4",
        "Je ne sais pas encore · lot-simule-9cb4.zip · 16 Ko",
        f"/lots/{a}/jeu",
        a,
        1,
    )
    _rejouer(conn)

    noms = {
        i: conn.execute("SELECT nom, nom_propose FROM lots WHERE id = ?", (i,)).fetchone()
        for i in (a, b, copie, longue, choisi)
    }
    assert noms[a] == {"nom": "", "nom_propose": ""}
    assert noms[b] == {"nom": "Port de pêche", "nom_propose": ""}
    assert noms[copie] == {"nom": f"{DEBUT} (copie)", "nom_propose": ""}
    assert noms[longue]["nom"] == "" and noms[choisi] == {"nom": "Quai", "nom_propose": "Quai"}
    # Le projet s'affiche par le début de sa demande, partout : en-tête, Projets, recherche.
    assert client.get(f"/api/lots/{a}").json()["nom"] == DEBUT
    assert client.get(f"/api/lots/{longue}").json()["nom"] == lots_svc.nom_provisoire(LONGUE)
    ligne = next(x for x in client.get("/api/lots").json()["lots"] if x["id"] == a)
    assert ligne["nom"] == DEBUT
    trouves = [
        r for r in client.get("/api/recherche?q=contenants").json()["resultats"] if r["id"] == a
    ]
    assert [r["titre"] for r in trouves] == [DEBUT]
    # Ses notifications et son journal le nomment ainsi ; le nom choisi au crayon reste.
    assert _evt(conn, looks) == {
        "titre": f"Looks prêts · {DEBUT}",
        "texte": "2 objets : choisis un look pour chacun",
        "lien": f"/projets/{a}/look",
    }
    assert _evt(conn, ancien_nom_de_b)["titre"] == "Looks prêts · Port de pêche"
    assert _evt(conn, copie_creee)["titre"] == f"Projet créé : {DEBUT} (copie)"
    # La notification d'un pack préparé avant nomme le projet d'aujourd'hui ; le fichier garde son nom tant que le
    # pack n'est pas refait.
    assert _evt(conn, pack_pret) == {
        "titre": f"Pack prêt · {DEBUT}",
        "texte": "Je ne sais pas encore · lot-simule-9cb4.zip · 16 Ko",
        "lien": f"/projets/{a}/jeu",
    }


def test_les_textes_et_les_liens_d_avant_disent_les_mots_d_aujourd_hui(conn):
    lot_id = _lot(conn, "Quai", "Quai")
    anciens = {
        (
            "tache_echec_final",
            "Tâche generer_ia en échec après 3 relances",
            "MeshyEnRetard: Meshy ne finit pas",
            f"/lots/{lot_id}/generation",
        ): (
            "Tâche « Objet 3D par IA (Meshy) » en échec après 3 relances",
            "MeshyEnRetard: Meshy ne finit pas",  # le texte brut d'une erreur d'avant reste tel quel
            f"/projets/{lot_id}/fabrication",
        ),
        ("tache_echec_final", "Tâche preparer_pack impossible", "RuntimeError: boom", None): (
            "Tâche « Préparation du pack » impossible",
            "RuntimeError: boom",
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
            "Tâche « Images du look (Meshy) » créée",
            "Elle attend son tour.",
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
            "Tâche « Finition d'un objet fait par IA (Blender) » reprise après coupure",
            "Elle était en cours quand l'app s'est arrêtée ; elle repart du début.",
            None,
        ),
        (
            "tache_remise_en_attente",
            "Tâche avis_ia remise en attente",
            "arrêt du worker avant la fin",
            None,
        ): (
            "Tâche « Avis de l'IA (Claude) » remise en attente",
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
        ("tache_creee", "Tâche « Préparation du pack » créée", "Elle attend son tour.", None): (
            "Tâche « Préparation du pack » créée",
            "Elle attend son tour.",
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


def test_la_migration_ne_change_que_des_donnees():
    """Elle passe deux fois quand le banc rouvre une base d'avant : aucune table ni colonne n'y naît."""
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
