from __future__ import annotations

import gc
import os
import time
from html import escape as html_escape
from datetime import date

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from core import aging_report, build_staging, cashflow_summary, excel_bytes, mask_sensitive, parse_invoice_upload, read_tabular_bytes, reconcile_bank
from accounting_extensions import advanced_pre_audit, build_executive_pnl, build_sepay_qr_url, map_staging_to_template, reconcile_payables
from auth_service import get_public_client, get_admin_client, restore_session, save_session, sign_in, current_subscription
from legal_rag import build_legal_index, retrieve_legal_context, answer_with_gemini, make_checklist_xlsx
from legal_storage import publish_legal_document, load_published_legal_documents
from sample_data import sample_workbook, sample_xml_zip, sample_legal_questions
from reports import management_report_pdf
from document_ai import extract_document, documents_to_dataframes, normalize_bank_statement, reconcile_invoice_registers, map_invoice_payments
from business_workflows import (adapt_import_plan, allocate_import_costs, analyze_import_archive, build_misa_amis_handoff, reconcile_invoice_registers_with_suggestions)
from intake_workflow import process_intake_batch

st.set_page_config(page_title="Trợ lý Kế toán SME", page_icon="🧾", layout="wide")
st.markdown("""
<style>
:root {
  --brand: #08764d;
  --brand-dark: #075b3c;
  --brand-soft: #eaf5ef;
  --ink: #172b3a;
  --muted: #536879;
  --line: #dce6eb;
  --page: #f5f8fa;
}
[data-testid="stAppViewContainer"] { background: var(--page); color: var(--ink); }
[data-testid="stHeader"] { background: rgba(245,248,250,.92); }
.main .block-container { max-width: 1480px; padding-top: 1.35rem; padding-bottom: 3rem; }
h1, h2, h3, h4 { color: #183447; letter-spacing: -.02em; }
h1 { font-weight: 780; }
h2, h3 { font-weight: 720; }
[data-testid="stCaptionContainer"], .stCaption { color: #536879 !important; }
[data-testid="stSidebar"] {
  background: #edf3f5; border-right: 1px solid #dfe7eb;
  min-width: 270px; max-width: 300px;
}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h3 { color: #174638; }
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] [data-testid="stCaptionContainer"],
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {
  color: #405b50 !important;
}
[data-testid="stMetric"] {
  background: #fff; border: 1px solid var(--line); border-radius: 14px;
  padding: 13px 15px; box-shadow: 0 2px 8px rgba(21,48,64,.035);
}
[data-testid="stMetricLabel"] { color: #536879; font-weight: 650; }
[data-testid="stMetricValue"] { color: #173d32; font-weight: 760; }

/* Buttons: every state has a deliberate foreground/background pair. */
.stButton > button, .stDownloadButton > button,
[data-testid="stBaseButton-secondary"] {
  min-height: 42px; border-radius: 11px; padding: 8px 16px;
  background: #ffffff !important; color: #174a37 !important;
  border: 1px solid #b9d0c4 !important; font-weight: 680 !important;
  opacity: 1 !important; transition: background .15s ease, border-color .15s ease;
}
.stButton > button *, .stDownloadButton > button *,
[data-testid="stBaseButton-secondary"] * {
  color: #174a37 !important; -webkit-text-fill-color: #174a37 !important;
}
.stButton > button:hover, .stDownloadButton > button:hover,
[data-testid="stBaseButton-secondary"]:hover {
  background: #eaf5ef !important; color: #075b3c !important;
  border-color: #78ae92 !important;
}
.stButton > button[kind="primary"], button[kind="primary"],
[data-testid="stBaseButton-primary"], [data-testid="stFormSubmitButton"] button {
  background: #08764d !important; color: #ffffff !important;
  border: 1px solid #08764d !important; font-weight: 750 !important;
  opacity: 1 !important; box-shadow: 0 3px 8px rgba(8,118,77,.14);
}
.stButton > button[kind="primary"] *, button[kind="primary"] *,
[data-testid="stBaseButton-primary"] *, [data-testid="stFormSubmitButton"] button * {
  color: #ffffff !important; -webkit-text-fill-color: #ffffff !important;
}
.stButton > button[kind="primary"]:hover, button[kind="primary"]:hover,
[data-testid="stBaseButton-primary"]:hover, [data-testid="stFormSubmitButton"] button:hover {
  background: #075b3c !important; border-color: #075b3c !important;
}
.stButton > button[kind="primary"]:disabled, button[kind="primary"]:disabled,
[data-testid="stBaseButton-primary"]:disabled {
  background: #e1ebe4 !important; color: #355747 !important;
  border-color: #bfd1c5 !important; opacity: 1 !important; box-shadow: none !important;
}
.stButton > button[kind="primary"]:disabled *,
button[kind="primary"]:disabled *, [data-testid="stBaseButton-primary"]:disabled * {
  color: #355747 !important; -webkit-text-fill-color: #355747 !important;
}

/* Upload controls and helper text. */
[data-testid="stFileUploader"] section {
  background: #fbfdfc; color: #304d40;
  border: 1.5px dashed #9bbda9; border-radius: 14px;
}
[data-testid="stFileUploader"] section *,
[data-testid="stFileUploader"] small {
  color: #405b50 !important; -webkit-text-fill-color: #405b50 !important;
}
[data-testid="stFileUploader"] button {
  background: #ffffff !important; color: #14553e !important;
  border: 1px solid #9dbfac !important; border-radius: 9px !important;
}
[data-testid="stFileUploader"] button * {
  color: #14553e !important; -webkit-text-fill-color: #14553e !important;
}
[data-testid="stFileUploader"] section:hover {
  border-color: var(--brand); background: #f2f9f5;
}

/* Status cards. These rules deliberately style BOTH the alert shell and its
   nested content, so a dark theme layer cannot leave dark text on a dark fill. */
[data-testid="stAlert"], [role="alert"], .stAlert {
  border-radius: 12px !important; border-width: 1px !important;
  background-color: #eaf3f8 !important; border-color: #bdd6e5 !important;
  color: #214e67 !important;
}
[data-testid="stAlert"] > div, [role="alert"] > div, .stAlert > div {
  background-color: transparent !important;
}
[data-testid="stAlert"] *, [role="alert"] *, .stAlert * {
  color: #214e67 !important; -webkit-text-fill-color: #214e67 !important;
  text-shadow: none !important; opacity: 1 !important;
  background-color: transparent !important;
}
[data-testid="stAlert"][aria-label="Warning"],
[data-testid="stAlert"][kind="warning"],
[data-testid="stAlert"]:has(svg[aria-label*="warning" i]),
[role="alert"][aria-label="Warning"] {
  background-color: #fff4d6 !important; border-color: #e4c46f !important;
  color: #63460a !important;
}
[data-testid="stAlert"][aria-label="Warning"] *,
[data-testid="stAlert"][kind="warning"] *,
[data-testid="stAlert"]:has(svg[aria-label*="warning" i]) *,
[role="alert"][aria-label="Warning"] * {
  color: #63460a !important; -webkit-text-fill-color: #63460a !important;
}
[data-testid="stAlert"][aria-label="Success"],
[data-testid="stAlert"][kind="success"],
[data-testid="stAlert"]:has(svg[aria-label*="success" i]),
[role="alert"][aria-label="Success"] {
  background-color: #e8f5eb !important; border-color: #abd1b4 !important;
  color: #1c5936 !important;
}
[data-testid="stAlert"][aria-label="Success"] *,
[data-testid="stAlert"][kind="success"] *,
[data-testid="stAlert"]:has(svg[aria-label*="success" i]) *,
[role="alert"][aria-label="Success"] * {
  color: #1c5936 !important; -webkit-text-fill-color: #1c5936 !important;
}
[data-testid="stAlert"][aria-label="Error"],
[data-testid="stAlert"][kind="error"],
[data-testid="stAlert"]:has(svg[aria-label*="error" i]),
[role="alert"][aria-label="Error"] {
  background-color: #fdecec !important; border-color: #e5b5b5 !important;
  color: #8b2525 !important;
}
[data-testid="stAlert"][aria-label="Error"] *,
[data-testid="stAlert"][kind="error"] *,
[data-testid="stAlert"]:has(svg[aria-label*="error" i]) *,
[role="alert"][aria-label="Error"] * {
  color: #8b2525 !important; -webkit-text-fill-color: #8b2525 !important;
}

/* Form controls: readable entered values, placeholders, labels and selections. */
[data-testid="stTextInput"] input,
[data-testid="stNumberInput"] input,
[data-testid="stDateInput"] input,
[data-testid="stTextArea"] textarea,
[data-baseweb="input"] input {
  color: #172b3a !important; -webkit-text-fill-color: #172b3a !important;
  background: #ffffff !important; border-radius: 9px;
}
[data-testid="stTextInput"] input::placeholder,
[data-testid="stTextArea"] textarea::placeholder,
[data-baseweb="input"] input::placeholder {
  color: #657786 !important; -webkit-text-fill-color: #657786 !important; opacity: 1 !important;
}
[data-testid="stSelectbox"] [data-baseweb="select"] *,
[data-testid="stMultiSelect"] [data-baseweb="select"] * {
  color: #203747 !important;
}
[data-testid="stCheckbox"] label, [data-testid="stCheckbox"] label *,
[data-testid="stRadio"] label, [data-testid="stRadio"] label *,
[data-testid="stSlider"] label {
  color: #304858 !important;
}
[data-testid="stSidebar"] [data-testid="stCheckbox"] label,
[data-testid="stSidebar"] [data-testid="stCheckbox"] label *,
[data-testid="stSidebar"] [data-testid="stRadio"] label,
[data-testid="stSidebar"] [data-testid="stRadio"] label * {
  color: #29473a !important;
}
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] {
  display: flex; flex-direction: column; gap: 6px;
}
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label {
  background: #f8fbf9; border: 1px solid #dbe8e0; border-radius: 10px;
  padding: 9px 11px; min-height: 42px; margin: 0;
  transition: background .15s ease, border-color .15s ease;
}
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:hover {
  background: #edf7f1; border-color: #9bc6ad;
}
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
  background: #e2f2e8; border: 1px solid #75b395; box-shadow: inset 3px 0 #08764d;
}
[data-testid="stSidebar"] [data-testid="stRadio"] input { accent-color: #08764d; }

/* Tables, expanders and section navigation. */
[data-testid="stDataFrame"], [data-testid="stTable"] {
  border: 1px solid var(--line); border-radius: 12px; overflow: hidden;
}
[data-testid="stExpander"] {
  background: #fff; border: 1px solid var(--line); border-radius: 12px; margin-bottom: 8px;
}
div[data-baseweb="input"] > div, div[data-baseweb="select"] > div,
[data-testid="stDateInput"] input, [data-testid="stNumberInput"] input { border-radius: 10px; }
.stTabs [data-baseweb="tab-list"] {
  gap: 7px; border-bottom: 1px solid #dce6e9; padding-bottom: 5px;
  overflow-x: auto; scrollbar-width: thin;
}
.stTabs [data-baseweb="tab"] {
  flex: 0 0 auto; min-height: 43px; padding: 0 14px; border-radius: 11px 11px 4px 4px;
  color: #526675; background: #edf2f4; font-weight: 650; border: 1px solid transparent;
}
.stTabs [data-baseweb="tab"]:hover { color: var(--brand-dark); background: #e5f1eb; }
.stTabs [data-baseweb="tab"][aria-selected="true"] {
  color: var(--brand-dark); background: #fff; border: 1px solid #cfe2d8;
  border-bottom: 3px solid var(--brand); font-weight: 760;
}

/* Custom guide and welcome panels use their own explicit high-contrast colors. */
.welcome-card {
  margin: .25rem 0 1.1rem; padding: 19px 21px; border-radius: 16px;
  background: linear-gradient(115deg,#e8f4ee 0%,#f8fbf9 58%,#edf5f8 100%);
  border: 1px solid #d6e7dd; box-shadow: 0 3px 12px rgba(21,48,64,.035);
}
.welcome-eyebrow { color: #08764d; font-size: .75rem; font-weight: 850; letter-spacing: .1em; }
.welcome-title { color: #183c32; font-size: 1.32rem; line-height: 1.35; font-weight: 800; margin: 4px 0 5px; }
.welcome-copy { color: #405b50; font-size: .94rem; margin: 0 0 13px; }
.welcome-flow { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 10px; }
.welcome-step {
  display: flex; align-items: center; gap: 9px; background: rgba(255,255,255,.9);
  color: #245744; border: 1px solid #d1e4d8; border-radius: 12px; padding: 9px 11px;
  font-size: .87rem; font-weight: 750;
}
.welcome-step .step-num {
  display: grid; place-items: center; width: 28px; height: 28px; flex: 0 0 28px;
  border-radius: 50%; background: #08764d; color: #fff; font-weight: 800;
}
.guide-card {
  margin: 0 0 1.15rem; padding: 17px 18px 16px; background: #ffffff;
  border: 1px solid #dce8e2; border-left: 4px solid #159466; border-radius: 14px;
  box-shadow: 0 3px 10px rgba(21,48,64,.035);
}
.guide-kicker { color: #08764d; font-size: .72rem; font-weight: 850; letter-spacing: .09em; margin-bottom: 6px; }
.guide-purpose { color: #203b4a; font-size: .98rem; font-weight: 680; line-height: 1.5; margin-bottom: 14px; }
.guide-visual-flow { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 12px; }
.guide-visual-step {
  position: relative; min-width: 0; background: #f8fbf9; border: 1px solid #e0ebe4;
  border-radius: 13px; padding: 13px 14px 14px;
}
.guide-visual-top { display: flex; align-items: center; gap: 10px; margin-bottom: 9px; }
.guide-visual-icon {
  width: 54px; height: 54px; flex: 0 0 54px; display: grid; place-items: center;
  border-radius: 14px; background: #e6f4eb; border: 1px solid #d0e8d9;
}
.guide-visual-icon svg { width: 43px; height: 43px; display: block; }
.guide-visual-number { color: #08764d; font-size: .73rem; font-weight: 850; letter-spacing: .06em; }
.guide-visual-title { color: #213f32; font-weight: 760; line-height: 1.3; }
.guide-visual-copy { color: #405b50; font-size: .88rem; line-height: 1.5; overflow-wrap: anywhere; }
.guide-result {
  margin-top: 12px; display: flex; align-items: flex-start; gap: 10px;
  background: #edf7f1; border: 1px solid #d8eade; border-radius: 11px;
  padding: 11px 13px; color: #285543; line-height: 1.5;
}
.guide-result strong { color: #17573a; white-space: nowrap; }
.guide-foot {
  color: #604919; background: #fff8e8; border: 1px solid #f0e4bf;
  border-radius: 9px; padding: 9px 11px; margin-top: 9px; font-size: .86rem; line-height: 1.5;
}
.guide-foot strong { color: #604919; }
@media (max-width: 900px) {
  .guide-visual-flow, .welcome-flow { grid-template-columns: 1fr; }
  [data-testid="stSidebar"] { min-width: 245px; }
}
@media (max-width: 760px) {
  .main .block-container { padding-left: 1rem; padding-right: 1rem; }
  .welcome-title { font-size: 1.18rem; }
}
</style>
""", unsafe_allow_html=True)
TTL_SECONDS = 600
PLAN_LABELS = {"internal": "Kế toán Nội bộ", "service": "Kế toán Dịch vụ"}

