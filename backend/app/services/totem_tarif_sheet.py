"""Prix des totems, lus sur la feuille unique.

Achat : colonnes B, C et D.
Location : colonnes J à V, loyer mensuel du mois 1 au mois 13 et plus.
Une ligne « Caisson bois N et Arty N » alimente les deux familles.
Liz et Sign-Iz n'ont qu'un modèle. Gabion n'est pas dans la feuille.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from app.core.config import settings
from app.services.google_sheets import GoogleSheetsError, read_range, sheet_title

_TAILLES = ("80", "120", "160", "200")
# Colonne J = mois 1, colonne V = 13 mois et plus.
_LOCATION_DEBUT = 9
_LOCATION_MOIS = 13


@dataclass(frozen=True)
class TarifAchat:
    """Achat HT (B, C, D) et loyers mensuels de location, du mois 1 à 13+."""

    lt5: float
    mid: float
    ge10: float
    loyers: tuple[float, ...]


_CACHE: tuple[float, dict[str, TarifAchat]] | None = None


def lire_tarifs_achat() -> dict[str, TarifAchat]:
    """Clés : liz, sign, 80, 120, 160, 200."""
    global _CACHE
    if _CACHE is not None and time.time() - _CACHE[0] < 60:
        return _CACHE[1]
    tarifs = _lire_tarifs_achat()
    _CACHE = (time.time(), tarifs)
    return tarifs


def _lire_tarifs_achat() -> dict[str, TarifAchat]:
    spreadsheet_id = (settings.TOTEM_TARIF_SPREADSHEET_ID or "").strip()
    gid = int(settings.TOTEM_TARIF_SHEET_GID or 0)
    if not spreadsheet_id or not gid:
        raise GoogleSheetsError("missing_ref", "TOTEM_TARIF_SPREADSHEET_ID manquant.")
    titre = sheet_title(spreadsheet_id, gid).replace("'", "''")
    rows = read_range(spreadsheet_id, f"'{titre}'!A1:V80")
    tarifs: dict[str, TarifAchat] = {}
    index = 0
    while index < len(rows):
        label = _texte(_cellule(rows[index], 0))
        if not label or label.casefold() in {"totem", "prix unitaire"}:
            index += 1
            continue
        cle = _cle_ligne(label)
        if cle is None or index + 1 >= len(rows):
            index += 1
            continue
        prix = rows[index + 1]
        if _texte(_cellule(prix, 0)).casefold() != "prix unitaire":
            index += 1
            continue
        loyers = tuple(
            _argent(_cellule(prix, _LOCATION_DEBUT + mois))
            for mois in range(_LOCATION_MOIS)
        )
        tarifs[cle] = TarifAchat(
            lt5=_argent(_cellule(prix, 1)),
            mid=_argent(_cellule(prix, 2)),
            ge10=_argent(_cellule(prix, 3)),
            loyers=loyers,
        )
        index += 2
    if not tarifs:
        raise GoogleSheetsError("sheets_read_failed", "Aucun tarif d'achat totem dans la feuille.")
    return tarifs


def cle_produit(famille: str, produit: str) -> str | None:
    """Clé de tarif pour un produit du catalogue, ou None s'il n'est pas dans la feuille."""
    nom = f"{famille} {produit}".casefold()
    if "gabion" in nom:
        return None
    if "liz" in nom:
        if "acier" in nom and re.search(r"\b3\b", nom):
            return "liz"
        return None
    if "sign" in nom:
        return "sign"
    if "caisson" in nom or "arty" in nom:
        for taille in _TAILLES:
            if re.search(rf"\b{taille}\b", nom):
                return taille
    return None


def _cle_ligne(titre: str) -> str | None:
    texte = titre.casefold()
    if "liz" in texte:
        return "liz"
    if "sign" in texte:
        return "sign"
    if "caisson" in texte or "arty" in texte:
        trouve = re.search(r"\b(80|120|160|200)\b", titre)
        if trouve:
            return trouve.group(1)
    return None


def _cellule(row: list, index: int):
    if index >= len(row):
        return None
    return row[index]


def _texte(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def loyer_mois(tarif: TarifAchat, mois: int) -> float:
    """Loyer mensuel unitaire. Au-delà de 13 mois, la dernière colonne."""
    if not tarif.loyers:
        raise GoogleSheetsError("sheets_read_failed", "Loyers de location absents.")
    index = min(len(tarif.loyers), max(1, int(mois))) - 1
    return tarif.loyers[index]


def _nombre(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    brut = _texte(value).replace("\u202f", "").replace(" ", "").replace("€", "").replace(",", ".")
    if not brut:
        raise GoogleSheetsError("sheets_read_failed", "Prix totem vide dans la feuille.")
    return float(brut)


def _argent(value) -> float:
    return float(Decimal(str(_nombre(value))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
