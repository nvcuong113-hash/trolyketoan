from __future__ import annotations

from io import BytesIO
from pathlib import PurePosixPath
import re
import zipfile

import pandas as pd

from core import find_column, normalize_text, parse_money
from document_ai import normalize_invoice_number, normalize_tax_code


LOG_PATTERN = re.compile(r"^LOG\d+$", re.IGNORECASE)
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_FILES = 300


def _text(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value).strip()


def _identifier(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    if isinstance(value, (int, float)) and float(value).is_integer():
        return str(int(value))
    raw = str(value).strip()
    if re.fullmatch(r"\d+\.0+", raw):
        raw = raw.split(".", 1)[0]
    return raw


def _safe_date(value: object) -> str | None:
    if value is None or pd.isna(value) or str(value).strip() == "":
        return None
    if isinstance(value, (int, float)) and 20000 <= float(value) <= 80000:
        parsed = pd.to_datetime(value, unit="D", origin="1899-12-30", errors="coerce")
    else:
        raw = str(value).strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}(?:$|[T ])", raw):
            parsed = pd.to_datetime(raw, errors="coerce", dayfirst=False)
        else:
            parsed = pd.to_datetime(raw, errors="coerce", dayfirst=True)
    return parsed.date().isoformat() if pd.notna(parsed) else None


def _aggregate_register(frame: pd.DataFrame, source: str) -> list[dict]:
    if frame is None or frame.empty:
        raise ValueError(f"{source}: tệp không có dữ liệu.")

    number_col = find_column(
        frame.columns,
        ["Số hóa đơn", "Số HĐ", "Số chứng từ", "Invoice number"],
        required=True,
    )
    tax_col = find_column(
        frame.columns,
        [
            "Mã số thuế người bán",
            "MST người bán/MST người xuất hàng",
            "MST người bán",
            "MST",
            "Mã số thuế",
        ],
    )
    name_col = find_column(
        frame.columns,
        ["Tên người bán/Tên người xuất hàng", "Tên người bán", "Tên nhà cung cấp", "Đơn vị bán"],
    )
    date_col = find_column(frame.columns, ["Ngày hóa đơn", "Ngày lập", "Ngày", "Invoice date"])
    symbol_col = find_column(frame.columns, ["Ký hiệu hóa đơn", "Ký hiệu HĐ", "Ký hiệu"])
    net_col = find_column(
        frame.columns,
        [
            "Tổng tiền chưa thuế",
            "Giá trị HHDV mua vào chưa có thuế",
            "Giá trị HHDV chưa thuế",
            "Tiền trước thuế",
            "Tiền chưa thuế",
        ],
    )
    vat_col = find_column(frame.columns, ["Tổng tiền thuế", "Thuế GTGT", "Tiền thuế GTGT", "Tiền thuế"])
    total_col = find_column(
        frame.columns,
        ["Tổng tiền thanh toán", "Tổng thanh toán", "Tổng tiền phải thanh toán"],
    )

    grouped: dict[tuple[str, str, str], dict] = {}
    for row in frame.to_dict("records"):
        raw_number = _identifier(row.get(number_col))
        number = normalize_invoice_number(raw_number)
        if not number:
            continue

        tax = normalize_tax_code(_text(row.get(tax_col))) if tax_col else ""
        symbol = _text(row.get(symbol_col)) if symbol_col else ""
        symbol_key = normalize_invoice_number(symbol)
        key = (number, tax, symbol_key)
        net = parse_money(row.get(net_col)) if net_col else 0.0
        vat = parse_money(row.get(vat_col)) if vat_col else 0.0
        reported_total = parse_money(row.get(total_col)) if total_col else 0.0
        date_value = _safe_date(row.get(date_col)) if date_col else None
        name = _text(row.get(name_col)) if name_col else ""

        if key not in grouped:
            grouped[key] = {
                "source": source,
                "invoice_number": number,
                "invoice_number_raw": raw_number,
                "symbol": symbol,
                "tax": tax,
                "name": name,
                "date": date_value,
                "net": 0.0,
                "vat": 0.0,
                "total": 0.0,
                "_reported_totals": [],
                "_dates": set(),
                "line_count": 0,
            }
        item = grouped[key]
        item["net"] += net
        item["vat"] += vat
        if reported_total > 0:
            item["_reported_totals"].append(reported_total)
        if date_value:
            item["_dates"].add(date_value)
        if not item["name"] and name:
            item["name"] = name
        item["line_count"] += 1

    rows = []
    for item in grouped.values():
        reported = item.pop("_reported_totals")
        dates = item.pop("_dates")
        if reported:
            # Some systems repeat the full invoice total on each tax-rate row.
            item["total"] = (
                max(reported)
                if len(reported) > 1 and max(reported) - min(reported) <= 2
                else sum(reported)
            )
        else:
            item["total"] = item["net"] + item["vat"]
        item["date"] = next(iter(dates)) if len(dates) == 1 else item["date"]
        rows.append(item)
    return rows


