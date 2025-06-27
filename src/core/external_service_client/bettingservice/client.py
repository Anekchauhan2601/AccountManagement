import logging
from datetime import datetime
from typing import List
from urllib.parse import urljoin
from uuid import UUID

import httpx
from fastapi import status
from fastapi_pagination import Page, Params
from tenacity import retry, stop_after_attempt, wait_exponential_jitter

from apps.accounts.exceptions import APICallFailed
from apps.accounts.schemas.response import (
    BetModelTickerListResponse,
    MarketTotalPnLResponse,
)
from apps.accounts.types import BetMarketSource, BetStatusType
from apps.constants import RetryConstants
from config import settings
from core.exceptions import status_code_to_exception
from core.external_service_client.bettingservice.constants import (
    BettingConstants,
    BettingServiceURLs,
)
from core.external_service_client.bettingservice.response import (
    B2BEventDetailResponse,
    SettledBetsResponse,
    UserWisePnLMarketResponse,
)


class BettingServiceClient:
    """
    A class to represent a client for the User Service.

    Attributes
    ----------
    BASE_URL : str
        The base URL for the Betting Service.
    """

    BASE_URL = settings.BETTING_SERVICE_URL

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

    async def get_settled_bets(
        self, headers: dict | None, bet_ids: list[int]
    ) -> List[SettledBetsResponse]:
        """
        Fetches settled bet information from the betting service.

        Parameters
        ----------
        headers : dict, optional
            Headers to be sent in the request. Defaults to None.
        bet_ids : list of int
            List of bet IDs for which settled bet information is requested.

        Returns
        -------
        List[SettledBetsResponse]
            A list of settled bet responses containing information about settled bets.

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

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{BettingServiceURLs.GET_SETTLED_BETS}?"

            if bet_ids:
                for bet_id in bet_ids:
                    endpoint += f"bet_ids={bet_id}&"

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

    async def get_pnl_by_user_ids(
        self, headers: dict | None, user_ids: list[UUID], market_id: str
    ):

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{BettingServiceURLs.PNL_BY_USER_IDS}?"

            query_params = {}

            query_params["market_id"] = market_id

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            # Call API
            response = await client.post(
                url, headers=headers, params=query_params, json={"user_ids": user_ids}
            )
        # Handle the response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_downline_bettor_multple_users(
        self,
        headers: dict | None,
        user_ids: list[UUID] | None = None,
        bet_status: list[BetStatusType] | None = None,
        market_source: list[BetMarketSource] | None = None,
        bet_id: int | None = None,
        event_id: int | None = None,
    ) -> List[BetModelTickerListResponse]:
        """
        Fetches settled bet information from the betting service.

        Parameters
        ----------
        headers : dict, optional
            Headers to be sent in the request. Defaults to None.
        user_ids : list of UUID
            List of user IDs for which bet information is requested.
        bet_status : str
            Bet status for which bet information is requested.
        bet_id : int
            Bet ID for which bet information is requested.
        event_id : int
            Event ID for which bet information is requested.

        Returns
        -------
        List[BetModelTickerListResponse]
            A list of bet model ticker responses containing information about bets.

        Raises
        ------
        BetServiceException
            If the request to the betting service fails.

        """

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{BettingServiceURLs.GET_BETS_LIST}?"

            user_ids_ = None

            if user_ids is not None:
                user_ids_ = [str(user_id) for user_id in user_ids]

            if bet_status:
                for sta in bet_status:
                    endpoint += f"bet_status={sta}&"
            if market_source:
                for source in market_source:
                    endpoint += f"market_source={source}&"
            if event_id:
                endpoint += f"event_id={event_id}&"

            if bet_id:
                endpoint += f"bet_id={bet_id}&"

            url = urljoin(self.BASE_URL, endpoint)

            # Get headers
            headers = self.get_api_headers(headers)

            body = {"user_ids": user_ids_}

            response = await client.post(url, headers=headers, json=body)
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_users_and_market_wise_pnl(
        self,
        params: Params,
        headers: dict | None,
        user_ids: list[str],
        market_id: str | None = None,
    ) -> Page[UserWisePnLMarketResponse]:
        """
        Fetch users' Profit and Loss (PnL) data for a specific market with pagination.
        Returns:
            Page[UserWisePnLMarketResponse]: A paginated response containing the PnL data for users in the market.
        """
        async with httpx.AsyncClient() as client:
            # Step 1: Construct API URL
            endpoint = f"{BettingServiceURLs.PNL_MARKETS_BY_USER_IDS}?"
            endpoint += f"page={params.page}&size={params.size}"
            url = urljoin(self.BASE_URL, endpoint)

            # Step 2: Prepare Headers
            headers = self.get_api_headers(headers)

            # Step 3: Prepare Request Body
            body = {"user_ids": user_ids, "market_id": market_id}

            # Step 4: Make API Call
            response = await client.post(url, headers=headers, json=body)

        # Step 5: Handle Response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_users_and_market_wise_pnl_list(
        self,
        headers: dict | None,
        user_ids: list[str],
        market_ids: list[str],
        from_betfair: bool,
        event_details: list[dict] | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        has_details: bool = False,
        commission_details: list[dict | None] = [],
    ) -> list[MarketTotalPnLResponse]:
        """
        Fetch Profit and Loss (PnL) data for multiple markets and users.
        Returns:
            list[MarketTotalPnLResponse]: A list of PnL data for the specified markets and users.
        """
        async with httpx.AsyncClient() as client:
            # Step 1: Construct API URL
            endpoint = f"{BettingServiceURLs.PNL_MARKETS_IDS_BY_USER_IDS}"
            url = urljoin(self.BASE_URL, endpoint)

            # Step 2: Prepare Headers
            headers = self.get_api_headers(headers)

            # Step 3: Prepare Request Body
            body = {
                "user_ids": user_ids,
                "market_ids": market_ids,
                "from_betfair": from_betfair,
                "event_details": (
                    event_details if event_details and len(event_details) else None
                ),
                "start_date": str(start_date) if start_date else None,
                "end_date": str(end_date) if end_date else None,
                "has_details": has_details,
                "commission_details": commission_details,
            }

            # Step 4: Make API Call
            response = await client.post(url, headers=headers, json=body)

        # Step 5: Handle Response
        if response.status_code == status.HTTP_200_OK:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_sports_by_ids(
        self, headers: dict | None, sport_ids: list[int] | None = None
    ) -> List[dict]:

        async with httpx.AsyncClient() as client:
            # Generate API endpoint
            endpoint = f"{BettingServiceURLs.GET_SPORTS_BY_IDS}?"

            if sport_ids:
                for sports_id in sport_ids:
                    endpoint += f"sport_ids={sports_id}&"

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

    async def market_details_list(
        self,
        headers: dict,
        market_ids: list[str],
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
            timeout=BettingConstants.API_TIMEOUT.value
        ) as client:
            # Step 1: Construct the API URL
            endpoint = f"{BettingServiceURLs.BETFAIR_MARKET_DETAILS_LIST}"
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
            response = await client.get(url, headers=headers)
        # Handle the response
        if response.status_code == 200:
            return response.json()
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()
