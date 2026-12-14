"""Essai (étape 5 d'un projet) : les objets gardés ensemble, le verdict de l'app sur l'ensemble, et l'acceptation
(« Récupérer pour mon jeu »), qui fait passer le projet à l'étape Jeu.

La scène se dispose ici, une seule fois (`disposer`) : les objets gardés en rang sur l'axe X, chacun à sa taille prévue,
40 cm entre deux voisins ; l'écran place chaque objet à sa position. Le verdict ne dit que ce que l'app mesure sur les
fichiers, comme celui de la Validation : la hauteur de chaque objet face au personnage de 1,75 m et son contrôle
« Dimensions », la pose au sol, les chevauchements des objets à leur place dans la scène, les triangles du niveau le
plus fin et le contrôle « Polycount » (chaque objet dans son propre budget : pas de budget pour toute la scène, R12),
et les couleurs de la surface de chaque objet face à la palette du style, aux tolérances du style (R11).

Tant qu'un objet fabriqué n'est pas décidé, l'Essai dit le compte de la Validation (`validation.reste_a_decider`), en
un seul message qui mène à la Validation, et refuse « Récupérer pour mon jeu » avec ce même compte.

Les objets de l'Essai sont ceux du pack (`lots.objets_gardes`, une seule règle) : les objets gardés à la Validation et
les objets repris de la Bibliothèque, marqués « Déjà dans ta bibliothèque ».

L'essai accepté vaut pour les objets gardés à ce moment : revenir sur une décision à la Validation, ou changer les
objets du projet, l'efface (`lots.synchroniser_etat`, `lots.oublier_essai`), et le projet repasse par l'Essai avant le
Jeu. Un contrôle absent du rapport d'un objet n'est pas une mesure : sa raison ne s'affiche pas. Accepter l'essai lance
la préparation du pack (`pack.preparer`).
"""

from __future__ import annotations

import sqlite3
from typing import Any

from api import db
from api.services import accords, adresses, pack, palette, styles, validation
from api.services import lots as lots_svc

PERSONNAGE_M = 1.75  # l'étalon de la scène, le même que celui de la Validation
ECART_M = 0.40  # entre deux voisins de la scène
AUCUN_A_ESSAYER = "Aucun objet gardé : rien à essayer ni à récupérer"


class EssaiImpossible(RuntimeError):
    """« Récupérer pour mon jeu » ne s'applique pas à l'état du projet (409)."""


