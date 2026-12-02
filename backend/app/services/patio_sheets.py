"""Écriture des patios saisis dans la feuille Hypothèses du tableur d'ombrage.

Lignes 6 à 20, une ligne par patio (1 à 15) :
A nom, B–E côtés en millimètres, F hauteur d'obstacle 1 100 mm, G et I à 1.
Les lignes sans patio sont vidées pour ne pas laisser une ancienne saisie.
"""

from __future__ import annotations

import math
import time
from typing import Any

from app.core.config import settings
from app.services.google_sheets import GoogleSheetsError, read_range, read_ranges, sheet_title, write_range

# 15 emplacements : le classeur va de la ligne 6 à la ligne 20.
PATIO_HYPOTHESES_RANGE = "'Hypothèses'!A6:I20"
# Offres par patio. Colonne Q = total. Colonnes B à P = patio 1 à 15.
LIGNE_MISE_EN_PLACE = 6
LIGNE_REPLIABLE_POSE = 15
LIGNE_REPLIABLE_VERIFICATION = 19
LIGNE_REPLIABLE_MENSUALITE = 25
LIGNE_FIXE_POSE = 33
# Hauteur d'obstacle forcée : 1,1 m, écrite en millimètres. G et I valent toujours 1.
HAUTEUR_OBSTACLE_MM = 1100
COLONNE_PREMIER_PATIO = "B"
# Durée du contrat de mise à disposition, en mois.
CELLULE_DUREE_MOIS = "'Hypothèses'!B92"
# Onglet de suivi : B5 société du compte, B6 code OPP- de l'opportunité.
PATIO_SUIVI_SHEET_GID = 2046410821
# Pièce jointe de l'étude : Offre client (A:E) puis Budget par patio (A:N, sans les lignes 1 à 3).
PATIO_OFFRE_CLIENT_GID = 1457782168
PATIO_BUDGET_GID = 652104351
MAX_PATIOS_FEUILLE = 15


def _millimetres(value: Any) -> int | float | str:
    """Le formulaire est en mètres. La feuille Hypothèses attend des millimètres."""
    if value is None or value == "":
        return ""
    mm = float(value) * 1000
    if mm.is_integer():
        return int(mm)
    return mm


def write_patio_hypotheses(patios: list[dict[str, Any]]) -> dict[str, Any]:
    """Remplit A6:I20. Un nom vide devient « patio 1 », « patio 2 », etc."""
    lignes = list(patios[:MAX_PATIOS_FEUILLE])
    rows: list[list[Any]] = []
    for index in range(MAX_PATIOS_FEUILLE):
        if index >= len(lignes):
            rows.append(["", "", "", "", "", "", "", "", ""])
            continue
        patio = lignes[index] or {}
        nom = str(patio.get("nom") or "").strip() or f"patio {index + 1}"
        rows.append(
            [
                nom,
                _millimetres(patio.get("largeur_a")),
                _millimetres(patio.get("largeur_b")),
                _millimetres(patio.get("longueur_c")),
                _millimetres(patio.get("longueur_d")),
                HAUTEUR_OBSTACLE_MM,
                1,
                0,
                1,
            ]
        )
    spreadsheet_id = (settings.PATIO_SPREADSHEET_ID or "").strip()
    if not spreadsheet_id:
        raise GoogleSheetsError("missing_ref", "PATIO_SPREADSHEET_ID manquant.")
    write_range(spreadsheet_id, PATIO_HYPOTHESES_RANGE, rows)
    return {"ok": True, "rows": len(lignes), "range": PATIO_HYPOTHESES_RANGE}


def _nombre(cell: Any, cellule: str) -> float:
    if isinstance(cell, bool) or cell is None or cell == "":
        raise GoogleSheetsError("cellule_vide", f"La cellule {cellule} est vide.")
    if isinstance(cell, (int, float)):
        return float(cell)
    texte = str(cell).strip().replace("\u00a0", "").replace(" ", "").replace("€", "")
    texte = texte.replace(",", ".")
    try:
        return float(texte)
    except ValueError as exc:
        raise GoogleSheetsError(
            "cellule_illisible",
            f"La cellule {cellule} n'est pas un montant.",
        ) from exc


