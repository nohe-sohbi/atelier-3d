"""La mémoire du projet dit-elle vrai ?

Chaque session lit `docs/produit.md`, `docs/architecture.md` et les fiches des idées (`docs/cas/`) avant de toucher à
l'app. Une mémoire qui ment est pire que pas de mémoire : la session suivante bâtit dessus sans le savoir. Ce contrôle
la confronte au dépôt :

1. ses sections sont là, et les phrases des scénarios sont trouvées : un réglage faux ne passe pas en silence ;
2. chaque nom cité entre accents graves existe dans le dépôt : un fichier, un dossier, une adresse, un nom du code ;
3. chaque phrase citée (G-07, ou une plage « G-07 à G-10 ») est une phrase des scénarios ;
4. chaque parcours est une carte de ses cas d'usage, et chaque phrase est rangée dans la colonne « Phrases » de l'un
   d'eux ;
5. chaque règle IN-nn citée est définie, et chaque décision a un vrai garde-fou ;
6. aucun mot retiré ne revient dans une phrase ;
7. chaque contournement a son marqueur dans le code, chaque marqueur sa ligne, et la version notée est celle que le
   dépôt fixe.

Il lit le code comme du texte, sans rien savoir d'un langage : le même fichier sert dans tous les projets, et seul
le bloc « Réglages » change. Ce qui demande de comprendre le code (les frontières entre modules, un mot retiré qui
revient dans ce que montre l'app), le contrôleur le vérifie sur chaque changement.

Lancer : `make memoire`, ou `python3 scripts/memoire.py`. Sortie 1 si la mémoire ment. Seule la bibliothèque standard
sert : le contrôle tourne sans rien installer.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

# Un texte écrit dans le code : entre guillemets triples, doubles, simples, ou accents graves.
LITTERAL = r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|`(?:[^`\\]|\\.)*`'

# --- Réglages : la seule partie qui change d'un projet à l'autre ------------------------------------------------

PRODUIT = (
    "PRODUIT.md"  # à la racine : docs/ est en lecture seule (régénéré depuis le cahier)
)
ARCHITECTURE = "ARCHITECTURE.md"
FICHES = "fiches"  # une fiche par idée cadrée avant son code
SCENARIOS = (
    "tests/acceptance",
)  # les dossiers des phrases : seuls leurs fichiers scenarios_* sont lus
CONTROLE = "scripts/memoire.py"  # ce fichier, dans le projet : il ne se compte pas comme du code
# Comment un scénario déclare sa phrase : son identifiant, puis son texte, écrit sur place (en un ou plusieurs
# morceaux) ou donné par le nom d'une constante du même fichier. Par défaut `phrase("G-07", "…")`.
PHRASE = re.compile(
    rf"""\bphrase\(\s*(?P<id>"[^"\n]*"|'[^'\n]*')\s*,\s*(?P<texte>{LITTERAL}|[A-Za-z_][\w.]*)"""
)
# Chaque appel, lisible ou non : un appel que PHRASE ne sait pas lire est une phrase perdue.
APPEL = re.compile(r"\bphrase\(")
# Les dossiers à ne pas lire quand le dépôt n'est pas sous git (sous git, le contrôle suit le .gitignore).
IGNORES = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "vendor",
    "dist",
    "build",
    "target",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

# --- Le reste ne change pas -------------------------------------------------------------------------------------

