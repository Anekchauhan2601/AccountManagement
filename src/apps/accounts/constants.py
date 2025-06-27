from enum import Enum, IntEnum, StrEnum


class UserPermissions(StrEnum):
    BETFAIR_ACCOUNTS_CURRENCIES_PERMISSION = "betfair-accounts-currencies"
    CREATE_ACCOUNT = "create-account"
    BANKING = "banking"
    LIVEMARKETS = "live-markets"
    MY_ACCOUNTS = "my-accounts"


class UserErrorMessage(StrEnum):
    SUPER_ADMIN_NOT_FOUND = "Super admin(s) doesn't exist"
    USER_NOT_FOUND = "User not found"
    USER_ALREADY_EXISTS = "User already exists"
    EXCESS_PERMISSIONS_ASSIGNED = (
        "Assigned permission are not allowed for the parent user"
    )
    SEARCH_AND_FILTER_REQUIRED = (
        "Both search and filter parameters must be specified simultaneously."
    )
    CHILD_USER_NOT_FOUND = (
        "The given user is not a immediate child user of the current user."
    )
    INVALID_TRANSACTION_CODE = "Invalid transaction code"
    IMPROPER_TRANSACTION_CODE = "Transaction Code should be of 6 digits"
    IMPROPER_USER_RATE = "User rate should be decimal"
    SORT_BY_AND_SORT_ORDER_REQUIRED = (
        "Both sort-by and sort-order parameters must be specified simultaneously."
    )
    INVALID_LOSS_LIMIT = "Loss Limit should not be less than the current exposure value"
    LOSS_LIMIT_REACHED = "Loss Limit is reached. No more bets are allowed"
    LOSS_LIMIT_MAX_ERROR_MESSAGE = "Value cross max loss limit"
    LOSS_LIMIT_MIN_ERROR_MESSAGE = "Loss limit cannot be negative"


class BankingErrorMessage(StrEnum):
    BASE_POINT_LIMIT_EXCEEDED = "The Amount to transfer is invalid, it exceeds the parent's current balance / base points"
    BASE_POINT_ALREADY_ASSIGNED = "Base points already allocated"
    INCORRECT_PL_AMOUNT = "The settle PnL is higher than the actual PnL"
    INCORRECT_WITHDRAWAL_AMOUNT = (
        "The Amount to withdraw is invalid, it exceeds the current balance"
    )
    CHANGE_IN_PL_AMOUNT = "Change in profit and loss amount"
    BASE_POINT_TRANSFER_SUCCESSFULLY = (
        "basepoint credited successfully to the child account"
    )
    SETTLEMENT_COMPLETED = "The settlement has been successfully completed."
    BET_LOCK_SETTLEMENT = "Settling in progress – please wait a few seconds"
    NOT_ENOUGH_BALANCE = "You do not have enough balance to place this bet"
    AMOUNT_WITHDRAW_SUCCESSFULLY = (
        "basepoint withdrawn successfully from the child account"
    )
    COMMENT_UPDATE_SUCCESSFULLY = "child account comment updated successfully"
    AMOUNT_INSUFFICIENT = "The Amount to transfer is invalid, it exceeds the child’s current balance / base points"
    SETTLE_PNL = "The settle PnL is incorrect. It exceeds the parent's current balance"


class TransactionRequestValidationMessage(StrEnum):
    UNUSED_ACCOUNT_PARAMETER = (
        "For Credit type transactions, the accounts parameter is unused."
    )
    FIELD_REQUIRED = "Field required"
    AMOUNT_GREATER_THAN_ZERO = "Amount should be greater than 0."
    AMOUNT_LESS_THAN_ZERO = "Amount should be less than 0."
    UNUSED_ACCOUNT_OR_AMOUNT_PARAMETER = (
        "'to_account' and 'amount' parameters should not be required outside the "
        "'accounts' list for this Settlement transaction type."
    )


class ErrorMessageConstants(StrEnum):
    API_CALL_FAILED = "API Call to User Service failed"
    NOT_ENOUGH_BALANCE = "Insufficient balance to place bet"
    NO_RECORDS_FOUND = "No Records Found"
    BET_LOCK = "Bet Lock! Bettor cannot place new bet"
    BET_NOT_RESERVED = "Bet Amount is not Reserved"
    BET_AMOUNT_NOT_SAME = "Reserved Amount and Current Bet Amount is different"
    ONGOING_BETS_RECORD_NOT_FOUND = "Ongoing bets record not found"
    ACCOUNT_BETS_NOT_FOUND = "Account bets record not found"
    INVALID_CASINO_BALANCE_UPDATE = "Invalid balance update request for Casino"
    BASE_POINT_SETTLING_PROCESS = (
        "Basepoint Deposit\Withdrawal in Process - Please wait a few seconds"
    )
    INVALID_DATE = "Both start_date and end_date must be provided together."
    ACCOUNT_SIDE_ANNOUNCEMENT_FAIL = "Account Side Announcement Fail"


class DateFormate(StrEnum):
    DBY_FORMATE = "%d-%b-%Y"


class ReportsConstants(StrEnum):
    COMMENTS = "-"


class AccountsConstants(IntEnum):
    COMMISSION = 2
    LOSS_LIMIT = 1000000000
    ROUND_UP = 2
    MARKET_COMMISSION = 2


class AccountsDecimalConstants(Enum):
    USER_RATE = 0


class TransactionCodeConstants(IntEnum):
    TRANSACTION_CODE_RETRIES = 5


role_map = {
    "COMPANY_OWNER": "CO",
    "MANAGER": "MGR",
    "EMPLOYEE": "EMP",
    "GROUP_OWNER": "GO",
    "SUPER_ADMIN": "SA",
    "ADMIN": "AD",
    "SUPER_MASTER": "SM",
    "MASTER": "MS",
    "AGENT": "AG",
    "OPERATOR": "OPR",
    "BETTOR": "Bettor",
}
