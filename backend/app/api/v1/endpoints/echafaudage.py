from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.admin_deps import require_admin
from app.core.deps import get_db
from app.models.echafaudage import EchafaudageDemande, EchafaudageFichier
from app.schemas.echafaudage import Demande, DevisRequest
from app.services.echafaudage_chiffrage import ImplantationImpossible
from app.services.echafaudage_demandes import (
    MAX_FICHIER_BYTES,
    MAX_FICHIERS,
    FichierInvalide,
    FichierRecu,
    calculer,
    enregistrer_demande,
    notifier_demande,
)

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
async def creer_demande(
    payload: str = Form(...),
    fichiers: list[UploadFile] = File(default=[]),
    categories: list[str] = Form(default=[]),
    db: Session = Depends(get_db),
) -> dict:
    """Enregistre la demande et les pièces déposées.

    `payload` : JSON conforme à Demande. `categories[i]` (documents, photo ou
    graphisme) donne la catégorie de `fichiers[i]`.
    """
    try:
        demande = Demande.model_validate_json(payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "demande_invalide", "errors": exc.errors(include_input=False, include_context=False)},
        ) from exc

    if len(fichiers) != len(categories) or len(fichiers) > MAX_FICHIERS:
        raise HTTPException(
            status_code=422,
            detail={"code": "fichiers_invalides", "message": "Fichiers et catégories ne correspondent pas."},
        )

    recus: list[FichierRecu] = []
    for fichier, categorie in zip(fichiers, categories):
        # Lecture bornée : on ne charge jamais plus que la limite en mémoire.
        data = await fichier.read(MAX_FICHIER_BYTES + 1)
        recus.append(FichierRecu(categorie=categorie, nom=fichier.filename or "", data=data))

    try:
        ligne = enregistrer_demande(db, demande, recus)
    except FichierInvalide as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "fichier_invalide", "message": str(exc)},
        ) from exc
    except ImplantationImpossible as exc:
        raise _refus(exc) from exc
    notifier_demande(ligne)
    return {"id": ligne.id, "fichiers": len(ligne.fichiers)}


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
                "description_projet": ligne.description_projet,
                "description_graphique": ligne.description_graphique,
                "fichiers": [
                    {"id": f.id, "categorie": f.categorie, "filename": f.filename, "size": f.size}
                    for f in ligne.fichiers
                ],
            }
            for ligne in lignes
        ]
    }


@router.get("/demandes/fichiers/{fichier_id}", dependencies=[Depends(require_admin)])
def telecharger_fichier(fichier_id: int, db: Session = Depends(get_db)) -> Response:
    fichier = db.get(EchafaudageFichier, fichier_id)
    if fichier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fichier introuvable.")
    return Response(
        content=fichier.data,
        media_type=fichier.content_type,
        headers={
            # Pièces fournies par des tiers : jamais interprétées par le navigateur.
            "Content-Disposition": f'attachment; filename="{fichier.filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