def upload_key(name):
    return f"{name}_{st.session_state.get('_upload_epoch',0)}"

def clear_data():
    # Keep authentication and increment uploader epoch so every uploaded file
    # widget is recreated empty on the next run.
    next_epoch = int(st.session_state.get("_upload_epoch",0)) + 1
    for key in list(st.session_state.keys()):
        if key not in {"auth_session", "_last_activity", "_upload_epoch"}:
            try:
                del st.session_state[key]
            except Exception:
                pass
    st.session_state["_upload_epoch"] = next_epoch
    gc.collect()

now = time.time()
if now - st.session_state.get("_last_activity", now) > TTL_SECONDS:
    clear_data()
    st.toast("Phiên làm việc đã quá 10 phút không hoạt động; dữ liệu tạm đã được xóa.", icon="🧹")
st.session_state["_last_activity"] = now

@st.fragment(run_every="30s")
def inactivity_guard():
    last = st.session_state.get("_last_activity",time.time())
    if time.time()-last > TTL_SECONDS:
        clear_data()
        st.session_state["_last_activity"] = time.time()
        st.session_state["_session_expired"] = True
        st.rerun()

inactivity_guard()
if st.session_state.pop("_session_expired",False):
    st.toast("Phiên đã hết hạn do không hoạt động; tệp và dữ liệu tạm đã được xóa.",icon="🧹")

def get_setting(name, default=""):
    value = os.getenv(name)
    if value:
        return value
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default

def read_upload(file, aliases=()):
    return read_tabular_bytes(file.name, file.getvalue(), aliases) if file else None


def download_sample_excel(label, module, key, sheet=None):
    sheets = sample_workbook(module)
    if sheet:
        sheets = {sheet: sheets[sheet]}
    st.download_button(label, data=excel_bytes(sheets),
        file_name=f"Du_lieu_mau_{module.upper()}_{(sheet or 'ALL').replace(' ','_')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=key, use_container_width=True,
        on_click=clear_data if st.session_state.get("clear_after_download", True) else None)

def download_sample_bytes(label, data, filename, mime, key):
    st.download_button(label, data=data, file_name=filename, mime=mime,
        key=key, use_container_width=True,
        on_click=clear_data if st.session_state.get("clear_after_download", True) else None)

def export(label, sheets, filename, key):
    premium = bool(st.session_state.get("active_subscription"))
    limited = {name: frame if premium else frame.head(50) for name,frame in sheets.items()}
    st.download_button(label, data=excel_bytes(limited), file_name=filename,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=key, use_container_width=True,
        on_click=clear_data if st.session_state.get("clear_after_download", True) else None)
    if not premium:
        st.caption("Tài khoản khách: file tải xuống giới hạn 50 dòng đầu mỗi sheet; thống kê trên màn hình vẫn tính toàn bộ dữ liệu.")

def export_bytes(label, data, filename, key):
    st.download_button(label, data=data, file_name=filename,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=key, use_container_width=True,
        on_click=clear_data if st.session_state.get("clear_after_download", True) else None)

def show_guide(purpose, steps, result, glossary=None, caution=None):
    """Visual, plain-language workflow guide for non-specialist staff."""
    icon_svg = [
        """<svg viewBox="0 0 64 64" aria-hidden="true">
          <path d="M17 8h22l9 9v36a4 4 0 0 1-4 4H17a4 4 0 0 1-4-4V12a4 4 0 0 1 4-4Z" fill="#fff" stroke="#16764e" stroke-width="2.8"/>
          <path d="M39 8v11h10M21 29h22M21 37h16" fill="none" stroke="#16764e" stroke-width="2.8" stroke-linecap="round"/>
          <path d="M32 47h18m-6-6 6 6-6 6" fill="none" stroke="#e28a27" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>""",
        """<svg viewBox="0 0 64 64" aria-hidden="true">
          <rect x="9" y="8" width="35" height="47" rx="5" fill="#fff" stroke="#16764e" stroke-width="2.8"/>
          <path d="M17 20h18M17 28h12M17 37h9" fill="none" stroke="#8aa99a" stroke-width="2.6" stroke-linecap="round"/>
          <circle cx="43" cy="42" r="11" fill="#eaf5ef" stroke="#16764e" stroke-width="2.8"/>
          <path d="m51 50 7 7" stroke="#e28a27" stroke-width="4" stroke-linecap="round"/>
          <path d="m38 42 4 4 7-8" fill="none" stroke="#16764e" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>""",
        """<svg viewBox="0 0 64 64" aria-hidden="true">
          <path d="M8 21h19l5 6h24v25a4 4 0 0 1-4 4H12a4 4 0 0 1-4-4V21Z" fill="#fff" stroke="#16764e" stroke-width="2.8" stroke-linejoin="round"/>
          <path d="M32 8v26m-9-9 9 9 9-9" fill="none" stroke="#e28a27" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>""",
    ]
    step_titles = ["Đưa dữ liệu vào", "Kiểm tra thông tin", "Nhận kết quả"]
    cards = []
    for index, step in enumerate(steps[:3]):
        cards.append(
            f'<div class="guide-visual-step">'
            f'<div class="guide-visual-top">'
            f'<div class="guide-visual-icon">{icon_svg[index]}</div>'
            f'<div><div class="guide-visual-number">BƯỚC 0{index + 1}</div>'
            f'<div class="guide-visual-title">{html_escape(step_titles[index])}</div></div>'
            f'</div><div class="guide-visual-copy">{html_escape(str(step))}</div></div>'
        )
    cards_html = "".join(cards)
    result_html = (
        f'<div class="guide-result"><strong>BẠN SẼ NHẬN ĐƯỢC</strong>'
        f'<span>{html_escape(str(result))}</span></div>'
    )
    glossary_html = (
        f'<div class="guide-foot"><strong>Giải thích dễ hiểu:</strong> {html_escape(str(glossary))}</div>'
        if glossary else ""
    )
    caution_html = (
        f'<div class="guide-foot"><strong>Lưu ý:</strong> {html_escape(str(caution))}</div>'
        if caution else ""
    )
    st.markdown(
        f'<div class="guide-card">'
        f'<div class="guide-kicker">HƯỚNG DẪN BẰNG HÌNH ẢNH · LÀM THEO 3 BƯỚC</div>'
        f'<div class="guide-purpose">{html_escape(str(purpose))}</div>'
        f'<div class="guide-visual-flow">{cards_html}</div>'
        f'{result_html}{glossary_html}{caution_html}</div>',
        unsafe_allow_html=True,
    )


@st.fragment(run_every="3s")
def payment_status_widget(client, payment_code):
    try:
        rows = client.table("payments").select("status,paid_at,plan,amount,expires_at").eq("payment_code",payment_code).limit(1).execute().data
        if not rows:
            st.caption("Đang chờ trạng thái đơn thanh toán…")
            return
        row = rows[0]
        if row["status"] == "paid":
            st.success(f"Thanh toán thành công · Gói {PLAN_LABELS.get(row['plan'],row['plan'])} đã được kích hoạt.")
            if st.session_state.get("payment_confirmed_for") != payment_code:
                st.session_state["payment_confirmed_for"] = payment_code
                st.rerun()
        elif row["status"] == "expired":
            st.warning("Đơn thanh toán đã hết hạn. Hãy tạo đơn mới.")
        elif row.get("expires_at") and pd.to_datetime(row["expires_at"],utc=True) <= pd.Timestamp.now(tz="UTC"):
            st.warning("Đơn đã hết thời gian hiệu lực; cron worker sẽ cập nhật trạng thái hết hạn. Hãy tạo đơn mới.")
        elif row["status"] == "rejected":
            st.error("Giao dịch chưa được xác nhận do sai số tiền hoặc thông tin đơn.")
        else:
            st.info("Đang chờ ngân hàng xác nhận thanh toán. Trạng thái tự cập nhật mỗi 3 giây.")
    except Exception as exc:
        st.caption(f"Chưa đọc được trạng thái thanh toán: {exc}")

client = get_public_client()
admin_client = get_admin_client()
current_user = restore_session(client) if client else None
if "legal_documents" not in st.session_state:
    try:
        st.session_state["legal_documents"] = load_published_legal_documents(admin_client) if admin_client else []
    except Exception:
        st.session_state["legal_documents"] = []
subscription = None
if client and current_user:
    try:
        subscription = current_subscription(client)
    except Exception as exc:
        st.session_state["subscription_error"] = str(exc)
st.session_state["active_subscription"] = subscription if subscription and subscription.get("expires_at") else None

st.title("🧾 Trợ lý Kế toán SME")
st.caption("Công cụ hỗ trợ xử lý chứng từ và kiểm soát dữ liệu — không thay thế phần mềm kế toán chính thức.")
st.markdown("""
<div class="welcome-card">
  <div class="welcome-eyebrow">BẮT ĐẦU TỪ ĐÂY</div>
  <div class="welcome-title">Bạn không cần giỏi kế toán để sử dụng các bước hỗ trợ</div>
  <div class="welcome-copy">Hãy đưa chứng từ vào, xem ứng dụng đọc được gì, kiểm tra những chỗ được đánh dấu và tải kết quả để kế toán phụ trách duyệt.</div>
  <div class="welcome-flow">
    <div class="welcome-step"><span class="step-num">1</span><span>Tải chứng từ</span></div>
    <div class="welcome-step"><span class="step-num">2</span><span>Kiểm tra kết quả</span></div>
    <div class="welcome-step"><span class="step-num">3</span><span>Tải file bàn giao</span></div>
  </div>
</div>
""", unsafe_allow_html=True)
if client is None:
    st.info("Chế độ dùng thử đang mở. Đăng nhập và thanh toán sẽ hoạt động sau khi cấu hình Supabase.")
elif current_user:
    plan = PLAN_LABELS.get(subscription.get("plan"), "Khách dùng thử") if subscription else "Khách dùng thử"
    st.success(f"Đang đăng nhập: {current_user.email or current_user.id} · {plan}")
else:
    st.info("Bạn đang dùng chế độ khách. Có thể xử lý dữ liệu thử và tải tối đa 50 dòng mỗi sheet.")

NAV_ITEMS = [
    "📥  Bắt đầu & tải chứng từ",
    "🏠  Tổng quan",
    "💳  Tiền vào & đối soát",
    "🧾  Hóa đơn & chứng từ",
    "📤  Chuẩn bị MISA AMIS",
    "⏰  Theo dõi công nợ",
    "🩺  Kiểm tra dữ liệu",
    "📊  Báo cáo",
    "⚖️  Hỏi đáp thuế",
    "👤  Tài khoản",
    "🤖  AI đọc chứng từ",
    "🚢  Hồ sơ nhập khẩu",
]

with st.sidebar:
    st.markdown("### 🧾 Trợ lý Kế toán")
    st.caption("MENU CHỨC NĂNG")
    selected_section = st.radio(
        "Chọn khu vực làm việc",
        options=NAV_ITEMS,
        index=0,
        label_visibility="collapsed",
        key="main_navigation",
    )
    st.divider()
    st.markdown("### Không gian làm việc")
    st.info("Tệp kế toán chỉ xử lý tạm trong bộ nhớ phiên; không ghi sổ kế toán vào database.")
    st.caption("Phiên tạm tự kiểm tra timeout sau 10 phút không hoạt động.")
    st.checkbox("Tự xóa file và dữ liệu tạm sau khi tải xuống",value=True,key="clear_after_download")
    if st.button("🧹 Xóa dữ liệu nghiệp vụ", use_container_width=True):
        clear_data()
        st.rerun()

