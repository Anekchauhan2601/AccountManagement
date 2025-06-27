from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

import orjson
from fastapi import Request
from fastapi.security import HTTPBearer

from apps.accounts.exceptions import InvalidDateException
from apps.constants import RedisAuthExpiryConstants, ValidationErrorMessages
from core.constants import ErrorMessage, HTTPConstants
from core.db import redis
from core.exceptions import (
    AccountSuspendedError,
    BadRequestError,
    InternalServerError,
    InvalidJWTTokenException,
    UnauthorizedError,
)
from core.external_service_client.userservice.client import UserServiceClient
from core.external_service_client.userservice.response import BaseUserResponse
from core.types import UserAccessType


class CheckPermission(HTTPBearer):
    def __init__(
        self, permission: str | None = None, access_type: UserAccessType | None = None
    ) -> None:
        super(CheckPermission, self).__init__(
            scheme_name=HTTPConstants.HTTP_SCHEME_NAME
        )
        self.permission = permission
        self.access_type = access_type

    async def __call__(self, request: Request) -> BaseUserResponse | dict:
        authorization = request.headers.get("Authorization")
        if not authorization:
            raise InvalidJWTTokenException(
                message=ErrorMessage.MISSING_AUTHORIZATION_TOKEN
            )
        return await self.perform_authorization(authorization)

    async def perform_authorization(self, authorization: str):
        headers = {"Authorization": authorization}
        token = authorization.replace("Bearer ", "")
        user_response = await redis.get(
            f"user:{token}:{self.access_type}:{self.permission}"
        )
        if user_response:
            auth_response = orjson.loads(user_response)
        else:
            auth_response = await UserServiceClient().get_self(
                permission=self.permission,
                access_type=self.access_type,
                headers=headers,
            )
            json_response = orjson.dumps(auth_response["data"])
            is_demo_bettor = auth_response["data"].get("is_demo_user", False)
            await redis.set(
                name=f"user:{token}:{self.access_type}:{self.permission}",
                value=json_response,
                ex=(
                    RedisAuthExpiryConstants.DEMO_USER_EXP.value
                    if is_demo_bettor
                    else RedisAuthExpiryConstants.NORMAL_USER_EXP.value
                ),
            )
        if isinstance(auth_response, dict) and not auth_response.get("code"):
            if auth_response.get("is_suspend"):
                raise AccountSuspendedError
            return BaseUserResponse(**auth_response)
        if auth_response and auth_response.get("success") is False:
            raise UnauthorizedError
        if not auth_response.get("data"):
            raise InternalServerError
        if auth_response.get("data").get("is_suspend"):
            raise AccountSuspendedError
        return BaseUserResponse(**auth_response.get("data"))


def sanitize_date_range(
    from_date: datetime, to_date: datetime, max_age_days: int = 90  # 90 days = 3 months
) -> Tuple[datetime, datetime]:
    """
    Sanitizes and adjusts the provided date range:
    - Ensures from_date is not older than `max_age_days` (default: 90 days).
    - Ensures to_date is not in the future (caps at now).
    - Ensures from_date <= to_date.
    - Returns naive datetimes to match DB expectations (no tzinfo).
    """

    now = datetime.now(timezone.utc)

    # Ensure both from_date and min_allowed are naive datetimes for comparison
    min_allowed = now - timedelta(days=max_age_days)
    min_allowed = min_allowed.replace(tzinfo=None)  # Convert to naive datetime

    # If from_date is provided and it's aware, make it naive
    if from_date.tzinfo is not None:
        from_date = from_date.replace(tzinfo=None)

    # Ensure from_date is within the max_age_days limit (90 days back)
    if from_date < min_allowed:
        from_date = min_allowed

    # Ensure to_date is not in the future and convert to naive if needed
    if to_date.tzinfo is not None:
        to_date = to_date.replace(tzinfo=None)

    # Ensure to_date is not in the future (make sure it is naive before comparison)
    now_naive = now.replace(tzinfo=None)
    if to_date > now_naive:
        to_date = now_naive

    # Ensure from_date <= to_date
    if from_date > to_date:
        raise BadRequestError(message=ValidationErrorMessages.INCORRECT_DATE_RANGE)

    return from_date, to_date


def apply_and_sanitize_date_range(
    start_date: Optional[datetime], end_date: Optional[datetime], max_age_days: int = 90
) -> Tuple[datetime, datetime]:
    """
    Applies default date range if both dates are missing,
    validates the presence of both, and sanitizes the range.
    """
    now = datetime.now(timezone.utc)

    if not start_date and not end_date:
        end_date = now
        start_date = now - timedelta(days=7)
    elif not start_date or not end_date:
        raise InvalidDateException()

    return sanitize_date_range(start_date, end_date, max_age_days=max_age_days)
