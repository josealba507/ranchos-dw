#!/usr/bin/env python3
"""Reporte de coherencia: ¿la réplica del DW tiene todo lo que tiene la app?

Por qué existe
--------------
La réplica EL (`alba-analytics-ganaderia:ranchos`) se refresca 1 vez al día
(10pm Panamá) copiando el dataset completo de la fuente operacional
(`ranchos-7c313:ranchos`). El pipeline ya tiene 26 tests de reconciliación
de conteo (`reconciliacion_conteo_raw_vs_operacional`), pero esos solo dicen
PASS/FAIL dentro de un `dbt build`. Este script da la foto completa, tabla
por tabla, para leerla de un vistazo o mandarla a alguien:

  - filas en la app (origen) vs. filas en la réplica, y la diferencia;
  - fecha MÁXIMA de la columna de tiempo de negocio en cada lado
    (`timestamp_registro` / `timestamp_evento` en fact, `fecha_creacion` /
    `fecha_registro` en dim — detectada contra INFORMATION_SCHEMA, no
    asumida, porque no es uniforme entre tablas);
  - cuándo se escribió por última vez cada tabla de la réplica
    (`last_modified_time`, o sea la fecha real de la última carga EL);
  - tablas que existen de un lado y no del otro.

Cómo leer un desfasaje
----------------------
Como la copia corre una vez por noche, que el origen tenga filas que la
réplica no tiene NO es necesariamente un error: si lo que falta se capturó
DESPUÉS de la última carga, es el desfasaje esperado y se cierra solo en la
próxima corrida. El script lo distingue:

  OK                  conteo y fecha máxima idénticos.
  PENDIENTE_PROX_CARGA el origen va adelante, pero su fecha máxima es
                      posterior a la última carga de la réplica (esperado).
  DESFASAJE           diferencia que la última carga ya debería haber
                      cubierto — revisar el Transfer / Workflow.
  FALTA_EN_REPLICA    la tabla existe en la app y no en la réplica.
  SOLO_EN_REPLICA     existe en la réplica y no en la app (¿se borró o
                      renombró en origen? las VS_* se ignoran por defecto).

Ojo con PENDIENTE_PROX_CARGA: la columna de tiempo usa el reloj del
DISPOSITIVO cliente, no del servidor (ver docs/fase0_inspeccion.md), así
que una captura offline sincronizada tarde puede tener fecha vieja. Por eso
el estado se basa primero en el conteo, y la fecha solo matiza.

Solo LEE (INFORMATION_SCHEMA, __TABLES__ y COUNT/MAX sobre tablas chicas).
Nunca escribe en BigQuery. No corre dentro del pipeline, igual que
detectar_tablas_nuevas.py: es un chequeo a demanda.

Uso
---
    python scripts/reporte_coherencia_replica.py
    python scripts/reporte_coherencia_replica.py --md reporte.md --csv reporte.csv

Necesita ADC con lectura en ambos proyectos
(`gcloud auth application-default login`).

Código de salida: 0 si todo está OK o solo pendiente de la próxima carga,
1 si hay DESFASAJE / FALTA_EN_REPLICA / SOLO_EN_REPLICA.
"""

import argparse
import csv
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from google.cloud import bigquery

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ORIGEN_DEFAULT = "ranchos-7c313"
REPLICA_DEFAULT = "alba-analytics-ganaderia"
DATASET_DEFAULT = "ranchos"
ZONA = ZoneInfo("America/Panama")

# Orden de preferencia de la columna de tiempo de negocio. Mismo criterio
# que detectar_tablas_nuevas.py y que los loaded_at_field de sources.yml.
CANDIDATAS_TIEMPO = ["timestamp_registro", "timestamp_evento",
                     "fecha_creacion", "fecha_registro"]

ESTADOS_CON_ERROR = {"DESFASAJE", "FALTA_EN_REPLICA", "SOLO_EN_REPLICA"}


def tablas(client, proyecto, dataset):
    """{tabla: last_modified (datetime UTC)} — solo tablas base (type=1)."""
    query = f"""
        SELECT table_id, TIMESTAMP_MILLIS(last_modified_time) AS last_modified
        FROM `{proyecto}.{dataset}.__TABLES__`
        WHERE type = 1
    """
    return {f.table_id: f.last_modified for f in client.query(query).result()}


def columnas_tiempo(client, proyecto, dataset):
    """{tabla: columna de tiempo elegida} según CANDIDATAS_TIEMPO."""
    query = f"""
        SELECT table_name, column_name
        FROM `{proyecto}.{dataset}.INFORMATION_SCHEMA.COLUMNS`
        WHERE column_name IN UNNEST(@candidatas)
    """
    job = client.query(query, job_config=bigquery.QueryJobConfig(
        query_parameters=[bigquery.ArrayQueryParameter(
            "candidatas", "STRING", CANDIDATAS_TIEMPO)]))
    por_tabla = {}
    for f in job.result():
        por_tabla.setdefault(f.table_name, set()).add(f.column_name)
    return {t: next(c for c in CANDIDATAS_TIEMPO if c in cols)
            for t, cols in por_tabla.items()}


