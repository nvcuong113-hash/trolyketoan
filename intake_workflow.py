from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
import re
import zipfile
from typing import Iterable

import pandas as pd

from core import find_column, normalize_text, parse_invoice_upload, read_tabular_bytes
from document_ai import MAX_DOCUMENT_BYTES, documents_to_dataframes, extract_document, normalize_bank_statement
from business_workflows import adapt_import_plan


LOG_PATTERN = re.compile(r"^LOG\d+$", re.IGNORECASE)
MAX_INPUT_FILES = 150
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_FILES = 300
MAX_ARCHIVE_UNCOMPRESSED = 100 * 1024 * 1024
MAX_OCR_FILES = 15
SUPPORTED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".xml", ".xlsx", ".xls", ".csv"}
OCR_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}


def _log_code(path: str) -> str:
    for part in PurePosixPath(path.replace("\\", "/")).parts:
        if LOG_PATTERN.fullmatch(part):
            return part.upper()
    match = re.search(r"(LOG\d+)", path, re.IGNORECASE)
    return match.group(1).upper() if match else ""


def classify_document(filename: str) -> str:
    """Return a filename-based operational suggestion, never a legal conclusion."""
    name = normalize_text(PurePosixPath(filename.replace("\\", "/")).name)
    stem = normalize_text(PurePosixPath(filename.replace("\\", "/")).stem)
    if stem.startswith("1002") or any(word in name for word in ("to khai", "customs", "hai quan")):
        return "Tờ khai hải quan"
    if any(word in name for word in ("csht", "co so ha tang", "cang vu", "phi cang")):
        return "Phí cơ sở hạ tầng/cảng"
    if any(word in name for word in ("nang cont", "ha cont", "ha vo", "container", "logistics", "van chuyen")):
        return "Chi phí logistics/cảng"
    if "soa" in stem or "statement of account" in name:
        return "SOA/đối chiếu nhà cung cấp"
    if any(word in name for word in ("hoa don", "hd dien tu", "invoice")):
        return "Hóa đơn"
    if any(word in name for word in ("sao ke", "bank statement", "giao dich ngan hang")):
        return "Sao kê ngân hàng"
    if any(word in name for word in ("uy nhiem chi", "unc", "payment", "chuyen tien")):
        return "Ủy nhiệm chi/chứng từ thanh toán"
    if any(word in name for word in ("gia nhap", "zhelu", "import plan", "du kien gia")):
        return "Bảng dự kiến giá nhập"
    return "Chứng từ khác"


def _safe_member_name(name: str) -> str | None:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if path.is_absolute() or any(part in {"..", ""} for part in path.parts):
        return None
    if normalized.startswith("__MACOSX/") or path.name.startswith("._"):
        return None
    return normalized


