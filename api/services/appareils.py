"""Les appareils du réseau : d'où vient un appel, et ceux que l'ordinateur a acceptés.

Ouverte au réseau (`python dev.py --reseau`), l'interface passe chaque appel à l'API par son mandataire, qui tourne sur
l'ordinateur et ajoute l'adresse de l'appareil à l'en-tête X-Forwarded-For (`xfwd`, web/vite.config.ts). D'où vient un
appel (`origine`) :
- un client direct dont l'adresse est une IP hors de la boucle locale est toujours un appareil, en-tête ou pas (si l'API
  était un jour servie au réseau) ;
- d'un client direct en boucle locale (le mandataire), seule la dernière adresse de l'en-tête fait foi, celle que le
  mandataire a ajoutée (un appareil peut écrire la sienne en tête) : hors de la boucle locale, c'est un appareil ;
- sinon (pas d'en-tête, une dernière adresse en boucle locale, un client direct qui n'a pas d'adresse IP) : l'ordinateur.

Un appareil inconnu reçoit un jeton à sa première requête (`reconnaitre`), dans un cookie que sa page ne lit pas ; l'app
ne garde que son empreinte (table `appareils`), et sa demande d'accès s'ouvre. Tant que l'ordinateur ne l'a pas accepté,
l'API ne le sert pas (api/acces.py). L'ordinateur voit « Un appareil demande l'accès » à l'accueil (`bandeaux`), avec
« Accepter » et « Refuser » ; Réglages montre les appareils acceptés, chacun avec « Retirer » (`carte`). Seul
l'ordinateur accepte, refuse ou retire. Les demandes en attente sont bornées : une par adresse, `ATTENTES_MAX` au plus.
"""

from __future__ import annotations

import hashlib
import ipaddress
import secrets
import sqlite3
from datetime import datetime

from api import db

COOKIE = "atelier_appareil"
# Le cookie dure ce que les navigateurs acceptent au plus : 400 jours.
DUREE_COOKIE_S = 400 * 24 * 3600
EN_ATTENTE = "En attente de ton accord sur l'ordinateur"
REFUSE = "L'ordinateur a refusé l'accès à cet appareil"
DEMANDE = "Un appareil demande l'accès"
OUVERTE = "Ouverte aux appareils de ton réseau"
FERMEE = "Seul cet ordinateur se sert de l'app"
SEUL_L_ORDINATEUR = "Seul l'ordinateur où tourne l'app accepte, refuse ou retire un appareil"
# Le chemin d'un outil (Blender, le vérificateur de fichiers, butler) : un appareil ne le change ni ne le teste, et sa
# carte le dit.
CHEMIN_SUR_L_ORDINATEUR = "Le chemin d'un outil se change sur l'ordinateur où tourne l'app"
POUR_OUVRIR = (
    "Ouverte au réseau, l'app ne sert un téléphone qu'une fois accepté ici : sa demande s'affiche en haut de chaque "
    "page de cet ordinateur."
)
ATTENDRE = "Sur l'ordinateur où tourne l'app, accepte cet appareil : sa demande y est affichée, avec son adresse."
# Demandes d'accès en attente au plus : la plus ancienne laisse sa place à une nouvelle.
ATTENTES_MAX = 3
# Ce qu'une adresse transmise garde de son texte quand elle n'est pas une adresse IP.
ADRESSE_MAX = 64
# La venue d'un appareil (son adresse, son navigateur, `vu_le`) s'écrit au plus une fois par minute.
VU_TOUTES_LES_S = 60

# Ce qui fait reconnaître un appareil sur l'ordinateur : son système et son navigateur, lus dans son User-Agent (dans
# cet ordre : un iPhone dit aussi « Mac OS X », Chrome dit aussi « Safari »).
SYSTEMES = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("Mac OS X", "Mac"),
    ("Linux", "Linux"),
)
NAVIGATEURS = (
    ("Edg", "Edge"),
    ("SamsungBrowser", "Samsung Internet"),
    ("Firefox", "Firefox"),
    ("FxiOS", "Firefox"),
    ("CriOS", "Chrome"),
    ("Chrome", "Chrome"),
    ("Safari", "Safari"),
)


class AppareilIntrouvable(LookupError):
    """L'appareil n'est plus là (retiré, ou sa demande a laissé sa place)."""


class DecisionImpossible(RuntimeError):
    """L'appareil n'attend plus de décision : il est déjà accepté, ou refusé."""