TICKS = re.compile(r"`([^`\n]+)`")
# Un identifiant (G-07, IN-16, C-02), et sa plage quand il en ouvre une (« G-07 à G-10 », « G-07 à 10 »).
ID = re.compile(r"\b([A-Z]{1,3})-(\d+)(?:\s+à\s+(?:([A-Z]{1,3})-)?(\d+))?\b")
UN_ID = re.compile(r"^([A-Z]{1,3})-(\d+)$")
RESERVES = {"IN": "aux règles", "C": "aux contournements"}
# Une valeur plutôt qu'un nom : une commande, un nombre, une unité, une version, une option, un gabarit, une URL.
VALEUR = re.compile(
    r"""[\s"'=*…|,;()?]|^[-$<{%~]|://|^[v^]?\d|^(true|false|null|none|nil)$""",
    re.IGNORECASE,
)
EPINGLE = re.compile(
    r"^(@?[^@=\s]+?)(==|@)([\w.+\-^~]+)$"
)  # nom==1.2.3, nom@1.2.3, @espace/nom@^1.2.0
MARQUEUR = re.compile(r"Contournement (C-\d+)")
COMMENTAIRE = re.compile(r"^\s*(#|//|;|--|/\*|\*)")
GUILLEMETS = re.compile(r"«\s*([^»]+?)\s*»")
# Les sections que le contrôle lit : renommée, une section éteindrait son contrôle sans que rien ne se voie.
REQUISES = {
    PRODUIT: (
        "Mots retirés",
        "Les parcours",
        "Les règles",
        "Les décisions en vigueur",
        "Les chantiers",
    ),
    ARCHITECTURE: ("Les contournements",),
}
LIMITE = 2_000_000  # au-delà, un fichier est une donnée, pas du code


@dataclass
class Controle:
    nom: str
    vus: int = 0
    erreurs: list[str] = field(default_factory=list)


@dataclass
class Rapport:
    controles: list[Controle] = field(default_factory=list)

    @property
    def ment(self) -> bool:
        return any(c.erreurs for c in self.controles)


@dataclass
class Tableau:
    entete: list[str]
    lignes: list[
        tuple[list[str], int]
    ]  # les cellules, et le numéro de la ligne dans le texte lu


def lister(racine: Path) -> list[str]:
    """Les fichiers du dépôt, en chemins relatifs : ceux que git suit ou ne refuse pas, sinon tout sauf IGNORES."""
    try:
        haut = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=racine,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if haut and Path(haut).resolve() == racine.resolve():
            sortie = subprocess.run(
                ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                cwd=racine,
                capture_output=True,
                check=True,
            ).stdout
            noms = [n for n in sortie.decode("utf-8", "replace").split("\0") if n]
            return sorted(n for n in noms if (racine / n).is_file())
    except (OSError, subprocess.CalledProcessError):
        pass
    fichiers = []
    for dossier, sous, noms in os.walk(racine):
        sous[:] = [s for s in sous if s not in IGNORES]
        rel = Path(dossier).relative_to(racine)
        fichiers += [n if str(rel) == "." else (rel / n).as_posix() for n in noms]
    return sorted(fichiers)


def sous(rel: str, dossiers: tuple[str, ...] | list[str]) -> bool:
    return any(rel.startswith(d.rstrip("/") + "/") for d in dossiers)


