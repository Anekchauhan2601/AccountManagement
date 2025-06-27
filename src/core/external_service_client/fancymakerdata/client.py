import logging
from datetime import datetime
from typing import Dict, Optional

import httpx
from fastapi import status

from config import settings
from core.exceptions import status_code_to_exception
from core.external_service_client.fancymakerdata.constants import (
    FancyConstants,
    FancyDataURLs,
)


class FancyDataClient:
    """
    A client for interacting with the FancyData API.

    This class provides methods to retrieve market details and other data from
    the FancyData service.

    Attributes:
        BASE_URL (str): The base URL for the FancyData API, fetched from settings.
    """

    BASE_URL = settings.FANCYDATA_SERVICE_URL
    logging.info(f"This is the base URL for FancyData: {BASE_URL}")

    def get_api_headers(self, additional_header: dict | None = None):
        """
        Creates a generic headers like Accept and Content-Type
            Args: additional_headers (if any)
            :Returns:
            Dict: A dictionary containing the headers
        """
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        return headers if not additional_header else {**headers, **additional_header}

    async def market_details_list(
        self,
        headers: dict,
        market_ids: list[int],
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> Optional[Dict]:
        """
        Fetch details of fancy markets for the specified market IDs and optional date range.
        Returns:
            Optional[Dict]: The response data as a dictionary if the request is successful, otherwise raises an exception.
        """

        headers = self.get_api_headers(headers)

        async with httpx.AsyncClient(
            timeout=FancyConstants.API_TIMEOUT.value
        ) as client:
            # Step 1: Construct API URL
            endpoint = f"{FancyDataURLs.FANCY_MARKET_DETAILS_LIST}"
            url = self.BASE_URL + endpoint

            # Step 2: Prepare Request Payload
            payload = {
                "market_ids": market_ids,
                "start_date": str(start_date) if start_date else None,
                "end_date": str(end_date) if end_date else None,
            }

            # Step 3: Send API Request
            response = await client.post(url, json=payload, headers=headers)

        # Step 4: Handle Response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def event_market_details(self, event_id: int, headers: dict) -> dict | None:
        """
        Asynchronously get fancy about events from the BookMakerData API.

        :param event_id: The event identifier of the bet placed under.
        :return: The response from the API if the request is successful, otherwise None.

        """

        headers = self.get_api_headers(headers)

        async with httpx.AsyncClient(
            timeout=FancyConstants.API_TIMEOUT.value
        ) as client:
            # Generate API endpoint
            endpoint = f"{FancyDataURLs.FANCY_MARKET_DETAILS_WITH_ODDS}/{event_id}/markets/odds"
            url = self.BASE_URL + endpoint
            # Call API
            response = await client.get(url, headers=headers)

        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()
