"""Genera el reporte de costos del ordeño y, con --enviar, lo manda.

    python reports/costos/generar.py --finca "<nombre de la finca>" --mes 2026-12

Modos (ver calculos.py): `automatico` (el día 5, el mes anterior, con el
candado de entregas), `cierre` (confirmado a mano desde la app) y `demanda`
(en el momento, cualquier mes). Sin --mes se toma el mes anterior a hoy.

Lee rpt_metrica_costo_operativo y rpt_cierres_mes_confirmados; para las
gráficas, rpt_costo_diario y rpt_calidad_leche_reciente; y para las finanzas
del mes, rpt_finanzas_movimientos. Para enviar se
leen REPORTE_REMITENTE, REPORTE_DESTINATARIOS (separados por comas; el primero
recibe también los avisos) y REPORTE_CLAVE.
"""

from __future__ import annotations

import argparse
import os
from datetime import date, datetime, timezone
from pathlib import Path

from google.cloud import bigquery

import envio
import graficas
import render_html
from calculos import MODOS, PANAMA, datos_al_dia, decidir, mes_anterior, nombre_mes, parse_mes

PROYECTO = "alba-analytics-ganaderia"
VISTA = f"{PROYECTO}.rpt_ranchos.rpt_metrica_costo_operativo"
CIERRES = f"{PROYECTO}.rpt_ranchos.rpt_cierres_mes_confirmados"
DIAS = f"{PROYECTO}.rpt_ranchos.rpt_costo_diario"
MOVIMIENTOS = f"{PROYECTO}.rpt_ranchos.rpt_finanzas_movimientos"
CALIDAD = f"{PROYECTO}.rpt_ranchos.rpt_calidad_leche_reciente"


def leer_cortes(cliente: bigquery.Client, finca: str, mes: date) -> list[dict]:
    consulta = f"""
        select * from `{VISTA}`
        where nombre_finca = @finca and periodo_inicio = @mes
    """
    parametros = [
        bigquery.ScalarQueryParameter("finca", "STRING", finca),
        bigquery.ScalarQueryParameter("mes", "DATE", mes),
    ]
    filas = cliente.query(consulta, job_config=bigquery.QueryJobConfig(query_parameters=parametros)).result()
    return [dict(f.items()) for f in filas]


def leer_dias(cliente: bigquery.Client, finca: str, desde: date, hasta: date) -> list[dict]:
    """La serie diaria del período del reporte, para las gráficas."""
    consulta = f"""
        select * from `{DIAS}`
        where nombre_finca = @finca and fecha between @desde and @hasta
        order by fecha
    """
    parametros = [
        bigquery.ScalarQueryParameter("finca", "STRING", finca),
        bigquery.ScalarQueryParameter("desde", "DATE", desde),
        bigquery.ScalarQueryParameter("hasta", "DATE", hasta),
    ]
    filas = cliente.query(consulta, job_config=bigquery.QueryJobConfig(query_parameters=parametros)).result()
    return [dict(f.items()) for f in filas]


def leer_finanzas(cliente: bigquery.Client, finca: str, desde: date, hasta: date) -> dict:
    """Finanzas del mes como en el tablero de RanchOS: saldo de inicio = todo
    lo anterior a `desde`; ingresos y egresos (salidas + inversiones) entre
    `desde` y `hasta`."""
    consulta = f"""
        select
            coalesce(sum(if(fecha_transaccion < @desde,
                if(tipo_transaccion = 'Entrada', monto_total, -monto_total), 0)), 0) as saldo_inicio,
            coalesce(sum(if(fecha_transaccion >= @desde and tipo_transaccion = 'Entrada', monto_total, 0)), 0) as ingresos,
            coalesce(sum(if(fecha_transaccion >= @desde and tipo_transaccion != 'Entrada', monto_total, 0)), 0) as egresos
        from `{MOVIMIENTOS}`
        where nombre_finca = @finca and fecha_transaccion <= @hasta
    """
    parametros = [
        bigquery.ScalarQueryParameter("finca", "STRING", finca),
        bigquery.ScalarQueryParameter("desde", "DATE", desde),
        bigquery.ScalarQueryParameter("hasta", "DATE", hasta),
    ]
    fila = next(iter(cliente.query(consulta, job_config=bigquery.QueryJobConfig(query_parameters=parametros)).result()))
    return dict(fila.items())


