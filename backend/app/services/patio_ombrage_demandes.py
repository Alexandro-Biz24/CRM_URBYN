"""Enregistrement des demandes de chiffrage patio et de leurs photos."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import UserProfile
from app.models.ombrage_patio import OmbragePatioDemande, OmbragePatioPhoto
from app.repositories import supplier_portal_repo as portal_repo
from app.schemas.patio_ombrage import PatioDemande
from app.schemas.supplier_portal import PortalSession
from app.services.email_sender import EmailDeliveryError, send_html_email, send_internal_notification
from app.services.google_sheets import GoogleSheetsError
from app.services.patio_ombrage import PatioInput, public_quote
from app.services.patio_etude_pdf import nb_patios_retenus, pdf_etude_patio
from app.services.patio_sheets import ecrire_suivi_opportunite, lire_affichage_offres
from app.services.sellsy_estimates import SellsyError, creer_opportunite_patio

logger = logging.getLogger(__name__)

EMAIL_INTERNE_ETUDE = "stephane.rein@urbanize.site"

MAX_PHOTO_BYTES = 6 * 1024 * 1024

# Le type est déduit du contenu, jamais du nom de fichier ni de l'en-tête
# Content-Type, tous deux fournis par le client.
_SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
]


class PhotoInvalide(ValueError):
    """Photo refusée : format non reconnu ou fichier trop lourd."""


@dataclass(frozen=True)
class PhotoRecue:
    patio_index: int
    data: bytes


def detecter_image(data: bytes) -> tuple[str, str]:
    """Renvoie (type MIME, extension) d'après la signature du fichier."""
    for signature, mime, extension in _SIGNATURES:
        if data.startswith(signature):
            return mime, extension
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    raise PhotoInvalide("Format de photo non reconnu : JPEG, PNG ou WebP attendu.")


def to_patio_inputs(demande) -> list[PatioInput]:
    return [
        PatioInput(
            nom=(patio.nom or "").strip() or f"Patio {index + 1}",
            largeur_1_mm=patio.largeur_1_mm,
            largeur_2_mm=patio.largeur_2_mm,
            longueur_1_mm=patio.longueur_1_mm,
            longueur_2_mm=patio.longueur_2_mm,
        )
        for index, patio in enumerate(demande.patios)
    ]


def enregistrer_demande(
    db: Session, demande: PatioDemande, photos: list[PhotoRecue]
) -> OmbragePatioDemande:
    """Recalcule le devis côté serveur, enregistre la demande et ses photos."""
    patios = to_patio_inputs(demande)
    devis = public_quote(
        patios,
        verification_annuelle=demande.verification_annuelle,
        intervention_saisonniere=demande.intervention_saisonniere,
        duree_annees=demande.duree_annees,
    )

    ligne = OmbragePatioDemande(
        prenom=demande.contact.prenom.strip(),
        nom=demande.contact.nom.strip(),
        email=str(demande.contact.email),
        telephone=demande.contact.telephone.strip(),
        societe=demande.contact.societe.strip(),
        message=demande.contact.message.strip(),
        chantier_adresse=demande.chantier.adresse,
        chantier_complement=demande.chantier.complement,
        chantier_code_postal=demande.chantier.code_postal,
        chantier_ville=demande.chantier.ville,
        chantier_pays=demande.chantier.pays,
        mise_en_place=True,
        duree_annees=demande.duree_annees,
        patios=[patio.model_dump() for patio in demande.patios],
        devis=devis,
    )

    deja_vus: set[int] = set()
    for photo in photos:
        if not 0 <= photo.patio_index < len(patios):
            raise PhotoInvalide("Photo rattachée à un patio inexistant.")
        if photo.patio_index in deja_vus:
            raise PhotoInvalide("Une seule photo par patio.")
        deja_vus.add(photo.patio_index)
        if len(photo.data) > MAX_PHOTO_BYTES:
            raise PhotoInvalide("Photo trop lourde (6 Mo au maximum).")
        mime, extension = detecter_image(photo.data)
        ligne.photos.append(
            OmbragePatioPhoto(
                patio_index=photo.patio_index,
                filename=f"patio-{photo.patio_index + 1}.{extension}",
                content_type=mime,
                size=len(photo.data),
                data=photo.data,
            )
        )

    db.add(ligne)
    db.commit()
    db.refresh(ligne)
    return ligne


def _eur(value: float) -> str:
    return f"{value:,.0f} €".replace(",", " ")


