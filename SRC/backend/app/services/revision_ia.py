"""Revisión con IA de los documentos con error y de los duplicados.

- Con error: la IA vuelve a leer el PDF. Si lo logra, la cotización se guarda ("recuperada");
  si no, queda "sin_datos" con el motivo.
- Duplicados: se compara el PDF con el que ya estaba registrado con ese número.
    · mismo_archivo        contenido idéntico (hash), sin usar IA.
    · misma_cotizacion     la IA confirma que es la misma cotización.
    · version_modificada   mismo cliente y proyecto con cambios → se puede usar esta versión.
    · cotizacion_distinta  otra cotización con el número repetido → se puede registrar aparte.

La revisión corre en segundo plano (varias descargas y consultas a la vez) y solo propone:
las acciones que cambian cotizaciones las confirma una persona (aplicar_accion).
"""
from __future__ import annotations

import logging
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import SessionLocal
from app.models.cliente import Cliente
from app.models.cotizacion import Cotizacion
from app.models.documento import Documento, EstadoDocumento
from app.models.empresa import Empresa
from app.services import drive
from app.services.extraccion import ExtraccionError
from app.services.extraccion_ia import comparar_con_ia, numero_desde_archivo
from app.services.ingesta import (
    Analisis,
    IngestaNoDisponible,
    _asignar_datos,
    _completar_contacto,
    _obtener_o_crear_cliente,
    _preparar,
    analizar_pdf,
    guardar_analisis,
)

log = logging.getLogger(__name__)

HILOS = 4

VEREDICTOS = {
    "recuperada": "Recuperada con IA",
    "sin_datos": "Sin datos suficientes",
    "mismo_archivo": "Mismo archivo",
    "misma_cotizacion": "Misma cotización",
    "version_modificada": "Versión modificada",
    "cotizacion_distinta": "Cotización distinta",
    "fallo": "No se pudo revisar",
}


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def es_duplicado_por_contenido(documento: Documento) -> bool:
    return (documento.error or "").startswith("Mismo contenido")


def documento_original(db: Session, documento: Documento) -> Documento | None:
    """El documento procesado de la cotización con la que se marcó el duplicado."""
    if documento.cotizacion_id is None:
        return None
    return db.scalar(
        select(Documento).where(
            Documento.cotizacion_id == documento.cotizacion_id,
            Documento.estado == EstadoDocumento.PROCESADO,
            Documento.id != documento.id,
        )
    )


# --------------------------------------------------------------------------- tareas (sin base de datos)


@dataclass
class Tarea:
    documento_id: int
    estado: str
    nombre: str
    drive_id: str
    drive_id_original: str | None = None
    por_contenido: bool = False


@dataclass
class Resultado:
    documento_id: int
    veredicto: str
    detalle: str
    analisis: Analisis | None = None
    nombre: str = ""
    drive_id: str = ""


def _ejecutar(tarea: Tarea, servicio_de_hilo, rut_empresa: str | None) -> Resultado:
    base = dict(documento_id=tarea.documento_id, nombre=tarea.nombre, drive_id=tarea.drive_id)
    try:
        if tarea.estado == EstadoDocumento.ERROR:
            analisis = analizar_pdf(drive.descargar(servicio_de_hilo(), tarea.drive_id), rut_empresa, tarea.nombre)
            if analisis.datos:
                d = analisis.datos
                return Resultado(**base, veredicto="recuperada", detalle=f"Leída con {d.metodo}: N° {d.numero}, {d.cliente_nombre}.", analisis=analisis)
            return Resultado(**base, veredicto="sin_datos", detalle=analisis.error or "No se pudo extraer")

        if tarea.por_contenido:
            return Resultado(**base, veredicto="mismo_archivo", detalle="El archivo es idéntico al ya registrado.")
        if not tarea.drive_id_original:
            return Resultado(**base, veredicto="fallo", detalle="No se encontró el documento original para comparar.")
        servicio = servicio_de_hilo()
        comparacion = comparar_con_ia(drive.descargar(servicio, tarea.drive_id_original), drive.descargar(servicio, tarea.drive_id))
        detalle = comparacion.explicacion.strip()
        if comparacion.diferencias:
            detalle += " Diferencias: " + "; ".join(x.strip() for x in comparacion.diferencias[:6])
        return Resultado(**base, veredicto=comparacion.veredicto, detalle=detalle[:2000])
    except ExtraccionError as e:
        return Resultado(**base, veredicto="fallo", detalle=str(e))
    except Exception:
        log.exception("Falló la revisión del documento %s", tarea.documento_id)
        return Resultado(**base, veredicto="fallo", detalle="Error inesperado al revisar")


