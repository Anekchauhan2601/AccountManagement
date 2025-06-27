# Account Management Service

## Setting Up Python Environment

- Ensure that you have the correct Python version installed: 3.11. We recommend using pyenv for version management.
- For installing poetry, it is suggested to install pipx first.
  - `pip install pipx`
  - `pipx ensurepath`
- Install Poetry by running `pipx install poetry`

## Installing Dependencies

- Install project dependencies with `poetry install`
- Set up pre-commit hooks with `pre-commit install`

## Running the Project

```bash
cd src/

#important
export PYTHONPATH=$(pwd):$PYTHONPATH
# make-migrations
alembic revision --autogenerate -m "<msg if any>"
# migrate
alembic upgrade head
# rollback (when required)
alembic downgrade -1
# run server (on local)
cd src/
uvicorn apps.server:app --workers 1 --reload --host 0.0.0.0 --port 8000 
or
gunicorn apps.server:app --workers 3 --worker-class custom_worker.CustomWorker --bind 0.0.0.0:8000
```

## Local Develpment

Use the docker-compose.yml file to run the PostgreSQL and Redis container as needed.

```bash
docker compose up -d
```