def _expand_batch(files: Iterable[dict]) -> tuple[list[dict], list[dict]]:
    source_files = list(files or [])
    if len(source_files) > MAX_INPUT_FILES:
        raise ValueError(f"Mỗi lượt tối đa {MAX_INPUT_FILES} tệp đầu vào.")
    total_input_bytes = sum(len(item.get("content") or b"") for item in source_files)
    if total_input_bytes > MAX_TOTAL_BYTES:
        raise ValueError("Tổng dung lượng các tệp tải lên vượt giới hạn 100 MB.")

    entries: list[dict] = []
    notices: list[dict] = []
    for uploaded in source_files:
        name = str(uploaded.get("name") or "untitled").replace("\\", "/")
        content = uploaded.get("content") or b""
        if not content:
            notices.append({"Tệp nguồn": name, "Kết quả xử lý": "Tệp rỗng", "Cảnh báo": "Không có dữ liệu."})
            continue

        if PurePosixPath(name).suffix.lower() != ".zip":
            entries.append({"name": name, "content": content, "size": len(content)})
            continue

        try:
            archive = zipfile.ZipFile(BytesIO(content))
        except zipfile.BadZipFile:
            notices.append({"Tệp nguồn": name, "Kết quả xử lý": "ZIP lỗi", "Cảnh báo": "Tệp ZIP không hợp lệ."})
            continue

        with archive:
            infos = [item for item in archive.infolist() if not item.is_dir()]
            if len(infos) > MAX_ARCHIVE_FILES:
                notices.append({
                    "Tệp nguồn": name, "Kết quả xử lý": "ZIP vượt giới hạn",
                    "Cảnh báo": f"ZIP có {len(infos)} tệp; tối đa {MAX_ARCHIVE_FILES}.",
                })
                continue
            uncompressed = sum(item.file_size for item in infos)
            if uncompressed > MAX_ARCHIVE_UNCOMPRESSED:
                notices.append({
                    "Tệp nguồn": name, "Kết quả xử lý": "ZIP vượt giới hạn",
                    "Cảnh báo": "Tổng dung lượng giải nén vượt 100 MB.",
                })
                continue
            extracted_count = 0
            for info in infos:
                safe_name = _safe_member_name(info.filename)
                if not safe_name or PurePosixPath(safe_name).suffix.lower() not in SUPPORTED_EXTENSIONS:
                    continue
                if info.file_size > MAX_DOCUMENT_BYTES and PurePosixPath(safe_name).suffix.lower() in OCR_EXTENSIONS:
                    notices.append({
                        "Tệp nguồn": f"{name}!/{safe_name}",
                        "Kết quả xử lý": "Bỏ qua tệp lớn",
                        "Cảnh báo": "Tệp OCR trong ZIP vượt 25 MB.",
                    })
                    continue
                try:
                    member_bytes = archive.read(info)
                except Exception as exc:
                    notices.append({
                        "Tệp nguồn": f"{name}!/{safe_name}",
                        "Kết quả xử lý": "Không đọc được",
                        "Cảnh báo": str(exc),
                    })
                    continue
                entries.append({
                    "name": f"{name}!/{safe_name}",
                    "content": member_bytes,
                    "size": len(member_bytes),
                })
                extracted_count += 1
                if len(entries) > MAX_INPUT_FILES:
                    raise ValueError(f"Sau khi mở ZIP, số tệp vượt giới hạn {MAX_INPUT_FILES}.")
            notices.append({
                "Tệp nguồn": name,
                "Kết quả xử lý": f"Đã mở ZIP, nhận {extracted_count} tệp",
                "Cảnh báo": "Tệp chỉ được đọc trong RAM; không giải nén ra ổ đĩa.",
            })
    if len(entries) > MAX_INPUT_FILES:
        raise ValueError(f"Sau khi mở ZIP, số tệp vượt giới hạn {MAX_INPUT_FILES}.")
    if sum(item["size"] for item in entries) > MAX_TOTAL_BYTES:
        raise ValueError("Tổng dung lượng sau khi mở ZIP vượt giới hạn 100 MB.")
    return entries, notices


def _invoice_frame_from_xml(frame: pd.DataFrame, source_path: str) -> pd.DataFrame:
    if frame is None or frame.empty:
        return pd.DataFrame()
    rows = []
    for row in frame.to_dict("records"):
        rows.append({
            "Tệp nguồn": source_path,
            "Mã lô LOG": _log_code(source_path),
            "Số hóa đơn": row.get("Số hóa đơn"),
            "Ký hiệu": row.get("Ký hiệu"),
            "Ngày hóa đơn": row.get("Ngày lập"),
            "MST người bán": row.get("MST người bán"),
            "Tên người bán": row.get("Tên người bán"),
            "MST người mua": row.get("MST người mua"),
            "Tên người mua": row.get("Tên người mua"),
            "Tiền trước thuế": row.get("Tiền trước thuế"),
            "Tiền thuế": row.get("Tiền thuế"),
            "Tổng thanh toán": row.get("Tổng thanh toán"),
            "Độ tin cậy": 1.0,
            "Bằng chứng OCR": "Trích xuất từ XML có cấu trúc; không xác thực mật mã chữ ký số.",
            "Trạng thái kiểm tra": row.get("Trạng thái kiểm tra"),
            "Cảnh báo": row.get("Cảnh báo"),
        })
    return pd.DataFrame(rows)


def _is_bank_statement(columns) -> bool:
    date_col = find_column(columns, ["Ngày giao dịch", "Ngày GD", "Ngày hạch toán", "Ngày hiệu lực", "Date"])
    debit_col = find_column(columns, ["Số tiền ghi Nợ", "Phát sinh Nợ", "PS Nợ", "Ghi Nợ", "Tiền ra", "Debit"])
    credit_col = find_column(columns, ["Số tiền ghi Có", "Phát sinh Có", "PS Có", "Ghi Có", "Tiền vào", "Credit"])
    amount_col = find_column(columns, ["Số tiền", "Amount"])
    return bool(date_col and (debit_col or credit_col or amount_col))


def _is_invoice_register(columns) -> bool:
    return bool(find_column(columns, ["Số hóa đơn", "Số HĐ", "Invoice number"]))


