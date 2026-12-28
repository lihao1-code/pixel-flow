FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN mkdir -p /data && chown 10001:10001 /data
COPY requirements.txt requirements.lock ./
COPY requirements.lock wheels/ /wheels/
RUN if ls /wheels/*.whl >/dev/null 2>&1; then pip install --no-cache-dir --no-index --find-links=/wheels -r requirements.lock; else pip install --no-cache-dir -r requirements.lock; fi
COPY app ./app
COPY scripts ./scripts
COPY assets ./assets
USER 10001:10001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
