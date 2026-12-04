"""Atributos flexibles de las cotizaciones: se adaptan solos al rubro de cada empresa.

Cada cotización guarda sus características como pares campo → valor (columna JSON
`cotizaciones.atributos`), en vez de columnas fijas de un rubro. Los campos salen de:

- las reglas específicas que ya existen (material, color y vidrio en vidrios y aluminio);
- cualquier etiqueta "ETIQUETA: valor" del encabezado del PDF (`pares_etiquetados`);
- la IA de respaldo, que informa los campos que encuentra en el documento;
- el formulario de creación.

`perfil_campos` mira los datos de la empresa y decide qué campos sirven como filtro y
gráfico (aparecen seguido y tienen pocos valores distintos), así el resumen se arma solo
con lo que realmente usa cada empresa.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.campo_cotizacion import CampoCotizacion
from app.models.cotizacion import Cotizacion
from app.services.etiquetas import etiqueta_legible, normalizar, sin_tildes, valor_limpio

MAX_CAMPOS = 20


# --------------------------------------------------------------------------- guardado


@dataclass
class Canonizador:
    """Usa una sola escritura por valor dentro de cada campo ("Maipu" y "Maipú" -> "Maipú").

    Carga una vez los valores existentes de cada campo y recuerda los nuevos, así una
    sincronización de miles de PDF no consulta la base por cada atributo.
    """

    db: Session
    empresa_id: int
    _conocidos: dict[str, dict[str, str]] = field(default_factory=dict)

    def _cargar(self, clave: str) -> dict[str, str]:
        if clave not in self._conocidos:
            valor = Cotizacion.atributos[clave].astext
            filas = self.db.execute(
                select(valor, func.count())
                .where(Cotizacion.empresa_id == self.empresa_id, valor.is_not(None))
                .group_by(valor)
                .order_by(func.count().desc())
            ).all()
            mapa: dict[str, str] = {}
            for v, _ in filas:
                mapa.setdefault(clave_texto(v), v)
            self._conocidos[clave] = mapa
        return self._conocidos[clave]

    def valor(self, clave: str, valor: str) -> str:
        mapa = self._cargar(clave)
        k = clave_texto(valor)
        actual = mapa.get(k)
        # Entre dos escrituras de lo mismo gana la que tiene tildes.
        if actual is None or con_tildes(valor) > con_tildes(actual):
            mapa[k] = valor
            return valor
        return actual


def clave_texto(texto: str) -> str:
    """Para comparar sin tildes, mayúsculas ni puntos: "Ramírez H." == "ramirez h"."""
    return re.sub(r"[^a-z0-9ñ]+", " ", sin_tildes(texto).lower()).strip()


def con_tildes(texto: str) -> int:
    return sum(1 for c in texto if ord(c) > 127)


def preparar(
    db: Session, empresa_id: int, atributos: dict[str, str], canonizador: Canonizador | None = None
) -> dict[str, str]:
    """Convierte {etiqueta: valor} en {clave: valor}, unifica escrituras y registra las etiquetas nuevas."""
    canonizador = canonizador or Canonizador(db, empresa_id)
    resultado: dict[str, str] = {}
    etiquetas: dict[str, str] = {}
    for etiqueta, valor in atributos.items():
        normal = normalizar(etiqueta)
        limpio = valor_limpio(valor)
        if normal is None or limpio is None:
            continue
        clave, legible = normal
        if clave in resultado:
            continue  # la primera fuente gana (reglas específicas antes que etiquetas genéricas)
        resultado[clave] = canonizador.valor(clave, limpio)
        etiquetas[clave] = legible
        if len(resultado) >= MAX_CAMPOS:
            break
    registrar_campos(db, empresa_id, etiquetas)
    return resultado


def etiquetas_empresa(db: Session, empresa_id: int) -> list[str]:
    """Nombres legibles de los atributos que ya usa la empresa (para que la IA los reutilice)."""
    return list(
        db.scalars(select(CampoCotizacion.etiqueta).where(CampoCotizacion.empresa_id == empresa_id).order_by(CampoCotizacion.id))
    )


def registrar_campos(db: Session, empresa_id: int, etiquetas: dict[str, str]) -> None:
    """Guarda la etiqueta legible de los campos nuevos de la empresa (sin pisar las existentes)."""
    if not etiquetas:
        return
    db.execute(
        insert(CampoCotizacion)
        .values([{"empresa_id": empresa_id, "clave": c, "etiqueta": e[:100]} for c, e in etiquetas.items()])
        .on_conflict_do_nothing(index_elements=["empresa_id", "clave"])
    )


# --------------------------------------------------------------------------- perfil de campos


@dataclass
class PerfilCampo:
    clave: str
    etiqueta: str
    cotizaciones: int
    """En cuántas cotizaciones aparece."""
    valores_distintos: int
    relevante: bool
    """Sirve como filtro y gráfico: aparece seguido y agrupa (pocos valores distintos)."""
    opciones: list[str]
    principal: float = 1.0
    """Proporción del valor más frecuente entre las cotizaciones que tienen el campo."""


def es_relevante(cotizaciones: int, distintos: int, total: int) -> bool:
    """Un campo es útil para filtrar y graficar si:
    - aparece en al menos el 5 % de las cotizaciones (mínimo 3), y
    - agrupa: entre 2 y 300 valores distintos y no más de 4 de cada 10 cotizaciones con un valor propio
      (así quedan fuera notas, direcciones o nombres de obra, que son casi únicos)."""
    if total == 0:
        return False
    return (
        cotizaciones >= max(3, 0.05 * total)
        and 2 <= distintos <= 300
        and distintos <= max(5, 0.4 * cotizaciones)
    )


def perfil_campos(db: Session, empresa_id: int, opciones_por_campo: int = 60) -> list[PerfilCampo]:
    total = db.scalar(select(func.count()).select_from(Cotizacion).where(Cotizacion.empresa_id == empresa_id)) or 0
    filas = db.execute(
        text(
            "SELECT e.key, count(*) AS n, count(DISTINCT e.value) AS d "
            "FROM cotizaciones c CROSS JOIN LATERAL jsonb_each_text(c.atributos) AS e "
            "WHERE c.empresa_id = :empresa GROUP BY e.key"
        ),
        {"empresa": empresa_id},
    ).all()
    etiquetas = dict(
        db.execute(select(CampoCotizacion.clave, CampoCotizacion.etiqueta).where(CampoCotizacion.empresa_id == empresa_id)).all()
    )

    perfiles = []
    for clave, n, d in filas:
        relevante = es_relevante(n, d, total)
        opciones: list[str] = []
        principal = 1.0
        if relevante:
            valor = Cotizacion.atributos[clave].astext
            conteos = db.execute(
                select(valor, func.count())
                .where(Cotizacion.empresa_id == empresa_id, valor.is_not(None))
                .group_by(valor)
                .order_by(func.count().desc(), valor)
                .limit(opciones_por_campo)
            ).all()
            opciones = [v for v, _ in conteos]
            principal = conteos[0][1] / n if conteos else 1.0
        perfiles.append(
            PerfilCampo(
                clave=clave,
                etiqueta=etiquetas.get(clave) or etiqueta_legible(clave.replace("_", " ")),
                cotizaciones=n,
                valores_distintos=d,
                relevante=relevante,
                opciones=opciones,
                principal=principal,
            )
        )
    perfiles.sort(key=orden_informativo)
    return perfiles


def orden_informativo(p: PerfilCampo) -> tuple:
    """Primero los campos que más dicen de lo que se cotiza: los relevantes, con pocos valores
    (hasta 30) y sin uno que domine (menos del 90 %): material o vidrio antes que el vendedor
    principal (97 % de las cotizaciones) o que las comunas (cientos de valores)."""
    domina = p.principal >= 0.9
    disperso = p.valores_distintos > 30
    return (not p.relevante, domina, disperso, -p.cotizaciones, p.etiqueta)

