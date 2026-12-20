import io
import zipfile

import pandas as pd
import pytest

from business_workflows import (
    adapt_import_plan,
    allocate_import_costs,
    analyze_import_archive,
    build_misa_amis_handoff,
    reconcile_invoice_registers_with_suggestions,
)


def test_invoice_register_groups_tax_lines_and_suggests_wrong_invoice_number():
    bookkeeping = pd.DataFrame([
        {
            "Số hóa đơn": "1",
            "Ngày hóa đơn": "2026-10-14",
            "Tên người bán": "Nhà cung cấp A",
            "Mã số thuế người bán": "0101234567",
            "Giá trị HHDV mua vào chưa có thuế": 480000,
            "Thuế GTGT": 25263,
            "Tổng thanh toán": 505263,
        },
    ])
    invoice_register = pd.DataFrame([
        {
            "Số hóa đơn": "33060",
            "Ngày lập": "2026-10-14",
            "Tên người bán/Tên người xuất hàng": "Nhà cung cấp A",
            "MST người bán/MST người xuất hàng": "0101234567",
            "Tổng tiền chưa thuế": 480000,
            "Tổng tiền thuế": 25263,
            "Tổng tiền thanh toán": 505263,
        }
    ])
    result, counts = reconcile_invoice_registers_with_suggestions(
        bookkeeping, invoice_register, epsilon=2
    )
    assert len(result) == 1
    assert result.iloc[0]["Trạng thái"] == "Gợi ý sai số HĐ – cần xác nhận"
    assert result.iloc[0]["Số HĐ bảng kê"] == "1"
    assert result.iloc[0]["Số HĐ danh sách"] == "33060"
    assert counts["Gợi ý sai số HĐ – cần xác nhận"] == 1


def test_invoice_register_does_not_merge_tax_branches():
    bookkeeping = pd.DataFrame([{
        "Số hóa đơn": "54638",
        "Ngày hóa đơn": "2026-09-01",
        "Tên người bán": "Chi nhánh Hải Phòng",
        "Mã số thuế người bán": "0106536425-003",
        "Giá trị HHDV mua vào chưa có thuế": 1000000,
        "Thuế GTGT": 0,
    }])
    invoice_register = pd.DataFrame([{
        "Số hóa đơn": "54638",
        "Ngày lập": "01/09/2026",
        "Tên người bán/Tên người xuất hàng": "Chi nhánh Hưng Yên",
        "MST người bán/MST người xuất hàng": "0106536425-002",
        "Tổng tiền chưa thuế": 1000000,
        "Tổng tiền thuế": 0,
        "Tổng tiền thanh toán": 1000000,
    }])
    result, _ = reconcile_invoice_registers_with_suggestions(bookkeeping, invoice_register)
    assert result.iloc[0]["Trạng thái"] == "Nghi vấn sai MST/chi nhánh"


def test_invoice_register_supports_leading_zero_and_multiple_tax_lines():
    bookkeeping = pd.DataFrame([
        {"Số hóa đơn": "00015388", "Ngày hóa đơn": "2026-10-01", "Tên người bán": "Công ty A",
         "Mã số thuế người bán": "0101234567", "Giá trị HHDV mua vào chưa có thuế": 100000,
         "Thuế GTGT": 8000, "Tổng thanh toán": 163000},
        {"Số hóa đơn": "00015388", "Ngày hóa đơn": "2026-10-01", "Tên người bán": "Công ty A",
         "Mã số thuế người bán": "0101234567", "Giá trị HHDV mua vào chưa có thuế": 50000,
         "Thuế GTGT": 5000, "Tổng thanh toán": 163000},
    ])
    invoice_register = pd.DataFrame([{
        "Số hóa đơn": "15388", "Ngày lập": "01/10/2026", "Tên người bán/Tên người xuất hàng": "Công ty A",
        "MST người bán/MST người xuất hàng": "0101234567", "Tổng tiền chưa thuế": 150000,
        "Tổng tiền thuế": 13000, "Tổng tiền thanh toán": 163000,
    }])
    result, _ = reconcile_invoice_registers_with_suggestions(bookkeeping, invoice_register, epsilon=1)
    assert result.iloc[0]["Trạng thái"] == "Khớp hoàn toàn"
    assert result.iloc[0]["Số dòng thuế bảng kê"] == 2
    assert result.iloc[0]["Ngày bảng kê"] == "2026-10-01"


def test_import_archive_groups_files_by_log_folder():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("THANG 12/LOG1226045/1002_C26TVC_1576.pdf", b"%PDF-1.4 invalid-for-page-read")
        archive.writestr("THANG 12/LOG1226045/Hóa Đơn Điện Tử.pdf", b"%PDF-1.4 invalid-for-page-read")
        archive.writestr("THANG 12/LOG1226045/CSHT LOG1226045.pdf", b"%PDF-1.4 invalid-for-page-read")
        archive.writestr("THANG 12/LOG1226048/NÂNG LOG1226048.pdf", b"%PDF-1.4 invalid-for-page-read")
        archive.writestr("THANG 12/SOA ZHELU THANG 12.xls", b"placeholder")
    summary, detail = analyze_import_archive(buffer.getvalue())
    row = summary[summary["Mã lô LOG"] == "LOG1226045"].iloc[0]
    assert row["Số tệp"] == 3
    assert row["Tờ khai hải quan"] == 1
    assert row["Hóa đơn"] == 1
    assert row["Phí cơ sở hạ tầng/cảng"] == 1
    assert (detail["Mã lô LOG"] == "LOG1226048").sum() == 1
    assert (detail["Loại chứng từ gợi ý"] == "SOA/đối chiếu nhà cung cấp").sum() == 1


