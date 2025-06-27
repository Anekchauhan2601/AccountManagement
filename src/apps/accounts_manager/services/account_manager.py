import json
import math
from collections import defaultdict
from decimal import Decimal
from typing import Annotated, List
from uuid import UUID

import orjson
from fastapi import Depends, Header, Request
from fastapi_pagination import Page, Params
from fastapi_pagination import paginate as simple_paginate
from sqlalchemy import any_, bindparam, func, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as sa_UUID
from sqlalchemy.dialects.postgresql import VARCHAR
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, load_only

from apps import AccountModel
from apps.accounts.constants import AccountsConstants, AccountsDecimalConstants
from apps.accounts.exceptions import (
    ExcessPermissionAssigned,
    InvalidUserRate,
    UserAlreadyExists,
    UserNotFound,
)
from apps.accounts.models import (
    ManagersDownlineOngoingBetsModel,
    OngoingBetsMarketsBalanceModel,
    TransactionModel,
)
from apps.accounts.models.bets import LiveAccountBookModel
from apps.accounts.schemas.response import (
    AccountAllDownlineUserResponse,
    AccountResponse,
    AccountUserRateResponse,
    DownlineAccountResponse,
    PaginatedAccountResponse,
    PaginatedDownlineAccountResponse,
    RelatedAccountResponse,
    TotalCalculation,
    TotalClientBookResponse,
    TotalOwnBookResponse,
    UserClientBookResponse,
    UsersAccountResponse,
)
from apps.accounts.types import (
    AccountAllDownlineUserSortByType,
    AccountUsersSearchKey,
    BetMarketSource,
    BetStatusType,
    ColumnLevelFilter,
    SortByType,
    SortType,
    UserSearchKey,
)
from apps.accounts.utils import calculate_profit_and_loss, get_downline_roles
from apps.constants import (
    DOWNLINE_ACCOUNTS_KEY_PATTERN,
    HIERARCHICAL_IMMEDIATE_ACCOUNTS_PATTERN,
    MY_ACCOUNTS_KEY_PATTERN,
    MarketSourceTypes,
    RedisConfig,
    RedisKeyConfig,
)
from core.db import async_session, db_session, redis
from core.exceptions import NotFoundError, UnauthorizedError
from core.external_service_client.bettingservice.client import BettingServiceClient
from core.external_service_client.fancymakerdata.client import FancyDataClient
from core.external_service_client.userservice.client import UserServiceClient
from core.external_service_client.userservice.response import BaseUserResponse
from core.types import RoleType
from core.utils.schemas.response import CreatedResponse, SuccessResponse


