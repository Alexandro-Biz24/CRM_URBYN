"""Devis totem : prospect, opportunité, modèle Sellsy, envoi et lien de paiement."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.models import UserProfile
from app.repositories import supplier_portal_repo as portal_repo
from app.schemas.supplier_portal import PortalSession
from app.services.sellsy_estimates import SellsyError, emettre_devis_totem

router = APIRouter()


class TotemAdresseIn(BaseModel):
    company: str = ""
    street: str = Field(min_length=1, max_length=250)
    street2: str = ""
    postalCode: str = Field(min_length=2, max_length=20)
    city: str = Field(min_length=1, max_length=120)
    country: str = "France"
    specialInstructions: str = ""


class TotemDevisIn(BaseModel):
    session: PortalSession
    mode: str = Field(pattern="^(acquisition|location)$")
    produit: str = Field(min_length=1, max_length=250)
    quantite: int = Field(ge=1, le=500)
    mois: int | None = Field(default=None, ge=1, le=120)
    loyer_mensuel_ht: float | None = Field(default=None, ge=0)
    debut: str | None = None
    fin: str | None = None
    jours: int | None = Field(default=None, ge=1, le=400)
    description: str = ""
    prix_unitaire_ht: float = Field(ge=0, le=1_000_000)
    panneaux: bool = False
    panneaux_quantite: int = Field(default=0, ge=0, le=5000)
    panneaux_unitaire_ht: float = Field(default=0, ge=0)
    panneau_format: str = ""
    installation_ht: float = Field(default=0, ge=0)
    livraison_ht: float = Field(default=0, ge=0)
    conformite: bool = False
    lests_quantite: int = Field(default=0, ge=0, le=5000)
    assurance_ht: float = Field(default=0, ge=0)
    valeur_marchande_ht: float = Field(default=0, ge=0)
    adresse: TotemAdresseIn


@router.post("/devis")
def recevoir_devis_totem(body: TotemDevisIn, db: Session = Depends(get_db)) -> dict:
    """Envoie le devis à l'email du compte. Les montants viennent des choix faits à l'écran."""
    user = portal_repo.get_user(db, body.session.user_id, str(body.session.email))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "session_mismatch", "message": "Session invalide."},
        )
    if body.mode == "location" and (body.mois is None or body.loyer_mensuel_ht is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "periode_manquante",
                "message": "La période de location et le loyer mensuel sont nécessaires.",
            },
        )
    if body.mode == "location":
        try:
            debut = date.fromisoformat(body.debut or "")
            fin = date.fromisoformat(body.fin or "")
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "code": "periode_invalide",
                    "message": "Les dates de location sont invalides.",
                },
            ) from exc
        if debut < date.today() or fin < debut:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "code": "periode_invalide",
                    "message": "La livraison doit être aujourd'hui ou plus tard, et l'enlèvement ne peut pas précéder la livraison.",
                },
            )

    profil = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    try:
        resultat = emettre_devis_totem(
            db,
            user_id=user.id,
            first_name=(profil.first_name or "").strip() if profil else "",
            last_name=(profil.last_name or "").strip() if profil else "",
            email=user.email,
            phone=user.mobile_phone or user.fixe_phone,
            title=profil.title if profil else None,
            mode=body.mode,
            produit=body.produit,
            quantite=body.quantite,
            mois=body.mois,
            loyer_mensuel_ht=body.loyer_mensuel_ht,
            debut=body.debut,
            fin=body.fin,
            description=body.description,
            prix_unitaire_ht=body.prix_unitaire_ht,
            jours=body.jours,
            panneaux=body.panneaux,
            panneaux_quantite=body.panneaux_quantite,
            panneaux_unitaire_ht=body.panneaux_unitaire_ht,
            panneau_format=body.panneau_format,
            installation_ht=body.installation_ht,
            livraison_ht=body.livraison_ht,
            conformite=body.conformite,
            lests_quantite=body.lests_quantite,
            assurance_ht=body.assurance_ht,
            valeur_marchande_ht=body.valeur_marchande_ht,
            adresse=body.adresse.model_dump(),
        )
    except SellsyError as exc:
        texte = str(exc)
        if "aucune entreprise" in texte.casefold():
            http_code = status.HTTP_400_BAD_REQUEST
            code = "no_company"
        elif exc.status == 403 or "models.read" in texte:
            http_code = status.HTTP_403_FORBIDDEN
            code = "sellsy_scope"
        else:
            http_code = status.HTTP_502_BAD_GATEWAY
            code = "sellsy"
        raise HTTPException(status_code=http_code, detail={"code": code, "message": texte}) from exc

    if not resultat.get("email_sent"):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "email",
                "message": resultat.get("message") or "Le devis n'a pas pu être envoyé.",
            },
        )
    return {"email": user.email, "number": resultat.get("number") or ""}
