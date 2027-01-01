-- Grano: una finca por día.
--
-- La tabla de resultados de la hoja ANALISIS_COSTOS_ORDEÑO, un renglón por
-- día: lo que cuesta mantener el ordeño y cuánta leche hace falta para
-- cubrirlo. Es el histórico que pidió el usuario: como cada variable se
-- versiona con su vigente_desde, cada día se calcula con los precios, las
-- vacas y la leche de ESE día, y la tabla se reconstruye completa en cada
-- corrida (si una noche falla, al día siguiente ningún día queda vacío).
--
-- DE DÓNDE SALE CADA ENTRADA (todas "a la fecha": lo último que existía
-- ese día, nunca un dato posterior):
--   - Costos: fct_costo_variable_diario, sumado por categoría.
--   - Vacas en ordeño: el último conteo (stg_ranchos__vacas_ordeno) con
--     fecha_conteo <= el día.
--   - Última entrega: los litros de la última entrega diaria a la
--     recolectora (stg_ranchos__entrega_leche) con fecha <= el día. Esa
--     tabla guarda el id real de la finca en Firestore, no el slug, así que
--     se une a dim_finca por nombre (finca_asociada = nombre_finca).
--   - Precio del litro: promedio PONDERADO de lo que realmente pagó el
--     comprador (valor_entrega_neta ÷ litros_entrega, o sea después de
--     multas) en las liquidaciones de los últimos dias_ventana_precio_leche
--     días, incluido el día. Se usa el neto y no el bruto porque la pregunta
--     es cuánta leche cubre los costos con el dinero que de verdad entra.
--
-- FÓRMULAS (las de la hoja, con la corrección del usuario del 31-dic-2026:
-- el mínimo por vaca se divide entre las vacas EN ORDEÑO, no entre 50):
--   litros_minimos_finca    = costo_diario_total ÷ precio_promedio_litro
--   litros_minimos_por_vaca = litros_minimos_finca ÷ vacas_ordeno
--     (criterio para sacar una vaca del ordeño)
--   litros_meta_por_vaca    = litros_minimos_por_vaca + margen de ganancia
--     (la hoja suma 2 L; var litros_margen_ganancia_por_vaca)
-- Los litros por categoría (operativos, variables) reproducen el cuadro
-- TOTALES de la hoja. Todo con safe_divide: sin conteo de vacas o sin
-- liquidaciones en la ventana el indicador queda NULL, no en un error.
--
-- Validado contra la hoja: con los 27 rubros cargados (sin agujas), 40 vacas
-- y $0.68 el litro da $281.53/día, 414.01 L/día y 10.35 L por vaca.
{{
    config(
        partition_by={'field': 'fecha', 'data_type': 'date', 'granularity': 'day'},
        cluster_by=['id_finca']
    )
}}

with costos as (

    select
        id_finca,
        fecha,
        sum(if(categoria = 'Insumos', costo_diario, 0)) as costo_diario_insumos,
        sum(if(categoria = 'Mano de Obra', costo_diario, 0)) as costo_diario_mano_obra,
        sum(if(categoria = 'Administración', costo_diario, 0)) as costo_diario_administracion,
        sum(if(grupo_costo = 'Operativo', costo_diario, 0)) as costo_diario_operativo,
        sum(if(categoria = 'Terneros', costo_diario, 0)) as costo_diario_terneros,
        sum(if(categoria = 'Vacas', costo_diario, 0)) as costo_diario_vacas,
        sum(if(grupo_costo = 'Variable', costo_diario, 0)) as costo_diario_variable,
        sum(costo_diario) as costo_diario_total,
        count(*) as variables_activas
    from {{ ref('fct_costo_variable_diario') }}
    group by id_finca, fecha

),

vacas as (

    select * from {{ ref('stg_ranchos__vacas_ordeno') }}

),

entregas as (

    select
        dim_finca.id_finca,
        entrega.fecha_entrega,
        entrega.litros,
        entrega.timestamp_registro
    from {{ ref('stg_ranchos__entrega_leche') }} as entrega
    inner join {{ ref('dim_finca') }} as dim_finca
        on entrega.finca_asociada = dim_finca.nombre_finca

),

ventas as (

    select * from {{ ref('stg_ranchos__venta_leche') }}

),

