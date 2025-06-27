from enum import IntEnum, StrEnum


class UserServiceURLs(StrEnum):
    """
    Enums to save API endpoints of userService
    """

    GET_UPLINE_ACCOUNTS = "/accounts/upline-accounts"
    AUTH_LOGIN = "/auth/login"


class RetryConstants(IntEnum):
    RETRY_ATTEMPTS = 3


class ErrorMessage(StrEnum):
    SOMETHING_WENT_WRONG = "Something went wrong"
    API_CALL_FAILED = "API Call to User Service failed"
    INVALID_USERNAME_PASSWORD = "Invalid Username or Password"
    NOT_ENOUGH_PERMISSIONS = (
        "User doesn't exist or doesn't have enough permissions to perform this action"
    )


class StatusCode(IntEnum):
    BAD_REQUEST = 400
    UNAUTHORIZED = 401
    FORBIDDEN = 403
    NOT_FOUND = 404
    ALREADY_EXISTS = 409
    UNPROCESSABLE_ENTITY = 422
    INTERNAL_SERVER_ERROR = 500
    BAD_GATEWAY = 502
    SUCCESS = 200
    CREATED = 201
