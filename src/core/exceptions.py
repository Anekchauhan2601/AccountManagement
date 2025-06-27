from typing import Any

from fastapi import status

from core.constants import ErrorMessage


class CustomException(Exception):
    """
    A custom exception class to raise necessary exceptions in the apps.
    """

    status_code = status.HTTP_502_BAD_GATEWAY
    message: str = ErrorMessage.SOMETHING_WENT_WRONG.value

    def __init__(self, message: str | dict[str, Any] = None) -> None:
        if message:
            self.message = message


class BadRequestError(CustomException):
    """
    Custom exception for representing a bad request (HTTP 400).
    """

    status_code = status.HTTP_400_BAD_REQUEST


class UnauthorizedError(CustomException):
    """
    Custom exception for representing an unauthorized request (HTTP 401).
    """

    status_code = status.HTTP_401_UNAUTHORIZED


class ForbiddenError(CustomException):
    """
    Custom exception for representing a forbidden request (HTTP 403).
    """

    status_code = status.HTTP_403_FORBIDDEN


class NotFoundError(CustomException):
    """
    Custom exception for representing a not found resource (HTTP 404).
    """

    status_code = status.HTTP_404_NOT_FOUND


class AlreadyExistsError(CustomException):
    """
    Custom exception for representing a conflict due to resource already existing (HTTP 409).
    """

    status_code = status.HTTP_409_CONFLICT


class UnprocessableEntityError(CustomException):
    """
    Custom exception for representing an unprocessable entity (HTTP 422).
    """

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY


class InvalidJWTTokenException(CustomException):
    """
    Custom exception for representing an invalid JWT token (HTTP 401).
    """

    status_code = status.HTTP_401_UNAUTHORIZED


class InternalServerError(CustomException):
    """
    Custom exception for representing an internal server error (HTTP 500).
    """

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR


class NotEnoughPermissions(UnauthorizedError):
    """
    Error raised when user does not have enough permissions.
    """

    message = ErrorMessage.NOT_ENOUGH_PERMISSIONS


class AccountSuspendedError(UnauthorizedError):
    """
    Exception class for representing the scenario when an account is suspended.

    Attributes:
    - message (str): A message indicating that the account is suspended.
    """

    message = ErrorMessage.ACCOUNT_SUSPENDED.value


status_code_to_exception = {
    status.HTTP_400_BAD_REQUEST: BadRequestError,
    status.HTTP_401_UNAUTHORIZED: NotEnoughPermissions,
    status.HTTP_403_FORBIDDEN: ForbiddenError,
    status.HTTP_404_NOT_FOUND: NotFoundError,
    status.HTTP_409_CONFLICT: AlreadyExistsError,
    status.HTTP_500_INTERNAL_SERVER_ERROR: InternalServerError,
    status.HTTP_422_UNPROCESSABLE_ENTITY: UnprocessableEntityError,
}


class BetLocked(UnauthorizedError):
    """
    Error raised when user account lock for bet place.
    """

    message = ErrorMessage.BET_LOCKED


class AccountSuspended(UnauthorizedError):
    """
    Error raised when user account is suspended.
    """

    message = ErrorMessage.ACCOUNT_SUSPENDED


class DepositWithdraw(UnauthorizedError):
    """
    Error raised when user account lock for deposit and withdraw.
    """

    message = ErrorMessage.DEPOSIT_WITHDRAW_LOCKED


class ChildDepositWithdraw(UnauthorizedError):
    """
    Error raised when user account lock for deposit and withdraw.
    """

    message = ErrorMessage.CHILD_DEPOSIT_WITHDRAW_LOCKED


class ChildSettlement(UnauthorizedError):
    """
    Error raised when user account suspend for settlement.
    """

    message = ErrorMessage.CHILD_SETTLEMENT_SUSPEND


class MaxDateRangeException(UnauthorizedError):
    """
    Custom exception for representing an unauthorized request (HTTP 401).
    """

    message = ErrorMessage.MAX_DATE_RANGE_ERROR