def _cellule(rows: list[list[Any]], colonne: int) -> Any:
    if not rows or not rows[0] or colonne >= len(rows[0]):
        return None
    return rows[0][colonne]


def lire_affichage_offres(nb_patios: int) -> dict[str, Any]:
    """Totaux en colonne Q, détail des patios en colonnes B à P, mêmes lignes.

    Rétractable : dispositif posé ligne 20, mensualité ligne 25.
    Fixe : dispositif posé ligne 37.
    Avec la mise en place = ce total + B6.
    """
    spreadsheet_id = (settings.PATIO_RESULTATS_SPREADSHEET_ID or "").strip()
    gid = int(settings.PATIO_RESULTATS_SHEET_GID or 0)
    if not spreadsheet_id or not gid:
        raise GoogleSheetsError(
            "missing_ref",
            "PATIO_RESULTATS_SPREADSHEET_ID ou PATIO_RESULTATS_SHEET_GID manquant.",
        )
    titre = sheet_title(spreadsheet_id, gid).replace("'", "''")
    def plage(ligne: int) -> str:
        return f"'{titre}'!{COLONNE_PREMIER_PATIO}{ligne}:Q{ligne}"

    mise_rows, pose_rows, verification_rows, loyer_rows, fixe_rows = read_ranges(
        spreadsheet_id,
        [
            f"'{titre}'!B{LIGNE_MISE_EN_PLACE}",
            plage(LIGNE_REPLIABLE_POSE),
            plage(LIGNE_REPLIABLE_VERIFICATION),
            plage(LIGNE_REPLIABLE_MENSUALITE),
            plage(LIGNE_FIXE_POSE),
        ],
    )
    mise = _nombre(_cellule(mise_rows, 0), f"B{LIGNE_MISE_EN_PLACE}")
    # B..P = index 0..14, Q = index 15.
    pose = _nombre(_cellule(pose_rows, MAX_PATIOS_FEUILLE), f"Q{LIGNE_REPLIABLE_POSE}")
    loyer = _nombre(_cellule(loyer_rows, MAX_PATIOS_FEUILLE), f"Q{LIGNE_REPLIABLE_MENSUALITE}")
    fixe = _nombre(_cellule(fixe_rows, MAX_PATIOS_FEUILLE), f"Q{LIGNE_FIXE_POSE}")

    def montant(rows: list[list[Any]], index: int, ligne: int) -> float | None:
        brut = _cellule(rows, index)
        if brut is None or brut == "":
            return None
        return round(_nombre(brut, f"{chr(ord(COLONNE_PREMIER_PATIO) + index)}{ligne}"), 2)

    comptes = max(0, min(nb_patios, MAX_PATIOS_FEUILLE))
    return {
        "retractable_dispositif_pose": round(pose, 2),
        "retractable_avec_mise_en_place": round(pose + mise, 2),
        "retractable_mensualite": round(loyer, 2),
        "fixe_dispositif_pose": round(fixe, 2),
        "fixe_avec_mise_en_place": round(fixe + mise, 2),
        "patios": [
            {
                "retractable_dispositif_pose": montant(pose_rows, index, LIGNE_REPLIABLE_POSE),
                "retractable_verification_annuelle": montant(
                    verification_rows, index, LIGNE_REPLIABLE_VERIFICATION
                ),
                "retractable_mensualite": montant(loyer_rows, index, LIGNE_REPLIABLE_MENSUALITE),
                "fixe_dispositif_pose": montant(fixe_rows, index, LIGNE_FIXE_POSE),
            }
            for index in range(comptes)
        ],
        "mensualites": _mensualites_patios(comptes),
    }


def _ligne(spreadsheet_id: str, plage: str) -> list[Any]:
    rows = read_range(spreadsheet_id, plage)
    return rows[0] if rows else []


def _scalaire(spreadsheet_id: str, plage: str) -> float:
    valeur = _ligne(spreadsheet_id, plage)
    if not valeur or valeur[0] in ("", None):
        return 0.0
    return float(valeur[0])


def _somme_indexation(annees: int, taux: float) -> float:
    if taux == 0:
        return float(annees)
    return ((1 + taux) ** annees - 1) / taux


