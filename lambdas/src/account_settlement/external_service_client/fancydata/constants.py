from enum import Enum, StrEnum


class FancyDataURLs(StrEnum):
    """
    Enums to save API endpoints of Account Managment
    """

    MARKET_DETAILS = "/events/markets"


class FancyConstants(Enum):
    API_RETRY_DELAY = 0.5  # SECONDS
    API_MSG_MAX_RETRY = 3
    API_TIMEOUT = 5  # SECONDS
