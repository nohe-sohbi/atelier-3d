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
  l'empreinte de leur contenu, dans le journal des doublures. Un scénario peut le faire dessiner lentement
  (retenir_images) : il rend les premières images commandées et garde les suivantes « en cours de dessin », le temps
  de regarder l'app et d'y cliquer pendant le dessin (pendant_le_dessin), puis les rend (rendre_images). Il peut
  aussi refuser les prochains objets 3D commandés (refuser_objets), comme le vrai Meshy refuse une demande qu'il juge
  invalide : rien n'est commandé ni débité. Ses réponses ne changent pas autrement, ni ce qu'il débite.
- Deux envois au même instant (en_meme_temps) : le même geste parti deux fois ensemble, comme un double clic ou deux
  onglets, que l'API sert en parallèle comme le serveur de l'app. Pendant ces envois, la base est lente comme sur un
  disque occupé (chaque instruction SQL attend un peu avant de partir) : les envois se croisent dans l'app, quel que
  soit l'instant où chacun y arrive. Ce que l'app lit et écrit ne change pas, seulement le temps qu'elle y met.
- Claude simulé aussi : pour une réponse JSON (la demande de liste), ses messages système et utilisateur ; pour un
  avis sur des images, les images reçues, avec leur nom et l'empreinte de leur contenu.
- Les programmes que l'app lance (Blender, glTF-Validator) sont doublés au bout du PATH : acceptance_doublures.py.
- Aucun réseau : toute connexion vers une autre machine pendant un scénario est refusée, avec son adresse.
- Une base d'avant : un scénario peut écrire dans la base ce qu'une version d'avant de l'app y laissait
  (ecrire_en_base), puis fermer l'app et la rouvrir sur les mêmes données (rouvrir) : à sa réouverture, elle applique
  les migrations qui manquent à sa base, comme chez Nohé après une mise à jour.
- Le jour et l'heure : un scénario peut dire quel jour on est (nous_sommes_le : « nous sommes le 14 décembre 2026 à
  10 h »), pour l'app entière, l'API comme le travail de fond ; l'horloge avance ensuite d'elle-même, comme une
  montre, et le scénario peut la faire passer à un autre jour (« le 10 décembre »). Un scénario qui ne le dit pas
  garde l'heure réelle. Rien ne change dans l'app : time-machine (une dépendance de développement) remplace l'heure
  que Python donne, dans tout le processus.
