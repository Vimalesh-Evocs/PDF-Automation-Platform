from __future__ import annotations

import time
from datetime import datetime, timedelta
from uuid import uuid4

import streamlit as st

from app.config import (
    AI_OPERATIONS,
    ALL_OPERATIONS,
    APP_NAME,
    APP_VERSION,
    BATCH_OPERATIONS,
    CORE_OPERATIONS,
    HTML_TYPES,
    IMAGE_TYPES,
    JOB_STATUSES,
    OPERATION_GROUPS,
    PDF_ONLY_OPERATIONS,
    PDF_OPERATIONS,
    PDF_TYPES,
    PPT_TYPES,
    RETENTION_OPTIONS,
    UPLOAD_TYPES,
    WORD_TYPES,
    EXCEL_TYPES,
    worker_for_operation,
)
from app.job_store import (
    analytics,
    authenticate_user,
    clear_jobs,
    create_job_record,
    create_user,
    initialize_database,
    list_jobs,
    list_users,
    mark_completed,
    mark_failed,
    mark_processing,
    user_count,
)
from app.pdf_services import (
    friendly_error,
    inspect_pdf,
    process_operation,
    render_pdf_page,
    render_template_preview_html,
    render_watermark_preview,
    validate_upload,
)
from app.templates import TEMPLATE_GALLERY, THEMES, get_template
from app.utils import format_local_time, human_file_size


try:
    import pandas as pd
except Exception:  # pragma: no cover - Streamlit normally includes pandas.
    pd = None


def configure_page() -> None:
    st.set_page_config(
        page_title=APP_NAME,
        page_icon="PDF",
        layout="wide",
        initial_sidebar_state="expanded",
    )


def initialize_state() -> None:
    st.session_state.setdefault("auth_user", None)
    st.session_state.setdefault("download_cache", {})
    st.session_state.setdefault("theme_mode", "Light")


