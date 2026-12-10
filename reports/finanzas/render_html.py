"""Cuerpo del correo en HTML.

Estilos en línea y tablas: los clientes de correo (Gmail, Outlook) ignoran
hojas de estilo y no soportan flex/grid de forma confiable.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from html import escape

from calculos import MESES, PANAMA, FilaCategoria, ResumenMes

VERDE, AMBAR, CREMA, ROJO, GRIS = "#2f7d3a", "#f4a723", "#faf7f0", "#c0392b", "#6b7280"

TIPOS = {"Entrada": "Ingresos", "Salida": "Gastos", "Inversion": "Inversiones"}
def dinero(valor: Decimal) -> str:
    return f"{'-' if valor < 0 else ''}${abs(valor):,.2f}"


def fecha_corta(valor: date) -> str:
    return f"{valor.day} {MESES[valor.month - 1][:3]}"


def fecha_hora(valor: datetime) -> str:
    local = valor.astimezone(PANAMA)
    hora = local.strftime("%I:%M %p").lstrip("0").lower()
    return f"{fecha_corta(local.date())} {local.year}, {hora}"


def _celda(texto: str, *, derecha=False, negrita=False, color="#1f2937", fondo="") -> str:
    estilo = (
        f"padding:6px 8px;border-bottom:1px solid #e5e7eb;color:{color};"
        f"text-align:{'right' if derecha else 'left'};"
        + ("font-weight:bold;" if negrita else "")
        + (f"background:{fondo};" if fondo else "")
        + ("white-space:nowrap;" if derecha else "")
    )
    return f'<td style="{estilo}">{texto}</td>'


def _tabla(encabezados: list[str], filas: list[str], derecha_desde: int) -> str:
    cabecera = "".join(
        f'<th style="padding:6px 8px;border-bottom:2px solid {VERDE};color:{GRIS};'
        f'font-size:12px;text-align:{"right" if i >= derecha_desde else "left"};">{h}</th>'
        for i, h in enumerate(encabezados)
    )
    return (
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        f'style="border-collapse:collapse;font-size:13px;"><tr>{cabecera}</tr>'
        + "".join(f"<tr>{f}</tr>" for f in filas)
        + "</table>"
    )


def _titulo(texto: str) -> str:
    return f'<h2 style="margin:24px 0 8px;font-size:16px;color:{VERDE};">{texto}</h2>'


def _nota(texto: str) -> str:
    return f'<p style="margin:6px 0;font-size:12px;color:{GRIS};">{texto}</p>'


def _color(valor: Decimal) -> str:
    return ROJO if valor < 0 else VERDE


def _bloque_resumen(actual: ResumenMes) -> str:
    tarjeta = (
        f'<div style="background:{CREMA};border-left:5px solid {AMBAR};padding:14px 16px;">'
        f'<div style="font-size:12px;color:{GRIS};">Balance a la fecha</div>'
        f'<div style="font-size:28px;font-weight:bold;color:{_color(actual.balance)};">'
        f"{dinero(actual.balance)}</div></div>"
    )
    filas = []
    for etiqueta, valor, negrita in (
        ("Saldo al inicio del mes", actual.saldo_inicio, False),
        ("Ingresos", actual.ingresos, False),
        ("Gastos", actual.gasto, False),
        ("Inversiones", actual.inversion, False),
        ("Resultado del mes", actual.neto, True),
        ("Balance a la fecha", actual.balance, True),
    ):
        filas.append(
            _celda(etiqueta, negrita=negrita)
            + _celda(
                dinero(valor),
                derecha=True,
                negrita=negrita,
                color=_color(valor) if negrita else "#1f2937",
            )
        )
    return (
        tarjeta
        + _titulo("Flujo de Dinero del Mes")
        + _tabla(["", f"{actual.nombre.capitalize()} a la fecha"], filas, 1)
    )


def _bloque_saldos(meses: list[ResumenMes]) -> str:
    filas = [
        _celda(MESES[m.mes - 1][:3].capitalize() + ("" if m.anio == meses[-1].anio else f" {m.anio}"))
        + _celda(dinero(m.saldo_inicio), derecha=True)
        + _celda(dinero(m.ingresos), derecha=True)
        + _celda(dinero(m.egresos), derecha=True)
        + _celda(dinero(m.balance), derecha=True, negrita=True, color=_color(m.balance))
        for m in meses
    ]
    return _titulo("Saldos por mes") + _tabla(
        ["Mes", "Saldo inicial", "Ingresos", "Egresos", "Balance"], filas, 1
    )


def _monto(valor: Decimal | None) -> str:
    return "—" if valor is None else dinero(valor)


def _bloque_categorias(
    filas: list[FilaCategoria],
    totales: list[FilaCategoria],
    actual: ResumenMes,
    anterior: ResumenMes,
    cerrados: list[ResumenMes],
) -> str:
    html = _titulo("Por categoría")
    if cerrados:
        rango = MESES[cerrados[0].mes - 1]
        if len(cerrados) > 1:
            rango += f" a {MESES[cerrados[-1].mes - 1]}"
        html += _nota(f"Promedio mensual de los meses cerrados de {actual.anio}: {rango}.")
    for tipo, nombre in TIPOS.items():
        del_tipo = [f for f in filas if f.tipo == tipo]
        if not del_tipo:
            continue
        total = next(f for f in totales if f.tipo == tipo)
        cuerpo = [
            _celda(escape(f.categoria or "Sin categoría"))
            + _celda(dinero(f.actual), derecha=True)
            + _celda(dinero(f.mes_pasado), derecha=True)
            + _celda(_monto(f.promedio), derecha=True, color=GRIS)
            for f in del_tipo
        ]
        cuerpo.append(
            _celda("Total", negrita=True, fondo=CREMA)
            + _celda(dinero(total.actual), derecha=True, negrita=True, fondo=CREMA)
            + _celda(dinero(total.mes_pasado), derecha=True, negrita=True, fondo=CREMA)
            + _celda(_monto(total.promedio), derecha=True, negrita=True, fondo=CREMA)
        )
        html += f'<p style="margin:12px 0 4px;font-weight:bold;font-size:13px;">{nombre}</p>'
        html += _tabla(
            [
                "Categoría",
                f"{MESES[actual.mes - 1].capitalize()} a la fecha",
                f"{MESES[anterior.mes - 1].capitalize()} total",
                f"Promedio {actual.anio}",
            ],
            cuerpo,
            1,
        )
    return html


def _pagina(titulo: str, subtitulo: str, contenido: str) -> str:
    return (
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(titulo)}</title></head>"
        '<body style="margin:0;padding:12px;background:#f3f4f6;'
        'font-family:Arial,Helvetica,sans-serif;color:#1f2937;">'
        '<div style="max-width:640px;margin:0 auto;background:#ffffff;">'
        f'<div style="background:{VERDE};color:#ffffff;padding:16px;">'
        f'<div style="font-size:18px;font-weight:bold;">{escape(titulo)}</div>'
        f'<div style="font-size:12px;opacity:.9;">{escape(subtitulo)}</div></div>'
        f'<div style="padding:16px;">{contenido}</div></div></body></html>'
    )


def cuerpo(
    *,
    finca: str,
    actualizado: datetime,
    corte: date,
    actual: ResumenMes,
    anterior: ResumenMes,
    meses: list[ResumenMes],
    categorias: list[FilaCategoria],
    totales: list[FilaCategoria],
) -> str:
    cerrados = [m for m in meses if (m.anio, m.mes) < (actual.anio, actual.mes) and m.anio == actual.anio]
    # En enero se muestra también diciembre, para no dejar una tabla de una fila.
    saldos = [anterior, *meses] if len(meses) == 1 else meses
    contenido = (
        _bloque_resumen(actual)
        + _bloque_categorias(categorias, totales, actual, anterior, cerrados)
        + _bloque_saldos(saldos)
        + _nota(
            f"El Excel adjunto tiene cada categoría mes a mes, el desglose por clase y "
            f"los movimientos de {anterior.nombre} y {actual.nombre}."
        )
    )
    return _pagina(
        f"Finanzas · {finca}",
        f"Corte al {fecha_corta(corte)} {corte.year} · datos actualizados el {fecha_hora(actualizado)}",
        contenido,
    )


def aviso_datos_atrasados(*, finca: str, actualizado: datetime) -> str:
    return _pagina(
        f"Finanzas · {finca}",
        "Aviso: el reporte de hoy no se generó",
        f'<p>El Data Warehouse no se actualizó anoche: su última carga fue el '
        f"<b>{fecha_hora(actualizado)}</b>.</p>"
        "<p>No se envían cifras para que no se tomen como actuales. Hay que revisar "
        "el job <code>dw-dbt-build</code>.</p>",
    )