class Depot:
    """Le dépôt, listé une fois, chaque fichier lu une fois. « Le code », c'est tout sauf la mémoire, les autres pages
    Markdown (un README répète les noms de la mémoire sans les prouver), les scénarios (un test peut garder un nom
    que le code n'a plus) et ce contrôle lui-même."""

    def __init__(self, racine: Path, soi: str | None = None):
        self.racine = racine
        self.fichiers = lister(racine)
        self.dossiers = {
            str(p)
            for f in self.fichiers
            for p in PurePosixPath(f).parents
            if str(p) != "."
        }
        self.noms = {PurePosixPath(c).name for c in [*self.fichiers, *self.dossiers]}
        self.extensions = {
            PurePosixPath(f).suffix for f in self.fichiers if PurePosixPath(f).suffix
        }
        exclus = {CONTROLE, soi}
        self.code = [
            f
            for f in self.fichiers
            if not (
                sous(f, [str(PurePosixPath(PRODUIT).parent), *SCENARIOS])
                or f.endswith(".md")
                or f in exclus
            )
        ]
        self._textes: dict[str, str] = {}
        self._mots: dict[str, set[str]] | None = None

    def texte(self, rel: str) -> str:
        if rel not in self._textes:
            chemin = self.racine / rel
            try:
                brut = chemin.read_bytes() if chemin.stat().st_size <= LIMITE else b""
            except OSError:
                brut = b""
            self._textes[rel] = (
                "" if b"\0" in brut[:8192] else brut.decode("utf-8", "replace")
            )
        return self._textes[rel]

    def mots(self) -> dict[str, set[str]]:
        """Les mots de chaque fichier du code."""
        if self._mots is None:
            self._mots = {f: set(re.findall(r"\w+", self.texte(f))) for f in self.code}
        return self._mots

    def dans(self, rel: str, mot: str) -> bool:
        if re.fullmatch(r"\w+", mot):
            return mot in self.mots()[rel]
        return (
            re.search(rf"(?<![\w-]){re.escape(mot)}(?![\w-])", self.texte(rel))
            is not None
        )

    def existe(self, chemin: str) -> bool:
        """Un fichier ou un dossier du dépôt, par son chemin entier ou par sa fin : ce que git ne suit pas n'existe
        pas, pour que le contrôle dise la même chose ici et dans une CI qui vient de cloner.
        """
        return any(
            c == chemin or c.endswith("/" + chemin)
            for c in [*self.fichiers, *self.dossiers]
        )

    def fixe(self, nom: str, version: str) -> bool:
        """Une ligne du code, ni marqueur ni commentaire, fixe ce nom à cette version : nom==1.2.3, nom@1.2.3,
        "nom": "1.2.3", nom = "1.2.3", nom v1.2.3. Une fourchette (nom>=1.2.3) ne fixe rien.
        """
        nu = version.removeprefix("v")
        motif = re.compile(
            rf"""(?<![\w-]){re.escape(nom)}["']?(?:\s*==\s*|@|\s*[:=]\s*["']?|\s+)v?{re.escape(nu)}"""
            r"""(?![\w.])"""
        )
        return any(
            motif.search(ligne)
            and not MARQUEUR.search(ligne)
            and not COMMENTAIRE.match(ligne)
            for rel in self.code
            for ligne in self.texte(rel).splitlines()
        )


# --- Lire la mémoire --------------------------------------------------------------------------------------------


def section(texte: str, titre: str) -> tuple[str, int]:
    """Le texte sous le titre donné (« ## … » ou « ### … »), jusqu'au titre suivant de même niveau ou plus haut,
    avec le numéro, dans le fichier, de sa première ligne."""
    lignes = texte.splitlines()
    for i, ligne in enumerate(lignes):
        m = re.match(r"^(#+)\s+(.*)$", ligne)
        if m and m.group(2).strip() == titre:
            niveau, fin = len(m.group(1)), len(lignes)
            for j in range(i + 1, len(lignes)):
                n = re.match(r"^(#+)\s", lignes[j])
                if n and len(n.group(1)) <= niveau:
                    fin = j
                    break
            return "\n".join(lignes[i + 1 : fin]), i + 2
    return "", 0


def titres(texte: str) -> set[str]:
    return {
        m.group(1).strip()
        for m in re.finditer(r"^#+\s+(.*)$", texte, flags=re.MULTILINE)
    }


def tableaux(texte: str, debut: int = 1) -> list[Tableau]:
    """Les tableaux Markdown du texte, cellules nettoyées ; chaque ligne garde son numéro (debut est celui de la
    première ligne du texte)."""
    trouves: list[Tableau] = []
    courant: Tableau | None = None
    for i, ligne in enumerate(texte.splitlines()):
        if not ligne.startswith("|"):
            courant = None
            continue
        cellules = [c.strip() for c in ligne.strip().strip("|").split("|")]
        if courant is None:
            courant = Tableau(cellules, [])
            trouves.append(courant)
        elif not re.match(r"^\|[\s|:-]+\|$", ligne.strip()):
            courant.lignes.append((cellules, debut + i))
    return trouves


def colonne(
    texte: str, debut: int, titre: str, derniere: bool = False
) -> list[tuple[str, int]]:
    """Les cellules d'une colonne, par son titre (ou la dernière colonne), dans tous les tableaux du texte."""
    cellules = []
    for t in tableaux(texte, debut):
        rang = (
            len(t.entete) - 1
            if derniere
            else (t.entete.index(titre) if titre in t.entete else None)
        )
        if rang is not None:
            cellules += [(c[rang], no) for c, no in t.lignes if len(c) > rang]
    return cellules


