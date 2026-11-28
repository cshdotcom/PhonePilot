# PhonePilot 多阶段构建：Node 构建前端 → Python 运行时（含 adb）
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim AS runtime
# adb 来自 Debian bookworm 仓库
RUN apt-get update \
 && apt-get install -y --no-install-recommends adb ca-certificates \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY phonepilot ./phonepilot
RUN pip install --no-cache-dir .
COPY --from=web /web/dist ./static

ENV PHONEPILOT_HOST=0.0.0.0 \
    PHONEPILOT_PORT=8000 \
    PHONEPILOT_DATA_DIR=/data \
    PHONEPILOT_ARTIFACTS_DIR=/data/artifacts \
    PHONEPILOT_UPLOADS_DIR=/data/uploads \
    PHONEPILOT_STATIC_DIR=/app/static \
    PHONEPILOT_DATABASE_URL=sqlite:////data/phonepilot.db

VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4)"

# standalone：单进程同时运行 API + Worker + 调度器
CMD ["python", "-m", "phonepilot", "standalone"]
