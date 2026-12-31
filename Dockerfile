FROM python:3.14-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN pip install --no-cache-dir --upgrade pip

# Instala la app y todas sus dependencias, incluido el extra "nautilus"
# (nautilus_trader 1.231.0 manylinux_2_35; Debian slim tiene glibc >= 2.35).
# El dashboard web y el motor interno funcionan aunque no se use el motor live.
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir -e ".[nautilus]"

COPY . .
RUN mkdir -p datos/crudo datos/procesado datos/metadata datos/holdout resultados

EXPOSE 8000

# app.py prepara LAB_PROJECT_ROOT (p. ej. /data en Railway con volumen persistente)
# y exporta la instancia FastAPI de laboratorio.web.app.
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
