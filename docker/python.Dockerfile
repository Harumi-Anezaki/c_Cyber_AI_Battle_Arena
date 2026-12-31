# Python のサービス共通のイメージ。
# SERVICE で選んだサービスのコードと shared だけを入れる。
# 防衛側のイメージには、標的・WAF・採点のコードが入らない。
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

ARG SERVICE
RUN test -n "$SERVICE"
COPY arena/__init__.py arena/
COPY arena/shared arena/shared
COPY arena/${SERVICE} arena/${SERVICE}

ENV SERVICE=${SERVICE}
USER 10001:10001
CMD ["sh", "-c", "exec python -m arena.$SERVICE"]
