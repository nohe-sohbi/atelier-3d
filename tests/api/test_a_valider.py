"""La notification d'un projet dont des objets attendent à la Validation : une par projet, dès le premier objet prêt,
à jour et de nouveau non lue à chaque objet prêt de plus ; son compte suit les décisions.
"""

import threading

from api import db
from api.services import a_valider, evenements
from tests.api.test_validation import _decider, _projet


def _notes(client, lid: int) -> list[dict]:
    """Les notifications du projet qui ouvrent sa Validation."""
    return [
        n
        for n in client.get("/api/notifications").json()["notifications"]
        if n["lien"] == f"/projets/{lid}/validation"
    ]


def _objet_pret(conn, lid: int, nom: str) -> int:
    """Un objet de plus du projet arrive à la Validation, comme à la fin de sa fabrication."""
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, generateur) VALUES (?, ?, 'caisse', 'revue', 'ia', "
        "'meshy')",
        (lid, nom),
    )
    oid = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    a_valider.suivre(conn, lid, un_de_plus=True)
    return oid


def test_une_seule_notification_par_projet_a_jour_et_de_nouveau_non_lue(client, conn, atelier):
    lid, amphore, _ = _projet(client, conn, atelier)
    assert _notes(client, lid) == []  # rien n'a encore annoncé l'objet
    a_valider.suivre(conn, lid, un_de_plus=True)
    (note,) = _notes(client, lid)
    assert (note["titre"], note["texte"], note["lu"]) == (
        "1 objet à valider · Camp",
        "Amphore",
        False,
    )
    assert (note["type"], note["niveau"]) == (evenements.REVUE_PRETE, "succes")

    # Lue, puis un 2e objet est prêt : la même notification, à jour, de nouveau non lue, sans doublon.
    assert client.post(f"/api/notifications/{note['id']}/lu").status_code == 200
    assert _notes(client, lid)[0]["lu"] is True
    caisse = _objet_pret(conn, lid, "Caisse")
    (note,) = _notes(client, lid)
    assert (note["titre"], note["texte"], note["lu"]) == (
        "2 objets à valider · Camp",
        "Amphore, Caisse",
        False,
    )
    # Elle remonte en tête de la cloche : c'est la plus récente.
    assert client.get("/api/notifications").json()["notifications"][0]["id"] == note["id"]

    # Un objet décidé : le compte suit, sans rien écrire de neuf ni changer ce qui est lu.
    client.post(f"/api/notifications/{note['id']}/lu")
    assert _decider(client, lid, amphore, "garder").status_code == 200
    (suivie,) = _notes(client, lid)
    assert (suivie["id"], suivie["titre"], suivie["texte"], suivie["lu"]) == (
        note["id"],
        "1 objet à valider · Camp",
        "Caisse",
        True,
    )
    # Revenu sur sa décision, il attend de nouveau : le compte remonte, toujours sans nouvelle notification.
    assert _decider(client, lid, amphore, "annuler").status_code == 200
    (suivie,) = _notes(client, lid)
    assert (suivie["id"], suivie["titre"], suivie["lu"]) == (
        note["id"],
        "2 objets à valider · Camp",
        True,
    )

    # Plus aucun objet n'attend (l'un jeté, l'autre reparti au Look) : rien ne dit plus qu'un objet attend.
    assert _decider(client, lid, amphore, "jeter", motif="inutile").status_code == 200
    assert _notes(client, lid)[0]["titre"] == "1 objet à valider · Camp"
    assert _decider(client, lid, caisse, "refaire").status_code == 200
    assert _notes(client, lid) == []
    assert (
        db.une(
            conn,
            "SELECT COUNT(*) AS n FROM evenements WHERE type = ? AND lot_id = ?",
            (evenements.REVUE_PRETE, lid),
        )["n"]
        == 0
    )
    # Une décision sans notification à suivre n'en crée pas : seul un objet qui devient prêt en écrit une.
    assert _decider(client, lid, amphore, "annuler").status_code == 200
    assert _notes(client, lid) == []


