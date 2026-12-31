# 画面をビルドし、配信と中継を行う ui_proxy と一緒に入れる。
FROM node:24-slim AS build
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY ui/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY arena/__init__.py arena/
COPY arena/shared arena/shared
COPY arena/ui_proxy arena/ui_proxy
COPY --from=build /ui/dist ui/dist
ENV SERVICE=ui_proxy
USER 10007:10007
CMD ["python", "-m", "arena.ui_proxy"]
