"""Chiffrage toile sur échafaudage : écrit le classeur, relit les seuls totaux client."""

from __future__ import annotations

import threading
import time
from typing import Any

from app.core.config import settings
from app.services.google_sheets import GoogleSheetsError, read_ranges, write_range

_LOCK = threading.Lock()
_MAX_PANS = 15
_CHIFFRAGE = "Chiffrage"
_CONSEIL = "Conseil Urbanize"


def _nombre(valeur: Any) -> float:
    if valeur is None or valeur == "":
        return 0.0
    if isinstance(valeur, (int, float)):
        return float(valeur)
    texte = str(valeur).replace("\u202f", "").replace(" ", "").replace("€", "").replace("%", "").replace(",", ".")
    try:
        return float(texte)
    except ValueError:
        return 0.0


def _cellule(rows: list[list[Any]], ligne: int, colonne: int = 0) -> Any:
    if ligne >= len(rows) or colonne >= len(rows[ligne]):
        return None
    return rows[ligne][colonne]


def pans_dune_toile(segments: list[dict[str, Any]]) -> list[tuple[float, float]]:
    """Un segment du tracé devient un pan : longueur, puis hauteur de toile."""
    pans: list[tuple[float, float]] = []
    for segment in segments:
        travees = list(segment.get("travees") or [])
        longueur = sum(float(travee.get("largeur") or 0) for travee in travees)
        if longueur <= 0:
            continue
        hauteurs = [float(travee.get("sommet") or 0) - float(travee.get("bas") or 0) for travee in travees]
        surface = sum(
            max(0.0, float(travee.get("sommet") or 0) - float(travee.get("bas") or 0)) * float(travee.get("largeur") or 0)
            for travee in travees
        )
        if hauteurs and max(hauteurs) - min(hauteurs) <= 0.02:
            hauteur = hauteurs[0]
        else:
            hauteur = surface / longueur
        if hauteur <= 0:
            continue
        pans.append((round(longueur, 3), round(hauteur, 3)))
    return pans


def _ecrire_toile(
    spreadsheet_id: str,
    *,
    titre: str,
    toile: str,
    m1: bool,
    depose: bool,
    boisage: bool,
    pans: list[tuple[float, float]],
    demande_enseigne: bool,
    prise_en_charge: bool,
) -> None:
    lignes_pans = []
    for index in range(_MAX_PANS):
        if index < len(pans):
            lignes_pans.append([pans[index][0], pans[index][1]])
        else:
            lignes_pans.append(["", ""])
    write_range(
        spreadsheet_id,
        f"'{_CHIFFRAGE}'!B5:B9",
        [
            [titre],
            ["Pleine" if toile == "pleine" else "Micro-perforée"],
            ["Oui" if m1 else "Non"],
            ["Oui" if depose else "Non"],
            ["Oui" if boisage else "Non"],
        ],
    )
    write_range(spreadsheet_id, f"'{_CHIFFRAGE}'!B12:C26", lignes_pans)
    write_range(
        spreadsheet_id,
        f"'{_CONSEIL}'!B5:B7",
        [
            ["Borne haute" if prise_en_charge else "Borne basse"],
            ["Oui" if demande_enseigne else "Non"],
            ["Oui" if prise_en_charge else "Non"],
        ],
    )


