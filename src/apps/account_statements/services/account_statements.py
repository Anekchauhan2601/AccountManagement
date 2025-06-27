import asyncio
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from io import BytesIO
from typing import Annotated, Any, Dict, List, Optional, Sequence
from uuid import UUID

import pandas as pd
from fastapi import Depends, Header
from fastapi_pagination import Page, Params
from fastapi_pagination import paginate as simple_paginate
from fastapi_pagination.api import create_page
from fastapi_pagination.ext.sqlalchemy import paginate
from fastapi_pagination.utils import disable_installed_extensions_check
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
from sqlalchemy import (
    and_,
    any_,
    between,
    bindparam,
    func,
    literal_column,
    or_,
    select,
    union_all,
)
from sqlalchemy.dialects.postgresql import ARRAY, NUMERIC, TEXT
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.dialects.postgresql import UUID as UUID_
from sqlalchemy.dialects.postgresql import VARCHAR
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only
from sqlalchemy.sql import cast
from starlette.responses import StreamingResponse

from apps import AccountModel
from apps.account_data_exporter.services.account_data_exporter import (
    AccountDataExporterService,
)
from apps.account_statements.utils import chunk_size, chunks, convert_utc_to_ist
from apps.accounts.constants import AccountsConstants, UserErrorMessage, role_map
from apps.accounts.exceptions import NoRecordsFound
from apps.accounts.models import (
    AccountBetsModel,
    AccountsCommissionsModel,
    ManagersDownlineOngoingBetsModel,
    OngoingBetsMarketsBalanceModel,
    TransactionModel,
)
from apps.accounts.models.bets import AccountBooksModel
from apps.accounts.schemas.response import (
    AccountAllDownlineUserResponse,
    AccountBettorUserResponse,
    AccountStatementResponse,
    AllDownlineUserAccountResponse,
    BettorAccountStatementResponse,
    CreditHistoryResponse,
    DownlineAccountStatementResponse,
    OwnAccountStatementResponse,
    PaginatedAccountAllDownlineUserResponse,
    PaginatedMarketTotalPnLResponse,
    PaginatedSettledGameResponse,
    SettledGameResponse,
    TotalCalculation,
    TotalCasinoPNLResponse,
    TotalSportsTabResponse,
)
from apps.accounts.types import (
    AccountAllDownlineUserSortByType,
    CreditFilterType,
    DateFormat,
    ExportUserType,
    FileMediaType,
    FileType,
    FilterTransactionType,
    FilterType,
    MainBettingType,
    SettledBettingType,
    SortType,
    TransactionType,
    Type,
)
from apps.accounts.utils import calculate_profit_and_loss
from apps.accounts_manager.services.account_manager import AccountManagerService
from apps.constants import (
    AccountUserType,
    BettorTransactionExportHeaders,
    MaxDay,
    PdfTableStyle,
    PdfTableStyleValue,
    TransactionExportHeaders,
)
from apps.utils import sanitize_date_range
from core.db import db_session, redis
from core.exceptions import (
    MaxDateRangeException,
    NotEnoughPermissions,
    UnauthorizedError,
)
from core.external_service_client.bettingservice.client import BettingServiceClient
from core.external_service_client.bookmakerdata.client import BookMakerDataClient
from core.external_service_client.casinoservice.client import CasinoServiceClient
from core.external_service_client.fancymakerdata.client import FancyDataClient
from core.external_service_client.userservice.client import UserServiceClient
from core.external_service_client.userservice.response import BaseUserResponse
from core.types import RoleType
from core.utils import logger

disable_installed_extensions_check()


