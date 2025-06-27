import os
from datetime import datetime
from urllib.parse import urljoin

import httpx
from exceptions import status_code_to_exception
from external_service_client.bettingengine.constants import BettingEngineURLs
from external_service_client.userservice.constants import StatusCode


class BettingEngineClient:
    """
    A class to represent a client for the BettingEngine Service.

    Attributes
    ----------
    BASE_URL : str
        The base URL for the BettingEngine Service.
    """

    BASE_URL = os.environ["BETTING_ENGINE_URL"]

    async def make_get_api_call(self, url: str, headers: dict, params: dict):
        """
        Makes a GET request to the BettingEngine Service.

        Parameters
        ----------
        url : str
            The URL to make the request to.
        headers : dict
            The headers to send in the request.

        Returns
        -------
        dict
            The response from the BettingEngine Service.
        """
        # try:
        async with httpx.AsyncClient() as client:
            print(url)
            response = await client.get(url, headers=headers, params=params)
            return response
        # except Exception:
        #     raise APICallFailed

    def get_api_headers(self, additional_header: dict | None = None):
        """
        Creates a generic headers like Accept and Content-Type
            Args: additional_headers (if any)
            :Returns:
            Dict: A dictionary containing the headers
        """
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        return headers if not additional_header else {**headers, **additional_header}

    async def get_bets(
        self, headers: dict, start_datetime: datetime, end_datetime: datetime
    ) -> dict:
        """
        Get bets
        :param headers: Headers to be sent in the request
        :param user_ids: List of user ids
        :return: Upline users
        """
        headers = self.get_api_headers(headers)

        # Generate API endpoint
        endpoint = f"{BettingEngineURLs.GET_BETS}"

        url = urljoin(self.BASE_URL, endpoint)

        params = {"start_datetime": start_datetime, "end_datetime": end_datetime}

        # Call API
        response = await self.make_get_api_call(url, headers, params)

        # Handle the response
        if response.status_code == StatusCode.SUCCESS:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()