def _amounts_match(left: dict, right: dict, epsilon: float) -> bool:
    return all(
        abs(float(left.get(key, 0) or 0) - float(right.get(key, 0) or 0)) <= epsilon
        for key in ("net", "vat", "total")
    )


def _result_row(left: dict | None, right: dict | None, status: str, reason: str) -> dict:
    a, b = left or {}, right or {}
    return {
        "Trạng thái": status,
        "Căn cứ": reason,
        "Số hóa đơn chuẩn": a.get("invoice_number") or b.get("invoice_number"),
        "Số HĐ bảng kê": a.get("invoice_number_raw"),
        "Số HĐ danh sách": b.get("invoice_number_raw"),
        "Ký hiệu bảng kê": a.get("symbol"),
        "Ký hiệu danh sách": b.get("symbol"),
        "MST bảng kê": a.get("tax"),
        "MST danh sách": b.get("tax"),
        "Tên người bán bảng kê": a.get("name"),
        "Tên người bán danh sách": b.get("name"),
        "Ngày bảng kê": a.get("date"),
        "Ngày danh sách": b.get("date"),
        "Tiền trước thuế bảng kê": round(float(a.get("net", 0) or 0), 2),
        "Tiền trước thuế danh sách": round(float(b.get("net", 0) or 0), 2),
        "Thuế GTGT bảng kê": round(float(a.get("vat", 0) or 0), 2),
        "Thuế GTGT danh sách": round(float(b.get("vat", 0) or 0), 2),
        "Tổng thanh toán bảng kê": round(float(a.get("total", 0) or 0), 2),
        "Tổng thanh toán danh sách": round(float(b.get("total", 0) or 0), 2),
        "Số dòng thuế bảng kê": int(a.get("line_count", 0) or 0),
        "Số dòng thuế danh sách": int(b.get("line_count", 0) or 0),
    }


