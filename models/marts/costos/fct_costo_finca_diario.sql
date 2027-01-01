-- Grano: una finca por DÍA. Serie diaria para las gráficas del reporte de
-- costos (pedido del usuario del 1-ene-2027: "una vista del flujo diario de
-- los litros entregados en una grafica y de los litros minimos requeridos,
-- asi mismo con el promedio por vaca y el flujo de dinero").
--
-- Los cortes semanales y mensuales siguen en fct_indicador_costo_periodo;
-- esta tabla solo reparte por día lo que esa tabla resume, con las mismas
-- reglas:
--   - Leche del día: la recolectora pasa cada dias_cubiertos_por_entrega
--     días y cada entrega cubre su día y los anteriores, así que cada
--     entrega se reparte en partes iguales entre los días que cubre. Así lo
--     grafica el usuario en su hoja: la entrega de 1100 L del 3-dic da
--     550 L el 2 y 550 L el 3. Un día que ninguna entrega registrada cubre
--     queda en NULL (no en 0), para que la gráfica lo muestre como hueco y
--     no como un día sin leche.
--   - Vacas en ordeño: el último conteo con fecha <= el día.
--   - Costo del día: la suma de fct_costo_variable_diario.
--   - Cobrado: lo que pagó el comprador en liquidaciones con fecha de pago
--     ese día (valor_entrega_neta, después de multas).
-- Los días salen desde el primer día con costos de cada finca hasta hoy.
{{
    config(
        partition_by={'field': 'fecha', 'data_type': 'date', 'granularity': 'month'},
        cluster_by=['id_finca']
    )
}}
{% set dias_entrega = var('dias_cubiertos_por_entrega') %}

with costos_dia as (

    select
        id_finca,
        fecha,
        sum(costo_diario) as costo_diario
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
        entrega.litros
    from {{ ref('stg_ranchos__entrega_leche') }} as entrega
    inner join {{ ref('dim_finca') }} as dim_finca
        on entrega.finca_asociada = dim_finca.nombre_finca

),

ventas as (

    select * from {{ ref('stg_ranchos__venta_leche') }}

),

con_vacas as (

    select
        costos_dia.*,
        vacas.vacas_ordeno
    from costos_dia
    left join vacas
        on
            costos_dia.id_finca = vacas.id_finca
            and vacas.fecha_conteo <= costos_dia.fecha
    qualify row_number() over (
        partition by costos_dia.id_finca, costos_dia.fecha
        order by vacas.fecha_conteo desc, vacas.timestamp_registro desc
    ) = 1

),

leche_dia as (

    -- Cada día recibe su parte de las entregas que lo cubren: las de ese
    -- día y las de los dias_cubiertos_por_entrega - 1 días siguientes.
    select
        con_vacas.id_finca,
        con_vacas.fecha,
        count(entregas.fecha_entrega) as entregas_que_lo_cubren,
        sum(entregas.litros / {{ dias_entrega }}) as litros_dia
    from con_vacas
    left join entregas
        on
            con_vacas.id_finca = entregas.id_finca
            and entregas.fecha_entrega >= con_vacas.fecha
            and entregas.fecha_entrega < date_add(con_vacas.fecha, interval {{ dias_entrega }} day)
    group by 1, 2

),

cobros_dia as (

    select
        id_finca,
        fecha_pago as fecha,
        count(*) as liquidaciones_cobradas,
        sum(litros_entrega) as litros_cobrados,
        sum(valor_entrega_neta) as ingreso_cobrado
    from ventas
    group by 1, 2

)

select
    {{ dbt_utils.generate_surrogate_key(['con_vacas.id_finca', 'con_vacas.fecha']) }} as id_costo_finca_diario,
    con_vacas.id_finca,
    con_vacas.fecha,
    con_vacas.costo_diario,
    con_vacas.vacas_ordeno,
    leche_dia.entregas_que_lo_cubren,
    leche_dia.litros_dia,
    safe_divide(leche_dia.litros_dia, con_vacas.vacas_ordeno) as litros_por_vaca,
    coalesce(cobros_dia.liquidaciones_cobradas, 0) as liquidaciones_cobradas,
    coalesce(cobros_dia.litros_cobrados, 0) as litros_cobrados,
    coalesce(cobros_dia.ingreso_cobrado, 0) as ingreso_cobrado
from con_vacas
inner join leche_dia
    using (id_finca, fecha)
left join cobros_dia
    using (id_finca, fecha)