def _facteur_materiel(annees: int, taux: float) -> float:
    if taux == 0 or annees == 0:
        return 1.0
    return ((1 + taux) ** annees - 1) / taux / annees


def _interets_financeur(taux_annuel: float, mois: int, capital: float) -> float:
    """Intérêts Excel : -PMT(taux/12, mois, capital) × mois − capital."""
    if mois <= 0:
        return 0.0
    taux_mois = taux_annuel / 12
    if taux_mois == 0:
        return 0.0
    mensualite = -capital * taux_mois * (1 + taux_mois) ** mois / ((1 + taux_mois) ** mois - 1)
    return -mensualite * mois - capital


def _plafond(valeur: float, pas: float) -> float:
    if pas <= 0:
        return valeur
    return math.ceil(valeur / pas - 1e-9) * pas


def _mensualites_patios(nb_patios: int) -> list[dict[str, Any]]:
    try:
        return _mensualites_par_duree(nb_patios)
    except (GoogleSheetsError, ValueError, IndexError, TypeError):
        return []


def _mensualites_par_duree(nb_patios: int) -> list[dict[str, Any]]:
    """Loyers de 5 à 10 ans, même formule que le classeur, sans réécrire B92.

    Vérifié sur le classeur courant : 5 ans → 675 €, 7 ans → 560 €.
    """
    classeur = (settings.PATIO_SPREADSHEET_ID or "").strip()
    if not classeur:
        return []
    offres = (settings.PATIO_RESULTATS_SPREADSHEET_ID or "").strip() or classeur
    nets = _ligne(offres, "'Offres par patio'!B18:P18")
    parts = _ligne(offres, "'Offres par patio'!B46:P46")
    couts = _ligne(offres, "'Offres par patio'!B47:P47")
    velums = _ligne(classeur, "'Patios'!B9:P9")
    retenus = _ligne(classeur, "'Patios'!B8:P8")
    pieces = _ligne(classeur, "'Patios'!B60:P60")
    taux = [float(ligne[0]) for ligne in read_range(classeur, "'Hypothèses'!B126:B135") if ligne]
    verification = _scalaire(classeur, "'Hypothèses'!B69")
    poseurs = _scalaire(classeur, "'Hypothèses'!B83")
    deplacement = _scalaire(classeur, "'Hypothèses'!B84")
    petit_materiel = _scalaire(classeur, "'Hypothèses'!B85")
    part_parc = _scalaire(classeur, "'Hypothèses'!B86")
    assurance = _scalaire(classeur, "'Hypothèses'!B87")
    arrondi = _scalaire(classeur, "'Hypothèses'!B95") or 5
    indexation = _scalaire(classeur, "'Hypothèses'!B110")
    inflation = _scalaire(classeur, "'Hypothèses'!B113")
    comptes = max(0, min(nb_patios, MAX_PATIOS_FEUILLE, len(couts)))
    grille: list[dict[str, Any]] = []
    for annees in range(5, 11):
        mois = annees * 12
        idx = _somme_indexation(annees, indexation)
        facteur = _facteur_materiel(annees, inflation)
        cout_pieces_duree = 0.2 * mois / 60
        taux_annuel = taux[annees - 1] if annees - 1 < len(taux) else 0.0
        loyers: list[float] = []
        for index in range(comptes):
            if index >= len(retenus) or retenus[index] != 1:
                loyers.append(0.0)
                continue
            cout = float(couts[index] or 0)
            part = float(parts[index] or 0) if index < len(parts) else 0.0
            net = float(nets[index] or 0) if index < len(nets) else 0.0
            marge = net - cout + (verification - poseurs - deplacement) * part * idx
            suivi = (poseurs + deplacement) * part * idx
            if index < len(velums):
                suivi += petit_materiel * float(velums[index] or 0) * part_parc * facteur * annees
            provision = float(pieces[index] or 0) * cout_pieces_duree * facteur if index < len(pieces) else 0.0
            assurance_duree = assurance * cout * annees
            interets = _interets_financeur(taux_annuel, mois, cout)
            brut = (cout + interets + suivi + assurance_duree + provision + marge) / mois
            loyers.append(float(_plafond(brut, arrondi)))
        grille.append(
            {
                "duree_annees": annees,
                "loyer_mensuel": float(sum(loyers)),
                "patios": loyers,
            }
        )
    return grille


