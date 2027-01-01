"""Punto de entrada del Cloud Run Job dw-dbt-build.

Reemplaza al `CMD ["dbt", "build", "--target", "prod"]` fijo:

1. Lee la foto de las tablas crudas de la réplica (`ranchos`):
   última modificación y filas de `__TABLES__`, columnas y tipos de
   INFORMATION_SCHEMA.COLUMNS.
2. La compara con la última corrida buena guardada en
   `metadata_ranchos.ctl_catalogo_raw` y decide qué correr
   (orquestacion/planificador.py).
3. Corre dbt con esa selección (si nada cambió, solo la reconciliación).
4. Agrega al catálogo una fila por tabla con el resultado de la noche.

El código de salida es el de dbt, así la alarma de Cloud Monitoring sobre
el Job sigue viendo los fallos igual que antes. Si el planificador mismo
falla (por ejemplo, no puede leer el catálogo), corre el build completo
de siempre: el peor caso es volver al comportamiento anterior, nunca
saltarse una carga.

Variables de entorno (todas opcionales):
  DBT_TARGET        target de dbt (default prod)
  PROYECTO          proyecto de BigQuery (default alba-analytics-ganaderia)
  DATASET_RAW       dataset de la réplica (default ranchos)
  DATASET_META      dataset del catálogo (default metadata_ranchos;
                    en dev: dev_metadata_ranchos)
  FORZAR_COMPLETO   "true" para forzar el build completo
  SOLO_PLANIFICAR   "true" para imprimir el plan sin correr dbt ni
                    escribir el catálogo
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

from orquestacion.planificador import SOURCE_RAW, EstadoTabla, Plan, planificar

RAIZ = Path(__file__).resolve().parent.parent
PANAMA = dt.timezone(dt.timedelta(hours=-5))  # sin horario de verano
TABLA_CATALOGO = "ctl_catalogo_raw"

# Lo que define el código del proyecto dbt. Si cambia, la noche siguiente
# corre completa: un modelo nuevo o modificado tiene que construirse
# aunque su tabla cruda no haya cambiado.
RUTAS_CODIGO = [
    "models", "macros", "snapshots", "tests", "seeds", "analyses",
    "dbt_project.yml", "packages.yml", "package-lock.yml",
]

ESQUEMA_CATALOGO = [
    ("id_corrida", "STRING"),
    ("ts_corrida", "TIMESTAMP"),
    ("tabla", "STRING"),
    ("declarada", "BOOL"),
    ("estado", "STRING"),
    ("procesada", "BOOL"),
    ("ultima_modificacion", "TIMESTAMP"),
    ("ultima_modificacion_ms", "INT64"),
    ("filas", "INT64"),
    ("num_columnas", "INT64"),
    ("huella_columnas", "STRING"),
    ("columnas_json", "STRING"),
    ("modo_corrida", "STRING"),
    ("motivo", "STRING"),
    ("huella_codigo", "STRING"),
    ("dbt_exit_code", "INT64"),
    ("corrida_ok", "BOOL"),
]


def log(mensaje: str, severidad: str = "INFO", **extra) -> None:
    """Una línea JSON por evento: Cloud Run la toma como log estructurado.

    Los avisos del catálogo llevan componente=catalogo_raw y severidad
    WARNING, que es lo que filtra infra/monitoring/alert_policy_catalogo_aviso.json.
    """
    print(json.dumps({"severity": severidad, "message": mensaje, "componente": "catalogo_raw", **extra},
                     ensure_ascii=False), flush=True)


def huella_codigo() -> str:
    h = hashlib.sha256()
    for ruta in RUTAS_CODIGO:
        base = RAIZ / ruta
        archivos = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file())
        for archivo in archivos:
            h.update(str(archivo.relative_to(RAIZ)).encode())
            h.update(archivo.read_bytes())
    return h.hexdigest()[:16]


def huella_columnas(columnas: dict[str, str]) -> str:
    texto = "|".join(f"{n}:{t}" for n, t in columnas.items())
    return hashlib.md5(texto.encode()).hexdigest()


def tablas_declaradas(target: str) -> set[str]:
    """Tablas del source `ranchos`, leídas del manifest que arma `dbt parse`
    (no se conecta a BigQuery)."""
    subprocess.run(["dbt", "parse", "--target", target], cwd=RAIZ, check=True)
    manifest = json.loads((RAIZ / "target" / "manifest.json").read_text(encoding="utf-8"))
    return {
        s.get("identifier") or s["name"]
        for s in manifest["sources"].values()
        if s["source_name"] == SOURCE_RAW
    }


def fotos_actuales(client, proyecto: str, dataset: str) -> dict[str, EstadoTabla]:
    filas = client.query(f"""
        select t.table_id, t.last_modified_time, t.row_count,
               array_agg(struct(c.column_name as nombre, c.data_type as tipo)
                         order by c.ordinal_position) as columnas
        from `{proyecto}.{dataset}.__TABLES__` t
        join `{proyecto}.{dataset}.INFORMATION_SCHEMA.COLUMNS` c
          on c.table_name = t.table_id
        where t.type = 1  -- solo tablas; las vistas sueltas de la réplica no cuentan
        group by 1, 2, 3
    """).result()
    return {
        f.table_id: EstadoTabla(
            tabla=f.table_id,
            ultima_modificacion_ms=int(f.last_modified_time),
            filas=int(f.row_count),
            columnas={c["nombre"]: c["tipo"] for c in f.columnas},
        )
        for f in filas
    }


def leer_bases(client, proyecto: str, dataset_meta: str):
    """Devuelve (fotos base por tabla, huella de código de la última corrida
    buena). (None, None) si el catálogo todavía no existe."""
    from google.api_core.exceptions import NotFound

    tabla = f"`{proyecto}.{dataset_meta}.{TABLA_CATALOGO}`"
    try:
        filas = list(client.query(f"""
            select tabla, ultima_modificacion_ms, filas, columnas_json
            from {tabla}
            where corrida_ok and procesada
            qualify row_number() over (partition by tabla order by ts_corrida desc) = 1
        """).result())
        ultima = list(client.query(f"""
            select huella_codigo from {tabla}
            where corrida_ok order by ts_corrida desc limit 1
        """).result())
    except NotFound:
        return None, None
    bases = {
        f.tabla: EstadoTabla(f.tabla, int(f.ultima_modificacion_ms), int(f.filas), json.loads(f.columnas_json))
        for f in filas
    }
    return bases, (ultima[0].huella_codigo if ultima else None)


def escribir_catalogo(client, proyecto, dataset_meta, plan: Plan, actuales, declaradas,
                      huella, exit_code) -> None:
    from google.cloud import bigquery

    ahora = dt.datetime.now(dt.timezone.utc)
    id_corrida = f"{ahora:%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    corrida_ok = exit_code == 0
    filas = []
    for tabla, estado in plan.estados.items():
        foto = actuales.get(tabla)
        if foto is None:
            continue  # eliminada: no hay foto que guardar; el aviso ya salió
        filas.append({
            "id_corrida": id_corrida,
            "ts_corrida": ahora.isoformat(),
            "tabla": tabla,
            "declarada": tabla in declaradas,
            "estado": estado,
            "procesada": tabla not in plan.excluidas,
            "ultima_modificacion": dt.datetime.fromtimestamp(
                foto.ultima_modificacion_ms / 1000, dt.timezone.utc).isoformat(),
            "ultima_modificacion_ms": foto.ultima_modificacion_ms,
            "filas": foto.filas,
            "num_columnas": len(foto.columnas),
            "huella_columnas": huella_columnas(foto.columnas),
            "columnas_json": json.dumps(foto.columnas, ensure_ascii=False),
            "modo_corrida": plan.modo,
            "motivo": plan.motivo,
            "huella_codigo": huella,
            "dbt_exit_code": exit_code,
            "corrida_ok": corrida_ok,
        })
    # Load job (no streaming insert): gratis, sin buffer de streaming, y crea
    # la tabla particionada por día la primera vez.
    config = bigquery.LoadJobConfig(
        schema=[bigquery.SchemaField(n, t) for n, t in ESQUEMA_CATALOGO],
        write_disposition="WRITE_APPEND",
        create_disposition="CREATE_IF_NEEDED",
        time_partitioning=bigquery.TimePartitioning(field="ts_corrida"),
    )
    destino = f"{proyecto}.{dataset_meta}.{TABLA_CATALOGO}"
    client.load_table_from_json(filas, destino, job_config=config).result()
    log(f"Catálogo actualizado: {len(filas)} tablas, corrida {id_corrida}.", id_corrida=id_corrida)


def correr_dbt(args: list[str], target: str) -> int:
    comando = ["dbt", *args, "--target", target]
    log("Corriendo: " + " ".join(comando))
    return subprocess.run(comando, cwd=RAIZ).returncode


def main() -> int:
    target = os.environ.get("DBT_TARGET", "prod")
    proyecto = os.environ.get("PROYECTO", "alba-analytics-ganaderia")
    dataset_raw = os.environ.get("DATASET_RAW", "ranchos")
    dataset_meta = os.environ.get("DATASET_META", "metadata_ranchos")
    forzar = os.environ.get("FORZAR_COMPLETO", "").lower() == "true"
    solo_planificar = os.environ.get("SOLO_PLANIFICAR", "").lower() == "true"

    try:
        from google.cloud import bigquery

        client = bigquery.Client(project=proyecto)
        huella = huella_codigo()
        declaradas = tablas_declaradas(target)
        actuales = fotos_actuales(client, proyecto, dataset_raw)
        bases, huella_anterior = leer_bases(client, proyecto, dataset_meta)
        plan = planificar(
            actuales,
            bases or {},
            declaradas,
            hay_corrida_buena=bases is not None and huella_anterior is not None,
            codigo_cambio=huella_anterior is not None and huella_anterior != huella,
            es_domingo=dt.datetime.now(PANAMA).weekday() == 6,
            forzar_completo=forzar,
        )
    except Exception as error:  # noqa: BLE001 — cualquier falla aquí vuelve al build de siempre
        log(f"El planificador falló ({error!r}); se corre el build completo de siempre.", "WARNING")
        if solo_planificar:
            return 1
        return correr_dbt(["build"], target)

    resumen = {e: sum(1 for v in plan.estados.values() if v == e) for e in set(plan.estados.values())}
    log(f"Plan: {plan.modo} ({plan.motivo}).", modo=plan.modo, estados=resumen,
        seleccion=plan.seleccion, exclusiones=plan.exclusiones)
    for aviso in plan.avisos:
        log(aviso, "WARNING")

    if solo_planificar:
        print(" ".join(["dbt", *plan.argumentos_dbt(), "--target", target]))
        return 0

    exit_code = correr_dbt(plan.argumentos_dbt(), target)

    try:
        escribir_catalogo(client, proyecto, dataset_meta, plan, actuales, declaradas, huella, exit_code)
    except Exception as error:  # noqa: BLE001
        # Sin catálogo nuevo, la próxima noche compara contra la última
        # corrida buena registrada: a lo sumo corre de más, nunca de menos.
        log(f"No se pudo escribir el catálogo ({error!r}).", "WARNING")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
