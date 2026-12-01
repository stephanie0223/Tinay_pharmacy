
import json
import re
import calendar

import pandas as pd
import streamlit as st

from datetime import date, datetime, timedelta

from database import get_db_connection, log_audit


# ==========================================================
# SUCCESS NOTIFICATION
# ==========================================================

def _set_success_notification(message, icon="✅"):
    st.session_state["success_notification"] = {
        "message": message,
        "icon": icon
    }


def _show_success_notification():
    notification = st.session_state.get("success_notification")

    if notification:
        st.toast(
            notification.get("message", ""),
            icon=notification.get("icon", "✅")
        )
        st.session_state.pop("success_notification", None)


# ==========================================================
# SIX MONTHS EXPIRATION VALIDATION
# ==========================================================

def _six_months_from_today():
    today = date.today()

    target_month_index = today.month - 1 + 6
    target_year = today.year + target_month_index // 12
    target_month = target_month_index % 12 + 1

    target_day = min(
        today.day,
        calendar.monthrange(target_year, target_month)[1]
    )

    return date(target_year, target_month, target_day)


# ==========================================================
# FIFO PRICE AND STOCK ALLOCATION
# ==========================================================

def _get_fifo_plan(conn, medicine_id, quantity):

    remaining = int(quantity)
    total = 0.0
    breakdown = []

    batches = conn.execute(
        """
        SELECT
            id,
            batch_number,
            quantity,
            expiration_date,
            COALESCE(selling_price, 0) AS selling_price
        FROM inventory_batches
        WHERE medicine_id = ?
          AND quantity > 0
          AND date(expiration_date) >= date(?)
        ORDER BY date(expiration_date) ASC, id ASC
        """,
        (medicine_id, date.today().isoformat())
    ).fetchall()

    for batch in batches:
        if remaining <= 0:
            break

        batch_qty = int(batch["quantity"] or 0)
        batch_price = float(batch["selling_price"] or 0)

        take_qty = min(remaining, batch_qty)
        subtotal = take_qty * batch_price

        total += subtotal

        breakdown.append({
            "batch_id": int(batch["id"]),
            "batch_number": batch["batch_number"] or "N/A",
            "expiration_date": batch["expiration_date"],
            "quantity": take_qty,
            "selling_price": batch_price,
            "subtotal": subtotal
        })

        remaining -= take_qty

    if remaining > 0:
        raise ValueError(
            f"Insufficient available stock. Missing {remaining} PCS."
        )

    return total, breakdown


def _calculate_fifo_price(conn, medicine_id, quantity):
    return _get_fifo_plan(conn, medicine_id, quantity)


# ==========================================================
# MAIN RENDER
# ==========================================================

