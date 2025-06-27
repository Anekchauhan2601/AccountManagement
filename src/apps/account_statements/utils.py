import random
import string
from datetime import datetime, timedelta

from apps.accounts.types import DateFormat


def get_ref_id_with_role() -> str:
    """
    Generates the ref_id based on the child_user_role.
    Parameters:
    child_user_role (str): The role type of the child user.
    Returns:
    int: The ref_id based on the role type.
    """
    characters = string.ascii_uppercase + string.digits

    random_string = "".join(random.choice(characters) for _ in range(9))
    ref_id = random_string
    return ref_id


def round_to_two_decimal(value):
    """
    Rounds the given value to two decimal places.
    Args:
        value (float or int): The value to be rounded.
    Returns:
        float: The value rounded to two decimal places.
    """
    return f"{value:.2f}"


def convert_utc_to_ist(utc_time_str: str) -> str:
    """
    Convert UTC time string to IST time string.

    :param utc_time_str: UTC time string to convert.
    :return: IST time string in 'dd-Mon-yyyy HH:MM:SS' format.
    """
    utc_time = datetime.strptime(utc_time_str, DateFormat.IST_DATE_FORMAT)

    ist_time = utc_time + timedelta(hours=5, minutes=30)

    return ist_time.strftime(DateFormat.DATE)


# Define the chunk size to avoid exceeding the parameter limit
chunk_size = 15000


def chunks(iterable, size):
    """Yield successive n-sized chunks from iterable."""
    for i in range(0, len(iterable), size):
        yield iterable[i : i + size]
