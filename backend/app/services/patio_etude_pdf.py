"""PDF de l'étude : export Sheets (couleurs, mise en page, graphique), en portrait.

Offre client en entier, colonnes A à E.
Budget par patio, colonnes A à N : le détail ne garde que les patios retenus.
Les lignes masquées le temps de l'export sont réaffichées ensuite.
"""

from __future__ import annotations

import io

import httpx
from pypdf import PdfReader, PdfWriter

from app.core.config import settings
from app.services.google_sheets import SHEETS_API, GoogleSheetsError, _access_token, read_range, sheet_title
from app.services.patio_sheets import PATIO_BUDGET_GID, PATIO_OFFRE_CLIENT_GID

# Une ligne par patio, de la ligne 24 à la ligne 38.
_PREMIERE_LIGNE_PATIO = 24
_DERNIERE_LIGNE_PATIO = 38


def _titre(spreadsheet_id: str, gid: int) -> str:
    return sheet_title(spreadsheet_id, gid).replace("'", "''")


def _colonne_a(spreadsheet_id: str, titre: str, derniere: int) -> dict[int, str]:
    rows = read_range(spreadsheet_id, f"'{titre}'!A1:A{derniere}", formatted=True)
    return {index: str(row[0]).strip() if row else "" for index, row in enumerate(rows, start=1)}


def _est_patio(label: str) -> bool:
    texte = label.casefold()
    return "m²" in label and "sous-total" not in texte and "×" not in label


def _est_suite(label: str) -> bool:
    texte = label.casefold()
    return texte.startswith("couverture") and "suite" in texte


def _nb_patios(labels: dict[int, str]) -> int:
    """Patios retenus, du premier jusqu'au premier « non retenu »."""
    nombre = 0
    for ligne in range(_PREMIERE_LIGNE_PATIO, _DERNIERE_LIGNE_PATIO + 1):
        label = labels.get(ligne, "")
        if not label or "non retenu" in label.casefold():
            break
        nombre += 1
    return nombre


def _trouver(labels: dict[int, str], prefixe: str, *, suite: bool) -> int | None:
    voulu = prefixe.casefold()
    for ligne, label in labels.items():
        texte = label.casefold()
        if not texte.startswith(voulu):
            continue
        if suite != ("suite" in texte):
            continue
        return ligne
    return None


def _blocs_patios(labels: dict[int, str], debut: int, fin: int) -> list[tuple[str, int, int]]:
    """Blocs (suite|patio, première ligne, ligne de fin exclue) entre l'en-tête et le total."""
    blocs: list[tuple[str, int, int]] = []
    ligne = debut + 1
    while ligne < fin:
        label = labels.get(ligne, "")
        if _est_suite(label):
            blocs.append(("suite", ligne, ligne + 1))
            ligne += 1
            continue
        if _est_patio(label):
            debut_bloc = ligne
            ligne += 1
            while ligne < fin and not _est_suite(labels.get(ligne, "")) and not _est_patio(labels.get(ligne, "")):
                ligne += 1
            blocs.append(("patio", debut_bloc, ligne))
            continue
        ligne += 1
    return blocs


def _plages_a_masquer(labels: dict[int, str], nombre: int) -> list[tuple[int, int]]:
    """Intervalles 0-based [début, fin) des lignes à masquer."""
    if nombre <= 0:
        return []
    plages: list[tuple[int, int]] = []
    if nombre < 15:
        plages.append((_PREMIERE_LIGNE_PATIO + nombre - 1, _DERNIERE_LIGNE_PATIO))

    for titre, total in (
        ("COUVERTURE RÉTRACTABLE — ACQUISITION", "TOTAL — ACQUISITION RÉTRACTABLE"),
        ("COUVERTURE FIXE — ACQUISITION", "TOTAL — FIXE EN ACQUISITION"),
    ):
        debut = _trouver(labels, titre, suite=False)
        fin = None
        for ligne, label in labels.items():
            if ligne > (debut or 0) and label.casefold().startswith(total.casefold()):
                fin = ligne
                break
        if debut is None or fin is None:
            continue
        blocs = _blocs_patios(labels, debut, fin)
        index = 0
        for position, (genre, premier, dernier) in enumerate(blocs):
            if genre == "patio":
                index += 1
                if index > nombre:
                    plages.append((premier - 1, dernier - 1))
                continue
            gardes = 0
            vus = index
            for genre_suivant, _, _ in blocs[position + 1 :]:
                if genre_suivant == "suite":
                    break
                if genre_suivant == "patio":
                    vus += 1
                    if vus <= nombre:
                        gardes += 1
            if gardes == 0:
                plages.append((premier - 1, dernier - 1))
    return _fusionner(plages)


