import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import Header
from sqlalchemy import func, null, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps import AccountModel
from apps.account_statements.utils import get_ref_id_with_role, round_to_two_decimal
from apps.accounts.constants import (
    AccountsConstants,
    BankingErrorMessage,
    UserErrorMessage,
)
from apps.accounts.exceptions import (
    AmountInvalid,
    BasePointLimitExceeded,
    ExcessPermissionAssigned,
    NoRecordsFound,
    UserNotFound,
)
from apps.accounts.models import (
    ManagersDownlineOngoingBetsModel,
    OngoingBetsMarketsBalanceModel,
    ReservedBetsBalancesModel,
    TransactionModel,
)
from apps.accounts.types import BasePointRequestType, TransactionType, Type
from apps.accounts.utils import (
    calculate_profit_and_loss,
    change_datetime_formate,
    get_downline_roles,
)
from apps.constants import RedisConfig, RedisKeyConfig, SuccessMessage
from core.constants import ErrorMessage
from core.db import async_session, redis
from core.exceptions import ChildDepositWithdraw, ChildSettlement, UnauthorizedError
from core.external_service_client.userservice.client import UserServiceClient
from core.external_service_client.userservice.response import BaseUserResponse
from core.types import RoleType
from core.utils import logger
from core.utils.schemas.response import SuccessResponse

tasks = set()


