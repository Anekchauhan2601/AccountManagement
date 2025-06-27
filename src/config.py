from enum import StrEnum
from typing import Any

from dotenv import load_dotenv
from pydantic import FieldValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings


class AppEnvironment(StrEnum):
    """
    Enum for the app environment.
    """

    LOCAL = "LOCAL"
    DEVELOPMENT = "DEVELOPMENT"
    PRODUCTION = "PRODUCTION"


class Settings(BaseSettings):
    """
    A settings class for the project defining all the necessary parameters within the
    apps through an object.
    """

    APP_NAME: str
    APP_VERSION: str = "0.0.1"
    APP_DEBUG: bool = False
    APP_PREFIX: str = "/api"
    APP_HOST: str
    APP_PORT: int
    APP_DOCS_URL: str = "/docs"
    APP_REDOC_URL: str = "/redoc"

    APP_ENVIRONMENT: AppEnvironment = AppEnvironment.LOCAL
    COMPANY_NAME: str
    BET_LOCK: bool

    # Sentry variables
    SENTRY_DSN: str | None = None

    @field_validator("SENTRY_DSN", mode="before")
    @classmethod
    def validate_sentry_dsn(
        cls, v: str | None, values: FieldValidationInfo
    ) -> str | None:
        """
        Ensure sentry is present when app environment is production.
        """
        if values.data.get("APP_ENVIRONMENT") == AppEnvironment.PRODUCTION:
            if not v:
                raise ValueError("Sentry DSN is required in production environment")
        return v

    # Database variables
    DATABASE_USER: str | None = None
    DATABASE_PASSWORD: str | None = None
    DATABASE_HOST: str | None = None
    DATABASE_PORT: str | None = None
    DATABASE_NAME: str | None = None
    DATABASE_URL: str

    @model_validator(mode="before")
    @classmethod
    def assemble_db_url(cls, v: dict[str, Any]) -> dict[str, Any]:
        """
        Create a Database URL from the settings provided in the .env file.
        """
        if "DATABASE_URL" in v:
            return v

        database_user = v.get("DATABASE_USER")
        database_password = v.get("DATABASE_PASSWORD")
        database_host = v.get("DATABASE_HOST")
        database_port = v.get("DATABASE_PORT")
        database_name = v.get("DATABASE_NAME")

        if not all(
            [
                database_user,
                database_password,
                database_host,
                database_port,
                database_name,
            ]
        ):
            raise ValueError("Incomplete database connection information")

        v.update(
            {
                "DATABASE_URL": f"postgresql+asyncpg://{database_user}:{database_password}@{database_host}:{database_port}/{database_name}"
                # noqa
            }
        )
        return v

    ALEMBIC_ROOT_LOG_LEVEL: str

    # Redis variables
    REDIS_URL: str
    NAMESPACE: str

    @model_validator(mode="before")
    @classmethod
    def assemble_redis_url(cls, v: dict[str, Any]) -> dict[str, Any]:
        """
        Create a Redis URL from the settings provided in the .env file.
        """
        if "REDIS_URL" in v:
            return v

        namespace = v.get("NAMESPACE")

        v.update({"REDIS_URL": f"redis://redis.{namespace}.svc.cluster.local:6379"})
        return v

    # User service variables
    USER_SERVICE_HOST: str | None = None
    USER_SERVICE_PORT: str | None = None
    USER_SERVICE_URL: str

    @model_validator(mode="before")
    @classmethod
    def assemble_user_service_url(cls, v: dict[str, Any]) -> dict[str, Any]:
        """
        Create a User Service URL from the settings provided in the .env file.
        """
        if "USER_SERVICE_URL" in v:
            return v

        user_service_host = v.get("USERSERVICE_SERVICE_HOST")
        user_service_port = v.get("USERSERVICE_SERVICE_PORT")

        if not all([user_service_host, user_service_port]):
            raise ValueError("Incomplete user service URL information")

        v.update(
            {"USER_SERVICE_URL": f"http://{user_service_host}:{user_service_port}"}
        )
        return v

    # Betting service variables
    BETTING_SERVICE_HOST: str | None = None
    BETTING_SERVICE_PORT: str | None = None
    BETTING_SERVICE_URL: str
    FANCYDATA_SERVICE_URL: str
    BOOKMAKER_SERVICE_URL: str
    CASINO_SERVICE_URL: str

    @model_validator(mode="before")
    @classmethod
    def assemble_betting_service_url(cls, v: dict[str, Any]) -> dict[str, Any]:
        """
        Create a Betting Service URL from the settings provided in the .env file.
        """
        if "BETTING_SERVICE_URL" in v:
            return v

        betting_service_host = v.get("BETTINGSERVICE_SERVICE_HOST")
        betting_service_port = v.get("BETTINGSERVICE_SERVICE_PORT")

        if not all([betting_service_host, betting_service_port]):
            raise ValueError("Incomplete betting service URL information")

        v.update(
            {
                "BETTING_SERVICE_URL": f"http://{betting_service_host}:{betting_service_port}"
            }
        )
        return v

    @property
    def is_production(self) -> bool:
        """
        Check if the app is running in production mode.
        """
        return self.APP_ENVIRONMENT == AppEnvironment.PRODUCTION

    @property
    def is_development(self) -> bool:
        """
        Check if the app is running in development mode.
        """
        return self.APP_ENVIRONMENT == AppEnvironment.DEVELOPMENT

    @property
    def is_local(self) -> bool:
        """
        Check if the app is running in local mode.
        """
        return self.APP_ENVIRONMENT == AppEnvironment.LOCAL

    @property
    def debug(self) -> bool:
        """
        Check if the app is running in debug mode.
        """
        return self.is_local

    @debug.setter
    def debug(self, value: bool) -> None:
        """
        Set the app to run in debug mode.
        """
        if value:
            self.APP_ENVIRONMENT = AppEnvironment.LOCAL
        else:
            self.APP_ENVIRONMENT = AppEnvironment.PRODUCTION

    @property
    def docs_url(self) -> str | None:
        """
        Check if the app is running in debug mode or development mode.
        """
        return self.APP_DOCS_URL if self.debug or self.is_development else None

    @property
    def redoc_url(self) -> str:
        """
        Check if the app is running in debug mode or development mode.
        """
        return self.APP_REDOC_URL if self.debug or self.is_development else None

    @property
    def reload(self) -> bool:
        """
        Return bool to reload the app.
        """
        return self.debug

    @property
    def log_level(self) -> str:
        """
        Check if the app is running in debug mode or development mode.
        """
        return "debug" if self.debug else "info"


load_dotenv(override=True)
settings = Settings()  # type: ignore