def test_le_texte_nomme_les_objets_et_le_projet_sans_nom_se_dit_par_sa_demande(
    client, conn, atelier
):
    lid, _, _ = _projet(client, conn, atelier)
    conn.execute("UPDATE lots SET nom = '' WHERE id = ?", (lid,))
    for nom in ("Caisse", "Lanterne", "Tonneau", "Corde"):
        _objet_pret(conn, lid, nom)
    (note,) = _notes(client, lid)
    # Le projet n'a pas de nom : il porte le début de sa demande, comme partout.
    assert note["titre"] == "5 objets à valider · Des amphores"
    assert note["texte"] == "Amphore, Caisse, Lanterne et 2 autres"
    assert a_valider.titre(1, "Port de pêche") == "1 objet à valider · Port de pêche"
    # Un objet retiré du projet n'attend pas.
    conn.execute("UPDATE objets SET retire = 1 WHERE lot_id = ? AND nom = 'Corde'", (lid,))
    a_valider.suivre(conn, lid)
    assert _notes(client, lid)[0]["titre"] == "4 objets à valider · Des amphores"


def test_les_notifications_d_autres_projets_ne_bougent_pas(client, conn, atelier):
    lid, _, _ = _projet(client, conn, atelier)
    autre = client.post("/api/lots", json={"besoin": "Des caisses.", "nom": "Quai"}).json()["id"]
    _objet_pret(conn, autre, "Caisse")
    a_valider.suivre(conn, lid, un_de_plus=True)
    assert [n["titre"] for n in _notes(client, lid)] == ["1 objet à valider · Camp"]
    assert [n["titre"] for n in _notes(client, autre)] == ["1 objet à valider · Quai"]


def _ecrire_a_la_main(conn, lid: int) -> int:
    """Une notification « à valider » du projet, comme une course d'avant l'aurait laissée."""
    return evenements.ecrire(
        conn,
        evenements.REVUE_PRETE,
        "1 objet à valider · Camp",
        "Amphore",
        niveau="succes",
        lien=f"/projets/{lid}/validation",
        lot_id=lid,
    )