if selected_section == NAV_ITEMS[0]:
    st.subheader("Bắt đầu: tải chứng từ và đọc tự động")
    show_guide(
        "Dùng chức năng này khi bạn có nhiều hóa đơn, sao kê hoặc hồ sơ giấy tờ và muốn đưa vào ứng dụng chỉ bằng một lần tải.",
        ["Kéo thả nhiều tệp hoặc một file ZIP vào ô tải chứng từ.", "Chỉ bật đồng ý OCR khi công ty cho phép gửi PDF/ảnh tới Google Gemini; XML, Excel và CSV được đọc ngay trên ứng dụng.", "Bấm nút đọc hồ sơ, xem lại các bảng nhận diện và sửa thông tin chưa đúng trước khi tải file kết quả."],
        "Danh mục chứng từ, dữ liệu hóa đơn, giao dịch và các bảng Excel/CSV đọc được. Đây là dữ liệu nháp để kiểm tra, chưa phải bút toán kế toán.",
        glossary="OCR là công nghệ máy đọc chữ từ ảnh/PDF. LOG là mã để gom chứng từ của một lô nhập khẩu.",
        caution="AI có thể đọc sai chữ hoặc số. Luôn mở chứng từ gốc để kiểm tra; chức năng này không tự ghi sổ."
    )
    st.caption("Tải nhiều tệp cùng lúc hoặc một ZIP. Ứng dụng tự phân loại sơ bộ và gom chứng từ theo mã lô LOG.")
    api_key = get_setting("GEMINI_API_KEY", "")
    model_name = get_setting("GEMINI_MODEL", "gemini-3.5-flash-lite")
    intake_uploads = st.file_uploader(
        "Kéo thả hoặc chọn nhiều tệp: PDF, ảnh, XML, Excel, CSV, ZIP",
        type=["pdf", "png", "jpg", "jpeg", "xml", "xlsx", "xls", "csv", "zip"],
        accept_multiple_files=True,
        key=upload_key("unified_intake_files"),
        help="Có thể chọn nhiều tệp cùng lúc, hoặc gom theo thư mục LOG rồi nén ZIP. Mỗi lượt tối đa 150 tệp sau khi mở ZIP và tổng dung lượng 100 MB."
    )
    st.warning(
        "Khi bật OCR, nội dung PDF/ảnh được gửi tới Google Gemini API. Chỉ bật khi tổ chức cho phép xử lý dữ liệu theo điều khoản của Google. "
        "Tệp XML/Excel/CSV được đọc cục bộ, không gửi sang Gemini. Không có tệp nào được lưu vào database hoặc ghi ra ổ đĩa."
    )
    allow_batch_ocr = st.checkbox(
        "Tôi đồng ý gửi riêng các tệp PDF/ảnh trong lô này tới Gemini để OCR.",
        value=False,
        key="unified_intake_ocr_consent"
    )
    if not api_key:
        st.caption("Chưa có GEMINI_API_KEY: vẫn đọc được XML/Excel/CSV và kiểm kê ZIP; OCR PDF/ảnh sẽ được đánh dấu chờ cấu hình.")
    if st.button(
        "⬇ Đọc file và tạo bản nháp",
        type="primary",
        disabled=not intake_uploads,
        use_container_width=True,
        key="run_unified_intake"
    ):
        try:
            payload = [{"name": uploaded.name, "content": uploaded.getvalue()} for uploaded in intake_uploads]
            with st.spinner("Đang mở ZIP, nhận diện bảng, đọc XML và OCR các PDF/ảnh đã được cho phép..."):
                batch = process_intake_batch(
                    payload,
                    api_key=api_key,
                    model=model_name,
                    allow_ocr=bool(allow_batch_ocr),
                )
            st.session_state["unified_intake_result"] = batch
            st.session_state["_unified_intake_version"] = int(st.session_state.get("_unified_intake_version", 0)) + 1
            st.success(
                f"Đã tiếp nhận {len(batch['files'])} mục. "
                f"OCR {batch['ocr_count']} PDF/ảnh; XML và bảng tính được xử lý cục bộ."
            )
        except Exception as exc:
            st.error(f"Không thể xử lý lô hồ sơ: {exc}")

    batch = st.session_state.get("unified_intake_result")
    if batch:
        files_df = batch.get("files", pd.DataFrame())
        invoices_df = batch.get("invoices", pd.DataFrame())
        transactions_df = batch.get("transactions", pd.DataFrame())
        pending_ocr = int(files_df["Kết quả xử lý"].eq("Chờ xác nhận OCR").sum()) if not files_df.empty else 0
        failures = int(files_df["Kết quả xử lý"].astype(str).str.contains("Lỗi|Không đọc được|vượt giới hạn|quá lớn", case=False, regex=True).sum()) if not files_df.empty else 0
        recognized = int(files_df["Kết quả xử lý"].astype(str).str.startswith(("Đã OCR", "Đã đọc", "Đã nhận diện")).sum()) if not files_df.empty else 0
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Tệp/đầu mục", len(files_df))
        c2.metric("Đã nhận diện/đọc", recognized)
        c3.metric("Chờ OCR", pending_ocr)
        c4.metric("Cần xử lý lại", failures)

        st.markdown("**Danh mục tệp tự nhận diện**")
        st.dataframe(files_df, use_container_width=True, hide_index=True)
        if pending_ocr:
            st.info("Có PDF/ảnh đang chờ OCR. Tick xác nhận ở trên và bấm “Đọc toàn bộ hồ sơ” để xử lý; các XML/Excel vẫn được đọc tự động.")

        version = int(st.session_state.get("_unified_intake_version", 1))
        st.divider()
        st.markdown("**Hóa đơn nhận diện được – chỉ sửa các trường AI đọc thiếu/sai**")
        if invoices_df is not None and not invoices_df.empty:
            edited_invoices = st.data_editor(
                invoices_df,
                use_container_width=True,
                hide_index=True,
                num_rows="dynamic",
                key=f"unified_intake_invoices_{version}",
            )
            st.session_state["unified_intake_edited_invoices"] = edited_invoices
        else:
            st.caption("Chưa nhận diện được hóa đơn trong lô này.")

        st.markdown("**Giao dịch ngân hàng/UNC nhận diện được**")
        if transactions_df is not None and not transactions_df.empty:
            edited_transactions = st.data_editor(
                transactions_df,
                use_container_width=True,
                hide_index=True,
                num_rows="dynamic",
                key=f"unified_intake_transactions_{version}",
            )
            st.session_state["unified_intake_edited_transactions"] = edited_transactions
        else:
            st.caption("Chưa nhận diện được giao dịch trong lô này.")

        for index, table in enumerate(batch.get("tables", []), start=1):
            with st.expander(f"{table['kind']} · {table['source']} · {len(table['frame'])} dòng"):
                st.dataframe(table["frame"].head(500), use_container_width=True, hide_index=True)
                if len(table["frame"]) > 500:
                    st.caption("Bản xem trước giới hạn 500 dòng; file xuất tổng hợp vẫn giữ toàn bộ dữ liệu đã đọc.")

        if st.button("Tạo bộ Excel kết quả từ lô hồ sơ", key=f"build_unified_intake_export_{version}"):
            sheets = {
                "Danh_muc_tap_tin": files_df,
                "Hoa_don": st.session_state.get("unified_intake_edited_invoices", invoices_df),
                "Giao_dich": st.session_state.get("unified_intake_edited_transactions", transactions_df),
            }
            if batch.get("ocr_summary") is not None and not batch["ocr_summary"].empty:
                sheets["Tom_tat_OCR"] = batch["ocr_summary"]
            for index, table in enumerate(batch.get("tables", []), start=1):
                sheets[f"Bang_{index}_{table['kind'][:18]}"] = table["frame"]
            st.session_state["unified_intake_export_bytes"] = excel_bytes(sheets)
        if st.session_state.get("unified_intake_export_bytes"):
            export_bytes(
                "⬇ Tải bộ kết quả đã rà soát",
                st.session_state["unified_intake_export_bytes"],
                "Ket_qua_tiep_nhan_ho_so.xlsx",
                "unified_intake_export",
            )
        st.caption(
            "Độ tin cậy OCR chỉ là chỉ báo để ưu tiên rà soát, không phải xác nhận tính hợp lệ hóa đơn/chữ ký số. "
            "Không tự tạo bút toán, không ghi sổ và không đồng bộ ngược vào MISA AMIS."
        )


if selected_section == NAV_ITEMS[1]:
    st.subheader("Tổng quan: nên làm theo thứ tự nào?")
    show_guide(
        "Đây là trang dành cho người mới. Hãy xử lý chứng từ trước, sau đó mới đối chiếu và chuẩn bị dữ liệu bàn giao cho kế toán.",
        ["Bước 1: vào “Bắt đầu · Tải chứng từ” để đưa hồ sơ vào.", "Bước 2: chọn chức năng đúng với việc cần làm: kiểm tra hóa đơn, so sánh tiền về, nhắc công nợ hoặc tính chi phí nhập khẩu.", "Bước 3: tải báo cáo và gửi kế toán phụ trách kiểm tra trên MISA AMIS."],
        "Một bộ dữ liệu đã được sắp xếp và các báo cáo hỗ trợ kiểm tra. MISA AMIS vẫn là sổ kế toán chính thức.",
        glossary="“Đối chiếu” nghĩa là so sánh hai nguồn dữ liệu để tìm phần khớp và phần chưa khớp."
    )
    a,b,c,d = st.columns(4)
    a.metric("Phân hệ","10"); b.metric("Định dạng","XLSX · CSV · XML · ZIP"); c.metric("Sổ kế toán chính thức","MISA AMIS"); d.metric("Timeout phiên","10 phút")
    st.markdown("""
    **Quy trình:** Tiếp nhận hồ sơ → đối chiếu hóa đơn/chứng từ → tập hợp chi phí nhập khẩu → chuẩn bị bộ kiểm soát → kế toán kiểm duyệt và thực hiện nghiệp vụ chính thức trên MISA AMIS.

    **Nguyên tắc hệ thống:** MISA AMIS vẫn là phần mềm kế toán chính thức và nơi ghi sổ. Trợ lý Kế toán chỉ hỗ trợ kiểm soát chứng từ, đối chiếu, tính toán quản trị và chuẩn bị dữ liệu; không tự hạch toán, không ghi sổ hoặc cập nhật ngược vào AMIS.
    """)
    sample = {
        "Sao_ke":pd.DataFrame([{"Ngày giao dịch":"03/11/2026","Số tiền ghi Có":1500000,"Số tiền ghi Nợ":0,"Nội dung giao dịch":"CTY ABC thanh toan HD001"}]),
        "Cong_no":pd.DataFrame([{"Mã khách hàng":"ABC","Tên khách hàng":"CTY ABC","Số hóa đơn":"HD001","Ngày hóa đơn":"01/10/2026","Số tiền phải thu":1500000,"Ngày đến hạn":"15/10/2026"}]),
        "Nhat_ky":pd.DataFrame([{"Ngày hạch toán":"03/11/2026","Tài khoản Nợ":"1121","Tài khoản Có":"131","Số tiền":1500000,"Diễn giải":"Thu tiền khách hàng"}])
    }
    export("⬇ Tải bộ file mẫu dùng thử",sample,"Bo_file_mau_TroLyKeToan.xlsx","demo")
    st.markdown("**Tài liệu tham khảo:**")
    st.markdown("- [Cơ sở dữ liệu quốc gia về văn bản pháp luật](https://vbpl.moj.gov.vn/)")