def _fusionner(plages: list[tuple[int, int]]) -> list[tuple[int, int]]:
    propres = sorted((debut, fin) for debut, fin in plages if fin > debut)
    if not propres:
        return []
    fusion = [propres[0]]
    for debut, fin in propres[1:]:
        precedent, fin_precedente = fusion[-1]
        if debut <= fin_precedente:
            fusion[-1] = (precedent, max(fin_precedente, fin))
        else:
            fusion.append((debut, fin))
    return fusion


def _masquer(spreadsheet_id: str, plages: list[tuple[int, int]], masquer: bool) -> None:
    if not plages:
        return
    requetes = [
        {
            "updateDimensionProperties": {
                "range": {
                    "sheetId": PATIO_BUDGET_GID,
                    "dimension": "ROWS",
                    "startIndex": debut,
                    "endIndex": fin,
                },
                "properties": {"hiddenByUser": masquer},
                "fields": "hiddenByUser",
            }
        }
        for debut, fin in plages
    ]
    token = _access_token()
    reponse = httpx.post(
        f"{SHEETS_API}/{spreadsheet_id}:batchUpdate",
        headers={"Authorization": f"Bearer {token}"},
        json={"requests": requetes},
        timeout=60,
    )
    if reponse.status_code >= 400:
        action = "masquer" if masquer else "réafficher"
        raise GoogleSheetsError(
            "sheets_write_failed",
            f"Impossible de {action} les lignes du budget ({reponse.status_code}).",
        )


def _exporter(
    spreadsheet_id: str,
    gid: int,
    derniere_ligne: int,
    derniere_colonne: int,
    *,
    portrait: bool,
) -> bytes:
    """Export PDF A4, calé sur la largeur des colonnes demandées."""
    reponse = httpx.get(
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export",
        headers={"Authorization": f"Bearer {_access_token()}"},
        params={
            "format": "pdf",
            "gid": str(gid),
            "portrait": "true" if portrait else "false",
            "size": "A4",
            "scale": "2",
            "sheetnames": "false",
            "printtitle": "false",
            "gridlines": "false",
            "fzr": "false",
            "r1": "0",
            "c1": "0",
            "r2": str(derniere_ligne),
            "c2": str(derniere_colonne),
        },
        timeout=90,
        follow_redirects=True,
    )
    if reponse.status_code >= 400 or not reponse.content.startswith(b"%PDF"):
        raise GoogleSheetsError(
            "sheets_read_failed",
            f"Export PDF impossible (gid {gid}, HTTP {reponse.status_code}).",
        )
    return reponse.content


def _png_graphique(spreadsheet_id: str) -> bytes | None:
    """Image complète du graphique. L'export PDF le coupe dès qu'il dépasse la page."""
    token = _access_token()
    meta = httpx.get(
        f"{SHEETS_API}/{spreadsheet_id}",
        headers={"Authorization": f"Bearer {token}"},
        params={"fields": "sheets(properties(sheetId),charts(chartId))"},
        timeout=30,
    )
    if meta.status_code >= 400:
        return None
    chart_id = None
    for feuille in meta.json().get("sheets", []):
        if feuille.get("properties", {}).get("sheetId") != PATIO_OFFRE_CLIENT_GID:
            continue
        graphiques = feuille.get("charts") or []
        if graphiques:
            chart_id = graphiques[0].get("chartId")
    if not chart_id:
        return None
    image = httpx.get(
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/embed/oimg",
        headers={"Authorization": f"Bearer {token}"},
        params={"oid": str(chart_id), "format": "image"},
        timeout=30,
        follow_redirects=True,
    )
    if image.status_code >= 400 or not image.content.startswith(b"\x89PNG"):
        return None
    return image.content


def _zone_graphique(page, largeur: float) -> tuple[float, float, float] | None:
    """Bande verticale du graphique : les tracés qui dépassent le bord droit de la page."""
    bas: list[float] = []
    haut: list[float] = []
    gauche: list[float] = []
    for objet in page.get_objects(max_depth=2):
        x0, y0, x1, y1 = objet.get_bounds()
        if x1 > largeur + 8 and (y1 - y0) > 4:
            gauche.append(x0)
            bas.append(y0)
            haut.append(y1)
    if not bas:
        return None
    return min(gauche), min(bas), max(haut)


def _bords_tableau(page, largeur: float) -> tuple[float, float] | None:
    """Bords gauche et droit des tableaux, calés sur les formes qui tiennent dans la page."""
    gauche: float | None = None
    droite: float | None = None
    for objet in page.get_objects(max_depth=1):
        x0, _y0, x1, _y1 = objet.get_bounds()
        if x1 <= largeur + 1 and (x1 - x0) > largeur * 0.7:
            gauche = x0 if gauche is None else min(gauche, x0)
            droite = x1 if droite is None else max(droite, x1)
    if gauche is None or droite is None or droite <= gauche:
        return None
    return gauche, droite