def citations(
    texte: str, erreurs: list[str] | None = None, ou: str = "", debut: int = 1
) -> list[tuple[str, int, int]]:
    """Les identifiants cités, plages développées : (préfixe, numéro, ligne). Une plage à l'envers, ou dont la fin
    change de préfixe, est une erreur : ses deux bouts restent cités."""
    vus = []
    for i, ligne in enumerate(texte.splitlines()):
        no = debut + i
        for m in ID.finditer(ligne):
            prefixe, premier = m.group(1), int(m.group(2))
            if m.group(4) is None:
                vus.append((prefixe, premier, no))
                continue
            fin_prefixe, dernier = m.group(3) or prefixe, int(m.group(4))
            if fin_prefixe != prefixe or dernier < premier:
                if erreurs is not None:
                    erreurs.append(
                        f"« {m.group(0)} » ({ou}:{no}) n'est pas une plage : même préfixe aux deux bouts, "
                        "et la fin après le début."
                    )
                vus += [(prefixe, premier, no), (fin_prefixe, dernier, no)]
                continue
            vus += [(prefixe, n, no) for n in range(premier, dernier + 1)]
    return vus


# --- 1. La mémoire et les phrases des scénarios ------------------------------------------------------------------


@dataclass
class Phrases:
    textes: dict[tuple[str, int], str] = field(
        default_factory=dict
    )  # (préfixe, numéro) : le texte
    noms: dict[tuple[str, int], str] = field(
        default_factory=dict
    )  # (préfixe, numéro) : l'identifiant écrit
    controle: Controle = field(default_factory=lambda: Controle("Phrases trouvées"))

    def nom(self, prefixe: str, n: int) -> str:
        if (prefixe, n) in self.noms:
            return self.noms[(prefixe, n)]
        largeur = next(
            (len(i.split("-")[1]) for (p, _), i in self.noms.items() if p == prefixe), 2
        )
        return f"{prefixe}-{n:0{largeur}d}"


def litteral(brut: str) -> str:
    bord = 3 if brut[:3] in ('"""', "'''") else 1
    return re.sub(r"\\(.)", r"\1", brut[bord:-bord])


def constante(source: str, nom: str) -> str | None:
    """Le texte de la constante, déclarée dans le même fichier : NOM = "…", NOM: str = "…", const NOM = "…",
    NOM := "…". Un nom qualifié (Textes.NOM) se cherche par sa dernière partie."""
    nom = nom.split(".")[-1]
    m = re.search(rf"\b{re.escape(nom)}\b[^=\n]*?(?::=|=)\s*({LITTERAL})", source)
    return litteral(m.group(1)) if m else None


def suite(source: str, depuis: int) -> str:
    """Les morceaux qui prolongent un texte : "a" "b", ou "a" + "b"."""
    morceaux = []
    while m := re.compile(rf"\s*\+?\s*({LITTERAL})").match(source, depuis):
        morceaux.append(litteral(m.group(1)))
        depuis = m.end()
    return "".join(morceaux)


