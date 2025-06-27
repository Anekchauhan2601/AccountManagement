from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from apps.accounts.constants import AccountsConstants, DateFormate
from apps.accounts.types import DecimalPlaces
from core.exceptions import UnprocessableEntityError
from core.types import RoleType


def get_downline_roles(current_user_role: RoleType):
    roles_list = list(RoleType)
    role_index = roles_list.index(current_user_role)
    return roles_list[role_index + 1 :]


def calculate_profit_and_loss(
    base_point: float, own_balance: float, downline_balance: float, exposure: float
) -> float:
    """
    calculate profit and loss using below equation.
    :param base_point: Credit Points that are allocated to that user.
    :param own_balance: Credit Points that are held by the user as their own balance
    :param downline_balance: Credit Points that are distributed to the down lines from that user account.
    :param exposure:  Aggregated expected loss based on the matched bets placed by the down lines.
    :return: calculated profit and loss.
    """
    profit_and_loss = (-1) * (base_point - own_balance - downline_balance - exposure)
    if abs(profit_and_loss) == 0:
        return abs(profit_and_loss)
    return round(profit_and_loss, AccountsConstants.ROUND_UP)


def check_decimal_places(value: float) -> None:
    decimal_str = str(Decimal(str(value)))
    if "." in decimal_str:
        length = len(decimal_str.split(".")[1])
        if length > DecimalPlaces.NO_OF_DECIMAL:
            raise UnprocessableEntityError(
                f"Ensure that there are no more than {DecimalPlaces.NO_OF_DECIMAL} decimal places"
            )


def change_datetime_formate() -> str:
    """
    convert datetime this "2024-06-09T10:13:20.918476" formate to "09 Jun 2024" formate.
    :return: converted datetime object
    """
    current_date_time = datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
    formatted_date = current_date_time.strftime(DateFormate.DBY_FORMATE)
    return formatted_date
