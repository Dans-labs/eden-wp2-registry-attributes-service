FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml README.md ./
RUN uv sync --no-dev --no-install-project

COPY src ./src

EXPOSE 8000

CMD ["uv", "run", "uvicorn", "registry_attributes_service.main:app", "--app-dir", "src", "--host", "0.0.0.0", "--port", "8000"]