def test_import_plan_adapter_maps_planned_landed_cost_columns():
    frame = pd.DataFrame([{
        "Mặt hàng": "Máy A",
        "Số lượng": 2,
        "ĐVT": "Bộ",
        "Giá vốn hàng mua": 100000000,
        "Giá vốn gồm phí về đến kho": 105000000,
        "Phí DV hải quan dự kiến": 1000000,
        "Đơn giá VND": 50000000,
        "Tỷ giá": 26382,
        "Đơn giá USD": 1893.7,
    }])
    result, notes = adapt_import_plan(frame)
    assert result.iloc[0]["Giá trị hàng mua (VNĐ)"] == 100000000
    assert result.iloc[0]["Giá vốn dự kiến đến kho (VNĐ)"] == 105000000
    assert result.iloc[0]["Phí dịch vụ dự kiến (VNĐ)"] == 1000000
    assert result.iloc[0]["Mã lô LOG"] == ""
    assert not notes


def test_import_cost_allocation_respects_lot_and_excludes_unapproved_costs():
    items = pd.DataFrame([
        {"Mã lô LOG": "LOG01", "Mặt hàng": "Máy A", "Số lượng": 1,
         "Giá trị hàng mua (VNĐ)": 100, "Giá vốn dự kiến đến kho (VNĐ)": 120},
        {"Mã lô LOG": "LOG01", "Mặt hàng": "Máy B", "Số lượng": 3,
         "Giá trị hàng mua (VNĐ)": 300, "Giá vốn dự kiến đến kho (VNĐ)": 330},
        {"Mã lô LOG": "LOG02", "Mặt hàng": "Máy C", "Số lượng": 1,
         "Giá trị hàng mua (VNĐ)": 500, "Giá vốn dự kiến đến kho (VNĐ)": 510},
    ])
    costs = pd.DataFrame([
        {"Mã lô LOG": "LOG01", "Loại chi phí": "Vận chuyển", "Số tiền (VNĐ)": 40,
         "Tính vào giá vốn": True},
        {"Mã lô LOG": "LOG01", "Loại chi phí": "VAT đầu vào", "Số tiền (VNĐ)": 8,
         "Tính vào giá vốn": False},
    ])
    result, detail, excluded = allocate_import_costs(items, costs, basis="value")
    a = result[result["Mặt hàng"] == "Máy A"].iloc[0]
    b = result[result["Mặt hàng"] == "Máy B"].iloc[0]
    c = result[result["Mặt hàng"] == "Máy C"].iloc[0]
    assert a["Chi phí thực tế phân bổ (VNĐ)"] == 10
    assert b["Chi phí thực tế phân bổ (VNĐ)"] == 30
    assert c["Chi phí thực tế phân bổ (VNĐ)"] == 0
    assert len(detail) == 2
    assert len(excluded) == 1
    assert excluded.iloc[0]["Loại chi phí"] == "VAT đầu vào"


def test_cost_allocation_rejects_cost_for_unknown_lot():
    items = pd.DataFrame([{
        "Mã lô LOG": "LOG01", "Mặt hàng": "Máy A", "Số lượng": 1,
        "Giá trị hàng mua (VNĐ)": 100,
    }])
    costs = pd.DataFrame([{
        "Mã lô LOG": "LOG02", "Loại chi phí": "Vận chuyển", "Số tiền (VNĐ)": 10,
        "Tính vào giá vốn": True,
    }])
    with pytest.raises(ValueError, match="chưa có mặt hàng"):
        allocate_import_costs(items, costs)


def test_misa_amis_handoff_is_not_mislabeled_as_native_import():
    package = build_misa_amis_handoff()
    guide = " ".join(package["Huong_dan_AMIS"]["Hướng dẫn"].tolist()).lower()
    assert "không phải mẫu import chuẩn/native" in guide
    assert "misa amis" in guide


def test_cost_allocation_rounding_residual_goes_to_last_positive_weight():
    items = pd.DataFrame([
        {"Mã lô LOG": "LOG01", "Mặt hàng": "Máy A", "Số lượng": 1,
         "Giá trị hàng mua (VNĐ)": 1},
        {"Mã lô LOG": "LOG01", "Mặt hàng": "Máy B", "Số lượng": 0,
         "Giá trị hàng mua (VNĐ)": 0},
    ])
    costs = pd.DataFrame([{
        "Mã lô LOG": "LOG01", "Loại chi phí": "Vận chuyển",
        "Số tiền (VNĐ)": 10, "Tính vào giá vốn": True,
    }])
    result, detail, _ = allocate_import_costs(items, costs, basis="value")
    assert result.iloc[0]["Chi phí thực tế phân bổ (VNĐ)"] == 10
    assert result.iloc[1]["Chi phí thực tế phân bổ (VNĐ)"] == 0
    assert detail["Chi phí phân bổ (VNĐ)"].sum() == 10


def test_manual_allocation_rejects_negative_weight():
    items = pd.DataFrame([
        {"Mã lô LOG": "LOG01", "Mặt hàng": "Máy A", "Số lượng": 1,
         "Giá trị hàng mua (VNĐ)": 100, "Tỷ trọng phân bổ": -1},
        {"Mã lô LOG": "LOG01", "Mặt hàng": "Máy B", "Số lượng": 1,
         "Giá trị hàng mua (VNĐ)": 100, "Tỷ trọng phân bổ": 2},
    ])
    costs = pd.DataFrame([{
        "Mã lô LOG": "LOG01", "Loại chi phí": "Vận chuyển",
        "Số tiền (VNĐ)": 10, "Tính vào giá vốn": True,
    }])
    with pytest.raises(ValueError, match="không được âm"):
        allocate_import_costs(items, costs, basis="manual")