def _lire(spreadsheet_id: str) -> dict[str, float]:
    blocs = read_ranges(
        spreadsheet_id,
        [
            f"'{_CHIFFRAGE}'!B27",
            f"'{_CHIFFRAGE}'!G5:G10",
            f"'{_CHIFFRAGE}'!D46:E47",
            f"'{_CONSEIL}'!E23:E43",
            f"'{_CONSEIL}'!G23:G43",
            "'Paramètres'!B22",
            "'Paramètres'!B55",
            "'Paramètres'!B60",
        ],
    )
    lineaire, grandeurs, fourchette, sol1, sol2, pan_max, enseigne, frais = blocs
    return {
        "lineaire": _nombre(_cellule(lineaire, 0)),
        "surface": _nombre(_cellule(grandeurs, 0)),
        "fixation": _nombre(_cellule(grandeurs, 1)),
        "pans": _nombre(_cellule(grandeurs, 4)),
        "cadre": _nombre(_cellule(grandeurs, 5)),
        "s1_bas": _nombre(_cellule(fourchette, 0, 0)),
        "s2_bas": _nombre(_cellule(fourchette, 0, 1)),
        "s1_haut": _nombre(_cellule(fourchette, 1, 0)),
        "s2_haut": _nombre(_cellule(fourchette, 1, 1)),
        "s1_conseil": _nombre(_cellule(sol1, 0)),
        "s1_complement": _nombre(_cellule(sol1, 5)),
        "s1_frais": _nombre(_cellule(sol1, 8)),
        "s1_prestations": _nombre(_cellule(sol1, 10)),
        "s1_devis_ht": _nombre(_cellule(sol1, 13)),
        "s1_tva": _nombre(_cellule(sol1, 14)),
        "s1_ttc": _nombre(_cellule(sol1, 15)),
        "s1_acompte": _nombre(_cellule(sol1, 16)),
        "s1_budget_bas": _nombre(_cellule(sol1, 19)),
        "s1_budget_haut": _nombre(_cellule(sol1, 20)),
        "s2_conseil": _nombre(_cellule(sol2, 0)),
        "s2_complement": _nombre(_cellule(sol2, 5)),
        "s2_frais": _nombre(_cellule(sol2, 8)),
        "s2_prestations": _nombre(_cellule(sol2, 10)),
        "s2_devis_ht": _nombre(_cellule(sol2, 13)),
        "s2_tva": _nombre(_cellule(sol2, 14)),
        "s2_ttc": _nombre(_cellule(sol2, 15)),
        "s2_acompte": _nombre(_cellule(sol2, 16)),
        "s2_budget_bas": _nombre(_cellule(sol2, 19)),
        "s2_budget_haut": _nombre(_cellule(sol2, 20)),
        "pan_max": _nombre(_cellule(pan_max, 0)) or 5.0,
        "enseigne": _nombre(_cellule(enseigne, 0)),
        "frais_taux": _nombre(_cellule(frais, 0)),
    }


def _attendre_calcul(spreadsheet_id: str) -> dict[str, float]:
    attente = max(int(settings.GOOGLE_SHEETS_SETTLE_MS or 0), 2000) / 1000
    dernier: dict[str, float] | None = None
    for essai in range(4):
        time.sleep(attente if essai == 0 else 1.5)
        dernier = _lire(spreadsheet_id)
        if dernier["surface"] > 0 and dernier["s1_bas"] > 0:
            return dernier
    if dernier is None or dernier["surface"] <= 0:
        raise GoogleSheetsError("sheets_read_failed", "Le classeur n'a pas renvoyé de surface après le calcul.")
    return dernier


def _solution(lu: dict[str, float], prefixe: str, *, depose: bool, boisage: bool, prise: bool, graphisme: bool) -> dict[str, Any]:
    bas = lu[f"{prefixe}_bas"]
    haut = lu[f"{prefixe}_haut"]
    prestations = lu[f"{prefixe}_prestations"]
    budget_bas = lu[f"{prefixe}_budget_bas"]
    budget_haut = lu[f"{prefixe}_budget_haut"]
    comprend = ["Toile, fixations et pose"]
    if prefixe == "s2":
        comprend.append("Cadre déporté et sa dépose")
    elif depose:
        comprend.append("Dépose de la toile")
    if boisage and prefixe == "s1":
        comprend.append("Lambourdes")
    a_chiffrer = ["Graphisme"] if graphisme else []
    devis_ht = lu[f"{prefixe}_devis_ht"]
    return {
        "dispositif": {
            "fourchette_basse": round(bas, 2),
            "fourchette_haute": round(haut, 2),
            "montant_ferme": round(haut, 2) if prise else None,
            "comprend": comprend,
            "depose": True if prefixe == "s2" else depose,
            "boisage": bool(boisage and prefixe == "s1"),
        },
        "accompagnement": {
            "lignes": [],
            "total": round(prestations, 2),
            "enseigne_offerte": False,
            "a_chiffrer": a_chiffrer,
            "etude": round(lu[f"{prefixe}_conseil"], 2),
            "complement": round(lu[f"{prefixe}_complement"], 2),
            "frais": round(lu[f"{prefixe}_frais"], 2),
        },
        "devis_urbanize": {
            "ht": round(devis_ht, 2),
            "tva": round(lu[f"{prefixe}_tva"], 2),
            "ttc": round(lu[f"{prefixe}_ttc"], 2),
            "acompte_ttc": round(lu[f"{prefixe}_acompte"], 2),
            "comprend_dispositif": prise,
        },
        "total": {
            "bas": round(devis_ht if prise else budget_bas, 2),
            "haut": round(devis_ht if prise else budget_haut, 2),
            "ferme": prise,
        },
        "estimation": {
            "accompagnement": round(prestations, 2),
            "bas": round(budget_bas, 2),
            "haut": round(budget_haut, 2),
        },
        "realisation_haute": round(haut, 2),
    }


def _additionner(total: dict[str, float], lu: dict[str, float]) -> None:
    for cle, valeur in lu.items():
        if cle in {"pan_max", "enseigne", "frais_taux"}:
            total[cle] = valeur
        else:
            total[cle] = total.get(cle, 0.0) + valeur


