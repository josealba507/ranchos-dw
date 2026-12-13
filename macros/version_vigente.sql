{#
  Selección de la VERSIÓN VIGENTE de un registro en una fact table versionada.

  Contexto (ver "El plan del DW" en NEXT.md de ranchos--app): hasta ahora la
  vigencia se marcaba mutando la fila — al corregir un registro, un UPDATE
  pasaba la fila vigente de 'Activo' a 'Corregido' y después se insertaba la
  nueva. Esa mutación es la causa de tres problemas distintos:

    1. Huérfanos: son dos pasos, y si el segundo no entra el registro
       desaparece de todo reporte sin error visible (33 casos hasta octubre
       de 2026, ver tests/sin_huerfanos_versionado_fact.sql).
    2. Fila desactualizada: dos ediciones del mismo registro con segundos de
       diferencia compiten por el mismo UPDATE y puede quedar vigente la
       versión anterior. No es un huérfano — es peor, porque no se detecta.
    3. Obliga a escribir por DML, que tiene una cuota por tabla sobre una
       ventana de tiempo: es lo que hace que toda carga masiva del proyecto
       pierda filas en silencio. La Storage Write API no tiene esa cuota,
       pero no admite mutaciones sobre filas recién escritas — por eso dejar
       de mutar es el REQUISITO PREVIO para usarla, no un complemento.

  La alternativa es no mutar nunca: cada versión se agrega como fila nueva y
  cuál es la vigente lo decide esta cláusula al leer.

  CÓMO ORDENA, Y POR QUÉ ASÍ:
  - `timestamp_version` descendente. En BigQuery `ORDER BY ... DESC` manda los
    NULL al FINAL, y de eso depende que esto funcione durante la transición:
    toda fila histórica tiene NULL, así que cualquier fila nueva con timestamp
    real le gana sin necesidad de backfillear nada.
  - Desempate por `estado_registro` para las filas históricas (todas NULL,
    todas empatadas): 'Activo' primero, después 'Anulado', después el resto.
    Eso reproduce EXACTAMENTE la semántica de la convención vieja. Verificado
    contra tb_fact_pesaje_leche el 2026-12-12: 228 = 228 filas y cero
    diferencias en ambas direcciones con `EXCEPT DISTINCT`.

  SE USA JUNTO AL FILTRO DE VIGENCIA, NO EN SU LUGAR. El orden importa: esta
  cláusula elige la última versión y recién después el `where` descarta la que
  no sea 'Activo'. Al revés (filtrar primero) un registro borrado resucitaría
  su versión anterior, porque la lápida 'Anulado' quedaría fuera del cálculo.
#}

{% macro qualify_version_vigente(particion='id_registro') %}
qualify row_number() over (
    partition by {{ particion }}
    order by
        timestamp_version desc,
        case estado_registro
            when '{{ var("estado_registro_vigente") }}' then 0
            when 'Anulado' then 1
            else 2
        end
) = 1
{% endmacro %}
