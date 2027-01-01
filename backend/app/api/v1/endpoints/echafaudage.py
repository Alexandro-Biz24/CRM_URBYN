"""Chiffrage échafaudage depuis le classeur, puis devis Sellsy."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.models import UserProfile
from app.repositories import supplier_portal_repo as portal_repo
from app.schemas.supplier_portal import PortalSession
from app.services.echafaudage_offre import emettre_devis_echafaudage
from app.services.echafaudage_sheets import devis_public
from app.services.google_sheets import GoogleSheetsError
from app.services.sellsy_estimates import SellsyError

router = APIRouter()


class TraveeIn(BaseModel):
    largeur: float = Field(gt=0, le=20)
    hauteur: float = Field(ge=0, le=40)
    bas: float = Field(ge=0, le=40)
    sommet: float = Field(ge=0, le=40)


class SegmentIn(BaseModel):
    x1: float = 0
    y1: float = 0
    x2: float = 0
    y2: float = 0
    travees: list[TraveeIn] = Field(min_length=1, max_length=80)


class OptionsIn(BaseModel):
    toile: str = Field(pattern="^(pleine|microperforee)$")
    m1: bool = False
    demande_enseigne: bool = False
    graphisme: bool = False
    prise_en_charge_globale: bool = False
    depose: bool = True
    boisage: bool = False


class ChiffrageIn(BaseModel):
    toiles: list[list[SegmentIn]] = Field(min_length=1, max_length=12)
    options: OptionsIn
    titre: str = ""


class AdresseIn(BaseModel):
    company: str = ""
    street: str = Field(min_length=1, max_length=250)
    street2: str = ""
    postalCode: str = Field(min_length=2, max_length=20)
    city: str = Field(min_length=1, max_length=120)
    country: str = "France"
    specialInstructions: str = ""


class OffreIn(ChiffrageIn):
    session: PortalSession
    solution: str = Field(pattern="^(sans-cadre|cadre-deporte)$")
    description: str = ""
    adresse: AdresseIn


def _http_sheets(exc: GoogleSheetsError) -> HTTPException:
    code = status.HTTP_422_UNPROCESSABLE_ENTITY if exc.code == "geometrie" else status.HTTP_502_BAD_GATEWAY
    return HTTPException(status_code=code, detail={"code": exc.code, "message": exc.message})


@router.post("/chiffrage")
@router.post("/devis")
def chiffrer(body: ChiffrageIn) -> dict:
    """Écrit le classeur et renvoie les montants client. Aucun coût interne."""
    try:
        return devis_public(body.model_dump())
    except GoogleSheetsError as exc:
        raise _http_sheets(exc) from exc


@router.post("/offre")
def recevoir_offre(body: OffreIn, db: Session = Depends(get_db)) -> dict:
    """Crée le prospect, l'opportunité et le devis, puis envoie le PDF au compte."""
    user = portal_repo.get_user(db, body.session.user_id, str(body.session.email))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "session_mismatch", "message": "Session invalide."},
        )
    profil = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    try:
        resultat = emettre_devis_echafaudage(
            db,
            user_id=user.id,
            first_name=(profil.first_name or "").strip() if profil else "",
            last_name=(profil.last_name or "").strip() if profil else "",
            email=user.email,
            phone=user.mobile_phone or user.fixe_phone,
            title=profil.title if profil else None,
            demande=body.model_dump(),
            pose=body.solution,
            adresse=body.adresse.model_dump(),
            description=body.description,
        )
    except GoogleSheetsError as exc:
        raise _http_sheets(exc) from exc
    except SellsyError as exc:
        texte = str(exc)
        if "aucune entreprise" in texte.casefold():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "no_company", "message": texte},
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "sellsy", "message": texte},
        ) from exc

    if not resultat.get("email_sent"):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "email", "message": resultat.get("message") or "Le devis n'a pas pu être envoyé."},
        )
    opportunite = resultat.get("opportunity") or {}
    return {
        "email": user.email,
        "number": resultat.get("number") or "",
        "dossier": opportunite.get("number") or "",
    }
