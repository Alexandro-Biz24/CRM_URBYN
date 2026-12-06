from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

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

    # Description libre du projet par le client.
    description_projet: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # Projet graphique décrit par le client (option Graphisme), vide sinon.
    description_graphique: Mapped[str] = mapped_column(Text, default="", nullable=False)

    fichiers: Mapped[list["EchafaudageFichier"]] = relationship(
        back_populates="demande", cascade="all, delete-orphan", order_by="EchafaudageFichier.id"
    )


class EchafaudageFichier(Base):
    """Pièce déposée par le client : plan d'échafaudage, photo du site, élément graphique, plan ou document d'appel d'offre."""

    __tablename__ = "echafaudage_fichiers"

    id: Mapped[int] = mapped_column(primary_key=True)
    demande_id: Mapped[int] = mapped_column(
        ForeignKey("echafaudage_demandes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # « documents » (plan, appel d'offre), « photo » ou « graphisme ».
    categorie: Mapped[str] = mapped_column(String(16), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)

    demande: Mapped[EchafaudageDemande] = relationship(back_populates="fichiers")
