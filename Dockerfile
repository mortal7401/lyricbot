FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-noto-core libraqm0 libfribidi0 libharfbuzz0b ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY requirements.txt .
RUN uv pip install --system --index-strategy unsafe-best-match \
      --extra-index-url https://download.pytorch.org/whl/cpu \
      torch==2.5.1 torchaudio==2.5.1 \
 && uv pip install --system -r requirements.txt
COPY . .
CMD ["python", "bot.py"]
