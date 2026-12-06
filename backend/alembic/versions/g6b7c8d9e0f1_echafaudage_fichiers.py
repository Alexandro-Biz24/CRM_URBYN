"""Pièces déposées avec une demande d'habillage d'échafaudage.

Revision ID: g6b7c8d9e0f1
Revises: f5a6b7c8d9e0
Create Date: 2026-12-06

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "g6b7c8d9e0f1"
down_revision: Union[str, None] = "f5a6b7c8d9e0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "echafaudage_demandes",
        sa.Column("description_projet", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "echafaudage_demandes",
        sa.Column("description_graphique", sa.Text(), nullable=False, server_default=""),
    )
    op.create_table(
        "echafaudage_fichiers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "demande_id",
            sa.Integer(),
            sa.ForeignKey("echafaudage_demandes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("categorie", sa.String(length=16), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
    )
    op.create_index("ix_echafaudage_fichiers_demande_id", "echafaudage_fichiers", ["demande_id"])


def downgrade() -> None:
    op.drop_index("ix_echafaudage_fichiers_demande_id", table_name="echafaudage_fichiers")
    op.drop_table("echafaudage_fichiers")
    op.drop_column("echafaudage_demandes", "description_graphique")
    op.drop_column("echafaudage_demandes", "description_projet")