def lire_phrases(depot: Depot) -> Phrases:
    phrases = Phrases()
    controle = phrases.controle
    for rel in depot.fichiers:
        nom = PurePosixPath(rel).name
        if (
            nom.startswith("scenarios_")
            and not nom.endswith(".md")
            and not sous(rel, SCENARIOS)
        ):
            controle.erreurs.append(
                f"{rel} est un fichier de scénarios hors de SCENARIOS : ajoute son dossier à "
                f"SCENARIOS dans {CONTROLE}."
            )
    fichiers = [
        f
        for f in depot.fichiers
        if sous(f, SCENARIOS) and PurePosixPath(f).name.startswith("scenarios_")
    ]
    if not fichiers:
        controle.erreurs.append(
            f"Aucun fichier scenarios_* dans {', '.join(SCENARIOS)} : règle SCENARIOS dans "
            f"{CONTROLE}."
        )
    for rel in fichiers:
        source = depot.texte(rel)
        trouvees = list(PHRASE.finditer(source))
        appels = len(APPEL.findall(source))
        if not appels:
            controle.erreurs.append(f"{rel} ne déclare aucune phrase.")
        elif len(trouvees) != appels:
            controle.erreurs.append(
                f"{rel} : {appels} phrases déclarées, {len(trouvees)} lues : règle PHRASE dans "
                f"{CONTROLE}."
            )
        for m in trouvees:
            controle.vus += 1
            ident, brut = m.group("id")[1:-1].strip(), m.group("texte")
            forme = UN_ID.match(ident)
            if not forme:
                controle.erreurs.append(
                    f"{rel} : « {ident} » n'est pas un identifiant de phrase (des lettres, un "
                    "tiret, un numéro)."
                )
                continue
            prefixe, n = forme.group(1), int(forme.group(2))
            if prefixe in RESERVES:
                controle.erreurs.append(
                    f"{rel} : {ident} prend le préfixe {prefixe}, réservé {RESERVES[prefixe]}."
                )
                continue
            if brut[0] in "\"'`":
                texte = litteral(brut) + suite(source, m.end())
            else:
                texte = constante(source, brut)
            if texte is None:
                controle.erreurs.append(
                    f"{rel} : la phrase {ident} donne son texte par {brut}, que le fichier ne "
                    "déclare pas."
                )
            phrases.textes[(prefixe, n)] = texte or ""
            phrases.noms[(prefixe, n)] = ident
    return phrases


# --- 2. Les noms -------------------------------------------------------------------------------------------------


def juger_adresse(depot: Depot, jeton: str) -> str | None:
    """Une adresse (/listes, /listes/:id/partages) : chacun de ses morceaux fixes est écrit dans le code, ou est le
    bout d'un chemin du dépôt (une page rangée dans le dossier de son adresse)."""
    chemin = jeton.split("?")[0].split("#")[0]
    morceaux = [
        m.rstrip("/") for m in re.split(r"/[:{<\[][^/]*", chemin) if m.strip("/")
    ]
    if not morceaux:
        return None
    for i, morceau in enumerate(morceaux):
        # Le premier morceau ne compte pas au milieu d'une autre adresse : /listes n'est pas /api/listes.
        motif = re.compile(
            ("(?<![\\w/])" if i == 0 else "") + rf"{re.escape(morceau)}(?![\w-])"
        )
        if not (
            any(motif.search(depot.texte(rel)) for rel in depot.code)
            or depot.existe(morceau.strip("/"))
        ):
            return f"aucune adresse de ce nom dans le code ({morceau})"
    return ""


def juger_nom(depot: Depot, jeton: str) -> str | None:
    """None : rien à vérifier (une valeur, une commande, un identifiant). "" : le nom existe. Sinon : ce qui manque."""
    jeton = jeton.strip()
    appel = re.match(r"^([^\s()]+)\([^()]*\)$", jeton)
    if appel:
        jeton = appel.group(1)
    if not jeton or VALEUR.search(jeton) or EPINGLE.match(jeton) or UN_ID.match(jeton):
        return None
    if jeton.startswith("/"):
        return juger_adresse(depot, jeton)
    propre = jeton.rstrip("/")
    if propre in depot.noms or depot.existe(propre):
        return ""
    if not appel and (
        "/" in propre or PurePosixPath(propre).suffix in depot.extensions
    ):
        return "aucun fichier ni dossier à ce chemin"
    parties = [p for p in re.split(r"::|->|[.#/]", propre) if p]
    if not parties or not all(re.fullmatch(r"[\w-]+", p) for p in parties):
        return None
    if any(all(depot.dans(rel, p) for p in parties) for rel in depot.code):
        return ""
    if len(parties) == 1:
        return "introuvable dans le code"
    return "aucun fichier du code ne contient à la fois " + " et ".join(
        f"`{p}`" for p in parties
    )


