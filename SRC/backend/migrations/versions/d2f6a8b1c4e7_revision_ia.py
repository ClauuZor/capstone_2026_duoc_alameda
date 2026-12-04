"""revisión con IA de documentos con error y duplicados

Revision ID: d2f6a8b1c4e7
Revises: c5e8d1a2b3f4
Create Date: 2026-11-22 20:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2f6a8b1c4e7"
down_revision: Union[str, Sequence[str], None] = "c5e8d1a2b3f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documentos", sa.Column("revision_veredicto", sa.String(length=30), nullable=True))
    op.add_column("documentos", sa.Column("revision_detalle", sa.Text(), nullable=True))
    op.add_column("documentos", sa.Column("revision_fecha", sa.DateTime(timezone=True), nullable=True))
    op.add_column("documentos", sa.Column("revision_resuelta", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index(op.f("ix_documentos_revision_veredicto"), "documentos", ["revision_veredicto"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_documentos_revision_veredicto"), table_name="documentos")
    for columna in ("revision_resuelta", "revision_fecha", "revision_detalle", "revision_veredicto"):
        op.drop_column("documentos", columna)
