# RanchOS DW — Contexto del Proyecto

## Qué es esto
`ranchos-dw` es el **Data Warehouse analítico** de RanchOS, separado a
propósito de la app operacional. Transforma (vía dbt) los datos que la app
operacional ya sincroniza a BigQuery — este proyecto no captura datos por sí
mismo, solo los modela para reporting/analítica.

- **App operacional** (Firestore, Firebase Auth, Hosting, Cloud Functions que
  hacen el sync a BigQuery): repo `ranchos--app`
  (`<ruta-local-del-repo>`), proyecto GCP `ranchos-7c313`.
  Producción: app en producción, repo privado.
- **Data Warehouse analítico** (este repo): proyecto GCP
  `alba-analytics-ganaderia`.
- **Por qué están separados:** aislar costos/IAM/blast-radius entre lo
  operacional (app en vivo, usada por colaboradores de campo) y lo analítico
  (transformaciones, reporting, futuros dashboards) — que un cambio de
  modelado en el DW nunca pueda afectar la app en producción, y viceversa.
- Desarrollado y mantenido por la misma persona que `ranchos--app`.

**Memoria de Claude Code separada a propósito:** este directorio tiene su
propio scope de memoria persistente, distinto del de `ranchos--app` — las
decisiones de arquitectura del DW no se mezclan con el historial de PRs de
la app operacional, y viceversa. Si necesitás contexto de cómo funciona la
app operacional (esquema de Firestore, qué Cloud Function sincroniza qué
tabla, etc.), consultá `CLAUDE.md` de `ranchos--app` — no lo dupliques acá.

## Stack
- **Transformación:** dbt-core 1.12.0 + adaptador dbt-bigquery 1.12.0.
- **Entorno Python:** venv dedicado en `.venv/` (nunca usar una instalación
  global de dbt) — `pip install -r requirements.txt` para recrearlo.
- **Conexión a BigQuery:** `~/.dbt/profiles.yml` (fuera del repo, no
  versionado), `method: oauth` vía Application Default Credentials
  (`gcloud auth application-default login`) — nunca un archivo de service
  account key en texto plano, mismo criterio de seguridad que
  `ranchos--app`.
- **Linting SQL:** sqlfluff, dialecto `bigquery`, config en `.sqlfluff`.
- **Editor:** VSCode, abrir la carpeta `dw_ranchos_app` como workspace raíz
  (no el repo completo de `ranchos--app`) para que la extensión de dbt
  detecte `dbt_project.yml`. Extensiones recomendadas ya declaradas en
  `.vscode/extensions.json`.
- **Repo:** https://github.com/josealba507/ranchos-dw (público — se
  publica deliberadamente como caso de estudio de portfolio; el repo
  operacional `ranchos--app` permanece privado).

## Arquitectura de capas
5 capas + transversal, un dataset de BigQuery por capa (los permisos de
BigQuery se otorgan por dataset — es la razón de gobierno):

```
ranchos (L0 raw, fuera de dbt) → stg_ranchos (L1) → int_ranchos (L2,
solo snapshots — intermediate/ es ephemeral, sin dataset propio) →
marts_ranchos (L3, esquema estrella) → rpt_ranchos (L4, lo ÚNICO que BI/
reverse ETL debe consultar) · metadata_ranchos (transversal, reservado,
sin uso todavía)
```

Diagrama completo y detalle de cada dataset en
[`docs/dama_governance.md`](docs/dama_governance.md) sección 2. Decisiones
de por qué esta arquitectura y no otra (incluida la razón de separar L3 de
L4, que no es obvia) en
[`docs/fase2_arquitectura.md`](docs/fase2_arquitectura.md).

Reglas completas de gobernanza de datos (DAMA-DMBOK traducido a reglas
concretas de dbt — tests obligatorios por capa, naming, versionado
histórico, metadata, PII, lineage) en
[`docs/dama_governance.md`](docs/dama_governance.md). No repetir esas
reglas acá — ese documento es la fuente de verdad, este `CLAUDE.md` es
contexto de proyecto.

## Separación de entornos (dev/prod)
`macros/generate_schema_name.sql` antepone `dev_` a cada dataset cuando el
target es `dev` (el default en `profiles.yml` para trabajo local) — un
`dbt run` local nunca escribe sobre los datasets "reales" que algún día
consuma un dashboard. El target `prod` (`dbt run -t prod`) escribe sin
prefijo, reservado para cuando exista un pipeline/CI real.

## Versionado histórico — regla heredada de la app operacional
Las fact tables de `ranchos--app` **nunca hacen UPDATE in-place**: al
corregir un registro, la fila vigente pasa a `estado_registro='Corregido'`/
`'Anulado'` y se inserta una fila nueva `'Activo'` (SCD tipo 2 a nivel de
fila individual). **Todo modelo de `staging/` sobre una fact table debe
filtrar** `WHERE estado_registro = '{{ var("estado_registro_vigente") }}'`
(var ya definida en `dbt_project.yml`, valor `'Activo'`) — nunca hardcodear
el string suelto en el SQL. Si un modelo necesita el histórico completo
(auditoría, no reporting), debe nombrarse explícitamente
`int_<entidad>_historico_completo` y documentar por qué.

## Estado actual del proyecto
- **Scaffolding completo y verificado** (`dbt debug` conecta OK contra
  `alba-analytics-ganaderia`, `dbt parse` compila sin errores/warnings,
  `sqlfluff lint` limpio): estructura de carpetas, `dbt_project.yml`,
  `packages.yml` (`dbt_utils` + `dbt_expectations`), `.sqlfluff`, VSCode,
  modelo de referencia `stg_ranchos__animales` con el nivel mínimo de
  tests DAMA exigido (ver `docs/dama_governance.md` sección 1), `git init`
  + primer commit + repo en GitHub.
- **Migración histórica completa — hecha (2026-07-21).** Decisión
  confirmada con el usuario: `ranchos-7c313` sigue siendo la fuente
  operacional intocada (las Cloud Functions de `ranchos--app` NO se
  tocaron, ni su destino de sync ni ningún deploy); `alba-analytics-
  ganaderia` es una RÉPLICA analítica separada. Dataset `ranchos` creado
  (ubicación `US`, igual que el origen) y las 19 tablas
  (`tb_dim_*`/`tb_fact_*`) copiadas tabla por tabla vía `bq cp -f --sync`
  cross-project — conteos de filas verificados idénticos en ambos lados
  tras la copia (ej. `tb_fact_transacciones_financieras` 1151/1151,
  `tb_dim_animales` 170/170).
