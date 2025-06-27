from typing import Any, List
from urllib.parse import urlencode, urljoin
from uuid import UUID

import httpx
from fastapi import status
from fastapi_pagination import Page
from orjson import orjson
from tenacity import retry, stop_after_attempt, wait_exponential_jitter

from apps.accounts.exceptions import APICallFailed
from apps.accounts.schemas.response import UserAccountResponse
from apps.accounts.types import SortByType, SortType
from apps.constants import (
    DOWNLINE_ACCOUNTS_CACHE_TTL,
    RedisKeyConfig,
    RedisKeyFormats,
    RetryConstants,
)
from config import settings
from core.constants import (
    ALL_IMMEDIATE_CHILD_ACCOUNTS_CACHE_TTL,
    USER_DOWNLINE_BETTORS_CACHE_TTL,
)
from core.db import redis
from core.exceptions import status_code_to_exception
from core.external_service_client.userservice.constants import (
    DEFAULT_HTTPX_TIMEOUT,
    USER_ACCOUNTS_CONNECT_TIMEOUT,
    USER_ACCOUNTS_READ_TIMEOUT,
    UserServiceURLs,
)
from core.external_service_client.userservice.response import (
    UsernameResponse,
    UserResponse,
)
from core.types import RoleType, UserAccessType
from core.utils import logger


