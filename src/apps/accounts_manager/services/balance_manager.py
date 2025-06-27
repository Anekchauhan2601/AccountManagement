import asyncio
import logging
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import and_, delete, func, null, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only
from tenacity import before_sleep_log, retry, stop_after_attempt, wait_exponential

from apps import AccountModel
from apps.account_statements.utils import round_to_two_decimal
from apps.accounts.constants import AccountsConstants
from apps.accounts.exceptions import (
    AccountBetsRecordNotFound,
    AccountSideAnnouncementFail,
    BasePointsSettingProcess,
    BetAmountNotReserved,
    BetLock,
    LossLimitReached,
    NotEnoughBalance,
    OngoingBetRecordNotFound,
    SettingProcess,
    UserNotFound,
)
from apps.accounts.models import (
    ManagersDownlineOngoingBetsModel,
    MarketsOfInterestModel,
    OngoingBetsMarketsBalanceModel,
    ReservedBetsBalancesModel,
    TransactionModel,
)
from apps.accounts.models.bets import AccountBetsModel, LiveAccountBookModel
from apps.accounts.schemas.response import (
    AvailableBalanceResponse,
    CasinoBalanceUpdateResponse,
)
from apps.accounts.types import TransactionType, Type
from apps.constants import (
    CasinoRequestType,
    MarketSourceTypes,
    RedisConfig,
    RedisKeyConfig,
)
from config import settings
from core.db import async_session, db_session, redis
from core.exceptions import BadRequestError, NotEnoughPermissions, UnauthorizedError
from core.external_service_client.userservice.client import UserServiceClient
from core.external_service_client.userservice.response import BaseUserResponse
from core.types import RoleType
from core.utils import logger
from core.utils.schemas.response import SuccessResponse

pool = ProcessPoolExecutor()
tasks = set()