- **Hallazgo antes de migrar — dataset `Ganaderia` no documentado, ya
  eliminado:** `alba-analytics-ganaderia` NO estaba vacío como asumía
  este archivo — tenía un dataset `Ganaderia` (mayúscula, distinto de
  `ranchos`) con una tabla `tb_fact_transacciones_financieras_old` (1103
  filas, coincidente con el backfill de Finanzas de la finca piloto) y una
  tabla externa `tb_stg_transacciones_sheets`, sin relación con este
  proyecto ni documentado en ningún CLAUDE.md. Confirmado con el usuario
  que era una prueba vieja — se borró por completo
  (`bq rm -r -f -d alba-analytics-ganaderia:Ganaderia`) antes de crear el
  dataset `ranchos` real, para no dejar basura de datos en el proyecto
  del DW.
- **2 discrepancias de esquema encontradas y corregidas al conectar por
  primera vez contra datos reales** (el modelo de referencia y
  `sources.yml` se habían escrito en base a lo documentado en
  `ranchos--app/CLAUDE.md`, no contra el esquema real verificado):
  1. `tb_dim_animales` NO tiene columna `foto_url` — el `ALTER TABLE`
     que el CLAUDE.md de `ranchos--app` documenta (PR #84) nunca se
     ejecutó en producción (confirmado además que
     `functions/src/index.ts` no referencia `foto_url` en ningún lado —
     no es un bug activo de sync, solo documentación desactualizada de
     ese repo, sin código nuevo esperando esa columna). Se quitó del
     `select` de `stg_ranchos__animales.sql`.
     **Resuelto en `ranchos--app` el 2026-07-23** (PR #109 de ese repo):
     `ALTER TABLE` + código de sync + backfill de los 84 animales con
     foto ya cargados, todo verificado en producción real (ver
     `ranchos--app/CLAUDE.md`). Este repo se puso al día el mismo día:
     `tb_dim_animales` se volvió a copiar completa
     (`bq cp -f --sync ranchos-7c313:ranchos.tb_dim_animales
     alba-analytics-ganaderia:ranchos.tb_dim_animales`, mismo método que
     la migración histórica original) — 170/170 filas, 84/84 con
     `foto_url`, verificado en ambos lados. `foto_url` volvió al
     `select` de `stg_ranchos__animales.sql` y a su documentación en
     `_ranchos__models.yml`; `dbt run` + `dbt test` (6/6) confirmados
     limpios contra la réplica actualizada.
  2. **Patrón de nombre de columna real, no `timestamp_registro` en
     todos lados:** las tablas DIM usan `fecha_creacion` (DATE); las
     FACT usan `timestamp_registro` (TIMESTAMP) — EXCEPTO
     `tb_fact_logs_actividad`, que usa `timestamp_evento`, y
     `tb_dim_fincas`, que usa `fecha_registro`. `sources.yml` tenía
     `loaded_at_field: timestamp_registro` mal puesto en `tb_dim_animales`
     (dim, no fact) — corregido a `fecha_creacion` — y en
     `tb_fact_logs_actividad` — corregido a `timestamp_evento`.
     Verificado con una query a
     `INFORMATION_SCHEMA.COLUMNS` contra las 19 tablas reales, no solo
     inferido. `stg_ranchos__animales.sql` y sus 6 tests DAMA corren y
     pasan contra los datos migrados reales (`dbt run` + `dbt test`
     limpios).
- **Actualización continua de la réplica (EL) — hecho (2026-07-24),
  1 vez al día (10pm hora de Panamá).** Arrancó 3x/día (8am/1pm/8pm) y
  pasó a una sola corrida nocturna el 2026-08-30 — ver "Cambio de
  frecuencia" más abajo. Arquitectura híbrida,
  4 piezas en `alba-analytics-ganaderia` (proyecto del DW, ninguna toca
  `ranchos--app`):
  1. **Transfer config nativo** (BigQuery Data Transfer Service,
     `data_source=cross_region_copy`, "Dataset Copy") —
     `projects/<PROJECT_NUMBER>/locations/us/transferConfigs/<TRANSFER_CONFIG_ID>`
     (valor real fuera del repo).
     `overwrite_destination_table: true` (WRITE_TRUNCATE por tabla —
     necesario porque las fact tables versionan filas existentes en vez
     de solo agregar; una copia incremental de "solo filas nuevas"
     perdería las correcciones Activo→Corregido). `no_auto_scheduling`
     activado — el schedule interno de este transfer type tiene un
     **mínimo de 12 horas** (`minimumScheduleInterval: 43200s`,
     confirmado contra la API real, no documentado en ningún lado) que
     no alcanzaba para las 3 corridas diarias originales, así que el
     disparo real no usa el scheduler propio del transfer. Con la
     frecuencia actual (1x/día) ese mínimo ya no sería un obstáculo,
     pero se conserva el Workflow porque además resuelve el
     `requestedRunTime` dinámico (ver punto 2) y encadena el `dbt
     build` posterior.
  2. **Workflow `dw-trigger-el-transfer`** (`us-central1`, fuente
     versionada en [`infra/workflows/trigger_el_transfer.yaml`](infra/workflows/trigger_el_transfer.yaml)) —
     única pieza de lógica "propia" de todo el pipeline, y mínima: la
     API `startManualRuns` exige un `requestedRunTime` explícito (no
     acepta body vacío = "correlo ahora", confirmado empíricamente), y
     ese timestamp tiene que ser dinámico en cada disparo — un HTTP
     target de Cloud Scheduler no puede generarlo solo (body estático).
     El Workflow calcula `time.format(sys.now())` y llama a
     `startManualRuns`. Corre como la service account
     `dw-transfer-runner`, con un **rol IAM custom mínimo** (`dwTransferRunner`, solo
     `bigquery.transfers.get`+`bigquery.transfers.update` — no existe un
     rol predefinido más angosto que `roles/bigquery.admin` para esto,
     confirmado revisando permisos incluidos de los roles predefinidos).
  3. **Cloud Scheduler `dw-el-transfer-diario`** (`us-central1`,
     cron `0 22 * * *`, `--time-zone=America/Panama`) — llama a
     `workflowexecutions.googleapis.com` para ejecutar el Workflow,
     usando OAuth con la service account
     `dw-scheduler-invoker`
     (`roles/workflows.invoker` a nivel proyecto — la API no tiene un
     comando `gcloud workflows add-iam-policy-binding` para scopearlo
     solo a este Workflow).
  - **Cambio de frecuencia: de 3x/día a 1x/día a las 10pm (2026-08-30).**
    El pipeline arrancó corriendo 8am/1pm/8pm, o sea en pleno horario de
    captura de datos en el campo. Eso producía fallos transitorios
    recurrentes del test de reconciliación: `raw` quedaba unos registros
    atrás de `ranchos-7c313` simplemente porque alguien estaba cargando
    datos en la app en ese mismo momento. **Evidencia concreta:** la
    corrida del 2026-08-29 1pm terminó `PASS=446 ERROR=1`, y el único
    error fue exactamente ese test sobre `tb_fact_logs_actividad`
    (`Got 1 result`); la de las 8pm del mismo día pasó limpia. Mismo
    patrón que el falso positivo de `dw-dbt-build-dnxjp` documentado en
    `docs/incidente_dbt_scratch_prod_y_timeout.md`.
    A las 10pm ya no hay captura activa, así que la clase entera de
    fallos desaparece. Beneficio secundario: ahora que las métricas de
    Elementary bucketean por día, 3 corridas diarias metían ruido
    intradía en una serie diaria — con una sola queda un punto por
    bucket. Y el costo baja a un tercio.
    **Lo que se paga a cambio:** la frescura cae a 1x/día (lo capturado a
    las 9am no llega a BI hasta esa noche — aceptable para el ritmo de
    una finca, donde las métricas se mueven por días y no por horas), y
    sobre todo **se pierde la auto-curación**: antes una corrida fallida
    se arreglaba sola con la siguiente 5 horas después; ahora un fallo
    significa 24 horas de datos viejos, así que la alarma de la Fase 6
    pasa a ser la única red.
    El job viejo (`dw-el-transfer-3x-diario`) se recreó con el nombre
    correcto en vez de solo editarle el cron — su nombre habría quedado
    mintiendo. Se verificaron los 8 campos de configuración del nuevo
    contra el viejo (`attemptDeadline`, `retryConfig`, `timeZone`,
    `state`, y los 4 de `httpTarget`) antes de borrar el original.
  - **APIs habilitadas como parte de este trabajo:** `iam`,
    `cloudscheduler`, `workflows`, `workflowexecutions` (`bigquery`/
    `bigquerydatatransfer` ya estaban habilitadas en ambos proyectos
    desde antes).
  - **Gotcha reproducible — demora de propagación de IAM:** tanto el
    primer intento de ejecución del Workflow (`IAM permission denied`
    pese al binding ya existente) como el primer disparo real de Cloud
    Scheduler fallaron en silencio por este motivo — un `add-iam-policy-
    binding` recién creado puede tardar ~1-2 min en propagarse antes de
    que el permiso sea efectivo. Ambos casos se resolvieron solos al
    reintentar sin cambiar nada. Si se vuelve a tocar IAM de estos
    recursos, esperar antes de asumir que algo está mal configurado.
  - **Verificado de punta a punta, 2 veces:** ejecución manual del
    Workflow (`gcloud workflows execute`) y disparo real del Cloud
    Scheduler job (`gcloud scheduler jobs run`) — ambos completaron
    `SUCCEEDED` en Workflow, `SUCCEEDED` en el transfer run de BigQuery,
    y con conteos de filas que subieron respecto al snapshot original
    (ej. `tb_fact_transacciones_financieras` 1151→1157), confirmando que
    trae datos reales de producción, no una copia estática.
  - **Hallazgo durante la verificación, sin acción requerida:** al
    revisar el dataset después de la primera corrida automática
    aparecieron 3 vistas (`VS_001_VENTA_LECHE`,
    `VS_002_TRANSACCION_FINANCIERA_AGRUPADA`,
    `VS_OO3_TRANSACCION_FINANCIERA_DIARIA`) no declaradas en
    `sources.yml` ni traídas por la copia (confirmado que no existen en
    `ranchos-7c313:ranchos`, el dataset origen). El usuario confirmó que
    las creó él mismo directo en BigQuery Console, prototipando reportes
    de Leche/Finanzas — no son parte del pipeline dbt todavía. Confirmado
    además, con una corrida real ya ejecutada, que `overwrite_destination_table`
    NO borra objetos del destino que no existen en el origen (solo
    sobreescribe por nombre coincidente) — estas 3 vistas sobrevivieron
    la corrida automática sin problema.
- **Ningún modelo de `marts/`/`reporting/` existe todavía** — solo el
  scaffold de carpetas (`.gitkeep`/config en `dbt_project.yml`). Ya no
  hay ningún bloqueante técnico para empezar a construirlos.
- **Especificación conceptual de DW por capas — Fases 0 y 2 completas
  (2026-08-13).** El usuario compartió un documento de especificación
  externo (no un pedido puntual) con un plan completo: Fase 0
  (inspección, sin código) → Fase 1 (nomenclatura, Punto de Control 1) →
  Fase 2 (arquitectura de capas) → Fase 3 (reglas de staging) → Fase 4
  (modelo dimensional, Punto de Control 2: 1 solo hecho de punta a
  punta antes de replicar el patrón) → Fase 5 (calidad) → Fase 6
  (alarmas) → Fase 7 (ML) → Fase 8 (optimización/costo). Regla del
  propio documento: cuando choca con una convención ya establecida de
  este proyecto, gana el proyecto — se reporta, no se resuelve en
  silencio.
  - **Fase 0** ([`docs/fase0_inspeccion.md`](docs/fase0_inspeccion.md)):
    inspección completa contra código real (no contra lo documentado en
    `ranchos--app/CLAUDE.md`, que ya demostró tener desfasajes — ver
    hallazgo de `foto_url` arriba). Hallazgos que cambian el resto del
    plan: (1) el pipeline de replicación NO es un patrón changelog/CDC
    — es DML con versionado (`estado_registro`) ya resuelto en origen,
    así que buena parte de la Fase 3 del documento (dedupe de
    changelog) no aplica tal cual; (2) el dinero NO son enteros en
    centavos como asume el documento — es `NUMERIC`/float, decisión ya
    tomada explícitamente en este proyecto (ver Insumos) — se mantiene
    `NUMERIC`, gana el proyecto; (3) **no hay `serverTimestamp()` en
    ningún lado de `ranchos--app`** — `timestamp_registro`/
    `fecha_creacion` se asignan con el reloj del DISPOSITIVO cliente,
    no del servidor, aunque el servidor sí tiene `context.timestamp`
    disponible y sin usar (solo como fallback que nunca se activa). No
    bloquea nada hoy; si se llega a la Fase 7 (ML), es un riesgo real
    de fuga temporal para capturas offline — requeriría un cambio
    aditivo en `functions/src/index.ts` de `ranchos--app`, con
    confirmación explícita cuando llegue el momento; (4) el dataset
    origen creció de 19 a 26 tablas desde la migración inicial (módulo
    de Insumos + catálogos nuevos de Hato); (5) 4 vistas (`VS_*`)
    creadas a mano en BigQuery Console, consumo real preexistente sin
    documentar.
  - **Fase 1** (Punto de Control 1, aprobado sin cambios): nomenclatura
    — español para negocio + inglés para prefijos técnicos, `snake_case`
    preservado 1:1 (Firestore ya usa snake_case acá, no hay conversión
    que hacer), prefijos dbt estándar (`stg_`/`int_`/`dim_`/`fct_`) ya
    en uso, singular en dims/facts (`dim_animal`, no `dim_animales`).
  - **Fase 2** ([`docs/fase2_arquitectura.md`](docs/fase2_arquitectura.md)):
    arquitectura de 5 capas + transversal aplicada (ver "Arquitectura de
    capas" arriba). Decisiones concretas: `ranchos` se mantiene como
    nombre de L0 sin rename (evita recrear el pipeline EL sin
    beneficio); se agregó el dominio `insumos` a `marts`/`reporting`
    (no existía en el scaffold original, el módulo es posterior); se
    agregó el dataset `rpt_ranchos` para L4 (corrige un hueco de mi
    propia propuesta de nomenclatura de la Fase 1, que lo había
    mezclado sin querer dentro de `marts_ranchos`); `dama_governance.md`
    sección 5 actualizada — BI se conecta a `rpt_ranchos` (L4), nunca a
    `marts_ranchos` (L3) directo. `sources.yml` reescrito con las 26
    tablas reales (de paso se corrigió `tb_dim_fincas`, que había
    quedado con el `loaded_at_field` mal puesto desde la sesión de
    migración anterior pese a estar identificado como excepción).
    Confirmado (no ejecutado, porque ya era así): la separación
    "proyecto de ingesta vs. proyecto de warehouse" que asume el
    documento no aplica tal cual acá — solo hay 2 proyectos GCP
    (`ranchos-7c313` operacional, `alba-analytics-ganaderia`
    analítico), y L0 ya vive en el proyecto de warehouse. Se recomendó
    explícitamente NO crear un tercer proyecto de "solo ingesta" — sin
    beneficio de gobierno real a este volumen/equipo de 1 persona.
  - **Fases 3-4, Punto de Control 2 — completo (2026-08-13)**
    ([`docs/checkpoint2_movimientos_insumos.md`](docs/checkpoint2_movimientos_insumos.md)):
    `movimientos_insumos` de punta a punta — staging (3 modelos) →
    snapshot SCD2 de `dim_insumo` (`snapshots/snapshot_insumo.sql`,
    estrategia `check` sobre categoria/presentacion/estado, no
    `timestamp`, porque no hay un campo confiable de última
    actualización — ver hallazgo de Fase 0) → intermediate (conforma
    cada movimiento con la versión de insumo vigente AL MOMENTO, no la
    actual) → `dim_finca`/`dim_fecha` (conformadas, `marts/comun/`) +
    `dim_insumo`/`fct_movimiento_insumo` (`marts/insumos/`) → 1 vista de
    reportería (`rpt_movimientos_insumo_recientes`). `dbt build`
    completo: 69/69 tests. Se agregó el dominio `comun` (dimensiones
    compartidas por más de un dominio de negocio) a `dbt_project.yml` y
    `dama_governance.md`, no contemplado en la Fase 2 original.
    - **2 problemas reales de datos encontrados y corregidos, no bugs de
      sintaxis:** (1) 20 filas huérfanas en producción real —
      `finca_asociada` con valores `TEST-DEBUG-*`/`TEST-VERIFICACION-*`,
      residuos de sesiones de verificación de `ranchos--app` nunca
      limpiados del todo (coincide con hallazgos previos ya documentados
      en el CLAUDE.md de ese repo) — excluidos en `staging/` con un
      filtro documentado, sin tocar `ranchos-7c313`; (2) el join
      punto-en-el-tiempo del intermediate no matcheaba NINGÚN movimiento
      real la primera vez, porque `dbt snapshot` no tiene histórico
      retroactivo — su primera corrida asigna `dbt_valid_from = ahora` a
      TODAS las versiones, y los 89 movimientos reales del proyecto son
      anteriores a esa corrida. Se detectó porque se verificaron los
      datos reales de la vista final (no solo que los tests pasaran) y
      salían con `insumo_nombre`/`categoria` vacíos — corregido con un
      fallback a la versión más antigua conocida del insumo cuando no
      hay coincidencia exacta de vigencia.
  - **Patrón replicado a los 4 dominios restantes — completo (2026-08-13):**
    Finanzas ([PR #4](https://github.com/josealba507/ranchos-dw/pull/4)),
    Leche ([PR #5](https://github.com/josealba507/ranchos-dw/pull/5)),
    Hato ([PR #6](https://github.com/josealba507/ranchos-dw/pull/6)),
    Veterinaria ([PR #7](https://github.com/josealba507/ranchos-dw/pull/7)).
    `dbt build` del proyecto completo: **322/322 tests, 0 errores** — 5
    dominios, 3 dimensiones con SCD2 (insumo, animal, lote), 26 tablas
    fuente cubiertas.
    - **Finanzas/Leche referencian la finca por `id_finca`, no
      `finca_asociada`** — a diferencia de Hato/Veterinaria/Insumos, otra
      inconsistencia de nombres de columna entre tablas del proyecto
      operacional (ver `docs/fase0_inspeccion.md`).
    - **`macros/filtros_datos_prueba.sql`** centraliza la exclusión de
      datos de prueba de sesiones de verificación de `ranchos--app` que
      quedaron en producción — 2 macros (por `finca_asociada`/prefijo
      `TEST-`, y por `id_finca`/lista explícita). Un caso
      (`finca_trebol`, 4 transacciones con apariencia 100% real: canal
      `Web-App-Online`, montos reales) se investigó a fondo antes de
      confirmarlo como dato de prueba con el usuario, no producción real
      sin sincronizar.
    - **Hallazgo real más importante de esta ronda — mojibake en
      `tb_fact_palpamientos.resultado` y `tb_fact_pesaje_leche.ordeno`
      (RESUELTO en el origen, octubre 2026):** 192/234 filas de
      `resultado` y 53/128 de `ordeno` en producción real tenían UTF-8 mal
      re-codificado ("PreÃ±ada" en vez de "Preñada", "MaÃ±ana" en vez de
      "Mañana"), así que cualquier agregación trataba el mismo valor de
      negocio como 2 distintos. Se normalizó primero en staging con una
      macro (`macros/normalizar_mojibake.sql`, ya eliminada). La causa
      real NO era el backfill hacia Firestore (Firestore nunca tuvo el
      problema): fue `bq query` leyendo el SQL por stdin en Windows, en
      las reconciliaciones históricas. Se corrigieron 486 filas en 7
      columnas de 4 tablas de `ranchos-7c313` (ver "Reparación del DW" en
      el CLAUDE.md de `ranchos--app`, PR #158) y la macro se quitó:
      verificado sobre la copia que alimenta a dbt que su expresión ya no
      cambiaba ninguna fila (0 de 292 en `resultado`, 0 de 128 en
      `ordeno`).
    - **Dominio Hato — 2 dimensiones historizadas SCD2**
      (`snapshot_animal`/`snapshot_lote`), tal como pide explícitamente
      la Fase 4 del documento para "Animal" y "Lote / hato".
      `dim_categoria_animal`/`dim_motivo_salida`/`dim_veterinario`/
      `dim_medicina`/`dim_motivo_tratamiento`/`dim_catalogo_finanzas`
      quedaron sin historización — el documento no las nombra
      explícitamente para SCD2, a diferencia de animal/lote/insumo.
    - **`tb_fact_salidas` está vacía en producción real** (0 filas) —
      `rpt_salidas_recientes` no tiene datos todavía, no es un bug.
    - **Sin enriquecimiento punto-en-el-tiempo en `fct_parto`/
      `fct_salida`** (a diferencia de `fct_movimiento_insumo` del
      Checkpoint 2) — decisión de alcance explícita, documentada en cada
      PR, no hay caso de negocio que lo requiera todavía.

## Preparación del repo como pieza pública de portfolio (2026-08-23, PRs #15-#22)

El repo pasó a ser público como caso de estudio. Se ejecutó en fases, con
revisión del diff y confirmación explícita antes de cada commit.

- **Anonimización + endurecimiento** ([PR #16]): rutas locales, URL de
  producción y el nombre real de la finca piloto salieron de `CLAUDE.md`.
  El caso interesante fue `infra/workflows/trigger_el_transfer.yaml`: el
  `transfer_config` estaba como literal, pero **ese archivo es infra viva,
  no documentación** — anonimizarlo a ciegas habría roto la sync 3x/día.
  Se resolvió moviéndolo a **Secret Manager** (`http.get` a
  `secretmanager.googleapis.com` + `base64.decode`/`text.decode`), o sea
  endurecimiento real en vez de un placeholder. De paso se corrigió que
  `sys.log` usa el argumento `json:`, no `json_payload:`, y hubo que darle
  `roles/logging.logWriter` a `dw-transfer-runner` (faltaba, la primera
  corrida de verificación falló con 403).
- **README en inglés** ([PR #17]) para alguien evaluando el proyecto en 2
  minutos; el contenido operativo se movió a
  [`docs/setup.md`](docs/setup.md).
- **Bio del desarrollador quitada de `CLAUDE.md`** ([PR #18]) — decisión
  explícita de sacarla del todo, no reformularla.
- **CI en GitHub Actions** ([PR #19]): solo `dbt parse`. `sqlfluff lint`
  quedó FUERA a propósito y esto se verificó empíricamente antes de
  proponerlo, deshabilitando ADC en local para simular un runner limpio:
  el templater `dbt` de sqlfluff necesita conexión real a BigQuery
  (`adapter.set_relations_cache()`), a diferencia de `dbt parse` que
  compila el proyecto entero sin tocar el warehouse. Como el repo es
  público, no se guarda un service account como secret solo para lintear.
- **Particionado + clustering** ([PR #20]) en las 10 fact tables de
  `marts`, con los tipos verificados contra `INFORMATION_SCHEMA` real y
  el resultado confirmado con `bq show`, no asumido.
- **Unit tests nativos de dbt** ([PR #21]) sobre
  `int_movimientos_insumos_con_insumo_historico` — el punto más frágil
  del proyecto (el fallback point-in-time). Verificados con control
  negativo: se rompió el valor esperado a propósito, se confirmó que el
  test fallaba, y recién ahí se revirtió. **Estos unit tests causaron
  después un incidente de producción** (ver la sección siguiente):
  necesitan un dataset "scratch" por target, y solo se creó el de `dev`.
- **Catálogo de datos publicado** ([PR #22]) en
  https://josealba507.github.io/ranchos-dw/ vía `dbt docs generate` +
  rama huérfana `gh-pages` (`git worktree add --orphan`, para no ensuciar
  el working tree de `main`). GitHub Pages se autoconfiguró con solo
  pushear la rama. La regeneración es manual a propósito — automatizarla
  dentro del Cloud Build acoplaría documentación best-effort al pipeline
  crítico.

**Nota sobre las cifras públicas del README:** `dbt` reporta "82 models",
pero **30 de esos son modelos del paquete Elementary**, no escritos acá —
los propios son 52 (20 staging + 1 intermediate + 21 marts + 10
reporting) + 3 snapshots. Los data tests bajaron de 373 a **359** con el
fix de Elementary. Al tocar esos números en el README, usar los reales
verificados con `dbt ls --output path`, no el total crudo de `dbt ls`.
**Al 2026-12-29** (main en el PR #39): 59 modelos propios (20 staging + 1
intermediate + 21 marts + 17 reporting), 3 snapshots, 417 data tests
(353 `error`, 64 `warn`) y 7 unit tests.
**Al 2027-01-01** (main en el PR #43, con `dbt ls`): 67 modelos propios
(24 staging + 1 intermediate + 23 marts + 19 reporting), 3 snapshots, 492
data tests (423 `error`, 69 `warn`), 10 unit tests y 30 tablas fuente.

## Incidente de producción: `dw-dbt-build` fallando en cada corrida (2026-08-23/24, PRs #23-#25)

Detalle completo en
[`docs/incidente_dbt_scratch_prod_y_timeout.md`](docs/incidente_dbt_scratch_prod_y_timeout.md).
Disparado por una alerta REAL de Cloud Monitoring (la alarma de la Fase 6
funcionando de verdad, no una prueba forzada). **Tres** causas raíz
distintas, no la que parecía:

1. **Faltaba el dataset `dbt_scratch` para el target `prod`.** Los unit
   tests del PR #21 se verificaron solo contra `dev`, así que solo se
   creó `dev_dbt_scratch`. Cada corrida programada venía fallando desde
   ese merge. Lección: un unit test verificado únicamente en `dev` puede
   traer requisitos de infraestructura que `prod` no tiene.
2. **El timeout del Cloud Run Job (1800s) quedó corto** frente al runtime
   real, que había crecido. Subido a 3600s.
3. **La de fondo: `all_columns_anomalies` se declaraba sin
   `timestamp_column`**, a diferencia de `volume_anomalies`/
   `freshness_anomalies` en las mismas 26 tablas. Sin esa columna
   Elementary usa cada EJECUCIÓN del test como bucket de la serie, así
   que el costo crecía con la cantidad de CORRIDAS (3/día), no con los
   días. Confirmado comparando buckets reales en
   `data_monitoring_metrics`. Se corrigió agregando `timestamp_column` en
   las 12 tablas fact y sacando el test de las 14 dim (catálogos chicos
   editados in-place, sin serie temporal de columnas que analizar).

**Resultado medido en producción** (`dw-dbt-build-n5f8m`, primera corrida
post-deploy con el Workflow completo): hook `on-run-end` 1439s → **283s
(5.1x)**, build total 1947s → **650s**, Job completo 34m17s → **13m13s**,
`PASS=447 WARN=0 ERROR=0`. `test_result_rows` pasó de ~43.500 filas por
corrida a 2.520 (17x). El costo ahora está atado a `days_back` en días,
así que se estabiliza solo.

**Reglas que dejó este incidente:**

- **`all_columns_anomalies`: siempre con `timestamp_column`, y solo en
  tablas fact.** Documentado en el propio `_ranchos__sources.yml`.
- **Para verificar el pipeline, disparar el Workflow completo
  (`gcloud workflows execute dw-trigger-el-transfer`), NO el Job directo.**
  Ejecutar `gcloud run jobs execute dw-dbt-build` se saltea la sync EL
  previa y dispara un falso positivo del test de reconciliación (raw
  queda atrás de la fuente operacional real). Ya pasó una vez.
- **El Job ya no corre `dbt build` completo cada noche (2026-12-31).**
  `orquestacion/correr.py` compara las tablas crudas con
  `metadata_ranchos.ctl_catalogo_raw` y corre solo lo que cambió;
  completo los domingos, tras un cambio de código o con
  `FORZAR_COMPLETO=true`. Ver
  [`docs/fase_carga_selectiva.md`](docs/fase_carga_selectiva.md).
- **El trigger de Cloud Build es REGIONAL** (`us-central1`).
  `gcloud builds list` sin `--region` devuelve cero y da la falsa
  impresión de que no existe. El `cloudbuild.yaml` incluye un paso
  `deploy` que hace `gcloud run jobs update` con el SHA nuevo, así que
  tras un merge a `main` no hace falta ningún paso manual.
- **Antes de borrar datos en producción, verificar que no haya un job en
  vuelo** — y que lo que parece basura no sea su estado de trabajo. Al
  purgar los datos acumulados por la mala configuración (749 MB de
  `test_result_rows` + 44.712 filas con bucketing roto, ambos confirmados
  con el usuario antes), había una corrida programada corriendo, y las
  157 tablas `__tmp_` que parecían restos abandonados eran su estado en
  vuelo (Elementary las limpia sola; quedaron en 0 al terminar).
- **El runbook de la alerta tenía un comando roto** (`gcloud workflows
  executions list --workflow=X`; `WORKFLOW` es posicional). Nunca se había
  ejecutado hasta este incidente real. Corregido en el JSON versionado y
  en la alert policy viva en GCP.

## Barrida de tablas nuevas — `scripts/detectar_tablas_nuevas.py`

La réplica EL copia el dataset completo, así que una tabla nueva de
`ranchos--app` aparece sola en `ranchos`; pero declararla como source es
MANUAL, y hasta que se haga vive en el warehouse sin ningún test de
calidad, sin freshness y sin reconciliación. El script compara el dataset
raw contra `_ranchos__sources.yml` en ambas direcciones y emite el bloque
YAML sugerido para lo que falte, con la columna de tiempo verificada
contra `INFORMATION_SCHEMA` y respetando la regla de
`all_columns_anomalies` de arriba.

Solo lee — nunca modifica el YAML ni BigQuery. **No corre dentro del
pipeline a propósito:** el pipeline debe fallar por problemas de datos, no
por una tabla nueva que todavía nadie tuvo tiempo de modelar. Correrlo
cuando se sepa que se agregaron tablas al sistema operacional.

Estado al crearlo: 30 objetos en el dataset, 26 declarados — los 4
faltantes son `VS_*`, vistas legacy pre-dbt que el script ignora por
defecto. Las 26 tablas reales están 100% cubiertas.

## Indicadores de costo del ordeño (dominio `costos`, 2027-01-01, PR pendiente)
Pedido del usuario: pasar al DW su hoja ANALISIS_COSTOS_ORDEÑO. Las variables
(precio, presentación, uso mensual, desde cuándo rige) se capturan en
`ranchos--app` (tile Variables de Indicadores, tabla append-only
`tb_fact_variables_indicadores`) y TODO el cálculo vive acá:

- `fct_costo_variable_diario` (L3, finca × día × variable): base técnica,
  no un indicador. La versión que regía cada día y su costo diario =
  precio × uso_mensual ÷ `dias_por_mes_costos`, ÷ presentación solo si
  `unidad_uso = 'unidad'`.
- `fct_indicador_costo_periodo` (L3, finca × corte). **Los indicadores NO
  son diarios (decisión del usuario, 1-ene-2027):** corte 'Semanal' cada
  lunes (cómo va el mes, del día 1 al domingo anterior) y 'Mensual' (mes
  anterior completo). Costo diario promedio y acumulado, vacas en ordeño
  promedio y al corte, leche por día = litros entregados ÷ días (la
  recolectora pasa cada 2 días, una entrega son dos días de leche), precio
  neto ponderado de las liquidaciones del período (si no hay, los últimos
  `dias_ventana_precio_leche` días), litros mínimos de la finca y por vaca
  (promedio y al corte), meta, ingreso cobrado y margen del período. Se
  reconstruye completa en cada corrida.
- `rpt_metrica_costo_operativo` (L4): lo mismo con finca, mes y redondeo.
- Sources nuevos: `tb_fact_entrega_leche` (OJO: su `id_finca` es el id real
  de Firestore, no el slug — se une por `finca_asociada`),
  `tb_fact_vacas_ordeno` y `tb_fact_variables_indicadores`.
- Validado contra producción el 1-ene-2027 con la misma lógica en una
  consulta de solo lectura (los 27 rubros como CTE; Pastillas de Cloro 1 al
  mes y CMT cada 2 meses, como confirmó el usuario): diciembre $279.34/día,
  $8,659.43 en el mes, 47.4 vacas en promedio, $0.6713 neto → 416.1 L
  mínimos por día, 8.78 L por vaca (10.40 con las 40 de hoy). El corte del
  lunes 28-dic da 571 L por día entregados. `dbt build` no se corrió acá
  (instalar dbt necesita permiso); CI corre `dbt parse`.
- **Candado de entregas:** `entregas_completas` / `dias_sin_entrega` en el
  corte: cada entrega cubre su día y los `dias_cubiertos_por_entrega - 1`
  anteriores (la recolectora pasa cada 2 días).
- **Reporte por correo (`reports/costos/`, Cloud Run Job `reporte-costos`):**
  el día 5 manda el cierre del mes anterior solo si las entregas están
  completas y no se confirmó ya a mano; la app puede pedir un cierre
  confirmado o un reporte a demanda (`tb_fact_solicitudes_reporte` →
  `rpt_cierres_mes_confirmados`; la Cloud Function de la app ejecuta el job
  con argumentos). Despliegue en `reports/costos/README.md`.
- **Orden de despliegue:** primero la app (crear las tablas, deploy, carga
  inicial), después la copia nocturna a esta réplica, y recién ahí merge de
  este PR — los sources y la reconciliación esperan las tablas nuevas. El
  job del reporte se despliega después del merge, cuando las vistas existan.

## Prioridades actuales

Reorganizado el 2026-08-19 en Completado/Pendiente — la lista numerada
única se había vuelto difícil de leer tras varias rondas de PRs (ítems
hechos y pendientes intercalados). Detalle completo de cada uno en su
doc dedicado (`docs/fase*.md`); acá solo el resumen + el porqué.

### Completado
1. ~~Migración de datos~~ — histórico completo + actualización continua
   1x/día (ver "Estado actual" arriba).
2. ~~Fases 0-4 del documento de especificación~~ (2026-08-13) —
   arquitectura completa de 5 capas, patrón replicado a los 5 dominios
   de negocio (finanzas/leche/hato/veterinaria/insumos).
3. ~~Fase 5 — calidad de datos, completa~~ (2026-08-13). Las 4
   dimensiones que hacía falta implementar de punta a punta, cada una
   con su propio hallazgo real (no solo "se agregó el test"):
   - **Reconciliación + freshness**
     ([`docs/fase5_reconciliacion_raw.md`](docs/fase5_reconciliacion_raw.md)):
     26 tests de conteo exacto `raw` vs. `ranchos_operacional` (la
     fuente real en `ranchos-7c313`, no una réplica) + `dbt source
     freshness` con 2 niveles de umbral (dims 14d/45d, facts 5d/14d) —
     encontrado y corregido un bug real de columnas `DATE` rompiendo el
     mecanismo de freshness de dbt-bigquery.
   - **Detección de anomalías**
     ([`docs/fase5_anomalias_elementary.md`](docs/fase5_anomalias_elementary.md)):
     paquete `elementary-data/elementary` sobre las 26 tablas de
     `sources.yml` — necesita historial acumulado de corridas regulares
     para detectar algo real, por eso dependía de que se automatizara
     dbt (ítem 4 abajo, ya resuelto). **Hoy son 64 tests, no los 78
     originales:** arrancó con 3 tests × 26 tablas, pero
     `all_columns_anomalies` salió de las 14 tablas dim en el fix de
     bucketing (ver el incidente más arriba), así que quedan 26
     `volume_anomalies` + 26 `freshness_anomalies` + 12
     `all_columns_anomalies` (solo fact).
   - **Exactitud** (ledger de Insumos vs. saldo cacheado,
     [`docs/fase5_exactitud_insumos.md`](docs/fase5_exactitud_insumos.md)):
     `tests/exactitud_existencia_insumo_vs_ledger.sql`, primera
     instancia real de esta dimensión (antes aspiracional en
     `dama_governance.md`).
   - **Consistencia del versionado** (octubre 2026):
     `tests/sin_huerfanos_versionado_fact.sql` falla si alguna de las 9
     tablas fact versionadas tiene un "huérfano" (`Corregido` sin
     `Activo`/`Anulado`). Lee el DW en vivo (`ranchos_operacional`), no la
     réplica raw; no depende de modelos, así que si falla no omite nada
     downstream — el Job termina en error y las filas quedan en
     `metadata_ranchos`. Es la red de seguridad del incidente de los 33
     huérfanos (ver CLAUDE.md de ranchos--app, "Reparación del DW"):
     reparar con `scripts/reparar-huerfanos-dw.js` de ese repo. Un
     falso positivo es posible solo si una corrección se está aplicando
     en el instante exacto del test, y se resuelve solo en la corrida
     siguiente.
   - **Consistency** ya estaba cubierta desde que se construyó cada
     dominio (tests `relationships` nativos) — no requirió trabajo
     nuevo. Con esto, ninguna fila de la tabla de dimensiones DAMA de
     `docs/dama_governance.md` quedó sin al menos un test real.
4. ~~Automatizar `dbt run`/`test`/`snapshot`~~ (2026-08-16,
   [`docs/fase_orquestacion_dbt.md`](docs/fase_orquestacion_dbt.md)) —
   `dbt build --target prod` corre en un Cloud Run Job
   (`dw-dbt-build`), disparado por el mismo Workflow de la sync EL,
   que ahora ESPERA (polling) a que la sync termine antes de disparar
   dbt en vez de correr en un momento arbitrario — resuelve de raíz el
   falso positivo transitorio de reconciliación que motivó esta tarea.
   Imagen reconstruida y redesplegada sola en cada push a `main`
   (Cloud Build trigger conectado a GitHub). Primera vez que el target
   `prod` corrió de verdad, verificado en producción real
   (`PASS=458 ERROR=0`).
5. ~~Fase 6 (alarmas técnicas)~~ (2026-08-18,
   [`docs/fase6_alarmas_tecnicas.md`](docs/fase6_alarmas_tecnicas.md))
   — email cuando el pipeline programado (Workflow o Cloud Run Job) no
   termina con éxito. Verificado con una falla forzada real (no solo
   config revisada) — incluyó un hallazgo de paso (`dbt --select` sin
   match NO cuenta como error para dbt, sale con código 0) — y
   confirmado por el usuario que los emails llegaron de verdad a la
   bandeja real. **La alarma ya se ganó el sueldo:** disparó sola ante
   una falla real (ver el incidente más arriba).
6. ~~Repo público como pieza de portfolio~~ (2026-08-23, PRs #15-#22) —
   ver la sección dedicada más arriba. Incluye 3 mejoras técnicas que
   valían por sí mismas, no solo cosméticas: particionado/clustering,
   unit tests nativos y el catálogo de datos publicado.
7. ~~Incidente de producción de `dw-dbt-build`~~ (2026-08-23/24, PRs
   #23-#25) — 3 causas raíz corregidas y verificadas end-to-end; el
   pipeline pasó de 34-35 min a 13m13s. Ver la sección dedicada.
8. ~~`dbt docs generate` como catálogo navegable~~ — hecho y **publicado**
   en https://josealba507.github.io/ranchos-dw/ (PR #22).
9. ~~Decidir si el proyecto necesita CI/CD propio~~ — decidido y hecho:
   GitHub Actions corriendo `dbt parse` en cada PR (PR #19). `dbt build`
   y `sqlfluff lint` quedan fuera por necesitar conexión real a BigQuery.

### Pendiente (sin fecha comprometida, orden sugerido no estricto)
1. **Fase 6 — alarmas de negocio.** Reverse ETL de alertas operativas
   calculadas en el DW (ej. preñeces atrasadas, insumo por agotarse)
   hacia una colección de Firestore que `ranchos--app` pueda leer.
   Ronda separada a propósito: necesita su propio diseño (qué alertas
   exactas, con qué frecuencia, qué colección/esquema en Firestore) y
   toca `ranchos--app`, con confirmación explícita cuando se retome —
   no arrancar sin que el usuario lo pida.
2. **Fase 7 (ML).** Bloqueada parcialmente: `timestamp_registro` no
   tiene `serverTimestamp()` real (ver "Estado actual" arriba) — hay
   que decidir primero si se acepta la aproximación actual como
   suficiente para features de ML, o si vale la pena pedir un cambio
   aditivo en `functions/src/index.ts` de `ranchos--app` antes de
   construir sobre eso.
3. **Fase 8 (optimización/costo).** Parcialmente hecho: particionado +
   clustering explícitos en las 10 fact tables de `marts` (PR #20).
   Falta evaluar vistas materializadas, policy tags sobre columnas de
   costo, y vistas autorizadas para L4.
4. ~~Decisión pendiente: corregir el mojibake de `resultado`/`ordeno` en
   el origen o normalizarlo en el warehouse~~ — **resuelta (octubre 2026):**
   se corrigió en el origen (`ranchos-7c313`) y la macro de staging se
   eliminó. Ver "Estado actual".
5. **Artefactos de Elementary que nadie consume, no bloqueante.** El
   pipeline sigue escribiendo `test_result_rows`/`dbt_run_results` para
   el reporte UI de Elementary, pero el CLI `edr` que lo genera no está
   instalado (`elementary-data` no está en `requirements.txt`) ni ningún
   modelo lee esas tablas. Se pueden apagar con `disable_tests_results`/
   `disable_run_results`; ahora que el volumen bajó 17x ya no es un costo
   relevante, así que también es válido dejarlos por si alguna vez se
   quiere levantar ese reporte.

## Cómo trabajar conmigo en este proyecto
Mismo criterio de colaboración que ya está establecido en `ranchos--app`
(mismo desarrollador, mismo estilo de trabajo):
- Soy el único desarrollador. Explicá el *por qué* de cada cambio, no solo
  el qué.
- Antes de tocar cualquier cosa que cruce a `ranchos--app` (permisos IAM,
  `functions/src/index.ts`, deploys de esa app) o que sea un
  DROP/ALTER/migración destructiva sobre `alba-analytics-ganaderia`,
  mostrame el cambio y esperá confirmación explícita — mismo nivel de
  cautela que ya rige en `ranchos--app` para producción.
- Commits pequeños y descriptivos. No mezclar refactors grandes con fixes.
- Nunca subir ni imprimir claves de servicio, API keys, ni archivos
  `.env`/`serviceAccountKey.json` — verificar que estén en `.gitignore`
  (ya cubierto, pero revalidar si se agrega algo nuevo que las use).
- Antes de crear un mart o modelo nuevo, aplicar como mínimo los 3 tests
  de `docs/dama_governance.md` sección 1 (`unique`+`not_null` en PK,
  `relationships` en cada FK) — no es opcional, es la regla dura del
  proyecto.
- Todo modelo debe usar `{{ ref(...) }}`/`{{ source(...) }}`, nunca un
  nombre de tabla crudo en un `FROM` — es lo que mantiene el grafo de
  lineage (`dbt docs generate`) confiable.

## Pendiente de definir (preguntar si hace falta)
- Herramienta de BI/reporting final (Looker Studio es la opción más
  natural por ser gratis y de Google, pero no está decidido) — recién
  relevante una vez existan marts reales para conectar.