if selected_section == NAV_ITEMS[2]:
    st.subheader("So sánh tiền ngân hàng nhận với công nợ khách hàng")
    show_guide(
        "Dùng khi công ty nhận tiền khách hàng và cần biết khoản tiền đó có thể tương ứng với hóa đơn nào.",
        ["Tải file sao kê ngân hàng — nơi ghi các khoản tiền thực tế vào tài khoản.", "Tải file công nợ phải thu — danh sách khách hàng và số tiền họ còn phải trả.", "Bấm so sánh, xem các khoản đã khớp và đặc biệt kiểm tra nhóm “Chưa xác định”, rồi tải báo cáo."],
        "Danh sách giao dịch khớp một hóa đơn, khớp nhiều hóa đơn trong một lần chuyển tiền hoặc chưa tìm được hóa đơn phù hợp.",
        glossary="“Trả gộp” là khách hàng chuyển một khoản tiền để thanh toán nhiều hóa đơn cùng lúc.",
        caution="Kết quả ghép là gợi ý dựa trên tên đối tác và số tiền. Không dùng kết quả này làm xác nhận đã thu tiền nếu chưa kiểm tra."
    )
    sample_cols = st.columns(2)
    with sample_cols[0]: download_sample_excel("⬇ File mẫu sao kê", "fr01", "sample_fr01_bank", "Sao_ke")
    with sample_cols[1]: download_sample_excel("⬇ File mẫu công nợ", "fr01", "sample_fr01_ar", "Cong_no")
    left,right = st.columns(2)
    bank = left.file_uploader("1. Sao kê ngân hàng",["xlsx","xls","csv"],key=upload_key("bank"))
    ar = right.file_uploader("2. Danh sách công nợ phải thu",["xlsx","xls","csv"],key=upload_key("ar"))
    threshold = st.slider(
        "Mức độ giống tên khách hàng", 0.60, 1.00, 0.80, 0.01,
        help="Mức càng cao thì tên trong sao kê phải càng giống tên trong danh sách công nợ mới được gợi ý ghép."
    )
    epsilon = st.number_input(
        "Chênh lệch số tiền cho phép (VNĐ)", 0, 100000, 1000, 100,
        help="Ví dụ đặt 1.000 đồng nghĩa là khoản tiền có thể lệch tối đa 1.000 đồng khi hệ thống tìm hóa đơn phù hợp."
    )
    if st.button("🔎 So sánh sao kê với công nợ",type="primary",disabled=not(bank and ar)):
        try:
            bank_df = read_upload(bank,["Ngày giao dịch","Số tiền ghi Có","Nội dung giao dịch"])
            ar_df = read_upload(ar,["Tên khách hàng","Số hóa đơn","Số tiền phải thu"])
            matched,unmatched = reconcile_bank(bank_df,ar_df,threshold,int(epsilon))
            st.session_state["data_reconcile"] = matched
            st.session_state["data_unmatched_ar"] = unmatched
            st.session_state["data_outgoing"] = build_staging(bank_df,"99")
            st.success(f"Đã xử lý {len(matched)} giao dịch ghi Có và phân loại gợi ý các khoản ghi Nợ.")
        except Exception as exc:
            st.error(f"Không thể đối soát: {exc}")
    result = st.session_state.get("data_reconcile")
    if result is not None:
        a,b,c = st.columns(3)
        a.metric("Khớp 1-1",int((result["Kết quả"]=="Khớp 1-1").sum()))
        b.metric("Khớp trả gộp",int((result["Kết quả"]=="Khớp trả gộp (1-N)").sum()))
        c.metric("Chưa xác định",int((result["Kết quả"]=="Chưa xác định").sum()))
        for label in ["Khớp 1-1","Khớp trả gộp (1-N)","Chưa xác định"]:
            with st.expander(f"{label} · {int((result['Kết quả']==label).sum())}",expanded=label=="Chưa xác định"):
                st.dataframe(result[result["Kết quả"]==label],use_container_width=True,hide_index=True)
        st.markdown("**Hóa đơn còn chưa ghép**")
        st.dataframe(st.session_state["data_unmatched_ar"],use_container_width=True,hide_index=True)
        export("⬇ Tải kết quả đối soát",{"Ket_qua":result,"Hoa_don_chua_ghep":st.session_state["data_unmatched_ar"]},"Ket_qua_doi_soat.xlsx","reconcile_export")
        outgoing = st.session_state.get("data_outgoing")
        if outgoing is not None:
            with st.expander("Gợi ý phân loại các khoản tiền ra"):
                st.dataframe(outgoing[outgoing["Tiền chi"]>0],use_container_width=True,hide_index=True)
                st.caption("Định khoản chỉ là gợi ý theo từ khóa; chưa tự xác định VAT hoặc đối tượng hạch toán.")

if selected_section == NAV_ITEMS[3]:
    st.subheader("Kiểm tra hóa đơn và tìm khoản chi còn thiếu chứng từ")
    show_guide(
        "Dùng khi bạn muốn xem hóa đơn điện tử có thông tin cơ bản phù hợp không và khoản tiền đã chi có tìm được hóa đơn đi kèm không.",
        ["Nhập mã số thuế và tên doanh nghiệp của công ty.", "Tải file hóa đơn XML hoặc ZIP chứa nhiều hóa đơn; có thể tải thêm file sao kê/nhật ký thanh toán.", "Bấm kiểm tra, xem trạng thái từng hóa đơn và tải danh sách khoản chi cần bổ sung giấy tờ."],
        "Bảng hóa đơn được đọc và phân nhóm: đủ chứng từ, thanh toán một phần hoặc còn treo/chưa ghép được.",
        glossary="“Nợ chứng từ” là đã có khoản chi nhưng hồ sơ chứng minh như hóa đơn chưa được tìm thấy hoặc chưa ghép được.",
        caution="Ứng dụng chưa xác thực mật mã chữ ký số và chưa tra cứu trực tiếp trạng thái hóa đơn tại cơ quan Thuế."
    )
    sample_cols = st.columns(2)
    with sample_cols[0]: download_sample_bytes("⬇ ZIP hóa đơn XML mẫu", sample_xml_zip(), "HoaDon_XML_Mau.zip", "application/zip", "sample_fr02_xml")
    with sample_cols[1]: download_sample_excel("⬇ Nhật ký thanh toán mẫu", "fr02", "sample_fr02_payments", "Payment_Log")
    st.caption("MST người mua trong XML mẫu: 0109999999 · Tên người mua: Cong ty khach hang mau. Chữ ký trong file là placeholder, không phải chữ ký số hợp lệ.")
    tax = st.text_input("Mã số thuế doanh nghiệp",key="co_tax")
    company = st.text_input("Tên doanh nghiệp theo đăng ký",key="co_name")
    xml = st.file_uploader("Hóa đơn XML hoặc ZIP chứa nhiều XML",["xml","zip"],key=upload_key("xml"))
    pay = st.file_uploader("Nhật ký thanh toán / sao kê tiền ra (không bắt buộc)",["xlsx","xls","csv"],key=upload_key("payments"))
    if st.button("🧾 Kiểm tra hóa đơn và khoản chi",type="primary",disabled=not xml):
        try:
            invoices = parse_invoice_upload(xml.name,xml.getvalue(),tax,company)
            if pay:
                payment_df = read_upload(pay,["Số tiền ghi Nợ","Nội dung","Ngày giao dịch"])
                invoice_status,missing = reconcile_payables(invoices,payment_df)
                st.session_state["data_invoices"] = invoice_status
                st.session_state["data_missing_docs"] = missing
            else:
                st.session_state["data_invoices"] = invoices
                st.session_state["data_missing_docs"] = pd.DataFrame()
            st.success(f"Đã đọc {len(invoices)} hóa đơn.")
        except Exception as exc:
            st.error(f"Không thể kiểm tra hóa đơn: {exc}")
    invoices = st.session_state.get("data_invoices")
    if invoices is not None:
        st.markdown("**Danh sách hóa đơn và trạng thái chứng từ**")
        m1,m2,m3 = st.columns(3)
        m1.metric("Đủ chứng từ",int((invoices["Trạng thái chứng từ"]=="Đủ chứng từ").sum()) if "Trạng thái chứng từ" in invoices else 0)
        m2.metric("Thanh toán một phần",int((invoices["Trạng thái chứng từ"]=="Thanh toán một phần").sum()) if "Trạng thái chứng từ" in invoices else 0)
        m3.metric("Hóa đơn treo",int((invoices["Trạng thái chứng từ"]=="Hóa đơn treo").sum()) if "Trạng thái chứng từ" in invoices else 0)
        st.dataframe(invoices,use_container_width=True,hide_index=True)
        missing = st.session_state.get("data_missing_docs",pd.DataFrame())
        if not missing.empty:
            st.warning(f"Có {len(missing)} khoản chi chưa ghép được hóa đơn – cần rà soát nợ chứng từ.")
            st.dataframe(missing,use_container_width=True,hide_index=True)
        export("⬇ Tải báo cáo hóa đơn và nợ chứng từ",{"Hoa_don":invoices,"No_chung_tu":missing},"Bao_cao_hoa_don_no_chung_tu.xlsx","invoice_export")
    st.warning("Parser kiểm tra trường dữ liệu và dấu hiệu có cấu trúc chữ ký; chưa xác thực mật mã chữ ký số hoặc tra cứu trạng thái hóa đơn tại cơ quan Thuế.")

if selected_section == NAV_ITEMS[4]:
    st.subheader("Chuẩn bị dữ liệu để kế toán kiểm tra và đưa vào MISA AMIS")
    show_guide(
        "Dùng khi bạn đã có dữ liệu thu-chi hoặc kết quả đối chiếu và muốn sắp xếp thành file dễ kiểm tra, hoặc chuẩn bị theo mẫu Excel của MISA AMIS.",
        ["Tải file nhật ký thu-chi hoặc dữ liệu đã đối soát.", "Chọn chế độ kế toán theo hướng dẫn của kế toán phụ trách; nếu không chắc, không tự chọn mà hãy hỏi người phụ trách.", "Đọc và sửa các dòng dữ liệu, tạo báo cáo, hoặc tải đúng mẫu Excel từ MISA AMIS rồi mới ánh xạ dữ liệu."],
        "Báo cáo thu-chi và file dữ liệu đã chuẩn hóa; nếu có mẫu MISA AMIS phù hợp thì tạo thêm file theo đúng cấu trúc mẫu đó.",
        glossary="“Chuẩn hóa” là sắp xếp tên cột, ngày tháng và số tiền về cùng một cách trình bày để dễ kiểm tra.",
        caution="File của ứng dụng không tự ghi sổ và không thay thế file mẫu import chính thức. Chỉ kế toán có trách nhiệm mới quyết định import vào AMIS."
    )
    download_sample_excel("⬇ File mẫu dữ liệu trung gian", "fr03", "sample_fr03_staging", "Du_lieu_giao_dich")
    source = st.file_uploader("Tải nhật ký thu-chi / dữ liệu đã đối soát",["xlsx","xls","csv"],key=upload_key("staging_file"))
    standard = st.selectbox("Chế độ kế toán tham chiếu",["99","133","200-transition"],
        format_func=lambda x:{"99":"Thông tư 99/2025/TT-BTC (năm tài chính bắt đầu từ 2026)","133":"Thông tư 133/2016/TT-BTC (DN nhỏ và vừa đủ điều kiện)","200-transition":"TT200 – chỉ kỳ tài chính chuyển tiếp phù hợp"}[x])
    if st.button("Đọc và sắp xếp dữ liệu",disabled=not source):
        try:
            st.session_state["data_staging"] = build_staging(read_upload(source,["Ngày giao dịch","Tiền vào","Tiền ra","Nội dung"]),standard)
            st.session_state.pop("data_exports",None)
        except Exception as exc:
            st.error(str(exc))
    staging = st.session_state.get("data_staging")
    if staging is not None:
        edited = st.data_editor(staging,use_container_width=True,num_rows="dynamic",key="staging_editor")
        st.session_state["data_staging"] = edited
        if st.button("📦 Tạo file kết quả để kiểm tra",type="primary"):
            internal = edited.copy()
            importable = edited[~edited["Chưa đủ chứng từ"].fillna(False).astype(bool)].copy()
            st.session_state["data_exports"] = {"internal":internal,"import":importable}
        exports = st.session_state.get("data_exports")
        if exports:
            a,b = st.columns(2)
            with a:
                st.metric("Dòng báo cáo nội bộ",len(exports["internal"]))
                export("⬇ Báo cáo thu chi nội bộ",{"Bao_cao_thu_chi":exports["internal"]},"Bao_Cao_Thu_Chi_Noi_Bo.xlsx","internal_export")
            with b:
                st.metric("Dòng dữ liệu trung gian đủ chứng từ",len(exports["import"]))
                export("⬇ Dữ liệu trung gian",{"Du_lieu_ke_toan":exports["import"]},"Du_Lieu_Trung_Gian.xlsx","staging_export")
        st.divider()
        st.markdown("**Tạo file theo mẫu import chính thức**")
        st.caption("MISA AMIS là hệ thống ghi sổ chính thức. Tải mẫu Excel từ đúng phân hệ/phiên bản AMIS đang sử dụng; công cụ chỉ ánh xạ file theo mẫu được cung cấp để kế toán kiểm tra trước khi import.")
        target = st.selectbox("Loại chứng từ",["thu_tien_gui","chi_tien_gui","chuyen_tien_noi_bo"],format_func=lambda x:{"thu_tien_gui":"Thu tiền gửi","chi_tien_gui":"Chi tiền gửi","chuyen_tien_noi_bo":"Chuyển tiền nội bộ"}[x])
        if target == "chuyen_tien_noi_bo":
            st.caption("Trước khi xuất, sửa Loại chứng từ thành Chuyển tiền nội bộ và điền Tài khoản đi/Tài khoản đến trên từng dòng.")
        template = st.file_uploader("Tải mẫu Excel import từ MISA AMIS",["xlsx"],key=upload_key("accounting_template"))
        default_prefix = {"thu_tien_gui":"PTG","chi_tien_gui":"PCG","chuyen_tien_noi_bo":"CTNB"}[target]
        voucher_prefix = st.text_input("Tiền tố số chứng từ",value=default_prefix)
        voucher_start = st.number_input("Số thứ tự chứng từ bắt đầu (kiểm tra để tránh trùng)",min_value=1,value=1,step=1)
        if st.button("Ánh xạ dữ liệu vào file mẫu",disabled=not(template and voucher_prefix.strip())):
            try:
                rows_for_import = edited if st.session_state.get("active_subscription") else edited.head(50)
                mapped,missing_fields = map_staging_to_template(rows_for_import,template.getvalue(),target,voucher_prefix,int(voucher_start))
                st.session_state["result_mapped_template"] = mapped
                st.session_state["result_template_generated_premium"] = bool(st.session_state.get("active_subscription"))
                st.session_state["result_template_missing"] = missing_fields
                st.success("Đã tạo file trên cấu trúc mẫu được tải lên.")
            except Exception as exc:
                st.error(str(exc))
        if st.session_state.get("result_mapped_template") and not st.session_state.get("active_subscription") and st.session_state.get("result_template_generated_premium"):
            st.session_state.pop("result_mapped_template",None)
            st.session_state.pop("result_template_missing",None)
            st.session_state.pop("result_template_generated_premium",None)
        if st.session_state.get("result_mapped_template"):
            if not st.session_state.get("active_subscription"):
                st.caption("Gói khách: file import theo mẫu giới hạn 50 dòng đầu.")
            if st.session_state.get("result_template_missing"):
                st.warning("Một số cột mẫu chưa có dữ liệu ánh xạ: "+", ".join(st.session_state["result_template_missing"]))
            export_bytes("⬇ Tải file đã ánh xạ theo mẫu",st.session_state["result_mapped_template"],f"Import_{target}.xlsx","mapped_template_export")
    st.info("MISA AMIS vẫn là phần mềm kế toán chính thức. File trung gian không thay thế AMIS; chỉ import theo mẫu xuất từ đúng phân hệ/phiên bản AMIS sau khi kế toán kiểm tra. Không có chức năng tự động ghi sổ hoặc đồng bộ ngược vào AMIS.")