def process_intake_batch(
    files: Iterable[dict],
    *,
    api_key: str = "",
    model: str = "gemini-3.5-flash-lite",
    allow_ocr: bool = False,
) -> dict:
    """One-dropzone intake with ZIP expansion, local parsing and consented PDF/image OCR.

    Each input item has name and bytes content. Files stay in memory; OCR is opt-in
    and limited to 15 PDF/image documents per batch.
    """
    entries, notices = _expand_batch(files)
    seen_hashes: dict[str, str] = {}
    file_rows: list[dict] = []
    xml_invoice_frames: list[pd.DataFrame] = []
    ocr_extractions: list[dict] = []
    bank_frames: list[pd.DataFrame] = []
    tables: list[dict] = []
    ocr_count = 0

    for entry in entries:
        name = entry["name"]
        content = entry["content"]
        suffix = PurePosixPath(name.split("!/", 1)[-1]).suffix.lower()
        code = _log_code(name)
        digest = sha256(content).hexdigest()
        base = {
            "Tệp nguồn": name,
            "Mã lô LOG": code,
            "Loại chứng từ gợi ý": classify_document(name),
            "Định dạng": suffix.lstrip(".").upper(),
            "Dung lượng (KB)": round(len(content) / 1024, 1),
            "Độ tin cậy": None,
            "Kết quả xử lý": "",
            "Cảnh báo": "",
        }

        duplicate_key = f"{digest}:{code}"
        if duplicate_key in seen_hashes:
            base["Kết quả xử lý"] = "Bỏ qua bản trùng trong cùng mã LOG"
            base["Cảnh báo"] = f"Nội dung trùng với {seen_hashes[duplicate_key]} trong cùng lô LOG."
            file_rows.append(base)
            continue
        seen_hashes[duplicate_key] = name

        if suffix in OCR_EXTENSIONS:
            if not allow_ocr:
                base["Kết quả xử lý"] = "Chờ xác nhận OCR"
                base["Cảnh báo"] = "Chưa gửi tệp tới Gemini. Bật xác nhận OCR rồi chạy lại."
            elif not api_key:
                base["Kết quả xử lý"] = "Thiếu cấu hình OCR"
                base["Cảnh báo"] = "Chưa cấu hình GEMINI_API_KEY."
            elif ocr_count >= MAX_OCR_FILES:
                base["Kết quả xử lý"] = "Vượt giới hạn OCR"
                base["Cảnh báo"] = f"Mỗi lượt tối đa {MAX_OCR_FILES} PDF/ảnh."
            elif len(content) > MAX_DOCUMENT_BYTES:
                base["Kết quả xử lý"] = "Tệp OCR quá lớn"
                base["Cảnh báo"] = "Mỗi tệp PDF/ảnh tối đa 25 MB."
            else:
                ocr_count += 1
                try:
                    extracted = extract_document(name, content, api_key, model)
                    extracted["source_file"] = name
                    ocr_extractions.append(extracted)
                    base["Kết quả xử lý"] = "Đã OCR"
                    base["Độ tin cậy"] = round(float(extracted.get("document_confidence") or 0), 3)
                    base["Cảnh báo"] = " | ".join(extracted.get("warnings") or [])
                    if extracted.get("document_type") == "invoice":
                        base["Loại chứng từ gợi ý"] = "Hóa đơn"
                    elif extracted.get("document_type") == "bank_statement":
                        base["Loại chứng từ gợi ý"] = "Sao kê ngân hàng"
                    elif extracted.get("document_type") in {"payment_proof", "receipt"}:
                        base["Loại chứng từ gợi ý"] = "Ủy nhiệm chi/chứng từ thanh toán"
                except Exception as exc:
                    base["Kết quả xử lý"] = "Lỗi OCR"
                    base["Cảnh báo"] = str(exc)
            file_rows.append(base)
            continue

        if suffix == ".xml":
            try:
                parsed = parse_invoice_upload(PurePosixPath(name.split("!/", 1)[-1]).name, content)
                xml_invoice_frames.append(_invoice_frame_from_xml(parsed, name))
                base["Loại chứng từ gợi ý"] = "Hóa đơn XML"
                base["Kết quả xử lý"] = "Đã đọc XML cục bộ"
                if not parsed.empty:
                    base["Cảnh báo"] = "; ".join(parsed["Cảnh báo"].dropna().astype(str).tolist())
            except Exception as exc:
                base["Kết quả xử lý"] = "Lỗi XML"
                base["Cảnh báo"] = str(exc)
            file_rows.append(base)
            continue

        if suffix in {".xlsx", ".xls", ".csv"}:
            try:
                frame = read_tabular_bytes(
                    PurePosixPath(name.split("!/", 1)[-1]).name,
                    content,
                    [
                        "Ngày giao dịch", "Ngày GD", "Phát sinh Nợ", "Phát sinh Có",
                        "Số hóa đơn", "Mã số thuế người bán", "Mặt hàng",
                        "Giá vốn hàng mua", "Số lượng",
                    ],
                )
                raw_name = PurePosixPath(name.split("!/", 1)[-1]).name
                if _is_bank_statement(frame.columns):
                    normalized = normalize_bank_statement(frame)
                    if not normalized.empty:
                        normalized["Tệp nguồn"] = name
                        normalized["Mã lô LOG"] = code
                        bank_frames.append(normalized)
                    base["Loại chứng từ gợi ý"] = "Sao kê ngân hàng"
                    base["Kết quả xử lý"] = f"Đã đọc bảng giao dịch ({len(normalized)} dòng)"
                elif _is_invoice_register(frame.columns):
                    base["Loại chứng từ gợi ý"] = "Bảng kê hóa đơn"
                    base["Kết quả xử lý"] = f"Đã đọc bảng kê ({len(frame)} dòng)"
                    tables.append({"name": raw_name, "source": name, "kind": "Bảng kê hóa đơn", "frame": frame})
                elif find_column(frame.columns, ["Mặt hàng", "Tên hàng"]) and find_column(
                    frame.columns, ["Giá vốn hàng mua", "Giá trị hàng mua", "Đơn giá VND"]
                ):
                    plan, notes = adapt_import_plan(frame)
                    if "Mã lô LOG" not in plan or plan["Mã lô LOG"].fillna("").astype(str).str.strip().eq("").all():
                        plan["Mã lô LOG"] = code
                    base["Loại chứng từ gợi ý"] = "Bảng dự kiến giá nhập"
                    base["Kết quả xử lý"] = f"Đã nhận diện bảng giá ({len(plan)} mặt hàng)"
                    base["Cảnh báo"] = " | ".join(notes)
                    tables.append({"name": raw_name, "source": name, "kind": "Bảng dự kiến giá nhập", "frame": plan})
                else:
                    base["Kết quả xử lý"] = f"Đã đọc bảng ({len(frame)} dòng)"
                    tables.append({"name": raw_name, "source": name, "kind": "Bảng tính khác", "frame": frame})
            except Exception as exc:
                base["Kết quả xử lý"] = "Lỗi đọc bảng"
                base["Cảnh báo"] = str(exc)
            file_rows.append(base)
            continue

        base["Kết quả xử lý"] = "Định dạng chưa hỗ trợ"
        file_rows.append(base)

    for notice in notices:
        file_rows.append({
            "Tệp nguồn": notice.get("Tệp nguồn"),
            "Mã lô LOG": _log_code(str(notice.get("Tệp nguồn") or "")),
            "Loại chứng từ gợi ý": "ZIP/hệ thống",
            "Định dạng": "",
            "Dung lượng (KB)": None,
            "Độ tin cậy": None,
            "Kết quả xử lý": notice.get("Kết quả xử lý"),
            "Cảnh báo": notice.get("Cảnh báo", ""),
        })

    ocr_invoices, ocr_transactions, ocr_summary = documents_to_dataframes(ocr_extractions)
    if not ocr_invoices.empty:
        ocr_invoices["Mã lô LOG"] = ocr_invoices["Tệp nguồn"].map(_log_code)
        ocr_invoices["Trạng thái kiểm tra"] = "OCR – kế toán cần xác nhận"
        ocr_invoices["Cảnh báo"] = ""
    if not ocr_transactions.empty:
        ocr_transactions["Mã lô LOG"] = ocr_transactions["Tệp nguồn"].map(_log_code)

    xml_invoices = pd.concat(xml_invoice_frames, ignore_index=True) if xml_invoice_frames else pd.DataFrame()
    invoice_parts = [frame for frame in (xml_invoices, ocr_invoices) if frame is not None and not frame.empty]
    invoices = pd.concat(invoice_parts, ignore_index=True, sort=False) if invoice_parts else pd.DataFrame()

    transaction_parts = [frame for frame in (ocr_transactions, *bank_frames) if frame is not None and not frame.empty]
    transactions = pd.concat(transaction_parts, ignore_index=True, sort=False) if transaction_parts else pd.DataFrame()

    return {
        "files": pd.DataFrame(file_rows, columns=[
            "Tệp nguồn", "Mã lô LOG", "Loại chứng từ gợi ý", "Định dạng",
            "Dung lượng (KB)", "Độ tin cậy", "Kết quả xử lý", "Cảnh báo",
        ]),
        "invoices": invoices,
        "transactions": transactions,
        "ocr_summary": ocr_summary,
        "tables": tables,
        "ocr_count": ocr_count,
    }
