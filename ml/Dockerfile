# Entorno de entrenamiento del modelo de réplicas. No se despliega: el servicio solo usa modelo.json.
#   docker build -t observatorio-ml:local ml
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR=/tmp/mpl HOME=/tmp

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

WORKDIR /repo
