FROM python:3.11-alpine AS builder

RUN --mount=type=cache,target=/var/cache/apk,sharing=shared \
  apk add build-base libffi-dev

COPY ./alembic.ini ./poetry.lock ./pyproject.toml /code/
COPY ./env.production /code/.env
COPY ./src /code

WORKDIR /code
RUN --mount=type=cache,target=/root/.cache,sharing=shared \
  pip install --upgrade pip &&\
  pip install poetry &&\
  poetry config virtualenvs.create false &&\
  poetry install --only main --no-root &&\
  pip uninstall -y poetry

FROM python:3.11-alpine AS runner

WORKDIR /code

ENV PYTHONUNBUFFERED 1
ENV PYTHONPATH "/code/src:${PYTHONPATH}"

COPY --from=builder /code /code
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin/alembic /usr/local/bin/alembic
COPY --from=builder /usr/local/bin/gunicorn /usr/local/bin/gunicorn
COPY --from=builder /usr/local/bin/opentelemetry-bootstrap /usr/local/bin/opentelemetry-bootstrap
COPY --from=builder /usr/local/bin/opentelemetry-instrument /usr/local/bin/opentelemetry-instrument

RUN addgroup -S apps && adduser -S app -G apps
USER app

RUN opentelemetry-bootstrap -a install

ENTRYPOINT ${OTEL_ENABLED:+opentelemetry-instrument} gunicorn apps.server:app --workers ${WORKERS:-1} --worker-class custom_worker.CustomWorker --bind 0.0.0.0:8000
