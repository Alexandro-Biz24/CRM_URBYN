"""Enregistrement des demandes de devis « habillage d'échafaudage »."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.echafaudage import EchafaudageDemande, EchafaudageFichier
from app.schemas.echafaudage import Demande, DevisRequest
from app.services.echafaudage_chiffrage import (
    SOLUTION_CADRE,
    Options,
    Segment,
    Travee,
    devis_public,
)
from app.services.email_sender import EmailDeliveryError, send_internal_notification

logger = logging.getLogger(__name__)

# Pièces déposées par le client avec sa demande.
CATEGORIES = {
    "documents": "Plan d'échafaudage / document d'appel d'offre",
    "photo": "Photo du site / de la façade",
    "graphisme": "Élément graphique",
}
MAX_FICHIER_BYTES = 10 * 1024 * 1024
MAX_FICHIERS = 20
# Au-delà, les pièces restent en base mais ne sont plus jointes à l'email.
MAX_EMAIL_BYTES = 20 * 1024 * 1024

# Le type est déduit du contenu, jamais du nom ni de l'en-tête Content-Type,
# tous deux fournis par le client.
_SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"%PDF-", "application/pdf", "pdf"),
    (b"AC10", "application/acad", "dwg"),
    (b"8BPS", "image/vnd.adobe.photoshop", "psd"),
    (b"%!PS", "application/postscript", "eps"),
    (b"\xc5\xd0\xd3\xc6", "application/postscript", "eps"),
]


class FichierInvalide(ValueError):
    """Pièce refusée : format non reconnu, fichier trop lourd ou trop de pièces."""


@dataclass(frozen=True)
class FichierRecu:
    categorie: str
    nom: str
    data: bytes


# Formats bureautiques (CCTP, bordereaux…) : une signature commune à plusieurs
# extensions ; l'extension du nom départage, mais seulement entre ces choix.
_FAMILLES: list[tuple[bytes, dict[str, str]]] = [
    (
        b"PK\x03\x04",
        {
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "zip": "application/zip",
        },
    ),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", {"doc": "application/msword", "xls": "application/vnd.ms-excel"}),
]
FORMATS = "PDF, JPEG, PNG, WebP, DWG, PSD, EPS, Word, Excel, ZIP"


def detecter_fichier(data: bytes, nom: str = "") -> tuple[str, str]:
    """Renvoie (type MIME, extension) d'après la signature du fichier."""
    for signature, choix in _FAMILLES:
        if data.startswith(signature):
            extension = nom.rsplit(".", 1)[-1].lower() if "." in nom else ""
            if extension in choix:
                return choix[extension], extension
            raise FichierInvalide(f"Format non reconnu : {FORMATS} attendu.")
    for signature, mime, extension in _SIGNATURES:
        if data.startswith(signature):
            return mime, extension
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    raise FichierInvalide(f"Format non reconnu : {FORMATS} attendu.")


def _nom_sur(nom: str, extension: str, rang: int) -> str:
    """Nom de fichier sans chemin ni caractère étrange, avec la vraie extension."""
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", nom.replace("\\", "/").rsplit("/", 1)[-1])
    base = base.rsplit(".", 1)[0].strip("-._")[:80] or f"fichier-{rang}"
    return f"{base}.{extension}"


def to_segments(demande: DevisRequest) -> list[list[Segment]]:
    return [
        [
            Segment(
                x1=s.x1,
                y1=s.y1,
                x2=s.x2,
                y2=s.y2,
                travees=tuple(Travee(largeur_m=t.largeur, hauteur_toile_m=t.sommet - t.bas) for t in s.travees),
            )
            for s in toile
        ]
        for toile in demande.toiles
    ]


def calculer(demande: DevisRequest) -> dict:
    return devis_public(to_segments(demande), Options(**demande.options.model_dump()))