def test_deux_objets_prets_au_meme_instant_une_seule_notification(client, conn, atelier):
    lid, _, _ = _projet(client, conn, atelier)
    conn.execute(
        "INSERT INTO objets(lot_id, nom, type_objet, etape, voie, generateur) VALUES (?, 'Caisse', 'caisse', "
        "'revue', 'ia', 'meshy')",
        (lid,),
    )

    def pret(barriere: threading.Barrier) -> None:
        # Ce que fait la fin de chaque fabrication, sur sa propre connexion.
        c = db.connexion()
        try:
            barriere.wait()
            a_valider.suivre(c, lid, un_de_plus=True)
        finally:
            c.close()

    for _ in range(40):
        conn.execute(
            "DELETE FROM evenements WHERE type = ? AND lot_id = ?",
            (evenements.REVUE_PRETE, lid),
        )
        barriere = threading.Barrier(2)
        fils = [threading.Thread(target=pret, args=(barriere,)) for _ in range(2)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        assert [n["titre"] for n in _notes(client, lid)] == ["2 objets à valider · Camp"]


def test_s_il_en_existe_plusieurs_il_n_en_reste_qu_une(client, conn, atelier):
    lid, amphore, _ = _projet(client, conn, atelier)
    _ecrire_a_la_main(conn, lid)
    derniere = _ecrire_a_la_main(conn, lid)
    assert len(_notes(client, lid)) == 2

    # Son compte suit (une décision ailleurs dans le projet) : la plus récente reste, à jour ; l'autre part.
    a_valider.suivre(conn, lid)
    (note,) = _notes(client, lid)
    assert (note["id"], note["titre"]) == (derniere, "1 objet à valider · Camp")

    # Un objet prêt de plus : une seule, neuve, même s'il en traînait deux.
    _ecrire_a_la_main(conn, lid)
    a_valider.suivre(conn, lid, un_de_plus=True)
    (note,) = _notes(client, lid)
    assert note["lu"] is False and note["id"] > derniere

    # Plus rien n'attend : toutes partent, pas seulement la dernière.
    _ecrire_a_la_main(conn, lid)
    assert _decider(client, lid, amphore, "garder").status_code == 200
    assert _notes(client, lid) == []


def _cocher(client, lid: int, oid: int, retenu: bool) -> None:
    """La case de l'objet, à l'étape Objets ; décocher un objet lancé passe la confirmation de sa question."""
    r = client.patch(f"/api/lots/{lid}/objets/{oid}", json={"retenu": retenu, "confirme": True})
    assert r.status_code == 200, r.text


def test_un_objet_decoche_ne_compte_plus_et_la_notification_part_quand_rien_n_attend(
    client, conn, atelier
):
    lid, amphore, _ = _projet(client, conn, atelier)
    caisse = _objet_pret(conn, lid, "Caisse")
    (note,) = _notes(client, lid)
    assert note["titre"] == "2 objets à valider · Camp"
    client.post(f"/api/notifications/{note['id']}/lu")

    # Un objet décoché à l'étape Objets n'attend plus : le compte baisse, sans nouvelle notification.
    _cocher(client, lid, caisse, False)
    (suivie,) = _notes(client, lid)
    assert (suivie["id"], suivie["titre"], suivie["texte"], suivie["lu"]) == (
        note["id"],
        "1 objet à valider · Camp",
        "Amphore",
        True,
    )
    # Les deux décochés : plus rien n'attend, la notification part.
    _cocher(client, lid, amphore, False)
    assert _notes(client, lid) == []

    # Recoché, il attend de nouveau : la notification revient, non lue.
    _cocher(client, lid, amphore, True)
    (revenue,) = _notes(client, lid)
    assert (revenue["titre"], revenue["lu"]) == ("1 objet à valider · Camp", False)
    # Le second recoché : la même, son compte suit.
    _cocher(client, lid, caisse, True)
    (suivie,) = _notes(client, lid)
    assert (suivie["id"], suivie["titre"]) == (
        revenue["id"],
        "2 objets à valider · Camp",
    )
    # Recocher un objet déjà dans le projet ne change rien.
    _cocher(client, lid, caisse, True)
    assert [n["id"] for n in _notes(client, lid)] == [revenue["id"]]


def test_un_projet_archive_n_attend_plus_et_desarchive_sa_notification_revient(
    client, conn, atelier
):
    lid, _, _ = _projet(client, conn, atelier)
    _objet_pret(conn, lid, "Caisse")
    assert [n["titre"] for n in _notes(client, lid)] == ["2 objets à valider · Camp"]

    # Archivé, le projet n'attend plus rien : sa notification part.
    assert client.post(f"/api/lots/{lid}/archiver").status_code == 200
    assert _notes(client, lid) == []
    # Un objet prêt de plus dans un projet archivé n'en écrit pas.
    a_valider.suivre(conn, lid, un_de_plus=True)
    assert _notes(client, lid) == []

    # Désarchivé, ses objets attendent toujours : elle revient, non lue.
    assert client.post(f"/api/lots/{lid}/desarchiver").status_code == 200
    (note,) = _notes(client, lid)
    assert (note["titre"], note["lu"]) == ("2 objets à valider · Camp", False)
    # Un projet désarchivé sans objet à valider n'en écrit pas.
    conn.execute("UPDATE objets SET etape = 'rejete' WHERE lot_id = ?", (lid,))
    a_valider.suivre(conn, lid)
    assert client.post(f"/api/lots/{lid}/archiver").status_code == 200
    assert client.post(f"/api/lots/{lid}/desarchiver").status_code == 200
    assert _notes(client, lid) == []