con_vacas as (

    select
        costos.*,
        vacas.vacas_ordeno,
        vacas.fecha_conteo as fecha_conteo_vacas
    from costos
    left join vacas
        on
            costos.id_finca = vacas.id_finca
            and vacas.fecha_conteo <= costos.fecha
    qualify row_number() over (
        partition by costos.id_finca, costos.fecha
        order by vacas.fecha_conteo desc, vacas.timestamp_registro desc
    ) = 1

),

con_entrega as (

    select
        con_vacas.*,
        entregas.litros as litros_ultima_entrega,
        entregas.fecha_entrega as fecha_ultima_entrega
    from con_vacas
    left join entregas
        on
            con_vacas.id_finca = entregas.id_finca
            and entregas.fecha_entrega <= con_vacas.fecha
    qualify row_number() over (
        partition by con_vacas.id_finca, con_vacas.fecha
        order by entregas.fecha_entrega desc, entregas.timestamp_registro desc
    ) = 1

),

precio as (

    select
        costos.id_finca,
        costos.fecha,
        safe_divide(sum(ventas.valor_entrega_neta), sum(ventas.litros_entrega)) as precio_promedio_litro,
        count(ventas.id_registro) as liquidaciones_en_ventana
    from costos
    left join ventas
        on
            costos.id_finca = ventas.id_finca
            and ventas.fecha_pago <= costos.fecha
            and ventas.fecha_pago > date_sub(costos.fecha, interval {{ var('dias_ventana_precio_leche') }} day)
    group by costos.id_finca, costos.fecha

),

entradas as (

    select
        con_entrega.*,
        precio.precio_promedio_litro,
        precio.liquidaciones_en_ventana
    from con_entrega
    inner join precio
        on
            con_entrega.id_finca = precio.id_finca
            and con_entrega.fecha = precio.fecha

),

indicadores as (

    select
        *,
        safe_divide(costo_diario_total, vacas_ordeno) as costo_diario_por_vaca,
        safe_divide(litros_ultima_entrega, vacas_ordeno) as litros_promedio_por_vaca,
        safe_divide(costo_diario_operativo, precio_promedio_litro) as litros_minimos_operativos,
        safe_divide(costo_diario_variable, precio_promedio_litro) as litros_minimos_variables,
        safe_divide(costo_diario_total, precio_promedio_litro) as litros_minimos_finca,
        safe_divide(safe_divide(costo_diario_total, precio_promedio_litro), vacas_ordeno) as litros_minimos_por_vaca
    from entradas

)

select
    {{ dbt_utils.generate_surrogate_key(['id_finca', 'fecha']) }} as id_indicador_costo_diario,
    id_finca,
    fecha,

    -- Costos del día
    costo_diario_insumos,
    costo_diario_mano_obra,
    costo_diario_administracion,
    costo_diario_operativo,
    costo_diario_terneros,
    costo_diario_vacas,
    costo_diario_variable,
    costo_diario_total,
    variables_activas,

    -- Entradas tomadas de otros módulos, a la fecha
    vacas_ordeno,
    fecha_conteo_vacas,
    litros_ultima_entrega,
    fecha_ultima_entrega,
    precio_promedio_litro,
    liquidaciones_en_ventana,

    -- Indicadores
    costo_diario_por_vaca,
    litros_promedio_por_vaca,
    litros_minimos_operativos,
    litros_minimos_variables,
    litros_minimos_finca,
    litros_minimos_por_vaca,
    litros_minimos_por_vaca + {{ var('litros_margen_ganancia_por_vaca') }} as litros_meta_por_vaca,
    (litros_minimos_por_vaca + {{ var('litros_margen_ganancia_por_vaca') }}) * vacas_ordeno as litros_meta_finca,
    costo_diario_total as ingreso_diario_necesario,
    (litros_minimos_por_vaca + {{ var('litros_margen_ganancia_por_vaca') }})
    * vacas_ordeno * precio_promedio_litro as ingreso_diario_meta,
    litros_ultima_entrega * precio_promedio_litro as ingreso_diario_estimado,
    litros_ultima_entrega * precio_promedio_litro - costo_diario_total as margen_diario_estimado,
    litros_ultima_entrega >= litros_minimos_finca as cubre_costos

from indicadores
