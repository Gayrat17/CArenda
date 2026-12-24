import io
from decimal import Decimal

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from apps.fleet.models import Car, Contract, Payment, PaymentEntry
from apps.users.models import User

DATE_FORMAT = "DD.MM.YYYY"


def _neutralize_formulas(wb: Workbook) -> None:
    """Keep user-entered text (car name, notes, comments...) as plain text.

    openpyxl turns any string starting with "=" into a live formula, so a name like
    '=HYPERLINK("http://evil", "Ochish")' would run in the arendator's or renter's Excel.
    The reports write no formulas of their own, so every formula cell came from user data.
    """
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"


def _style_table(ws, header_fill, header_font, *, money=(), percent=(), center=(), dates=()):
    """The look of a sheet with a header row. The arguments are column numbers, from 0."""
    data_font = Font(name="Calibri", size=10)
    border_thin = Side(border_style="thin", color="CBD5E1")
    cell_border = Border(top=border_thin, left=border_thin, right=border_thin, bottom=border_thin)
    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")
    align_right = Alignment(horizontal="right", vertical="center")

    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = align_center

    for row in ws.iter_rows(min_row=2):
        for idx, cell in enumerate(row):
            cell.font = data_font
            cell.border = cell_border
            if idx in money:
                cell.alignment = align_right
                cell.number_format = "$#,##0.00"
            elif idx in percent:
                cell.alignment = align_right
                cell.number_format = "0.00%"
            elif idx in center:
                cell.alignment = align_center
                if idx in dates:
                    cell.number_format = DATE_FORMAT
            else:
                cell.alignment = align_left

    # Auto-adjust column widths
    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        col_letter = get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 4, 12)


def _received_payments(owner: User) -> list[tuple]:
    """
    (local day, contract, months, amount, comment) for every sum received, newest first. As in
    the contract window, a payment that covered several months is one row; an initial payment
    is a row of its own. Together they are the home page's "collected" figure.
    """
    entries = (
        PaymentEntry.objects.filter(payment__contract__owner=owner)
        .select_related("payment__contract__car", "payment__contract__driver")
        .order_by("-received_at", "payment__contract_id", "payment__month_number", "id")
    )
    payments: dict[tuple, list[PaymentEntry]] = {}
    for entry in entries:
        key = (entry.payment.contract_id, entry.received_at, entry.comment)
        payments.setdefault(key, []).append(entry)

    rows = [
        (
            timezone.localtime(received_at).date(),
            parts[0].payment.contract,
            ", ".join(f"{e.payment.month_number}-oy" for e in parts),
            sum(e.amount for e in parts),
            comment,
        )
        for (_, received_at, comment), parts in payments.items()
    ]
    signed = (
        Contract.objects.filter(owner=owner, initial_payment__gt=0)
        .select_related("car", "driver")
        .order_by("-start_date", "-id")
    )
    rows += [(c.start_date, c, "Boshlang'ich to'lov", c.initial_payment, "") for c in signed]
    # A stable sort: within a day the installments stay in the order of the hour
    return sorted(rows, key=lambda row: row[0], reverse=True)


