from enum import StrEnum


class UserServiceURLs(StrEnum):
    """
    Enums to save API endpoints of userService
    """

    GET_SELF = "/accounts/self"
    GET_CHILD_ACCOUNTS = "/accounts/child-accounts"
    GET_RELATED_ACCOUNTS = "/accounts/related-accounts"
    GET_EMP_OPR_ACCOUNTS = "/accounts/opr-emp-accounts"
    GET_RELATED_DOWNLINE_ACCOUNTS = "/accounts/related-downline-accounts"
    GET_RELATED_DOWNLINE_ACCOUNTS_HAS_CHILD = (
        "/accounts/related-downline-accounts/has-child"
    )
    GET_IMMEDIATE_ACCOUNTS = "/hierarchical/accounts/immediate-accounts"
    GET_IMMEDIATE_CHILD_ACCOUNTS = "/accounts/immediate-child-accounts"
    GET_ALL_IMMEDIATE_CHILD_ACCOUNTS = "/accounts/all-immediate-accounts"
    GET_IMMEDIATE_CHILD_ACCOUNTS_BY_ID = "/accounts/immediate-accounts-by-ids"
    GET_ACCOUNTS = "/accounts"
    VERIFY_TRANSACTION_CODE = "/accounts/verify-transaction-code"
    GET_ACCOUNT_BY_USER_ID = "/accounts/get-user-by-id"
    GET_ACCOUNT_BY_USER_ID_AND_ROLES = "/get-user-by-id-and-roles"
    CHECK_ASSOCIATION_ACCOUNT = "/accounts/association/check"
    GET_UPLINE_ACCOUNTS = "/accounts/upline-accounts"
    GET_DOWNLINE_BETTORS = "accounts/recursive/all-bettor-accounts"
    GET_ALL_RECURSIVE_BETTORS_ACCOUNTS = (
        "hierarchical/accounts/recursive/bettor-child-accounts"
    )
    GET_ALL_RECURSIVE_ACCOUNTS = "accounts/recursive/all-downline-accounts"
    GET_USER_ACTIVITY_LOG_DETAILS = "/user-activity-log/details"
    STORE_USER_ACTIVITY_LOG_DETAILS = "/user-activity-log/"
    UPDATE_USER_RATE = "/accounts/user-rate/{user_id}"
    GET_USER_ACTIVITY_LOG_USERS = "/user-activity-log/users"


# ⏱ Timeout constants
USER_ACCOUNTS_READ_TIMEOUT = 15.0  # seconds
USER_ACCOUNTS_CONNECT_TIMEOUT = 10.0  # seconds
DEFAULT_HTTPX_TIMEOUT = 5.0  # seconds
