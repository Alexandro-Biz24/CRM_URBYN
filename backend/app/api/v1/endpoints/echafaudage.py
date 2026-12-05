from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.admin_deps import require_admin
from app.core.deps import get_db
from app.models.echafaudage import EchafaudageDemande
from app.schemas.echafaudage import Demande, DevisRequest
from app.services.echafaudage_chiffrage import ImplantationImpossible
from app.services.echafaudage_demandes import calculer, enregistrer_demande, notifier_demande

router = APIRouter()


def _refus(exc: ImplantationImpossible) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "implantation_impossible", "message": str(exc)},
    )


@router.post("/devis")
def devis_echafaudage(body: DevisRequest) -> dict:
    """Chiffrage des deux solutions : fourchettes et prix de vente uniquement."""
    try:
        return calculer(body)
    except ImplantationImpossible as exc:
        raise _refus(exc) from exc


@router.post("/demandes", status_code=status.HTTP_201_CREATED)
def creer_demande(body: Demande, db: Session = Depends(get_db)) -> dict:
    try:
        ligne = enregistrer_demande(db, body)
    except ImplantationImpossible as exc:
        raise _refus(exc) from exc
    notifier_demande(ligne)
    return {"id": ligne.id}


@router.get("/demandes", dependencies=[Depends(require_admin)])
def lister_demandes(db: Session = Depends(get_db)) -> dict:
    lignes = db.query(EchafaudageDemande).order_by(EchafaudageDemande.id.desc()).limit(200).all()
    return {
        "demandes": [
            {
                "id": ligne.id,
                "created_at": ligne.created_at.isoformat(),
                "contact": {
                    "prenom": ligne.prenom,
                    "nom": ligne.nom,
                    "email": ligne.email,
                    "telephone": ligne.telephone,
                    "societe": ligne.societe,
                    "message": ligne.message,
                },
                "chantier": {
                    "adresse": ligne.chantier_adresse,
                    "complement": ligne.chantier_complement,
                    "code_postal": ligne.chantier_code_postal,
                    "ville": ligne.chantier_ville,
                    "pays": ligne.chantier_pays,
                },
                "solution": ligne.solution,
                "options": ligne.options,
                "toiles": ligne.toiles,
                "devis": ligne.devis,
            }
            for ligne in lignes
        ]
    }