def render(user):

    role = user.get("role", "")

    is_admin = role == "Administrator"
    is_pharmacist = role == "Pharmacist"
    is_staff = role == "Staff"

    # ======================================================
    # ROLE VALIDATION
    # ======================================================

    if not (is_admin or is_pharmacist or is_staff):
        st.error("🚫 You are not authorized to access Inventory Management.")
        st.stop()

    st.header("📦 Inventory Management")

    st.markdown(
        """
        <style>
        .st-key-stock_out_selected_card {
            width: 100%;
            max-width: 620px;
            margin: 0 auto;
            padding: 16px 14px;
            background: #fff7fa;
            border: 1px solid #f3d2df;
            border-radius: 18px;
        }

        .st-key-stock_out_summary_card {
            background: #fff5f8;
            border: 1px solid #f5d5e1;
            border-radius: 12px;
            padding: 12px;
            margin-top: 12px;
        }

        .stock-summary-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 12px;
            color: #444;
            font-size: 14px;
        }

        .stock-summary-value {
            color: #e60073;
            font-weight: 700;
        }

        .stock-summary-total {
            color: #e60073;
            font-size: 20px;
            font-weight: 800;
        }

        .stock-price {
            color: #e60073;
            font-weight: 700;
            font-size: 14px;
        }
        </style>
        """,
        unsafe_allow_html=True
    )

    _show_success_notification()

    # ======================================================
    # ROLE-BASED TABS
    # ======================================================

    if is_admin:

        tab_stock_in, tab_stock_out, tab_history, tab_supplier_compare = (
            st.tabs([
                "📥 Stock In",
                "📤 Stock Out",
                "📜 History",
                "💰 Supplier Price Comparison"
            ])
        )

    else:

        # Pharmacist and Staff see Stock Out only.
        tab_stock_out = st.container()

        st.info(
            "👨‍⚕️ Limited Inventory Access: "
            "You can only perform Stock Out transactions."
        )

    # ======================================================
    # DATABASE
    # ======================================================

    conn = get_db_connection()

    try:

        today_iso = date.today().isoformat()

        # ==================================================
        # AUTOMATIC EXPIRED STOCK OUT
        # ==================================================

        expired_batches = conn.execute(
            """
            SELECT
                ib.id AS batch_id,
                ib.medicine_id,
                ib.batch_number,
                ib.quantity,
                ib.expiration_date,
                m.name AS medicine_name
            FROM inventory_batches ib
            JOIN medicines m ON m.id = ib.medicine_id
            WHERE ib.quantity > 0
              AND date(ib.expiration_date) < date(?)
            ORDER BY date(ib.expiration_date), ib.id
            """,
            (today_iso,)
        ).fetchall()

        try:

            for expired in expired_batches:

                expired_qty = int(expired["quantity"] or 0)

                if expired_qty <= 0:
                    continue

                result = conn.execute(
                    """
                    UPDATE inventory_batches
                    SET quantity = 0
                    WHERE id = ?
                      AND quantity = ?
                    """,
                    (int(expired["batch_id"]), expired_qty)
                )

                if result.rowcount == 1:

                    expiry_note = (
                        "EXPIRED: Automatically stocked out because "
                        f"the expiration date ({expired['expiration_date']}) "
                        "has passed. "
                        f"Batch: {expired['batch_number'] or 'N/A'}"
                    )

                    conn.execute(
                        """
                        INSERT INTO stock_transactions
                        (
                            medicine_id,
                            batch_id,
                            transaction_type,
                            quantity,
                            notes,
                            user_id
                        )
                        VALUES (?, ?, 'OUT', ?, ?, ?)
                        """,
                        (
                            int(expired["medicine_id"]),
                            int(expired["batch_id"]),
                            expired_qty,
                            expiry_note,
                            user.get("id")
                        )
                    )

                    try:
                        log_audit(
                            user["id"],
                            user.get("username", "System"),
                            "Automatic Expired Stock Out",
                            (
                                f"{expired['medicine_name']}: "
                                f"-{expired_qty} PCS | "
                                f"Batch: {expired['batch_number'] or 'N/A'} | "
                                f"Expired: {expired['expiration_date']}"
                            )
                        )
                    except Exception:
                        pass

            conn.commit()

        except Exception as e:
            conn.rollback()
            st.error(f"Unable to process expired inventory: {e}")

        # ==================================================
        # ENSURE SELLING PRICE COLUMN EXISTS
        # ==================================================

        batch_columns = [
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(inventory_batches)"
            ).fetchall()
        ]

        if "selling_price" not in batch_columns:
            conn.execute(
                """
                ALTER TABLE inventory_batches
                ADD COLUMN selling_price REAL DEFAULT 0
                """
            )
            conn.commit()

        # Per-medicine packaging conversion used by Low Stock Alerts.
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

        # ==================================================
        # MEDICINES
        # ==================================================

        medicines = pd.read_sql_query(
            """
            SELECT id, name
            FROM medicines
            ORDER BY name
            """,
            conn
        )

        med_dict = {}

        if not medicines.empty:
            med_dict = dict(
                zip(medicines["name"], medicines["id"])
            )

        # ==================================================
        # SUPPLIERS
        # ==================================================

        suppliers = pd.read_sql_query(
            """
            SELECT id, name
            FROM suppliers
            ORDER BY name
            """,
            conn
        )

        supplier_dict = {}

        if not suppliers.empty:
            supplier_dict = dict(
                zip(suppliers["name"], suppliers["id"])
            )

        # ==================================================
        # STOCK IN - ADMINISTRATOR ONLY
        # ==================================================

        if is_admin:

            with tab_stock_in:

                st.subheader("📥 Add Medicine Stock")

                st.caption(
                    "Add new medicine quantities to pharmacy inventory."
                )

                st.divider()

                if med_dict:

                    quantity_unit = st.selectbox(
                        "📦 Quantity Unit",
                        ["BOX", "PAD", "PCS"],
                        key="stock_in_quantity_unit"
                    )

                    with st.form("stock_in_form"):

                        medicine = st.selectbox(
                            "💊 Medicine",
                            list(med_dict),
                            key="stock_in_medicine"
                        )

                        supplier = st.selectbox(
                            "🏢 Supplier",
                            ["None"] + list(supplier_dict),
                            key="stock_in_supplier"
                        )

                        po_number = st.text_input(
                            "📄 PO Number (Purchase Order)",
                            placeholder="Example: PO-2026-001",
                            key="stock_in_po_number"
                        ).strip()

                        batch = st.text_input(
                            "📋 Batch Number",
                            value="BATCH-" + datetime.now().strftime(
                                "%Y%m%d%H%M"
                            ),
                            key="stock_in_batch"
                        )

                        pads_per_box = st.number_input(
                            "📦 Pads per Box (for this medicine)",
                            min_value=1,
                            step=1,
                            value=10,
                            key="stock_in_pads_per_box"
                        )

                        pcs_per_pad = st.number_input(
                            "💊 PCS per Pad (for this medicine)",
                            min_value=1,
                            step=1,
                            value=10,
                            key="stock_in_pcs_per_pad"
                        )

                        if quantity_unit == "PCS":

                            pcs_quantity = st.number_input(
                                "💊 Number of Pieces",
                                min_value=1,
                                step=1,
                                value=1,
                                key="stock_in_pcs_quantity"
                            )

                            stock_quantity = int(pcs_quantity)
                            quantity_details = f"{pcs_quantity} PCS"

                        elif quantity_unit == "PAD":

                            package_quantity = st.number_input(
                                "📦 Number of Pads",
                                min_value=1,
                                step=1,
                                value=1,
                                key="stock_in_pad_quantity"
                            )

                            stock_quantity = int(package_quantity) * int(pcs_per_pad)
                            quantity_details = (
                                f"{package_quantity} PAD x {pcs_per_pad} PCS"
                            )

                        else:

                            package_quantity = st.number_input(
                                "📦 Number of Boxes",
                                min_value=1,
                                step=1,
                                value=1,
                                key="stock_in_box_quantity"
                            )

                            stock_quantity = (
                                int(package_quantity)
                                * int(pads_per_box)
                                * int(pcs_per_pad)
                            )
                            quantity_details = (
                                f"{package_quantity} BOX x {pads_per_box} PAD/BOX "
                                f"x {pcs_per_pad} PCS/PAD"
                            )

                        st.info(
                            f"📦 Total Stock to Add: "
                            f"{stock_quantity:,} PCS"
                        )

                        minimum_expiration_date = (
                            _six_months_from_today()
                        )

                        st.caption(
                            "⚠️ Stock In policy: medicines must have "
                            "at least 6 months remaining before expiration."
                        )

                        expiration = st.date_input(
                            "📅 Expiration Date "
                            "(minimum 6 months remaining)",
                            value=max(
                                date.today() + timedelta(days=365),
                                minimum_expiration_date
                            ),
                            min_value=minimum_expiration_date,
                            key="stock_in_expiration"
                        )

                        unit_cost = st.number_input(
                            "💰 Unit Cost (per PCS)",
                            min_value=0.0,
                            value=0.0,
                            step=0.01,
                            format="%.2f",
                            key="stock_in_unit_cost"
                        )

                        selling_price = st.number_input(
                            "🏷️ Selling Price (per PCS)",
                            min_value=0.0,
                            value=0.0,
                            step=0.01,
                            format="%.2f",
                            key="stock_in_selling_price"
                        )

                        total_cost = float(unit_cost) * stock_quantity

                        st.metric(
                            "Total Cost",
                            f"₱{total_cost:,.2f}"
                        )

                        notes = st.text_input(
                            "📝 Notes",
                            key="stock_in_notes"
                        )

                        submit = st.form_submit_button(
                            "📥 Record Stock In",
                            width="stretch"
                        )

                        if submit:

                            med_id = med_dict[medicine]
                            supplier_id = supplier_dict.get(supplier)

                            if not batch.strip():

                                st.error("❌ Please enter a batch number.")

                            elif expiration < _six_months_from_today():

                                st.error(
                                    "❌ Stock In is not allowed. The "
                                    "medicine must have at least 6 months "
                                    "remaining before expiration."
                                )

                            else:

                                try:

                                    cur = conn.cursor()

                                    # Save the latest packaging conversion for this medicine.
                                    cur.execute(
                                        """
                                        UPDATE medicines
                                        SET pads_per_box = ?, pcs_per_pad = ?
                                        WHERE id = ?
                                        """,
                                        (int(pads_per_box), int(pcs_per_pad), med_id)
                                    )

                                    cur.execute(
                                        """
                                        INSERT INTO inventory_batches
                                        (
                                            medicine_id,
                                            supplier_id,
                                            batch_number,
                                            quantity,
                                            expiration_date,
                                            selling_price
                                        )
                                        VALUES (?, ?, ?, ?, ?, ?)
                                        """,
                                        (
                                            med_id,
                                            supplier_id,
                                            batch.strip(),
                                            stock_quantity,
                                            expiration.isoformat(),
                                            float(selling_price)
                                        )
                                    )

                                    batch_id = cur.lastrowid

                                    cur.execute(
                                        """
                                        INSERT INTO stock_transactions
                                        (
                                            medicine_id,
                                            batch_id,
                                            transaction_type,
                                            quantity,
                                            notes,
                                            user_id
                                        )
                                        VALUES (?, ?, 'IN', ?, ?, ?)
                                        """,
                                        (
                                            med_id,
                                            batch_id,
                                            stock_quantity,
                                            "HISTORY_META:" + json.dumps({
                                                "po_number": po_number,
                                                "supplier": (
                                                    supplier
                                                    if supplier != "None"
                                                    else ""
                                                ),
                                                "quantity_unit": quantity_unit,
                                                "quantity_details": quantity_details,
                                                "pads_per_box": int(pads_per_box),
                                                "pcs_per_pad": int(pcs_per_pad),
                                                "low_stock_limit_pcs": int(pads_per_box) * int(pcs_per_pad),
                                                "unit_cost": float(unit_cost),
                                                "selling_price": float(selling_price),
                                                "total_cost": float(total_cost),
                                                "notes": notes.strip()
                                            }),
                                            user["id"]
                                        )
                                    )

                                    conn.commit()

                                    log_audit(
                                        user["id"],
                                        user["username"],
                                        "Stock In",
                                        (
                                            f"{medicine}: +{stock_quantity} PCS "
                                            f"(Received: {quantity_details}) "
                                            f"| Selling Price: "
                                            f"₱{selling_price:,.2f}/PCS"
                                        )
                                    )

                                    _set_success_notification(
                                        (
                                            f"Stock In Already Done — "
                                            f"{medicine} +{stock_quantity} PCS "
                                            "successfully added."
                                        ),
                                        icon="📥"
                                    )

                                    st.rerun()

                                except Exception as e:
                                    conn.rollback()
                                    st.error(f"❌ Stock In failed: {e}")

                else:
                    st.warning(
                        "⚠️ No medicines available. "
                        "Please add a medicine first."
                    )

        # ==================================================
        # STOCK OUT - ADMIN / PHARMACIST / STAFF
        # ==================================================

        with tab_stock_out:

            st.subheader("📤 Stock Out")

            st.caption(
                "Select medicines, enter quantities, and see the "
                "actual selling price of each FIFO batch."
            )

            st.divider()

            if med_dict:

                stock_cards = pd.read_sql_query(
                    """
                    SELECT
                        m.id AS medicine_id,
                        m.name AS medicine_name,
                        COALESCE(m.pads_per_box, 10) AS pads_per_box,
                        COALESCE(m.pcs_per_pad, 10) AS pcs_per_pad,
                        COALESCE(m.pads_per_box, 10) * COALESCE(m.pcs_per_pad, 10) AS low_stock_limit,
                        COALESCE(SUM(ib.quantity), 0) AS current_stock
                    FROM medicines m
                    LEFT JOIN inventory_batches ib
                        ON ib.medicine_id = m.id
                       AND ib.quantity > 0
                       AND date(ib.expiration_date) >= date(?)
                    GROUP BY m.id, m.name
                    ORDER BY m.name
                    """,
                    conn,
                    params=[today_iso]
                )

                selected_ids = st.session_state.get(
                    "stock_out_selected_medicine_ids",
                    []
                )

                selected_ids = [
                    int(item) for item in selected_ids
                ]

                valid_ids = set(
                    stock_cards["medicine_id"].astype(int).tolist()
                )

                selected_ids = [
                    item for item in selected_ids
                    if item in valid_ids
                ]

                st.session_state[
                    "stock_out_selected_medicine_ids"
                ] = selected_ids

                # SEARCH

                search_text = st.text_input(
                    "🔍 Search Medicine",
                    placeholder="Type a medicine name to search...",
                    key="stock_out_medicine_search"
                ).strip()

                if search_text:

                    visible_cards = stock_cards[
                        stock_cards["medicine_name"].str.contains(
                            search_text,
                            case=False,
                            na=False,
                            regex=False
                        )
                    ].copy()

                else:
                    visible_cards = stock_cards.copy()

                selection_col, quantity_col = st.columns(
                    [2, 1],
                    gap="large"
                )

                # LEFT: MEDICINE SELECTION (SCROLLABLE + IMAGE UPLOAD)

                with selection_col:

                    st.markdown("#### 💊 Select Medicines")
                    st.caption(f"{len(selected_ids)} medicine(s) selected.")

                    # Store medicine images in the database, so they persist across reruns.
                    conn.execute("""
                        CREATE TABLE IF NOT EXISTS stock_out_medicine_images (
                            medicine_id INTEGER PRIMARY KEY,
                            image_data BLOB NOT NULL,
                            mime_type TEXT
                        )
                    """)
                    conn.commit()

                    if visible_cards.empty:
                        st.warning("No medicines match your search.")
                    else:
                        # Fixed-height container provides an internal scroll bar.
                        with st.container(height=650, border=True):
                            card_columns = st.columns(2)

                            for index, medicine_row in visible_cards.iterrows():
                                medicine_id = int(medicine_row["medicine_id"])
                                medicine_name = str(medicine_row["medicine_name"])
                                current_stock = int(medicine_row["current_stock"] or 0)

                                with card_columns[index % 2]:
                                    with st.container(border=True):
                                        st.markdown(f"**💊 {medicine_name}**")

                                        image_record = conn.execute(
                                            "SELECT image_data, mime_type FROM stock_out_medicine_images WHERE medicine_id = ?",
                                            (medicine_id,)
                                        ).fetchone()
                                        if image_record and image_record[0]:
                                            st.image(image_record[0], use_container_width=True)
                                        else:
                                            st.caption("📷 No medicine picture yet")

                                        uploaded_image = st.file_uploader(
                                            "Add / change medicine picture",
                                            type=["png", "jpg", "jpeg", "webp"],
                                            key=f"stock_out_image_upload_{medicine_id}"
                                        )
                                        if uploaded_image is not None:
                                            conn.execute(
                                                "INSERT OR REPLACE INTO stock_out_medicine_images (medicine_id, image_data, mime_type) VALUES (?, ?, ?)",
                                                (medicine_id, uploaded_image.getvalue(), uploaded_image.type)
                                            )
                                            conn.commit()
                                            st.success("Picture saved")
                                            st.rerun()

                                        st.metric("Available Stock", f"{current_stock:,} PCS")
                                        if current_stock <= 0:
                                            st.caption("🔴 Out of stock")
                                        elif current_stock <= int(medicine_row["low_stock_limit"]):
                                            st.caption("🟠 Low stock — limit: "
                                                       f"{int(medicine_row['low_stock_limit']):,} PCS")
                                        else:
                                            st.caption("🟢 Available")

                                        if medicine_id in selected_ids:
                                            st.button("✅ Added", key=f"stock_out_added_{medicine_id}",
                                                      width="stretch", disabled=True)
                                        elif st.button("➕ Add", key=f"stock_out_add_{medicine_id}",
                                                       width="stretch", disabled=(current_stock <= 0)):
                                            selected_ids.append(medicine_id)
                                            st.session_state["stock_out_selected_medicine_ids"] = sorted(set(selected_ids))
                                            st.rerun()

                    st.session_state["stock_out_selected_medicine_ids"] = sorted(set(selected_ids))

                # SELECTED MEDICINES

                selected_rows = stock_cards[
                    stock_cards["medicine_id"].isin(
                        st.session_state[
                            "stock_out_selected_medicine_ids"
                        ]
                    )
                ].copy()

                # RIGHT: QUANTITY AND PRICE

                with quantity_col:

                    with st.container(
                        key="stock_out_selected_card",
                        border=True
                    ):

                        st.markdown(
                            "#### 📤 Stock Out Selected Medicines"
                        )

                        if not selected_rows.empty:

                            st.info(
                                "FIFO is used. The selling price "
                                "comes from the actual batch being deducted."
                            )

                            quantities = {}
                            total_price = 0.0
                            price_details = {}

                            with st.container(height=450, border=False):

                                for _, selected_row in selected_rows.iterrows():

                                    med_id = int(
                                        selected_row["medicine_id"]
                                    )

                                    medicine_name = str(
                                        selected_row["medicine_name"]
                                    )

                                    current_stock = int(
                                        selected_row["current_stock"] or 0
                                    )

                                    medicine_col, remove_col = st.columns(
                                        [4, 1]
                                    )

                                    with medicine_col:
                                        st.markdown(
                                            f"**💊 {medicine_name}**"
                                        )

                                    with remove_col:

                                        if st.button(
                                            "Remove",
                                            key=f"remove_stock_out_{med_id}",
                                            help="Remove this medicine",
                                            width="stretch"
                                        ):

                                            updated_ids = st.session_state[
                                                "stock_out_selected_medicine_ids"
                                            ]

                                            st.session_state[
                                                "stock_out_selected_medicine_ids"
                                            ] = [
                                                item for item in updated_ids
                                                if int(item) != med_id
                                            ]

                                            st.rerun()

                                    st.caption(
                                        f"Available: {current_stock:,} PCS"
                                    )

                                    quantities[med_id] = st.number_input(
                                        f"Quantity to remove — {medicine_name}",
                                        min_value=1,
                                        max_value=max(1, current_stock),
                                        value=1,
                                        step=1,
                                        key=f"stock_out_multi_quantity_{med_id}",
                                        disabled=(current_stock <= 0)
                                    )

                                    medicine_total, price_breakdown = (
                                        _calculate_fifo_price(
                                            conn,
                                            med_id,
                                            quantities[med_id]
                                        )
                                    )

                                    price_details[med_id] = {
                                        "total": medicine_total,
                                        "breakdown": price_breakdown
                                    }

                                    total_price += medicine_total

                                    st.markdown(
                                        "**🏷️ Selling Price Breakdown**"
                                    )

                                    for item in price_breakdown:

                                        st.caption(
                                            f"Batch {item['batch_number']} | "
                                            f"Expiration: {item['expiration_date']} | "
                                            f"{item['quantity']} PCS × "
                                            f"₱{item['selling_price']:,.2f} "
                                            f"= ₱{item['subtotal']:,.2f}"
                                        )

                                    st.markdown(
                                        f"""
                                        <div class="stock-price">
                                            Subtotal: ₱{medicine_total:,.2f}
                                        </div>
                                        """,
                                        unsafe_allow_html=True
                                    )

                                    st.divider()

                            # SUMMARY

                            total_items = len(selected_rows)

                            total_quantity = sum(
                                int(qty) for qty in quantities.values()
                            )

                            with st.container(
                                key="stock_out_summary_card"
                            ):

                                st.markdown(
                                    f"""
                                    <div class="stock-summary-row">
                                        <span>Total Items</span>
                                        <span class="stock-summary-value">
                                            {total_items}
                                        </span>
                                    </div>

                                    <div class="stock-summary-row">
                                        <span>Total Quantity</span>
                                        <span class="stock-summary-value">
                                            {total_quantity:,} PCS
                                        </span>
                                    </div>

                                    <div class="stock-summary-row"
                                         style="margin-bottom: 0;">
                                        <span>Total Amount</span>
                                        <span class="stock-summary-total">
                                            ₱{total_price:,.2f}
                                        </span>
                                    </div>
                                    """,
                                    unsafe_allow_html=True
                                )

                            notes = st.text_input(
                                "📝 Reason / Notes",
                                key="stock_out_multi_notes"
                            )

                            submit = st.button(
                                "📤 Stock Out All Selected",
                                key="stock_out_submit_all_selected",
                                width="stretch",
                                type="primary"
                            )

                        else:

                            st.caption(
                                "Select one or more medicines from "
                                "the left to enter quantities here."
                            )

                            submit = False
                            quantities = {}
                            price_details = {}
                            total_price = 0.0

                # PROCESS STOCK OUT

                if submit:

                    try:

                        stock_plan = []

                        # VALIDATE STOCK

                        for _, selected_row in selected_rows.iterrows():

                            med_id = int(selected_row["medicine_id"])
                            medicine_name = str(
                                selected_row["medicine_name"]
                            )

                            requested = int(quantities[med_id])

                            latest_stock = conn.execute(
                                """
                                SELECT COALESCE(SUM(quantity), 0)
                                FROM inventory_batches
                                WHERE medicine_id = ?
                                  AND quantity > 0
                                  AND date(expiration_date) >= date(?)
                                """,
                                (med_id, today_iso)
                            ).fetchone()[0]

                            latest_stock = int(latest_stock or 0)

                            if requested < 1:
                                raise Exception(
                                    f"Enter at least 1 PCS for {medicine_name}."
                                )

                            if requested > latest_stock:
                                raise Exception(
                                    f"Insufficient stock for {medicine_name}. "
                                    f"Available: {latest_stock} PCS; "
                                    f"requested: {requested} PCS."
                                )

                            actual_total, actual_breakdown = _get_fifo_plan(
                                conn,
                                med_id,
                                requested
                            )

                            stock_plan.append({
                                "medicine_id": med_id,
                                "medicine_name": medicine_name,
                                "quantity": requested,
                                "total": actual_total,
                                "breakdown": actual_breakdown
                            })

                        # DEDUCT FIFO BATCHES

                        for item in stock_plan:

                            med_id = item["medicine_id"]

                            for batch_item in item["breakdown"]:

                                batch_id = batch_item["batch_id"]
                                deduct = batch_item["quantity"]

                                update_result = conn.execute(
                                    """
                                    UPDATE inventory_batches
                                    SET quantity = quantity - ?
                                    WHERE id = ?
                                      AND medicine_id = ?
                                      AND quantity >= ?
                                      AND date(expiration_date) >= date(?)
                                    """,
                                    (
                                        deduct,
                                        batch_id,
                                        med_id,
                                        deduct,
                                        today_iso
                                    )
                                )

                                if update_result.rowcount != 1:
                                    raise Exception(
                                        "Stock changed while processing "
                                        f"{item['medicine_name']}. "
                                        "Please try again."
                                    )

                            transaction_notes = (
                                notes.strip() or "No notes"
                            )

                            transaction_notes += (
                                f" | Selling Amount: ₱{item['total']:,.2f}"
                            )

                            transaction_notes += (
                                " | FIFO Batch Details: "
                                + json.dumps([
                                    {
                                        "batch": b["batch_number"],
                                        "quantity": b["quantity"],
                                        "selling_price": b["selling_price"],
                                        "subtotal": b["subtotal"]
                                    }
                                    for b in item["breakdown"]
                                ])
                            )

                            conn.execute(
                                """
                                INSERT INTO stock_transactions
                                (
                                    medicine_id,
                                    transaction_type,
                                    quantity,
                                    notes,
                                    user_id
                                )
                                VALUES (?, 'OUT', ?, ?, ?)
                                """,
                                (
                                    med_id,
                                    item["quantity"],
                                    transaction_notes,
                                    user["id"]
                                )
                            )

                        conn.commit()

                        # AUDIT AND SUCCESS SUMMARY

                        summary_parts = []

                        actual_grand_total = sum(
                            item["total"] for item in stock_plan
                        )

                        for item in stock_plan:

                            med_id = item["medicine_id"]

                            new_stock = conn.execute(
                                """
                                SELECT COALESCE(SUM(quantity), 0)
                                FROM inventory_batches
                                WHERE medicine_id = ?
                                """,
                                (med_id,)
                            ).fetchone()[0]

                            new_stock = int(new_stock or 0)

                            log_audit(
                                user["id"],
                                user["username"],
                                "Stock Out",
                                (
                                    f"{item['medicine_name']}: "
                                    f"-{item['quantity']} PCS | "
                                    f"Amount: ₱{item['total']:,.2f} | "
                                    f"Remaining: {new_stock} PCS"
                                )
                            )

                            summary_parts.append(
                                f"{item['medicine_name']} "
                                f"-{item['quantity']} PCS "
                                f"(₱{item['total']:,.2f})"
                            )

                        st.session_state[
                            "stock_out_selected_medicine_ids"
                        ] = []

                        _set_success_notification(
                            (
                                "Stock Out completed — "
                                + "; ".join(summary_parts)
                                + f" | Total Amount: "
                                f"₱{actual_grand_total:,.2f}"
                            ),
                            icon="📤"
                        )

                        st.rerun()

                    except Exception as e:

                        conn.rollback()

                        st.error(f"❌ Stock Out failed: {e}")

            else:

                st.warning(
                    "⚠️ No medicines available. "
                    "Please add a medicine first."
                )

        # ==================================================
        # HISTORY - ADMINISTRATOR ONLY
        # ==================================================

        if is_admin:

            with tab_history:

                st.subheader("📜 Stock Transaction History")

                st.caption(
                    "All Stock In, Stock Out, and Void transactions."
                )

                st.divider()

                df = pd.read_sql_query(
                    """
                    SELECT
                        st.id AS transaction_id,
                        st.batch_id,
                        st.medicine_id,
                        m.name AS medicine,
                        st.transaction_type,
                        st.quantity,
                        st.notes,
                        u.username,
                        st.timestamp,
                        COALESCE(ib.batch_number, '') AS batch_number,
                        COALESCE(sup.name, '') AS supplier
                    FROM stock_transactions st
                    JOIN medicines m ON st.medicine_id = m.id
                    LEFT JOIN inventory_batches ib ON st.batch_id = ib.id
                    LEFT JOIN suppliers sup ON ib.supplier_id = sup.id
                    LEFT JOIN users u ON st.user_id = u.id
                    WHERE st.transaction_type IN ('IN', 'OUT', 'VOID')
                    ORDER BY st.timestamp DESC, st.id DESC
                    """,
                    conn
                )

                if df.empty:

                    st.info("📭 No stock transactions recorded yet.")

                else:

                    df["notes"] = df["notes"].fillna("")
                    df["username"] = df["username"].fillna("Unknown")
                    df["supplier"] = df["supplier"].fillna("")

                    filter_col1, filter_col2, filter_col3 = st.columns(3)

                    with filter_col1:

                        search = st.text_input(
                            "🔍 Search Product",
                            placeholder="Type a medicine name...",
                            key="history_medicine_search"
                        ).strip()

                    with filter_col2:

                        transaction_filter = st.selectbox(
                            "Type of Transaction",
                            [
                                "All Transactions",
                                "Stock In",
                                "Stock Out",
                                "Void"
                            ],
                            key="history_transaction_filter"
                        )

                    with filter_col3:

                        supplier_options = sorted([
                            s for s in df["supplier"].dropna().unique().tolist()
                            if str(s).strip()
                        ])

                        supplier_filter = st.selectbox(
                            "Supplier",
                            ["All Suppliers"] + supplier_options,
                            key="history_supplier_filter"
                        )

                    filter_col4, filter_col5 = st.columns(2)

                    with filter_col4:

                        batch_search = st.text_input(
                            "🔎 Search Batch Number",
                            placeholder="Type a batch number...",
                            key="history_batch_search"
                        ).strip()

                    with filter_col5:

                        date_filter_enabled = st.checkbox(
                            "Filter by date",
                            value=False,
                            key="history_date_filter_enabled"
                        )

                    date_range = None

                    if date_filter_enabled:

                        timestamp_dates = pd.to_datetime(
                            df["timestamp"],
                            errors="coerce"
                        ).dt.date

                        min_date = timestamp_dates.min()
                        max_date = timestamp_dates.max()

                        if pd.notna(min_date) and pd.notna(max_date):

                            date_range = st.date_input(
                                "Date Range",
                                value=(min_date, max_date),
                                min_value=min_date,
                                max_value=max_date,
                                key="history_date_range"
                            )

                    filtered_df = df.copy()

                    if search:
                        filtered_df = filtered_df[
                            filtered_df["medicine"].str.contains(
                                search,
                                case=False,
                                na=False,
                                regex=False
                            )
                        ].copy()

                    if transaction_filter != "All Transactions":

                        transaction_type_map = {
                            "Stock In": "IN",
                            "Stock Out": "OUT",
                            "Void": "VOID"
                        }

                        filtered_df = filtered_df[
                            filtered_df["transaction_type"]
                            == transaction_type_map[transaction_filter]
                        ].copy()

                    if supplier_filter != "All Suppliers":

                        filtered_df = filtered_df[
                            filtered_df["supplier"].astype(str).str.casefold()
                            == supplier_filter.casefold()
                        ].copy()

                    if batch_search:

                        filtered_df = filtered_df[
                            filtered_df["batch_number"].astype(str).str.contains(
                                batch_search,
                                case=False,
                                na=False,
                                regex=False
                            )
                        ].copy()

                    if (
                        date_filter_enabled
                        and date_range
                        and len(date_range) == 2
                    ):

                        timestamp_dates = pd.to_datetime(
                            filtered_df["timestamp"],
                            errors="coerce"
                        ).dt.date

                        filtered_df = filtered_df[
                            (timestamp_dates >= date_range[0])
                            & (timestamp_dates <= date_range[1])
                        ].copy()

                    if filtered_df.empty:

                        st.warning(
                            "No transaction history matches the selected filters."
                        )

                    else:

                        rows = []

                        for _, tx in filtered_df.iterrows():

                            tx_type = str(tx["transaction_type"])
                            raw_notes = str(tx["notes"] or "")

                            meta = {}

                            if raw_notes.startswith("HISTORY_META:"):

                                try:
                                    meta = json.loads(
                                        raw_notes[len("HISTORY_META:"):]
                                    )
                                except (json.JSONDecodeError, TypeError):
                                    meta = {}

                            batch_number = str(
                                tx.get("batch_number", "") or ""
                            ).strip()

                            if not batch_number:

                                batch_match = re.search(
                                    r"Batch:\s*([^|\n]+)",
                                    raw_notes,
                                    re.IGNORECASE
                                )

                                if batch_match:
                                    batch_number = batch_match.group(1).strip()

                            qty = int(tx["quantity"] or 0)
                            qty_text = f"{qty:,} PCS"

                            if (
                                tx_type == "IN"
                                and meta.get("quantity_details")
                            ):
                                qty_text = (
                                    f"{meta['quantity_details']} "
                                    f"({qty:,} PCS)"
                                )

                            unit_cost = meta.get("unit_cost")
                            selling_price = meta.get("selling_price")
                            total_cost = meta.get("total_cost")

                            stock_out_amount = "—"

                            if tx_type == "OUT":

                                amount_match = re.search(
                                    r"Selling Amount:\s*₱([\d,]+(?:\.\d{1,2})?)",
                                    raw_notes
                                )

                                if amount_match:
                                    stock_out_amount = (
                                        f"₱{float(amount_match.group(1).replace(',', '')):,.2f}"
                                    )

                            rows.append({
                                "Date": tx["timestamp"],
                                "PO Number": meta.get("po_number") or "—",
                                "Batch Number": batch_number or "—",
                                "Product": tx["medicine"],
                                "Supplier": (
                                    meta.get("supplier")
                                    or tx["supplier"]
                                    or "—"
                                ),
                                "Qty": qty_text,
                                "Unit Cost": (
                                    f"₱{float(unit_cost):,.2f}"
                                    if unit_cost is not None else "—"
                                ),
                                "Selling Price": (
                                    f"₱{float(selling_price):,.2f}"
                                    if selling_price is not None else "—"
                                ),
                                "Total Cost": (
                                    f"₱{float(total_cost):,.2f}"
                                    if total_cost is not None else "—"
                                ),
                                "Stock Out Amount": stock_out_amount,
                                "Reason / Notes": (
                                    "Expired"
                                    if raw_notes.upper().startswith("EXPIRED:")
                                    else (
                                        str(meta.get("notes") or "—")
                                        if raw_notes.startswith("HISTORY_META:")
                                        else (raw_notes.strip() or "—")
                                    )
                                ),
                                "Type of Transaction": {
                                    "IN": "Stock In",
                                    "OUT": "Stock Out",
                                    "VOID": "Void"
                                }.get(tx_type, tx_type)
                            })

                        st.dataframe(
                            pd.DataFrame(rows),
                            width="stretch",
                            hide_index=True
                        )

                        # ----------------------------------
                        # ADMINISTRATOR-ONLY VOID STOCK IN
                        # ----------------------------------

                        stock_in_rows = filtered_df[
                            (filtered_df["transaction_type"] == "IN")
                            & filtered_df["batch_id"].notna()
                        ].copy()

                        if not stock_in_rows.empty:

                            st.divider()
                            st.markdown("#### 🚫 Void Stock In")

                            choices = {
                                (
                                    f"{row['timestamp']} | "
                                    f"{row['medicine']} | "
                                    f"{int(row['quantity'])} PCS | "
                                    f"Transaction #{int(row['transaction_id'])}"
                                ): int(row["transaction_id"])
                                for _, row in stock_in_rows.iterrows()
                            }

                            selected_label = st.selectbox(
                                "Select Stock In transaction to void",
                                list(choices.keys()),
                                key="history_void_stock_in_selection"
                            )

                            selected_id = choices[selected_label]

                            selected_tx = stock_in_rows[
                                stock_in_rows["transaction_id"] == selected_id
                            ].iloc[0]

                            confirm_key = f"confirm_void_{selected_id}"

                            if st.button(
                                "🚫 Void Selected Stock In",
                                key=f"void_stock_in_action_{selected_id}"
                            ):
                                st.session_state[confirm_key] = True

                            if st.session_state.get(confirm_key, False):

                                st.warning(
                                    f"Confirm voiding "
                                    f"{selected_tx['medicine']} — "
                                    f"{int(selected_tx['quantity'])} PCS? "
                                    "This will remove the original Stock In "
                                    "quantity from its batch."
                                )

                                yes_col, no_col = st.columns(2)

                                with yes_col:

                                    if st.button(
                                        "Yes, Void Stock In",
                                        key=f"confirm_void_action_{selected_id}",
                                        type="primary",
                                        width="stretch"
                                    ):

                                        try:

                                            batch_id = int(
                                                selected_tx["batch_id"]
                                            )

                                            batch = conn.execute(
                                                """
                                                SELECT quantity, batch_number
                                                FROM inventory_batches
                                                WHERE id = ?
                                                """,
                                                (batch_id,)
                                            ).fetchone()

                                            original_qty = int(
                                                selected_tx["quantity"] or 0
                                            )

                                            if not batch:
                                                raise Exception(
                                                    "The inventory batch "
                                                    "no longer exists."
                                                )

                                            current_qty = int(
                                                batch["quantity"] or 0
                                            )

                                            if current_qty < original_qty:
                                                raise Exception(
                                                    f"Cannot void: only "
                                                    f"{current_qty} PCS remain "
                                                    f"in the batch, while the "
                                                    f"original Stock In was "
                                                    f"{original_qty} PCS."
                                                )

                                            conn.execute(
                                                """
                                                UPDATE inventory_batches
                                                SET quantity = quantity - ?
                                                WHERE id = ?
                                                """,
                                                (original_qty, batch_id)
                                            )

                                            conn.execute(
                                                """
                                                INSERT INTO stock_transactions
                                                (
                                                    medicine_id,
                                                    batch_id,
                                                    transaction_type,
                                                    quantity,
                                                    notes,
                                                    user_id
                                                )
                                                VALUES (?, ?, 'VOID', ?, ?, ?)
                                                """,
                                                (
                                                    int(selected_tx["medicine_id"]),
                                                    batch_id,
                                                    original_qty,
                                                    (
                                                        f"Voided Stock In "
                                                        f"Transaction #{selected_id} "
                                                        f"| Batch: {batch['batch_number']} "
                                                        f"| Original Quantity: "
                                                        f"{original_qty}"
                                                    ),
                                                    user["id"]
                                                )
                                            )

                                            conn.commit()

                                            log_audit(
                                                user["id"],
                                                user["username"],
                                                "Void Stock In",
                                                (
                                                    f"{selected_tx['medicine']}: "
                                                    f"-{original_qty} PCS | "
                                                    f"Transaction #{selected_id}"
                                                )
                                            )

                                            st.session_state.pop(
                                                confirm_key,
                                                None
                                            )

                                            _set_success_notification(
                                                (
                                                    f"Stock In Voided — "
                                                    f"{selected_tx['medicine']} "
                                                    f"({original_qty} PCS) "
                                                    "removed from inventory."
                                                ),
                                                icon="🚫"
                                            )

                                            st.rerun()

                                        except Exception as e:
                                            conn.rollback()
                                            st.error(
                                                f"Failed to void Stock In: {e}"
                                            )

                                with no_col:

                                    if st.button(
                                        "Cancel",
                                        key=f"cancel_void_action_{selected_id}",
                                        width="stretch"
                                    ):
                                        st.session_state.pop(
                                            confirm_key,
                                            None
                                        )
                                        st.rerun()

        # ==================================================
        # SUPPLIER PRICE COMPARISON - ADMIN ONLY
        # ==================================================

        if is_admin:

            with tab_supplier_compare:

                st.subheader("💰 Supplier Price Comparison")

                st.caption(
                    "Compare the latest recorded purchase cost per PCS "
                    "for each medicine from your suppliers."
                )

                st.divider()

                comparison_df = pd.read_sql_query(
                    """
                    SELECT
                        st.id AS transaction_id,
                        st.timestamp,
                        st.quantity,
                        st.notes,
                        m.name AS medicine,
                        COALESCE(sup.name, '') AS supplier
                    FROM stock_transactions st
                    JOIN medicines m ON st.medicine_id = m.id
                    LEFT JOIN inventory_batches ib ON st.batch_id = ib.id
                    LEFT JOIN suppliers sup ON ib.supplier_id = sup.id
                    WHERE st.transaction_type = 'IN'
                    ORDER BY st.timestamp DESC, st.id DESC
                    """,
                    conn
                )

                comparison_rows = []

                for _, tx in comparison_df.iterrows():

                    raw_notes = str(tx["notes"] or "")
                    meta = {}

                    if raw_notes.startswith("HISTORY_META:"):

                        try:
                            meta = json.loads(
                                raw_notes[len("HISTORY_META:"):]
                            )
                        except (json.JSONDecodeError, TypeError):
                            meta = {}

                    supplier_name = (
                        str(meta.get("supplier") or "").strip()
                        or str(tx["supplier"] or "").strip()
                    )

                    unit_cost = meta.get("unit_cost")

                    if not supplier_name or unit_cost is None:
                        continue

                    try:
                        unit_cost = float(unit_cost)
                        quantity = int(tx["quantity"] or 0)
                    except (ValueError, TypeError):
                        continue

                    if unit_cost < 0 or quantity <= 0:
                        continue

                    comparison_rows.append({
                        "Medicine": str(tx["medicine"]),
                        "Supplier": supplier_name,
                        "Unit Cost": unit_cost,
                        "Quantity Received (PCS)": quantity,
                        "Date": tx["timestamp"],
                        "Transaction ID": int(tx["transaction_id"])
                    })

                if not comparison_rows:

                    st.info(
                        "No supplier price records are available yet. "
                        "Record a Stock In transaction with a supplier "
                        "and unit cost to start comparing prices."
                    )

                else:

                    price_df = pd.DataFrame(comparison_rows)

                    medicine_options = sorted(
                        price_df["Medicine"].unique().tolist()
                    )

                    selected_medicine = st.selectbox(
                        "💊 Select Medicine",
                        medicine_options,
                        key="supplier_compare_medicine"
                    )

                    selected_prices = price_df[
                        price_df["Medicine"] == selected_medicine
                    ].copy()

                    selected_prices["Date"] = pd.to_datetime(
                        selected_prices["Date"],
                        errors="coerce"
                    )

                    latest_prices = (
                        selected_prices
                        .sort_values(
                            ["Date", "Transaction ID"],
                            ascending=[False, False]
                        )
                        .drop_duplicates(
                            subset=["Supplier"],
                            keep="first"
                        )
                        .sort_values(
                            "Unit Cost",
                            ascending=True
                        )
                        .reset_index(drop=True)
                    )

                    cheapest = latest_prices.iloc[0]

                    lowest_price = float(cheapest["Unit Cost"])
                    cheapest_supplier = str(cheapest["Supplier"])

                    metric_col1, metric_col2 = st.columns(2)

                    with metric_col1:
                        st.metric(
                            "🏆 Lowest Recorded Cost / PCS",
                            f"₱{lowest_price:,.2f}"
                        )

                    with metric_col2:
                        st.metric(
                            "🏢 Cheapest Supplier",
                            cheapest_supplier
                        )

                    st.divider()

                    st.markdown(
                        "#### 📊 Latest Price per Supplier"
                    )

                    display_df = latest_prices[
                        [
                            "Supplier",
                            "Unit Cost",
                            "Quantity Received (PCS)",
                            "Date"
                        ]
                    ].copy()

                    display_df["Unit Cost"] = display_df[
                        "Unit Cost"
                    ].map(
                        lambda value: f"₱{value:,.2f}"
                    )

                    display_df["Date"] = display_df[
                        "Date"
                    ].dt.strftime("%Y-%m-%d %H:%M")

                    display_df.insert(
                        0,
                        "Price Ranking",
                        [
                            "🏆 Lowest Price" if i == 0 else f"#{i + 1}"
                            for i in range(len(display_df))
                        ]
                    )

                    st.dataframe(
                        display_df,
                        width="stretch",
                        hide_index=True
                    )

                    if len(latest_prices) > 1:

                        highest_price = float(
                            latest_prices["Unit Cost"].max()
                        )

                        savings = highest_price - lowest_price

                        st.success(
                            f"You could save ₱{savings:,.2f} per PCS "
                            "compared with the supplier with the highest "
                            "latest recorded price."
                        )

                    else:

                        st.info(
                            "Only one supplier has a recorded price for "
                            "this medicine. Add prices from other suppliers "
                            "to compare them."
                        )

                    st.caption(
                        "Comparison uses the latest Stock In unit cost "
                        "recorded for each supplier. Make sure the medicine, "
                        "brand, and unit are the same. Delivery fees and "
                        "other charges are not included."
                    )

    finally:
        conn.close()
