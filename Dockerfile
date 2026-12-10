FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Tokyo XDG_CACHE_HOME=/tmp/.cache \
    DATA_DIR=/data CONTENT_DIR=/app/content
WORKDIR /app
# 解答・解説の PDF（WeasyPrint）：Pango と日本語フォント（IPAex ゴシック）
RUN apt-get update && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-ipaexfont-gothic \
 && rm -rf /var/lib/apt/lists/* && fc-cache -f
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && useradd -r -u 10001 -d /app app && mkdir -p /data && chown app /data
COPY app ./app
COPY content ./content
ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION}
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--workers", "1"]