def notifier_demande(ligne: OmbragePatioDemande) -> bool:
    """Prévient Urbanize par email, photos jointes. Ne fait jamais échouer la demande."""
    destinataire = settings.OMBRAGE_DEMANDE_EMAIL.strip()
    if not destinataire:
        logger.info("Demande ombrage n°%s enregistrée (aucun destinataire configuré)", ligne.id)
        return False

    devis = ligne.devis
    lignes = [
        f"Demande n° {ligne.id} — solution d'ombrage pour patio (demande de devis officiel)",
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
        f"Mise en place (obligatoire) : {_eur(devis['mise_en_place']['forfait'])}",
        "",
    ]
    options = devis.get("options", {})
    lignes[-1:-1] = [
        "Vérification annuelle (repliable, acquisition) : "
        + ("souhaitée" if options.get("verification_annuelle") else "non"),
        "Intervention avril / octobre (fixe)           : "
        + ("souhaitée" if options.get("intervention_saisonniere") else "non"),
    ]
    avec_photo = {photo.patio_index for photo in ligne.photos}
    for index, patio in enumerate(devis["patios"]):
        retractable, fixe = patio["retractable"], patio["fixe"]
        lignes += [
            f"{patio['nom']} — {patio['surface_m2']:g} m²"
            f"{' — photo jointe' if index in avec_photo else ''}",
            "  Vélums repliables              : "
            + ", ".join(f"{v['longueur_mm'] / 1000:.2f} m" for v in retractable["velums"]),
            f"  Repliable, acquisition         : {_eur(retractable['acquisition']['prix_net'])}",
            f"  Repliable, mise à disposition  : {_eur(retractable['mise_a_disposition']['loyer_mensuel'])} / mois"
            f" sur {ligne.duree_annees} ans (durée retenue)",
            f"  Fixe, acquisition              : {_eur(fixe['acquisition']['prix_net'])}",
            "",
        ]
    lignes.append("Montants HT, tels que présentés au client sur le site.")

    try:
        send_internal_notification(
            to_email=destinataire,
            subject=f"Urbyn — Demande de devis officiel, ombrage patio n° {ligne.id} ({ligne.societe or ligne.nom})",
            text="\n".join(lignes),
            reply_to=ligne.email,
            attachments=[(photo.filename, photo.content_type, photo.data) for photo in ligne.photos],
        )
    except EmailDeliveryError as exc:
        logger.error("Notification de la demande ombrage n°%s non envoyée : %s", ligne.id, exc)
        return False
    return True


class EtudeError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def _euros(value: float | None) -> str:
    if value is None:
        return "—"
    texte = f"{value:,.2f}".replace(",", " ").replace(".", ",")
    return f"{texte} € HT"


