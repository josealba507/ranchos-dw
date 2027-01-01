# Reporte de costos del ordeño por correo

Resume los indicadores de `rpt_metrica_costo_operativo`: costo del mes, leche producida por día, litros mínimos para cubrir los costos (de la
finca y por vaca), precio neto del litro, lo cobrado y el margen, más los
cortes de los lunes del mes.

Lleva gráficas del período, como imágenes incrustadas en el correo
(`graficas.py`, con la serie diaria de `rpt_costo_diario` y las muestras de
`rpt_calidad_leche_reciente`):

- **Leche por día y mínimo:** litros entregados cada día (cada entrega
  repartida entre los 2 días que cubre) contra los litros mínimos de la finca.
- **Litros por vaca y mínimo por vaca:** el mínimo por vaca cambia el día que
  cambian las vacas en ordeño.
- **Microbiología del mes:** cada muestra en UFC/mL, con el promedio.

También trae las **finanzas del mes** como en el tablero de RanchOS (de
`rpt_finanzas_movimientos`): saldo de inicio (todo lo anterior al mes),
ingresos, egresos (salidas + inversiones) y balance a la fecha, con dos
pasteles debajo: ingresos por fuente y egresos por categoría (la jerarquía
mayor del catálogo; más de 6 partes se juntan en "Otras").

Orden del correo: veredicto con la leche contra el mínimo, Leche, Calidad de
leche, Dinero y Cortes de los lunes.

Los días sin entrega registrada salen como hueco sombreado, no en cero.

## Cuándo sale

- **Día 5, 7:00 a. m. (Panamá), modo `automatico`:** el cierre del mes
  anterior. **No sale si faltan entregas de leche del mes**
  (`entregas_completas` de `fct_indicador_costo_periodo`: cada entrega cubre
  su día y el anterior, porque la recolectora pasa cada 2 días). En ese caso
  llega un aviso, solo al primer destinatario, con los días que faltan.
  Tampoco sale si el cierre de ese mes ya se confirmó a mano desde la app.
- **Desde la app, modo `cierre`:** Variables de Indicadores > Reportes >
  Confirmar cierre. Sale aunque el candado diga que faltan entregas, porque
  el usuario lo certificó. Solo para meses ya terminados.
- **Desde la app, modo `demanda`:** cualquier mes, en el momento. Si el mes
  no ha cerrado, muestra el avance al último lunes.

Siempre usa los datos de la carga de la noche anterior: una entrega
registrada hoy cuenta desde mañana. Si la carga no corrió, sale un aviso.

## Desplegar

Usa la cuenta que envía el reporte de finanzas (ver
`reports/finanzas/README.md`). Con las vistas ya publicadas en prod:

```bash
DESTINATARIOS=a@x,b@y bash infra/reporte_costos/desplegar.sh preparar
gcloud run jobs execute reporte-costos --region=us-central1 --project=alba-analytics-ganaderia --args="--modo=demanda,--mes=2026-12,--solo-a=TU_CORREO"
bash infra/reporte_costos/desplegar.sh programar
bash infra/reporte_costos/desplegar.sh permitir-app
```

`permitir-app` da a la cuenta de las Cloud Functions de `ranchos--app` el rol
`run.developer` solo sobre este job, para que la app pueda pedir cierres y
reportes a demanda.

## Probar sin enviar

```bash
python reports/costos/generar.py --finca "NOMBRE DE LA FINCA" --modo demanda --mes 2026-12
```

Escribe `salida/correo.html` (ignorada por git: tiene cifras reales).

## Pruebas

```bash
python -m pytest reports/costos/tests
```
