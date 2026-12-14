"""Banc d'essai des scénarios : la vraie app, pilotée comme l'interface la pilote, sur une base jetable.

Chargé par le lanceur (acceptance_lanceur.py) comme greffon pytest, à la place de toute configuration du projet.

- L'app : l'API FastAPI réelle (create_app, son cycle de vie, ses routes, ses erreurs), appelée par son client de
  test aux mêmes adresses que l'interface ; le worker réel, poussé tour par tour par le scénario (jamais par une
  horloge) : jusqu'à ce qu'il n'ait plus rien à faire (travailler), ou un tour à la fois (un_tour), pour voir l'app
  entre deux tours ; arrêté (arreter), il ne tourne plus jusqu'au tour suivant.
- Les données : une base SQLite, une config, des styles, des générateurs et un dossier de projets neufs par scénario,
  copiés depuis le dépôt (config.local.example.yaml, style/, generators/) dans un dossier temporaire. Un scénario
  peut y ajouter un script (ecrire_script), comme Claude Code en écrit un pour un objet « à créer ».
- Les services payants (Meshy, API Claude, ComfyUI, itch.io) restent en mode simulé : c'est le réglage par défaut de
  l'app, et celui de l'objectif en cours. Leurs adaptateurs réels ne sont pas joués ici.
- Meshy simulé est observé sans être changé : pour un objet 3D, l'image envoyée et l'objet livré sont notés avec
  l'empreinte de leur contenu, dans le journal des doublures.
- Claude simulé aussi : pour une réponse JSON (la demande de liste), ses messages système et utilisateur ; pour un
  avis sur des images, les images reçues, avec leur nom et l'empreinte de leur contenu.
- Les programmes que l'app lance (Blender, glTF-Validator) sont doublés au bout du PATH : acceptance_doublures.py.
- Aucun réseau : toute connexion vers une autre machine pendant un scénario est refusée, avec son adresse.
- Une base d'avant : un scénario peut écrire dans la base ce qu'une version d'avant de l'app y laissait
  (ecrire_en_base), puis fermer l'app et la rouvrir sur les mêmes données (rouvrir) : à sa réouverture, elle applique
  les migrations qui manquent à sa base, comme chez Nohé après une mise à jour.

Réglages de l'app changés par le banc : les chemins (ATELIER_DB, ATELIER_CONFIG, ATELIER_LOTS, ATELIER_STYLES,
ATELIER_GENERATEURS), le chemin de Blender (« blender », la doublure), et l'attente avant une relance du worker
(0 s au lieu de 5 s, le nombre de tentatives est gardé).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import stat
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

RACINE = Path(__file__).resolve().parents[2]
DOUBLURES = Path(__file__).with_name("acceptance_doublures.py")
STATUTS = ("observed", "validated", "rejected")
TOURS_MAX = 60
ATTENTE_TOUR_S = 120
# Un script écrit pendant un scénario (Atelier.ecrire_script) : celui d'un script du dépôt, chargé depuis son fichier,
# sous un autre nom et pour un autre type d'objet.
SCRIPT_DU_BANC = '''"""Script écrit par le banc d'essai pendant un scénario, comme Claude Code en écrit un pour un objet « à créer » :
celui de « {modele} », sous un autre nom et pour un autre type d'objet."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "atelier_generateur_modele_{modele}", Path(__file__).with_name("{modele}.py")
)
_modele = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_modele)

