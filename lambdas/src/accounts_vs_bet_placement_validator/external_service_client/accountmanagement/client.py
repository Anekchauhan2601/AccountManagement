import logging
import os
from uuid import UUID

import httpx
from exceptions import APICallFailed, status_code_to_exception
from external_service_client.accountmanagement.constants import AccountManagementURLs
from external_service_client.userservice.constants import StatusCode


class AccountManagementClient:
    """
    A class to represent a client for the Account Management.

    Attributes
    ----------
    BASE_URL : str
        The base URL for the Account Management Service.
    """

    BASE_URL = os.environ["ACCOUNT_MANAGEMENT_URL"]

    async def make_patch_api_call(self, url: str, headers: dict, request_body: dict):
        """
        Makes a PATCH request to the Account Management Service.

        Parameters
        ----------
        url : str
            The URL to make the request to.
        headers : dict
            The headers to send in the request.

        Returns
        -------
        dict
            The response from the Account Management Service.
        """
        try:
            async with httpx.AsyncClient() as client:
                response = await client.patch(url, headers=headers, json=request_body)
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

    async def patch_bettor_balance(
        self, headers: dict, account_id: UUID, bets_ids_amounts: list
    ) -> dict:
        """
        :param account_id: User Account ID
        :param bets_ids_amounts: Bet IDs Amounts
        :return:
        """
        # Generate API endpoint
        endpoint = AccountManagementURLs.PATCH_BETTOR_BALANCE.format(
            account_id=account_id
        )

        url = self.BASE_URL + endpoint

        headers = self.get_api_headers(headers)

        # Call API
        logging.info(bets_ids_amounts)
        response = await self.make_patch_api_call(
            url, headers, {"bets_ids_amounts": bets_ids_amounts}
        )
        # Handle the response
        if response.status_code == StatusCode.SUCCESS:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def patch_manager_balance(
        self, headers: dict, account_id: UUID, missing_manager_exposures: list
    ) -> dict:
        """
        :param account_id: User Account ID
        :param missing_manager_exposures: Missing Manager Exposures
        :return:
        """
        # Generate API endpoint
        endpoint = AccountManagementURLs.PATCH_MANAGER_BALANCE.format(
            account_id=account_id
        )

        url = self.BASE_URL + endpoint
        logging.info(missing_manager_exposures)

        headers = self.get_api_headers(headers)

        # Call API
        response = await self.make_patch_api_call(
            url, headers, {"missing_manager_exposures": missing_manager_exposures}
        )
        # Handle the response
        if response.status_code == StatusCode.SUCCESS:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()
