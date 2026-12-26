FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CROP_ENV=production \
    CROP_DATABASE_PATH=/app/data/crop.db

WORKDIR /app

RUN addgroup --system crop && adduser --system --ingroup crop crop

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt

COPY --chown=crop:crop main.py ./
COPY --chown=crop:crop src ./src
COPY --chown=crop:crop static ./static
COPY --chown=crop:crop scripts ./scripts

RUN mkdir -p /app/data && chown -R crop:crop /app

USER crop
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=2)" || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