def reconcile_invoice_registers_with_suggestions(
    bookkeeping: pd.DataFrame,
    invoice_register: pd.DataFrame,
    epsilon: int = 2,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Conservative comparison with a non-automatic typo suggestion pass.

    First match by normalized invoice number. If there is no number match, a
    unique candidate may be suggested only when seller tax code, date (when
    present), net, VAT and total all support the same invoice. Suggestions are
    never treated as confirmed matches.
    """
    if epsilon < 0:
        raise ValueError("Sai số cho phép không được âm.")
    left_rows = _aggregate_register(bookkeeping, "Bảng kê quản trị")
    right_rows = _aggregate_register(invoice_register, "Danh sách hóa đơn")

    by_number: dict[str, list[int]] = {}
    for idx, row in enumerate(right_rows):
        by_number.setdefault(row["invoice_number"], []).append(idx)

    used: set[int] = set()
    results: list[dict] = []

    for left in left_rows:
        exact = [idx for idx in by_number.get(left["invoice_number"], []) if idx not in used]
        selected: int | None = None
        suggested = False

        if len(exact) == 1:
            selected = exact[0]
        elif len(exact) > 1:
            symbol_hits = [
                idx for idx in exact
                if left["symbol"] and right_rows[idx]["symbol"]
                and normalize_invoice_number(left["symbol"]) == normalize_invoice_number(right_rows[idx]["symbol"])
            ]
            tax_hits = [
                idx for idx in exact
                if left["tax"] and right_rows[idx]["tax"] == left["tax"]
            ]
            if len(symbol_hits) == 1:
                selected = symbol_hits[0]
            elif len(tax_hits) == 1:
                selected = tax_hits[0]
            else:
                results.append(_result_row(
                    left, None, "Cần kiểm tra – nhiều ứng viên",
                    "Có nhiều hóa đơn cùng số; chưa đủ căn cứ phân biệt theo ký hiệu/MST.",
                ))
                continue

        if selected is None and not exact:
            fingerprint_hits = []
            for idx, right in enumerate(right_rows):
                if idx in used or not left["tax"] or not right["tax"] or left["tax"] != right["tax"]:
                    continue
                if not _amounts_match(left, right, epsilon):
                    continue
                if left["date"] and right["date"] and left["date"] != right["date"]:
                    continue
                # All three monetary fields plus the seller tax code must match.
                # The date is an additional constraint where both sources provide it.
                fingerprint_hits.append(idx)

            if len(fingerprint_hits) == 1:
                selected = fingerprint_hits[0]
                suggested = True
            elif len(fingerprint_hits) > 1:
                results.append(_result_row(
                    left, None, "Cần kiểm tra – nhiều ứng viên",
                    "MST và giá trị trùng với nhiều hóa đơn nhưng số hóa đơn khác; kế toán cần xem chứng từ gốc.",
                ))
                continue

        if selected is None:
            results.append(_result_row(
                left, None, "Thiếu ở danh sách hóa đơn",
                "Có trên bảng kê quản trị nhưng chưa tìm thấy hóa đơn tương ứng trong danh sách hóa đơn.",
            ))
            continue

        right = right_rows[selected]
        used.add(selected)

        if suggested:
            status = "Gợi ý sai số HĐ – cần xác nhận"
            reason = "MST và các giá trị tiền khớp duy nhất (ngày không mâu thuẫn), nhưng số hóa đơn khác. Không tự sửa số hóa đơn."
        elif not left["tax"] or not right["tax"]:
            status = "Thiếu MST – cần xác minh"
            reason = "Thiếu MST ở một trong hai nguồn; không đủ căn cứ xác nhận nhà cung cấp."
        elif left["tax"] != right["tax"]:
            status = "Nghi vấn sai MST/chi nhánh"
            reason = "Số hóa đơn khớp nhưng MST người bán/chi nhánh khác nhau."
        elif left["symbol"] and right["symbol"] and normalize_invoice_number(left["symbol"]) != normalize_invoice_number(right["symbol"]):
            status = "Nghi vấn ký hiệu hóa đơn"
            reason = "Số hóa đơn khớp nhưng ký hiệu hóa đơn khác nhau."
        elif left["date"] and right["date"] and left["date"] != right["date"]:
            status = "Lệch ngày"
            reason = "Số hóa đơn và MST khớp nhưng ngày lập hóa đơn khác nhau."
        elif not _amounts_match(left, right, epsilon):
            status = "Lệch giá trị"
            reason = "Số hóa đơn/MST khớp nhưng tiền trước thuế, thuế hoặc tổng thanh toán khác nhau."
        else:
            status = "Khớp hoàn toàn"
            reason = "Khớp số hóa đơn chuẩn hóa, MST, ngày (nếu có) và tổng các dòng thuế."

        results.append(_result_row(left, right, status, reason))

    for idx, right in enumerate(right_rows):
        if idx not in used:
            results.append(_result_row(
                None, right, "Chỉ có ở danh sách hóa đơn",
                "Có trong danh sách hóa đơn nhưng chưa tìm thấy trên bảng kê quản trị.",
            ))

    result = pd.DataFrame(results)
    labels = [
        "Khớp hoàn toàn",
        "Gợi ý sai số HĐ – cần xác nhận",
        "Nghi vấn sai MST/chi nhánh",
        "Nghi vấn ký hiệu hóa đơn",
        "Thiếu MST – cần xác minh",
        "Lệch ngày",
        "Lệch giá trị",
        "Thiếu ở danh sách hóa đơn",
        "Chỉ có ở danh sách hóa đơn",
        "Cần kiểm tra – nhiều ứng viên",
    ]
    counts = {"Tổng số hóa đơn sau gộp": len(result)}
    counts.update({label: int((result["Trạng thái"] == label).sum()) for label in labels})
    return result, counts


def classify_purchase_register_rows(frame: pd.DataFrame) -> pd.DataFrame:
    """Label purchase-register rows for review; this is not a tax classification."""
    if frame is None or frame.empty:
        return pd.DataFrame(columns=["Dòng nguồn", "Nhóm chứng từ gợi ý", "Căn cứ nhận diện"])
    description_col = find_column(frame.columns, ["Diễn giải", "Nội dung", "Mô tả"])
    number_col = find_column(frame.columns, ["Số hóa đơn", "Số HĐ", "Số chứng từ"])
    name_col = find_column(frame.columns, ["Tên người bán", "Nhà cung cấp", "Đơn vị bán"])
    rows = []
    for idx, row in frame.iterrows():
        text_value = " ".join(
            _text(row.get(col)) for col in (description_col, number_col, name_col) if col
        )
        normalized = normalize_text(text_value)
        if any(term in normalized for term in ("to khai", "cpnk", "customs declaration", "hang nhap khau")):
            category, reason = "Tờ khai/chi phí nhập khẩu", "Diễn giải có từ khóa tờ khai, CPNK hoặc nhập khẩu."
        elif any(term in normalized for term in ("csht", "co so ha tang", "cang vu")):
            category, reason = "Biên lai phí hạ tầng/cảng", "Tên hoặc diễn giải có từ khóa CSHT/cảng vụ."
        elif any(term in normalized for term in ("nang cont", "ha cont", "ha vo", "van chuyen", "logistics")):
            category, reason = "Chi phí logistics/cảng", "Tên hoặc diễn giải có từ khóa vận tải/container."
        elif _text(row.get(number_col)) or _text(row.get(name_col)):
            category, reason = "Hóa đơn/chứng từ mua vào", "Có số chứng từ hoặc thông tin người bán."
        else:
            category, reason = "Chưa phân loại", "Chưa đủ thông tin nhận diện."
        rows.append({"Dòng nguồn": int(idx) + 1, "Nhóm chứng từ gợi ý": category, "Căn cứ nhận diện": reason})
    return pd.DataFrame(rows)


def _classify_import_filename(filename: str) -> str:
    name = normalize_text(PurePosixPath(filename).name)
    stem = normalize_text(PurePosixPath(filename).stem)
    if "soa" in stem:
        return "SOA/đối chiếu nhà cung cấp"
    if stem.startswith("1002") or "to khai" in name or "customs" in name:
        return "Tờ khai hải quan"
    if "csht" in name or "co so ha tang" in name or "cang vu" in name:
        return "Phí cơ sở hạ tầng/cảng"
    if any(term in name for term in ("nang cont", "ha cont", "ha vo", "nang ", "ha ", "container", "van chuyen", "logistics")):
        return "Chi phí vận tải/container"
    if any(term in name for term in ("hoa don", "hd dien tu", "hddt")) or stem in {"hd", "hđ"}:
        return "Hóa đơn"
    return "Chứng từ khác"


def analyze_import_archive(content: bytes) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Inventory a ZIP by LOG folder and filename; does not upload or OCR files."""
    if not content:
        raise ValueError("Tệp ZIP trống.")
    if len(content) > 50 * 1024 * 1024:
        raise ValueError("ZIP vượt giới hạn 50 MB.")
    try:
        archive = zipfile.ZipFile(BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise ValueError("Tệp ZIP bị lỗi hoặc không hợp lệ.") from exc

    with archive:
        file_infos = [item for item in archive.infolist() if not item.is_dir() and not item.filename.startswith("__MACOSX/")]
        if len(file_infos) > MAX_ARCHIVE_FILES:
            raise ValueError(f"ZIP có quá nhiều tệp (tối đa {MAX_ARCHIVE_FILES}).")
        total_uncompressed = sum(item.file_size for item in file_infos)
        if total_uncompressed > MAX_ARCHIVE_BYTES:
            raise ValueError("Tổng dung lượng giải nén vượt giới hạn an toàn 100 MB.")

        details = []
        for info in file_infos:
            path = PurePosixPath(info.filename)
            lot = next((part.upper() for part in path.parts if LOG_PATTERN.match(part)), "")
            extension = path.suffix.lower()
            if extension not in {".pdf", ".xls", ".xlsx", ".csv", ".xml", ".doc", ".docx"}:
                continue

            pdf_pages = None
            has_text_layer = None
            note = "Phân nhóm theo tên tệp; kế toán cần mở chứng từ gốc để xác nhận."
            if extension == ".pdf":
                try:
                    from pypdf import PdfReader
                    pdf = PdfReader(BytesIO(archive.read(info)), strict=False)
                    pdf_pages = len(pdf.pages)
                    has_text_layer = any(
                        bool((page.extract_text() or "").strip())
                        for page in pdf.pages[: min(2, len(pdf.pages))]
                    )
                    if not has_text_layer:
                        note = "PDF không có lớp text ở 2 trang đầu; cần kiểm tra trực tiếp hoặc OCR được phê duyệt."
                except Exception:
                    note = "Không đọc được cấu trúc PDF; cần mở tệp gốc để kiểm tra."
            category = _classify_import_filename(info.filename)
            details.append({
                "Mã lô LOG": lot or "Ngoài thư mục LOG",
                "Tên tệp": path.name,
                "Loại chứng từ gợi ý": category,
                "Định dạng": extension.lstrip(".").upper(),
                "Số trang PDF": pdf_pages,
                "Có lớp text (2 trang đầu)": has_text_layer,
                "Dung lượng (KB)": round(info.file_size / 1024, 1),
                "Ghi chú": note,
            })

    detail_df = pd.DataFrame(details)
    if detail_df.empty:
        raise ValueError("ZIP không có PDF/Excel/chứng từ được hỗ trợ.")

    summary_rows = []
    lot_names = sorted(x for x in detail_df["Mã lô LOG"].unique() if x != "Ngoài thư mục LOG")
    if not lot_names:
        lot_names = ["Ngoài thư mục LOG"]
    categories = [
        "Tờ khai hải quan",
        "Hóa đơn",
        "Phí cơ sở hạ tầng/cảng",
        "Chi phí vận tải/container",
        "SOA/đối chiếu nhà cung cấp",
        "Chứng từ khác",
    ]
    for lot in lot_names:
        subset = detail_df[detail_df["Mã lô LOG"] == lot] if lot != "Ngoài thư mục LOG" else detail_df
        row = {"Mã lô LOG": lot, "Số tệp": len(subset)}
        for category in categories:
            row[category] = int((subset["Loại chứng từ gợi ý"] == category).sum())
        row["Trạng thái"] = "Đã gom theo tên thư mục – chờ kế toán kiểm tra"
        summary_rows.append(row)

    if (detail_df["Mã lô LOG"] != "Ngoài thư mục LOG").any() and (detail_df["Mã lô LOG"] == "Ngoài thư mục LOG").any():
        outside = detail_df[detail_df["Mã lô LOG"] == "Ngoài thư mục LOG"]
        row = {"Mã lô LOG": "Ngoài thư mục LOG", "Số tệp": len(outside)}
        for category in categories:
            row[category] = int((outside["Loại chứng từ gợi ý"] == category).sum())
        row["Trạng thái"] = "Chưa gắn với mã lô; cần kế toán phân loại"
        summary_rows.append(row)

    return pd.DataFrame(summary_rows), detail_df


def adapt_import_plan(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """Map the user's planned landed-cost workbook into an editable review grid."""
    if frame is None or frame.empty:
        raise ValueError("Bảng dự kiến giá nhập không có dữ liệu.")
    item_col = find_column(frame.columns, ["Mặt hàng", "Tên hàng", "Tên sản phẩm"], required=True)
    quantity_col = find_column(frame.columns, ["Số lượng", "SL", "Quantity"])
    unit_col = find_column(frame.columns, ["ĐVT", "Đơn vị tính", "Unit"])
    purchase_value_col = find_column(
        frame.columns,
        ["Giá vốn hàng mua", "Thành tiền", "Giá trị hàng mua", "Tiền hàng"],
    )
    landed_col = find_column(
        frame.columns,
        ["Giá vốn gồm phí về đến kho", "Giá vốn dự kiến đến kho", "Giá vốn về kho"],
    )
    service_fee_col = find_column(
        frame.columns,
        ["Phí DV hải quan dự kiến", "Phí dịch vụ hải quan dự kiến"],
    )
    unit_price_col = find_column(frame.columns, ["Đơn giá VND", "Đơn giá quy đổi VND"])
    fx_col = find_column(frame.columns, ["Tỷ giá", "Tỷ giá nhập"])
    usd_col = find_column(frame.columns, ["Đơn giá USD", "Unit price USD"])
    lot_col = find_column(frame.columns, ["Mã lô LOG", "Mã lô nhập khẩu", "Số lô"])

    output = []
    for _, row in frame.iterrows():
        item_name = _text(row.get(item_col))
        if not item_name:
            continue
        quantity = parse_money(row.get(quantity_col)) if quantity_col else 0.0
        purchase_value = parse_money(row.get(purchase_value_col)) if purchase_value_col else 0.0
        if purchase_value <= 0 and unit_price_col and quantity > 0:
            purchase_value = parse_money(row.get(unit_price_col)) * quantity
        output.append({
            "Mã lô LOG": _text(row.get(lot_col)) if lot_col else "",
            "Mặt hàng": item_name,
            "Số lượng": quantity,
            "ĐVT": _text(row.get(unit_col)) if unit_col else "",
            "Giá trị hàng mua (VNĐ)": round(purchase_value, 2),
            "Giá vốn dự kiến đến kho (VNĐ)": round(parse_money(row.get(landed_col)), 2) if landed_col else 0.0,
            "Phí dịch vụ dự kiến (VNĐ)": round(parse_money(row.get(service_fee_col)), 2) if service_fee_col else 0.0,
            "Đơn giá VND nguồn": parse_money(row.get(unit_price_col)) if unit_price_col else 0.0,
            "Tỷ giá nguồn": parse_money(row.get(fx_col)) if fx_col else 0.0,
            "Đơn giá USD nguồn": parse_money(row.get(usd_col)) if usd_col else 0.0,
            "Tỷ trọng phân bổ": 0.0,
        })

    if not output:
        raise ValueError("Không tìm thấy dòng mặt hàng trong bảng dự kiến giá nhập.")
    notes = []
    if not purchase_value_col and not unit_price_col:
        notes.append("Không tìm thấy giá trị hàng mua/đơn giá VND; cần kế toán bổ sung trước khi phân bổ theo giá trị.")
    if not quantity_col:
        notes.append("Không tìm thấy cột số lượng; chỉ có thể phân bổ theo giá trị hoặc chia đều sau khi xác nhận.")
    if not landed_col:
        notes.append("Không tìm thấy giá vốn dự kiến đến kho; sẽ không tính được chênh lệch so với dự kiến.")
    return pd.DataFrame(output), notes


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return normalize_text(value) in {"true", "1", "yes", "co", "tinh vao gia von"}


def allocate_import_costs(
    items: pd.DataFrame,
    costs: pd.DataFrame,
    basis: str = "value",
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Allocate only costs explicitly approved as inventory cost by the accountant."""
    if basis not in {"value", "quantity", "equal", "manual"}:
        raise ValueError("Phương pháp phân bổ không hợp lệ.")
    required = ["Mã lô LOG", "Mặt hàng", "Số lượng", "Giá trị hàng mua (VNĐ)"]
    missing = [column for column in required if column not in items.columns]
    if missing:
        raise ValueError("Thiếu cột ở bảng mặt hàng: " + ", ".join(missing))

    work_items = items.copy().reset_index(drop=True)
    work_items["Mã lô LOG"] = work_items["Mã lô LOG"].fillna("").astype(str).str.strip().str.upper()
    work_items["Mặt hàng"] = work_items["Mặt hàng"].fillna("").astype(str).str.strip()
    work_items["Số lượng"] = work_items["Số lượng"].map(parse_money)
    work_items["Giá trị hàng mua (VNĐ)"] = work_items["Giá trị hàng mua (VNĐ)"].map(parse_money)
    if "Giá vốn dự kiến đến kho (VNĐ)" not in work_items.columns:
        work_items["Giá vốn dự kiến đến kho (VNĐ)"] = 0.0
    if "Tỷ trọng phân bổ" not in work_items.columns:
        work_items["Tỷ trọng phân bổ"] = 0.0
    if work_items["Mã lô LOG"].eq("").any():
        raise ValueError("Cần gán mã lô LOG cho tất cả mặt hàng trước khi phân bổ chi phí.")
    if work_items["Mặt hàng"].eq("").any():
        raise ValueError("Có dòng mặt hàng chưa có tên.")
    if (work_items["Số lượng"] < 0).any() or (work_items["Giá trị hàng mua (VNĐ)"] < 0).any():
        raise ValueError("Số lượng và giá trị hàng mua không được âm.")

    cost_columns = ["Mã lô LOG", "Loại chi phí", "Số tiền (VNĐ)", "Tính vào giá vốn"]
    if costs is None or costs.empty:
        cost_rows = []
    else:
        missing_cost = [col for col in cost_columns if col not in costs.columns]
        if missing_cost:
            raise ValueError("Thiếu cột ở bảng chi phí: " + ", ".join(missing_cost))
        cost_rows = []
        for row in costs.to_dict("records"):
            lot = _text(row.get("Mã lô LOG")).upper()
            category = _text(row.get("Loại chi phí"))
            amount = parse_money(row.get("Số tiền (VNĐ)"))
            include = _truthy(row.get("Tính vào giá vốn"))
            if not lot and not category and amount == 0:
                continue
            if not lot or not category:
                raise ValueError("Mỗi chi phí cần có mã lô LOG và loại chi phí.")
            if amount < 0:
                raise ValueError("Số tiền chi phí không được âm.")
            cost_rows.append({
                "Mã lô LOG": lot,
                "Loại chi phí": category,
                "Số tiền (VNĐ)": round(amount, 2),
                "Tính vào giá vốn": include,
            })

    known_lots = set(work_items["Mã lô LOG"])
    unknown_lots = sorted({row["Mã lô LOG"] for row in cost_rows} - known_lots)
    if unknown_lots:
        raise ValueError("Mã lô chi phí chưa có mặt hàng tương ứng: " + ", ".join(unknown_lots))

    allocated = [0.0] * len(work_items)
    detail_rows = []
    excluded_rows = []

    for cost in cost_rows:
        if not cost["Tính vào giá vốn"]:
            excluded_rows.append({**cost, "Ghi chú": "Không phân bổ vì kế toán chưa chọn tính vào giá vốn."})
            continue

        lot_indices = [idx for idx, lot in enumerate(work_items["Mã lô LOG"]) if lot == cost["Mã lô LOG"]]
        if basis == "value":
            weights = [float(work_items.at[idx, "Giá trị hàng mua (VNĐ)"]) for idx in lot_indices]
            basis_label = "Tỷ trọng theo giá trị hàng mua"
        elif basis == "quantity":
            weights = [float(work_items.at[idx, "Số lượng"]) for idx in lot_indices]
            basis_label = "Tỷ trọng theo số lượng"
        elif basis == "manual":
            weights = [parse_money(work_items.at[idx, "Tỷ trọng phân bổ"]) for idx in lot_indices]
            basis_label = "Tỷ trọng do kế toán nhập"
        else:
            weights = [1.0] * len(lot_indices)
            basis_label = "Chia đều"
        if any(weight < 0 for weight in weights):
            raise ValueError("Tỷ trọng phân bổ không được âm.")
        total_weight = sum(weights)
        if total_weight <= 0:
            raise ValueError(
                f"Không có căn cứ phân bổ dương cho lô {cost['Mã lô LOG']} theo phương pháp đã chọn."
            )

        distributed = 0.0
        last_positive_position = max(pos for pos, weight in enumerate(weights) if weight > 0)
        for position, (item_idx, weight) in enumerate(zip(lot_indices, weights)):
            if weight <= 0:
                share = 0.0
            elif position == last_positive_position:
                share = round(cost["Số tiền (VNĐ)"] - distributed, 2)
            else:
                share = round(cost["Số tiền (VNĐ)"] * weight / total_weight, 2)
                distributed += share
            allocated[item_idx] += share
            detail_rows.append({
                "Mã lô LOG": cost["Mã lô LOG"],
                "Loại chi phí": cost["Loại chi phí"],
                "Số tiền chi phí (VNĐ)": cost["Số tiền (VNĐ)"],
                "Mặt hàng": work_items.at[item_idx, "Mặt hàng"],
                "Căn cứ phân bổ": basis_label,
                "Tỷ trọng": round(weight / total_weight, 8),
                "Chi phí phân bổ (VNĐ)": share,
                "Tính vào giá vốn": True,
            })

    work_items["Chi phí thực tế phân bổ (VNĐ)"] = [round(x, 2) for x in allocated]
    work_items["Giá vốn thực tế (VNĐ)"] = (
        work_items["Giá trị hàng mua (VNĐ)"] + work_items["Chi phí thực tế phân bổ (VNĐ)"]
    ).round(2)
    work_items["Đơn giá vốn thực tế (VNĐ)"] = work_items.apply(
        lambda row: round(row["Giá vốn thực tế (VNĐ)"] / row["Số lượng"], 2)
        if row["Số lượng"] > 0 else None,
        axis=1,
    )
    work_items["Chênh lệch so với giá vốn dự kiến (VNĐ)"] = (
        work_items["Giá vốn thực tế (VNĐ)"] - work_items["Giá vốn dự kiến đến kho (VNĐ)"]
    ).round(2)
    return (
        work_items,
        pd.DataFrame(detail_rows),
        pd.DataFrame(excluded_rows, columns=cost_columns + ["Ghi chú"]),
    )


def build_misa_amis_handoff(
    reconciliation: pd.DataFrame | None = None,
    dossier_summary: pd.DataFrame | None = None,
    dossier_detail: pd.DataFrame | None = None,
    item_costs: pd.DataFrame | None = None,
    cost_allocations: pd.DataFrame | None = None,
    excluded_costs: pd.DataFrame | None = None,
) -> dict[str, pd.DataFrame]:
    """Create a review pack, explicitly not a native MISA AMIS import template."""
    guide = pd.DataFrame([
        {"Nội dung": "Vai trò MISA AMIS", "Hướng dẫn": "MISA AMIS tiếp tục là phần mềm kế toán chính thức và nơi ghi sổ."},
        {"Nội dung": "Vai trò Trợ lý Kế toán", "Hướng dẫn": "Chỉ kiểm kê, đối chiếu, tổng hợp và chuẩn bị dữ liệu để kế toán kiểm duyệt."},
        {"Nội dung": "Tính chất tệp", "Hướng dẫn": "Đây là bộ hồ sơ rà soát; không phải mẫu import chuẩn/native của MISA AMIS."},
        {"Nội dung": "Trước khi nhập AMIS", "Hướng dẫn": "Đối chiếu với mẫu import xuất trực tiếp từ đúng phân hệ/phiên bản MISA AMIS; kiểm tra tài khoản, mã đối tượng, mã hàng, thuế và kỳ hạch toán."},
        {"Nội dung": "Xác nhận nghiệp vụ", "Hướng dẫn": "Kế toán chịu trách nhiệm xác nhận chứng từ, điều kiện khấu trừ/chi phí và phương pháp phân bổ."},
        {"Nội dung": "Tự động ghi sổ", "Hướng dẫn": "Không có thao tác ghi sổ hoặc cập nhật dữ liệu vào MISA AMIS từ workbook này."},
    ])
    control_rows = []
    for name, frame in (
        ("Đối chiếu hóa đơn", reconciliation),
        ("Danh sách hồ sơ LOG", dossier_summary),
        ("Danh mục chứng từ LOG", dossier_detail),
        ("Giá vốn theo mặt hàng", item_costs),
        ("Chi tiết phân bổ chi phí", cost_allocations),
        ("Chi phí chưa đưa vào giá vốn", excluded_costs),
    ):
        control_rows.append({
            "Phân hệ": name,
            "Số dòng": len(frame) if frame is not None else 0,
            "Trạng thái": "Chưa xác nhận trên MISA AMIS",
        })
    return {
        "Huong_dan_AMIS": guide,
        "Kiem_soat": pd.DataFrame(control_rows),
        "Doi_chieu_HDDT": reconciliation if reconciliation is not None else pd.DataFrame(),
        "Ho_so_LOG": dossier_summary if dossier_summary is not None else pd.DataFrame(),
        "Chung_tu_LOG": dossier_detail if dossier_detail is not None else pd.DataFrame(),
        "Gia_von_hang": item_costs if item_costs is not None else pd.DataFrame(),
        "Phan_bo_CP": cost_allocations if cost_allocations is not None else pd.DataFrame(),
        "CP_chua_phan_bo": excluded_costs if excluded_costs is not None else pd.DataFrame(),
    }
