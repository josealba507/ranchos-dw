# Carga selectiva: dbt solo sobre las tablas que cambiaron

## TL;DR (English)

The nightly `dbt build` rebuilt everything (~1,390 BigQuery jobs, 11 min,
~15 GB billed per night, mostly the 10 MB per-query minimum on tests and
Elementary) even when only 5 of 26 raw tables had changed. A small
planner now runs first inside the same Cloud Run Job: it snapshots every
raw table (last modified, row count, column names and types) into a
control table, `metadata_ranchos.ctl_catalogo_raw`, compares it with the
last good run, and builds only the changed sources and everything
downstream. Full builds (with Elementary) still run on Sundays, after any
code change, and on demand. Tables with a breaking schema change are
excluded with a warning instead of failing the whole build; new tables
trigger a warning, never an automatic load. Reconciliation against the
operational source still runs on every table every night.

**Fecha:** 2026-12-31
**Motivo:** el usuario notó que la carga "revisa todas las tablas y las
recrea" y propuso un catálogo de tablas que detecte cuáles son nuevas o
cambiaron de estructura para cargar solo esas. Diseño aprobado antes de
construir.

## Lo que se midió antes de construir (historial de trabajos de BigQuery)

- **La copia ya era selectiva.** El Dataset Copy de `ranchos-7c313` a
  `alba-analytics-ganaderia` solo reemplaza las tablas que cambiaron:
  la noche del 30-dic copió 5 de 26, y `tb_dim_fincas` no se copiaba
  desde el 23-jul (`__TABLES__.last_modified_time` de la réplica).
- **dbt no.** Una noche típica (30-dic), como `dw-dbt-runner`:
  1.391 consultas en 11 min, 15,3 GB facturados y ~1,7 GB procesados.
  751 eran pruebas/lecturas, ~560 de Elementary en `metadata_ranchos`,
  21 las tablas de marts (menos de 1 MB procesado entre todas).
- **Incrementales no convienen todavía:** la tabla más grande
  (`tb_fact_logs_actividad`) tiene ~1.500 filas; un MERGE paga el mismo
  mínimo de 10 MB que reconstruir, y las fact versionan filas
  (Activo/Corregido/Anulado), lo que complica un incremental. Revisar
  cuando una tabla pase del millón de filas o un modelo tarde más de un
  minuto.

## Cómo funciona

El Job `dw-dbt-build` corre `python -m orquestacion.correr` en vez de
`dbt build` directo:

1. `dbt parse` (sin conexión) para saber qué tablas están declaradas
   bajo el source `ranchos`.
2. Foto de cada tabla cruda (solo tablas, no vistas): última
   modificación y filas de `__TABLES__`, columnas y tipos de
   `INFORMATION_SCHEMA.COLUMNS`.
3. Comparación con la última corrida buena en la que cada tabla se
   procesó (`ctl_catalogo_raw`, `corrida_ok and procesada`).
4. Decisión (`orquestacion/planificador.py`, lógica pura con pruebas):

| Caso | Qué corre |
|---|---|
| Domingo, primera corrida, código dbt cambiado o `FORZAR_COMPLETO=true` | `dbt build` completo, con Elementary |
| Entre semana, con tablas cambiadas | `dbt build --select source:ranchos.X+ ...` + reconciliación, sin Elementary |
| Entre semana, sin cambios | solo la reconciliación de todas las tablas |

5. Una fila por tabla en `ctl_catalogo_raw` con el estado de la noche y
   si dbt terminó bien. Se escribe con un load job (gratis, sin buffer de
   streaming); la tabla se crea sola, particionada por día, la primera
   vez.

**Estados de tabla:** `nueva`, `datos_cambiados`, `columnas_nuevas`,
`estructura_rota` (columna borrada o con otro tipo), `eliminada`,
`sin_cambios`.

- `columnas_nuevas`: se carga igual (staging son vistas que eligen sus
  columnas) y avisa.
- `estructura_rota` / `eliminada`: la tabla y todo lo que depende de ella
  quedan fuera (`--exclude source:ranchos.X+`) mientras el código siga
  igual. Cuando se ajusta su staging, el código cambia, la noche
  siguiente corre completa y dbt la reintenta.
- `nueva` sin declarar: nunca se carga sola. Avisa para correr
  `scripts/detectar_tablas_nuevas.py`.

**Avisos:** líneas JSON con `componente=catalogo_raw` y
`severity=WARNING` en los logs del Job. La política
`infra/monitoring/alert_policy_catalogo_aviso.json` manda un correo
(máximo uno por día) cuando aparece uno.

**Si el planificador falla** (por ejemplo, no puede leer el catálogo),
corre el `dbt build` completo de siempre. El Job devuelve siempre el
código de salida de dbt, así que la alarma existente no cambia.

## Operación

- **Después del merge:** Cloud Build reconstruye y despliega la imagen
  solo (push a `main`). La primera noche no hay catálogo, así que corre
  completa y lo crea; desde la segunda es selectiva.
- **Crear la alarma de avisos (una vez):**
  `gcloud alpha monitoring policies create --project=alba-analytics-ganaderia --policy-from-file=infra/monitoring/alert_policy_catalogo_aviso.json`
- **Probar el plan en local sin correr dbt ni escribir nada:**
  `DBT_TARGET=dev DATASET_META=dev_metadata_ranchos SOLO_PLANIFICAR=true python -m orquestacion.correr`
- **Forzar una noche completa:**
  `gcloud run jobs update dw-dbt-build --region=us-central1 --project=alba-analytics-ganaderia --update-env-vars=FORZAR_COMPLETO=true`,
  disparar el Workflow (no el Job directo, ver CLAUDE.md), y después
  `--remove-env-vars=FORZAR_COMPLETO`.
- **Consultar el historial:**
  `select ts_corrida, modo_corrida, estado, count(*) from metadata_ranchos.ctl_catalogo_raw group by all order by 1 desc`

## Riesgos y cómo se cubren

- **Un mart queda viejo por una selección incompleta:** el build completo
  del domingo lo rehace. Ningún mart usa `current_date` (solo dos vistas
  de reporting, que no se materializan).
- **La copia deja de traer una tabla:** la reconciliación contra la
  fuente corre todas las noches sobre las 26 tablas, como antes.
- **La fecha de modificación cambia sin datos nuevos:** solo hace correr
  de más, nunca de menos.
- **Elementary corre solo el domingo:** sus métricas se agrupan por día
  del dato. Verificar en la primera semana que
  `metadata_ranchos.data_monitoring_metrics` tenga los buckets diarios de
  los días sin corrida; si no, subir `backfill_days` de los tests de
  anomalías a 7.
