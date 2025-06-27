import logging
import os
from typing import List
from uuid import UUID

import httpx
from exceptions import (
    InvalidUsernamePassword,
    NotEnoughPermissions,
    status_code_to_exception,
)
from external_service_client.userservice.constants import StatusCode, UserServiceURLs
from external_service_client.userservice.schemas import LoginResponse


class UserServiceClient:
    """
    A class to represent a client for the User Service.

    Attributes
    ----------
    BASE_URL : str
        The base URL for the User Service.
    """

    BASE_URL = os.environ["USER_SERVICE_URL"]

    async def make_post_api_call(self, url: str, headers: dict, request_body: dict):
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
                response = await client.post(
                    url, headers=headers, json=request_body, timeout=15
                )
                return response
        except Exception as e:
            logging.error(f"Error occurred while making API call: {e}", exc_info=True)
            raise e

    def get_api_headers(self, additional_header: dict | None = None):
        """
        Creates a generic headers like Accept and Content-Type
            Args: additional_headers (if any)
            :Returns:
            Dict: A dictionary containing the headers
        """
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        return headers if not additional_header else {**headers, **additional_header}

    async def auth_login(
        self, username: str, password: str, is_b2b: bool
    ) -> LoginResponse:
        """
        Attempts user login with the User Service.
        Parameters
        ----------
        username: str
             The account username
        password: str
            The account password
        headers : dict, optional
            The headers to be sent in the request (default is None).
        Returns
        -------
        LoginResponse
            The LoginResponse object with user login details
        Raises
        ------
        Exception
            If the request to the User Service fails.
        """
        # Generate API endpoint
        login_url = self.BASE_URL + UserServiceURLs.AUTH_LOGIN

        # Get headers
        headers = self.get_api_headers()

        response = await self.make_post_api_call(
            login_url,
            headers,
            {
                "username": username,
                "password": password,
                "remember_me": False,
                "is_b2b": is_b2b,
            },
        )

        if response.status_code != StatusCode.CREATED:
            raise InvalidUsernamePassword

        response_data = response.json()
        data = response_data.get("data", {})
        access_token = data.get("access_token")
        # access_token will not be there for mfa_response
        if access_token:
            return LoginResponse(**data)
        raise NotEnoughPermissions

    async def get_upline_accounts(self, bettor_ids: List[UUID]) -> dict:
        """
        Fetches the accounts from the User Service by user id.

        Parameters
        ----------
        bettor_ids: List[UUID]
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

        headers = self.get_api_headers()
        # Ensure the Content-Type is set to application/json
        headers.setdefault("Content-Type", "application/json")

        url = self.BASE_URL + UserServiceURLs.GET_UPLINE_ACCOUNTS
        payload = [str(id_) for id_ in bettor_ids]

        logging.info(
            f"Fetching upline accounts using POST. URL: {url} Payload: {payload}"
        )

        async with httpx.AsyncClient() as client:
            response = await client.post(url, json=payload, headers=headers, timeout=15)

        if response.status_code == StatusCode.SUCCESS:
            return response.json()
        else:
            exception_class = status_code_to_exception.get(response.status_code)
            if exception_class:
                raise exception_class()
            else:
                raise Exception(
                    f"Request failed with status code: {response.status_code}"
                )
