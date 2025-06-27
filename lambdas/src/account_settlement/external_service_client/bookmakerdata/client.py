import logging
import os

import httpx
from external_service_client.bettingservice.constants import StatusCode
from external_service_client.bookmakerdata.constants import (
    BookMakerConstants,
    BookMakerDataURLs,
)


class BookMakerDataClient:
    """
    A class to represent a client for the Account Management Service.
    """

    BASE_URL = os.environ["BOOKMAKERDATA_SERVICE_URL"]
    logging.info(f"This is base url for bookmakerdata url: {BASE_URL}")

    def get_api_headers(self, additional_header: dict | None = None):
        """
        Creates a generic headers like Accept and Content-Type
            Args: additional_headers (if any)
            :Returns:
            Dict: A dictionary containing the headers
        """
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        return headers if not additional_header else {**headers, **additional_header}

    async def market_details(self, market_id: int, headers: dict) -> dict | None:
        """
        Asynchronously get bookmaker about events from the BookMakerData API.

        :param market_id: The event identifier of the bet placed under.
        :return: The response from the API if the request is successful, otherwise None.

        """

        headers = self.get_api_headers(headers)

        async with httpx.AsyncClient(
            timeout=BookMakerConstants.API_TIMEOUT.value
        ) as client:
            # Generate API endpoint
            endpoint = f"{BookMakerDataURLs.BOOKMAKER_MARKET_DETAILS}/{market_id}"
            url = self.BASE_URL + endpoint
            # Call API
            response = await client.get(url, headers=headers, timeout=15)

        # Handle the response
        if response.status_code == StatusCode.SUCCESS:
            return response.json()