if selected_section == NAV_ITEMS[5]:
    st.subheader("Theo dõi khoản khách hàng còn nợ và khoản sắp đến hạn")
    show_guide(
        "Dùng khi công ty muốn biết khách hàng nào sắp đến hạn trả tiền, ai đang trả chậm hoặc khoản nào cần nhắc.",
        ["Tải danh sách công nợ có tên khách hàng, số tiền và ngày phải thanh toán.", "Bấm tính thời gian còn/quá hạn và xem nhóm được phân loại.", "Mở từng dòng để lấy mẫu tin nhắn nhắc khách hàng, nhà cung cấp hoặc nhân viên; sửa nội dung trước khi gửi."],
        "Bảng các khoản sắp đến hạn, chưa đến hạn hoặc đã quá hạn, kèm mẫu tin nhắn nhắc việc.",
        glossary="“Tuổi nợ” là số ngày còn lại đến hạn thanh toán hoặc số ngày đã trễ hạn."
    )
    download_sample_excel("⬇ File mẫu công nợ và ngày đến hạn", "fr04", "sample_fr04_aging", "Cong_no")
    f = st.file_uploader("Danh sách công nợ có ngày đến hạn",["xlsx","xls","csv"],key=upload_key("aging_file"))
    if st.button("Tính thời gian còn/quá hạn",disabled=not f):
        try:
            st.session_state["data_aging"] = aging_report(read_upload(f,["Ngày đến hạn","Tên khách hàng","Số tiền"]))
        except Exception as exc:
            st.error(str(exc))
    aging = st.session_state.get("data_aging")
    if aging is not None:
        counts = aging["Mức độ"].value_counts()
        cols = st.columns(4)
        for col,label in zip(cols,["Sắp đến hạn","Quá hạn nhẹ","Quá hạn nghiêm trọng","Chưa đến hạn"]):
            col.metric(label,int(counts.get(label,0)))
        st.dataframe(aging[["Đối tác","Số hóa đơn","Số tiền","Ngày đến hạn chuẩn","Số ngày quá hạn","Mức độ"]],use_container_width=True,hide_index=True)
        for i,row in aging.iterrows():
            with st.expander(f"{row['Đối tác']} · {row['Mức độ']} · {row['Số tiền']:,.0f} VNĐ"):
                st.text_area("Tin nhắn nhắc khách trả công nợ",row["Tin nhắn nhắc công nợ"],key=f"ar_{i}")
                st.text_area("Tin nhắn yêu cầu nhà cung cấp gửi hóa đơn",row["Tin nhắn yêu cầu hóa đơn"],key=f"ap_{i}")
                st.text_area("Tin nhắn nhắc nhân viên hoàn ứng",row["Tin nhắn nhắc hoàn ứng"],key=f"staff_{i}")
        export("⬇ Tải báo cáo tuổi nợ",{"Tuoi_no":aging},"Bao_cao_tuoi_no.xlsx","aging_export")

if selected_section == NAV_ITEMS[6]:
    st.subheader("Rà soát dữ liệu trước khi gửi kế toán hoặc làm báo cáo thuế")
    show_guide(
        "Dùng khi đã có sổ kế toán và muốn quét nhanh một số lỗi thường gặp trước khi chốt kỳ.",
        ["Tải sổ Nhật ký chung; nếu có, tải thêm Bảng cân đối phát sinh và bảng kê hóa đơn.", "Nhập số dư đầu kỳ/ngưỡng rà soát nếu kế toán phụ trách đã hướng dẫn; chọn ngày cuối kỳ cần kiểm tra.", "Bấm kiểm tra và mở từng cảnh báo để người có chuyên môn xác minh."],
        "Danh sách dấu hiệu bất thường như thiếu dữ liệu, số liệu lệch hoặc khoản cần xem lại.",
        glossary="“Nhật ký chung” là danh sách các nghiệp vụ đã ghi vào sổ. “Bảng cân đối phát sinh” là bảng tổng hợp số phát sinh theo từng tài khoản.",
        caution="Đây là cảnh báo hỗ trợ, không phải kết luận vi phạm thuế hay xác nhận báo cáo đã đúng."
    )
    sample_cols = st.columns(3)
    with sample_cols[0]: download_sample_excel("⬇ Nhật ký chung mẫu", "fr05", "sample_fr05_journal", "Nhat_ky_chung")
    with sample_cols[1]: download_sample_excel("⬇ Bảng cân đối mẫu", "fr05", "sample_fr05_tb", "Trial_Balance")
    with sample_cols[2]: download_sample_excel("⬇ Bảng kê VAT mẫu", "fr05", "sample_fr05_vat", "Bang_ke_VAT")
    journal = st.file_uploader("Sổ Nhật ký chung",["xlsx","xls","csv"],key=upload_key("journal"))
    tb = st.file_uploader("Bảng cân đối phát sinh / Trial Balance",["xlsx","xls","csv"],key=upload_key("trial_balance"))
    register = st.file_uploader("Bảng kê hóa đơn mua vào/bán ra",["xlsx","xls","csv"],key=upload_key("register"))
    opening = st.number_input(
        "Số tiền mặt còn lại đầu kỳ (VNĐ)", min_value=0.0, step=100000.0,
        help="Nhập số dư tiền mặt đầu kỳ theo sổ kế toán. Hãy hỏi kế toán phụ trách nếu chưa rõ số liệu."
    )
    cash_threshold = st.number_input(
        "Mức tiền mặt cần đưa vào danh sách rà soát (VNĐ)", min_value=0, value=0, step=1000000,
        help="Để 0 nếu chưa được giao ngưỡng cụ thể. Đây chỉ là tiêu chí lọc để kiểm tra thêm, không tự kết luận vi phạm."
    )
    period_end = st.date_input("Ngày cuối cùng cần kiểm tra", value=date.today(), help="Chọn ngày kết thúc tháng/quý mà bạn muốn rà soát.")
    if st.button("🩺 Kiểm tra dữ liệu kế toán",type="primary",disabled=not journal):
        try:
            j = read_upload(journal,["Ngày hạch toán","Tài khoản Nợ","Tài khoản Có","Số tiền"])
            tb_df = read_upload(tb,["Tài khoản","Tổng phát sinh Nợ","Tổng phát sinh Có"]) if tb else None
            reg = read_upload(register,["Tiền thuế","Thuế GTGT"]) if register else None
            st.session_state["data_audit"] = advanced_pre_audit(j,tb_df,reg,opening,period_end,int(cash_threshold) if cash_threshold else None)
        except Exception as exc:
            st.error(str(exc))
    audit = st.session_state.get("data_audit")
    if audit is not None:
        if audit.empty:
            st.success("Không phát hiện cảnh báo theo các quy tắc hiện có.")
        else:
            st.warning(f"Có {len(audit)} dòng cảnh báo cần rà soát.")
            st.dataframe(audit,use_container_width=True,hide_index=True)
        export("⬇ Tải báo cáo Pre-audit",{"Canh_bao":audit},"Bao_cao_Pre_Audit.xlsx","audit_export")
    st.caption("Các quy tắc là cảnh báo sơ bộ, không tự kết luận vi phạm thuế. Ngưỡng/điều kiện thanh toán không dùng tiền mặt phải xét theo văn bản, kỳ và loại thuế áp dụng.")

if selected_section == NAV_ITEMS[7]:
    st.subheader("Xem nhanh tiền vào, tiền ra và kết quả kinh doanh ước tính")
    show_guide(
        "Dùng khi chủ doanh nghiệp hoặc người quản lý muốn xem tình hình thu-chi và công nợ mà không phải tự tổng hợp từng dòng.",
        ["Tải sao kê thu-chi và nhập số dư đầu kỳ để xem tổng tiền vào, tiền ra.", "Muốn xem lãi/lỗ ước tính, tải thêm sổ chi tiết hoặc Nhật ký chung.", "Có thể tải thêm công nợ phải thu/phải trả để xem các đối tác có số dư lớn."],
        "Bảng tổng hợp dòng tiền, báo cáo lãi/lỗ ước tính và danh sách công nợ cần chú ý.",
        glossary="P&L là viết tắt của báo cáo lãi và lỗ. Báo cáo ở đây chỉ là ước tính phục vụ quản trị, không phải báo cáo tài chính đã chốt.",
        caution="Kết quả phụ thuộc dữ liệu đầu vào và cách phân loại tài khoản; kế toán cần rà soát trước khi dùng."
    )
    sample_cols = st.columns(4)
    with sample_cols[0]: download_sample_excel("⬇ Sao kê mẫu", "fr06", "sample_fr06_cash", "Sao_ke")
    with sample_cols[1]: download_sample_excel("⬇ Sổ chi tiết mẫu", "fr06", "sample_fr06_gl", "So_chi_tiet")
    with sample_cols[2]: download_sample_excel("⬇ Phải thu mẫu", "fr06", "sample_fr06_ar", "Phai_thu")
    with sample_cols[3]: download_sample_excel("⬇ Phải trả mẫu", "fr06", "sample_fr06_ap", "Phai_tra")
    cash_file = st.file_uploader("Sao kê thu-chi ngày/tháng",["xlsx","xls","csv"],key=upload_key("report_cash"))
    opening = st.number_input("Số dư đầu kỳ tiền gửi/quỹ (VNĐ)",min_value=0.0,step=100000.0,key="report_opening")
    if st.button("Tính tổng tiền vào và tiền ra",disabled=not cash_file):
        try:
            st.session_state["data_cashflow"] = cashflow_summary(read_upload(cash_file,["Số tiền ghi Có","Số tiền ghi Nợ","Tiền vào","Tiền ra"]),opening)
        except Exception as exc:
            st.error(str(exc))
    summary = st.session_state.get("data_cashflow")
    if summary:
        a,b,c,d = st.columns(4)
        a.metric("Tổng thu",f"{summary['Tổng thu']:,.0f} đ")
        b.metric("Tổng chi",f"{summary['Tổng chi']:,.0f} đ")
        c.metric("Dòng tiền thuần",f"{summary['Dòng tiền thuần']:,.0f} đ")
        d.metric("Tồn cuối kỳ",f"{summary['Tồn cuối kỳ']:,.0f} đ")
        message = (f"📊 BÁO CÁO DÒNG TIỀN\n💰 Tồn đầu kỳ: {summary['Tồn đầu kỳ']:,.0f} VNĐ\n📥 Tổng thu: {summary['Tổng thu']:,.0f} VNĐ\n📤 Tổng chi: {summary['Tổng chi']:,.0f} VNĐ\n📈 Dòng tiền thuần: {summary['Dòng tiền thuần']:,.0f} VNĐ\n🏦 Tồn cuối kỳ: {summary['Tồn cuối kỳ']:,.0f} VNĐ")
        st.text_area("Nội dung gửi Zalo cho Giám đốc",message,height=170)
        export("⬇ Tải báo cáo dòng tiền",{"Tong_hop":pd.DataFrame([summary])},"Bao_cao_dong_tien.xlsx","cashflow_export")
    st.divider()
    st.markdown("**Báo cáo lãi lỗ tháng (P&L ước tính)**")
    gl = st.file_uploader("Sổ chi tiết / Nhật ký chung có ngày, tài khoản Nợ, Có và số tiền",["xlsx","xls","csv"],key=upload_key("pnl_gl"))
    pnl_start = st.date_input("Từ ngày",value=date.today().replace(day=1),key="pnl_start")
    pnl_end = st.date_input("Đến ngày",value=date.today(),key="pnl_end")
    ar_file = st.file_uploader("Bảng công nợ phải thu (không bắt buộc)",["xlsx","xls","csv"],key=upload_key("pnl_ar"))
    ap_file = st.file_uploader("Bảng công nợ phải trả (không bắt buộc)",["xlsx","xls","csv"],key=upload_key("pnl_ap"))
    if st.button("Lập P&L và Top 5 công nợ",disabled=not gl):
        try:
            journal_df = read_upload(gl,["Tài khoản Nợ","Tài khoản Có","Số tiền"])
            ar_df = read_upload(ar_file,["Tên khách hàng","Còn phải thu"]) if ar_file else None
            ap_df = read_upload(ap_file,["Tên nhà cung cấp","Còn phải trả"]) if ap_file else None
            st.session_state["data_pnl"] = build_executive_pnl(journal_df,ar_df,ap_df,pnl_start,pnl_end)
        except Exception as exc:
            st.error(str(exc))
    pnl = st.session_state.get("data_pnl")
    if pnl:
        a,b,c = st.columns(3)
        a.metric("Doanh thu thuần",f"{pnl['Doanh thu thuần']:,.0f} đ")
        b.metric("Giá vốn",f"{pnl['Giá vốn']:,.0f} đ")
        c.metric("Lợi nhuận ước tính",f"{pnl['Lợi nhuận ước tính']:,.0f} đ")
        st.dataframe(pd.DataFrame([{"Chỉ tiêu":k,"Giá trị":v} for k,v in pnl.items() if isinstance(v,(int,float))]),use_container_width=True,hide_index=True)
        left,right = st.columns(2)
        with left:
            st.markdown("**Top 5 phải thu**")
            st.dataframe(pd.DataFrame(pnl["Top 5 phải thu"]),use_container_width=True,hide_index=True)
        with right:
            st.markdown("**Top 5 phải trả**")
            st.dataframe(pd.DataFrame(pnl["Top 5 phải trả"]),use_container_width=True,hide_index=True)
        st.caption(pnl["Ghi chú"])
        export("⬇ Tải báo cáo P&L",{"P&L":pd.DataFrame([{"Chỉ tiêu":k,"Giá trị":v} for k,v in pnl.items() if isinstance(v,(int,float))]),"Top_phai_thu":pd.DataFrame(pnl["Top 5 phải thu"]),"Top_phai_tra":pd.DataFrame(pnl["Top 5 phải trả"])},"Bao_cao_PnL_Quan_Tri.xlsx","pnl_export")

        if summary:
            try:
                pdf_data = management_report_pdf(summary,pnl)
                download_sample_bytes("⬇ Tải Dashboard quản trị 1 trang (PDF)",pdf_data,
                    "Dashboard_Quan_Tri_Dong_Tien.pdf","application/pdf","cashflow_pdf_export")
            except Exception as exc:
                st.warning(f"Chưa tạo được PDF dashboard: {exc}")

