
from __future__ import annotations
import os
import time
import tempfile
from typing import Optional, Dict, Any, List

import streamlit as st
from jamaibase import JamAI, types as t

# ==============================
# Configuration (edit these)
# ==============================
PROJECT_ID = "proj_1c445a7db9dd406eb5a658bc"         # Your JamAI project ID
PAT = "PAT KEY"                # Your JamAI Personal Access Token
TABLE_ID = "linkedin_Scraping"           # Your Action Table name/id

# UI look & feel
st.set_page_config(page_title="LinkedIn Comment Assistant", page_icon="💬", layout="wide")

# ==============================
# Helper functions
# ==============================

def get_client() -> JamAI:
    """Create a JamAI client with the configured credentials."""
    if not PROJECT_ID or not PAT:
        raise RuntimeError("Please set PROJECT_ID and PAT at the top of this file.")
    return JamAI(project_id=PROJECT_ID, token=PAT)


def upload_document_if_any(client: JamAI, uploaded_file) -> Optional[str]:
    """Upload the user's file to JamAI and return its document URI.
    Returns None if no file was provided.
    """
    if not uploaded_file:
        return None

    # Save to a temp file so the SDK can read from disk
    suffix = os.path.splitext(uploaded_file.name)[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded_file.read())
        tmp_path = tmp.name

    try:
        resp = client.file.upload_file(tmp_path)
        return getattr(resp, "uri", None)
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass


def add_action_row(
    client: JamAI,
    *,
    document_uri: Optional[str],
    url: str,
    style: str,
    stream: bool = True,
) -> Dict[str, str]:
    """Add a row to the Action Table and return the generated outputs.

    When stream=True, tokens for the output columns will appear live in the UI.
    """
    # Build the input data only with provided values
    input_row: Dict[str, Any] = {}
    if document_uri:
        input_row["document"] = document_uri
    if url:
        input_row["URL"] = url
    if style:
        input_row["style"] = style

    # Placeholders for streaming
    comment_box = st.empty()
    summary_box = st.empty()

    # Prepare the request to add one row
    request = t.MultiRowAddRequest(table_id=TABLE_ID, data=[input_row], stream=stream)

    if stream:
        # Streaming request (yields chunks)
        stream_iter = client.table.add_table_rows(table_type=t.TableType.ACTION, request=request)
        for chunk in stream_iter:
            if isinstance(chunk, t.GenTableStreamText):
                col_name = getattr(chunk, "output_column_name", "")
                text = chunk.text or ""
                if col_name == "comment":
                    comment_box.markdown(f"**Comment**\n\n{text}")
                elif col_name == "summary":
                    summary_box.markdown(f"**Summary**\n\n{text}")

        # Fetch final outputs using a non-streaming call (for completeness)
        final = client.table.add_table_rows(
            table_type=t.TableType.ACTION,
            request=t.MultiRowAddRequest(table_id=TABLE_ID, data=[input_row], stream=False),
        )
        comment_text = safe_get_output_text(final, "comment")
        summary_text = safe_get_output_text(final, "summary")
        return {"comment": comment_text, "summary": summary_text}

    # Non-streaming path
    result = client.table.add_table_rows(table_type=t.TableType.ACTION, request=request)
    return {
        "comment": safe_get_output_text(result, "comment"),
        "summary": safe_get_output_text(result, "summary"),
    }


def safe_get_output_text(result_obj: Any, column: str) -> str:
    """Extract text safely from the add_table_rows response for a given output column."""
    try:
        if getattr(result_obj, "rows", None):
            row0 = result_obj.rows[0]
            cols = getattr(row0, "columns", {})
            cell = cols.get(column)
            return getattr(cell, "text", "") if cell else ""
    except Exception:
        pass
    return ""


