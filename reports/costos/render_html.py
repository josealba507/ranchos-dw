"""HTML del correo del reporte de costos del ordeño (estilos en línea, para
que se vea igual en Gmail y en el teléfono)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from html import escape

from calculos import PANAMA, nombre_mes

VERDE, ROJO, GRIS = "#2f7d3a", "#b42318", "#667085"


def dinero(v) -> str:
    if v is None:
        return "—"
    return f"${Decimal(str(v)):,.2f}"


def precio(v) -> str:
    """Precio del litro: con 4 decimales, porque $0.67 y $0.6713 cambian el mínimo."""
    if v is None:
        return "—"
    return f"${Decimal(str(v)):,.4f}"


def numero(v, decimales: int = 1) -> str:
    if v is None:
        return "—"
    return f"{Decimal(str(v)):,.{decimales}f}"


def fecha(d: date | None) -> str:
    if d is None:
        return "—"
    return f"{d.day} {nombre_mes(d).split()[0][:3]} {d.year}"


def _fila(etiqueta: str, valor: str, color: str = "#101828") -> str:
    return (
        f'<tr><td style="padding:6px 0;color:{GRIS}">{escape(etiqueta)}</td>'
        f'<td style="padding:6px 0;text-align:right;font-weight:600;color:{color}">{valor}</td></tr>'
    )


def _tabla(filas: list[str]) -> str:
    return f'<table style="width:100%;border-collapse:collapse;font-size:14px">{"".join(filas)}</table>'


def _envoltura(finca: str, titulo: str, cuerpo: str, pie: str) -> str:
    return f"""<!doctype html><html><body style="margin:0;background:#f6f4ef;font-family:Arial,Helvetica,sans-serif">
