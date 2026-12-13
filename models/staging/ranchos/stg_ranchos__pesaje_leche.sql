-- Passthrough 1:1 con la fuente: renombra/castea, nunca hace joins ni
-- agregaciones (ver docs/dama_governance.md, sección 2). Grano de este
-- pesaje es POR ANIMAL POR ORDEÑO — distinto (y más fino) que
-- tb_fact_venta_leche (a nivel finca), ver CLAUDE.md de ranchos--app:
-- "Pesaje de Leche... nombres deliberadamente distintos en toda la UI/DB
-- para no confundir los dos grano de datos".
--
-- Vigencia en DOS pasos, y el orden importa (sección 3):
--   1. qualify_version_vigente() elige la ÚLTIMA versión de cada
--      id_registro. Primera tabla del proyecto en usarlo — es el paso 1 del
--      plan del DW (ver NEXT.md de ranchos--app), que reemplaza la marca por
--      mutación (UPDATE a 'Corregido') por versionado append-only.
--   2. recién después, el filtro de vigencia descarta la versión ganadora si
--      no es la vigente: una lápida 'Anulado' (registro borrado) o un
--      'Corregido' sin sucesora (huérfano) salen acá.
-- Al revés —filtrar antes de elegir— un registro borrado resucitaría su
-- versión anterior, porque la lápida quedaría fuera del cálculo.
--
-- Hoy esto NO cambia ningún resultado: ninguna fila de esta tabla tiene más
-- de una versión (228 ids, 228 filas, 0 huérfanos, 0 'Activo' duplicados,
-- medido el 2026-12-12) y `timestamp_version` es NULL en todas. La
-- equivalencia con la convención anterior está verificada en los dos
-- sentidos; el comportamiento con varias versiones, que la data de
-- producción no puede ejercitar, está cubierto por los unit tests de
-- _ranchos__models.yml.
--
-- ordeno pasa tal cual llega. Hasta octubre de 2026 se normalizaba acá el
-- UTF-8 mal re-codificado ("MaÃ±ana" en vez de "Mañana") con una macro;
-- ese texto se corrigió en el origen (ranchos-7c313) y la macro se eliminó
-- — mismo caso que en stg_ranchos__palpamientos.sql.
with source as (

    select * from {{ source('ranchos', 'tb_fact_pesaje_leche') }}

),

version_vigente as (

    select *
    from source
    {{ qualify_version_vigente() }}

),

renamed as (

    select
        id_registro,
        fecha_pesaje,
        ordeno,
        id_animal,
        arete_animal,
        litros,
        finca_asociada,
        id_finca,
        id_usuario,
        canal_captura,
        estado_registro,
        id_registro_correccion,
        timestamp_registro,
        timestamp_version

    from version_vigente
    where
        estado_registro = '{{ var("estado_registro_vigente") }}'
        and {{ filtro_finca_prueba_por_nombre() }}

)

select * from renamed
