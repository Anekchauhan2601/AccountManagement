from enum import Enum, IntEnum, StrEnum


class FailedMessage(StrEnum):
    REQUEST_FAILED = "HTTP Request Failed"


class SuccessMessage(StrEnum):
    SUCCESS = "SUCCESS"


class DataExportHeaders(StrEnum):
    """
    Enum class for headers value for Pdf and Excel file.
    """

    USER_NAME = "Username"
    ROLE = "Account Role"
    PARENT_USER_NAME = "Parent Username"
    BASE_POINTS = "Base Points"
    OWN_BALANCE = "User Own Bal"
    DOWNLINE_BALANCE = "User Down Bal"
    PROFIT_AND_LOSS = "User P&L"
    EXPOSURE = "Exposure"
    USER_RATE = "User Rate"
    CCY = "CCY"
    COMMENTS = "Comments"
    NO = "No"
    OWN_PNL = "Own P&L"


class SettledMarketHeaders(StrEnum):
    """
    Enum class for headers value for Pdf and Excel file.
    """

    MARKET_NAME = "Market Name"
    RESULT = "Result"
    START_DATE = "Start Date"
    SETTLED_DATE = "Settled Date"
    MARKET_PNL = "Market P&L"
    COMMISSION = "Commission"
    FINAL_PNL = "Final P&L"


class CasinoSettledMarketHeaders(StrEnum):
    """
    Enum class for headers value for Pdf and Excel file.
    """

    BETTOR_NAME = "Bettor Name"
    GAME_NAME = "Game"
    CLIENT_PNL = "Client P&L"
    OWN_PNL = "Own P&L"
    SETTLED_DATE = "Settled Date"
    TOTAL_STAKE = "Total Stake"
    PROVIDER = "Provider Name"
    CATEGORY = "Category"
    GAME_ID = "Game ID"


class PdfTableStyle(StrEnum):
    """
    Enum class for Pdf table style value.
    """

    BACK_GROUND = "BACKGROUND"
    TEXTCOLOR = "TEXTCOLOR"
    ALIGN = "ALIGN"
    FONTNAME = "FONTNAME"
    BOTTOM_PADDING = "BOTTOMPADDING"
    BOX = "BOX"
    GRID = "GRID"
    CENTER = "CENTER"
    HELVETICA_BOLD = "Helvetica-Bold"
    FONT_SIZE = "FONTSIZE"
    NORMAL = "Normal"
    LEFT = "LEFT"


class PdfTableStyleValue(IntEnum):
    """
    Enum class for Pdf table style.
    """

    BOTTOM_PADDING = 12
    FONT_SIZE = 5
    CELL_LENGTH = 20
    SR_COLUMN_WIDTH = 40
    BANKING_COLUMN_WIDTH = 50
    COLUMN_WIDTH = 55
    LONG_COLUMN_WIDTH = 70
    SHORT_COLUMN_WIDTH = 30


class RetryConstants(IntEnum):
    RETRY_ATTEMPTS = 3


class AccountUserType(StrEnum):
    ADMIN = "admins"
    CLIENT = "clients"


class TransactionExportHeaders(StrEnum):
    """
    Enum class for headers value for Pdf and Excel file.
    """

    DATE = "Date"
    COMMENTS = "Comments"
    CREDIT = "Credit"
    DEBIT = "Debit"
    BALANCE = "Balance"
    FROM_TO = "FromTo"
    REFID = "Ref ID"
    NO = "No"


class BettorTransactionExportHeaders(StrEnum):
    """
    Enum class for headers value for Pdf and Excel file.
    """

    NO = "No"
    BETTOR_NAME = "Bettor Name"
    COMMENTS = "Transaction Details"
    SETTLED_DATE = "Settled Date & Time"
    CREDIT = "Credit"
    DEBIT = "Debit"
    BALANCE = "Balance"
    FROM_TO = "FromTo"
    RESULT = "Result"
    PLACED_DATE_TIME = "Placed Date & Time"


