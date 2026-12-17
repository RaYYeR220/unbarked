FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra worker --no-install-project
COPY unbarked ./unbarked
COPY bench ./bench
COPY worker ./worker
COPY .cache/tokenizer.json ./.cache/tokenizer.json
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
RUN useradd -m runner && mkdir -p /tmp/repos && chown -R runner /app /tmp/repos
USER runner
CMD ["sh", "-c", "uvicorn worker.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
