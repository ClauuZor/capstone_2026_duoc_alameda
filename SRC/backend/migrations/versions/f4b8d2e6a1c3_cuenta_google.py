"""cuenta de Google conectada por empresa

Revision ID: f4b8d2e6a1c3
Revises: e3a7c9d1f2b4
Create Date: 2026-12-01 22:00:00

Guarda el correo de la cuenta que autorizó Google Drive, para mostrarlo y para explicar
por qué una carpeta no es accesible.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f4b8d2e6a1c3"
down_revision: Union[str, Sequence[str], None] = "e3a7c9d1f2b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("integraciones_google_drive", sa.Column("cuenta_google", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("integraciones_google_drive", "cuenta_google")