def _nombre(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _controle(controles: list[dict], nom: str) -> dict | None:
    return next((c for c in controles if c.get("nom") == nom), None)


def _largeur_prevue(o: dict, mesure: dict | None) -> float:
    """La largeur que la liste prévoit pour l'objet, sinon celle de son fichier (0 sans l'une ni l'autre)."""
    dims = o.get("dimensions")
    largeur = dims.get("largeur") if isinstance(dims, dict) else None
    if isinstance(largeur, int | float) and largeur > 0:
        return float(largeur)
    return float(mesure["largeur"]) if mesure else 0.0


def _enfonce(g: dict, profondeur: str) -> str:
    """« Amphore est enfoncée de 2,0 cm sous le sol », accordé avec l'objet ; sans genre connu, « « Amphore » : objet
    enfoncé de 2,0 cm sous le sol »."""
    if g.get("_genre") in accords.GENRES:
        enfonce = accords.accorde(g["_genre"], "enfoncé", "enfoncée")
        return f"{g['nom']} est {enfonce} de {profondeur} sous le sol"
    return accords.dit(g["nom"], None, "enfoncé", "enfoncée", f" de {profondeur} sous le sol")


def _garde(g: dict) -> dict[str, Any]:
    """Un objet gardé (`lots.objets_gardes`) : son fichier 3D, ses mesures et les contrôles qui servent au verdict
    d'ensemble ; un objet repris de la Bibliothèque porte sa marque."""
    o, essai = g["objet"], g["essai"]
    glb = validation.glb_essai(essai) if essai else None
    mesure = validation.mesurer(glb) if glb else None
    rapport = validation.rapport_essai(essai) if essai else {}
    return {
        "id": o["id"],
        "nom": o["nom"],
        "_genre": o.get("genre_nom"),
        "modele": f"/api/fichiers/essais/{essai['id']}/modele.glb" if glb else None,
        "hauteur_m": round(mesure["hauteur"], 4) if mesure else None,
        "triangles": mesure["triangles"] if mesure else None,
        "marque": lots_svc.DEJA_BIBLIOTHEQUE if g["repris"] else None,
        "_mesure": mesure,
        "_largeur_prevue": _largeur_prevue(o, mesure),
        "_couleurs": palette.couleurs_de_surface(glb) if mesure else None,
        "_controles": [c for c in rapport.get("controles", []) if isinstance(c, dict)],
    }


def disposer(gardes: list[dict]) -> list[dict]:
    """La place de chaque objet gardé dans la scène, dans l'ordre de la liste : la position de son point d'ancrage, en
    mètres, repère de l'app (Z en haut, face avant vers -Y). En rang sur l'axe X, le premier à x = 0, chacun à sa largeur
    prévue, `ECART_M` entre deux voisins ; y = z = 0."""
    positions: list[dict] = []
    x, precedente = 0.0, None
    for g in gardes:
        largeur = g["_largeur_prevue"]
        if precedente is not None:
            x += precedente / 2 + ECART_M + largeur / 2
        positions.append({"x": round(x, 4), "y": 0.0, "z": 0.0})
        precedente = largeur
    return positions


def _chevauchement(a: dict, pa: dict, b: dict, pb: dict) -> float:
    """De combien les boîtes de deux objets (LOD0), placés dans la scène, mordent l'une sur l'autre sur l'axe X ; 0
    quand elles ne se croisent pas aussi sur Y et sur Z."""
    ecarts = []
    for k, axe in enumerate("xyz"):
        haut = min(a["maxi"][k] + pa[axe], b["maxi"][k] + pb[axe])
        bas = max(a["mini"][k] + pa[axe], b["mini"][k] + pb[axe])
        ecarts.append(haut - bas)
    return ecarts[0] if ecarts[1] > 0 and ecarts[2] > 0 else 0.0


def _liste(noms: list[str]) -> str:
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


def _palette(gardes: list[dict], style: Any | None) -> tuple[list[dict], dict | None]:
    """Les couleurs face à la palette du style : un défaut par objet qui en sort, et la raison « Même palette » quand
    chaque objet a été mesuré et qu'aucun n'en sort. Rien sans les tolérances de couleur dans le style.
    """
    tol = style.tolerances if style is not None else {}
    if (
        not gardes
        or "palette_delta_e" not in tol
        or "palette_hors_pct" not in tol
        or not style.palette
    ):
        return [], None
    defauts: list[dict] = []
    tout_mesure = True
    aires_par_couleur: dict[str, float] = {}
    for g in gardes:
        if g["_couleurs"] is None:
            tout_mesure = False
            continue
        couleurs, aires = g["_couleurs"]
        c = palette.comparer_a_la_palette(couleurs, aires, style.palette, tol["palette_delta_e"])
        hors = c["hors"] * 100
        if hors > tol["palette_hors_pct"]:
            defauts.append(
                {
                    "ok": False,
                    "texte": f"{g['nom']} sort de la palette du style : {round(hors)} % de sa surface "
                    f"en {c['hors_nom']}",
                    "objets": [g["id"]],
                }
            )
        aire = float(aires.sum())
        for nom, part in c["parts"].items():
            aires_par_couleur[nom] = aires_par_couleur.get(nom, 0.0) + part * aire
    if defauts or not tout_mesure or not aires_par_couleur:
        return defauts, None
    # Les couleurs de la palette qui couvrent le plus de surface : au moins une, trois au plus, 10 % au moins chacune.
    total = sum(aires_par_couleur.values())
    rangees = sorted(aires_par_couleur, key=lambda n: -aires_par_couleur[n])
    citees = [n for n in rangees if aires_par_couleur[n] >= 0.1 * total][:3] or rangees[:1]
    noms = [n.replace("_", " ") for n in citees]
    return [], {
        "ok": True,
        "texte": f"Même palette : {_liste(noms)}, {'tirée' if len(noms) == 1 else 'tirées'} "
        f"du style {style.brut.get('nom') or style.nom}",
        "objets": [],
    }


def verdict(
    gardes: list[dict], style: Any | None = None, positions: list[dict] | None = None
) -> dict:
    """« Ça tient bien ensemble » ou « À regarder avant de récupérer », avec ses raisons : les défauts d'abord, objet
    par objet, puis ce qui va bien. Chaque raison nomme les objets gardés dont elle parle (`objets`, leurs ids ; vide
    pour l'ensemble) : la scène en texte dit ainsi, sous chaque objet, ce que le verdict dit de lui. `positions` : la
    place de chaque objet dans la scène (`disposer` par défaut).
    """
    positions = positions if positions is not None else disposer(gardes)
    if not gardes:
        return {"etat": "vide", "titre": "Aucun objet gardé", "raisons": []}
    pas_bien: list[dict] = []
    illisibles = [g for g in gardes if g["_mesure"] is None]
    lisibles = [g for g in gardes if g["_mesure"] is not None]
    for g in illisibles:
        pas_bien.append(
            {"ok": False, "texte": f"Fichier 3D illisible : {g['nom']}", "objets": [g["id"]]}
        )

    # Une raison qui va bien ne s'affiche que si chaque objet a été contrôlé : un contrôle absent n'a rien mesuré.
    tailles_ok = all(_controle(g["_controles"], "Dimensions") for g in lisibles)
    for g in lisibles:
        c = _controle(g["_controles"], "Dimensions")
        if c is not None and not c.get("ok"):
            tailles_ok = False
            detail = f" ({c['detail']})" if c.get("detail") else ""
            pas_bien.append(
                {
                    "ok": False,
                    "texte": f"{g['nom']} n'a pas la taille prévue{detail}",
                    "objets": [g["id"]],
                }
            )

    hors_palette, meme_palette = _palette(lisibles, style)
    pas_bien += hors_palette

    au_sol = True
    for g in lisibles:
        pied = g["_mesure"]["pied"]
        if abs(pied) > validation.PRECISION_M:
            au_sol = False
            pas_bien.append(
                {
                    "ok": False,
                    "texte": (
                        f"{g['nom']} flotte à {validation.cm(pied)} au-dessus du sol"
                        if pied > 0
                        else _enfonce(g, validation.cm(pied))
                    ),
                    "objets": [g["id"]],
                }
            )

    # Les objets à leur place dans la scène : deux boîtes qui se croisent de plus de 3 mm se chevauchent.
    places = [(g, p) for g, p in zip(gardes, positions, strict=True) if g["_mesure"] is not None]
    chevauchent = False
    for i, (a, pa) in enumerate(places):
        for b, pb in places[i + 1 :]:
            mord = _chevauchement(a["_mesure"], pa, b["_mesure"], pb)
            if mord > validation.PRECISION_M:
                chevauchent = True
                pas_bien.append(
                    {
                        "ok": False,
                        "texte": f"{a['nom']} et {b['nom']} se chevauchent de {validation.cm(mord)}",
                        "objets": [a["id"], b["id"]],
                    }
                )

    legers = all(_controle(g["_controles"], "Polycount") for g in lisibles)
    for g in lisibles:
        c = _controle(g["_controles"], "Polycount")
        if c is not None and not c.get("ok"):
            legers = False
            detail = f" ({c['detail']})" if c.get("detail") else ""
            pas_bien.append(
                {
                    "ok": False,
                    "texte": f"{g['nom']} dépasse son budget de triangles{detail}",
                    "objets": [g["id"]],
                }
            )

    bien: list[dict] = []
    if lisibles and tailles_ok:
        hauteurs = ", ".join(
            f"{g['nom'].lower()} {validation.metre(g['_mesure']['hauteur'])} m" for g in lisibles
        )
        bien.append(
            {
                "ok": True,
                "texte": f"Proportions réalistes : {hauteurs}, personnage {validation.metre(PERSONNAGE_M)} m",
                "objets": [],
            }
        )
    if meme_palette:
        bien.append(meme_palette)
    if lisibles and au_sol and not chevauchent:
        bien.append({"ok": True, "texte": "Rien ne flotte et rien ne se chevauche", "objets": []})
    if lisibles and legers:
        total = sum(int(g["_mesure"]["triangles"]) for g in lisibles)
        n = len(lisibles)
        bien.append(
            {
                "ok": True,
                "texte": f"Assez léger : {_nombre(total)} triangles pour {n} objet{'s' if n > 1 else ''}, "
                f"chacun dans son budget",
                "objets": [],
            }
        )
    attention = bool(pas_bien)
    return {
        "etat": "attention" if attention else "ok",
        "titre": ("À regarder avant de récupérer" if attention else "Ça tient bien ensemble"),
        "raisons": pas_bien + bien,
    }


def vue(conn: sqlite3.Connection, lot_id: int) -> dict:
    lot = lots_svc._ligne(conn, lot_id)
    objets = lots_svc.objets_du_lot(conn, lot_id)
    retenus = lots_svc.objets_gardes(conn, lot_id, objets)
    gardes = [_garde(g) for g in retenus]
    positions = disposer(gardes)
    # Le compte de la Validation, mot pour mot : un seul message, qui mène à la Validation.
    reste = validation.reste_a_decider(objets)
    refus = reste or (None if gardes else AUCUN_A_ESSAYER)
    accepte = bool(lot.get("essai_fait"))
    return {
        "lot_id": lot_id,
        "objets": [
            {
                **{k: v for k, v in g.items() if not k.startswith("_")},
                "position": p,
                # « Revoir cet objet » : la Validation ouverte sur lui (celle du projet qui l'a fait s'il est repris),
                # le même lien qu'au Jeu ; None sans Validation où le revoir.
                "revoir": pack._lien_revue(conn, lot_id, r),
            }
            for g, r, p in zip(gardes, retenus, positions, strict=True)
        ],
        # Sans style lisible, les couleurs ne sont pas vérifiées et rien ne s'affiche à leur sujet.
        "verdict": verdict(gardes, styles.style_du_lot(conn, lot), positions),
        "personnage_m": PERSONNAGE_M,
        "accepte": accepte,
        "acceptation": (
            {
                "texte": (
                    f"Essai accepté le {lots_svc._date_courte(lot['essai_accepte_le'])}"
                    if lot.get("essai_accepte_le")
                    else "Essai accepté"
                ),
                "bouton": {"texte": "Aller au Jeu →", "vers": adresses.projet(lot_id, "jeu")},
            }
            if accepte
            else None
        ),
        "pas_pret": (
            {
                "texte": reste,
                "lien": {
                    "texte": "Aller à la Validation",
                    "vers": adresses.projet(lot_id, "revue"),
                },
            }
            if reste
            else None
        ),
        "peut_accepter": refus is None,
        "refus": refus,
    }


def accepter(conn: sqlite3.Connection, cfg: dict, lot_id: int) -> dict:
    """« Récupérer pour mon jeu » : l'essai est accepté, le projet passe à l'étape Jeu, et le pack du logiciel choisi se
    prépare (une tâche, gratuite). Quel que soit le verdict : la décision est à l'utilisateur.
    """
    v = vue(conn, lot_id)
    if v["refus"]:
        raise EssaiImpossible(v["refus"])
    if not v["accepte"]:
        with db.transaction(conn):
            conn.execute(
                "UPDATE lots SET essai_fait = 1, essai_accepte_le = ? WHERE id = ?",
                (db.maintenant(), lot_id),
            )
    pack.preparer_si_besoin(conn, cfg, lot_id)
    return vue(conn, lot_id)