def _corps_etude(
    *,
    prenom: str,
    societe: str,
    code: str,
    affichage: dict | None,
) -> tuple[str, str]:
    """Corps visible de l'email. Le détail chiffré reprend les totaux du classeur."""
    salutation = f"Bonjour {prenom}," if prenom else "Bonjour,"
    repliable = fixe = mensualite = "—"
    if affichage:
        repliable = _euros(affichage.get("retractable_avec_mise_en_place"))
        fixe = _euros(affichage.get("fixe_avec_mise_en_place"))
        mensualite = _euros(affichage.get("retractable_mensualite"))
    texte = (
        f"{salutation}\n\n"
        "Votre étude d'ombrage pour patio est enregistrée.\n\n"
        f"Société : {societe}\n"
        f"Référence : {code}\n\n"
        "Couverture repliable, avec la mise en place : "
        f"{repliable}\n"
        f"Mensualité indicative : {mensualite}\n"
        f"Couverture fixe, avec la mise en place : {fixe}\n\n"
        "Montants hors taxes, à titre indicatif, tant que la visite sur site n'a pas confirmé le projet.\n\n"
        "L'équipe Urbyn\n"
    )
    html = f"""<!DOCTYPE html>
<html lang="fr">
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,Helvetica,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f5f5f5;padding:32px 16px;">
    <tr><td align="center">
      <table width="100%" style="max-width:560px;background:#ffffff;border-radius:12px;padding:32px;">
        <tr><td style="padding-bottom:16px;">
          <span style="font-size:22px;font-weight:bold;color:#111111;">Urbyn</span>
        </td></tr>
        <tr><td style="color:#333333;font-size:15px;line-height:1.5;">
          <p>{salutation}</p>
          <p>Votre étude d'ombrage pour patio est enregistrée.</p>
          <p><strong>Société :</strong> {societe}<br><strong>Référence :</strong> {code}</p>
          <p><strong>Couverture repliable</strong>, avec la mise en place : {repliable}<br>
          Mensualité indicative : {mensualite}</p>
          <p><strong>Couverture fixe</strong>, avec la mise en place : {fixe}</p>
          <p style="color:#666666;font-size:13px;">Montants hors taxes, à titre indicatif, tant que la visite sur site n'a pas confirmé le projet.</p>
          <p>L'équipe Urbyn</p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""
    return texte, html


def _corps_interne(
    *,
    prospect: str,
    opportunite: str,
    code: str,
    nb_patios: int,
    affichage: dict | None,
) -> tuple[str, str]:
    """Note interne. Le prospect et l'opportunité sont ceux renvoyés par Sellsy."""
    repliable = fixe = mensualite = "—"
    if affichage:
        repliable = _euros(affichage.get("retractable_avec_mise_en_place"))
        fixe = _euros(affichage.get("fixe_avec_mise_en_place"))
        mensualite = _euros(affichage.get("retractable_mensualite"))
    patios = f"{nb_patios} patio" if nb_patios == 1 else f"{nb_patios} patios"
    texte = (
        f"Prospect : {prospect}\n"
        f"Opportunité : {opportunite} ({code})\n\n"
        f"Ce client est intéressé par une couverture de patio. "
        f"L'étude porte sur {patios}.\n\n"
        "Couverture repliable, avec la mise en place : "
        f"{repliable}\n"
        f"Mensualité indicative : {mensualite}\n"
        f"Couverture fixe, avec la mise en place : {fixe}\n\n"
        "L'étude envoyée au client est en pièce jointe.\n"
    )
    html = f"""<!DOCTYPE html>
<html lang="fr">
<head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,Helvetica,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f5f5f5;padding:32px 16px;">
    <tr><td align="center">
      <table width="100%" style="max-width:560px;background:#ffffff;border-radius:12px;padding:32px;">
        <tr><td style="padding-bottom:16px;">
          <span style="font-size:22px;font-weight:bold;color:#111111;">Urbyn</span>
        </td></tr>
        <tr><td style="color:#333333;font-size:15px;line-height:1.5;">
          <p><strong>Prospect :</strong> {prospect}<br>
          <strong>Opportunité :</strong> {opportunite} ({code})</p>
          <p>Ce client est intéressé par une couverture de patio. L'étude porte sur {patios}.</p>
          <p><strong>Couverture repliable</strong>, avec la mise en place : {repliable}<br>
          Mensualité indicative : {mensualite}</p>
          <p><strong>Couverture fixe</strong>, avec la mise en place : {fixe}</p>
          <p>L'étude envoyée au client est en pièce jointe.</p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""
    return texte, html


def envoyer_etude(db: Session, session: PortalSession) -> str:
    """Crée le prospect et l'opportunité, puis envoie l'étude à l'email du compte."""
    user = portal_repo.get_user(db, session.user_id, str(session.email))
    if user is None:
        raise EtudeError("session_mismatch", "Session invalide.")

    profil = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    prenom = (profil.first_name or "").strip() if profil else ""
    affichage = None
    try:
        affichage = lire_affichage_offres(1)
        montant = float(affichage["retractable_avec_mise_en_place"])
    except GoogleSheetsError as exc:
        logger.warning("Montant patio illisible, opportunité à 0 : %s", exc)
        montant = 0.0
    try:
        opportunite = creer_opportunite_patio(
            db,
            user_id=user.id,
            first_name=prenom,
            last_name=(profil.last_name or "").strip() if profil else "",
            email=user.email,
            phone=user.mobile_phone or user.fixe_phone,
            title=profil.title if profil else None,
            amount_ht=montant,
        )
    except SellsyError as exc:
        code = "no_company" if "aucune entreprise" in str(exc).casefold() else "sellsy"
        raise EtudeError(code, str(exc)) from exc
    try:
        ecrire_suivi_opportunite(opportunite["company_name"], opportunite["number"])
    except GoogleSheetsError as exc:
        raise EtudeError(
            "sheets",
            f"Opportunité {opportunite['number']} créée. Écriture du tableur impossible : {exc.message}",
        ) from exc
    if opportunite.get("message"):
        logger.warning("Opportunité patio %s : %s", opportunite["number"], opportunite["message"])
    texte, html = _corps_etude(
        prenom=prenom,
        societe=opportunite["company_name"],
        code=opportunite["number"],
        affichage=affichage,
    )
    try:
        piece = pdf_etude_patio()
    except GoogleSheetsError as exc:
        raise EtudeError(
            "sheets",
            f"Opportunité {opportunite['number']} créée. Pièce jointe impossible : {exc.message}",
        ) from exc
    nom_piece = f"Etude-ombrage-{opportunite['number']}.pdf"
    try:
        send_html_email(
            to_email=user.email,
            subject="Urbyn — Votre étude d'ombrage",
            html=html,
            text=texte,
            attachments=[(nom_piece, piece)],
        )
    except EmailDeliveryError as exc:
        logger.error("Étude patio non envoyée à %s : %s", user.email, exc)
        raise EtudeError("email", str(exc)) from exc
    try:
        nb_patios = nb_patios_retenus()
    except GoogleSheetsError:
        nb_patios = len(affichage.get("patios") or []) if affichage else 0
    interne_texte, interne_html = _corps_interne(
        prospect=opportunite["company_name"],
        opportunite=opportunite["name"],
        code=opportunite["number"],
        nb_patios=nb_patios,
        affichage=affichage,
    )
    try:
        send_html_email(
            to_email=EMAIL_INTERNE_ETUDE,
            subject=f"Urbyn - {opportunite['name']} - {opportunite['company_name']}",
            html=interne_html,
            text=interne_texte,
            attachments=[(nom_piece, piece)],
        )
    except EmailDeliveryError as exc:
        logger.error("Étude patio non transmise à %s : %s", EMAIL_INTERNE_ETUDE, exc)
        raise EtudeError("email", str(exc)) from exc
    return user.email
