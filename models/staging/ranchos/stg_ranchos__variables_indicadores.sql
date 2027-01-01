-- Passthrough 1:1 con la fuente: renombra/castea, nunca hace joins ni
-- agregaciones (ver docs/dama_governance.md, sección 2).
--
-- Grano: una VERSIÓN de una variable de costo del ordeño (tile Variables
-- de Indicadores de la app). La misma id_variable se repite en cada cambio
-- de precio o uso; vigente_desde dice desde qué día rige esa versión. La
-- colección de Firestore es un ledger inmutable, así que aquí llegan TODAS
-- las versiones — cuál rige un día lo decide fct_costo_variable_diario.
--
-- `estado` (Activo/Inactivo) es la vigencia de NEGOCIO de la variable: una
-- versión 'Inactivo' significa "desde este día deja de sumar". No confundir
-- con estado_registro, que aquí siempre es 'Activo' porque ninguna fila se
-- corrige ni se anula — igual se filtra, por la regla de la sección 3.
with source as (

    select * from {{ source('ranchos', 'tb_fact_variables_indicadores') }}

),

renamed as (

    select
        id_registro,
        id_variable,
        nombre,
        categoria,
        precio,
        presentacion,
        unidad_uso,
        uso_mensual,
        vigente_desde,
        estado,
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
