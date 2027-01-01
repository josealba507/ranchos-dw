-- Passthrough 1:1 con la fuente: renombra/castea, nunca hace joins ni
-- agregaciones (ver docs/dama_governance.md, sección 2).
--
-- Grano: un CONTEO de vacas en ordeño por finca y fecha (el formulario
-- Vacas en Ordeño de la app, pestaña de Entrega de Leche). No es un
-- registro diario: se carga cuando cambia el lote, así que para saber
-- cuántas vacas había un día cualquiera se toma el último conteo con
-- fecha_conteo <= ese día (ver fct_indicador_costo_periodo).
--
-- Referencia la finca por id_finca (el slug), mismo patrón que Venta de
-- Leche — esta fact vive en la colección `finanzas` de la app.
with source as (

    select * from {{ source('ranchos', 'tb_fact_vacas_ordeno') }}

),

renamed as (

    select
        id_registro,
        fecha_conteo,
        id_finca,
        vacas_ordeno,
        id_usuario,
        canal_captura,
        estado_registro,
        id_registro_correccion,
        timestamp_registro

    from source
    where estado_registro = '{{ var("estado_registro_vigente") }}'
    -- Ver macros/filtros_datos_prueba.sql.
    and {{ filtro_finca_prueba_por_id() }}

)

select * from renamed
