"""Demandes de devis « habillage d'échafaudage ».

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-12-05

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f5a6b7c8d9e0"
down_revision: Union[str, None] = "e4f5a6b7c8d9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "echafaudage_demandes",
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
        sa.Column("solution", sa.String(length=20), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("toiles", sa.JSON(), nullable=False),
        sa.Column("devis", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("echafaudage_demandes")
