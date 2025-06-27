import asyncio
import base64
import gzip
import logging
import os
import time
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import orjson
from confluent_kafka import Producer
from constant import BatchSize, MarketSourceTypes, RoleType, TransactionType, Type
from external_service_client.userservice.client import UserServiceClient
from psycopg import AsyncConnection, sql
from python.utils import (
    get_betting_db_connection,
    get_db_connection,
    get_ref_id_with_role,
    str_to_bool,
)
from redis.asyncio import Redis

redis_host = os.environ.get("REDIS_HOST")
redis_port = os.environ.get("REDIS_PORT")

# Redis URL
redis_url = f"redis://{redis_host}:{redis_port}"


redis = Redis.from_url(redis_url, decode_responses=True)


def convert_dict_to_tuple(data):
    """
    Convert a dictionary into a tuple for database insertion.

    Args:
        data (dict): The dictionary to convert.

    Returns:
        tuple: A tuple with the values from the dictionary.
    """
    return (
        data.get("user_id"),
        data.get("base_points"),
        data.get("own_balance"),
        data.get("downline_balance"),
        data.get("profit_and_loss"),
        data.get("updated_at"),
    )


async def upline_account_settlement(settlement_data: list, conn: AsyncConnection):
    try:
        logging.info("Starting upline account settlement process")
        bettor_account_ids = [data_["user_id"] for data_ in settlement_data]
        logging.info("Fetching upline accounts")

        upline_accounts = await UserServiceClient().get_upline_accounts(
            bettor_ids=bettor_account_ids
        )
        upline_accounts_ = upline_accounts.get("data")

        total_upline_account = {}
        for upline_user in upline_accounts_:
            for parent_user in upline_user.get("upline_accounts"):
                if total_upline_account.get(upline_user.get("id")):
                    total_upline_account[upline_user.get("id")].append(
                        parent_user.get("id")
                    )
                else:
                    total_upline_account[upline_user.get("id")] = [
                        parent_user.get("id")
                    ]

        upline_pnl = {}
        for _data in settlement_data:
            for user_ in total_upline_account.get(_data.get("user_id")):
                if upline_pnl.get(user_):
                    upline_pnl[user_] += _data.get("profit_and_loss")
                else:
                    upline_pnl[user_] = _data.get("profit_and_loss")

        user_ids_pnl = [(key, round(value, 2)) for key, value in upline_pnl.items()]
        # Ensure the list is not empty
        if user_ids_pnl:
            logging.info("Updating upline accounts")

            # Construct the bulk update query
            parent_query = sql.SQL(
                """
                WITH updated_values (user_id, profit_and_loss) AS (
                    VALUES {values}
                )
                UPDATE accounts
                SET
                    base_points = accounts.base_points,
                    own_balance = accounts.own_balance,
                    downline_balance = ROUND(CAST(accounts.downline_balance + updated_values.profit_and_loss AS numeric), 2),
                    profit_and_loss = ROUND(CAST(accounts.profit_and_loss + updated_values.profit_and_loss AS numeric), 2),
                    updated_at = NOW()
                FROM updated_values
                WHERE accounts.user_id = updated_values.user_id::UUID;
                """
            ).format(
                values=sql.SQL(", ").join(
                    sql.SQL("({}::uuid, {}::float)").format(
                        sql.Literal(uid), sql.Literal(pnl)
                    )
                    for uid, pnl in user_ids_pnl
                )
            )

            # Execute the bulk update query
            await conn.execute(parent_query)

        logging.info("Upline account settlement completed successfully")

    except Exception as e:
        logging.error(
            f"Error occurred while settling parent accounts: {e}", exc_info=True
        )
        raise


async def child_account_settlement(settlement_data: list, conn: AsyncConnection):
    try:
        # Establish a database connection
        logging.info("Starting child account settlement process")

        market_id_ = str(settlement_data[0]["market_id"])

        # Extract user_id and profit_and_loss values for bulk update
        user_ids_pnl = [
            (data["user_id"], round(data["profit_and_loss"], 2))
            for data in settlement_data
        ]

        # Flatten bet_ids from settlement_data
        bet_ids_ = [bet_id for data in settlement_data for bet_id in data["bet_ids"]]

        # Ensure the list is not empty before executing
        if user_ids_pnl:
            logging.info("Updating child accounts")

            # Construct the bulk update query dynamically
            bettor_query = sql.SQL(
                """
                WITH updated_values (user_id, profit_and_loss) AS (
                    VALUES {values}
                )
                UPDATE accounts
                SET
                    base_points = accounts.base_points,
                    own_balance = ROUND(CAST(accounts.own_balance + updated_values.profit_and_loss AS numeric), 2),
                    downline_balance = accounts.downline_balance,
                    profit_and_loss = ROUND(CAST(accounts.profit_and_loss + updated_values.profit_and_loss AS numeric), 2),
                    updated_at = NOW()
                FROM updated_values
                WHERE accounts.user_id = updated_values.user_id::UUID;
                """
            ).format(
                values=sql.SQL(", ").join(
                    sql.SQL("({}::uuid, {}::float)").format(
                        sql.Literal(uid), sql.Literal(pnl)
                    )
                    for uid, pnl in user_ids_pnl
                )
            )

            # Execute the bulk update query
            await conn.execute(bettor_query)

        logging.info("Marking bets as settled")
        query = sql.SQL(
            """
                        UPDATE account_bets
                        SET is_bet_settled = True
                        WHERE bet_id = ANY(%s::int[])
                    """
        )

        await conn.execute(query, (bet_ids_,))

        logging.info("Calculating sums of amounts and reserved amounts for users")
        sums_query = sql.SQL(
            """
                SELECT
                    a.user_id,
                    a.own_balance,
                    COALESCE(SUM(obm.amount), 0) AS total_amount,
                    COALESCE(SUM(rbm.reserved_amount), 0) AS total_reserved_amount
                FROM
                    accounts a
                LEFT JOIN
                    ongoing_bets_markets_balances obm
                    ON obm.bettor_id = a.user_id
                    AND obm.deleted_at IS NULL
                    AND obm.market_id != %s
                LEFT JOIN
                    reserved_bets_balance rbm
                    ON rbm.bettor_id = a.user_id
                    AND rbm.market_id != %s
                    AND rbm.expiration_date >= NOW()
                WHERE
                    a.user_id = ANY(%s::uuid[])
                GROUP BY
                    a.user_id
                """
        )

        user_ids = [data["user_id"] for data in settlement_data]
        sums_result = await conn.execute(sums_query, (market_id_, market_id_, user_ids))
        sums_result = await sums_result.fetchall()

        # Process the sums_result and set the values in Redis
        async with redis.pipeline() as pipeline:
            logging.info("Updating redis for bettors")
            for row in sums_result:
                user_id = row["user_id"]
                own_balance = row["own_balance"]
                total_amount = row["total_amount"]
                total_reserved_amount = row["total_reserved_amount"]
                balance_value = own_balance - total_amount - total_reserved_amount
                logging.info(
                    f"For user_id {str(user_id)}, own balance is {own_balance}, total amount is {total_amount}, total reserved amount is {total_reserved_amount}"
                )
                # Set the calculated balance in Redis
                pipeline.set(
                    name=f"Balance-{user_id}", value=str(round(balance_value, 2))
                )
            await pipeline.execute()
            logging.info("Completed updating redis for bettors")

        logging.info("Child account settlement completed successfully")

    except Exception as e:
        logging.error(
            f"Error occurred while settling bettor accounts: {e}", exc_info=True
        )
        raise