- L'ordinateur et le téléphone : le client de test du banc est l'ordinateur où tourne l'app, qui l'ouvre à son
  adresse sur la machine (ADRESSE_DE_L_APP, celle de l'API) : ses gestes partent de la boucle locale, sous ce nom
  (l'en-tête Host), sans rien de plus ; un scénario peut y ajouter un en-tête (appeler(..., headers=...)), comme un
  navigateur l'ajoute. Un scénario peut aussi jouer un autre appareil du réseau (telephone), qui ouvre l'app par
  l'interface ouverte au réseau (`python dev.py --reseau`), à l'adresse de l'ordinateur sur le réseau
  (ADRESSE_SUR_LE_RESEAU) : ses gestes arrivent à l'API de l'adresse locale du mandataire de l'interface, sous ce nom,
  avec l'adresse du téléphone dans l'en-tête que le mandataire ajoute (X-Forwarded-For) ; il garde ses cookies, comme
  son navigateur.
- Le lanceur de l'app (dev.py) : un scénario peut lancer l'app pour la première fois (premier_lancement : le fichier
  des réglages n'existe pas encore, le lanceur le prépare, puis l'app démarre), et lire ce que le lanceur lit à chaque
  tour de sa boucle (relance_demandee : « Relancer » demandé depuis l'app, il relance le travail de fond). Le lanceur
  réel, chargé depuis son fichier : ni l'API, ni le worker, ni l'interface ne sont lancés à part.

Réglages de l'app changés par le banc : les chemins (ATELIER_DB, ATELIER_CONFIG, ATELIER_LOTS, ATELIER_STYLES,
ATELIER_GENERATEURS), le chemin de Blender (« blender », la doublure ; au premier lancement, celui que le lanceur trouve
sur la machine : la doublure, par son chemin complet), l'attente avant une relance du worker (0 s au lieu de 5 s, le
nombre de tentatives est gardé), et, pour un scénario qui le demande (nous_sommes_le), le jour et l'heure de l'app
entière.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import socket
import sqlite3
import stat
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

RACINE = Path(__file__).resolve().parents[2]
DOUBLURES = Path(__file__).with_name("acceptance_doublures.py")
STATUTS = ("observed", "validated", "rejected")
TOURS_MAX = 60
ATTENTE_TOUR_S = 120
# Pendant deux envois au même instant (en_meme_temps), chaque instruction SQL de l'app attend ce temps avant de partir,
# comme sur un disque occupé.
DISQUE_LENT_S = 0.005
# Le mandataire de l'interface ouverte au réseau (Vite, `python dev.py --reseau`) tourne sur l'ordinateur : ce qu'un
# autre appareil envoie arrive à l'API de cette adresse locale, l'adresse de l'appareil dans X-Forwarded-For.
MANDATAIRE = ("127.0.0.1", 51234)
# L'ordinateur où tourne l'app l'ouvre à l'adresse de l'API sur la machine (`python -m api`, qui sert aussi l'interface
# construite) : ses gestes partent de la boucle locale (ORDINATEUR, l'adresse de son navigateur), et arrivent sous ce
# nom, celui que son navigateur écrit dans l'en-tête Host.
ADRESSE_DE_L_APP = "http://127.0.0.1:8000"
ORDINATEUR = ("127.0.0.1", 50000)
# Un autre appareil ouvre l'interface ouverte au réseau à l'adresse de l'ordinateur sur le réseau (Vite, port 5173) :
# le mandataire garde ce nom (changeOrigin: false, web/vite.config.ts), sous lequel ses gestes arrivent à l'API.
ADRESSE_SUR_LE_RESEAU = "http://192.168.1.10:5173"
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

    @classmethod
    def erreur_inattendue(cls, methode: str, chemin: str, e: Exception) -> Reponse:
        """Une erreur que l'app n'a pas rattrapée : elle répond 500 (« L'app a rencontré une erreur inattendue »), et
        le client de test relance l'erreur au lieu de rendre cette réponse. Le corps garde le nom et le texte de
        l'erreur, pour le message d'échec."""
        r = cls.__new__(cls)
        r.methode, r.chemin, r.code = methode, chemin, 500
        r.corps = f"{type(e).__name__}: {e}"
        return r


class _Retenue:
    """Ce que Meshy simulé retient (Atelier.retenir_images) : des images commandées après la retenue, il rend les
    `rendues` premières ; les suivantes restent « en cours de dessin » chez lui jusqu'à ce qu'il les rende. Partagée
    par le banc et l'adaptateur simulé, que l'API et le travail de fond appellent depuis leurs fils."""

    def __init__(self) -> None:
        self.verrou = threading.Lock()
        self.rendues: int | None = None  # None : Meshy rend chaque image, comme d'habitude
        self.commandees: list[str] = []  # les images commandées depuis la retenue, dans l'ordre
        self.pretes: set[str] = set()  # celles qu'il rend, que l'app a lues prêtes
        # Une image retenue : ses lectures par l'app après les images rendues.
        self.relues: dict[str, int] = {}
        self.atteinte = threading.Event()  # l'app a reçu les images rendues, et attend les autres

    def reprendre(self, rendues: int | None) -> None:
        with self.verrou:
            self.rendues = rendues
            self.commandees, self.pretes, self.relues = [], set(), {}
            self.atteinte.clear()


class _Refus:
    """Les objets 3D que Meshy simulé refuse (Atelier.refuser_objets) : les `restants` prochains commandés sont refusés
    à la commande, comme le vrai Meshy refuse une demande qu'il juge invalide (« demande refusée par Meshy ») ; rien
    n'est commandé ni débité. Partagé par le banc et l'adaptateur simulé, que le travail de fond appelle depuis ses
    fils."""

    def __init__(self) -> None:
        self.verrou = threading.Lock()
        self.restants = 0

    def programmer(self, nombre: int) -> None:
        with self.verrou:
            self.restants = max(0, int(nombre))

    def prendre(self) -> bool:
        """Vrai si la commande qui arrive est refusée ; elle compte alors parmi les refus programmés."""
        with self.verrou:
            if self.restants <= 0:
                return False
            self.restants -= 1
            return True


class _Horloge:
    """Le jour et l'heure de l'app d'un scénario (Atelier.nous_sommes_le). Tant que le scénario ne dit rien, l'heure
    réelle, sans rien remplacer. Ensuite, time-machine remplace l'heure que Python donne (datetime.now, date.today,
    time.time, time.localtime…) dans tout le processus, donc dans tous ses fils : la route que l'API sert dans son pool,
    chaque envoi d'en_meme_temps, le travail de fond et ses tâches, Meshy et Claude simulés. L'heure part de la date
    dite et avance d'elle-même, comme une montre : l'app voit le temps passer entre deux gestes.

    Il ne touche pas aux horloges qui mesurent une durée (time.monotonic, time.perf_counter), celles des attentes du
    banc (un tour du travail de fond, une barrière, un délai de 120 s) et des attentes des fils : rien ne s'y fige. Les
    programmes que l'app lance (les doublures de Blender et du vérificateur) gardent l'heure de la machine. Le
    scénario fini, l'heure réelle revient (arreter), avant le scénario suivant."""

    def __init__(self) -> None:
        self._voyage = None  # le voyage dans le temps de time-machine, une fois l'heure dite
        self._en_route = None  # ce qui le fait passer à une autre date

    def regler(self, quand: str) -> None:
        try:
            instant = datetime.fromisoformat(quand)
        except ValueError:
            instant = None
        if instant is None:
            ko(f"banc d'essai : « {quand} » n'est pas une date (attendu : « 2026-12-14 10:00 »)")
            raise AssertionError  # pour les vérificateurs de types
        # Une date sans fuseau est à l'heure de la machine, comme l'horloge de son écran.
        horodatage = instant.timestamp()
        try:
            import time_machine
        except ImportError:
            time_machine = None
        if time_machine is None:
            ko(
                "banc d'essai : dire le jour et l'heure de l'app demande time-machine, une dépendance de "
                'développement : pip install -e ".[dev]"'
            )
            raise AssertionError  # pour les vérificateurs de types
        if self._voyage is None:
            self._voyage = time_machine.travel(horodatage, tick=True)
            self._en_route = self._voyage.start()
        else:
            self._en_route.move_to(horodatage)

    def arreter(self) -> None:
        if self._voyage is not None:
            self._voyage.stop()
            self._voyage = self._en_route = None


class Appareil:
    """Un autre appareil du réseau (Atelier.telephone), qui ouvre l'app par l'interface ouverte au réseau (`python dev.py
    --reseau`), à l'adresse de l'ordinateur sur le réseau (ADRESSE_SUR_LE_RESEAU). Ses gestes passent par le
    mandataire de l'interface, qui tourne sur l'ordinateur : ils arrivent donc à l'API de l'adresse locale du
    mandataire (MANDATAIRE), sous ce nom (l'en-tête Host, que le mandataire garde), avec l'adresse de l'appareil dans
    l'en-tête que le mandataire ajoute, X-Forwarded-For (la dernière adresse ajoutée fait foi). Il garde ses cookies
    d'un geste à l'autre, comme le navigateur du téléphone. Le client de test du banc (Atelier.appeler) n'a pas cet
    en-tête : il est l'ordinateur où tourne l'app."""

    def __init__(self, app, adresse: str) -> None:
        from fastapi.testclient import TestClient

        self.adresse, self.app = adresse, app
        self.client = TestClient(
            app,
            base_url=ADRESSE_SUR_LE_RESEAU,
            client=MANDATAIRE,
            headers={"X-Forwarded-For": adresse},
        )

    def appeler(
        self, methode: str, chemin: str, attendu_code: int | None = None, **kwargs
    ) -> Reponse:
        r = Reponse(methode, chemin, self.client.request(methode, "/api" + chemin, **kwargs))
        if attendu_code is not None and r.code != attendu_code:
            ko(
                f"depuis le téléphone ({self.adresse}), {methode} {chemin} devait répondre {attendu_code}, l'app "
                f"répond {r.code} : {r.corps!r}"[:900]
            )
        return r

    def lire(self, chemin: str) -> Any:
        return self.appeler("GET", chemin, 200).corps

    def fermer(self) -> None:
        self.client.close()


def _ordinateur(app):
    """Le client de test de l'ordinateur où tourne l'app : il l'ouvre à l'adresse de l'API sur la machine
    (ADRESSE_DE_L_APP), depuis la boucle locale (ORDINATEUR), sans rien de plus, comme l'app elle-même."""
    from fastapi.testclient import TestClient

    return TestClient(app, base_url=ADRESSE_DE_L_APP, client=ORDINATEUR)


def _lanceur():
    """Le lanceur de l'app (dev.py, à la racine du dépôt), chargé depuis son fichier : il n'est dans aucun paquet. Le
    charger ne lance rien ; ce qu'il fait au premier lancement et à chaque tour de sa boucle, il le fait avec l'app du
    scénario (ses chemins, sa base)."""
    spec = importlib.util.spec_from_file_location("atelier_lanceur", RACINE / "dev.py")
    if spec is None or spec.loader is None:
        ko(f"banc d'essai : le lanceur de l'app ({RACINE / 'dev.py'}) ne se charge pas")
        raise AssertionError  # pour les vérificateurs de types
    lanceur = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lanceur)
    return lanceur