MANIFESTE = {{**_modele.MANIFESTE, "nom": {nom!r}, "titre": {titre!r}, "types": [{type_objet!r}]}}
build = _modele.build
'''


# --- le registre des phrases ---------------------------------------------------------------------------------


def phrase(identifiant: str, texte: str, statut: str = "observed", note: str | None = None):
    """Déclare la phrase qu'un scénario prouve : son identifiant, son texte, son statut, la note de Nohé s'il a dit non."""
    if statut not in STATUTS:
        raise ValueError(
            f"statut inconnu pour {identifiant} : {statut!r} (attendu : {', '.join(STATUTS)})"
        )
    if statut == "rejected" and not note:
        raise ValueError(f"{identifiant} est refusée : la note de Nohé doit l'accompagner")

    def marquer(fn):
        fn.__phrase__ = {
            "id": identifiant,
            "texte": " ".join(texte.split()),
            "statut": statut,
            "note": note,
        }
        return fn

    return marquer


def ko(message: str) -> None:
    """Échec d'un scénario, en français, qui nomme l'élément et ce qui était attendu."""
    pytest.fail(message, pytrace=False)


def attendu(condition: Any, message: str) -> None:
    if not condition:
        ko(message)


# --- aucun réseau --------------------------------------------------------------------------------------------

_LOCAUX = {"127.0.0.1", "::1", "localhost", "testserver", ""}


def _locale(adresse: Any) -> bool:
    if isinstance(adresse, str | bytes):  # socket Unix
        return True
    hote = adresse[0] if isinstance(adresse, tuple) and adresse else adresse
    return isinstance(hote, str) and hote in _LOCAUX


@pytest.fixture(autouse=True)
def _sans_reseau(monkeypatch):
    for v in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(v, raising=False)
    vrai_connect, vrai_connect_ex, vrai_sendto = (
        socket.socket.connect,
        socket.socket.connect_ex,
        socket.socket.sendto,
    )
    vrai_getaddrinfo = socket.getaddrinfo

    def refuser(adresse) -> None:
        raise ConnectionRefusedError(
            f"banc d'essai : connexion refusée vers {adresse!r} (aucun réseau pendant un scénario ; "
            "un service extérieur doit passer par son adaptateur simulé ou une doublure)"
        )

    def connect(self, adresse):
        if self.family == getattr(socket, "AF_UNIX", None) or _locale(adresse):
            return vrai_connect(self, adresse)
        refuser(adresse)

    def connect_ex(self, adresse):
        if self.family == getattr(socket, "AF_UNIX", None) or _locale(adresse):
            return vrai_connect_ex(self, adresse)
        refuser(adresse)

    def sendto(self, donnees, *args):
        adresse = args[-1]
        if _locale(adresse):
            return vrai_sendto(self, donnees, *args)
        refuser(adresse)

    def getaddrinfo(hote, *args, **kwargs):
        if hote is None or (isinstance(hote, str) and hote in _LOCAUX):
            return vrai_getaddrinfo(hote, *args, **kwargs)
        refuser(hote)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket.socket, "sendto", sendto)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    yield


# --- l'app ---------------------------------------------------------------------------------------------------


class Reponse:
    """Une réponse de l'API : son code et son corps JSON."""

    def __init__(self, methode: str, chemin: str, r) -> None:
        self.methode, self.chemin, self.code = methode, chemin, r.status_code
        try:
            self.corps = r.json()
        except ValueError:
            self.corps = r.text

    def __repr__(self) -> str:
        return f"{self.methode} {self.chemin} → {self.code} {self.corps!r}"[:600]


class Atelier:
    """L'app d'un scénario, et les gestes de l'utilisateur dans ses écrans."""

    def __init__(self, dossier: Path, client) -> None:
        self.dossier = dossier
        self.client = client
        self.doublures = dossier / "doublures"
        self._worker = None

    # --- appels à l'API, comme l'interface -----------------------------------------------------------
    def appeler(
        self, methode: str, chemin: str, attendu_code: int | None = None, **kwargs
    ) -> Reponse:
        r = Reponse(methode, chemin, self.client.request(methode, "/api" + chemin, **kwargs))
        if attendu_code is not None and r.code != attendu_code:
            ko(
                f"{methode} {chemin} devait répondre {attendu_code}, l'app répond {r.code} : {r.corps!r}"[
                    :900
                ]
            )
        return r

    def lire(self, chemin: str) -> Any:
        return self.appeler("GET", chemin, 200).corps

    # --- le worker -----------------------------------------------------------------------------------
    def worker(self):
        if self._worker is None:
            from worker.main import Worker

            self._worker = Worker(verrou="banc-d-essai", tick_s=0.05, backoff_base_s=0)
        return self._worker

    def un_tour(self) -> int:
        """Un seul tour du worker : il prend les tâches que ses files permettent et les mène au bout. Ce qui reste (la
        suite qu'une tâche vient de mettre en file, une tâche au-delà de la limite de sa file, une nouvelle
        tentative) attend le tour suivant : un scénario voit ainsi l'app entre deux tours, comme l'écran la montre
        pendant qu'elle travaille. Renvoie le nombre de tâches prises."""
        w = self.worker()
        prises = w.tour()
        if not w.attendre_fin(ATTENTE_TOUR_S):
            ko(f"le worker n'a pas fini ses tâches en {ATTENTE_TOUR_S} s")
        return prises

    def travailler(self) -> None:
        """Fait tourner le worker jusqu'à ce qu'il n'y ait plus de tâche à prendre ni en cours."""
        from api import db

        for _ in range(TOURS_MAX):
            self.un_tour()
            conn = db.connexion()
            try:
                reste = db.une(
                    conn,
                    "SELECT COUNT(*) AS n FROM taches WHERE etat IN ('en_attente', 'en_cours')",
                )
            finally:
                conn.close()
            if not reste["n"]:
                return
        ko(
            f"le travail de fond ne se termine pas : il reste {reste['n']} tâche(s) après {TOURS_MAX} tours du worker"
        )

    def arreter(self) -> None:
        """Le worker s'arrête, comme quand l'app ne fabrique plus : ce qui est en file y reste. Le tour suivant
        (un_tour, travailler) le fait repartir."""
        if self._worker is not None:
            self._worker.arreter(delai_s=5)
            self._worker = None

    # --- une base laissée par une version d'avant ----------------------------------------------------
    def ecrire_en_base(self, *instructions: tuple[str, tuple]) -> None:
        """Écrit dans la base du scénario ce que l'app d'aujourd'hui n'écrit plus, comme une version d'avant l'y a
        laissé (un nom, une notification, la liste des migrations reçues) : des instructions SQL avec leurs
        paramètres, dans une seule transaction. Pour poser une situation, jamais pour lire ce que l'app montre."""
        from api import db

        conn = db.connexion()
        try:
            with db.transaction(conn):
                for sql, parametres in instructions:
                    conn.execute(sql, parametres)
        finally:
            conn.close()

    def rouvrir(self) -> None:
        """L'app se ferme, puis se rouvre sur les mêmes données (base, réglages, styles, scripts, dossiers des
        projets), comme quand on la relance après une mise à jour : à sa réouverture, elle applique les migrations
        qui manquent à sa base, après en avoir gardé une copie. Le travail de fond s'arrête avec elle ; le tour
        suivant (un_tour, travailler) le fait repartir."""
        from fastapi.testclient import TestClient

        from api.main import create_app

        self.arreter()
        self.client.__exit__(None, None, None)
        client = TestClient(create_app())
        try:
            client.__enter__()
        except Exception as e:  # noqa: BLE001 - une migration qui casse se dit en clair, au lieu d'une pile
            ko(f"l'app ne se rouvre pas sur ses données : {type(e).__name__}: {e}")
        self.client = client

    # --- les doublures -------------------------------------------------------------------------------
    def appels(self, outil: str, commande: str | None = None) -> list[dict]:
        """Ce que l'app a demandé à une doublure (blender, gltf_validator), ou à Meshy et Claude simulés sous l'œil du
        banc (meshy : image_vers_3d avec l'image envoyée, telecharger avec l'objet 3D livré, chacun avec son
        empreinte ; claude : voir demandes_claude). Un import de Blender (« importer ») note le fichier ouvert : son
        chemin (glb), l'empreinte de son contenu, ce qu'il pèse sur le disque (taille) et ce que son en-tête de .glb
        annonce (annonce), en octets : les deux sont égaux pour un fichier entier, différents pour un fichier tronqué.
        """
        journal = self.doublures / "appels.jsonl"
        if not journal.is_file():
            return []
        lignes = [
            json.loads(x) for x in journal.read_text(encoding="utf-8").splitlines() if x.strip()
        ]
        return [
            x
            for x in lignes
            if x["outil"] == outil and (commande is None or x.get("commande") == commande)
        ]

    def programmer(self, outil: str, commande: str, **reponse) -> None:
        """La prochaine fois que l'app lance `commande`, la doublure répond ceci (erreur=…, plante=True, erreurs=[…] ;
        pour « finir », pied=0.03 : l'objet fini flotte à 3 cm du sol ; couleur="#3C78C4" : il est peint de cette
        couleur, tous ses niveaux de détail ; proportions=[1, 0.5, 1] : il est fini aussi large que haut, à sa plus
        grande dimension prévue ; pour « exporter », pied=0.03 : le .fbx sort 3 cm au-dessus du sol ; echelle=100 :
        il sort 100 fois trop grand ; pour « importer », tronque=True : le fichier reçu est tronqué pour de bon sur le
        disque, coupé à la moitié de ses octets comme un téléchargement arrêté en route ; son import échoue comme dans
        le vrai Blender, et tout import suivant de ce fichier aussi)."""
        # Le dossier des doublures n'existe qu'après leur premier appel : un scénario programme souvent avant.
        self.doublures.mkdir(parents=True, exist_ok=True)
        fichier = self.doublures / f"file_{outil}.json"
        file = json.loads(fichier.read_text(encoding="utf-8")) if fichier.is_file() else []
        file.append({"commande": commande, **reponse})
        fichier.write_text(json.dumps(file, ensure_ascii=False), encoding="utf-8")

    # --- les scripts de l'app --------------------------------------------------------------------------
    def ecrire_script(self, type_objet: str, modele: str = "caisse") -> str:
        """Un script de plus dans le dossier des scripts de l'app, comme Claude Code en écrit un à la demande d'un
        objet « à créer » : il sait fabriquer `type_objet`. Le banc ne sait pas écrire un vrai script : c'est celui de
        `modele`, un script du dépôt, sous le nom du type. L'app le trouve pour les listes proposées ensuite. Renvoie
        le nom du script."""
        from api.services.generateurs_registre import normaliser_type

        type_objet = normaliser_type(type_objet)
        nom = type_objet.replace(" ", "_")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", nom):
            ko(f"le banc ne sait pas nommer un script pour le type d'objet {type_objet!r}")
        dossier = self.dossier / "generators"
        if not (dossier / f"{modele}.py").is_file():
            ko(f"le script « {modele} », que le banc reprend, n'est pas dans {dossier}")
        titre = f"Script du banc pour « {type_objet} »"
        script = SCRIPT_DU_BANC.format(modele=modele, nom=nom, titre=titre, type_objet=type_objet)
        (dossier / f"{nom}.py").write_text(script, encoding="utf-8")
        return nom

    # --- les services simulés ------------------------------------------------------------------------
    def demandes_meshy(self, genre: str | None = None) -> list[dict]:
        """Ce que Meshy simulé a reçu, dans l'ordre des demandes : genre (« image » ou « 3d ») et entrée
        (prompt, images et n pour une image ; image et options pour un objet 3D).

        Lu dans l'état que l'adaptateur simulé tient lui-même (lots/.simule/meshy.json) : c'est ce que le vrai
        Meshy recevrait, et non ce que l'app a noté dans ses tâches."""
        etat = self.dossier / "lots" / ".simule" / "meshy.json"
        if not etat.is_file():
            return []
        taches = json.loads(etat.read_text(encoding="utf-8") or "{}").get("taches", {})
        return [
            {"genre": t["genre"], **t["entree"]}
            for t in taches.values()
            if genre is None or t["genre"] == genre
        ]

    def demandes_claude(self, commande: str | None = None) -> list[dict]:
        """Ce que Claude simulé a reçu, dans l'ordre des demandes (journal des doublures, outil « claude ») :
        completer_json (une réponse JSON, comme la demande de liste) avec system, user et le titre de son schéma ;
        avis_rendus (un avis sur des images) avec nombre, images (les noms de fichiers) et empreintes (celle du
        contenu de chaque image, dans le même ordre).

        Noté par le banc au moment où l'adaptateur simulé reçoit la demande : c'est ce que le vrai Claude recevrait."""
        return self.appels("claude", commande)

    # --- Créer -------------------------------------------------------------------------------------
    def creer_projet(
        self, besoin: str, theme: str = "", nom: str = "", style_id: int | None = None
    ) -> dict:
        """« Créer » : le projet est créé, la liste d'objets est demandée, le travail de fond la prépare."""
        corps = {"besoin": besoin, "theme": theme, "nom": nom}
        if style_id is not None:
            corps["style_id"] = style_id
        projet = self.appeler("POST", "/lots", 201, json=corps).corps
        self.appeler("POST", f"/lots/{projet['id']}/proposition", 202)
        self.travailler()
        return projet

    def projet(self, lot_id: int, etape: str = "brief") -> dict:
        return self.lire(f"/lots/{lot_id}?etape={etape}")

    def projets(self, groupe: str = "tous") -> dict:
        return self.lire(f"/lots?groupe={groupe}")

    # --- Objets ------------------------------------------------------------------------------------
    def objets(self, lot_id: int) -> dict:
        return self.lire(f"/lots/{lot_id}/objets")

    def objet(self, lot_id: int, nom: str) -> dict:
        for o in self.objets(lot_id)["objets"]:
            if o["nom"] == nom:
                return o
        ko(f"l'objet « {nom} » n'est pas dans la liste du projet {lot_id}")
        raise AssertionError  # pour les vérificateurs de types

    def modifier_objet(self, lot_id: int, objet_id: int, **champs) -> Reponse:
        return self.appeler("PATCH", f"/lots/{lot_id}/objets/{objet_id}", json=champs)

    def valider_objets(self, lot_id: int) -> Reponse:
        """« Générer les références → » : la liste est validée, les looks se préparent."""
        r = self.appeler("POST", f"/lots/{lot_id}/valider-brief")
        if r.code == 200:
            self.travailler()
        return r

    # --- Look --------------------------------------------------------------------------------------
    def look(self, lot_id: int) -> dict:
        return self.lire(f"/lots/{lot_id}/references")

    def choisir_look(self, lot_id: int, objet_id: int, proposition_id: int) -> Reponse:
        return self.appeler(
            "PUT",
            f"/lots/{lot_id}/objets/{objet_id}/reference",
            json={"proposition_id": proposition_id},
        )

    def lancer_fabrication(self, lot_id: int) -> Reponse:
        """« Lancer la fabrication » depuis le Look ; le travail de fond fabrique."""
        r = self.appeler("POST", f"/lots/{lot_id}/lancer")
        if r.code == 202:
            self.travailler()
        return r

    # --- Fabrication et Validation -----------------------------------------------------------------
    def fabrication(self, lot_id: int) -> dict:
        return self.lire(f"/lots/{lot_id}/generation")

    def validation(self, lot_id: int) -> dict:
        return self.lire(f"/lots/{lot_id}/validation")

    def decider(self, lot_id: int, objet_id: int, decision: str, **corps) -> Reponse:
        return self.appeler(
            "POST",
            f"/lots/{lot_id}/objets/{objet_id}/decision",
            json={"decision": decision, **corps},
        )

    # --- un parcours entier, pour les scénarios qui partent de la Validation ------------------------
    def projet_a_valider(self, besoin: str, nombre: int = 1) -> tuple[int, list[dict]]:
        """Crée un projet, garde les `nombre` premiers objets à fabriquer (passés en voie IA), retire les autres,
        choisit la première image de chacun, lance la fabrication et attend la fin. Renvoie le projet et ses objets
        tels que la Validation les montre."""
        projet = self.creer_projet(besoin)
        lot_id = projet["id"]
        a_fabriquer = [
            o
            for o in self.objets(lot_id)["objets"]
            if not o["retire"] and o["voie"] in ("ia", "code", "a_creer")
        ]
        attendu(
            len(a_fabriquer) >= nombre,
            f"la liste proposée n'a que {len(a_fabriquer)} objet(s) à fabriquer, il en faut {nombre}",
        )
        for o in a_fabriquer[nombre:]:
            self.modifier_objet(lot_id, o["id"], retenu=False)
        for o in a_fabriquer[:nombre]:
            if o["voie"] != "ia":
                self.modifier_objet(lot_id, o["id"], voie="ia")
        r = self.valider_objets(lot_id)
        attendu(r.code == 200, f"la liste du projet {lot_id} devait se valider : {r!r}")
        for o in self.look(lot_id)["objets"]:
            attendu(o["propositions"], f"« {o['nom']} » n'a aucune image proposée au Look")
            self.choisir_look(lot_id, o["id"], o["propositions"][0]["id"])
        r = self.lancer_fabrication(lot_id)
        attendu(r.code == 202, f"la fabrication du projet {lot_id} devait se lancer : {r!r}")
        return lot_id, self.validation(lot_id)["objets"]


def _espionner_meshy(monkeypatch) -> None:
    """Note, sans rien changer à ses réponses, ce que Meshy simulé reçoit et livre pour un objet 3D : l'image
    envoyée et l'objet téléchargé, avec l'empreinte de leur contenu (journal des doublures, outil « meshy »).
    L'app et le worker tournent dans ce processus : l'adaptateur simulé qu'ils créent est celui-ci.
    """
    from api.adapters.meshy.simule import MeshySimule
    from tests.acceptance.acceptance_doublures import empreinte, noter

    vrai_image_vers_3d, vrai_telecharger = MeshySimule.image_vers_3d, MeshySimule.telecharger

    def image_vers_3d(self, image, options=None):
        task_id = vrai_image_vers_3d(self, image, options)
        noter(
            "meshy",
            {
                "commande": "image_vers_3d",
                "id": task_id,
                "image": os.path.abspath(image),
                "empreinte": empreinte(image),
            },
        )
        return task_id

    def telecharger(self, task_id, dossier):
        chemin = vrai_telecharger(self, task_id, dossier)
        if Path(chemin).is_file():  # un objet 3D ; les images arrivent dans un dossier
            noter(
                "meshy",
                {
                    "commande": "telecharger",
                    "id": task_id,
                    "chemin": os.path.abspath(chemin),
                    "empreinte": empreinte(chemin),
                },
            )
        return chemin

    monkeypatch.setattr(MeshySimule, "image_vers_3d", image_vers_3d)
    monkeypatch.setattr(MeshySimule, "telecharger", telecharger)


def _espionner_claude(monkeypatch) -> None:
    """Note, sans rien changer à ses réponses, ce que Claude simulé reçoit (journal des doublures, outil « claude ») :
    pour une réponse JSON, ses messages système et utilisateur (un scénario lit ce que la demande de liste dit à
    Claude) ; pour un avis, les images reçues, avec leur nom et l'empreinte de leur contenu (un scénario prouve quelles
    images partent). Noté avant de répondre : une demande compte même si la réponse échoue. L'app et le worker tournent
    dans ce processus : l'adaptateur simulé qu'ils créent est celui-ci.
    """
    from api.adapters.claude.simule import ClaudeSimule
    from tests.acceptance.acceptance_doublures import empreinte, noter

    vrai_completer_json, vrai_avis_rendus = ClaudeSimule.completer_json, ClaudeSimule.avis_rendus

    def completer_json(self, system, user, schema, *args, **kwargs):
        noter(
            "claude",
            {
                "commande": "completer_json",
                "system": str(system),
                "user": str(user),
                "schema": schema.get("title") if isinstance(schema, dict) else None,
            },
        )
        return vrai_completer_json(self, system, user, schema, *args, **kwargs)

    def avis_rendus(self, images, *args, **kwargs):
        recues = list(images or [])
        noter(
            "claude",
            {
                "commande": "avis_rendus",
                "nombre": len(recues),
                "images": [Path(str(i)).name for i in recues],
                "empreintes": [empreinte(str(i)) for i in recues],
            },
        )
        return vrai_avis_rendus(self, recues, *args, **kwargs)

    monkeypatch.setattr(ClaudeSimule, "completer_json", completer_json)
    monkeypatch.setattr(ClaudeSimule, "avis_rendus", avis_rendus)


def _commande(bin_: Path, nom: str) -> None:
    """Une commande `nom` en tête du PATH qui lance la doublure avec le Python du banc."""
    chemin = bin_ / nom
    chemin.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{DOUBLURES}" {nom} "$@"\n', encoding="utf-8"
    )
    chemin.chmod(chemin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture
def atelier(tmp_path, monkeypatch):
    """Une app neuve : base, config, styles, générateurs et projets dans un dossier jetable ; doublures au PATH."""
    config = tmp_path / "config.local.yaml"
    brut = yaml.safe_load((RACINE / "config.local.example.yaml").read_text(encoding="utf-8")) or {}
    brut.setdefault("blender", {})["chemin"] = "blender"
    brut.setdefault("gltf_validator", {})["chemin"] = "gltf_validator"
    config.write_text(yaml.safe_dump(brut, allow_unicode=True, sort_keys=False), encoding="utf-8")
    ignorer = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(RACINE / "style", tmp_path / "style", ignore=ignorer)
    shutil.copytree(RACINE / "generators", tmp_path / "generators", ignore=ignorer)
    (tmp_path / "lots").mkdir()
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    _commande(bin_, "blender")
    _commande(bin_, "gltf_validator")
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("ATELIER_DOUBLURES", str(tmp_path / "doublures"))
    monkeypatch.setenv("ATELIER_DB", str(tmp_path / "atelier.db"))
    monkeypatch.setenv("ATELIER_CONFIG", str(config))
    monkeypatch.setenv("ATELIER_LOTS", str(tmp_path / "lots"))
    monkeypatch.setenv("ATELIER_STYLES", str(tmp_path / "style"))
    monkeypatch.setenv("ATELIER_GENERATEURS", str(tmp_path / "generators"))
    monkeypatch.chdir(tmp_path)
    _espionner_meshy(monkeypatch)
    _espionner_claude(monkeypatch)

    from fastapi.testclient import TestClient

    from api.main import create_app

    with TestClient(create_app()) as client:
        app = Atelier(tmp_path, client)
        try:
            yield app
        finally:
            app.arreter()
            # Rouverte par le scénario (rouvrir), l'app tourne dans un autre client : il se ferme ici.
            if app.client is not client:
                app.client.__exit__(None, None, None)


# --- le registre, le filtre et le rapport (greffon pytest) ---------------------------------------------------


def pytest_addoption(parser) -> None:
    groupe = parser.getgroup("scenarios", "scénarios d'Atelier 3D")
    groupe.addoption(
        "--phrases", default="", help="identifiants des phrases à jouer, séparés par des virgules"
    )
    groupe.addoption(
        "--rapport-json", default="", help="où écrire les résultats bruts, pour le lanceur"
    )


class _Registre:
    def __init__(self) -> None:
        self.phrases: dict[str, dict] = {}  # nodeid -> phrase
        self.erreurs: list[str] = []
        self.resultats: dict[str, dict] = {}
        self.total = 0


_REGISTRE = _Registre()


def pytest_collection_modifyitems(session, config, items) -> None:
    vus: dict[str, str] = {}
    for item in items:
        fichier = Path(str(item.fspath)).name
        if not fichier.startswith("scenarios_"):
            continue
        p = getattr(getattr(item, "function", None), "__phrase__", None)
        if p is None:
            _REGISTRE.erreurs.append(
                f"{item.nodeid} : ce test ne déclare aucune phrase (@phrase(...))"
            )
            continue
        if p["id"] in vus:
            _REGISTRE.erreurs.append(
                f"{p['id']} est déclarée deux fois : {vus[p['id']]} et {item.nodeid}"
            )
            continue
        vus[p["id"]] = item.nodeid
        _REGISTRE.phrases[item.nodeid] = {**p, "theme": _theme(item)}
    _REGISTRE.total = len(_REGISTRE.phrases)
    demandes = [x.strip() for x in config.getoption("--phrases").split(",") if x.strip()]
    inconnues = [x for x in demandes if x not in vus]
    if inconnues:
        _REGISTRE.erreurs.append("phrase(s) inconnue(s) : " + ", ".join(inconnues))
    if _REGISTRE.erreurs:
        _ecrire_json(config)
        raise pytest.UsageError(
            "registre des phrases en erreur :\n- " + "\n- ".join(_REGISTRE.erreurs)
        )
    if demandes:
        gardes = [i for i in items if _REGISTRE.phrases.get(i.nodeid, {}).get("id") in demandes]
        config.hook.pytest_deselected(items=[i for i in items if i not in gardes])
        items[:] = gardes
        _REGISTRE.phrases = {i.nodeid: _REGISTRE.phrases[i.nodeid] for i in gardes}


def _theme(item) -> str:
    module = getattr(item, "module", None)
    return getattr(module, "THEME", None) or Path(str(item.fspath)).stem


def pytest_runtest_logreport(report) -> None:
    p = _REGISTRE.phrases.get(report.nodeid)
    if p is None:
        return
    r = _REGISTRE.resultats.setdefault(report.nodeid, {"ok": True, "messages": []})
    if report.failed:
        r["ok"] = False
        texte = getattr(report.longrepr, "reprcrash", None)
        message = texte.message if texte is not None else str(report.longrepr)
        etape = {"setup": "préparation", "teardown": "rangement"}.get(report.when, "")
        r["messages"].append((f"[{etape}] " if etape else "") + message.strip())
    elif report.skipped:
        r["ok"] = False
        r["messages"].append("sauté : un scénario ne se saute pas")


def _ecrire_json(config) -> None:
    chemin = config.getoption("--rapport-json")
    if not chemin:
        return
    lignes = [
        {
            **p,
            "ok": _REGISTRE.resultats.get(n, {}).get("ok", False),
            "messages": _REGISTRE.resultats.get(n, {}).get("messages", ["pas joué"]),
        }
        for n, p in _REGISTRE.phrases.items()
    ]
    Path(chemin).write_text(
        json.dumps(
            {"total": _REGISTRE.total, "phrases": lignes, "erreurs": _REGISTRE.erreurs},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def pytest_sessionfinish(session, exitstatus) -> None:
    _ecrire_json(session.config)
