import io
import zipfile

import pandas as pd
import pytest

import intake_workflow
from intake_workflow import classify_document, process_intake_batch


def _xlsx_bytes(frame):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        frame.to_excel(writer, index=False, sheet_name="Data")
    return output.getvalue()


def test_filename_classifier_supports_import_dossier_terms():
    assert classify_document("THANG 12/LOG1226045/1002_C26TVC_1576.pdf") == "Tờ khai hải quan"
    assert classify_document("LOG1226045/CSHT LOG1226045.pdf") == "Phí cơ sở hạ tầng/cảng"
    assert classify_document("LOG1226045/NANG CONT.pdf") == "Chi phí logistics/cảng"
    assert classify_document("SOA ZHELU THANG 12.xls") == "SOA/đối chiếu nhà cung cấp"


def test_one_batch_opens_zip_and_groups_by_log_without_ocr():
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w") as archive:
        archive.writestr("THANG 12/LOG1226045/1002_C26TVC_1576.pdf", b"%PDF-1.4 placeholder")
        archive.writestr("THANG 12/LOG1226045/CSHT LOG1226045.pdf", b"%PDF-1.4 second different placeholder")
    batch = process_intake_batch(
        [{"name": "ho_so_nhap_khau.zip", "content": archive_buffer.getvalue()}],
        api_key="",
        allow_ocr=False,
    )
    assert len(batch["files"]) == 3
    assert (batch["files"]["Mã lô LOG"] == "LOG1226045").sum() == 2
    assert (batch["files"]["Kết quả xử lý"] == "Chờ xác nhận OCR").sum() == 2
    assert any(batch["files"]["Kết quả xử lý"].str.contains("Đã mở ZIP"))


def test_batch_reads_excel_bank_statement_and_normalizes_without_manual_mapping():
    frame = pd.DataFrame([{
        "Ngày GD": "20/12/2026",
        "Phát sinh Nợ": "1.250.000",
        "Phát sinh Có": 0,
        "Diễn giải": "Thanh toan nha cung cap A",
        "Mã GD": "TX001",
        "Tên đơn vị": "Nha cung cap A",
    }])
    batch = process_intake_batch(
        [{"name": "LOG1226045/sao_ke.xlsx", "content": _xlsx_bytes(frame)}],
        allow_ocr=False,
    )
    assert len(batch["transactions"]) == 1
    assert batch["transactions"].iloc[0]["Chiều giao dịch"] == "debit"
    assert batch["transactions"].iloc[0]["Mã tham chiếu"] == "TX001"
    assert batch["transactions"].iloc[0]["Mã lô LOG"] == "LOG1226045"
    assert batch["files"].iloc[0]["Kết quả xử lý"].startswith("Đã đọc bảng giao dịch")


def test_batch_avoids_ocr_without_explicit_consent(monkeypatch):
    called = []
    monkeypatch.setattr(intake_workflow, "extract_document", lambda *args: called.append(args))
    batch = process_intake_batch(
        [{"name": "invoice.pdf", "content": b"%PDF-1.4 content"}],
        api_key="test-key",
        allow_ocr=False,
    )
    assert called == []
    assert batch["files"].iloc[0]["Kết quả xử lý"] == "Chờ xác nhận OCR"


def test_batch_ocr_respects_maximum_15_files(monkeypatch):
    calls = []
    def fake_extract(name, content, api_key, model):
        calls.append(name)
        return {
            "source_file": name,
            "document_type": "other",
            "document_confidence": 0.91,
            "document_summary": "Chứng từ mẫu",
            "warnings": [],
            "invoices": [],
            "transactions": [],
        }
    monkeypatch.setattr(intake_workflow, "extract_document", fake_extract)
    files = [{"name": f"doc_{i}.pdf", "content": f"%PDF {i}".encode()} for i in range(17)]
    batch = process_intake_batch(files, api_key="test-key", allow_ocr=True)
    assert len(calls) == 15
    assert batch["ocr_count"] == 15
    assert (batch["files"]["Kết quả xử lý"] == "Vượt giới hạn OCR").sum() == 2


def test_batch_deduplicates_identical_file_content():
    batch = process_intake_batch([
        {"name": "invoice_a.xml", "content": b"<Invoice><SHDon>123</SHDon></Invoice>"},
        {"name": "invoice_b.xml", "content": b"<Invoice><SHDon>123</SHDon></Invoice>"},
    ])
    assert batch["files"].iloc[1]["Kết quả xử lý"] == "Bỏ qua bản trùng trong cùng mã LOG"


def test_archive_rejects_path_traversal_and_never_extracts_files_to_disk():
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w") as archive:
        archive.writestr("../outside.pdf", b"%PDF-1.4 placeholder")
        archive.writestr("LOG1226045/valid.pdf", b"%PDF-1.4 placeholder")
    batch = process_intake_batch(
        [{"name": "archive.zip", "content": archive_buffer.getvalue()}],
        allow_ocr=False,
    )
    assert not batch["files"]["Tệp nguồn"].astype(str).str.contains("outside.pdf").any()
    assert (batch["files"]["Mã lô LOG"] == "LOG1226045").sum() == 1


def test_batch_enforces_total_upload_size_limit():
    with pytest.raises(ValueError, match="100 MB"):
        process_intake_batch([{"name": "large.pdf", "content": b"x" * (100 * 1024 * 1024 + 1)}])


def test_duplicate_content_in_different_log_lots_is_not_suppressed():
    same_pdf = b"%PDF-1.4 identical invoice copy"
    batch = process_intake_batch([
        {"name": "LOG1226045/invoice.pdf", "content": same_pdf},
        {"name": "LOG1226048/invoice.pdf", "content": same_pdf},
    ], allow_ocr=False)
    assert (batch["files"]["Kết quả xử lý"] == "Chờ xác nhận OCR").sum() == 2