def generate_tenant_excel_report(owner: User) -> bytes:
    """
    Generates a multi-sheet Excel spreadsheet in memory containing:
    1. Cars and Contracts summary (Mashinalar va Shartnomalar)
    2. Detailed monthly payment schedule (To'lovlar Jadvali)
    3. Every sum received, newest first (To'lovlar tarixi)
    """
    wb = Workbook()

    # Style constants
    header_fill = PatternFill(
        start_color="1E3A8A", end_color="1E3A8A", fill_type="solid"
    )  # Dark Blue
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")

    # ==========================================
    # Sheet 1: Mashinalar va Shartnomalar
    # ==========================================
    ws1 = wb.active
    ws1.title = "Mashinalar va Shartnomalar"

    headers1 = [
        "Mashina",
        "Davlat raqami",
        "Holati",
        "Ijarachi",
        "Telefon",
        "Mashina narxi ($)",
        "Boshlang'ich to'lov ($)",
        "Qoldiq ($)",
        "Yillik %",
        "Jami summa ($)",
        "Oylik to'lov ($)",
        "Boshlangan sana",
    ]
    ws1.append(headers1)

    # One query for all active contracts instead of one per car (N+1)
    active_by_car = {}
    for c in (
        Contract.objects.filter(owner=owner, is_active=True)
        .select_related("driver")
        .order_by("car_id", "id")
    ):
        active_by_car.setdefault(c.car_id, c)

    cars_qs = owner.cars.all().order_by("-created_at")
    for car in cars_qs:
        active_contract = active_by_car.get(car.id)
        status_map = {
            Car.Status.AVAILABLE: "Bo'sh",
            Car.Status.RENTED: "Ijarada",
            Car.Status.MAINTENANCE: "Ta'mirda",
        }

        row = [
            car.name,
            car.plate_number,
            status_map.get(car.status, car.status),
            active_contract.driver.full_name if active_contract else "—",
            active_contract.driver.phone if active_contract else "—",
            float(active_contract.car_price) if active_contract else float(car.default_price),
            float(active_contract.initial_payment) if active_contract else 0.00,
            float(active_contract.principal_amount) if active_contract else 0.00,
            float(active_contract.annual_percent / 100) if active_contract else 0.00,
            float(active_contract.total_amount) if active_contract else 0.00,
            float(active_contract.monthly_amount) if active_contract else 0.00,
            active_contract.start_date if active_contract else "—",
        ]
        ws1.append(row)

    _style_table(
        ws1,
        header_fill,
        header_font,
        money=(5, 6, 7, 9, 10),
        percent=(8,),
        center=(1, 2, 11),
        dates=(11,),
    )

    # ==========================================
    # Sheet 2: To'lovlar Jadvali
    # ==========================================
    ws2 = wb.create_sheet(title="To'lovlar Jadvali")

    headers2 = [
        "Mashina",
        "Davlat raqami",
        "Ijarachi",
        "Oy tartibi",
        "To'lov sanasi",
        "Kutilgan summa ($)",
        "To'langan summa ($)",
        "Qolgan qarz ($)",
        "Holati",
        "Izoh",
    ]
    ws2.append(headers2)

    payments_qs = (
        Payment.objects.filter(contract__owner=owner)
        .select_related("contract__car", "contract__driver")
        .order_by("-contract__is_active", "contract_id", "month_number")
    )

    payment_status_map = {
        Payment.Status.PAID: "To'langan",
        Payment.Status.PARTIAL: "Qisman",
        Payment.Status.OVERDUE: "Muddati o'tgan",
        Payment.Status.PENDING: "Kutilmoqda",
        Payment.Status.CANCELLED: "Bekor qilingan",
    }

    for p in payments_qs:
        row2 = [
            p.contract.car.name,
            p.contract.car.plate_number,
            p.contract.driver.full_name,
            f"{p.month_number}-oy",
            p.due_date,
            float(p.expected_amount),
            float(p.paid_amount),
            float(p.remaining_amount),
            payment_status_map.get(p.effective_status, p.effective_status),
            p.comment or "—",
        ]
        ws2.append(row2)

    _style_table(ws2, header_fill, header_font, money=(5, 6, 7), center=(1, 3, 4, 8), dates=(4,))

    # ==========================================
    # Sheet 3: To'lovlar tarixi
    # ==========================================
    ws3 = wb.create_sheet(title="To'lovlar tarixi")
    ws3.append(["Sana", "Mashina", "Davlat raqami", "Ijarachi", "Oylar", "Summa ($)", "Izoh"])

    received = _received_payments(owner)
    for day, contract, months, amount, comment in received:
        ws3.append(
            [
                day,
                contract.car.name,
                contract.car.plate_number,
                contract.driver.full_name,
                months,
                float(amount),
                comment or "—",
            ]
        )
    total = sum((row[3] for row in received), Decimal("0.00"))
    ws3.append(["JAMI", "", "", "", "", float(total), ""])

    _style_table(ws3, header_fill, header_font, money=(5,), center=(0, 2), dates=(0,))
    for cell in ws3[ws3.max_row]:
        cell.font = Font(name="Calibri", size=10, bold=True)

    output = io.BytesIO()
    _neutralize_formulas(wb)
    wb.save(output)
    output.seek(0)
    return output.getvalue()


