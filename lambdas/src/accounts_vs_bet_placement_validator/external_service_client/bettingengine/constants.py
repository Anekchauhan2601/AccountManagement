from enum import IntEnum, StrEnum


class BettingEngineURLs(StrEnum):
    """
    Enums to save API endpoints of userService
    """

    GET_BETS = "/bettingengine/betting/all-bets"


class RetryConstants(IntEnum):
    RETRY_ATTEMPTS = 3


class ErrorMessage(StrEnum):
    SOMETHING_WENT_WRONG = "Something went wrong"
    API_CALL_FAILED = "API Call to Betting Engine Service failed"
