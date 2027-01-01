-- Grano: una finca por SEMANA DE LIQUIDACIÓN (martes a lunes).
--
-- Cuadra los litros que la app registró día por día (módulo Entrega de
-- Leche, stg_ranchos__entrega_leche) contra los litros que el comprador
-- liquidó esa semana (fct_venta_leche). Pedido del usuario al crear el
-- módulo (31-dic-2026): comparar los litros diarios con cada liquidación.
--
-- Cómo se arma la semana:
--   - El comprador (Nevada) liquida semanas de MARTES a LUNES: la
--     liquidación pagada el 30-dic-2026 dice "SEMANA DEL 22-dic al 28-dic".
--     La semana se toma de var('dia_inicio_semana_liquidacion').
--   - Cada entrega diaria cae en la semana que contiene su fecha.
--   - Cada liquidación se asigna a la última semana completa que terminó
--     el día del pago o antes. Un pago en lunes cubre la semana que termina
--     ese mismo lunes; uno en martes, miércoles o viernes cubre la semana
--     que terminó el lunes anterior. Verificado el 1-ene-2027 contra
--     Ganadera Alba Guerra (105 semanas, 104 liquidaciones, dic-2024 a
--     dic-2026): 101 semanas cuadran exacto, 2 de ellas después del ajuste
--     de abajo.
--   - Si dos liquidaciones caen en la misma semana (pagos en días seguidos,
--     como el 17 y el 18-nov-2025), la segunda pasa a la semana siguiente y
--     semana_ajustada queda en true. Es una suposición: el cuadre de esa
--     semana hay que mirarlo a mano.
--
-- estado_cuadre:
--   - 'Cuadra': la diferencia está dentro de var('tolerancia_litros_cuadre').
--   - 'Diferencia': hay entregas y liquidación, pero no suman lo mismo.
--   - 'Pendiente de liquidación': hay entregas, todavía no hay pago, y la
--     semana terminó hace menos de var('dias_espera_liquidacion') días.
--   - 'Sin liquidación': hay entregas y pasó el plazo sin pago registrado.
--   - 'Sin entregas diarias': hay pago pero ningún día registrado en la app.
{{
    config(
        partition_by={'field': 'semana_inicio', 'data_type': 'date', 'granularity': 'month'},
        cluster_by=['id_finca']
    )
}}
{% set dia_semana = var('dia_inicio_semana_liquidacion') %}

with entregas as (

    select
        dim_finca.id_finca,
        date_trunc(entrega.fecha_entrega, week({{ dia_semana }})) as semana_inicio,
        sum(entrega.litros) as litros_diarios,
        count(*) as dias_con_entrega,
        min(entrega.fecha_entrega) as primera_entrega,
        max(entrega.fecha_entrega) as ultima_entrega
    from {{ ref('stg_ranchos__entrega_leche') }} as entrega
    inner join {{ ref('dim_finca') }} as dim_finca
        on entrega.finca_asociada = dim_finca.nombre_finca
    group by 1, 2

),

liquidaciones_candidatas as (

    select
        id_finca,
        id_registro,
        fecha_pago,
        litros_entrega,
        -- Última semana completa terminada el día del pago o antes.
        date_sub(
            date_trunc(date_add(fecha_pago, interval 1 day), week({{ dia_semana }})),
            interval 7 day
        ) as semana_candidata
    from {{ ref('fct_venta_leche') }}

),

liquidaciones as (

    select
        *,
        date_add(
            semana_candidata,
            interval 7 * (
                row_number() over (
                    partition by id_finca, semana_candidata
                    order by fecha_pago, id_registro
                ) - 1
            ) day
        ) as semana_inicio
    from liquidaciones_candidatas

),

liquidaciones_semana as (

    select
        id_finca,
        semana_inicio,
        count(*) as liquidaciones,
        string_agg(cast(fecha_pago as string), ', ' order by fecha_pago) as fechas_pago,
        sum(litros_entrega) as litros_liquidados,
        logical_or(semana_inicio != semana_candidata) as semana_ajustada
    from liquidaciones
    group by 1, 2

),

cuadre as (

    select
        coalesce(entregas.id_finca, liquidaciones_semana.id_finca) as id_finca,
        coalesce(entregas.semana_inicio, liquidaciones_semana.semana_inicio) as semana_inicio,
        entregas.dias_con_entrega,
        entregas.primera_entrega,
        entregas.ultima_entrega,
        entregas.litros_diarios,
        liquidaciones_semana.liquidaciones,
        liquidaciones_semana.fechas_pago,
        liquidaciones_semana.litros_liquidados,
        coalesce(liquidaciones_semana.semana_ajustada, false) as semana_ajustada
    from entregas
    full outer join liquidaciones_semana
        on
            entregas.id_finca = liquidaciones_semana.id_finca
            and entregas.semana_inicio = liquidaciones_semana.semana_inicio

)

select
    id_finca,
    semana_inicio,
    date_add(semana_inicio, interval 6 day) as semana_fin,
    coalesce(dias_con_entrega, 0) as dias_con_entrega,
    primera_entrega,
    ultima_entrega,
    litros_diarios,
    coalesce(liquidaciones, 0) as liquidaciones,
    fechas_pago,
    litros_liquidados,
    semana_ajustada,
    -- Positivo: el comprador liquidó más de lo registrado día por día.
    coalesce(litros_liquidados, 0) - coalesce(litros_diarios, 0) as diferencia_litros,
    case
        when litros_diarios is null then 'Sin entregas diarias'
        when litros_liquidados is null
            and date_add(semana_inicio, interval 6 + {{ var('dias_espera_liquidacion') }} day)
            >= current_date('America/Panama')
            then 'Pendiente de liquidación'
        when litros_liquidados is null then 'Sin liquidación'
        when abs(litros_liquidados - litros_diarios) <= {{ var('tolerancia_litros_cuadre') }} then 'Cuadra'
        else 'Diferencia'
    end as estado_cuadre
from cuadre