class AccountStatementService:
    """
    Service with methods to Retrieve Account Statements.
    """

    def __init__(self, session: Annotated[AsyncSession, Depends(db_session)]) -> None:
        """
        Call method to inject db_session as a dependency.
        This method also calls a database connection which is injected here.

        :param session: an asynchronous database connection
        """
        self.session = session

    async def get_account_statements(
        self,
        user: BaseUserResponse,
        user_id: UUID,
        params: Params,
        headers: dict | None,
        from_date: datetime,
        to_date: datetime,
        user_name: str | None = None,
        transaction_type: FilterTransactionType | None = None,
    ) -> Page[AccountStatementResponse]:
        """
        Retrieve account statements based on various filters.

        :param user_id: UUID of the user to filter statements.
        :param user: current user response.
        :param from_date: Start date for filtering statements.
        :param to_date: End date for filtering statements.
        :param user_name: Name of the user for filtering statements.
        :param transaction_type: Type of transaction for filtering statements.
        :param params: Pagination parameters.
        :param headers: headers parameters.

        :return: A paginated response containing account statements.

        :raises HTTPException: 404 Not Found if no statements are found.
        """
        user_ids = []
        user_name_map = {}
        user_role_map = {}

        authorization = headers.get("Authorization")
        if not authorization:
            raise UnauthorizedError
        headers = {"Authorization": authorization}

        max_date_range = timedelta(days=MaxDay.DAYS.value)
        if to_date - from_date > max_date_range:
            raise MaxDateRangeException
        match user.role:
            case RoleType.BETTOR:
                raise NotEnoughPermissions
            case _:
                users = []
                auth_response = await UserServiceClient().get_child_accounts(
                    headers=headers
                )
                users_ = auth_response.get("data")
                if users_:
                    users.extend(users_)
                emp_opr_response = await UserServiceClient().get_emp_opr_accounts(
                    headers=headers
                )
                emp_opr_users = emp_opr_response.get("data")
                if emp_opr_users:
                    users.extend(emp_opr_users)

                if users:
                    user_name_map = {
                        str(get_user.get("id")): get_user.get("username")
                        for get_user in users
                    }
                    user_name_map[str(user_id)] = user.username
                    user_role_map[str(user_id)] = role_map.get(user.role)
                    if user_name:
                        filtered_users = [
                            get_user
                            for get_user in users
                            if get_user.get("username").lower() == user_name.lower()
                        ]
                        user_ids = [user.get("id") for user in filtered_users]
                    else:
                        user_ids = [user.get("id") for user in users]
                        user_ids.append(str(user_id))

        user_ids = list(set(user_ids))
        accounts_query = select(AccountModel).where(AccountModel.user_id.in_(user_ids))
        result = await self.session.scalars(accounts_query)
        accounts = result.all()
        account_ids = [account.user_id for account in accounts]
        if not user_name:
            account_ids = [str(user.id)]
            for _ in emp_opr_users:
                account_ids.append(_.get("id"))
        query = (
            select(TransactionModel)
            .where(
                (TransactionModel.from_user_id.in_(account_ids))
                | (TransactionModel.to_user_id.in_(account_ids))
            )
            .order_by(TransactionModel.created_at.desc())
        )

        if (
            transaction_type
            and transaction_type != FilterTransactionType.ALL_TRANSACTIONS
        ):
            excluded_transaction_types = [
                FilterType.CASINO,
                FilterType.BETFAIR,
                FilterType.FANCY,
                FilterType.BOOKMAKER,
                FilterType.BASE_POINTS,
            ]

            if transaction_type == FilterTransactionType.DEPOSITS:
                query = query.where(
                    (TransactionModel.type == TransactionType.CREDIT)
                    & (
                        TransactionModel.transaction_type.notin_(
                            excluded_transaction_types
                        )
                    )
                )
            elif transaction_type == FilterTransactionType.WITHDRAWAL:
                query = query.where(
                    (TransactionModel.type == TransactionType.DEBIT)
                    & (
                        TransactionModel.transaction_type.notin_(
                            excluded_transaction_types
                        )
                    )
                )
            elif transaction_type == FilterTransactionType.BASE_POINTS:
                query = query.where(
                    TransactionModel.transaction_type == FilterType.BASE_POINTS
                )
        else:
            query = query.where(
                TransactionModel.transaction_type.in_(
                    [FilterType.BASE_POINTS, FilterType.DEPOSIT_WITHDRAW]
                )
            )

        if from_date and to_date:
            query = query.where(
                between(TransactionModel.created_at, from_date, to_date)
            )

        query = query.where(
            and_(
                TransactionModel.from_user_id.isnot(None),
                TransactionModel.to_user_id.isnot(None),
            )
        )

        response = await paginate(query=query, conn=self.session, params=params)

        user_ids = set()
        for data in response.items:
            user_ids.add(str(data.from_user_id))
            user_ids.add(str(data.to_user_id))

        if user_ids:
            user_ids = [UUID(user_id) for user_id in user_ids if user_id != "None"]
            users_data = await UserServiceClient().get_user_by_name_or_user_ids(
                user_ids=user_ids, headers=headers
            )
            users_list = users_data.get("data", [])

            if (
                isinstance(users_list, list) and users_list
            ):  # Check if it's a list and not empty
                for user in users_list:
                    user_name_map[str(user["id"])] = user["username"]
                    user_role_map[str(user["id"])] = role_map.get(user["role"])

            elif users_list:
                user_name_map[str(users_list["id"])] = users_list["username"]
                user_role_map[str(users_list["id"])] = role_map.get(users_list["role"])

        items = []
        for data in response.items:
            from_user_id = user_name_map.get(str(data.from_user_id))
            to_user_id = user_name_map.get(str(data.to_user_id))
            from_user_role = user_role_map.get(str(data.from_user_id))
            to_user_role = user_role_map.get(str(data.to_user_id))

            if user_name:
                if not (
                    user_name.lower() in from_user_id.lower()
                    or user_name.lower() in to_user_id.lower()
                ):
                    continue

            if from_user_id and to_user_id:
                # fmt: off
                from_to = f"{from_user_id}({from_user_role}) -> {to_user_id}({to_user_role})"
                # fmt: on
            elif from_user_id:
                from_to = f"{from_user_id}({from_user_role})"
            else:
                from_to = f"{to_user_id}({to_user_role})"

            if str(data.to_user_id) == str(user_id):
                balance = data.to_user_after_balance
                credit = abs(data.amount)
                debit = 0
            else:
                balance = data.from_user_after_balance
                credit = 0
                debit = -(abs(data.amount))

            response_item = AccountStatementResponse(
                date=data.created_at,
                comments=data.comments,
                credit=credit,
                debit=debit,
                balance=balance,
                from_to=from_to,
                ref_id=data.ref_id,
            )
            items.append(response_item)

        response.items = items
        return response

    @staticmethod
    async def get_user_details_from_cache_or_service(user, roles, user_id, headers):

        cache_key = f"my-accounts:{user.role}:details:{user.id}"

        emp_user_list = await redis.get(cache_key)
        if emp_user_list:
            return json.loads(emp_user_list)

        hierarchy_response = await UserServiceClient().get_user_by_user_id_roles(
            roles=roles, user_id=user_id, headers=headers
        )
        users = hierarchy_response.get("data", [])

        return users

    async def get_bettor_account_statements(
        self,
        current_user: BaseUserResponse,
        user_id: UUID,
        from_date: datetime,
        to_date: datetime,
        params: Params,
        headers: dict | None,
        user_name: str | None = None,
        transaction_type: FilterType | None = None,
    ) -> Page[BettorAccountStatementResponse]:
        """
        Returns account statements within a specified date range, restricted to the most recent 3 months.

        :param user_id: UUID of the user to filter statements.
        :param user_name: Name of the user for filtering statements.
        :param from_date: date of the user to filter statements.
        :param to_date: date of the user for filtering statements.
        :param params: Pagination parameters.
        :param headers: headers parameters.

        :return: A paginated response containing account statements.

        :raises HTTPException: 404 Not Found if no statements are found.
        """

        # Ensure from_date and to_date are within the acceptable range
        from_date, to_date = sanitize_date_range(from_date, to_date)

        roles = [RoleType.BETTOR]
        users = await self.get_user_details_from_cache_or_service(
            current_user, roles, user_id, headers
        )
        user_name_map = {}
        user_name_role = {}
        user_name_map[str(user_id)] = current_user.username
        user_name_role[str(user_id)] = role_map.get(current_user.role)
        if users:
            for get_user in users:
                user_name_map[str(get_user.get("id"))] = get_user.get("username")
                user_name_role[str(get_user.get("id"))] = role_map.get(
                    get_user.get("role")
                )
            if user_name:
                filtered_users = [
                    get_user
                    for get_user in users
                    if get_user.get("username").lower() == user_name.lower()
                ]
                user_ids = [user.get("id") for user in filtered_users]
            else:
                user_ids = [user.get("id") for user in users]
                # user_ids.append(str(user_id))

            excluded_transaction_types = [
                FilterType.CASINO,
                FilterType.BETFAIR,
                FilterType.FANCY,
                FilterType.BOOKMAKER,
                FilterType.BASE_POINTS,
                FilterType.DEPOSIT_WITHDRAW,
            ]

            all_results = []

            # Process the user_ids in chunks
            for user_ids_chunk in chunks(user_ids, chunk_size):
                query = (
                    select(TransactionModel)
                    .where(
                        (TransactionModel.from_user_id.in_(user_ids_chunk))
                        | (TransactionModel.to_user_id.in_(user_ids_chunk))
                    )
                    .order_by(TransactionModel.created_at.desc())
                )

                if transaction_type == FilterType.ALL_TRANSACTIONS:
                    query = query.where(
                        TransactionModel.transaction_type.in_(
                            excluded_transaction_types
                        )
                    )
                else:
                    if transaction_type == FilterType.DEPOSIT_WITHDRAW:
                        query = query.where(
                            TransactionModel.transaction_type.in_(
                                [FilterType.DEPOSIT_WITHDRAW, FilterType.BASE_POINTS]
                            ),
                            TransactionModel.comments.not_like("%Comm%"),
                        )
                    else:
                        query = query.where(
                            TransactionModel.transaction_type == transaction_type
                        )

                if from_date and to_date:
                    query = query.where(
                        between(TransactionModel.created_at, from_date, to_date)
                    )

                result = await self.session.execute(query)
                all_results.extend(result.all())

            response_items = [row[0] for row in all_results]

            account_bets_query = (
                select(AccountBetsModel).where(
                    AccountBetsModel.user_id == current_user.id
                )
                # .distinct()
            )

            account_bets_map = {}
            account_bets = await self.session.execute(account_bets_query)
            for bets in account_bets:
                account_bets_map[str(bets[0].market_id)] = bets[0].created_at

            user_ids = set()
            for data in response_items:
                user_ids.add(str(data.from_user_id))
                user_ids.add(str(data.to_user_id))

            if user_ids:
                user_ids = [UUID(user_id) for user_id in user_ids if user_id != "None"]
                users_data = await UserServiceClient().get_user_by_name_or_user_ids(
                    user_ids=user_ids, headers=headers
                )
                users_list = users_data.get("data", [])
                if (
                    isinstance(users_list, list) and users_list
                ):  # Check if it's a list and not empty
                    for user in users_list:
                        user_name_map[str(user["id"])] = user["username"]
                        user_name_role[str(user["id"])] = role_map.get(user["role"])
                elif users_list:
                    user_name_map[str(users_list["id"])] = users_list["username"]
                    user_name_role[str(users_list["id"])] = role_map.get(
                        users_list["role"]
                    )

            items = []
            no = 1  # Start with 1
            casino_txns_map = {}
            for data in response_items:
                balance = (
                    data.to_user_after_balance
                    if data.type == TransactionType.CREDIT
                    and data.to_user_after_balance is not None
                    else data.from_user_after_balance
                )
                credit = data.amount if data.type == TransactionType.CREDIT else 0.00
                debit = data.amount if data.type == TransactionType.DEBIT else 0.00
                settled_date = data.created_at
                placed_date_time = data.placed_at if data.placed_at else data.created_at
                no_credit_or_debit = credit == 0 and debit == 0
                if no_credit_or_debit:
                    continue
                if data.transaction_type == Type.CASINO:
                    reff_id = str(data.ref_id)
                    if reff_id in casino_txns_map:
                        existing_txn = casino_txns_map[str(data.ref_id)]
                        if settled_date > existing_txn["settled_date"]:
                            # recent transaction
                            existing_txn["balance"] = balance
                            existing_txn["settled_date"] = settled_date
                            existing_txn["placed_date_time"] = placed_date_time
                        existing_txn["credit"] += Decimal(credit)
                        existing_txn["debit"] += Decimal(debit)
                    else:
                        casino_txns_map[str(data.ref_id)] = {
                            "comments": data.comments,
                            "result": data.result,
                            "balance": balance,
                            "credit": Decimal(credit),
                            "debit": Decimal(debit),
                            "settled_date": settled_date,
                            "placed_date_time": placed_date_time,
                        }
                else:
                    continue
            for data in response_items:
                from_user_id = user_name_map.get(str(data.from_user_id))
                to_user_id = user_name_map.get(str(data.to_user_id))
                from_user_role = user_name_role.get(str(data.from_user_id))
                to_user_role = user_name_role.get(str(data.to_user_id))

                if user_name:
                    if not (
                        user_name.lower() in from_user_id.lower()
                        or user_name.lower() in to_user_id.lower()
                    ):
                        continue
                if current_user.role != RoleType.BETTOR:
                    if (
                        data.to_user_after_balance is not None
                        and data.from_user_after_balance is not None
                    ):
                        if data.to_user_id == current_user.id:
                            balance = data.from_user_after_balance
                        else:
                            balance = data.to_user_after_balance
                    else:
                        balance = (
                            data.to_user_after_balance
                            if data.to_user_after_balance is not None
                            else data.from_user_after_balance
                        )
                else:
                    balance = (
                        data.to_user_after_balance
                        if data.type == TransactionType.CREDIT
                        and data.to_user_after_balance is not None
                        else data.from_user_after_balance
                    )

                if from_user_id and to_user_id:
                    from_to = f"{from_user_id}({from_user_role}) -> {to_user_id}({to_user_role})"
                elif from_user_id:
                    from_to = f"{from_user_id}({from_user_role})"
                else:
                    from_to = f"{to_user_id}({to_user_role})"
                if data.transaction_type == Type.CASINO:
                    casino_txn = casino_txns_map.pop(str(data.ref_id), {}) or {}
                    if not casino_txn:
                        continue
                    response_item = BettorAccountStatementResponse(
                        no=no,
                        name=user_name,
                        comments=casino_txn["comments"],
                        settled_date=casino_txn["settled_date"],
                        credit=casino_txn["credit"],
                        debit=casino_txn["debit"],
                        balance=casino_txn["balance"],
                        result=casino_txn["result"],
                        from_to=from_to,
                        market_id=data.market_id,
                        placed_date_time=casino_txn["placed_date_time"],
                        transaction_type=Type.CASINO,
                    )
                else:
                    response_item = BettorAccountStatementResponse(
                        no=no,
                        name=user_name,
                        comments=data.comments,
                        settled_date=data.created_at,
                        credit=(
                            data.amount if data.type == TransactionType.CREDIT else 0.00
                        ),
                        debit=(
                            data.amount if data.type == TransactionType.DEBIT else 0.00
                        ),
                        balance=balance,
                        result=data.result,
                        from_to=from_to,
                        market_id=data.market_id,
                        placed_date_time=(
                            account_bets_map.get(str(data.market_id))
                            if account_bets_map.get(str(data.market_id)) is not None
                            else None
                        ),
                        transaction_type=(
                            data.transaction_type if data.transaction_type else None
                        ),
                    )
                items.append(response_item)
                no += 1  # Increment for the next item
            items.sort(
                key=lambda item: item.settled_date if item.settled_date else "",
                reverse=True,
            )
            for i, item in enumerate(items):
                item.no = i + 1
            return simple_paginate(items, params)

    async def get_user_ids_and_names(
        self,
        user: BaseUserResponse,
        user_id: UUID,
        user_type: ExportUserType,
        headers: Dict[str, str],
        username: str | None,
        is_account_statement: bool | None = None,
    ) -> (List[str], Dict[str, str]):
        user_ids = []
        user_name_map = {}
        user_role_map = {}

        if user_type == AccountUserType.CLIENT:
            authorization = headers.get("Authorization")
            if not authorization:
                raise UnauthorizedError
            headers = {"Authorization": authorization}
            users = []
            auth_response = await UserServiceClient().get_child_accounts(
                headers=headers
            )
            users_ = auth_response.get("data")
            if users_:
                users.extend(users_)
            emp_opr_response = await UserServiceClient().get_emp_opr_accounts(
                headers=headers
            )
            emp_opr_users = emp_opr_response.get("data")
            if emp_opr_users:
                users.extend(emp_opr_users)
            if users:
                for user_ in users:
                    user_name_map[str(user_.get("id"))] = user_.get("username")
                    user_role_map[str(user_.get("id"))] = role_map.get(
                        user_.get("role")
                    )

                user_name_map[str(user_id)] = user_.get("username")
                user_role_map[str(user_id)] = role_map.get(user_.get("role"))

                if username:
                    filtered_users = [
                        get_user
                        for get_user in users
                        if get_user.get("username").lower() == username.lower()
                    ]
                    user_ids = [user.get("id") for user in filtered_users]
                else:
                    user_ids = [str(user.id)]
                    for _ in emp_opr_users:
                        user_ids.append(_.get("id"))

        elif user_type == "bettors":
            roles = [RoleType.BETTOR]
            users = await self.get_user_details_from_cache_or_service(
                user, roles, user_id, headers
            )
            user_name_map = {}
            user_name_role = {}
            user_name_map[str(user_id)] = user.username
            user_name_role[str(user_id)] = role_map.get(user.role)
            try:
                if users:
                    for get_user in users:
                        user_name_map[str(get_user.get("id"))] = get_user.get(
                            "username"
                        )
                        user_name_role[str(get_user.get("id"))] = role_map.get(
                            get_user.get("role")
                        )
                    if username:
                        filtered_users = [
                            get_user
                            for get_user in users
                            if get_user.get("username").lower() == username.lower()
                        ]
                        user_ids = [user.get("id") for user in filtered_users]
                    else:
                        user_ids = [user.get("id") for user in users]

            except Exception as e:
                logger.info(f"Error occurred while export pdf: {e}")
                user_ids = []
                user_name_map = {}
                user_role_map = {}

        return user_ids, user_name_map, user_role_map

    async def get_transactions(
        self,
        account_ids: List[str],
        from_date: datetime,
        to_date: datetime,
        user_type: ExportUserType,
        transaction_type: FilterTransactionType | FilterType = None,
    ):
        query = (
            select(TransactionModel)
            .where(
                or_(
                    TransactionModel.from_user_id.in_(account_ids),
                    TransactionModel.to_user_id.in_(account_ids),
                )
            )
            .order_by(TransactionModel.created_at.desc())
        )
        excluded_transaction_types = [
            FilterType.CASINO,
            FilterType.BETFAIR,
            FilterType.FANCY,
            FilterType.BOOKMAKER,
            FilterType.BASE_POINTS,
            FilterType.DEPOSIT_WITHDRAW,
        ]

        if user_type == ExportUserType.CLIENTS:

            if (
                transaction_type
                and transaction_type != FilterTransactionType.ALL_TRANSACTIONS
            ):
                excluded_transaction_types = [
                    FilterType.CASINO,
                    FilterType.BETFAIR,
                    FilterType.FANCY,
                    FilterType.BOOKMAKER,
                    FilterType.BASE_POINTS,
                ]

                if transaction_type == FilterTransactionType.DEPOSITS:
                    query = query.where(
                        (TransactionModel.type == TransactionType.CREDIT)
                        & (
                            TransactionModel.transaction_type.notin_(
                                excluded_transaction_types
                            )
                        )
                    )
                elif transaction_type == FilterTransactionType.WITHDRAWAL:
                    query = query.where(
                        (TransactionModel.type == TransactionType.DEBIT)
                        & (
                            TransactionModel.transaction_type.notin_(
                                excluded_transaction_types
                            )
                        )
                    )
                elif transaction_type == FilterTransactionType.BASE_POINTS:
                    query = query.where(
                        TransactionModel.transaction_type == FilterType.BASE_POINTS
                    )
            else:
                query = query.where(
                    TransactionModel.transaction_type.in_(
                        [FilterType.BASE_POINTS, FilterType.DEPOSIT_WITHDRAW]
                    )
                )

            query = query.where(
                and_(
                    TransactionModel.from_user_id.isnot(None),
                    TransactionModel.to_user_id.isnot(None),
                )
            )
        else:
            if transaction_type == FilterType.ALL_TRANSACTIONS:
                query = query.where(
                    TransactionModel.transaction_type.in_(excluded_transaction_types)
                )
            else:
                if transaction_type == FilterType.DEPOSIT_WITHDRAW:
                    query = query.where(
                        TransactionModel.transaction_type.in_(
                            [FilterType.DEPOSIT_WITHDRAW, FilterType.BASE_POINTS]
                        ),
                        TransactionModel.comments.not_like("%Comm%"),
                    )
                else:
                    query = query.where(
                        TransactionModel.transaction_type == transaction_type
                    )

        if from_date and to_date:
            query = query.where(
                between(TransactionModel.created_at, from_date, to_date)
            )

        result = await self.session.scalars(query)
        return result.all()

    async def generate_excel_response(
        self,
        user_id: UUID,
        transactions: List[TransactionModel],
        user_name_map: dict[str, str],
        user_role_map: dict[str, str],
        user_type: ExportUserType,
        file_name: str,
        account_bets_map: dict[str, str],
        casino_group_transactions: dict[str, list],
        user_name: str = None,
        is_account_statement: bool | None = None,
    ) -> StreamingResponse:
        if user_type == "bettors":
            # Define common headers
            headers = [
                BettorTransactionExportHeaders.SETTLED_DATE,
                BettorTransactionExportHeaders.CREDIT,
                BettorTransactionExportHeaders.DEBIT,
                BettorTransactionExportHeaders.BALANCE,
                BettorTransactionExportHeaders.FROM_TO,
                BettorTransactionExportHeaders.COMMENTS,
                BettorTransactionExportHeaders.RESULT,
                BettorTransactionExportHeaders.PLACED_DATE_TIME,
            ]

            # Add Bettor_name only if it's not an account statement
            if not is_account_statement:
                headers.insert(
                    0, BettorTransactionExportHeaders.BETTOR_NAME
                )  # Insert at the beginning

            items = []
            if transactions:
                processed_casino_txns = set()
                for data in transactions:
                    from_user_id = user_name_map.get(str(data.from_user_id))
                    to_user_id = user_name_map.get(str(data.to_user_id))
                    from_user_role = user_role_map.get(str(data.from_user_id))
                    to_user_role = user_role_map.get(str(data.to_user_id))

                    if from_user_id and to_user_id:
                        # fmt: off
                        from_to = f"{from_user_id}({from_user_role}) -> {to_user_id}({to_user_role})"
                        # fmt: on
                    elif from_user_id:
                        from_to = f"{from_user_id}({from_user_role})"
                    elif to_user_id:
                        from_to = f"{to_user_id}({to_user_role})"
                    else:
                        from_to = "-"

                    # fmt: off
                    if (
                        data.to_user_after_balance is not None
                        and data.from_user_after_balance is not None
                    ):
                        if data.to_user_id == user_id:
                            balance = data.from_user_after_balance
                        else:
                            balance = data.to_user_after_balance
                    else:
                        balance = (
                          data.to_user_after_balance
                          if data.to_user_after_balance is not None
                          else data.from_user_after_balance
                        )

                    settled_date = convert_utc_to_ist(
                        data.created_at.strftime(DateFormat.IST_DATE_FORMAT)) if data.created_at else None
                    placed_date_time = convert_utc_to_ist(account_bets_map.get(str(data.market_id)).strftime(
                        DateFormat.IST_DATE_FORMAT)) if account_bets_map.get(str(data.market_id)) else None


                    if data.ref_id and data.ref_id in casino_group_transactions:
                        if data.ref_id in processed_casino_txns:
                            continue
                        grouped_txns = casino_group_transactions[data.ref_id]
                        group_credit = 0
                        group_debit = 0
                        for group_txn in grouped_txns:
                            if group_txn.amount and group_txn.type == TransactionType.CREDIT:
                                group_credit += group_txn.amount
                            if group_txn.amount and group_txn.type == TransactionType.DEBIT:
                                group_debit += group_txn.amount
                        balance = (
                            data.to_user_after_balance
                            if data.type == TransactionType.CREDIT
                               and data.to_user_after_balance is not None
                            else data.from_user_after_balance
                        )
                        casino_grouped_row = [
                            settled_date,
                            group_credit if group_credit else "-",
                            group_debit if group_debit else "-",
                            float(balance),
                            from_to,
                            data.comments,
                            data.result,
                            settled_date
                        ]
                        # Append the 'Bettor_name' only if it's not an account statement
                        if not is_account_statement:
                            casino_grouped_row.insert(0, user_name)
                        items.append(casino_grouped_row)
                        processed_casino_txns.add(data.ref_id)
                        continue
                    # Prepare the normal row
                    row = [
                        settled_date,
                        data.amount if data.type == TransactionType.CREDIT else "-",
                        data.amount if data.type == TransactionType.DEBIT else "-",
                        round(float(balance),2),
                        from_to,
                        data.comments,
                        data.result,
                        placed_date_time,
                    ]
                    # Append the 'Bettor_name' only if it's not an account statement
                    if not is_account_statement:
                        row.insert(0, user_name)
                    items.append(row)

        else:
            headers = [
                TransactionExportHeaders.DATE,
                TransactionExportHeaders.CREDIT,
                TransactionExportHeaders.DEBIT,
                TransactionExportHeaders.BALANCE,
                TransactionExportHeaders.FROM_TO,
                TransactionExportHeaders.COMMENTS,
                TransactionExportHeaders.REFID,
            ]

            items = []
            if transactions:
                processed_casino_txns = set()
                for data in transactions:
                    from_user_id = user_name_map.get(str(data.from_user_id))
                    to_user_id = user_name_map.get(str(data.to_user_id))
                    from_user_role = user_role_map.get(str(data.from_user_id))
                    to_user_role = user_role_map.get(str(data.to_user_id))

                    if from_user_id is None or to_user_id is None:
                        continue

                    # fmt: off
                    from_to = f"{from_user_id}({from_user_role}) -> {to_user_id}({to_user_role})" if to_user_id is not None else f"{from_user_id}({from_user_role})"
                    balance = (
                        data.to_user_after_balance if data.to_user_after_balance is not None
                        else data.from_user_after_balance
                    )

                    settled_date = convert_utc_to_ist(
                        data.created_at.strftime(DateFormat.IST_DATE_FORMAT)) if data.created_at else None
                    if data.ref_id and data.ref_id in casino_group_transactions:
                        if data.ref_id in processed_casino_txns:
                            continue
                        grouped_txns = casino_group_transactions[data.ref_id]
                        group_credit = 0
                        group_debit = 0
                        for group_txn in grouped_txns:
                            if group_txn.amount and group_txn.type == TransactionType.CREDIT:
                                group_credit += group_txn.amount
                            if group_txn.amount and group_txn.type == TransactionType.DEBIT:
                                group_debit += group_txn.amount

                        casino_grouped_row = [
                            settled_date,
                            group_credit if group_credit else "-",
                            group_debit if group_debit else "-",
                            float(balance),
                            from_to,
                            data.comments,
                            data.ref_id,
                        ]
                        items.append(casino_grouped_row)
                        processed_casino_txns.add(data.ref_id)
                        continue
                    # fmt: on
                    if str(data.to_user_id) == str(user_id):
                        balance = data.to_user_after_balance
                        credit = abs(data.amount)
                        debit = "-"
                    else:
                        balance = data.from_user_after_balance
                        credit = "-"
                        debit = -(abs(data.amount))
                    items.append(
                        [
                            settled_date,
                            credit,
                            debit,
                            float(balance),
                            from_to,
                            data.comments,
                            data.ref_id,
                        ]
                    )

        data_frame = pd.DataFrame(items, columns=headers)
        excel_buffer = BytesIO()
        data_frame.to_excel(excel_buffer, index=False)
        excel_buffer.seek(0)

        return StreamingResponse(
            content=excel_buffer,
            media_type=FileMediaType.EXCEL_MEDIA_TYPE,
            headers={"Content-Disposition": f"attachment; filename={file_name}.xlsx"},
        )

    async def generate_pdf_response(
        self,
        user_id: UUID,
        transactions: List[TransactionModel],
        user_name_map: dict[str, str],
        user_role_map: dict[str, str],
        user_type: ExportUserType,
        file_name: str,
        account_bets_map: dict[str, str],
        casino_group_transactions: dict[str, list],
        user_name: str = None,
        is_account_statement: bool | None = None,
    ) -> StreamingResponse:
        pdf_buffer = BytesIO()
        doc = SimpleDocTemplate(pdf_buffer, pagesize=letter)

        if user_type == "bettors":
            # Define common headers
            headers = [BettorTransactionExportHeaders.NO]

            # Add Bettor_name only if it's not an account statement
            if not is_account_statement:
                headers.append(BettorTransactionExportHeaders.BETTOR_NAME)

            # Add the rest of the headers
            headers.extend(
                [
                    BettorTransactionExportHeaders.SETTLED_DATE,
                    BettorTransactionExportHeaders.CREDIT,
                    BettorTransactionExportHeaders.DEBIT,
                    BettorTransactionExportHeaders.BALANCE,
                    TransactionExportHeaders.FROM_TO,
                    BettorTransactionExportHeaders.COMMENTS,
                    BettorTransactionExportHeaders.RESULT,
                    BettorTransactionExportHeaders.PLACED_DATE_TIME,
                ]
            )
            data = [headers]
            if transactions:
                processed_casino_txns = set()
                index = 1
                for transaction in transactions:
                    from_user_id = user_name_map.get(str(transaction.from_user_id))
                    to_user_id = user_name_map.get(str(transaction.to_user_id))
                    from_user_role = user_role_map.get(str(transaction.from_user_id))
                    to_user_role = user_role_map.get(str(transaction.to_user_id))

                    if from_user_id and to_user_id:
                        # fmt: off
                        from_to = f"{from_user_id}({from_user_role}) -> {to_user_id}({to_user_role})"
                        # fmt: on
                    elif from_user_id:
                        from_to = f"{from_user_id}({from_user_role})"
                    elif to_user_id:
                        from_to = f"{to_user_id}({to_user_role})"
                    else:
                        from_to = "-"

                    # fmt: off
                    if (
                        transaction.to_user_after_balance is not None
                        and transaction.from_user_after_balance is not None
                    ):
                        if transaction.to_user_id == user_id:
                            balance = transaction.from_user_after_balance
                        else:
                            balance = transaction.to_user_after_balance
                    else:
                        balance = (
                            transaction.to_user_after_balance
                            if transaction.to_user_after_balance is not None
                            else transaction.from_user_after_balance
                        )
                    settled_date = convert_utc_to_ist(transaction.created_at.strftime(
                        DateFormat.IST_DATE_FORMAT)) if transaction.created_at else None
                    placed_date_time = convert_utc_to_ist(account_bets_map.get(str(transaction.market_id)).strftime(
                        DateFormat.IST_DATE_FORMAT)) if account_bets_map.get(str(transaction.market_id)) else None

                    if transaction.ref_id and transaction.ref_id in casino_group_transactions:
                        if transaction.ref_id in processed_casino_txns:
                            continue
                        grouped_txns = casino_group_transactions[transaction.ref_id]
                        group_credit = 0
                        group_debit = 0
                        for group_txn in grouped_txns:
                            if group_txn.amount and group_txn.type == TransactionType.CREDIT:
                                group_credit += group_txn.amount
                            if group_txn.amount and group_txn.type == TransactionType.DEBIT:
                                group_debit += group_txn.amount
                        balance = (
                            transaction.to_user_after_balance
                            if transaction.type == TransactionType.CREDIT
                            and transaction.to_user_after_balance is not None
                            else transaction.from_user_after_balance
                        )
                        casino_grouped_row = [
                            index,
                            settled_date,
                            group_credit if group_credit else "-",
                            group_debit if group_debit else "-",
                            float(balance),
                            from_to,
                            transaction.comments,
                            transaction.result,
                            settled_date
                        ]
                        # Append the 'Bettor_name' only if it's not an account statement
                        if not is_account_statement:
                            casino_grouped_row.insert(1, user_name)
                        data.append(casino_grouped_row)
                        processed_casino_txns.add(transaction.ref_id)
                        index += 1
                        continue

                    # Prepare the normal row
                    row = [
                        index,
                        settled_date,
                        transaction.amount if transaction.type == TransactionType.CREDIT else "-",
                        transaction.amount if transaction.type == TransactionType.DEBIT else "-",
                        float(balance),
                        from_to,
                        transaction.comments,
                        transaction.result,
                        placed_date_time
                    ]
                    # Append the 'Bettor_name' only if it's not an account statement
                    if not is_account_statement:
                        row.insert(1, user_name)
                    data.append(row)
                    index += 1
                    # fmt: on

        else:
            headers = [
                TransactionExportHeaders.NO,
                TransactionExportHeaders.DATE,
                TransactionExportHeaders.CREDIT,
                TransactionExportHeaders.DEBIT,
                TransactionExportHeaders.BALANCE,
                TransactionExportHeaders.FROM_TO,
                TransactionExportHeaders.COMMENTS,
                TransactionExportHeaders.REFID,
            ]

            data = [headers]
            if transactions:
                index = 0
                processed_casino_txns = set()
                for transaction in transactions:
                    from_user_id = user_name_map.get(str(transaction.from_user_id))
                    to_user_id = user_name_map.get(str(transaction.to_user_id))
                    from_user_role = user_role_map.get(str(transaction.from_user_id))
                    to_user_role = user_role_map.get(str(transaction.to_user_id))

                    if from_user_id is None or to_user_id is None:
                        continue
                    # fmt:off
                    from_to = f"{from_user_id}({from_user_role}) -> {to_user_id}({to_user_role})" if to_user_id is not None else f"{from_user_id}({from_user_role})"  # noqa

                    balance = (
                        transaction.to_user_after_balance if transaction.to_user_after_balance is not None
                        else transaction.from_user_after_balance
                    )
                    settled_date = convert_utc_to_ist(transaction.created_at.strftime(
                        DateFormat.IST_DATE_FORMAT)) if transaction.created_at else None

                    if transaction.ref_id and transaction.ref_id in casino_group_transactions:
                        if transaction.ref_id in processed_casino_txns:
                            continue
                        grouped_txns = casino_group_transactions[transaction.ref_id]
                        group_credit = 0
                        group_debit = 0
                        for group_txn in grouped_txns:
                            if group_txn.amount and group_txn.type == TransactionType.CREDIT:
                                group_credit += group_txn.amount
                            if group_txn.amount and group_txn.type == TransactionType.DEBIT:
                                group_debit += group_txn.amount
                        index += 1
                        casino_grouped_row = [
                            index,
                            settled_date,
                            group_credit if group_credit else "-",
                            group_debit if group_debit else "-",
                            float(balance),
                            from_to,
                            transaction.comments,
                            transaction.ref_id,
                        ]
                        data.append(casino_grouped_row)
                        processed_casino_txns.add(transaction.ref_id)
                        continue

                    index += 1
                    if str(transaction.to_user_id) == str(user_id):
                        balance = transaction.to_user_after_balance
                        credit = abs(transaction.amount)
                        debit = "-"
                    else:
                        balance = transaction.from_user_after_balance
                        credit = "-"
                        debit = -(abs(transaction.amount))
                    data.append(
                        [
                            index,
                            settled_date,
                            credit,
                            debit,
                            round(float(balance),2),
                            from_to,
                            transaction.comments,
                            transaction.ref_id,
                        ]
                    )
                    # fmt:on

        col_widths = [PdfTableStyleValue.SR_COLUMN_WIDTH] + [
            PdfTableStyleValue.COLUMN_WIDTH
        ] * (len(headers) - 1)

        indexed_data = [data[0]]

        paragraph_style = ParagraphStyle(
            PdfTableStyle.NORMAL, fontSize=PdfTableStyleValue.FONT_SIZE
        )

        for index, row in enumerate(data[1:], start=1):
            indexed_row = []
            for cell in row:
                if isinstance(cell, str) and len(cell) > PdfTableStyleValue.CELL_LENGTH:
                    cell = Paragraph(cell, paragraph_style)
                indexed_row.append(cell)
            indexed_data.append(indexed_row)

        table = Table(indexed_data, colWidths=col_widths)

        style = TableStyle(
            [
                (PdfTableStyle.BACK_GROUND, (0, 0), (-1, 0), colors.white),
                (PdfTableStyle.TEXTCOLOR, (0, 0), (-1, 0), colors.black),
                (PdfTableStyle.ALIGN, (0, 0), (-1, -1), PdfTableStyle.CENTER),
                (PdfTableStyle.FONTNAME, (0, 0), (-1, 0), PdfTableStyle.HELVETICA_BOLD),
                (
                    PdfTableStyle.BOTTOM_PADDING,
                    (0, 0),
                    (-1, 0),
                    PdfTableStyleValue.BOTTOM_PADDING,
                ),
                (PdfTableStyle.BACK_GROUND, (0, 1), (-1, -1), colors.white),
                (PdfTableStyle.BOX, (0, 0), (-1, -1), 1, colors.black),
                (PdfTableStyle.GRID, (0, 0), (-1, -1), 1, colors.black),
            ]
        )

        style.add(
            PdfTableStyle.FONT_SIZE, (0, 0), (-1, -1), PdfTableStyleValue.FONT_SIZE
        )

        table.setStyle(style)
        doc.build([table])

        pdf_buffer.seek(0)

        return StreamingResponse(
            content=pdf_buffer,
            media_type=FileMediaType.PDF_MEDIA_TYPE,
            headers={"Content-Disposition": f"attachment; filename={file_name}.pdf"},
        )

    async def export_transaction_details(
        self,
        user: BaseUserResponse,
        user_id: UUID,
        user_type: ExportUserType,
        headers: Header,
        file_name: str,
        file_type: FileType,
        from_date: datetime,
        to_date: datetime,
        transaction_type: FilterTransactionType | FilterType = None,
        user_name: str = None,
        is_account_statement: bool | None = None,
    ) -> StreamingResponse:
        user_ids, user_name_map, user_role_map = await self.get_user_ids_and_names(
            user, user_id, user_type, headers, user_name, is_account_statement
        )

        transactions = await self.get_transactions(
            user_ids, from_date, to_date, user_type, transaction_type
        )

        casino_group_transactions = {}
        for transaction in transactions:
            # store the most recent group casino transaction
            if transaction.transaction_type == Type.CASINO and transaction.ref_id:
                if transaction.ref_id in casino_group_transactions:
                    casino_group_transactions[transaction.ref_id].append(transaction)
                else:
                    casino_group_transactions[transaction.ref_id] = [transaction]

        account_bets_query = (
            select(AccountBetsModel)
            .where(AccountBetsModel.user_id == user.id)
            .distinct()
        )

        account_bets_map = {}
        account_bets = await self.session.execute(account_bets_query)
        for bets in account_bets:
            account_bets_map[str(bets[0].market_id)] = bets[0].created_at

        user_ids = set()
        for data in transactions:
            user_ids.add(str(data.from_user_id))
            user_ids.add(str(data.to_user_id))

        if user_ids:
            user_ids = [UUID(user_id) for user_id in user_ids if user_id != "None"]
            users_data = await UserServiceClient().get_user_by_name_or_user_ids(
                user_ids=user_ids, headers=headers
            )
            users_list = users_data.get("data", [])
            if isinstance(users_list, list) and users_list:
                for user in users_list:
                    user_name_map[str(user["id"])] = user["username"]
                    user_role_map[str(user["id"])] = role_map.get(user["role"])

            elif users_list:
                user_name_map[str(users_list["id"])] = users_list["username"]
                user_role_map[str(users_list["id"])] = role_map.get(users_list["role"])

        match file_type:
            case FileType.EXCEL:
                return await self.generate_excel_response(
                    user_id,
                    transactions,
                    user_name_map,
                    user_role_map,
                    user_type,
                    file_name,
                    account_bets_map,
                    casino_group_transactions,
                    user_name,
                    is_account_statement,
                )
            case FileType.PDF:
                return await self.generate_pdf_response(
                    user_id,
                    transactions,
                    user_name_map,
                    user_role_map,
                    user_type,
                    file_name,
                    account_bets_map,
                    casino_group_transactions,
                    user_name,
                    is_account_statement,
                )

    async def get_filtered_transactions(
        self,
        user: BaseUserResponse,
        user_id: UUID,
        from_date: datetime,
        to_date: datetime,
        searched_user_id: Optional[UUID] = None,
        transaction_type: Optional[FilterTransactionType] = None,
        params: Optional[Params] = None,
        is_paginated: bool = True,
    ) -> Any:
        """
        Fetches filtered transactions for a given user based on date range, transaction type, and optional search parameters.

        :param user: The authenticated user requesting the transactions.
        :param user_id: The UUID of the user whose transactions are being fetched.
        :param from_date: The start date for filtering transactions.
        :param to_date: The end date for filtering transactions.
        :param searched_user_id: (Optional) The UUID of another user to filter transactions related to.
        :param transaction_type: (Optional) The type of transactions to filter (e.g., deposits, withdrawals).
        :param params: (Optional) Pagination parameters.
        :param is_paginated: Boolean flag indicating whether the results should be paginated.
        :raises MaxDateRange: If the date range exceeds the allowed maximum.
        :raises NotEnoughPermissions: If the user lacks permission to view transactions.
        :return: A paginated response or a full list of transactions, depending on the is_paginated flag.
        """
        # Date range validation
        max_date_range = timedelta(days=MaxDay.DAYS.value)
        if to_date - from_date > max_date_range:
            raise MaxDateRangeException
        if user.role == RoleType.BETTOR:
            raise NotEnoughPermissions

        # Fetch accounts linked to user_id
        user_ids = [str(user_id)]
        accounts_query = select(AccountModel).where(AccountModel.user_id.in_(user_ids))
        result = await self.session.scalars(accounts_query)
        accounts = result.all()
        account_ids = [account.user_id for account in accounts]

        # Base transaction filter
        base_condition = or_(
            TransactionModel.from_user_id.in_(account_ids),
            TransactionModel.to_user_id.in_(account_ids),
        )

        # Apply searched_user_id filter if provided
        if searched_user_id:
            search_condition = or_(
                TransactionModel.from_user_id == searched_user_id,
                TransactionModel.to_user_id == searched_user_id,
            )
            final_condition = base_condition & search_condition
        else:
            final_condition = base_condition

        # Construct query
        query = (
            select(TransactionModel)
            .where(final_condition)
            .order_by(TransactionModel.created_at.desc())
        )

        # Apply transaction type filter
        if (
            transaction_type
            and transaction_type != FilterTransactionType.ALL_TRANSACTIONS
        ):
            excluded_transaction_types = [
                FilterType.CASINO,
                FilterType.BETFAIR,
                FilterType.FANCY,
                FilterType.BOOKMAKER,
                FilterType.BASE_POINTS,
            ]

            if transaction_type == FilterTransactionType.DEPOSITS:
                query = query.where(
                    (TransactionModel.type == TransactionType.CREDIT)
                    & (
                        TransactionModel.transaction_type.notin_(
                            excluded_transaction_types
                        )
                    )
                )
            elif transaction_type == FilterTransactionType.WITHDRAWAL:
                query = query.where(
                    (TransactionModel.type == TransactionType.DEBIT)
                    & (
                        TransactionModel.transaction_type.notin_(
                            excluded_transaction_types
                        )
                    )
                )
            elif transaction_type == FilterTransactionType.BASE_POINTS:
                query = query.where(
                    TransactionModel.transaction_type == FilterType.BASE_POINTS
                )
        else:
            query = query.where(
                TransactionModel.transaction_type.in_(
                    [FilterType.BASE_POINTS, FilterType.DEPOSIT_WITHDRAW]
                )
            )

        # Apply date filter
        if from_date and to_date:
            query = query.where(
                between(TransactionModel.created_at, from_date, to_date)
            )

        # Ensure only valid transactions
        query = query.where(
            and_(
                TransactionModel.from_user_id.isnot(None),
                TransactionModel.to_user_id.isnot(None),
            )
        )

        # Paginate or return full list
        if is_paginated:
            return await paginate(query=query, conn=self.session, params=params)
        else:
            result = await self.session.scalars(query)
            return result.all()

    async def get_user_statements_by_own(
        self,
        user: BaseUserResponse,
        user_id: UUID,
        params: Params,
        headers: dict | None,
        from_date: datetime,
        to_date: datetime,
        searched_user_id: str | None = None,
        transaction_type: FilterTransactionType | None = None,
    ) -> Page[OwnAccountStatementResponse]:
        """
        Retrieves the authenticated user's account statements within a specified date range,
        restricted to the most recent 3 months.
        This method also maps user details to enrich the response for better readability.

        :param user: The authenticated user requesting the statements.
        :param user_id: The UUID of the user whose statements are being retrieved.
        :param params: Pagination parameters.
        :param headers: (Optional) Authorization headers for external service calls.
        :param from_date: The start date for filtering statements.
        :param to_date: The end date for filtering statements.
        :param searched_user_id: (Optional) The UUID of another user whose transactions should be included.
        :param transaction_type: (Optional) The type of transactions to filter by.
        :raises ValueError: If invalid parameters are passed.
        :return: A paginated list of account statements with mapped user details.
        """

        # Ensure from_date and to_date are within the acceptable range
        from_date, to_date = sanitize_date_range(from_date, to_date)

        response = await self.get_filtered_transactions(
            user=user,
            user_id=user_id,
            from_date=from_date,
            to_date=to_date,
            searched_user_id=searched_user_id,
            transaction_type=transaction_type,
            params=params,
            is_paginated=True,
        )
        user_ids = set()
        for data in response.items:
            user_ids.add(str(data.from_user_id))
            user_ids.add(str(data.to_user_id))

        user_name_map, user_role_map = await self.get_username_roles_mapping(
            user_ids, headers
        )

        items = []
        for data in response.items:
            from_user_id = user_name_map.get(str(data.from_user_id))
            to_user_id = user_name_map.get(str(data.to_user_id))
            from_user_role = user_role_map.get(str(data.from_user_id))
            to_user_role = user_role_map.get(str(data.to_user_id))

            if from_user_id and to_user_id:
                # fmt: off
                from_to = f"{from_user_id}({from_user_role}) -> {to_user_id}({to_user_role})"
                # fmt: on
            elif from_user_id:
                from_to = f"{from_user_id}({from_user_role})"
            else:
                from_to = f"{to_user_id}({to_user_role})"

            if str(data.to_user_id) == str(user_id):
                balance = data.to_user_after_balance
                credit = abs(data.amount)
                debit = 0
            else:
                balance = data.from_user_after_balance
                credit = 0
                debit = -(abs(data.amount))

            response_item = AccountStatementResponse(
                date=data.created_at,
                comments=data.comments,
                credit=credit,
                debit=debit,
                balance=balance,
                from_to=from_to,
                ref_id=data.ref_id,
            )
            items.append(response_item)

        response.items = items
        return response

    async def get_user_statements_for_downline(
        self,
        auth_user: BaseUserResponse,
        downline_user_id: UUID,
        params: Params,
        headers: dict | None,
        from_date: datetime,
        to_date: datetime,
        searched_user_id: str | None = None,
        transaction_type: FilterTransactionType | None = None,
    ) -> Page[DownlineAccountStatementResponse]:
        """
        Fetch account statements for a downline user within a given date range.

        Filters results by date, transaction type, and optionally by a searched user ID.
        Enriches the response with user names and roles. Date range is restricted to the last 90 days.

        :param auth_user: Authenticated user making the request.
        :param downline_user_id: UUID of the downline user.
        :param params: Pagination parameters.
        :param headers: Optional headers for external service calls.
        :param from_date: Start of the date range.
        :param to_date: End of the date range.
        :param searched_user_id: Optional user ID to further filter transactions.
        :param transaction_type: Optional filter for transaction type.

        :return: Paginated list of account statements.
        """

        # Ensure from_date and to_date are within the acceptable range
        from_date, to_date = sanitize_date_range(from_date, to_date)

        results = await self.get_filtered_transactions(
            user=auth_user,
            user_id=downline_user_id,
            from_date=from_date,
            to_date=to_date,
            searched_user_id=searched_user_id,
            transaction_type=transaction_type,
            params=params,
            is_paginated=False,
        )
        user_ids = set()
        for user_result in results:
            if user_result.from_user_id:
                user_ids.add(str(user_result.from_user_id))
            if user_result.to_user_id:
                user_ids.add(str(user_result.to_user_id))

        user_name_map, user_role_map = await self.get_username_roles_mapping(
            user_ids, headers
        )

        response_listing = []
        for row in results:
            from_user_id = user_name_map.get(str(row.from_user_id))
            to_user_id = user_name_map.get(str(row.to_user_id))
            from_user_role = user_role_map.get(str(row.from_user_id))
            to_user_role = user_role_map.get(str(row.to_user_id))

            if from_user_id and to_user_id:
                # fmt: off
                from_to = f"{from_user_id}({from_user_role}) -> {to_user_id}({to_user_role})"
                # fmt: on
            elif from_user_id:
                from_to = f"{from_user_id}({from_user_role})"
            else:
                from_to = f"{to_user_id}({to_user_role})"

            if str(row.to_user_id) == str(downline_user_id):
                balance = row.to_user_after_balance
                credit = abs(row.amount)
                debit = 0
            else:
                balance = row.from_user_after_balance
                credit = 0
                debit = -(abs(row.amount))

            response_item = DownlineAccountStatementResponse(
                date=row.created_at,
                comments=row.comments,
                credit=credit,
                debit=debit,
                balance=balance,
                from_to=from_to,
                ref_id=row.ref_id,
            )
            response_listing.append(response_item)

        return simple_paginate(response_listing, params=params)

    @staticmethod
    async def get_username_roles_mapping(user_ids: set, headers: dict | None = None):
        user_ids = [UUID(user_id) for user_id in user_ids if user_id != "None"]
        user_name_map = {}
        user_role_map = {}
        if not user_ids:
            return user_name_map, role_map

        users_data = await UserServiceClient().get_user_by_name_or_user_ids(
            user_ids=user_ids, headers=headers
        )
        users_list = users_data.get("data", [])

        if isinstance(users_list, list) and users_list:
            for user in users_list:
                user_name_map[str(user["id"])] = user["username"]
                user_role_map[str(user["id"])] = role_map.get(user["role"])

        elif users_list:
            user_name_map[str(users_list["id"])] = users_list["username"]
            user_role_map[str(users_list["id"])] = role_map.get(users_list["role"])

        return user_name_map, user_role_map

    async def download_user_statements_by_own(
        self,
        user: BaseUserResponse,
        user_id: UUID,
        headers: dict | None,
        from_date: datetime,
        to_date: datetime,
        file_name: str,
        file_type: FileType,
        searched_user_id: str | None = None,
        transaction_type: FilterTransactionType | None = None,
    ) -> StreamingResponse:
        """
        Generates and returns a downloadable file containing the authenticated user's account statements
        in the specified file format (Excel or PDF).

        :param user: The authenticated user requesting the statement download.
        :param user_id: The UUID of the user whose statements are being downloaded.
        :param headers: (Optional) Authorization headers for external service calls.
        :param from_date: The start date for filtering statements.
        :param to_date: The end date for filtering statements.
        :param file_name: The name of the file to be generated.
        :param file_type: The format of the file (Excel or PDF).
        :param searched_user_id: (Optional) The UUID of another user whose transactions should be included.
        :param transaction_type: (Optional) The type of transactions to filter by.
        :raises ValueError: If an unsupported file type is provided.
        :return: A streaming response containing the requested file for download.
        """
        user_name_map = {}
        user_role_map = {}
        response = await self.get_filtered_transactions(
            user=user,
            user_id=user_id,
            from_date=from_date,
            to_date=to_date,
            searched_user_id=searched_user_id,
            transaction_type=transaction_type,
            params=None,
            is_paginated=False,
        )
        user_ids = set()
        for data in response:
            user_ids.add(str(data.from_user_id))
            user_ids.add(str(data.to_user_id))

        if user_ids:
            user_ids = [UUID(user_id) for user_id in user_ids if user_id != "None"]
            users_data = await UserServiceClient().get_user_by_name_or_user_ids(
                user_ids=user_ids, headers=headers
            )
            users_list = users_data.get("data", [])

            if (
                isinstance(users_list, list) and users_list
            ):  # Check if it's a list and not empty
                for user in users_list:
                    user_name_map[str(user["id"])] = user["username"]
                    user_role_map[str(user["id"])] = role_map.get(user["role"])

            elif users_list:
                user_name_map[str(users_list["id"])] = users_list["username"]
                user_role_map[str(users_list["id"])] = role_map.get(users_list["role"])

        own_statement_items = []
        for data in response:
            from_user_id = user_name_map.get(str(data.from_user_id))
            to_user_id = user_name_map.get(str(data.to_user_id))
            from_user_role = user_role_map.get(str(data.from_user_id))
            to_user_role = user_role_map.get(str(data.to_user_id))

            if from_user_id and to_user_id:
                # fmt: off
                from_to = f"{from_user_id}({from_user_role}) -> {to_user_id}({to_user_role})"
                # fmt: on
            elif from_user_id:
                from_to = f"{from_user_id}({from_user_role})"
            else:
                from_to = f"{to_user_id}({to_user_role})"

            if str(data.to_user_id) == str(user_id):
                balance = data.to_user_after_balance
                credit = abs(data.amount)
                debit = 0
            else:
                balance = data.from_user_after_balance
                credit = 0
                debit = -(abs(data.amount))

            created_at_ist = (
                convert_utc_to_ist(data.created_at.strftime(DateFormat.IST_DATE_FORMAT))
                if data.created_at
                else None
            )
            own_statement_items.append(
                {
                    "date": created_at_ist,
                    "comments": data.comments,
                    "credit": credit,
                    "debit": debit,
                    "balance": balance,
                    "from_to": from_to,
                    "ref_id": data.ref_id,
                }
            )

        # Handle file generation
        if file_type == FileType.EXCEL:
            return await AccountDataExporterService().generate_own_statement_excel_file(
                own_statement_items, file_name
            )
        elif file_type == FileType.PDF:
            return await AccountDataExporterService().generate_own_statement_pdf_file(
                own_statement_items, file_name
            )

        raise ValueError("Invalid file type provided.")

    async def get_credit_history(
        self,
        account_id: UUID,
        from_account_id: UUID,
        params: Params,
        user_data: list[BaseUserResponse],
        headers: dict,
        transaction_type: Type | None = None,
    ) -> Page[CreditHistoryResponse]:
        user_name_map = {}
        user_role_map = {}
        for user in user_data:
            user_name_map[str(user["id"])] = user["username"]
            user_role_map[str(user["id"])] = role_map.get(user["role"])
        accounts_query = select(AccountModel).where(AccountModel.user_id == account_id)
        result = await self.session.scalar(accounts_query)
        if result is None:
            raise UserErrorMessage.USER_NOT_FOUND
        emp_opr_response = await UserServiceClient().get_emp_opr_accounts(
            headers=headers
        )
        emp_opr_users = emp_opr_response.get("data")
        ids = [account_id]
        for user in emp_opr_users:
            ids.append(user.get("id"))
            user_name_map[str(user["id"])] = user["username"]
            user_role_map[str(user["id"])] = role_map.get(user["role"])
        query = (
            select(TransactionModel)
            .where(
                or_(
                    and_(
                        TransactionModel.from_user_id.in_(ids),
                        TransactionModel.to_user_id == from_account_id,
                    ),
                    and_(
                        TransactionModel.from_user_id == from_account_id,
                        TransactionModel.to_user_id.in_(ids),
                    ),
                )
            )
            .order_by(TransactionModel.created_at.desc())
        )

        if transaction_type:
            query = query.where(TransactionModel.transaction_type == transaction_type)

        response = await paginate(query=query, conn=self.session, params=params)
        response_data = []

        for transaction in response.items:
            super_user_id = user_name_map.get(str(transaction.action_by))
            from_user_id = f"{user_name_map.get(str(transaction.from_user_id))}({user_role_map.get(str(transaction.from_user_id))})"
            to_user_id = f"{user_name_map.get(str(transaction.to_user_id))}({user_role_map.get(str(transaction.to_user_id))})"
            response_data.append(
                CreditHistoryResponse(
                    super_user=super_user_id,
                    user=(
                        from_user_id
                        if transaction.type == CreditFilterType.CREDIT
                        else to_user_id
                    ),
                    transfer_from=(
                        to_user_id
                        if transaction.type == CreditFilterType.DEBIT
                        else from_user_id
                    ),
                    amount=transaction.amount,
                    date=transaction.created_at.strftime(DateFormat.DATE),
                    currency=result.currency,
                )
            )
        response.items = response_data
        return response

    async def get_all_bettors_by_market_id(
        self,
        auth_user_id: str,
        market_id: str,
        search: str | None = None,
        authorization: str | None = None,
        params: Params = None,
    ) -> Page[AccountBettorUserResponse]:
        """
        Retrieve all bettor accounts related to a specific market ID, with an optional search filter and pagination.

        Args:
            market_id (str): The ID of the market to filter bettor accounts by.
            search (str | None): Optional search query to filter the bettor accounts.
            authorization (str | None): Optional authorization token for making external service requests.
            params (Params): Pagination parameters.

        Returns:
            Page[AccountBettorUserResponse]: A paginated list of bettor accounts with user details and PnL data.

        """
        headers = {"Authorization": authorization}

        user_details = await UserServiceClient().recursive_bettor_child_accounts_cache(
            auth_user_id, headers=headers, include_details=True
        )

        user_data = user_details.get("data")
        if search and user_data:
            user_data = [
                user_data_obj
                for user_data_obj in user_data
                if str(search).lower() in user_data_obj.get("username", "").lower()
            ]

        user_ids = []
        user_id_to_details = {}
        for user_obj in user_data:
            user_id = str(user_obj["id"])
            user_ids.append(user_id)
            user_id_to_details[user_id] = user_obj
        # Create a dictionary to map user IDs to usernames
        user_ids_array = bindparam("user_ids", value=user_ids, type_=ARRAY(PG_UUID()))
        accounts_query = select(AccountModel).where(
            AccountModel.user_id == any_(user_ids_array)
        )
        response = await self.session.scalars(accounts_query)
        response = response.all()
        account_user_ids = [str(data.user_id) for data in response]
        account_user_ids_array = bindparam(
            "user_ids", value=account_user_ids, type_=ARRAY(PG_UUID())
        )
        if account_user_ids:
            # Build the query
            query = (
                select(
                    AccountBooksModel.account_id,
                    func.sum(
                        func.round(
                            AccountBooksModel.client_book, AccountsConstants.ROUND_UP
                        )
                    ).label("user_market_pnl"),
                    func.coalesce(
                        func.round(
                            AccountsCommissionsModel.commission_amount,
                            AccountsConstants.ROUND_UP,
                        ),
                        0,
                    ).label("commission"),
                    func.sum(
                        func.round(
                            AccountBooksModel.client_book, AccountsConstants.ROUND_UP
                        )
                    ).label("final_pnl"),
                )
                .outerjoin(
                    AccountsCommissionsModel,
                    and_(
                        AccountBooksModel.account_id
                        == AccountsCommissionsModel.account_id,
                        AccountBooksModel.market_id
                        == AccountsCommissionsModel.market_id,
                    ),
                )
                .where(
                    AccountBooksModel.account_id == any_(account_user_ids_array),
                    AccountBooksModel.market_id == market_id,
                )
                .group_by(
                    AccountBooksModel.account_id,
                    AccountsCommissionsModel.commission_amount,
                )
            )

            # # Step 3: Paginate the data
            paginated_data = await paginate(
                query=query, conn=self.session, params=params
            )

            items = []
            for row in paginated_data.items:
                user_id = str(row.account_id)
                user_details = user_id_to_details.get(user_id)

                # Convert row to dictionary
                final_pnl = (
                    row.final_pnl
                    if row.final_pnl < 0
                    else (row.final_pnl - row.commission)
                )
                item = {
                    "user_id": user_id,
                    "user_market_pnl": row.user_market_pnl,
                    "commission": row.commission,
                    "final_pnl": final_pnl,
                }

                # Add user details if available
                if user_details:
                    item.update(
                        {
                            "user_id": user_id,
                            "username": user_details.get("username"),
                            "key": user_details.get("key"),
                            "parent_username": user_details.get("parent_username"),
                            "parent_key": user_details.get("parent_key"),
                        }
                    )

                items.append(AccountBettorUserResponse(**item))

            # Create a paginated response
            paginated_response = create_page(
                items, total=paginated_data.total, params=params
            )
        else:
            paginated_response = create_page([], 0, params)
        return paginated_response

    async def _get_user_and_account_details(
        self,
        parent_user_id: UUID,
        username: str | None,
        name: str | None,
        user_ip_address: str | None,
        authorization: str | None,
        role: RoleType | None,
    ) -> tuple[Any, dict[Any, Any], dict[Any, int], Sequence[AccountModel]]:
        """
        Fetches user details, account information, and maps user IDs to usernames.

        Args:
            parent_user_id (UUID): The ID of the parent user.
            username (str | None): Username filter.
            name (str | None): Name filter.
            user_ip_address (str | None): IP address filter.
            authorization (str | None): Authorization token.
            role (RoleType | None): Role filter.

        Returns:
            tuple: Contains user data, user ID mapping, user ID index mapping, and account models.
        """
        headers = {"Authorization": authorization}
        user_details = await UserServiceClient().get_all_downline_recursive(
            headers=headers,
            parent_user_id=parent_user_id,
            username=username,
            name=name,
            user_ip_address=user_ip_address,
            role=role,
        )
        user_data = user_details.get("data")
        user_ids = [data["id"] for data in user_data]
        user_id_to_details = {user["id"]: user for user in user_data}
        user_id_index = {user_id: index for index, user_id in enumerate(user_ids)}

        accounts_query = (
            select(AccountModel)
            .options(
                load_only(
                    AccountModel.user_id,
                    AccountModel.user_rate,
                    AccountModel.currency,
                    AccountModel.base_points,
                    AccountModel.downline_balance,
                    AccountModel.own_balance,
                )
            )
            .where(AccountModel.user_id.in_(user_ids))
        )

        response = await self.session.scalars(accounts_query)
        return user_data, user_id_to_details, user_id_index, response.all()

    async def _calculate_user_exposure(
        self, bettor_ids: list[UUID], non_bettor_ids: list[UUID]
    ) -> dict[str, Decimal]:
        """
        Calculate the exposure for bettor and non-bettor users.

        Args:
            bettor_ids (list[UUID]): List of bettor user IDs.
            non_bettor_ids (list[UUID]): List of non-bettor user IDs.

        Returns:
            dict: A dictionary mapping user IDs to their exposure amounts.
        """
        user_exposure = {}

        if bettor_ids:
            bettors_exposure = await self.session.execute(
                select(
                    OngoingBetsMarketsBalanceModel.bettor_id,
                    func.coalesce(
                        func.sum(OngoingBetsMarketsBalanceModel.amount), 0
                    ).label("total_amount"),
                )
                .where(OngoingBetsMarketsBalanceModel.bettor_id.in_(bettor_ids))
                .group_by(OngoingBetsMarketsBalanceModel.bettor_id)
            )
            for bettor_id, total_amount in bettors_exposure:
                user_exposure[str(bettor_id)] = total_amount

        if non_bettor_ids:
            non_bettors_exposure = await self.session.execute(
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

        return user_exposure

    def _prepare_downline_user_response(
        self,
        accounts: list[AccountModel],
        user_id_to_details: dict,
        user_exposure: dict,
    ) -> dict:
        """
        Prepares the response by processing the account details and calculating balances and exposure.

        Args:
            accounts (list[AccountModel]): List of account models.
            user_id_to_details (dict): Mapping of user IDs to user details.
            user_exposure (dict): Mapping of user IDs to exposure amounts.

        Returns:
            list[AccountAllDownlineUserResponse]: Processed response for each downline user.
        """
        response_items = []
        total_base_points = 0
        total_own_balance = 0
        total_pnl = 0
        total_exposure = 0
        total_downline_balance = 0

        for account in accounts:
            user_id_str = str(account.user_id)
            user_details = user_id_to_details.get(user_id_str)
            exposure = round(user_exposure.get(user_id_str, 0), 4)
            base_points = account.base_points

            if user_details.get("role") == RoleType.BETTOR:
                own_balance = account.own_balance - exposure
                downline_balance = account.downline_balance
            else:
                own_balance = account.own_balance
                downline_balance = account.downline_balance - exposure

            total_base_points += base_points or 0
            total_own_balance += own_balance or 0
            total_exposure += exposure or 0
            total_downline_balance += downline_balance or 0

            profit_and_loss = (
                calculate_profit_and_loss(
                    base_points, own_balance, downline_balance, Decimal(exposure)
                )
                if user_details.get("role") != RoleType.MANAGER
                else None
            )
            total_pnl += profit_and_loss or 0

            response_item = AccountAllDownlineUserResponse(
                user=AllDownlineUserAccountResponse(
                    id=user_details.get("id"),
                    username=user_details.get("username"),
                    role=user_details.get("role"),
                    parent_username=user_details.get("parent_username"),
                    parent_key=user_details.get("parent_key"),
                    is_active=user_details.get("is_active"),
                    deposit_withdrawal_lock=user_details.get("deposit_withdrawal_lock"),
                    is_suspend=user_details.get("is_suspend"),
                    bet_lock=user_details.get("bet_lock"),
                ),
                base_points=(
                    round(base_points, AccountsConstants.ROUND_UP)
                    if user_details.get("role") != RoleType.MANAGER
                    else None
                ),
                own_balance=(
                    round(own_balance, AccountsConstants.ROUND_UP)
                    if user_details.get("role") != RoleType.MANAGER
                    else None
                ),
                downline_balance=(
                    round(downline_balance, AccountsConstants.ROUND_UP)
                    if user_details.get("role") != RoleType.MANAGER
                    else None
                ),
                profit_and_loss=(
                    calculate_profit_and_loss(
                        base_points, own_balance, downline_balance, Decimal(exposure)
                    )
                    if user_details.get("role") != RoleType.MANAGER
                    else None
                ),
                exposure=(
                    exposure if user_details.get("role") != RoleType.MANAGER else None
                ),
                currency=(
                    account.currency
                    if user_details.get("role") != RoleType.MANAGER
                    else None
                ),
                user_rate=(
                    account.user_rate
                    if user_details.get("role") != RoleType.MANAGER
                    else None
                ),
            )
            response_items.append(response_item)

        return {
            "downline_users": response_items,
            "total_base_points": total_base_points,
            "total_own_balance": total_own_balance,
            "total_pnl": total_pnl,
            "total_exposure": total_exposure,
            "total_downline_balance": total_downline_balance,
        }

    async def get_all_downline_recursive(
        self,
        parent_user_id: UUID,
        username: str | None,
        name: str | None,
        user_ip_address: str | None,
        authorization: str | None = None,
        params: Params = None,
        role: RoleType | None = None,
        sort_by: AccountAllDownlineUserSortByType | None = None,
        sort_order: SortType | None = None,
    ) -> PaginatedAccountAllDownlineUserResponse:
        """
        Retrieves the recursive downline of a user with pagination, applying filters and sorting.
        """
        (user_data, user_id_to_details, user_id_index, accounts) = (
            await self._get_user_and_account_details(
                parent_user_id, username, name, user_ip_address, authorization, role
            )
        )

        bettor_ids = [
            account.user_id
            for account in accounts
            if user_id_to_details.get(str(account.user_id)).get("role")
            == RoleType.BETTOR
        ]
        non_bettor_ids = [
            account.user_id
            for account in accounts
            if user_id_to_details.get(str(account.user_id)).get("role")
            != RoleType.BETTOR
        ]

        user_exposure = await self._calculate_user_exposure(bettor_ids, non_bettor_ids)
        items = self._prepare_downline_user_response(
            accounts, user_id_to_details, user_exposure
        )

        if sort_by:
            sorted_response = await AccountManagerService(
                self.session
            ).apply_ordering_on_all_account(
                sort_by, items["downline_users"], sort_order=sort_order
            )
            total_count = len(sorted_response)
            final_item = sorted_response
        else:
            total_count = len(items["downline_users"])
            final_item = items["downline_users"]

        total_pages = int(math.ceil((total_count / params.size)))
        to_ = params.page * params.size
        from_ = (params.page * params.size) - params.size

        return PaginatedAccountAllDownlineUserResponse(
            items=final_item[from_:to_],
            total=total_count,
            page=params.page,
            size=params.size,
            pages=total_pages,
            total_calculations=TotalCalculation(
                total_base_points=items["total_base_points"],
                total_own_balance=items["total_own_balance"],
                total_pnl=items["total_pnl"],
                total_exposure=items["total_exposure"],
                total_downline_balance=items["total_downline_balance"],
                total_own_pnl=0,
            ),
        )

    async def get_all_downline_recursive_export(
        self,
        file_name: str,
        file_type: FileType,
        parent_user_id: UUID,
        username: str | None,
        name: str | None,
        user_ip_address: str | None,
        authorization: str | None = None,
        role: RoleType | None = None,
        sort_by: AccountAllDownlineUserSortByType | None = None,
        sort_order: SortType | None = None,
    ) -> StreamingResponse:
        """
        Exports the recursive downline of a user to a file, applying filters and sorting.
        """
        (user_data, user_id_to_details, user_id_index, accounts) = (
            await self._get_user_and_account_details(
                parent_user_id, username, name, user_ip_address, authorization, role
            )
        )

        bettor_ids = [
            account.user_id
            for account in accounts
            if user_id_to_details.get(str(account.user_id)).get("role")
            == RoleType.BETTOR
        ]
        non_bettor_ids = [
            account.user_id
            for account in accounts
            if user_id_to_details.get(str(account.user_id)).get("role")
            != RoleType.BETTOR
        ]

        user_exposure = await self._calculate_user_exposure(bettor_ids, non_bettor_ids)
        items = self._prepare_downline_user_response(
            accounts, user_id_to_details, user_exposure
        )

        if sort_by:
            sorted_response = await AccountManagerService(
                self.session
            ).apply_ordering_on_all_account(sort_by, items, sort_order=sort_order)
            final_item = sorted_response
        else:
            final_item = items

        return await AccountDataExporterService().export_all_recursive_accounts(
            accounts=final_item, file_name=file_name, file_type=file_type
        )

    async def get_all_settled_market_based_on_betting_type_common(
        self,
        auth_user_id: str,
        sports_id: int,
        betting_type: SettledBettingType,
        authorization: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        user_id: UUID | None = None,
    ):
        # Step 1: Fetch User Details
        headers = {"Authorization": authorization}
        if user_id:
            account_user_ids = [str(user_id)]
        else:
            user_details = (
                await UserServiceClient().recursive_bettor_child_accounts_cache(
                    auth_user_id, headers=headers, include_details=False
                )
            )
            account_user_ids = user_details.get("data")

        pnl_details = []

        if not account_user_ids:
            return pnl_details

        account_ids_array = bindparam(
            "user_ids", value=account_user_ids, type_=ARRAY(PG_UUID())
        )

        # Step 3: Function to handle market-specific logic
        async def fetch_market_details_and_pnl(
            market_ids_query, market_details_client, betting_type_filter=False
        ):
            """
            Fetches market IDs, market details, and PnL data.

            Returns:
                Tuple[list[dict], dict]: PnL response and market details mapping.
            """
            # Fetch market IDs
            market_ids_result = await self.session.execute(market_ids_query)
            unique_market_ids = list(
                set(item[0] for item in market_ids_result.fetchall())
            )
            market_details_map = {}

            if not unique_market_ids:
                return []

            # Fetch market details if a client is provided
            # if market_details_client:
            if betting_type_filter:
                market_details_response = (
                    await BettingServiceClient().market_details_list(
                        market_ids=unique_market_ids,
                        start_date=start_date,
                        end_date=end_date,
                        headers=headers,
                    )
                )
                market_details = market_details_response.get("data", [])
            else:
                market_details_response = (
                    await market_details_client.market_details_list(
                        headers=headers,
                        market_ids=unique_market_ids,
                        start_date=start_date,
                        end_date=end_date,
                    )
                )
                market_details = market_details_response.get("data", [])
                event_ids = list({entry["event_id"] for entry in market_details})
                if len(event_ids):
                    for_event_details_response = (
                        await BettingServiceClient().get_event_by_ids(
                            event_ids=event_ids, headers=headers
                        )
                    )
                    event_details = for_event_details_response.get("data", [])
                else:
                    event_details = []
                market_details_map = {
                    str(row["id"]): {"event_name": row["name"]} for row in event_details
                }
                # Loop through market details and update the market name
                for market in market_details:
                    event_id = str(market["event_id"])
                    event_name = market_details_map.get(event_id, {}).get(
                        "event_name", "-"
                    )
                    market["name"] = (
                        f'{event_name}: {market["name"]}'  # Update market name
                    )

            if not market_details:
                return []

            # Map market details by ID
            market_details_map = {str(row["id"]): row for row in market_details}

            unique_market_ids = list(market_details_map.keys())

            # Build the query
            market_ids_array = bindparam(
                "market_ids", value=unique_market_ids, type_=ARRAY(VARCHAR())
            )
            query = (
                select(
                    AccountBooksModel.market_id,
                    func.sum(
                        func.round(
                            AccountBooksModel.client_book, AccountsConstants.ROUND_UP
                        )
                    ).label("user_market_pnl"),
                    func.coalesce(
                        func.round(
                            AccountsCommissionsModel.commission_amount,
                            AccountsConstants.ROUND_UP,
                        ),
                        0,
                    ).label("commission"),
                )
                .outerjoin(
                    AccountsCommissionsModel,
                    and_(
                        AccountBooksModel.account_id
                        == AccountsCommissionsModel.account_id,
                        AccountBooksModel.market_id
                        == AccountsCommissionsModel.market_id,
                    ),
                )
                .where(
                    AccountBooksModel.account_id == any_(account_ids_array),
                    AccountBooksModel.market_id == any_(market_ids_array),
                )
                .group_by(
                    AccountBooksModel.market_id,
                    AccountsCommissionsModel.commission_amount,
                )
            )

            # Execute the query
            result = await self.session.execute(query)
            response = result.fetchall()

            result_list = []
            for market_id, user_market_pnl, commission in response:
                market_id = str(
                    market_id
                )  # Convert market_id to string for consistency
                market_details = market_details_map.get(
                    market_id, {}
                )  # Get market details from the map

                # Build the desired JSON structure
                result_list.append(
                    {
                        "market_id": market_id,
                        "market_name": market_details.get(
                            "name", None
                        ),  # Default to None if key not found
                        "settled_date": market_details.get("settled_date", None),
                        "start_date": market_details.get("start_date", None),
                        "result": market_details.get("winner_name", None),
                        "final_pnl": (
                            user_market_pnl
                            if user_market_pnl < 0
                            else user_market_pnl - commission
                        ),
                        "user_market_pnl": user_market_pnl,
                        "commission": commission,
                    }
                )

            sorted_pnl_response = sorted(
                result_list,
                key=lambda pnl: (
                    datetime.fromisoformat(
                        market_details_map[pnl["market_id"]]["settled_date"]
                    )
                    if market_details_map[pnl["market_id"]]["settled_date"]
                    else datetime.min
                ),
                reverse=True,
            )

            # Dictionary to hold aggregated values
            aggregated_data = defaultdict(
                lambda: {
                    "market_id": "",
                    "market_name": "",
                    "settled_date": "",
                    "start_date": "",
                    "result": "",
                    "final_pnl": Decimal("0"),
                    "user_market_pnl": Decimal("0"),
                    "commission": Decimal("0"),
                }
            )

            # Summing up values for each market_id
            for entry in sorted_pnl_response:
                market_id = entry["market_id"]
                if not aggregated_data[market_id]["market_id"]:
                    aggregated_data[market_id].update(
                        {
                            "market_id": entry["market_id"],
                            "market_name": entry["market_name"],
                            "settled_date": entry["settled_date"],
                            "start_date": entry["start_date"],
                            "result": entry["result"],
                        }
                    )

                aggregated_data[market_id]["final_pnl"] += entry["final_pnl"]
                aggregated_data[market_id]["user_market_pnl"] += entry[
                    "user_market_pnl"
                ]
                aggregated_data[market_id]["commission"] += entry["commission"]

            final_output = list(aggregated_data.values())

            return final_output

        # Handle different betting types
        BETFAIR_BETTING_TYPES = (
            MainBettingType.ODDS,
            MainBettingType.AH_SINGLE,
            MainBettingType.AH_DOUBLE,
            MainBettingType.LINE,
        )
        if betting_type == SettledBettingType.BETFAIR:
            query = select(AccountBooksModel.market_id).where(
                AccountBooksModel.account_id == any_(account_ids_array),
                AccountBooksModel.market_id.is_not(None),
                AccountBooksModel.betting_type.in_(BETFAIR_BETTING_TYPES),
                AccountBooksModel.sports_id == sports_id,
            )
            pnl_details = await fetch_market_details_and_pnl(
                query, BettingServiceClient(), betting_type_filter=True
            )
        elif betting_type == SettledBettingType.BOOKMAKER:
            query = select(AccountBooksModel.market_id).where(
                AccountBooksModel.account_id == any_(account_ids_array),
                AccountBooksModel.market_id.is_not(None),
                AccountBooksModel.betting_type == MainBettingType.BOOKMAKER,
            )
            pnl_details = await fetch_market_details_and_pnl(
                query, BookMakerDataClient()
            )
        elif betting_type == SettledBettingType.FANCY:
            query = select(AccountBooksModel.market_id).where(
                AccountBooksModel.account_id == any_(account_ids_array),
                AccountBooksModel.market_id.is_not(None),
                AccountBooksModel.betting_type.in_(
                    (MainBettingType.FANCY, MainBettingType.FANCY_ODD_EVEN)
                ),
            )
            pnl_details = await fetch_market_details_and_pnl(query, FancyDataClient())
        return pnl_details

    async def get_all_settled_market_based_on_betting_type(
        self,
        auth_user_id: str,
        sports_id: int,
        betting_type: SettledBettingType,
        params: Params,
        authorization: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        user_id: UUID | None = None,
    ) -> PaginatedMarketTotalPnLResponse:
        pnl_details = await self.get_all_settled_market_based_on_betting_type_common(
            auth_user_id=auth_user_id,
            sports_id=sports_id,
            betting_type=betting_type,
            authorization=authorization,
            start_date=start_date,
            end_date=end_date,
            user_id=user_id,
        )
        if not len(pnl_details):
            return PaginatedMarketTotalPnLResponse(
                items=[], total=0, page=params.page, size=params.size, pages=0
            )

        # Step 5: Pagination logic
        total_count = len(pnl_details)
        to_ = params.page * params.size
        from_ = (params.page * params.size) - params.size
        total_pages = int(math.ceil(total_count / params.size))

        # Step 7: Return Paginated Response
        return PaginatedMarketTotalPnLResponse(
            items=pnl_details[from_:to_],
            total=total_count,
            page=params.page,
            size=params.size,
            pages=total_pages,
        )

    async def get_all_settled_market_based_on_betting_type_export(
        self,
        auth_user_id: str,
        sports_id: int,
        betting_type: SettledBettingType,
        file_name: str,
        file_type: FileType,
        authorization: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        user_id: UUID | None = None,
    ) -> StreamingResponse:
        """
        Export all settled markets for a specific betting type to a file.

        Returns:
            StreamingResponse: A streaming response containing the exported file data.

        Raises:
            ValueError: If there are no accounts or settled market data available for export.
        """
        # Step 1: Fetch Settled Market Data Using Common Method
        pnl_details = await self.get_all_settled_market_based_on_betting_type_common(
            auth_user_id=auth_user_id,
            sports_id=sports_id,
            betting_type=betting_type,
            authorization=authorization,
            start_date=start_date,
            end_date=end_date,
            user_id=user_id,
        )

        if not len(pnl_details):
            raise NoRecordsFound

        # Step 3: Export Settled Market Data
        return await AccountDataExporterService().export_all_settled_markets(
            settled_market=pnl_details,
            file_name=file_name,
            file_type=file_type,
            isb2c=True if user_id else False,
        )

    async def get_all_settled_market_pnl(
        self,
        logged_in_user: BaseUserResponse,
        authorization: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        user_id: UUID | None = None,
    ) -> TotalSportsTabResponse:
        """
        Fetch all settled market PnL data grouped by sports_id and betting type.

        Args:
            authorization (str | None): Authorization token for API calls.
            start_date (datetime | None): Start date for filtering.
            end_date (datetime | None): End date for filtering.

        Returns:
            list[SportsTotalPnLResponse]: List of dictionaries containing sports_id, PnL data, and source type.
        """

        # Step 1: Fetch User Details
        headers = {"Authorization": authorization}
        if user_id:
            account_user_ids = [str(user_id)]
        else:
            user_details = (
                await UserServiceClient().recursive_bettor_child_accounts_cache(
                    str(logged_in_user.id), headers=headers, include_details=False
                )
            )
            account_user_ids = user_details.get("data")

        if not account_user_ids:
            return TotalSportsTabResponse(
                items=[],
                total_all_own_book=Decimal("0"),
                total_all_client_book=Decimal("0"),
            )

        # Step 3: Function to fetch market details and PnL
        async def fetch_market_details_and_pnl_total(
            unique_market_ids, market_details_client=None, betting_type_filter=False
        ):
            if not unique_market_ids:
                return unique_market_ids

            unique_market_ids = list(unique_market_ids)

            if market_details_client:
                market_details_response = (
                    await market_details_client.market_details_list(
                        headers=headers,
                        market_ids=unique_market_ids,
                        start_date=start_date,
                        end_date=end_date,
                    )
                )
                market_details_response = market_details_response or {}
                market_details = market_details_response.get("data", [])
                unique_market_ids = list({str(row["id"]) for row in market_details})

            if betting_type_filter:
                # Fetch PnL details
                pnl_response = (
                    await BettingServiceClient().get_users_and_market_wise_pnl_list(
                        user_ids=account_user_ids,
                        market_ids=unique_market_ids,
                        headers=headers,
                        from_betfair=betting_type_filter,
                        event_details=None,
                        start_date=start_date,
                        end_date=end_date,
                        has_details=False,
                        commission_details=[],
                    )
                )
                pnl_response = pnl_response.get("data", [])
                unique_market_ids = list(pnl_response)

            return unique_market_ids

        async def execute_common_query(market_ids):
            # Query for client_book adjusted for commissions for all other users
            market_ids_array = bindparam(
                "market_ids", value=market_ids, type_=ARRAY(VARCHAR())
            )
            client_book_query = (
                select(
                    AccountBooksModel.sports_id,
                    AccountBooksModel.market_id,
                    AccountBooksModel.betting_type,
                    func.coalesce(
                        func.round(
                            AccountsCommissionsModel.commission_amount,
                            AccountsConstants.ROUND_UP,
                        ),
                        0,
                    ).label("commission"),
                    func.sum(
                        func.round(
                            AccountBooksModel.client_book, AccountsConstants.ROUND_UP
                        )
                    ).label("total_client_book"),
                )
                .outerjoin(
                    AccountsCommissionsModel,
                    and_(
                        AccountBooksModel.account_id
                        == AccountsCommissionsModel.account_id,
                        AccountBooksModel.market_id
                        == AccountsCommissionsModel.market_id,
                    ),
                )
                .where(
                    AccountBooksModel.betting_type.in_(MainBettingType),
                    AccountBooksModel.market_id == any_(market_ids_array),
                    AccountBooksModel.account_id == any_(account_user_ids_array),
                )
                .group_by(
                    AccountBooksModel.sports_id,
                    AccountBooksModel.market_id,
                    AccountBooksModel.betting_type,
                    AccountsCommissionsModel.commission_amount,
                )
            )

            # Execute client_book query
            client_book_result = await self.session.execute(client_book_query)

            # Fetch and process results
            client_book_data = client_book_result.fetchall()

            response = await UserServiceClient().get_all_immediate_child_accounts_cache(
                str(logged_in_user.id), headers
            )

            response = response.get("data")

            bettor_ids = []
            downline_bettors = {}

            for user in response:
                bettor_ids.extend(user.get("downline_bettors"))
                downline_bettors[user.get("id")] = user.get("downline_bettors")

            user_ids = downline_bettors.keys()

            bettor_ids_arry = bindparam(
                "user_ids", value=user_ids, type_=ARRAY(PG_UUID())
            )

            commission_query = (
                select(
                    AccountsCommissionsModel.account_id,
                    AccountsCommissionsModel.market_id,
                    func.round(
                        func.sum(
                            func.round(
                                AccountsCommissionsModel.commission_amount,
                                AccountsConstants.ROUND_UP,
                            )
                        ),
                        AccountsConstants.ROUND_UP,
                    ).label("total_commission"),
                )
                .where(
                    AccountsCommissionsModel.account_id == any_(bettor_ids_arry),
                    AccountsCommissionsModel.market_id == any_(market_ids_array),
                )
                .group_by(
                    AccountsCommissionsModel.account_id,
                    AccountsCommissionsModel.market_id,
                )
            )

            result = await self.session.execute(commission_query)
            commissions = result.all()

            parent_commission = {}

            for bettor_id, market_id, total_commission in commissions:
                for parent_id, downline_list in downline_bettors.items():
                    if str(bettor_id) in downline_list:
                        key_ = (parent_id, market_id)

                        if key_ not in parent_commission:
                            parent_commission[key_] = 0

                        parent_commission[key_] += total_commission

            commission_entries = [
                select(
                    cast(literal_column(f"'{k[0]}'"), UUID_).label("account_id"),
                    cast(literal_column(f"'{k[1]}'"), TEXT).label("market_id"),
                    cast(literal_column(str(v)), NUMERIC).label("total_commission"),
                )
                for k, v in parent_commission.items()
            ]

            if commission_entries:
                commission_subquery = union_all(*commission_entries).alias(
                    "commission_subquery"
                )
            else:
                commission_subquery = select(
                    cast(literal_column("NULL"), UUID_).label("account_id"),
                    cast(literal_column("NULL"), TEXT).label("market_id"),
                    cast(literal_column("0"), NUMERIC).label("total_commission"),
                ).alias("commission_subquery")

            account_books_agg = (
                select(
                    AccountBooksModel.account_id,
                    AccountBooksModel.market_id,
                    AccountBooksModel.sports_id,
                    AccountBooksModel.betting_type,
                    func.sum(AccountBooksModel.client_book).label("total_client_book"),
                )
                .where(
                    AccountBooksModel.betting_type.in_(MainBettingType),
                    AccountBooksModel.market_id == any_(market_ids_array),
                    AccountBooksModel.account_id == any_(bettor_ids_arry),
                )
                .group_by(
                    AccountBooksModel.account_id,
                    AccountBooksModel.market_id,
                    AccountBooksModel.sports_id,
                    AccountBooksModel.betting_type,
                )
                .alias("account_books_agg")
            )

            own_book_query = (
                select(
                    account_books_agg.c.sports_id,
                    account_books_agg.c.market_id,
                    account_books_agg.c.betting_type,
                    (
                        (
                            AccountModel.user_rate
                            - (
                                select(AccountModel.user_rate)
                                .where(AccountModel.user_id == logged_in_user.id)
                                .scalar_subquery()
                            )
                        )
                        * (
                            account_books_agg.c.total_client_book
                            - func.coalesce(commission_subquery.c.total_commission, 0)
                        )
                    ).label("own_book"),
                )
                .join(
                    AccountModel, AccountModel.user_id == account_books_agg.c.account_id
                )
                .outerjoin(
                    commission_subquery,
                    (commission_subquery.c.account_id == account_books_agg.c.account_id)
                    & (
                        commission_subquery.c.market_id == account_books_agg.c.market_id
                    ),
                )
            )

            results = await self.session.execute(own_book_query)

            own_book_data = results.fetchall()

            # Combine results into a unified structure
            combined_results = {}

            for row in client_book_data:
                key = (row.sports_id, row.betting_type)
                total_client_book = row.total_client_book
                total_client_book = (
                    total_client_book
                    if total_client_book < 0
                    else (total_client_book - row.commission)
                )
                if key in combined_results:
                    combined_results[key]["total_client_book"] += total_client_book
                else:
                    combined_results[key] = {
                        "sports_id": row.sports_id,
                        "betting_type": row.betting_type,
                        "total_own_book": 0,  # Default to 0 for now
                        "total_client_book": total_client_book,
                    }

            for row in own_book_data:
                key = (row.sports_id, row.betting_type)
                if combined_results.get(key):
                    combined_results[key]["total_own_book"] += row.own_book

            # Return combined results as a list
            return list(combined_results.values())

        # Step 4: Handle different betting types
        BETFAIR_BETTING_TYPES = [
            MainBettingType.ODDS,
            MainBettingType.AH_SINGLE,
            MainBettingType.AH_DOUBLE,
            MainBettingType.LINE,
        ]
        bookmaker_betting_types = [MainBettingType.BOOKMAKER]
        fancy_betting_types = [MainBettingType.FANCY, MainBettingType.FANCY_ODD_EVEN]

        account_user_ids_array = bindparam(
            "user_ids", value=account_user_ids, type_=ARRAY(PG_UUID())
        )
        accounts_books_betting_types = (
            BETFAIR_BETTING_TYPES + bookmaker_betting_types + fancy_betting_types
        )
        account_books_query = select(
            AccountBooksModel.market_id, AccountBooksModel.betting_type
        ).where(
            AccountBooksModel.account_id == any_(account_user_ids_array),
            AccountBooksModel.market_id.is_not(None),
            AccountBooksModel.betting_type.in_(accounts_books_betting_types),
        )
        result = await self.session.execute(account_books_query)
        betfair_market_ids = set()
        bookmaker_market_ids = set()
        fancy_market_ids = set()

        for market_id, betting_type in result.fetchall():
            if betting_type in BETFAIR_BETTING_TYPES:
                betfair_market_ids.add(market_id)
            if betting_type in fancy_betting_types:
                fancy_market_ids.add(market_id)
            if betting_type in bookmaker_betting_types:
                bookmaker_market_ids.add(market_id)

        betfair_market_ids, bookmaker_market_ids, fancy_market_ids = (
            await asyncio.gather(
                fetch_market_details_and_pnl_total(
                    betfair_market_ids, None, betting_type_filter=True
                ),
                fetch_market_details_and_pnl_total(
                    bookmaker_market_ids,
                    BookMakerDataClient(),
                    betting_type_filter=False,
                ),
                fetch_market_details_and_pnl_total(
                    fancy_market_ids, FancyDataClient(), betting_type_filter=False
                ),
                return_exceptions=True,
            )
        )
        all_market_ids = []
        for market_ids_response in (
            betfair_market_ids,
            bookmaker_market_ids,
            fancy_market_ids,
        ):
            if isinstance(market_ids_response, Exception):
                logger.error(
                    f"Exception occurred in fetching market details for settled market pnl, error = {market_ids_response}"
                )
                raise market_ids_response
            all_market_ids.extend(market_ids_response)

        # Step 5: Execute aggregated queries

        betfair_data = await execute_common_query(all_market_ids)

        unique_sports_ids = list(
            {sports_data.get("sports_id", "-") for sports_data in betfair_data}
        )
        sports_details_with_name = {}
        if len(unique_sports_ids):
            sports_details_response = await BettingServiceClient().get_sports_by_ids(
                headers=headers, sport_ids=unique_sports_ids
            )
            sports_details = sports_details_response.get("data")
            sports_details_with_name = {
                sports["id"]: sports["name"] for sports in sports_details
            }

        # Aggregated data
        aggregated_data = defaultdict(
            lambda: {"total_own_book": Decimal("0"), "total_client_book": Decimal("0")}
        )

        # Process records
        for entry in betfair_data:
            sports_id = entry.get("sports_id")
            own_book = entry.get("total_own_book", 0)
            client_book = entry.get("total_client_book", 0)
            betting_type = entry.get("betting_type")
            if betting_type in {
                MainBettingType.ODDS,
                MainBettingType.AH_SINGLE,
                MainBettingType.AH_DOUBLE,
                MainBettingType.LINE,
            }:
                key = (
                    SettledBettingType.BETFAIR,
                    sports_id,
                )  # Grouped by source and sports_id
            elif betting_type == MainBettingType.BOOKMAKER:
                key = (
                    MainBettingType.BOOKMAKER,
                    None,
                )  # Grouped by source and no sports_id
            elif betting_type in {
                MainBettingType.FANCY,
                MainBettingType.FANCY_ODD_EVEN,
            }:
                key = (
                    MainBettingType.FANCY,
                    None,
                )  # Grouped by source and no sports_id
            else:
                continue  # Skip unknown betting types

            aggregated_data[key]["total_own_book"] += own_book
            aggregated_data[key]["total_client_book"] += client_book

        # Format the output
        output = []
        order_map = {
            SettledBettingType.BETFAIR: 1,  # BETFAIR first
            MainBettingType.BOOKMAKER: 2,  # BOOKMAKER second
            MainBettingType.FANCY: 3,  # FANCY third
        }

        # Sort the aggregated data based on the order_map
        sorted_aggregated_data = sorted(
            aggregated_data.items(),
            key=lambda x: (
                order_map.get(x[0][0], float("inf")),
                x[0][1],
            ),  # Sort by source first, then by sports_id
        )

        total_all_own_book = 0
        total_all_client_book = 0
        # Build the output
        for (source, sports_id), totals in sorted_aggregated_data:
            total_own_book = round(totals["total_own_book"], AccountsConstants.ROUND_UP)
            total_client_book = round(
                totals["total_client_book"], AccountsConstants.ROUND_UP
            )
            output.append(
                {
                    "sports_id": sports_id,
                    "sports_name": sports_details_with_name.get(sports_id, ""),
                    "total_own_book": str(total_own_book),
                    "total_client_book": str(total_client_book),
                    "source": source,
                }
            )
            # Accumulate totals
            total_all_own_book += total_own_book
            total_all_client_book += total_client_book

        return TotalSportsTabResponse(
            items=output,
            total_all_own_book=round(total_all_own_book, AccountsConstants.ROUND_UP),
            total_all_client_book=round(
                total_all_client_book, AccountsConstants.ROUND_UP
            ),
        )

    async def fetch_settled_casino_games(
        self,
        params: Params,
        search: str | None = None,
        authorization: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        user_id: UUID | None = None,
    ) -> PaginatedSettledGameResponse:
        headers = {"Authorization": authorization}

        # Fetch user details
        settled_casino_details = await CasinoServiceClient().fetch_settled_casino_games(
            headers=headers,
            search=search,
            params=params,
            start_date=start_date,
            end_date=end_date,
            user_id=user_id if user_id else None,
        )

        # Extract unique user_id and parent_id
        unique_ids = set()

        for item in settled_casino_details["items"]:
            unique_ids.add(item["user_id"])
            unique_ids.add(item["parent_id"])

        # Convert the set to a sorted list for clarity
        unique_ids_list = sorted(unique_ids)

        # Output the result
        query = select(AccountModel.user_id, AccountModel.user_rate).where(
            AccountModel.user_id.in_(unique_ids_list)
        )
        result = await self.session.execute(query)

        # Convert result to a list of dictionaries
        user_rate_map = {
            str(row.user_id): row.user_rate or 0.0 for row in result.fetchall()
        }

        # Enrich the settled casino details with `own_book`
        enriched_items = []
        for item in settled_casino_details["items"]:
            user_rate = user_rate_map.get(item["user_id"], 0.0)
            parent_user_rate = user_rate_map.get(item["parent_id"], 0.0)
            client_pnl = item.get("client_pnl", 0.0)
            own_pnl = client_pnl * (float(user_rate) - float(parent_user_rate))

            enriched_items.append(
                SettledGameResponse(
                    game_id=item["game_id"],
                    user_name=item["user_name"],
                    user_id=item["user_id"],
                    client_pnl=client_pnl,
                    updated_at=item["updated_at"],
                    stake=item["stake"],
                    own_pnl=round(
                        own_pnl, AccountsConstants.ROUND_UP
                    ),  # Ensure rounding for clarity
                    sub_provider_name=item["sub_provider_name"],
                    category=item["category"],
                    game_name=item["game_name"],
                )
            )

        # Build the paginated response
        return PaginatedSettledGameResponse(
            items=enriched_items,
            total=settled_casino_details["total"],
            page=settled_casino_details["page"],
            size=settled_casino_details["size"],
            pages=settled_casino_details["pages"],
        )

    async def fetch_settled_casino_games_export(
        self,
        file_name: str,
        file_type: FileType,
        search: str | None = None,
        authorization: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        user_id: UUID | None = None,
    ) -> StreamingResponse:
        headers = {"Authorization": authorization}

        # Fetch user details
        settled_casino_details = await CasinoServiceClient().fetch_settled_casino_games(
            headers=headers,
            search=search,
            params=Params(page=1, size=10),  # dummy pagination it's not needed
            start_date=start_date,
            end_date=end_date,
            user_id=user_id if user_id else None,
            has_pagination=False,
        )

        # Extract unique user_id and parent_id
        unique_ids = set()

        for item in settled_casino_details:
            unique_ids.add(item["user_id"])
            unique_ids.add(item["parent_id"])

        # Convert the set to a sorted list for clarity
        unique_ids_list = sorted(unique_ids)

        # Output the result
        query = select(AccountModel.user_id, AccountModel.user_rate).where(
            AccountModel.user_id.in_(unique_ids_list)
        )
        result = await self.session.execute(query)

        # Convert result to a list of dictionaries
        user_rate_map = {
            str(row.user_id): row.user_rate or 0.0 for row in result.fetchall()
        }

        # Enrich the settled casino details with `own_book`
        enriched_items = []
        for item in settled_casino_details:
            user_rate = user_rate_map.get(item["user_id"], 0.0)
            parent_user_rate = user_rate_map.get(item["parent_id"], 0.0)
            client_pnl = item.get("client_pnl", 0.0)
            own_pnl = client_pnl * (float(user_rate) - float(parent_user_rate))

            enriched_items.append(
                SettledGameResponse(
                    game_id=item["game_id"],
                    user_name=item["user_name"],
                    user_id=item["user_id"],
                    client_pnl=client_pnl,
                    updated_at=item["updated_at"],
                    stake=item["stake"],
                    own_pnl=round(
                        own_pnl, AccountsConstants.ROUND_UP
                    ),  # Ensure rounding for clarity
                    sub_provider_name=item["sub_provider_name"],
                    category=item["category"],
                    game_name=item["game_name"],
                )
            )
        # Step 3: Export Settled Market Data
        return await AccountDataExporterService().export_all_casino_settled_markets(
            settled_market=enriched_items, file_name=file_name, file_type=file_type
        )

    async def get_total_casino_pnl(
        self,
        search: str | None = None,
        authorization: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        user_id: UUID | None = None,
    ) -> TotalCasinoPNLResponse:
        headers = {"Authorization": authorization}

        # Fetch user details
        casino_user_details = await CasinoServiceClient().get_total_pnl(
            headers=headers,
            search=search,
            start_date=start_date,
            end_date=end_date,
            user_id=user_id,
        )
        # Step 1: Extract unique user IDs and parent IDs
        unique_ids = {entry["user_id"] for entry in casino_user_details} | {
            entry["parent_id"] for entry in casino_user_details
        }

        # Step 2: Query accounts table for rates
        query = select(AccountModel.user_id, AccountModel.user_rate).where(
            AccountModel.user_id.in_(unique_ids)
        )

        result = await self.session.execute(query)
        rates_map = {
            str(row.user_id): float(row.user_rate or 0.0) for row in result.fetchall()
        }

        # Step 3: Calculate own_pnl and totals
        total_client_pnl = 0.0
        total_own_pnl = 0.0

        for entry in casino_user_details:
            user_id = entry["user_id"]
            parent_id = entry["parent_id"]

            # Fetch user_rate and parent_rate
            user_rate = rates_map.get(user_id, 0.0)
            parent_rate = rates_map.get(parent_id, 0.0)

            # Calculate own_pnl
            client_pnl = entry["client_pnl"]
            own_pnl = client_pnl * (user_rate - parent_rate)

            # Append own_pnl to the entry
            entry["own_pnl"] = round(own_pnl, 2)

            # Accumulate totals
            total_client_pnl += client_pnl
            total_own_pnl += own_pnl

        # Round totals
        total_client_pnl = round(total_client_pnl, 2)
        total_own_pnl = round(total_own_pnl, 2)
        # Build the paginated response
        return TotalCasinoPNLResponse(
            total_own_pnl=total_own_pnl, total_client_pnl=total_client_pnl
        )
