
import sqlite3
import hashlib
import pandas as pd
import json

from datetime import datetime

DB_NAME = "pharmacy_system.db"


# ==========================================================
# DATABASE CONNECTION
# ==========================================================

def get_db_connection():

    conn = sqlite3.connect(
        DB_NAME,
        check_same_thread=False
    )

    conn.row_factory = sqlite3.Row

    conn.execute("PRAGMA foreign_keys = ON")

    return conn


# ==========================================================
# PASSWORD HASH
# ==========================================================

def hash_password(password):

    return hashlib.sha256(
        password.encode()
    ).hexdigest()


# ==========================================================
# CHECK AND ADD MISSING COLUMNS
# ==========================================================

def add_column_if_missing(
    cursor,
    table_name,
    column_name,
    column_definition
):

    cursor.execute(
        f"PRAGMA table_info({table_name})"
    )

    existing_columns = [
        row["name"]
        for row in cursor.fetchall()
    ]

    if column_name not in existing_columns:

        cursor.execute(
            f"""
            ALTER TABLE {table_name}
            ADD COLUMN {column_name} {column_definition}
            """
        )


# ==========================================================
# INITIALIZE DATABASE
# ==========================================================

def init_db():

    conn = get_db_connection()
    cursor = conn.cursor()

    try:

        # ==================================================
        # USERS
        # ==================================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                username TEXT UNIQUE NOT NULL,

                password TEXT NOT NULL,

                role TEXT NOT NULL,

                full_name TEXT NOT NULL,

                created_at TIMESTAMP
                    DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # ==================================================
        # MEDICINES
        # ==================================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS medicines (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                name TEXT NOT NULL,

                generic_name TEXT,

                brand_name TEXT,

                category TEXT,

                dosage_strength TEXT,

                price REAL NOT NULL,

                description TEXT
            )
        """)

        # ==================================================
        # SUPPLIERS
        # ==================================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS suppliers (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                name TEXT NOT NULL,

                contact_person TEXT,

                phone TEXT,

                email TEXT,

                address TEXT
            )
        """)

        # ==================================================
        # INVENTORY BATCHES
        # ==================================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS inventory_batches (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                medicine_id INTEGER NOT NULL,

                supplier_id INTEGER,

                batch_number TEXT NOT NULL,

                po_number TEXT,

                quantity INTEGER NOT NULL,

                expiration_date DATE NOT NULL,

                received_date TIMESTAMP
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (medicine_id)
                    REFERENCES medicines(id),

                FOREIGN KEY (supplier_id)
                    REFERENCES suppliers(id)
            )
        """)

        # ==================================================
        # STOCK TRANSACTIONS
        # ==================================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS stock_transactions (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                medicine_id INTEGER NOT NULL,

                batch_id INTEGER,

                transaction_type TEXT NOT NULL,

                quantity INTEGER NOT NULL,

                po_number TEXT,

                notes TEXT,

                user_id INTEGER,

                timestamp TIMESTAMP
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (medicine_id)
                    REFERENCES medicines(id),

                FOREIGN KEY (batch_id)
                    REFERENCES inventory_batches(id),

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
            )
        """)

        # ==================================================
        # CUSTOMER INQUIRIES
        # ==================================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS customer_inquiries (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                user_query TEXT NOT NULL,

                bot_response TEXT NOT NULL,

                matched_medicine_id INTEGER,

                timestamp TIMESTAMP
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (matched_medicine_id)
                    REFERENCES medicines(id)
            )
        """)

        # ==================================================
        # AUDIT TRAIL
        # ==================================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS audit_trail (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                user_id INTEGER,

                username TEXT,

                action TEXT NOT NULL,

                details TEXT,

                timestamp TIMESTAMP
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
            )
        """)

        # ==================================================
        # DATABASE MIGRATIONS
        # ==================================================

        # Add PO Number to existing inventory batches.

        add_column_if_missing(
            cursor,
            "inventory_batches",
            "po_number",
            "TEXT"
        )

        # Add PO Number to existing stock transactions.

        add_column_if_missing(
            cursor,
            "stock_transactions",
            "po_number",
            "TEXT"
        )

        # ==================================================
        # REMOVE CUSTOMER ORDERS
        # ==================================================

        # This removes the old customer_orders table
        # and its stored records.

        cursor.execute("""
            DROP TABLE IF EXISTS customer_orders
        """)

        # ==================================================
        # DEFAULT ADMIN
        # ==================================================

        cursor.execute(
            """
            SELECT id
            FROM users
            WHERE username = ?
            """,
            ("admin",)
        )

        if not cursor.fetchone():

            cursor.execute(
                """
                INSERT INTO users
                (
                    username,
                    password,
                    role,
                    full_name
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    "admin",
                    hash_password("admin123"),
                    "Administrator",
                    "Tinay Riceplate"
                )
            )

        # ==================================================
        # DEFAULT PHARMACIST
        # ==================================================

        cursor.execute(
            """
            SELECT id
            FROM users
            WHERE username = ?
            """,
            ("pharmacist1",)
        )

        if not cursor.fetchone():

            cursor.execute(
                """
                INSERT INTO users
                (
                    username,
                    password,
                    role,
                    full_name
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    "pharmacist1",
                    hash_password("pharma123"),
                    "Pharmacist",
                    "Kristine"
                )
            )

        # ==================================================
        # INDEXES
        # ==================================================

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_batches_medicine
            ON inventory_batches(medicine_id)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_batches_po
            ON inventory_batches(po_number)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_transactions_medicine
            ON stock_transactions(medicine_id)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_transactions_po
            ON stock_transactions(po_number)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_transactions_timestamp
            ON stock_transactions(timestamp)
        """)

        conn.commit()

    except Exception:

        conn.rollback()
        raise

    finally:

        conn.close()


# ==========================================================
# AUDIT LOG
# ==========================================================

def log_audit(
    user_id,
    username,
    action,
    details=""
):

    conn = get_db_connection()

    try:

        conn.execute(
            """
            INSERT INTO audit_trail
            (
                user_id,
                username,
                action,
                details
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                user_id,
                username,
                action,
                details
            )
        )

        conn.commit()

    finally:

        conn.close()