def _fichiers_valides(demande: Demande, recus: list[FichierRecu]) -> list[EchafaudageFichier]:
    if len(recus) > MAX_FICHIERS:
        raise FichierInvalide(f"{MAX_FICHIERS} fichiers au maximum.")
    lignes = []
    for rang, recu in enumerate(recus, start=1):
        if recu.categorie not in CATEGORIES:
            raise FichierInvalide("Catégorie de fichier inconnue.")
        if recu.categorie == "graphisme" and not demande.options.graphisme:
            raise FichierInvalide("Éléments graphiques reçus sans l'option Graphisme.")
        if not recu.data:
            raise FichierInvalide("Fichier vide.")
        if len(recu.data) > MAX_FICHIER_BYTES:
            raise FichierInvalide(f"Fichier trop lourd ({MAX_FICHIER_BYTES // (1024 * 1024)} Mo au maximum).")
        mime, extension = detecter_fichier(recu.data, recu.nom)
        lignes.append(
            EchafaudageFichier(
                categorie=recu.categorie,
                filename=_nom_sur(recu.nom, extension, rang),
                content_type=mime,
                size=len(recu.data),
                data=recu.data,
            )
        )
    return lignes


def enregistrer_demande(
    db: Session, demande: Demande, fichiers: list[FichierRecu] | None = None
) -> EchafaudageDemande:
    """Recalcule le devis côté serveur puis enregistre la demande et ses pièces."""
    devis = calculer(demande)
    pieces = _fichiers_valides(demande, fichiers or [])
    ligne = EchafaudageDemande(
        prenom=demande.contact.prenom,
        nom=demande.contact.nom,
        email=str(demande.contact.email),
        telephone=demande.contact.telephone,
        societe=demande.contact.societe,
        message=demande.contact.message,
        chantier_adresse=demande.chantier.adresse,
        chantier_complement=demande.chantier.complement,
        chantier_code_postal=demande.chantier.code_postal,
        chantier_ville=demande.chantier.ville,
        chantier_pays=demande.chantier.pays,
        solution=demande.solution,
        # Les pieds sont rangés avec les options : pas de colonne ni de migration en plus.
        options={
            **demande.options.model_dump(),
            **({"pieds": demande.pieds.model_dump()} if demande.pieds else {}),
        },
        toiles=demande.model_dump(include={"toiles"})["toiles"],
        devis=devis,
        description_projet=demande.description_projet,
        description_graphique=demande.description_graphique if demande.options.graphisme else "",
        fichiers=pieces,
    )
    db.add(ligne)
    db.commit()
    db.refresh(ligne)
    return ligne


def _eur(value: float) -> str:
    texte = f"{value:,.2f}".replace(",", " ").replace(".", ",")
    return f"{texte.removesuffix(',00')} €"


