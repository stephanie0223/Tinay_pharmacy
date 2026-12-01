import pandas as pd
import streamlit as st

from database import (
    get_db_connection,
    log_audit
)


def render(user):

    st.header("💊 Medicine Information Management")

    tab1, tab2 = st.tabs([
        "📋 Medicine Catalog",
        "➕ Add Medicine"
    ])

    conn = get_db_connection()

    # Shared medicine-image storage: keyed by medicine_id so Stock Out
    # and Medicine Information Management use the same picture.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS stock_out_medicine_images (
            medicine_id INTEGER PRIMARY KEY,
            image_data BLOB NOT NULL,
            mime_type TEXT
        )
    """)
    conn.commit()

    # =====================================================
    # EDIT MEDICINE POPUP
    # =====================================================

    @st.dialog("✏️ Edit Medicine", width="large")
    def edit_medicine_popup(medicine_id):

        dialog_conn = get_db_connection()

        try:
            medicine = dialog_conn.execute(
                """
                SELECT *
                FROM medicines
                WHERE id = ?
                """,
                (medicine_id,)
            ).fetchone()

            if not medicine:
                st.error("Medicine not found.")
                return

            st.write("Update the medicine information below.")

            categories = [
                "Antibiotic",
                "Analgesic",
                "Antipyretic",
                "Antihypertensive",
                "Vitamins",
                "Supplements",
                "Other"
            ]

            current_category = medicine["category"]

            if current_category not in categories:
                current_category = "Other"

            with st.form(f"edit_medicine_form_{medicine_id}"):

                edit_name = st.text_input(
                    "Brand / Trade Name",
                    value=str(medicine["name"] or "")
                )

                edit_generic = st.text_input(
                    "Generic Name",
                    value=str(medicine["generic_name"] or "")
                )

                edit_category = st.selectbox(
                    "Category",
                    categories,
                    index=categories.index(current_category)
                )

                edit_dosage = st.text_input(
                    "Dosage & Strength",
                    value=str(medicine["dosage_strength"] or "")
                )

                edit_description = st.text_area(
                    "Medicine Description & Usage",
                    value=str(medicine["description"] or "")
                )

                existing_image = dialog_conn.execute(
                    "SELECT image_data FROM stock_out_medicine_images WHERE medicine_id = ?",
                    (medicine_id,)
                ).fetchone()
                if existing_image and existing_image[0]:
                    st.image(existing_image[0], caption="Current medicine picture", width=220)
                edit_image = st.file_uploader(
                    "Upload / Replace Medicine Picture",
                    type=["png", "jpg", "jpeg", "webp"],
                    key=f"edit_medicine_image_{medicine_id}"
                )

                col1, col2 = st.columns(2)

                with col1:
                    save = st.form_submit_button(
                        "💾 Save Changes",
                        use_container_width=True
                    )

                with col2:
                    cancel = st.form_submit_button(
                        "❌ Cancel",
                        use_container_width=True
                    )

                if cancel:
                    st.rerun()

                if save:

                    if not edit_name.strip():
                        st.warning("⚠️ Please enter the medicine name.")

                    else:
                        duplicate = dialog_conn.execute(
                            """
                            SELECT id
                            FROM medicines
                            WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))
                            AND id != ?
                            """,
                            (
                                edit_name.strip(),
                                medicine_id
                            )
                        ).fetchone()

                        if duplicate:
                            st.error(
                                "⚠️ Another medicine with this name "
                                "already exists."
                            )

                        else:
                            dialog_conn.execute(
                                """
                                UPDATE medicines
                                SET
                                    name = ?,
                                    generic_name = ?,
                                    brand_name = ?,
                                    category = ?,
                                    dosage_strength = ?,
                                    description = ?
                                WHERE id = ?
                                """,
                                (
                                    edit_name.strip(),
                                    edit_generic.strip(),
                                    edit_name.strip(),
                                    edit_category,
                                    edit_dosage.strip(),
                                    edit_description.strip(),
                                    medicine_id
                                )
                            )

                            if edit_image is not None:
                                dialog_conn.execute(
                                    "INSERT OR REPLACE INTO stock_out_medicine_images (medicine_id, image_data, mime_type) VALUES (?, ?, ?)",
                                    (medicine_id, edit_image.getvalue(), edit_image.type)
                                )

                            dialog_conn.commit()

                            log_audit(
                                user["id"],
                                user["username"],
                                "Updated Medicine",
                                f"Medicine ID: {medicine_id}, "
                                f"Name: {edit_name.strip()}"
                            )

                            st.success(
                                "✅ Medicine updated successfully!"
                            )
                            st.rerun()

        finally:
            dialog_conn.close()

    # =====================================================
    # MEDICINE CATALOG
    # =====================================================

    with tab1:

        st.subheader("📋 Medicine Catalog")

        search = st.text_input(
            "🔍 Search Medicine",
            placeholder=(
                "Search by medicine name, generic name, "
                "category, dosage, or description..."
            ),
            key="medicine_search"
        )

        df = pd.read_sql_query(
            """
            SELECT
                id,
                name,
                generic_name,
                brand_name,
                category,
                dosage_strength,
                price,
                description
            FROM medicines
            ORDER BY name ASC
            """,
            conn
        )

        if not df.empty and search.strip():

            search_text = search.strip().lower()

            searchable_columns = [
                "name",
                "generic_name",
                "brand_name",
                "category",
                "dosage_strength",
                "description"
            ]

            search_mask = pd.Series(False, index=df.index)

            for column in searchable_columns:
                if column in df.columns:
                    search_mask = (
                        search_mask
                        |
                        df[column]
                        .fillna("")
                        .astype(str)
                        .str.lower()
                        .str.contains(
                            search_text,
                            case=False,
                            na=False,
                            regex=False
                        )
                    )

            df = df[search_mask].copy()

        if search.strip():
            st.caption(
                f"🔎 {len(df)} medicine(s) found "
                f"for **'{search.strip()}'**"
            )

        # Scrollable medicine catalog area
        with st.container(height=650, border=True):
            if df.empty:

                if search.strip():
                    st.info(
                        f"🔍 No medicines found for **'{search.strip()}'**."
                    )
                else:
                    st.info("📭 No medicines have been added yet.")

            else:

                if user["role"] == "Administrator":

                    for _, medicine in df.iterrows():

                        with st.container(border=True):

                            image_record = conn.execute(
                                "SELECT image_data FROM stock_out_medicine_images WHERE medicine_id = ?",
                                (int(medicine["id"]),)
                            ).fetchone()

                            col_image, col_details, col2, col3 = st.columns([1.4, 5.2, 1.4, 1.4])

                            with col_image:
                                if image_record and image_record[0]:
                                    st.image(image_record[0], use_container_width=True)
                                else:
                                    st.caption("📷 No picture")

                            with col_details:
                                st.markdown(f"### 💊 {medicine['name']}")

                                st.write(
                                    f"**Generic Name:** "
                                    f"{medicine['generic_name'] or 'N/A'}"
                                )

                                st.write(
                                    f"**Category:** "
                                    f"{medicine['category'] or 'N/A'}"
                                )

                                st.write(
                                    f"**Dosage & Strength:** "
                                    f"{medicine['dosage_strength'] or 'N/A'}"
                                )

                                if medicine["description"]:
                                    st.caption(
                                        f"Description: {medicine['description']}"
                                    )

                            with col2:
                                if st.button(
                                    "✏️ Edit",
                                    key=f"edit_{medicine['id']}",
                                    help="Edit Medicine",
                                    use_container_width=True
                                ):
                                    edit_medicine_popup(int(medicine["id"]))

                            with col3:
                                if st.button(
                                    "🗑️ Delete",
                                    key=f"delete_{medicine['id']}",
                                    help="Delete Medicine",
                                    use_container_width=True
                                ):
                                    st.session_state[
                                        "delete_medicine_id"
                                    ] = int(medicine["id"])
                                    st.rerun()

                    # =========================================
                    # DELETE MEDICINE CONFIRMATION
                    # =========================================

                    delete_id = st.session_state.get(
                        "delete_medicine_id"
                    )

                    if delete_id:

                        medicine_data = df[df["id"] == delete_id]

                        if not medicine_data.empty:

                            medicine_name = medicine_data.iloc[0]["name"]

                            st.markdown("---")

                            st.warning(
                                f"⚠️ Are you sure you want to "
                                f"delete **{medicine_name}**?"
                            )

                            st.write("This action cannot be undone.")

                            col1, col2 = st.columns(2)

                            with col1:
                                if st.button(
                                    "🗑️ Yes, Delete",
                                    key="confirm_delete",
                                    use_container_width=True
                                ):

                                    inventory_count = conn.execute(
                                        """
                                        SELECT COUNT(*) AS count
                                        FROM inventory_batches
                                        WHERE medicine_id = ?
                                        """,
                                        (delete_id,)
                                    ).fetchone()["count"]

                                    if inventory_count > 0:
                                        st.error(
                                            "❌ Cannot delete this medicine "
                                            "because it has inventory records."
                                        )
                                        st.info(
                                            "Process or remove the related "
                                            "inventory records first."
                                        )

                                    else:
                                        conn.execute(
                                            "DELETE FROM stock_out_medicine_images WHERE medicine_id = ?",
                                            (delete_id,)
                                        )
                                        conn.execute(
                                            """
                                            DELETE FROM medicines
                                            WHERE id = ?
                                            """,
                                            (delete_id,)
                                        )
                                        conn.commit()

                                        log_audit(
                                            user["id"],
                                            user["username"],
                                            "Deleted Medicine",
                                            f"Medicine ID: {delete_id}, "
                                            f"Name: {medicine_name}"
                                        )

                                        st.session_state.pop(
                                            "delete_medicine_id",
                                            None
                                        )

                                        st.success(
                                            f"✅ {medicine_name} "
                                            f"was deleted successfully!"
                                        )
                                        st.rerun()

                            with col2:
                                if st.button(
                                    "❌ Cancel",
                                    key="cancel_delete",
                                    use_container_width=True
                                ):
                                    st.session_state.pop(
                                        "delete_medicine_id",
                                        None
                                    )
                                    st.rerun()

                        else:
                            st.session_state.pop(
                                "delete_medicine_id",
                                None
                            )

                else:

                    display_df = df[
                        [
                            "name",
                            "generic_name",
                            "category",
                            "dosage_strength",
                            "description"
                        ]
                    ].copy()

                    for _, medicine in df.iterrows():
                        with st.container(border=True):
                            img = conn.execute(
                                "SELECT image_data FROM stock_out_medicine_images WHERE medicine_id = ?",
                                (int(medicine["id"]),)
                            ).fetchone()
                            left, right = st.columns([1, 3])
                            with left:
                                if img and img[0]:
                                    st.image(img[0], use_container_width=True)
                                else:
                                    st.caption("📷 No picture")
                            with right:
                                st.markdown(f"**{medicine['name']}**")
                                st.write(f"Generic Name: {medicine['generic_name'] or 'N/A'}")
                                st.write(f"Category: {medicine['category'] or 'N/A'}")
                                st.write(f"Dosage & Strength: {medicine['dosage_strength'] or 'N/A'}")
                                if medicine["description"]:
                                    st.caption(medicine["description"])

    # =====================================================
    # ADD MEDICINE
    # =====================================================

    with tab2:

        st.subheader("➕ Add New Medicine")

        with st.form("medicine_form", clear_on_submit=True):

            name = st.text_input(
                "Brand / Trade Name",
                placeholder="Example: Biogesic"
            )

            generic = st.text_input(
                "Generic Name",
                placeholder="Example: Paracetamol"
            )

            category = st.selectbox(
                "Category",
                [
                    "Antibiotic",
                    "Analgesic",
                    "Antipyretic",
                    "Antihypertensive",
                    "Vitamins",
                    "Supplements",
                    "Other"
                ]
            )

            dosage = st.text_input(
                "Dosage & Strength",
                placeholder="Example: 500 mg"
            )

            description = st.text_area(
                "Medicine Description & Usage",
                placeholder="Enter medicine description..."
            )

            medicine_image = st.file_uploader(
                "Medicine Picture (optional)",
                type=["png", "jpg", "jpeg", "webp"],
                key="add_medicine_image"
            )

            submit = st.form_submit_button(
                "💾 Save Medicine",
                use_container_width=True
            )

            if submit:

                if not name.strip():
                    st.warning("⚠️ Please enter the medicine name.")

                else:

                    clean_name = name.strip()
                    clean_generic = generic.strip()
                    clean_dosage = dosage.strip()

                    existing = conn.execute(
                        """
                        SELECT
                            id,
                            name,
                            generic_name,
                            category,
                            dosage_strength
                        FROM medicines
                        WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))
                        AND LOWER(
                            TRIM(COALESCE(generic_name, ''))
                        ) = LOWER(TRIM(?))
                        AND LOWER(
                            TRIM(COALESCE(dosage_strength, ''))
                        ) = LOWER(TRIM(?))
                        """,
                        (
                            clean_name,
                            clean_generic,
                            clean_dosage
                        )
                    ).fetchone()

                    if existing:

                        st.warning(
                            "⚠️ This medicine is already added."
                        )

                        st.info(
                            f"""
