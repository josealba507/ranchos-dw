# Imagen del Cloud Run Job `reporte-costos`. Separada de la de dbt y de la del
# reporte de finanzas, para que un fallo de uno no afecte a los otros.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./

# Los argumentos de la ejecución (--modo, --mes, --solicitante) se agregan
# detrás de estos: el Scheduler no manda ninguno (modo automatico, mes
# anterior) y la app manda los suyos al pedir un cierre o un reporte a demanda.
ENTRYPOINT ["python", "generar.py", "--enviar", "--salida", "/tmp/salida"]