class BalanceManagerService:
    """
    Service with methods to manage balance accounts.
    """

    def __init__(self, db: Annotated[AsyncSession, Depends(db_session)]) -> None:
        """
        Call method to inject db_session as a dependency.
        This method also calls a database connection which is injected here.

        :param db: an asynchronous database connection
        """
        self.session = db

    @staticmethod
    async def agent_books(user_rate, market_pnl, bettor_user_rate):
        rate = bettor_user_rate - user_rate
        upline_pnl = rate * market_pnl

        return upline_pnl, user_rate

    @staticmethod
    async def calculate_books(
        user_rate, market_pnl, upline_user_rate, bettor_user_rate
    ):
        rate = upline_user_rate - user_rate
        upline_pnl = rate * market_pnl
        return upline_pnl, user_rate

    async def calculate_exposure(self, account_id: UUID, amount: Decimal) -> int:
        """
        Calculate exposure for a given user and amount.

        :param account_id: UUID of the user.
        :param amount: The amount to calculate exposure for.
        """
        result = await self.session.scalar(
            select(func.sum(OngoingBetsMarketsBalanceModel.amount)).filter(
                OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                OngoingBetsMarketsBalanceModel.deleted_at.is_(null()),
            )
        )

        result_ = await self.session.scalar(
            select(func.sum(ReservedBetsBalancesModel.reserved_amount)).filter(
                ReservedBetsBalancesModel.bettor_id == account_id,
                ReservedBetsBalancesModel.expiration_date
                >= datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )

        balance_ = amount

        if result:
            balance_ = balance_ - result

        if result_:
            balance_ = balance_ - result_

        return balance_

    async def calculate_exposure_current_user(
        self, account_id: UUID, amount: Decimal
    ) -> int:
        """
        Calculate exposure for a given user and amount.

        :param account_id: UUID of the user.
        :param amount: The amount to calculate exposure for.
        """
        result = await self.session.scalar(
            select(func.sum(ManagersDownlineOngoingBetsModel.amount)).filter(
                ManagersDownlineOngoingBetsModel.manager_id == account_id,
                ManagersDownlineOngoingBetsModel.deleted_at.is_(null()),
            )
        )

        balance_ = amount
        if result:
            balance_ = balance_ - result

        return balance_

    @staticmethod
    async def add_manager_downline_ongoing_bets(
        bettor_id: UUID,
        market_id: str,
        total_market_reservation: Decimal,
        runner_id: int,
        market_pnl: Decimal,
        bettor_user_rate: Decimal,
        headers: dict,
    ) -> None:
        """
        Add or update the ongoing bets for the upline managers of a given bettor.
        """
        hierarchy_response = await UserServiceClient().get_upline_accounts(
            user_ids=[bettor_id], headers=headers
        )
        hierarchy_users = hierarchy_response.get("data")

        upline_accounts_ids = [
            user_.get("id") for user_ in hierarchy_users[0].get("upline_accounts")
        ]

        async with async_session() as session:
            async with session.begin():
                upline_users = await session.scalars(
                    select(AccountModel)
                    .where(
                        AccountModel.user_id.in_(upline_accounts_ids),
                        AccountModel.deleted_at.is_(null()),
                    )
                    .options(load_only(AccountModel.user_id, AccountModel.user_rate))
                )
                user_rates = {
                    account.user_id: account.user_rate for account in upline_users.all()
                }

                downline_ongoing_bets = await session.scalars(
                    select(ManagersDownlineOngoingBetsModel).where(
                        ManagersDownlineOngoingBetsModel.manager_id.in_(
                            upline_accounts_ids
                        ),
                        ManagersDownlineOngoingBetsModel.bettor_id == bettor_id,
                        ManagersDownlineOngoingBetsModel.market_id == market_id,
                        ManagersDownlineOngoingBetsModel.deleted_at.is_(None),
                    )
                )
                downline_ongoing_bets = downline_ongoing_bets.all()

                manager_ongoing_bets = []
                for id_ in upline_accounts_ids:
                    exists_ = 0
                    for _ in downline_ongoing_bets:
                        if _.manager_id == UUID(id_):
                            _.amount = total_market_reservation
                            exists_ = 1
                            break
                    if not exists_:
                        manager_ongoing_bets.append(id_)

                manager_ongoing_records = [
                    ManagersDownlineOngoingBetsModel.create(
                        bettor_id=bettor_id,
                        manager_id=id,
                        market_id=market_id,
                        amount=total_market_reservation,
                    )
                    for id in manager_ongoing_bets
                ]
                session.add_all(manager_ongoing_records)

                create_live_account_books = []
                client_book = total_market_reservation * bettor_user_rate
                rate = bettor_user_rate
                for upline_user in hierarchy_users[0].get("upline_accounts"):
                    upline_user_id = UUID(upline_user["id"])
                    upline_user_rate = user_rates.get(upline_user_id, Decimal(0))

                    if upline_user_rate is None:
                        logging.warning(
                            f"user_rate for upline user {upline_user['id']} is None, defaulting to 0"
                        )
                        upline_user_rate = Decimal(0)

                    own_book, user_rate = Decimal(0), Decimal(0)

                    match upline_user["role"]:
                        case RoleType.AGENT:
                            (own_book, user_rate) = (
                                await BalanceManagerService.agent_books(
                                    upline_user_rate, client_book, bettor_user_rate
                                )
                            )
                            rate = user_rate
                        case RoleType.MASTER:
                            (user_rate, own_book) = (
                                await BalanceManagerService.calculate_books(
                                    upline_user_rate,
                                    client_book,
                                    rate,
                                    bettor_user_rate,
                                )
                            )
                            rate = user_rate
                        case RoleType.SUPER_MASTER:
                            (user_rate, own_book) = (
                                await BalanceManagerService.calculate_books(
                                    upline_user_rate,
                                    client_book,
                                    rate,
                                    bettor_user_rate,
                                )
                            )
                            rate = user_rate
                        case RoleType.ADMIN:
                            (user_rate, own_book) = (
                                await BalanceManagerService.calculate_books(
                                    upline_user_rate,
                                    client_book,
                                    rate,
                                    bettor_user_rate,
                                )
                            )
                            rate = user_rate
                        case RoleType.SUPER_ADMIN:
                            (user_rate, own_book) = (
                                await BalanceManagerService.calculate_books(
                                    upline_user_rate,
                                    client_book,
                                    rate,
                                    bettor_user_rate,
                                )
                            )
                            rate = user_rate
                        case RoleType.GROUP_OWNER:
                            (user_rate, own_book) = (
                                await BalanceManagerService.calculate_books(
                                    upline_user_rate,
                                    client_book,
                                    rate,
                                    bettor_user_rate,
                                )
                            )
                            rate = user_rate
                        case RoleType.MANAGER:
                            (own_book, user_rate) = (
                                await BalanceManagerService.calculate_books(
                                    upline_user_rate,
                                    client_book,
                                    rate,
                                    bettor_user_rate,
                                )
                            )
                            rate = user_rate

                    existing_live_account_books = await session.scalars(
                        select(LiveAccountBookModel).where(
                            LiveAccountBookModel.account_id == upline_user_id,
                            LiveAccountBookModel.market_id == market_id,
                            LiveAccountBookModel.runner_id == runner_id,
                        )
                    )
                    existing_live_account_books = existing_live_account_books.all()

                    if existing_live_account_books:
                        for existing_book in existing_live_account_books:
                            if existing_book.account_id == upline_user_id:
                                existing_book.own_book += Decimal(
                                    round_to_two_decimal(own_book)
                                )
                                existing_book.client_book = Decimal(
                                    round_to_two_decimal(market_pnl)
                                )
                    else:
                        create_live_account_books.append(
                            LiveAccountBookModel.create(
                                account_id=upline_user_id,
                                runner_id=runner_id,
                                market_id=market_id,
                                own_book=Decimal(round_to_two_decimal(own_book)),
                                client_book=Decimal(round_to_two_decimal(client_book)),
                            )
                        )
                if create_live_account_books:
                    session.add_all(create_live_account_books)

                await session.commit()

        return None

    @staticmethod
    async def update_manager_partial_bets(
        bettor_id: UUID,
        market_id: str,
        updated_total_market_reservation: Decimal,
        headers: dict,
    ) -> None:
        """
        Add or update the ongoing bets for the upline managers of a given bettor.

        :param bettor_id: UUID of the bettor.
        :param market_id: The market ID for the bet.
        :param updated_total_market_reservation: The updated total market reservation amount.
        """
        hierarchy_response = await UserServiceClient().get_upline_accounts(
            user_ids=[bettor_id], headers=headers
        )
        hierarchy_users = hierarchy_response.get("data")

        upline_accounts_ids = [
            user_.get("id") for user_ in hierarchy_users[0].get("upline_accounts")
        ]

        async with async_session() as session:
            async with session.begin():
                await session.execute(
                    update(ManagersDownlineOngoingBetsModel)
                    .where(
                        ManagersDownlineOngoingBetsModel.manager_id.in_(
                            upline_accounts_ids
                        ),
                        ManagersDownlineOngoingBetsModel.bettor_id == bettor_id,
                        ManagersDownlineOngoingBetsModel.market_id == market_id,
                        ManagersDownlineOngoingBetsModel.deleted_at.is_(None),
                    )
                    .values(amount=updated_total_market_reservation)
                )

        return None

    async def update_bettor_balance(
        self,
        user: BaseUserResponse,
        account_id: UUID,
        original_reservation: Decimal,
        updated_reservation: Decimal,
        total_market_reservation: Decimal,
        bet_id: int,
        market_id: str,
        runner_id: int,
        market_source: MarketSourceTypes | None,
        request: Request,
    ) -> SuccessResponse:
        """
        Update the balance of a bettor after a reservation change.

        :param user: The user performing the action.
        :param account_id: UUID of the bettor's account.
        :param original_reservation: The original reservation amount.
        :param updated_reservation: The updated reservation amount.
        :param total_market_reservation: The total market reservation amount.
        :param bet_id: The ID of the bet.
        :param market_id: The market ID for the bet.
        :param runner_id: The ID of the runner in the bet.
        :param market_source: The source of the market.
        :return: SuccessResponse indicating the operation was successful.
        """

        try:
            request_headers = request.headers
            authorization = request_headers.get("Authorization")
            if not authorization:
                raise UnauthorizedError
            headers = {"Authorization": authorization}

            bettor = await self.session.scalar(
                select(AccountModel)
                .where(
                    AccountModel.user_id == account_id,
                    AccountModel.deleted_at.is_(null()),
                )
                .options(load_only(AccountModel.own_balance, AccountModel.user_rate))
            )

            if not bettor:
                raise UserNotFound

            if user.role != RoleType.BETTOR:
                raise NotEnoughPermissions

            reserved_bet_amount = await self.session.scalar(
                select(ReservedBetsBalancesModel)
                .where(
                    ReservedBetsBalancesModel.bettor_id == account_id,
                    ReservedBetsBalancesModel.reserved_amount
                    == round(original_reservation, AccountsConstants.ROUND_UP),
                    ReservedBetsBalancesModel.market_id == market_id,
                    ReservedBetsBalancesModel.expiration_date
                    >= datetime.now(timezone.utc).replace(tzinfo=None),
                )
                .order_by(ReservedBetsBalancesModel.expiration_date.asc())
            )

            if not reserved_bet_amount:
                raise BetAmountNotReserved

            await self.session.delete(reserved_bet_amount)

            ongoing_bet_market = await self.session.scalar(
                select(OngoingBetsMarketsBalanceModel).where(
                    OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                    OngoingBetsMarketsBalanceModel.market_id == market_id,
                    OngoingBetsMarketsBalanceModel.deleted_at.is_(None),
                )
            )
            logger.info(f"Ongoing Bet Market: {ongoing_bet_market}")

            if ongoing_bet_market:
                ongoing_bet_market.amount = round(
                    total_market_reservation, AccountsConstants.ROUND_UP
                )

            else:
                self.session.add(
                    OngoingBetsMarketsBalanceModel.create(
                        bettor_id=account_id,
                        market_id=market_id,
                        amount=round(
                            total_market_reservation, AccountsConstants.ROUND_UP
                        ),
                    )
                )

            account_bet = AccountBetsModel.create(
                user_id=account_id,
                bet_id=bet_id,
                amount=round(updated_reservation, AccountsConstants.ROUND_UP),
                is_bet_placed=True,
                market_id=market_id,
                market_source=market_source,
                runner_id=runner_id,
            )

            self.session.add(account_bet)

            existing_live_account_book = await self.session.scalar(
                select(LiveAccountBookModel).where(
                    LiveAccountBookModel.account_id == account_id,
                    LiveAccountBookModel.market_id == market_id,
                    LiveAccountBookModel.runner_id == runner_id,
                )
            )
            client_book = round(
                total_market_reservation * bettor.user_rate, AccountsConstants.ROUND_UP
            )
            if existing_live_account_book:
                existing_live_account_book.client_book = client_book
            else:
                self.session.add(
                    LiveAccountBookModel.create(
                        account_id=account_id,
                        market_id=market_id,
                        runner_id=runner_id,
                        own_book=0,
                        client_book=client_book,
                    )
                )

            result = await self.session.scalar(
                select(func.sum(OngoingBetsMarketsBalanceModel.amount)).filter(
                    OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                    OngoingBetsMarketsBalanceModel.market_id != market_id,
                    OngoingBetsMarketsBalanceModel.deleted_at.is_(null()),
                )
            )

            result_ = await self.session.scalar(
                select(func.sum(ReservedBetsBalancesModel.reserved_amount)).filter(
                    ReservedBetsBalancesModel.bettor_id == account_id
                )
            )

            balance_ = bettor.own_balance

            if result:
                balance_ = balance_ - result

            if result_:
                balance_ = balance_ - result_

            await redis.set(
                name=f"Balance-{account_id}",
                value=str(
                    round(
                        balance_ - total_market_reservation, AccountsConstants.ROUND_UP
                    )
                ),
            )

            future = asyncio.create_task(
                self.add_manager_downline_ongoing_bets(
                    account_id,
                    market_id,
                    round(total_market_reservation, AccountsConstants.ROUND_UP),
                    runner_id,
                    client_book,
                    bettor.user_rate,
                    headers,
                )
            )
            tasks.add(future)
            future.add_done_callback(lambda _: tasks.remove(_))

            return SuccessResponse()

        except Exception as e:
            logger.error(e, exc_info=True)
            raise AccountSideAnnouncementFail

    async def reserve_bets(
        self,
        account_id: UUID,
        market_id: str,
        reserved_amount: Decimal,
        new_market_exp: Decimal,
        reservation_time: Decimal,
        user: BaseUserResponse,
        market_source: MarketSourceTypes | None,
    ) -> SuccessResponse:
        """
        Reserve a bet amount for a bettor.

        :param account_id: UUID of the bettor's account.
        :param market_id: The market ID for the bet.
        :param reserved_amount: The amount to reserve.
        :param reservation_time: The reservation time in seconds.
        :param user: The user performing the action.
        :param market_source: The source of the market.
        :return: SuccessResponse indicating the operation was successful.
        """
        if user.role != RoleType.BETTOR:
            raise NotEnoughPermissions

        bet_lock_settlement = await redis.get(
            RedisKeyConfig.get_bet_lock_settlement_key(account_id)
        )
        if bet_lock_settlement:
            raise SettingProcess

        base_point_bet_lock_settlement = await redis.get(
            RedisKeyConfig.get_base_points_bet_lock_settlement_key(account_id)
        )
        if base_point_bet_lock_settlement:
            raise BasePointsSettingProcess

        if settings.BET_LOCK:
            bet_lock = await redis.get(RedisKeyConfig.get_bet_lock_key(account_id))

            if bet_lock:
                raise BetLock

        logger.info(
            f"reservation request received for {account_id}, market_id: {market_id}, "
            f"reserve_amount: {reserved_amount}, new_market_exp: {new_market_exp}"
        )

        account = await self.session.scalar(
            select(AccountModel)
            .where(AccountModel.user_id == account_id)
            .options(load_only(AccountModel.own_balance, AccountModel.loss_limit))
        )

        if not account:
            raise UserNotFound

        await self.session.execute(
            delete(ReservedBetsBalancesModel).where(
                ReservedBetsBalancesModel.expiration_date
                < datetime.now(timezone.utc).replace(tzinfo=None)
            )
        )

        ongoing_sum = await self.session.scalar(
            select(func.sum(OngoingBetsMarketsBalanceModel.amount)).filter(
                OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                OngoingBetsMarketsBalanceModel.deleted_at.is_(null()),
            )
        )

        bettor_market_exposure = await self.session.scalar(
            select(OngoingBetsMarketsBalanceModel)
            .options(load_only(OngoingBetsMarketsBalanceModel.amount))
            .where(
                OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                OngoingBetsMarketsBalanceModel.market_id == market_id,
            )
        )

        reserved_sum = await self.session.scalar(
            select(func.sum(ReservedBetsBalancesModel.reserved_amount)).filter(
                ReservedBetsBalancesModel.bettor_id == account_id
            )
        )

        bettor_own_balance = account.own_balance
        bettor_reserved_amount = reserved_amount

        if not bettor_market_exposure:
            bettor_market_exposure = 0
        else:
            bettor_market_exposure = bettor_market_exposure.amount

        if ongoing_sum:
            bettor_own_balance = bettor_own_balance - ongoing_sum
            bettor_reserved_amount = bettor_reserved_amount + ongoing_sum

        if reserved_sum:
            bettor_own_balance = bettor_own_balance - reserved_sum
            bettor_reserved_amount = bettor_reserved_amount + reserved_sum

        if round(reserved_amount, AccountsConstants.ROUND_UP) > round(
            bettor_own_balance, AccountsConstants.ROUND_UP
        ):
            raise NotEnoughBalance

        if round(bettor_own_balance, AccountsConstants.ROUND_UP) < 0:
            # here bettor_own_balance will take into consideration the original bettor balance - ongoing sum
            # this is also required if bettor has placed any Casino bets which are stored in ongoing bets table
            raise NotEnoughBalance

        loss_limit_ = 0 if account.loss_limit is None else account.loss_limit

        if (
            round(bettor_reserved_amount, AccountsConstants.ROUND_UP) > loss_limit_
            and loss_limit_ != 0
            and new_market_exp > bettor_market_exposure
        ):
            raise LossLimitReached

        stmt = (
            insert(MarketsOfInterestModel)
            .values(market_id=market_id, market_source=market_source)
            .on_conflict_do_nothing(index_elements=["market_id"])
        )
        await self.session.execute(stmt)

        self.session.add(
            ReservedBetsBalancesModel.create(
                bettor_id=account_id,
                market_id=market_id,
                reserved_amount=round(reserved_amount, AccountsConstants.ROUND_UP),
                expiration_date=datetime.now(timezone.utc).replace(tzinfo=None)
                + timedelta(seconds=float(reservation_time)),
            )
        )

        if (
            bettor_own_balance - reserved_amount < 0
            and new_market_exp < bettor_market_exposure
        ):
            reserved_amount = 0
            logger.info(
                f"new_market_exp: {new_market_exp}, bettor_market_exposure: {bettor_market_exposure} and "
                f"bettor_own_balance: {bettor_own_balance} - reserved_amount: {reserved_amount} = 0, "
                f"setting reserved explicitly to 0"
            )

        await redis.set(
            name=f"Balance-{account_id}",
            value=str(
                round(bettor_own_balance - reserved_amount, AccountsConstants.ROUND_UP)
            ),
        )

        if settings.BET_LOCK:
            await redis.set(
                name=RedisKeyConfig.get_bet_lock_key(account_id),
                value=str(account_id),
                ex=RedisConfig.EXPIRY_TIME.value,
            )

        return SuccessResponse()

    async def patch_bettor_bet_placement(
        self, account_id: UUID, bets_ids_amounts: dict
    ) -> SuccessResponse:
        """
        Update balance of bettor's account
        :param account_id: bettor account id
        :param bets_ids_amounts: bet ids and amounts
        :return: SuccessResponse
        """

        logger.info("start settlement")
        account_bets = []

        bettor = await self.session.scalar(
            select(AccountModel)
            .where(
                AccountModel.user_id == account_id, AccountModel.deleted_at.is_(null())
            )
            .options(load_only(AccountModel.user_id, AccountModel.own_balance))
        )

        if not bettor:
            raise UserNotFound

        for bet_id_amount in bets_ids_amounts:
            account_bets.append(
                AccountBetsModel.create(
                    user_id=account_id,
                    bet_id=bet_id_amount.get("bet_id"),
                    amount=round(
                        bet_id_amount.get("amount"), AccountsConstants.ROUND_UP
                    ),
                    market_id=bet_id_amount.get("market_id"),
                    market_source=bet_id_amount.get("market_source"),
                    is_bet_placed=True,
                    runner_id=bet_id_amount.get("runner_id"),
                )
            )

        self.session.add_all(account_bets)

        market_ids = {
            bet_id_amount.get("market_id"): bet_id_amount.get("total_exposure")
            for bet_id_amount in bets_ids_amounts
        }

        ongoing_balances = []
        for key, value in market_ids.items():
            ongoing_balances.append(
                {"market_id": key, "amount": value, "bettor_id": account_id}
            )

        stmt = insert(OngoingBetsMarketsBalanceModel).values(ongoing_balances)
        stmt = stmt.on_conflict_do_update(
            index_elements=["market_id", "bettor_id"],
            set_=dict(amount=stmt.excluded.amount),
        )
        await self.session.execute(stmt)

        _balance = await self.calculate_exposure(account_id, bettor.own_balance)

        await redis.set(
            name=f"Balance-{account_id}",
            value=str(round(_balance, AccountsConstants.ROUND_UP)),
        )

        return SuccessResponse()

    async def patch_manager_bet_placement(
        self, account_id: UUID, missing_manager_exposures: dict
    ) -> SuccessResponse:
        """
        Update balance of manager's account
        :param account_id: bettor account id
        :param missing_manager_exposures: bet ids and amounts
        :return: SuccessResponse
        """

        manager = await self.session.scalar(
            select(AccountModel)
            .where(
                AccountModel.user_id == account_id, AccountModel.deleted_at.is_(null())
            )
            .options(load_only(AccountModel.user_id))
        )

        if not manager:
            raise UserNotFound

        missing_manager_exposures = [
            {**data, "manager_id": account_id} for data in missing_manager_exposures
        ]

        stmt = insert(ManagersDownlineOngoingBetsModel).values(
            missing_manager_exposures
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["market_id", "bettor_id", "manager_id"],
            set_=dict(amount=stmt.excluded.amount),
            where=and_(ManagersDownlineOngoingBetsModel.amount != stmt.excluded.amount),
        )
        await self.session.execute(stmt)

        return SuccessResponse()

    async def get_available_balance(
        self, account_id: UUID, user: BaseUserResponse
    ) -> AvailableBalanceResponse:
        """
        Calculate and return the available balance for a given account.

        This method retrieves the account's own balance, subtracts the sum of ongoing bets
        and reserved bet amounts, and returns the remaining available balance.

        Args:
            account_id (UUID): The unique identifier of the account whose available balance
                               is to be calculated.
            user (BaseUserResponse) : User

        Returns:
            AvailableBalanceResponse: An object containing the available balance.

        Raises:
            UserNotFound: If the account with the given ID does not exist.
        """
        if user.role not in [RoleType.BETTOR, RoleType.API_INVOKER]:
            raise NotEnoughPermissions
        account = await self.session.scalar(
            select(AccountModel)
            .options(load_only(AccountModel.own_balance))
            .where(AccountModel.user_id == account_id)
        )
        if not account:
            raise UserNotFound

        available_balance = await redis.get(f"Balance-{account_id}")
        if available_balance is None:
            available_balance = await self.calculate_exposure(
                account_id, account.own_balance
            )

            await redis.set(
                name=f"Balance-{account_id}",
                value=str(round(available_balance, AccountsConstants.ROUND_UP)),
            )
        else:
            available_balance = Decimal(available_balance)
        return AvailableBalanceResponse(available_balance=available_balance)

    async def get_available_balance_current_user(
        self, user: BaseUserResponse, request: Request
    ) -> AvailableBalanceResponse:
        """
        Calculate and return the available balance for a given account.

        This method retrieves the account's own balance, subtracts the sum of ongoing bets
        and reserved bet amounts, and returns the remaining available balance.

        Args:
            account_id (UUID): The unique identifier of the account whose available balance
                               is to be calculated.
            user (BaseUserResponse) : User

        Returns:
            AvailableBalanceResponse: An object containing the available balance.

        Raises:
            UserNotFound: If the account with the given ID does not exist.
        """

        request_headers = request.headers
        authorization = request_headers.get("Authorization")
        if not authorization:
            raise UnauthorizedError
        headers = {"Authorization": authorization}

        if user.role in [RoleType.EMPLOYEE, RoleType.OPERATOR]:
            upline_accounts = await UserServiceClient().get_upline_accounts(
                user_ids=[user.id], headers=headers
            )
            user_id = upline_accounts["data"][0]["upline_accounts"][0]["id"]
        else:
            user_id = user.id
        account = await self.session.scalar(
            select(AccountModel)
            .options(load_only(AccountModel.own_balance, AccountModel.base_points))
            .where(AccountModel.user_id == user_id)
        )
        if not account:
            raise UserNotFound

        available_balance = await self.calculate_exposure(user_id, account.own_balance)
        available_balance = round(available_balance, 2)

        return AvailableBalanceResponse(
            available_balance=available_balance, base_points=float(account.base_points)
        )

    async def get_parent_balance(
        self, user: BaseUserResponse
    ) -> AvailableBalanceResponse:
        """
        Calculate and return the available balance for a parent account.

        This method retrieves the account's own balance, subtracts the sum of ongoing bets
        and reserved bet amounts, and returns the remaining available balance.

        Args:
            account_id (UUID): The unique identifier of the account whose available balance
                               is to be calculated.
            user (BaseUserResponse) : User

        Returns:
            AvailableBalanceResponse: An object containing the available balance.

        Raises:
            UserNotFound: If the account with the given ID does not exist.
        """
        account = await self.session.scalar(
            select(AccountModel)
            .options(load_only(AccountModel.own_balance))
            .where(AccountModel.user_id == user.parent_user.id)
        )
        if not account:
            raise UserNotFound

        available_balance = 0
        if account.own_balance:
            available_balance = round(account.own_balance, 2)

        return AvailableBalanceResponse(available_balance=available_balance)

    async def update_partial_bet(
        self,
        account_id: UUID,
        updated_amount: Decimal,
        updated_total_market_reservation: Decimal,
        bet_id: int,
        market_id: str,
        user: BaseUserResponse,
        request: Request,
    ) -> SuccessResponse:
        """
        Update partial balance of bettor's account
        :param user: User
        :param account_id: Account ID
        :param updated_amount: Updated Account
        :param updated_total_market_reservation: Updated Market Reservation
        :param bet_id: Bet ID
        :param market_id: Market ID
        :return:
        """
        request_headers = request.headers
        authorization = request_headers.get("Authorization")
        if not authorization:
            raise UnauthorizedError
        headers = {"Authorization": authorization}

        bettor = await self.session.scalar(
            select(AccountModel)
            .options(load_only(AccountModel.own_balance))
            .where(
                AccountModel.user_id == account_id, AccountModel.deleted_at.is_(null())
            )
        )

        if not bettor:
            raise UserNotFound

        if user.role != RoleType.BETTOR and user.role != RoleType.API_INVOKER:
            raise NotEnoughPermissions

        bet = await self.session.scalar(
            select(AccountBetsModel)
            .options(load_only(AccountBetsModel.bet_id))
            .where(AccountBetsModel.bet_id == bet_id)
        )

        if not bet:
            raise AccountBetsRecordNotFound

        bet.amount = round(updated_amount, AccountsConstants.ROUND_UP)

        ongoing_bet = await self.session.scalar(
            select(OngoingBetsMarketsBalanceModel)
            .options(load_only(OngoingBetsMarketsBalanceModel.amount))
            .where(
                OngoingBetsMarketsBalanceModel.market_id == market_id,
                OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                OngoingBetsMarketsBalanceModel.deleted_at.is_(None),
            )
        )

        if not ongoing_bet:
            raise OngoingBetRecordNotFound

        previous_exposure = ongoing_bet.amount

        ongoing_bet.amount = round(
            updated_total_market_reservation, AccountsConstants.ROUND_UP
        )

        balance = await redis.get(f"Balance-{account_id}")

        if balance is None:
            available_balance = await self.calculate_exposure(
                account_id, bettor.own_balance
            )

            await redis.set(
                name=f"Balance-{account_id}",
                value=str(round(available_balance, AccountsConstants.ROUND_UP)),
            )

        else:
            await redis.set(
                name=f"Balance-{account_id}",
                value=str(
                    round(
                        Decimal(balance)
                        + Decimal(previous_exposure)
                        - Decimal(updated_total_market_reservation),
                        AccountsConstants.ROUND_UP,
                    )
                ),
            )

        future = asyncio.create_task(
            self.update_manager_partial_bets(
                account_id,
                market_id,
                round(updated_total_market_reservation, AccountsConstants.ROUND_UP),
                headers,
            )
        )
        tasks.add(future)
        future.add_done_callback(lambda _: tasks.remove(_))

        return SuccessResponse()

    async def unreserve_amount(
        self,
        account_id: UUID,
        original_reservation: Decimal,
        user: BaseUserResponse,
        market_id: str,
    ) -> SuccessResponse:
        """
        Unreserve amount
        :param account_id: Account ID
        :param original_reservation: Original Reservation Amount
        :param user: User
        :param market_id: Market ID
        :return:
        """

        await self.process_unreservation(
            account_id, original_reservation, user, market_id
        )
        return SuccessResponse()

    @retry(
        before_sleep=before_sleep_log(logger, log_level=logging.WARNING),
        wait=wait_exponential(min=timedelta(seconds=4), max=timedelta(seconds=10)),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    async def process_unreservation(
        self,
        account_id: UUID,
        original_reservation: Decimal,
        user: BaseUserResponse,
        market_id: str,
    ):
        try:

            bettor = await self.session.scalar(
                select(AccountModel)
                .where(
                    AccountModel.user_id == account_id,
                    AccountModel.deleted_at.is_(null()),
                )
                .options(load_only(AccountModel.own_balance))
            )

            if not bettor:
                raise UserNotFound

            if user.role != RoleType.BETTOR:
                raise NotEnoughPermissions

            await self.session.execute(
                delete(ReservedBetsBalancesModel).where(
                    ReservedBetsBalancesModel.expiration_date
                    < datetime.now(timezone.utc).replace(tzinfo=None)
                )
            )

            reserved_bet_amount = await self.session.scalar(
                select(ReservedBetsBalancesModel)
                .where(
                    ReservedBetsBalancesModel.bettor_id == account_id,
                    ReservedBetsBalancesModel.reserved_amount
                    == round(original_reservation, AccountsConstants.ROUND_UP),
                    ReservedBetsBalancesModel.market_id == market_id,
                    ReservedBetsBalancesModel.expiration_date
                    >= datetime.now(timezone.utc).replace(tzinfo=None),
                )
                .order_by(ReservedBetsBalancesModel.expiration_date.asc())
                .limit(1)
            )

            if reserved_bet_amount:
                await self.session.delete(reserved_bet_amount)

            available_balance = await self.calculate_exposure(
                account_id, bettor.own_balance
            )

            await redis.set(
                name=f"Balance-{account_id}",
                value=str(round(available_balance, AccountsConstants.ROUND_UP)),
            )
        except Exception as e:
            logger.error(f"Error in unreserve_amount for {account_id}: {e}")
            raise e

    async def handle_casino_balance_update(
        self,
        user: BaseUserResponse,
        account_id: UUID,
        parent_account_id: str,
        signed_amount: float,
        request_type: CasinoRequestType,
        transaction_ref: str,
        transaction_comment: str,
        request: Request,
        placed_at: datetime | None = None,
    ) -> CasinoBalanceUpdateResponse:
        """
        Update the balance of better and add associated transactions for Casino
        bet request, result request and rollback request

        :param user: The user performing the action.
        :param account_id: UUID of the bettor's account.
        :param parent_account_id: UUID of the parent account.
        :param signed_amount: Credit or debit amount, can be negative
        :param request_type: Type of Casino request, one of `CasinoRequestType`
        :param transaction_ref: Casino transaction reference id for this request
        :return: CasinoBalanceUpdateResponse indicating the operation was successful.
        """

        lock_key = f"casino-balance-update-lock-{account_id}"
        lock_timeout = 10
        lock_acquired = await redis.set(lock_key, "locked", nx=True, ex=lock_timeout)
        if not lock_acquired:
            raise BadRequestError(
                message=f"existing casino balance update transaction in place - {lock_key}"
            )
        try:
            request_headers = request.headers
            authorization = request_headers.get("Authorization")
            if not authorization:
                raise UnauthorizedError
            headers = {"Authorization": authorization}

            bettor = await self.session.scalar(
                select(AccountModel)
                .where(
                    AccountModel.user_id == account_id,
                    AccountModel.deleted_at.is_(null()),
                )
                .options(load_only(AccountModel.own_balance))
                .with_for_update()
            )
            if not bettor:
                raise UserNotFound

            parent = await self.session.scalar(
                select(AccountModel).where(
                    AccountModel.user_id == parent_account_id,
                    AccountModel.deleted_at.is_(null()),
                )
            )
            match request_type:
                case CasinoRequestType.BET_REQUEST:
                    effective_bettor_balance = -(abs(signed_amount))
                    transaction_type = TransactionType.DEBIT
                case CasinoRequestType.RESULT_REQUEST:
                    effective_bettor_balance = abs(signed_amount)
                    transaction_type = TransactionType.CREDIT
                case _:
                    effective_bettor_balance = signed_amount
                    transaction_type = (
                        TransactionType.CREDIT
                        if signed_amount > 0
                        else TransactionType.DEBIT
                    )

            if transaction_type == TransactionType.DEBIT:
                from_user = bettor
                to_user = parent
                to_user_balance = to_user.own_balance
                from_user_balance = from_user.own_balance
            if transaction_type == TransactionType.CREDIT:
                from_user = parent
                to_user = bettor
                to_user_balance = to_user.own_balance
                from_user_balance = from_user.own_balance

            from_user_after_balance = from_user_balance - Decimal(abs(signed_amount))
            to_user_after_balance = to_user_balance + Decimal(abs(signed_amount))
            transaction = TransactionModel.create(
                to_user_id=to_user.user_id,
                to_user_previous_balance=round(
                    to_user_balance, AccountsConstants.ROUND_UP
                ),
                to_user_after_balance=round(
                    to_user_after_balance, AccountsConstants.ROUND_UP
                ),
                amount=effective_bettor_balance,
                type=transaction_type,
                comments=transaction_comment,
                ref_id=transaction_ref,
                action_by=account_id,
                from_user_id=from_user.user_id,
                from_user_previous_balance=round(
                    from_user_balance, AccountsConstants.ROUND_UP
                ),
                from_user_after_balance=round(
                    from_user_after_balance, AccountsConstants.ROUND_UP
                ),
                transaction_type=Type.CASINO,
                result=transaction_ref,
                placed_at=placed_at,
            )
            self.session.add(transaction)

            own_balance = bettor.own_balance
            updated_own_balance = own_balance + Decimal(effective_bettor_balance)
            bettor.own_balance = updated_own_balance

            upline_accounts_response = await UserServiceClient().get_upline_accounts(
                user_ids=[account_id], headers=headers
            )
            upline_accounts_list = upline_accounts_response.get("data", [])
            upline_accounts_data = {}
            if upline_accounts_list:
                upline_accounts_data = upline_accounts_list[0] or {}
            upline_accounts_objs = upline_accounts_data.get("upline_accounts", [])
            upline_account_ids = [acc["id"] for acc in upline_accounts_objs]
            results = await self.session.scalars(
                select(AccountModel).where(
                    AccountModel.user_id.in_(upline_account_ids),
                    AccountModel.deleted_at.is_(null()),
                )
            )
            upline_accounts = results.all()
            for upline_account in upline_accounts:
                _downline_balance = upline_account.downline_balance
                upline_account.downline_balance = _downline_balance + Decimal(
                    effective_bettor_balance
                )

            updated_own_balance = await self.calculate_exposure(
                account_id, updated_own_balance
            )

            await redis.set(
                name=f"Balance-{account_id}",
                value=str(round(updated_own_balance, AccountsConstants.ROUND_UP)),
            )

            return CasinoBalanceUpdateResponse(
                transaction_id=str(transaction.id),
                available_balance=updated_own_balance,
            )
        except Exception:
            raise
        finally:
            await redis.delete(lock_key)

    async def update_casino_bets_exposure(
        self, account_id: UUID, new_exposure: Decimal, market_id: str, request: Request
    ) -> SuccessResponse:
        """
        Update the balance of a bettor after a Casino exposure change.

        :param account_id: UUID of the bettor's account.
        :param new_exposure: The new market exposure amount.
        :param market_id: The market ID for the bet - formatted as user_id + round_id.
        :return: SuccessResponse indicating the operation was successful.
        """
        request_headers = request.headers
        authorization = request_headers.get("Authorization")
        if not authorization:
            raise UnauthorizedError
        headers = {"Authorization": authorization}

        bettor = await self.session.scalar(
            select(AccountModel)
            .where(
                AccountModel.user_id == account_id, AccountModel.deleted_at.is_(null())
            )
            .options(load_only(AccountModel.own_balance, AccountModel.user_rate))
        )

        if not bettor:
            raise UserNotFound

        await self.session.execute(
            delete(ReservedBetsBalancesModel).where(
                ReservedBetsBalancesModel.expiration_date
                < datetime.now(timezone.utc).replace(tzinfo=None)
            )
        )
        balance_ = bettor.own_balance
        if not new_exposure:
            # remove the previous exposure for this account bet for this bettor and uplines
            await self.session.execute(
                delete(OngoingBetsMarketsBalanceModel).where(
                    OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                    OngoingBetsMarketsBalanceModel.market_id == market_id,
                )
            )
            await self.session.execute(
                delete(ManagersDownlineOngoingBetsModel).where(
                    ManagersDownlineOngoingBetsModel.bettor_id == account_id,
                    ManagersDownlineOngoingBetsModel.market_id == market_id,
                    ManagersDownlineOngoingBetsModel.deleted_at.is_(None),
                )
            )
            _balance = await self.calculate_exposure(account_id, balance_)
            await redis.set(
                name=f"Balance-{account_id}",
                value=str(round(balance_, AccountsConstants.ROUND_UP)),
            )
            logger.info(
                f"Updated casino bet exposure of {new_exposure} (Removed exposure) for bettor: {account_id} and market {market_id}"
            )
            return SuccessResponse(message="Exposure updated successfully")

        if round(new_exposure, AccountsConstants.ROUND_UP) > round(
            balance_, AccountsConstants.ROUND_UP
        ):
            raise NotEnoughBalance

        stmt = (
            insert(MarketsOfInterestModel)
            .values(market_id=market_id, market_source=MarketSourceTypes.CASINO)
            .on_conflict_do_nothing(index_elements=["market_id"])
        )
        await self.session.execute(stmt)

        ongoing_bet_market = await self.session.scalar(
            select(OngoingBetsMarketsBalanceModel).where(
                OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                OngoingBetsMarketsBalanceModel.market_id == market_id,
                OngoingBetsMarketsBalanceModel.deleted_at.is_(None),
            )
        )
        total_exposure = new_exposure

        if ongoing_bet_market:
            current_ongoing_amount = ongoing_bet_market.amount or 0
            total_exposure = round(
                current_ongoing_amount + new_exposure, AccountsConstants.ROUND_UP
            )
            ongoing_bet_market.amount = total_exposure

        else:
            self.session.add(
                OngoingBetsMarketsBalanceModel.create(
                    bettor_id=account_id,
                    market_id=market_id,
                    amount=round(new_exposure, AccountsConstants.ROUND_UP),
                )
            )

        result = await self.session.scalar(
            select(func.sum(OngoingBetsMarketsBalanceModel.amount)).filter(
                OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                OngoingBetsMarketsBalanceModel.market_id != market_id,
                OngoingBetsMarketsBalanceModel.deleted_at.is_(null()),
            )
        )
        logger.info(
            f"Casino bets exposure - ongoing bets result = {result} for market {market_id}"
        )

        result_ = await self.session.scalar(
            select(func.sum(ReservedBetsBalancesModel.reserved_amount)).filter(
                ReservedBetsBalancesModel.bettor_id == account_id
            )
        )
        logger.info(
            f"Casino bets exposure - reserved bets balance = {result_} for market {market_id}"
        )

        if result:
            balance_ = balance_ - result

        if result_:
            balance_ = balance_ - result_

        updated_balance = round(balance_ - total_exposure, AccountsConstants.ROUND_UP)
        if updated_balance < 0:
            raise NotEnoughBalance

        await redis.set(name=f"Balance-{account_id}", value=str(updated_balance))

        future = asyncio.create_task(
            self.add_update_manager_downline_ongoing_casino_bets(
                account_id,
                market_id,
                round(new_exposure, AccountsConstants.ROUND_UP),
                headers,
            )
        )
        tasks.add(future)
        future.add_done_callback(lambda _: tasks.remove(_))
        logger.info(
            f"Updated casino bet exposure of {new_exposure} for bettor: {account_id} and market {market_id} - total exposure = {total_exposure}"
        )
        return SuccessResponse(message="Exposure updated successfully")

    @staticmethod
    async def add_update_manager_downline_ongoing_casino_bets(
        bettor_id: UUID, market_id: str, total_exposure: Decimal, headers: dict
    ) -> None:
        """
        Add or update the ongoing Casino bets for the upline managers of a given bettor.
        """
        hierarchy_response = await UserServiceClient().get_upline_accounts(
            user_ids=[bettor_id], headers=headers
        )
        hierarchy_users = hierarchy_response.get("data")
        if not hierarchy_users:
            return
        upline_accounts_ids = [
            user_.get("id") for user_ in hierarchy_users[0].get("upline_accounts")
        ]

        async with async_session() as session:
            async with session.begin():
                downline_ongoing_bets = await session.scalars(
                    select(ManagersDownlineOngoingBetsModel).where(
                        ManagersDownlineOngoingBetsModel.manager_id.in_(
                            upline_accounts_ids
                        ),
                        ManagersDownlineOngoingBetsModel.bettor_id == bettor_id,
                        ManagersDownlineOngoingBetsModel.market_id == market_id,
                        ManagersDownlineOngoingBetsModel.deleted_at.is_(None),
                    )
                )
                downline_ongoing_bets = downline_ongoing_bets.all()

                manager_ongoing_bets = []
                for id_ in upline_accounts_ids:
                    exists_ = 0
                    for _ in downline_ongoing_bets:
                        if _.manager_id == UUID(id_):
                            current_amount = _.amount or 0
                            _.amount = current_amount + total_exposure
                            exists_ = 1
                            break
                    if not exists_:
                        manager_ongoing_bets.append(id_)

                manager_ongoing_records = [
                    ManagersDownlineOngoingBetsModel.create(
                        bettor_id=bettor_id,
                        manager_id=id,
                        market_id=market_id,
                        amount=total_exposure,
                    )
                    for id in manager_ongoing_bets
                ]
                session.add_all(manager_ongoing_records)
                await session.commit()
        return None