class Atelier:
    """L'app d'un scénario, et les gestes de l'utilisateur dans ses écrans."""

    def __init__(
        self,
        dossier: Path,
        client,
        retenue: _Retenue | None = None,
        disque_lent: threading.Event | None = None,
        horloge: _Horloge | None = None,
        refus: _Refus | None = None,
    ) -> None:
        self.dossier = dossier
        self.client = client
        self.doublures = dossier / "doublures"
        self._worker = None
        self._retenue = retenue or _Retenue()
        self._disque_lent = disque_lent or threading.Event()
        self._horloge = horloge or _Horloge()
        self._refus = refus or _Refus()
        self._appareils: dict[str, Appareil] = {}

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

    def en_meme_temps(self, methode: str, chemin: str, fois: int = 2, **kwargs) -> list[Reponse]:
        """Le même envoi parti `fois` fois au même instant, comme un double clic qui part deux fois, ou deux onglets
        qui cliquent ensemble : un fil par envoi, lâchés ensemble par une barrière ; l'API les sert en parallèle, une
        route par fil, comme le serveur de l'app. Pendant les envois, l'interpréteur passe d'un fil à l'autre aussi
        souvent qu'il le peut, et la base est lente comme sur un disque occupé (DISQUE_LENT_S avant chaque instruction
        SQL) : les envois se croisent dans l'app, quel que soit l'instant où chacun y arrive. Renvoie les réponses dans
        l'ordre des fils ; une erreur que l'app n'a pas rattrapée y est une réponse 500 (Reponse.erreur_inattendue).
        """
        barriere = threading.Barrier(fois)
        reponses: list[Reponse | None] = [None] * fois

        def envoyer(i: int) -> None:
            try:
                barriere.wait(ATTENTE_TOUR_S)
            except threading.BrokenBarrierError:
                return
            try:
                r = self.client.request(methode, "/api" + chemin, **kwargs)
                reponses[i] = Reponse(methode, chemin, r)
            except Exception as e:  # noqa: BLE001 - le client de test relance l'erreur que l'app n'a pas rattrapée
                reponses[i] = Reponse.erreur_inattendue(methode, chemin, e)

        fils = [threading.Thread(target=envoyer, args=(i,), daemon=True) for i in range(fois)]
        intervalle = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)
        self._disque_lent.set()
        try:
            for f in fils:
                f.start()
            for f in fils:
                f.join(ATTENTE_TOUR_S)
        finally:
            self._disque_lent.clear()
            sys.setswitchinterval(intervalle)
        muets = [i + 1 for i, r in enumerate(reponses) if r is None]
        if muets:
            ko(
                f"{methode} {chemin}, envoyé {fois} fois en même temps : l'envoi n° "
                f"{', '.join(map(str, muets))} n'a pas eu de réponse en {ATTENTE_TOUR_S} s"
            )
        return [r for r in reponses if r is not None]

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
        from api.main import create_app

        self.arreter()
        self.client.__exit__(None, None, None)
        client = _ordinateur(create_app())
        try:
            client.__enter__()
        except Exception as e:  # noqa: BLE001 - une migration qui casse se dit en clair, au lieu d'une pile
            ko(f"l'app ne se rouvre pas sur ses données : {type(e).__name__}: {e}")
        self.client = client

    # --- un autre appareil du réseau -------------------------------------------------------------------
    def telephone(self, adresse: str = "192.168.1.42") -> Appareil:
        """Le téléphone à cette adresse du réseau, qui ouvre l'app par l'interface ouverte au réseau : ses gestes
        (appeler, lire) arrivent par le mandataire de l'interface (Appareil). Le même appareil d'un appel à l'autre,
        avec ses cookies ; un autre téléphone a une autre adresse."""
        appareil = self._appareils.get(adresse)
        if appareil is None or appareil.app is not self.client.app:
            appareil = self._appareils[adresse] = Appareil(self.client.app, adresse)
        return appareil

    def fermer_les_appareils(self) -> None:
        for appareil in self._appareils.values():
            appareil.fermer()
        self._appareils = {}

    # --- le lanceur de l'app (dev.py) ----------------------------------------------------------------
    def premier_lancement(self) -> None:
        """L'app lancée pour la première fois par son lanceur (`python dev.py`), comme chez Nohé : le fichier des
        réglages n'existe pas encore ; le lanceur le prépare (preparer_config : la copie de config.local.example.yaml,
        avec le chemin de Blender qu'il trouve sur la machine, ici la doublure, par son chemin complet), puis l'app
        démarre sur les mêmes données (rouvrir). Le fichier que le banc avait écrit pour le scénario n'est plus là :
        à dire avant le premier geste."""
        (self.dossier / "config.local.yaml").unlink(missing_ok=True)
        _lanceur().preparer_config()
        self.rouvrir()

    def relance_demandee(self) -> bool:
        """Ce que le lanceur de l'app (dev.py) lit à chaque tour de sa boucle : vrai si « Relancer » a été demandé
        depuis l'app depuis sa dernière lecture ; il relance alors le travail de fond. Une demande lue ne se relit
        pas. Sa propre lecture (relance_demandee), dans la base du scénario."""
        return bool(_lanceur().relance_demandee())

    # --- le jour et l'heure --------------------------------------------------------------------------
    def nous_sommes_le(self, quand: str) -> None:
        """« Nous sommes le 14 décembre 2026 à 10 h » : nous_sommes_le("2026-12-14 10:00"), à l'heure de la machine.
        L'app entière le voit, l'API comme le travail de fond, dans tous leurs fils ; puis l'heure avance d'elle-même,
        comme une montre. Appelé de nouveau, l'app passe à cette autre date (« le 10 décembre », quelques jours ou
        quelques minutes plus tard), sans s'arrêter. Le dire avant le premier geste : ce que l'app a écrit avant
        (ses migrations, au démarrage) garde l'heure réelle. Les attentes du banc ne s'y figent pas (_Horloge), et le
        scénario suivant retrouve l'heure réelle."""
        self._horloge.regler(quand)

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

    # --- Meshy qui dessine lentement -----------------------------------------------------------------
    def retenir_images(self, rendues: int) -> None:
        """Meshy simulé dessine lentement : des images commandées à partir de maintenant, il rend les `rendues`
        premières, comme d'habitude ; les suivantes restent « en cours de dessin » chez lui, leur progression arrêtée
        à mi-chemin, jusqu'à rendre_images(). Il les débite à la commande, comme toujours."""
        self._retenue.reprendre(rendues)

    def pendant_le_dessin(self) -> None:
        """Le travail de fond prend ses tâches et les laisse tourner, sans que le scénario attende leur fin ; rend la
        main quand l'app a reçu de Meshy simulé les images qu'il rend (retenir_images) et qu'elle attend les autres :
        le scénario regarde l'app, et y clique, pendant le dessin. rendre_images() puis un_tour() ou travailler() mènent
        ensuite le travail au bout. KO si l'app n'en arrive pas là."""
        r = self._retenue
        if r.rendues is None:
            ko("banc d'essai : pendant_le_dessin() suit retenir_images(), qui dit quoi rendre")
        w = self.worker()
        w.tour()
        fin = time.monotonic() + ATTENTE_TOUR_S
        while not r.atteinte.wait(0.05):
            depasse = time.monotonic() > fin
            # Ce qu'il a pris est fini : un tour de plus prend la suite ; s'il n'y a plus rien à prendre, l'app
            # n'attend aucune image.
            if depasse or (w.attendre_fin(0.01) and not w.tour()):
                with r.verrou:
                    commandees, pretes = len(r.commandees), len(r.pretes)
                etat = f"tourne encore au bout de {ATTENTE_TOUR_S} s" if depasse else "a fini"
                ko(
                    f"l'app n'attend pas d'image que Meshy simulé retient : elle lui a commandé {commandees} image(s), "
                    f"et a reçu {pretes} des {r.rendues} qu'il rend ; le travail de fond {etat}"
                )

    def rendre_images(self) -> None:
        """Meshy simulé rend les images qu'il retenait, et toutes les suivantes, comme d'habitude."""
        self._retenue.reprendre(None)

    # --- Meshy qui refuse une commande ---------------------------------------------------------------
    def refuser_objets(self, nombre: int = 1) -> None:
        """Meshy simulé refuse les `nombre` prochains objets 3D que l'app lui commande, comme le vrai Meshy refuse une
        demande qu'il juge invalide (« demande refusée par Meshy ») : la commande ne passe pas, rien n'est débité, et
        l'app reçoit le même refus que du vrai. Les commandes suivantes passent comme d'habitude."""
        self._refus.programmer(nombre)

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