def verifier_noms(depot: Depot, docs: dict[str, str]) -> Controle:
    controle = Controle("Noms de code")
    for nom_doc, texte in docs.items():
        for no, ligne in enumerate(texte.splitlines(), 1):
            for jeton in TICKS.findall(ligne):
                probleme = juger_nom(depot, jeton)
                if probleme is None:
                    continue
                controle.vus += 1
                if probleme:
                    controle.erreurs.append(f"`{jeton}` ({nom_doc}:{no}) : {probleme}.")
    return controle


# --- 3. Les preuves ----------------------------------------------------------------------------------------------


def cellules_de_preuve(docs: dict[str, str]) -> list[tuple[str, str, int]]:
    """Les cellules où l'on attend des phrases : la colonne « Phrases » des cartes, « Prouvée par » des règles et des
    fiches, et le garde-fou des décisions."""
    cellules = []
    produit = docs.get(PRODUIT, "")
    for titre, nom_col, derniere in (
        ("Les parcours", "Phrases", False),
        ("Les règles", "Prouvée par", False),
        ("Les décisions en vigueur", "", True),
    ):
        texte, debut = section(produit, titre)
        cellules += [
            (PRODUIT, c, no) for c, no in colonne(texte, debut, nom_col, derniere)
        ]
    for nom_doc, texte in docs.items():
        if nom_doc not in (PRODUIT, ARCHITECTURE):
            cellules += [(nom_doc, c, no) for c, no in colonne(texte, 1, "Prouvée par")]
    return cellules


def verifier_preuves(docs: dict[str, str], phrases: Phrases) -> Controle:
    controle = Controle("Preuves citées")
    connus = {p for p, _ in phrases.textes}
    for nom_doc, texte in docs.items():
        for prefixe, n, no in citations(texte, controle.erreurs, nom_doc):
            if prefixe in RESERVES or prefixe not in connus:
                continue
            controle.vus += 1
            if (prefixe, n) not in phrases.textes:
                controle.erreurs.append(
                    f"{phrases.nom(prefixe, n)} ({nom_doc}:{no}) n'est pas une phrase des "
                    "scénarios."
                )
    # Là où l'on attend une phrase, tout identifiant doit en être une : une règle, un contournement, une coquille ou
    # une famille de phrases que PHRASE ne sait pas lire n'y prouvent rien.
    for nom_doc, cellule, no in cellules_de_preuve(docs):
        for prefixe, n, _ in citations(cellule):
            if prefixe in connus:
                continue
            controle.vus += 1
            controle.erreurs.append(
                f"{prefixe}-{n:02d} ({nom_doc}:{no}) n'est pas une phrase des scénarios, et cette "
                "case attend une phrase."
            )
    return controle


# --- 4. Les parcours ---------------------------------------------------------------------------------------------


def verifier_parcours(produit: str, phrases: Phrases) -> Controle:
    controle = Controle("Parcours")
    texte, _ = section(produit, "Les parcours")
    blocs = re.split(r"^### ", texte, flags=re.MULTILINE)[1:]
    if not blocs:
        controle.erreurs.append(
            f"{PRODUIT} n'a aucun parcours (« ### P1 · … » sous « ## Les parcours »)."
        )
        return controle
    couvertes: set[tuple[str, int]] = set()
    for bloc in blocs:
        titre = bloc.splitlines()[0].strip()
        controle.vus += 1
        # La carte est le tableau du parcours, une ligne par cas d'usage. Seule sa colonne « Phrases » compte : une
        # phrase citée dans le but ou dans une règle ne dit pas quel cas d'usage elle prouve.
        if not any("Phrases" in t.entete for t in tableaux(bloc)):
            controle.erreurs.append(
                f"Le parcours « {titre} » n'a pas de carte : un tableau | Cas d'usage | Ce qui "
                "doit rester vrai | Phrases |, une ligne par cas d'usage."
            )
            continue
        cites = {
            (p, n)
            for cellule, _ in colonne(bloc, 1, "Phrases")
            for p, n, _ in citations(cellule)
            if p not in RESERVES
        }
        if not cites:
            controle.erreurs.append(
                f"Le parcours « {titre} » ne cite aucune phrase : chaque cas d'usage de sa carte "
                "cite celles qui le prouvent."
            )
        couvertes |= cites
    orphelines = sorted(set(phrases.textes) - couvertes)
    if orphelines:
        controle.erreurs.append(
            "Ces phrases ne sont rangées dans aucun cas d'usage : "
            + ", ".join(phrases.nom(p, n) for p, n in orphelines)
            + ". Mets chacune dans la colonne « Phrases » du cas d'usage qu'elle prouve."
        )
    return controle


