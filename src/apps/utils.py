import orjson
from fastapi import Request
from fastapi.security import HTTPBearer

from apps.constants import RedisAuthExpiryConstants
from core.constants import ErrorMessage, HTTPConstants
from core.db import redis
from core.exceptions import (
    AccountSuspendedError,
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
