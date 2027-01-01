-- L4 — Capa de métricas (docs/dama_governance.md sección 2 y 5).
--
-- GRANO: una finca por corte. tipo_corte 'Semanal' = cada lunes, cómo va
-- el mes en curso (del día 1 al domingo anterior); 'Mensual' = cómo fue el
-- mes anterior completo. Es la vista para un tablero, el reporte de
-- finanzas o el servidor MCP: "¿cuánta leche necesito para cubrir los
-- costos?", "¿cuál es el mínimo por vaca para dejarla en el ordeño?" y
-- "¿cómo nos fue el mes pasado?". Los cálculos viven en
-- fct_indicador_costo_periodo (L3); acá solo se agregan el nombre de la
-- finca y el mes, y se redondea para lectura.
select
    fct.tipo_corte,
    fct.fecha_corte,
    fct.periodo_inicio,
    fct.periodo_fin,
    dim_fecha.anio,
    dim_fecha.mes,
    dim_fecha.mes_nombre,
    dim_finca.nombre_finca,
    fct.dias_con_costo,

    round(fct.costo_diario_insumos, 2) as costo_diario_insumos,
    round(fct.costo_diario_mano_obra, 2) as costo_diario_mano_obra,
    round(fct.costo_diario_administracion, 2) as costo_diario_administracion,
    round(fct.costo_diario_operativo, 2) as costo_diario_operativo,
    round(fct.costo_diario_terneros, 2) as costo_diario_terneros,
    round(fct.costo_diario_vacas, 2) as costo_diario_vacas,
    round(fct.costo_diario_variable, 2) as costo_diario_variable,
    round(fct.costo_diario_promedio, 2) as costo_diario_promedio,
    round(fct.costo_acumulado, 2) as costo_acumulado,

    round(fct.vacas_ordeno_promedio, 1) as vacas_ordeno_promedio,
    fct.vacas_ordeno_al_corte,
    fct.entregas_en_periodo,
    fct.litros_entregados,
    round(fct.litros_producidos_diario, 1) as litros_producidos_diario,
    fct.litros_ultima_entrega,
    fct.fecha_ultima_entrega,
    fct.dias_sin_entrega,
    fct.primer_dia_sin_entrega,
    fct.entregas_completas,
    round(fct.precio_promedio_litro, 4) as precio_promedio_litro,
    fct.origen_precio,
    fct.liquidaciones_en_periodo,

    round(fct.costo_diario_por_vaca, 2) as costo_diario_por_vaca,
    round(fct.litros_por_vaca_diario, 2) as litros_por_vaca_diario,
    round(fct.litros_minimos_operativos, 2) as litros_minimos_operativos,
    round(fct.litros_minimos_variables, 2) as litros_minimos_variables,
    round(fct.litros_minimos_finca, 2) as litros_minimos_finca,
    round(fct.litros_minimos_por_vaca, 2) as litros_minimos_por_vaca,
    round(fct.litros_minimos_por_vaca_al_corte, 2) as litros_minimos_por_vaca_al_corte,
    round(fct.litros_meta_por_vaca, 2) as litros_meta_por_vaca,
    round(fct.litros_meta_finca, 2) as litros_meta_finca,
    round(fct.ingreso_diario_necesario, 2) as ingreso_diario_necesario,
    fct.cubre_costos,
    round(fct.ingreso_neto_periodo, 2) as ingreso_neto_periodo,
    round(fct.margen_periodo, 2) as margen_periodo,
    fct.variables_activas

from {{ ref('fct_indicador_costo_periodo') }} as fct
inner join {{ ref('dim_finca') }} as dim_finca
    on fct.id_finca = dim_finca.id_finca
inner join {{ ref('dim_fecha') }} as dim_fecha
    on fct.periodo_inicio = dim_fecha.fecha

order by fct.fecha_corte desc, fct.tipo_corte
