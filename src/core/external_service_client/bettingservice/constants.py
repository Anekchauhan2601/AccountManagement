from enum import Enum, StrEnum


class BettingServiceURLs(StrEnum):
    """
    Enums to save API endpoints of betting service
    """

    GET_SETTLED_BETS = "/betting/bets/settled"
    PNL_MARKETS_BY_USER_IDS = "/betting/pnl-markets-by-user-ids"
    PNL_MARKETS_IDS_BY_USER_IDS = "/betting/pnl-markets-ids-user-ids"
    PNL_BY_USER_IDS = "/betting/pnl-by-user-ids"
    GET_BETS_LIST = "/betting/bets-list"
    GET_SPORTS_BY_IDS = "/betfair/data/get-sport-by-ids"
    BETFAIR_MARKET_DETAILS_LIST = "/betfair/data/markets/list"
    EVENTS = "/betfair/data/get-event-by-ids"


class BetStatusType(StrEnum):
    FAILED = "FAILED"
    WON = "WON"
    LOST = "LOST"
    LAPSED = "LAPSED"
    VOIDED = "VOIDED"
    CANCELLED = "CANCELLED"
    UNMATCHED_CANCELLED = "UNMATCHED_CANCELLED"
    MATCHED = "MATCHED"


class BettingConstants(Enum):
    API_RETRY_DELAY = 0.5  # SECONDS
    API_MSG_MAX_RETRY = 3
    API_TIMEOUT = 5  # SECONDS