async def get_bets(settlement_data: list, betting_conn: AsyncConnection):

    logging.info("Started getting bets.")

    market_id = str(settlement_data[0]["market_id"])

    bet_ids_ = []
    for entry in settlement_data:
        bet_ids_.extend(entry["bet_ids"])

    bets = []

    logging.info("Get Bets from Betting Engine DB")

    async with betting_conn.transaction():
        for i in range(0, len(bet_ids_), 500):
            batch = bet_ids_[i : i + 500]  # Split into chunks of 500

            batch_bets = await betting_conn.execute(
                sql.SQL(
                    """
                  SELECT id AS bet_id, selection_id, sports_id, status,
                         expected_liability, expected_profit
                  FROM bets
                  WHERE market_id = %s AND id = ANY(%s)
                  """
                ),
                (market_id, batch),
            )

            batch_bets = await batch_bets.fetchall()

            bets.extend(batch_bets)

        bet_id_to_selection_id = {}
        bet_id_to_bet_details = {}
        for bet in bets:
            bet_id_to_selection_id[bet["bet_id"]] = bet["selection_id"]
            bet_id_to_bet_details[bet["bet_id"]] = bet

        logging.info(f"List of Bets from Betting Engine Database: {bets}")

        sports_id = bets[0]["sports_id"]

    logging.info("Completed getting bets.")

    return bet_id_to_selection_id, bet_id_to_bet_details, sports_id


async def account_settling_finalizer_for_bettor(
    settlement_data: list,
    conn: AsyncConnection,
    bet_id_to_selection_id: dict,
    bet_id_to_bet_details: dict,
    sports_id: int,
    kafka_message_payload: dict,
):

    try:
        logging.info("start settling finalizer for bettor")
        aggregated_commission_data = {}
        accounts_by_bets = defaultdict(lambda: defaultdict(list))
        accounts_bets_ids = []
        prepare_account_books = []
        accounts_bets_list = []
        market_id = str(settlement_data[0]["market_id"])
        winner_name = settlement_data[0]["winner_name"]
        fancy_result = settlement_data[0]["result"]
        betting_type = settlement_data[0]["betting_type"]

        market_source = settlement_data[0]["market_source"]

        statement_type = market_source

        sport_name = settlement_data[0]["sports_name"]
        event_name = settlement_data[0]["event_name"]
        competition_name = settlement_data[0]["competition_name"]
        market_name = settlement_data[0]["market_name"]
        market_type = settlement_data[0]["market_type"]

        win_market_name = settlement_data[0]["win_market_name"]

        logging.info("Checking bets details")
        bet_ids_ = []
        for entry in settlement_data:
            bet_ids_.extend(entry["bet_ids"])

        for entry in settlement_data:
            user_id = entry["user_id"]
            bet_ids = entry["bet_ids"]
            betting_type = entry["betting_type"]
            voided_or_cancelled = str_to_bool(entry["voided_or_cancelled"])
            profit_and_loss = entry["profit_and_loss"]

            for bet_id in bet_ids:
                accounts_by_bets[user_id][bet_id_to_selection_id.get(bet_id)].append(
                    bet_id_to_bet_details[bet_id]
                )
                account_bet_data = {"user_id": user_id, "bet_id": bet_id}
                accounts_bets_ids.append(account_bet_data)

                query = sql.SQL(
                    """
                    SELECT user_id, bet_id
                    FROM account_bets
                    WHERE user_id = %s AND bet_id = %s AND is_bettor_books_updated = true
                """
                )
                result = await conn.execute(query, (user_id, bet_id))
                existing_account_bet = await result.fetchone()

                if existing_account_bet:
                    logging.info(
                        f"Skipping duplicate message for user {user_id}, bet {bet_id}."
                    )
                    continue

                query = sql.SQL(
                    """
                    SELECT account_id, runner_id, market_id
                    FROM account_books
                    WHERE account_id = %s AND runner_id = %s AND market_id = %s
                """
                )
                result = await conn.execute(
                    query, (user_id, bet_id_to_selection_id.get(bet_id), market_id)
                )
                existing_account_book = await result.fetchone()
                if existing_account_book:
                    logging.info(
                        f"Skipping duplicate message for user {user_id}, runner {bet_id_to_selection_id.get(bet_id)}."
                    )
                    continue

        transaction_list = []
        logging.info(
            f"account_settling_finalizer_for_bettor =>accounts_by_bets.items() {accounts_by_bets.items()}"
        )

        for user_id, runners in accounts_by_bets.items():
            for runner_id, bets in runners.items():
                market_pnl = 0
                logging.info(f"account_settling_finalizer_for_bettor bets : {bets}")
                for bet in bets:
                    if bet.get("status") == "WON":
                        market_pnl += bet.get("expected_profit")
                    elif bet.get("status") == "LOST":
                        market_pnl += bet.get("expected_liability")
                logging.info(
                    f"account_settling_finalizer_for_bettor =>market_pnl {market_pnl}"
                )
                accounts_query = sql.SQL(
                    """
                    SELECT user_rate, own_balance
                    FROM accounts
                    WHERE user_id = %s
                """
                )
                accounts_result = await conn.execute(accounts_query, (user_id,))
                account = await accounts_result.fetchone()

                user_rate = account["user_rate"]
                if user_rate is None:
                    user_rate = Decimal(0)
                # market_pnl_aggregate = market_pnl * Decimal(user_rate)

                logging.info(
                    f"Account books details: {user_id,sports_id,market_id,betting_type}"
                )

                prepare_account_books.append(
                    (
                        uuid4(),
                        user_id,
                        runner_id,
                        round(market_pnl, 2),
                        0,
                        market_id,
                        sports_id,
                        betting_type,
                    )
                )
                logging.info(
                    f"account_settling_finalizer_for_bettor =>prepare_account_books {prepare_account_books}"
                )

                if competition_name:
                    comments = f"{sport_name} | {competition_name} | {event_name} | {market_name}"
                else:
                    if market_type == "WIN":
                        comments = f"{sport_name} | {event_name} | {market_name} | {market_type}"
                    else:
                        comments = f"{sport_name} | {event_name} | {win_market_name} | {market_name}"
                ref_id = get_ref_id_with_role()

                key = (user_id, market_id)
                if not voided_or_cancelled:
                    if key not in aggregated_commission_data:
                        aggregated_commission_data[key] = {
                            "user_id": user_id,
                            "market_id": market_id,
                            "total_profit_and_loss": 0,
                        }
                    aggregated_commission_data[key][
                        "total_profit_and_loss"
                    ] += profit_and_loss

                    total_profit_and_loss = aggregated_commission_data[key][
                        "total_profit_and_loss"
                    ]
                else:
                    total_profit_and_loss = 0
                    winner_name = -1

                previous_balance = account["own_balance"] - Decimal(
                    total_profit_and_loss
                )
                after_balance = account["own_balance"]
                user_ids_pnl = [
                    (data["user_id"], round(data["profit_and_loss"], 2))
                    for data in settlement_data
                ]
                user_ids_pnl_dict = dict(user_ids_pnl)
                user_pnl = user_ids_pnl_dict.get(user_id, 0)

            logging.info(f"voided or cancelled => {voided_or_cancelled}")

            settled_date = datetime.now(timezone.utc).replace(tzinfo=None)

            market_result = fancy_result if fancy_result is not None else winner_name

            transaction_list.append(
                (
                    user_id,
                    round(previous_balance, 2),
                    round(after_balance, 2),
                    (TransactionType.CREDIT if user_pnl > 0 else TransactionType.DEBIT),
                    comments,
                    user_pnl,
                    ref_id,
                    market_result,
                    statement_type,
                    str(market_id),
                    settled_date,
                    settled_date,
                )
            )
            # Preparing kafka message for Aggregation data service
            kafka_message_payload["transactions"][user_id] = {"user_pnl": user_pnl}
            kafka_message_payload["settle_time"] = settled_date

            accounts_bets_list = [
                (item["user_id"], item["bet_id"]) for item in accounts_bets_ids
            ]

        if prepare_account_books:
            for _ in prepare_account_books:
                await conn.execute(
                    sql.SQL(
                        """
                                INSERT INTO account_books (id, account_id, runner_id, client_book, own_book, market_id, sports_id, betting_type)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            """
                    ),
                    _,
                )

        logging.info(f"Market source: {statement_type}")

        # Ensure lists are not empty before executing
        if accounts_bets_list:
            logging.info("Updating account bets in bulk")

            # Construct bulk update query
            account_bets_query = sql.SQL(
                """
                WITH updated_values (user_id, bet_id) AS (
                    VALUES {values}
                )
                UPDATE account_bets
                SET
                    is_bettor_books_updated = true,
                    updated_at = NOW()
                FROM updated_values
                WHERE account_bets.user_id = updated_values.user_id::UUID
                AND account_bets.bet_id = updated_values.bet_id;
                """
            ).format(
                values=sql.SQL(", ").join(
                    sql.SQL("({}::uuid, {})").format(
                        sql.Literal(user_id), sql.Literal(bet_id)
                    )
                    for user_id, bet_id in accounts_bets_list
                )
            )

            # Execute the bulk update query
            await conn.execute(account_bets_query)

        if transaction_list:
            logging.info("Inserting transactions in bulk")

            # Construct bulk insert query
            transaction_query = sql.SQL(
                """
                INSERT INTO transactions (
                    from_user_id,
                    from_user_previous_balance,
                    from_user_after_balance,
                    type,
                    comments,
                    amount,
                    ref_id,
                    result,
                    transaction_type,
                    market_id,
                    created_at,
                    updated_at
                ) VALUES {values}
                """
            ).format(
                values=sql.SQL(", ").join(
                    sql.SQL("({})").format(sql.SQL(", ").join(map(sql.Literal, txn)))
                    for txn in transaction_list
                )
            )

            # Execute the bulk insert query
            await conn.execute(transaction_query)

        logging.info("Completed Account Settling Finalizer For Bettor")

    except Exception as e:
        logging.error(
            f"Error occurred while processing bettor account books: {e}", exc_info=True
        )
        raise


