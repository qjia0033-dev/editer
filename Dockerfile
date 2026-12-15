# 三个构建目标：
#   web-build  构建工作台前端
#   web        nginx：托管前端，把接口请求转给 api（docker-compose.yml 用）
#   api        后端 FastAPI（默认目标；不配 nginx 时它也会顺带托管前端构建产物）

# ---- 构建工作台前端 ----
FROM node:20-slim AS web-build
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

# ---- nginx：前端静态文件 + 接口反代 ----
FROM nginx:1.27-alpine AS web
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=web-build /src/frontend/dist /usr/share/nginx/html

# ---- 后端 ----
FROM python:3.11-slim AS api
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libxml2-dev libxslt1-dev \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/requirements-postgres.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-postgres.txt
COPY backend/ ./
COPY --from=web-build /src/frontend/dist /app/web
ENV WEB_DIR=/app/web
# 不用 root 跑；数据目录交给这个用户
RUN useradd --create-home --uid 10001 app && mkdir -p /app/data /app/exports && chown -R app /app/data /app/exports /app/config
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import json,urllib.request,sys; b=json.load(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)); sys.exit(0 if b.get('status')=='ok' else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
