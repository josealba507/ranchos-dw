-- Passthrough 1:1 con la fuente: renombra/castea, nunca hace joins ni
-- agregaciones (ver docs/dama_governance.md, sección 2).
--
-- Grano: una solicitud de reporte de costos del ordeño hecha desde la app
-- (tile Variables de Indicadores > Reportes). tipo 'Cierre' = el usuario
-- confirmó a mano que el mes se puede cerrar (el reporte sale aunque el
-- candado de entregas diga que faltan); 'A demanda' = reporte pedido en el
-- momento, sin valor de cierre. Ledger append-only: nunca se corrige ni se
-- anula, igual se aplica el filtro de vigencia por la regla de la sección 3.
with source as (

    select * from {{ source('ranchos', 'tb_fact_solicitudes_reporte') }}

),

renamed as (

    select
        id_registro,
        tipo,
        mes,
        id_finca,
        finca_asociada,
        id_usuario,
        nombre_usuario,
        canal_captura,
        estado_registro,
        timestamp_registro

    from source
    where estado_registro = '{{ var("estado_registro_vigente") }}'
    -- Ver macros/filtros_datos_prueba.sql.
    and {{ filtro_finca_prueba_por_nombre() }}

)

select * from renamed
