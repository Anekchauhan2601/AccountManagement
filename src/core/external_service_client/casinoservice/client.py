from datetime import datetime
from urllib.parse import urljoin
from uuid import UUID

import httpx
from fastapi import status
from fastapi_pagination import Page, Params

from config import settings
from core.exceptions import status_code_to_exception
from core.external_service_client.bettingservice.response import (
    UserWisePnLMarketResponse,
)
from core.external_service_client.casinoservice.constants import CasinoServiceURLs
from core.external_service_client.casinoservice.response import (
    MinimalSettledGameResponse,
)


class CasinoServiceClient:
    BASE_URL = settings.CASINO_SERVICE_URL

    def get_api_headers(self, additional_header: dict | None = None):

        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        return headers if not additional_header else {**headers, **additional_header}

    async def fetch_settled_casino_games(
        self,
        params: Params,
        headers: dict | None,
        search: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        user_id: UUID | None = None,
        has_pagination: bool | None = True,
    ) -> Page[UserWisePnLMarketResponse]:
        async with httpx.AsyncClient() as client:
            # Step 1: Construct API URL
            endpoint = f"{CasinoServiceURLs.CASINO_SETTLED_MARKETS}?"
            endpoint += (
                f"page={params.page}&size={params.size}&has_pagination={has_pagination}"
            )
            if search:
                endpoint += f"&search={search}"
            if user_id:
                endpoint += f"&user_id={user_id}"
            if start_date and end_date:
                endpoint += f"&start_date={start_date}&end_date={end_date}"
            url = urljoin(self.BASE_URL, endpoint)

            # Step 2: Prepare Headers
            headers = self.get_api_headers(headers)

            # Step 4: Make API Call
            response = await client.get(url, headers=headers)

        # Step 5: Handle Response
        if response.status_code == status.HTTP_200_OK:
            return response.json()["data"]
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()

    async def get_total_pnl(
        self,
        headers: dict | None,
        search: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        user_id: UUID | None = None,
    ) -> list[MinimalSettledGameResponse]:
        async with httpx.AsyncClient() as client:
            # Step 1: Construct API URL
            endpoint = f"{CasinoServiceURLs.CASINO_SETTLED_TOTAL_PNL}?"

            if search:
                endpoint += f"&search={search}"
            if user_id:
                endpoint += f"&user_id={user_id}"
            if start_date and end_date:
                endpoint += f"&start_date={start_date}&end_date={end_date}"
            url = urljoin(self.BASE_URL, endpoint)

            # Step 2: Prepare Headers
            headers = self.get_api_headers(headers)

            # Step 4: Make API Call
            response = await client.get(url, headers=headers)

        # Step 5: Handle Response
        if response.status_code == status.HTTP_200_OK:
            return response.json()["data"]
        exception_class = status_code_to_exception.get(response.status_code)
        if exception_class:
            raise exception_class()