def _ip(texte: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        ip = ipaddress.ip_address(texte.strip())
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped  # « ::ffff:192.168.1.42 », comme Node l'écrit
    return ip


def origine(client: str | None, transmis: str | None) -> str | None:
    """D'où vient un appel : None pour l'ordinateur, sinon l'adresse de l'appareil. `client` : l'adresse du client
    direct ; `transmis` : l'en-tête X-Forwarded-For."""
    direct = _ip(client) if client else None
    if direct is not None and not direct.is_loopback:
        return str(direct)
    if direct is None or not transmis:
        return None
    derniere = transmis.split(",")[-1].strip()
    if not derniere:
        return None
    ip = _ip(derniere)
    if ip is None:
        return derniere[:ADRESSE_MAX]
    return None if ip.is_loopback else str(ip)


def hacher(jeton: str) -> str:
    """Ce que l'app garde d'un jeton : son empreinte, jamais le jeton."""
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def navigateur(agent: str | None) -> str:
    """« Safari sur iPhone », « Chrome sur Android » ; ce qui se lit, sinon rien."""
    agent = agent or ""
    nav = next((nom for motif, nom in NAVIGATEURS if motif in agent), "")
    systeme = next((nom for motif, nom in SYSTEMES if motif in agent), "")
    return " sur ".join(p for p in (nav, systeme) if p)


def decrire(appareil: dict) -> str:
    """Ce qui le reconnaît : « 192.168.1.42 · Safari sur iPhone »."""
    return " · ".join(p for p in (appareil["adresse"], appareil["navigateur"]) if p)


def _lire(conn: sqlite3.Connection, ident: int) -> dict | None:
    return db.une(conn, "SELECT * FROM appareils WHERE id = ?", (ident,))


def _vu(conn: sqlite3.Connection, appareil: dict, adresse: str, nav: str) -> None:
    """Sa venue : son adresse et son navigateur d'aujourd'hui, au plus une fois par minute."""
    vu_le = appareil.get("vu_le")
    recent = (
        vu_le
        and (
            datetime.fromisoformat(db.maintenant()) - datetime.fromisoformat(vu_le)
        ).total_seconds()
        < VU_TOUTES_LES_S
    )
    if recent and appareil["adresse"] == adresse and (appareil["navigateur"] == nav or not nav):
        return
    conn.execute(
        "UPDATE appareils SET adresse = ?, navigateur = ?, vu_le = ? WHERE id = ?",
        (adresse, nav or appareil["navigateur"], db.maintenant(), appareil["id"]),
    )


def reconnaitre(
    conn: sqlite3.Connection, jeton: str | None, adresse: str, agent: str | None
) -> tuple[dict, str | None]:
    """L'appareil qui porte ce jeton, et None. Inconnu (sans jeton, ou un jeton qui n'est plus là) : sa demande d'accès
    s'ouvre, et le jeton neuf est rendu, pour son cookie. Une demande par adresse : un appareil inconnu venu d'une
    adresse qui attend déjà reprend cette demande (son jeton change) ; `ATTENTES_MAX` au plus attendent, la plus
    ancienne laisse sa place."""
    nav = navigateur(agent)
    if jeton:
        appareil = db.une(conn, "SELECT * FROM appareils WHERE jeton = ?", (hacher(jeton),))
        if appareil is not None:
            _vu(conn, appareil, adresse, nav)
            return appareil, None
    neuf = secrets.token_urlsafe(32)
    maintenant = db.maintenant()
    with db.transaction(conn):
        meme = db.une(
            conn,
            "SELECT id FROM appareils WHERE etat = 'en_attente' AND adresse = ? ORDER BY id DESC LIMIT 1",
            (adresse,),
        )
        if meme is not None:
            ident = int(meme["id"])
            conn.execute(
                "UPDATE appareils SET jeton = ?, navigateur = ?, demande_le = ?, vu_le = ? WHERE id = ?",
                (hacher(neuf), nav, maintenant, maintenant, ident),
            )
        else:
            conn.execute(
                """DELETE FROM appareils WHERE id IN (
                       SELECT id FROM appareils WHERE etat = 'en_attente'
                       ORDER BY demande_le DESC, id DESC LIMIT -1 OFFSET ?)""",
                (ATTENTES_MAX - 1,),
            )
            ident = db.inserer(
                conn,
                "appareils",
                {
                    "jeton": hacher(neuf),
                    "etat": "en_attente",
                    "adresse": adresse,
                    "navigateur": nav,
                    "demande_le": maintenant,
                    "vu_le": maintenant,
                },
            )
    return _lire(conn, ident) or {}, neuf


def refus(appareil: dict) -> dict | None:
    """Ce que l'API répond à un appareil qu'elle ne sert pas (403) ; None pour un appareil accepté."""
    if appareil.get("etat") == "accepte":
        return None
    etat = appareil.get("etat") or "en_attente"
    return {"erreur": REFUSE if etat == "refuse" else EN_ATTENTE, "detail": {"acces": etat}}


def moi(appareil: dict | None) -> dict:
    """Ce que lit la page d'attente : l'ordinateur, un appareil accepté, en attente, ou refusé."""
    if appareil is None:
        return {"acces": "ordinateur", "texte": None, "aide": None, "adresse": None}
    etat = appareil["etat"]
    return {
        "acces": etat,
        "texte": {"en_attente": EN_ATTENTE, "refuse": REFUSE}.get(etat),
        "aide": ATTENDRE if etat == "en_attente" else None,
        "adresse": appareil["adresse"],
    }


# --- ce que l'ordinateur décide -----------------------------------------------------------------------------------


def _decider(conn: sqlite3.Connection, ident: int, etat: str) -> dict:
    with db.transaction(conn):
        appareil = _lire(conn, ident)
        if appareil is None:
            raise AppareilIntrouvable(ident)
        if appareil["etat"] == etat:
            return appareil  # déjà fait : le second clic ne change rien
        if appareil["etat"] != "en_attente":
            raise DecisionImpossible(
                "Cet appareil est déjà accepté : « Retirer », dans Réglages, lui ferme l'app"
                if appareil["etat"] == "accepte"
                else "Cet appareil est refusé : il reste dehors"
            )
        conn.execute(
            "UPDATE appareils SET etat = ?, decide_le = ? WHERE id = ?",
            (etat, db.maintenant(), ident),
        )
    return _lire(conn, ident) or appareil


def accepter(conn: sqlite3.Connection, ident: int) -> dict:
    """« Accepter » : l'appareil en attente se sert de l'app."""
    return _decider(conn, ident, "accepte")


def refuser(conn: sqlite3.Connection, ident: int) -> dict:
    """« Refuser » : l'appareil en attente reste dehors ; sa demande ne revient pas."""
    return _decider(conn, ident, "refuse")


def retirer(conn: sqlite3.Connection, ident: int) -> None:
    """« Retirer » : l'app se ferme à cet appareil ; s'il revient, il redemande l'accès. Déjà retiré : rien à faire."""
    conn.execute("DELETE FROM appareils WHERE id = ?", (ident,))


def vue(appareil: dict) -> dict:
    return {"id": appareil["id"], "etat": appareil["etat"], "texte": decrire(appareil)}


# --- ce que l'ordinateur voit ---------------------------------------------------------------------------------------


def bandeaux(conn: sqlite3.Connection) -> list[dict]:
    """À l'accueil de l'ordinateur, chaque demande d'accès : « Un appareil demande l'accès : 192.168.1.42 · Safari sur
    iPhone », avec « Accepter » et « Refuser »."""
    return [
        {
            "id": f"demande_acces_{a['id']}",
            "texte": f"{DEMANDE} : {decrire(a)}",
            "actions": [
                {"texte": "Accepter", "post": f"/api/appareils/{a['id']}/accepter"},
                {"texte": "Refuser", "post": f"/api/appareils/{a['id']}/refuser"},
            ],
        }
        for a in db.toutes(
            conn, "SELECT * FROM appareils WHERE etat = 'en_attente' ORDER BY demande_le, id"
        )
    ]


def carte(conn: sqlite3.Connection, sur_l_ordinateur: bool) -> dict:
    """La carte de Réglages : « Ouverte aux appareils de ton réseau » et les appareils acceptés, chacun avec « Retirer »
    sur l'ordinateur ; sans appareil accepté, comment en accepter un."""
    acceptes = db.toutes(
        conn, "SELECT * FROM appareils WHERE etat = 'accepte' ORDER BY decide_le, id"
    )
    return {
        "texte": OUVERTE if acceptes else FERMEE,
        "note": POUR_OUVRIR if sur_l_ordinateur else SEUL_L_ORDINATEUR,
        "appareils": [
            {
                **vue(a),
                "accepte_le": a["decide_le"],
                "actions": (
                    [{"texte": "Retirer", "post": f"/api/appareils/{a['id']}/retirer"}]
                    if sur_l_ordinateur
                    else []
                ),
            }
            for a in acceptes
        ],
    }
