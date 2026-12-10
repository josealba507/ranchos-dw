"""Genera el reporte de finanzas (HTML + Excel) y, con --enviar, lo manda.

    python reports/finanzas/generar.py --finca "<nombre de la finca>"

Antes de que `rpt_finanzas_movimientos` exista en prod, se puede previsualizar
con el SQL compilado del modelo (`dbt compile -t prod -s rpt_finanzas_movimientos`)
vía --fuente-sql.

Para enviar se leen REPORTE_REMITENTE, REPORTE_DESTINATARIOS (separados por
comas; el primero recibe también los avisos) y REPORTE_CLAVE.
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timezone
from pathlib import Path

from google.cloud import bigquery

import envio
import render_excel
import render_html
from calculos import (
    PANAMA,
    Movimiento,
    datos_al_dia,
    del_periodo,
    mes_anterior,
    meses_del_anio,
    por_categoria,
    resumen_mes,
)

PROYECTO = "alba-analytics-ganaderia"
VISTA = f"{PROYECTO}.rpt_ranchos.rpt_finanzas_movimientos"


def leer_movimientos(cliente: bigquery.Client, finca: str, origen: str) -> list[Movimiento]:
    consulta = f"""
        select id_registro, fecha_transaccion, tipo_transaccion, categoria,
               clase, proveedor_tercero, detalle_movimiento, monto_total
        from {origen}
        where nombre_finca = @finca
    """
    parametros = [bigquery.ScalarQueryParameter("finca", "STRING", finca)]
    filas = cliente.query(
        consulta, job_config=bigquery.QueryJobConfig(query_parameters=parametros)
    ).result()
    return [
        Movimiento(
            f.id_registro,
            f.fecha_transaccion,
            f.tipo_transaccion,
            f.categoria or "",
            f.clase or "",
            f.proveedor_tercero or "",
            f.detalle_movimiento or "",
            f.monto_total,
        )
        for f in filas
    ]


def ultima_actualizacion(cliente: bigquery.Client) -> datetime:
    """Cuándo reconstruyó dbt la tabla de hechos por última vez."""
    tabla = cliente.get_table(f"{PROYECTO}.marts_ranchos.fct_transaccion_financiera")
    return tabla.modified


def _subconsulta(ruta: str) -> str:
    return f"({Path(ruta).read_text(encoding='utf-8').strip().rstrip(';')})"


def mandar(*, para: list[str], asunto: str, html: str, adjunto: Path | None = None) -> None:
    remitente = os.environ["REPORTE_REMITENTE"]
    mensaje = envio.construir(
        remitente=remitente, para=para, asunto=asunto, html=html, adjunto=adjunto
    )
    envio.enviar(mensaje, remitente=remitente, clave=os.environ["REPORTE_CLAVE"])
    print(f"Enviado a {len(para)} destinatario(s).")


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--finca", default=os.environ.get("REPORTE_FINCA"))
    args.add_argument("--salida", default=str(Path(__file__).parent / "salida"))
    args.add_argument("--fuente-sql", help="SQL a usar en vez de la vista publicada")
    args.add_argument("--enviar", action="store_true", help="Mandar el correo")
    args.add_argument("--solo-a", help="Prueba: enviar únicamente a esta dirección")
    opciones = args.parse_args()
    if not opciones.finca:
        args.error("falta --finca (o la variable REPORTE_FINCA)")
    if opciones.solo_a and not opciones.enviar:
        args.error("--solo-a requiere --enviar")

    para: list[str] = []
    prefijo = ""
    if opciones.enviar:
        faltan = [
            v for v in ("REPORTE_REMITENTE", "REPORTE_CLAVE") if not os.environ.get(v)
        ]
        if faltan:
            args.error(f"faltan variables: {', '.join(faltan)}")
        para = envio.destinatarios(opciones.solo_a or os.environ.get("REPORTE_DESTINATARIOS", ""))
        if not para:
            args.error("falta REPORTE_DESTINATARIOS o --solo-a")
        prefijo = "[PRUEBA] " if opciones.solo_a else ""

    salida = Path(opciones.salida)
    salida.mkdir(parents=True, exist_ok=True)
    cliente = bigquery.Client(project=PROYECTO, location="US")

    ahora = datetime.now(timezone.utc)
    actualizado = ultima_actualizacion(cliente)
    if not datos_al_dia(actualizado, ahora):
        aviso = render_html.aviso_datos_atrasados(finca=opciones.finca, actualizado=actualizado)
        (salida / "correo.html").write_text(aviso, encoding="utf-8")
        print("Datos atrasados: se generó el aviso, sin cifras ni adjunto.")
        if opciones.enviar:
            mandar(
                para=para[:1],
                asunto=f"{prefijo}Finanzas sin actualizar · {opciones.finca}",
                html=aviso,
            )
        return

    origen = _subconsulta(opciones.fuente_sql) if opciones.fuente_sql else f"`{VISTA}`"
    movimientos = leer_movimientos(cliente, opciones.finca, origen)
    if not movimientos:
        raise SystemExit(f"No hay movimientos para la finca {opciones.finca!r}.")

    # La fecha de los datos, no la del envío: un envío del día 1 informa el mes
    # que acaba de cerrar en vez de un mes nuevo todavía vacío.
    corte = actualizado.astimezone(PANAMA).date()
    actual = resumen_mes(movimientos, corte.replace(day=1))
    anterior = resumen_mes(movimientos, mes_anterior(corte))
    meses = [resumen_mes(movimientos, i) for i in meses_del_anio(movimientos, corte)]
    categorias = por_categoria(movimientos, corte)
    detalle = del_periodo(movimientos, corte)

    html = render_html.cuerpo(
        finca=opciones.finca,
        actualizado=actualizado,
        corte=corte,
        actual=actual,
        anterior=anterior,
        meses=meses,
        categorias=categorias,
        totales=por_categoria(movimientos, corte, nivel="tipo"),
    )
    (salida / "correo.html").write_text(html, encoding="utf-8")
    adjunto = salida / f"finanzas_{corte:%Y-%m-%d}.xlsx"
    render_excel.escribir(
        adjunto,
        actual=actual,
        anterior=anterior,
        meses=meses,
        categorias=categorias,
        clases=por_categoria(movimientos, corte, nivel="clase"),
        movimientos=detalle,
    )
    print(f"Movimientos: {len(movimientos)} en la historia, {len(detalle)} en el detalle")
    if opciones.enviar:
        mandar(
            para=para,
            asunto=f"{prefijo}Finanzas · {opciones.finca} · {render_html.fecha_corta(corte)} {corte.year}",
            html=html,
            adjunto=adjunto,
        )
        return
    # Las cifras solo se imprimen en local: en la nube quedarían en los logs.
    for resumen in meses:
        print(
            f"{resumen.nombre}: saldo inicial {resumen.saldo_inicio} | ingresos "
            f"{resumen.ingresos} | egresos {resumen.egresos} | balance {resumen.balance}"
        )
    print(f"Generado en {salida}")


if __name__ == "__main__":
    main()