def conteos_y_maximos(client, proyecto, dataset, nombres, col_tiempo):
    """{tabla: (filas, max_tiempo_str)} con un único UNION ALL por proyecto.

    El máximo se devuelve como STRING para poder unir DATE y TIMESTAMP en
    la misma consulta; se compara siempre contra la MISMA columna en los
    dos lados, así que la comparación de strings es válida.
    """
    if not nombres:
        return {}
    partes = []
    for t in sorted(nombres):
        col = col_tiempo.get(t)
        max_expr = f"CAST(MAX(`{col}`) AS STRING)" if col else "CAST(NULL AS STRING)"
        partes.append(
            f"SELECT '{t}' AS tabla, COUNT(*) AS filas, {max_expr} AS max_tiempo "
            f"FROM `{proyecto}.{dataset}.{t}`")
    query = "\nUNION ALL\n".join(partes)
    return {f.tabla: (f.filas, f.max_tiempo) for f in client.query(query).result()}


def a_utc(valor):
    """Convierte el STRING de MAX(...) a datetime UTC (DATE → medianoche)."""
    if not valor:
        return None
    valor = valor.replace(" UTC", "").replace("+00", "")
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(valor, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def clasificar(fila):
    if fila["filas_origen"] is None:
        return "SOLO_EN_REPLICA"
    if fila["filas_replica"] is None:
        return "FALTA_EN_REPLICA"
    if (fila["filas_origen"] == fila["filas_replica"]
            and fila["max_origen"] == fila["max_replica"]):
        return "OK"
    # Origen adelante: ¿lo que falta es posterior a la última carga?
    max_origen = a_utc(fila["max_origen"])
    carga = fila["_ultima_carga_utc"]
    if (fila["filas_origen"] >= fila["filas_replica"]
            and max_origen and carga and max_origen > carga):
        return "PENDIENTE_PROX_CARGA"
    return "DESFASAJE"


def fmt_local(dt):
    return dt.astimezone(ZONA).strftime("%Y-%m-%d %H:%M") if dt else "—"


def construir(args):
    origen = bigquery.Client(project=args.origen)
    replica = bigquery.Client(project=args.replica)

    t_origen = tablas(origen, args.origen, args.dataset)
    t_replica = tablas(replica, args.replica, args.dataset)
    col_origen = columnas_tiempo(origen, args.origen, args.dataset)
    col_replica = columnas_tiempo(replica, args.replica, args.dataset)

    datos_origen = conteos_y_maximos(origen, args.origen, args.dataset,
                                     t_origen.keys(), col_origen)
    datos_replica = conteos_y_maximos(replica, args.replica, args.dataset,
                                      t_replica.keys(), col_replica)

    filas = []
    for t in sorted(set(t_origen) | set(t_replica)):
        fo, mo = datos_origen.get(t, (None, None))
        fr, mr = datos_replica.get(t, (None, None))
        fila = {
            "tabla": t,
            "columna_tiempo": col_origen.get(t) or col_replica.get(t) or "—",
            "filas_origen": fo,
            "filas_replica": fr,
            "diferencia": (fo - fr) if fo is not None and fr is not None else None,
            "max_origen": mo,
            "max_replica": mr,
            "ultima_carga_replica": fmt_local(t_replica.get(t)),
            "_ultima_carga_utc": t_replica.get(t),
        }
        fila["estado"] = clasificar(fila)
        filas.append(fila)
    return filas


COLUMNAS = ["tabla", "estado", "filas_origen", "filas_replica", "diferencia",
            "columna_tiempo", "max_origen", "max_replica", "ultima_carga_replica"]


def v(x):
    return "—" if x is None else str(x)


def markdown(filas, args, generado):
    resumen = {}
    for f in filas:
        resumen[f["estado"]] = resumen.get(f["estado"], 0) + 1
    lineas = [
        "# Reporte de coherencia — app vs. réplica del DW",
        "",
        f"- Generado: {generado} (hora de Panamá)",
        f"- Origen (app): `{args.origen}:{args.dataset}`",
        f"- Réplica (DW): `{args.replica}:{args.dataset}`",
        f"- Tablas comparadas: {len(filas)}",
        "- Resumen: " + ", ".join(f"{k}={n}" for k, n in sorted(resumen.items())),
        f"- Filas totales: origen {sum(f['filas_origen'] or 0 for f in filas)}"
        f" / réplica {sum(f['filas_replica'] or 0 for f in filas)}",
        "",
        "| " + " | ".join(COLUMNAS) + " |",
        "|" + "---|" * len(COLUMNAS),
    ]
    for f in filas:
        lineas.append("| " + " | ".join(v(f[c]) for c in COLUMNAS) + " |")
    return "\n".join(lineas) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--origen", default=ORIGEN_DEFAULT)
    parser.add_argument("--replica", default=REPLICA_DEFAULT)
    parser.add_argument("--dataset", default=DATASET_DEFAULT)
    parser.add_argument("--md", help="Guardar el reporte en Markdown en esta ruta.")
    parser.add_argument("--csv", help="Guardar el reporte en CSV en esta ruta.")
    args = parser.parse_args()

    filas = construir(args)
    generado = datetime.now(ZONA).strftime("%Y-%m-%d %H:%M")
    reporte = markdown(filas, args, generado)
    print(reporte)

    if args.md:
        with open(args.md, "w", encoding="utf-8") as fh:
            fh.write(reporte)
    if args.csv:
        with open(args.csv, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=COLUMNAS, extrasaction="ignore")
            w.writeheader()
            w.writerows(filas)

    return 1 if any(f["estado"] in ESTADOS_CON_ERROR for f in filas) else 0


if __name__ == "__main__":
    sys.exit(main())
