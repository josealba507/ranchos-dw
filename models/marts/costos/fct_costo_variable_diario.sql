-- Grano: una variable de costo del ordeño, por finca y por día.
--
-- Pasa a BigQuery la hoja ANALISIS_COSTOS_ORDEÑO del usuario: cada rubro
-- (filtros, salarios, alimento...) con su costo de UN día, usando la versión
-- de la variable que regía ESE día. La app guarda cada cambio de precio o
-- uso como una versión nueva con su vigente_desde (ledger inmutable, ver
-- stg_ranchos__variables_indicadores), así que cualquier día del pasado se
-- recalcula con los valores de entonces.
--
-- VERSIÓN QUE RIGE UN DÍA: la de vigente_desde más reciente <= ese día; a
-- igual vigente_desde gana la registrada después (una corrección del mismo
-- día). Si esa versión es 'Inactivo', la variable ese día no suma y no sale.
-- Mismo criterio que versionesVigentesIndicadores() de la app.
--
-- FÓRMULA (una sola; la hoja tenía tres, pero son esta con la unidad del uso
-- mensual explícita en unidad_uso):
--   costo_diario = precio × uso_mensual ÷ dias_por_mes_costos
--                  ÷ presentacion, solo si unidad_uso = 'unidad'
-- 'unidad': el uso se cuenta en unidades sueltas (Filtros: paquete de 60,
-- uso 60 filtros al mes). 'presentacion': se cuenta en presentaciones
-- completas (sacos de alimento, galones, un mes de salario o de luz).
--
-- RANGO DE DÍAS: desde la primera vigente_desde de cada finca hasta hoy en
-- Panamá (o la var fecha_corte_indicadores, que usan los unit tests para
-- que el resultado no dependa del día en que corren). Como es una tabla que
-- se reconstruye en cada corrida, ningún día se pierde si una noche falla.
{{
    config(
        partition_by={"field": "fecha", "data_type": "date", "granularity": "day"},
        cluster_by=["id_finca"]
    )
}}
{% set fecha_corte = var('fecha_corte_indicadores', none) %}

with variables as (

    select * from {{ ref('stg_ranchos__variables_indicadores') }}

),

inicio_por_finca as (

    select
        id_finca,
        min(vigente_desde) as primer_dia
    from variables
    group by id_finca

),

dias as (

    select
        inicio_por_finca.id_finca,
        fecha
    from inicio_por_finca
    cross join unnest(generate_date_array(
        inicio_por_finca.primer_dia,
        {% if fecha_corte %}date '{{ fecha_corte }}'{% else %}current_date('America/Panama'){% endif %}
    )) as fecha

),

version_del_dia as (

    select
        dias.id_finca,
        dias.fecha,
        variables.id_variable,
        variables.id_registro as id_registro_version,
        variables.nombre,
        variables.categoria,
        variables.precio,
        variables.presentacion,
        variables.unidad_uso,
        variables.uso_mensual,
        variables.vigente_desde,
        variables.estado
    from dias
    inner join variables
        on
            dias.id_finca = variables.id_finca
            and variables.vigente_desde <= dias.fecha
    qualify row_number() over (
        partition by dias.id_finca, dias.fecha, variables.id_variable
        order by
            variables.vigente_desde desc,
            variables.timestamp_registro desc,
            variables.id_registro desc
    ) = 1

)

select
    {{ dbt_utils.generate_surrogate_key(['id_finca', 'fecha', 'id_variable']) }} as id_costo_variable_diario,
    id_finca,
    fecha,
    id_variable,
    id_registro_version,
    nombre,
    categoria,
    case
        when categoria in ('Insumos', 'Mano de Obra', 'Administración') then 'Operativo'
        else 'Variable'
    end as grupo_costo,
    precio,
    presentacion,
    unidad_uso,
    uso_mensual,
    vigente_desde,
    precio * uso_mensual / {{ var('dias_por_mes_costos') }}
    / (case when unidad_uso = 'unidad' then presentacion else 1 end) as costo_diario

from version_del_dia
where estado = 'Activo'
