from datetime import date, datetime
from typing import Tuple, Union


def process_date_range(
    start_date: Union[str, date, None], end_date: Union[str, date, None]
) -> Tuple[datetime, datetime]:
    """
    Processes start_date and end_date to ensure they are datetime objects
    with specific times (00:00:00 for start_date, 23:59:59 for end_date).

    Args:
        start_date (Union[str, date, None]): The start date in string or date format.
        end_date (Union[str, date, None]): The end date in string or date format.

    Returns:
        Tuple[datetime, datetime]: Processed start_date and end_date as datetime objects.
    """
    if start_date:
        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, "%Y-%m-%d")
        elif isinstance(start_date, date):
            start_date = datetime.combine(start_date, datetime.min.time())
        start_date = start_date.replace(hour=0, minute=0, second=0)

    if end_date:
        if isinstance(end_date, str):
            end_date = datetime.strptime(end_date, "%Y-%m-%d")
        elif isinstance(end_date, date):
            end_date = datetime.combine(end_date, datetime.min.time())
        end_date = end_date.replace(hour=23, minute=59, second=59)

    return start_date, end_date