class MarketSourceTypes(StrEnum):
    """
    Enum class for market source
    """

    BETFAIR = "Betfair"
    BOOKMAKER = "Bookmaker"
    FANCY = "Fancy"
    MANUAL_BOOKMAKER = "Manual Bookmaker"
    MANUAL_FANCY = "Manual Fancy"
    CASINO = "CASINO"


class RedisConfig(IntEnum):
    """
    Enum class for redis config
    """

    EXPIRY_TIME = 10
    HIERARCHICAL_IMMEDIATE_ACCOUNTS_TTL = 900  # seconds (15 minutes)


class CasinoRequestType(StrEnum):
    """
    Valid values for Casino request type
    """

    BET_REQUEST = "betrequest"
    RESULT_REQUEST = "resultrequest"
    ROLLBACK_REQUEST = "rollbackrequest"
    EXPOSURE_ENABLED_RESULT_REQUEST = "exposure_resultrequest"


class MaxDay(IntEnum):
    DAYS = 90


class RedisKeyFormats(Enum):
    """
    Enum to define the Redis key formats
    """

    BET_LOCK = "Locked-{user_id}"
    BET_LOCK_SETTLEMENT = "Locked-Settlement-{user_id}"
    BASE_POINT_SETTLING_PROCESS = "Basepoints-Locked-Settlement-{user_id}"
    HIERARCHICAL_IMMEDIATE_ACCOUNTS = (
        "HIERARCHICAL-IMMEDIATE-ACCOUNTS:{user_id}:{page}:{size}:{search}"
    )
    USER_DOWNLINE_BETTORS_KEY = (
        "downline-bettors-response:{user_id}:details:{include_details}"
    )
    ALL_IMMEDIATE_CHILD_ACCOUNTS = "ALL-IMMEDIATE-ACCOUNTS-CHILD:{user_id}"
    DOWNLINE_ACCOUNTS_CACHE_KEY_PATTERN = (
        "downline_accounts:{current_user_id}-{search}-{filter}-{page}-{size}-{role}"
    )


class RedisKeyConfig:
    """
    Configuration class to generate Redis keys based on the formats
    """

    @staticmethod
    def get_bet_lock_key(user_id):
        return RedisKeyFormats.BET_LOCK.value.format(user_id=user_id)

    @staticmethod
    def get_bet_lock_settlement_key(user_id):
        return RedisKeyFormats.BET_LOCK_SETTLEMENT.value.format(user_id=user_id)

    @staticmethod
    def get_base_points_bet_lock_settlement_key(user_id):
        return RedisKeyFormats.BASE_POINT_SETTLING_PROCESS.value.format(user_id=user_id)

    @staticmethod
    def get_hierarchical_immediate_accounts_key(user_id, page, size, search):
        return RedisKeyFormats.HIERARCHICAL_IMMEDIATE_ACCOUNTS.value.format(
            user_id=user_id, page=page, size=size, search=search
        )

    @staticmethod
    def get_user_downline_bettors_key(user_id: str, include_details: bool):
        return RedisKeyFormats.USER_DOWNLINE_BETTORS_KEY.value.format(
            user_id=user_id, include_details=include_details
        )

    @staticmethod
    def get_all_immediate_child_accounts_cache_key(user_id: str):
        return RedisKeyFormats.ALL_IMMEDIATE_CHILD_ACCOUNTS.value.format(
            user_id=user_id
        )


class RedisAuthExpiryConstants(IntEnum):
    DEMO_USER_EXP = 300
    NORMAL_USER_EXP = 3600


class BettorLossLimitConstants(IntEnum):
    MAX_LENGTH = 10000000
    MIN_LENGTH = 0


HIERARCHICAL_IMMEDIATE_ACCOUNTS_PATTERN = "*IMMEDIATE-ACCOUNTS:*"
DOWNLINE_ACCOUNTS_KEY_PATTERN = "downline_accounts:*"
MY_ACCOUNTS_KEY_PATTERN = "my-accounts:{user_id}*"


class ValidationErrorMessages(StrEnum):
    INCORRECT_DATE_RANGE = "Incorrect date range applied."


USER_DOWNLINE_BETTORS_CACHE_TTL = 60 * 5  # seconds

DOWNLINE_ACCOUNTS_CACHE_TTL = 3600  # 1 hour
