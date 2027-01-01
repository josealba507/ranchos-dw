"""HTML del correo del reporte de costos del ordeño (estilos en línea, para
que se vea igual en Gmail y en el teléfono)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from html import escape

from calculos import PANAMA, nombre_mes

# Paleta del correo (rediseño del 1-ene-2027, pedido del usuario: "darle un
# mejor look and feel al reporte"). Sale del mundo de la finca: el verde del
# potrero para la banda de arriba y el mínimo, el dorado de la leche entera
# para lo producido, y un verde gris muy claro de fondo. Mismos colores que
# las gráficas (graficas.py), para que correo e imágenes se lean como una
# sola pieza.
POTRERO = "#1f4d3a"   # verde oscuro: banda, títulos, línea del mínimo
LECHE = "#c98b12"     # dorado: leche producida
PASTO = "#e4ece6"     # verde gris claro: fondo de pistas y tablas
FONDO = "#eef2ef"     # fondo del correo
TINTA = "#14231c"
GRIS = "#5b6b63"
ROJO = "#b5402a"
VERDE = "#2f7d4f"
SERIF = "Georgia,'Times New Roman',serif"
SANS = "Arial,Helvetica,sans-serif"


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


def _fila(etiqueta: str, valor: str, color: str = TINTA, nota: str = "") -> str:
    extra = f'<br><span style="font-size:12px;color:{GRIS}">{nota}</span>' if nota else ""
    return (
        f'<tr><td style="padding:9px 0;border-bottom:1px solid {PASTO};color:{GRIS};font-size:14px">{escape(etiqueta)}{extra}</td>'
        f'<td style="padding:9px 0;border-bottom:1px solid {PASTO};text-align:right;font-size:15px;font-weight:700;color:{color};white-space:nowrap">{valor}</td></tr>'
    )


def _tabla(filas: list[str]) -> str:
    return f'<table role="presentation" style="width:100%;border-collapse:collapse;font-family:{SANS}">{"".join(filas)}</table>'


def _envoltura(finca: str, titulo: str, cuerpo: str, pie: str, banda: str = "") -> str:
    """Una hoja blanca sobre fondo verde gris. `banda` es la cabecera verde
    del cierre; los avisos solo llevan el título."""
    cabecera = banda or (
        f'<div style="padding:22px 24px 6px">'
        f'<p style="margin:0;font-family:{SANS};font-size:13px;color:{GRIS}">{escape(finca)}</p>'
        f'<h1 style="margin:4px 0 0;font-family:{SERIF};font-size:24px;line-height:1.2;font-weight:400;color:{TINTA}">{escape(titulo)}</h1></div>'
    )
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(titulo)}</title></head>
<body style="margin:0;padding:0;background:{FONDO};font-family:{SANS};color:{TINTA}">
<div style="max-width:600px;margin:0 auto;padding:16px 10px 28px">
<div style="background:#ffffff;border-radius:6px;overflow:hidden">
{cabecera}
<div style="padding:4px 24px 20px">{cuerpo}</div>
</div>
<p style="margin:14px 8px 0;font-family:{SANS};font-size:11px;line-height:1.5;color:{GRIS}">{pie}</p>
</div></body></html>"""


def _seccion(titulo: str, contenido: str) -> str:
    return (
        f'<h2 style="margin:26px 0 8px;font-family:{SERIF};font-size:19px;line-height:1.25;font-weight:400;color:{POTRERO}">{escape(titulo)}</h2>'
        + contenido
    )


def _barra(etiqueta: str, litros, escala: float, color: str) -> str:
    """Barra horizontal con tablas (se ve igual en Gmail, Outlook y el
    teléfono: nada de CSS moderno)."""
    v = float(litros or 0)
    ancho = max(2, min(100, round(v / escala * 100))) if escala else 2
    resto = 100 - ancho
    hueco = f'<td style="width:{resto}%;background:#2f6450;height:14px;font-size:0;line-height:0">&nbsp;</td>' if resto else ""
    return (
        f'<p style="margin:12px 0 4px;font-family:{SANS};font-size:13px;color:#dfe9e3">{escape(etiqueta)} '
        f'<span style="font-weight:700;color:#ffffff">{numero(litros)} L</span></p>'
        f'<table role="presentation" style="width:100%;border-collapse:collapse"><tr>'
        f'<td style="width:{ancho}%;background:{color};height:14px;font-size:0;line-height:0">&nbsp;</td>{hueco}</tr></table>'
    )


