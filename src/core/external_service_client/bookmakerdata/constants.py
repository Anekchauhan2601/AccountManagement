from enum import Enum, StrEnum


class BookMakerDataURLs(StrEnum):
    """
    Enums to save API endpoints of BookMaker service
    """

    BOOKMAKER_MARKET_DETAILS_LIST = "/events/markets/list"


class BookMakerConstants(Enum):
    API_RETRY_DELAY = 0.5  # SECONDS
    API_MSG_MAX_RETRY = 3
    API_TIMEOUT = 5  # SECONDS
