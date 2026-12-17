FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

# 安装基础工具（curl 用于健康检查，tzdata 用于时区，libatomic1 供 Playwright 内置 Node 驱动运行）
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    tzdata \
    libatomic1 \
    && rm -rf /var/lib/apt/lists/*

# 安装 Python 依赖并安装 Playwright Chromium 及系统依赖
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

# 复制应用代码
COPY app.py ./
COPY backend ./backend
COPY frontend ./frontend

RUN mkdir -p /app/data

EXPOSE 5200

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:5200/healthz || exit 1

CMD ["python3", "app.py", "--host", "0.0.0.0", "--port", "5200", "--no-browser"]
