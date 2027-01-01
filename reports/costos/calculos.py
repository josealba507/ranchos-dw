"""Decisiones del reporte de costos del ordeño. Funciones puras, sin BigQuery
ni correo, para poder probarlas.

Tres modos (pedido del usuario del 1-ene-2027):
  - automatico: el día 5 de cada mes, el cierre del mes anterior. No sale si
    faltan entregas de leche del mes (candado `entregas_completas` de
    fct_indicador_costo_periodo) o si el usuario ya confirmó ese cierre a mano.
  - cierre: el usuario confirmó desde la app que el mes se puede cerrar. Sale
    aunque el candado diga que faltan entregas, porque él lo certificó.
  - demanda: reporte pedido en el momento para cualquier mes; si el mes
    todavía no cerró, muestra el avance del último corte de lunes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

PANAMA = ZoneInfo("America/Panama")
HORA_CARGA = time(22, 0)  # La carga nocturna del DW arranca a las 10 p. m.
MODOS = ("automatico", "cierre", "demanda")

MESES = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre "
    "noviembre diciembre"
).split()


def parse_mes(texto: str) -> date:
    """'2026-12' -> date(2026, 12, 1)."""
    coincide = re.fullmatch(r"(\d{4})-(\d{2})", texto.strip())
    if not coincide or not 1 <= int(coincide.group(2)) <= 12:
        raise ValueError(f"Mes inválido: {texto!r}. Usa AAAA-MM, por ejemplo 2026-12.")
    return date(int(coincide.group(1)), int(coincide.group(2)), 1)


def mes_anterior(hoy: date) -> date:
    primero = hoy.replace(day=1)
    return (primero - timedelta(days=1)).replace(day=1)


def nombre_mes(mes: date) -> str:
    return f"{MESES[mes.month - 1]} {mes.year}"


def carga_esperada(ahora: datetime) -> datetime:
    """La última carga nocturna que ya debió haber ocurrido."""
    local = ahora.astimezone(PANAMA)
    esperada = datetime.combine(local.date(), HORA_CARGA, PANAMA)
    return esperada if esperada <= local else esperada - timedelta(days=1)


def datos_al_dia(actualizado: datetime, ahora: datetime) -> bool:
    return actualizado >= carga_esperada(ahora)


@dataclass(frozen=True)
class Decision:
    accion: str  # 'enviar', 'aviso_incompleto', 'omitir', 'error'
    fila: dict | None = None
    titulo: str = ""
    motivo: str = ""


def decidir(
    *,
    modo: str,
    mes: date,
    mensual: dict | None,
    semanales: list[dict],
    ya_confirmado: bool,
) -> Decision:
    """Qué hacer con el reporte de `mes`.

    `mensual` es la fila 'Mensual' de rpt_metrica_costo_operativo (solo existe
    si el mes ya cerró) y `semanales` las de los lunes del mes.
    """
    if modo not in MODOS:
        return Decision("error", motivo=f"Modo desconocido: {modo}")
    nombre = nombre_mes(mes)

    if modo == "automatico":
        if ya_confirmado:
            return Decision("omitir", motivo=f"El cierre de {nombre} ya se confirmó y envió desde la app.")
        if mensual is None:
            return Decision("error", motivo=f"No hay corte mensual de {nombre} en el DW.")
        if not mensual.get("entregas_completas"):
            return Decision("aviso_incompleto", fila=mensual, motivo=f"Faltan entregas de leche de {nombre}.")
        return Decision("enviar", fila=mensual, titulo=f"Cierre de {nombre}")

    if modo == "cierre":
        if mensual is None:
            return Decision("error", motivo=f"{nombre.capitalize()} todavía no tiene corte mensual: el mes no ha terminado o el DW no lo ha cargado.")
        return Decision("enviar", fila=mensual, titulo=f"Cierre de {nombre}", motivo="Confirmado a mano desde la app.")

    # demanda
    if mensual is not None:
        return Decision("enviar", fila=mensual, titulo=f"Reporte de {nombre} (a demanda)")
    if semanales:
        ultimo = max(semanales, key=lambda f: f["fecha_corte"])
        return Decision("enviar", fila=ultimo, titulo=f"Avance de {nombre} al {ultimo['periodo_fin'].day} (a demanda)")
    return Decision("error", motivo=f"No hay cortes de {nombre} en el DW.")
