@echo off
rem Manda el reporte a UNA direccion, desde esta maquina y sin desplegar nada.
rem Es .cmd porque la politica de PowerShell de este equipo bloquea los .ps1.
setlocal
if "%~3"=="" (
  echo Uso: enviar_prueba.cmd CUENTA_QUE_ENVIA DIRECCION_DE_PRUEBA "NOMBRE DE LA FINCA"
  exit /b 1
)
cd /d "%~dp0..\.."

set "REPORTE_CLAVE="
for /f "usebackq delims=" %%c in (`gcloud.cmd secrets versions access latest --secret=reporte-finanzas-clave --project=alba-analytics-ganaderia`) do set "REPORTE_CLAVE=%%c"
if not defined REPORTE_CLAVE (
  echo No se pudo leer el secreto reporte-finanzas-clave.
  exit /b 1
)
set "REPORTE_REMITENTE=%~1"
set "PYTHONUTF8=1"

.venv\Scripts\dbt.exe compile -t prod -s rpt_finanzas_movimientos >nul || exit /b 1
.venv\Scripts\python.exe reports\finanzas\generar.py --finca "%~3" ^
  --fuente-sql target\compiled\ranchos_dw\models\reporting\finanzas\rpt_finanzas_movimientos.sql ^
  --enviar --solo-a "%~2"