# --- 5. Les règles et les décisions ------------------------------------------------------------------------------


def verifier_regles(
    depot: Depot, produit: str, docs: dict[str, str], phrases: Phrases
) -> Controle:
    controle = Controle("Règles et décisions")
    regles, debut = section(produit, "Les règles")
    definies = {
        n
        for t in tableaux(regles, debut)
        for c, _ in t.lignes
        if c
        for p, n, _ in citations(c[0])
        if p == "IN"
    }
    for nom_doc, texte in docs.items():
        for prefixe, n, no in citations(texte):
            if prefixe == "IN":
                controle.vus += 1
                if n not in definies:
                    controle.erreurs.append(
                        f"IN-{n:02d} ({nom_doc}:{no}) n'est pas une règle définie."
                    )
    # Un garde-fou garde quelque chose : une phrase (que « Preuves citées » vérifie), un fichier de test, ou un humain
    # dit en toutes lettres. Un mot entre accents graves ne garde rien.
    decisions, debut = section(produit, "Les décisions en vigueur")
    for garde, no in colonne(decisions, debut, "", derniere=True):
        controle.vus += 1
        phrase = bool(citations(garde))
        fichier = any(
            depot.existe(j.strip().rstrip("/")) and ("/" in j or "." in j)
            for j in TICKS.findall(garde)
        )
        if not (phrase or fichier or "vigilance humaine" in garde):
            controle.erreurs.append(
                f"La décision de la ligne {PRODUIT}:{no} n'a pas de garde-fou : une phrase, un "
                "fichier de test, ou « vigilance humaine » écrit en toutes lettres."
            )
    return controle


# --- 6. Les mots retirés -----------------------------------------------------------------------------------------


def verifier_mots(produit: str, phrases: Phrases) -> Controle:
    controle = Controle("Mots retirés")
    retires_txt, _ = section(produit, "Mots retirés")
    retires = [
        m.group(1)
        for ligne in retires_txt.splitlines()
        if ligne.startswith("- ") and (m := GUILLEMETS.search(ligne))
    ]
    controle.vus = len(retires)
    for mot in retires:
        # Le concept, pas sa graphie : « la corbeille » et « Corbeilles » disent encore « Corbeille ».
        motif = re.compile(rf"(?<![\w-]){re.escape(mot)}[sx]?(?![\w-])", re.IGNORECASE)
        for cle, texte in sorted(phrases.textes.items()):
            if motif.search(texte):
                controle.erreurs.append(
                    f"La phrase {phrases.noms[cle]} cite « {mot} », qui est retiré."
                )
    return controle


# --- 7. Les contournements ---------------------------------------------------------------------------------------


