"""La migration 022 : une base laissée par l'app d'avant parle avec les mots d'aujourd'hui.

Ses textes, ses liens et les noms que Claude simulé donnait d'office sont réécrits, le texte d'une tâche en échec se
dit en clair ; ce que l'app d'aujourd'hui écrit, et un nom choisi au crayon, ne bougent pas. Elle se rejoue sans rien
changer de plus.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from api import db
from api.services import lots as lots_svc
from api.services import pack, taches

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
    # La notification d'un pack préparé avant nomme le projet d'aujourd'hui, et le .zip qu'il portera une fois refait.
    assert _evt(conn, pack_pret) == {
        "titre": f"Pack prêt · {DEBUT}",
        "texte": f"Je ne sais pas encore · {pack.nom_de_dossier(DEBUT)}.zip · 16 Ko",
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


def _notification(conn, lot_id: int, type_: str, titre: str, texte: str = "") -> int:
    return _evenement(conn, type_, titre, texte, None, lot_id, 1)


def _nom(client, lot_id: int) -> str:
    """Le nom du projet tel que son en-tête le montre."""
    return client.get(f"/api/lots/{lot_id}").json()["nom"]


def test_un_nom_choisi_au_crayon_reste_tel_quel_meme_quand_il_commence_par_le_nom_propose(
    conn, client
):
    # Seul un nom donné par le simulé change : le nom proposé, ce nom suivi d'une ou plusieurs « (copie) », un nom vide.
    choisi = _lot(conn, "Lot simulé 77aa — version finale", "Lot simulé 77aa")
    deux_copies = _lot(conn, "Lot simulé 9cb4 (copie) (copie)", "Lot simulé 9cb4")
    sans_nom = _lot(conn, "", "Lot simulé abcd")
    avant_le_crayon = _notification(
        conn, choisi, "references_pretes", "Looks prêts · Lot simulé 77aa"
    )
    apres_le_crayon = _notification(
        conn,
        choisi,
        "revue_prete",
        "1 objet à valider · Lot simulé 77aa — version finale",
        "Amphore",
    )
    de_la_copie = _notification(
        conn,
        deux_copies,
        "revue_prete",
        "1 objet à valider · Lot simulé 9cb4 (copie) (copie)",
        "Amphore",
    )
    du_sans_nom = _notification(
        conn, sans_nom, "references_pretes", "Looks prêts · Lot simulé abcd"
    )
    _rejouer(conn)

    assert _nom(client, choisi) == "Lot simulé 77aa — version finale"
    assert _nom(client, deux_copies) == f"{DEBUT} (copie) (copie)"
    assert _nom(client, sans_nom) == DEBUT
    # Ses notifications le nomment comme il se nomme aujourd'hui.
    assert _evt(conn, avant_le_crayon)["titre"] == "Looks prêts · Lot simulé 77aa — version finale"
    assert (
        _evt(conn, apres_le_crayon)["titre"]
        == "1 objet à valider · Lot simulé 77aa — version finale"
    )
    assert _evt(conn, de_la_copie)["titre"] == f"1 objet à valider · {DEBUT} (copie) (copie)"
    assert _evt(conn, du_sans_nom)["titre"] == f"Looks prêts · {DEBUT}"


def test_un_nom_de_la_forme_du_simule_vient_toujours_de_lui(conn, client):
    # « Reproposer la liste » : l'app d'avant ne nommait qu'un projet sans nom ; il gardait le nom de sa première liste,
    # et son nom proposé était celui de la seconde. Sa copie prenait ce nom suivi de « (copie) », et le même nom
    # proposé ; une copie dont la demande a changé ensuite reçoit le nom proposé d'une autre liste.
    repropose = _lot(conn, "Lot simulé 8ea4", "Lot simulé 8b87", besoin=LONGUE)
    copie = _lot(conn, "Lot simulé 8ea4 (copie)", "Lot simulé 8b87", besoin=LONGUE)
    copie_changee = _lot(
        conn, "Lot simulé 8ea4 (copie)", "Lot simulé 8af5", besoin="Trois amphores et un étal"
    )
    for i in (copie, copie_changee):
        conn.execute("UPDATE lots SET duplique_de_id = ? WHERE id = ?", (repropose, i))
    # Le nom de la première liste, gardé quand la suivante est venue du vrai Claude.
    reel = _lot(conn, "Lot simulé 4444", "Jarres du port", besoin="Des jarres")
    # Ce qui n'est pas exactement la forme du simulé, quelqu'un l'a tapé : cela reste.
    tapes = ["Lot simulé 44444", "Lot simulé ABCD", "Lot simulé 4444 bis"]
    au_crayon = [_lot(conn, nom, "", besoin="Des jarres") for nom in tapes]
    textes = {
        "looks": _notification(
            conn, repropose, "references_pretes", "Looks prêts · Lot simulé 8ea4"
        ),
        "liste": _evenement(
            conn,
            "liste_proposee",
            "Liste proposée (simulée) : Lot simulé 8ea4",
            "6 objets classés et routés.",
            None,
            repropose,
        ),
        "looks de la copie": _notification(
            conn, copie, "references_pretes", "Looks prêts · Lot simulé 8ea4 (copie)"
        ),
        "copie faite": _evenement(
            conn, "lot_duplique", "Lot Lot simulé 8ea4 dupliqué", "", None, copie
        ),
        "pack de la copie": _notification(
            conn,
            copie,
            "pack_pret",
            "Pack prêt · Lot simulé 8ea4 (copie)",
            "Godot · lot-simule-8ea4-copie.zip · 16 Ko",
        ),
        "liste de la copie changée": _evenement(
            conn,
            "liste_proposee",
            "Liste proposée (simulée) : Lot simulé 8ea4 (copie)",
            "",
            None,
            copie_changee,
        ),
        "looks du réel": _notification(
            conn, reel, "references_pretes", "Looks prêts · Lot simulé 4444"
        ),
        "tapé": _notification(
            conn, au_crayon[0], "references_pretes", "Looks prêts · Lot simulé 44444"
        ),
    }
    _rejouer(conn)

    debut = lots_svc.nom_provisoire(LONGUE)
    assert _nom(client, repropose) == debut
    assert _nom(client, copie) == f"{debut} (copie)"
    assert _nom(client, copie_changee) == "Trois amphores et un étal (copie)"
    assert _nom(client, reel) == "Des jarres"
    assert [_nom(client, i) for i in au_crayon] == tapes
    # Ses notifications et son journal le nomment comme il se nomme aujourd'hui, une fois, mot pour mot.
    assert {quoi: _evt(conn, i)["titre"] for quoi, i in textes.items()} == {
        "looks": f"Looks prêts · {debut}",
        "liste": f"Liste proposée (simulée) : {debut}",
        "looks de la copie": f"Looks prêts · {debut} (copie)",
        "copie faite": f"Projet dupliqué : {debut}",
        "pack de la copie": f"Pack prêt · {debut} (copie)",
        "liste de la copie changée": "Liste proposée (simulée) : Trois amphores et un étal (copie)",
        "looks du réel": "Looks prêts · Des jarres",
        "tapé": "Looks prêts · Lot simulé 44444",
    }
    assert _evt(conn, textes["pack de la copie"])["texte"] == (
        f"Godot · {pack.nom_de_dossier(f'{debut} (copie)')}.zip · 16 Ko"
    )
    # Rejouée, elle ne change rien de plus.
    premier = _instantane(conn)
    _rejouer(conn)
    assert _instantane(conn) == premier


def test_aucune_notification_ne_double_un_nom(conn, client):
    # Un nom choisi au crayon qui reprend le nom proposé au milieu : ce qui le porte déjà ne change pas.
    choisi = "Mon Lot simulé 2222 à moi"
    lot_id = _lot(conn, choisi, "Lot simulé 2222")
    avant = _notification(conn, lot_id, "references_pretes", "Looks prêts · Lot simulé 2222")
    apres = [
        _notification(conn, lot_id, "revue_prete", f"1 objet à valider · {choisi}", "Amphore"),
        _notification(conn, lot_id, "objet_echec", f"Amphore ({choisi}) a échoué", "Refaire"),
        _evenement(
            conn, "brief_valide", f"Brief validé : {choisi}", "3 objets retenus.", None, lot_id
        ),
    ]
    # La copie d'un projet nommé par le simulé, renommée au crayon : « Projet dupliqué » nomme le projet copié.
    original = _lot(conn, "Lot simulé 5555", "Lot simulé 5555")
    copie = _lot(conn, "Quai du Lot simulé 5555", "Lot simulé 5555")
    conn.execute("UPDATE lots SET duplique_de_id = ? WHERE id = ?", (original, copie))
    dupliquee = _evenement(conn, "lot_duplique", "Lot Lot simulé 5555 dupliqué", "", None, copie)
    copie_avant = _notification(
        conn, copie, "references_pretes", "Looks prêts · Lot simulé 5555 (copie)"
    )
    copie_apres = _notification(
        conn, copie, "revue_prete", "1 objet à valider · Quai du Lot simulé 5555", "Amphore"
    )
    _rejouer(conn)

    assert _nom(client, lot_id) == choisi and _nom(client, copie) == "Quai du Lot simulé 5555"
    assert _evt(conn, avant)["titre"] == f"Looks prêts · {choisi}"
    assert [_evt(conn, i)["titre"] for i in apres] == [
        f"1 objet à valider · {choisi}",
        f"Amphore ({choisi}) a échoué",
        f"Liste validée : {choisi}",
    ]
    assert _evt(conn, dupliquee)["titre"] == f"Projet dupliqué : {_nom(client, original)}"
    assert _evt(conn, copie_avant)["titre"] == "Looks prêts · Quai du Lot simulé 5555"
    assert _evt(conn, copie_apres)["titre"] == "1 objet à valider · Quai du Lot simulé 5555"


def test_un_pack_d_avant_nomme_le_zip_qu_il_portera_une_fois_refait(conn, client):
    simule = _lot(conn, "Lot simulé 9cb4", "Lot simulé 9cb4")
    copie = _lot(conn, "Lot simulé 9cb4 (copie)", "Lot simulé 9cb4")
    renomme = _lot(conn, "Port de pêche", "Lot simulé 51a0")
    evenements = {
        (
            "pack_pret",
            "Pack prêt · Lot simulé 9cb4",
            "Je ne sais pas encore · lot-simule-9cb4.zip · 16 Ko",
            simule,
        ): (
            "Pack prêt · {nom}",
            "Je ne sais pas encore · {zip} · 16 Ko",
        ),
        (
            "pack_telecharge",
            "Pack téléchargé · Lot simulé 9cb4",
            "Godot · lot-simule-9cb4.zip",
            simule,
        ): (
            "Pack téléchargé · {nom}",
            "Godot · {zip}",
        ),
        (
            "pack_pret",
            "Pack prêt · Lot simulé 9cb4 (copie)",
            "Unity · lot-simule-9cb4-copie.zip · 2 Ko",
            copie,
        ): (
            "Pack prêt · {nom}",
            "Unity · {zip} · 2 Ko",
        ),
        # Préparé avant le crayon, puis après : celui d'après nomme déjà le .zip d'aujourd'hui.
        (
            "pack_pret",
            "Pack prêt · Lot simulé 51a0",
            "Unreal · lot-simule-51a0.zip · 1 Ko",
            renomme,
        ): (
            "Pack prêt · {nom}",
            "Unreal · {zip} · 1 Ko",
        ),
        ("pack_pret", "Pack prêt · Port de pêche", "Godot · port-de-peche.zip · 19 Ko", renomme): (
            "Pack prêt · {nom}",
            "Godot · {zip} · 19 Ko",
        ),
    }
    ids = {cle: _notification(conn, cle[3], cle[0], cle[1], cle[2]) for cle in evenements}
    _rejouer(conn)

    for cle, (titre, texte) in evenements.items():
        nom = _nom(client, cle[3])
        # Le nom du .zip que le pack portera une fois refait : celui de son dossier, tiré du nom d'aujourd'hui.
        zip_ = f"{pack.nom_de_dossier(nom)}.zip"
        assert _evt(conn, ids[cle])["titre"] == titre.format(nom=nom), cle
        assert _evt(conn, ids[cle])["texte"] == texte.format(zip=zip_), cle
    assert pack.nom_de_dossier(_nom(client, copie)).endswith("-copie")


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
