from fastapi import FastAPI, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from core.exceptions import CustomException
from core.utils import logger


def start_exception_handlers(_app: FastAPI) -> None:
    """
    Defining Exception Handlers.
    """

    @_app.exception_handler(RequestValidationError)
    async def validation_exception_handler(*args) -> JSONResponse:
        """
        Handler for all the :class:`RequestValidationError` raised within the apps.
        """
        exc = args[1]
        logger.exception(f"{exc.__class__.__name__}: {exc.errors()}")
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "success": False,
                "code": status.HTTP_422_UNPROCESSABLE_ENTITY,
                "message": exc.errors()[0].get("msg"),
            },
        )

    @_app.exception_handler(CustomException)
    async def custom_exception_handler(*args) -> JSONResponse:
        """
        Handler for all the :class:`CustomException` raised within the apps.
        """
        exc = args[1]
        logger.exception(f"{exc.__class__.__name__}: {exc.message}")
        return JSONResponse(
            status_code=exc.status_code,
            content={"success": False, "code": exc.status_code, "message": exc.message},
        )
