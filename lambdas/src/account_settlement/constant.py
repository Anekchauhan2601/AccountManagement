from enum import IntEnum, StrEnum


class CommissionValue(IntEnum):
    BETTOR = 0.02


class TransactionType(StrEnum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


class Type(StrEnum):
    DEPOSIT_WITHDRAW = "DEPOSIT_WITHDRAW"
    BASE_POINTS = "BASE_POINTS"
    BOOKMAKER = "BOOKMAKER"
    BETFAIR = "BETFAIR"
    FANCY = "FANCY"
    CASINO = "CASINO"
    ROLLBACK = "ROLLBACK"
    FANCY_ODD_EVEN = "FANCY_ODD_EVEN"


class MarketSourceTypes(StrEnum):
    """
    Enum class for market source
    """

    BETFAIR = "BETFAIR"
    BOOKMAKER = "BOOKMAKER"
    FANCY = "FANCY"
    MANUAL_BOOKMAKER = "MANUAL_BOOKMAKER"
    MANUAL_FANCY = "MANUAL_FANCY"
    FANCY_ODD_EVEN = "FANCY_ODD_EVEN"


class BatchSize(IntEnum):
    """
    Enum class for batch size
    """

    SIZE = 100


class SideType(StrEnum):
    BACK = "BACK"
    LAY = "LAY"


class RoleType(StrEnum):
    COMPANY_OWNER = "COMPANY_OWNER"
    MANAGER = "MANAGER"
    EMPLOYEE = "EMPLOYEE"
    GROUP_OWNER = "GROUP_OWNER"
    SUPER_ADMIN = "SUPER_ADMIN"
    ADMIN = "ADMIN"
    SUPER_MASTER = "SUPER_MASTER"
    MASTER = "MASTER"
    AGENT = "AGENT"
    OPERATOR = "OPERATOR"
    BETTOR = "BETTOR"


class MarketType(StrEnum):
    MATCH_ODDS = "MATCH_ODDS"
