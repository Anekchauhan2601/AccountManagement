import logging
import os
import random
import string

from psycopg import AsyncConnection
from psycopg.rows import dict_row

logging.basicConfig(level=logging.INFO)


async def get_db_connection(database: str) -> AsyncConnection:
    try:
        logging.info("Connecting to database")
        conn = await AsyncConnection.connect(
            user=os.environ["DATABASE_USER"],
            password=os.environ["DATABASE_PASSWORD"],
            dbname=database,
            host=os.environ["DATABASE_HOST"],
            port=os.environ["DATABASE_PORT"],
            row_factory=dict_row,
        )
        logging.info("Connected to database")
        return conn
    except Exception as exc:
        logging.error(f"Error connecting to database: {exc}")
        raise


async def get_betting_db_connection(database: str) -> AsyncConnection:
    try:
        logging.info("Connecting to database")
        conn = await AsyncConnection.connect(
            user=os.environ["BETTING_DATABASE_USER"],
            password=os.environ["BETTING_DATABASE_PASSWORD"],
            dbname=database,
            host=os.environ["BETTING_DATABASE_HOST"],
            port=os.environ["BETTING_DATABASE_PORT"],
            row_factory=dict_row,
        )
        logging.info("Connected to betting database")
        return conn
    except Exception as exc:
        logging.error(f"Error connecting to betting database: {exc}")
        raise


def str_to_bool(s) -> bool:
    """
    Convert stringify boolean value to boolean value
    :param s: string value of boolean.
    :return: boolean value
    """
    str_map = {"True": True, "true": True, "False": False, "false": False}
    if s in str_map:
        return str_map[s]
    return s


def get_ref_id_with_role() -> str:
    """
    Generates the ref_id.
    Returns:
    int: The ref_id.
    """
    characters = string.ascii_uppercase + string.digits

    ref_id = "".join(random.choice(characters) for _ in range(9))

    return ref_id