if selected_section == NAV_ITEMS[8]:
    st.subheader("Hỏi đáp nghiệp vụ và tra cứu căn cứ thuế")
    show_guide(
        "Dùng khi cần tìm hiểu một câu hỏi về thuế/kế toán và muốn ứng dụng tìm đoạn văn bản pháp luật đã được nạp vào kho.",
        ["Nhập câu hỏi cụ thể, ví dụ: chứng từ nào cần lưu cho khoản chi này?", "Bấm tra cứu và đọc câu trả lời cùng phần trích dẫn văn bản ở bên dưới.", "Mở nguồn được trích để kiểm tra điều khoản, ngày hiệu lực và trường hợp áp dụng."],
        "Câu trả lời dựa trên tài liệu hiện có trong kho, kèm đoạn nguồn để người dùng tự đối chiếu.",
        glossary="Kho văn bản là tập hợp tài liệu pháp luật do quản trị viên tải lên và xác nhận thông tin hiệu lực.",
        caution="Nếu kho chưa có văn bản phù hợp, kết quả có thể không đủ căn cứ. Không coi câu trả lời AI là ý kiến tư vấn chính thức."
    )
    download_sample_bytes("⬇ Tải câu hỏi mẫu", sample_legal_questions(), "Cau_hoi_mau_co_van_thue.txt", "text/plain; charset=utf-8", "sample_fr07_questions")
    st.warning("Chỉ tài liệu có metadata hiệu lực và được người quản trị xác nhận mới được tìm kiếm. Hệ thống không tự xác minh hiệu lực của file tải lên.")
    st.caption("Câu hỏi được gửi tới Gemini API nếu đã cấu hình. Dù hệ thống tự che một số chuỗi định danh, hãy tự bỏ tên khách hàng, số hợp đồng, địa chỉ và dữ liệu mật. Free Tier có thể sử dụng nội dung gửi lên để cải thiện sản phẩm.")
    legal_admin_ids = {x.strip() for x in get_setting("LEGAL_ADMIN_USER_IDS","").split(",") if x.strip()}
    is_legal_admin = bool(current_user and current_user.id in legal_admin_ids)
    if is_legal_admin:
      with st.expander("Nạp văn bản pháp luật chính thức vào kho dùng chung"):
        legal_file = st.file_uploader("PDF có text / DOCX / TXT / MD",["pdf","docx","txt","md"],key=upload_key("legal_file"))
        number = st.text_input("Số hiệu văn bản",key="legal_number")
        title = st.text_input("Tên văn bản",key="legal_title")
        article = st.text_input("Điều/khoản (nếu biết)",key="legal_article")
        effective_from = st.date_input("Ngày hiệu lực từ",value=date(2026,1,1),key="legal_from")
        effective_to = st.date_input("Ngày hết hiệu lực (để trống nếu chưa xác định)",value=None,key="legal_to")
        status = st.selectbox("Trạng thái do người quản trị xác nhận",["Chưa xác minh","Còn hiệu lực","Hết hiệu lực"])
        source_url = st.text_input("URL nguồn chính thức")
        if st.button("Xuất bản văn bản vào kho dùng chung",disabled=not(legal_file and number and title and source_url)):
            if not admin_client:
                st.error("Cần cấu hình SUPABASE_SECRET_KEY ở phía server và chạy schema.sql để lưu kho văn bản dùng chung.")
            else:
                try:
                    metadata={"number":number,"title":title,"article":article,"effective_from":effective_from.isoformat(),"effective_to":effective_to.isoformat() if effective_to else None,"status":status,"source_url":source_url}
                    publish_legal_document(admin_client,legal_file.name,legal_file.getvalue(),metadata,current_user.id)
                    st.session_state["legal_documents"] = load_published_legal_documents(admin_client)
                    st.success(f"Đã xuất bản {number} vào kho pháp lý dùng chung.")
                except Exception as exc:
                    st.error(f"Không xuất bản được văn bản: {exc}")
    else:
        st.info("Nạp văn bản vào kho chỉ dành cho tài khoản quản trị được cấu hình trong LEGAL_ADMIN_USER_IDS.")
    docs = st.session_state.get("legal_documents",[])
    legal_index = []
    if docs:
        try:
            legal_index = build_legal_index(docs)
            st.caption(f"Đã nạp {len(docs)} văn bản từ kho pháp lý dùng chung; {len(legal_index)} đoạn đủ điều kiện tìm kiếm theo metadata.")
        except Exception as exc:
            st.error(f"Không tạo được kho tra cứu: {exc}")
    question = st.text_area("Câu hỏi nghiệp vụ kế toán/thuế",placeholder="Ví dụ: Hồ sơ cần có khi thanh toán chi phí vận chuyển?")
    if st.button("Tra cứu căn cứ pháp lý",type="primary",disabled=not question.strip()):
        masked_question = mask_sensitive(question)
        matches = retrieve_legal_context(legal_index,masked_question,5)
        st.session_state["result_legal_matches"] = matches
        api_key = get_setting("GEMINI_API_KEY","")
        if matches and api_key:
            try:
                st.session_state["result_legal_answer"] = answer_with_gemini(
                    masked_question, matches, api_key, get_setting("GEMINI_MODEL","gemini-3.5-flash-lite")
                )
            except Exception as exc:
                st.session_state["result_legal_answer"] = f"Không gọi được Gemini: {exc}. Chỉ hiển thị trích đoạn nguồn."
        elif not matches:
            st.session_state["result_legal_answer"] = "Không tìm thấy căn cứ phù hợp trong kho tài liệu đã nạp. Chưa thể kết luận."
        else:
            st.session_state["result_legal_answer"] = "Chưa cấu hình GEMINI_API_KEY. Chỉ hiển thị trích đoạn để người dùng tự đối chiếu, không tự tạo kết luận."
    answer = st.session_state.get("result_legal_answer")
    matches = st.session_state.get("result_legal_matches",[])
    if answer:
        st.markdown("**Kết quả tra cứu**")
        st.write(answer)
        if matches:
            st.markdown("**Đoạn nguồn được truy xuất**")
            for i,item in enumerate(matches,1):
                with st.expander(f"[{i}] {item['number']} · {item['title']} · {item['chunk_id']}"):
                    st.write(item["text"])
                    st.caption(f"Hiệu lực từ {item['effective_from']} · Điểm tương đồng {item['score']:.3f}")
                    st.link_button("Mở văn bản nguồn",item["source_url"])
            checklist = make_checklist_xlsx(question,answer,matches)
            export_bytes("⬇ Tải Phiếu Checklist Chứng từ / Căn cứ pháp lý",checklist,"Phieu_Checklist_Chung_Tu.xlsx","legal_checklist")
    st.markdown("**Danh mục văn bản tham chiếu đã rà soát sơ bộ**")
    st.markdown("- [Thông tư 99/2025/TT-BTC – hiệu lực từ 01/01/2026](https://vbpl.moj.gov.vn/bocongthuong/Pages/vbpq-van-ban-goc.aspx?ItemID=187356)")
    st.markdown("- [Thông tư 133/2016/TT-BTC – chế độ kế toán doanh nghiệp nhỏ và vừa](https://vanban.chinhphu.vn/default.aspx?docid=186679&hiddenHeaderFooter=1&pageid=27160)")
    st.markdown("- [Nghị định 254/2026/NĐ-CP – hóa đơn điện tử, hiệu lực từ 01/07/2026](https://vanban.chinhphu.vn/?docid=218689&pageid=27160&typegroupid=4)")
    st.markdown("- [Luật Quản lý thuế 108/2025/QH15 – hiệu lực từ 01/07/2026](https://vanban.chinhphu.vn/?docid=216541&orggroupid=1&pageid=27160)")
    st.markdown("- [Nghị định 252/2026/NĐ-CP – hướng dẫn Luật Quản lý thuế](https://vanban.chinhphu.vn/?docid=218690&orggroupid=2&pageid=27160)")
    st.markdown("- [Thông tư 91/2026/TT-BTC – hướng dẫn hóa đơn điện tử](https://vanban.chinhphu.vn/?docid=219006&pageid=27160)")
    st.markdown("- [Luật Thuế TNDN 67/2025/QH15](https://vanban.chinhphu.vn/?classid=1&docid=214607&pageid=27160&typ=)")
    st.markdown("- [Luật 09/2026/QH16 – sửa đổi các luật thuế](https://vanban.chinhphu.vn/?docid=218095&pageid=27160&typegroupid=3)")

