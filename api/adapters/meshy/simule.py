"""Meshy simulé : répond comme le vrai, sans réseau ni crédit réel.

- Identifiants déterministes (même séquence d'appels = mêmes ids).
- La progression avance à chaque appel de etat_tache().
- GLB simulé = petite boîte valide générée avec trimesh ; images = PNG unis.
- Crédits : son tarif (`credits_3d`, `credits_image` : 30 par objet texturé, 3 par image d'office) ; solde conservé dans lots/.simule/meshy.json, avec le début de la
  période de ses dépenses (`periode`) : une période nouvelle (le jour de renouvellement réglé, api/periode.py) remet
  la dépense à 0, et le compteur revient à son total, comme chez Meshy ; les commandes en cours restent connues.
"""

from __future__ import annotations

from pathlib import Path

from api import periode
from api.adapters import _commun
from api.adapters.meshy.base import (
    CommandeInconnue,
    CreditsInsuffisants,
    Images,
    Meshy,
    liste_images,
)

PAS_PROGRESSION = 34


class MeshySimule(Meshy):
    mode = "simule"

    def __init__(self, config: dict, dossier_etat: Path | None = None) -> None:
        self.credits_mensuels = int(
            config.get("services", {}).get("meshy", {}).get("credits_mensuels", 1000)
        )
        self.jour_renouvellement = periode.jour_de(config)
        self.etat = _commun.EtatSimule("meshy", dossier_etat)

    # --- solde -----------------------------------------------------------
    def _periode(self) -> str:
        """Le début de la période en cours, tel que l'état le garde (« 2026-12-15 »)."""
        return periode.debut(self.jour_renouvellement).isoformat()

    def _utilises(self, e: dict) -> int:
        """Ce qui est dépensé dans la période en cours : une dépense d'une autre période (ou d'un état d'avant, qui ne
        disait pas la sienne) ne compte plus."""
        if e.get("periode") != self._periode():
            return 0
        return int(e.get("credits_utilises", 0))

    def solde(self) -> dict:
        e = self.etat.charger()
        return {
            "restants": max(0, self.credits_mensuels - self._utilises(e)),
            "total": self.credits_mensuels,
        }

    def tester_connexion(self) -> dict:
        s = self.solde()
        return _commun.resultat_simule(
            f"Meshy simulé : {s['restants']} / {s['total']} crédits",
            {"mode": "simule", "solde": s},
        )

    def _debiter(self, e: dict, credits: int) -> None:
        if self.credits_mensuels - self._utilises(e) < credits:
            raise CreditsInsuffisants("crédits Meshy insuffisants (simulé)")
        e["credits_utilises"] = self._utilises(e) + credits
        e["periode"] = self._periode()

    # --- tâches ----------------------------------------------------------
    def _creer(self, genre: str, credits: int, entree: dict) -> str:
        with self.etat.modifier() as e:
            taches = e.setdefault("taches", {})
            numero = e.get("compteur", 0) + 1
            e["compteur"] = numero
            task_id = f"sim-{genre}-{_commun.empreinte(genre, entree, numero)}"
            self._debiter(e, credits)
            taches[task_id] = {
                "id": task_id,
                "genre": genre,
                "status": "PENDING",
                "progress": 0,
                "appels": 0,
                "credits": credits,
                "entree": entree,
            }
        return task_id

    def image_vers_3d(self, image: str | Path, options: dict | None = None) -> str:
        return self._creer("3d", self.credits_3d, {"image": str(image), "options": options or {}})

    def image_vers_image(self, prompt: str, image: Images = None, n: int = 1) -> str:
        n = max(1, int(n))
        return self._creer(
            "image",
            self.credits_image * n,
            {"prompt": prompt, "images": [str(i) for i in liste_images(image)], "n": n},
        )

    def etat_tache(self, task_id: str) -> dict:
        with self.etat.modifier() as e:
            t = e.get("taches", {}).get(task_id)
            if t is None:
                raise CommandeInconnue(f"commande {task_id} inconnue de Meshy simulé")
            t["appels"] += 1
            t["progress"] = min(100, t["appels"] * PAS_PROGRESSION)
            t["status"] = "SUCCEEDED" if t["progress"] >= 100 else "IN_PROGRESS"
            return self._vue(t)

    def _vue(self, t: dict) -> dict:
        vue = {
            "id": t["id"],
            "status": t["status"],
            "progress": t["progress"],
            "task_error": None,
            "consumed_credits": t["credits"],
        }
        if t["status"] == "SUCCEEDED":
            if t["genre"] == "3d":
                vue["model_urls"] = {"glb": f"simule://{t['id']}.glb"}
                vue["thumbnail_url"] = f"simule://{t['id']}.png"
            else:
                vue["image_urls"] = [
                    f"simule://{t['id']}_{i + 1}.png" for i in range(t["entree"]["n"])
                ]
        return vue

    def telecharger(self, task_id: str, dossier: str | Path) -> Path:
        t = self.etat.charger().get("taches", {}).get(task_id)
        if t is None:
            raise CommandeInconnue(f"commande {task_id} inconnue de Meshy simulé")
        if t["status"] != "SUCCEEDED":
            raise RuntimeError(f"commande {task_id} pas finie ({t['status']}, {t['progress']} %)")
        dossier = Path(dossier)
        if t["genre"] == "3d":
            _commun.ecrire_png_simule(dossier / f"{task_id}.png", task_id)
            return _commun.ecrire_glb_simule(dossier / f"{task_id}.glb", task_id)
        for i in range(t["entree"]["n"]):
            _commun.ecrire_png_simule(
                dossier / f"{task_id}_{i + 1}.png", f"{task_id}-{i}", taille=256
            )
        return dossier
