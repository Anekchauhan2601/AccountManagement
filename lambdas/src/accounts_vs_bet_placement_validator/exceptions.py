from typing import Any

from external_service_client.userservice.constants import ErrorMessage, StatusCode


class CustomException(Exception):
    """
    A custom exception class to raise necessary exceptions in the apps.
    """

    status_code = StatusCode.BAD_GATEWAY
    message: str = ErrorMessage.SOMETHING_WENT_WRONG.value

    def __init__(self, message: str | dict[str, Any] = None) -> None:
        if message:
            self.message = message


class BadRequestError(CustomException):
    """
    Custom exception for representing a bad request (HTTP 400).
    """

    status_code = StatusCode.BAD_REQUEST


class UnauthorizedError(CustomException):
    """
    Custom exception for representing an unauthorized request (HTTP 401).
    """

    status_code = StatusCode.UNAUTHORIZED


class ForbiddenError(CustomException):
    """
    Custom exception for representing a forbidden request (HTTP 403).
    """

    status_code = StatusCode.FORBIDDEN


class NotFoundError(CustomException):
    """
    Custom exception for representing a not found resource (HTTP 404).
    """

    status_code = StatusCode.NOT_FOUND


class AlreadyExistsError(CustomException):
    """
    Custom exception for representing a conflict due to resource already existing (HTTP 409).
    """

    status_code = StatusCode.ALREADY_EXISTS


class UnprocessableEntityError(CustomException):
    """
    Custom exception for representing an unprocessable entity (HTTP 422).
    """

    status_code = StatusCode.UNPROCESSABLE_ENTITY


class InternalServerError(CustomException):
    """
    Custom exception for representing an internal server error (HTTP 500).
    """

    status_code = StatusCode.INTERNAL_SERVER_ERROR


class APICallFailed(BadRequestError):
    """
    Exception class for raising API Call Fail.

    Attributes:
    - message (str): A message indicating that the API call failed
    """

    message = ErrorMessage.API_CALL_FAILED


class InvalidUsernamePassword(BadRequestError):
    """
    Exception class for raising invalid username or password error.
    """

    message = ErrorMessage.INVALID_USERNAME_PASSWORD


class NotEnoughPermissions(UnauthorizedError):
    """
    Error raised when user does not have enough permissions.
    """

    message = ErrorMessage.NOT_ENOUGH_PERMISSIONS


status_code_to_exception = {
    StatusCode.BAD_REQUEST: BadRequestError,
    StatusCode.UNAUTHORIZED: UnauthorizedError,
    StatusCode.FORBIDDEN: ForbiddenError,
    StatusCode.NOT_FOUND: NotFoundError,
    StatusCode.ALREADY_EXISTS: AlreadyExistsError,
    StatusCode.INTERNAL_SERVER_ERROR: InternalServerError,
    StatusCode.UNPROCESSABLE_ENTITY: UnprocessableEntityError,
}