def list_recent_rows(client: JamAI, limit: int = 10) -> List[Dict[str, Any]]:
    """List recent rows to display a simple history grid."""
    rows = client.table.list_table_rows("action", TABLE_ID)
    items = getattr(rows, "items", [])[:limit]
    out: List[Dict[str, Any]] = []
    for r in items:
        def gv(col: str) -> Any:
            try:
                return r[col]["value"]
            except Exception:
                return ""
        out.append(
            {
                "ID": r.get("ID", ""),
                "Updated at": r.get("Updated at", ""),
                "url": gv("url"),
                "style": gv("style"),
                "comment": gv("comment"),
                "summary": gv("summary"),
            }
        )
    return out


# ==============================
# UI Layout
# ==============================

st.title("💬 LinkedIn Comment Assistant")
st.caption("Generate personalized comments & summaries for LinkedIn posts using JamAI Base Action Tables.")

with st.sidebar:
    st.subheader("Settings")
    st.text_input("Project ID", value=PROJECT_ID, key="project_id")
    st.text_input("PAT", value=PAT, key="pat", type="password")
    st.text_input("Action Table ID", value=TABLE_ID, key="table_id")
    st.markdown("---")
    st.checkbox("Stream outputs", value=True, key="do_stream")
    st.checkbox("Show recent runs", value=True, key="show_recent")

# Allow temporary override from the sidebar (kept in-session only)
if st.session_state.get("project_id"):
    PROJECT_ID = st.session_state.project_id
if st.session_state.get("pat"):
    PAT = st.session_state.pat
if st.session_state.get("table_id"):
    TABLE_ID = st.session_state.table_id

# Initialize client
try:
    client = get_client()
except Exception as e:
    st.error(f"Configuration error: {e}")
    st.stop()

# Main input / output columns
left, right = st.columns([1, 1])

with left:
    st.subheader("Input")
    url = st.text_input("LinkedIn Post URL (optional)", placeholder="https://www.linkedin.com/posts/...")
    style = st.text_input("Tone / Style (optional)", placeholder="e.g., friendly, concise, thought-leadership")

    uploaded = st.file_uploader(
        "Upload supporting document (optional)",
        type=[
            "csv","tsv","txt","md","doc","docx","pdf","ppt","pptx","xls","xlsx","xml","html","json","jsonl"
        ],
        help="If provided, this file is stored as a document and linked to the row via the 'document' column.",
    )

    generate = st.button("Generate", type="primary")

with right:
    st.subheader("Outputs")
    comment_holder = st.empty()
    summary_holder = st.empty()

# Generate on click
if generate:
    try:
        with st.spinner("Working on it…"):
            doc_uri = upload_document_if_any(client, uploaded)
            outputs = add_action_row(
                client,
                document_uri=doc_uri,
                url=url.strip(),
                style=style.strip(),
                stream=st.session_state.get("do_stream", True),
            )
        # Final content render (overwrites streamed placeholders with complete text)
        if outputs.get("comment"):
            comment_holder.markdown(f"### Comment\n{outputs['comment']}")
        if outputs.get("summary"):
            summary_holder.markdown(f"### Summary\n{outputs['summary']}")

        # Download results as a single text file
        st.download_button(
            label="Download results as .txt",
            file_name="linkedin_comment_summary.txt",
            mime="text/plain",
            data=(
                f"URL: {url}\nStyle: {style}\n\n--- COMMENT ---\n{outputs.get('comment','')}\n\n--- SUMMARY ---\n{outputs.get('summary','')}\n"
            ),
        )
        st.success("Done! 🎉")
    except Exception as e:
        st.error(f"Error while generating: {e}")

# Recent history table
if st.session_state.get("show_recent", True):
    st.markdown("---")
    st.subheader("Recent runs")
    try:
        data = list_recent_rows(client, limit=10)
        if data:
            st.dataframe(data, use_container_width=True)
        else:
            st.caption("No rows found yet.")
    except Exception as e:
        st.caption(f"Could not list rows: {e}")

# Footer tip
st.markdown(
    "<small>Tip: You can change the credentials from the sidebar at runtime. These values only live in this session.</small>",
    unsafe_allow_html=True,
)

