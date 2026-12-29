# Jobovik — one image for the web app. Works on x86 (laptop, Hetzner) and ARM (Oracle Ampere).
FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf

# libpq: Postgres client library for psycopg; gcc only in case a package needs compiling
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpq-dev gcc \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 1) CPU-only PyTorch. pip freeze on a laptop pulls CUDA packages (several GB, x86 only) —
#    we drop them and install the small CPU build instead.
COPY requirements.txt .
#    The pip bundled with python:3.10-slim is old and trips over package names on the
#    PyTorch index ("inconsistent Name: expected 'jinja2'..."), so upgrade it first.
RUN pip install --upgrade pip \
 && grep -v -E '^(nvidia-|triton|torch==)' requirements.txt > requirements.docker.txt \
 && pip install torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r requirements.docker.txt

# 2) Bake the embedding model into the image: the server never calls Hugging Face at runtime.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')"
ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

# 3) The project itself (see .dockerignore for what stays out)
COPY . .
RUN chmod +x deploy/entrypoint.sh

# Don't run as root
RUN useradd --create-home appuser \
 && mkdir -p /app/media /app/private_media /app/staticfiles \
 && chown -R appuser:appuser /app /opt/hf
USER appuser

EXPOSE 8000
ENTRYPOINT ["deploy/entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120", "--access-logfile", "-"]