FROM python:3.12-slim AS build
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends build-essential curl \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.12.8
COPY scripts/install-runtime.sh scripts/
RUN sh scripts/install-runtime.sh

FROM python:3.12-slim
WORKDIR /app
ENV PATH="/app/.venv/bin:${PATH}" \
    DEER_FLOW_PROJECT_ROOT=/app DEER_FLOW_HOME=/app/.deer-flow \
    DEER_FLOW_CONFIG_PATH=/app/config.yaml PYTHONUNBUFFERED=1
COPY --from=build /app/.venv /app/.venv
COPY config.yaml agent_service.py ./
RUN useradd --create-home --uid 10001 agent && mkdir -p /app/.deer-flow \
    && chown agent:agent /app/.deer-flow
USER agent
EXPOSE 8000
CMD ["uvicorn", "agent_service:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