def chiffrer_echafaudage(demande: dict[str, Any]) -> dict[str, Any]:
    """Écrit chaque toile dans le classeur et renvoie les montants que le client paie."""
    spreadsheet_id = (settings.ECHAFAUDAGE_SPREADSHEET_ID or "").strip()
    if not spreadsheet_id:
        raise GoogleSheetsError("missing_ref", "ECHAFAUDAGE_SPREADSHEET_ID manquant.")

    options = demande.get("options") or {}
    toiles = demande.get("toiles") or []
    pans_par_toile = [pans_dune_toile(toile) for toile in toiles]
    pans_par_toile = [pans for pans in pans_par_toile if pans]
    if not pans_par_toile:
        raise GoogleSheetsError("geometrie", "Aucune toile à chiffrer.")
    if any(len(pans) > _MAX_PANS for pans in pans_par_toile):
        raise GoogleSheetsError("geometrie", "Une toile dépasse 15 pans : le classeur ne peut pas la chiffrer.")

    titre = str(demande.get("titre") or "").strip()[:120]
    toile = str(options.get("toile") or "")
    if toile not in {"pleine", "microperforee"}:
        raise GoogleSheetsError("geometrie", "Le type de toile est manquant.")

    with _LOCK:
        # Le seuil de lambourdes se lit avant d'écrire : un pan trop long retire l'option.
        pan_max = _lire(spreadsheet_id)["pan_max"]
        tous_pans = [pan for pans in pans_par_toile for pan in pans]
        trop_longs = sum(1 for longueur, _hauteur in tous_pans if longueur > pan_max)
        boisage = bool(options.get("boisage")) and trop_longs == 0
        depose = bool(options.get("depose"))
        prise = bool(options.get("prise_en_charge_globale"))
        cumul: dict[str, float] = {}
        for pans in pans_par_toile:
            _ecrire_toile(
                spreadsheet_id,
                titre=titre,
                toile=toile,
                m1=bool(options.get("m1")),
                depose=depose,
                boisage=boisage,
                pans=pans,
                demande_enseigne=bool(options.get("demande_enseigne")),
                prise_en_charge=prise,
            )
            _additionner(cumul, _attendre_calcul(spreadsheet_id))

    demande_enseigne = bool(options.get("demande_enseigne"))
    solutions = {
        "sans-cadre": _solution(cumul, "s1", depose=depose, boisage=boisage, prise=prise, graphisme=bool(options.get("graphisme"))),
        "cadre-deporte": _solution(cumul, "s2", depose=True, boisage=False, prise=prise, graphisme=bool(options.get("graphisme"))),
    }
    for solution in solutions.values():
        solution["accompagnement"]["enseigne_offerte"] = demande_enseigne and solution["accompagnement"]["complement"] == 0
        # Ces sous-totaux servent au devis, pas à l'écran.
        solution["accompagnement"].pop("etude", None)
        solution["accompagnement"].pop("complement", None)
        solution["accompagnement"].pop("frais", None)

    return {
        "geometrie": {
            "surface_m2": round(cumul["surface"], 2),
            "lineaire_m": round(cumul["lineaire"], 2),
            "fixation_ml": round(cumul["fixation"], 2),
            "cadre_ml": round(cumul["cadre"], 2),
            "nb_pans": int(cumul["pans"]),
            "nb_toiles": len(pans_par_toile),
        },
        "boisage": {
            "disponible": trop_longs == 0,
            "longueur_pan_max_m": pan_max,
            "pans_trop_longs": trop_longs,
        },
        "tarifs_options": {"demande_enseigne": round(cumul.get("enseigne") or 0, 2)},
        "frais_gestion": cumul.get("frais_taux") or 0,
        "taux_acompte": 0.5,
        "solutions": solutions,
        "_lignes": {
            pose: {
                "toile": solutions[pose]["realisation_haute"],
                "etude": _solution(cumul, "s1" if pose == "sans-cadre" else "s2", depose=depose, boisage=boisage, prise=prise, graphisme=False)["accompagnement"]["etude"],
                "complement": _solution(cumul, "s1" if pose == "sans-cadre" else "s2", depose=depose, boisage=boisage, prise=prise, graphisme=False)["accompagnement"]["complement"],
                "frais": _solution(cumul, "s1" if pose == "sans-cadre" else "s2", depose=depose, boisage=boisage, prise=prise, graphisme=False)["accompagnement"]["frais"],
            }
            for pose in solutions
        },
    }


def devis_public(demande: dict[str, Any]) -> dict[str, Any]:
    resultat = chiffrer_echafaudage(demande)
    resultat.pop("_lignes", None)
    for solution in resultat["solutions"].values():
        solution.pop("realisation_haute", None)
    return resultat
