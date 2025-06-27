from enum import StrEnum


class ErrorMessage(StrEnum):
    UNAUTHORIZED = "Unauthorized"
    SOMETHING_WENT_WRONG = "Something went wrong"
    NOT_ENOUGH_PERMISSIONS = (
        "User doesn't exist or doesn't have enough permissions to perform this action"
    )
    MISSING_AUTHORIZATION_TOKEN = (
        "Authorization token not present in the request header"
    )
    INVALID_JWT_TOKEN = "Invalid Token"
    EXPIRED_TOKEN = "Expired Token"
    ERROR = "Error"
    BET_LOCKED = "User account locked for bet placement"
    DEPOSIT_WITHDRAW_LOCKED = "User account locked for deposit and withdraw"
    CHILD_DEPOSIT_WITHDRAW_LOCKED = "Child user account locked for deposit and withdraw"
    CHILD_SETTLEMENT_SUSPEND = (
        "Settlement is not possible for this account as the user account is suspended"
    )
    ACCOUNT_SUSPENDED = "Account is suspended"
    MAX_DATE_RANGE_ERROR = "The selected date range should not exceed 3 months."


class HTTPConstants(StrEnum):
    SUCCESS_MESSAGE = "SUCCESS"
    HTTP_SCHEME_NAME = "JWT Access Token"


USER_DOWNLINE_BETTORS_CACHE_TTL = 60 * 5  # seconds
ALL_IMMEDIATE_CHILD_ACCOUNTS_CACHE_TTL = 60 * 5