def _titre_offres() -> tuple[str, str]:
    spreadsheet_id = (settings.PATIO_RESULTATS_SPREADSHEET_ID or "").strip()
    gid = int(settings.PATIO_RESULTATS_SHEET_GID or 0)
    if not spreadsheet_id or not gid:
        raise GoogleSheetsError(
            "missing_ref",
            "PATIO_RESULTATS_SPREADSHEET_ID ou PATIO_RESULTATS_SHEET_GID manquant.",
        )
    return spreadsheet_id, sheet_title(spreadsheet_id, gid).replace("'", "''")


def appliquer_duree_mois(mois: int, nb_patios: int) -> dict[str, Any]:
    """Écrit la durée en mois dans Hypothèses!B92, puis relit le loyer en Q25.

    Les colonnes B à P de la même ligne suivent, pour le détail par patio.
    """
    classeur = (settings.PATIO_SPREADSHEET_ID or "").strip()
    if not classeur:
        raise GoogleSheetsError("missing_ref", "PATIO_SPREADSHEET_ID manquant.")
    write_range(classeur, CELLULE_DUREE_MOIS, [[int(mois)]])
    attente = int(settings.GOOGLE_SHEETS_SETTLE_MS or 0)
    if attente > 0:
        time.sleep(attente / 1000)
    spreadsheet_id, titre = _titre_offres()
    ligne = LIGNE_REPLIABLE_MENSUALITE
    rows = read_ranges(
        spreadsheet_id,
        [f"'{titre}'!{COLONNE_PREMIER_PATIO}{ligne}:Q{ligne}"],
    )[0]
    loyer = _nombre(_cellule(rows, MAX_PATIOS_FEUILLE), f"Q{ligne}")
    comptes = max(0, min(nb_patios, MAX_PATIOS_FEUILLE))
    patios: list[float | None] = []
    for index in range(comptes):
        brut = _cellule(rows, index)
        if brut is None or brut == "":
            patios.append(None)
            continue
        patios.append(round(_nombre(brut, f"{chr(ord(COLONNE_PREMIER_PATIO) + index)}{ligne}"), 2))
    return {
        "mois": int(mois),
        "retractable_mensualite": round(loyer, 2),
        "patios": patios,
    }


def montant_opportunite_patio() -> float:
    """Montant HT de l'opportunité : couverture repliable, dispositif posé plus mise en place."""
    affichage = lire_affichage_offres(1)
    return float(affichage["retractable_avec_mise_en_place"])


def lignes_etude_pdf() -> tuple[list[list[Any]], list[list[Any]]]:
    """Lignes affichées de l'offre client, puis du budget par patio à partir de la ligne 4."""
    spreadsheet_id = (settings.PATIO_SPREADSHEET_ID or "").strip()
    if not spreadsheet_id:
        raise GoogleSheetsError("missing_ref", "PATIO_SPREADSHEET_ID manquant.")
    offre = sheet_title(spreadsheet_id, PATIO_OFFRE_CLIENT_GID).replace("'", "''")
    budget = sheet_title(spreadsheet_id, PATIO_BUDGET_GID).replace("'", "''")
    offre_rows = read_range(spreadsheet_id, f"'{offre}'!A:E", formatted=True)
    budget_rows = read_range(spreadsheet_id, f"'{budget}'!A:N", formatted=True)
    return offre_rows, budget_rows[3:]


def ecrire_suivi_opportunite(entreprise: str, code_opp: str) -> None:
    """B5 = société du compte, B6 = code OPP- de l'opportunité Sellsy."""
    spreadsheet_id = (settings.PATIO_SPREADSHEET_ID or "").strip()
    if not spreadsheet_id:
        raise GoogleSheetsError("missing_ref", "PATIO_SPREADSHEET_ID manquant.")
    titre = sheet_title(spreadsheet_id, PATIO_SUIVI_SHEET_GID).replace("'", "''")
    write_range(
        spreadsheet_id,
        f"'{titre}'!B5:B6",
        [[entreprise], [code_opp]],
    )