def generate_single_contract_excel_report(contract: Contract) -> bytes:
    """
    Generates a single-contract Excel spreadsheet (.xlsx) in memory containing:
    1. Sheet 'Shartnoma va To\'lovlar':
       - Top Summary Block (Rows 1–12): Car, Driver, Dates, and Financial Breakdown.
       - Detailed Monthly Payment Schedule table (starting below Summary).
       - Totals footer row summing expected, paid, and remaining amounts.
    """
    car = contract.car
    driver = contract.driver
    payments = list(contract.payments.all().order_by("month_number"))

    wb = Workbook()
    ws = wb.active
    ws.title = "Shartnoma va To'lovlar"

    # Style constants
    primary_blue = "1E3A8A"
    header_fill = PatternFill(start_color=primary_blue, end_color=primary_blue, fill_type="solid")
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=14, bold=True, color=primary_blue)
    section_font = Font(name="Calibri", size=11, bold=True, color=primary_blue)
    label_font = Font(name="Calibri", size=10, bold=True, color="334155")
    value_font = Font(name="Calibri", size=10, color="0F172A")
    data_font = Font(name="Calibri", size=10)
    bold_data_font = Font(name="Calibri", size=10, bold=True)

    border_thin = Side(border_style="thin", color="CBD5E1")
    cell_border = Border(top=border_thin, left=border_thin, right=border_thin, bottom=border_thin)

    totals_top = Side(border_style="thin", color="94A3B8")
    totals_bottom = Side(border_style="double", color="1E293B")
    totals_border = Border(
        top=totals_top, bottom=totals_bottom, left=border_thin, right=border_thin
    )
    totals_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")
    align_right = Alignment(horizontal="right", vertical="center")

    # ==========================================
    # Top Summary Block (Rows 1–12)
    # ==========================================
    # Row 1: Title
    ws.merge_cells("A1:H1")
    ws["A1"] = "SHARTNOMA BO'YICHA HISOBOT"
    ws["A1"].font = title_font
    ws["A1"].alignment = align_center
    ws.row_dimensions[1].height = 28

    # Row 2: Blank spacer
    ws.row_dimensions[2].height = 8

    # Row 3: Car details
    car_text = f"{car.name} ({car.plate_number})"
    if getattr(car, "year", None):
        car_text += f" | {car.year}-yil"
    if getattr(car, "notes", None):
        car_text += f" | {car.notes}"
    ws["A3"] = "Mashina:"
    ws["B3"] = car_text

    # Row 4: Driver details
    driver_text = f"{driver.full_name} | Telefon: {driver.phone}"
    if getattr(driver, "secondary_phone", None):
        driver_text += f" / {driver.secondary_phone}"
    ws["A4"] = "Ijarachi:"
    ws["B4"] = driver_text

    # Row 5: Contract dates & duration
    ws["A5"] = "Boshlangan sana:"
    ws["B5"] = (
        f"{contract.start_date:%d.%m.%Y} | Muddati: {contract.months_count} oy "
        f"(har oyning {contract.payment_day}-sanasida)"
    )

    # Row 6: Section label
    ws["A6"] = "Moliyaviy ko'rsatkichlar (USD):"
    ws["A6"].font = section_font

    # Financial rows (7-12)
    financial_items = [
        (7, "Mashina narxi:", float(contract.car_price), "$#,##0.00"),
        (8, "Boshlang'ich to'lov:", float(contract.initial_payment), "$#,##0.00"),
        (9, "Asosiy qarz (principal):", float(contract.principal_amount), "$#,##0.00"),
        (10, "Yillik ustama foiz:", f"{contract.annual_percent}%", None),
        (11, "Jami shartnoma summasi:", float(contract.total_amount), "$#,##0.00"),
        (12, "Har oylik to'lov:", float(contract.monthly_amount), "$#,##0.00"),
    ]

    for row_idx, label, val, num_fmt in financial_items:
        ws[f"A{row_idx}"] = label
        ws[f"B{row_idx}"] = val
        if num_fmt:
            ws[f"B{row_idx}"].number_format = num_fmt

    # Style summary rows 3-12
    for r in range(3, 13):
        cell_a = ws[f"A{r}"]
        cell_b = ws[f"B{r}"]
        if r != 6:
            cell_a.font = label_font
        cell_a.alignment = align_left
        cell_b.font = bold_data_font if r == 12 else value_font
        cell_b.alignment = align_left
        ws.row_dimensions[r].height = 19

    # Row 13: Blank spacer
    ws["A13"] = ""
    ws.row_dimensions[13].height = 10

    # ==========================================
    # Monthly Schedule Table (Starting row 14)
    # ==========================================
    headers = [
        "Oy (#)",
        "To'lov sanasi",
        "Kutilgan summa ($)",
        "To'langan summa ($)",
        "Qolgan qarz ($)",
        "Holati",
        "To'langan vaqti",
        "Izoh",
    ]
    header_row_idx = 14
    ws.row_dimensions[header_row_idx].height = 24
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=header_row_idx, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = align_center
        cell.border = cell_border

    payment_status_map = {
        Payment.Status.PAID: "To'langan",
        Payment.Status.PARTIAL: "Qisman",
        Payment.Status.OVERDUE: "Muddati o'tgan",
        Payment.Status.PENDING: "Kutilmoqda",
        Payment.Status.CANCELLED: "Bekor qilingan",
    }

    current_row = 15
    for p in payments:
        paid_at_str = (
            timezone.localtime(p.paid_at).strftime("%d.%m.%Y %H:%M") if p.paid_at else "—"
        )
        row_data = [
            f"{p.month_number}-oy",
            p.due_date,
            float(p.expected_amount),
            float(p.paid_amount),
            float(p.remaining_amount),
            payment_status_map.get(p.effective_status, p.effective_status),
            paid_at_str,
            p.comment or "—",
        ]
        for col_idx, val in enumerate(row_data, start=1):
            cell = ws.cell(row=current_row, column=col_idx, value=val)
            cell.font = data_font
            cell.border = cell_border
            if col_idx in (3, 4, 5):
                cell.alignment = align_right
                cell.number_format = "$#,##0.00"
            elif col_idx in (1, 2, 6, 7):
                cell.alignment = align_center
                if col_idx == 2:
                    cell.number_format = DATE_FORMAT
            else:
                cell.alignment = align_left

        ws.row_dimensions[current_row].height = 20
        current_row += 1

    # Totals Row
    total_expected = sum((p.expected_amount for p in payments), Decimal("0.00"))
    total_paid = sum((p.paid_amount for p in payments), Decimal("0.00"))
    total_remaining = sum((p.remaining_amount for p in payments), Decimal("0.00"))

    totals_row = [
        "JAMI",
        "",
        float(total_expected),
        float(total_paid),
        float(total_remaining),
        "",
        "",
        "",
    ]
    for col_idx, val in enumerate(totals_row, start=1):
        cell = ws.cell(row=current_row, column=col_idx, value=val)
        cell.border = totals_border
        cell.fill = totals_fill
        cell.font = bold_data_font
        if col_idx in (3, 4, 5):
            cell.alignment = align_right
            cell.number_format = "$#,##0.00"
        elif col_idx == 1:
            cell.alignment = align_center
        else:
            cell.alignment = align_left

    ws.row_dimensions[current_row].height = 22

    # Auto-adjust column widths
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        max_len = 0
        for cell in col:
            # Skip merged title row
            if cell.row == 1:
                continue
            # Cap summary block Col B contribution to table layout
            val_str = str(cell.value or "")
            length = len(val_str)
            if cell.row < 14 and cell.column == 2:
                length = min(length, 25)
            max_len = max(max_len, length)
        ws.column_dimensions[col_letter].width = max(max_len + 4, 13)

    output = io.BytesIO()
    _neutralize_formulas(wb)
    wb.save(output)
    output.seek(0)
    return output.getvalue()
