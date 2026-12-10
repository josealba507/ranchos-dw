"""Adjunto en Excel: saldos por mes, categorías (mes a mes y por clase) y movimientos."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from calculos import MESES, FilaCategoria, Movimiento, ResumenMes

DINERO = '"$"#,##0.00;-"$"#,##0.00'
FECHA = "dd/mm/yyyy"
ENCABEZADO = PatternFill("solid", fgColor="2F7D3A")


def _hoja(libro: Workbook, titulo: str, columnas: list[tuple[str, int]], filas: list[list]):
    hoja = libro.create_sheet(titulo)
    hoja.append([nombre for nombre, _ in columnas])
    for indice, (_, ancho) in enumerate(columnas, start=1):
        celda = hoja.cell(1, indice)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = ENCABEZADO
        celda.alignment = Alignment(vertical="center")
        hoja.column_dimensions[get_column_letter(indice)].width = ancho
    for fila in filas:
        hoja.append(fila)
        for celda in hoja[hoja.max_row]:
            if isinstance(celda.value, str):
                # Texto escrito por usuarios: uno que empiece con "=" no debe
                # ejecutarse como fórmula al abrir el archivo.
                celda.data_type = "s"
            elif isinstance(celda.value, date):
                celda.number_format = FECHA
            elif isinstance(celda.value, (Decimal, float)):
                celda.number_format = DINERO
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = hoja.dimensions
    return hoja


def _fila(m: Movimiento) -> list:
    return [
        m.fecha,
        m.tipo,
        m.categoria,
        m.clase,
        m.proveedor,
        m.detalle,
        m.monto,
        m.con_signo,
    ]


COLUMNAS_MOVIMIENTO = [
    ("Fecha", 12),
    ("Tipo", 11),
    ("Categoría", 26),
    ("Clase", 30),
    ("Proveedor", 24),
    ("Detalle", 48),
    ("Monto", 14),
    ("Con signo", 14),
]


def escribir(
    destino: Path,
    *,
    actual: ResumenMes,
    anterior: ResumenMes,
    meses: list[ResumenMes],
    categorias: list[FilaCategoria],
    clases: list[FilaCategoria],
    movimientos: list[Movimiento],
) -> None:
    libro = Workbook()
    libro.remove(libro.active)
    mes_actual = f"{MESES[actual.mes - 1].capitalize()} a la fecha"
    mes_pasado = f"{MESES[anterior.mes - 1].capitalize()} total"
    promedio = f"Promedio {actual.anio}"

    _hoja(
        libro,
        "Saldos por mes",
        [
            ("Mes", 18),
            ("Saldo inicial", 16),
            ("Ingresos", 16),
            ("Gastos", 16),
            ("Inversiones", 16),
            ("Resultado", 16),
            ("Balance", 16),
        ],
        [
            [
                m.nombre.capitalize(),
                m.saldo_inicio,
                m.ingresos,
                m.gasto,
                m.inversion,
                m.neto,
                m.balance,
            ]
            for m in meses
        ],
    )

    _hoja(
        libro,
        "Categorías por mes",
        [
            ("Tipo", 11),
            ("Categoría", 26),
            *((MESES[m.mes - 1].capitalize(), 14) for m in meses),
            (promedio, 18),
        ],
        [[f.tipo, f.categoria, *f.por_mes, f.promedio] for f in categorias],
    )

    _hoja(
        libro,
        "Por clase",
        [
            ("Tipo", 11),
            ("Categoría", 26),
            ("Clase", 30),
            (mes_actual, 22),
            (mes_pasado, 20),
            (promedio, 18),
        ],
        [
            [f.tipo, f.categoria, f.clase, f.actual, f.mes_pasado, f.promedio]
            for f in clases
        ],
    )

    _hoja(libro, "Movimientos", COLUMNAS_MOVIMIENTO, [_fila(m) for m in movimientos])
    libro.save(destino)
