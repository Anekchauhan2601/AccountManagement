from enum import IntEnum, StrEnum


class BettingServiceURLs(StrEnum):
    """
    Enums to save API endpoints of betting service
    """

    GET_MARKET_INFORMATION = "/betting/bets/market/details"
    GET_BETS_DATA = "/betting/bets/data"
    UPDATE_PNL_MARKET_BY_USER = "/betting/update-pnl-market-by-user"
    EVENTS = "/betfair/data/get-event-by-ids"


class StatusCode(IntEnum):
    SUCCESS = 200


class BetSideType(StrEnum):
    BACK = "BACK"
    LAY = "LAY"
    YES = "YES"
    NO = "NO"


class Type(StrEnum):
    BETFAIR = "BETFAIR"
