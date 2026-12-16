FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && pip install gunicorn==23.0.0 \
    && useradd --create-home --uid 10001 studio
WORKDIR /app
COPY --chown=studio:studio . .
RUN mkdir /data && chown studio:studio /data
USER studio
ENV STUDIO_DATA=/data
EXPOSE 8765
CMD ["sh","-c","exec gunicorn --workers 1 --threads 6 --timeout 120 --bind 0.0.0.0:${PORT:-8765} app:application"]
