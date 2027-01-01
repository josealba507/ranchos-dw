-- L4 — Capa de métricas (docs/dama_governance.md sección 2 y 5).
--
-- GRANO: una finca por día. Es la vista que debe consultar un tablero, el
-- reporte de finanzas o el servidor MCP para "¿cuánta leche necesito hoy
-- para cubrir los costos?" y "¿cuál es el mínimo por vaca para dejarla en
-- el ordeño?". Los cálculos viven en fct_indicador_costo_diario (L3); acá
-- solo se agregan el nombre de la finca y los atributos de calendario, y se
-- redondea para lectura (los montos a centavos, los litros a 2 decimales).
select
    fct.fecha,
    dim_fecha.anio,
    dim_fecha.mes,
    dim_fecha.mes_nombre,
    dim_fecha.estacion,
    dim_finca.nombre_finca,

    round(fct.costo_diario_insumos, 2) as costo_diario_insumos,
    round(fct.costo_diario_mano_obra, 2) as costo_diario_mano_obra,
    round(fct.costo_diario_administracion, 2) as costo_diario_administracion,
    round(fct.costo_diario_operativo, 2) as costo_diario_operativo,
    round(fct.costo_diario_terneros, 2) as costo_diario_terneros,
    round(fct.costo_diario_vacas, 2) as costo_diario_vacas,
    round(fct.costo_diario_variable, 2) as costo_diario_variable,
    round(fct.costo_diario_total, 2) as costo_diario_total,

    fct.vacas_ordeno,
    fct.fecha_conteo_vacas,
    fct.litros_ultima_entrega,
    fct.fecha_ultima_entrega,
    round(fct.precio_promedio_litro, 4) as precio_promedio_litro,
    fct.liquidaciones_en_ventana,

    round(fct.costo_diario_por_vaca, 2) as costo_diario_por_vaca,
    round(fct.litros_promedio_por_vaca, 2) as litros_promedio_por_vaca,
    round(fct.litros_minimos_operativos, 2) as litros_minimos_operativos,
    round(fct.litros_minimos_variables, 2) as litros_minimos_variables,
    round(fct.litros_minimos_finca, 2) as litros_minimos_finca,
    round(fct.litros_minimos_por_vaca, 2) as litros_minimos_por_vaca,
    round(fct.litros_meta_por_vaca, 2) as litros_meta_por_vaca,
    round(fct.litros_meta_finca, 2) as litros_meta_finca,
    round(fct.ingreso_diario_necesario, 2) as ingreso_diario_necesario,
    round(fct.ingreso_diario_meta, 2) as ingreso_diario_meta,
    round(fct.ingreso_diario_estimado, 2) as ingreso_diario_estimado,
    round(fct.margen_diario_estimado, 2) as margen_diario_estimado,
    fct.cubre_costos,
    fct.variables_activas

from {{ ref('fct_indicador_costo_diario') }} as fct
inner join {{ ref('dim_finca') }} as dim_finca
    on fct.id_finca = dim_finca.id_finca
inner join {{ ref('dim_fecha') }} as dim_fecha
    on fct.fecha = dim_fecha.fecha

order by fct.fecha desc