async def agent_books(user_rate, market_pnl, bettor_user_rate):
    rate = bettor_user_rate - user_rate
    upline_pnl = Decimal(rate) * Decimal(market_pnl)

    return upline_pnl, user_rate


async def calculate_books(user_rate, market_pnl, upline_user_rate, bettor_user_rate):
    rate = upline_user_rate - user_rate
    upline_pnl = Decimal(rate) * Decimal(market_pnl)

    return upline_pnl, user_rate


async def account_settling_finalizer_for_manager(
    settlement_data: list,
    conn: AsyncConnection,
    bet_id_to_selection_id: dict,
    bet_id_to_bet_details: dict,
    sports_id: int,
):

    try:
        logging.info("start settling finalizer for manager")
        accounts_by_bets = defaultdict(lambda: defaultdict(list))
        accounts_bets_ids = []
        bettor_account_ids = set()
        prepare_account_books = []
        market_id = str(settlement_data[0]["market_id"])

        bet_ids_ = []
        for entry in settlement_data:
            bet_ids_.extend(entry["bet_ids"])

        for entry in settlement_data:
            user_id = entry["user_id"]
            bet_ids = entry["bet_ids"]
            betting_type = entry["betting_type"]

            for bet_id in bet_ids:
                accounts_by_bets[user_id][bet_id_to_selection_id.get(bet_id)].append(
                    bet_id_to_bet_details[bet_id]
                )
                account_bet_data = {"user_id": user_id, "bet_id": bet_id}
                accounts_bets_ids.append(account_bet_data)
                bettor_account_ids.add(entry["user_id"])

        bettor_account_ids = [UUID(bet_user_id) for bet_user_id in bettor_account_ids]
        upline_accounts_response = await UserServiceClient().get_upline_accounts(
            bettor_ids=bettor_account_ids
        )
        upline_accounts_list = upline_accounts_response.get("data", {})
        upline_accounts = defaultdict(list)
        upline_account_ids = set()

        for account in upline_accounts_list:
            user_id = account["id"]
            upline_accounts[user_id].extend(account["upline_accounts"])
            for upline_account in account["upline_accounts"]:
                upline_account_ids.add(UUID(upline_account["id"]))

        logging.info(f"upline account ids: {upline_account_ids}")

        if upline_account_ids:
            upline_account_ids = list(upline_account_ids)

            accounts = await conn.execute(
                sql.SQL(
                    """
                    SELECT user_id as id, user_rate
                    FROM accounts
                    WHERE user_id = ANY(%s)
                """
                ),
                (upline_account_ids,),  # Pass the list as a tuple
            )
            accounts = await accounts.fetchall()

            user_rates = {account["id"]: account["user_rate"] for account in accounts}

            for user_id, runners in accounts_by_bets.items():
                upline_accounts_for_user = upline_accounts[user_id]
                for upline_account in upline_accounts_for_user:
                    upline_account["user_rate"] = user_rates.get(
                        UUID(upline_account["id"]), Decimal(0)
                    )

                logging.info(
                    f"account_settling_finalizer_for_manager runners.items=>{runners.items()}"
                )
                for runner_id, bets in runners.items():
                    logging.info(f"account_settling_finalizer_for_manager bets=>{bets}")
                    market_pnl = 0
                    for bet in bets:

                        if bet.get("status") == "WON":
                            market_pnl += bet.get("expected_profit")
                        elif bet.get("status") == "LOST":
                            market_pnl += bet.get("expected_liability")
                    logging.info(
                        f"account_settling_finalizer_for_manager market_pnl=>{market_pnl}"
                    )
                    accounts_query = sql.SQL(
                        """
                        SELECT user_rate
                        FROM accounts
                        WHERE user_id = %s
                    """
                    )

                    account = await conn.execute(accounts_query, (user_id,))
                    account = await account.fetchone()

                    if not account:
                        logging.info(f"Account with id {user_id} not found.")

                    account_rate = account["user_rate"]
                    if account_rate is None:
                        logging.warning(
                            "user_rate for upline user is None, defaulting to 0"
                        )
                        account_rate = Decimal(0)
                    # market_pnl_aggregate = market_pnl * Decimal(account_rate)
                    user_rate = Decimal(0)
                    for upline_account in upline_accounts_for_user:
                        upline_user_rate = upline_account["user_rate"]
                        if upline_user_rate is None:
                            logging.warning(
                                f"user_rate for upline user {upline_account['id']} is None, defaulting to 0"
                            )
                            upline_user_rate = Decimal(0)
                        if upline_account["role"] == RoleType.AGENT:
                            own_book, user_rate = await agent_books(
                                upline_user_rate, market_pnl, account_rate
                            )

                        rate = account_rate
                        if user_rate:
                            rate = user_rate
                        if upline_account["role"] == RoleType.MASTER:
                            own_book, user_rate = await calculate_books(
                                upline_user_rate, market_pnl, rate, account_rate
                            )
                        if upline_account["role"] == RoleType.SUPER_MASTER:
                            user_rate, own_book = await calculate_books(
                                upline_user_rate, market_pnl, rate, account_rate
                            )
                        if upline_account["role"] == RoleType.ADMIN:
                            own_book, user_rate = await calculate_books(
                                upline_user_rate, market_pnl, rate, account_rate
                            )
                        if upline_account["role"] == RoleType.SUPER_ADMIN:
                            own_book, user_rate = await calculate_books(
                                upline_user_rate, market_pnl, rate, account_rate
                            )
                        if upline_account["role"] == RoleType.GROUP_OWNER:
                            own_book, user_rate = await calculate_books(
                                upline_user_rate, market_pnl, rate, account_rate
                            )

                        if upline_account["role"] == RoleType.MANAGER:
                            own_book, user_rate = await calculate_books(
                                upline_user_rate, market_pnl, rate, account_rate
                            )

                        upline_user_id = upline_account["id"]
                        existing_entry_query = sql.SQL(
                            """
                            SELECT id
                            FROM account_books
                            WHERE account_id = %s AND runner_id = %s AND market_id = %s
                        """
                        )

                        existing_entry = await conn.execute(
                            existing_entry_query, (upline_user_id, runner_id, market_id)
                        )

                        existing_entry = await existing_entry.fetchone()

                        if existing_entry:
                            logging.info(
                                f"Existing entry found in account_books for upline user {upline_user_id}, runner {runner_id}. Skipping."
                            )
                            continue
                        logging.info(
                            f"Account books details: {upline_user_id, sports_id, market_id, betting_type}"
                        )
                        prepare_account_books.append(
                            (
                                uuid4(),
                                upline_user_id,
                                runner_id,
                                round(market_pnl, 2),
                                round(own_book, 2),
                                market_id,
                                sports_id,
                                betting_type,
                            )
                        )
                        logging.info(
                            f"account_settling_finalizer_for_manager =>prepare_account_books {prepare_account_books}"
                        )
                        if len(prepare_account_books) >= BatchSize.SIZE:
                            for _ in prepare_account_books:
                                await conn.execute(
                                    sql.SQL(
                                        """
                                            INSERT INTO account_books (id, account_id, runner_id, client_book, own_book, market_id, sports_id, betting_type)
                                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                                        """
                                    ),
                                    _,
                                )
                            prepare_account_books.clear()
            for _ in prepare_account_books:
                await conn.execute(
                    sql.SQL(
                        """
                            INSERT INTO account_books (id, account_id, runner_id, client_book, own_book, market_id, sports_id, betting_type)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """
                    ),
                    _,
                )

            account_bets_list = [
                (item["user_id"], item["bet_id"]) for item in accounts_bets_ids
            ]

            for i in range(0, len(account_bets_list), BatchSize.SIZE):
                batch = account_bets_list[i : i + BatchSize.SIZE]
                account_bets_query = sql.SQL(
                    """
                    WITH values (user_id, bet_id) AS (
                        VALUES (%s::uuid, %s::int)
                    )
                    UPDATE account_bets
                    SET
                        is_manager_books_updated = true,
                        updated_at = NOW()
                    FROM
                        values
                    WHERE
                        account_bets.user_id = values.user_id AND
                        account_bets.bet_id = values.bet_id;
                """
                )

                for _ in batch:
                    await conn.execute(account_bets_query, _)

            logging.info("Completed Account Settling Finalizer for Manager")

    except Exception as e:
        logging.error(
            f"Error occurred while processing manager account books: {e}", exc_info=True
        )
        raise


