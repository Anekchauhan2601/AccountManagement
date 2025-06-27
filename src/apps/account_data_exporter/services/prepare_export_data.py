from typing import Any

from fastapi import Header
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, load_only

from apps import AccountModel
from apps.accounts.constants import AccountsConstants
from apps.accounts.models import (
    ManagersDownlineOngoingBetsModel,
    OngoingBetsMarketsBalanceModel,
    TransactionModel,
)
from apps.accounts.types import SortByType, SortType, UserSearchKey
from apps.accounts.utils import calculate_profit_and_loss
from core.db import async_session
from core.exceptions import NotEnoughPermissions, UnauthorizedError
from core.external_service_client.userservice.client import UserServiceClient
from core.external_service_client.userservice.response import BaseUserResponse
from core.types import RoleType


def sort_key(item):
    """
    Sorts objects based on a value is none or not none.
    """
    return item is None, item


def apply_ordering(
    key: str, values: list[dict[str, float | None | Any]], sort_order: SortType
) -> list[dict[str, float | None | Any]]:
    """
    Sorts a list of AccountResponse objects based on a specified key and sort order.

    Args:
        key (str): The attribute of AccountResponse by which to sort.
                   Currently, only "user_rate" is supported.
        values (List[AccountResponse]): A list of AccountResponse objects to be sorted.
        sort_order (SortType): The order in which to sort the values.
                               Must be either SortType. ASCENDING or SortType.DESCENDING.

    Returns:
        List[AccountResponse]: The sorted list of AccountResponse objects.
    """

    reverse = False
    match sort_order:
        case SortType.ASC:
            reverse = False
        case SortType.DESC:
            reverse = True

    match key:
        case SortByType.ACCOUNT_ROLE:
            values.sort(key=lambda x: x.get("user").get("role"), reverse=reverse)
            return values
        case SortByType.USER_RATE:
            values.sort(key=lambda x: sort_key(x.get("user_rate")), reverse=reverse)
            return values
        case SortByType.CCY:
            values.sort(key=lambda x: sort_key(x.get("currency")), reverse=reverse)
            return values
        case SortByType.USER_NAME:
            values.sort(key=lambda x: x.get("user").get("username"), reverse=reverse)
            return values
        case SortByType.BASE_POINTS:
            values.sort(key=lambda x: sort_key(x.get("base_points")), reverse=reverse)
            return values
        case SortByType.EXPOSURE:
            values.sort(key=lambda x: sort_key(x.get("exposure")), reverse=reverse)
            return values
        case SortByType.COMMENTS:
            values.sort(key=lambda x: sort_key(x.get("comments")), reverse=reverse)
            return values
        case SortByType.OWN_BALANCE:
            values.sort(key=lambda x: sort_key(x.get("own_balance")), reverse=reverse)
            return values
        case SortByType.PNL:
            values.sort(
                key=lambda x: sort_key(x.get("profit_and_loss")), reverse=reverse
            )
            return values
        case SortByType.DOWNLINE_BALANCE:
            values.sort(
                key=lambda x: sort_key(x.get("downline_balance")), reverse=reverse
            )
            return values


