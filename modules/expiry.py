import json

import pandas as pd
import streamlit as st

from datetime import date, timedelta

from database import get_db_connection


def _get_batch_po_numbers(conn):
    """
    Get the PO Number saved in the HISTORY_META data for each batch.
    The latest Stock In transaction for a batch is used.
    """
    transactions = conn.execute(
        """
        SELECT
            batch_id,
            notes
        FROM stock_transactions
        WHERE transaction_type = 'IN'
          AND batch_id IS NOT NULL
        ORDER BY timestamp DESC, id DESC
        """
    ).fetchall()

    po_by_batch = {}

    for tx in transactions:
        batch_id = tx["batch_id"]
        if batch_id in po_by_batch:
            continue

        raw_notes = str(tx["notes"] or "")
        po_number = ""

        if raw_notes.startswith("HISTORY_META:"):
            try:
                metadata = json.loads(raw_notes[len("HISTORY_META:"):])
                po_number = str(metadata.get("po_number") or "").strip()
            except (json.JSONDecodeError, TypeError, ValueError):
                po_number = ""

        po_by_batch[batch_id] = po_number or "—"

    return po_by_batch


def _add_po_column(dataframe, po_by_batch):
    """Attach the PO Number to a batch report dataframe."""
    if dataframe.empty:
        dataframe["po_number"] = pd.Series(dtype="object")
    else:
        dataframe["po_number"] = dataframe["batch_id"].map(
            lambda batch_id: po_by_batch.get(batch_id, "—")
        )

    return dataframe


def render(user=None):

    st.header("🏷️ Batch & Expiration Tracking")

    conn = get_db_connection()

    today_date = date.today()
    today = today_date.isoformat()
    alert_date = (today_date + timedelta(days=60)).isoformat()

    try:
        # PO numbers are stored in Stock In transaction notes as HISTORY_META JSON.
        po_by_batch = _get_batch_po_numbers(conn)

        # ======================================================
        # ALL BATCHES
        # ======================================================

        batches = pd.read_sql_query(
            """
            SELECT
                b.id AS batch_id,
                m.name AS medicine_name,
                b.batch_number,
                b.quantity,
                b.expiration_date,
                s.name AS supplier
            FROM inventory_batches b
            JOIN medicines m
                ON b.medicine_id = m.id
            LEFT JOIN suppliers s
                ON b.supplier_id = s.id
            ORDER BY
                date(b.expiration_date) ASC,
                m.name ASC
            """,
            conn
        )

        batches = _add_po_column(batches, po_by_batch)

        st.subheader("📦 All Inventory Batches")

        if batches.empty:
            st.info("No inventory batches found.")
        else:
            all_batches_display = batches.rename(
                columns={
                    "medicine_name": "Medicine",
                    "batch_number": "Batch Number",
                    "po_number": "PO Number",
                    "quantity": "Available Quantity (PCS)",
                    "expiration_date": "Expiration Date",
                    "supplier": "Supplier"
                }
            )

            all_batches_display = all_batches_display[
                [
                    "Medicine",
                    "Batch Number",
                    "PO Number",
                    "Available Quantity (PCS)",
                    "Expiration Date",
                    "Supplier"
                ]
            ]

            st.dataframe(
                all_batches_display,
                use_container_width=True,
                hide_index=True
            )

        st.divider()

        # ======================================================
        # ALERT COLUMNS
        # ======================================================

        c1, c2 = st.columns(2)

        # ======================================================
        # EXPIRED BATCHES
        # ======================================================

        with c1:

            st.error("🚨 Expired Batches")

            expired = pd.read_sql_query(
                """
                SELECT
                    b.id AS batch_id,
                    b.batch_number,
                    m.name,
                    b.quantity,
                    b.expiration_date
                FROM inventory_batches b
                JOIN medicines m
                    ON b.medicine_id = m.id
                WHERE date(b.expiration_date) < date(?)
                  AND b.quantity > 0
                ORDER BY date(b.expiration_date) ASC
                """,
                conn,
                params=[today]
            )

            expired = _add_po_column(expired, po_by_batch)

            if expired.empty:
                st.success("✅ No expired batches.")
            else:
                expired_display = expired.rename(
                    columns={
                        "batch_number": "Batch Number",
                        "po_number": "PO Number",
                        "name": "Medicine",
                        "quantity": "Remaining Quantity (PCS)",
                        "expiration_date": "Expiration Date"
                    }
                )

                expired_display = expired_display[
                    [
                        "Medicine",
                        "Batch Number",
                        "PO Number",
                        "Remaining Quantity (PCS)",
                        "Expiration Date"
                    ]
                ]

                st.dataframe(
                    expired_display,
                    use_container_width=True,
                    hide_index=True
                )

        # ======================================================
        # EXPIRING WITHIN 60 DAYS
        # ======================================================

        with c2:

            st.warning("⚠️ Expiring Within 60 Days")

            near = pd.read_sql_query(
                """
                SELECT
                    b.id AS batch_id,
                    b.batch_number,
                    m.name,
                    b.quantity,
                    b.expiration_date
                FROM inventory_batches b
                JOIN medicines m
                    ON b.medicine_id = m.id
                WHERE date(b.expiration_date)
                    BETWEEN date(?) AND date(?)
                  AND b.quantity > 0
                ORDER BY date(b.expiration_date) ASC
                """,
                conn,
                params=[today, alert_date]
            )

            near = _add_po_column(near, po_by_batch)

            if near.empty:
                st.success("✅ No batches expiring within 60 days.")
            else:
                near_display = near.rename(
                    columns={
                        "batch_number": "Batch Number",
                        "po_number": "PO Number",
                        "name": "Medicine",
                        "quantity": "Remaining Quantity (PCS)",
                        "expiration_date": "Expiration Date"
                    }
                )

                near_display = near_display[
                    [
                        "Medicine",
                        "Batch Number",
                        "PO Number",
                        "Remaining Quantity (PCS)",
                        "Expiration Date"
                    ]
                ]

                st.dataframe(
                    near_display,
                    use_container_width=True,
                    hide_index=True
                )

    finally:
        conn.close()