**Medicine:** {existing['name']}

**Generic Name:** {existing['generic_name'] or 'N/A'}

**Category:** {existing['category'] or 'N/A'}

**Dosage & Strength:** {existing['dosage_strength'] or 'N/A'}

The medicine was **not added again**.
"""
                        )

                    else:

                        conn.execute(
                            """
                            INSERT INTO medicines
                            (
                                name,
                                generic_name,
                                brand_name,
                                category,
                                dosage_strength,
                                price,
                                description
                            )
                            VALUES (?, ?, ?, ?, ?, 0, ?)
                            """,
                            (
                                clean_name,
                                clean_generic,
                                clean_name,
                                category,
                                clean_dosage,
                                description.strip()
                            )
                        )

                        new_medicine_id = conn.execute(
                            "SELECT last_insert_rowid()"
                        ).fetchone()[0]

                        if medicine_image is not None:
                            conn.execute(
                                "INSERT OR REPLACE INTO stock_out_medicine_images (medicine_id, image_data, mime_type) VALUES (?, ?, ?)",
                                (new_medicine_id, medicine_image.getvalue(), medicine_image.type)
                            )

                        conn.commit()

                        log_audit(
                            user["id"],
                            user["username"],
                            "Added Medicine",
                            f"Name: {clean_name}"
                        )

                        st.success(
                            f"✅ {clean_name} has been added successfully!"
                        )
                        st.rerun()

    # =====================================================
    # CLOSE DATABASE
    # =====================================================

    conn.close()