def _espionner_meshy(monkeypatch, retenue: _Retenue, refus: _Refus) -> None:
    """Note, sans rien changer à ses réponses, ce que Meshy simulé reçoit et livre pour un objet 3D : l'image
    envoyée et l'objet téléchargé, avec l'empreinte de leur contenu (journal des doublures, outil « meshy »).
    Quand un scénario le fait dessiner lentement (`retenue`), il dit « en cours de dessin » des images qu'il retient ;
    quand il lui fait refuser des objets 3D (`refus`), la commande est refusée avant de passer, comme un refus du vrai
    Meshy (RefusMeshy) ; rien d'autre ne change. L'app et le worker tournent dans ce processus : l'adaptateur simulé
    qu'ils créent est celui-ci.
    """
    from api.adapters.meshy.base import RefusMeshy
    from api.adapters.meshy.simule import MeshySimule
    from tests.acceptance.acceptance_doublures import empreinte, noter

    vrai_image_vers_3d, vrai_telecharger = MeshySimule.image_vers_3d, MeshySimule.telecharger
    vrai_image_vers_image, vrai_etat_tache = MeshySimule.image_vers_image, MeshySimule.etat_tache

    def image_vers_image(self, *args, **kwargs):
        task_id = vrai_image_vers_image(self, *args, **kwargs)
        with retenue.verrou:
            if retenue.rendues is not None:
                retenue.commandees.append(task_id)
        return task_id

    def etat_tache(self, task_id):
        vue = vrai_etat_tache(self, task_id)
        with retenue.verrou:
            if retenue.rendues is None or task_id not in retenue.commandees:
                return vue
            if retenue.commandees.index(task_id) < retenue.rendues:
                if vue.get("status") == "SUCCEEDED":
                    retenue.pretes.add(task_id)
                return vue
            # Une image retenue : toujours en cours de dessin, sans lien vers une image. Relue une deuxième fois après
            # que l'app a reçu les images rendues, elle dit que l'app a traité ce qu'elle a reçu et attend la suite.
            if len(retenue.pretes) >= retenue.rendues:
                retenue.relues[task_id] = retenue.relues.get(task_id, 0) + 1
                if retenue.relues[task_id] >= 2:
                    retenue.atteinte.set()
        en_cours = {k: v for k, v in vue.items() if k != "image_urls"}
        mi_chemin = min(int(vue.get("progress") or 0), 50)
        return {**en_cours, "status": "IN_PROGRESS", "progress": mi_chemin}

    def image_vers_3d(self, image, options=None):
        if refus.prendre():
            # Un refus programmé (Atelier.refuser_objets) : le message que le vrai Meshy donne à une demande refusée
            # (HTTP 400), avant que rien ne soit commandé ni débité.
            raise RefusMeshy("demande refusée par Meshy (refus programmé par le banc d'essai)")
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
    monkeypatch.setattr(MeshySimule, "image_vers_image", image_vers_image)
    monkeypatch.setattr(MeshySimule, "etat_tache", etat_tache)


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


