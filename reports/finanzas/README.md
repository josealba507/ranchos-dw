# Reporte de finanzas por correo

Correo cada martes a las 6:00 a. m. (Panamá), con un Excel adjunto.

**Contenido:** balance a la fecha, flujo de dinero del mes, categorías (mes a
la fecha, mes pasado total y promedio de los meses cerrados del año) y saldos
por mes. Las definiciones son las del Dashboard de la app: Entrada suma;
Salida e Inversion restan; el saldo inicial acumula toda la historia anterior.

Si la carga nocturna del DW no corrió, en vez del reporte sale un aviso, solo
al primer destinatario.

## La cuenta que envía

1. Crear una cuenta de Gmail dedicada (la contraseña de aplicación abre su
   buzón, así que no conviene usar una personal).
2. Activar la verificación en dos pasos y crear una contraseña de aplicación
   en https://myaccount.google.com/apppasswords
3. Guardarla en Secret Manager (PowerShell):

```powershell
gcloud.cmd secrets create reporte-finanzas-clave --project=alba-analytics-ganaderia --replication-policy=automatic
```

```powershell
Read-Host "Contrasena de aplicacion" | gcloud.cmd secrets versions add reporte-finanzas-clave --project=alba-analytics-ganaderia --data-file=-
```

## Probar sin desplegar

```powershell
.\reports\finanzas\enviar_prueba.cmd CUENTA_QUE_ENVIA TU_CORREO "NOMBRE DE LA FINCA"
```

Sin `--enviar`, `generar.py` solo escribe el HTML y el Excel en `salida/`
(ignorada por git: contiene cifras reales).

## Desplegar

Primero la vista `rpt_finanzas_movimientos` debe existir en prod (se crea sola
con la primera carga nocturna después del merge). Luego, con
`infra/reporte_finanzas/desplegar.sh`: `preparar` y, tras revisar un envío del
job, `programar`.

```powershell
gcloud.cmd run jobs execute reporte-finanzas --region=us-central1 --project=alba-analytics-ganaderia --args="--solo-a=TU_CORREO"
```

## Pruebas

```powershell
.venv\Scripts\python.exe -m pytest reports\finanzas\tests
```