def _guardar_resultado(db: Session, empresa_id: int, r: Resultado) -> None:
    if r.analisis is not None:
        # Recuperada: se guarda la cotización como en la ingesta normal.
        estado = guardar_analisis(db, empresa_id, google_drive_id=r.drive_id, nombre_archivo=r.nombre, analisis=r.analisis)
        if estado == EstadoDocumento.DUPLICADO:
            # Se leyó, pero su número ya existe: queda como duplicado pendiente de revisar.
            documento = db.get(Documento, r.documento_id)
            documento.revision_veredicto = documento.revision_detalle = None
            documento.revision_resuelta = False
            db.commit()
            return
        if estado != EstadoDocumento.PROCESADO:
            r.veredicto = "sin_datos"
    documento = db.get(Documento, r.documento_id)
    if documento is None:
        return
    documento.revision_veredicto = r.veredicto
    documento.revision_detalle = r.detalle
    documento.revision_fecha = _ahora()
    # Lo que no requiere decisión queda resuelto; versión modificada y cotización distinta esperan una acción.
    documento.revision_resuelta = r.veredicto in ("recuperada", "mismo_archivo", "misma_cotizacion")
    db.commit()


def _tareas(db: Session, empresa_id: int, tipo: str, solo_pendientes: bool, ids: list[int] | None = None) -> list[Tarea]:
    estados = {"errores": [EstadoDocumento.ERROR], "duplicados": [EstadoDocumento.DUPLICADO]}.get(
        tipo, [EstadoDocumento.ERROR, EstadoDocumento.DUPLICADO]
    )
    stmt = select(Documento).where(Documento.empresa_id == empresa_id, Documento.estado.in_(estados))
    if ids is not None:
        stmt = stmt.where(Documento.id.in_(ids))
    elif solo_pendientes:
        stmt = stmt.where(Documento.revision_veredicto.is_(None) | (Documento.revision_veredicto == "fallo"))
    tareas = []
    for d in db.scalars(stmt.order_by(Documento.id)):
        original = documento_original(db, d) if d.estado == EstadoDocumento.DUPLICADO else None
        tareas.append(
            Tarea(
                documento_id=d.id,
                estado=d.estado,
                nombre=d.nombre_archivo,
                drive_id=d.google_drive_id,
                drive_id_original=original.google_drive_id if original else None,
                por_contenido=es_duplicado_por_contenido(d),
            )
        )
    return tareas


# --------------------------------------------------------------------------- trabajo en segundo plano


@dataclass
class ProgresoRevision:
    empresa_id: int
    estado: str = "en_curso"  # en_curso | terminado | cancelado | fallido
    total: int = 0
    revisados: int = 0
    por_veredicto: dict[str, int] = field(default_factory=dict)
    mensaje: str | None = None
    inicio: datetime = field(default_factory=_ahora)
    fin: datetime | None = None
    cancelar: threading.Event = field(default_factory=threading.Event, repr=False)


_trabajos: dict[int, ProgresoRevision] = {}
_trabajos_lock = threading.Lock()


def progreso_de(empresa_id: int) -> ProgresoRevision | None:
    return _trabajos.get(empresa_id)


def revisar(db: Session, empresa: Empresa, tareas: list[Tarea], progreso: ProgresoRevision) -> None:
    refresh_token, _ = _preparar(db, empresa)
    local = threading.local()

    def servicio_de_hilo():
        if not hasattr(local, "servicio"):
            local.servicio = drive.servicio_drive(refresh_token)
        return local.servicio

    conteo: Counter[str] = Counter()
    progreso.total = len(tareas)
    empresa_id, rut = empresa.id, empresa.rut
    with ThreadPoolExecutor(max_workers=HILOS, thread_name_prefix="revision") as pool:
        futuros = [pool.submit(_ejecutar, t, servicio_de_hilo, rut) for t in tareas]
        for futuro in as_completed(futuros):
            if progreso.cancelar.is_set():
                # Deja de iniciar revisiones nuevas; las que ya estaban en curso se guardan.
                for f in futuros:
                    f.cancel()
            if futuro.cancelled():
                continue
            r = futuro.result()
            _guardar_resultado(db, empresa_id, r)
            conteo[r.veredicto] += 1
            progreso.revisados += 1
            progreso.por_veredicto = dict(conteo)


def iniciar_revision(empresa_id: int, *, tipo: str = "todos", solo_pendientes: bool = True) -> ProgresoRevision:
    if not settings.ia_disponible:
        raise IngestaNoDisponible("La revisión con IA no está configurada (falta ANTHROPIC_API_KEY)")
    with _trabajos_lock:
        actual = _trabajos.get(empresa_id)
        if actual and actual.estado == "en_curso":
            raise IngestaNoDisponible("Ya hay una revisión en curso")
        with SessionLocal() as db:
            empresa = db.get(Empresa, empresa_id)
            _preparar(db, empresa)
            tareas = _tareas(db, empresa_id, tipo, solo_pendientes)
        progreso = ProgresoRevision(empresa_id=empresa_id, total=len(tareas))
        _trabajos[empresa_id] = progreso

    def ejecutar():
        with SessionLocal() as db:
            try:
                revisar(db, db.get(Empresa, empresa_id), tareas, progreso)
                progreso.estado = "cancelado" if progreso.cancelar.is_set() else "terminado"
            except IngestaNoDisponible as e:
                progreso.estado, progreso.mensaje = "fallido", str(e)
            except Exception:
                db.rollback()
                log.exception("Falló la revisión con IA de la empresa %s", empresa_id)
                progreso.estado, progreso.mensaje = "fallido", "No se pudo completar la revisión. Inténtalo de nuevo."
            finally:
                progreso.fin = _ahora()

    threading.Thread(target=ejecutar, name=f"revision-{empresa_id}", daemon=True).start()
    return progreso