if selected_section == NAV_ITEMS[9]:
    st.subheader("Tài khoản và gói sử dụng")
    show_guide(
        "Dùng khu vực này để đăng nhập, tạo tài khoản, xem gói dịch vụ và quản lý thông tin tài khoản.",
        ["Đăng nhập hoặc tạo tài khoản theo hướng dẫn trên màn hình.", "Nếu cần nâng cấp, chọn gói sử dụng và làm theo thông tin thanh toán VietQR.", "Chờ hệ thống xác nhận trạng thái thanh toán trước khi sử dụng quyền lợi của gói."],
        "Trạng thái tài khoản, gói sử dụng và thông tin thanh toán tương ứng."
    )
    download_sample_excel("⬇ Tải bảng mẫu gói dịch vụ và MST", "fr08", "sample_fr08_plans")
    st.dataframe(pd.DataFrame([
        {"Gói":"Khách vãng lai","Giá":"0 VNĐ","Quyền lợi":"Xem toàn bộ thống kê · tải tối đa 50 dòng đầu mỗi sheet"},
        {"Gói":"Kế toán Nội bộ","Giá":"69.000 VNĐ/tháng","Quyền lợi":"Không giới hạn dòng · 01 MST"},
        {"Gói":"Kế toán Dịch vụ","Giá":"249.000 VNĐ/tháng","Quyền lợi":"Không giới hạn dòng · nhiều MST"},
    ]),hide_index=True,use_container_width=True)
    if client is None:
        st.warning("Chưa có SUPABASE_URL và SUPABASE_PUBLISHABLE_KEY. Tạo project Supabase, chạy supabase/schema.sql rồi cấu hình biến môi trường.")
    elif current_user:
        st.write(f"Tài khoản: **{current_user.email or current_user.id}**")
        if subscription:
            st.success(f"Gói đang hoạt động: {PLAN_LABELS.get(subscription['plan'],subscription['plan'])} · Hết hạn: {subscription['expires_at']}")
            current_codes = subscription.get("tax_codes") or []
            code_text = st.text_input("Mã số thuế được quản lý (phân tách bằng dấu phẩy)",value=", ".join(current_codes))
            if st.button("Lưu danh sách mã số thuế"):
                try:
                    codes = [x.strip() for x in code_text.split(",") if x.strip()]
                    updated = client.rpc("set_subscription_tax_codes",{"p_tax_codes":codes}).execute()
                    st.success("Đã cập nhật danh sách mã số thuế.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Không cập nhật được mã số thuế: {exc}")
        else:
            st.info("Chưa có thuê bao trả phí đang hoạt động.")
        if st.button("Đăng xuất"):
            st.session_state.pop("auth_session",None)
            st.session_state.pop("active_subscription",None)
            st.rerun()
        plan_choice = st.selectbox("Chọn gói muốn thanh toán",["internal","service"],format_func=lambda x:PLAN_LABELS[x])
        if st.button("Tạo đơn VietQR"):
            try:
                order = client.rpc("create_payment_order",{"p_plan":plan_choice}).execute().data
                order = order[0] if isinstance(order,list) else order
                st.session_state["last_payment_order"] = order
            except Exception as exc:
                st.error(f"Không tạo được đơn thanh toán. Kiểm tra schema Supabase và quyền RPC: {exc}")
        order = st.session_state.get("last_payment_order")
        if order:
            st.metric("Số tiền cần thanh toán",f"{int(order['amount']):,} VNĐ")
            st.code(order["payment_code"])
            bank = get_setting("PAYMENT_BANK","")
            account = get_setting("PAYMENT_ACCOUNT","")
            holder = get_setting("PAYMENT_ACCOUNT_HOLDER","")
            require_sevqr = get_setting("PAYMENT_REQUIRE_SEVQR","false").lower()=="true"
            if bank and account:
                qr_url = build_sepay_qr_url(bank,account,int(order["amount"]),order["payment_code"],holder,require_sevqr)
                st.image(qr_url,caption="Quét mã bằng ứng dụng ngân hàng. Giữ nguyên nội dung chuyển khoản.",width=280)
                st.caption("Đơn hết hạn sau 30 phút. Khi webhook SePay xác nhận đúng mã và số tiền, hệ thống kích hoạt gói 30 ngày.")
            else:
                st.warning("Chưa cấu hình PAYMENT_BANK, PAYMENT_ACCOUNT và PAYMENT_ACCOUNT_HOLDER; chưa thể tạo QR thật.")
            payment_status_widget(client,order["payment_code"])
    else:
        login_tab,signup_tab = st.tabs(["Đăng nhập","Tạo tài khoản"])
        with login_tab:
            with st.form("login_form"):
                email = st.text_input("Email")
                password = st.text_input("Mật khẩu",type="password")
                submitted = st.form_submit_button("Đăng nhập")
            if submitted:
                try:
                    response = sign_in(client,email,password)
                    save_session(response.session)
                    st.success("Đăng nhập thành công.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Không đăng nhập được: {exc}")
        with signup_tab:
            with st.form("signup_form"):
                new_email = st.text_input("Email đăng ký")
                new_password = st.text_input("Mật khẩu",type="password")
                full_name = st.text_input("Họ tên")
                submitted = st.form_submit_button("Tạo tài khoản")
            if submitted:
                try:
                    response = client.auth.sign_up({"email":new_email,"password":new_password,"options":{"data":{"full_name":full_name}}})
                    if response.session:
                        save_session(response.session)
                        st.success("Tạo tài khoản và đăng nhập thành công.")
                        st.rerun()
                    else:
                        st.success("Đã gửi email xác thực. Vui lòng xác nhận email rồi đăng nhập.")
                except Exception as exc:
                    st.error(f"Không tạo được tài khoản: {exc}")
    st.caption("Webhook thanh toán chạy độc lập bằng lệnh uvicorn billing_api:app. Không đưa Supabase Secret Key hoặc SePay API Key vào giao diện Streamlit.")



if selected_section == NAV_ITEMS[10]:
    st.subheader("Dùng AI đọc hóa đơn/UNC và tìm giao dịch thanh toán phù hợp")
    show_guide(
        "Dùng khi chứng từ là PDF hoặc ảnh chụp, hoặc khi cần so sánh hóa đơn với nhiều giao dịch ngân hàng.",
        ["Chỉ đồng ý gửi PDF/ảnh tới Google Gemini khi công ty cho phép; tải chứng từ và có thể tải thêm sao kê ngân hàng.", "Bấm đọc chứng từ, kiểm tra và sửa số hóa đơn, mã số thuế, ngày, số tiền và nội dung giao dịch.", "Bấm tìm giao dịch thanh toán phù hợp, xem từng cặp gợi ý và chỉ xác nhận khi đã soát chứng từ gốc."],
        "Dữ liệu hóa đơn/giao dịch AI nhận diện và các cặp thanh toán được đề xuất để kế toán kiểm tra.",
        glossary="UNC là ủy nhiệm chi — chứng từ/lệnh chuyển tiền. Mapping ở đây có nghĩa là ghép một khoản thanh toán với hóa đơn có thể liên quan.",
        caution="AI có thể đọc sai. Xác nhận trên màn hình chỉ lưu trạng thái trong phiên làm việc, không ghi sổ và không xác nhận pháp lý."
    )
    st.caption("Đọc hóa đơn, sao kê, ủy nhiệm chi và ảnh chụp nội dung chuyển tiền; chuẩn hóa dữ liệu rồi gợi ý ghép chứng từ.")
    st.warning(
        "Quyền riêng tư: khi chạy OCR, nội dung PDF/ảnh được gửi trực tiếp tới Google Gemini API. "
        "Hệ thống gửi dữ liệu inline, không dùng Gemini Files API, không ghi file xuống ổ đĩa và không lưu chứng từ vào Supabase. "
        "Lưu ý: Google công bố dữ liệu gửi bằng Free Tier có thể được dùng để cải thiện sản phẩm. "
        "Không tải chứng từ mật/dữ liệu khách hàng thật lên Free Tier nếu chưa được tổ chức cho phép và rà soát điều khoản."
    )
    api_key = get_setting("GEMINI_API_KEY", "")
    model_name = get_setting("GEMINI_MODEL", "gemini-3.5-flash-lite")
    if not api_key:
        st.info("Chưa cấu hình GEMINI_API_KEY trong Streamlit Secrets. Có thể dùng phần đối chiếu Excel phía dưới; OCR AI sẽ mở khi có khóa Gemini API.")
    st.caption(f"Mô hình OCR: {model_name} · Gửi dữ liệu inline · store=false")
    consent = st.checkbox(
        "Tôi xác nhận được phép gửi nội dung các tệp được chọn tới Google Gemini API để nhận diện chứng từ.",
        value=False, key="ai_document_external_consent"
    )
    ai_files = st.file_uploader(
        "1. Tải nhiều chứng từ PDF/ảnh (hóa đơn, sao kê, UNC, ảnh chuyển tiền)",
        type=["pdf", "png", "jpg", "jpeg"], accept_multiple_files=True,
        key=upload_key("ai_documents")
    )
    bank_file = st.file_uploader(
        "2. Bảng kê ngân hàng Excel/CSV (khuyến nghị nếu có dữ liệu điện tử)",
        type=["xlsx", "xls", "csv"], key=upload_key("ai_bank_statement")
    )
    if st.button(
        "🤖 Để AI đọc chứng từ",
        type="primary", disabled=not (api_key and consent and ai_files)
    ):
        if len(ai_files) > 15:
            st.error("Mỗi lượt tối đa 15 tệp. Hãy chia nhỏ lô chứng từ.")
        else:
            extracted = []
            failures = []
            with st.spinner("AI đang đọc chứng từ và trích xuất dữ liệu..."):
                for uploaded in ai_files:
                    try:
                        extracted.append(extract_document(
                            uploaded.name, uploaded.getvalue(), api_key, model_name
                        ))
                    except Exception as exc:
                        failures.append(f"{uploaded.name}: {exc}")
            inv_df, tx_df, summary_df = documents_to_dataframes(extracted)
            if bank_file:
                try:
                    bank_df = read_upload(bank_file, [
                        "Ngày giao dịch", "Ngày GD", "Ngày hạch toán", "Ngày hiệu lực",
                        "Số tiền ghi Nợ", "Phát sinh Nợ", "PS Nợ", "Ghi Nợ",
                        "Số tiền ghi Có", "Phát sinh Có", "PS Có", "Ghi Có",
                        "Nội dung giao dịch", "Nội dung", "Diễn giải", "Mã GD", "Số tham chiếu"
                    ])
                    bank_tx = normalize_bank_statement(bank_df)
                    if not bank_tx.empty:
                        tx_df = pd.concat([tx_df, bank_tx], ignore_index=True)
                except Exception as exc:
                    failures.append(f"Bảng kê ngân hàng: {exc}")
            st.session_state["ai_document_summary"] = summary_df
            st.session_state["ai_invoice_records"] = inv_df
            st.session_state["ai_transaction_records"] = tx_df
            st.session_state["ai_document_failures"] = failures
            for stale_key in ("ai_document_mapping", "ai_invoice_payment_result", "ai_transaction_payment_result"):
                st.session_state.pop(stale_key, None)
            st.success(f"Đã đọc thành công {len(extracted)}/{len(ai_files)} tệp.")
    failures = st.session_state.get("ai_document_failures", [])
    for failure in failures:
        st.warning(failure)
    summary_df = st.session_state.get("ai_document_summary")
    inv_df = st.session_state.get("ai_invoice_records")
    tx_df = st.session_state.get("ai_transaction_records")
    if summary_df is not None:
        st.markdown("**Kết quả nhận diện từng tệp**")
        st.dataframe(summary_df, use_container_width=True, hide_index=True)
        if inv_df is not None and not inv_df.empty:
            st.markdown("**Hóa đơn trích xuất – kiểm tra/sửa trước khi mapping**")
            inv_edited = st.data_editor(inv_df, use_container_width=True, hide_index=True, key="ai_invoice_editor")
            st.session_state["ai_invoice_records"] = inv_edited
        if tx_df is not None and not tx_df.empty:
            st.markdown("**Giao dịch thanh toán trích xuất – kiểm tra/sửa trước khi mapping**")
            tx_edited = st.data_editor(tx_df, use_container_width=True, hide_index=True, key="ai_transaction_editor")
            st.session_state["ai_transaction_records"] = tx_edited
        st.caption("Các trường có độ tin cậy thấp hoặc bằng chứng OCR không rõ phải được kiểm tra trên chứng từ gốc. AI không tự xác nhận tính hợp lệ pháp lý/chữ ký số.")
        if inv_df is not None and not inv_df.empty and tx_df is not None and not tx_df.empty:
            if st.button("🔗 Tìm giao dịch thanh toán phù hợp", key="ai_run_mapping"):
                try:
                    invoice_result, mapping_result, transaction_result = map_invoice_payments(
                        st.session_state["ai_invoice_records"],
                        st.session_state["ai_transaction_records"]
                    )
                    if not mapping_result.empty:
                        mapping_result["Kế toán xác nhận"] = False
                    st.session_state["ai_invoice_payment_result"] = invoice_result
                    st.session_state["ai_document_mapping"] = mapping_result
                    st.session_state["ai_transaction_payment_result"] = transaction_result
                    st.success("Đã tạo gợi ý mapping. Chưa ghi sổ và chưa xác nhận thanh toán.")
                except Exception as exc:
                    st.error(f"Không mapping được: {exc}")
    invoice_payment_result = st.session_state.get("ai_invoice_payment_result")
    mapping_result = st.session_state.get("ai_document_mapping")
    transaction_payment_result = st.session_state.get("ai_transaction_payment_result")
    if invoice_payment_result is not None:
        st.markdown("**Tình trạng thanh toán theo hóa đơn**")
        st.dataframe(invoice_payment_result, use_container_width=True, hide_index=True)
    if mapping_result is not None:
        if mapping_result.empty:
            st.info("Chưa tìm thấy giao dịch đủ căn cứ để mapping tự động.")
        else:
            st.markdown("**Các cặp mapping đề xuất – kế toán xác nhận thủ công**")
            reviewed = st.data_editor(
                mapping_result, use_container_width=True, hide_index=True,
                key="ai_mapping_editor",
                column_config={"Kế toán xác nhận": st.column_config.CheckboxColumn(
                    "Kế toán xác nhận", help="Chỉ đánh dấu sau khi đã soát chứng từ gốc."
                )}
            )
            if st.button("✓ Ghi nhận xác nhận trong phiên", key="ai_confirm_mapping"):
                reviewed.loc[reviewed["Kế toán xác nhận"].fillna(False), "Trạng thái"] = "Đã xác nhận bởi kế toán"
                st.session_state["ai_document_mapping"] = reviewed
                st.success("Đã ghi nhận xác nhận trong phiên hiện tại; chưa ghi dữ liệu vào sổ kế toán.")
    if transaction_payment_result is not None:
        with st.expander("Chi tiết phân bổ từng giao dịch"):
            st.dataframe(transaction_payment_result, use_container_width=True, hide_index=True)
    if invoice_payment_result is not None:
        export(
            "⬇ Tải báo cáo OCR & mapping",
            {
                "Hoa_don": invoice_payment_result,
                "Mapping": st.session_state.get("ai_document_mapping", pd.DataFrame()),
                "Giao_dich": transaction_payment_result if transaction_payment_result is not None else pd.DataFrame(),
                "Nhan_dien": summary_df if summary_df is not None else pd.DataFrame()
            },
            "Bao_cao_AI_OCR_Mapping.xlsx", "ai_document_export"
        )

    st.divider()
    st.markdown("**Đối chiếu hai bảng kê hóa đơn Excel**")
    st.caption("Dùng cho bảng kê quản trị mua vào và danh sách hóa đơn tải từ cổng Thuế. Hệ thống gộp nhiều dòng thuế suất của cùng hóa đơn trước khi so sánh.")
    c1, c2 = st.columns(2)
    with c1:
        register_a = st.file_uploader(
            "Bảng kê hóa đơn quản trị", type=["xlsx", "xls", "csv"],
            key=upload_key("ai_register_bookkeeping")
        )
    with c2:
        register_b = st.file_uploader(
            "Danh sách hóa đơn từ cổng Thuế", type=["xlsx", "xls", "csv"],
            key=upload_key("ai_register_tax_portal")
        )
    register_epsilon = st.number_input(
        "Sai số làm tròn cho phép (VNĐ)", min_value=0, max_value=10000,
        value=2, step=1, key="ai_register_epsilon"
    )
    if st.button("📑 Đối chiếu hai bảng kê", disabled=not (register_a and register_b)):
        try:
            left_df = read_upload(register_a, ["Số hóa đơn", "Mã số thuế người bán", "Giá trị HHDV"])
            right_df = read_upload(register_b, ["Số hóa đơn", "MST người bán", "Tổng tiền"])
            register_result, register_counts = reconcile_invoice_registers_with_suggestions(
                left_df, right_df, int(register_epsilon)
            )
            st.session_state["ai_register_result"] = register_result
            st.session_state["ai_register_counts"] = register_counts
            st.success("Đã đối chiếu hai bảng kê sau khi chuẩn hóa số hóa đơn và gộp dòng thuế suất.")
        except Exception as exc:
            st.error(f"Không đối chiếu được: {exc}")
    register_result = st.session_state.get("ai_register_result")
    register_counts = st.session_state.get("ai_register_counts")
    if register_result is not None:
        st.markdown("**Tổng hợp kết quả đối chiếu**")
        metric_labels = [
            "Khớp hoàn toàn", "Gợi ý sai số HĐ – cần xác nhận", "Nghi vấn sai MST/chi nhánh",
            "Nghi vấn ký hiệu hóa đơn", "Thiếu MST – cần xác minh", "Lệch ngày",
            "Lệch giá trị", "Thiếu ở danh sách hóa đơn", "Chỉ có ở danh sách hóa đơn",
            "Cần kiểm tra – nhiều ứng viên"
        ]
        cols = st.columns(3)
        for idx, label in enumerate(metric_labels):
            cols[idx % 3].metric(label, int((register_result["Trạng thái"] == label).sum()))
        st.dataframe(register_result, use_container_width=True, hide_index=True)
        if register_counts:
            st.caption("Đã gộp các dòng thuế suất thành hóa đơn. Nhóm “Gợi ý sai số HĐ” chỉ là ứng viên dựa trên MST, ngày và giá trị; không tự ghép hoặc tự sửa số hóa đơn. Kế toán phải kiểm tra chứng từ gốc.")
        export(
            "⬇ Tải kết quả đối chiếu bảng kê",
            {"Doi_chieu": register_result, "Tong_hop": pd.DataFrame(
                [{"Chỉ tiêu": key, "Số lượng": value} for key, value in register_counts.items()]
            )},
            "Bao_cao_doi_chieu_bang_ke_hoa_don.xlsx", "ai_register_export"
        )

