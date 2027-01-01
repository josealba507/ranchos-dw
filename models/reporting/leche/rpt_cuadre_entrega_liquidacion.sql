-- L4 — Vista de negocio (docs/dama_governance.md sección 2 y 5).
--
-- Cuadre semanal de los litros registrados día por día contra lo que
-- liquidó el comprador. Reglas de la semana y de estado_cuadre en
-- fct_cuadre_entrega_liquidacion.sql.
select
    dim_finca.nombre_finca,
    fct.semana_inicio,
    fct.semana_fin,
    fct.dias_con_entrega,
    fct.litros_diarios,
    fct.fechas_pago,
    fct.liquidaciones,
    fct.litros_liquidados,
    fct.diferencia_litros,
    fct.estado_cuadre,
    fct.semana_ajustada

from {{ ref('fct_cuadre_entrega_liquidacion') }} as fct
inner join {{ ref('dim_finca') }} as dim_finca
    on fct.id_finca = dim_finca.id_finca

order by fct.semana_inicio desc, dim_finca.nombre_finca
