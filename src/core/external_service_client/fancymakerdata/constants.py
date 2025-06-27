from enum import Enum, StrEnum


class FancyDataURLs(StrEnum):

    FANCY_MARKET_DETAILS_LIST = "/events/markets/list"
    FANCY_MARKET_DETAILS_WITH_ODDS = "/events"


class FancyConstants(Enum):
    API_RETRY_DELAY = 0.5  # SECONDS
    API_MSG_MAX_RETRY = 3
    API_TIMEOUT = 5  # SECONDS