def inject_styles() -> None:
    dark = st.session_state.theme_mode == "Dark"
    bg = "#111316" if dark else "#f5f6f8"
    panel = "#181b20" if dark else "#ffffff"
    text = "#f7f7f4" if dark else "#17130f"
    muted = "#b8c0ca" if dark else "#5f6670"
    border = "#303741" if dark else "#dadde3"
    accent = "#c7252d"
    st.markdown(
        f"""
        <style>
            .stApp {{
                background: {bg};
                color: {text};
            }}
            [data-testid="stHeader"] {{
                background: rgba(245, 246, 248, 0);
            }}
            [data-testid="stSidebar"] {{
                background: #17130f;
            }}
            [data-testid="stSidebar"] * {{
                color: #f8f7f2;
            }}
            .block-container {{
                padding-top: 1.25rem;
                padding-bottom: 3rem;
                max-width: 1480px;
            }}
            .app-title {{
                border: 1px solid {border};
                border-radius: 8px;
                background: {panel};
                padding: 18px 20px;
                box-shadow: 0 12px 28px rgba(23, 19, 15, 0.06);
            }}
            .app-title h1 {{
                margin: 0;
                color: {text};
                font-size: 2.05rem;
                line-height: 1.12;
            }}
            .app-title p, .muted {{
                color: {muted};
                line-height: 1.55;
            }}
            .section-card {{
                border: 1px solid {border};
                border-radius: 8px;
                background: {panel};
                padding: 16px;
                min-height: 100%;
                box-shadow: 0 8px 22px rgba(23, 19, 15, 0.05);
            }}
            .template-card {{
                border: 1px solid {border};
                border-radius: 8px;
                background: {panel};
                padding: 12px;
                min-height: 118px;
            }}
            .tool-card {{
                border: 1px solid {border};
                border-radius: 8px;
                background: {panel};
                padding: 12px 13px;
                min-height: 92px;
                box-shadow: 0 7px 18px rgba(23, 19, 15, 0.04);
            }}
            .tool-card strong {{
                display: block;
                color: {text};
                font-size: .96rem;
                margin-bottom: 6px;
            }}
            .tool-card span {{
                color: {muted};
                font-size: .8rem;
                line-height: 1.35;
            }}
            .tool-icon {{
                display: inline-grid;
                place-items: center;
                width: 28px;
                height: 28px;
                border-radius: 8px;
                background: #fff0f1;
                color: #b4232a;
                font-weight: 800;
                margin-bottom: 8px;
            }}
            .editor-ribbon {{
                border: 1px solid {border};
                border-radius: 8px;
                background: {panel};
                padding: 10px 12px;
                margin-bottom: 12px;
            }}
            .template-card strong {{
                color: {text};
            }}
            .template-card span {{
                color: {muted};
                font-size: .86rem;
            }}
            .status-pill {{
                display: inline-block;
                border-radius: 8px;
                background: #eef4f2;
                color: #0d5c4b;
                font-size: .78rem;
                font-weight: 700;
                padding: 5px 8px;
            }}
            div[data-testid="stMetric"] {{
                border: 1px solid {border};
                border-radius: 8px;
                background: {panel};
                padding: 12px 14px;
            }}
            .stButton>button {{
                border-radius: 8px;
                border: 1px solid #17130f;
                background: #17130f;
                color: #ffffff;
                font-weight: 700;
            }}
            .stButton>button:hover {{
                border-color: {accent};
                background: {accent};
                color: #ffffff;
            }}
            div[data-testid="stDataFrame"] {{
                border-radius: 8px;
            }}
            table th {{
                text-align: left;
                color: {muted};
                padding: 4px 8px 4px 0;
            }}
            table td {{
                color: {text};
                padding: 4px 0;
            }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def current_user() -> dict | None:
    return st.session_state.get("auth_user")


def render_sidebar(user: dict | None) -> None:
    with st.sidebar:
        st.markdown(f"## {APP_NAME}")
        st.caption(f"V{APP_VERSION} document intelligence console")
        st.divider()
        st.session_state.theme_mode = st.selectbox(
            "Theme",
            ["Light", "Dark", "System"],
            index=["Light", "Dark", "System"].index(st.session_state.theme_mode),
        )
        if st.session_state.theme_mode == "System":
            st.caption("System mode follows the light production palette in Streamlit Cloud.")
        st.divider()
        if user:
            st.markdown("### Account")
            st.write(user["name"])
            st.caption(f"{user['email']} - {user['role']}")
            if st.button("Logout", width="stretch"):
                st.session_state.auth_user = None
                st.rerun()
        else:
            st.markdown("### Account")
            st.caption("Sign in or create an account to process documents.")
        st.divider()
        st.markdown("### Controls")
        st.markdown(
            """
            - File validation
            - Temporary storage policy
            - SQLite job history
            - Batch ZIP outputs
            - Offline AI extraction
            """
        )


def render_auth_page() -> None:
    first_user = user_count() == 0
    st.markdown(
        """
        <section class="app-title">
            <h1>PDF Automation Platform</h1>
            <p>Sign in to process PDFs, convert documents, run OCR, manage jobs, and use AI document intelligence.</p>
        </section>
        """,
        unsafe_allow_html=True,
    )
    st.write("")
    sign_in, register = st.tabs(["Login", "Registration"])

    with sign_in:
        with st.form("login-form"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Login", type="primary")
        if submitted:
            user = authenticate_user(email, password)
            if user:
                st.session_state.auth_user = user
                st.rerun()
            st.error("The email or password is incorrect.")

    with register:
        if first_user:
            st.info("The first registered account becomes Admin.")
        with st.form("registration-form"):
            name = st.text_input("Name")
            email = st.text_input("Work email")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Create account", type="primary")
        if submitted:
            try:
                st.session_state.auth_user = create_user(email, password, name)
                st.success("Account created.")
                st.rerun()
            except Exception as exc:
                st.error(str(exc))


def render_app_header(user: dict) -> None:
    st.markdown(
        f"""
        <section class="app-title">
            <h1>{APP_NAME}</h1>
            <p>
                Generate, convert, secure, extract, summarize, and batch-process documents from a single job workbench.
                Signed-download and worker-backed deployment patterns are modeled for production rollout.
            </p>
            <span class="status-pill">{user["role"]}</span>
        </section>
        """,
        unsafe_allow_html=True,
    )
    st.write("")


def upload_types_for_operation(operation: str) -> list[str]:
    if operation in {"Generate PDF from Template", "HTML to PDF", "Text to PDF"}:
        return []
    if operation == "Word to PDF":
        return WORD_TYPES
    if operation in {"Image to PDF", "JPG to PDF", "Scan to PDF"}:
        return IMAGE_TYPES
    if operation == "PowerPoint to PDF":
        return PPT_TYPES
    if operation == "Excel to PDF":
        return EXCEL_TYPES
    if operation in PDF_ONLY_OPERATIONS:
        return PDF_TYPES
    return UPLOAD_TYPES


def accepts_multiple(operation: str) -> bool:
    return operation in {"Merge PDF", "Image to PDF", "JPG to PDF", "Scan to PDF", "Compare PDF"} or operation in BATCH_OPERATIONS


def render_template_gallery(selected_name: str) -> None:
    rows = [TEMPLATE_GALLERY[index : index + 5] for index in range(0, len(TEMPLATE_GALLERY), 5)]
    for row in rows:
        columns = st.columns(len(row))
        for column, template in zip(columns, row):
            marker = "Selected" if template.name == selected_name else "Template"
            with column:
                st.markdown(
                    f"""
                    <div class="template-card">
                        <strong>{template.name}</strong><br>
                        <span>{template.description}</span><br><br>
                        <span class="status-pill">{marker}</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )


