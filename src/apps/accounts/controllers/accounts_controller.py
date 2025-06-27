from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Path, Query, Request, status
from fastapi.responses import StreamingResponse
from fastapi_pagination import Page, Params
from sqlalchemy import select

from apps.account_data_exporter.services.account_data_exporter import (
    AccountDataExporterService,
)
from apps.account_statements.services.account_statements import AccountStatementService
from apps.accounts.constants import TransactionCodeConstants, UserPermissions
from apps.accounts.exceptions import (
    AmountGreaterThanZero,
    FieldRequired,
    InvalidDateException,
    SearchAndFilterRequired,
    SortByAndSortOrderRequired,
    UserNotFound,
)
from apps.accounts.models import (
    ManagersDownlineOngoingBetsModel,
    OngoingBetsMarketsBalanceModel,
)
from apps.accounts.schemas.request import (
    AccountUserRateRequest,
    BasePointRequest,
    CasinoBalanceUpdateRequest,
    CreateAccountRequest,
    MissingBetRequest,
    MissingManagersExposureRequest,
    TransactionRequest,
    UpdateAccountRequest,
    UpdateCommentRequest,
    UserRateRequest,
)
from apps.accounts.schemas.response import (
    AccountBettorUserResponse,
    AccountDetailsResponse,
    AccountUserRateResponse,
    AvailableBalanceResponse,
    BettorAccountStatementResponse,
    CasinoBalanceUpdateResponse,
    CreditHistoryResponse,
    DownlineAccountStatementResponse,
    OwnAccountStatementResponse,
    PaginatedAccountAllDownlineUserResponse,
    PaginatedBankingAccountResponse,
    PaginatedDownlineAccountResponse,
    PaginatedMarketTotalPnLResponse,
    PaginatedRelatedAccountResponse,
    PaginatedSettledGameResponse,
    TotalCasinoPNLResponse,
    TotalClientBookResponse,
    TotalOwnBookResponse,
    TotalSportsTabResponse,
    UserClientBookResponse,
    UsersAccountResponse,
)
from apps.accounts.types import (
    AccountAllDownlineUserSortByType,
    AccountUsersSearchKey,
    BasePointRequestType,
    BetMarketSource,
    BetStatusType,
    ColumnLevelFilter,
    DataExportGoalType,
    ExportUserType,
    FileType,
    FilterTransactionType,
    FilterType,
    SettledBettingType,
    SortByType,
    SortType,
    TransactionRequestType,
    Type,
    UserSearchKey,
)
from apps.accounts_manager.services.account_manager import AccountManagerService
from apps.accounts_manager.services.balance_manager import BalanceManagerService
from apps.accounts_manager.services.finance_manager import FinanceManagerService
from apps.constants import MarketSourceTypes
from apps.transaction_manager.services.transaction_manager import (
    TransactionManagerService,
)
from apps.utils import CheckPermission, apply_and_sanitize_date_range
from core.db import async_session
from core.exceptions import (
    AccountSuspended,
    BadRequestError,
    BetLocked,
    DepositWithdraw,
    NotFoundError,
    UnauthorizedError,
)
from core.external_service_client.userservice.client import UserServiceClient
from core.external_service_client.userservice.response import BaseUserResponse
from core.types import RoleType, UserAccessType
from core.utils import logger
from core.utils.schemas.response import (
    AlreadyExistsResponse,
    BadRequestResponse,
    BaseResponse,
    CreatedResponse,
    ForbiddenResponse,
    NotFoundResponse,
    SuccessResponse,
    UnauthorizedResponse,
    UnprocessableEntityResponse,
)

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post(
    "",
    name="Create account.",
    status_code=status.HTTP_201_CREATED,
    description="An HTTP POST API to create a account",
    operation_id="create-account",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        409: {"model": AlreadyExistsResponse, "description": "Already exists"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def create_account(
    request: Annotated[CreateAccountRequest, Body()],
    user_: Annotated[
        BaseUserResponse,
        Depends(
            CheckPermission(UserPermissions.CREATE_ACCOUNT, UserAccessType.DOWNLINE)
        ),
    ],
    service: Annotated[AccountManagerService, Depends()],
) -> BaseResponse[CreatedResponse]:
    """
    Create a new account.

    An HTTP POST API to create an account.

    Args:
        request (CreateAccountRequest): The request body containing account creation data.
        service (BankingAccountService): An instance of the BankingAccountService.

    Returns:
        BaseResponse[CreatedResponse]: A response indicating the success of the account creation operation.

    Raises:
        HTTPException:
            - 401 Forbidden: If the user does not have permission to create an account.
            - 409 Conflict: If the account already exists.
            - 422 Unprocessable Entity: If the request data is invalid.
    """
    return BaseResponse(
        await service.create_account(**request.model_dump(), user_=user_)
    )


@router.delete(
    "/{account_id}",
    name="Delete accounts.",
    status_code=status.HTTP_200_OK,
    description="An HTTP DELETE API to delete an account",
    operation_id="delete-account",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
    dependencies=[
        Depends(
            CheckPermission(UserPermissions.CREATE_ACCOUNT, UserAccessType.DOWNLINE)
        )
    ],
)
async def delete_account(
    account_id: Annotated[UUID, Path()],
    service: Annotated[AccountManagerService, Depends()],
) -> BaseResponse[SuccessResponse]:
    """
    Delete an account.

    Deletes an account identified by the provided account_id.

    Args:
        account_id (UUID): The UUID of the account to be deleted.
        service (BankingAccountService): An instance of the BankingAccountService.

    Returns:
        BaseResponse[SuccessResponse]: A response indicating the success of the deletion operation.
        If the operation is successful, the response data will contain a SuccessResponse object.

    Raises:
        400: Bad Request - If the request is malformed.
        401: Unauthorized - If the user is not authorized to access the resource.
        422: Unprocessable Entity - If the request is unprocessable due to validation errors or other reasons.
    """

    return BaseResponse(await service.delete_account(account_id=account_id))


@router.put(
    "/{account_id}",
    name="Update accounts.",
    status_code=status.HTTP_200_OK,
    description="An HTTP PUT API to update an account",
    operation_id="update-account",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
    dependencies=[
        Depends(
            CheckPermission(UserPermissions.CREATE_ACCOUNT, UserAccessType.DOWNLINE)
        )
    ],
)
async def update_account(
    request_: Request,
    request: Annotated[UpdateAccountRequest, Body()],
    account_id: Annotated[UUID, Path()],
    service: Annotated[AccountManagerService, Depends()],
) -> BaseResponse[SuccessResponse]:
    """
    An HTTP PUT API to update an account.

    Args:
        request (UpdateAccountRequest): The request body containing the updated account data.
        account_id (UUID): The ID of the account to be updated.
        service (BankingAccountService): An instance of the BankingAccountService.

    Returns:
        BaseResponse[SuccessResponse]: A response indicating the success of the operation.

    Raises:
        HTTPException(401): If the user is unauthorized or forbidden to perform the operation.
        HTTPException(404): If the specified account is not found.
        HTTPException(422): If the request is unprocessable due to validation errors or other reasons.
    """
    return BaseResponse(
        await service.update_account(
            account_id=account_id, headers=request_.headers, **request.model_dump()
        )
    )


@router.put(
    "/{account_id}/user-rate",
    name="Update account user rate.",
    status_code=status.HTTP_200_OK,
    description="An HTTP PUT API to update an account",
    operation_id="update-user-rate",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def update_user_rate(
    account_id: Annotated[UUID, Path()],
    request: Request,
    request_: Annotated[UserRateRequest, Body()],
    service: Annotated[AccountManagerService, Depends()],
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
) -> BaseResponse[SuccessResponse]:
    """
    An HTTP PUT API to update an account.

    Args:
        request (Request): The request body containing the updated account user rate data.
        request_ (UserRateRequest): The request body containing the updated account user rate data.
        account_id (UUID): The ID of the account to be updated.
        service (BankingAccountService): An instance of the BankingAccountService.
        user (UserBaseResponse): An instance of the User.

    Returns:
        BaseResponse[SuccessResponse]: A response indicating the success of the operation.

    Raises:
        HTTPException(401): If the user is unauthorized or forbidden to perform the operation.
        HTTPException(404): If the specified account is not found.
        HTTPException(422): If the request is unprocessable due to validation errors or other reasons.
    """

    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}

    verify_transaction_code = await UserServiceClient().verify_transaction_code(
        transaction_code=request_.transaction_code, headers=headers
    )
    if verify_transaction_code.get("data").get("wrong_attempts") > 0:
        remaining_attempts = (
            TransactionCodeConstants.TRANSACTION_CODE_RETRIES
            - verify_transaction_code.get("data").get("wrong_attempts")
        )
        if remaining_attempts == 1:
            raise BadRequestError(
                message=f"The entered Transaction Code is invalid. You have only {remaining_attempts} attempt left"
            )
        raise BadRequestError(
            message=f"The entered Transaction Code is invalid. You have only {remaining_attempts} attempts left"
        )

    if not request_.transaction_code or request_.user_rate is None:
        raise FieldRequired
    return BaseResponse(
        await service.update_user_rate(
            headers=request.headers,
            user=user,
            account_id=account_id,
            **request_.model_dump(),
        )
    )


@router.get(
    "",
    name="Get Accounts",
    status_code=status.HTTP_200_OK,
    description="An HTTP GET API to get the list of accounts",
    operation_id="get-related-accounts",
    responses={
        400: {"model": BadRequestResponse, "description": "Bad Request"},
        403: {"model": ForbiddenResponse, "description": "Forbidden"},
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
    },
)
async def get_accounts(
    request: Request,
    user: Annotated[
        BaseUserResponse,
        Depends(CheckPermission(UserPermissions.MY_ACCOUNTS, UserAccessType.READ_ONLY)),
    ],
    params: Annotated[Params, Depends()],
    service: Annotated[AccountManagerService, Depends()],
    search: Annotated[str | None, Query()] = None,
    filter: Annotated[AccountUsersSearchKey | None, Query()] = None,
    sort_by: Annotated[SortByType | None, Query()] = None,
    sort_order: Annotated[SortType | None, Query()] = None,
    role: Annotated[RoleType, Query()] = None,
) -> BaseResponse[PaginatedRelatedAccountResponse]:
    """
    An HTTP GET API to get the list of accounts

    Args:
        request (Request): The HTTP request object.
        params (Params): Request parameters.
        service (BankingAccountService): An instance of BankingAccountService.
        search (str | None, optional): Search query string. Defaults to None.
        filter (AccountUsersSearchKey | None, optional): Filter query. Defaults to None.
        sort_by (SortByType | None, optional): Optional field to sort by. Defaults to None.
        sort_order (SortType | None, optional): Optional sort order. Defaults to None.
        role (RoleType, optional): Filter by user role.

    Returns:
        BaseResponse[Page[AccountResponse]]: A response containing the list of accounts.

    Raises:
        SearchAndFilterRequired: If either search or filter is specified but not both.

    Responses:
        400: Bad Request - If the request is malformed.
        401: Unauthorized - If the user is not authorized to access the resource.
        403: Forbidden - If the user does not have permission to access the resource.
    """

    if (search and not filter) or (not search and filter):
        raise SearchAndFilterRequired

    if (sort_by and not sort_order) or (not sort_by and sort_order):
        raise SortByAndSortOrderRequired

    return BaseResponse(
        await service.get_related_accounts(
            search=search,
            user=user,
            filter=filter,
            headers=request.headers,
            params=params,
            sort_by=sort_by,
            sort_order=sort_order,
            role=role,
        )
    )


@router.get(
    "/downline-accounts",
    name="Get Downline Accounts",
    status_code=status.HTTP_200_OK,
    description="An HTTP GET API to get the list of Downline accounts",
    operation_id="get-downline-related-accounts",
    responses={
        400: {"model": BadRequestResponse, "description": "Bad Request"},
        403: {"model": ForbiddenResponse, "description": "Forbidden"},
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
    },
    dependencies=[Depends(CheckPermission())],
)
async def get_donwline_accounts(
    params: Annotated[Params, Depends()],
    request: Request,
    service: Annotated[AccountManagerService, Depends()],
    current_user_id: Annotated[UUID, Query()],
    search: Annotated[str | None, Query()] = None,
    filter: Annotated[AccountUsersSearchKey | None, Query()] = None,
    sort_by: Annotated[SortByType | None, Query()] = None,
    sort_order: Annotated[SortType | None, Query()] = None,
    role: Annotated[RoleType, Query()] = None,
) -> BaseResponse[PaginatedDownlineAccountResponse]:
    if bool(search) ^ bool(filter):
        raise SearchAndFilterRequired

    if bool(sort_by) ^ bool(sort_order):
        raise SortByAndSortOrderRequired

    return BaseResponse(
        await service.get_downline_related_accounts(
            current_user_id=current_user_id,
            search=search,
            filter=filter,
            params=params,
            sort_by=sort_by,
            sort_order=sort_order,
            role=role,
            request=request,
        )
    )


@router.get(
    "/{account_id}/associated",
    name="Get Account Details",
    status_code=status.HTTP_200_OK,
    description="An HTTP GET API to get the list of account details.",
    operation_id="get-account-details",
    responses={
        400: {"model": BadRequestResponse, "description": "Bad Request"},
        403: {"model": ForbiddenResponse, "description": "Forbidden"},
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
    },
    dependencies=[
        Depends(CheckPermission(UserPermissions.BANKING, UserAccessType.READ_ONLY))
    ],
)
async def get_account_details(
    request: Request,
    account_id: Annotated[UUID, Path()],
    params: Annotated[Params, Depends()],
    service: Annotated[AccountManagerService, Depends()],
    search: Annotated[str | None, Query()] = None,
    filter: Annotated[UserSearchKey | None, Query()] = None,
    sort_by: Annotated[SortByType | None, Query()] = None,
    sort_order: Annotated[SortType | None, Query()] = None,
    ccy: Annotated[str | None, Query()] = None,
    user_rate: Annotated[float | None, Query()] = None,
    role: Annotated[RoleType, Query()] = None,
    is_suspend: Annotated[bool, Query()] = False,
) -> BaseResponse[PaginatedBankingAccountResponse]:
    """
    An HTTP GET API to get the list of account details.

    Args:
        request (Request): The HTTP request object.
        account_id (UUID): The ID of the account for which details are requested.
        params (Params): Request parameters.
        service (BankingAccountService): An instance of BankingAccountService.
        search (str | None, optional): Search query string. Defaults to None.
        filter (UserSearchKey | None, optional): Filter query. Defaults to None.
        sort_by (SortByType | None, optional): Optional field to sort by. Defaults to None.
        sort_order (SortType | None, optional): Optional sort order. Defaults to None.
        ccy (str, optional): Filter by currency code.
        user_rate (float, optional): Filter by user rate.
        role (RoleType, optional): Filter by user role.

    Returns:
        BaseResponse[Page[AccountResponse]]: A response containing the list of account details.

    Raises:
        SearchAndFilterRequired: If either search or filter is specified but not both.

    Responses:
        400: Bad Request - If the request is malformed.
        401: Unauthorized - If the user is not authorized to access the resource.
        403: Forbidden - If the user does not have permission to access the resource.
    """
    if (search and not filter) or (not search and filter):
        raise SearchAndFilterRequired

    if (sort_by and not sort_order) or (not sort_by and sort_order):
        raise SortByAndSortOrderRequired

    return BaseResponse(
        await service.find_child_accounts(
            account_id=account_id,
            search=search,
            filter=filter,
            headers=request.headers,
            params=params,
            sort_by=sort_by,
            sort_order=sort_order,
            ccy=ccy,
            role=role,
            user_rate=user_rate,
            is_suspend=is_suspend,
        )
    )


@router.get(
    "/{account_id}/filter",
    name="Get Account Filter Details",
    status_code=status.HTTP_200_OK,
    description="An HTTP GET API to get the list of account filter details.",
    operation_id="get-account-filter-details",
    responses={
        400: {"model": BadRequestResponse, "description": "Bad Request"},
        403: {"model": ForbiddenResponse, "description": "Forbidden"},
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
    },
    dependencies=[
        Depends(CheckPermission(UserPermissions.BANKING, UserAccessType.READ_ONLY))
    ],
)
async def get_account_filter_details(
    request: Request,
    account_id: Annotated[UUID, Path()],
    filter: Annotated[ColumnLevelFilter, Query()],
    service: Annotated[AccountManagerService, Depends()],
    is_suspend: Annotated[bool | None, Query()] = False,
) -> BaseResponse[dict]:
    """
    An HTTP GET API to get the list of account details.

    Args:
        request (Request): The HTTP request object.
        account_id (UUID): The ID of the account for which details are requested.
        service (BankingAccountService): An instance of BankingAccountService.
        filter (ColumnLevelFilter | None, optional): Filter query. Defaults to None.

    Returns:
        BaseResponse[dict]: A response containing the list of account details.

    Raises:
        SearchAndFilterRequired: If either search or filter is specified but not both.

    Responses:
        400: Bad Request - If the request is malformed.
        401: Unauthorized - If the user is not authorized to access the resource.
        403: Forbidden - If the user does not have permission to access the resource.
    """
    return BaseResponse(
        await service.find_child_accounts_with_filter(
            account_id=account_id,
            filter=filter,
            headers=request.headers,
            is_suspend=is_suspend,
        )
    )


@router.post(
    "/{account_id}/bets/unreserve",
    name="Unreserve Amount for Bettor",
    status_code=status.HTTP_200_OK,
    description="An HTTP POST API for unreserve amount",
    operation_id="unreserve-amount",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def unreserve_amount(
    service: Annotated[BalanceManagerService, Depends()],
    account_id: Annotated[UUID, Path()],
    original_reservation: Annotated[Decimal, Query(ge=0)],
    market_id: Annotated[str, Query()],
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
) -> BaseResponse[SuccessResponse]:
    """
    Unreserve a bet amount for a bettor.

    :param service: BalanceManagerService
    :param account_id: Account ID
    :param original_reservation: Original Reservation
    :param market_id: Market ID
    :param user: User
    :return: Success Response
    """
    return BaseResponse(
        await service.unreserve_amount(
            account_id=account_id,
            original_reservation=original_reservation,
            market_id=market_id,
            user=user,
        )
    )


@router.post(
    "/{account_id}/bets/reservation",
    name="Bet Reservation for Bettor",
    status_code=status.HTTP_200_OK,
    description="An HTTP POST API for bettor reservation",
    operation_id="bet-reservation",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def bet_reservation(
    service: Annotated[BalanceManagerService, Depends()],
    account_id: Annotated[UUID, Path()],
    market_id: Annotated[str, Query()],
    new_market_exp: Annotated[Decimal, Query(ge=0)],
    reserved_amount: Annotated[Decimal, Query(ge=0)],
    reservation_time: Annotated[Decimal, Query(gt=0)],
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    market_source: Annotated[MarketSourceTypes | None, Query()] = None,
) -> BaseResponse[SuccessResponse]:
    """
    Reserve a bet amount for a bettor, reservation can be 0 as well.

    :param service: The balance manager service to handle the reservation logic.
    :param account_id: The UUID of the bettor's account.
    :param new_market_exp: New Market Exposure
    :param market_id: The market ID for the bet.
    :param reserved_amount: The amount to reserve.
    :param reservation_time: The reservation time in seconds.
    :param user: The user performing the action.
    :param market_source: The source of the market (optional).
    :return: A BaseResponse containing a SuccessResponse indicating the operation was successful.
    """
    if user.bet_lock:
        raise BetLocked
    if user.is_suspend:
        raise AccountSuspended
    return BaseResponse(
        await service.reserve_bets(
            account_id=account_id,
            reservation_time=reservation_time,
            reserved_amount=reserved_amount,
            new_market_exp=new_market_exp,
            market_id=market_id,
            user=user,
            market_source=market_source,
        )
    )


@router.post(
    "/{account_id}/bets/placement",
    name="Update bettor balance.",
    status_code=status.HTTP_200_OK,
    description="An HTTP PATCH API to update bettor balance",
    operation_id="update-bettor-balance",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def update_bettor_balance(
    service: Annotated[BalanceManagerService, Depends()],
    account_id: Annotated[UUID, Path()],
    original_reservation: Annotated[Decimal, Query(ge=0)],
    updated_reservation: Annotated[Decimal, Query(ge=0)],
    total_market_reservation: Annotated[Decimal, Query(ge=0)],
    bet_id: Annotated[int, Query()],
    request: Request,
    market_id: Annotated[str, Query()],
    runner_id: Annotated[int, Query()],
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    market_source: Annotated[MarketSourceTypes | None, Query()] = None,
) -> BaseResponse[SuccessResponse]:
    """
    Update the balance of a bettor after a reservation change.

    :param service: The balance manager service to handle the balance update logic.
    :param account_id: The UUID of the bettor's account.
    :param original_reservation: The original reservation amount.
    :param updated_reservation: The updated reservation amount.
    :param total_market_reservation: The total market reservation amount.
    :param bet_id: The ID of the bet.
    :param market_id: The market ID for the bet.
    :param runner_id: The ID of the runner in the bet.
    :param user: The user performing the action.
    :param market_source: The source of the market (optional).
    :return: A BaseResponse containing a SuccessResponse indicating the operation was successful.
    """
    return BaseResponse(
        await service.update_bettor_balance(
            user=user,
            account_id=account_id,
            original_reservation=original_reservation,
            updated_reservation=updated_reservation,
            total_market_reservation=total_market_reservation,
            bet_id=bet_id,
            market_id=market_id,
            runner_id=runner_id,
            market_source=market_source,
            request=request,
        )
    )


@router.patch(
    "/{account_id}/transactions",
    name="Points transactions",
    status_code=status.HTTP_200_OK,
    description="An HTTP PATCH API to transfer the points",
    operation_id="points-transactions",
    responses={
        400: {"model": BadRequestResponse, "description": "Bad Request"},
        403: {"model": ForbiddenResponse, "description": "Forbidden"},
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def transactions(
    request: Request,
    account_id: Annotated[UUID, Path()],
    request_: Annotated[TransactionRequest, Body()],
    type: Annotated[TransactionRequestType, Query()],
    service: Annotated[TransactionManagerService, Depends()],
    user: Annotated[
        BaseUserResponse,
        Depends(CheckPermission(UserPermissions.BANKING, UserAccessType.INDIVIDUAL)),
    ],
) -> BaseResponse[list[dict[str, str]]] | BaseResponse[SuccessResponse]:
    """
    An HTTP PATCH API to allocate base points to a specific account.

    Parameters:
        - account_id (UUID): The unique identifier of the account to which base points will be allocated.
        - request_ (AllocateBasePoints): The request body containing the details of base points allocation.
        - service (TransactionManagerService): An instance of BankingAccountService dependency.
        - user (BaseUserResponse): The current user making the request, with specified permissions.

    Returns:
        - BaseResponse[SuccessResponse]: A response containing the result of the base points allocation.

    Raises:
        - HTTPException 400: Bad Request - If the request is malformed or invalid.
        - HTTPException 403: Forbidden - If the user does not have permission to perform the operation.
        - HTTPException 401: Unauthorized - If the user is not authenticated.
        - HTTPException 422: Unprocessable Entity - If the request body cannot be processed.
    """
    if user.deposit_withdrawal_lock:
        raise DepositWithdraw
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}

    verify_transaction_code = await UserServiceClient().verify_transaction_code(
        transaction_code=request_.transaction_code, headers=headers
    )
    if verify_transaction_code.get("data").get("wrong_attempts") > 0:
        remaining_attempts = (
            TransactionCodeConstants.TRANSACTION_CODE_RETRIES
            - verify_transaction_code.get("data").get("wrong_attempts")
        )
        if remaining_attempts == 1:
            raise BadRequestError(
                message=f"The entered Transaction Code is invalid. You have only {remaining_attempts} attempt left"
            )
        raise BadRequestError(
            message=f"The entered Transaction Code is invalid. You have only {remaining_attempts} attempts left"
        )

    match type:
        case TransactionRequestType.Settlement:
            if not request_.accounts:
                raise FieldRequired

            messages = []

            # list all user-ids
            user_ids = [user.to_account for user in request_.accounts]

            user_details = await UserServiceClient().get_user_by_id(
                headers=headers, user_ids=user_ids
            )
            user_data = user_details.get("data")
            if isinstance(user_data, list):
                user_map = {
                    user.get("id"): user.get("role")
                    for user in user_data
                    if isinstance(user, dict)
                }
            else:
                user_map = {
                    user_data.get("id"): user_data.get("role")
                }  # Or handle it in another appropriate way

            # Exposure calculation
            bettor_ids = []
            non_bettor_ids = []

            for user_id, user_info in user_map.items():
                if user_info == RoleType.BETTOR:
                    bettor_ids.append(user_id)
                else:
                    non_bettor_ids.append(user_id)
            user_exposure = {}

            async with async_session() as session:
                if bettor_ids:
                    bettors_exposure = await session.scalars(
                        select(OngoingBetsMarketsBalanceModel).where(
                            OngoingBetsMarketsBalanceModel.bettor_id.in_(bettor_ids),
                            OngoingBetsMarketsBalanceModel.deleted_at.is_(None),
                        )
                    )
                    if bettors_exposure:
                        bettors_exposure = bettors_exposure.all()

                        for data in bettors_exposure:
                            user_id = str(data.bettor_id)
                            if user_id not in user_exposure:
                                user_exposure.setdefault(user_id, 0)
                            user_exposure[user_id] += data.amount

                if non_bettor_ids:
                    non_bettors_exposure = await session.scalars(
                        select(ManagersDownlineOngoingBetsModel).where(
                            ManagersDownlineOngoingBetsModel.manager_id.in_(
                                non_bettor_ids
                            ),
                            ManagersDownlineOngoingBetsModel.deleted_at.is_(None),
                        )
                    )
                    if non_bettors_exposure:
                        non_bettors_exposure = non_bettors_exposure.all()

                        for data in non_bettors_exposure:
                            user_id = str(data.manager_id)
                            if user_id not in user_exposure:
                                user_exposure.setdefault(user_id, 0)
                            user_exposure[user_id] += data.amount

            for account in request_.accounts:
                to_account = account.to_account
                amount = account.amount
                current_profit_and_loss = account.current_profit_and_loss
                comments = account.comments if account.comments else None
                exposure = (
                    user_exposure.get(str(to_account))
                    if user_exposure.get(str(to_account))
                    else 0
                )

                if amount > 0:
                    deposit = await service.deposit_money(
                        current_user=user,
                        headers=request.headers,
                        to_user_id=to_account,
                        amount=amount,
                        current_profit_and_loss=current_profit_and_loss,
                        comments=comments,
                        messages=messages,
                        exposure=exposure,
                    )
                    messages = deposit

                if amount < 0:
                    withdraw = await service.withdraw_money(
                        current_user=user,
                        headers=request.headers,
                        to_user_id=to_account,
                        amount=amount,
                        current_profit_and_loss=current_profit_and_loss,
                        comments=comments,
                        messages=messages,
                        exposure=exposure,
                    )

                    messages = withdraw

            return BaseResponse(messages)


@router.patch(
    "/{account_id}/base-points",
    name="Base Points transactions",
    status_code=status.HTTP_200_OK,
    description="An HTTP PATCH API to transfer the base points",
    operation_id="base-points-transactions",
    responses={
        400: {"model": BadRequestResponse, "description": "Bad Request"},
        403: {"model": ForbiddenResponse, "description": "Forbidden"},
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def base_points(
    request: Request,
    account_id: Annotated[UUID, Path()],
    request_: Annotated[BasePointRequest, Body()],
    type: Annotated[BasePointRequestType, Query()],
    service: Annotated[TransactionManagerService, Depends()],
    user: Annotated[
        BaseUserResponse,
        Depends(CheckPermission(UserPermissions.BANKING, UserAccessType.INDIVIDUAL)),
    ],
) -> BaseResponse[list[dict[str, str]]] | BaseResponse[SuccessResponse]:
    """
    An HTTP PATCH API to allocate base points to a specific account.

    Parameters:
        - account_id (UUID): The unique identifier of the account to which base points will be allocated.
        - request_ (AllocateBasePoints): The request body containing the details of base points allocation.
        - service (TransactionManagerService): An instance of BankingAccountService dependency.
        - user (BaseUserResponse): The current user making the request, with specified permissions.

    Returns:
        - BaseResponse[SuccessResponse]: A response containing the result of the base points allocation.

    Raises:
        - HTTPException 400: Bad Request - If the request is malformed or invalid.
        - HTTPException 403: Forbidden - If the user does not have permission to perform the operation.
        - HTTPException 401: Unauthorized - If the user is not authenticated.
        - HTTPException 422: Unprocessable Entity - If the request body cannot be processed.
    """
    if user.deposit_withdrawal_lock:
        raise DepositWithdraw
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}

    verify_transaction_code = await UserServiceClient().verify_transaction_code(
        transaction_code=request_.transaction_code, headers=headers
    )
    if verify_transaction_code.get("data").get("wrong_attempts") > 0:
        remaining_attempts = (
            TransactionCodeConstants.TRANSACTION_CODE_RETRIES
            - verify_transaction_code.get("data").get("wrong_attempts")
        )
        if remaining_attempts == 1:
            raise BadRequestError(
                message=f"The entered Transaction Code is invalid. You have only {remaining_attempts} attempt left"
            )
        raise BadRequestError(
            message=f"The entered Transaction Code is invalid. You have only {remaining_attempts} attempts left"
        )

    match type:
        case BasePointRequestType.Credit:
            if not request_.to_account or request_.amount is None:
                raise FieldRequired
            if request_.amount <= 0:
                raise AmountGreaterThanZero

            return BaseResponse(
                await service.update_points(
                    headers=request.headers,
                    current_user=user,
                    to_user_id=request_.to_account,
                    amount=request_.amount,
                    base_point_type=BasePointRequestType.Credit,
                    remarks=request_.remarks,
                )
            )

        case BasePointRequestType.Withdraw:
            if not request_.to_account or request_.amount is None:
                raise FieldRequired
            if request_.amount <= 0:
                raise AmountGreaterThanZero

            return BaseResponse(
                await service.update_points(
                    headers=request.headers,
                    current_user=user,
                    to_user_id=request_.to_account,
                    amount=request_.amount,
                    base_point_type=BasePointRequestType.Withdraw,
                    remarks=request_.remarks,
                )
            )


@router.patch(
    "/{transaction_id}/comment",
    name="Updating Comments on Transactions",
    status_code=status.HTTP_200_OK,
    description="An HTTP PATCH API to Updating Comments on Transactions",
    operation_id="comment-update-transactions",
    responses={
        400: {"model": BadRequestResponse, "description": "Bad Request"},
        403: {"model": ForbiddenResponse, "description": "Forbidden"},
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def update_comment(
    request: Request,
    transaction_id: Annotated[UUID, Path()],
    request_: Annotated[UpdateCommentRequest, Body()],
    service: Annotated[TransactionManagerService, Depends()],
    user: Annotated[
        BaseUserResponse,
        Depends(CheckPermission(UserPermissions.BANKING, UserAccessType.INDIVIDUAL)),
    ],
) -> BaseResponse[list[dict[str, str]]] | BaseResponse[SuccessResponse]:
    """
    An HTTP PATCH API to allocate base points to a specific account.

    Parameters:
        - transaction_id (UUID): The unique identifier of the account to which base points will be allocated.
        - request_ (AllocateBasePoints): The request body containing the details of base points allocation.
        - service (TransactionManagerService): An instance of BankingAccountService dependency.
        - user (BaseUserResponse): The current user making the request, with specified permissions.

    Returns:
        - BaseResponse[SuccessResponse]: A response containing the result of the base points allocation.

    Raises:
        - HTTPException 400: Bad Request - If the request is malformed or invalid.
        - HTTPException 403: Forbidden - If the user does not have permission to perform the operation.
        - HTTPException 401: Unauthorized - If the user is not authenticated.
        - HTTPException 422: Unprocessable Entity - If the request body cannot be processed.
    """
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError

    return BaseResponse(
        await service.update_comment(
            headers=request.headers,
            current_user=user,
            transaction_id=transaction_id,
            to_account_id=request_.to_account_id,
            comments=request_.comments,
            is_comment_remove=request_.is_comment_remove,
        )
    )


@router.get(
    "/{account_id}/credit-history",
    status_code=status.HTTP_200_OK,
    name="Get Credit History",
    description="An HTTP GET API to get credit and debit history",
    operation_id="get-credit-debit-history",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
    dependencies=[Depends(CheckPermission())],
)
async def get_credit_history(
    request: Request,
    service: Annotated[AccountStatementService, Depends()],
    account_id: Annotated[UUID, Path()],
    from_account_id: Annotated[UUID, Query()],
    params: Annotated[Params, Depends()],
    transaction_type: Annotated[Type | None, Query()] = None,
) -> BaseResponse[Page[CreditHistoryResponse]]:
    """
    Retrieve the credit and debit history for a specified account.

    :param request: The incoming HTTP request object, used to access headers including authorization.
    :param service: The service instance responsible for handling credit history retrieval logic.
    :param account_id: UUID of the account for which credit history is requested.
    :param from_account_id: UUID of the account initiating the request or used for filtering history.
    :param params: Pagination and filtering parameters for retrieving the credit history.
    :param transaction_type: Optional filter to specify transaction type (credit or debit).

    :raises UnauthorizedError: If the Authorization header is missing from the request.
    :raises NotFoundError: If user details for the given account IDs cannot be found.

    :return: A BaseResponse containing a paginated list of credit history records.
    """

    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}

    user_details = await UserServiceClient().get_user_by_id(
        headers=headers, user_ids=[account_id, from_account_id]
    )
    user_data = user_details.get("data")

    if user_data is None:
        raise NotFoundError
    return BaseResponse(
        data=await service.get_credit_history(
            account_id=account_id,
            from_account_id=from_account_id,
            params=params,
            user_data=user_data,
            headers=headers,
            transaction_type=transaction_type,
        )
    )


@router.get(
    "/{account_id}/export",
    name="Get Account Details",
    status_code=status.HTTP_200_OK,
    description="An HTTP GET API to get the list of account details.",
    operation_id="download-account-details",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def download_account_details(
    request: Request,
    goal: Annotated[DataExportGoalType, Query()],
    account_id: Annotated[UUID, Path()],
    file_name: Annotated[str, Query()],
    file_type: Annotated[FileType, Query()],
    user: Annotated[
        BaseUserResponse,
        Depends(CheckPermission(UserPermissions.BANKING, UserAccessType.READ_ONLY)),
    ],
    service: Annotated[AccountDataExporterService, Depends()],
    search: Annotated[str | None, Query()] = None,
    filter: Annotated[UserSearchKey | None, Query()] = None,
    sort_by: Annotated[SortByType | None, Query()] = None,
    sort_order: Annotated[SortType | None, Query()] = None,
    ccy: Annotated[str | None, Query()] = None,
    user_rate: Annotated[float | None, Query()] = None,
    role: Annotated[RoleType, Query()] = None,
    is_suspend: Annotated[bool, Query()] = False,
) -> StreamingResponse:
    """
    An HTTP GET API to export the user account details.

    Args:
        goal (DataExportGoalType): Select the Data to exports.
        request (Request): The request object.
        account_id (UUID): The ID of the account.
        file_name (str): The name of the file to be downloaded.
        file_type (FileType): The type of file to be exported.
        user (BaseUserResponse): The user making the request.
        service (AccountDataExporterService): The service for exporting account data.
        search (str, optional): A search query string. Defaults to None.
        filter (UserSearchKey, optional): A filter key for searching. Defaults to None.
        sort_by (SortByType | None, optional): Optional field to sort by. Defaults to None.
        sort_order (SortType | None, optional): Optional sort order. Defaults to None.
        ccy (str, optional): Filter by currency code.
        user_rate (float, optional): Filter by user rate.
        role (RoleType, optional): Filter by user role.

    Returns:
        StreamingResponse: A streaming response containing the exported file.
    """

    if (search and not filter) or (not search and filter):
        raise SearchAndFilterRequired

    if (sort_by and not sort_order) or (not sort_by and sort_order):
        raise SortByAndSortOrderRequired

    match goal:
        case DataExportGoalType.CHILD_ACCOUNTS:
            return await service.export_child_users_balance(
                user=user,
                headers=request.headers,
                file_name=file_name,
                file_type=file_type,
                search=search,
                filter=filter,
                sort_by=sort_by,
                sort_order=sort_order,
                ccy=ccy,
                role=role,
                user_rate=user_rate,
                is_suspend=is_suspend,
            )
        case DataExportGoalType.MY_ACCOUNTS:
            return await service.export_accounts(
                user=user,
                headers=request.headers,
                file_name=file_name,
                file_type=file_type,
                search=search,
                filter=filter,
                sort_by=sort_by,
                sort_order=sort_order,
                role=role,
                user_rate=user_rate,
            )


@router.get(
    "/{account_id}/related-export",
    name="Get Related Account Details",
    status_code=status.HTTP_200_OK,
    description="An HTTP GET API to get the list of related account details.",
    operation_id="download-related-account-details",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def download_related_account_details(
    request: Request,
    goal: Annotated[DataExportGoalType, Query()],
    account_id: Annotated[UUID, Path()],
    file_name: Annotated[str, Query()],
    file_type: Annotated[FileType, Query()],
    user: Annotated[
        BaseUserResponse,
        Depends(CheckPermission(UserPermissions.BANKING, UserAccessType.READ_ONLY)),
    ],
    service: Annotated[AccountDataExporterService, Depends()],
    search: Annotated[str | None, Query()] = None,
    filter: Annotated[AccountUsersSearchKey | None, Query()] = None,
    sort_by: Annotated[SortByType | None, Query()] = None,
    sort_order: Annotated[SortType | None, Query()] = None,
    role: Annotated[RoleType, Query()] = None,
) -> StreamingResponse:
    """
    An HTTP GET API to export the related user account details.

    Args:
        goal (DataExportGoalType): Select the Data to exports.
        request (Request): The request object.
        account_id (UUID): The ID of the account.
        file_name (str): The name of the file to be downloaded.
        file_type (FileType): The type of file to be exported.
        user (BaseUserResponse): The user making the request.
        service (AccountDataExporterService): The service for exporting account data.
        search (str, optional): A search query string. Defaults to None.
        filter (UserSearchKey, optional): A filter key for searching. Defaults to None.
        sort_by (SortByType | None, optional): Optional field to sort by. Defaults to None.
        sort_order (SortType | None, optional): Optional sort order. Defaults to None.
        role (RoleType, optional): Filter by user role.

    Returns:
        StreamingResponse: A streaming response containing the exported file.
    """

    if (search and not filter) or (not search and filter):
        raise SearchAndFilterRequired

    if (sort_by and not sort_order) or (not sort_by and sort_order):
        raise SortByAndSortOrderRequired

    match goal:
        case DataExportGoalType.MY_ACCOUNTS:
            return await service.export_accounts(
                user=user,
                headers=request.headers,
                file_name=file_name,
                file_type=file_type,
                search=search,
                filter=filter,
                sort_by=sort_by,
                sort_order=sort_order,
                role=role,
            )


@router.patch(
    "/{account_id}/bettor/bets/placement",
    name="Update bettor balance for missing bet",
    status_code=status.HTTP_200_OK,
    description="An HTTP PATCH API to update bettor balance for missing bets",
    operation_id="missing-bet-update",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
    dependencies=[Depends(CheckPermission())],
)
async def update_missing_bets_bettor(
    request_: Annotated[MissingBetRequest, Body()],
    service: Annotated[BalanceManagerService, Depends()],
    account_id: Annotated[UUID, Path()],
) -> BaseResponse[SuccessResponse]:
    """

    :param request_: MissingBetRequest
    :param service: BalanceManagerService
    :param account_id: Account ID
    :return: Success Response
    """

    return BaseResponse(
        await service.patch_bettor_bet_placement(
            account_id=account_id, **request_.model_dump()
        )
    )


@router.patch(
    "/{account_id}/manager/bets/placement",
    name="Update manager balance for missing bet",
    status_code=status.HTTP_200_OK,
    description="An HTTP PATCH API to update manager balance for missing bets",
    operation_id="missing-bet-update-manager",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
    dependencies=[Depends(CheckPermission())],
)
async def update_missing_bets_manager(
    request_: Annotated[MissingManagersExposureRequest, Body()],
    service: Annotated[BalanceManagerService, Depends()],
    account_id: Annotated[UUID, Path()],
) -> BaseResponse[SuccessResponse]:
    """

    :param request: Request
    :param request_: MissingBetRequest
    :param service: BalanceManagerService
    :param account_id: Account ID
    :return: Success Response
    """

    return BaseResponse(
        await service.patch_manager_bet_placement(
            account_id=account_id, **request_.model_dump()
        )
    )


@router.get(
    "/users",
    status_code=status.HTTP_200_OK,
    name="Get User By Name or User Ids",
    description="Get user given the specific field values",
    operation_id="get-user-by-name-or-user-ids",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_user_by_name_or_user_ids(
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    service: Annotated[AccountManagerService, Depends()],
    request: Request,
    user_ids: Annotated[list[UUID], Query()],
    name: Annotated[str, Query()] = None,
) -> BaseResponse[list[UsersAccountResponse]]:
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}

    users = await UserServiceClient().get_user_by_name_or_user_ids(
        user_name=name, user_ids=user_ids, headers=headers
    )

    return BaseResponse(await service.get_accounts(users=users))


@router.get(
    "/users/{user_id}/hierarchy",
    status_code=status.HTTP_200_OK,
    name="Get User By User Id and Roles",
    description="Get user given the specific field values",
    operation_id="get-user-by-user-id-and-roles",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_user_by_user_id_roles(
    service: Annotated[AccountManagerService, Depends()],
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    request: Request,
    user_id: Annotated[UUID, Path()],
    roles: Annotated[list[RoleType], Query()],
) -> BaseResponse[list[UsersAccountResponse]]:
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}
    if RoleType.OPERATOR in roles:
        raise UserNotFound
    users = await UserServiceClient().get_user_by_user_id_roles(
        roles=roles, user_id=user_id, headers=headers
    )

    return BaseResponse(await service.get_accounts(users=users))


@router.post(
    "/users/user-rate",
    status_code=status.HTTP_200_OK,
    name="Get Users rate",
    description="Get Users rate",
    operation_id="get-users-rate",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
    dependencies=[Depends(CheckPermission())],
)
async def get_accounts_user_rate_handler(
    service: Annotated[AccountManagerService, Depends()],
    payload: Annotated[AccountUserRateRequest, Body()],
) -> BaseResponse[list[AccountUserRateResponse]]:
    return BaseResponse(await service.get_accounts_user_rate(user_ids=payload.user_ids))


@router.get(
    "/bettors",
    status_code=status.HTTP_200_OK,
    name="Get User Statements of bettors",
    description="Get user statements of bettors",
    operation_id="get-user-statements-of-bettors",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_user_statements_of_bettors(
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    params: Annotated[Params, Depends()],
    service: Annotated[AccountStatementService, Depends()],
    request: Request,
    from_date: Annotated[datetime, Query()],
    to_date: Annotated[datetime, Query()],
    user_name: Annotated[str | None, Query()] = None,
    transaction_type: Annotated[FilterType | None, Query()] = None,
) -> BaseResponse[Page[BettorAccountStatementResponse]]:
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}
    return BaseResponse(
        await service.get_bettor_account_statements(
            current_user=user,
            user_id=user.id,
            from_date=from_date,
            to_date=to_date,
            user_name=user_name,
            params=params,
            headers=headers,
            transaction_type=transaction_type,
        )
    )


@router.get(
    "/bettors/export/transactions",
    status_code=status.HTTP_200_OK,
    name="Get Transaction Details for bettor",
    description="An HTTP GET API to get the list of transaction details for bettor.",
    operation_id="download-transaction-details-for-bettor",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def bettor_download_transaction_details(
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    service: Annotated[AccountStatementService, Depends()],
    request: Request,
    file_type: Annotated[FileType, Query()],
    user_type: Annotated[ExportUserType, Query()],
    file_name: Annotated[str, Query()],
    from_date: Annotated[datetime, Query()],
    to_date: Annotated[datetime, Query()],
    transaction_type: Annotated[FilterType | None, Query()] = None,
    user_name: Annotated[str | None, Query()] = None,
    is_account_statement: Annotated[bool | None, Query()] = None,
) -> StreamingResponse:
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}
    return await service.export_transaction_details(
        user_id=user.id,
        user=user,
        user_type=user_type,
        file_type=file_type,
        from_date=from_date,
        to_date=to_date,
        transaction_type=transaction_type,
        headers=headers,
        file_name=file_name,
        user_name=user_name,
        is_account_statement=is_account_statement,
    )


@router.get(
    "/{user_id}/statements/bettors",
    status_code=status.HTTP_200_OK,
    name="Get User Statements By User Name",
    description="Get user statements for the specific field values",
    operation_id="get-user-statements-by-user-name",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_user_statements_by_user_name(
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    params: Annotated[Params, Depends()],
    service: Annotated[AccountStatementService, Depends()],
    request: Request,
    user_id: Annotated[UUID, Path()],
    from_date: Annotated[datetime, Query()],
    to_date: Annotated[datetime, Query()],
    user_name: Annotated[str | None, Query()] = None,
    transaction_type: Annotated[FilterType | None, Query()] = None,
) -> BaseResponse[Page[BettorAccountStatementResponse]]:
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}
    return BaseResponse(
        await service.get_bettor_account_statements(
            current_user=user,
            user_id=user_id,
            from_date=from_date,
            to_date=to_date,
            user_name=user_name,
            params=params,
            headers=headers,
            transaction_type=transaction_type,
        )
    )


@router.get(
    "/{downline_user_id}/statements/clients",
    status_code=status.HTTP_200_OK,
    name="Get User Statements By User Id and User Type",
    description="Get user statements for the specific field values",
    operation_id="get-user-statements-by-user-id-and-user-type",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_user_statements_by_user_id_clients(
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    params: Annotated[Params, Depends()],
    service: Annotated[AccountStatementService, Depends()],
    request: Request,
    downline_user_id: Annotated[UUID, Path()],
    from_date: Annotated[datetime, Query()],
    to_date: Annotated[datetime, Query()],
    transaction_type: Annotated[FilterTransactionType | None, Query()] = None,
) -> BaseResponse[Page[DownlineAccountStatementResponse]]:
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}
    return BaseResponse(
        await service.get_user_statements_for_downline(
            downline_user_id=downline_user_id,
            auth_user=user,
            from_date=from_date,
            to_date=to_date,
            transaction_type=transaction_type,
            params=params,
            headers=headers,
        )
    )


@router.get(
    "/{user_id}/export/transactions",
    status_code=status.HTTP_200_OK,
    name="Get Transaction Details",
    description="An HTTP GET API to get the list of transaction details.",
    operation_id="download-transaction-details",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def download_transaction_details(
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    service: Annotated[AccountStatementService, Depends()],
    request: Request,
    user_id: Annotated[UUID, Path()],
    file_type: Annotated[FileType, Query()],
    user_type: Annotated[ExportUserType, Query()],
    file_name: Annotated[str, Query()],
    from_date: Annotated[datetime, Query()],
    to_date: Annotated[datetime, Query()],
    transaction_type: Annotated[FilterTransactionType | None, Query()] = None,
    user_name: Annotated[str | None, Query()] = None,
    is_account_statement: Annotated[bool | None, Query()] = None,
) -> StreamingResponse:
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}
    return await service.export_transaction_details(
        user_id=user_id,
        user=user,
        user_type=user_type,
        file_type=file_type,
        from_date=from_date,
        to_date=to_date,
        transaction_type=transaction_type,
        headers=headers,
        file_name=file_name,
        user_name=user_name,
        is_account_statement=is_account_statement,
    )


@router.get(
    "/{user_id}/statements/own",
    status_code=status.HTTP_200_OK,
    name="Get Own User Statements",
    description="Get own user statements ",
    operation_id="get-own-user-statements",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_user_statements_by_own_handle(
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    params: Annotated[Params, Depends()],
    service: Annotated[AccountStatementService, Depends()],
    request: Request,
    user_id: Annotated[UUID, Path()],
    from_date: Annotated[datetime, Query()],
    to_date: Annotated[datetime, Query()],
    searched_user_id: Annotated[UUID | None, Query()] = None,
    transaction_type: Annotated[FilterTransactionType | None, Query()] = None,
) -> BaseResponse[Page[OwnAccountStatementResponse]]:
    """
    Retrieves the authenticated user's account statements within a specified date range.

    :param user: The authenticated user making the request.
    :param params: Pagination and filtering parameters.
    :param service: The account statement service used to fetch statements.
    :param request: The HTTP request object, used to extract authorization headers.
    :param user_id: The UUID of the user whose statements are being retrieved.
    :param from_date: The start date for filtering statements.
    :param to_date: The end date for filtering statements.
    :param searched_user_id: (Optional) The UUID of another user whose transactions should be included.
    :param transaction_type: (Optional) The type of transactions to filter by.
    :raises UnauthorizedError: If the request lacks valid authorization headers.
    :return: A paginated response containing the user's account statements.
    """
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}

    return BaseResponse(
        await service.get_user_statements_by_own(
            user=user,
            user_id=user_id,
            from_date=from_date,
            to_date=to_date,
            searched_user_id=searched_user_id,
            transaction_type=transaction_type,
            params=params,
            headers=headers,
        )
    )


@router.get(
    "/{user_id}/statements/own/export",
    status_code=status.HTTP_200_OK,
    name="Download Own User Statements",
    description="download own user statements ",
    operation_id="download-own-user-statements",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def download_user_statements_by_own_handle(
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    service: Annotated[AccountStatementService, Depends()],
    request: Request,
    user_id: Annotated[UUID, Path()],
    from_date: Annotated[datetime, Query()],
    to_date: Annotated[datetime, Query()],
    file_name: Annotated[str, Query()],
    file_type: Annotated[FileType, Query()],
    searched_user_id: Annotated[UUID | None, Query()] = None,
    transaction_type: Annotated[FilterTransactionType | None, Query()] = None,
) -> StreamingResponse:
    """
    Generates and returns a downloadable file containing the authenticated user's account statements.

    :param user: The authenticated user making the request.
    :param service: The account statement service used to generate and export statements.
    :param request: The HTTP request object, used to extract authorization headers.
    :param user_id: The UUID of the user whose statements are being downloaded.
    :param from_date: The start date for filtering statements.
    :param to_date: The end date for filtering statements.
    :param file_name: The name of the file to be downloaded.
    :param file_type: The format of the file (e.g., CSV, PDF).
    :param searched_user_id: (Optional) The UUID of another user whose transactions should be included.
    :param transaction_type: (Optional) The type of transactions to filter by.
    :raises UnauthorizedError: If the request lacks valid authorization headers.
    :return: A streaming response containing the requested file for download.
    """
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError
    headers = {"Authorization": authorization}

    return await service.download_user_statements_by_own(
        user=user,
        user_id=user_id,
        from_date=from_date,
        to_date=to_date,
        searched_user_id=searched_user_id,
        transaction_type=transaction_type,
        file_name=file_name,
        file_type=file_type,
        headers=headers,
    )


@router.get(
    "/{account_id}/finance-details",
    status_code=status.HTTP_200_OK,
    name="Get Finance Details",
    description="An HTTP GET API to get the finance details",
    operation_id="get-finance-details",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_finance_details(
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    role: Annotated[RoleType, Query()],
    service: Annotated[FinanceManagerService, Depends()],
    account_id: Annotated[UUID, Path()],
) -> BaseResponse[AccountDetailsResponse]:
    """
    Get Account Details
    :param user: User details
    :param service: AccountManagerService
    :param account_id: Account ID
    :return: Account Details Response
    """
    return BaseResponse(
        data=await service.get_finance_details(account_id=account_id, role_=role)
    )


@router.patch(
    "/{account_id}/finance-details",
    status_code=status.HTTP_200_OK,
    name="Update finance details",
    description="An HTTP GET API to update the finance details",
    operation_id="update-finance-details",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
    dependencies=[Depends(CheckPermission())],
)
async def update_finance_details(
    service: Annotated[FinanceManagerService, Depends()],
    loss_limit: Annotated[float, Query()],
    role: Annotated[RoleType, Query()],
    account_id: Annotated[UUID, Path()],
) -> BaseResponse[AccountDetailsResponse]:
    return BaseResponse(
        data=await service.update_finance_details(
            account_id=account_id, loss_limit=loss_limit, role_=role
        )
    )


@router.get(
    "/{account_id}/balance",
    status_code=status.HTTP_200_OK,
    name="Get Available Balance",
    description="An HTTP GET API to get available balance",
    operation_id="get-available-balance",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_balance(
    service: Annotated[BalanceManagerService, Depends()],
    account_id: Annotated[UUID, Path()],
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
) -> BaseResponse[AvailableBalanceResponse]:
    """
    Retrieve the available balance for a given account.

    This endpoint allows clients to fetch the available balance for a specific account
    by providing the account ID. The response includes the balance details if the account
    exists and the requester has the appropriate permissions.

    Args:
        service (BalanceManagerService): The balance manager service instance to handle the balance retrieval logic.
        account_id (UUID): The unique identifier of the account whose balance is to be retrieved.
        user: (BaseUserResponse): Logged In User

    Returns:
        BaseResponse[AvailableBalanceResponse]: A response object containing the available balance information.

    Raises:
        HTTPException: 401 error if the requester does not have the required permissions.
                       404 error if the account is not found.
    """
    return BaseResponse(
        data=await service.get_available_balance(account_id=account_id, user=user)
    )


@router.get(
    "/parent-balance",
    status_code=status.HTTP_200_OK,
    name="Get Balance Of Parent User",
    description="An HTTP GET API to get parent balance of current user",
    operation_id="get-parent-balance",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_parent_balance(
    service: Annotated[BalanceManagerService, Depends()],
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
) -> BaseResponse[AvailableBalanceResponse]:
    """
    Retrieve the available balance for a parent account.

    This endpoint allows clients to fetch the available balance for a specific account
    by providing the account ID. The response includes the balance details if the account
    exists and the requester has the appropriate permissions.

    Args:
        service (BalanceManagerService): The balance manager service instance to handle the balance retrieval logic.
        account_id (UUID): The unique identifier of the account whose balance is to be retrieved.
        user: (BaseUserResponse): Logged In User

    Returns:
        BaseResponse[AvailableBalanceResponse]: A response object containing the available balance information.

    Raises:
        HTTPException: 401 error if the requester does not have the required permissions.
                       404 error if the account is not found.
    """
    return BaseResponse(data=await service.get_parent_balance(user=user))


@router.get(
    "/balance",
    status_code=status.HTTP_200_OK,
    name="Get Available Balance Of Current User",
    description="An HTTP GET API to get available balance of current user",
    operation_id="get-available-balance-of-current-user",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_current_balance(
    service: Annotated[BalanceManagerService, Depends()],
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    request: Request,
) -> BaseResponse[AvailableBalanceResponse]:
    """
    Retrieve the available balance for a given account.

    This endpoint allows clients to fetch the available balance for a specific account
    by providing the account ID. The response includes the balance details if the account
    exists and the requester has the appropriate permissions.

    Args:
        service (BalanceManagerService): The balance manager service instance to handle the balance retrieval logic.
        account_id (UUID): The unique identifier of the account whose balance is to be retrieved.
        user: (BaseUserResponse): Logged In User

    Returns:
        BaseResponse[AvailableBalanceResponse]: A response object containing the available balance information.

    Raises:
        HTTPException: 401 error if the requester does not have the required permissions.
                       404 error if the account is not found.
    """
    return BaseResponse(
        data=await service.get_available_balance_current_user(
            user=user, request=request
        )
    )


@router.put(
    "/{account_id}/bets/placement",
    name="Update partial bet.",
    status_code=status.HTTP_200_OK,
    description="An HTTP PUT API to update partial bet",
    operation_id="update-partial-bet",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def update_partial_bet(
    service: Annotated[BalanceManagerService, Depends()],
    account_id: Annotated[UUID, Path()],
    original_amount: Annotated[Decimal, Query(ge=0)],
    updated_amount: Annotated[Decimal, Query(ge=0)],
    updated_total_market_reservation: Annotated[Decimal, Query(ge=0)],
    bet_id: Annotated[int, Query()],
    market_id: Annotated[str, Query()],
    request: Request,
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
) -> BaseResponse[SuccessResponse]:
    """
    Update a partial bet for a given account.

    This endpoint allows updating specific attributes of a bet for a user account.
    The parameters include the account ID, original and updated amounts,
    total market reservation, bet ID, and market ID. The user must have
    appropriate permissions to perform this action.

    Parameters:
    - service: An instance of `BalanceManagerService` to handle the business logic.
    - account_id: The unique identifier of the user account.
    - original_amount: The original amount of the bet.
    - updated_amount: The updated amount to be set for the bet.
    - updated_total_market_reservation: The updated total reservation amount for the market.
    - bet_id: The identifier of the bet being updated.
    - market_id: The identifier of the market associated with the bet.
    - user: The user object representing the currently authenticated user.

    Returns:
    - A `BaseResponse` object containing the `SuccessResponse` data if the update is successful.

    Responses:
    - 401: Unauthorized access.
    - 404: Bet or account not found.
    - 422: Unprocessable entity, e.g., invalid data format or constraints violation.
    """
    return BaseResponse(
        await service.update_partial_bet(
            account_id,
            updated_amount,
            updated_total_market_reservation,
            bet_id,
            market_id,
            user,
            request,
        )
    )


@router.post(
    "/{account_id}/casino/balance",
    name="Update bettor balance for casino bet, result or rollback request",
    status_code=status.HTTP_200_OK,
    description="An HTTP POST API to update bettor balance for casino bet request, result or rollback",
    operation_id="handle_casino_balance_update",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
)
async def handle_casino_balance_update(
    request: Request,
    service: Annotated[BalanceManagerService, Depends()],
    account_id: Annotated[UUID, Path()],
    payload: Annotated[CasinoBalanceUpdateRequest, Body()],
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
) -> BaseResponse[CasinoBalanceUpdateResponse]:
    """
    Update the balance of a bettor and associated accounts on Casino bet request, result request or rollback request

    :param request: HTTP request
    :param service: The balance manager service to handle the balance update logic.
    :param account_id: The UUID of the bettor's account.
    :param payload: Request body representing the amount and request flow type for Casino
    :param user: The user performing the action.
    :return: A BaseResponse containing a CasinoBalanceUpdateResponse indicating the operation was successful.
    """
    return BaseResponse(
        await service.handle_casino_balance_update(
            user=user,
            account_id=account_id,
            parent_account_id=payload.parent_account_id,
            signed_amount=payload.amount,
            request_type=payload.request_type,
            transaction_ref=payload.transaction_ref,
            transaction_comment=payload.transaction_comment,
            request=request,
            placed_at=payload.placed_at,
        )
    )


@router.post(
    "/{account_id}/casino/bets/exposure",
    name="Set or update casino exposure for bet, result or rollback",
    status_code=status.HTTP_200_OK,
    description="An HTTP POST API to set or update Casino exposure for bet, result or rollback",
    operation_id="update_casino_bets_exposure",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "Not Found"},
        422: {
            "model": UnprocessableEntityResponse,
            "description": "Unprocessable Entity",
        },
    },
    dependencies=[Depends(CheckPermission())],
)
async def handle_casino_bets_exposure(
    request: Request,
    service: Annotated[BalanceManagerService, Depends()],
    account_id: Annotated[UUID, Path()],
    market_id: Annotated[str, Query()],
    total_exposure: Annotated[Decimal, Query(ge=0)],
) -> SuccessResponse:
    """
    Set of update and associated accounts on Casino bet request, result request or rollback request

    :param request: HTTP request
    :param service: The balance manager service to handle the balance update logic.
    :param account_id: The UUID of the bettor's account.
    :param market_id: The market ID for the casino bet
    :param total_exposure: Updated exposure of Casino bet for a market
    :param user: The user performing the action.
    :return: A BaseResponse containing a SuccessResponse indicating the operation was successful.
    """

    return await service.update_casino_bets_exposure(
        account_id=account_id,
        new_exposure=total_exposure,
        market_id=market_id,
        request=request,
    )


@router.get(
    "/bets",
    status_code=status.HTTP_200_OK,
    name="Get All downline bettor bets",
    description="An HTTP GET API to get all downline bettor bets",
    operation_id="get-all-downline-bettor-bets",
    responses={401: {"model": UnauthorizedResponse, "description": "Forbidden"}},
)
async def get_all_downline_bettor_bets(
    request: Request,
    user: Annotated[
        BaseUserResponse,
        Depends(CheckPermission(UserPermissions.LIVEMARKETS, UserAccessType.READ_ONLY)),
    ],
    params: Annotated[Params, Depends()] = None,
    bet_status: Annotated[list[BetStatusType] | None, Query()] = None,
    market_source: Annotated[list[BetMarketSource] | None, Query()] = None,
    user_name: Annotated[str | None, Query()] = None,
    ip_address: Annotated[str | None, Query()] = None,
    min_stake: Annotated[int | None, Query()] = None,
    max_stake: Annotated[int | None, Query()] = None,
    event_id: Annotated[int | None, Query()] = None,
) -> BaseResponse[dict]:
    """
    Retrieve all downline bettor bets for a given account.

    Args:
        request (Request): The HTTP request instance.
        user (BaseUserResponse): The authenticated user.
        service (AccountManagerService): The service instance to handle bet retrieval.
        bet_status (list[BetStatusType], optional): Filter bets by status.
        market_source (list[BetMarketSource], optional): Filter bets by market source.

    Returns:
        BaseResponse[list[BetModelTickerListResponse]]: A response containing the bet information.
    """

    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError

    user_details = await UserServiceClient().recursive_bettor_child_accounts_cache(
        str(user.id), headers={"Authorization": authorization}, include_details=True
    )

    user_data = user_details.get("data")
    if user_name and user_data:
        user_data = [
            user_data_obj
            for user_data_obj in user_data
            if str(user_name).lower() in user_data_obj.get("username", "").lower()
        ]

    if not user_data:
        logger.info("No user data found while fetching all downline bettor bets")
        return BaseResponse(
            {
                "items": [],
                "page": params.page,
                "size": params.size,
                "total": 0,
                "pages": params.page,
            }
        )

    user_ids = []
    user_name_map = {}
    for user_obj in user_data:
        user_id = str(user_obj.get("id"))
        user_ids.append(user_id)
        user_name_map[user_id] = user_obj.get("username")

    return BaseResponse(
        await AccountManagerService.get_all_downline_bettor_bets(
            params=params,
            headers={"Authorization": authorization},
            user_ids=user_ids,
            user_name_map=user_name_map,
            bet_status=bet_status,
            market_source=market_source,
            ip_address=ip_address,
            min_stake=min_stake,
            max_stake=max_stake,
            event_id=event_id,
        )
    )


@router.get(
    "/bet-details",
    status_code=status.HTTP_200_OK,
    name="Get bet details",
    description="An HTTP GET API to get all downline bettor bets",
    operation_id="get-bet-details",
    responses={404: {"model": NotFoundResponse, "description": "User Not Found"}},
)
async def get_bet_details(
    request: Request,
    user: Annotated[
        BaseUserResponse,
        Depends(CheckPermission(UserPermissions.LIVEMARKETS, UserAccessType.READ_ONLY)),
    ],
    bet_id: Annotated[int, Query()],
    bet_status: Annotated[BetStatusType, Query()],
) -> BaseResponse[dict]:
    """
    Retrieve all downline bettor bets for a given account.

    Args:
        request (Request): The HTTP request instance.
        user (BaseUserResponse): The authenticated user.
        service (AccountManagerService): The service instance to handle bet retrieval.
        bet_id(): Filter bets by status.

    Returns:
        BaseResponse[list[BetModelTickerListResponse]]: A response containing the bet information.
    """

    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError

    user_details = await UserServiceClient().recursive_bettor_child_accounts_cache(
        str(user.id), headers={"Authorization": authorization}, include_details=True
    )

    user_data = user_details.get("data")
    if not user_data:
        logger.info(
            f"No user data found while fetching bet details for bet id {bet_id}"
        )
        return BaseResponse(user_data)

    user_name_map = {str(user.get("id")): user.get("username") for user in user_data}

    return BaseResponse(
        await AccountManagerService.get_bet_details(
            headers={"Authorization": authorization},
            user_name_map=user_name_map,
            bet_id=bet_id,
            bet_status=bet_status,
        )
    )


@router.get(
    "/account-books",
    status_code=status.HTTP_200_OK,
    name="Get account book by account id and market id",
    description="An HTTP GET API to get account books by account id and market id",
    operation_id="get-account-book",
    responses={404: {"model": NotFoundResponse, "description": "User Not Found"}},
)
async def get_account_book(
    request: Request,
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    service: Annotated[AccountManagerService, Depends()],
    market_ids: Annotated[list[str], Query()],
) -> BaseResponse[list[dict]]:
    """
    Retrieve account book for a given account.

    Args:
        request (Request): The HTTP request instance.
        user (BaseUserResponse): The authenticated user.
        service (AccountManagerService): The service instance to handle bet retrieval.
        market_ids(list[str]): Filter market by account book.

    Returns:
        BaseResponse[dict]: A response containing the bet information.
    """

    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError

    headers = {"Authorization": authorization}

    response = await UserServiceClient().recursive_bettor_child_accounts_cache(
        str(user.id), headers=headers, include_details=False
    )

    if isinstance(response["data"][0], dict):
        user_ids = [user["id"] for user in response["data"]]
    else:
        user_ids = response["data"]

    return BaseResponse(
        await service.get_account_book(user_ids=user_ids, market_ids=market_ids)
    )


@router.get(
    "/users/all-recursive-bettor/markets/{market_id}",
    status_code=status.HTTP_200_OK,
    name="Get all recursive bettors based in market id",
    description="Get all recursive bettors based in market id",
    operation_id="get_all_recursive_bettors_based_in_market_id",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
)
async def get_all_bettors_by_market_id(
    request: Request,
    user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    service: Annotated[AccountStatementService, Depends()],
    market_id: Annotated[str, Path()],
    params: Annotated[Params, Depends()],
    search: Annotated[str | None, Query()] = None,
) -> BaseResponse[Page[AccountBettorUserResponse]]:
    authorization = request.headers.get("Authorization")
    bettor_dict = await service.get_all_bettors_by_market_id(
        auth_user_id=str(user.id),
        market_id=market_id,
        authorization=authorization,
        search=search,
        params=params,
    )
    return BaseResponse(data=bettor_dict)


@router.get(
    "/users/all-downline-recursive-user",
    status_code=status.HTTP_200_OK,
    name="Get all downline recursive accounts",
    description="Get all downline recursive accounts",
    operation_id="Get_all_downline_recursive_accounts",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
    dependencies=[Depends(CheckPermission())],
)
async def get_all_downline_recursive(
    request: Request,
    service: Annotated[AccountStatementService, Depends()],
    params: Annotated[Params, Depends()],
    parent_user_id: Annotated[UUID, Query()],
    username: Annotated[str | None, Query()] = None,
    name: Annotated[str | None, Query()] = None,
    user_ip_address: Annotated[str | None, Query()] = None,
    role: Annotated[RoleType | None, Query()] = None,
    sort_by: Annotated[AccountAllDownlineUserSortByType | None, Query()] = None,
    sort_order: Annotated[SortType | None, Query()] = None,
) -> BaseResponse[PaginatedAccountAllDownlineUserResponse]:
    """
    API endpoint to retrieve the recursive downline of a parent user, including account details, balances, and exposure.

    Args:
        request (Request): The HTTP request object to extract headers like Authorization.
        service (AccountStatementService): The service layer dependency for fetching downline details.
        params (Params): Pagination parameters for controlling the size and page of results.
        parent_user_id (UUID): The ID of the parent user whose downline is to be retrieved.
        username (str | None, optional): Filter for querying users based on their username.
        name (str | None, optional): Filter for querying users based on their name.
        user_ip_address (str | None, optional): IP address filter to query user details.
        role (RoleType | None, optional): Filter downline by specific user roles (e.g., bettor, manager).
        sort_by (AccountAllDownlineUserSortByType | None, optional): Field to sort the downline users by.
        sort_order (SortType | None, optional): Specifies whether sorting should be ascending or descending.

    Returns:
        BaseResponse[Page[AccountAllDownlineUserResponse]]: A paginated response containing recursive downline
        user details, balances, exposure, and profit/loss calculations.

    Responses:
        401: Unauthorized access, returned when the user does not have the correct permissions.
        404: User not found, returned when the provided parent_user_id does not exist in the system.
    """
    authorization = request.headers.get("Authorization")
    bettor_dict = await service.get_all_downline_recursive(
        parent_user_id=parent_user_id,
        username=username,
        name=name,
        user_ip_address=user_ip_address,
        authorization=authorization,
        params=params,
        role=role,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return BaseResponse(data=bettor_dict)


@router.get(
    "/users/all-downline-recursive-user-export",
    status_code=status.HTTP_200_OK,
    name="Get all downline recursive accounts export",
    description="Get all downline recursive accounts export",
    operation_id="Get_all_downline_recursive_accounts export",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
    dependencies=[Depends(CheckPermission())],
)
async def get_all_downline_recursive_export(
    request: Request,
    service: Annotated[AccountStatementService, Depends()],
    file_name: Annotated[str, Query()],
    file_type: Annotated[FileType, Query()],
    parent_user_id: Annotated[UUID, Query()],
    username: Annotated[str | None, Query()] = None,
    name: Annotated[str | None, Query()] = None,
    user_ip_address: Annotated[str | None, Query()] = None,
    role: Annotated[RoleType | None, Query()] = None,
    sort_by: Annotated[AccountAllDownlineUserSortByType | None, Query()] = None,
    sort_order: Annotated[SortType | None, Query()] = None,
) -> StreamingResponse:
    """
    API endpoint to export the recursive downline of a parent user to a file (Excel or PDF), including account details, balances, and exposure.

    Args:
        request (Request): The HTTP request object to extract headers like Authorization.
        service: The service layer dependency for fetching downline details and exporting them.
        file_name (str): The name of the file to be exported.
        file_type (FileType): The type of file to export (e.g., Excel or PDF).
        parent_user_id (UUID): The ID of the parent user whose downline is to be retrieved and exported.
        username (str | None, optional): Filter for querying users based on their username.
        name (str | None, optional): Filter for querying users based on their name.
        user_ip_address (str | None, optional): IP address filter to query user details.
        role (RoleType | None, optional): Filter downline by specific user roles (e.g., bettor, manager).
        sort_by (AccountAllDownlineUserSortByType | None, optional): Field to sort the downline users by.
        sort_order (SortType | None, optional): Specifies whether sorting should be ascending or descending.

    Returns:
        StreamingResponse: A streaming response containing the exported file (Excel or PDF).

    Responses:
        401: Unauthorized access, returned when the user does not have the correct permissions.
        404: User not found, returned when the provided parent_user_id does not exist in the system.
    """
    authorization = request.headers.get("Authorization")
    return await service.get_all_downline_recursive_export(
        parent_user_id=parent_user_id,
        file_name=file_name,
        file_type=file_type,
        username=username,
        name=name,
        user_ip_address=user_ip_address,
        authorization=authorization,
        role=role,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get(
    "/client-book/{account_id}",
    status_code=status.HTTP_200_OK,
    name="Get user client book",
    description="An HTTP GET API to users' client book",
    operation_id="get-client-book",
    responses={404: {"model": NotFoundResponse, "description": "User Not Found"}},
)
async def get_client_book(
    request: Request,
    account_id: Annotated[UUID, Path()],
    user: Annotated[
        BaseUserResponse,
        Depends(CheckPermission(UserPermissions.LIVEMARKETS, UserAccessType.READ_ONLY)),
    ],
    service: Annotated[AccountManagerService, Depends()],
    market_id: Annotated[str, Query()],
    search: Annotated[str | None, Query()] = None,
    params: Annotated[Params, Depends()] = None,
) -> BaseResponse[Page[UserClientBookResponse]]:
    """
    Retrieve account book for a given account.

    Args:
        request (Request): The HTTP request instance.
        account_id (UUID): The unique identifier of the account.
        service (AccountManagerService): The service instance to handle bet retrieval.
        search(None | str): Search by username
        market_id(str): Filter market by account book.
        params(Params): Pagination parameters for controlling the size and page of results.

    Returns:
        BaseResponse[Page[UserClientBookResponse]]: A response containing the client book information.
    """

    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError

    headers = {"Authorization": authorization}

    return BaseResponse(
        await service.get_client_book(
            headers=headers,
            user=user,
            search=search,
            params=params,
            market_id=market_id,
            account_id=account_id,
        )
    )


@router.get(
    "/own-book/{account_id}",
    status_code=status.HTTP_200_OK,
    name="Get user own book",
    description="An HTTP GET API to users' own book",
    operation_id="get-own-book",
    responses={404: {"model": NotFoundResponse, "description": "User Not Found"}},
    dependencies=[
        Depends(CheckPermission(UserPermissions.LIVEMARKETS, UserAccessType.READ_ONLY))
    ],
)
async def get_own_book(
    request: Request,
    account_id: Annotated[UUID, Path()],
    service: Annotated[AccountManagerService, Depends()],
    market_id: Annotated[str, Query()],
) -> BaseResponse[list[TotalOwnBookResponse]]:
    """
    Retrieve own book for a given account.

    Args:
        request (Request): The HTTP request instance.
        account_id (UUID): The unique identifier of the account.
        service (AccountManagerService): The service instance to handle bet retrieval.
        market_id(str): Filter market by account book.

    Returns:
        BaseResponse[dict]: A response containing the client book information.
    """

    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError

    headers = {"Authorization": authorization}

    return BaseResponse(
        await service.get_own_book(
            headers=headers, market_id=market_id, account_id=account_id
        )
    )


@router.get(
    "/total-client-book",
    status_code=status.HTTP_200_OK,
    name="Get total client book",
    description="An HTTP GET API to total client book",
    operation_id="get-total-client-book",
    dependencies=[
        Depends(CheckPermission(UserPermissions.LIVEMARKETS, UserAccessType.READ_ONLY))
    ],
)
async def get_total_client_book(
    service: Annotated[AccountManagerService, Depends()],
    market_id: Annotated[str, Query()],
    user_ids: Annotated[list[UUID], Query()] = [],
    inverse: Annotated[bool, Query()] = True,
    request: Request = None,
) -> BaseResponse[list[TotalClientBookResponse]]:
    """
    Retrieve total client book for a given accounts.

    Args:
        service (AccountManagerService): The service instance to handle bet retrieval.
        market_id(str): Filter market by account book.
        user_ids(list[UUID]): Filter accounts by user ids.
        inverse: bool
        request: Request


    Returns:
        BaseResponse[dict]: A response containing the client book information.
    """

    authorization = request.headers.get("Authorization")
    if not authorization:
        raise UnauthorizedError

    headers = {"Authorization": authorization}

    return BaseResponse(
        await service.get_total_client_book(
            market_id=market_id, user_ids=user_ids, inverse=inverse, headers=headers
        )
    )


@router.get(
    "/settled-markets/{betting_type}",
    status_code=status.HTTP_200_OK,
    name="Get all settled market based on betting type",
    description="Retrieve all settled markets for a given betting type with optional filters.",
    operation_id="get_all_settled_market_based_on_betting_type",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Unauthorized access."},
        404: {"model": NotFoundResponse, "description": "User Not Found."},
    },
)
async def get_all_settled_market_based_on_betting_type(
    request: Request,
    auth_user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    service: Annotated[AccountStatementService, Depends()],
    betting_type: Annotated[SettledBettingType, Path()],
    sports_id: Annotated[int, Query()],
    params: Annotated[Params, Depends()],
    start_date: Annotated[datetime | None, Query()] = None,
    end_date: Annotated[datetime | None, Query()] = None,
    user_id: Annotated[UUID | None, Query()] = None,
) -> BaseResponse[PaginatedMarketTotalPnLResponse]:
    """
    Retrieves all settled markets for a specific betting type.
    Returns:
        BaseResponse[PaginatedMarketTotalPnLResponse]:
            A paginated response containing settled market details.
    """

    # Sanitize the date range (limit to 90 days, no future dates, from <= to)
    start_date, end_date = apply_and_sanitize_date_range(start_date, end_date)

    # Step 2: Extract Authorization
    authorization = request.headers.get("Authorization")

    # Step 3: Fetch Settled Market Data
    bettor_dict = await service.get_all_settled_market_based_on_betting_type(
        auth_user_id=str(auth_user.id),
        sports_id=sports_id,
        betting_type=betting_type,
        authorization=authorization,
        params=params,
        start_date=start_date,
        end_date=end_date,
        user_id=user_id,
    )

    # Step 4: Return Response
    return BaseResponse(data=bettor_dict)


@router.get(
    "/settled-markets/{betting_type}/export",
    status_code=status.HTTP_200_OK,
    name="Get all settled market based on betting type export",
    description="Export all settled markets for a given betting type with optional filters.",
    operation_id="get_all_settled_market_based_on_betting_type_export",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Unauthorized access."},
        404: {"model": NotFoundResponse, "description": "User Not Found."},
    },
    dependencies=[Depends(CheckPermission())],
)
async def get_all_settled_market_based_on_betting_type_export(
    request: Request,
    auth_user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    service: Annotated[AccountStatementService, Depends()],
    betting_type: Annotated[SettledBettingType, Path()],
    file_name: Annotated[str, Query()],
    file_type: Annotated[FileType, Query()],
    sports_id: Annotated[int, Query()],
    start_date: Annotated[datetime | None, Query()] = None,
    end_date: Annotated[datetime | None, Query()] = None,
    user_id: Annotated[UUID | None, Query()] = None,
) -> StreamingResponse:
    """
    Export all settled markets for a specific betting type with optional filters.
    Returns:
        StreamingResponse: A streaming response containing the exported file data.

    Raises:
        InvalidDateException: If only one of `start_date` or `end_date` is provided.
    """
    start_date, end_date = apply_and_sanitize_date_range(start_date, end_date)

    # Step 2: Extract Authorization Header
    authorization = request.headers.get("Authorization")

    # Step 3: Fetch Settled Market Data and Return Export
    return await service.get_all_settled_market_based_on_betting_type_export(
        auth_user_id=str(auth_user.id),
        sports_id=sports_id,
        betting_type=betting_type,
        authorization=authorization,
        start_date=start_date,
        end_date=end_date,
        file_name=file_name,
        file_type=file_type,
        user_id=user_id,
    )


@router.get(
    "/settled/pnl",
    status_code=status.HTTP_200_OK,
    name="Get all settled market based on betting type",
    description="Retrieve all settled markets for a given betting type with optional filters.",
    operation_id="get_all_settled_market_pnl",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Unauthorized access."},
        404: {"model": NotFoundResponse, "description": "User Not Found."},
    },
)
async def get_all_settled_market_pnl(
    request: Request,
    service: Annotated[AccountStatementService, Depends()],
    logged_in_user: Annotated[BaseUserResponse, Depends(CheckPermission())],
    start_date: Annotated[datetime | None, Query()] = None,
    end_date: Annotated[datetime | None, Query()] = None,
    user_id: Annotated[UUID | None, Query()] = None,
) -> BaseResponse[TotalSportsTabResponse]:
    # Step 1: Validate Date Filters
    if (start_date and not end_date) or (end_date and not start_date):
        raise InvalidDateException()

    # Step 2: Extract Authorization
    authorization = request.headers.get("Authorization")

    start_date, end_date = apply_and_sanitize_date_range(start_date, end_date)

    # Step 3: Fetch Settled Market Data
    bettor_dict = await service.get_all_settled_market_pnl(
        logged_in_user=logged_in_user,
        authorization=authorization,
        start_date=start_date,
        end_date=end_date,
        user_id=user_id,
    )

    # Step 4: Return Response
    return BaseResponse(data=bettor_dict)


@router.get(
    "/settled-markets/pnl/casino",
    status_code=status.HTTP_200_OK,
    name="Get all settled casino markets",
    description="Get all settled casino markets",
    operation_id="get_all_settled_casino_markets",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Unauthorized access."},
        404: {"model": NotFoundResponse, "description": "User Not Found."},
    },
    dependencies=[Depends(CheckPermission())],
)
async def fetch_settled_casino_games_handler(
    request: Request,
    service: Annotated[AccountStatementService, Depends()],
    params: Annotated[Params, Depends()],
    search: Annotated[str | None, Query()] = None,
    start_date: Annotated[datetime | None, Query()] = None,
    end_date: Annotated[datetime | None, Query()] = None,
    user_id: Annotated[UUID | None, Query()] = None,
) -> BaseResponse[PaginatedSettledGameResponse]:
    authorization = request.headers.get("Authorization")

    # Sanitize the date range (limit to 90 days, no future dates, from <= to)
    start_date, end_date = apply_and_sanitize_date_range(start_date, end_date)

    return BaseResponse(
        await service.fetch_settled_casino_games(
            params,
            search=search,
            authorization=authorization,
            start_date=start_date,
            end_date=end_date,
            user_id=user_id,
        )
    )


@router.get(
    "/settled-markets/pnl/casino/export",
    status_code=status.HTTP_200_OK,
    name="Get all settled casino markets export",
    description="Get all settled casino markets export",
    operation_id="get_all_settled_casino_markets_export",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Unauthorized access."},
        404: {"model": NotFoundResponse, "description": "User Not Found."},
    },
    dependencies=[Depends(CheckPermission())],
)
async def fetch_settled_casino_games(
    request: Request,
    service: Annotated[AccountStatementService, Depends()],
    file_name: Annotated[str, Query()],
    file_type: Annotated[FileType, Query()],
    search: Annotated[str | None, Query()] = None,
    start_date: Annotated[datetime | None, Query()] = None,
    end_date: Annotated[datetime | None, Query()] = None,
    user_id: Annotated[UUID | None, Query()] = None,
) -> StreamingResponse:
    authorization = request.headers.get("Authorization")

    start_date, end_date = apply_and_sanitize_date_range(start_date, end_date)

    return await service.fetch_settled_casino_games_export(
        file_name=file_name,
        file_type=file_type,
        search=search,
        authorization=authorization,
        start_date=start_date,
        end_date=end_date,
        user_id=user_id,
    )


@router.get(
    "/settled-markets/pnl/casino/total-pnl",
    status_code=status.HTTP_200_OK,
    name="Fetch Total Settled Casino Pnl",
    description="Fetch Total Settled Casino Pnl",
    operation_id="fetch_total_settled_casino_pnl",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Unauthorized access."},
        404: {"model": NotFoundResponse, "description": "User Not Found."},
    },
    dependencies=[Depends(CheckPermission())],
)
async def fetch_total_settled_casino_pnl(
    request: Request,
    service: Annotated[AccountStatementService, Depends()],
    search: Annotated[str | None, Query()] = None,
    start_date: Annotated[datetime | None, Query()] = None,
    end_date: Annotated[datetime | None, Query()] = None,
    user_id: Annotated[UUID | None, Query()] = None,
) -> BaseResponse[TotalCasinoPNLResponse]:
    authorization = request.headers.get("Authorization")

    start_date, end_date = apply_and_sanitize_date_range(start_date, end_date)

    return BaseResponse(
        await service.get_total_casino_pnl(
            search=search,
            authorization=authorization,
            start_date=start_date,
            end_date=end_date,
            user_id=user_id,
        )
    )


@router.get(
    "/users/current-user-downline-recursive",
    status_code=status.HTTP_200_OK,
    name="Get all downline recursive accounts for current user",
    description="Get all downline recursive accounts for current user",
    operation_id="Get_all_downline_recursive_accounts_for_currrent_user",
    responses={
        401: {"model": UnauthorizedResponse, "description": "Forbidden"},
        404: {"model": NotFoundResponse, "description": "User Not Found"},
    },
    dependencies=[Depends(CheckPermission())],
)
async def get_all_downline_recursive_for_curent_user(
    request: Request,
    service: Annotated[AccountStatementService, Depends()],
    parent_user_id: Annotated[UUID, Query()],
    username: Annotated[str | None, Query()] = None,
    role: Annotated[RoleType | None, Query()] = None,
) -> BaseResponse[list]:
    """
    API endpoint to retrieve the recursive downline of a parent user, including account details, balances, and exposure.

    Args:
        request (Request): The HTTP request object to extract headers like Authorization.
        service (AccountStatementService): The service layer dependency for fetching downline details.
        parent_user_id (UUID): The ID of the parent user whose downline is to be retrieved.
        username (str | None, optional): Filter for querying users based on their username.
        role (RoleType | None, optional): Filter downline by specific user roles (e.g., bettor, manager).

    Returns:
        BaseResponse[list[dict]]: dict containing the recursive downline
        user details.

    Responses:
        401: Unauthorized access, returned when the user does not have the correct permissions.
        404: User not found, returned when the provided parent_user_id does not exist in the system.
    """
    authorization = request.headers.get("Authorization")

    headers = {"Authorization": authorization}
    user_details = await UserServiceClient().get_all_downline_recursive(
        headers=headers,
        parent_user_id=parent_user_id,
        username=username,
        role=role,
        name=None,
        user_ip_address=None,
    )
    if user_details:
        filtered_data = [item["username"] for item in user_details["data"]]

    else:
        filtered_data = []
    return BaseResponse(data=filtered_data)
