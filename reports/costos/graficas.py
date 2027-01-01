"""Gráficas del reporte de costos del ordeño, como imágenes PNG para el
correo (Gmail no muestra SVG ni JavaScript, así que van como imágenes
incrustadas).

Pedido del usuario del 1-ene-2027: "una vista del flujo diario de los litros
entregados en una grafica y de los litros minimos requeridos, asi mismo con
el promedio por vaca y el flujo de dinero". Gráficas del período del
reporte, a partir de rpt_costo_diario (una fila por día) y de la fila del
corte (el mínimo de la finca y el precio del litro salen de ahí, para que
las gráficas cuadren con las cifras del correo):

  - litros: leche del día (cada entrega repartida entre los días que cubre)
    contra la línea de litros mínimos de la finca.
  - por_vaca: litros por vaca del día contra el mínimo por vaca del día
    (mínimo de la finca ÷ vacas en ordeño ese día; baja o sube cuando cambia
    el lote).
  - microbiologia: cada muestra de microbiología del período (UFC/mL) con
    el promedio (pedido del usuario del 1-ene-2027, que también quitó la
    gráfica de dinero acumulado).
  - ingresos y egresos: pasteles del mes por categoría del catálogo de
    Finanzas (la jerarquía mayor; las clases no se muestran), pedido del
    usuario del 1-ene-2027.

Los días sin entrega registrada quedan como hueco y sombreados, no en cero.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mticker  # noqa: E402

# Misma paleta que el correo (render_html.py): dorado de la leche para lo
# producido, verde del potrero para el mínimo.
LECHE, MINIMO, SOMBRA, TINTA, GRIS, REJILLA = "#c98b12", "#1f4d3a", "#dde6e0", "#14231c", "#5b6b63", "#e4ece6"
MESES_CORTOS = "ene feb mar abr may jun jul ago sep oct nov dic".split()


@dataclass(frozen=True)
class Grafica:
    cid: str
    titulo: str
    descripcion: str
    png: bytes


def _num(v) -> float | None:
    return None if v is None else float(v)


def _figura():
    fig, ax = plt.subplots(figsize=(6.6, 3.1), dpi=160)
    fig.patch.set_facecolor("white")
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(REJILLA)
    ax.tick_params(colors=GRIS, labelsize=8, length=0)
    ax.grid(axis="y", color=REJILLA, linewidth=0.9)
    ax.set_axisbelow(True)
    return fig, ax


def _eje_fechas(ax, dias: list[date]) -> None:
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, len(dias) // 8)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d"))
    ax.set_xlim(dias[0], dias[-1])
    mes = dias[-1]
    ax.set_xlabel(f"Día de {MESES_CORTOS[mes.month - 1]} {mes.year}", color=GRIS, fontsize=8)


def _sombrear_sin_entrega(ax, dias: list[date], litros: list[float | None]) -> bool:
    hubo = False
    for d, v in zip(dias, litros):
        if v is None:
            ax.axvspan(mdates.date2num(d) - 0.5, mdates.date2num(d) + 0.5, color=SOMBRA, zorder=0, linewidth=0)
            hubo = True
    return hubo


def _leyenda(ax, sin_entrega: bool) -> None:
    manijas, etiquetas = ax.get_legend_handles_labels()
    if sin_entrega:
        from matplotlib.patches import Patch

        manijas.append(Patch(color=SOMBRA))
        etiquetas.append("Sin entrega registrada")
    ax.legend(manijas, etiquetas, loc="lower left", fontsize=7.5, frameon=False, ncol=4, bbox_to_anchor=(0, 1.0))


def _png(fig) -> bytes:
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", facecolor="white")
    plt.close(fig)
    return buf.getvalue()


def _serie(v: list[float | None]) -> list[float]:
    return [float("nan") if x is None else x for x in v]


def grafica_litros(dias_filas: list[dict], minimo_finca: float | None) -> Grafica:
    dias = [f["fecha"] for f in dias_filas]
    litros = [_num(f.get("litros_dia")) for f in dias_filas]
    fig, ax = _figura()
    sin = _sombrear_sin_entrega(ax, dias, litros)
    ax.plot(dias, _serie(litros), color=LECHE, linewidth=2.2, marker="o", markersize=2.5, label="Litros entregados por día")
    if minimo_finca is not None:
        ax.axhline(minimo_finca, color=MINIMO, linewidth=2, label=f"Mínimo para cubrir costos ({minimo_finca:,.0f} L)")
    valores = [v for v in litros if v is not None] + ([minimo_finca] if minimo_finca else [])
    ax.set_ylim(0, max(valores or [1]) * 1.15)
    ax.set_ylabel("Litros", color=GRIS, fontsize=8)
    _eje_fechas(ax, dias)
    _leyenda(ax, sin)
    return Grafica("litros", "Leche por día y mínimo", "Litros entregados cada día contra los litros mínimos para cubrir los costos.", _png(fig))


def grafica_por_vaca(dias_filas: list[dict], minimo_finca: float | None) -> Grafica:
    dias = [f["fecha"] for f in dias_filas]
    por_vaca = [_num(f.get("litros_por_vaca")) for f in dias_filas]
    vacas = [_num(f.get("vacas_ordeno")) for f in dias_filas]
    minimo = [
        (minimo_finca / v) if (minimo_finca is not None and v) else None
        for v in vacas
    ]
    fig, ax = _figura()
    sin = _sombrear_sin_entrega(ax, dias, [_num(f.get("litros_dia")) for f in dias_filas])
    ax.plot(dias, _serie(por_vaca), color=LECHE, linewidth=2.2, marker="o", markersize=2.5, label="Litros por vaca")
    ax.step(dias, _serie(minimo), where="mid", color=MINIMO, linewidth=2, label="Mínimo por vaca")
    valores = [v for v in por_vaca + minimo if v is not None]
    ax.set_ylim(0, max(valores or [1]) * 1.2)
    ax.set_ylabel("Litros por vaca", color=GRIS, fontsize=8)
    _eje_fechas(ax, dias)
    _leyenda(ax, sin)
    return Grafica("por_vaca", "Litros por vaca y mínimo por vaca", "Litros por vaca en ordeño cada día contra el mínimo por vaca (cambia cuando cambian las vacas del lote).", _png(fig))


def grafica_microbiologia(muestras: list[dict]) -> Grafica | None:
    """Barras de las muestras de microbiología del período (UFC/mL) con la
    línea del promedio del mes. Sin muestras, ninguna."""
    muestras = sorted((m for m in muestras if m.get("microbiologia_muestra") is not None), key=lambda m: m["fecha_muestra"])
    if not muestras:
        return None
    fechas = [m["fecha_muestra"] for m in muestras]
    ufc = [float(m["microbiologia_muestra"]) for m in muestras]
    promedio = sum(ufc) / len(ufc)
    fig, ax = _figura()
    etiquetas = [f"{d.day} {MESES_CORTOS[d.month - 1]}" for d in fechas]
    barras = ax.bar(etiquetas, ufc, color=MINIMO, width=0.5, label="Muestra (UFC/mL)")
    for b, v in zip(barras, ufc):
        ax.text(b.get_x() + b.get_width() / 2, v, f"{v:,.0f}", ha="center", va="bottom", fontsize=7.5, color=TINTA)
    ax.axhline(promedio, color=GRIS, linewidth=1.6, linestyle="--", label=f"Promedio del mes ({promedio:,.0f})")
    ax.set_ylim(0, max(ufc + [promedio]) * 1.25)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_ylabel("UFC/mL", color=GRIS, fontsize=8)
    _leyenda(ax, False)
    return Grafica("microbiologia", "Microbiología del mes", "Resultado de cada muestra de microbiología del mes, en UFC/mL, con el promedio.", _png(fig))


# Tonos para los pasteles, del más oscuro al más claro: la parte más grande
# toma el verde del potrero y las siguientes se aclaran, con el dorado de la
# leche en medio para que dos partes vecinas no se confundan.
TONOS = ["#1f4d3a", "#c98b12", "#4f8a6b", "#e0b457", "#8db8a0", "#b9a27a", "#cfded4"]
MAX_PARTES = 6


def agrupar_partes(partes: list[tuple[str, float]], maximo: int = MAX_PARTES) -> list[tuple[str, float]]:
    """De mayor a menor; lo que pase de `maximo` partes se junta en "Otras"
    para que el pastel se lea en el teléfono. Sin montos en cero."""
    partes = sorted(((n or "Sin categoría", float(m)) for n, m in partes if m and float(m) > 0), key=lambda p: -p[1])
    if len(partes) <= maximo:
        return partes
    return partes[: maximo - 1] + [("Otras", sum(m for _, m in partes[maximo - 1:]))]


def grafica_pastel(cid: str, titulo: str, descripcion: str, partes: list[tuple[str, float]]) -> Grafica | None:
    """Pastel (dona) de un total por categoría, con el monto y el porcentaje
    de cada parte en la leyenda. Sin montos, ninguno."""
    partes = agrupar_partes(partes)
    if not partes:
        return None
    total = sum(m for _, m in partes)
    fig = plt.figure(figsize=(6.6, 2.9), dpi=160)
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([0.0, 0.04, 0.42, 0.92])  # la dona a la izquierda, la leyenda a su lado
    colores = TONOS[: len(partes)]
    ax.pie(
        [m for _, m in partes], colors=colores, startangle=90, counterclock=False,
        wedgeprops={"width": 0.38, "edgecolor": "white", "linewidth": 2},
    )
    ax.text(0, 0.08, f"${total:,.2f}", ha="center", va="center", fontsize=11, fontweight="bold", color=TINTA)
    ax.text(0, -0.2, "total", ha="center", va="center", fontsize=8, color=GRIS)
    ax.set_aspect("equal")
    from matplotlib.patches import Patch

    etiquetas = [f"{n}  ${m:,.2f}  ({m / total:.0%})" for n, m in partes]
    ax.legend(
        [Patch(color=c) for c in colores], etiquetas, loc="center left", bbox_to_anchor=(1.0, 0.5),
        fontsize=8.5, frameon=False, labelcolor=TINTA,
    )
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="white")  # sin tight_layout: los ejes ya tienen su lugar
    plt.close(fig)
    return Grafica(cid, titulo, descripcion, buf.getvalue())


def construir(
    dias_filas: list[dict],
    fila: dict,
    muestras: list[dict] | None = None,
    categorias: list[dict] | None = None,
) -> list[Grafica]:
    """Las gráficas del período de `fila`: leche y litros por vaca si hay
    días, microbiología si hubo muestras, y los pasteles de ingresos por
    fuente y egresos por categoría (la jerarquía mayor del catálogo de
    Finanzas) si hubo movimientos. `categorias`: filas con tipo ('Ingreso'
    o 'Egreso'), categoria y monto."""
    hechas: list[Grafica] = []
    if dias_filas:
        dias_filas = sorted(dias_filas, key=lambda f: f["fecha"])
        minimo = _num(fila.get("litros_minimos_finca"))
        hechas += [grafica_litros(dias_filas, minimo), grafica_por_vaca(dias_filas, minimo)]
    micro = grafica_microbiologia(muestras or [])
    if micro:
        hechas.append(micro)
    categorias = categorias or []
    for tipo, cid, titulo, descripcion in (
        ("Ingreso", "ingresos", "De dónde vinieron los ingresos", "Ingresos del mes por fuente, con monto y porcentaje."),
        ("Egreso", "egresos", "En qué se fueron los egresos", "Egresos del mes (salidas e inversiones) por categoría, con monto y porcentaje."),
    ):
        pastel = grafica_pastel(cid, titulo, descripcion, [(c.get("categoria"), c.get("monto")) for c in categorias if c.get("tipo") == tipo])
        if pastel:
            hechas.append(pastel)
    return hechas