async def bettor_commission(
    settlement_data: list,
    resettlement: bool,
    conn: AsyncConnection,
    kafka_message_payload: dict,
):

    try:
        logging.info("Starting Bettor Commission Changes")
        accounts_bets_ids = []
        aggregated_commission_data = {}
        user_ids = []

        user_id_ = settlement_data[0]["user_id"]
        bet_id_ = settlement_data[0]["bet_ids"][0]
        market_id_ = str(settlement_data[0]["market_id"])

        logging.info("Start checking in a account_bets model")
        query_account_bets = """
            SELECT user_id, bet_id, market_id, is_commission_calculated
            FROM account_bets
            WHERE user_id=%s AND market_id=%s AND bet_id=%s AND is_commission_calculated=%s;
        """

        account_bets = await conn.execute(
            query_account_bets, (user_id_, market_id_, bet_id_, True)
        )
        account_bets = await account_bets.fetchone()

        logging.info("Start checking in a accounts_commissions model")
        user_commission = await conn.execute(
            """
            SELECT account_id, market_id
            FROM accounts_commissions
            WHERE account_id=%s AND market_id=%s;
            """,
            (user_id_, market_id_),
        )
        user_commission = await user_commission.fetchone()

        if account_bets or user_commission:
            logging.info("Commission for current batch is already calculated")
            return None

        logging.info("Get market details from betting engine")

        sport_name = settlement_data[0]["sports_name"]
        competition_name = settlement_data[0]["competition_name"]
        event_name = settlement_data[0]["event_name"]
        market_name = settlement_data[0]["market_name"]
        market_type = settlement_data[0]["market_type"]
        win_market_name = settlement_data[0]["win_market_name"]
        market_source = settlement_data[0]["market_source"]

        logging.info(f"Market source: {market_source}")
        if (
            market_source == MarketSourceTypes.FANCY
            or market_source == MarketSourceTypes.BOOKMAKER
            or market_source == MarketSourceTypes.FANCY_ODD_EVEN
        ):
            logging.info("This market is not from Betfair")
            return None
        logging.info("Market source: Betfair")
        for entry in settlement_data:
            user_id = entry["user_id"]
            profit_and_loss = entry["profit_and_loss"]
            voided_or_cancelled = str_to_bool(entry["voided_or_cancelled"])
            bet_ids = entry["bet_ids"]
            market_id = str(entry["market_id"])

            if user_id not in user_ids:
                user_ids.append(user_id)

            logging.info("Start aggregating pnl for profit market")
            if not voided_or_cancelled:
                key = (user_id, market_id)
                if key not in aggregated_commission_data:
                    aggregated_commission_data[key] = {
                        "user_id": user_id,
                        "market_id": market_id,
                        "total_profit_and_loss": 0,
                    }
                aggregated_commission_data[key][
                    "total_profit_and_loss"
                ] += profit_and_loss

            logging.info(
                "prepare data for update flag is_commission_calculated to true"
            )
            for bet_id in bet_ids:
                account_bet_data = {
                    "user_id": user_id,
                    "bet_id": bet_id,
                    "market_id": market_id,
                }
                accounts_bets_ids.append(account_bet_data)

        logging.info("get all accounts details based on given user_id")
        user_ids_array = "{" + ",".join([str(uid) for uid in user_ids]) + "}"

        user_accounts = await conn.execute(
            """
            SELECT user_id, own_balance
            FROM accounts
            WHERE user_id = ANY(%s::uuid[]);
            """,
            (user_ids_array,),
        )
        user_accounts = await user_accounts.fetchall()
        user_accounts_ = {}
        for record in user_accounts:
            user_accounts_[str(record["user_id"])] = {
                "user_id": str(record["user_id"]),
                "own_balance": float(record["own_balance"]),
            }

        logging.info("Calculate commission for each user and marketId")
        calculated_commission = []
        for item in aggregated_commission_data.values():
            aggregated_pnl = item["total_profit_and_loss"]
            if aggregated_pnl > 0:
                commission = aggregated_pnl * 0.02
                calculated_commission.append(
                    {
                        "user_id": item["user_id"],
                        "market_id": item["market_id"],
                        "commission": commission,
                    }
                )
        # Prepare bulk insert data
        accounts_commission_list = [
            (item["user_id"], item["market_id"], item["commission"])
            for item in calculated_commission
        ]

        if accounts_commission_list:
            logging.info("Start adding data in accounts commission table")

            # Construct bulk insert query
            account_commission_query = sql.SQL(
                """
                INSERT INTO accounts_commissions (
                    account_id,
                    market_id,
                    commission_amount
                ) VALUES {values}
                """
            ).format(
                values=sql.SQL(", ").join(
                    sql.SQL("({}::uuid, {}::TEXT, {}::FLOAT)").format(
                        sql.Literal(acc_id),
                        sql.Literal(market_id),
                        sql.Literal(commission),
                    )
                    for acc_id, market_id, commission in accounts_commission_list
                )
            )

            # Execute the bulk insert query
            await conn.execute(account_commission_query)

        logging.info("Update bettor's own_balance")
        aggregated_commissions_ = defaultdict(float)
        for item in calculated_commission:
            aggregated_commissions_[item["user_id"]] += item["commission"]

        # Prepare list of tuples (user_id, commission) for bulk update
        total_commission_of_user = [
            (str(user_id), commission)
            for user_id, commission in aggregated_commissions_.items()
        ]

        if total_commission_of_user:
            logging.info("Start bulk updating accounts for own balance adjustment")

            # Construct bulk update query
            own_balance_update_query = sql.SQL(
                """
                WITH updated_values (user_id, commission) AS (
                    VALUES {values}
                )
                UPDATE accounts
                SET
                    base_points = ROUND(CAST(accounts.base_points AS numeric), 2),
                    own_balance = ROUND(CAST(accounts.own_balance - updated_values.commission AS numeric), 2),
                    downline_balance = accounts.downline_balance,
                    profit_and_loss = ROUND(CAST(accounts.profit_and_loss AS numeric), 2),
                    updated_at = NOW()
                FROM updated_values
                WHERE accounts.user_id = updated_values.user_id::UUID;
                """
            ).format(
                values=sql.SQL(", ").join(
                    sql.SQL("({}::uuid, {}::float)").format(
                        sql.Literal(user_id), sql.Literal(commission)
                    )
                    for user_id, commission in total_commission_of_user
                )
            )

            # Execute bulk update query
            await conn.execute(own_balance_update_query)

        logging.info("Fetching upline accounts")
        bettor_account_ids = [data_["user_id"] for data_ in settlement_data]

        upline_accounts = await UserServiceClient().get_upline_accounts(
            bettor_ids=bettor_account_ids
        )
        upline_accounts_ = upline_accounts.get("data")
        total_upline_account = {}
        for upline_user in upline_accounts_:
            for parent_user in upline_user.get("upline_accounts"):
                if total_upline_account.get(upline_user.get("id")):
                    total_upline_account[upline_user.get("id")].append(
                        parent_user.get("id")
                    )
                else:
                    total_upline_account[upline_user.get("id")] = [
                        parent_user.get("id")
                    ]

        # Use commission instead of profit and loss
        upline_commission = {}  # Dictionary to hold the commission for upline accounts

        # Loop through the settlement data and update upline_commission for each user
        for _data in settlement_data:
            user_id = _data.get("user_id")
            user_commission = aggregated_commissions_.get(
                user_id, 0
            )  # Fetch the commission for this user

            for upline_user in total_upline_account.get(user_id, []):
                if upline_commission.get(upline_user):
                    upline_commission[upline_user] += user_commission
                else:
                    upline_commission[upline_user] = user_commission

        user_ids_commission = [(key, value) for key, value in upline_commission.items()]

        logging.info("Updating upline accounts with commission")
        if user_ids_commission:
            logging.info("Start bulk updating accounts for commission deduction")

            # Construct bulk update query
            parent_query = sql.SQL(
                """
                WITH updated_values (user_id, commission) AS (
                    VALUES {values}
                )
                UPDATE accounts
                SET
                    base_points = ROUND(CAST(accounts.base_points AS numeric), 2),
                    downline_balance = accounts.downline_balance - updated_values.commission,
                    updated_at = NOW()
                FROM updated_values
                WHERE accounts.user_id = updated_values.user_id::UUID;
                """
            ).format(
                values=sql.SQL(", ").join(
                    sql.SQL("({}::uuid, {}::float)").format(
                        sql.Literal(user_id), sql.Literal(commission)
                    )
                    for user_id, commission in user_ids_commission
                )
            )

            # Execute bulk update query
            await conn.execute(parent_query)

        logging.info("Update Flag is_commission_calculated to True in account_bets")
        # Prepare list of tuples (user_id, bet_id, market_id) for bulk update
        accounts_bets_list = [
            (item["user_id"], item["bet_id"], item["market_id"])
            for item in accounts_bets_ids
        ]

        if accounts_bets_list:
            logging.info("Start bulk updating account bets for commission calculation")

            # Construct bulk update query
            account_bets_query = sql.SQL(
                """
                WITH updated_values (user_id, bet_id, market_id) AS (
                    VALUES {values}
                )
                UPDATE account_bets
                SET
                    is_commission_calculated = true,
                    updated_at = NOW()
                FROM updated_values
                WHERE account_bets.user_id = updated_values.user_id::UUID
                AND account_bets.bet_id = updated_values.bet_id::INT
                AND account_bets.market_id = updated_values.market_id::TEXT;
                """
            ).format(
                values=sql.SQL(", ").join(
                    sql.SQL("({}::uuid, {}::int, {}::TEXT)").format(
                        sql.Literal(user_id),
                        sql.Literal(bet_id),
                        sql.Literal(market_id),
                    )
                    for user_id, bet_id, market_id in accounts_bets_list
                )
            )

            # Execute bulk update query
            await conn.execute(account_bets_query)

        logging.info("Add transaction in transaction table for commission entry")
        transaction_list = []
        for user_id, commission in aggregated_commissions_.items():
            previous_balance = user_accounts_.get(user_id).get("own_balance")
            after_balance = previous_balance - commission
            if competition_name:
                comments = f"{sport_name} | {competition_name} | {event_name} | {market_name} | Comm 2%"
            else:
                if market_type == "WIN":
                    comments = f"{sport_name} | {event_name} | {market_name} | {market_type} | Comm 2%"
                else:
                    comments = f"{sport_name} | {event_name} | {win_market_name} | {market_name} | Comm 2%"

            ref_id = get_ref_id_with_role()

            settled_date = datetime.now(timezone.utc).replace(tzinfo=None)

            transaction_list.append(
                (
                    user_id,
                    round(previous_balance, 2),
                    round(after_balance, 2),
                    TransactionType.DEBIT,
                    comments,
                    float(f"-{commission}"),
                    ref_id,
                    Type.DEPOSIT_WITHDRAW,
                    market_id,
                    settled_date,
                    settled_date,
                )
            )
            if user_id not in kafka_message_payload["transactions"]:
                kafka_message_payload["transactions"][user_id] = {}
            kafka_message_payload["transactions"][user_id]["commission"] = commission

        if transaction_list:
            logging.info("Start bulk inserting transactions")

            # Construct bulk insert query
            transaction_query = sql.SQL(
                """
                INSERT INTO transactions (
                    from_user_id,
                    from_user_previous_balance,
                    from_user_after_balance,
                    type,
                    comments,
                    amount,
                    ref_id,
                    transaction_type,
                    market_id,
                    created_at,
                    updated_at
                ) VALUES {values}
                """
            ).format(
                values=sql.SQL(", ").join(
                    sql.SQL(
                        "({}, ROUND({}::DECIMAL, 2), ROUND({}::DECIMAL, 2), {}::transactiontype, {}, {}::FLOAT, {}, {}::type, {}, {}, {})"
                    ).format(
                        sql.Literal(from_user_id),
                        sql.Literal(previous_balance),
                        sql.Literal(after_balance),
                        sql.Literal(txn_type),
                        sql.Literal(comments),
                        sql.Literal(amount),
                        sql.Literal(ref_id),
                        sql.Literal(transaction_type),
                        sql.Literal(market_id),
                        sql.Literal(created_at),
                        sql.Literal(updated_at),
                    )
                    for (
                        from_user_id,
                        previous_balance,
                        after_balance,
                        txn_type,
                        comments,
                        amount,
                        ref_id,
                        transaction_type,
                        market_id,
                        created_at,
                        updated_at,
                    ) in transaction_list
                )
            )

            # Execute bulk insert query
            await conn.execute(transaction_query)

        logging.info("Start updating latest transaction in account table")

        transactions_data = await conn.execute(
            sql.SQL(
                """
            SELECT from_user_id, id
            FROM transactions
            WHERE from_user_id = ANY(%s::uuid[]);
            """
            ),
            (user_ids,),
        )

        get_transactions = await transactions_data.fetchall()
        latest_transaction = {}
        for record in get_transactions:
            latest_transaction[str(record["from_user_id"])] = str(record["id"])

        logging.info("Start adding data in market of interest")

        # List of market_id and market_source tuples
        market_of_interest = [(market_id, MarketSourceTypes.BETFAIR)]

        if market_of_interest:
            # Construct bulk update query
            market_of_interest_query = sql.SQL(
                """
                WITH updated_values (market_id, market_source) AS (
                    VALUES {values}
                )
                UPDATE markets_of_interest
                SET
                    market_closure = NOW()
                FROM updated_values
                WHERE markets_of_interest.market_id = updated_values.market_id::TEXT
                AND markets_of_interest.market_source = updated_values.market_source::marketsourcetypes;
                """
            ).format(
                values=sql.SQL(", ").join(
                    sql.SQL("({}::TEXT, {}::marketsourcetypes)").format(
                        sql.Literal(m_id), sql.Literal(m_source)
                    )
                    for m_id, m_source in market_of_interest
                )
            )

            # Execute bulk update query
            await conn.execute(market_of_interest_query)

        sums_query = sql.SQL(
            """
                SELECT
                    a.user_id,
                    a.own_balance,
                    COALESCE(SUM(obm.amount), 0) AS total_amount,
                    COALESCE(SUM(rbm.reserved_amount), 0) AS total_reserved_amount
                FROM
                    accounts a
                LEFT JOIN
                    ongoing_bets_markets_balances obm
                    ON obm.bettor_id = a.user_id
                    AND obm.deleted_at IS NULL
                    AND obm.market_id != %s
                LEFT JOIN
                    reserved_bets_balance rbm
                    ON rbm.bettor_id = a.user_id
                    AND rbm.market_id != %s
                    AND rbm.expiration_date >= NOW()
                WHERE
                    a.user_id = ANY(%s::uuid[])
                GROUP BY
                    a.user_id
                """
        )

        user_ids = [data["user_id"] for data in settlement_data]
        sums_result = await conn.execute(sums_query, (market_id_, market_id_, user_ids))
        sums_result = await sums_result.fetchall()

        # Process the sums_result and set the values in Redis
        async with redis.pipeline() as pipeline:
            logging.info("Updating redis for bettors")
            for row in sums_result:
                user_id = row["user_id"]
                own_balance = row["own_balance"]
                total_amount = row["total_amount"]
                total_reserved_amount = row["total_reserved_amount"]
                balance_value = own_balance - total_amount - total_reserved_amount
                logging.info(
                    f"For user_id {str(user_id)}, own balance is {own_balance}, total amount is {total_amount}, total reserved amount is {total_reserved_amount}"
                )
                # Set the calculated balance in Redis
                pipeline.set(
                    name=f"Balance-{user_id}", value=str(round(balance_value, 2))
                )
            await pipeline.execute()
            logging.info("Completed updating redis for bettors")

        logging.info("Bettor commission updated")
    except Exception as e:
        logging.error(
            f"Error occurred while calculating bettor commission: {e}", exc_info=True
        )
        raise


