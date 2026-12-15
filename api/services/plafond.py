"""Le plafond Meshy : aucune dépense ne fait passer la période au-dessus (décision du 7 déc. 2026).

- Le plafond (`config.plafond_meshy`) : « Plafond Meshy » dans Réglages, de 0 aux crédits mensuels ; absent, il vaut
  les crédits mensuels ; des crédits mensuels baissés sous lui le ramènent à eux (`regler`).
- La dépense qui compte (`engage`) : ce que l'app a payé à Meshy depuis le début de la période (api/periode.py), dans
  le mode en cours (le simulé ne compte pas pour le réel, ni l'inverse : `depense`), plus ce qui est réservé, ce que
  les travaux en file ou en cours paieront et n'ont pas encore payé (`reserve`, `cout`). Une image se paie à sa
  commande : une série en partie commandée a ses images commandées dans la dépense, les autres dans la réserve.
- Un clic qui commande à Meshy (`depassement`, `verifier`) : la dépense, plus son prix. Au-dessus du plafond, son bouton
  le dit (« Lancer la fabrication 3D · 90 crédits · dépasse ton plafond Meshy de 26 »), ne se clique pas, et l'app
  refuse le clic avant de rien commander (`PlafondDepasse`, 409).
- Une commande, juste avant de partir (`attendre_si_depasse`) : au-dessus du plafond, rien n'est commandé ; son travail
  attend en file (`taches.attendre_le_plafond`), sans tentative ni échec comptés, et la carte de l'objet comme la liste
  des travaux disent « Plafond Meshy atteint : 50 crédits ce mois · Réglages » (`texte_atteint`). À chaque tour, le
  travail de fond relit ceux qui attendent (`liberer`) : il repart seul quand le plafond monte ou que la période change,
  sans être repris entre-temps. Un travail qui attend ne réserve rien.
"""

from __future__ import annotations

import sqlite3

from api import config as cfgmod
from api import db, periode
from api.adapters import get_meshy
from api.adapters.meshy.base import IMAGES_REFERENCE_PAR_OBJET
from api.services import evenements, refus, taches

CHAMP = "services.meshy.plafond_mensuel_credits"
# Les travaux qui commandent à Meshy : une série d'images du Look, la planche d'un style, un objet 3D.
IMAGES_DU_LOOK, PLANCHE, OBJET_3D = "references_images", "planche_style", "generer_ia"


class PlafondDepasse(RuntimeError):
    """Le clic ferait passer la période au-dessus du plafond Meshy (409) : rien n'est commandé. `depasse` : de combien,
    en crédits."""

    def __init__(self, message: str, depasse: int) -> None:
        super().__init__(message)
        self.depasse = depasse


def regler(avant: dict, nouveau: dict) -> dict:
    """Le plafond que garde « Enregistrer », dans `nouveau` (la config avec la page reportée), d'après ce qui était
    enregistré (`avant`). Inchangé sur la page (ou pas envoyé) : absent, il le reste et suit les crédits mensuels ;
    réglé, il est ramené aux crédits mensuels s'ils passent sous lui. Changé : de 0 aux crédits mensuels envoyés avec
    lui, sinon refusé sous son champ, avec le nombre écrit comme à l'écran (« Un nombre entre 0 et 1 000, tes crédits
    mensuels »), et rien de la page n'est enregistré (`refus.Refus`)."""
    meshy = nouveau.setdefault("services", {}).setdefault("meshy", {})
    credits = max(0, int(meshy.get("credits_mensuels", 1000)))
    envoye = meshy.get("plafond_mensuel_credits")
    if envoye is None or envoye == cfgmod.plafond_meshy(avant):
        garde = cfgmod.service(avant, "meshy").get("plafond_mensuel_credits")
        if garde is None:
            meshy.pop("plafond_mensuel_credits", None)
        else:
            meshy["plafond_mensuel_credits"] = max(0, min(int(garde), credits))
        return nouveau
    if not 0 <= int(envoye) <= credits:
        raise refus.Refus(
            {CHAMP: f"Un nombre entre 0 et {refus.nombre(credits)}, tes crédits mensuels"}
        )
    meshy["plafond_mensuel_credits"] = int(envoye)
    return nouveau