class UserServiceClient:
    """
    A class to represent a client for the User Service.

    Attributes
    ----------
    BASE_URL : str
        The base URL for the User Service.
    """

    BASE_URL = settings.USER_SERVICE_URL

    @retry(
        stop=stop_after_attempt(RetryConstants.RETRY_ATTEMPTS),
        wait=wait_exponential_jitter(),
        reraise=True,
    )
    async def make_get_api_call(self, url: str, headers: dict):
        """
        Makes a GET request to the User Service.

        Parameters
        ----------
        url : str
            The URL to make the request to.
        headers : dict
            The headers to send in the request.

        Returns
        -------
        dict
            The response from the User Service.
        """
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, headers=headers)
                return response
        except Exception:
            raise APICallFailed

    def get_api_headers(self, additional_header: dict | None = None):
        """
        Creates a generic headers like Accept and Content-Type
            Args: additional_headers (if any)
            :Returns:
            Dict: A dictionary containing the headers
        """
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        return headers if not additional_header else {**headers, **additional_header}

    async def get_self(
        self,
        headers: dict,
        permission: str | None = None,
        access_type: UserAccessType | None = None,
    ) -> dict[str, Any]:
        """
        Fetches the user's information from the User Service.

        Parameters
        ----------
        permission: str
             The user permission keyword
        access_type: UserAccessType
            The AccessType Enum to which permission should belong
        headers : dict, optional
            The headers to be sent in the request (default is None).

        Returns
        -------
        BaseUserResponse
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """
        async with httpx.AsyncClient() as client:

            endpoint = UserServiceURLs.GET_SELF
            query_params = {}
            if permission:
                query_params["permission"] = permission
            if access_type:
                query_params["access_type"] = access_type

            # Encode query parameters and append to the endpoint if needed
            if query_params:
                query_string = urlencode(query_params)
                endpoint = f"{endpoint}?{query_string}"

            # Build the full URL using urljoin
            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
        # Handle the response
        response = response.json()
        if response.get("code") == status.HTTP_200_OK:
            return response
        exception_class = status_code_to_exception.get(response.get("code"))()

        if exception_class:
            exception_class.message = response.get("message")
            raise exception_class

    async def get_emp_opr_accounts(self, headers: dict) -> UserAccountResponse:
        """
        Get EMP OPR Accounts
        :param headers: Headers
        :return: User Accounts
        """
        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_EMP_OPR_ACCOUNTS}"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_child_accounts(
        self,
        headers: dict | None,
        search: str | None = None,
        filter: str | None = None,
        page: int | None = None,
        size: int | None = None,
        sort_by: SortByType | None = None,
        sort_order: SortType | None = None,
        ccy: str | None = None,
        role: RoleType | None = None,
        user_rate: float | None = None,
        is_suspend: bool | None = False,
        is_account_statement: bool | None = None,
    ) -> Page[UserResponse]:
        """
        Fetches the accounts list from the User Service.

        Parameters
        ----------
        page: int
            The page number
        size: int
            The number of records per page
        search: str
            The Keyword to search the data.
        filter: str
            The value from this search the results based on the filter value selected.
        sort_by: SortByType
            Optional field to sort by. Defaults to None.
        sort_order: SortType
            Optional sort order. Defaults to None.
        ccy: str
            Filter by currency code. Defaults to None.
        user_rate: float
            Filter by user rate. Defaults to None.
        role: RoleType
            Filter by user role. Defaults to None.
        headers : dict, optional
            The headers to be sent in the request (default is None).

        Returns
        -------
        Page[UserResponse]
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_CHILD_ACCOUNTS}?"

            if search and filter:
                endpoint += f"search={search}&filter={filter}&"
            if sort_by and sort_order:
                endpoint += f"sort_by={sort_by}&sort_order={sort_order}&"
            if ccy:
                endpoint += f"ccy={ccy}&"
            if role:
                endpoint += f"role={role}&"
            if user_rate:
                endpoint += f"user_rate={user_rate}&"
            if is_suspend:
                endpoint += f"is_suspend={is_suspend}&"
            if is_account_statement:
                endpoint += f"is_account_statement={is_account_statement}&"
            if page and size:
                endpoint += f"page={page}&size={size}"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def verify_transaction_code(self, transaction_code: int, headers: dict):

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.VERIFY_TRANSACTION_CODE}"
            url = urljoin(self.BASE_URL, endpoint)
            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.patch(
                url, headers=headers, json={"transaction_code": transaction_code}
            )
        # Handle the response
        response = response.json()
        if response.get("code") == status.HTTP_200_OK:
            return response
        exception_class = status_code_to_exception.get(response.get("code"))()

        if exception_class:
            exception_class.message = response.get("message")
            raise exception_class

    async def get_user_by_id(
        self,
        headers: dict | None,
        user_id: UUID | None = None,
        user_ids: List[UUID] | None = None,
    ) -> Page[UserResponse]:
        """
        Fetches the accounts from the User Service by user id.

        Parameters
        ----------
        headers : dict, optional
            The headers to be sent in the request (default is None).
        user_id: UUID
            The user id by which fetch the account details
        user_ids: List[UUID]
            The user IDs by which to fetch the account details.

        Returns
        -------
        Page[UserResponse]
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            if user_id:
                endpoint = f"{UserServiceURLs.GET_ACCOUNT_BY_USER_ID}?user_id={user_id}"
                url = urljoin(self.BASE_URL, endpoint)

            if user_ids:
                endpoint = f"{UserServiceURLs.GET_ACCOUNT_BY_USER_ID}?"
                for user_id in user_ids:
                    endpoint += f"user_ids={user_id}&"
                url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
            # print(response)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            if response.status_code == status.HTTP_404_NOT_FOUND:
                raise exception_class(response.json().get("message"))
            raise exception_class

    async def get_user_by_user_id_roles(
        self, roles: list[str], user_id: UUID, headers: dict | None
    ) -> List[UserResponse]:
        """
        Fetches the accounts from the User Service by user id.

        Parameters
        ----------
        headers : dict, optional
            The headers to be sent in the request (default is None).
        roles: list
            The username by which fetch the account details
        user_id: list
             The user IDs by which to fetch the account details.
        Returns
        -------
        List[UserResponse]
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_ACCOUNTS}/{user_id}{UserServiceURLs.GET_ACCOUNT_BY_USER_ID_AND_ROLES}?"
            for role in roles:
                endpoint += f"roles={role}&"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_user_by_name_or_user_ids(
        self,
        user_name: str = None,
        user_ids: list[UUID] = None,
        headers: dict | None = None,
    ) -> List[UserResponse]:
        """
        Fetches the accounts from the User Service by user id.

        Parameters
        ----------
        headers : dict, optional
            The headers to be sent in the request (default is None).
        user_name: str, optional
            The username by which fetch the account details
        user_ids: list, optional
            The user IDs by which to fetch the account details.
        Returns
        -------
        List[UserResponse]
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_ACCOUNT_BY_USER_ID}?"
            if user_name:
                endpoint = f"name={user_name}"
            if user_ids:
                for user_id in user_ids:
                    endpoint += f"user_ids={user_id}&"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def check_association_account(
        self, child_user_id: UUID, headers: dict | None
    ) -> Page[UserResponse]:
        """
        Fetches the accounts from the User Service by user id.

        Parameters
        ----------
        headers : dict, optional
            The headers to be sent in the request (default is None).
        child_user_id: UUID
            The user id by which fetch the account details

        Returns
        -------
        Page[UserResponse]
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.CHECK_ASSOCIATION_ACCOUNT}?child_user_id={child_user_id}"
            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_upline_accounts(self, user_ids: list[UUID], headers: dict) -> dict:
        """
        Get upline accounts for a list of user ids
        :param headers: Headers to be sent in the request
        :param user_ids: List of user ids
        :return: Upline users
        """

        headers = self.get_api_headers(headers)

        # Generate API endpoint
        endpoint = f"{UserServiceURLs.GET_UPLINE_ACCOUNTS}?"

        if user_ids:
            for user_id in user_ids:
                endpoint += f"bettor_ids={user_id}&"

        url = self.BASE_URL + endpoint

        logger.info(url)
        # Call API
        response = await self.make_get_api_call(url, headers)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_user_activity_log_details(self, user_id: UUID, headers: dict) -> dict:
        """
        G headers: Headers to be sent in the request
        :param : user id
        :return: user activity log details
        """
        headers = self.get_api_headers(headers)

        # Generate API endpoint
        endpoint = f"{UserServiceURLs.GET_USER_ACTIVITY_LOG_DETAILS}?user_id={user_id}"

        url = self.BASE_URL + endpoint

        logger.info(url)
        # Call API
        response = await self.make_get_api_call(url, headers)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def recursive_bettor_child_accounts(
        self, include_details: bool, headers: dict | None, search: str | None = None
    ) -> Page[UserResponse] | dict:
        """
        Retrieve recursive bettor child accounts, optionally filtering by a search query.

        Args:
            headers (dict | None): Optional headers for the API request, such as authorization.
            search (str | None): Optional search query to filter the bettor accounts.

        Returns:
            Page[UserResponse]: A paginated response containing bettor user accounts.

        Raises:
            An appropriate exception based on the response status code if the request fails.
        """
        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_ALL_RECURSIVE_BETTORS_ACCOUNTS}?"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)
            query_params = {}
            if search:
                query_params["search"] = search

            query_params["include_details"] = include_details

            # Call API
            response = await client.get(url, headers=headers, params=query_params)
            # print(response)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def recursive_bettor_child_accounts_cache(
        self,
        auth_user_id: str,
        headers: dict | None,
        include_details: bool | None = None,
    ) -> dict:
        """
        Same as recursive_bettor_child_accounts, but caches the JSON
        in Redis for 10 minutes.
        """
        cache_key = RedisKeyConfig.get_user_downline_bettors_key(
            user_id=auth_user_id, include_details=include_details
        )
        resp = await redis.get(cache_key)
        if resp:
            response = orjson.loads(resp)
            return response

        response_data = await self.recursive_bettor_child_accounts(
            include_details=include_details, headers=headers
        )

        if response_data:
            await redis.set(
                cache_key,
                orjson.dumps(response_data),
                ex=USER_DOWNLINE_BETTORS_CACHE_TTL,
            )
        return response_data

    async def get_related_accounts(
        self,
        headers: dict | None,
        search: str | None = None,
        filter: str | None = None,
        page: int | None = None,
        size: int | None = None,
        role: RoleType | None = None,
    ) -> Page[UserResponse]:
        """
        Fetches the accounts list from the User Service.

        Parameters
        ----------
        page: int
            The page number
        size: int
            The number of records per page
        search: str
            The Keyword to search the data.
        filter: str
            The value from this search the results based on the filter value selected.
        role: RoleType
            Filter by user role. Defaults to None.
        headers : dict, optional
            The headers to be sent in the request (default is None).

        Returns
        -------
        Page[UserResponse]
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """

        # Set custom timeout for the internal API call to UserService
        timeout = httpx.Timeout(
            DEFAULT_HTTPX_TIMEOUT,
            connect=USER_ACCOUNTS_CONNECT_TIMEOUT,
            read=USER_ACCOUNTS_READ_TIMEOUT,
        )

        async with httpx.AsyncClient(timeout=timeout) as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_RELATED_ACCOUNTS}?"

            if search and filter:
                endpoint += f"search={search}&filter={filter}&"
            if role:
                endpoint += f"role={role}&"
            if page and size:
                endpoint += f"page={page}&size={size}"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
            # print(response)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_downline_accounts(
        self,
        current_user_id: UUID,
        headers: dict,
        search: str | None = None,
        filter: str | None = None,
        page: int | None = None,
        size: int | None = None,
        role: RoleType | None = None,
    ) -> Page[UserResponse]:

        # Build Redis cache key
        cache_key = RedisKeyFormats.DOWNLINE_ACCOUNTS_CACHE_KEY_PATTERN.value.format(
            current_user_id=current_user_id,
            search=search,
            filter=filter,
            page=page,
            size=size,
            role=role,
        )

        # Check cache first
        cached_data = await redis.get(cache_key)
        if cached_data:
            return orjson.loads(cached_data)

        # Set custom timeout for the internal API call to UserService
        timeout = httpx.Timeout(
            DEFAULT_HTTPX_TIMEOUT,
            connect=USER_ACCOUNTS_CONNECT_TIMEOUT,
            read=USER_ACCOUNTS_READ_TIMEOUT,
        )

        async with httpx.AsyncClient(timeout=timeout) as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_RELATED_DOWNLINE_ACCOUNTS}?current_user_id={current_user_id}&"

            if search and filter:
                endpoint += f"search={search}&filter={filter}&"
            if role:
                endpoint += f"role={role}&"
            if page and size:
                endpoint += f"page={page}&size={size}"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            response = response.json()
            # Cache for 60 minutes
            await redis.set(
                cache_key, orjson.dumps(response), ex=DOWNLINE_ACCOUNTS_CACHE_TTL
            )
            return response
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            if response.status_code == status.HTTP_404_NOT_FOUND:
                raise exception_class(response.json().get("message"))
            raise exception_class

    async def check_has_child_downline_accounts(
        self, user_ids: list[UUID], headers: dict
    ):
        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_RELATED_DOWNLINE_ACCOUNTS_HAS_CHILD}?"

            if user_ids:
                for user_id in user_ids:
                    endpoint += f"user_ids={user_id}&"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)

        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            response = response.json()
            return response.get("data")
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            if response.status_code == status.HTTP_404_NOT_FOUND:
                raise exception_class(response.json().get("message"))
            raise exception_class

    async def get_all_downline_recursive(
        self,
        headers: dict | None,
        parent_user_id: UUID,
        username: str | None,
        name: str | None,
        user_ip_address: str | None,
        role: RoleType | None,
    ) -> Page[UserResponse]:
        """
        Fetch the recursive downline of a parent user from an external service via an HTTP GET request.

        Args:
            headers (dict | None): HTTP headers to be sent with the request.
            parent_user_id (UUID): The UUID of the parent user whose downline is to be retrieved.
            username (str | None, optional): Filter to query downline users by their username.
            name (str | None, optional): Filter to query downline users by their name.
            user_ip_address (str | None, optional): Filter to query downline users by their IP address.
            role (RoleType | None, optional): Filter to query downline users based on their role.

        Returns:
            Page[UserResponse]: A paginated response of downline users if the API call is successful.

        Raises:
            Exception: Raises an exception if the response from the external service is not successful.

        """
        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_ALL_RECURSIVE_ACCOUNTS}?"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)
            query_params = {}
            query_params["parent_user_id"] = parent_user_id
            if username:
                query_params["username"] = username
            if name:
                query_params["name"] = name
            if user_ip_address:
                query_params["user_ip_address"] = user_ip_address
            if role:
                query_params["role"] = role

            # Call API
            response = await client.get(url, headers=headers, params=query_params)
            # print(response)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_all_bettors_recursive(
        self, headers: dict | None, user_ids: list[UUID]
    ) -> Page[UserResponse]:
        """
        Get all bettors recursive
        :param headers: Headers
        :param user_ids: User IDs
        :return: All bettors recursive
        """
        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_DOWNLINE_BETTORS}?"

            url = urljoin(self.BASE_URL, endpoint)

            url = f"{url}?"

            # Get headers
            headers = self.get_api_headers(headers)
            # query_params["user_ids"] = user_ids

            if user_ids:
                for user_id in user_ids:
                    url += f"user_ids={user_id}&"
            # Call API
            response = await client.get(url, headers=headers)

        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def store_user_activity_log(
        self,
        user_id: UUID,
        performed_by: UUID,
        activity_type: str,
        description: str,
        headers: dict,
    ) -> dict:
        """
        Attempts user login with the User Service.

        Parameters
        ----------
        user_id: UUID
             The account of the user to be logged in
        performed_by: UUID
            The account of the user performing the login
        activity_type: str
            The type of activity being performed
        description: str
            The description of the activity being performed
        headers: dict
            Headers
        """
        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            login_url = urljoin(
                self.BASE_URL, UserServiceURLs.STORE_USER_ACTIVITY_LOG_DETAILS
            )

            response = await client.post(
                login_url,
                json={
                    "user_id": str(user_id),
                    "performed_by": str(performed_by),
                    "activity_type": activity_type,
                    "description": description,
                },
                headers=headers,
            )
        if response.status_code == status.HTTP_201_CREATED:
            return response.json()

        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_immediate_accounts(
        self, headers: dict | None, search: str | None = None
    ) -> List[UsernameResponse]:
        """
        Fetches the accounts list from the User Service.

        Parameters
        ----------
        search: str
            The Keyword to search the data.
        headers : dict, optional
            The headers to be sent in the request (default is None).

        Returns
        -------
        List[UsernameResponse]
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """
        full_response = ""

        timeout = httpx.Timeout(
            DEFAULT_HTTPX_TIMEOUT,
            connect=USER_ACCOUNTS_CONNECT_TIMEOUT,
            read=USER_ACCOUNTS_READ_TIMEOUT,
        )

        query_params = {"search": search} if search else {}
        endpoint = f"{UserServiceURLs.GET_IMMEDIATE_ACCOUNTS}"
        url = urljoin(self.BASE_URL, endpoint)
        headers = self.get_api_headers(headers)

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(url, headers=headers, params=query_params)

                # Raise an exception if the response status is not OK (non-2xx)
                response.raise_for_status()
                full_response = response.json()

        except Exception:
            raise APICallFailed

        return full_response

    async def get_all_immediate_child_accounts(self, headers: dict | None) -> dict:
        """
        Fetches the accounts list from the User Service.

        Parameters
        ----------
        page: int
            The page number
        size: int
            The number of records per page
        search: str
            The Keyword to search the data.
        headers : dict, optional
            The headers to be sent in the request (default is None).

        Returns
        -------
        Page[UserResponse]
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_ALL_IMMEDIATE_CHILD_ACCOUNTS}?"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
            # print(response)
        # Handle the response
        response = response.json()
        if response.get("code") == status.HTTP_200_OK:
            return response
        exception_class = status_code_to_exception.get(response.get("code"))()

        if exception_class:
            exception_class.message = response.get("message")
            raise exception_class

    async def get_all_immediate_child_accounts_cache(
        self, auth_user_id: str, headers: dict | None = None
    ):
        cache_key = RedisKeyConfig.get_all_immediate_child_accounts_cache_key(
            user_id=auth_user_id
        )
        resp = await redis.get(cache_key)
        if resp:
            response = orjson.loads(resp)
            return response

        response_data = await self.get_all_immediate_child_accounts(headers=headers)

        if response_data:
            await redis.set(
                cache_key,
                orjson.dumps(response_data),
                ex=ALL_IMMEDIATE_CHILD_ACCOUNTS_CACHE_TTL,
            )
        return response_data

    async def get_immediate_child_accounts(self, headers: dict | None) -> dict:
        """
        Fetches the accounts list from the User Service.

        Parameters
        ----------
        page: int
            The page number
        size: int
            The number of records per page
        search: str
            The Keyword to search the data.
        headers : dict, optional
            The headers to be sent in the request (default is None).

        Returns
        -------
        Page[UserResponse]
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_IMMEDIATE_CHILD_ACCOUNTS}?"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.get(url, headers=headers)
            # print(response)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_immediate_child_accounts_by_ids(
        self, headers: dict | None, user_ids: list[UUID], inverse: bool
    ) -> Page[UsernameResponse]:
        """
        Fetches the accounts list from the User Service.

        Parameters
        ----------
        headers : dict, optional
            The headers to be sent in the request (default is None).
        user_ids: list[UUID]
        inverse: bool

        Returns
        -------
        Page[UserResponse]
            The user's information.

        Raises
        ------
        Exception
            If the request to the User Service fails.
        """

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{UserServiceURLs.GET_IMMEDIATE_CHILD_ACCOUNTS_BY_ID}?"

            endpoint += f"inverse={inverse}"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            user_ids_ = [str(user_id) for user_id in user_ids]

            # Call API
            response = await client.post(
                url, headers=headers, json={"user_ids": user_ids_}
            )
            # print(response)
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def update_user_rate(
        self, headers: dict | None, user_id: UUID, user_rate: float
    ) -> dict:
        """
        Update User Rate
        :param headers: Headers
        :param user_id: User ID
        :param user_rate: User Rate
        :return:
        """

        # Get headers
        headers = self.get_api_headers(headers)
        endpoint = UserServiceURLs.UPDATE_USER_RATE.format(user_id=user_id)

        url = urljoin(self.BASE_URL, endpoint)

        query_params = {}
        query_params["user_rate"] = user_rate

        async with httpx.AsyncClient() as client:
            response = await client.patch(url, headers=headers, params=query_params)

        # Handle the response
        response = response.json()
        if response.get("code") == status.HTTP_200_OK:
            return response
        exception_class = status_code_to_exception.get(response.get("code"))()

        if exception_class:
            exception_class.message = response.get("message")
            raise exception_class

    async def get_user_activity_log_for_multiple_users(
        self, user_ids: list[str], headers: dict
    ) -> dict:
        """
        headers: Headers to be sent in the request
        :param : user id
        :return: user activity log details
        """
        headers = self.get_api_headers(headers)
        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            url = urljoin(self.BASE_URL, UserServiceURLs.GET_USER_ACTIVITY_LOG_USERS)

            response = await client.post(
                url, json={"user_ids": user_ids}, headers=headers
            )
        if response.status_code == status.HTTP_200_OK:
            return response.json()

        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()