async def remove_manager_and_bettor_entries(
    settlement_data: list[dict[str, Any]], conn: AsyncConnection
):
    logging.info("Starting to remove manager and bettor entries")
    bettor_account_ids: set[UUID] = set()
    for entry in settlement_data:
        bettor_account_ids.add(UUID(entry["user_id"]))

    try:
        bettor_account_ids_list = list(bettor_account_ids)  # Convert set to list
        ongoing_bets_count = await conn.execute(
            sql.SQL(
                "SELECT count(1) FROM ongoing_bets_markets_balances "
                "WHERE market_id = %s AND bettor_id = ANY(%s::uuid[])"
            ),
            (str(settlement_data[0]["market_id"]), bettor_account_ids_list),
        )
        ongoing_bets_count = await ongoing_bets_count.fetchall()
        logging.info(
            f"Ongoing bets count for market {settlement_data[0]['market_id']}: {ongoing_bets_count} and bettor_account_ids: {bettor_account_ids}"
        )
        ongoing_manager_bets_count = await conn.execute(
            sql.SQL(
                "SELECT * FROM manager_downline_ongoing_bets WHERE market_id = %s AND bettor_id = ANY(%s::uuid[])"
            ),
            (str(settlement_data[0]["market_id"]), list(bettor_account_ids)),
        )
        ongoing_manager_bets_count = await ongoing_manager_bets_count.fetchall()
        logging.info(
            f"Ongoing manager bets count for market {settlement_data[0]['market_id']}: {ongoing_manager_bets_count} and bettor_account_ids: {bettor_account_ids}"
        )
    except Exception as e:
        if not conn.closed:
            await conn.close()
        logging.error(
            f"Error occurred while fetching ongoing bets count: {e}", exc_info=True
        )
    try:
        logging.info("start remove manager and bettor entries from the database")
        bettor_account_ids = set()
        for entry in settlement_data:
            bettor_account_ids.add(entry["user_id"])

        bettor_account_ids = [str(bet_user_id) for bet_user_id in bettor_account_ids]
        upline_accounts_response = await UserServiceClient().get_upline_accounts(
            bettor_ids=bettor_account_ids
        )
        logging.info(f"Upline accounts response: {upline_accounts_response}")
        upline_accounts_list = upline_accounts_response.get("data", {})
        upline_account_ids = set()

        for account in upline_accounts_list:
            for upline_account in account["upline_accounts"]:
                upline_account_ids.add(UUID(upline_account["id"]))

        market_id = str(settlement_data[0]["market_id"])
        if upline_account_ids:
            logging.info(
                f"Removing {len(upline_account_ids)} upline accounts ongoing bets => market_id {market_id}"
            )
            deleted_records = await conn.execute(
                sql.SQL(
                    """
                        DELETE FROM manager_downline_ongoing_bets
                        WHERE market_id = %s AND manager_id = ANY(%s::uuid[])
                    """
                ),
                (market_id, list(upline_account_ids)),
            )
            logging.info(
                f"Deleted {deleted_records.rowcount} records from manager_downline_ongoing_bets => market_id {market_id}"
            )

        if bettor_account_ids:
            logging.info(
                f"Removing {bettor_account_ids} bettor accounts ongoing bets => market_id {market_id}"
            )
            deleted_records = await conn.execute(
                sql.SQL(
                    """
                        UPDATE ongoing_bets_markets_balances
                        SET deleted_at = NOW()
                        WHERE market_id = %s AND bettor_id = ANY(%s::uuid[])
                    """
                ),
                (market_id, list(bettor_account_ids)),
            )
            logging.info(
                f"Update {deleted_records.rowcount} records from ongoing_bets_markets_balances => market_id {market_id}"
            )

            result = await conn.execute(
                sql.SQL(
                    """
                        SELECT * FROM ongoing_bets_markets_balances
                        WHERE market_id = %s AND bettor_id = ANY(%s::uuid[])
                    """
                ),
                (market_id, list(bettor_account_ids)),
            )
            records = await result.fetchall()
            logging.info(
                f"Found the following records after performing the delete operation {records} for market {market_id} with bettors {list(bettor_account_ids)}."
            )

        await conn.execute(
            sql.SQL(
                """
                    DELETE FROM reserved_bets_balance WHERE market_id = %s
                    """
            ),
            (market_id,),
        )

        logging.info("Completed removing entries")

    except Exception as e:
        logging.error(
            f"Error occurred while removing manager and bettor entries from the database: {e}",
            exc_info=True,
        )
        raise