def _banda(finca: str, titulo: str, fila: dict) -> str:
    """Cabecera del cierre: el veredicto del mes en una frase y, debajo, la
    leche producida contra el mínimo como dos barras. Es la pieza que se lee
    primero en el teléfono."""
    cubre = fila.get("cubre_costos")
    producido, minimo = fila.get("litros_producidos_diario"), fila.get("litros_minimos_finca")
    if cubre is None:
        veredicto = "Resumen de costos del ordeño."
    else:
        veredicto = "La leche cubrió los costos del ordeño." if cubre else "La leche no alcanzó a cubrir los costos del ordeño."
    barras = ""
    if producido is not None and minimo is not None:
        p, m = float(producido), float(minimo)
        escala = max(p, m) * 1.08
        dif = p - m
        signo = "sobre" if dif >= 0 else "bajo"
        barras = (
            _barra("Leche producida por día", producido, escala, LECHE)
            + _barra("Mínimo para cubrir costos", minimo, escala, "#9fc2ae")
            + f'<p style="margin:12px 0 0;font-family:{SANS};font-size:14px;color:#ffffff">'
            f'{numero(abs(dif))} L por día {signo} el mínimo.</p>'
        )
    return (
        f'<div style="background:{POTRERO};padding:22px 24px 24px">'
        f'<p style="margin:0;font-family:{SANS};font-size:13px;color:#b9d1c3">{escape(finca)} · {escape(titulo)}</p>'
        f'<p style="margin:8px 0 0;font-family:{SERIF};font-size:26px;line-height:1.2;color:#ffffff">{escape(veredicto)}</p>'
        f'<p style="margin:6px 0 0;font-family:{SANS};font-size:13px;color:#b9d1c3">Del {fecha(fila.get("periodo_inicio"))} al {fecha(fila.get("periodo_fin"))}</p>'
        + barras
        + "</div>"
    )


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

    def celda(etiqueta, valor, tono, nota):
        return (
            f'<td style="width:50%;padding:12px 14px;background:{PASTO};vertical-align:top">'
            f'<p style="margin:0;font-family:{SANS};font-size:13px;color:{GRIS}">{etiqueta}</p>'
            f'<p style="margin:4px 0 0;font-family:{SERIF};font-size:22px;color:{tono}">{_moneda(valor)}</p>'
            f'<p style="margin:2px 0 0;font-family:{SANS};font-size:12px;color:{GRIS}">{nota}</p></td>'
        )

    espacio = '<td style="width:8px;font-size:0">&nbsp;</td>'
    return (
        f'<p style="margin:0 0 8px;font-family:{SANS};font-size:14px;font-weight:700;color:{TINTA}">Finanzas del mes</p>'
        '<table role="presentation" style="width:100%;border-collapse:separate;border-spacing:0 8px">'
        f'<tr>{celda("Saldo de inicio de mes", saldo, color(saldo), "Acumulado hasta el mes anterior")}{espacio}'
        f'{celda("Ingresos", ingresos, VERDE, "Transacciones de entrada")}</tr>'
        f'<tr>{celda("Egresos", egresos, ROJO, "Salidas e inversiones")}{espacio}'
        f'{celda("Balance a la fecha", balance, color(balance), "Saldo de inicio más los movimientos del mes")}</tr>'
        "</table>"
    )


def _origen_precio(origen: str | None) -> str:
    if not origen:
        return ""
    if origen == "Período":
        return "Liquidaciones pagadas en el período"
    return f"Liquidaciones de los {escape(origen.lower())}"


