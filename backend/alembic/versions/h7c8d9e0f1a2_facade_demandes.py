"""Demandes de devis « habillage de façade » et leurs pièces.

Revision ID: h7c8d9e0f1a2
Revises: g6b7c8d9e0f1
Create Date: 2026-12-06

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "h7c8d9e0f1a2"
down_revision: Union[str, None] = "g6b7c8d9e0f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "facade_demandes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("prenom", sa.String(length=80), nullable=False),
        sa.Column("nom", sa.String(length=80), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("telephone", sa.String(length=30), nullable=False),
        sa.Column("societe", sa.String(length=120), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("chantier_adresse", sa.String(length=200), nullable=False),
        sa.Column("chantier_complement", sa.String(length=200), nullable=False),
        sa.Column("chantier_code_postal", sa.String(length=12), nullable=False),
        sa.Column("chantier_ville", sa.String(length=80), nullable=False),
        sa.Column("chantier_pays", sa.String(length=60), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("facades", sa.JSON(), nullable=False),
        sa.Column("description_projet", sa.Text(), nullable=False),
        sa.Column("description_graphique", sa.Text(), nullable=False),
    )
    op.create_table(
        "facade_fichiers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "demande_id",
            sa.Integer(),
            sa.ForeignKey("facade_demandes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("categorie", sa.String(length=16), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
    )
    op.create_index("ix_facade_fichiers_demande_id", "facade_fichiers", ["demande_id"])


def downgrade() -> None:
    op.drop_index("ix_facade_fichiers_demande_id", table_name="facade_fichiers")
    op.drop_table("facade_fichiers")
    op.drop_table("facade_demandes")