def _ralentir_la_base(monkeypatch, lent: threading.Event) -> None:
    """Tant que `lent` est posé (deux envois au même instant, en_meme_temps), chaque instruction SQL de l'app attend
    DISQUE_LENT_S avant de partir, comme sur un disque occupé ; le reste du temps, la base va à sa vitesse. Ce que l'app
    lit et écrit ne change pas : seul s'allonge le temps entre deux instructions, celui où un second envoi peut se
    glisser. L'app ouvre ses connexions par sqlite3.connect (une par requête) : chacune reçoit ce ralenti, posé avant
    chaque instruction par le rappel de suivi de SQLite."""
    vrai_connect = sqlite3.connect

    def ralentir(_instruction: str) -> None:
        if lent.is_set():
            time.sleep(DISQUE_LENT_S)

    def connect(*args, **kwargs):
        conn = vrai_connect(*args, **kwargs)
        conn.set_trace_callback(ralentir)
        return conn

    monkeypatch.setattr(sqlite3, "connect", connect)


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
    retenue, disque_lent, horloge, refus = _Retenue(), threading.Event(), _Horloge(), _Refus()
    _espionner_meshy(monkeypatch, retenue, refus)
    _espionner_claude(monkeypatch)
    _ralentir_la_base(monkeypatch, disque_lent)

    from api.main import create_app

    try:
        with _ordinateur(create_app()) as client:
            app = Atelier(tmp_path, client, retenue, disque_lent, horloge, refus)
            try:
                yield app
            finally:
                app.arreter()
                app.fermer_les_appareils()
                # Rouverte par le scénario (rouvrir), l'app tourne dans un autre client : il se ferme ici.
                if app.client is not client:
                    app.client.__exit__(None, None, None)
    finally:
        # L'app fermée, l'heure réelle revient : le scénario suivant la garde.
        horloge.arreter()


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
