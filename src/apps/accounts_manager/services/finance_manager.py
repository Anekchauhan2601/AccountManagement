from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy import func, null, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from apps import AccountModel
from apps.accounts.constants import AccountsConstants
from apps.accounts.exceptions import InvalidLossLimit, LossLimitMinError, UserNotFound
from apps.accounts.models import (
    ManagersDownlineOngoingBetsModel,
    OngoingBetsMarketsBalanceModel,
)
from apps.accounts.schemas.response import AccountDetailsResponse
from apps.constants import BettorLossLimitConstants
from core.db import db_session
from core.types import RoleType


class FinanceManagerService:
    """
    Service with methods to manage finance related operations.
    """

    def __init__(self, db: Annotated[AsyncSession, Depends(db_session)]) -> None:
        """
        Call method to inject db_session as a dependency.
        This method also calls a database connection which is injected here.

        :param db: an asynchronous database connection
        """
        self.session = db

    async def get_finance_details(self, account_id: UUID, role_: str) -> AccountModel:
        """
        Get Account Details
        :param account_id: Account ID
        :return: Account Model Instance
        """

        account = await self.session.scalar(
            select(AccountModel)
            .options(load_only(AccountModel.loss_limit, AccountModel.commission))
            .where(AccountModel.user_id == account_id)
        )
        if not account:
            raise UserNotFound

        if role_ == RoleType.BETTOR:
            exposure_ = await self.session.scalar(
                select(func.sum(OngoingBetsMarketsBalanceModel.amount)).filter(
                    OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                    OngoingBetsMarketsBalanceModel.deleted_at.is_(null()),
                )
            )
        else:
            exposure_ = await self.session.scalar(
                select(func.sum(ManagersDownlineOngoingBetsModel.amount)).filter(
                    ManagersDownlineOngoingBetsModel.manager_id == account_id,
                    ManagersDownlineOngoingBetsModel.deleted_at.is_(null()),
                )
            )

        account.exposure = 0 if not exposure_ else exposure_
        return AccountDetailsResponse(**account.__dict__)

    async def update_finance_details(
        self, account_id: UUID, loss_limit: float, role_: str
    ) -> AccountDetailsResponse:
        """
        Update Loss Limit
        :param account_id: Account ID
        :return: SuccessResponse
        """
        loss_limit = round(loss_limit, AccountsConstants.ROUND_UP)

        if role_ == RoleType.BETTOR:
            if loss_limit < BettorLossLimitConstants.MIN_LENGTH.value:
                raise LossLimitMinError  # Raise an error if the limit is negative

        account = await self.session.scalar(
            select(AccountModel)
            .options(load_only(AccountModel.loss_limit, AccountModel.commission))
            .where(AccountModel.user_id == account_id)
        )
        if not account:
            raise UserNotFound

        if role_ == RoleType.BETTOR:
            exposure_ = await self.session.scalar(
                select(func.sum(OngoingBetsMarketsBalanceModel.amount)).filter(
                    OngoingBetsMarketsBalanceModel.bettor_id == account_id,
                    OngoingBetsMarketsBalanceModel.deleted_at.is_(null()),
                )
            )
            if loss_limit != 0 and exposure_ and loss_limit < exposure_:
                raise InvalidLossLimit
        else:
            exposure_ = await self.session.scalar(
                select(func.sum(ManagersDownlineOngoingBetsModel.amount)).filter(
                    ManagersDownlineOngoingBetsModel.manager_id == account_id,
                    ManagersDownlineOngoingBetsModel.deleted_at.is_(null()),
                )
            )
            if exposure_ and loss_limit < exposure_:
                raise InvalidLossLimit

        # Update the account's loss limit
        account.loss_limit = loss_limit

        return AccountDetailsResponse(
            exposure=0 if exposure_ is None else exposure_,
            commission=account.commission,
            loss_limit=loss_limit,
        )
