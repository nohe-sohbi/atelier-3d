"""La période de Meshy : du jour de renouvellement réglé (du 1er au 28 du mois) au suivant, à l'heure de la machine.

Une seule règle, pour le menu (« Renouvelés le 10 janvier »), l'alerte « Crédits Meshy à 80 % », le compteur simulé qui
revient à son total et le plafond Meshy : `debut` dit le jour où la période en cours a commencé, `prochain` celui où les
crédits se renouvellent. Le jour du renouvellement, la nouvelle période commence, et le menu dit ce jour-là. Le jour
se lit à l'heure de la machine, comme l'horloge de son écran, jamais en UTC. Un jour réglé hors de 1 à 28 (une config
écrite à la main) est ramené dans ces bornes. Sans dépendance : l'adaptateur simulé de Meshy s'en sert aussi.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time

JOUR_MIN, JOUR_MAX = 1, 28


def jour_regle(valeur: object) -> int:
    """Le jour de renouvellement réglé, de 1 à 28 ; 1 quand il ne se lit pas."""
    try:
        jour = int(valeur)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return JOUR_MIN
    return min(JOUR_MAX, max(JOUR_MIN, jour))


def jour_de(cfg: dict) -> int:
    """Le jour de renouvellement de Meshy réglé dans la config."""
    meshy = (cfg.get("services") or {}).get("meshy") or {}
    return jour_regle(meshy.get("renouvellement_jour", JOUR_MIN))


def aujourd_hui(maintenant: datetime | None = None) -> date:
    """Le jour de la machine : `maintenant` (une heure avec son fuseau, ou celle de la machine) à son heure locale."""
    m = maintenant or datetime.now()
    return (m.astimezone() if m.tzinfo is not None else m).date()


def _mois(d: date, decalage: int) -> tuple[int, int]:
    rang = d.year * 12 + d.month - 1 + decalage
    return rang // 12, rang % 12 + 1


def debut(jour: int, maintenant: datetime | None = None) -> date:
    """Le jour où la période en cours a commencé : le jour réglé de ce mois s'il est passé (ou aujourd'hui), sinon
    celui du mois d'avant."""
    d, j = aujourd_hui(maintenant), jour_regle(jour)
    annee, mois = (d.year, d.month) if d.day >= j else _mois(d, -1)
    return date(annee, mois, j)


def prochain(jour: int, maintenant: datetime | None = None) -> date:
    """Le jour où les crédits se renouvellent : aujourd'hui le jour même, sinon le prochain jour réglé."""
    d, j = aujourd_hui(maintenant), jour_regle(jour)
    annee, mois = (d.year, d.month) if d.day <= j else _mois(d, 1)
    return date(annee, mois, j)


def debut_iso(jour: int, maintenant: datetime | None = None) -> str:
    """Le début de la période, à minuit de la machine, comme la base écrit ses dates (ISO 8601 UTC, « Z ») : ce qui
    est daté depuis compte dans la période."""
    minuit = datetime.combine(debut(jour, maintenant), time()).astimezone()
    return minuit.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
