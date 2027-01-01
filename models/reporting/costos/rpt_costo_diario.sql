-- L4 — serie diaria de costos y leche por finca, para las gráficas del
-- reporte de costos del ordeño (reports/costos) y un tablero. Los cálculos
-- viven en fct_costo_finca_diario (L3); acá solo se agrega el nombre de la
-- finca y se redondea para lectura. litros_dia es NULL los días que ninguna
-- entrega registrada cubre.
select
    fct.fecha,
    dim_finca.nombre_finca,
    round(fct.costo_diario, 2) as costo_diario,
    fct.vacas_ordeno,
    fct.entregas_que_lo_cubren,
    round(fct.litros_dia, 2) as litros_dia,
    round(fct.litros_por_vaca, 2) as litros_por_vaca,
    fct.liquidaciones_cobradas,
    round(fct.litros_cobrados, 2) as litros_cobrados,
    round(fct.ingreso_cobrado, 2) as ingreso_cobrado
from {{ ref('fct_costo_finca_diario') }} as fct
inner join {{ ref('dim_finca') }} as dim_finca
    on fct.id_finca = dim_finca.id_finca
