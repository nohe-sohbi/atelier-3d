"""Le plafond Meshy : aucune dépense ne fait passer la période au-dessus (décision du 7 déc. 2026).

- Le plafond (`config.plafond_meshy`) : « Plafond Meshy » dans Réglages, de 0 aux crédits mensuels ; absent, il vaut
  les crédits mensuels ; des crédits mensuels baissés sous lui le ramènent à eux (`regler`).
"""

from __future__ import annotations

from api import config as cfgmod
from api.services import refus

CHAMP = "services.meshy.plafond_mensuel_credits"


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