<div style="max-width:560px;margin:0 auto;padding:20px">
<p style="margin:0;color:{GRIS};font-size:12px">{escape(finca)} · Costos del ordeño</p>
<h1 style="margin:4px 0 16px;font-size:20px;color:#101828">{escape(titulo)}</h1>
{cuerpo}
<p style="margin-top:20px;color:{GRIS};font-size:11px">{pie}</p>
</div></body></html>"""


def _tarjeta(contenido: str) -> str:
    return f'<div style="background:#fff;border:1px solid #eaecf0;border-radius:12px;padding:14px 16px;margin-bottom:12px">{contenido}</div>'


def _moneda(v) -> str:
    """Como la app: el signo antes del símbolo ("-$650.00")."""
    d = Decimal(str(v or 0))
    return f"{'-' if d < 0 else ''}${abs(d):,.2f}"


def finanzas_del_mes(f: dict) -> str:
    """La sección "Finanzas del mes" del tablero de RanchOS, con la misma
    cuenta: saldo de inicio = todo lo anterior al mes (entradas menos
    salidas e inversiones), egresos = salidas + inversiones del mes, y
    balance = saldo de inicio + ingresos - egresos."""
    saldo = Decimal(str(f.get("saldo_inicio") or 0))
    ingresos = Decimal(str(f.get("ingresos") or 0))
    egresos = Decimal(str(f.get("egresos") or 0))
    balance = saldo + ingresos - egresos
    color = lambda v: VERDE if v >= 0 else ROJO  # noqa: E731
    return _tarjeta(
        '<p style="margin:0 0 6px;font-weight:700;color:#101828">Finanzas del mes</p>'
        + _tabla([
            _fila("Saldo de inicio de mes", _moneda(saldo), color(saldo)),
            _fila("Ingresos", _moneda(ingresos), VERDE),
            _fila("Egresos", _moneda(egresos), ROJO),
            _fila("Balance a la fecha", _moneda(balance), color(balance)),
        ])
    )


def _grafica(cid: str, titulo: str, descripcion: str) -> str:
    return _tarjeta(
        f'<p style="margin:0 0 6px;font-weight:700;color:#101828">{escape(titulo)}</p>'
        f'<img src="cid:{escape(cid)}" alt="{escape(descripcion)}" width="528" '
        'style="display:block;width:100%;max-width:528px;height:auto;border:0">'
    )


def cuerpo(
    *,
    finca: str,
    titulo: str,
    fila: dict,
    semanales: list[dict],
    nota: str,
    actualizado: datetime,
    graficas: list[tuple[str, str, str]] | None = None,
    finanzas: dict | None = None,
) -> str:
    """graficas: (cid, título, descripción) de las imágenes incrustadas en el
    correo. finanzas: saldo_inicio, ingresos y egresos del módulo de Finanzas
    para el mes del reporte (ver finanzas_del_mes)."""
    cubre = fila.get("cubre_costos")
    estado = (
        f'<p style="margin:0 0 8px;font-size:15px;font-weight:700;color:{VERDE if cubre else ROJO}">'
        + ("La leche cubrió los costos del ordeño." if cubre else "La leche no alcanzó a cubrir los costos del ordeño.")
        + "</p>"
        if cubre is not None
        else ""
    )
    resumen = _tarjeta(
        estado
        + _tabla([
            _fila("Período", f"{fecha(fila['periodo_inicio'])} al {fecha(fila['periodo_fin'])}"),
            _fila("Leche producida por día", f"{numero(fila.get('litros_producidos_diario'))} L"),
            _fila("Mínimo para cubrir costos", f"{numero(fila.get('litros_minimos_finca'))} L por día"),
            _fila("Mínimo por vaca (promedio)", f"{numero(fila.get('litros_minimos_por_vaca'), 2)} L"),
            _fila("Mínimo por vaca (vacas al corte)", f"{numero(fila.get('litros_minimos_por_vaca_al_corte'), 2)} L"),
            _fila("Meta por vaca", f"{numero(fila.get('litros_meta_por_vaca'), 2)} L"),
            _fila("Vacas en ordeño", f"{numero(fila.get('vacas_ordeno_promedio'))} en promedio, {fila.get('vacas_ordeno_al_corte') or '—'} al corte"),
            _fila("Precio neto del litro", f"{precio(fila.get('precio_promedio_litro'))} ({escape(fila.get('origen_precio') or '—')})"),
        ])
    )
    margen = fila.get("margen_periodo")
    dinero_periodo = _tarjeta(
        '<p style="margin:0 0 6px;font-weight:700;color:#101828">Dinero del período</p>'
        + _tabla([
            _fila("Cobrado en liquidaciones", dinero(fila.get("ingreso_neto_periodo"))),
            _fila("Costos del período", dinero(fila.get("costo_acumulado"))),
            _fila("Margen", dinero(margen), VERDE if (margen or 0) >= 0 else ROJO),
        ])
    )
    filas_semana = [
        f'<tr><td style="padding:6px 0;color:{GRIS}">{fecha(s["fecha_corte"])}</td>'
        f'<td style="padding:6px 0;text-align:right">{numero(s.get("litros_producidos_diario"))} L</td>'
        f'<td style="padding:6px 0;text-align:right">{numero(s.get("litros_minimos_finca"))} L</td></tr>'
        for s in sorted(semanales, key=lambda f: f["fecha_corte"])
    ]
    semanas = (
        _tarjeta(
            '<p style="margin:0 0 6px;font-weight:700;color:#101828">Cortes de los lunes</p>'
            f'<table style="width:100%;border-collapse:collapse;font-size:13px"><tr><th style="text-align:left;color:{GRIS};font-weight:400">Lunes</th>'
            f'<th style="text-align:right;color:{GRIS};font-weight:400">Producido/día</th><th style="text-align:right;color:{GRIS};font-weight:400">Mínimo/día</th></tr>'
            + "".join(filas_semana)
            + "</table>"
        )
        if filas_semana
        else ""
    )
    faltan = ""
    if fila.get("entregas_completas") is False:
        faltan = _tarjeta(
            f'<p style="margin:0;color:{ROJO};font-size:13px">Faltan entregas de leche en {fila.get("dias_sin_entrega")} día(s), '
            f'desde el {fecha(fila.get("primer_dia_sin_entrega"))}. La leche por día puede estar por debajo de la real.</p>'
        )
    pie = escape(nota + " " if nota else "") + f"Datos de RanchOS-DW actualizados el {fecha(actualizado.astimezone(PANAMA).date())}."
    tarjeta_finanzas = finanzas_del_mes(finanzas) if finanzas else ""
    por_cid = {g[0]: g for g in (graficas or [])}
    graf = lambda cid: _grafica(*por_cid[cid]) if cid in por_cid else ""  # noqa: E731
    # Primero lo que cuenta el mes de un vistazo (gráficas de leche), luego
    # el dinero, la calidad y los cortes de los lunes. Sin el desglose del
    # costo por día ni la gráfica de dinero acumulado (el usuario los quitó
    # el 1-ene-2027).
    contenido = (
        faltan + resumen + graf("litros") + graf("por_vaca")
        + tarjeta_finanzas + dinero_periodo + graf("microbiologia") + semanas
    )
    return _envoltura(finca, titulo, contenido, pie)


def aviso_incompleto(*, finca: str, mes: date, fila: dict) -> str:
    texto = _tarjeta(
        f'<p style="margin:0 0 8px;font-size:14px;color:#101828">El cierre de {escape(nombre_mes(mes))} no se envió porque '
        f'faltan entregas de leche en {fila.get("dias_sin_entrega")} día(s), desde el {fecha(fila.get("primer_dia_sin_entrega"))}.</p>'
        '<p style="margin:0;font-size:14px;color:#101828">Cuando estén registradas, confirma el cierre desde RanchOS en '
        "Variables de Indicadores &gt; Reportes. El reporte usa los datos de la carga de la noche, así que una entrega "
        "registrada hoy cuenta desde mañana.</p>"
    )
    return _envoltura(finca, f"Cierre de {nombre_mes(mes)} pendiente", texto, "Aviso automático de RanchOS-DW.")


def aviso_datos_atrasados(*, finca: str, actualizado: datetime) -> str:
    texto = _tarjeta(
        f'<p style="margin:0;font-size:14px;color:#101828">La carga nocturna de RanchOS-DW no corrió: los datos son del '
        f"{fecha(actualizado.astimezone(PANAMA).date())}. El reporte de costos no se envió.</p>"
    )
    return _envoltura(finca, "Reporte de costos sin datos al día", texto, "Aviso automático de RanchOS-DW.")


def aviso_no_generado(*, finca: str, mes: date, motivo: str) -> str:
    texto = _tarjeta(f'<p style="margin:0;font-size:14px;color:#101828">{escape(motivo)}</p>')
    return _envoltura(finca, f"Reporte de {nombre_mes(mes)} no generado", texto, "Aviso de RanchOS-DW a un pedido desde la app.")