def _retirer_images_graphique(page) -> bool:
    """L'export Sheets dépose le graphique en image, parfois à cheval sur la page suivante."""
    images = []
    for objet in page.get_objects(max_depth=1):
        if objet.type != 3:
            continue
        x0, y0, x1, y1 = objet.get_bounds()
        if (x1 - x0) > 200 and (y1 - y0) > 40:
            images.append(objet)
    for objet in images:
        page.remove_obj(objet)
    return bool(images)


def _poser_graphique(pdf: bytes, png: bytes) -> bytes:
    """Une seule fois le graphique complet, à la largeur du tableau."""
    import pypdfium2 as pdfium
    from PIL import Image

    document = pdfium.PdfDocument(pdf)
    image = Image.open(io.BytesIO(png)).convert("RGB")
    blanc = Image.new("RGB", (4, 4), "white")
    graphique_pose = False
    for page in document:
        retirees = _retirer_images_graphique(page)
        largeur, _hauteur = page.get_size()
        zone = None if graphique_pose else _zone_graphique(page, largeur)
        bords = None if graphique_pose else _bords_tableau(page, largeur)
        if zone is None or bords is None:
            if retirees:
                page.gen_content()
            continue
        graphique_pose = True
        x_coupe, y_bas, y_haut = zone
        gauche, droite = bords
        disponible = y_haut - y_bas
        largeur_image = droite - gauche
        hauteur_image = largeur_image * image.height / image.width
        if hauteur_image > disponible:
            hauteur_image = disponible
            largeur_image = hauteur_image * image.width / image.height
            x_image = gauche + (droite - gauche - largeur_image) / 2
        else:
            x_image = gauche
        y_image = y_bas + (disponible - hauteur_image) / 2

        cache = pdfium.PdfImage.new(document)
        cache.set_bitmap(pdfium.PdfBitmap.from_pil(blanc))
        cache.set_matrix(pdfium.PdfMatrix(largeur - x_coupe + 4, 0, 0, disponible + 2, x_coupe - 2, y_bas - 1))
        page.insert_obj(cache)

        graphique = pdfium.PdfImage.new(document)
        graphique.set_bitmap(pdfium.PdfBitmap.from_pil(image))
        graphique.set_matrix(pdfium.PdfMatrix(largeur_image, 0, 0, hauteur_image, x_image, y_image))
        page.insert_obj(graphique)
        page.gen_content()

    sortie = io.BytesIO()
    document.save(sortie)
    return sortie.getvalue()


def _concatener(parties: list[bytes]) -> bytes:
    writer = PdfWriter()
    for partie in parties:
        lecteur = PdfReader(io.BytesIO(partie))
        for page in lecteur.pages:
            writer.add_page(page)
    sortie = io.BytesIO()
    writer.write(sortie)
    return sortie.getvalue()


def nb_patios_retenus() -> int:
    """Patios retenus sur le budget, du premier jusqu'au premier « non retenu »."""
    spreadsheet_id = (settings.PATIO_SPREADSHEET_ID or "").strip()
    if not spreadsheet_id:
        return 0
    budget = _titre(spreadsheet_id, PATIO_BUDGET_GID)
    return _nb_patios(_colonne_a(spreadsheet_id, budget, 40))


def pdf_etude_patio() -> bytes:
    spreadsheet_id = (settings.PATIO_SPREADSHEET_ID or "").strip()
    if not spreadsheet_id:
        raise GoogleSheetsError("missing_ref", "PATIO_SPREADSHEET_ID manquant.")

    offre = _titre(spreadsheet_id, PATIO_OFFRE_CLIENT_GID)
    budget = _titre(spreadsheet_id, PATIO_BUDGET_GID)
    labels_offre = _colonne_a(spreadsheet_id, offre, 160)
    labels_budget = _colonne_a(spreadsheet_id, budget, 360)
    derniere_offre = max(labels_offre or {80: ""})
    derniere_budget = max((ligne for ligne, label in labels_budget.items() if label), default=337)

    offre_pdf = _exporter(
        spreadsheet_id, PATIO_OFFRE_CLIENT_GID, max(derniere_offre, 80) - 1, 4, portrait=True
    )

    nombre = _nb_patios(labels_budget)
    plages = _plages_a_masquer(labels_budget, nombre) if nombre else []
    try:
        _masquer(spreadsheet_id, plages, True)
        budget_pdf = _exporter(
            spreadsheet_id, PATIO_BUDGET_GID, derniere_budget - 1, 13, portrait=False
        )
    finally:
        _masquer(spreadsheet_id, plages, False)

    pdf = _concatener([offre_pdf, budget_pdf])
    png = _png_graphique(spreadsheet_id)
    if png is None:
        raise GoogleSheetsError("sheets_read_failed", "Le graphique de l'offre n'a pas pu être récupéré.")
    return _poser_graphique(pdf, png)