def depense(conn: sqlite3.Connection, cfg: dict) -> int:
    """Ce que l'app a payé à Meshy depuis le début de la période, dans le mode en cours, d'après ses coûts notés."""
    simule = 1 if cfgmod.mode(cfg, "meshy") == "simule" else 0
    r = db.une(
        conn,
        "SELECT COALESCE(SUM(credits), 0) AS n FROM couts WHERE service = 'meshy' AND date >= ? AND simule = ?",
        (periode.debut_iso(periode.jour_de(cfg)), simule),
    )
    return int(r["n"])


def _paye(conn: sqlite3.Connection, t: dict) -> bool:
    """Le travail a déjà noté ce qu'il a payé à Meshy (une série rangée, un objet 3D commandé)."""
    return (
        db.une(conn, "SELECT 1 FROM couts WHERE tache_id = ? AND service = 'meshy'", (t["id"],))
        is not None
    )


def _commande_passee(conn: sqlite3.Connection, t: dict) -> bool:
    """La fabrication du travail reprend une commande déjà passée à Meshy : elle est déjà dans la dépense."""
    return (
        db.une(
            conn,
            "SELECT 1 FROM essais WHERE id = ? AND json_extract(source_json, '$.meshy_id') IS NOT NULL",
            (t.get("essai_id") or (t.get("params") or {}).get("essai_id"),),
        )
        is not None
    )


def cout(conn: sqlite3.Connection, t: dict, meshy) -> int:
    """Ce que ce travail paiera encore à Meshy, en crédits, au tarif de l'adaptateur (`meshy`) : les images d'une
    série ou d'une planche qu'il n'a pas encore commandées, celles que « Réessayer » commandera
    (`images_meshy.a_recommander` ; une image se paie à sa commande, et celles déjà commandées sont dans la dépense,
    une fois) ; un objet 3D tant que sa commande n'est pas passée, et rien quand sa fabrication reprend une commande
    déjà passée. 0 pour un travail qui ne commande rien à Meshy."""
    if t["type"] == OBJET_3D:
        return 0 if _paye(conn, t) or _commande_passee(conn, t) else meshy.credits_3d
    if t["type"] not in (IMAGES_DU_LOOK, PLANCHE):
        return 0
    from api.services import images_meshy  # les images lisent le plafond, pas l'inverse

    params = t["params"] if isinstance(t.get("params"), dict) else {}
    images = len(params.get("objets") or []) if t["type"] == PLANCHE else IMAGES_REFERENCE_PAR_OBJET
    return images_meshy.a_recommander(conn, t, images) * meshy.credits_image


def reserve(conn: sqlite3.Connection, cfg: dict, sauf_tache_id: int | None = None) -> int:
    """Ce que réservent les travaux en file ou en cours qui commandent à Meshy (`cout`), celui qui vérifie
    (`sauf_tache_id`) mis à part : tout ce qui sera payé. Un travail en cours finit ses commandes, même si son objet
    vient d'être retiré du projet (une série d'images n'est pas arrêtée par le retrait) : il reste réservé. Seul un
    travail encore en file que son départ refusera sans rien commander n'y compte pas : une série dont l'objet est
    retiré ou a quitté le Look (`references._contexte`), un objet 3D dont l'objet est retiré
    (`fabrication.ne_part_pas`). Un travail qui attend le plafond ne réserve rien tant qu'il attend.
    """
    rows = db.toutes(
        conn,
        """SELECT t.* FROM taches t LEFT JOIN objets o ON o.id = t.objet_id
            WHERE t.etat IN ('en_attente', 'en_cours') AND t.type IN (?, ?, ?) AND t.id != ?
              AND t.attend_plafond IS NULL
              AND NOT (t.etat = 'en_attente' AND t.objet_id IS NOT NULL
                       AND (COALESCE(o.retire, 1) = 1
                            OR (t.type = ? AND COALESCE(o.etape, '') != 'references')))""",
        (IMAGES_DU_LOOK, PLANCHE, OBJET_3D, sauf_tache_id or 0, IMAGES_DU_LOOK),
    )
    meshy = get_meshy(cfg)
    return sum(cout(conn, taches._charger(r), meshy) for r in rows)


def engage(conn: sqlite3.Connection, cfg: dict, sauf_tache_id: int | None = None) -> int:
    """La dépense de la période, plus ce qui est réservé."""
    return depense(conn, cfg) + reserve(conn, cfg, sauf_tache_id)


def depassement(
    conn: sqlite3.Connection, cfg: dict, credits: int, sauf_tache_id: int | None = None
) -> int:
    """De combien un geste qui commande `credits` à Meshy ferait passer le plafond ; 0 quand il reste dessous, ou
    qu'il ne commande rien."""
    if credits <= 0:
        return 0
    return max(0, engage(conn, cfg, sauf_tache_id) + credits - cfgmod.plafond_meshy(cfg))