def render_page_selector_controls(fields: dict, include_page_mode: bool = False) -> None:
    if include_page_mode:
        fields["page_mode"] = st.selectbox(
            "Page selection",
            ["All pages", "Custom pages", "First page only", "Last page only"],
        )
    if not include_page_mode or fields.get("page_mode") == "Custom pages":
        fields["page_range"] = st.text_input(
            "Page range",
            placeholder="Example: 1-3,5. Leave blank for all pages.",
        )


def render_dynamic_controls(operation: str) -> dict:
    fields = {
        "password": "",
        "page_range": "",
        "page_mode": "All pages",
        "priority": "standard",
        "retention_hours": 24,
    }

    with st.expander("Operation settings", expanded=True):
        if operation in PDF_ONLY_OPERATIONS:
            fields["password"] = st.text_input("Input PDF password, if locked", type="password")

        if operation == "Generate PDF from Template":
            selected_template = st.selectbox("Template gallery", [template.name for template in TEMPLATE_GALLERY])
            render_template_gallery(selected_template)
            spec = get_template(selected_template)
            fields["template"] = selected_template
            st.markdown(
                """
                <div class="editor-ribbon">
                    <strong>Document editor</strong>
                    <span class="muted">Page layout, typography, branding, headers, footers, and optimization.</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            fields["title"] = st.text_input("Document title", value=spec.title)
            layout_a, layout_b, layout_c = st.columns(3)
            with layout_a:
                fields["page_size"] = st.selectbox("Page size", ["A4", "Letter"])
                fields["page_orientation"] = st.selectbox("Orientation", ["Portrait", "Landscape"])
            with layout_b:
                fields["margin_size"] = st.selectbox("Margins", ["Normal", "Narrow", "Wide"])
                fields["text_alignment"] = st.selectbox("Text alignment", ["Left", "Center", "Right", "Justify"])
            with layout_c:
                fields["line_spacing"] = st.selectbox("Line spacing", ["Compact", "Normal", "Comfortable"])
                fields["optimize_generated_pdf"] = st.checkbox("Optimize generated PDF", value=True)
            fields["theme"] = st.selectbox("Theme", list(THEMES.keys()))
            if fields["theme"] == "Custom":
                fields["custom_accent"] = st.color_picker("Custom accent", value="#6b4eff")
            type_a, type_b, type_c = st.columns(3)
            with type_a:
                fields["font"] = st.selectbox("Font", ["Helvetica", "Times-Roman", "Courier"])
                fields["font_size"] = st.slider("Body font size", 9, 16, 11)
            with type_b:
                fields["title_size"] = st.slider("Title size", 18, 36, 24)
                fields["body_color"] = st.color_picker("Body color", value="#23272f")
            with type_c:
                fields["accent_bar"] = st.selectbox("Accent style", ["Top bar", "Left rail", "None"])
                fields["include_page_numbers"] = st.checkbox("Page numbers", value=True)
            fields["header"] = st.text_input("Header", value="")
            fields["footer"] = st.text_input("Footer", value="")
            fields["logo_file"] = st.file_uploader("Company logo", type=IMAGE_TYPES, accept_multiple_files=False)
            dynamic_fields = {}
            for field_name in spec.fields:
                dynamic_fields[field_name] = st.text_input(field_name)
            fields["dynamic_fields"] = dynamic_fields
            fields["body"] = st.text_area("Document body", value=spec.body, height=220)

        elif operation == "HTML to PDF":
            fields["html_source"] = st.text_area(
                "HTML source",
                value="<h1>Automation Report</h1><p>Generated from HTML input.</p>",
                height=220,
            )

        elif operation == "Text to PDF":
            fields["text_source"] = st.text_area(
                "Text source",
                value="Automation Report\n\nGenerated from plain text input.",
                height=260,
            )
            text_cols = st.columns(4)
            with text_cols[0]:
                fields["page_size"] = st.selectbox("Page size", ["A4", "Letter"])
            with text_cols[1]:
                fields["page_orientation"] = st.selectbox("Orientation", ["Portrait", "Landscape"])
            with text_cols[2]:
                fields["text_pdf_font"] = st.selectbox("Font", ["Courier", "Helvetica", "Times-Roman"])
            with text_cols[3]:
                fields["text_pdf_font_size"] = st.slider("Font size", 8, 16, 10)
            fields["text_pdf_color"] = st.color_picker("Text color", value="#17130f")

        elif operation == "Add Watermark":
            fields["watermark_type"] = st.radio("Watermark type", ["Text", "Image"], horizontal=True)
            if fields["watermark_type"] == "Text":
                fields["watermark_text"] = st.text_input("Watermark text", value="CONFIDENTIAL")
            else:
                fields["watermark_image_file"] = st.file_uploader("Watermark image", type=IMAGE_TYPES, accept_multiple_files=False)
            col_a, col_b, col_c = st.columns(3)
            with col_a:
                fields["watermark_color"] = st.color_picker("Watermark color", value="#b4232a")
                fields["watermark_font"] = st.selectbox("Watermark font", ["Helvetica", "Helvetica-Bold", "Times-Roman", "Courier"])
            with col_b:
                fields["watermark_size"] = st.slider("Watermark size", 12, 120, 46)
                fields["watermark_image_width"] = st.slider("Image width", 60, 420, 220)
                fields["watermark_opacity"] = st.slider("Watermark opacity", 0.05, 0.8, 0.18, 0.01)
            with col_c:
                fields["watermark_style"] = st.selectbox(
                    "Watermark style",
                    ["Diagonal", "Horizontal", "Vertical", "Center", "Header", "Footer", "Repeated Pattern"],
                )
                fields["watermark_position"] = st.selectbox(
                    "Watermark position",
                    ["Center", "Top left", "Top right", "Bottom left", "Bottom right", "Header", "Footer"],
                )
            fields["use_custom_watermark_rotation"] = st.checkbox("Use custom rotation", value=False)
            fields["watermark_rotation"] = st.slider("Watermark rotation", -90, 90, 45)
            render_page_selector_controls(fields, include_page_mode=True)

        elif operation in {
            "Split PDF",
            "Remove Pages",
            "Extract Pages",
            "Rotate Pages",
            "Extract Text, Images, and Tables",
            "PDF to Excel",
            "PDF to JPG",
            "PDF to PNG",
            "PDF to HTML",
            "PDF to Text",
            "PDF to PPT",
            "PDF to PowerPoint",
        }:
            render_page_selector_controls(fields)

        if operation == "Organize PDF":
            fields["page_order"] = st.text_input("Page order", placeholder="Example: 3,1,2 or 1-2,5")

        if operation == "Rotate Pages":
            fields["rotation_angle"] = st.selectbox("Rotation angle", [90, 180, 270])

        if operation == "Add Page Numbers":
            fields["page_number_prefix"] = st.text_input("Page number prefix", value="Page")
            fields["page_number_position"] = st.selectbox("Page number position", ["Footer", "Header"])
            render_page_selector_controls(fields, include_page_mode=True)

        if operation == "Crop PDF":
            render_page_selector_controls(fields, include_page_mode=True)
            crop_cols = st.columns(4)
            with crop_cols[0]:
                fields["crop_left"] = st.number_input("Left margin", min_value=0, max_value=300, value=24)
            with crop_cols[1]:
                fields["crop_right"] = st.number_input("Right margin", min_value=0, max_value=300, value=24)
            with crop_cols[2]:
                fields["crop_top"] = st.number_input("Top margin", min_value=0, max_value=300, value=24)
            with crop_cols[3]:
                fields["crop_bottom"] = st.number_input("Bottom margin", min_value=0, max_value=300, value=24)

        if operation == "Edit PDF":
            fields["edit_text"] = st.text_area("Text to add or replace", height=110)
            edit_cols = st.columns(4)
            with edit_cols[0]:
                fields["edit_x"] = st.number_input("X", min_value=0, max_value=1200, value=72)
                fields["edit_y"] = st.number_input("Y", min_value=0, max_value=1600, value=72)
            with edit_cols[1]:
                fields["edit_width"] = st.number_input("Box width", min_value=40, max_value=1200, value=360)
                fields["edit_height"] = st.number_input("Box height", min_value=20, max_value=800, value=90)
            with edit_cols[2]:
                fields["edit_font_size"] = st.slider("Font size", 7, 42, 12)
                fields["edit_color"] = st.color_picker("Text color", value="#17130f")
            with edit_cols[3]:
                fields["edit_alignment"] = st.selectbox("Alignment", ["Left", "Center", "Right"])
                fields["edit_cover_background"] = st.checkbox("Cover existing content", value=False)
            render_page_selector_controls(fields, include_page_mode=True)

        if operation == "PDF Forms":
            fields["form_page"] = st.number_input("Form page", min_value=1, value=1)
            fields["form_fields"] = st.text_area(
                "Fields",
                value="Name: text\nEmail: text\nDate: text\nApproved: checkbox",
                help="One field per line. Use Label: text or Label: checkbox.",
                height=130,
            )

        if operation in {"PDF to JPG", "PDF to PNG", "PDF to HTML", "PDF to PPT", "PDF to PowerPoint"}:
            fields["image_export_scale"] = st.slider("Render quality scale", 1.0, 4.0, 2.0, 0.25)

        if operation == "PDF to Word":
            fields["pdf_to_word_mode"] = "Editable text and tables"
            fields["pdf_to_word_engine"] = st.selectbox(
                "Conversion engine",
                ["auto", "pdf2docx", "aspose"],
                help="auto/pdf2docx use the local layout-aware engine. aspose requires the optional aspose-words package and license.",
            )
            fields["pdf_to_word_min_similarity"] = st.slider("Minimum visual QA similarity", 0.90, 0.99, 0.95, 0.01)
            st.info(
                "PDF to Word uses pdf2docx for layout-aware editable conversion, then renders the DOCX "
                "back to PDF with LibreOffice for visual comparison. Jobs below the similarity threshold fail. "
                "It never inserts full-page screenshots. For scanned PDFs, run OCR PDF first."
            )

        if operation in {"Word to PDF", "PowerPoint to PDF", "Excel to PDF"}:
            fields["use_libreoffice"] = st.checkbox("Use native Office renderer when available", value=True)
            fields["conversion_timeout_seconds"] = st.number_input("Conversion timeout seconds", min_value=30, max_value=600, value=120)

        if operation == "Excel to PDF":
            excel_cols = st.columns(2)
            with excel_cols[0]:
                fields["excel_max_rows"] = st.number_input("Rows per sheet", min_value=10, max_value=500, value=80)
            with excel_cols[1]:
                fields["excel_max_columns"] = st.number_input("Columns per sheet", min_value=3, max_value=40, value=12)

        if operation == "Protect PDF":
            fields["output_password"] = st.text_input("New output password", type="password")

        if operation == "Sign PDF":
            signature_cols = st.columns(3)
            with signature_cols[0]:
                fields["signature_type"] = st.radio("Signature type", ["Type name", "Upload image"], horizontal=True)
                fields["signer_name"] = st.text_input("Signer name")
                fields["signature_reason"] = st.text_input("Reason")
                fields["signature_verification_status"] = st.selectbox(
                    "Verification status",
                    ["Approval stamp", "Identity reviewed", "Pending verification"],
                )
            with signature_cols[1]:
                if fields["signature_type"] == "Upload image":
                    fields["signature_image_file"] = st.file_uploader("Signature image", type=IMAGE_TYPES + ["svg"], accept_multiple_files=False)
                    fields["signature_remove_background"] = st.checkbox("Clean light background", value=True)
                else:
                    fields["signature_font"] = st.selectbox("Signature font", ["Times-Italic", "Helvetica-Oblique", "Courier"])
                    fields["signature_font_size"] = st.slider("Signature size", 12, 42, 22)
                fields["signature_page"] = st.number_input("Signature page", min_value=1, value=1)
                fields["auto_place_signature"] = st.checkbox("Auto-detect signature area", value=True)
            with signature_cols[2]:
                fields["signature_x"] = st.number_input("Signature X", min_value=0, max_value=1200, value=360)
                fields["signature_y"] = st.number_input("Signature Y", min_value=0, max_value=1600, value=64)
                fields["signature_width"] = st.number_input("Signature width", min_value=80, max_value=500, value=170)
                fields["signature_height"] = st.number_input("Signature height", min_value=40, max_value=220, value=72)
                fields["signature_rotation"] = st.slider("Signature rotation", -45, 45, 0)
                fields["signature_show_border"] = st.checkbox("Show signature border", value=True)

        if operation == "Redact PDF":
            fields["redact_text"] = st.text_input("Text to redact")
            render_page_selector_controls(fields, include_page_mode=True)

        if operation in {"PDF to Word", "Word to PDF"}:
            fields["include_conversion_metadata"] = st.checkbox("Include conversion metadata", value=False)

        if operation == "OCR PDF":
            fields["ocr_scale"] = st.slider("OCR render scale", 1.0, 3.0, 2.0, 0.25)

        if operation in {"AI PDF Summary", "AI Summarizer"}:
            fields["summary_mode"] = st.selectbox("Summary mode", ["Short Summary", "Detailed Summary", "Executive Summary"])

        if operation == "Chat with PDF":
            fields["chat_question"] = st.selectbox(
                "Question",
                [
                    "Summarize this document",
                    "What are the key findings?",
                    "Extract action items",
                    "List deadlines",
                ],
            )
            custom_question = st.text_input("Custom question")
            if custom_question.strip():
                fields["chat_question"] = custom_question

        if operation == "Smart Metadata Extraction":
            fields["metadata_document_type"] = st.selectbox(
                "Document type",
                ["Auto detect", "Invoice", "Resume", "Contract", "Report", "Receipt", "Bank Statement"],
            )

        if operation == "Translate PDF":
            fields["target_language"] = st.selectbox(
                "Target language",
                ["English", "Hindi", "Spanish", "French", "German", "Arabic", "Custom"],
            )
            fields["translation_glossary"] = st.text_area(
                "Optional glossary",
                placeholder="invoice = translated-invoice\namount = translated-amount",
                help="Use one mapping per line. The offline MVP applies your glossary to extracted text.",
                height=120,
            )

    with st.expander("Job policy", expanded=True):
        fields["priority"] = st.radio("Priority", ["standard", "high"], horizontal=True)
        retention_label = st.selectbox("Retention policy", list(RETENTION_OPTIONS.keys()))
        fields["retention_hours"] = RETENTION_OPTIONS[retention_label]
        fields["virus_scan"] = st.checkbox("Virus scan before processing", value=True)
        fields["sandbox_worker"] = st.checkbox("Sandbox conversion worker", value=True)

    return fields


def render_file_preview(files: list, fields: dict, operation: str) -> None:
    if not files:
        st.info("Upload a document to see preview, metadata, and validation status.")
        return

    rows = []
    for file in files:
        try:
            info = validate_upload(file, upload_types_for_operation(operation) or UPLOAD_TYPES)
            rows.append(
                {
                    "File": info["name"],
                    "Type": info["extension"].upper(),
                    "Size": info["size_label"],
                    "Status": info["warning"] or "Ready",
                }
            )
        except Exception as exc:
            rows.append(
                {
                    "File": getattr(file, "name", "file"),
                    "Type": "",
                    "Size": human_file_size(len(file.getvalue())) if hasattr(file, "getvalue") else "",
                    "Status": friendly_error(exc),
                }
            )
    st.dataframe(rows, width="stretch", hide_index=True)

    first_pdf = next((file for file in files if getattr(file, "name", "").lower().endswith(".pdf")), None)
    if not first_pdf:
        return

    st.markdown("#### PDF Preview")
    try:
        metadata = inspect_pdf(first_pdf, fields.get("password", ""))
        metric_cols = st.columns(5)
        metric_cols[0].metric("Pages", metadata["page_count"])
        metric_cols[1].metric("Size", metadata["file_size"])
        metric_cols[2].metric("Version", metadata["pdf_version"])
        metric_cols[3].metric("Encrypted", metadata["encrypted"])
        metric_cols[4].metric("State", metadata["locked"])
        st.caption(metadata["scanned"])

        if metadata["locked"] == "Locked":
            st.warning("Enter the PDF password to render previews or process this file.")
            return

        page_index = st.number_input(
            "Page selector",
            min_value=1,
            max_value=max(1, int(metadata["page_count"])),
            value=1,
            step=1,
        ) - 1

        if operation == "Add Watermark":
            preview_bytes = render_watermark_preview([first_pdf], fields, page_index)
        else:
            preview_bytes = render_pdf_page(first_pdf, page_index, fields.get("password", ""))
        st.image(preview_bytes, caption=f"{metadata['name']} - page {page_index + 1}", use_container_width=True)

        if int(metadata["page_count"]) > 1:
            st.markdown("#### Thumbnails")
            thumbs = st.columns(min(4, int(metadata["page_count"])))
            for index, column in enumerate(thumbs):
                try:
                    column.image(
                        render_pdf_page(first_pdf, index, fields.get("password", ""), zoom=0.35),
                        caption=f"Page {index + 1}",
                        use_container_width=True,
                    )
                except Exception:
                    pass
    except Exception as exc:
        st.warning(friendly_error(exc))


def create_job(operation: str, files: list, fields: dict, user: dict) -> dict:
    if not fields.get("virus_scan") or not fields.get("sandbox_worker"):
        raise RuntimeError("Security controls must stay enabled before processing uploaded files.")

    for file in files:
        validate_upload(file, upload_types_for_operation(operation) or UPLOAD_TYPES)

    job_id = f"JOB-{uuid4().hex[:8].upper()}"
    file_names = ", ".join(file.name for file in files) if files else "direct-input"
    worker = worker_for_operation(operation)
    create_job_record(
        job_id=job_id,
        user_email=user["email"],
        file_name=file_names,
        operation=operation,
        worker=worker,
        priority=fields["priority"],
        retention_hours=fields["retention_hours"],
    )
    mark_processing(job_id)

    started = time.perf_counter()
    try:
        result = process_operation(operation, files, fields)
        duration = time.perf_counter() - started
        mark_completed(job_id, result["download_name"], len(result["download_bytes"]), duration)
        st.session_state.download_cache[job_id] = result
        return {"job_id": job_id, "worker": worker, **result}
    except Exception as exc:
        duration = time.perf_counter() - started
        message = friendly_error(exc)
        mark_failed(job_id, message, duration)
        raise RuntimeError(message) from exc


def render_workbench(user: dict) -> None:
    st.subheader("Job Workbench")
    left, right = st.columns([0.94, 1.06], gap="large")

    with left:
        operation_group = st.selectbox("Tool category", list(OPERATION_GROUPS.keys()))
        operation = st.selectbox("Tool", OPERATION_GROUPS[operation_group])
        st.markdown(
            f"""
            <div class="tool-card">
                <div class="tool-icon">{operation_group[:1]}</div>
                <strong>{operation}</strong>
                <span>{operation_group} - {worker_for_operation(operation)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.write("")
        needs_upload = operation not in {"Generate PDF from Template", "HTML to PDF", "Text to PDF"}
        uploaded_files = []
        if needs_upload:
            uploaded_files = st.file_uploader(
                "Upload files",
                type=upload_types_for_operation(operation),
                accept_multiple_files=accepts_multiple(operation),
                help="Batch-enabled operations return ZIP downloads when multiple files are uploaded.",
            ) or []
            if not isinstance(uploaded_files, list):
                uploaded_files = [uploaded_files]

        fields = render_dynamic_controls(operation)

        progress = st.progress(0, text="Ready")
        if st.button("Create job", type="primary", width="stretch"):
            try:
                if needs_upload and not uploaded_files:
                    raise RuntimeError("Upload the required file before creating a job.")
                progress.progress(20, text="Queued")
                time.sleep(0.08)
                progress.progress(50, text="Processing")
                job = create_job(operation, uploaded_files, fields, user)
                progress.progress(100, text="Completed")
                expires_at = datetime.now() + timedelta(hours=fields["retention_hours"])
                st.success(f"{job['job_id']} completed on {job['worker']}. Output expires at {expires_at:%Y-%m-%d %H:%M}.")
                if job.get("result_text"):
                    st.text_area("Result", value=job["result_text"], height=240)
                st.download_button(
                    f"Download {job['download_name']}",
                    data=job["download_bytes"],
                    file_name=job["download_name"],
                    mime=job["download_mime"],
                    key=f"instant-download-{job['job_id']}",
                )
            except Exception as exc:
                progress.progress(100, text="Failed")
                st.error(friendly_error(exc))

    with right:
        if operation == "Generate PDF from Template":
            st.markdown("#### Live Preview")
            st.markdown(render_template_preview_html(fields), unsafe_allow_html=True)
        elif operation == "HTML to PDF":
            st.markdown("#### HTML Source")
            st.code(fields.get("html_source", ""), language="html")
        elif operation == "Text to PDF":
            st.markdown("#### Text Preview")
            st.text_area("Preview", value=fields.get("text_source", ""), height=360, disabled=True)
        else:
            render_file_preview(uploaded_files, fields, operation)


def render_jobs(user: dict) -> None:
    st.subheader("Job History")
    filters = st.columns([1, 1, 1, 0.7])
    with filters[0]:
        search = st.text_input("Search jobs")
    with filters[1]:
        status = st.selectbox("Status", ["All"] + JOB_STATUSES)
    with filters[2]:
        operation = st.selectbox("Operation filter", ["All"] + ALL_OPERATIONS)
    with filters[3]:
        st.write("")
        st.write("")
        if st.button("Clear history", width="stretch"):
            clear_jobs(user_email=user["email"], is_admin=user["role"] == "Admin")
            st.session_state.download_cache = {}
            st.rerun()

    rows = list_jobs(
        user_email=user["email"],
        is_admin=user["role"] == "Admin",
        search=search,
        status=status,
        operation=operation,
    )
    display_rows = []
    for row in rows:
        display_rows.append(
            {
                "Job ID": row["job_id"],
                "User": row["user_email"],
                "File": row["file_name"],
                "Operation": row["operation"],
                "Status": row["status"],
                "Worker": row["worker"],
                "Started": format_local_time(row["start_time"]),
                "Finished": format_local_time(row["end_time"]),
                "Duration": f"{row['duration_seconds']:.2f}s" if row["duration_seconds"] is not None else "",
                "Output": row["output_name"] or row["error"] or "",
            }
        )
    st.dataframe(display_rows, width="stretch", hide_index=True)

    available_downloads = [
        (job_id, payload)
        for job_id, payload in st.session_state.download_cache.items()
        if any(row["job_id"] == job_id for row in rows)
    ]
    if available_downloads:
        st.markdown("#### Downloads")
        for job_id, payload in available_downloads:
            st.download_button(
                f"{job_id} - {payload['download_name']}",
                data=payload["download_bytes"],
                file_name=payload["download_name"],
                mime=payload["download_mime"],
                key=f"history-download-{job_id}",
            )


def render_dashboard(user: dict) -> None:
    st.subheader("Dashboard Analytics")
    data = analytics(user_email=user["email"], is_admin=user["role"] == "Admin")
    cols = st.columns(6)
    cols[0].metric("Total Files Processed", data["total"])
    cols[1].metric("Total OCR Jobs", data["ocr"])
    cols[2].metric("Total Downloads", data["downloads"])
    cols[3].metric("Total Conversions", data["conversions"])
    cols[4].metric("Success Rate", f"{data['success_rate']:.1f}%")
    cols[5].metric("Failure Rate", f"{data['failure_rate']:.1f}%")

    chart_cols = st.columns(2)
    with chart_cols[0]:
        st.markdown("#### Daily Usage")
        if data["daily"] and pd is not None:
            frame = pd.DataFrame(data["daily"]).set_index("day")
            st.bar_chart(frame)
        else:
            st.info("No daily usage data yet.")
    with chart_cols[1]:
        st.markdown("#### Operation Distribution")
        if data["operations"] and pd is not None:
            frame = pd.DataFrame(data["operations"]).set_index("operation")
            st.bar_chart(frame)
        else:
            st.info("No operation data yet.")


def render_admin(user: dict) -> None:
    st.subheader("Admin Console")
    if user["role"] != "Admin":
        st.info("Admin tools are available to Admin users.")
        return

    st.markdown("#### Users")
    st.dataframe(list_users(), width="stretch", hide_index=True)
    st.markdown("#### Platform Jobs")
    rows = list_jobs(user_email=user["email"], is_admin=True, limit=500)
    st.dataframe(rows, width="stretch", hide_index=True)


def render_api_and_architecture() -> None:
    st.subheader("API Layer and Production Architecture")
    st.markdown(
        """
        The Streamlit app remains the front-end console. Production deployment should add a FastAPI service that
        validates requests, authenticates users, writes job records, stores uploads, and dispatches background workers.
        """
    )
    st.code(
        """POST /ocr
POST /merge
POST /extract
POST /summarize
POST /convert

Authentication: Bearer token
Rate limiting: per user and per operation
Swagger: /docs
Workers: Celery or RQ
Queue/cache: Redis
Database: PostgreSQL
Storage: S3 or MinIO signed URLs""",
        language="text",
    )

    st.markdown("#### Security Model")
    security_rows = [
        {"Control": "File size limits", "Implementation": "100 MB default upload gate"},
        {"Control": "Temporary storage", "Implementation": "Retention policy captured per job"},
        {"Control": "Virus scanning", "Implementation": "Required processing gate; connect ClamAV in production"},
        {"Control": "Signed URLs", "Implementation": "Use object-store signed links outside Streamlit session downloads"},
        {"Control": "Automatic cleanup", "Implementation": "Run scheduled cleanup by retention_hours"},
        {"Control": "Worker isolation", "Implementation": "Sandbox conversion/OCR workers in production"},
    ]
    st.dataframe(security_rows, width="stretch", hide_index=True)

    st.markdown("#### Recommended Production Split")
    st.code(
        """app/
  api.py              FastAPI routes and Swagger
  services/           PDF, OCR, Office, AI, storage services
  utils/              validation, logging, security helpers
  models/             Pydantic and database models
  database/           PostgreSQL migrations and repositories
  workers/            Celery/RQ tasks
  assets/             templates, preview assets, icons""",
        language="text",
    )



def render_operations() -> None:
    st.subheader("Operation Coverage")
    for title, operations in OPERATION_GROUPS.items():
        st.markdown(f"#### {title}")
        rows = [operations[index : index + 3] for index in range(0, len(operations), 3)]
        for row in rows:
            cols = st.columns(3)
            for col, operation in zip(cols, row):
                with col:
                    batch = "Batch ZIP" if operation in BATCH_OPERATIONS else "Single job"
                    st.markdown(
                        f"""
                        <div class="tool-card">
                            <div class="tool-icon">{title[:1]}</div>
                            <strong>{operation}</strong>
                            <span>{batch} - {worker_for_operation(operation)}</span>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            st.write("")


def main() -> None:
    configure_page()
    initialize_database()
    initialize_state()
    inject_styles()
    user = current_user()
    render_sidebar(user)

    if not user:
        render_auth_page()
        return

    render_app_header(user)
    workbench, jobs_tab, dashboard, operations, admin, api = st.tabs(
        ["Workbench", "Jobs", "Dashboard", "Operations", "Admin", "API & Architecture"]
    )
    with workbench:
        render_workbench(user)
    with jobs_tab:
        render_jobs(user)
    with dashboard:
        render_dashboard(user)
    with operations:
        render_operations()
    with admin:
        render_admin(user)
    with api:
        render_api_and_architecture()


if __name__ == "__main__":
    main()
