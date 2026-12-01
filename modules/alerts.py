
import json
import pandas as pd
import streamlit as st

from datetime import date, timedelta
from database import get_db_connection


def render(user):

    st.header("🔔 Notifications & Alerts")

    conn = get_db_connection()

    try:

        # Ensure each medicine has its own packaging conversion values.
        medicine_columns = [
            row[1] for row in conn.execute(
                "PRAGMA table_info(medicines)"
            ).fetchall()
        ]

        if "pads_per_box" not in medicine_columns:
            conn.execute(
                "ALTER TABLE medicines ADD COLUMN pads_per_box INTEGER NOT NULL DEFAULT 10"
            )

        if "pcs_per_pad" not in medicine_columns:
            conn.execute(
                "ALTER TABLE medicines ADD COLUMN pcs_per_pad INTEGER NOT NULL DEFAULT 10"
            )

        conn.commit()

        today = date.today()
        alert_date = today + timedelta(days=30)

        today_str = today.isoformat()
        alert_date_str = alert_date.isoformat()

        # ==================================================
        # HELPER: GET PO NUMBER FOR A BATCH
        # ==================================================

        def get_po_numbers(batch_ids):

            if not batch_ids:
                return {}

            placeholders = ",".join(
                ["?"] * len(batch_ids)
            )

            transactions = pd.read_sql_query(
                f"""
                SELECT
                    batch_id,
                    notes,
                    id
                FROM stock_transactions
                WHERE batch_id IN ({placeholders})
                  AND transaction_type = 'IN'
                ORDER BY id DESC
                """,
                conn,
                params=batch_ids
            )

            po_map = {}

            for _, tx in transactions.iterrows():

                batch_id = tx["batch_id"]

                if batch_id in po_map:
                    continue

                raw_notes = str(tx["notes"] or "")

                po_number = "—"

                if raw_notes.startswith("HISTORY_META:"):

                    try:

                        metadata = json.loads(
                            raw_notes[len("HISTORY_META:"):]
                        )

                        po_number = (
                            metadata.get("po_number") or "—"
                        )

                    except (json.JSONDecodeError, TypeError):

                        po_number = "—"

                po_map[batch_id] = po_number

            return po_map

        # ==================================================
        # TOTAL VALID STOCK PER MEDICINE
        # EXCLUDE EXPIRED BATCHES
        # ==================================================

        medicines = pd.read_sql_query(
            """
            SELECT
                m.id,
                m.name,
                COALESCE(m.pads_per_box, 10) AS pads_per_box,
                COALESCE(m.pcs_per_pad, 10) AS pcs_per_pad,
                COALESCE(m.pads_per_box, 10) * COALESCE(m.pcs_per_pad, 10) AS low_stock_limit,
                COALESCE(
                    SUM(
                        CASE
                            WHEN b.quantity > 0
                             AND date(b.expiration_date) >= date(?)
                            THEN b.quantity
                            ELSE 0
                        END
                    ), 0
                ) AS total_stock
            FROM medicines m
            LEFT JOIN inventory_batches b
                ON m.id = b.medicine_id
            GROUP BY m.id, m.name
            ORDER BY m.name ASC
            """,
            conn,
            params=[today_str]
        )

        out_stock = medicines[
            medicines["total_stock"] <= 0
        ].copy()

        low_stock = medicines[
            (medicines["total_stock"] > 0)
            & (medicines["total_stock"] <= medicines["low_stock_limit"])
        ].copy()

        # ==================================================
        # LOW STOCK BATCH DETAILS WITH PO NUMBER
        # ==================================================

        low_stock_batches = pd.DataFrame(
            columns=[
                "PO Number",
                "Batch Number",
                "Medicine",
                "Quantity",
                "Low Stock Limit",
                "Packaging",
                "Expiration Date"
            ]
        )

        if not low_stock.empty:

            low_ids = low_stock["id"].astype(int).tolist()

            placeholders = ",".join(
                ["?"] * len(low_ids)
            )

            low_stock_batches = pd.read_sql_query(
                f"""
                SELECT
                    b.id AS batch_id,
                    COALESCE(b.batch_number, '—') AS batch_number,
                    m.name,
                    b.quantity,
                    COALESCE(m.pads_per_box, 10) AS pads_per_box,
                    COALESCE(m.pcs_per_pad, 10) AS pcs_per_pad,
                    COALESCE(m.pads_per_box, 10) * COALESCE(m.pcs_per_pad, 10) AS low_stock_limit,
                    COALESCE(b.expiration_date, '—') AS expiration_date
                FROM inventory_batches b
                JOIN medicines m
                    ON m.id = b.medicine_id
                WHERE m.id IN ({placeholders})
                  AND b.quantity > 0
                  AND date(b.expiration_date) >= date(?)
                ORDER BY
                    m.name ASC,
                    date(b.expiration_date) ASC
                """,
                conn,
                params=low_ids + [today_str]
            )

            if not low_stock_batches.empty:

                po_map = get_po_numbers(
                    low_stock_batches["batch_id"].tolist()
                )

                low_stock_batches["PO Number"] = (
                    low_stock_batches["batch_id"]
                    .map(po_map)
                    .fillna("—")
                )

                low_stock_batches = low_stock_batches.rename(
                    columns={
                        "batch_number": "Batch Number",
                        "name": "Medicine",
                        "quantity": "Quantity",
                        "low_stock_limit": "Low Stock Limit",
                        "expiration_date": "Expiration Date"
                    }
                )

                low_stock_batches["Packaging"] = low_stock_batches.apply(
                    lambda row: (
                        f"{int(row['pads_per_box'])} PAD/BOX × "
                        f"{int(row['pcs_per_pad'])} PCS/PAD"
                    ),
                    axis=1
                )

                low_stock_batches["Low Stock Limit"] = (
                    low_stock_batches["Low Stock Limit"].astype(int).map(
                        lambda value: f"{value:,} PCS"
                    )
                )

                low_stock_batches = low_stock_batches[
                    [
                        "PO Number",
                        "Batch Number",
                        "Medicine",
                        "Quantity",
                        "Low Stock Limit",
                        "Packaging",
                        "Expiration Date"
                    ]
                ]

        # ==================================================
        # OUT OF STOCK TABLE
        # ==================================================

        out_stock_table = pd.DataFrame({
            "PO Number": ["—"] * len(out_stock),
            "Batch Number": ["—"] * len(out_stock),
            "Medicine": out_stock["name"].tolist(),
            "Quantity": [0] * len(out_stock),
            "Expiration Date": ["—"] * len(out_stock)
        })

        # ==================================================
        # EXPIRED BATCHES WITH PO NUMBER
        # ==================================================

        expired = pd.read_sql_query(
            """
            SELECT
                b.id AS batch_id,
                COALESCE(b.batch_number, '—') AS batch_number,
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
            params=[today_str]
        )

        if not expired.empty:

            po_map = get_po_numbers(
                expired["batch_id"].tolist()
            )

            expired["PO Number"] = (
                expired["batch_id"]
                .map(po_map)
                .fillna("—")
            )

            expired = expired.rename(
                columns={
                    "batch_number": "Batch Number",
                    "name": "Medicine",
                    "quantity": "Quantity",
                    "expiration_date": "Expiration Date"
                }
            )

            expired = expired[
                [
                    "PO Number",
                    "Batch Number",
                    "Medicine",
                    "Quantity",
                    "Expiration Date"
                ]
            ]

        else:

            expired = pd.DataFrame(
                columns=[
                    "PO Number",
                    "Batch Number",
                    "Medicine",
                    "Quantity",
                    "Expiration Date"
                ]
            )

        # ==================================================
        # NEAR EXPIRY WITH PO NUMBER
        # ==================================================

        near = pd.read_sql_query(
            """
            SELECT
                b.id AS batch_id,
                COALESCE(b.batch_number, '—') AS batch_number,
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
            params=[
                today_str,
                alert_date_str
            ]
        )

        if not near.empty:

            po_map = get_po_numbers(
                near["batch_id"].tolist()
            )

            near["PO Number"] = (
                near["batch_id"]
                .map(po_map)
                .fillna("—")
            )

            near = near.rename(
                columns={
                    "batch_number": "Batch Number",
                    "name": "Medicine",
                    "quantity": "Quantity",
                    "expiration_date": "Expiration Date"
                }
            )

            near = near[
                [
                    "PO Number",
                    "Batch Number",
                    "Medicine",
                    "Quantity",
                    "Expiration Date"
                ]
            ]

        else:

            near = pd.DataFrame(
                columns=[
                    "PO Number",
                    "Batch Number",
                    "Medicine",
                    "Quantity",
                    "Expiration Date"
                ]
            )

        # ==================================================
        # ALERT SUMMARY
        # ==================================================

        st.markdown("### 📊 Alert Summary")

        c1, c2, c3, c4 = st.columns(4)

        c1.metric(
            "🔴 Out of Stock",
            len(out_stock)
        )

        c2.metric(
            "🟡 Low Stock",
            len(low_stock)
        )

        c3.metric(
            "☣️ Expired",
            len(expired)
        )

        c4.metric(
            "⏳ Near Expiry",
            len(near)
        )

        st.markdown("---")

        # ==================================================
        # ALERT TABLES
        # ==================================================

        c1, c2 = st.columns(2)

        # ----------------------------------------------
        # LEFT: STOCK ALERTS
        # ----------------------------------------------

        with c1:

            st.subheader("🔴 Out of Stock")

            if out_stock_table.empty:

                st.success(
                    "No out-of-stock medicines."
                )

            else:

                st.dataframe(
                    out_stock_table,
                    width="stretch",
                    hide_index=True
                )

            st.subheader("🟡 Low Stock")

            st.caption(
                "Low stock is calculated separately for each medicine: "
                "PADS per BOX × PCS per PAD."
            )

            if low_stock_batches.empty:

                st.info(
                    "No low stock warnings."
                )

            else:

                st.dataframe(
                    low_stock_batches,
                    width="stretch",
                    hide_index=True
                )

        # ----------------------------------------------
        # RIGHT: EXPIRATION ALERTS
        # ----------------------------------------------

        with c2:

            st.subheader("☣️ Expired")

            if expired.empty:

                st.success(
                    "No expired inventory."
                )

            else:

                st.error(
                    f"⚠️ {len(expired)} expired batch(es) found."
                )

                st.dataframe(
                    expired,
                    width="stretch",
                    hide_index=True
                )

            st.subheader("⏳ Near Expiry")

            st.caption(
                "Medicines expiring within the next 30 days."
            )

            if near.empty:

                st.info(
                    "No near-expiry medicines."
                )

            else:

                st.warning(
                    f"⏳ {len(near)} batch(es) expiring within 30 days."
                )

                st.dataframe(
                    near,
                    width="stretch",
                    hide_index=True
                )

    except Exception as e:

        st.error(
            "⚠️ Unable to load notifications and alerts."
        )

        st.exception(e)

    finally:

        conn.close()
