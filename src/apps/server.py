from fastapi import FastAPI, status
from fastapi.responses import JSONResponse

from apps.accounts.controllers.accounts_controller import router as account_router
from apps.handlers import start_exception_handlers
from config import settings


def init_routers(_app: FastAPI) -> None:
    """
    Initialize all routers.
    """
    _app.include_router(account_router)
    return None


def root_health_path(_app: FastAPI) -> None:
    """
    Health Check Endpoint.
    """

    @_app.get("/", include_in_schema=False)
    def root() -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"success": True, "code": status.HTTP_200_OK, "message": "SUCCESS"},
        )

    @_app.get("/healthcheck", include_in_schema=False)
    def healthcheck() -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"success": True, "code": status.HTTP_200_OK, "message": "SUCCESS"},
        )

    return None


def create_app() -> FastAPI:
    """
    Initialize FastAPI apps.
    """
    _app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        debug=settings.debug,
        docs_url=settings.docs_url,
        redoc_url=settings.redoc_url,
        swagger_ui_parameters={
            "defaultModelsExpandDepth": -1,
            "displayRequestDuration": True,
            "tryItOutEnabled": True,
            "requestSnippetsEnabled": True,
            "withCredentials": True,
            "persistAuthorization": True,
        },
    )

    init_routers(_app)
    root_health_path(_app)
    start_exception_handlers(_app)

    return _app


app = create_app()
