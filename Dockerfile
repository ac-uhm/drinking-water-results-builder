FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /uvx /bin/
WORKDIR /app

# Dependencies first, so a code change reuses this cached layer.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

COPY . .
RUN uv sync --locked --no-dev

# No secrets here: LLM_API_KEY, LLM_BASE_URL, DATABASE_URL, LOGFIRE_TOKEN and
# SESSION_SECRET come from the environment when the container starts (Secret
# Manager on Cloud Run).
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PORT=8080
EXPOSE 8080

# fastapi run reads PORT when --port is not given; Cloud Run sets its own PORT.
CMD ["fastapi", "run", "app/main.py", "--host", "0.0.0.0"]
