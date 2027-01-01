-- Passthrough 1:1 con la fuente: renombra/castea, nunca hace joins ni
-- agregaciones (ver docs/dama_governance.md, sección 2).
--
-- Grano: los litros que salen de la finca hacia la recolectora en UN día
-- (módulo Entrega de Leche). Distinto de tb_fact_venta_leche, que es la
-- liquidación semanal con montos, y de tb_fact_pesaje_leche, que es por vaca.
--
-- OJO con id_finca: esta tabla guarda el id REAL del documento de la finca
-- en Firestore (ej. finca_1782277406731), no el slug que usan las demás
-- facts y dim_finca (ganadera_alba_guerra). Se pasa tal cual y con otro
-- nombre para que nadie lo una a dim_finca por error; la unión se hace por
-- finca_asociada (nombre de la finca). Ver _ranchos__sources.yml.
with source as (

    select * from {{ source('ranchos', 'tb_fact_entrega_leche') }}

),

renamed as (

    select
        id_registro,
        fecha_entrega,
        litros,
        finca_asociada,
        id_finca as id_finca_documento,
        origen,
        id_usuario,
        nombre_usuario,
        canal_captura,
        estado_registro,
        id_registro_correccion,
        timestamp_registro

    from source
    where estado_registro = '{{ var("estado_registro_vigente") }}'
    -- Ver macros/filtros_datos_prueba.sql.
    and {{ filtro_finca_prueba_por_nombre() }}

)

select * from renamed