def leer_categorias(cliente: bigquery.Client, finca: str, desde: date, hasta: date) -> list[dict]:
    """Ingresos y egresos del período por categoría (la jerarquía mayor del
    catálogo de Finanzas), para los pasteles."""
    consulta = f"""
        select
            if(tipo_transaccion = 'Entrada', 'Ingreso', 'Egreso') as tipo,
            categoria,
            sum(monto_total) as monto
        from `{MOVIMIENTOS}`
        where nombre_finca = @finca and fecha_transaccion between @desde and @hasta
        group by 1, 2
    """
    parametros = [
        bigquery.ScalarQueryParameter("finca", "STRING", finca),
        bigquery.ScalarQueryParameter("desde", "DATE", desde),
        bigquery.ScalarQueryParameter("hasta", "DATE", hasta),
    ]
    filas = cliente.query(consulta, job_config=bigquery.QueryJobConfig(query_parameters=parametros)).result()
    return [dict(f.items()) for f in filas]


def leer_muestras(cliente: bigquery.Client, finca: str, desde: date, hasta: date) -> list[dict]:
    """Muestras de microbiología del período (UFC/mL)."""
    consulta = f"""
        select fecha_muestra, microbiologia_muestra from `{CALIDAD}`
        where nombre_finca = @finca and fecha_muestra between @desde and @hasta
          and microbiologia_muestra is not null
        order by fecha_muestra
    """
    parametros = [
        bigquery.ScalarQueryParameter("finca", "STRING", finca),
        bigquery.ScalarQueryParameter("desde", "DATE", desde),
        bigquery.ScalarQueryParameter("hasta", "DATE", hasta),
    ]
    filas = cliente.query(consulta, job_config=bigquery.QueryJobConfig(query_parameters=parametros)).result()
    return [dict(f.items()) for f in filas]


def cierre_confirmado(cliente: bigquery.Client, finca: str, mes: date) -> bool:
    consulta = f"select count(*) as n from `{CIERRES}` where nombre_finca = @finca and mes = @mes"
    parametros = [
        bigquery.ScalarQueryParameter("finca", "STRING", finca),
        bigquery.ScalarQueryParameter("mes", "DATE", mes),
    ]
    fila = next(iter(cliente.query(consulta, job_config=bigquery.QueryJobConfig(query_parameters=parametros)).result()))
    return fila.n > 0


def ultima_actualizacion(cliente: bigquery.Client) -> datetime:
    """Cuándo reconstruyó dbt la tabla de indicadores por última vez."""
    return cliente.get_table(f"{PROYECTO}.marts_ranchos.fct_indicador_costo_periodo").modified