def texte_depasse(depasse: int) -> str:
    """« dépasse ton plafond Meshy de 26 » : ce qu'un bouton ajoute à son prix, et ce que son refus dit."""
    return f"dépasse ton plafond Meshy de {depasse}"


def suffixe(depasse: int) -> str:
    """« · dépasse ton plafond Meshy de 26 » au bout d'un bouton qui le dépasserait ; rien sinon."""
    return f" · {texte_depasse(depasse)}" if depasse else ""


def _credits(n: int) -> str:
    from api.services import lots as lots_svc  # les projets lisent le plafond, pas l'inverse

    return lots_svc._pluriel(n, "crédit", "crédits")


def verifier(
    conn: sqlite3.Connection, cfg: dict, credits: int, sauf_tache_id: int | None = None
) -> None:
    """Refuse un clic qui commanderait `credits` à Meshy au-delà du plafond (`PlafondDepasse`) : à vérifier dans la
    transaction du geste, avant de rien créer."""
    depasse = depassement(conn, cfg, credits, sauf_tache_id)
    if depasse:
        raise PlafondDepasse(
            f"Ce geste {texte_depasse(depasse)} ({_credits(cfgmod.plafond_meshy(cfg))} ce mois) : rien n'est "
            "commandé. Relève le plafond dans Réglages, ou attends le renouvellement de tes crédits.",
            depasse,
        )


def atteint(plafond: int) -> str:
    """« Plafond Meshy atteint : 50 crédits ce mois » : ce que dit un projet dont un objet attend le plafond."""
    return f"Plafond Meshy atteint : {_credits(plafond)} ce mois"


def texte_atteint(plafond: int) -> str:
    """« Plafond Meshy atteint : 50 crédits ce mois · Réglages » : la carte d'un objet dont la commande attend le
    plafond, et la liste des travaux ; ce qui ne va pas · quoi faire."""
    return f"{atteint(plafond)} · Réglages"


def attendre_si_depasse(
    conn: sqlite3.Connection, cfg: dict, credits: int, sauf_tache_id: int | None = None
) -> None:
    """Juste avant qu'une commande parte à Meshy (`credits`, ce que son travail paiera) : au-delà du plafond, rien
    n'est commandé, et son travail attend (`taches.AttendLePlafond`)."""
    if depassement(conn, cfg, credits, sauf_tache_id):
        valeur = cfgmod.plafond_meshy(cfg)
        raise taches.AttendLePlafond(valeur, texte_atteint(valeur))


def liberer(conn: sqlite3.Connection, cfg: dict) -> list[int]:
    """Les travaux qui attendent le plafond, relus à chaque tour du travail de fond, du premier demandé au dernier :
    celui dont la commande passe maintenant sous le plafond (relevé, ou une période nouvelle) repart, et réserve ce
    qu'il paiera pour les suivants ; les autres attendent encore, avec le plafond d'aujourd'hui. Renvoie ceux qui
    repartent."""
    attente = db.toutes(
        conn,
        "SELECT * FROM taches WHERE etat = 'en_attente' AND attend_plafond IS NOT NULL "
        "ORDER BY priorite DESC, id",
    )
    if not attente:
        return []
    valeur = cfgmod.plafond_meshy(cfg)
    meshy = get_meshy(cfg)
    repartent = []
    for r in attente:
        t = taches._charger(r)
        if engage(conn, cfg) + cout(conn, t, meshy) <= valeur:
            with db.transaction(conn):
                conn.execute(
                    "UPDATE taches SET attend_plafond = NULL WHERE id = ? AND attend_plafond IS NOT NULL",
                    (t["id"],),
                )
                evenements.ecrire(
                    conn,
                    "tache_repart",
                    taches.titre_au_journal(t["type"], "repart"),
                    "Le plafond Meshy laisse passer sa commande.",
                    niveau="info",
                    lot_id=t["lot_id"],
                    objet_id=t["objet_id"],
                    tache_id=t["id"],
                )
            repartent.append(t["id"])
        elif t["attend_plafond"] != valeur:
            conn.execute(
                "UPDATE taches SET attend_plafond = ? WHERE id = ? AND attend_plafond IS NOT NULL",
                (valeur, t["id"]),
            )
            conn.commit()
    return repartent
