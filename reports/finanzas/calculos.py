"""Cálculos del reporte de finanzas. Funciones puras, sin BigQuery ni correo.

Las definiciones son las del Dashboard de la app (calculateKPIsSim): los montos
llegan siempre positivos, 'Entrada' suma y 'Salida'/'Inversion' restan; el
saldo inicial acumula toda la historia anterior al día 1 del mes.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

PANAMA = ZoneInfo("America/Panama")
HORA_CARGA = time(22, 0)  # La carga nocturna del DW arranca a las 10 p. m.
CERO = Decimal("0")

MESES = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre "
    "noviembre diciembre"
).split()


@dataclass(frozen=True)
class Movimiento:
    id_registro: str
    fecha: date
    tipo: str
    categoria: str
    clase: str
    proveedor: str
    detalle: str
    monto: Decimal

    @property
    def con_signo(self) -> Decimal:
        return self.monto if self.tipo == "Entrada" else -self.monto


@dataclass(frozen=True)
class ResumenMes:
    anio: int
    mes: int
    saldo_inicio: Decimal
    ingresos: Decimal
    gasto: Decimal
    inversion: Decimal

    @property
    def egresos(self) -> Decimal:
        return self.gasto + self.inversion

    @property
    def neto(self) -> Decimal:
        return self.ingresos - self.egresos

    @property
    def balance(self) -> Decimal:
        return self.saldo_inicio + self.neto

    @property
    def nombre(self) -> str:
        return f"{MESES[self.mes - 1]} {self.anio}"


@dataclass(frozen=True)
class FilaCategoria:
    tipo: str
    categoria: str | None
    clase: str | None
    actual: Decimal
    mes_pasado: Decimal
    promedio: Decimal | None  # de los meses cerrados del año; None en enero
    por_mes: tuple[Decimal, ...]  # alineado con meses_del_anio()


def mes_anterior(corte: date) -> date:
    """Primer día del mes anterior al de `corte`."""
    return (corte.replace(day=1) - timedelta(days=1)).replace(day=1)


def meses_del_anio(movimientos: list[Movimiento], corte: date) -> list[date]:
    """Meses del año en curso, desde el primero con movimientos hasta el actual."""
    actual = corte.replace(day=1)
    fechas = [m.fecha for m in movimientos if m.fecha.year == corte.year]
    mes = min([actual, *(f.replace(day=1) for f in fechas)])
    meses = []
    while mes <= actual:
        meses.append(mes)
        mes = (mes + timedelta(days=32)).replace(day=1)
    return meses


def en_mes(movimiento: Movimiento, inicio: date) -> bool:
    return (movimiento.fecha.year, movimiento.fecha.month) == (inicio.year, inicio.month)


def del_periodo(movimientos: list[Movimiento], corte: date) -> list[Movimiento]:
    """Mes actual y mes anterior, del más reciente al más antiguo."""
    meses = (corte.replace(day=1), mes_anterior(corte))
    return sorted(
        (m for m in movimientos if any(en_mes(m, i) for i in meses)),
        key=lambda m: (m.fecha, m.monto, m.id_registro),
        reverse=True,
    )


def resumen_mes(movimientos: list[Movimiento], inicio: date) -> ResumenMes:
    # El mes completo, incluidas fechas posteriores al día de corte: la app
    # también las suma (p. ej. un pago de leche fechado mañana).
    saldo = sum((m.con_signo for m in movimientos if m.fecha < inicio), CERO)
    por_tipo: dict[str, Decimal] = defaultdict(lambda: CERO)
    for m in movimientos:
        if en_mes(m, inicio):
            por_tipo[m.tipo] += m.monto
    desconocidos = set(por_tipo) - {"Entrada", "Salida", "Inversion"}
    if desconocidos:
        raise ValueError(f"tipo_transaccion no reconocido: {sorted(desconocidos)}")
    return ResumenMes(
        inicio.year,
        inicio.month,
        saldo,
        por_tipo["Entrada"],
        por_tipo["Salida"],
        por_tipo["Inversion"],
    )


def por_categoria(
    movimientos: list[Movimiento], corte: date, *, nivel: str = "categoria"
) -> list[FilaCategoria]:
    """Sumas por `nivel`: "tipo" (totales), "categoria" o "clase".

    El promedio divide entre todos los meses cerrados del año, también los que
    no tuvieron movimientos en esa categoría. El mes en curso no entra: a medio
    llenar bajaría el promedio.
    """
    meses = meses_del_anio(movimientos, corte)
    cerrados = meses[:-1]
    anterior = mes_anterior(corte)
    sumas: dict[tuple, dict[date, Decimal]] = defaultdict(lambda: defaultdict(lambda: CERO))
    for m in movimientos:
        mes = m.fecha.replace(day=1)
        if mes in meses or mes == anterior:
            clave = (
                m.tipo,
                None if nivel == "tipo" else m.categoria,
                m.clase if nivel == "clase" else None,
            )
            sumas[clave][mes] += m.monto
    filas = []
    for clave, por_fecha in sumas.items():
        promedio = None
        if cerrados:
            total = sum((por_fecha.get(i, CERO) for i in cerrados), CERO)
            promedio = (total / len(cerrados)).quantize(Decimal("0.01"), ROUND_HALF_UP)
        filas.append(
            FilaCategoria(
                *clave,
                por_fecha.get(meses[-1], CERO),
                por_fecha.get(anterior, CERO),
                promedio,
                tuple(por_fecha.get(i, CERO) for i in meses),
            )
        )
    orden = {"Entrada": 0, "Salida": 1, "Inversion": 2}
    return sorted(
        filas,
        key=lambda f: (
            orden.get(f.tipo, 9),
            -f.actual,
            -f.mes_pasado,
            f.categoria or "",
            f.clase or "",
        ),
    )


def carga_esperada(ahora: datetime) -> datetime:
    """La última carga nocturna que ya debió haber ocurrido."""
    local = ahora.astimezone(PANAMA)
    esperada = datetime.combine(local.date(), HORA_CARGA, PANAMA)
    return esperada if esperada <= local else esperada - timedelta(days=1)


def datos_al_dia(actualizado: datetime, ahora: datetime) -> bool:
    return actualizado >= carga_esperada(ahora)
