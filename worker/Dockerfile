# Лёгкая база, подходит для продакшена и дев-окружения
FROM python:3.11-slim-bookworm

# Системные зависимости
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg git build-essential curl python3-dev ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

# Python зависимости
COPY requirements.txt /srv/requirements.txt
RUN pip install --upgrade pip && pip install -r /srv/requirements.txt

# (опционально) Node для to_markdown.ts
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
 && apt-get update && apt-get install -y nodejs \
 && npm i -g ts-node typescript \
 && rm -rf /var/lib/apt/lists/*

# Код
COPY app /srv/app
COPY asr_pipeline.py /srv/asr_pipeline.py
COPY to_markdown.py /srv/to_markdown.py

EXPOSE 5000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5000", "--reload"]
