import logging
from datetime import datetime

import httpx
from fastapi import status

from config import settings
from core.external_service_client.bookmakerdata.constants import (
    BookMakerConstants,
    BookMakerDataURLs,
)


class BookMakerDataClient:
    """
    A client for interacting with the BookMakerData API.

    This class provides methods to communicate with the BookMakerData API,
    specifically for retrieving market details and other bookmaker-related information.

    Attributes:
        BASE_URL (str): The base URL for the BookMakerData API, fetched from settings.
    """

    BASE_URL = settings.BOOKMAKER_SERVICE_URL
    logging.info(f"This is the base URL for BookMakerData: {BASE_URL}")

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
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> dict | None:
        """
        Fetch details of bookmaker markets for the specified market IDs and optional date range.
        Returns:
            Optional[dict]: The response data as a dictionary if the request is successful, otherwise `None`.
        """
        headers = self.get_api_headers(headers)

        async with httpx.AsyncClient(
            timeout=BookMakerConstants.API_TIMEOUT.value
        ) as client:
            # Step 1: Construct the API URL
            endpoint = f"{BookMakerDataURLs.BOOKMAKER_MARKET_DETAILS_LIST}"
            url = self.BASE_URL + endpoint

            # Step 2: Prepare Request Payload
            payload = {
                "market_ids": market_ids,
                "start_date": str(start_date) if start_date else None,
                "end_date": str(end_date) if end_date else None,
            }

            # Step 3: Send API Request
            response = await client.post(url, json=payload, headers=headers)

        # Step 4: Handle the Response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        else:
            logging.error(
                f"Failed to fetch market details. Status code: {response.status_code}, Response: {response.text}"
            )
            return None