class TransactionManagerService:
    """
    Service with methods to manage transaction for banking.
    """

    @staticmethod
    async def compute_exposure(session: AsyncSession, user_id: UUID, amount: Decimal):
        result = await session.scalar(
            select(func.sum(OngoingBetsMarketsBalanceModel.amount)).filter(
                OngoingBetsMarketsBalanceModel.bettor_id == user_id,
                OngoingBetsMarketsBalanceModel.deleted_at.is_(null()),
            )
        )

        result_ = await session.scalar(
            select(func.sum(ReservedBetsBalancesModel.reserved_amount)).filter(
                ReservedBetsBalancesModel.bettor_id == user_id,
                ReservedBetsBalancesModel.expiration_date
                >= datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )

        balance_ = amount

        if result:
            balance_ = Decimal(balance_) - result

        if result_:
            balance_ = Decimal(balance_) - result_

        return balance_

    @staticmethod
    async def get_exposure(session, user_id: UUID):
        ongoing_sum = await session.scalar(
            select(func.sum(OngoingBetsMarketsBalanceModel.amount)).filter(
                OngoingBetsMarketsBalanceModel.bettor_id == user_id,
                OngoingBetsMarketsBalanceModel.deleted_at.is_(null()),
            )
        )

        reservation_sum = await session.scalar(
            select(func.sum(ReservedBetsBalancesModel.reserved_amount)).filter(
                ReservedBetsBalancesModel.bettor_id == user_id,
                ReservedBetsBalancesModel.expiration_date
                >= datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )

        return ongoing_sum, reservation_sum

    async def update_points(
        self,
        to_user_id: UUID,
        current_user: BaseUserResponse,
        amount: float,
        headers: Header,
        base_point_type: str,
        remarks: str | None = None,
    ) -> SuccessResponse:
        """
        Allocate points to child user's account.

        Args:
            to_user_id (UUID): The ID of the account to which points will be allocated.
            current_user (BaseUserResponse): Information about the user to whom points will be allocated.
            amount (float): The amount of points to allocate.
            headers (Header): HTTP headers containing additional metadata.

        Returns:
            SuccessResponse: A response indicating the success of the point allocation.
        """
        async with async_session() as session:
            async with session.begin():
                authorization = headers.get("Authorization")
                user_agent = headers.get("User-Agent")
                ip_header = headers.get("X-Forwarded-For")
                if not authorization:
                    logger.error("Unauthorized access attempt detected.")
                    raise UnauthorizedError
                headers = {"Authorization": authorization}

                ip_headers = {
                    "X-Forwarded-For": ip_header,
                    "User-Agent": user_agent,
                    "Authorization": authorization,
                }

                child_user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == to_user_id)
                )
                if not child_user:
                    logger.error(f"Child user not found: {to_user_id}")
                    raise UserNotFound

                child_user_ = await UserServiceClient().get_user_by_id(
                    user_id=to_user_id, headers=headers
                )
                if child_user and child_user_.get("data")["deposit_withdrawal_lock"]:
                    logger.error(f"Deposit/Withdrawal locked for user: {to_user_id}")
                    raise ChildDepositWithdraw
                if not child_user_:
                    raise UserNotFound

                parent_user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == current_user.id)
                )
                if not parent_user:
                    logger.error(f"Parent user not found: {current_user.id}")
                    raise UserNotFound

                parent_user_role = current_user.role
                child_user_role = child_user_.get("data").get("role")

                if (
                    child_user_role == RoleType.EMPLOYEE
                    or child_user_role == RoleType.OPERATOR
                ):
                    logger.error(
                        f"Excess Permission Assigned for Child User Role: {child_user_role}"
                    )
                    raise ExcessPermissionAssigned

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
                            != str(current_user.id)
                        ):
                            logger.error(
                                f"For Parent User Role: {parent_user_role}, Child User Role: {child_user_role}, Parent User Downline Role: {parent_user_downline_role}"
                            )
                            raise ExcessPermissionAssigned

                    case RoleType.EMPLOYEE | RoleType.OPERATOR:
                        parent_user = await session.scalar(
                            select(AccountModel).where(
                                AccountModel.user_id == current_user.parent_user.id
                            )
                        )

                        is_associated = (
                            await UserServiceClient().check_association_account(
                                child_user_id=to_user_id, headers=headers
                            )
                        )

                        if not is_associated.get("data").get("is_associated"):
                            logger.error(
                                f"For Parent User Role: {parent_user_role} Excess Permission Assigned: {is_associated.get('data')}"
                            )
                            raise ExcessPermissionAssigned

                        parent_user_downline_role = get_downline_roles(
                            current_user.parent_user.role
                        )

                        if child_user_role not in parent_user_downline_role:
                            logger.error(
                                f"For Parent User Role: {parent_user_role}, Child User Role: {child_user_role}, Parent User Downline Role: {parent_user_downline_role}"
                            )
                            raise ExcessPermissionAssigned

                    case RoleType.GROUP_OWNER:
                        if child_user_role != RoleType.SUPER_ADMIN:
                            raise ExcessPermissionAssigned

                        is_associated = (
                            await UserServiceClient().check_association_account(
                                child_user_id=to_user_id, headers=headers
                            )
                        )

                        if not is_associated.get("data").get("is_associated"):
                            logger.error(
                                f"For Parent User Role: {parent_user_role} Excess Permission Assigned: {is_associated.get('data')}"
                            )
                            raise ExcessPermissionAssigned

                    case RoleType.MANAGER:
                        if child_user_role not in [
                            RoleType.SUPER_ADMIN,
                            RoleType.GROUP_OWNER,
                        ]:
                            logger.error(
                                f"For Parent User Role: {parent_user_role} , Child User Role: {child_user_role}"
                            )
                            raise ExcessPermissionAssigned

                if base_point_type == BasePointRequestType.Credit and (
                    amount > parent_user.base_points or amount > parent_user.own_balance
                ):
                    logger.error(
                        f"Base Points Limit Exceeded : Amount: {amount}, Base Points : {parent_user.base_points}, Own Balance: {parent_user.own_balance}, Parent User: {parent_user.user_id}, Child User: {child_user.user_id}"
                    )
                    raise BasePointLimitExceeded

                if base_point_type == BasePointRequestType.Withdraw:
                    child_base_points = float(child_user.base_points)
                    child_own_balance = float(child_user.own_balance)
                    if child_user_role == RoleType.BETTOR:
                        ongoing_sum, reservation_sum = await self.get_exposure(
                            session, to_user_id
                        )

                        if ongoing_sum:
                            child_base_points = Decimal(child_base_points) - ongoing_sum
                            child_own_balance = Decimal(child_own_balance) - ongoing_sum

                        if reservation_sum:
                            child_base_points = (
                                Decimal(child_base_points) - reservation_sum
                            )
                            child_own_balance = (
                                Decimal(child_own_balance) - reservation_sum
                            )

                    if amount > child_base_points or amount > child_own_balance:
                        logger.error(
                            f"Amount Transfer is Invalid : Amount: {amount}, Child Base Points : {child_base_points}, Child Own Balance: {child_own_balance}, Parent User: {parent_user.user_id}, Child User: {child_user.user_id}"
                        )
                        raise AmountInvalid

                # calculation for parent account related change in the own-pints, down-line-points
                if base_point_type == BasePointRequestType.Withdraw:
                    from_user_previous_balance = float(child_user.own_balance)
                    from_user_after_balance = from_user_previous_balance - amount
                    parent_user.downline_balance = (
                        float(parent_user.downline_balance) - amount
                    )
                    child_user.base_points = float(child_user.base_points) - amount
                    to_user_previous_balance = float(parent_user.own_balance)
                    to_user_after_balance = to_user_previous_balance + amount
                    child_user.own_balance = float(child_user.own_balance) - amount
                    parent_user.own_balance = float(parent_user.own_balance) + amount
                else:
                    from_user_previous_balance = float(parent_user.own_balance)
                    from_user_after_balance = from_user_previous_balance - amount
                    parent_user.own_balance = float(parent_user.own_balance) - amount
                    parent_user.downline_balance = (
                        float(parent_user.downline_balance) + amount
                    )
                    child_user.base_points = float(child_user.base_points) + amount
                    to_user_previous_balance = float(child_user.own_balance)
                    to_user_after_balance = to_user_previous_balance + amount
                    child_user.own_balance = float(child_user.own_balance) + amount

                if child_user_role == RoleType.BETTOR:
                    balance_ = await redis.get(f"Balance-{to_user_id}")

                    if balance_ is not None:
                        if base_point_type == BasePointRequestType.Withdraw:
                            new_balance_ = str(
                                round(
                                    Decimal(balance_) - Decimal(amount),
                                    AccountsConstants.ROUND_UP,
                                )
                            )
                        else:
                            new_balance_ = str(
                                round(
                                    Decimal(balance_) + Decimal(amount),
                                    AccountsConstants.ROUND_UP,
                                )
                            )
                        await redis.set(
                            name=f"Balance-{to_user_id}", value=new_balance_
                        )

                    else:
                        balance_ = await self.compute_exposure(
                            session, user_id=to_user_id, amount=to_user_after_balance
                        )

                        await redis.set(
                            name=f"Balance-{to_user_id}",
                            value=str(round(balance_, AccountsConstants.ROUND_UP)),
                        )

                    # On base points transfer, bettor will be having cool down from bet placement, this is set for that, will be checked in reservation

                    await redis.set(
                        name=RedisKeyConfig.get_bet_lock_key(to_user_id),
                        value=str(to_user_id),
                        ex=RedisConfig.EXPIRY_TIME.value,
                    )

                    await redis.set(
                        name=RedisKeyConfig.get_base_points_bet_lock_settlement_key(
                            to_user_id
                        ),
                        value=str(to_user_id),
                        ex=RedisConfig.EXPIRY_TIME.value,
                    )

                formatted_date = change_datetime_formate()

                ref_id = get_ref_id_with_role()
                comments = (
                    f"{round_to_two_decimal(amount)} Basepoint transfer on {formatted_date}"
                    if base_point_type == BasePointRequestType.Credit
                    else f"Basepoint withdrawal of {round_to_two_decimal(amount)} on {formatted_date}"
                )

                if remarks:
                    comments = f"{comments} with {remarks}"

                transaction = TransactionModel.create(
                    from_user_id=(
                        current_user.id
                        if base_point_type == BasePointRequestType.Credit
                        else to_user_id
                    ),
                    from_user_previous_balance=round_to_two_decimal(
                        from_user_previous_balance
                    ),
                    from_user_after_balance=round_to_two_decimal(
                        from_user_after_balance
                    ),
                    to_user_id=(
                        to_user_id
                        if base_point_type == BasePointRequestType.Credit
                        else current_user.id
                    ),
                    to_user_previous_balance=round_to_two_decimal(
                        to_user_previous_balance
                    ),
                    to_user_after_balance=round_to_two_decimal(to_user_after_balance),
                    amount=(
                        amount
                        if base_point_type == BasePointRequestType.Credit
                        else f"-{amount}"
                    ),
                    type=(
                        TransactionType.DEBIT
                        if base_point_type == BasePointRequestType.Withdraw
                        else TransactionType.CREDIT
                    ),
                    comments=comments,
                    action_by=current_user.id,
                    ref_id=ref_id,
                    transaction_type=Type.BASE_POINTS,
                )

                try:
                    future = asyncio.create_task(
                        UserServiceClient().store_user_activity_log(
                            user_id=to_user_id,
                            performed_by=current_user.id,
                            activity_type="PARENT_EDIT",
                            description="Deposit/Withdrawal updated",
                            headers=ip_headers,
                        )
                    )
                    tasks.add(future)
                    future.add_done_callback(lambda _: tasks.remove(_))
                except Exception as e:
                    logger.error(f"Failed to store user activity log: {e}")

                session.add(transaction)

                logger.info("Transaction successfully processed.")

                if base_point_type == BasePointRequestType.Withdraw:
                    return SuccessResponse(
                        message=f"{round_to_two_decimal(amount)} {BankingErrorMessage.AMOUNT_WITHDRAW_SUCCESSFULLY}"
                    )
                return SuccessResponse(
                    message=f"{round_to_two_decimal(amount)} {BankingErrorMessage.BASE_POINT_TRANSFER_SUCCESSFULLY}"
                )

    async def deposit_money(
        self,
        current_user: BaseUserResponse,
        headers: Header,
        to_user_id: UUID,
        amount: float,
        current_profit_and_loss: float,
        messages: list,
        exposure: float,
        comments: str | None = None,
    ) -> list[dict[str, str]]:
        """
        Perform a deposit transaction for a user.

        Args:
            current_user (BaseUserResponse): The current user initiating the deposit.
            headers (Header): The HTTP headers containing authorization information.
            to_user_id (UUID): The ID of the user to whom the deposit is being made.
            amount (float): The amount to be deposited.
            current_profit_and_loss (float): The current profit and loss.
            messages (list): A list to store success or error messages.
            comments (str, optional): Additional comments for the deposit. Defaults to None.
            exposure (float): The exposure amount for the user.
        Returns:
            list[dict[str, str]]: A list of dictionaries containing message details.
        """

        async with async_session() as session:
            async with session.begin():

                authorization = headers.get("Authorization")
                if not authorization:
                    raise UnauthorizedError
                headers = {"Authorization": authorization}

                child_user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == to_user_id)
                )
                if not child_user:
                    messages.append(
                        {
                            "message": UserErrorMessage.USER_NOT_FOUND,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                child_user_ = await UserServiceClient().get_user_by_id(
                    user_id=to_user_id, headers=headers
                )
                if child_user and child_user_.get("data")["deposit_withdrawal_lock"]:
                    raise ChildDepositWithdraw

                if child_user and child_user_.get("data")["is_suspend"]:
                    raise ChildSettlement

                if not child_user_:
                    messages.append(
                        {
                            "message": UserErrorMessage.USER_NOT_FOUND,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                parent_user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == current_user.id)
                )
                if not parent_user:
                    messages.append(
                        {
                            "message": UserErrorMessage.USER_NOT_FOUND,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                parent_user_role = current_user.role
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
                            != str(current_user.id)
                        ):
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                    case RoleType.EMPLOYEE | RoleType.OPERATOR:

                        parent_user = await session.scalar(
                            select(AccountModel).where(
                                AccountModel.user_id == current_user.parent_user.id
                            )
                        )

                        is_associated = (
                            await UserServiceClient().check_association_account(
                                child_user_id=to_user_id, headers=headers
                            )
                        )

                        if not is_associated.get("data").get("is_associated"):
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                        parent_user_downline_role = get_downline_roles(
                            current_user.parent_user.role
                        )
                        if child_user_role not in parent_user_downline_role:
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                    case RoleType.GROUP_OWNER:
                        if child_user_role != RoleType.SUPER_ADMIN:
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                        is_associated = (
                            await UserServiceClient().check_association_account(
                                child_user_id=to_user_id, headers=headers
                            )
                        )

                        if not is_associated.get("data").get("is_associated"):
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                    case RoleType.MANAGER:
                        if child_user_role not in [
                            RoleType.SUPER_ADMIN,
                            RoleType.GROUP_OWNER,
                        ]:
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                # calculate profit and loss using given equation
                if child_user_role == RoleType.BETTOR:
                    own_balance = child_user.own_balance - exposure
                    downline_balance = child_user.downline_balance

                else:
                    own_balance = child_user.own_balance
                    downline_balance = child_user.downline_balance - exposure

                    # calculate profit and loss using given equation
                child_user_profit_and_loss = calculate_profit_and_loss(
                    base_point=child_user.base_points,
                    own_balance=own_balance,
                    downline_balance=downline_balance,
                    exposure=exposure,
                )

                if float(child_user_profit_and_loss) != current_profit_and_loss:
                    messages.append(
                        {
                            "message": BankingErrorMessage.CHANGE_IN_PL_AMOUNT,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                if float(child_user_profit_and_loss) > 0:
                    messages.append(
                        {
                            "message": BankingErrorMessage.SETTLE_PNL,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                if abs(amount) > abs(float(child_user_profit_and_loss)):
                    messages.append(
                        {
                            "message": BankingErrorMessage.INCORRECT_PL_AMOUNT,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                ongoing_parent_sum = await session.scalar(
                    select(func.sum(ManagersDownlineOngoingBetsModel.amount)).filter(
                        ManagersDownlineOngoingBetsModel.manager_id == current_user.id,
                        ManagersDownlineOngoingBetsModel.deleted_at.is_(null()),
                    )
                )

                if not ongoing_parent_sum:
                    ongoing_parent_sum = 0

                if current_user.role != RoleType.MANAGER:
                    if float(parent_user.own_balance - ongoing_parent_sum) < amount:
                        messages.append(
                            {
                                "message": BankingErrorMessage.BASE_POINT_LIMIT_EXCEEDED,
                                "id": str(to_user_id),
                                "type": ErrorMessage.ERROR,
                            }
                        )
                        return messages

                # calculation for parent account related change in the own-balance
                from_user_previous_balance = float(parent_user.own_balance)
                from_user_after_balance = from_user_previous_balance - amount
                parent_user.own_balance = round_to_two_decimal(from_user_after_balance)
                parent_user.downline_balance = round_to_two_decimal(
                    (float(parent_user.downline_balance) + amount)
                )

                # transfer base-point to child account
                to_user_previous_balance = float(child_user.own_balance)
                to_user_after_balance = to_user_previous_balance + amount
                child_user.own_balance = round_to_two_decimal(to_user_after_balance)

                if child_user_role == RoleType.BETTOR:
                    balance_ = await redis.get(f"Balance-{child_user.user_id}")

                    if balance_ is not None:
                        await redis.set(
                            name=f"Balance-{child_user.user_id}",
                            value=str(
                                round(
                                    Decimal(balance_) + Decimal(amount),
                                    AccountsConstants.ROUND_UP,
                                )
                            ),
                        )

                    else:
                        balance_ = await self.compute_exposure(
                            session=session,
                            user_id=child_user.user_id,
                            amount=Decimal(to_user_after_balance),
                        )

                        await redis.set(
                            name=f"Balance-{child_user.user_id}",
                            value=str(round(balance_, AccountsConstants.ROUND_UP)),
                        )

                formatted_date = change_datetime_formate()

                # create a transaction history
                if comments:
                    comments_ = (
                        f"{round_to_two_decimal(amount)} Deposited as Settlement on "
                        f"{formatted_date} "
                    ) + comments
                else:
                    comments_ = f"{round_to_two_decimal(amount)} Deposited as Settlement on {formatted_date}"

                ref_id = get_ref_id_with_role()

                transaction = TransactionModel.create(
                    from_user_id=current_user.id,
                    from_user_previous_balance=round_to_two_decimal(
                        from_user_previous_balance
                    ),
                    from_user_after_balance=round_to_two_decimal(
                        from_user_after_balance
                    ),
                    to_user_id=to_user_id,
                    to_user_previous_balance=round_to_two_decimal(
                        to_user_previous_balance
                    ),
                    to_user_after_balance=round_to_two_decimal(to_user_after_balance),
                    amount=amount,
                    type=TransactionType.CREDIT,
                    comments=comments_,
                    action_by=current_user.id,
                    ref_id=ref_id,
                    transaction_type=Type.DEPOSIT_WITHDRAW,
                )
                session.add(transaction)

                child_user.latest_transaction_id = transaction.id
                child_user.last_settlement_date = datetime.now()
                parent_user.latest_transaction_id = transaction.id

                # enable bet lock for 10 Seconds
                if child_user_role == RoleType.BETTOR:
                    await redis.set(
                        name=RedisKeyConfig.get_bet_lock_key(to_user_id),
                        value=str(to_user_id),
                        ex=RedisConfig.EXPIRY_TIME.value,
                    )

                    await redis.set(
                        name=RedisKeyConfig.get_bet_lock_settlement_key(to_user_id),
                        value=str(to_user_id),
                        ex=RedisConfig.EXPIRY_TIME.value,
                    )

                messages.append(
                    {
                        "message": BankingErrorMessage.SETTLEMENT_COMPLETED,
                        "id": str(to_user_id),
                        "type": SuccessMessage.SUCCESS,
                    }
                )

                return messages

    async def withdraw_money(
        self,
        current_user: BaseUserResponse,
        headers: Header,
        to_user_id: UUID,
        amount: float,
        current_profit_and_loss: float,
        messages: list,
        exposure: float,
        comments: str | None = None,
    ):
        """
        Perform a withdrawal transaction for a user.

        Args:
            current_user (BaseUserResponse): The current user initiating the deposit.
            headers (Header): The HTTP headers containing authorization information.
            to_user_id (UUID): The ID of the user to whom the deposit is being made.
            amount (float): The amount to be deposited.
            current_profit_and_loss (float): The current profit and loss.
            messages (list): A list to store success or error messages.
            comments (str, optional): Additional comments for the deposit. Defaults to None.
            exposure (float): The exposure amount.
        Returns:
            list[dict[str, str]]: A list of dictionaries containing message details.
        """

        async with async_session() as session:
            async with session.begin():

                authorization = headers.get("Authorization")
                if not authorization:
                    raise UnauthorizedError
                headers = {"Authorization": authorization}

                child_user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == to_user_id)
                )
                if not child_user:
                    messages.append(
                        {
                            "message": UserErrorMessage.USER_NOT_FOUND,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                child_user_ = await UserServiceClient().get_user_by_id(
                    user_id=to_user_id, headers=headers
                )
                if child_user and child_user_.get("data")["deposit_withdrawal_lock"]:
                    raise ChildDepositWithdraw

                if child_user and child_user_.get("data")["is_suspend"]:
                    raise ChildSettlement

                if not child_user_:
                    messages.append(
                        {
                            "message": UserErrorMessage.USER_NOT_FOUND,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                parent_user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == current_user.id)
                )
                if not parent_user:
                    messages.append(
                        {
                            "message": UserErrorMessage.USER_NOT_FOUND,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                parent_user_role = current_user.role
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
                            != str(current_user.id)
                        ):
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                    case RoleType.EMPLOYEE | RoleType.OPERATOR:

                        parent_user = await session.scalar(
                            select(AccountModel).where(
                                AccountModel.user_id == current_user.parent_user.id
                            )
                        )

                        is_associated = (
                            await UserServiceClient().check_association_account(
                                child_user_id=to_user_id, headers=headers
                            )
                        )

                        if not is_associated.get("data").get("is_associated"):
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                        parent_user_downline_role = get_downline_roles(
                            current_user.parent_user.role
                        )
                        if child_user_role not in parent_user_downline_role:
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                    case RoleType.GROUP_OWNER:
                        if child_user_role != RoleType.SUPER_ADMIN:
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                        is_associated = (
                            await UserServiceClient().check_association_account(
                                child_user_id=to_user_id, headers=headers
                            )
                        )

                        if not is_associated.get("data").get("is_associated"):
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                    case RoleType.MANAGER:
                        if child_user_role not in [
                            RoleType.SUPER_ADMIN,
                            RoleType.GROUP_OWNER,
                        ]:
                            messages.append(
                                {
                                    "message": UserErrorMessage.EXCESS_PERMISSIONS_ASSIGNED,
                                    "id": str(to_user_id),
                                    "type": ErrorMessage.ERROR,
                                }
                            )
                            return messages

                reservation_sum = 0
                # calculate profit and loss using given equation
                if child_user_role == RoleType.BETTOR:
                    reservation_sum = await session.scalar(
                        select(
                            func.sum(ReservedBetsBalancesModel.reserved_amount)
                        ).filter(
                            ReservedBetsBalancesModel.bettor_id == to_user_id,
                            ReservedBetsBalancesModel.expiration_date
                            >= datetime.now(timezone.utc).replace(tzinfo=None),
                        )
                    )

                    if not reservation_sum:
                        reservation_sum = 0

                    own_balance = child_user.own_balance - exposure
                    downline_balance = child_user.downline_balance
                else:
                    own_balance = child_user.own_balance
                    downline_balance = child_user.downline_balance - exposure

                    # calculate profit and loss using given equation
                child_user_profit_and_loss = calculate_profit_and_loss(
                    base_point=child_user.base_points,
                    own_balance=own_balance,
                    downline_balance=downline_balance,
                    exposure=exposure,
                )

                if float(child_user_profit_and_loss) != current_profit_and_loss:
                    messages.append(
                        {
                            "message": BankingErrorMessage.CHANGE_IN_PL_AMOUNT,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                if float(child_user_profit_and_loss) < 0:
                    messages.append(
                        {
                            "message": BankingErrorMessage.SETTLE_PNL,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                if abs(amount) > abs(float(child_user_profit_and_loss)):
                    messages.append(
                        {
                            "message": BankingErrorMessage.INCORRECT_PL_AMOUNT,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                if float(child_user.own_balance - exposure - reservation_sum) < abs(
                    amount
                ):
                    messages.append(
                        {
                            "message": BankingErrorMessage.INCORRECT_WITHDRAWAL_AMOUNT,
                            "id": str(to_user_id),
                            "type": ErrorMessage.ERROR,
                        }
                    )
                    return messages

                from_user_previous_balance = float(child_user.own_balance)
                from_user_after_balance = from_user_previous_balance + amount
                child_user.own_balance = round_to_two_decimal(from_user_after_balance)
                child_user.last_settlement_date = datetime.now()

                to_user_previous_balance = float(parent_user.own_balance)
                to_user_after_balance = to_user_previous_balance - amount
                parent_user.own_balance = round_to_two_decimal(to_user_after_balance)
                parent_user.downline_balance = round_to_two_decimal(
                    (float(parent_user.downline_balance) + amount)
                )

                if child_user_role == RoleType.BETTOR:
                    balance_ = await redis.get(f"Balance-{child_user.user_id}")

                    if balance_ is not None:
                        await redis.set(
                            name=f"Balance-{child_user.user_id}",
                            value=str(
                                round(
                                    Decimal(balance_) + Decimal(amount),
                                    AccountsConstants.ROUND_UP,
                                )
                            ),
                        )

                    else:
                        balance_ = await self.compute_exposure(
                            session,
                            user_id=child_user.user_id,
                            amount=from_user_after_balance,
                        )

                        await redis.set(
                            name=f"Balance-{child_user.user_id}",
                            value=str(round(balance_, AccountsConstants.ROUND_UP)),
                        )

                formatted_date = change_datetime_formate()

                # create a transaction history
                if comments:
                    comments_ = (
                        f"{round_to_two_decimal((-1) * amount)} Withdraw as Settlement on "
                        f"{formatted_date} "
                    ) + comments
                else:
                    comments_ = (
                        f"{round_to_two_decimal((-1) * amount)} Withdraw as Settlement on"
                        f" {formatted_date}"
                    )

                ref_id = get_ref_id_with_role()

                transaction = TransactionModel.create(
                    from_user_id=to_user_id,
                    from_user_previous_balance=round_to_two_decimal(
                        from_user_previous_balance
                    ),
                    from_user_after_balance=round_to_two_decimal(
                        from_user_after_balance
                    ),
                    to_user_id=current_user.id,
                    to_user_previous_balance=round_to_two_decimal(
                        to_user_previous_balance
                    ),
                    to_user_after_balance=round_to_two_decimal(to_user_after_balance),
                    amount=float(f"-{(-1) * amount}"),
                    type=TransactionType.DEBIT,
                    comments=comments_,
                    action_by=current_user.id,
                    ref_id=ref_id,
                    transaction_type=Type.DEPOSIT_WITHDRAW,
                )

                session.add(transaction)

                child_user.latest_transaction_id = transaction.id
                parent_user.latest_transaction_id = transaction.id

                # enable bet lock for 10 Seconds
                if child_user_role == RoleType.BETTOR:
                    await redis.set(
                        name=RedisKeyConfig.get_bet_lock_key(to_user_id),
                        value=str(to_user_id),
                        ex=RedisConfig.EXPIRY_TIME.value,
                    )

                    await redis.set(
                        name=RedisKeyConfig.get_bet_lock_settlement_key(to_user_id),
                        value=str(to_user_id),
                        ex=RedisConfig.EXPIRY_TIME.value,
                    )

                messages.append(
                    {
                        "message": BankingErrorMessage.SETTLEMENT_COMPLETED,
                        "id": str(to_user_id),
                        "type": SuccessMessage.SUCCESS,
                    }
                )

                return messages

    async def update_comment(
        self,
        transaction_id: UUID,
        to_account_id: UUID,
        current_user: BaseUserResponse,
        headers: Header,
        comments: str | None = None,
        is_comment_remove: bool | None = None,
    ) -> SuccessResponse:
        """
        Allocate points to child user's account.

        Args:
            transaction_id (UUID): The ID of the transaction to which id update.
            current_user (BaseUserResponse): Information about the user to whom points will be allocated.
            comments (string): The comments.
            headers (Header): HTTP headers containing additional metadata.

        Returns:
            SuccessResponse: A response indicating the success of the point allocation.
        """
        async with async_session() as session:
            async with session.begin():
                authorization = headers.get("Authorization")
                if not authorization:
                    raise UnauthorizedError
                headers = {"Authorization": authorization}

                transaction = await session.scalar(
                    select(TransactionModel).where(
                        TransactionModel.id == transaction_id
                    )
                )
                if not transaction:
                    raise NoRecordsFound

                child_user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == to_account_id)
                )
                if not child_user:
                    raise UserNotFound

                child_user_ = await UserServiceClient().get_user_by_id(
                    user_id=to_account_id, headers=headers
                )

                if not child_user_:
                    raise UserNotFound

                parent_user = await session.scalar(
                    select(AccountModel).where(AccountModel.user_id == current_user.id)
                )
                if not parent_user:
                    raise UserNotFound

                parent_user_role = current_user.role
                child_user_role = child_user_.get("data").get("role")

                if (
                    child_user_role == RoleType.EMPLOYEE
                    or child_user_role == RoleType.OPERATOR
                ):
                    raise ExcessPermissionAssigned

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
                            != str(current_user.id)
                        ):
                            raise ExcessPermissionAssigned

                    case RoleType.EMPLOYEE | RoleType.OPERATOR:
                        raise ExcessPermissionAssigned

                    case RoleType.GROUP_OWNER:
                        if child_user_role != RoleType.SUPER_ADMIN:
                            raise ExcessPermissionAssigned

                        is_associated = (
                            await UserServiceClient().check_association_account(
                                child_user_id=to_account_id, headers=headers
                            )
                        )

                        if not is_associated.get("data").get("is_associated"):
                            raise ExcessPermissionAssigned

                    case RoleType.MANAGER:
                        if child_user_role not in [
                            RoleType.SUPER_ADMIN,
                            RoleType.GROUP_OWNER,
                        ]:
                            raise ExcessPermissionAssigned

                transaction = await session.scalar(
                    select(TransactionModel).where(
                        TransactionModel.id == transaction_id
                    )
                )
                if not transaction:
                    raise NoRecordsFound

                if is_comment_remove:
                    child_user.latest_transaction_id = None
                transaction.comments = f"{comments}"

                await session.commit()

                return SuccessResponse(
                    message=f"{BankingErrorMessage.COMMENT_UPDATE_SUCCESSFULLY}"
                )
