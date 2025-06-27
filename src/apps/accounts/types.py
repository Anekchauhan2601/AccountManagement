from enum import IntEnum, StrEnum


class TransactionType(StrEnum):
    DEBIT = "Debit"
    CREDIT = "Credit"


class Type(StrEnum):
    DEPOSIT_WITHDRAW = "DEPOSIT_WITHDRAW"
    BASE_POINTS = "BASE_POINTS"
    BOOKMAKER = "BOOKMAKER"
    BETFAIR = "BETFAIR"
    FANCY = "FANCY"
    CASINO = "CASINO"
    ROLLBACK = "ROLLBACK"


class SettledBettingType(StrEnum):
    BOOKMAKER = "BOOKMAKER"
    BETFAIR = "BETFAIR"
    FANCY = "FANCY"


class MainBettingType(StrEnum):
    ODDS = "ODDS"
    AH_SINGLE = "ASIAN_HANDICAP_SINGLE_LINE"
    AH_DOUBLE = "ASIAN_HANDICAP_DOUBLE_LINE"
    LINE = "LINE"
    BOOKMAKER = "BOOKMAKER"
    FANCY = "FANCY"
    FANCY_ODD_EVEN = "FANCY_ODD_EVEN"


class UserSearchKey(StrEnum):
    USER_NAME = "username"
    FIRST_NAME = "name"


class AccountUsersSearchKey(StrEnum):
    USER_NAME = "username"
    FIRST_NAME = "name"
    IP_ADDRESS = "ip_address"


class TransactionRequestType(StrEnum):
    Settlement = "Settlement"


class BasePointRequestType(StrEnum):
    Credit = "Credit"
    Withdraw = "Withdraw"


class SortByType(StrEnum):
    ACCOUNT_ROLE = "role"
    USER_RATE = "user_rate"
    CCY = "currency"
    USER_NAME = "username"
    BASE_POINTS = "base_points"
    OWN_BALANCE = "own_balance"
    EXPOSURE = "exposure"
    COMMENTS = "comments"
    PNL = "profit_and_loss"
    DOWNLINE_BALANCE = "downline_balance"
    OWN_PNL = "own_profit_and_loss"


class AccountAllDownlineUserSortByType(StrEnum):
    USERNAME = "username"
    ROLE = "role"
    PARENT_USERNAME = "parent_username"
    PARENT_KEY = "parent_key"
    IS_SUSPEND = "is_suspend"
    USER_RATE = "user_rate"
    CURRENCY = "currency"
    BASE_POINTS = "base_points"
    OWN_BALANCE = "own_balance"
    DOWNLINE_BALANCE = "downline_balance"
    PROFIT_AND_LOSS = "profit_and_loss"
    OWN_PROFIT_AND_LOSS = "own_profit_and_loss"
    EXPOSURE = "exposure"


class AccountsSortByType(StrEnum):
    ACCOUNT_ROLE = "account_role"
    USER_RATE = "user_rate"
    CCY = "ccy"
    USER_NAME = "user_name"
    BASE_POINTS = "base_points"
    OWN_BALANCE = "own_balance"
    EXPOSURE = "exposure"
    PNL = "profit_and_loss"
    DOWNLINE_BALANCE = "downline_balance"


class SortType(StrEnum):
    ASC = "asc"
    DESC = "desc"


class FileType(StrEnum):
    EXCEL = "excel"
    PDF = "pdf"


class FileMediaType(StrEnum):
    EXCEL_MEDIA_TYPE = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    PDF_MEDIA_TYPE = "application/pdf"


class DataExportGoalType(StrEnum):
    CHILD_ACCOUNTS = "childaccounts"
    MY_ACCOUNTS = "myaccounts"


class DecimalPlaces(IntEnum):
    NO_OF_DECIMAL = 4


class FilterTransactionType(StrEnum):
    ALL_TRANSACTIONS = "all_transactions"
    DEPOSITS = "deposits"
    WITHDRAWAL = "withdrawal"
    BASE_POINTS = "base_points"


class ExportUserType(StrEnum):
    CLIENTS = "clients"
    BETTORS = "bettors"


class UserType(StrEnum):
    ADMINS = "admins"
    CLIENTS = "clients"


class DateFormat(StrEnum):
    DATE = "%d-%b-%Y %H:%M:%S"
    DISPLAY_DATE = "%d/%m/%Y"
    DISPLAY_FORMAT = "%d %b, %Y %I:%M"
    IST_DATE_FORMAT = "%Y-%m-%d %H:%M:%S.%f"
    EXPORT_DATE_FORMAT = "%Y-%m-%dT%H:%M:%S"


class BetStatusType(StrEnum):
    FAILED = "FAILED"
    WON = "WON"
    LOST = "LOST"
    LAPSED = "LAPSED"
    VOIDED = "VOIDED"
    CANCELLED = "CANCELLED"
    UNMATCHED_CANCELLED = "UNMATCHED_CANCELLED"
    UNMATCHED = "UNMATCHED"
    PARTIALLY_MATCHED = "PARTIALLY_MATCHED"
    MATCHED = "MATCHED"


class BetSearchKey(StrEnum):
    STAKE = "stake"
    USERNAME = "username"
    IP_ADDRESS = "ip_address"


class BetMarketSource(StrEnum):
    BETFAIR = "Betfair"
    FANCY = "Fancy"
    BOOKMAKER = "Bookmaker"


class ColumnLevelFilter(StrEnum):
    USER_RATE = "user-rate"
    ROLE = "role"
    CCY = "ccy"


class FilterType(StrEnum):
    ALL_TRANSACTIONS = "ALL_TRANSACTIONS"
    DEPOSIT_WITHDRAW = "DEPOSIT_WITHDRAW"
    BASE_POINTS = "BASE_POINTS"
    BOOKMAKER = "BOOKMAKER"
    BETFAIR = "BETFAIR"
    FANCY = "FANCY"
    CASINO = "CASINO"


class CreditFilterType(StrEnum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"
