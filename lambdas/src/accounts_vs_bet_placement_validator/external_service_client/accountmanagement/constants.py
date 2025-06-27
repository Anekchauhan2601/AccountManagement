from enum import IntEnum, StrEnum


class AccountManagementURLs(StrEnum):
    """
    Enums to API endpoints of AccountManagement
    """

    PATCH_BETTOR_BALANCE = "/accounts/{account_id}/bettor/bets/placement"
    PATCH_MANAGER_BALANCE = "/accounts/{account_id}/manager/bets/placement"


class RetryConstants(IntEnum):
    RETRY_ATTEMPTS = 3


class ErrorMessage(StrEnum):
    SOMETHING_WENT_WRONG = "Something went wrong"
    API_CALL_FAILED = "API Call to User Service failed"