def verifier_contournements(depot: Depot, architecture: str) -> Controle:
    controle = Controle("Contournements")
    texte, debut = section(architecture, "Les contournements")
    numero = lambda ident: int(ident.split("-")[1])  # C-1 et C-01 sont le même
    declares = {
        numero(c[0]): (c[0], c[-1], no)
        for t in tableaux(texte, debut)
        for c, no in t.lignes
        if c and re.fullmatch(r"C-\d+", c[0])
    }
    marques: dict[int, list[str]] = {}
    for rel in depot.code:
        for no, ligne in enumerate(depot.texte(rel).splitlines(), 1):
            for ident in MARQUEUR.findall(ligne):
                marques.setdefault(numero(ident), []).append(f"{rel}:{no}")
    for n, (ident, version, no) in sorted(declares.items()):
        controle.vus += 1
        if n not in marques:
            controle.erreurs.append(
                f"{ident} ({ARCHITECTURE}:{no}) n'a aucun marqueur « Contournement {ident} » "
                "dans le code."
            )
        jeton = (TICKS.findall(version) or [""])[0]
        epingle = EPINGLE.match(jeton)
        if epingle and not depot.fixe(epingle.group(1), epingle.group(3)):
            controle.erreurs.append(
                f"{ident} note {jeton}, que le dépôt ne fixe plus : relis le contournement, puis "
                "mets sa version à jour."
            )
    for n, ou in sorted(marques.items()):
        if n not in declares:
            controle.erreurs.append(
                f"Le marqueur « Contournement C-{n:02d} » ({ou[0]}) n'a pas de ligne dans "
                f"{ARCHITECTURE}."
            )
    return controle


# --- L'ensemble --------------------------------------------------------------------------------------------------


def verifier(racine: Path, soi: str | None = None) -> Rapport:
    rapport = Rapport()
    depot = Depot(racine, soi)
    produit, architecture = depot.texte(PRODUIT), depot.texte(ARCHITECTURE)
    memoire = Controle("Mémoire")
    for doc, texte in ((PRODUIT, produit), (ARCHITECTURE, architecture)):
        if not texte:
            memoire.erreurs.append(f"{doc} est absent ou vide.")
            continue
        manquent = [t for t in REQUISES[doc] if t not in titres(texte)]
        memoire.vus += len(REQUISES[doc])
        memoire.erreurs += [
            f"{doc} n'a pas de section « {t} » (ce titre exact) : sans elle, son contrôle ne voit "
            "rien."
            for t in manquent
        ]
    dossier = FICHES.rstrip("/") + "/"
    fiches = {
        f: depot.texte(f)
        for f in depot.fichiers
        if f.startswith(dossier) and f.endswith(".md")
    }
    docs = {PRODUIT: produit, ARCHITECTURE: architecture, **fiches}
    phrases = lire_phrases(depot)
    rapport.controles += [
        memoire,
        phrases.controle,
        verifier_noms(depot, docs),
        verifier_preuves(docs, phrases),
        verifier_parcours(produit, phrases),
        verifier_regles(depot, produit, docs, phrases),
        verifier_mots(produit, phrases),
        verifier_contournements(depot, architecture),
    ]
    return rapport


def afficher(rapport: Rapport) -> str:
    lignes = [
        f"Mémoire du projet : {PRODUIT}, {ARCHITECTURE} et les fiches, vérifiées contre le dépôt.",
        "",
    ]
    for c in rapport.controles:
        detail = (
            f"{len(c.erreurs)} problème(s) sur {c.vus} vérifié(s)"
            if c.erreurs
            else f"{c.vus} vérifié(s)"
        )
        lignes.append(f"{'KO' if c.erreurs else 'OK'}  {c.nom} : {detail}")
        lignes += [f"    - {e}" for e in c.erreurs]
    lignes += [
        "",
        (
            "La mémoire ment : corrige-la, ou le code, avant de continuer."
            if rapport.ment
            else "La mémoire dit vrai."
        ),
    ]
    return "\n".join(lignes)


def racine_du_depot() -> Path:
    ici = Path(__file__).resolve().parent
    try:
        haut = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=ici,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if haut:
            return Path(haut)
    except (OSError, subprocess.CalledProcessError):
        pass
    return next((d for d in (ici, *ici.parents) if (d / PRODUIT).is_file()), ici)


def main() -> int:
    racine = racine_du_depot()
    try:
        soi = Path(__file__).resolve().relative_to(racine.resolve()).as_posix()
    except ValueError:
        soi = None
    rapport = verifier(racine, soi)
    print(afficher(rapport))
    return 1 if rapport.ment else 0


if __name__ == "__main__":
    sys.exit(main())
