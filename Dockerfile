# The web app, the API and the MCP server in one image, on one address. See DEPLOYMENT.md.
FROM node:24-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 WEB_DIR=/app/web
WORKDIR /app
COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir --no-deps -r backend/requirements.txt && pip check && python -m compileall -q /usr/local/lib/python3.12/site-packages
COPY backend/ backend/
COPY data/ data/
COPY scripts/seed.py scripts/
COPY --from=web /web/dist web/
RUN useradd --system --no-create-home twiggy
USER twiggy
EXPOSE 10000
CMD ["python", "backend/start.py"]