async def check_duplicacy(
    settlement_data: list, resettlement: bool, conn: AsyncConnection
):
    logging.info(" Started Checking Duplicacy")

    user_id_ = settlement_data[0]["user_id"]
    bet_id_ = settlement_data[0]["bet_ids"][0]
    market_id_ = str(settlement_data[0]["market_id"])
    if resettlement:
        logging.info(
            "Skipping account settlement duplicate check for resettlement request."
        )
        return False

    # Check if the bets have already been settled
    account_bets_query = sql.SQL(
        """
            SELECT user_id, bet_id, market_id, is_bet_settled
            FROM account_bets
            WHERE user_id = %s
            AND market_id = %s
            AND bet_id = %s
            AND is_bet_settled = %s;
        """
    )
    account_bets = await conn.execute(
        account_bets_query, (user_id_, market_id_, bet_id_, True)
    )
    account_bets = await account_bets.fetchone()

    if account_bets:
        logging.info(
            "Settlement of upline accounts for current batch is already calculated"
        )
        return True

    logging.info("Completed Checking Duplicacy")


def account_settlement_handler(event, context):
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()

    logging.info("Connected to RDS")

    async def process_record(record):
        logging.info(f"Getting Records from events: {record}")
        body = orjson.loads(gzip.decompress(base64.b64decode(record["body"])))
        settlement_data = body.get("data", [])
        logging.info(f"settlement data: {body}")
        resettlement = body.get("resettlement")

        logging.info("Processing SQS message record.")
        conn = await get_db_connection(database=os.environ["DATABASE_NAME"])
        betting_conn = await get_betting_db_connection(
            database=os.environ["BETTING_SERVICE_DATABASE_NAME"]
        )
        market_id = str(settlement_data[0]["market_id"])
        start_time = ""
        if betting_conn:
            query = sql.SQL(
                """
                    SELECT start_time
                    FROM markets
                    WHERE id = %s;
                """
            )
            market_time_query = await betting_conn.execute(query, market_id)
            market_time_result = await market_time_query.fetchone()
            start_time = market_time_result["start_time"] if market_time_result else ""

        kafka_message_payload = {
            "market_id": str(settlement_data[0]["market_id"]),
            "event_id": settlement_data[0].get("event_id"),
            "market_name": settlement_data[0].get("market_name"),
            "market_type": settlement_data[0].get("market_type"),
            "start_time": start_time,
            "transactions": {},
        }

        async with conn.transaction():
            try:
                is_duplicate_batch = await check_duplicacy(
                    settlement_data=settlement_data,
                    resettlement=resettlement,
                    conn=conn,
                )
                if is_duplicate_batch:
                    logging.info(
                        f"Duplicate batch detected, skipping the settlement, {settlement_data}"
                    )
                    return
                bet_id_to_selection_id, bet_id_to_bet_details, sports_id = (
                    await get_bets(settlement_data, betting_conn)
                )
                await upline_account_settlement(
                    settlement_data=settlement_data, conn=conn
                )
                await child_account_settlement(
                    settlement_data=settlement_data, conn=conn
                )
                await account_settling_finalizer_for_bettor(
                    settlement_data=settlement_data,
                    conn=conn,
                    bet_id_to_selection_id=bet_id_to_selection_id,
                    bet_id_to_bet_details=bet_id_to_bet_details,
                    sports_id=sports_id,
                    kafka_message_payload=kafka_message_payload,
                )
                await account_settling_finalizer_for_manager(
                    settlement_data=settlement_data,
                    conn=conn,
                    bet_id_to_selection_id=bet_id_to_selection_id,
                    bet_id_to_bet_details=bet_id_to_bet_details,
                    sports_id=sports_id,
                )
                await bettor_commission(
                    settlement_data=settlement_data,
                    resettlement=resettlement,
                    conn=conn,
                    kafka_message_payload=kafka_message_payload,
                )
                await remove_manager_and_bettor_entries(
                    settlement_data=settlement_data, conn=conn
                )
                # Produce Kafka messages for each transaction
                await produce_settlement_kafka_message_batch(kafka_message_payload)
            except Exception as e:
                logging.error(
                    f"Error occurred while processing SQS message record: {e}",
                    exc_info=True,
                )
                raise

    try:
        logging.info(f"Getting events: {event}")
        tasks = []
        for record in event.get("Records", []):
            tasks.append(process_record(record))
        loop.run_until_complete(asyncio.gather(*tasks))
        logging.info("Account Settlement Lambda Completed Successfully")
    except Exception as e:
        logging.error(
            f"Error occurred while updating account settlement: {e}", exc_info=True
        )
        raise


