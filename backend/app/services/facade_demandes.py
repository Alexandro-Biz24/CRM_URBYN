"""Enregistrement des demandes de devis « habillage de façade ».

Pas de chiffrage pour l'instant : la demande décrit les façades (de rue, sur
châssis bois, ou de mur, sur châssis en profilé aluminium) et les pièces jointes.
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.facade import FacadeDemande, FacadeFichier
from app.schemas.facade import LARGEUR_PORTE_M, DemandeFacade
from app.services.echafaudage_demandes import (
    MAX_EMAIL_BYTES,
    MAX_FICHIER_BYTES,
    MAX_FICHIERS,
    FichierInvalide,
    FichierRecu,
    _nom_sur,
    _nombre,
    _taille,
    detecter_fichier,
)
from app.services.email_sender import EmailDeliveryError, send_internal_notification

logger = logging.getLogger(__name__)

CATEGORIES = {
    "documents": "Plan ou document d'appel d'offre",
    "photo": "Photo du site / de la façade",
    "graphisme": "Élément graphique",
}

PORTES = {"simple": "porte simple", "double": "porte double battant", "surmesure": "porte sur mesure (double battant)"}

TYPES = {
    "rue": "Habillage de rue (châssis en bois, toile tendue)",
    "mur": "Habillage de mur (châssis en profilé aluminium, toile tendue)",
}


def _fichiers_valides(demande: DemandeFacade, recus: list[FichierRecu]) -> list[FacadeFichier]:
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
            FacadeFichier(
                categorie=recu.categorie,
                filename=_nom_sur(recu.nom, extension, rang),
                content_type=mime,
                size=len(recu.data),
                data=recu.data,
            )
        )
    return lignes


def enregistrer_demande(
    db: Session, demande: DemandeFacade, fichiers: list[FichierRecu] | None = None
) -> FacadeDemande:
    pieces = _fichiers_valides(demande, fichiers or [])
    ligne = FacadeDemande(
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
        options=demande.options.model_dump(),
        facades=[f.model_dump() for f in demande.facades],
        description_projet=demande.description_projet,
        description_graphique=demande.description_graphique if demande.options.graphisme else "",
        fichiers=pieces,
    )
    db.add(ligne)
    db.commit()
    db.refresh(ligne)
    return ligne


def _type(f: dict, options: dict) -> str:
    if f["type"] == "rue" and options.get("support") == "panneau":
        return "Habillage de rue (panneaux imprimés)"
    return TYPES[f["type"]]


def texte_demande(ligne: FacadeDemande) -> str:
    options = ligne.options
    surface = sum(f["largeur"] * f["hauteur"] for f in ligne.facades)
    lignes = [
        f"Demande n° {ligne.id} — habillage de façade (demande de devis officiel, sans chiffrage)",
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
        (
            "Support : panneaux imprimés (2 m × 3 m au maximum), sans bois"
            if options.get("support") == "panneau"
            else f"Toile : {options['toile']}{', M1' if options['m1'] else ''}"
        ),
        f"{len(ligne.facades)} façade(s), {_nombre(round(surface, 2))} m² au total :",
        *[
            f"  {rang}. {f['nom'] or 'Façade ' + str(rang)} — {_type(f, options)} : "
            f"{_nombre(f['largeur'])} m de large × {_nombre(f['hauteur'])} m de haut, "
            f"départ à {_nombre(f['bas'])} m du sol"
            + "".join(
                f"\n       porte {i} : {PORTES[p['type']]}"
                + f" ({_nombre(LARGEUR_PORTE_M[p['type']])} m de large, {_nombre(p['hauteur'])} m de haut)"
                + f", à {_nombre(p['position'])} m du bord gauche"
                for i, p in enumerate(f.get("portes", []), start=1)
            )
            for rang, f in enumerate(ligne.facades, start=1)
        ],
        "",
    ]
    if ligne.description_projet:
        lignes += ["Description du projet par le client :", *[f"  {t}" for t in ligne.description_projet.splitlines()], ""]
    if options.get("demande_enseigne"):
        lignes += [
            "Demande d'enseigne temporaire : le client a été prévenu que nous reviendrons vers lui "
            "pour lui demander des informations complémentaires.",
            "",
        ]
    if options.get("graphisme"):
        lignes += [
            "Graphisme demandé. Projet graphique décrit par le client :",
            *[f"  {t}" for t in (ligne.description_graphique or "(aucune description)").splitlines()],
            "",
        ]
    if ligne.fichiers:
        lignes.append("Pièces déposées :")
        lignes += [f"  - {CATEGORIES[f.categorie]} : {f.filename} ({_taille(f.size)})" for f in ligne.fichiers]
    else:
        lignes.append("Aucune pièce déposée (plan, appel d'offre, photos du site et de la façade).")
    return "\n".join(lignes)


def notifier_demande(ligne: FacadeDemande) -> bool:
    """Prévient Urbanize par email. Ne fait jamais échouer la demande."""
    destinataire = settings.FACADE_DEMANDE_EMAIL.strip()
    if not destinataire:
        logger.info("Demande façade n°%s enregistrée (aucun destinataire configuré)", ligne.id)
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
            subject=f"Urbyn — Demande de devis officiel, habillage de façade n° {ligne.id} "
            f"({ligne.societe or ligne.nom})",
            text=texte,
            reply_to=ligne.email,
            attachments=joints,
        )
    except EmailDeliveryError as exc:
        logger.error("Notification de la demande façade n°%s non envoyée : %s", ligne.id, exc)
        return False
    return True
