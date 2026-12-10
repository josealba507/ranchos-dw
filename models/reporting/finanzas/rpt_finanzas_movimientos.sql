-- L4 — Vista de negocio (docs/dama_governance.md sección 2 y 5): fuente del
-- reporte de finanzas por correo (reports/finanzas/).
--
-- GRANO: un movimiento financiero vigente.
--
-- Se separa de rpt_transacciones_financieras_recientes porque el reporte
-- necesita una clave única por movimiento (id_registro) para poder probarla,
-- y ningún filtro: el balance acumula toda la historia.
--
-- Sin join a dim_fecha a propósito: un inner join dejaría fuera en silencio
-- un movimiento cuya fecha cayera fuera del rango de la dimensión, y el
-- balance dejaría de cuadrar con la app.
select
    fct.id_registro,
    fct.fecha_transaccion,
    fct.timestamp_registro,
    dim_finca.nombre_finca,
    fct.tipo_transaccion,
    fct.categoria,
    fct.clase,
    fct.proveedor_tercero,
    fct.detalle_movimiento,
    fct.monto_total

from {{ ref('fct_transaccion_financiera') }} as fct
inner join {{ ref('dim_finca') }} as dim_finca
    on fct.id_finca = dim_finca.id_finca