def _nombre(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def _libelle(ligne: dict) -> str:
    return f"{ligne['titre']} ({_nombre(ligne['jours'])} j)" if ligne["jours"] else ligne["titre"]


def _resume_pans(toiles: list) -> list[str]:
    lignes = []
    for numero, toile in enumerate(toiles, start=1):
        if len(toiles) > 1:
            lignes.append(f"  Toile {numero}")
        for rang, segment in enumerate(toile, start=1):
            travees = segment["travees"]
            longueur = sum(t["largeur"] for t in travees)
            lignes.append(f"    segment {rang} : {_nombre(round(longueur, 2))} m")
            lignes.append(
                "      travées (largeur : départ → haut de toile, échafaudage) : "
                + " | ".join(
                    f"{_nombre(round(t['largeur'], 2))} : {_nombre(t['bas'])} → {_nombre(t['sommet'])}, "
                    f"{_nombre(t['hauteur'])}"
                    for t in travees
                )
            )
    return lignes


HABILLAGES_PIEDS = {"gainee": "toile imprimée gainée", "chassis": "châssis bois"}
FILES_PIEDS = {"rue": "côté rue", "batiment": "côté bâtiment"}


def _resume_pieds(pieds: dict | None) -> list[str]:
    """Profondeur et pieds, quand la toile démarre à 2 m ou plus."""
    if not pieds:
        return []
    positions = pieds["positions"]
    lignes = [f"Profondeur de l'échafaudage : {_nombre(pieds['profondeur'])} m"]
    if not positions:
        return [*lignes, "Pieds : aucun positionné par le client.", ""]
    habilles = [
        f"{titre} sur {nombre}"
        for code, titre in HABILLAGES_PIEDS.items()
        if (nombre := sum(p.get("habillage") == code for p in positions))
    ]
    lignes.append(
        f"Pieds positionnés : {len(positions)} — "
        + (f"habillage : {', '.join(habilles)}. NON COMPRIS dans les montants, à définir avec le client."
           if habilles else "sans habillage demandé.")
    )
    groupes: dict[tuple[int, str], list[dict]] = {}
    for pied in positions:
        groupes.setdefault((pied["pan"], pied["file"]), []).append(pied)
    for (pan, file), liste in sorted(groupes.items(), key=lambda g: (g[0][0], g[0][1] != "rue")):
        lignes.append(
            f"  pan {pan}, {FILES_PIEDS[file]}, depuis son début : "
            + ", ".join(
                f"{_nombre(p['distance'])} m"
                + (f" ({HABILLAGES_PIEDS[p['habillage']]})" if p.get("habillage") else "")
                for p in sorted(liste, key=lambda p: p["distance"])
            )
        )
    if pieds.get("liaisons"):
        lignes.append("Pieds réunis par un même habillage (distances depuis le début du pan) :")
        for liaison in pieds["liaisons"]:
            ou = (
                f"de la rue au bâtiment, à {_nombre(liaison['debut'])} m"
                if liaison["cote"] == "travers"
                else f"{FILES_PIEDS[liaison['cote']]}, de {_nombre(liaison['debut'])} à {_nombre(liaison['fin'])} m"
            )
            lignes.append(f"  pan {liaison['pan']}, {ou} : {HABILLAGES_PIEDS[liaison['habillage']]}")
    return [*lignes, ""]


def _taille(octets: int) -> str:
    return f"{octets / (1024 * 1024):.1f}".replace(".", ",") + " Mo" if octets >= 1024 * 1024 else f"{max(1, octets // 1024)} Ko"


def _resume_complements(ligne: EchafaudageDemande) -> list[str]:
    """Informations complémentaires : enseigne, projet graphique et pièces déposées."""
    lignes: list[str] = []
    if ligne.description_projet:
        lignes += [
            "Description du projet par le client :",
            *[f"  {texte}" for texte in ligne.description_projet.splitlines()],
            "",
        ]
    if ligne.options.get("demande_enseigne"):
        lignes += [
            "Demande d'enseigne temporaire : le client a été prévenu que nous reviendrons vers lui "
            "pour lui demander des informations complémentaires.",
            "",
        ]
    if ligne.options.get("graphisme"):
        lignes += [
            "Graphisme demandé. Projet graphique décrit par le client :",
            *[f"  {texte}" for texte in (ligne.description_graphique or "(aucune description)").splitlines()],
            "",
        ]
    if ligne.fichiers:
        lignes.append("Pièces déposées :")
        for fichier in ligne.fichiers:
            lignes.append(f"  - {CATEGORIES[fichier.categorie]} : {fichier.filename} ({_taille(fichier.size)})")
        lignes.append("")
    else:
        lignes += ["Aucune pièce déposée (plan d'échafaudage, appel d'offre, photos du site et de la façade).", ""]
    return lignes


def texte_demande(ligne: EchafaudageDemande) -> str:
    devis = ligne.devis
    g = devis["geometrie"]
    solution = devis["solutions"][ligne.solution]
    dispositif = solution["dispositif"]
    accompagnement = solution["accompagnement"]
    devis_urbanize = solution["devis_urbanize"]
    options = ligne.options
    nom_solution = (
        "Toile avec cadre déporté" if ligne.solution == SOLUTION_CADRE else "Toile sur échafaudage, sans cadre"
    )

    lignes = [
        f"Demande n° {ligne.id} — habillage d'échafaudage (demande de devis officiel)",
        "",
        f"Contact  : {ligne.prenom} {ligne.nom}",
        f"Société  : {ligne.societe or '—'}",
        f"Email    : {ligne.email}",
        f"Téléphone: {ligne.telephone}",
        f"Message  : {ligne.message or '—'}",
        "",
        "Adresse du chantier :",
        f"  {ligne.chantier_adresse}",
        *([f"  {ligne.chantier_complement}"] if ligne.chantier_complement else []),
        f"  {ligne.chantier_code_postal} {ligne.chantier_ville}",
        f"  {ligne.chantier_pays}",
        "",
        f"Solution retenue : {nom_solution}",
        f"Toile : {options['toile']}{', M1' if options['m1'] else ''}",
        f"Surface {_nombre(g['surface_m2'])} m² · linéaire {_nombre(g['lineaire_m'])} m · "
        f"fixation {_nombre(g['fixation_ml'])} ml · cadre déporté {_nombre(g['cadre_ml'])} ml · "
        f"{g['nb_pans']} pan(s) · {g['nb_toiles']} toile(s)",
        "",
        (
            f"1. Dispositif : {_eur(dispositif['montant_ferme'])} HT, montant ferme "
            f"(estimation {_eur(dispositif['fourchette_basse'])} à {_eur(dispositif['fourchette_haute'])})"
            if dispositif["montant_ferme"] is not None
            else "1. Coût estimé du dispositif : "
            f"{_eur(dispositif['fourchette_basse'])} à {_eur(dispositif['fourchette_haute'])} HT"
        ),
        *[f"   - {element}" for element in dispositif["comprend"]],
        "",
        f"2. Prestations Urbanize : {_eur(accompagnement['total'])} HT",
        *[
            f"   - {_libelle(l)} : {_eur(l['montant'])}"
            for l in accompagnement["lignes"]
        ],
        *[f"   - Sur demande, à définir avec le client et chiffré à part : {e}" for e in accompagnement["a_chiffrer"]],
        "",
        (
            f"Montant ferme (dispositif + prestations) : {_eur(solution['total']['haut'])} HT"
            if solution["total"]["ferme"]
            else f"Budget global (dispositif + prestations) : {_eur(solution['total']['bas'])} à "
            f"{_eur(solution['total']['haut'])} HT"
        ),
        f"Prise en charge globale par Urbanize : {'oui' if devis_urbanize['comprend_dispositif'] else 'non'}",
        f"Devis Urbanize : {_eur(devis_urbanize['ht'])} HT, {_eur(devis_urbanize['ttc'])} TTC ; "
        f"acompte {_eur(devis_urbanize['acompte_ttc'])} TTC",
        "",
        *_resume_pieds(options.get("pieds")),
        *_resume_complements(ligne),
        "Échafaudage décrit (le découpage en travées est indicatif) :",
        *_resume_pans(ligne.toiles),
        "",
        "Montants HT, tels que présentés au client sur le site.",
    ]
    return "\n".join(lignes)


def notifier_demande(ligne: EchafaudageDemande) -> bool:
    """Prévient Urbanize par email. Ne fait jamais échouer la demande."""
    destinataire = settings.ECHAFAUDAGE_DEMANDE_EMAIL.strip()
    if not destinataire:
        logger.info("Demande échafaudage n°%s enregistrée (aucun destinataire configuré)", ligne.id)
        return False
    joints: list[tuple[str, str, bytes]] = []
    total = 0
    for fichier in ligne.fichiers:
        if total + fichier.size > MAX_EMAIL_BYTES:
            continue
        total += fichier.size
        joints.append((f"{fichier.categorie}-{fichier.filename}", fichier.content_type, fichier.data))
    texte = texte_demande(ligne)
    if len(joints) < len(ligne.fichiers):
        texte += (
            f"\n\n{len(ligne.fichiers) - len(joints)} pièce(s) trop volumineuse(s) pour l'email : "
            "à télécharger depuis le back-office."
        )
    try:
        send_internal_notification(
            to_email=destinataire,
            subject=f"Urbyn — Demande de devis officiel, habillage d'échafaudage n° {ligne.id} "
            f"({ligne.societe or ligne.nom})",
            text=texte,
            reply_to=ligne.email,
            attachments=joints,
        )
    except EmailDeliveryError as exc:
        logger.error("Notification de la demande échafaudage n°%s non envoyée : %s", ligne.id, exc)
        return False
    return True
