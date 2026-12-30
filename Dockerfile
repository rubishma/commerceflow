FROM node:24-bookworm-slim AS ui
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ .
RUN npm run build
FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ backend/
COPY scripts/ scripts/
COPY data/ data/
COPY screenshots/ screenshots/
COPY assets/ assets/
COPY workflows/ workflows/
COPY --from=ui /src/dist frontend/dist
RUN useradd -m -u 10001 demo && mkdir -p work && chown demo:demo work
USER demo
EXPOSE 8765
CMD ["python","-m","uvicorn","backend.main:app","--host","0.0.0.0","--port","8765"]