class AccountManagerService:
    """
    Service with methods to manage user accounts for banking.
    """

    def __init__(self, db: Annotated[AsyncSession, Depends(db_session)]) -> None:
        """
        Call method to inject db_session as a dependency.
        This method also calls a database connection which is injected here.

        :param db: an asynchronous database connection
        """
        self.session = db

    @staticmethod
    async def create_account(
        user_id: UUID,
        role: RoleType,
        currency: str | None,
        user_rate: float | None,
        loss_limit: float | None,
        user_: BaseUserResponse,
    ) -> CreatedResponse:
        """
        Create a new account for the specified user.

        Args:
            user_id (UUID): The ID of the user for whom the account will be created.
            currency (str): The currency code for the account.
            user_rate (float): The user's exchange rate for the specified currency.

        Returns:
            CreatedResponse: A success response indicating that the account was created successfully.
        """
        async with async_session() as session:
            async with session.begin():
                user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == user_id)
                )
                if user:
                    raise UserAlreadyExists
                if role in [
                    RoleType.COMPANY_OWNER,
                    RoleType.MANAGER,
                    RoleType.EMPLOYEE,
                ]:
                    user_rate = AccountsDecimalConstants.USER_RATE.value

                if role == RoleType.GROUP_OWNER:
                    user_rate = (
                        user_rate
                        if user_rate
                        else AccountsDecimalConstants.USER_RATE.value
                    )
                if role == RoleType.OPERATOR:
                    parent_user = await session.scalar(
                        select(AccountModel)
                        .options(load_only(AccountModel.user_rate))
                        .where(AccountModel.user_id == user_.id)
                    )
                    user_rate = parent_user.user_rate
                if role == RoleType.MANAGER:
                    account = AccountModel.create(
                        user_id=user_id,
                        currency=currency,
                        user_rate=user_rate,
                        base_points=float(10000000000),
                        own_balance=float(10000000000),
                    )
                else:
                    loss_limit = loss_limit if RoleType.BETTOR else None

                    account = AccountModel.create(
                        user_id=user_id,
                        currency=currency,
                        user_rate=(
                            round(user_rate, AccountsConstants.ROUND_UP)
                            if user_rate is not None
                            else user_rate
                        ),
                        commission=(
                            AccountsConstants.COMMISSION if RoleType.BETTOR else None
                        ),
                        loss_limit=loss_limit,
                    )
                    if role == RoleType.BETTOR:
                        await redis.set(name=f"Balance-{user_id}", value=str(0))
                session.add(account)

        keys = await redis.keys(HIERARCHICAL_IMMEDIATE_ACCOUNTS_PATTERN)
        downline_keys = await redis.keys(DOWNLINE_ACCOUNTS_KEY_PATTERN)
        my_accounts_keys = await redis.keys(
            MY_ACCOUNTS_KEY_PATTERN.format(user_id=user_.id)
        )
        if keys:
            await redis.delete(*keys)

        if downline_keys:
            await redis.delete(*downline_keys)

        if my_accounts_keys:
            await redis.delete(*my_accounts_keys)

        return CreatedResponse()

    @staticmethod
    async def delete_account(account_id: UUID) -> SuccessResponse:
        """
        Delete an account.

        Args:
            account_id (UUID): The ID of the account to be deleted.

        Returns:
            SuccessResponse: A response indicating the success of the operation.
        """
        async with async_session() as session:
            async with session.begin():
                user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == account_id)
                )
                if not user:
                    raise UserNotFound

                await session.delete(user)
                token = await redis.get(f"user:{account_id}")
                await redis.delete(f"user:{token}")
                await redis.delete(f"user:{account_id}")
                return SuccessResponse()

    @staticmethod
    async def update_account(
        account_id: UUID, headers: Header, **kwargs
    ) -> SuccessResponse:
        """
        Update an existing account with the specified account ID.

        Parameters:
            - account_id (UUID): The unique identifier of the account to be updated.
            - **kwargs: Additional keyword arguments representing the fields to be updated in the account.

        Returns:
            - SuccessResponse: An object indicating the success of the update operation.
        """
        async with async_session() as session:
            async with session.begin():
                authorization = headers.get("Authorization")
                if not authorization:
                    raise UnauthorizedError
                headers = {"Authorization": authorization}
                user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == account_id)
                )
                if not user:
                    raise UserNotFound

                user.user_rate = round(
                    kwargs.get("user_rate"), AccountsConstants.ROUND_UP
                )
                user.currency = kwargs.get("currency")

                if kwargs.get("user_rate"):
                    await UserServiceClient().update_user_rate(
                        headers=headers,
                        user_id=account_id,
                        user_rate=kwargs.get("user_rate"),
                    )

                return SuccessResponse()

    @staticmethod
    async def find_child_accounts(
        account_id: UUID,
        headers: Header,
        params: Params,
        search: str | None,
        filter: UserSearchKey | None,
        sort_by: SortByType | None = None,
        sort_order: SortType | None = None,
        ccy: str | None = None,
        role: RoleType | None = None,
        user_rate: float | None = None,
        is_suspend: bool | None = False,
    ) -> PaginatedAccountResponse:
        """
        Retrieve account details based on the provided account ID and optional search and filter criteria.

        Args:
            account_id (UUID): The unique identifier of the account to retrieve details for.
            headers (Header): HTTP headers containing additional request information.
            params (Params): Additional query parameters for customizing the request.
            search (str, optional): A string used for searching specific account details (default: None).
            filter (UserSearchKey, optional): A filter to apply to the account details (default: None).
            sort_by (SortByType): Optional field to sort by. Defaults to None.
            sort_order (SortType): Optional sort order. Defaults to None.
            ccy (str, optional): Filter by currency code.
            user_rate (float, optional): Filter by user rate.
            role (RoleType, optional): Filter by user role.

        Returns:
            Page[AccountResponse]: A paginated response containing the account details matching the criteria.
                                   If no matching accounts are found, an empty page is returned.
        """
        async with async_session() as session:
            authorization = headers.get("Authorization")
            if not authorization:
                raise UnauthorizedError
            headers = {"Authorization": authorization}

            if sort_by:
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
            else:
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

            user_ids_arr = bindparam("user_ids", value=user_ids, type_=ARRAY(sa_UUID))
            accounts_query = (
                select(AccountModel)
                .options(
                    joinedload(AccountModel.latest_transaction).load_only(
                        TransactionModel.comments,
                        TransactionModel.created_at,
                        TransactionModel.id,
                    )
                )
                .options(
                    load_only(
                        AccountModel.user_id,
                        AccountModel.own_balance,
                        AccountModel.base_points,
                        AccountModel.downline_balance,
                        AccountModel.user_rate,
                        AccountModel.currency,
                        AccountModel.last_settlement_date,
                        AccountModel.profit_and_loss,
                        AccountModel.updated_at,
                    )
                )
                .where(AccountModel.user_id == any_(user_ids_arr))
            )
            if user_rate:
                accounts_query = accounts_query.where(
                    AccountModel.user_rate == float(user_rate)
                )

            response = await session.scalars(accounts_query)
            response = response.all()

            parent_accounts_query = select(AccountModel).where(
                AccountModel.user_id == account_id
            )

            parent_account = await session.scalar(parent_accounts_query)

            indexed_items = []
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

            total_base_points = 0
            total_own_balance = 0
            total_pnl = 0
            total_exposure = 0
            total_downline_balance = 0
            total_own_pnl = 0

            for account in response:
                user_id_str = str(account.user_id)
                if user_id_str in user_map:
                    account.user = user_map[user_id_str]

                user = account.user
                exposure = round(
                    user_exposure[user_id_str] if user_id_str in user_exposure else 0, 4
                )
                base_points = account.base_points

                if user_map[user_id_str].get("role") == RoleType.BETTOR:
                    own_balance = account.own_balance - exposure
                    downline_balance = account.downline_balance
                else:
                    own_balance = account.own_balance
                    downline_balance = account.downline_balance - exposure

                total_base_points += base_points or 0
                total_own_balance += own_balance or 0
                total_exposure += exposure or 0
                total_downline_balance += downline_balance or 0

                profit_and_loss = calculate_profit_and_loss(
                    base_point=base_points,
                    own_balance=own_balance,
                    downline_balance=downline_balance,
                    exposure=exposure,
                )

                total_pnl += profit_and_loss or 0
                user_rate = account.user_rate if account.user_rate is not None else 0
                total_own_pnl += (
                    profit_and_loss * (user_rate - parent_account.user_rate)
                ) or 0

                own_pnl = profit_and_loss * (user_rate - parent_account.user_rate)
                if profit_and_loss > 0:
                    own_pnl = -abs(own_pnl)
                else:
                    own_pnl = abs(own_pnl)

                # if total_pnl > 0:
                #     total_own_pnl = -abs(total_own_pnl)
                # else:
                #     total_own_pnl = abs(total_own_pnl)

                response_ = AccountResponse(
                    user=user,
                    base_points=base_points,
                    own_balance=own_balance,
                    downline_balance=downline_balance,
                    profit_and_loss=profit_and_loss,
                    exposure=exposure,
                    comments=(
                        account.latest_transaction.comments
                        if account.latest_transaction
                        else None
                    ),
                    updated_at=(
                        account.latest_transaction.created_at
                        if account.latest_transaction
                        else None
                    ),
                    currency=account.currency,
                    user_rate=account.user_rate,
                    last_settlement_date=account.last_settlement_date,
                    transaction_id=(
                        account.latest_transaction.id
                        if account.latest_transaction
                        else None
                    ),
                    own_profit_and_loss=round(own_pnl, 2),
                )

                index_to_insert = user_id_index.get(str(response_.user.id))
                indexed_items.append((index_to_insert, response_))

            indexed_items.sort(key=lambda x: x[0])
            items = [item[1] for item in indexed_items]

            if sort_by:
                sorted_response = await AccountManagerService(session).apply_ordering(
                    sort_by, items, sort_order=sort_order
                )
                total_count = len(sorted_response)
            else:
                sorted_response = items
                total_count = len(response)

            to_ = params.page * params.size
            from_ = (params.page * params.size) - params.size
            total_pages = int(math.ceil(total_count / params.size))

            return PaginatedAccountResponse(
                items=sorted_response[from_:to_],
                total=total_count,
                page=params.page,
                size=params.size,
                pages=total_pages,
                total_calculations=TotalCalculation(
                    total_base_points=total_base_points,
                    total_own_balance=total_own_balance,
                    total_pnl=total_pnl,
                    total_exposure=total_exposure,
                    total_downline_balance=total_downline_balance,
                    total_own_pnl=(
                        -abs(total_own_pnl) if total_pnl > 0 else abs(total_own_pnl)
                    ),
                ),
            )

    @staticmethod
    async def find_child_accounts_with_filter(
        account_id: UUID,
        headers: Header,
        filter: ColumnLevelFilter | None,
        is_suspend: bool | None = False,
    ) -> dict:
        """
        Retrieve account details based on the provided account ID and optional search and filter criteria.

        Args:
            account_id (UUID): The unique identifier of the account to retrieve details for.
            headers (Header): HTTP headers containing additional request information.
            filter (ColumnLevelFilter): A filter to apply to the account details (default: None).

        Returns:
            Page[AccountResponse]: A paginated response containing the account details matching the criteria.
                                   If no matching accounts are found, an empty page is returned.
        """
        async with async_session() as session:
            authorization = headers.get("Authorization")
            if not authorization:
                raise UnauthorizedError
            headers = {"Authorization": authorization}

            auth_response = await UserServiceClient().get_child_accounts(
                headers=headers, filter=filter, is_suspend=is_suspend
            )

            auth_response = auth_response.get("data")
            user_ids = [user.get("id") for user in auth_response]

            user_ids_arr = bindparam("user_ids", value=user_ids, type_=ARRAY(sa_UUID))

            accounts_query = (
                select(AccountModel)
                .options(
                    joinedload(AccountModel.latest_transaction).load_only(
                        TransactionModel.comments, TransactionModel.created_at
                    )
                )
                .options(
                    load_only(
                        AccountModel.user_id,
                        AccountModel.user_rate,
                        AccountModel.currency,
                    )
                )
                .where(AccountModel.user_id == any_(user_ids_arr))
            )
            response = await session.scalars(accounts_query)
            response = response.all()

            response_data = {}
            match filter:
                case ColumnLevelFilter.USER_RATE:
                    user_rates = list(set(account.user_rate for account in response))
                    response_data["user_rate"] = user_rates if user_rates else []

                case filter.CCY:
                    currencies = list(set(account.currency for account in response))
                    response_data["ccy"] = list(set(currencies if currencies else []))

                case filter.ROLE:
                    roles = list(set(account.get("role") for account in auth_response))
                    response_data["role"] = roles if roles else []
            return response_data

    async def get_related_accounts(
        self,
        headers: Header,
        user: BaseUserResponse,
        params: Params,
        search: str | None,
        filter: AccountUsersSearchKey | None,
        sort_by: SortByType | None = None,
        sort_order: SortType | None = None,
        role: RoleType | None = None,
    ) -> PaginatedAccountResponse:
        """

        :param headers: Headers
        :param params: Params
        :param search: Search
        :param filter: Filter
        :param sort_by: Sort By
        :param sort_order: Sort Order
        :param role: Role
        :return: Paginated Account Response
        """
        async with async_session() as session:
            authorization = headers.get("Authorization")
            if not authorization:
                raise UnauthorizedError
            headers = {"Authorization": authorization}

            value = await redis.get(f"my-accounts:{user.id}:{search}:{filter}:{role}")
            if value:
                users = json.loads(value)
            else:
                auth_response = await UserServiceClient().get_related_accounts(
                    headers=headers, search=search, filter=filter, role=role
                )
                users = auth_response.get("data")

                await redis.set(
                    f"my-accounts:{user.id}:{search}:{filter}:{role}",
                    json.dumps(users),
                    ex=3600,
                )

            user_ids = [user.get("id") for user in users]
            user_ids_arr = bindparam("user_ids", value=user_ids, type_=ARRAY(sa_UUID))

            user_id_index = {user_id: index for index, user_id in enumerate(user_ids)}

            accounts_query = (
                select(AccountModel)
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
                .where(AccountModel.user_id == any_(user_ids_arr))
            )

            results = await session.scalars(accounts_query)
            response = results.all()

            indexed_items = []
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
                    .where(
                        OngoingBetsMarketsBalanceModel.bettor_id.in_(bettor_ids),
                        OngoingBetsMarketsBalanceModel.deleted_at.is_(None),
                    )
                    .group_by(OngoingBetsMarketsBalanceModel.bettor_id)
                )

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

                for manager_id, total_amount in non_bettors_exposure:
                    user_exposure[str(manager_id)] = total_amount

            total_base_points = 0
            total_own_balance = 0
            total_pnl = 0
            total_exposure = 0
            total_downline_balance = 0
            total_own_pnl = 0

            for account in response:
                user_id_str = str(account.user_id)
                if user_id_str in user_map:
                    account.user = user_map[user_id_str]

                user = account.user
                exposure = round(
                    user_exposure[user_id_str] if user_id_str in user_exposure else 0,
                    AccountsConstants.ROUND_UP,
                )
                base_points = account.base_points

                if user_map[user_id_str].get("role") == RoleType.BETTOR:
                    own_balance = account.own_balance - exposure
                    downline_balance = account.downline_balance
                else:
                    own_balance = account.own_balance
                    downline_balance = account.downline_balance - exposure

                if user.get("role") != RoleType.MANAGER:
                    total_base_points += base_points or 0
                    total_own_balance += own_balance or 0
                    total_exposure += exposure or 0
                    total_downline_balance += downline_balance or 0

                profit_and_loss = (
                    calculate_profit_and_loss(
                        base_points, own_balance, downline_balance, Decimal(exposure)
                    )
                    if user.get("role") != RoleType.MANAGER
                    else 0
                )
                total_pnl += profit_and_loss or 0

                response_ = RelatedAccountResponse(
                    user=user,
                    base_points=(
                        round(base_points, AccountsConstants.ROUND_UP)
                        if user.get("role") != RoleType.MANAGER
                        else None
                    ),
                    own_balance=(
                        round(own_balance, AccountsConstants.ROUND_UP)
                        if user.get("role") != RoleType.MANAGER
                        else None
                    ),
                    downline_balance=(
                        round(downline_balance, AccountsConstants.ROUND_UP)
                        if user.get("role") != RoleType.MANAGER
                        else None
                    ),
                    profit_and_loss=(profit_and_loss),
                    exposure=exposure if user.get("role") != RoleType.MANAGER else None,
                    currency=(
                        account.currency
                        if user.get("role") != RoleType.MANAGER
                        else None
                    ),
                    user_rate=(account.user_rate),
                )

                index_to_insert = user_id_index.get(str(response_.user.id))
                indexed_items.append((index_to_insert, response_))

            indexed_items.sort(key=lambda x: x[0])
            items = [item[1] for item in indexed_items]

            if sort_by:
                sorted_response = await AccountManagerService(
                    self.session
                ).apply_ordering(sort_by, items, sort_order=sort_order)
                total_count = len(sorted_response)
            else:
                sorted_response = items
                total_count = len(response)

            to_ = params.page * params.size
            from_ = (params.page * params.size) - params.size
            total_pages = int(math.ceil(total_count / params.size))

            return PaginatedAccountResponse(
                items=sorted_response[from_:to_],
                total=total_count,
                page=params.page,
                size=params.size,
                pages=total_pages,
                total_calculations=TotalCalculation(
                    total_base_points=total_base_points,
                    total_own_balance=total_own_balance,
                    total_pnl=total_pnl,
                    total_exposure=total_exposure,
                    total_downline_balance=total_downline_balance,
                    total_own_pnl=total_own_pnl,
                ),
            )

    async def get_downline_related_accounts(
        self,
        current_user_id: UUID,
        params: Params,
        request: Request,
        search: str | None,
        filter: AccountUsersSearchKey | None,
        sort_by: SortByType | None = None,
        sort_order: SortType | None = None,
        role: RoleType | None = None,
    ) -> PaginatedDownlineAccountResponse:

        request_headers = request.headers
        authorization = request_headers.get("Authorization")
        if not authorization:
            raise UnauthorizedError
        headers = {"Authorization": authorization}

        async with async_session() as session:
            if sort_by:
                auth_response = await UserServiceClient().get_downline_accounts(
                    current_user_id=current_user_id,
                    search=search,
                    filter=filter,
                    headers=headers,
                    role=role,
                )
                auth_response = auth_response.get("data")
                users = auth_response.get("items")
                user_ids = [user.get("id") for user in users]
            else:
                auth_response = await UserServiceClient().get_downline_accounts(
                    current_user_id=current_user_id,
                    page=params.page,
                    size=params.size,
                    headers=headers,
                    search=search,
                    filter=filter,
                    role=role,
                )

                auth_response = auth_response.get("data")
                users = auth_response.get("items")
                user_ids = [user.get("id") for user in users]

            user_id_index = {user_id: index for index, user_id in enumerate(user_ids)}

            user_ids_arr = bindparam("user_ids", value=user_ids, type_=ARRAY(sa_UUID))

            accounts_query = (
                select(AccountModel)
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
                .where(AccountModel.user_id == any_(user_ids_arr))
            )
            response = await session.scalars(accounts_query)
            response = response.all()

            indexed_items = []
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
                    .where(
                        OngoingBetsMarketsBalanceModel.bettor_id.in_(bettor_ids),
                        OngoingBetsMarketsBalanceModel.deleted_at.is_(None),
                    )
                    .group_by(OngoingBetsMarketsBalanceModel.bettor_id)
                )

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

                for manager_id, total_amount in non_bettors_exposure:
                    user_exposure[str(manager_id)] = total_amount

            total_base_points = 0
            total_own_balance = 0
            total_pnl = 0
            total_exposure = 0
            total_downline_balance = 0
            total_own_pnl = 0

            for account in response:
                user_id_str = str(account.user_id)
                if user_id_str in user_map:
                    account.user = user_map[user_id_str]

                user = account.user
                exposure = round(
                    user_exposure[user_id_str] if user_id_str in user_exposure else 0,
                    AccountsConstants.ROUND_UP,
                )
                base_points = account.base_points

                if user_map[user_id_str].get("role") == RoleType.BETTOR:
                    own_balance = account.own_balance - exposure
                    downline_balance = account.downline_balance
                else:
                    own_balance = account.own_balance
                    downline_balance = account.downline_balance - exposure

                if user.get("role") != RoleType.MANAGER:
                    total_base_points += base_points or 0
                    total_own_balance += own_balance or 0
                    total_exposure += exposure or 0
                    total_downline_balance += downline_balance or 0

                profit_and_loss = (
                    calculate_profit_and_loss(
                        base_points, own_balance, downline_balance, Decimal(exposure)
                    )
                    if user.get("role") != RoleType.MANAGER
                    else 0
                )
                total_pnl += profit_and_loss or 0

                response_ = DownlineAccountResponse(
                    user=user,
                    base_points=(
                        round(base_points, AccountsConstants.ROUND_UP)
                        if user.get("role") != RoleType.MANAGER
                        else None
                    ),
                    own_balance=(
                        round(own_balance, AccountsConstants.ROUND_UP)
                        if user.get("role") != RoleType.MANAGER
                        else None
                    ),
                    downline_balance=(
                        round(downline_balance, AccountsConstants.ROUND_UP)
                        if user.get("role") != RoleType.MANAGER
                        else None
                    ),
                    profit_and_loss=profit_and_loss,
                    exposure=exposure if user.get("role") != RoleType.MANAGER else None,
                    currency=(
                        account.currency
                        if user.get("role") != RoleType.MANAGER
                        else None
                    ),
                    user_rate=(
                        account.user_rate
                        if user.get("role") != RoleType.MANAGER
                        else None
                    ),
                )

                index_to_insert = user_id_index.get(str(response_.user.id))
                indexed_items.append((index_to_insert, response_))

            indexed_items.sort(key=lambda x: x[0])
            items = [item[1] for item in indexed_items]

            if sort_by:
                sorted_response = await AccountManagerService(
                    self.session
                ).apply_ordering(sort_by, items, sort_order=sort_order)

                total_count = len(sorted_response)
                total_pages = int(math.ceil((total_count / params.size)))

                to_ = params.page * params.size
                from_ = (params.page * params.size) - params.size

                if len(items):
                    # Extract all user IDs from the sorted response
                    sorted_user_ids = [
                        item.user.id for item in sorted_response[from_:to_]
                    ]
                    if len(sorted_user_ids):
                        has_child_response_sorted = (
                            await UserServiceClient().check_has_child_downline_accounts(
                                user_ids=sorted_user_ids, headers=headers
                            )
                        )
                    else:
                        has_child_response_sorted = []

                    # Create a dictionary for quick lookup of has_child by user_id
                    has_child_map_sorted = {
                        resp["user_id"]: resp["has_child"]
                        for resp in has_child_response_sorted
                    }
                    # Update items with has_child information
                    for item in sorted_response[from_:to_]:
                        item.user.has_child = has_child_map_sorted.get(
                            str(item.user.id), False
                        )

                return PaginatedDownlineAccountResponse(
                    items=sorted_response[from_:to_],
                    total=total_count,
                    page=params.page,
                    size=params.size,
                    pages=total_pages,
                    total_calculations=TotalCalculation(
                        total_base_points=total_base_points,
                        total_own_balance=total_own_balance,
                        total_pnl=total_pnl,
                        total_exposure=total_exposure,
                        total_downline_balance=total_downline_balance,
                        total_own_pnl=total_own_pnl,
                    ),
                )

            if len(items):
                # Extract all user IDs from the response items
                all_user_ids = [item.user.id for item in items]
                if len(all_user_ids):
                    has_child_response = (
                        await UserServiceClient().check_has_child_downline_accounts(
                            user_ids=all_user_ids, headers=headers
                        )
                    )
                else:
                    has_child_response = []
                # Create a dictionary for quick lookup of has_child by user_id
                has_child_map = {
                    resp["user_id"]: resp["has_child"] for resp in has_child_response
                }
                # Update items with has_child information
                for item in items:
                    item.user.has_child = has_child_map.get(str(item.user.id), False)
            return PaginatedDownlineAccountResponse(
                items=items,
                total=auth_response.get("total"),
                page=auth_response.get("page"),
                size=auth_response.get("size"),
                pages=auth_response.get("pages"),
                total_calculations=TotalCalculation(
                    total_base_points=total_base_points,
                    total_own_balance=total_own_balance,
                    total_pnl=total_pnl,
                    total_exposure=total_exposure,
                    total_downline_balance=total_downline_balance,
                    total_own_pnl=total_own_pnl,
                ),
            )

    @staticmethod
    def sort_key(item):
        """
        Sorts objects based on a value is none or not none.
        """
        return item is None, item

    @staticmethod
    async def apply_ordering(
        key: str, values: List[AccountResponse], sort_order: SortType
    ) -> List[AccountResponse]:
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

        async with async_session() as session:
            match key:
                case SortByType.ACCOUNT_ROLE:
                    values.sort(key=lambda x: x.user.role, reverse=reverse)
                    return values
                case SortByType.USER_RATE:
                    values.sort(
                        key=lambda x: AccountManagerService(session).sort_key(
                            x.user_rate
                        ),
                        reverse=reverse,
                    )
                    return values
                case SortByType.CCY:
                    values.sort(
                        key=lambda x: AccountManagerService(session).sort_key(
                            x.currency
                        ),
                        reverse=reverse,
                    )
                    return values
                case SortByType.USER_NAME:
                    values.sort(
                        key=lambda account_resp: account_resp.user.username.lower(),
                        reverse=reverse,
                    )
                    return values
                case SortByType.BASE_POINTS:
                    values.sort(
                        key=lambda x: AccountManagerService(session).sort_key(
                            x.base_points
                        ),
                        reverse=reverse,
                    )
                    return values
                case SortByType.EXPOSURE:
                    values.sort(
                        key=lambda x: AccountManagerService(session).sort_key(
                            x.exposure
                        ),
                        reverse=reverse,
                    )
                    return values
                case SortByType.COMMENTS:
                    values.sort(
                        key=lambda x: AccountManagerService(session).sort_key(
                            x.comments
                        ),
                        reverse=reverse,
                    )
                    return values
                case SortByType.OWN_BALANCE:
                    values.sort(
                        key=lambda x: AccountManagerService(session).sort_key(
                            x.own_balance
                        ),
                        reverse=reverse,
                    )
                    return values
                case SortByType.PNL:
                    values.sort(
                        key=lambda x: AccountManagerService(session).sort_key(
                            x.profit_and_loss
                        ),
                        reverse=reverse,
                    )
                    return values
                case SortByType.DOWNLINE_BALANCE:
                    values.sort(
                        key=lambda x: AccountManagerService(session).sort_key(
                            x.downline_balance
                        ),
                        reverse=reverse,
                    )
                    return values
                case SortByType.OWN_PNL:
                    values.sort(
                        key=lambda x: AccountManagerService(session).sort_key(
                            x.own_profit_and_loss
                        ),
                        reverse=reverse,
                    )
                    return values

    @staticmethod
    async def apply_ordering_on_all_account(
        key: str, values: List[AccountAllDownlineUserResponse], sort_order: SortType
    ) -> List[AccountAllDownlineUserResponse]:
        """
        Apply sorting on a list of AccountAllDownlineUserResponse objects based on the specified key and order.

        Args:
            key (str): The field by which the list of downline accounts should be sorted.
                       It must match one of the attributes defined in `AccountAllDownlineUserSortByType`.
            values (List[AccountAllDownlineUserResponse]): The list of downline user account objects to be sorted.
            sort_order (SortType): The order in which the sorting should be applied (ASC for ascending, DESC for
                                   descending).

        Returns:
            List[AccountAllDownlineUserResponse]: The sorted list of downline user accounts based on the specified
                                                  field and order.

        """
        reverse = False
        match sort_order:
            case SortType.ASC:
                reverse = False
            case SortType.DESC:
                reverse = True

        async with async_session() as new_session:
            match key:
                case AccountAllDownlineUserSortByType.USERNAME:
                    values.sort(key=lambda x: x.user.username, reverse=reverse)
                    return values
                case AccountAllDownlineUserSortByType.ROLE:
                    values.sort(key=lambda x: x.user.role, reverse=reverse)
                    return values
                case AccountAllDownlineUserSortByType.PARENT_USERNAME:
                    values.sort(key=lambda x: x.user.parent_username, reverse=reverse)
                    return values
                case AccountAllDownlineUserSortByType.IS_SUSPEND:
                    values.sort(key=lambda x: x.user.is_suspend, reverse=reverse)
                    return values
                case AccountAllDownlineUserSortByType.USER_RATE:
                    values.sort(
                        key=lambda x: AccountManagerService(new_session).sort_key(
                            x.user_rate
                        ),
                        reverse=reverse,
                    )
                    return values
                case AccountAllDownlineUserSortByType.CURRENCY:
                    values.sort(
                        key=lambda x: AccountManagerService(new_session).sort_key(
                            x.currency
                        ),
                        reverse=reverse,
                    )
                    return values

                case AccountAllDownlineUserSortByType.BASE_POINTS:
                    values.sort(
                        key=lambda x: AccountManagerService(new_session).sort_key(
                            x.base_points
                        ),
                        reverse=reverse,
                    )
                    return values
                case AccountAllDownlineUserSortByType.OWN_BALANCE:
                    values.sort(
                        key=lambda x: AccountManagerService(new_session).sort_key(
                            x.own_balance
                        ),
                        reverse=reverse,
                    )
                    return values
                case AccountAllDownlineUserSortByType.EXPOSURE:
                    values.sort(
                        key=lambda x: AccountManagerService(new_session).sort_key(
                            x.exposure
                        ),
                        reverse=reverse,
                    )
                    return values

                case AccountAllDownlineUserSortByType.PROFIT_AND_LOSS:
                    values.sort(
                        key=lambda x: AccountManagerService(new_session).sort_key(
                            x.profit_and_loss
                        ),
                        reverse=reverse,
                    )
                    return values
                case AccountAllDownlineUserSortByType.DOWNLINE_BALANCE:
                    values.sort(
                        key=lambda x: AccountManagerService(new_session).sort_key(
                            x.downline_balance
                        ),
                        reverse=reverse,
                    )
                    return values
                case AccountAllDownlineUserSortByType.OWN_PROFIT_AND_LOSS:
                    values.sort(
                        key=lambda x: AccountManagerService(new_session).sort_key(
                            x.own_profit_and_loss
                        ),
                        reverse=reverse,
                    )
                    return values

    @staticmethod
    async def get_accounts(
        users: [list[UsersAccountResponse]],
    ) -> list[UsersAccountResponse]:
        """
        Retrieve account details based on the provided user details.

        Args:
            users (List[UsersAccountResponse]): List of user details with user ID and name.

        Returns:
            List[UsersAccountResponse]: List of user account responses.
        """
        async with async_session() as session:
            if isinstance(users, dict) and "data" in users:
                users = users["data"]

            if not isinstance(users, list):
                users = [users]

            user_ids = [user.get("id") for user in users]

            accounts_query = select(AccountModel).where(
                AccountModel.user_id.in_(user_ids)
            )

            result = await session.scalars(accounts_query)
            accounts = result.all()

            if not accounts:
                raise UserNotFound
            if accounts:
                user_map = {user["id"]: user for user in users}

                users_accounts_response = []
                for account in accounts:
                    user_id_str = str(account.user_id)
                    if user_id_str in user_map:
                        user = user_map[user_id_str]
                        user_account_response = UsersAccountResponse(
                            id=user["id"], name=user["name"]
                        )
                        users_accounts_response.append(user_account_response)

                return users_accounts_response

    async def get_accounts_user_rate(
        self, user_ids: list[UUID]
    ) -> list[AccountUserRateResponse]:
        accounts_query = select(
            AccountModel.user_id,
            func.coalesce(AccountModel.user_rate, 0.0).label(
                "user_rate"
            ),  # Default to 0.0 if user_rate is None
        ).where(AccountModel.user_id.in_(user_ids))

        result = await self.session.execute(accounts_query)
        return result.fetchall()

    @staticmethod
    async def update_user_rate(
        headers: Header, user: BaseUserResponse, account_id: UUID, **kwargs
    ) -> SuccessResponse:
        """
        Update the user rate of an account with the specified account ID.

        This method performs the following actions:
        1. Verifies the authorization header.
        2. Retrieves and validates the child user's account and role.
        3. Checks the parent user's role and ensures it has the necessary permissions.
        4. Updates the child user's rate if valid.

        Parameters:
            - headers (Header): HTTP headers containing authorization information.
            - user (BaseUserResponse): The user performing the update, including their role.
            - account_id (UUID): The unique identifier of the account to be updated.
            - **kwargs: Additional keyword arguments, including `user_rate` which is the new rate to be set.

        Returns:
            - SuccessResponse: An object indicating the success of the update operation.

        Raises:
            - UnauthorizedError: If the authorization header is missing or invalid.
            - UserNotFound: If either the child user or parent user cannot be found.
            - ExcessPermissionAssigned: If the parent user does not have the required permissions to update the child user's rate.
            - InvalidUserRate: If the `user_rate` provided is None or zero.
        """
        async with async_session() as session:
            async with session.begin():
                authorization = headers.get("Authorization")
                if not authorization:
                    raise UnauthorizedError
                headers = {"Authorization": authorization}

                child_user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == account_id)
                )
                if not child_user:
                    raise UserNotFound

                child_user_ = await UserServiceClient().get_user_by_id(
                    user_id=account_id, headers=headers
                )
                if not child_user_:
                    raise UserNotFound

                parent_user_role = user.role
                child_user_role = child_user_.get("data").get("role")

                match parent_user_role:
                    case (
                        RoleType.SUPER_ADMIN
                        | RoleType.ADMIN
                        | RoleType.SUPER_MASTER
                        | RoleType.MASTER
                        | RoleType.AGENT
                    ):
                        parent_user_downline_role = get_downline_roles(parent_user_role)

                        if (
                            child_user_role not in parent_user_downline_role
                            or child_user_.get("data").get("parent_user").get("id")
                            != str(user.id)
                        ):
                            raise ExcessPermissionAssigned

                    case RoleType.EMPLOYEE | RoleType.OPERATOR:

                        is_associated = (
                            await UserServiceClient().check_association_account(
                                child_user_id=account_id, headers=headers
                            )
                        )

                        if not is_associated.get("data").get("is_associated"):
                            raise ExcessPermissionAssigned

                        parent_user_downline_role = get_downline_roles(
                            user.parent_user.role
                        )

                        if child_user_role not in parent_user_downline_role:
                            raise ExcessPermissionAssigned

                    case RoleType.GROUP_OWNER:
                        if child_user_role != RoleType.SUPER_ADMIN:
                            raise ExcessPermissionAssigned

                        is_associated = (
                            await UserServiceClient().check_association_account(
                                child_user_id=account_id, headers=headers
                            )
                        )

                        if not is_associated.get("data").get("is_associated"):
                            raise ExcessPermissionAssigned

                    case RoleType.MANAGER:
                        if child_user_role not in [
                            RoleType.SUPER_ADMIN,
                            RoleType.GROUP_OWNER,
                            RoleType.EMPLOYEE,
                        ]:
                            raise ExcessPermissionAssigned

                if kwargs.get("user_rate") is None:
                    raise InvalidUserRate
                child_user.user_rate = round(
                    kwargs.get("user_rate"), AccountsConstants.ROUND_UP
                )

                await UserServiceClient().update_user_rate(
                    headers=headers,
                    user_id=account_id,
                    user_rate=kwargs.get("user_rate", 0),
                )

                return SuccessResponse(
                    message="Successfully updated user rate of child account"
                )

    @staticmethod
    async def get_all_downline_bettor_bets(
        params: Params,
        headers: dict,
        user_ids: list[str],
        user_name_map: dict,
        bet_status: list[BetStatusType] | None = None,
        market_source: list[BetMarketSource] | None = None,
        ip_address: str | None = None,
        min_stake: str | None = None,
        max_stake: str | None = None,
        event_id: int | None = None,
    ) -> dict:
        user_ids_arr = bindparam("user_ids", value=user_ids, type_=ARRAY(sa_UUID()))
        async with async_session() as session:
            async with session.begin():
                users = await session.scalars(
                    select(AccountModel)
                    .where(AccountModel.user_id == any_(user_ids_arr))
                    .options(load_only(AccountModel.user_id))
                )
                users_list = users.all()
                if not users_list:
                    raise UserNotFound
                account_user_ids = [user.user_id for user in users_list]

                bettor_bets = (
                    await BettingServiceClient().get_downline_bettor_multple_users(
                        headers=headers,
                        user_ids=account_user_ids,
                        bet_status=bet_status,
                        market_source=market_source,
                        event_id=event_id,
                    )
                )

                bettor_details = bettor_bets.get("data")
                if not bettor_details:
                    return {
                        "items": [],
                        "page": params.page,
                        "size": params.size,
                        "total": 0,
                        "pages": params.page,
                    }
                event_id = (
                    bettor_details[0].get("event_id")
                    if bettor_details[0].get("event_id")
                    else None
                )
                fancy_market_map = {}
                if event_id:
                    fancy_market = await FancyDataClient().event_market_details(
                        event_id=event_id, headers=headers
                    )

                    fancy_market_map = {
                        market_id: details["yes_runs1"]
                        for market_id, details in fancy_market["markets"].items()
                    }

                log_user_ids = [str(detail.get("user_id")) for detail in bettor_details]
                user_logs = (
                    await UserServiceClient().get_user_activity_log_for_multiple_users(
                        user_ids=log_user_ids, headers=headers
                    )
                )
                user_logs_map = {
                    user_log.get("user_id"): user_log.get("ip_address")
                    for user_log in user_logs.get("data")
                }

                bets = []
                if min_stake is not None and max_stake is not None:
                    try:
                        min_stake = float(min_stake)
                        max_stake = float(max_stake)

                        bettor_details = [
                            user
                            for user in bettor_details
                            if min_stake <= user.get("stake", 0) <= max_stake
                        ]
                    except (ValueError, TypeError):
                        bettor_details = []

                if ip_address:
                    bettor_details = [
                        user
                        for user in bettor_details
                        if user_logs_map.get(str(user.get("user_id"))) == ip_address
                    ]
                for user in bettor_details:
                    user_id = user.get("user_id")
                    if user_id in user_name_map:
                        user["user_name"] = user_name_map[user_id]

                        if user["market_source"] == BetMarketSource.FANCY:
                            if (
                                fancy_market_map
                                and user["market_id"] in fancy_market_map
                            ):
                                selection = f"{user['market_source']} - {user['market_name']} | {int(user['average_price_matched'])}"
                            else:
                                selection = (
                                    f"{user['market_source']} - {user['market_name']}"
                                )
                        else:
                            selection = f"{user['market_name']} - {user['runner']}"
                        bets.append(
                            {
                                "username": user["user_name"],
                                "selection": selection,
                                "bet_id": user["bet_id"],
                                "price": (
                                    user["runs"]
                                    if user["market_source"]
                                    in [
                                        MarketSourceTypes.FANCY,
                                        MarketSourceTypes.MANUAL_FANCY,
                                    ]
                                    else user["average_price_matched"]
                                ),
                                "stake": user["average_size_matched"],
                                "expected_profit": user["expected_profit"],
                                "created_at": user["created_at"],
                                "market_source": user["market_source"],
                                "market_id": user["market_id"],
                                "event_id": user["event_id"],
                                "side": user["side"],
                                "ip_address": (
                                    user_logs_map.get(str(user.get("user_id")), None)
                                    if user_logs_map
                                    else None
                                ),
                            }
                        )

                total_items = len(bets)
                total_pages = (total_items + params.size - 1) // params.size

                start_index = (params.page - 1) * params.size
                end_index = start_index + params.size

                paginated_details = bets[start_index:end_index]

                return {
                    "items": paginated_details,
                    "page": params.page,
                    "size": params.size,
                    "total": total_items,
                    "pages": total_pages,
                }

    @staticmethod
    async def get_bet_details(
        headers: dict, user_name_map: dict, bet_id: int, bet_status: BetStatusType
    ) -> dict:
        async with async_session() as session:
            async with session.begin():
                bettor_bets = (
                    await BettingServiceClient().get_downline_bettor_multple_users(
                        headers=headers, bet_id=bet_id, bet_status=[bet_status]
                    )
                )
                bettor_details = bettor_bets.get("data")
                if len(bettor_details):
                    bet = bettor_details[0]
                    event_id = bet["event_id"] if bet["event_id"] else None
                    fancy_market_map = {}
                    if event_id:
                        fancy_market = await FancyDataClient().event_market_details(
                            event_id=event_id, headers=headers
                        )

                        fancy_market_map = {
                            market_id: details["yes_runs1"]
                            for market_id, details in fancy_market["markets"].items()
                        }
                    if bet["market_source"] == BetMarketSource.FANCY:
                        if fancy_market_map and bet["market_id"] in fancy_market_map:
                            selection = f"{bet['market_source']} - {bet['market_name']} | {int(bet['average_price_matched'])}"
                        else:
                            selection = f"{bet['market_source']} - {bet['market_name']}"
                    else:
                        selection = f"{bet['market_source']} - {bet['runner']}"
                    user_id = bet["user_id"]
                    user_activity_log = (
                        await UserServiceClient().get_user_activity_log_details(
                            user_id=user_id, headers=headers
                        )
                    )
                    user = user_activity_log.get("data")
                    if user_id in user_name_map:
                        bet["username"] = user_name_map[user_id]
                        bet = {
                            "username": bet["username"],
                            "selection": selection,
                            "bet_id": bet["bet_id"],
                            "price": (
                                bet["runs"]
                                if bet["market_source"]
                                in [
                                    MarketSourceTypes.FANCY,
                                    MarketSourceTypes.MANUAL_FANCY,
                                ]
                                else bet["average_price_matched"]
                            ),
                            "stake": bet["average_size_matched"],
                            "side": bet["side"],
                            "expected_profit": bet["expected_profit"],
                            "created_at": bet["created_at"],
                            "country": user["country"],
                            "city": user["city"],
                            "zip": user["zip_code"],
                            "ip_address": user["ip_address"],
                            "isp": user["isp"],
                            "device": user["device"],
                            "browser": user["browser"],
                            "timezone": user["timezone"],
                        }
                    return bet
                else:
                    raise NotFoundError

    @staticmethod
    async def get_account_book(
        user_ids: list[UUID], market_ids: list[str]
    ) -> list[dict]:

        user_ids_array = bindparam("user_ids", value=user_ids, type_=ARRAY(sa_UUID()))
        market_ids_array = bindparam(
            "market_ids", value=market_ids, type_=ARRAY(VARCHAR())
        )
        async with async_session() as session:
            async with session.begin():
                account_books = await session.scalars(
                    select(LiveAccountBookModel).where(
                        LiveAccountBookModel.account_id == any_(user_ids_array),
                        LiveAccountBookModel.market_id == any_(market_ids_array),
                    )
                )
                if account_books:
                    market_data = defaultdict(
                        lambda: defaultdict(lambda: {"client_book": 0, "own_book": 0})
                    )

                    for account_book in account_books.all():
                        market_id = account_book.market_id
                        runner_id = account_book.runner_id

                        market_data[market_id][runner_id][
                            "client_book"
                        ] += account_book.client_book
                        market_data[market_id][runner_id][
                            "own_book"
                        ] += account_book.own_book

                    result = [
                        {
                            "market_id": market_id,
                            "runner_id": runner_id,
                            "client_book": data["client_book"],
                            "own_book": data["own_book"],
                        }
                        for market_id, runner_data in market_data.items()
                        for runner_id, data in runner_data.items()
                    ]

                    if result:
                        return result
                    else:
                        raise NotFoundError("No data found")
                else:
                    raise NotFoundError("No data found")

    async def get_client_book(
        self,
        headers: dict,
        user: BaseUserResponse,
        search: str | None,
        params: Params,
        market_id: str,
        account_id: UUID,
    ) -> Page[UserClientBookResponse]:
        """
        Get Client Book
        :param params: Params
        :param market_id: Market ID
        :param headers: Headers
        :param search: Search by Username
        :param account_id: Account ID
        :return:
        """

        # Redis get
        cache_key = RedisKeyConfig.get_hierarchical_immediate_accounts_key(
            user.id, params.page, params.size, search
        )
        response = await redis.get(cache_key)

        if response:
            response = orjson.loads(response)
        else:
            response = await UserServiceClient().get_immediate_accounts(headers, search)
            if response:
                key_expiry = RedisConfig.HIERARCHICAL_IMMEDIATE_ACCOUNTS_TTL.value
                await redis.set(cache_key, orjson.dumps(response), ex=key_expiry)

        response = response.get("data", [])
        if search is not None and search.strip():
            search_str = search.strip()
            response = [
                account_response
                for account_response in response
                if search_str in account_response.get("username", "").lower()
            ]

        user_ids_dict = {}
        user_details = {}
        bettor_ids = []
        downline_bettors = {}

        for _ in response:
            user_ids_dict[_.get("id")] = []
            user_details[_.get("id")] = _.get("username")
            bettor_ids.extend(_.get("downline_bettors"))
            downline_bettors[_.get("id")] = _.get("downline_bettors")

        bettor_ids = list(set(bettor_ids))
        client_books_response = []

        if not bettor_ids:
            return simple_paginate(client_books_response, params=params)

        user_pnl_values = await BettingServiceClient().get_pnl_by_user_ids(
            headers=headers, user_ids=bettor_ids, market_id=market_id
        )

        user_pnl_values = user_pnl_values.get("data")

        user_exposure = {}
        for user_pnl_obj in user_pnl_values:
            user_exposure[user_pnl_obj.get("user_id")] = user_pnl_obj.get(
                "total_exposure"
            )

        users_pnl_dict = {}
        for _, value in downline_bettors.items():
            for bettor_ in value:
                if user_exposure.get(bettor_) is not None:
                    users_pnl_dict[bettor_] = user_exposure.get(bettor_).get(
                        "total_exposure"
                    )

        result = {}
        for _ in response:
            id_ = _["id"]
            result[id_] = {}
            if downline_bettors.get(id_) is None:
                continue
            bettors = downline_bettors[id_]
            for bettor in bettors:
                if users_pnl_dict.get(bettor) is not None:
                    exposure_details = users_pnl_dict.get(bettor)
                    exposure_dict = {
                        key: value for d in exposure_details for key, value in d.items()
                    }
                    for key, value in exposure_dict.items():
                        if result[id_].get(key) is None:
                            result[id_][key] = value
                        else:
                            result[id_][key] += value

        result = dict(sorted(result.items(), key=lambda item: not bool(item[1])))

        for response_item in response:
            client_books_result = result[response_item["id"]]
            if not client_books_result:
                continue
            client_books_response.append(
                UserClientBookResponse(
                    user_id=response_item["id"],
                    username=response_item["username"],
                    client_books=client_books_result,
                )
            )

        return simple_paginate(client_books_response, params=params)

    async def get_own_book(
        self, headers: dict, market_id: str, account_id: UUID
    ) -> list[TotalOwnBookResponse]:
        """
        Get Own Book
        :param market_id: Market ID
        :param headers: Headers
        :param account_id: Account ID
        :return:
        """

        response = await UserServiceClient().get_all_immediate_child_accounts(headers)

        response = response.get("data")

        user_ids_dict = {}
        bettor_ids = []
        downline_bettors = {}

        for user in response:
            user_ids_dict[user.get("id")] = []
            bettor_ids.extend(user.get("downline_bettors"))
            downline_bettors[user.get("id")] = user.get("downline_bettors")

        bettor_ids = list(set(bettor_ids))

        user_pnl_values = await BettingServiceClient().get_pnl_by_user_ids(
            headers=headers, user_ids=bettor_ids, market_id=market_id
        )

        user_pnl_values = user_pnl_values.get("data")

        user_exposure = {}

        for exposure in user_pnl_values:
            user_exposure[exposure.get("user_id")] = exposure.get("total_exposure")

        users_pnl_dict = {}

        for bettors in downline_bettors.values():
            for bettor in bettors:
                if user_exposure.get(bettor) is not None:
                    users_pnl_dict[bettor] = user_exposure.get(bettor).get(
                        "total_exposure"
                    )

        result = {}

        for user in response:
            id_ = user["id"]
            result[id_] = {}
            if downline_bettors.get(id_) is None:
                continue
            bettors = downline_bettors[id_]
            for bettor in bettors:
                if users_pnl_dict.get(bettor) is not None:
                    exposure_details = users_pnl_dict.get(bettor)
                    exposure_dict = {
                        key: value for d in exposure_details for key, value in d.items()
                    }
                    for key, value in exposure_dict.items():
                        if result[id_].get(key) is None:
                            result[id_][key] = value
                        else:
                            result[id_][key] += value

        user_ids = [key for key, value in result.items() if value]

        user_ids.append(account_id)

        user_rates = await self.session.scalars(
            select(AccountModel)
            .options(load_only(AccountModel.user_id, AccountModel.user_rate))
            .where(AccountModel.user_id.in_(user_ids))
        )

        user_rates = user_rates.all()

        user_rates_dict = {str(_.user_id): float(_.user_rate) for _ in user_rates}

        own_book = {}

        for id, pnl in result.items():
            for key, value in pnl.items():
                if own_book.get(key) is None:
                    own_book[key] = (
                        user_rates_dict[str(id)] - user_rates_dict[str(account_id)]
                    ) * value
                else:
                    own_book[key] += (
                        user_rates_dict[str(id)] - user_rates_dict[str(account_id)]
                    ) * value

        total_own_book = []
        for key, value in own_book.items():
            total_own_book.append(
                TotalOwnBookResponse(runner_name=key, total_own_book=round(value, 2))
            )

        return total_own_book

    async def get_total_client_book(
        self, market_id: str, user_ids: list[UUID], headers: dict, inverse: bool
    ) -> list[TotalClientBookResponse]:
        """
        Get Total Client Book
        :param market_id: Market ID
        :param user_ids: User IDs
        :param inverse: Inverse
        :return: Total Client Book
        """

        response = await UserServiceClient().get_immediate_child_accounts_by_ids(
            headers, inverse=inverse, user_ids=user_ids
        )

        downline_bettors = response.get("data")
        bettor_ids = []
        bettors_map = {}

        for bettor in downline_bettors:
            bettor_ids.extend(bettor.get("downline_bettors"))
            bettors_map[str(bettor.get("id"))] = bettor.get("downline_bettors")

        downline_bettors = bettors_map

        bettor_ids = list(set(bettor_ids))

        user_pnl_values = await BettingServiceClient().get_pnl_by_user_ids(
            headers=headers, user_ids=bettor_ids, market_id=market_id
        )

        user_pnl_values = user_pnl_values.get("data")

        user_exposure = {}

        for _ in user_pnl_values:
            user_exposure[_.get("user_id")] = _.get("total_exposure")

        users_pnl_dict = {}

        for _, value in downline_bettors.items():
            for bettor_ in value:
                if user_exposure.get(bettor_) is not None:
                    users_pnl_dict[bettor_] = user_exposure.get(bettor_).get(
                        "total_exposure"
                    )

        result = {}

        user_ids = downline_bettors.keys()
        for _ in user_ids:
            if downline_bettors.get(str(_)) is None:
                continue
            bettors = downline_bettors[str(_)]
            for bettor in bettors:
                if users_pnl_dict.get(bettor) is not None:
                    exposure_details = users_pnl_dict.get(bettor)
                    exposure_dict = {
                        key: value for d in exposure_details for key, value in d.items()
                    }
                    for key, value in exposure_dict.items():
                        if not result.get(key):
                            result[key] = value
                        else:
                            result[key] += value

        total_client_book = []
        for key, value in result.items():
            print(result)
            total_client_book.append(
                TotalClientBookResponse(
                    runner_name=key, total_client_book=Decimal(round(value, 2))
                )
            )

        return total_client_book
