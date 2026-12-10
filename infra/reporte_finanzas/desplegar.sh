#!/usr/bin/env bash
# Despliega el reporte de finanzas por correo. Se puede repetir sin duplicar.
#
#   REMITENTE=... DESTINATARIOS=a@x,b@y FINCA="..." \
#     bash infra/reporte_finanzas/desplegar.sh preparar    # job, sin horario
#   bash infra/reporte_finanzas/desplegar.sh programar     # los martes
#
# Requisitos: el secreto `reporte-finanzas-clave` ya creado (ver
# reports/finanzas/README.md) y la vista rpt_finanzas_movimientos publicada
# en prod. Los correos y la finca van a Secret Manager: este repo es público.
set -euo pipefail

P=alba-analytics-ganaderia
R=us-central1
JOB=reporte-finanzas
SA="$JOB@$P.iam.gserviceaccount.com"
INVOCADOR="dw-scheduler-invoker@$P.iam.gserviceaccount.com"
IMAGEN="$R-docker.pkg.dev/$P/dw-images/$JOB"
cd "$(dirname "$0")/../.."

guardar_secreto() { # nombre, valor
  gcloud secrets describe "$1" --project="$P" >/dev/null 2>&1 \
    || gcloud secrets create "$1" --project="$P" --replication-policy=automatic
  # Solo agrega versión si el valor cambió.
  if [ "$(gcloud secrets versions access latest --secret="$1" --project="$P" 2>/dev/null)" != "$2" ]; then
    printf '%s' "$2" | gcloud secrets versions add "$1" --project="$P" --data-file=-
  fi
}

preparar() {
  : "${REMITENTE:?falta REMITENTE}" "${DESTINATARIOS:?falta DESTINATARIOS}" "${FINCA:?falta FINCA}"
  gcloud secrets describe reporte-finanzas-clave --project="$P" >/dev/null

  gcloud iam service-accounts describe "$SA" --project="$P" >/dev/null 2>&1 \
    || gcloud iam service-accounts create "$JOB" --project="$P" \
         --display-name="Reporte de finanzas por correo"

  # Permisos mínimos: correr consultas y leer solo los datasets que usa.
  gcloud projects add-iam-policy-binding "$P" --member="serviceAccount:$SA" \
    --role=roles/bigquery.jobUser --condition=None >/dev/null
  for dataset in rpt_ranchos marts_ranchos; do
    bq query --project_id="$P" --use_legacy_sql=false \
      "GRANT \`roles/bigquery.dataViewer\` ON SCHEMA \`$P\`.$dataset TO 'serviceAccount:$SA'"
  done

  guardar_secreto reporte-finanzas-remitente "$REMITENTE"
  guardar_secreto reporte-finanzas-destinatarios "$DESTINATARIOS"
  guardar_secreto reporte-finanzas-finca "$FINCA"
  for secreto in clave remitente destinatarios finca; do
    gcloud secrets add-iam-policy-binding "reporte-finanzas-$secreto" --project="$P" \
      --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor >/dev/null
  done

  gcloud builds submit reports/finanzas --project="$P" --tag="$IMAGEN"

  # Sin reintentos: un reintento tras un envío parcial duplicaría correos.
  gcloud run jobs deploy "$JOB" --project="$P" --region="$R" --image="$IMAGEN" \
    --service-account="$SA" --max-retries=0 --task-timeout=600 \
    --set-secrets="REPORTE_CLAVE=reporte-finanzas-clave:latest,REPORTE_REMITENTE=reporte-finanzas-remitente:latest,REPORTE_DESTINATARIOS=reporte-finanzas-destinatarios:latest,REPORTE_FINCA=reporte-finanzas-finca:latest"
}

programar() {
  gcloud run jobs add-iam-policy-binding "$JOB" --project="$P" --region="$R" \
    --member="serviceAccount:$INVOCADOR" --role=roles/run.invoker >/dev/null

  local accion=create
  gcloud scheduler jobs describe "$JOB" --project="$P" --location="$R" >/dev/null 2>&1 && accion=update
  gcloud scheduler jobs "$accion" http "$JOB" --project="$P" --location="$R" \
    --schedule="0 6 * * 2" --time-zone="America/Panama" --http-method=POST \
    --uri="https://run.googleapis.com/v2/projects/$P/locations/$R/jobs/$JOB:run" \
    --oauth-service-account-email="$INVOCADOR"

  local nombre="DW: el reporte de finanzas por correo fallo"
  if [ -z "$(gcloud alpha monitoring policies list --project="$P" \
       --filter="displayName=\"$nombre\"" --format='value(name)')" ]; then
    gcloud alpha monitoring policies create --project="$P" \
      --policy-from-file=infra/monitoring/alert_policy_reporte_finanzas_falla.json
  fi
}

case "${1:-}" in
  preparar) preparar ;;
  programar) programar ;;
  *) echo "Uso: $0 preparar|programar" >&2; exit 1 ;;
esac
