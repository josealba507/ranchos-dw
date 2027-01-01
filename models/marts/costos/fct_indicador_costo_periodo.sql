-- Grano: una finca por CORTE. Dos tipos de corte (decisión del usuario,
-- 1-ene-2027: los indicadores no se miran a diario):
--   - 'Semanal': cada lunes, cómo va el mes en curso. Cubre desde el día 1
--     del mes hasta el domingo anterior, así el corte ya está calculado
--     cuando se mira el lunes por la mañana (la corrida nocturna del
--     domingo lo deja listo). Un lunes que cae el día 1 mira el mes que
--     acaba de terminar.
--   - 'Mensual': cómo fue el mes anterior, del día 1 al último día. Solo
--     meses ya cerrados; fecha_corte es el día 1 del mes siguiente.
--
-- Es la tabla de resultados de la hoja ANALISIS_COSTOS_ORDEÑO del usuario.
-- Se reconstruye completa en cada corrida: como cada variable se versiona
-- con su vigente_desde, cada corte se calcula con los precios, las vacas y
-- la leche de su período, y ningún corte se pierde si una noche falla.
--
-- CÓMO SE RESUME UN PERÍODO (todo a partir de días, después promediado):
--   - Costo: el costo diario de cada día del período (fct_costo_variable_
--     diario, con la versión de cada variable que regía ese día),
--     promediado; el acumulado es la suma. Si un precio cambió a mitad de
--     mes, el promedio lo pesa por los días que rigió cada valor.
--   - Vacas en ordeño: para cada día, el último conteo con fecha <= ese
--     día; se promedian. vacas_ordeno_al_corte es el conteo al último día.
--   - Leche producida por día: litros ENTREGADOS en el período ÷ días del
--     período. No la última entrega sola: la recolectora pasa cada 2 días
--     (verificado en tb_fact_entrega_leche: 38 de 40 entregas de oct-dic
--     2026 con 2 días de diferencia, ~1076 L cada una), así que una entrega
--     son dos días de leche. La última entrega se muestra aparte.
--     stg_ranchos__entrega_leche guarda el id real de la finca en
--     Firestore, no el slug, así que se une a dim_finca por nombre.
--   - Precio del litro: promedio PONDERADO de lo que pagó el comprador
--     (valor_entrega_neta ÷ litros_entrega: neto, después de multas) en
--     las liquidaciones con fecha de pago dentro del período. Si todavía no
--     hubo ninguna (un primer lunes de mes), se usan las de los últimos
--     dias_ventana_precio_leche días hasta el fin del período, y
--     origen_precio lo dice.
--
-- FÓRMULAS (las de la hoja, con la corrección del usuario del 31-dic-2026:
-- el mínimo por vaca se divide entre las vacas EN ORDEÑO):
--   litros_minimos_finca    = costo_diario_promedio ÷ precio_promedio_litro
--   litros_minimos_por_vaca = litros_minimos_finca ÷ vacas_ordeno_promedio
--   litros_minimos_por_vaca_al_corte = lo mismo ÷ las vacas del último
--     conteo del período: el criterio para decidir HOY qué vaca sale del
--     ordeño, si el lote cambió a mitad de mes (el promedio sirve para
--     comparar meses).
--   litros_meta_por_vaca    = mínimo + litros_margen_ganancia_por_vaca
--   cubre_costos            = leche producida por día >= litros mínimos
-- ENTREGAS COMPLETAS (candado del cierre mensual, pedido del usuario del
-- 1-ene-2027: el reporte del mes no sale si faltan entregas): cada entrega
-- cubre su día y los dias_cubiertos_por_entrega - 1 días anteriores (la
-- recolectora pasa cada 2 días). Un día del período queda "sin entrega" si
-- ninguna entrega registrada lo cubre; la del día 1 del mes siguiente
-- cuenta para el último día. entregas_completas = ningún día sin entrega.
-- ingreso_neto_periodo es lo cobrado en liquidaciones con fecha de pago en
-- el período (el comprador paga con atraso), y margen_periodo = ingreso
-- cobrado - costo acumulado. safe_divide en todo: sin vacas o sin precio el
-- indicador queda NULL, no en error.
{{
    config(
        partition_by={'field': 'fecha_corte', 'data_type': 'date', 'granularity': 'month'},
        cluster_by=['id_finca', 'tipo_corte']
    )
}}
{% set fecha_hoy = var('fecha_corte_indicadores', none) %}
{% set hoy %}{% if fecha_hoy %}date '{{ fecha_hoy }}'{% else %}current_date('America/Panama'){% endif %}{% endset %}