def mandar(*, para: list[str], asunto: str, html: str, imagenes: dict[str, bytes] | None = None) -> None:
    remitente = os.environ["REPORTE_REMITENTE"]
    mensaje = envio.construir(remitente=remitente, para=para, asunto=asunto, html=html, imagenes=imagenes)
    envio.enviar(mensaje, remitente=remitente, clave=os.environ["REPORTE_CLAVE"])
    print(f"Enviado a {len(para)} destinatario(s).")


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--finca", default=os.environ.get("REPORTE_FINCA"))
    args.add_argument("--mes", help="AAAA-MM; por defecto, el mes anterior a hoy (Panamá)")
    args.add_argument("--modo", choices=MODOS, default="automatico")
    args.add_argument("--solicitante", default="", help="Quién lo pidió desde la app (solo para el pie)")
    args.add_argument("--salida", default=str(Path(__file__).parent / "salida"))
    args.add_argument("--enviar", action="store_true", help="Mandar el correo")
    args.add_argument("--solo-a", help="Prueba: enviar únicamente a esta dirección")
    opciones = args.parse_args()
    if not opciones.finca:
        args.error("falta --finca (o la variable REPORTE_FINCA)")
    if opciones.solo_a and not opciones.enviar:
        args.error("--solo-a requiere --enviar")

    hoy = datetime.now(PANAMA).date()
    try:
        mes = parse_mes(opciones.mes) if opciones.mes else mes_anterior(hoy)
    except ValueError as error:
        args.error(str(error))

    para: list[str] = []
    prefijo = ""
    if opciones.enviar:
        faltan = [v for v in ("REPORTE_REMITENTE", "REPORTE_CLAVE") if not os.environ.get(v)]
        if faltan:
            args.error(f"faltan variables: {', '.join(faltan)}")
        para = envio.destinatarios(opciones.solo_a or os.environ.get("REPORTE_DESTINATARIOS", ""))
        if not para:
            args.error("falta REPORTE_DESTINATARIOS o --solo-a")
        prefijo = "[PRUEBA] " if opciones.solo_a else ""

    salida = Path(opciones.salida)
    salida.mkdir(parents=True, exist_ok=True)
    cliente = bigquery.Client(project=PROYECTO, location="US")

    actualizado = ultima_actualizacion(cliente)
    if not datos_al_dia(actualizado, datetime.now(timezone.utc)):
        aviso = render_html.aviso_datos_atrasados(finca=opciones.finca, actualizado=actualizado)
        (salida / "correo.html").write_text(aviso, encoding="utf-8")
        print("Datos atrasados: se generó el aviso, sin cifras.")
        if opciones.enviar:
            mandar(para=para[:1], asunto=f"{prefijo}Costos del ordeño sin actualizar · {opciones.finca}", html=aviso)
        return

    cortes = leer_cortes(cliente, opciones.finca, mes)
    mensual = next((c for c in cortes if c["tipo_corte"] == "Mensual"), None)
    semanales = [c for c in cortes if c["tipo_corte"] == "Semanal"]
    ya_confirmado = opciones.modo == "automatico" and cierre_confirmado(cliente, opciones.finca, mes)
    decision = decidir(modo=opciones.modo, mes=mes, mensual=mensual, semanales=semanales, ya_confirmado=ya_confirmado)
    print(f"Modo {opciones.modo}, mes {mes:%Y-%m}: {decision.accion}. {decision.motivo}")

    if decision.accion == "omitir":
        return
    if decision.accion == "error":
        if opciones.modo == "automatico":
            raise SystemExit(decision.motivo)  # la corrida programada falla y avisa la alarma
        # Pedido desde la app: quien lo pidió no ve el job, así que el motivo
        # le llega por correo en vez de quedar solo en los logs.
        aviso = render_html.aviso_no_generado(finca=opciones.finca, mes=mes, motivo=decision.motivo)
        (salida / "correo.html").write_text(aviso, encoding="utf-8")
        if opciones.enviar:
            mandar(para=para[:1], asunto=f"{prefijo}Reporte de {nombre_mes(mes)} no generado · {opciones.finca}", html=aviso)
        return
    if decision.accion == "aviso_incompleto":
        aviso = render_html.aviso_incompleto(finca=opciones.finca, mes=mes, fila=decision.fila)
        (salida / "correo.html").write_text(aviso, encoding="utf-8")
        if opciones.enviar:
            mandar(para=para[:1], asunto=f"{prefijo}Cierre de {nombre_mes(mes)} pendiente · {opciones.finca}", html=aviso)
        return

    nota = decision.motivo
    if opciones.solicitante:
        nota = f"{nota} Pedido por {opciones.solicitante}.".strip()
    desde, hasta = decision.fila["periodo_inicio"], decision.fila["periodo_fin"]
    dias = leer_dias(cliente, opciones.finca, desde, hasta)
    muestras = leer_muestras(cliente, opciones.finca, desde, hasta)
    categorias = leer_categorias(cliente, opciones.finca, desde, hasta)
    hechas = graficas.construir(dias, decision.fila, muestras, categorias)
    html = render_html.cuerpo(
        finca=opciones.finca,
        titulo=decision.titulo,
        fila=decision.fila,
        semanales=semanales,
        nota=nota,
        actualizado=actualizado,
        graficas=[(g.cid, g.titulo, g.descripcion) for g in hechas],
        finanzas=leer_finanzas(cliente, opciones.finca, desde, hasta),
    )
    (salida / "correo.html").write_text(html, encoding="utf-8")
    for g in hechas:
        (salida / f"{g.cid}.png").write_bytes(g.png)
    if opciones.enviar:
        mandar(
            para=para,
            asunto=f"{prefijo}{decision.titulo} · {opciones.finca}",
            html=html,
            imagenes={g.cid: g.png for g in hechas},
        )
        return
    print(f"Generado en {salida}")


if __name__ == "__main__":
    main()