# --- Kafka Producer Function ---
async def produce_settlement_kafka_message_batch(payload):
    """
    Produce a single Kafka message containing all users' settlement info, with retry logic.
    """
    PRODUCER_BOOTSTRAP_SERVER = os.environ.get("PRODUCER_BOOTSTRAP_SERVER")
    SETTLEMENT_KAFKA_TOPIC = os.environ.get("SETTLEMENT_KAFKA_TOPIC")
    CONFLUENT_API_KEY = os.environ.get("CONFLUENT_API_KEY")
    CONFLUENT_API_SECRET = os.environ.get("CONFLUENT_API_SECRET")
    MAX_RETRIES = int(os.environ.get("KAFKA_PRODUCER_MAX_RETRIES", 3))
    KAFKA_PRODUCER_INITIAL_BACKOFF = float(
        os.environ.get("KAFKA_PRODUCER_INITIAL_BACKOFF", 1)
    )
    KAFKA_PRODUCER_MAX_BACKOFF = float(os.environ.get("KAFKA_PRODUCER_MAX_BACKOFF", 10))
    KAFKA_PRODUCER_ACKS = os.environ.get("KAFKA_PRODUCER_ACKS")
    KAFKA_PRODUCER_MAX_IN_FLIGHT = os.environ.get("KAFKA_PRODUCER_MAX_IN_FLIGHT")
    KAFKA_PRODUCER_CLIENT_ID = os.environ.get("KAFKA_PRODUCER_CLIENT_ID")

    producer = Producer(
        {
            "bootstrap.servers": PRODUCER_BOOTSTRAP_SERVER,
            "security.protocol": "SASL_SSL",
            "sasl.mechanisms": "PLAIN",
            "sasl.username": CONFLUENT_API_KEY,
            "sasl.password": CONFLUENT_API_SECRET,
            "retries": MAX_RETRIES,
            "retry.backoff.ms": int(KAFKA_PRODUCER_INITIAL_BACKOFF * 1000),
            "retry.backoff.max.ms": int(KAFKA_PRODUCER_MAX_BACKOFF * 1000),
            "acks": KAFKA_PRODUCER_ACKS,
            "max.in.flight.requests.per.connection": KAFKA_PRODUCER_MAX_IN_FLIGHT,
            "client.id": KAFKA_PRODUCER_CLIENT_ID,
        }
    )

    attempt = 0
    backoff = KAFKA_PRODUCER_INITIAL_BACKOFF
    while attempt < MAX_RETRIES:
        try:
            producer.produce(SETTLEMENT_KAFKA_TOPIC, value=orjson.dumps(payload))
            producer.flush()
            return  # Success
        except Exception as e:
            attempt += 1
            logging.error(f"Kafka message send failed on attempt {attempt}: {e}")
            if attempt >= MAX_RETRIES:
                logging.error(
                    f"All {MAX_RETRIES} attempts to send Kafka message failed."
                )
                raise
            time.sleep(backoff)
            backoff = min(backoff * 2, KAFKA_PRODUCER_MAX_BACKOFF)
