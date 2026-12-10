# Imagen del Cloud Run Job `reporte-finanzas`. Separada de la imagen de dbt
# para que un fallo del reporte no afecte la carga del DW.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./

ENTRYPOINT ["python", "generar.py", "--enviar", "--salida", "/tmp/salida"]
