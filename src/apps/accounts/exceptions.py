from apps.accounts.constants import (
    BankingErrorMessage,
    ErrorMessageConstants,
    TransactionRequestValidationMessage,
    UserErrorMessage,
)
from core.exceptions import (
    AlreadyExistsError,
    BadRequestError,
    CustomException,
    NotFoundError,
    UnauthorizedError,
    UnprocessableEntityError,
)


class UserNotFound(NotFoundError):
    """
    User not found
    """

    message: str = UserErrorMessage.USER_NOT_FOUND


class UserAlreadyExists(AlreadyExistsError):
    """
    Error raised when username already exists.
    """

    message = UserErrorMessage.USER_ALREADY_EXISTS


class SearchAndFilterRequired(UnprocessableEntityError):
    """
    Exception class when Either search or filter  specified.
    """

    message = UserErrorMessage.SEARCH_AND_FILTER_REQUIRED


class ExcessPermissionAssigned(UnauthorizedError):
    """
    Error raised when excess permissions are assigned.
    """

    message = UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED


class BasePointAlreadyAssigned(AlreadyExistsError):
    """
    Error raised when base point already assigned.
    """

    message = BankingErrorMessage.BASE_POINT_ALREADY_ASSIGNED


class AmountInvalid(CustomException):
    """
    Error raised when base point insufficient.
    """

    message = BankingErrorMessage.AMOUNT_INSUFFICIENT


class BasePointLimitExceeded(BadRequestError):
    """
    Error raised when base point limit exceeded.
    """

    message = BankingErrorMessage.BASE_POINT_LIMIT_EXCEEDED


class InvalidTransactionCodeError(BadRequestError):
    """
    Exception class for Invalid transaction code.
    """

    message = UserErrorMessage.INVALID_TRANSACTION_CODE


class UnusedAccountParameter(UnprocessableEntityError):
    """
    Exception class for account parameter is not needed.
    """

    message = TransactionRequestValidationMessage.UNUSED_ACCOUNT_PARAMETER


class FieldRequired(UnprocessableEntityError):
    """
    Exception class for filed required.
    """

    message = TransactionRequestValidationMessage.FIELD_REQUIRED


class AmountGreaterThanZero(UnprocessableEntityError):
    """
    Exception class for amount greater than zero.
    """

    message = TransactionRequestValidationMessage.AMOUNT_GREATER_THAN_ZERO


class AmountLessThanZero(UnprocessableEntityError):
    """
    Exception class for amount less than zero.
    """

    message = TransactionRequestValidationMessage.AMOUNT_LESS_THAN_ZERO


class InvalidTransactionCode(UnprocessableEntityError):
    """
    Invalid Transaction Code Error
    """

    message: str = UserErrorMessage.IMPROPER_TRANSACTION_CODE


class InvalidUserRate(UnprocessableEntityError):
    """
    Invalid Transaction Code Error
    """

    message: str = "User rate must have at most 2 decimal places."


class SortByAndSortOrderRequired(UnprocessableEntityError):
    """
    Exception class when Either search or filter  specified.
    """

    message: str = UserErrorMessage.SORT_BY_AND_SORT_ORDER_REQUIRED


class APICallFailed(BadRequestError):
    """
    Exception class for raising API Call Fail.

    Attributes:
    - message (str): A message indicating that the API call failed
    """

    message = ErrorMessageConstants.API_CALL_FAILED


class NotEnoughBalance(BadRequestError):
    """
    Exception class for raising not enough balance error.
    """

    message = ErrorMessageConstants.NOT_ENOUGH_BALANCE


class NoRecordsFound(NotFoundError):
    """
    Exception class for raising not records found
    """

    message = ErrorMessageConstants.NO_RECORDS_FOUND


class BetLock(BadRequestError):
    """
    Exception class for raising bettor locked
    """

    message = ErrorMessageConstants.BET_LOCK


class SettingProcess(BadRequestError):
    """
    Exception class for raising bettor locked
    """

    message = BankingErrorMessage.BET_LOCK_SETTLEMENT


class BasePointsSettingProcess(BadRequestError):
    """
    Exception class for raising bettor locked
    """

    message = ErrorMessageConstants.BASE_POINT_SETTLING_PROCESS


class AccountSideAnnouncementFail(BadRequestError):
    """
    Exception class for raising bettor locked
    """

    message = ErrorMessageConstants.ACCOUNT_SIDE_ANNOUNCEMENT_FAIL


class BetAmountNotReserved(BadRequestError):
    """
    Exception class for raising bet amount not reserved
    """

    message = ErrorMessageConstants.BET_NOT_RESERVED


class BetAmountNotSame(BadRequestError):
    """
    Exception class for raising bet amount not same
    """

    message = ErrorMessageConstants.BET_AMOUNT_NOT_SAME


class InvalidLossLimit(BadRequestError):
    """
    Exception class for raising invalid loss limit
    """

    message = UserErrorMessage.INVALID_LOSS_LIMIT


class LossLimitReached(BadRequestError):
    """
    Exception class for loss limit reach
    """

    message = UserErrorMessage.LOSS_LIMIT_REACHED


class OngoingBetRecordNotFound(BadRequestError):
    """
    Exception class for ongoing bet model not found
    """

    message = ErrorMessageConstants.ONGOING_BETS_RECORD_NOT_FOUND


class AccountBetsRecordNotFound(BadRequestError):
    """
    Exception class for account bets model not found
    """

    message = ErrorMessageConstants.ACCOUNT_BETS_NOT_FOUND


class InvalidCasinoBalanceUpdate(BadRequestError):
    """
    Exception class for invalid balance update for Casino request
    """

    message = ErrorMessageConstants.INVALID_CASINO_BALANCE_UPDATE


class InvalidDateException(BadRequestError):
    """
    Exception raised when an invalid date range is provided.
    """

    message = ErrorMessageConstants.INVALID_DATE


class LossLimitMaxError(BadRequestError):
    message = UserErrorMessage.LOSS_LIMIT_MAX_ERROR_MESSAGE


class LossLimitMinError(BadRequestError):
    message = UserErrorMessage.LOSS_LIMIT_MIN_ERROR_MESSAGE
