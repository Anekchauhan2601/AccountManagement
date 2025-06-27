import json
import logging
import os
from typing import List
from urllib.parse import urljoin

import httpx
from exceptions import status_code_to_exception
from external_service_client.bettingservice.constants import (
    BettingServiceURLs,
    StatusCode,
    Type,
)
from external_service_client.bettingservice.response import (
    B2BEventDetailResponse,
    MarketBetResponse,
    SelectionIdResponse,
)


class BettingServiceClient:
    """
    A class to represent a client for the User Service.

    Attributes
    ----------
    BASE_URL : str
        The base URL for the Betting Service.
    """

    BASE_URL = os.environ["BETTING_ENGINE_URL"]
    logging.info(f"This is base url for betting engine: {BASE_URL}")

    def get_api_headers(self, additional_header: dict | None = None):
        """
        Creates a generic headers like Accept and Content-Type
            Args: additional_headers (if any)
            :Returns:
            Dict: A dictionary containing the headers
        """
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        return headers if not additional_header else {**headers, **additional_header}

    async def get_market_details(
        self, headers: dict, market_id: str, type: Type | None = None
    ) -> MarketBetResponse:
        """
        Fetches market information from the betting service.

        Parameters
        ----------
        market_id : str

        Returns
        -------
        A response contains market information.

        Raises
        ------
        BetServiceException
            If the request to the betting service fails.
        """

        headers = self.get_api_headers(headers)

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{BettingServiceURLs.GET_MARKET_INFORMATION}?"

            endpoint += f"market_id={market_id}"

            if type:
                endpoint += f"&type={type}"

            url = self.BASE_URL + endpoint

            logging.info(f"This is url for getting market information: {url}")
            # Call API
            response = await client.get(url, headers=headers, timeout=15)
        # Handle the response
        if response.status_code == StatusCode.SUCCESS:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_bets_data(
        self, bet_ids: list[int], headers: dict | None = None
    ) -> List[SelectionIdResponse]:
        """
        Fetches bets data information from the betting service.

        Parameters
        ----------
        headers : dict, optional
            Headers to be sent in the request. Defaults to None.
        bet_ids : list of int
            List of bet IDs for which settled bet information is requested.

        Returns
        -------
        List[SelectionIdResponse]
            A list of bets data responses containing information about bets.

        Raises
        ------
        BetServiceException
            If the request to the betting service fails.

        Notes
        -----
        This method sends a request to the betting service to retrieve information about
        settled bets. The `headers` parameter can be used to include additional headers
        in the request. The `bet_ids` parameter specifies the bet IDs for which the settled
        bet information is requested.
        """

        headers = self.get_api_headers(headers)

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            url_fragments = []
            for id_ in bet_ids:
                url_fragment = f"bet_ids={id_}"
                url_fragments.append(url_fragment)
            endpoint = f"{BettingServiceURLs.GET_BETS_DATA}?" + "&".join(url_fragments)

            url = self.BASE_URL + endpoint

            logging.info(f"This is settled bets url: {url}")
            # Call API
            response = await client.get(url, headers=headers, timeout=15)
        # Handle the response
        if response.status_code == StatusCode.SUCCESS:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def update_pnl_market_and_user_wise(
        self, user_id, market_id, user_market_pnl, headers: dict | None = None
    ) -> List[SelectionIdResponse]:
        """
        Update the Profit and Loss (PnL) for a specific user in a specific market.

        This method sends an asynchronous PUT request to update the PnL for the given user and market.
        The request is made to an external betting service using the provided user ID, market ID, and PnL value.
        """

        headers = self.get_api_headers(headers)

        async with httpx.AsyncClient() as client:
            url = self.BASE_URL + BettingServiceURLs.UPDATE_PNL_MARKET_BY_USER
            payload = {
                "user_id": user_id,
                "market_id": market_id,
                "user_market_pnl": user_market_pnl,
            }
            # Serialize the payload to a JSON string
            payload_json = json.dumps(payload)
            # send a PATCH request to the API endpoint
            response = await client.put(
                url, content=payload_json, headers=headers, timeout=15
            )
        # Handle the response
        if response.status_code == StatusCode.SUCCESS:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_event_by_ids(
        self, event_ids: list[int], headers: dict
    ) -> List[B2BEventDetailResponse]:
        """
        Args:
            event_ids (list[UUID]): A list of user IDs to filter the PnL data.
        Returns:
            Page[UserWisePnLMarketResponse]: A paginated response containing the PnL data for users in the market.
        """
        headers = self.get_api_headers(headers)

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{self.BASE_URL}{BettingServiceURLs.EVENTS}?"
            if event_ids:
                for event_id in event_ids:
                    endpoint += f"event_ids={event_id}&"

            url = urljoin(self.BASE_URL, endpoint)

            # Call API
            response = await client.get(url, headers=headers, timeout=15)
        # Handle the response
        if response.status_code == StatusCode.SUCCESS:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()