async def get_child_accounts(
    user: BaseUserResponse,
    headers: Header,
    search: str | None,
    filter: UserSearchKey | None,
    sort_by: SortByType | None = None,
    sort_order: SortType | None = None,
    ccy: str | None = None,
    role: RoleType | None = None,
    user_rate: float | None = None,
    is_suspend: bool | None = None,
) -> list[dict[str, float | None | Any]]:
    """
    Get all child accounts.

    Args:
        user (BaseUserResponse): The user performing the export.
        headers (Header): The headers for the exported file.
        search (str | None): Optional search query for filtering child users.
        filter (UserSearchKey | None): Optional filter key for sorting child users.
        sort_by (SortByType | None, optional): Optional field to sort by. Defaults to None.
        sort_order (SortType | None, optional): Optional sort order. Defaults to None.
        ccy (str, optional): Filter by currency code.
        user_rate (float, optional): Filter by user rate.
        role (RoleType, optional): Filter by user role.
    Returns:
        A list User response.
    """

    async with async_session() as session:
        async with session.begin():
            authorization = headers.get("Authorization")
            if not authorization:
                raise UnauthorizedError
            headers = {"Authorization": authorization}

            match user.role:
                case RoleType.BETTOR:
                    raise NotEnoughPermissions
                case _:
                    auth_response = await UserServiceClient().get_child_accounts(
                        headers=headers,
                        search=search,
                        filter=filter,
                        ccy=ccy,
                        role=role,
                        is_suspend=is_suspend,
                    )

            users = auth_response.get("data")
            user_ids = [user.get("id") for user in users]

            user_id_index = {user_id: index for index, user_id in enumerate(user_ids)}

            accounts_query = (
                select(AccountModel)
                .options(
                    load_only(
                        AccountModel.user_id,
                        AccountModel.base_points,
                        AccountModel.own_balance,
                        AccountModel.downline_balance,
                        AccountModel.user_rate,
                        AccountModel.currency,
                    )
                )
                .where(AccountModel.user_id.in_(user_ids))
            )

            if user_rate:
                accounts_query = accounts_query.where(
                    AccountModel.user_rate == float(user_rate)
                )

            response = await session.scalars(accounts_query)
            response = response.all()

            user_map = {user["id"]: user for user in users}

            # Exposure calculation
            bettor_ids = []
            non_bettor_ids = []

            for user_id, user_info in user_map.items():
                if user_info["role"] == RoleType.BETTOR:
                    bettor_ids.append(user_id)
                else:
                    non_bettor_ids.append(user_id)

            user_exposure = {}
            if bettor_ids:
                bettors_exposure = await session.scalars(
                    select(OngoingBetsMarketsBalanceModel).where(
                        OngoingBetsMarketsBalanceModel.bettor_id.in_(bettor_ids),
                        OngoingBetsMarketsBalanceModel.deleted_at.is_(None),
                    )
                )
                if bettors_exposure:
                    bettors_exposure = bettors_exposure.all()

                    for data in bettors_exposure:
                        user_id = str(data.bettor_id)
                        if user_id not in user_exposure:
                            user_exposure.setdefault(user_id, 0)
                        user_exposure[user_id] += data.amount

            if non_bettor_ids:
                non_bettors_exposure = await session.scalars(
                    select(ManagersDownlineOngoingBetsModel).where(
                        ManagersDownlineOngoingBetsModel.manager_id.in_(non_bettor_ids),
                        ManagersDownlineOngoingBetsModel.deleted_at.is_(None),
                    )
                )
                if non_bettors_exposure:
                    non_bettors_exposure = non_bettors_exposure.all()

                    for data in non_bettors_exposure:
                        user_id = str(data.manager_id)
                        if user_id not in user_exposure:
                            user_exposure.setdefault(user_id, 0)
                        user_exposure[user_id] += data.amount

            indexed_items = []
            parent_accounts_query = select(AccountModel).where(
                AccountModel.user_id == user.id
            )

            parent_account = await session.scalar(parent_accounts_query)

            for account in response:
                user = {}
                user_id_str = str(account.user_id)
                if user_id_str in user_map:
                    account.user = user_map[user_id_str]

                exposure = float(
                    round(
                        (
                            user_exposure[user_id_str]
                            if user_id_str in user_exposure
                            else 0
                        ),
                        4,
                    )
                )
                base_points = float(account.base_points)

                if user_map[user_id_str].get("role") == RoleType.BETTOR:
                    own_balance = float(account.own_balance) - exposure
                    downline_balance = float(account.downline_balance)
                else:
                    own_balance = float(account.own_balance)
                    downline_balance = float(account.downline_balance) - exposure

                profit_and_loss = calculate_profit_and_loss(
                    base_point=base_points,
                    own_balance=own_balance,
                    downline_balance=downline_balance,
                    exposure=exposure,
                )

                user_rate = account.user_rate if account.user_rate is not None else 0

                own_pnl = float(profit_and_loss) * float(
                    user_rate - parent_account.user_rate
                )
                if profit_and_loss > 0:
                    own_pnl = -abs(own_pnl)
                else:
                    own_pnl = abs(own_pnl)

                user["user"] = account.user
                user["base_points"] = base_points
                user["own_balance"] = round(own_balance, 2)
                user["downline_balance"] = downline_balance
                user["exposure"] = exposure
                user["profit_and_loss"] = profit_and_loss
                user["user_rate"] = account.user_rate
                user["currency"] = account.currency
                user["own_pnl"] = round(own_pnl, 2)

                index_to_insert = user_id_index.get(str(user.get("user").get("id")))
                indexed_items.append((index_to_insert, user))

        indexed_items.sort(key=lambda x: x[0])
        items = [item[1] for item in indexed_items]
        sorted_response = items
        if sort_by:
            sorted_response = apply_ordering(sort_by, items, sort_order=sort_order)

        return sorted_response


