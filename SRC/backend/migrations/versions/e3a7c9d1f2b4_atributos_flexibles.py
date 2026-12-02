"""atributos flexibles por rubro

Revision ID: e3a7c9d1f2b4
Revises: d2f6a8b1c4e7
Create Date: 2026-12-01 18:00:00

Los atributos fijos del rubro vidrios y aluminio (material, color, vidrio, comuna,
vendedor, tipo de cliente) pasan a una columna JSON `atributos`, que admite los campos
de cualquier rubro. Los datos existentes se copian sin pérdida.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e3a7c9d1f2b4"
down_revision: Union[str, Sequence[str], None] = "d2f6a8b1c4e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# columna antigua -> (clave nueva, etiqueta)
COLUMNAS = {
    "material": ("material", "Material"),
    "color": ("color", "Color"),
    "vidrio": ("vidrio", "Vidrio"),
    "comuna": ("comuna", "Comuna"),
    "vendedor": ("vendedor", "Vendedor"),
    "tipo_cliente": ("tipo_de_cliente", "Tipo de cliente"),
}
LARGOS = {"material": 50, "color": 50, "vidrio": 50, "comuna": 100, "vendedor": 100, "tipo_cliente": 50}


def upgrade() -> None:
    op.create_table(
        "campos_cotizacion",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("empresas.id"), nullable=False),
        sa.Column("clave", sa.String(length=40), nullable=False),
        sa.Column("etiqueta", sa.String(length=100), nullable=False),
        sa.UniqueConstraint("empresa_id", "clave", name="uq_campo_empresa_clave"),
    )
    op.create_index(op.f("ix_campos_cotizacion_empresa_id"), "campos_cotizacion", ["empresa_id"], unique=False)

    op.add_column(
        "cotizaciones",
        sa.Column("atributos", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    # "PARTICULAR" -> "Particular": los valores se muestran tal cual en filtros y gráficos.
    pares = ", ".join(
        f"'{clave}', {'initcap(tipo_cliente)' if columna == 'tipo_cliente' else columna}" for columna, (clave, _) in COLUMNAS.items()
    )
    op.execute(f"UPDATE cotizaciones SET atributos = jsonb_strip_nulls(jsonb_build_object({pares}))")
    for columna, (clave, etiqueta) in COLUMNAS.items():
        op.execute(
            f"INSERT INTO campos_cotizacion (empresa_id, clave, etiqueta) "
            f"SELECT DISTINCT empresa_id, '{clave}', '{etiqueta}' FROM cotizaciones WHERE {columna} IS NOT NULL "
            f"ON CONFLICT DO NOTHING"
        )
    op.create_index(
        "ix_cotizaciones_atributos", "cotizaciones", ["atributos"], unique=False,
        postgresql_using="gin", postgresql_ops={"atributos": "jsonb_path_ops"},
    )

    for columna in COLUMNAS:
        op.drop_index(op.f(f"ix_cotizaciones_{columna}"), table_name="cotizaciones")
        op.drop_column("cotizaciones", columna)


def downgrade() -> None:
    for columna, largo in LARGOS.items():
        op.add_column("cotizaciones", sa.Column(columna, sa.String(length=largo), nullable=True))
        op.create_index(op.f(f"ix_cotizaciones_{columna}"), "cotizaciones", [columna], unique=False)
    asignaciones = ", ".join(
        f"{columna} = left({'upper' if columna == 'tipo_cliente' else ''}(atributos->>'{clave}'), {LARGOS[columna]})"
        for columna, (clave, _) in COLUMNAS.items()
    )
    op.execute(f"UPDATE cotizaciones SET {asignaciones}")
    op.drop_index("ix_cotizaciones_atributos", table_name="cotizaciones")
    op.drop_column("cotizaciones", "atributos")
    op.drop_index(op.f("ix_campos_cotizacion_empresa_id"), table_name="campos_cotizacion")
    op.drop_table("campos_cotizacion")
