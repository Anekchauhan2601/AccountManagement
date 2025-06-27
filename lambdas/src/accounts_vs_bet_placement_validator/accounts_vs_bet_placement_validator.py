import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import asyncpg
from asyncpg import Connection
from external_service_client.accountmanagement.client import AccountManagementClient
from external_service_client.bettingengine.client import BettingEngineClient
from external_service_client.userservice.client import UserServiceClient

INTERVAL = 8

logging.info("AccountsVsBetPlacementValidator Lambda Function Started")


async def get_db_connection(
    user: str, password: str, database: str, host: str, port: str
) -> Connection:
    try:
        logging.info("Connecting to database")
        conn = await asyncpg.connect(
            user=user,
            password=password,
            database=database,
            host=host,
            port=port,
            timeout=10,
        )
        logging.info("Connected to database")
        return conn
    except Exception as exc:
        logging.error("Error connecting to database", exc)
        raise


async def sync_accounts_bets_placement() -> None:
    """
    Synchronize bets and account placements.

    Retrieves bets from the Betting Engine, checks for existing bets in the database,
    updates bettor balances, fetches upline user accounts, and updates manager balances.
    """
    try:
        login_details = await UserServiceClient().auth_login(
            os.environ["API_INVOKER_USERNAME"],
            os.environ["API_INVOKER_PASSWORD"],
            False,
        )

        access_token = login_details.access_token

        headers = {"Authorization": f"Bearer {access_token}"}

        bets = await BettingEngineClient().get_bets(
            headers,
            datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=INTERVAL),
            datetime.now(timezone.utc).replace(tzinfo=None),
        )
        bets = bets.get("data", [])
        if not bets:
            return None

        bettors_exposure = {}
        bettor_ids = []

        for bet in bets:
            bettor_ids.append(bet.get("user_id"))
            bettors_exposure[(bet.get("user_id"), bet.get("market_id"))] = bet.get(
                "total_exposure"
            )

        logging.info(bettor_ids)

        logging.info("Establish a database connection")
        conn = await get_db_connection(
            os.environ["DATABASE_USER"],
            os.environ["DATABASE_PASSWORD"],
            os.environ["DATABASE_NAME"],
            os.environ["DATABASE_HOST"],
            os.environ["DATABASE_PORT"],
        )

        logging.info("Connected to RDS")

        logging.info("Fetch processed bets from the database")
        # Fetch processed bets from the database
        async with conn.transaction():
            processed_bets = await conn.fetch(
                """SELECT user_id, bet_id, market_id, amount FROM account_bets"""
            )

        logging.info("Organize bets by bettor")
        # Organize bets by bettor
        bettor_bets = {}
        for bet in bets:
            bet_exists = False
            for unprocessed_bet in processed_bets:
                if unprocessed_bet.get("bet_id") == bet.get("bet_id"):
                    bet_exists = True
                    break
            if not bet_exists:
                if bettor_bets.get(bet.get("user_id")):
                    bettor_bets[bet.get("user_id")].append(
                        {
                            "bet_id": bet.get("bet_id"),
                            "amount": round(abs(bet.get("expected_liability")), 2),
                            "market_id": bet.get("market_id"),
                            "market_source": bet.get("market_source"),
                            "runner_id": bet.get("selection_id"),
                            "total_exposure": round(abs(bet.get("total_exposure")), 2),
                        }
                    )
                else:
                    bettor_bets[bet.get("user_id")] = [
                        {
                            "bet_id": bet.get("bet_id"),
                            "amount": round(abs(bet.get("expected_liability")), 2),
                            "market_id": bet.get("market_id"),
                            "market_source": bet.get("market_source"),
                            "runner_id": bet.get("selection_id"),
                            "total_exposure": round(abs(bet.get("total_exposure")), 2),
                        }
                    ]

        logging.info(bettor_bets)

        logging.info("Update bettor balances")
        # Update bettor balances
        for key, value in bettor_bets.items():
            await AccountManagementClient().patch_bettor_balance(
                headers=headers, account_id=key, bets_ids_amounts=value
            )

        bettor_ids_ = list(bettor_bets.keys())

        if not bettor_ids_:
            return None

        logging.info("Get unique bettor IDs")
        bettor_ids_ = list(set(bettor_ids_))

        # Retrieve upline user accounts
        upline_users = await UserServiceClient().get_upline_accounts(
            headers, bettor_ids_
        )
        upline_users = upline_users.get("data")

        logging.info(upline_users)

        # Organize upline user accounts
        logging.info("Organize upline user accounts")
        bettor_managers_dict = {}
        for upline_user in upline_users:
            for parent_user in upline_user.get("upline_accounts"):
                if bettor_managers_dict.get(upline_user.get("id")):
                    bettor_managers_dict[upline_user.get("id")].append(
                        parent_user.get("id")
                    )
                else:
                    bettor_managers_dict[upline_user.get("id")] = [
                        parent_user.get("id")
                    ]

        manager_balance_bets = {}

        for key, value in bettor_bets.items():
            for _ in value:
                for upline_id in bettor_managers_dict.get(key):
                    exposure_dict = {
                        "bettor_id": key,
                        "total_exposure": round(abs(_["total_exposure"]), 2),
                        "market_id": _["market_id"],
                    }
                    if manager_balance_bets.get(upline_id):
                        if exposure_dict not in manager_balance_bets.get(upline_id):
                            manager_balance_bets[upline_id].append(exposure_dict)
                    else:
                        manager_balance_bets[upline_id] = [exposure_dict]

        logging.info(manager_balance_bets)
        # Update manager balances
        logging.info("Update manager balances")
        for key, value in manager_balance_bets.items():
            await AccountManagementClient().patch_manager_balance(
                headers=headers, account_id=key, missing_manager_exposures=value
            )

    except Exception as exc:
        logging.exception(exc)
        logging.error(f"Error syncing bets and accounts placement: {exc}")
        raise exc

    return None


async def sync_bets(*args) -> dict[str, Any]:
    """
    Orchestrates the synchronization of accounts and bets.

    Returns:
        dict[str, Any]: The result of the synchronization process.
    """
    try:
        await sync_accounts_bets_placement()
        return {
            "statusCode": 200,
            "body": "Accounts and Bets Placement Synced Successfully",
        }
    except Exception as exc:
        logging.error(
            f"Error while syncing in Account vs Bet Placement Validator: {exc}"
        )
        raise


def accounts_vs_bet_placement_validator(event, context) -> None:
    """
    Entry point for AWS Lambda to trigger the synchronization process.

    Args:
        event: The event data.
        context: The context in which the function is called.
    """
    asyncio.run(sync_bets(event, context))
