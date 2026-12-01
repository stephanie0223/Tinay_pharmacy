
import json
import io

import pandas as pd
import streamlit as st
import plotly.graph_objects as go

from datetime import date

from database import (
    get_db_connection,
    get_medicine_stock_summary
)


# ==========================================================
# REPORTS & ANALYTICS
# ==========================================================

def render(user):

    # ======================================================
    # PAGE TITLE
    # ======================================================

    st.header("📈 Reports & Analytics")

    # ======================================================
    # ANALYTICS CSS
    # ======================================================

    st.markdown(
        """
        <style>

        div[data-testid="column"] {
            overflow: visible;
        }

        .analytics-card {
            background: #FFFFFF;
            border: 2px solid #F8D0E1;
            border-bottom: none;
            border-radius: 12px 12px 0 0;
            min-height: 48px;
            padding: 0;
            margin: 0;
            position: relative;
            z-index: 2;
            overflow: hidden;
        }

        .analytics-title {
            color: #222222;
            font-size: 16px;
            font-weight: 500;
            padding-left: 14px;
            line-height: 48px;
            text-align: left;
        }

        div[data-testid="stPlotlyChart"] {
            background: #FFFFFF !important;
            border-left: 2px solid #F8D0E1;
            border-right: 2px solid #F8D0E1;
            border-bottom: 2px solid #F8D0E1;
            border-radius: 0 0 12px 12px;
            padding: 0 5px 5px 5px;
            margin-top: 0;
            overflow: hidden;
        }

        div[data-testid="stPlotlyChart"] iframe {
            border-radius: 0 0 12px 12px;
        }

        div[data-testid="stMetric"] {
            background: #FFFFFF;
            border: 1px solid #F8D0E1;
            border-left: 4px solid #FF1493;
            border-radius: 12px;
            padding: 15px;
            box-shadow: 0 3px 10px rgba(255, 20, 147, 0.08);
        }

        div[data-testid="stDownloadButton"] button {
            background: #FF1493;
            color: #FFFFFF;
            border: none;
            border-radius: 10px;
            font-weight: 600;
        }

        div[data-testid="stDownloadButton"] button:hover {
            background: #D41472;
            color: #FFFFFF;
        }

        </style>
        """,
        unsafe_allow_html=True
    )

    # ======================================================
    # DATABASE
    # ======================================================

    conn = get_db_connection()

    try:

        # ==================================================
        # GET MEDICINE DATA
        # ==================================================

        medicines = get_medicine_stock_summary()

        if medicines is None:
            medicines = pd.DataFrame()

        # ==================================================
        # PREPARE MEDICINE DATA
        # ==================================================

        if not medicines.empty:

            medicines = medicines.copy()

            # ----------------------------------------------
            # STOCK
            # ----------------------------------------------

            if "total_stock" in medicines.columns:

                medicines["total_stock"] = pd.to_numeric(
                    medicines["total_stock"],
                    errors="coerce"
                ).fillna(0)

            else:

                medicines["total_stock"] = 0

            # ----------------------------------------------
            # PRICE
            # ----------------------------------------------

            if "price" in medicines.columns:

                medicines["price"] = pd.to_numeric(
                    medicines["price"],
                    errors="coerce"
                ).fillna(0)

            else:

                medicines["price"] = 0

        # ==================================================
        # TWO CHART COLUMNS
        # ==================================================

        chart_left, chart_right = st.columns(
            [1, 1],
            gap="medium"
        )

        # ==================================================
        # INVENTORY OVERVIEW
        # ==================================================

        with chart_left:

            st.html(
                """
                <div class="analytics-card">
                    <div class="analytics-title">
                        Inventory Overview
                    </div>
                </div>
                """
            )

            # ----------------------------------------------
            # INVENTORY HISTORY
            # ----------------------------------------------

            try:

                history = pd.read_sql_query(
                    """
                    SELECT
                        DATE(timestamp) AS transaction_date,

                        SUM(
                            CASE
                                WHEN transaction_type = 'IN'
                                    THEN quantity

                                WHEN transaction_type = 'OUT'
                                    THEN -quantity

                                WHEN transaction_type = 'VOID'
                                    THEN -quantity

                                ELSE 0
                            END
                        ) AS movement

                    FROM stock_transactions

                    GROUP BY DATE(timestamp)

                    ORDER BY transaction_date
                    """,
                    conn
                )

            except Exception:

                history = pd.DataFrame()

            # ----------------------------------------------
            # LINE CHART
            # ----------------------------------------------

            if not history.empty:

                history["movement"] = pd.to_numeric(
                    history["movement"],
                    errors="coerce"
                ).fillna(0)

                history["inventory"] = (
                    history["movement"].cumsum()
                )

                history["transaction_date"] = pd.to_datetime(
                    history["transaction_date"],
                    errors="coerce"
                )

                history = history.dropna(
                    subset=["transaction_date"]
                )

                if not history.empty:

                    fig_inventory = go.Figure()

                    fig_inventory.add_trace(
                        go.Scatter(
                            x=history["transaction_date"],
                            y=history["inventory"],
                            mode="lines+markers",

                            line=dict(
                                color="#FF1493",
                                width=3,
                                shape="spline"
                            ),

                            marker=dict(
                                color="#FF1493",
                                size=5
                            ),

                            hovertemplate=(
                                "<b>%{x|%b %Y}</b><br>"
                                "Inventory: %{y}"
                                "<extra></extra>"
                            )
                        )
                    )

                    fig_inventory.update_layout(
                        height=230,

                        margin=dict(
                            l=35,
                            r=10,
                            t=10,
                            b=35
                        ),

                        plot_bgcolor="#FFFFFF",
                        paper_bgcolor="#FFFFFF",
                        showlegend=False,

                        xaxis=dict(
                            title=None,
                            showgrid=False,
                            tickformat="%b %Y",

                            tickfont=dict(
                                size=9,
                                color="#444444"
                            ),

                            linecolor="#EEEEEE"
                        ),

                        yaxis=dict(
                            title=None,
                            showgrid=True,
                            gridcolor="#EEEEEE",
                            zeroline=False,

                            tickfont=dict(
                                size=9,
                                color="#444444"
                            )
                        )
                    )

                    st.plotly_chart(
                        fig_inventory,
                        use_container_width=True,
                        config={
                            "displayModeBar": False,
                            "responsive": True
                        }
                    )

                else:

                    st.info(
                        "No inventory history available."
                    )

            else:

                # ------------------------------------------
                # FALLBACK USING CURRENT STOCK
                # ------------------------------------------

                if not medicines.empty:

                    inventory_values = (
                        medicines["total_stock"]
                        .sort_values()
                        .reset_index(drop=True)
                    )

                    if len(inventory_values) > 0:

                        fig_inventory = go.Figure()

                        fig_inventory.add_trace(
                            go.Scatter(
                                x=list(
                                    range(
                                        1,
                                        len(inventory_values) + 1
                                    )
                                ),

                                y=inventory_values,

                                mode="lines+markers",

                                line=dict(
                                    color="#FF1493",
                                    width=3,
                                    shape="spline"
                                ),

                                marker=dict(
                                    color="#FF1493",
                                    size=5
                                ),

                                hovertemplate=(
                                    "Medicine: %{x}<br>"
                                    "Stock: %{y}"
                                    "<extra></extra>"
                                )
                            )
                        )

                        fig_inventory.update_layout(
                            height=230,

                            margin=dict(
                                l=35,
                                r=10,
                                t=10,
                                b=35
                            ),

                            plot_bgcolor="#FFFFFF",
                            paper_bgcolor="#FFFFFF",
                            showlegend=False,

                            xaxis=dict(
                                title=None,
                                showgrid=False
                            ),

                            yaxis=dict(
                                title=None,
                                showgrid=True,
                                gridcolor="#EEEEEE"
                            )
                        )

                        st.plotly_chart(
                            fig_inventory,
                            use_container_width=True,
                            config={
                                "displayModeBar": False,
                                "responsive": True
                            }
                        )

                    else:

                        st.info(
                            "No inventory data available."
                        )

                else:

                    st.info(
                        "No inventory data available."
                    )

        # ==================================================
        # MEDICINE CATEGORIES
        # ==================================================

        with chart_right:

            st.html(
                """
                <div class="analytics-card">
                    <div class="analytics-title">
                        Medicine Categories
                    </div>
                </div>
                """
            )

            # ----------------------------------------------
            # CATEGORY DATA
            # ----------------------------------------------

            if (
                not medicines.empty
                and "category" in medicines.columns
            ):

                category_data = medicines.copy()

                category_data["category"] = (
                    category_data["category"]
                    .fillna("Others")
                    .astype(str)
                    .str.strip()
                )

                category_data.loc[
                    category_data["category"] == "",
                    "category"
                ] = "Others"

                categories = (
                    category_data
                    .groupby("category")
                    .size()
                    .reset_index(name="count")
                    .sort_values(
                        "count",
                        ascending=False
                    )
                )

            else:

                categories = pd.DataFrame()

            # ----------------------------------------------
            # DONUT CHART
            # ----------------------------------------------

            if not categories.empty:

                fig_category = go.Figure()

                fig_category.add_trace(
                    go.Pie(
                        labels=categories["category"],
                        values=categories["count"],
                        hole=0.55,
                        textinfo="percent",
                        textposition="outside",

                        textfont=dict(
                            size=9,
                            color="#333333"
                        ),

                        marker=dict(
                            colors=[
                                "#FF1493",
                                "#9B7DEB",
                                "#4A7FF5",
                                "#55C9D1",
                                "#FFB347",
                                "#E57373"
                            ],

                            line=dict(
                                color="#FFFFFF",
                                width=2
                            )
                        ),

                        sort=False,

                        hovertemplate=(
                            "<b>%{label}</b><br>"
                            "Medicines: %{value}<br>"
                            "Percentage: %{percent}"
                            "<extra></extra>"
                        )
                    )
                )

                fig_category.update_layout(
                    height=230,

                    margin=dict(
                        l=5,
                        r=100,
                        t=5,
                        b=5
                    ),

                    paper_bgcolor="#FFFFFF",
                    plot_bgcolor="#FFFFFF",
                    showlegend=True,

                    legend=dict(
                        orientation="v",
                        x=1.0,
                        y=0.5,
                        xanchor="left",
                        yanchor="middle",

                        font=dict(
                            size=11,
                            color="#333333"
                        )
                    )
                )

                st.plotly_chart(
                    fig_category,
                    use_container_width=True,
                    config={
                        "displayModeBar": False,
                        "responsive": True
                    }
                )

            else:

                st.info(
                    "No medicine categories available."
                )

        # ==================================================
        # SUMMARY
        # ==================================================

        st.markdown("---")

        summary1, summary2, summary3 = st.columns(3)

        # ----------------------------------------------
        # TOTAL MEDICINES
        # ----------------------------------------------

        with summary1:

            total_medicines = (
                len(medicines)
                if not medicines.empty
                else 0
            )

            st.metric(
                "Total Medicines",
                total_medicines
            )

        # ----------------------------------------------
        # TOTAL STOCK
        # ----------------------------------------------

        with summary2:

            total_stock = (
                medicines["total_stock"].sum()
                if not medicines.empty
                else 0
            )

            st.metric(
                "Total Stock",
                int(total_stock)
            )

        # ----------------------------------------------
        # TOTAL STOCK VALUE
        # ----------------------------------------------

        with summary3:

            if not medicines.empty:

                total_value = (
                    medicines["price"]
                    * medicines["total_stock"]
                ).sum()

            else:

                total_value = 0

            st.metric(
                "Total Stock Value",
                f"₱{total_value:,.2f}"
            )

        # ==================================================
        # INVENTORY REPORT TABLE
        # ==================================================

        st.markdown("---")
        st.subheader("📄 Inventory Report")

        # ----------------------------------------------
        # GET STOCK IN TRANSACTIONS
        # ----------------------------------------------

        report_raw = pd.read_sql_query(
            """
            SELECT
                st.id AS transaction_id,
                st.timestamp AS transaction_date,
                st.quantity AS total_stock,
                st.notes,
                m.name AS product,
                COALESCE(sup.name, '—') AS supplier,
                COALESCE(ib.batch_number, '—') AS batch_number,
                COALESCE(ib.quantity, 0) AS current_stock,
                ib.id AS batch_id

            FROM stock_transactions st

            JOIN medicines m
                ON m.id = st.medicine_id

            LEFT JOIN inventory_batches ib
                ON ib.id = st.batch_id

            LEFT JOIN suppliers sup
                ON sup.id = ib.supplier_id

            WHERE st.transaction_type = 'IN'

            ORDER BY st.timestamp DESC, st.id DESC
            """,
            conn
        )

        if not report_raw.empty:

            # ------------------------------------------
            # PREPARE DATA
            # ------------------------------------------

            report_raw["transaction_date"] = pd.to_datetime(
                report_raw["transaction_date"],
                errors="coerce"
            )

            report_raw["total_stock"] = pd.to_numeric(
                report_raw["total_stock"],
                errors="coerce"
            ).fillna(0).astype(int)

            report_raw["current_stock"] = pd.to_numeric(
                report_raw["current_stock"],
                errors="coerce"
            ).fillna(0).astype(int)

            report_raw["batch_number"] = (
                report_raw["batch_number"]
                .fillna("—")
                .astype(str)
            )

            # ------------------------------------------
            # EXTRACT PO NUMBER FROM HISTORY_META
            # ------------------------------------------

            def extract_po_number(notes):

                raw_notes = str(notes or "")

                if not raw_notes.startswith("HISTORY_META:"):
                    return "—"

                try:

                    metadata = json.loads(
                        raw_notes[len("HISTORY_META:"):]
                    )

                    return (
                        str(
                            metadata.get("po_number") or "—"
                        ).strip()
                        or "—"
                    )

                except (json.JSONDecodeError, TypeError):

                    return "—"

            report_raw["po_number"] = (
                report_raw["notes"].apply(
                    extract_po_number
                )
            )

            # ------------------------------------------
            # SOLD STOCK
            # ------------------------------------------

            report_raw["sold_stock"] = (
                report_raw["total_stock"]
                - report_raw["current_stock"]
            ).clip(lower=0)

            # ------------------------------------------
            # DISPLAY DATE
            # ------------------------------------------

            report_raw["display_date"] = (
                report_raw["transaction_date"].dt.strftime(
                    "%b %d, %Y %I:%M %p"
                )
            )

            # ------------------------------------------
            # FILTER CONTROLS
            # ------------------------------------------

            suppliers_list = sorted(
                [
                    s
                    for s in report_raw["supplier"]
                    .dropna()
                    .unique()
                    .tolist()
                ]
            )

            filter_col1, filter_col2, filter_col3 = st.columns(
                [1.2, 1, 1]
            )

            with filter_col1:

                supplier_filter = st.selectbox(
                    "SUPPLIER",
                    ["All suppliers"] + suppliers_list,
                    key="analytics_report_supplier_filter"
                )

            with filter_col2:

                date_from = st.date_input(
                    "FROM",
                    value=None,
                    key="analytics_report_from"
                )

            with filter_col3:

                date_to = st.date_input(
                    "TO",
                    value=None,
                    key="analytics_report_to"
                )

            # ------------------------------------------
            # APPLY FILTERS
            # ------------------------------------------

            filtered_report = report_raw.copy()

            if supplier_filter != "All suppliers":

                filtered_report = filtered_report[
                    filtered_report["supplier"] == supplier_filter
                ]

            if date_from:

                filtered_report = filtered_report[
                    filtered_report["transaction_date"].dt.date
                    >= date_from
                ]

            if date_to:

                filtered_report = filtered_report[
                    filtered_report["transaction_date"].dt.date
                    <= date_to
                ]

            # ------------------------------------------
            # REPORT TABLE
            # ------------------------------------------

            report_table = filtered_report[
                [
                    "display_date",
                    "po_number",
                    "batch_number",
                    "product",
                    "supplier",
                    "total_stock",
                    "current_stock",
                    "sold_stock"
                ]
            ].rename(
                columns={
                    "display_date": "DATE",
                    "po_number": "PO NUMBER",
                    "batch_number": "BATCH NUMBER",
                    "product": "PRODUCT",
                    "supplier": "SUPPLIER",
                    "total_stock": "TOTAL STOCK",
                    "current_stock": "CURRENT STOCK",
                    "sold_stock": "SOLD STOCK"
                }
            )

            # ------------------------------------------
            # REPORT SUMMARY
            # ------------------------------------------

            report_col1, report_col2, report_col3 = st.columns(3)

            with report_col1:

                st.metric(
                    "Stock In Records",
                    len(report_table)
                )

            with report_col2:

                st.metric(
                    "Total Stock Received",
                    int(report_table["TOTAL STOCK"].sum())
                    if not report_table.empty else 0
                )

            with report_col3:

                st.metric(
                    "Current Stock in Listed Batches",
                    int(report_table["CURRENT STOCK"].sum())
                    if not report_table.empty else 0
                )

            # ------------------------------------------
            # PRINT AND EXCEL EXPORT
            # ------------------------------------------

            action_col1, action_col2 = st.columns([1, 1])

            with action_col1:

                st.markdown(
                    """
                    <button onclick="window.print()"
                        style="
                            padding:8px 16px;
                            border:1px solid #ccc;
                            border-radius:8px;
                            background:white;
                            cursor:pointer;
                        ">
                        🖨️ Print
                    </button>
                    """,
                    unsafe_allow_html=True
                )

            with action_col2:

                excel_buffer = io.BytesIO()

                with pd.ExcelWriter(
                    excel_buffer,
                    engine="openpyxl"
                ) as writer:

                    report_table.to_excel(
                        writer,
                        index=False,
                        sheet_name="Inventory Report"
                    )

                st.download_button(
                    "📗 Export to Excel",
                    data=excel_buffer.getvalue(),
                    file_name=(
                        f"inventory_report_{date.today()}.xlsx"
                    ),
                    mime=(
                        "application/vnd.openxmlformats-officedocument."
                        "spreadsheetml.sheet"
                    ),
                    type="primary"
                )

            # ------------------------------------------
            # DISPLAY REPORT
            # ------------------------------------------

            if report_table.empty:

                st.info(
                    "No inventory records match the selected filters."
                )

            else:

                st.dataframe(
                    report_table,
                    use_container_width=True,
                    hide_index=True
                )

        else:

            st.info(
                "No Stock In transactions available for the inventory report."
            )

    finally:

        conn.close()