def _grafica(cid: str, titulo: str, descripcion: str) -> str:
    return (
        f'<p style="margin:18px 0 6px;font-family:{SANS};font-size:14px;font-weight:700;color:{TINTA}">{escape(titulo)}</p>'
        f'<img src="cid:{escape(cid)}" alt="{escape(descripcion)}" width="552" '
        'style="display:block;width:100%;max-width:552px;height:auto;border:0">'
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
    para el mes del reporte (ver finanzas_del_mes).

    Orden: la banda con el veredicto y las barras de leche contra el mínimo;
    luego Leche (gráficas y el criterio por vaca), Dinero (finanzas del mes y
    lo cobrado contra los costos), Calidad (microbiología) y los cortes de
    los lunes. Sin el desglose del costo por día ni la gráfica de dinero
    acumulado (el usuario los quitó el 1-ene-2027)."""
    por_cid = {g[0]: g for g in (graficas or [])}
    graf = lambda cid: _grafica(*por_cid[cid]) if cid in por_cid else ""  # noqa: E731

    faltan = ""
    if fila.get("entregas_completas") is False:
        faltan = (
            f'<div style="margin:18px 0 0;padding:12px 14px;background:#fbf1dc;border-radius:4px">'
            f'<p style="margin:0;font-family:{SANS};font-size:14px;line-height:1.45;color:#6b4a06">'
            f'Faltan entregas de leche en {fila.get("dias_sin_entrega")} día(s), desde el {fecha(fila.get("primer_dia_sin_entrega"))}. '
            "La leche por día puede estar por debajo de la real.</p></div>"
        )

    vacas_al_corte = fila.get("vacas_ordeno_al_corte")
    leche = _seccion(
        "Leche",
        graf("litros")
        + graf("por_vaca")
        + '<div style="height:10px"></div>'
        + _tabla([
            _fila("Mínimo para cubrir costos", f"{numero(fila.get('litros_minimos_finca'))} L por día"),
            _fila(
                "Mínimo por vaca",
                f"{numero(fila.get('litros_minimos_por_vaca_al_corte'), 2)} L",
                POTRERO,
                f"Con las {vacas_al_corte or '—'} vacas al corte. Es el criterio para sacar una vaca del ordeño.",
            ),
            _fila("Mínimo por vaca (promedio del período)", f"{numero(fila.get('litros_minimos_por_vaca'), 2)} L"),
            _fila("Meta por vaca (promedio del período)", f"{numero(fila.get('litros_meta_por_vaca'), 2)} L"),
            _fila("Vacas en ordeño", f"{numero(fila.get('vacas_ordeno_promedio'))} en promedio, {vacas_al_corte or '—'} al corte"),
            _fila("Precio neto del litro", f"{precio(fila.get('precio_promedio_litro'))}", nota=_origen_precio(fila.get("origen_precio"))),
        ]),
    )

    margen = fila.get("margen_periodo")
    dinero_seccion = _seccion(
        "Dinero",
        (finanzas_del_mes(finanzas) if finanzas else "")
        + f'<p style="margin:18px 0 0;font-family:{SANS};font-size:14px;font-weight:700;color:{TINTA}">Dinero del período</p>'
        + _tabla([
            _fila("Cobrado en liquidaciones", dinero(fila.get("ingreso_neto_periodo"))),
            _fila("Costos del período", dinero(fila.get("costo_acumulado"))),
            _fila("Margen", dinero(margen), VERDE if (margen or 0) >= 0 else ROJO),
        ]),
    )

    calidad = _seccion("Calidad", graf("microbiologia")) if "microbiologia" in por_cid else ""

    filas_semana = [
        f'<tr><td style="padding:8px 0;border-bottom:1px solid {PASTO};color:{GRIS}">{fecha(s["fecha_corte"])}</td>'
        f'<td style="padding:8px 0;border-bottom:1px solid {PASTO};text-align:right;color:{TINTA}">{numero(s.get("litros_producidos_diario"))} L</td>'
        f'<td style="padding:8px 0;border-bottom:1px solid {PASTO};text-align:right;color:{TINTA}">{numero(s.get("litros_minimos_finca"))} L</td></tr>'
        for s in sorted(semanales, key=lambda f: f["fecha_corte"])
    ]
    encabezado = "".join(
        f'<th style="padding:0 0 6px;text-align:{al};font-weight:400;font-size:12px;color:{GRIS}">{t}</th>'
        for t, al in (("Lunes", "left"), ("Producido por día", "right"), ("Mínimo por día", "right"))
    )
    semanas = (
        _seccion(
            "Cortes de los lunes",
            f'<table role="presentation" style="width:100%;border-collapse:collapse;font-family:{SANS};font-size:14px"><tr>{encabezado}</tr>'
            + "".join(filas_semana) + "</table>",
        )
        if filas_semana
        else ""
    )

    pie = escape(nota + " " if nota else "") + f"Datos de RanchOS-DW actualizados el {fecha(actualizado.astimezone(PANAMA).date())}."
    contenido = faltan + leche + dinero_seccion + calidad + semanas
    return _envoltura(finca, titulo, contenido, pie, banda=_banda(finca, titulo, fila))


def _aviso(texto: str) -> str:
    return f'<p style="margin:14px 0 0;font-family:{SANS};font-size:15px;line-height:1.55;color:{TINTA}">{texto}</p>'


def aviso_incompleto(*, finca: str, mes: date, fila: dict) -> str:
    texto = _aviso(
        f"El cierre de {escape(nombre_mes(mes))} no se envió porque faltan entregas de leche en "
        f'{fila.get("dias_sin_entrega")} día(s), desde el {fecha(fila.get("primer_dia_sin_entrega"))}.'
    ) + _aviso(
        "Cuando estén registradas, confirma el cierre desde RanchOS en Variables de Indicadores &gt; Reportes. "
        "El reporte usa los datos de la carga de la noche, así que una entrega registrada hoy cuenta desde mañana."
    )
    return _envoltura(finca, f"Cierre de {nombre_mes(mes)} pendiente", texto, "Aviso automático de RanchOS-DW.")


def aviso_datos_atrasados(*, finca: str, actualizado: datetime) -> str:
    texto = _aviso(
        f"La carga nocturna de RanchOS-DW no corrió: los datos son del "
        f"{fecha(actualizado.astimezone(PANAMA).date())}. El reporte de costos no se envió."
    )
    return _envoltura(finca, "Reporte de costos sin datos al día", texto, "Aviso automático de RanchOS-DW.")


def aviso_no_generado(*, finca: str, mes: date, motivo: str) -> str:
    texto = _aviso(escape(motivo))
    return _envoltura(finca, f"Reporte de {nombre_mes(mes)} no generado", texto, "Aviso de RanchOS-DW a un pedido desde la app.")
