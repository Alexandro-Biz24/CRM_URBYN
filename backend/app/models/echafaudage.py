from datetime import datetime

from sqlalchemy import JSON, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EchafaudageDemande(Base):
    """Demande de devis « habillage d'échafaudage » déposée sur le site."""

    __tablename__ = "echafaudage_demandes"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    prenom: Mapped[str] = mapped_column(String(80), nullable=False)
    nom: Mapped[str] = mapped_column(String(80), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    telephone: Mapped[str] = mapped_column(String(30), nullable=False)
    societe: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)

    chantier_adresse: Mapped[str] = mapped_column(String(200), nullable=False)
    chantier_complement: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    chantier_code_postal: Mapped[str] = mapped_column(String(12), nullable=False)
    chantier_ville: Mapped[str] = mapped_column(String(80), nullable=False)
    chantier_pays: Mapped[str] = mapped_column(String(60), default="France", nullable=False)

    # « sans-cadre » ou « cadre-deporte ».
    solution: Mapped[str] = mapped_column(String(20), nullable=False)
    options: Mapped[dict] = mapped_column(JSON, nullable=False)
    # Tracé et hauteurs saisis, puis devis public tel qu'il a été présenté.
    toiles: Mapped[list] = mapped_column(JSON, nullable=False)
    devis: Mapped[dict] = mapped_column(JSON, nullable=False)