with costos_dia as (

    select
        id_finca,
        fecha,
        sum(if(categoria = 'Insumos', costo_diario, 0)) as costo_insumos,
        sum(if(categoria = 'Mano de Obra', costo_diario, 0)) as costo_mano_obra,
        sum(if(categoria = 'Administración', costo_diario, 0)) as costo_administracion,
        sum(if(grupo_costo = 'Operativo', costo_diario, 0)) as costo_operativo,
        sum(if(categoria = 'Terneros', costo_diario, 0)) as costo_terneros,
        sum(if(categoria = 'Vacas', costo_diario, 0)) as costo_vacas,
        sum(if(grupo_costo = 'Variable', costo_diario, 0)) as costo_variable,
        sum(costo_diario) as costo_total,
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

dias as (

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

inicio_por_finca as (

    select
        id_finca,
        min(fecha) as primer_dia
    from costos_dia
    group by id_finca

),

cortes as (

    -- Semanal: cada lunes desde el día siguiente al primer día con costos
    -- hasta hoy. El período termina el domingo anterior.
    select
        inicio_por_finca.id_finca,
        'Semanal' as tipo_corte,
        lunes as fecha_corte,
        date_trunc(date_sub(lunes, interval 1 day), month) as periodo_inicio,
        date_sub(lunes, interval 1 day) as periodo_fin
    from inicio_por_finca
    cross join unnest(generate_date_array(date_add(inicio_por_finca.primer_dia, interval 1 day), {{ hoy }})) as lunes
    where extract(dayofweek from lunes) = 2

    union all

    -- Mensual: cada mes ya cerrado desde el primer mes con costos.
    select
        inicio_por_finca.id_finca,
        'Mensual' as tipo_corte,
        date_add(mes, interval 1 month) as fecha_corte,
        mes as periodo_inicio,
        last_day(mes) as periodo_fin
    from inicio_por_finca
    cross join unnest(generate_date_array(
        date_trunc(inicio_por_finca.primer_dia, month),
        date_sub(date_trunc({{ hoy }}, month), interval 1 month),
        interval 1 month
    )) as mes

),

resumen_dias as (

    select
        cortes.id_finca,
        cortes.tipo_corte,
        cortes.fecha_corte,
        cortes.periodo_inicio,
        cortes.periodo_fin,
        count(*) as dias_con_costo,
        avg(dias.costo_insumos) as costo_diario_insumos,
        avg(dias.costo_mano_obra) as costo_diario_mano_obra,
        avg(dias.costo_administracion) as costo_diario_administracion,
        avg(dias.costo_operativo) as costo_diario_operativo,
        avg(dias.costo_terneros) as costo_diario_terneros,
        avg(dias.costo_vacas) as costo_diario_vacas,
        avg(dias.costo_variable) as costo_diario_variable,
        avg(dias.costo_total) as costo_diario_promedio,
        sum(dias.costo_total) as costo_acumulado,
        max(dias.variables_activas) as variables_activas,
        avg(dias.vacas_ordeno) as vacas_ordeno_promedio,
        array_agg(dias.vacas_ordeno ignore nulls order by dias.fecha desc limit 1)[safe_offset(0)] as vacas_ordeno_al_corte
    from cortes
    inner join dias
        on
            cortes.id_finca = dias.id_finca
            and dias.fecha between cortes.periodo_inicio and cortes.periodo_fin
    group by 1, 2, 3, 4, 5

),

resumen_entregas as (

    select
        resumen_dias.id_finca,
        resumen_dias.tipo_corte,
        resumen_dias.fecha_corte,
        count(entregas.fecha_entrega) as entregas_en_periodo,
        coalesce(sum(entregas.litros), 0) as litros_entregados,
        array_agg(entregas.litros ignore nulls order by entregas.fecha_entrega desc, entregas.timestamp_registro desc limit 1)[safe_offset(0)] as litros_ultima_entrega,
        max(entregas.fecha_entrega) as fecha_ultima_entrega
    from resumen_dias
    left join entregas
        on
            resumen_dias.id_finca = entregas.id_finca
            and entregas.fecha_entrega between resumen_dias.periodo_inicio and resumen_dias.periodo_fin
    group by 1, 2, 3

),

resumen_ventas as (

    select
        resumen_dias.id_finca,
        resumen_dias.tipo_corte,
        resumen_dias.fecha_corte,
        safe_divide(
            sum(if(ventas.fecha_pago >= resumen_dias.periodo_inicio, ventas.valor_entrega_neta, null)),
            sum(if(ventas.fecha_pago >= resumen_dias.periodo_inicio, ventas.litros_entrega, null))
        ) as precio_periodo,
        safe_divide(sum(ventas.valor_entrega_neta), sum(ventas.litros_entrega)) as precio_ventana,
        countif(ventas.fecha_pago >= resumen_dias.periodo_inicio) as liquidaciones_en_periodo,
        coalesce(sum(if(ventas.fecha_pago >= resumen_dias.periodo_inicio, ventas.valor_entrega_neta, null)), 0) as ingreso_neto_periodo
    from resumen_dias
    left join ventas
        on
            resumen_dias.id_finca = ventas.id_finca
            and ventas.fecha_pago <= resumen_dias.periodo_fin
            and (
                ventas.fecha_pago >= resumen_dias.periodo_inicio
                or ventas.fecha_pago > date_sub(resumen_dias.periodo_fin, interval {{ var('dias_ventana_precio_leche') }} day)
            )
    group by 1, 2, 3

),

dias_del_periodo as (

    select
        resumen_dias.id_finca,
        resumen_dias.tipo_corte,
        resumen_dias.fecha_corte,
        dia
    from resumen_dias
    cross join unnest(generate_date_array(resumen_dias.periodo_inicio, resumen_dias.periodo_fin)) as dia

),

cobertura_dia as (

    select
        dias_del_periodo.id_finca,
        dias_del_periodo.tipo_corte,
        dias_del_periodo.fecha_corte,
        dias_del_periodo.dia,
        count(entregas.fecha_entrega) as entregas_que_lo_cubren
    from dias_del_periodo
    left join entregas
        on
            dias_del_periodo.id_finca = entregas.id_finca
            and entregas.fecha_entrega >= dias_del_periodo.dia
            and entregas.fecha_entrega < date_add(dias_del_periodo.dia, interval {{ var('dias_cubiertos_por_entrega') }} day)
    group by 1, 2, 3, 4

),

cobertura as (

    select
        id_finca,
        tipo_corte,
        fecha_corte,
        countif(entregas_que_lo_cubren = 0) as dias_sin_entrega,
        min(if(entregas_que_lo_cubren = 0, dia, null)) as primer_dia_sin_entrega
    from cobertura_dia
    group by 1, 2, 3

),

entradas as (

    select
        resumen_dias.*,
        resumen_entregas.entregas_en_periodo,
        resumen_entregas.litros_entregados,
        resumen_entregas.litros_ultima_entrega,
        resumen_entregas.fecha_ultima_entrega,
        safe_divide(resumen_entregas.litros_entregados, resumen_dias.dias_con_costo) as litros_producidos_diario,
        coalesce(resumen_ventas.precio_periodo, resumen_ventas.precio_ventana) as precio_promedio_litro,
        case
            when resumen_ventas.precio_periodo is not null then 'Período'
            when resumen_ventas.precio_ventana is not null then 'Últimos {{ var("dias_ventana_precio_leche") }} días'
        end as origen_precio,
        resumen_ventas.liquidaciones_en_periodo,
        resumen_ventas.ingreso_neto_periodo,
        cobertura.dias_sin_entrega,
        cobertura.primer_dia_sin_entrega
    from resumen_dias
    inner join resumen_entregas
        using (id_finca, tipo_corte, fecha_corte)
    inner join resumen_ventas
        using (id_finca, tipo_corte, fecha_corte)
    inner join cobertura
        using (id_finca, tipo_corte, fecha_corte)

),

indicadores as (

    select
        *,
        safe_divide(costo_diario_promedio, vacas_ordeno_promedio) as costo_diario_por_vaca,
        safe_divide(litros_producidos_diario, vacas_ordeno_promedio) as litros_por_vaca_diario,
        safe_divide(costo_diario_operativo, precio_promedio_litro) as litros_minimos_operativos,
        safe_divide(costo_diario_variable, precio_promedio_litro) as litros_minimos_variables,
        safe_divide(costo_diario_promedio, precio_promedio_litro) as litros_minimos_finca,
        safe_divide(safe_divide(costo_diario_promedio, precio_promedio_litro), vacas_ordeno_promedio) as litros_minimos_por_vaca,
        safe_divide(safe_divide(costo_diario_promedio, precio_promedio_litro), vacas_ordeno_al_corte) as litros_minimos_por_vaca_al_corte
    from entradas

)

select
    {{ dbt_utils.generate_surrogate_key(['id_finca', 'tipo_corte', 'fecha_corte']) }} as id_indicador_costo_periodo,
    id_finca,
    tipo_corte,
    fecha_corte,
    periodo_inicio,
    periodo_fin,
    dias_con_costo,

    -- Costos del período
    costo_diario_insumos,
    costo_diario_mano_obra,
    costo_diario_administracion,
    costo_diario_operativo,
    costo_diario_terneros,
    costo_diario_vacas,
    costo_diario_variable,
    costo_diario_promedio,
    costo_acumulado,
    variables_activas,

    -- Entradas de otros módulos
    vacas_ordeno_promedio,
    vacas_ordeno_al_corte,
    entregas_en_periodo,
    litros_entregados,
    litros_producidos_diario,
    litros_ultima_entrega,
    fecha_ultima_entrega,
    dias_sin_entrega,
    primer_dia_sin_entrega,
    dias_sin_entrega = 0 as entregas_completas,
    precio_promedio_litro,
    origen_precio,
    liquidaciones_en_periodo,

    -- Indicadores
    costo_diario_por_vaca,
    litros_por_vaca_diario,
    litros_minimos_operativos,
    litros_minimos_variables,
    litros_minimos_finca,
    litros_minimos_por_vaca,
    litros_minimos_por_vaca_al_corte,
    litros_minimos_por_vaca + {{ var('litros_margen_ganancia_por_vaca') }} as litros_meta_por_vaca,
    (litros_minimos_por_vaca + {{ var('litros_margen_ganancia_por_vaca') }}) * vacas_ordeno_promedio as litros_meta_finca,
    costo_diario_promedio as ingreso_diario_necesario,
    litros_producidos_diario >= litros_minimos_finca as cubre_costos,
    ingreso_neto_periodo,
    ingreso_neto_periodo - costo_acumulado as margen_periodo

from indicadores