# ==========================================================
# MEDICINE STOCK SUMMARY
# ==========================================================

def get_medicine_stock_summary():

    conn = get_db_connection()

    query = """
        SELECT

            m.id,

            m.name,

            m.generic_name,

            m.brand_name,

            m.category,

            m.dosage_strength,

            m.price,

            COALESCE(
                SUM(
                    CASE
                        WHEN b.quantity > 0
                        THEN b.quantity
                        ELSE 0
                    END
                ),
                0
            ) AS available_stock

        FROM medicines m

        LEFT JOIN inventory_batches b
            ON m.id = b.medicine_id

        GROUP BY

            m.id,
            m.name,
            m.generic_name,
            m.brand_name,
            m.category,
            m.dosage_strength,
            m.price

        ORDER BY
            m.name ASC
    """

    try:

        df = pd.read_sql_query(
            query,
            conn
        )

        return df

    finally:

        conn.close()


# ==========================================================
# GET SINGLE MEDICINE STOCK
# ==========================================================

def get_medicine_stock(medicine_id):

    conn = get_db_connection()

    try:

        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT

                m.id,

                m.name,

                m.generic_name,

                m.brand_name,

                m.category,

                m.dosage_strength,

                m.price,

                COALESCE(
                    SUM(
                        CASE
                            WHEN b.quantity > 0
                            THEN b.quantity
                            ELSE 0
                        END
                    ),
                    0
                ) AS available_stock

            FROM medicines m

            LEFT JOIN inventory_batches b
                ON m.id = b.medicine_id

            WHERE m.id = ?

            GROUP BY

                m.id,
                m.name,
                m.generic_name,
                m.brand_name,
                m.category,
                m.dosage_strength,
                m.price
            """,
            (medicine_id,)
        )

        result = cursor.fetchone()

        if result:
            return dict(result)

        return None

    finally:

        conn.close()


# ==========================================================
# GET PO NUMBER BY BATCH
# ==========================================================

def get_batch_po_number(batch_id):

    conn = get_db_connection()

    try:

        result = conn.execute(
            """
            SELECT po_number
            FROM inventory_batches
            WHERE id = ?
            """,
            (batch_id,)
        ).fetchone()

        if result:
            return result["po_number"]

        return None

    finally:

        conn.close()


# ==========================================================
# GET INVENTORY BATCHES WITH PO NUMBER
# ==========================================================

def get_inventory_batches(medicine_id=None):

    conn = get_db_connection()

    try:

        query = """
            SELECT

                b.id,

                b.medicine_id,

                m.name AS medicine,

                b.supplier_id,

                s.name AS supplier,

                b.batch_number,

                b.po_number,

                b.quantity,

                b.expiration_date,

                b.received_date

            FROM inventory_batches b

            JOIN medicines m
                ON m.id = b.medicine_id

            LEFT JOIN suppliers s
                ON s.id = b.supplier_id
        """

        params = []

        if medicine_id is not None:

            query += """
                WHERE b.medicine_id = ?
            """

            params.append(medicine_id)

        query += """
            ORDER BY
                b.expiration_date ASC,
                b.id ASC
        """

        return pd.read_sql_query(
            query,
            conn,
            params=params
        )

    finally:

        conn.close()


# ==========================================================
# GET STOCK TRANSACTIONS WITH PO NUMBER
# ==========================================================

def get_stock_transactions(limit=None):

    conn = get_db_connection()

    try:

        query = """
            SELECT

                st.id,

                st.medicine_id,

                m.name AS medicine,

                st.batch_id,

                st.transaction_type,

                st.quantity,

                COALESCE(
                    st.po_number,
                    b.po_number,
                    '—'
                ) AS po_number,

                st.notes,

                u.username AS processed_by,

                st.timestamp

            FROM stock_transactions st

            JOIN medicines m
                ON m.id = st.medicine_id

            LEFT JOIN inventory_batches b
                ON b.id = st.batch_id

            LEFT JOIN users u
                ON u.id = st.user_id

            ORDER BY
                st.timestamp DESC,
                st.id DESC
        """

        params = []

        if limit is not None:

            query += """
                LIMIT ?
            """

            params.append(int(limit))

        return pd.read_sql_query(
            query,
            conn,
            params=params
        )

    finally:

        conn.close()