st.divider()
st.caption("Trợ lý Kế toán SME · MVP mở rộng theo SRS v1.0 · Kế toán cần kiểm tra kết quả trước khi ghi sổ/kê khai.")


if selected_section == NAV_ITEMS[11]:
    st.subheader("Quản lý hồ sơ từng lô nhập khẩu và tính chi phí hàng về kho")
    show_guide(
        "Dùng khi doanh nghiệp nhập máy móc/hàng hóa và cần gom chứng từ, so sánh giá dự kiến với chi phí thực tế theo từng lô LOG.",
        ["Tải ZIP hồ sơ đã chia thư mục theo mã LOG để kiểm kê chứng từ.", "Tải bảng giá dự kiến, kiểm tra mặt hàng và gán đúng mã LOG; nhập thêm từng khoản chi thực tế.", "Chọn cách phân bổ chi phí, bấm tính và kiểm tra kết quả trước khi tạo bộ hồ sơ bàn giao cho kế toán."],
        "Danh mục chứng từ theo lô, bảng tính giá vốn và workbook kiểm soát để kế toán rà soát.",
        glossary="Giá vốn là chi phí hình thành giá trị hàng hóa khi về kho. Phân bổ là chia một khoản chi chung cho các mặt hàng theo tiêu chí đã chọn.",
        caution="Chỉ đánh dấu khoản chi được tính vào giá vốn sau khi kế toán kiểm tra bản chất chi phí. Workbook bàn giao không phải file import chuẩn của MISA AMIS."
    )
    st.info(
        "MISA AMIS tiếp tục là phần mềm kế toán chính thức. Phân hệ này chỉ kiểm kê hồ sơ, "
        "đối chiếu và tính giá vốn hỗ trợ; không ghi sổ, không tự tạo bút toán và không cập nhật dữ liệu vào AMIS."
    )

    st.markdown("#### 1. Kiểm kê hồ sơ ZIP theo mã lô LOG")
    archive_file = st.file_uploader(
        "Tải ZIP hồ sơ nhập khẩu (có thư mục LOG...)", type=["zip"],
        key=upload_key("import_archive")
    )
    if st.button("📂 Sắp xếp hồ sơ theo mã lô", type="primary", disabled=not archive_file):
        try:
            summary, details = analyze_import_archive(archive_file.getvalue())
            st.session_state["import_dossier_summary"] = summary
            st.session_state["import_dossier_detail"] = details
            st.success(
                f"Đã lập danh mục {len(details)} tệp trong "
                f"{details['Mã lô LOG'].nunique()} nhóm LOG/ngoài LOG. "
                "Chỉ phân nhóm theo tên tệp và cấu trúc PDF; chưa xác nhận nội dung hay tính hợp lệ chứng từ."
            )
        except Exception as exc:
            st.error(f"Không kiểm kê được ZIP: {exc}")

    dossier_summary = st.session_state.get("import_dossier_summary")
    dossier_detail = st.session_state.get("import_dossier_detail")
    if dossier_summary is not None:
        st.markdown("**Tổng hợp theo lô nhập khẩu**")
        st.dataframe(dossier_summary, use_container_width=True, hide_index=True)
        st.markdown("**Danh mục chứng từ trong ZIP**")
        st.dataframe(dossier_detail, use_container_width=True, hide_index=True)
        st.caption(
            "PDF được kiểm tra cấu trúc và lớp text ở tối đa 2 trang đầu. "
            "Không OCR, không gửi hồ sơ lên Gemini và không tải chứng từ lên máy chủ."
        )

    st.divider()
    st.markdown("#### 2. Tiếp nhận bảng dự kiến giá nhập")
    st.caption(
        "Hỗ trợ cấu trúc bảng Zhelu: mặt hàng, số lượng, giá vốn hàng mua, "
        "giá vốn gồm phí về đến kho, phí dịch vụ hải quan dự kiến, đơn giá VND/USD và tỷ giá."
    )
    plan_file = st.file_uploader(
        "Tải bảng Excel dự kiến giá nhập", type=["xlsx", "xls"],
        key=upload_key("import_plan")
    )
    if st.button("Đọc bảng dự kiến giá nhập", disabled=not plan_file):
        try:
            source = read_upload(
                plan_file,
                ["Mặt hàng", "Số lượng", "Giá vốn hàng mua", "Giá vốn gồm phí về đến kho"]
            )
            plan, notes = adapt_import_plan(source)
            st.session_state["import_plan_items"] = plan
            st.session_state["import_plan_notes"] = notes
            st.session_state.pop("import_cost_result", None)
            st.success(f"Đã nhận diện {len(plan)} dòng mặt hàng. Mã LOG để trống cần được gán thủ công.")
        except Exception as exc:
            st.error(f"Không đọc được bảng giá nhập: {exc}")

    plan_items = st.session_state.get("import_plan_items")
    if plan_items is not None:
        for note in st.session_state.get("import_plan_notes", []):
            st.warning(note)
        st.caption("Kế toán/XNK gán mã LOG đúng cho từng mặt hàng trước khi phân bổ chi phí.")
        edited_items = st.data_editor(
            plan_items, use_container_width=True, hide_index=True,
            num_rows="dynamic", key="import_plan_editor"
        )
        st.session_state["import_plan_items"] = edited_items

        st.markdown("#### 3. Nhập chi phí thực tế theo lô LOG")
        st.caption(
            "Mỗi khoản chi phải được gắn đúng mã LOG. Chỉ tick “Tính vào giá vốn” "
            "sau khi kế toán đã kiểm tra bản chất chi phí và căn cứ kế toán/thuế. "
            "VAT đầu vào không được tự động cộng vào giá vốn."
        )
        default_costs = pd.DataFrame([{
            "Mã lô LOG": "", "Loại chi phí": "", "Số tiền (VNĐ)": 0,
            "Tính vào giá vốn": False
        }])
        if "import_cost_inputs" not in st.session_state:
            st.session_state["import_cost_inputs"] = default_costs
        edited_costs = st.data_editor(
            st.session_state["import_cost_inputs"], use_container_width=True,
            hide_index=True, num_rows="dynamic", key="import_cost_editor",
            column_config={
                "Tính vào giá vốn": st.column_config.CheckboxColumn(
                    "Tính vào giá vốn",
                    help="Chỉ chọn sau khi kế toán xác nhận khoản chi được tính vào giá gốc hàng tồn kho."
                ),
                "Số tiền (VNĐ)": st.column_config.NumberColumn(
                    "Số tiền (VNĐ)", min_value=0, step=1000, format="%d"
                ),
            }
        )
        st.session_state["import_cost_inputs"] = edited_costs
        basis = st.selectbox(
            "Phương pháp phân bổ chi phí",
            options=["value", "quantity", "equal", "manual"],
            format_func=lambda value: {
                "value": "Theo giá trị hàng mua",
                "quantity": "Theo số lượng",
                "equal": "Chia đều",
                "manual": "Theo tỷ trọng kế toán nhập",
            }[value],
            key="import_cost_basis"
        )
        if basis == "manual":
            st.caption("Nhập tỷ trọng phân bổ ở cột “Tỷ trọng phân bổ” của bảng mặt hàng; tỷ trọng trong từng lô cần có tổng dương.")
        if st.button("🧮 Tính chi phí thực tế theo lô", type="primary"):
            try:
                actual, allocation, excluded = allocate_import_costs(
                    st.session_state["import_plan_items"],
                    st.session_state["import_cost_inputs"],
                    basis=basis,
                )
                st.session_state["import_cost_result"] = actual
                st.session_state["import_cost_detail"] = allocation
                st.session_state["import_cost_excluded"] = excluded
                st.success("Đã tính bảng giá vốn hỗ trợ. Chưa có bút toán nào được tạo hoặc ghi vào MISA AMIS.")
            except Exception as exc:
                st.error(f"Không tính được giá vốn: {exc}")

    item_costs = st.session_state.get("import_cost_result")
    cost_allocations = st.session_state.get("import_cost_detail")
    excluded_costs = st.session_state.get("import_cost_excluded")
    if item_costs is not None:
        st.markdown("**Giá vốn thực tế theo mặt hàng**")
        st.dataframe(item_costs, use_container_width=True, hide_index=True)
        st.markdown("**Chi tiết phân bổ chi phí**")
        st.dataframe(cost_allocations, use_container_width=True, hide_index=True)
        if excluded_costs is not None and not excluded_costs.empty:
            st.warning("Có khoản chi phí chưa đưa vào giá vốn; kế toán kiểm tra danh sách dưới đây.")
            st.dataframe(excluded_costs, use_container_width=True, hide_index=True)
        export(
            "⬇ Tải bảng tính giá vốn để kế toán rà soát",
            {
                "Gia_von_hang": item_costs,
                "Chi_tiet_phan_bo": cost_allocations,
                "Chua_phan_bo": excluded_costs if excluded_costs is not None else pd.DataFrame(),
            },
            "Bang_tinh_gia_von_nhap_khau.xlsx", "import_cost_export"
        )

    st.divider()
    st.markdown("#### 4. Bộ hồ sơ kiểm soát trước khi xử lý trên MISA AMIS")
    st.caption(
        "Bộ Excel tổng hợp chỉ là working paper để kế toán rà soát. "
        "Đây không phải mẫu import chuẩn/native của MISA AMIS."
    )
    if st.button("📑 Tạo bộ hồ sơ gửi kế toán kiểm tra"):
        package = build_misa_amis_handoff(
            reconciliation=st.session_state.get("ai_register_result"),
            dossier_summary=dossier_summary,
            dossier_detail=dossier_detail,
            item_costs=item_costs,
            cost_allocations=cost_allocations,
            excluded_costs=excluded_costs,
        )
        st.session_state["misa_amis_handoff"] = package
    handoff = st.session_state.get("misa_amis_handoff")
    if handoff:
        st.dataframe(handoff["Kiem_soat"], use_container_width=True, hide_index=True)
        export(
            "⬇ Tải bộ hồ sơ kiểm soát trước khi nhập MISA AMIS",
            handoff,
            "Ho_so_kiem_soat_truoc_MISA_AMIS.xlsx", "misa_amis_handoff_export"
        )
        st.warning(
            "Không import trực tiếp workbook này vào AMIS. Hãy dùng mẫu import lấy từ đúng phân hệ/phiên bản MISA AMIS, "
            "đối chiếu lại mã đối tượng, mã hàng, tài khoản, thuế và kỳ hạch toán rồi kế toán tự thực hiện import/ghi sổ."
        )

st.divider()
st.caption("Trợ lý Kế toán SME · Công cụ hỗ trợ kiểm soát nghiệp vụ; MISA AMIS là hệ thống kế toán chính thức. Kế toán xác nhận trước khi import/ghi sổ.")
