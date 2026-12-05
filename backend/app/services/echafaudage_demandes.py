"""Enregistrement des demandes de devis « habillage d'échafaudage »."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.echafaudage import EchafaudageDemande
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


def enregistrer_demande(db: Session, demande: Demande) -> EchafaudageDemande:
    """Recalcule le devis côté serveur puis enregistre la demande."""
    devis = calculer(demande)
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
        options=demande.options.model_dump(),
        toiles=demande.model_dump(include={"toiles"})["toiles"],
        devis=devis,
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
    try:
        send_internal_notification(
            to_email=destinataire,
            subject=f"Urbyn — Demande de devis officiel, habillage d'échafaudage n° {ligne.id} "
            f"({ligne.societe or ligne.nom})",
            text=texte_demande(ligne),
            reply_to=ligne.email,
        )
    except EmailDeliveryError as exc:
        logger.error("Notification de la demande échafaudage n°%s non envoyée : %s", ligne.id, exc)
        return False
    return True
