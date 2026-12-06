from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class FacadeDemande(Base):
    """Demande de devis « habillage de façade » déposée sur le site (sans chiffrage)."""

    __tablename__ = "facade_demandes"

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

    # Toile, option M1, enseigne temporaire et graphisme.
    options: Mapped[dict] = mapped_column(JSON, nullable=False)
    # Façades décrites : type (rue ou mur), nom, largeur, hauteur, départ.
    facades: Mapped[list] = mapped_column(JSON, nullable=False)
    description_projet: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_graphique: Mapped[str] = mapped_column(Text, default="", nullable=False)

    fichiers: Mapped[list["FacadeFichier"]] = relationship(
        back_populates="demande", cascade="all, delete-orphan", order_by="FacadeFichier.id"
    )


class FacadeFichier(Base):
    """Pièce déposée par le client : plan, photo, document d'appel d'offre ou élément graphique."""

    __tablename__ = "facade_fichiers"

    id: Mapped[int] = mapped_column(primary_key=True)
    demande_id: Mapped[int] = mapped_column(
        ForeignKey("facade_demandes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # « documents », « photo » ou « graphisme ».
    categorie: Mapped[str] = mapped_column(String(16), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)

    demande: Mapped[FacadeDemande] = relationship(back_populates="fichiers")
