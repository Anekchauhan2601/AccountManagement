from datetime import datetime
from io import BytesIO

import pandas as pd
from fastapi import Header
from fastapi.responses import StreamingResponse
from openpyxl.reader.excel import load_workbook
from openpyxl.styles import Alignment
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

from apps.account_data_exporter.services.prepare_export_data import (
    get_child_accounts,
    get_related_accounts,
)
from apps.accounts.exceptions import NoRecordsFound
from apps.accounts.schemas.response import (
    AccountAllDownlineUserResponse,
    MarketTotalPnLResponse,
    SettledGameResponse,
)
from apps.accounts.types import (
    DateFormat,
    FileMediaType,
    FileType,
    SortByType,
    SortType,
    UserSearchKey,
)
from apps.constants import (
    CasinoSettledMarketHeaders,
    DataExportHeaders,
    PdfTableStyle,
    PdfTableStyleValue,
    SettledMarketHeaders,
    TransactionExportHeaders,
)
from core.external_service_client.userservice.response import BaseUserResponse
from core.types import RoleType


class AccountDataExporterService:
    """
    Service with methods to manage Account Data exports in Pdf or Excel file.
    """

    @staticmethod
    async def export_child_users_balance(
        user: BaseUserResponse,
        headers: Header,
        file_name: str,
        file_type: FileType,
        search: str | None,
        filter: UserSearchKey | None,
        sort_by: SortByType | None = None,
        sort_order: SortType | None = None,
        ccy: str | None = None,
        role: RoleType | None = None,
        user_rate: float | None = None,
        is_suspend: bool | None = None,
    ) -> StreamingResponse:
        """
        Export the user account details.

        Args:
            user (BaseUserResponse): The user performing the export.
            headers (Header): The headers for the exported file.
            file_name (str): The name of the exported file.
            file_type (FileType): The type of the exported file.
            search (str | None): Optional search query for filtering child users.
            filter (UserSearchKey | None): Optional filter key for sorting child users.
            sort_by (SortByType | None, optional): Optional field to sort by. Defaults to None.
            sort_order (SortType | None, optional): Optional sort order. Defaults to None.
            ccy (str, optional): Filter by currency code.
            user_rate (float, optional): Filter by user rate.
            role (RoleType, optional): Filter by user role.
        Returns:
            StreamingResponse: A streaming response containing the exported file.
        """

        accounts = await get_child_accounts(
            user=user,
            headers=headers,
            search=search,
            filter=filter,
            sort_by=sort_by,
            sort_order=sort_order,
            ccy=ccy,
            role=role,
            user_rate=user_rate,
            is_suspend=is_suspend,
        )

        if not accounts:
            raise NoRecordsFound

        match file_type:
            case FileType.EXCEL:

                headers = [
                    DataExportHeaders.USER_NAME,
                    DataExportHeaders.ROLE,
                    DataExportHeaders.BASE_POINTS,
                    DataExportHeaders.OWN_BALANCE,
                    DataExportHeaders.DOWNLINE_BALANCE,
                    DataExportHeaders.EXPOSURE,
                    DataExportHeaders.PROFIT_AND_LOSS,
                    DataExportHeaders.USER_RATE,
                    DataExportHeaders.OWN_PNL,
                    DataExportHeaders.CCY,
                ]

                data = []
                for account in accounts:
                    account_user_rate = account.get("user_rate")
                    if account_user_rate is not None:
                        account_user_rate = float(account_user_rate)
                    data.append(
                        [
                            account.get("user").get("username"),
                            account.get("user").get("role"),
                            account.get("base_points"),
                            account.get("own_balance"),
                            account.get("downline_balance"),
                            account.get("exposure"),
                            account.get("profit_and_loss"),
                            account_user_rate,
                            account.get("own_pnl"),
                            account.get("currency"),
                        ]
                    )

                data_frame = pd.DataFrame(data, columns=headers)

                numeric_columns = data_frame.select_dtypes(include=["number"]).columns

                # Format numeric columns only if the value has zero digits after the decimal point
                for col in numeric_columns:
                    data_frame[col] = data_frame[col].apply(
                        lambda x: (
                            f"{x:.1f}"
                            if pd.notna(x)
                            and isinstance(x, float)
                            and x == float(int(x))
                            else x
                        )
                    )

                excel_buffer = BytesIO()
                data_frame.to_excel(excel_buffer, index=False)

                excel_buffer.seek(0)
                workbook = load_workbook(excel_buffer)
                worksheet = workbook.active

                # Set alignment for all cells to left
                for row in worksheet.iter_rows():
                    for cell in row:
                        cell.alignment = Alignment(horizontal="left")

                new_excel_buffer = BytesIO()
                workbook.save(new_excel_buffer)
                new_excel_buffer.seek(0)

                return StreamingResponse(
                    content=new_excel_buffer,
                    media_type=FileMediaType.EXCEL_MEDIA_TYPE,
                    headers={
                        "Content-Disposition": f"attachment; filename={file_name}.xlsx"
                    },
                )

            case FileType.PDF:

                pdf_buffer = BytesIO()
                doc = SimpleDocTemplate(pdf_buffer, pagesize=A4)

                headers = [
                    DataExportHeaders.NO,
                    DataExportHeaders.USER_NAME,
                    DataExportHeaders.ROLE,
                    DataExportHeaders.BASE_POINTS,
                    DataExportHeaders.OWN_BALANCE,
                    DataExportHeaders.DOWNLINE_BALANCE,
                    DataExportHeaders.EXPOSURE,
                    DataExportHeaders.PROFIT_AND_LOSS,
                    DataExportHeaders.USER_RATE,
                    DataExportHeaders.OWN_PNL,
                    DataExportHeaders.CCY,
                ]
                data = [headers]
                for index, account in enumerate(accounts, start=1):
                    account_user_rate = account.get("user_rate")
                    if account_user_rate is not None:
                        account_user_rate = float(account_user_rate)
                    data.append(
                        [
                            index,
                            account.get("user").get("username"),
                            account.get("user").get("role"),
                            account.get("base_points"),
                            account.get("own_balance"),
                            account.get("downline_balance"),
                            account.get("exposure"),
                            account.get("profit_and_loss"),
                            account_user_rate,
                            account.get("own_pnl"),
                            account.get("currency"),
                        ]
                    )

                col_widths = [PdfTableStyleValue.SR_COLUMN_WIDTH] + [
                    PdfTableStyleValue.COLUMN_WIDTH
                ] * (len(headers) - 1)
                indexed_data = [data[0]]

                paragraph_style = ParagraphStyle(
                    PdfTableStyle.NORMAL, fontSize=PdfTableStyleValue.FONT_SIZE
                )

                for index, row in enumerate(data[1:], start=1):
                    indexed_row = []
                    for cell in row:
                        if (
                            isinstance(cell, str)
                            and len(cell) > PdfTableStyleValue.CELL_LENGTH
                        ):
                            cell = Paragraph(cell, paragraph_style)
                        indexed_row.append(cell)
                    indexed_data.append(indexed_row)

                table = Table(indexed_data, colWidths=col_widths)

                style = TableStyle(
                    [
                        (PdfTableStyle.BACK_GROUND, (0, 0), (-1, 0), colors.white),
                        (PdfTableStyle.TEXTCOLOR, (0, 0), (-1, 0), colors.black),
                        (PdfTableStyle.ALIGN, (0, 0), (-1, -1), PdfTableStyle.LEFT),
                        (
                            PdfTableStyle.FONTNAME,
                            (0, 0),
                            (-1, 0),
                            PdfTableStyle.HELVETICA_BOLD,
                        ),
                        (
                            PdfTableStyle.BOTTOM_PADDING,
                            (0, 0),
                            (-1, 0),
                            PdfTableStyleValue.BOTTOM_PADDING,
                        ),
                        (PdfTableStyle.BACK_GROUND, (0, 1), (-1, -1), colors.white),
                        (PdfTableStyle.BOX, (0, 0), (-1, -1), 1, colors.black),
                        (PdfTableStyle.GRID, (0, 0), (-1, -1), 1, colors.black),
                    ]
                )

                style.add(
                    PdfTableStyle.FONT_SIZE,
                    (0, 0),
                    (-1, -1),
                    PdfTableStyleValue.FONT_SIZE,
                )

                table.setStyle(style)
                doc.build([table])

                pdf_buffer.seek(0)

                return StreamingResponse(
                    content=pdf_buffer,
                    media_type=FileMediaType.PDF_MEDIA_TYPE,
                    headers={
                        "Content-Disposition": f"attachment; filename={file_name}.pdf"
                    },
                )

    @staticmethod
    async def export_accounts(
        user: BaseUserResponse,
        headers: Header,
        file_name: str,
        file_type: FileType,
        search: str | None,
        filter: UserSearchKey | None,
        sort_by: SortByType | None = None,
        sort_order: SortType | None = None,
        role: RoleType | None = None,
        user_rate: float | None = None,
    ) -> StreamingResponse:
        """
        Export the user account details.

        Args:
            user (BaseUserResponse): The user performing the export.
            headers (Header): The headers for the exported file.
            file_name (str): The name of the exported file.
            file_type (FileType): The type of the exported file.
            search (str | None): Optional search query for filtering child users.
            filter (UserSearchKey | None): Optional filter key for sorting child users.
            sort_by (SortByType | None, optional): Optional field to sort by. Defaults to None.
            sort_order (SortType | None, optional): Optional sort order. Defaults to None.
            role (RoleType, optional): Filter by user role.
        Returns:
            StreamingResponse: A streaming response containing the exported file.
        """

        accounts = await get_related_accounts(
            user=user,
            headers=headers,
            search=search,
            filter=filter,
            sort_by=sort_by,
            sort_order=sort_order,
            role=role,
            user_rate=user_rate,
        )

        if not accounts:
            raise NoRecordsFound

        match file_type:
            case FileType.EXCEL:

                headers = [
                    DataExportHeaders.USER_NAME,
                    DataExportHeaders.ROLE,
                    DataExportHeaders.BASE_POINTS,
                    DataExportHeaders.DOWNLINE_BALANCE,
                    DataExportHeaders.PROFIT_AND_LOSS,
                    DataExportHeaders.EXPOSURE,
                    DataExportHeaders.OWN_BALANCE,
                    DataExportHeaders.USER_RATE,
                    DataExportHeaders.CCY,
                ]

                data = []
                for account in accounts:
                    account_user_rate = account.get("user_rate")
                    if account_user_rate is not None:
                        account_user_rate = float(account_user_rate)
                    data.append(
                        [
                            account.get("user").get("username"),
                            account.get("user").get("role"),
                            account.get("base_points"),
                            account.get("downline_balance"),
                            account.get("profit_and_loss"),
                            account.get("exposure"),
                            account.get("own_balance"),
                            account_user_rate,
                            account.get("currency"),
                        ]
                    )

                data_frame = pd.DataFrame(data, columns=headers)

                numeric_columns = data_frame.select_dtypes(include=["number"]).columns

                for col in numeric_columns:
                    data_frame[col] = data_frame[col].apply(
                        lambda x: (
                            f"{x:.1f}"
                            if pd.notna(x)
                            and isinstance(x, float)
                            and x == float(int(x))
                            else x
                        )
                    )

                excel_buffer = BytesIO()
                data_frame.to_excel(excel_buffer, index=False)

                excel_buffer.seek(0)
                workbook = load_workbook(excel_buffer)
                worksheet = workbook.active

                for row in worksheet.iter_rows():
                    for cell in row:
                        cell.alignment = Alignment(horizontal="left")

                new_excel_buffer = BytesIO()
                workbook.save(new_excel_buffer)
                new_excel_buffer.seek(0)

                return StreamingResponse(
                    content=new_excel_buffer,
                    media_type=FileMediaType.EXCEL_MEDIA_TYPE,
                    headers={
                        "Content-Disposition": f"attachment; filename={file_name}.xlsx"
                    },
                )

            case FileType.PDF:

                pdf_buffer = BytesIO()
                doc = SimpleDocTemplate(pdf_buffer, pagesize=A4)

                headers = [
                    DataExportHeaders.NO,
                    DataExportHeaders.USER_NAME,
                    DataExportHeaders.ROLE,
                    DataExportHeaders.BASE_POINTS,
                    DataExportHeaders.DOWNLINE_BALANCE,
                    DataExportHeaders.PROFIT_AND_LOSS,
                    DataExportHeaders.EXPOSURE,
                    DataExportHeaders.OWN_BALANCE,
                    DataExportHeaders.USER_RATE,
                    DataExportHeaders.CCY,
                ]
                data = [headers]
                for index, account in enumerate(accounts, start=1):
                    account_user_rate = account.get("user_rate")
                    if account_user_rate is not None:
                        account_user_rate = float(account_user_rate)
                    data.append(
                        [
                            index,
                            account.get("user").get("username"),
                            account.get("user").get("role"),
                            account.get("base_points"),
                            account.get("downline_balance"),
                            account.get("profit_and_loss"),
                            account.get("exposure"),
                            account.get("own_balance"),
                            account_user_rate,
                            account.get("currency"),
                        ]
                    )

                col_widths = [PdfTableStyleValue.SR_COLUMN_WIDTH] + [
                    PdfTableStyleValue.COLUMN_WIDTH
                ] * (len(headers) - 1)
                indexed_data = [data[0]]

                paragraph_style = ParagraphStyle(
                    PdfTableStyle.NORMAL, fontSize=PdfTableStyleValue.FONT_SIZE
                )

                for index, row in enumerate(data[1:], start=1):
                    indexed_row = []
                    for cell in row:
                        if (
                            isinstance(cell, str)
                            and len(cell) > PdfTableStyleValue.CELL_LENGTH
                        ):
                            cell = Paragraph(cell, paragraph_style)
                        indexed_row.append(cell)
                    indexed_data.append(indexed_row)

                table = Table(indexed_data, colWidths=col_widths)

                style = TableStyle(
                    [
                        (PdfTableStyle.BACK_GROUND, (0, 0), (-1, 0), colors.white),
                        (PdfTableStyle.TEXTCOLOR, (0, 0), (-1, 0), colors.black),
                        (PdfTableStyle.ALIGN, (0, 0), (-1, -1), PdfTableStyle.LEFT),
                        (
                            PdfTableStyle.FONTNAME,
                            (0, 0),
                            (-1, 0),
                            PdfTableStyle.HELVETICA_BOLD,
                        ),
                        (
                            PdfTableStyle.BOTTOM_PADDING,
                            (0, 0),
                            (-1, 0),
                            PdfTableStyleValue.BOTTOM_PADDING,
                        ),
                        (PdfTableStyle.BACK_GROUND, (0, 1), (-1, -1), colors.white),
                        (PdfTableStyle.BOX, (0, 0), (-1, -1), 1, colors.black),
                        (PdfTableStyle.GRID, (0, 0), (-1, -1), 1, colors.black),
                    ]
                )

                style.add(
                    PdfTableStyle.FONT_SIZE,
                    (0, 0),
                    (-1, -1),
                    PdfTableStyleValue.FONT_SIZE,
                )

                table.setStyle(style)
                doc.build([table])

                pdf_buffer.seek(0)

                return StreamingResponse(
                    content=pdf_buffer,
                    media_type=FileMediaType.PDF_MEDIA_TYPE,
                    headers={
                        "Content-Disposition": f"attachment; filename={file_name}.pdf"
                    },
                )

    @staticmethod
    async def export_all_recursive_accounts(
        file_name: str,
        file_type: FileType,
        accounts: list[AccountAllDownlineUserResponse],
    ) -> StreamingResponse:
        """
        Export the user account details.


        Returns:
            StreamingResponse: A streaming response containing the exported file.
        """

        if not accounts:
            raise NoRecordsFound

        match file_type:
            case FileType.EXCEL:

                headers = [
                    DataExportHeaders.USER_NAME,
                    DataExportHeaders.ROLE,
                    DataExportHeaders.PARENT_USER_NAME,
                    DataExportHeaders.BASE_POINTS,
                    DataExportHeaders.DOWNLINE_BALANCE,
                    DataExportHeaders.PROFIT_AND_LOSS,
                    DataExportHeaders.EXPOSURE,
                    DataExportHeaders.OWN_BALANCE,
                    DataExportHeaders.USER_RATE,
                    DataExportHeaders.CCY,
                ]

                data = []
                for account in accounts:
                    data.append(
                        [
                            account.user.username,
                            account.user.role,
                            account.user.parent_username,
                            account.base_points,
                            account.downline_balance,
                            account.profit_and_loss,
                            account.exposure,
                            account.own_balance,
                            (float(account.user_rate) if account.user_rate else None),
                            account.currency,
                        ]
                    )

                data_frame = pd.DataFrame(data, columns=headers)

                numeric_columns = data_frame.select_dtypes(include=["number"]).columns

                for col in numeric_columns:
                    data_frame[col] = data_frame[col].apply(
                        lambda x: (
                            f"{x:.1f}"
                            if pd.notna(x)
                            and isinstance(x, float)
                            and x == float(int(x))
                            else x
                        )
                    )

                excel_buffer = BytesIO()
                data_frame.to_excel(excel_buffer, index=False)

                excel_buffer.seek(0)
                workbook = load_workbook(excel_buffer)
                worksheet = workbook.active

                for row in worksheet.iter_rows():
                    for cell in row:
                        cell.alignment = Alignment(horizontal="left")

                new_excel_buffer = BytesIO()
                workbook.save(new_excel_buffer)
                new_excel_buffer.seek(0)

                return StreamingResponse(
                    content=new_excel_buffer,
                    media_type=FileMediaType.EXCEL_MEDIA_TYPE,
                    headers={
                        "Content-Disposition": f"attachment; filename={file_name}.xlsx"
                    },
                )

            case FileType.PDF:

                pdf_buffer = BytesIO()
                doc = SimpleDocTemplate(pdf_buffer, pagesize=A4)

                headers = [
                    DataExportHeaders.NO,
                    DataExportHeaders.USER_NAME,
                    DataExportHeaders.ROLE,
                    DataExportHeaders.PARENT_USER_NAME,
                    DataExportHeaders.BASE_POINTS,
                    DataExportHeaders.DOWNLINE_BALANCE,
                    DataExportHeaders.PROFIT_AND_LOSS,
                    DataExportHeaders.EXPOSURE,
                    DataExportHeaders.OWN_BALANCE,
                    DataExportHeaders.USER_RATE,
                    DataExportHeaders.CCY,
                ]
                data = [headers]
                for index, account in enumerate(accounts, start=1):
                    data.append(
                        [
                            index,
                            account.user.username,
                            account.user.role,
                            account.user.parent_username,
                            account.base_points,
                            account.downline_balance,
                            account.profit_and_loss,
                            account.exposure,
                            account.own_balance,
                            (float(account.user_rate) if account.user_rate else None),
                            account.currency,
                        ]
                    )

                col_widths = [PdfTableStyleValue.SR_COLUMN_WIDTH] + [
                    PdfTableStyleValue.COLUMN_WIDTH
                ] * (len(headers) - 1)
                indexed_data = [data[0]]

                paragraph_style = ParagraphStyle(
                    PdfTableStyle.NORMAL, fontSize=PdfTableStyleValue.FONT_SIZE
                )

                for index, row in enumerate(data[1:], start=1):
                    indexed_row = []
                    for cell in row:
                        if (
                            isinstance(cell, str)
                            and len(cell) > PdfTableStyleValue.CELL_LENGTH
                        ):
                            cell = Paragraph(cell, paragraph_style)
                        indexed_row.append(cell)
                    indexed_data.append(indexed_row)

                table = Table(indexed_data, colWidths=col_widths)

                style = TableStyle(
                    [
                        (PdfTableStyle.BACK_GROUND, (0, 0), (-1, 0), colors.white),
                        (PdfTableStyle.TEXTCOLOR, (0, 0), (-1, 0), colors.black),
                        (PdfTableStyle.ALIGN, (0, 0), (-1, -1), PdfTableStyle.LEFT),
                        (
                            PdfTableStyle.FONTNAME,
                            (0, 0),
                            (-1, 0),
                            PdfTableStyle.HELVETICA_BOLD,
                        ),
                        (
                            PdfTableStyle.BOTTOM_PADDING,
                            (0, 0),
                            (-1, 0),
                            PdfTableStyleValue.BOTTOM_PADDING,
                        ),
                        (PdfTableStyle.BACK_GROUND, (0, 1), (-1, -1), colors.white),
                        (PdfTableStyle.BOX, (0, 0), (-1, -1), 1, colors.black),
                        (PdfTableStyle.GRID, (0, 0), (-1, -1), 1, colors.black),
                    ]
                )

                style.add(
                    PdfTableStyle.FONT_SIZE,
                    (0, 0),
                    (-1, -1),
                    PdfTableStyleValue.FONT_SIZE,
                )

                table.setStyle(style)
                doc.build([table])

                pdf_buffer.seek(0)

                return StreamingResponse(
                    content=pdf_buffer,
                    media_type=FileMediaType.PDF_MEDIA_TYPE,
                    headers={
                        "Content-Disposition": f"attachment; filename={file_name}.pdf"
                    },
                )

    @staticmethod
    async def export_all_settled_markets(
        file_name: str,
        file_type: FileType,
        settled_market: list[MarketTotalPnLResponse],
        isb2c: bool = False,
    ) -> StreamingResponse:
        """
        Exports settled market data into the specified file format.
        Returns:
            StreamingResponse: A streaming response containing the file content.
        Raises:
            NoRecordsFound: If there are no records to export.
        """
        if not settled_market:
            raise NoRecordsFound

        if file_type == FileType.EXCEL:
            return await AccountDataExporterService._settled_export_to_excel(
                file_name, settled_market, isb2c
            )
        elif file_type == FileType.PDF:
            return await AccountDataExporterService._settled_export_to_pdf(
                file_name, settled_market, isb2c
            )

    @staticmethod
    async def _settled_export_to_excel(
        file_name: str,
        settled_market: list[MarketTotalPnLResponse],
        isb2c: bool = False,
    ) -> StreamingResponse:
        """
        Exports data to an Excel file.
        Returns:
            StreamingResponse: A streaming response with the Excel file content.
        """
        # Base headers
        headers = [
            SettledMarketHeaders.MARKET_NAME,
            SettledMarketHeaders.RESULT,
            SettledMarketHeaders.START_DATE,
            SettledMarketHeaders.SETTLED_DATE,
        ]

        # Add MARKET_PNL, COMMISSION, and FINAL_PNL dynamically
        if isb2c:
            headers += [
                SettledMarketHeaders.MARKET_PNL,
                SettledMarketHeaders.COMMISSION,
            ]
        headers.append(SettledMarketHeaders.FINAL_PNL)

        data = []
        total_final_pnl = 0  # Initialize total final PNL
        for market in settled_market:
            market_date = market.get("start_date", "")
            settled_date = market.get("settled_date", "")
            start_date = (
                datetime.strptime(
                    market_date.split(".")[0], DateFormat.EXPORT_DATE_FORMAT
                )
                if market_date
                else None
            )
            settled_date = (
                datetime.strptime(
                    settled_date.split(".")[0], DateFormat.EXPORT_DATE_FORMAT
                )
                if settled_date
                else None
            )

            # Base row data
            row = [
                market.get("market_name", ""),
                market.get("result", ""),
                (start_date.strftime(DateFormat.DISPLAY_FORMAT) if start_date else "-"),
                (
                    settled_date.strftime(DateFormat.DISPLAY_FORMAT)
                    if settled_date
                    else "-"
                ),
            ]

            # Add MARKET_PNL, COMMISSION, and FINAL_PNL dynamically
            if isb2c:
                row += [
                    market.get("user_market_pnl", 0.0),
                    market.get("commission", 0.0),
                ]
            final_pnl = market.get("final_pnl", 0.0)
            row.append(final_pnl)
            total_final_pnl += final_pnl

            data.append(row)
        # Add total row at the end
        total_row = ["Total"] + [""] * (len(headers) - 2) + [total_final_pnl]
        data.append(total_row)

        df = pd.DataFrame(data, columns=headers)
        excel_buffer = BytesIO()
        df.to_excel(excel_buffer, index=False)
        excel_buffer.seek(0)

        workbook = load_workbook(excel_buffer)
        worksheet = workbook.active

        for row in worksheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(horizontal="left")

        final_excel_buffer = BytesIO()
        workbook.save(final_excel_buffer)
        final_excel_buffer.seek(0)

        return StreamingResponse(
            content=final_excel_buffer,
            media_type=FileMediaType.EXCEL_MEDIA_TYPE,
            headers={"Content-Disposition": f"attachment; filename={file_name}.xlsx"},
        )

    @staticmethod
    async def _settled_export_to_pdf(
        file_name: str,
        settled_market: list[MarketTotalPnLResponse],
        isb2c: bool = False,
    ) -> StreamingResponse:
        """
        Exports data to a PDF file.

        Args:
            file_name (str): The desired name of the PDF file.
            settled_market (List[dict]): List of settled market data.
            isb2c (bool): If True, includes additional columns like MARKET_PNL and COMMISSION.

        Returns:
            StreamingResponse: A streaming response with the PDF file content.
        """
        pdf_buffer = BytesIO()
        doc = SimpleDocTemplate(pdf_buffer, pagesize=A4)

        # Base headers
        headers = [
            DataExportHeaders.NO,
            SettledMarketHeaders.MARKET_NAME,
            SettledMarketHeaders.RESULT,
            SettledMarketHeaders.START_DATE,
            SettledMarketHeaders.SETTLED_DATE,
        ]

        # Add MARKET_PNL, COMMISSION, and FINAL_PNL dynamically
        if isb2c:
            headers += [
                SettledMarketHeaders.MARKET_PNL,
                SettledMarketHeaders.COMMISSION,
            ]
        headers.append(SettledMarketHeaders.FINAL_PNL)
        data = [headers]
        total_final_pnl = 0  # Initialize total final PNL
        for index, market in enumerate(settled_market, start=1):
            market_date = market.get("start_date", "")
            settled_date = market.get("settled_date", "")
            start_date = (
                datetime.strptime(
                    market_date.split(".")[0], DateFormat.EXPORT_DATE_FORMAT
                )
                if market_date
                else None
            )
            settled_date = (
                datetime.strptime(
                    settled_date.split(".")[0], DateFormat.EXPORT_DATE_FORMAT
                )
                if settled_date
                else None
            )
            final_pnl = market.get("final_pnl", 0.0)
            total_final_pnl += final_pnl  # Accumulate total final PNL

            # Base row data
            row = [
                index,
                market.get("market_name", ""),
                market.get("result", ""),
                (start_date.strftime(DateFormat.DISPLAY_FORMAT) if start_date else "-"),
                (
                    settled_date.strftime(DateFormat.DISPLAY_FORMAT)
                    if settled_date
                    else "-"
                ),
            ]

            # Add MARKET_PNL, COMMISSION, and FINAL_PNL dynamically
            if isb2c:
                row += [
                    market.get("user_market_pnl", 0.0),
                    market.get("commission", 0.0),
                ]
            row.append(final_pnl)

            data.append(row)

        # Add total row at the end
        total_row = ["Total"] + [""] * (len(headers) - 2) + [total_final_pnl]
        data.append(total_row)

        col_widths = [PdfTableStyleValue.SR_COLUMN_WIDTH] + [
            PdfTableStyleValue.COLUMN_WIDTH
        ] * (len(headers) - 1)
        indexed_data = [data[0]]

        paragraph_style = ParagraphStyle(
            PdfTableStyle.NORMAL, fontSize=PdfTableStyleValue.FONT_SIZE
        )

        for index, row in enumerate(data[1:], start=1):
            indexed_row = []
            for cell in row:
                if isinstance(cell, str) and len(cell) > PdfTableStyleValue.CELL_LENGTH:
                    cell = Paragraph(cell, paragraph_style)
                indexed_row.append(cell)
            indexed_data.append(indexed_row)

        table = Table(indexed_data, colWidths=col_widths)

        style = TableStyle(
            [
                (PdfTableStyle.BACK_GROUND, (0, 0), (-1, 0), colors.white),
                (PdfTableStyle.TEXTCOLOR, (0, 0), (-1, 0), colors.black),
                (PdfTableStyle.ALIGN, (0, 0), (-1, -1), PdfTableStyle.LEFT),
                (PdfTableStyle.FONTNAME, (0, 0), (-1, 0), PdfTableStyle.HELVETICA_BOLD),
                (
                    PdfTableStyle.BOTTOM_PADDING,
                    (0, 0),
                    (-1, 0),
                    PdfTableStyleValue.BOTTOM_PADDING,
                ),
                (PdfTableStyle.BACK_GROUND, (0, 1), (-1, -1), colors.white),
                (PdfTableStyle.BOX, (0, 0), (-1, -1), 1, colors.black),
                (PdfTableStyle.GRID, (0, 0), (-1, -1), 1, colors.black),
            ]
        )

        style.add(
            PdfTableStyle.FONT_SIZE, (0, 0), (-1, -1), PdfTableStyleValue.FONT_SIZE
        )

        table.setStyle(style)
        doc.build([table])

        pdf_buffer.seek(0)

        return StreamingResponse(
            content=pdf_buffer,
            media_type=FileMediaType.PDF_MEDIA_TYPE,
            headers={"Content-Disposition": f"attachment; filename={file_name}.pdf"},
        )

    @staticmethod
    async def export_all_casino_settled_markets(
        file_name: str, file_type: FileType, settled_market: list[SettledGameResponse]
    ) -> StreamingResponse:
        """
        Exports settled market data into the specified file format.
        Returns:
            StreamingResponse: A streaming response containing the file content.
        Raises:
            NoRecordsFound: If there are no records to export.
        """
        if not settled_market:
            raise NoRecordsFound

        if file_type == FileType.EXCEL:
            return await AccountDataExporterService._settled_casino_export_to_excel(
                file_name, settled_market
            )
        elif file_type == FileType.PDF:
            return await AccountDataExporterService._settled_casino_export_to_pdf(
                file_name, settled_market
            )

    @staticmethod
    async def _settled_casino_export_to_excel(
        file_name: str, settled_market: list[SettledGameResponse]
    ) -> StreamingResponse:
        """
        Exports data to an Excel file.
        Returns:
            StreamingResponse: A streaming response with the Excel file content.
        """
        headers = [
            CasinoSettledMarketHeaders.BETTOR_NAME,
            CasinoSettledMarketHeaders.PROVIDER,
            CasinoSettledMarketHeaders.CATEGORY,
            CasinoSettledMarketHeaders.GAME_ID,
            CasinoSettledMarketHeaders.GAME_NAME,
            CasinoSettledMarketHeaders.TOTAL_STAKE,
            CasinoSettledMarketHeaders.SETTLED_DATE,
            CasinoSettledMarketHeaders.CLIENT_PNL,
            CasinoSettledMarketHeaders.OWN_PNL,
        ]

        data = []
        for market in settled_market:
            data.append(
                [
                    market.user_name,
                    market.sub_provider_name,
                    market.category,
                    market.game_id,
                    market.game_name,
                    market.stake,
                    (
                        market.updated_at.strftime(DateFormat.DISPLAY_FORMAT)
                        if market.updated_at
                        else "-"
                    ),
                    market.client_pnl,
                    market.own_pnl,
                ]
            )

        df = pd.DataFrame(data, columns=headers)
        excel_buffer = BytesIO()
        df.to_excel(excel_buffer, index=False)
        excel_buffer.seek(0)

        workbook = load_workbook(excel_buffer)
        worksheet = workbook.active

        for row in worksheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(horizontal="left")

        final_excel_buffer = BytesIO()
        workbook.save(final_excel_buffer)
        final_excel_buffer.seek(0)

        return StreamingResponse(
            content=final_excel_buffer,
            media_type=FileMediaType.EXCEL_MEDIA_TYPE,
            headers={"Content-Disposition": f"attachment; filename={file_name}.xlsx"},
        )

    @staticmethod
    async def _settled_casino_export_to_pdf(
        file_name: str, settled_market: list[SettledGameResponse]
    ) -> StreamingResponse:

        pdf_buffer = BytesIO()
        doc = SimpleDocTemplate(pdf_buffer, pagesize=A4)

        headers = [
            DataExportHeaders.NO,
            CasinoSettledMarketHeaders.BETTOR_NAME,
            CasinoSettledMarketHeaders.PROVIDER,
            CasinoSettledMarketHeaders.CATEGORY,
            CasinoSettledMarketHeaders.GAME_ID,
            CasinoSettledMarketHeaders.GAME_NAME,
            CasinoSettledMarketHeaders.TOTAL_STAKE,
            CasinoSettledMarketHeaders.SETTLED_DATE,
            CasinoSettledMarketHeaders.CLIENT_PNL,
            CasinoSettledMarketHeaders.OWN_PNL,
        ]

        data = [headers]
        for index, market in enumerate(settled_market, start=1):

            data.append(
                [
                    index,
                    market.user_name,
                    market.sub_provider_name,
                    market.category,
                    market.game_id,
                    market.game_name,
                    market.stake,
                    (
                        market.updated_at.strftime(DateFormat.DISPLAY_FORMAT)
                        if market.updated_at
                        else "-"
                    ),
                    market.client_pnl,
                    market.own_pnl,
                ]
            )

        col_widths = [PdfTableStyleValue.SR_COLUMN_WIDTH] + [
            PdfTableStyleValue.COLUMN_WIDTH
        ] * (len(headers) - 1)
        indexed_data = [data[0]]

        paragraph_style = ParagraphStyle(
            PdfTableStyle.NORMAL, fontSize=PdfTableStyleValue.FONT_SIZE
        )

        for index, row in enumerate(data[1:], start=1):
            indexed_row = []
            for cell in row:
                if isinstance(cell, str) and len(cell) > PdfTableStyleValue.CELL_LENGTH:
                    cell = Paragraph(cell, paragraph_style)
                indexed_row.append(cell)
            indexed_data.append(indexed_row)

        table = Table(indexed_data, colWidths=col_widths)

        style = TableStyle(
            [
                (PdfTableStyle.BACK_GROUND, (0, 0), (-1, 0), colors.white),
                (PdfTableStyle.TEXTCOLOR, (0, 0), (-1, 0), colors.black),
                (PdfTableStyle.ALIGN, (0, 0), (-1, -1), PdfTableStyle.LEFT),
                (PdfTableStyle.FONTNAME, (0, 0), (-1, 0), PdfTableStyle.HELVETICA_BOLD),
                (
                    PdfTableStyle.BOTTOM_PADDING,
                    (0, 0),
                    (-1, 0),
                    PdfTableStyleValue.BOTTOM_PADDING,
                ),
                (PdfTableStyle.BACK_GROUND, (0, 1), (-1, -1), colors.white),
                (PdfTableStyle.BOX, (0, 0), (-1, -1), 1, colors.black),
                (PdfTableStyle.GRID, (0, 0), (-1, -1), 1, colors.black),
            ]
        )

        style.add(
            PdfTableStyle.FONT_SIZE, (0, 0), (-1, -1), PdfTableStyleValue.FONT_SIZE
        )

        table.setStyle(style)
        doc.build([table])

        pdf_buffer.seek(0)

        return StreamingResponse(
            content=pdf_buffer,
            media_type=FileMediaType.PDF_MEDIA_TYPE,
            headers={"Content-Disposition": f"attachment; filename={file_name}.pdf"},
        )

    @staticmethod
    async def generate_own_statement_excel_file(
        statement_items: list, file_name: str
    ) -> StreamingResponse:
        """
        Generates an Excel file containing the user's transaction statements.

        :param statement_items: A list of transaction data dictionaries to be included in the Excel file.
        :param file_name: The desired name for the generated Excel file.
        :return: A `StreamingResponse` containing the generated Excel file for download.
        """

        headers = [
            TransactionExportHeaders.DATE,
            TransactionExportHeaders.CREDIT,
            TransactionExportHeaders.DEBIT,
            TransactionExportHeaders.BALANCE,
            TransactionExportHeaders.FROM_TO,
            TransactionExportHeaders.COMMENTS,
            TransactionExportHeaders.REFID,
        ]

        data = []
        for statement in statement_items:
            data.append(
                [
                    statement.get("date"),
                    statement.get("credit"),
                    statement.get("debit"),
                    statement.get("balance"),
                    statement.get("from_to"),
                    statement.get("comments"),
                    statement.get("ref_id"),
                ]
            )

        data_frame = pd.DataFrame(data, columns=headers)

        # Format numeric columns
        numeric_columns = data_frame.select_dtypes(include=["number"]).columns
        for col in numeric_columns:
            data_frame[col] = data_frame[col].apply(
                lambda x: (
                    f"{x:.1f}"
                    if pd.notna(x) and isinstance(x, float) and x == float(int(x))
                    else x
                )
            )

        # Write to Excel
        excel_buffer = BytesIO()
        data_frame.to_excel(excel_buffer, index=False)

        # Adjust cell alignment
        excel_buffer.seek(0)
        workbook = load_workbook(excel_buffer)
        worksheet = workbook.active

        for row in worksheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(horizontal="left")

        # Save Excel file
        new_excel_buffer = BytesIO()
        workbook.save(new_excel_buffer)
        new_excel_buffer.seek(0)

        return StreamingResponse(
            content=new_excel_buffer,
            media_type=FileMediaType.EXCEL_MEDIA_TYPE,
            headers={"Content-Disposition": f"attachment; filename={file_name}.xlsx"},
        )

    @staticmethod
    async def generate_own_statement_pdf_file(
        statement_items: list, file_name: str
    ) -> StreamingResponse:
        """Generate a PDF file from transaction data."""

        pdf_buffer = BytesIO()
        doc = SimpleDocTemplate(pdf_buffer, pagesize=A4)

        headers = [
            TransactionExportHeaders.NO,
            TransactionExportHeaders.DATE,
            TransactionExportHeaders.CREDIT,
            TransactionExportHeaders.DEBIT,
            TransactionExportHeaders.BALANCE,
            TransactionExportHeaders.FROM_TO,
            TransactionExportHeaders.COMMENTS,
            TransactionExportHeaders.REFID,
        ]

        data = [headers]
        for index, statement in enumerate(statement_items, start=1):

            data.append(
                [
                    index,
                    statement.get("date"),
                    statement.get("credit"),
                    statement.get("debit"),
                    statement.get("balance"),
                    statement.get("from_to"),
                    statement.get("comments"),
                    statement.get("ref_id"),
                ]
            )

        col_widths = [PdfTableStyleValue.SR_COLUMN_WIDTH] + [
            PdfTableStyleValue.COLUMN_WIDTH
        ] * (len(headers) - 1)

        paragraph_style = ParagraphStyle(
            PdfTableStyle.NORMAL, fontSize=PdfTableStyleValue.FONT_SIZE
        )
        indexed_data = [data[0]]

        for row in data[1:]:
            indexed_row = []
            for cell in row:
                if isinstance(cell, str) and len(cell) > PdfTableStyleValue.CELL_LENGTH:
                    cell = Paragraph(cell, paragraph_style)
                indexed_row.append(cell)
            indexed_data.append(indexed_row)

        table = Table(indexed_data, colWidths=col_widths)

        style = TableStyle(
            [
                (PdfTableStyle.BACK_GROUND, (0, 0), (-1, 0), colors.white),
                (PdfTableStyle.TEXTCOLOR, (0, 0), (-1, 0), colors.black),
                (PdfTableStyle.ALIGN, (0, 0), (-1, -1), PdfTableStyle.LEFT),
                (PdfTableStyle.FONTNAME, (0, 0), (-1, 0), PdfTableStyle.HELVETICA_BOLD),
                (
                    PdfTableStyle.BOTTOM_PADDING,
                    (0, 0),
                    (-1, 0),
                    PdfTableStyleValue.BOTTOM_PADDING,
                ),
                (PdfTableStyle.BACK_GROUND, (0, 1), (-1, -1), colors.white),
                (PdfTableStyle.BOX, (0, 0), (-1, -1), 1, colors.black),
                (PdfTableStyle.GRID, (0, 0), (-1, -1), 1, colors.black),
            ]
        )

        style.add(
            PdfTableStyle.FONT_SIZE, (0, 0), (-1, -1), PdfTableStyleValue.FONT_SIZE
        )

        table.setStyle(style)
        doc.build([table])

        pdf_buffer.seek(0)

        return StreamingResponse(
            content=pdf_buffer,
            media_type=FileMediaType.PDF_MEDIA_TYPE,
            headers={"Content-Disposition": f"attachment; filename={file_name}.pdf"},
        )
