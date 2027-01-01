#!/usr/bin/env bash
# Despliega el reporte de costos del ordeño por correo. Se puede repetir sin
# duplicar.
#
#   DESTINATARIOS=a@x,b@y bash infra/reporte_costos/desplegar.sh preparar   # job, sin horario
#   bash infra/reporte_costos/desplegar.sh programar     # el día 5 de cada mes
#   bash infra/reporte_costos/desplegar.sh permitir-app  # la app puede pedir cierres y reportes
#
# Usa la misma cuenta que envía el reporte de finanzas (secretos
# reporte-finanzas-clave, -remitente y -finca, ver reports/finanzas/README.md);
# solo los destinatarios van en un secreto propio. Requiere las vistas
# rpt_metrica_costo_operativo y rpt_cierres_mes_confirmados publicadas en prod.
set -euo pipefail

P=alba-analytics-ganaderia
R=us-central1
JOB=reporte-costos
SA="$JOB@$P.iam.gserviceaccount.com"
INVOCADOR="dw-scheduler-invoker@$P.iam.gserviceaccount.com"
# Cuenta con la que corren las Cloud Functions (gen1) de ranchos--app.
APP_SA="${APP_SA:-ranchos-7c313@appspot.gserviceaccount.com}"
IMAGEN="$R-docker.pkg.dev/$P/dw-images/$JOB"
cd "$(dirname "$0")/../.."

guardar_secreto() { # nombre, valor
  gcloud secrets describe "$1" --project="$P" >/dev/null 2>&1 \
    || gcloud secrets create "$1" --project="$P" --replication-policy=automatic
  if [ "$(gcloud secrets versions access latest --secret="$1" --project="$P" 2>/dev/null)" != "$2" ]; then
    printf '%s' "$2" | gcloud secrets versions add "$1" --project="$P" --data-file=-
  fi
}

preparar() {
  : "${DESTINATARIOS:?falta DESTINATARIOS}"
  for secreto in clave remitente finca; do
    gcloud secrets describe "reporte-finanzas-$secreto" --project="$P" >/dev/null
  done

  gcloud iam service-accounts describe "$SA" --project="$P" >/dev/null 2>&1 \
    || gcloud iam service-accounts create "$JOB" --project="$P" \
         --display-name="Reporte de costos del ordeño por correo"

  # Permisos mínimos: correr consultas y leer solo los datasets que usa.
  gcloud projects add-iam-policy-binding "$P" --member="serviceAccount:$SA" \
    --role=roles/bigquery.jobUser --condition=None >/dev/null
  for dataset in rpt_ranchos marts_ranchos; do
    bq query --project_id="$P" --use_legacy_sql=false \
      "GRANT \`roles/bigquery.dataViewer\` ON SCHEMA \`$P\`.$dataset TO 'serviceAccount:$SA'"
  done

  guardar_secreto reporte-costos-destinatarios "$DESTINATARIOS"
  for secreto in reporte-finanzas-clave reporte-finanzas-remitente reporte-finanzas-finca reporte-costos-destinatarios; do
    gcloud secrets add-iam-policy-binding "$secreto" --project="$P" \
      --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor >/dev/null
  done

  gcloud builds submit reports/costos --project="$P" --tag="$IMAGEN"

  # Sin reintentos: un reintento tras un envío parcial duplicaría correos.
  gcloud run jobs deploy "$JOB" --project="$P" --region="$R" --image="$IMAGEN" \
    --service-account="$SA" --max-retries=0 --task-timeout=600 \
    --set-secrets="REPORTE_CLAVE=reporte-finanzas-clave:latest,REPORTE_REMITENTE=reporte-finanzas-remitente:latest,REPORTE_DESTINATARIOS=reporte-costos-destinatarios:latest,REPORTE_FINCA=reporte-finanzas-finca:latest"
}

programar() {
  gcloud run jobs add-iam-policy-binding "$JOB" --project="$P" --region="$R" \
    --member="serviceAccount:$INVOCADOR" --role=roles/run.invoker >/dev/null

  # Día 5 a las 7:00 a. m. (Panamá): el cierre del mes anterior, solo si las
  # entregas de leche del mes están completas (ver reports/costos/calculos.py).
  local accion=create
  gcloud scheduler jobs describe "$JOB" --project="$P" --location="$R" >/dev/null 2>&1 && accion=update
  gcloud scheduler jobs "$accion" http "$JOB" --project="$P" --location="$R" \
    --schedule="0 7 5 * *" --time-zone="America/Panama" --http-method=POST \
    --uri="https://run.googleapis.com/v2/projects/$P/locations/$R/jobs/$JOB:run" \
    --oauth-service-account-email="$INVOCADOR"

  local nombre="DW: el reporte de costos por correo fallo"
  if [ -z "$(gcloud alpha monitoring policies list --project="$P" \
       --filter="displayName=\"$nombre\"" --format='value(name)')" ]; then
    gcloud alpha monitoring policies create --project="$P" \
      --policy-from-file=infra/monitoring/alert_policy_reporte_costos_falla.json
  fi
}

permitir_app() {
  # La Cloud Function ejecutarSolicitudReporte de ranchos--app corre este job
  # con sus propios argumentos (--modo, --mes, --solicitante). run.invoker no
  # alcanza para pasar argumentos (run.jobs.runWithOverrides), por eso
  # run.developer, pero solo sobre ESTE job, no sobre el proyecto.
  gcloud run jobs add-iam-policy-binding "$JOB" --project="$P" --region="$R" \
    --member="serviceAccount:$APP_SA" --role=roles/run.developer >/dev/null
  echo "La cuenta $APP_SA ya puede ejecutar $JOB con argumentos."
}

case "${1:-}" in
  preparar) preparar ;;
  programar) programar ;;
  permitir-app) permitir_app ;;
  *) echo "Uso: $0 preparar|programar|permitir-app" >&2; exit 1 ;;
esac