async def get_related_accounts(
    user: BaseUserResponse,
    headers: Header,
    search: str | None,
    filter: UserSearchKey | None,
    sort_by: SortByType | None = None,
    sort_order: SortType | None = None,
    role: RoleType | None = None,
    user_rate: float | None = None,
) -> list[dict[str, float | None | Any]]:
    """
    Get all child accounts.

    Args:
        user (BaseUserResponse): The user performing the export.
        headers (Header): The headers for the exported file.
        search (str | None): Optional search query for filtering child users.
        filter (UserSearchKey | None): Optional filter key for sorting child users.
        sort_by (SortByType | None, optional): Optional field to sort by. Defaults to None.
        sort_order (SortType | None, optional): Optional sort order. Defaults to None.
        role (RoleType, optional): Filter by user role.
    Returns:
        A list User response.
    """

    async with async_session() as session:
        async with session.begin():
            authorization = headers.get("Authorization")
            if not authorization:
                raise UnauthorizedError
            headers = {"Authorization": authorization}

            match user.role:
                case RoleType.BETTOR:
                    raise NotEnoughPermissions
                case _:
                    auth_response = await UserServiceClient().get_related_accounts(
                        headers=headers, search=search, filter=filter, role=role
                    )

            users = auth_response.get("data")
            user_ids = [user.get("id") for user in users]

            user_id_index = {user_id: index for index, user_id in enumerate(user_ids)}

            accounts_query = (
                select(AccountModel)
                .options(
                    joinedload(AccountModel.latest_transaction).load_only(
                        TransactionModel.comments, TransactionModel.created_at
                    )
                )
                .options(
                    load_only(
                        AccountModel.base_points,
                        AccountModel.downline_balance,
                        AccountModel.profit_and_loss,
                        AccountModel.own_balance,
                        AccountModel.currency,
                        AccountModel.user_rate,
                    )
                )
                .where(AccountModel.user_id.in_(user_ids))
            )
            if user_rate:
                accounts_query = accounts_query.where(
                    AccountModel.user_rate == float(user_rate)
                )
            response = await session.scalars(accounts_query)
            response = response.all()

            user_map = {user["id"]: user for user in users}

            # Exposure calculation
            bettor_ids = []
            non_bettor_ids = []

            for user_id, user_info in user_map.items():
                if user_info["role"] == RoleType.BETTOR:
                    bettor_ids.append(user_id)
                elif user_info["role"] != RoleType.MANAGER:
                    non_bettor_ids.append(user_id)

            user_exposure = {}
            if bettor_ids:
                bettors_exposure = await session.execute(
                    select(
                        OngoingBetsMarketsBalanceModel.bettor_id,
                        func.coalesce(
                            func.sum(OngoingBetsMarketsBalanceModel.amount), 0
                        ).label("total_amount"),
                    )
                    .where(OngoingBetsMarketsBalanceModel.bettor_id.in_(bettor_ids))
                    .group_by(OngoingBetsMarketsBalanceModel.bettor_id)
                )

                # Extract results and populate the user_exposure dictionary
                for bettor_id, total_amount in bettors_exposure:
                    user_exposure[str(bettor_id)] = total_amount

            if non_bettor_ids:
                non_bettors_exposure = await session.execute(
                    select(
                        ManagersDownlineOngoingBetsModel.manager_id,
                        func.coalesce(
                            func.sum(ManagersDownlineOngoingBetsModel.amount), 0
                        ).label("total_amount"),
                    )
                    .where(
                        ManagersDownlineOngoingBetsModel.manager_id.in_(non_bettor_ids),
                        ManagersDownlineOngoingBetsModel.deleted_at.is_(None),
                    )
                    .group_by(ManagersDownlineOngoingBetsModel.manager_id)
                )

                # Extract results and populate the user_exposure dictionary
                for manager_id, total_amount in non_bettors_exposure:
                    user_exposure[str(manager_id)] = total_amount

            indexed_items = []
            for account in response:
                user = {}
                user_id_str = str(account.user_id)
                if user_id_str in user_map:
                    account.user = user_map[user_id_str]

                exposure = float(
                    round(
                        (
                            user_exposure[user_id_str]
                            if user_id_str in user_exposure
                            else 0
                        ),
                        AccountsConstants.ROUND_UP,
                    )
                )
                base_points = float(account.base_points)

                if user_map[user_id_str].get("role") == RoleType.BETTOR:
                    own_balance = float(account.own_balance) - exposure
                    downline_balance = float(account.downline_balance)
                else:
                    own_balance = float(account.own_balance)
                    downline_balance = float(account.downline_balance) - exposure

                profit_and_loss = calculate_profit_and_loss(
                    base_point=base_points,
                    own_balance=own_balance,
                    downline_balance=downline_balance,
                    exposure=exposure,
                )

                user["user"] = account.user
                user["base_points"] = (
                    round(base_points, AccountsConstants.ROUND_UP)
                    if account.user.get("role") != RoleType.MANAGER
                    else None
                )
                user["own_balance"] = (
                    round(own_balance, AccountsConstants.ROUND_UP)
                    if account.user.get("role") != RoleType.MANAGER
                    else None
                )
                user["downline_balance"] = (
                    round(downline_balance, AccountsConstants.ROUND_UP)
                    if account.user.get("role") != RoleType.MANAGER
                    else None
                )
                user["exposure"] = (
                    exposure if account.user.get("role") != RoleType.MANAGER else None
                )
                user["profit_and_loss"] = (
                    round(profit_and_loss, AccountsConstants.ROUND_UP)
                    if account.user.get("role") != RoleType.MANAGER
                    else None
                )
                user["user_rate"] = (
                    account.user_rate
                    if account.user.get("role") != RoleType.MANAGER
                    else None
                )
                user["currency"] = (
                    account.currency
                    if account.user.get("role") != RoleType.MANAGER
                    else None
                )

                user["comments"] = (
                    account.latest_transaction.comments
                    if account.latest_transaction
                    else None
                )

                index_to_insert = user_id_index.get(str(user.get("user").get("id")))
                indexed_items.append((index_to_insert, user))

        indexed_items.sort(key=lambda x: x[0])
        items = [item[1] for item in indexed_items]
        sorted_response = items
        if sort_by:
            sorted_response = apply_ordering(sort_by, items, sort_order=sort_order)

        return sorted_response
