# Imagen para ejecutar el radar sin instalar Python.
FROM python:3.12-slim

WORKDIR /app

# Instalacion normal (no editable): el paquete queda dentro de la imagen
COPY pyproject.toml ./
COPY radar ./radar
COPY sql ./sql
RUN pip install --no-cache-dir .

# La base de datos, los datos y los logs viven fuera de la imagen, en un volumen
ENV RADAR_HOME=/data
VOLUME /data
WORKDIR /data

EXPOSE 8501
# 0.0.0.0: dentro del contenedor hay que escuchar en todas las interfaces
# demo: si la base esta vacia, carga los datos de demostracion antes de arrancar
CMD ["radar", "demo", "--host", "0.0.0.0"]
