
import pandas as pd
import streamlit as st

from database import (
    get_db_connection,
    log_audit
)


def render(user):

    st.header("🚚 Supplier Management")

    tab1, tab2 = st.tabs([
        "📋 Supplier Directory",
        "➕ Register Supplier"
    ])

    conn = get_db_connection()

    # ======================================================
    # SUPPLIER DIRECTORY
    # ======================================================

    with tab1:

        st.subheader("📋 Registered Suppliers")

        df = pd.read_sql_query(
            """
            SELECT
                name AS Supplier,
                contact_person AS "Contact Person",
                phone AS "Phone Number",
                email AS "Email Address",
                address AS Address
            FROM suppliers
            ORDER BY name ASC
            """,
            conn
        )

        if df.empty:

            st.info("No suppliers registered yet.")

        else:

            st.dataframe(
                df,
                use_container_width=True,
                hide_index=True
            )

            st.caption(
                f"Total Registered Suppliers: {len(df)}"
            )

    # ======================================================
    # REGISTER SUPPLIER
    # ======================================================

    with tab2:

        st.subheader("➕ Register New Supplier")

        with st.form("supplier_form"):

            name = st.text_input(
                "🏢 Supplier Company Name",
                placeholder="Enter supplier company name"
            )

            contact = st.text_input(
                "👤 Contact Person",
                placeholder="Enter contact person"
            )

            phone = st.text_input(
                "📞 Phone Number",
                placeholder="Enter phone number"
            )

            email = st.text_input(
                "📧 Email Address",
                placeholder="Enter email address"
            )

            address = st.text_area(
                "📍 Address",
                placeholder="Enter supplier address"
            )

            submit = st.form_submit_button(
                "➕ Register Supplier",
                width="stretch"
            )

            if submit:

                if not name.strip():

                    st.error(
                        "Please enter the supplier company name."
                    )

                else:

                    try:

                        # CHECK FOR DUPLICATE SUPPLIER

                        existing = conn.execute(
                            """
                            SELECT id
                            FROM suppliers
                            WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))
                            """,
                            (name.strip(),)
                        ).fetchone()

                        if existing:

                            st.warning(
                                "This supplier is already registered."
                            )

                        else:

                            conn.execute(
                                """
                                INSERT INTO suppliers
                                (
                                    name,
                                    contact_person,
                                    phone,
                                    email,
                                    address
                                )
                                VALUES (?, ?, ?, ?, ?)
                                """,
                                (
                                    name.strip(),
                                    contact.strip(),
                                    phone.strip(),
                                    email.strip(),
                                    address.strip()
                                )
                            )

                            conn.commit()

                            log_audit(
                                user["id"],
                                user["username"],
                                "Added Supplier",
                                f"Supplier: {name.strip()}"
                            )

                            st.success(
                                "✅ Supplier successfully registered!"
                            )

                            st.rerun()

                    except Exception as e:

                        conn.rollback()

                        st.error(
                            f"Failed to register supplier: {e}"
                        )

    # ======================================================
    # CLOSE DATABASE
    # ======================================================

    conn.close()
