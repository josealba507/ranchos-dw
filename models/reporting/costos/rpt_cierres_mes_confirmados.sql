-- L4 — una fila por finca y mes cuyo cierre el usuario confirmó a mano desde
-- la app (solicitud tipo 'Cierre'). La lee el job reporte-costos: el día 5
-- no vuelve a mandar el cierre de un mes que ya se mandó confirmado. Si se
-- confirmó más de una vez, queda la primera (la que ya envió el reporte).
select
    dim_finca.nombre_finca,
    solicitud.mes,
    solicitud.timestamp_registro as confirmado_en,
    solicitud.nombre_usuario as confirmado_por

from {{ ref('stg_ranchos__solicitudes_reporte') }} as solicitud
inner join {{ ref('dim_finca') }} as dim_finca
    on solicitud.id_finca = dim_finca.id_finca
where solicitud.tipo = 'Cierre'
qualify row_number() over (
    partition by solicitud.id_finca, solicitud.mes
    order by solicitud.timestamp_registro
) = 1