def revisar_uno(db: Session, empresa: Empresa, documento_id: int) -> Documento:
    """Revisa un solo documento (bloqueante)."""
    if not settings.ia_disponible:
        raise IngestaNoDisponible("La revisión con IA no está configurada (falta ANTHROPIC_API_KEY)")
    tareas = _tareas(db, empresa.id, "todos", solo_pendientes=False, ids=[documento_id])
    if not tareas:
        raise LookupError("El documento no existe o no tiene error ni está duplicado")
    revisar(db, empresa, tareas, ProgresoRevision(empresa_id=empresa.id))
    return db.get(Documento, documento_id)


def cancelar_revision(empresa_id: int) -> ProgresoRevision | None:
    progreso = _trabajos.get(empresa_id)
    if progreso and progreso.estado == "en_curso":
        progreso.cancelar.set()
    return progreso


# --------------------------------------------------------------------------- acciones de una persona


def _numero_libre(db: Session, empresa_id: int, preferido: str | None, base: str) -> str:
    """Número para registrar aparte: el del nombre del archivo si está libre; si no, base-B, base-C…"""
    def libre(n: str) -> bool:
        return db.scalar(select(func.count()).where(Cotizacion.empresa_id == empresa_id, Cotizacion.numero == n)) == 0

    if preferido and libre(preferido):
        return preferido
    for sufijo in "BCDEFGHIJ":
        if libre(f"{base}-{sufijo}"):
            return f"{base}-{sufijo}"
    raise ValueError("No hay un número disponible")


def aplicar_accion(db: Session, empresa: Empresa, documento: Documento, accion: str) -> Documento:
    """Acciones que confirma una persona tras la revisión:
    - mantener: queda como duplicado (se descarta).
    - reemplazar: la cotización registrada pasa a tener los datos de esta versión.
    - separar: se registra como una cotización aparte, con un número propio.
    """
    if documento.estado != EstadoDocumento.DUPLICADO:
        raise ValueError("Solo se pueden resolver documentos duplicados")
    if accion == "mantener":
        documento.revision_resuelta = True
        db.commit()
        return documento

    refresh_token, _ = _preparar(db, empresa)
    contenido = drive.descargar(drive.servicio_drive(refresh_token), documento.google_drive_id)
    analisis = analizar_pdf(contenido, empresa.rut, documento.nombre_archivo)
    if analisis.datos is None:
        raise ValueError(f"No se pudieron leer los datos del PDF: {analisis.error}")
    datos = analisis.datos

    if accion == "reemplazar":
        cotizacion = db.get(Cotizacion, documento.cotizacion_id)
        anterior = documento_original(db, documento)
        _asignar_datos(cotizacion, datos)
        _completar_contacto(cotizacion.cliente, datos)
        documento.estado = EstadoDocumento.PROCESADO
        documento.error = None
        documento.metodo_extraccion = datos.metodo
        if anterior is not None:
            anterior.estado = EstadoDocumento.DUPLICADO
            anterior.error = f"Reemplazada por la versión «{documento.nombre_archivo}»"
            anterior.revision_veredicto, anterior.revision_resuelta = "version_modificada", True
    elif accion == "separar":
        numero = _numero_libre(db, empresa.id, numero_desde_archivo(documento.nombre_archivo), datos.numero)
        datos.numero = numero
        cliente: Cliente = _obtener_o_crear_cliente(db, empresa.id, datos)
        _completar_contacto(cliente, datos)
        cotizacion = Cotizacion(empresa_id=empresa.id, numero=numero, cliente_id=cliente.id, moneda="CLP")
        _asignar_datos(cotizacion, datos)
        db.add(cotizacion)
        db.flush()
        documento.cotizacion_id = cotizacion.id
        documento.estado = EstadoDocumento.PROCESADO
        documento.error = None
        documento.metodo_extraccion = datos.metodo
        documento.revision_detalle = (documento.revision_detalle or "") + f" Registrada aparte como N° {numero}."
    else:
        raise ValueError("Acción desconocida")

    documento.revision_resuelta = True
    documento.fecha_procesamiento = _ahora()
    db.commit()
    return documento
