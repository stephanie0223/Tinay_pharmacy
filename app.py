
import streamlit as st

from database import init_db
from auth import login_page, logout

from modules.dashboard import render as dashboard
from modules.users import render as user_management
from modules.medicine import render as medicine_information
from modules.inventory import render as inventory_management
from modules.expiry import render as expiry_tracking
from modules.suppliers import render as supplier_management
from modules.chatbot import render as ai_chatbot
from modules.inquiries import render as customer_inquiries
from modules.alerts import render as notifications_alerts
from modules.reports import render as reports_analytics
from modules.audit import render as audit_trail
from modules.order_requests import render as order_requests


# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="Tinay's Pharmacy",
    page_icon="💊",
    layout="wide"
)


# ==========================================
# PINK PHARMACY THEME
# ==========================================

st.markdown("""
<style>

.stApp {
    background-color: #FFF5F8;
}

section[data-testid="stSidebar"] {
    background: linear-gradient(
        180deg,
        #F8BBD0 0%,
        #FCE4EC 50%,
        #FFF5F8 100%
    );
    border-right: 2px solid #F48FB1;
}

section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3 {
    color: #AD1457;
}

section[data-testid="stSidebar"] p {
    color: #880E4F;
}

section[data-testid="stSidebar"]
div[role="radiogroup"] label {
    background-color: rgba(255,255,255,0.65);
    border-radius: 10px;
    padding: 10px 12px;
    margin-bottom: 6px;
    transition: 0.2s;
}

section[data-testid="stSidebar"]
div[role="radiogroup"] label:hover {
    background-color: #F8BBD0;
}

.stButton > button {
    background-color: #E91E63;
    color: white;
    border: none;
    border-radius: 10px;
    padding: 8px 18px;
    font-weight: 600;
    transition: 0.2s;
}

.stButton > button:hover {
    background-color: #C2185B;
    color: white;
    border: none;
}

h1 {
    color: #AD1457;
    font-weight: 700;
}

h2 {
    color: #C2185B;
}

h3 {
    color: #D81B60;
}

div[data-testid="stMetric"] {
    background-color: white;
    border: 1px solid #F8BBD0;
    border-left: 5px solid #E91E63;
    border-radius: 12px;
    padding: 15px;
    box-shadow: 0px 3px 10px rgba(233,30,99,0.12);
}

.stTextInput input,
.stNumberInput input,
.stTextArea textarea,
.stSelectbox div[data-baseweb="select"],
.stMultiSelect div[data-baseweb="select"] {
    border-radius: 8px;
}

.stTextInput input:focus,
.stNumberInput input:focus,
.stTextArea textarea:focus {
    border-color: #E91E63;
}

button[data-baseweb="tab"] {
    color: #AD1457;
    font-weight: 600;
}

button[data-baseweb="tab"][aria-selected="true"] {
    color: #E91E63;
}

div[data-testid="stDataFrame"] {
    border: 1px solid #F8BBD0;
    border-radius: 10px;
}

div[data-testid="stAlert"] {
    border-radius: 10px;
}

hr {
    border-color: #F8BBD0;
}

.streamlit-expanderHeader {
    background-color: #FCE4EC;
    color: #AD1457;
    border-radius: 10px;
}

.pharmacy-card {
    background-color: white;
    border-radius: 18px;
    padding: 30px;
    border: 1px solid #F8BBD0;
    box-shadow: 0px 5px 20px rgba(233,30,99,0.15);
}

.pink-title {
    color: #E91E63;
    font-size: 32px;
    font-weight: 700;
}

.order-request-menu {
    background-color: #FCE4EC;
    border-left: 5px solid #E91E63;
    border-radius: 10px;
    padding: 10px;
}

::-webkit-scrollbar {
    width: 8px;
}

::-webkit-scrollbar-track {
    background: #FFF5F8;
}

::-webkit-scrollbar-thumb {
    background: #F48FB1;
    border-radius: 10px;
}

::-webkit-scrollbar-thumb:hover {
    background: #E91E63;
}

</style>
""", unsafe_allow_html=True)


# ==========================================
# INITIALIZE DATABASE
# ==========================================

init_db()


# ==========================================
# SESSION STATE
# ==========================================

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

if "user_info" not in st.session_state:
    st.session_state.user_info = None


# ==========================================
# LOGIN
# ==========================================

if not st.session_state.logged_in:

    login_page()


# ==========================================
# LOGGED-IN SYSTEM
# ==========================================

else:

    user = st.session_state.user_info

    if not user:
        st.session_state.logged_in = False
        st.rerun()

    # ==========================================
    # NORMALIZE USER ROLE
    # ==========================================

    raw_role = str(
        user.get("role", "") or ""
    ).strip()

    role_key = " ".join(
        raw_role.lower()
        .replace("_", " ")
        .replace("-", " ")
        .split()
    )

    ROLE_ALIASES = {
        "administrator": "Administrator",
        "admin": "Administrator",
        "pharmacist": "Pharmacist",
        "staff": "Staff",
        "tablet based": "Tablet-based",
        "tablet": "Tablet-based",
        "customer": "Tablet-based",
        "guest": "Tablet-based",
    }

    role = ROLE_ALIASES.get(
        role_key,
        raw_role
    )


    # ==========================================
    # ROLE-BASED MENU
    # ==========================================

    ROLE_MENUS = {

        "Administrator": [

            "Dashboard",
            "User Management",
            "Medicine Information",
            "Inventory Management",
            "Batch & Expiration Tracking",
            "Supplier Management",
            "Notifications & Alerts",
            "Reports & Analytics",
            "Customer Inquiries",
            "Order Requests",
            "Audit Trail"

        ],

        "Pharmacist": [

            "Dashboard",
            "Inventory Management",
            "Batch & Expiration Tracking",
            "Notifications & Alerts",
            "Order Requests"

        ],

        "Staff": [

            "Dashboard",
            "Inventory Management",
            "Batch & Expiration Tracking",
            "Notifications & Alerts",
            "Order Requests"

        ],

        "Tablet-based": [

            "AI Chatbot Tablet-based"

        ]

    }


    # ==========================================
    # SIDEBAR
    # ==========================================

    st.sidebar.title("Tinay's Pharmacy")

    st.sidebar.write(
        f"**User:** {user.get('full_name', 'User')}"
    )

    st.sidebar.write(
        f"**Role:** {role}"
    )

    st.sidebar.markdown("---")


    # ==========================================
    # LOGOUT / EXIT
    # ==========================================

    logout_label = (
        "🚪 Exit"
        if role == "Tablet-based"
        else "🚪 Logout"
    )

    if st.sidebar.button(
        logout_label,
        use_container_width=True
    ):

        logout()
        st.stop()


    st.sidebar.markdown("---")


    # ==========================================
    # GET ROLE MENU
    # ==========================================

    menu = ROLE_MENUS.get(role, [])

    if not menu:

        st.error("🚫 Unauthorized user role.")

        st.caption(
            f"Role returned by the account: {raw_role!r}"
        )

        st.info(
            "Please check the role assigned to this account "
            "in User Management. Allowed roles are "
            "Administrator, Pharmacist, Staff, and Tablet-based."
        )

        st.stop()


    # ==========================================
    # NAVIGATION
    # ==========================================

    choice = st.sidebar.radio(
        "Navigation",
        menu,
        key=f"navigation_{role}"
    )


    # ==========================================
    # CUSTOMER CHATBOT INSTRUCTIONS
    # ==========================================

    if role == "Tablet-based":

        with st.sidebar.expander(
            "📖 How to Use the AI Pharmacy Chatbot",
            expanded=False
        ):

            st.markdown("""
            **1. Search for Medicine**

            Search for the medicine you need to check its availability.

            **2. Request to Buy**

            If the medicine is available, tell the chatbot
            that you would like to buy it.

            **3. Choose Quantity**

            Enter the quantity you want to purchase.

            **4. Add to Cart**

            Tap the **Add to Cart** button.

            **5. Send Order**

            Go to **My Cart**, review your order, and tap
            **Print Reference Slip & Send Order** to send your order request.
            """)


    # ==========================================
    # PAGE ACCESS VALIDATION
    # ==========================================

    LIMITED_ACCESS = [

        "Dashboard",
        "Inventory Management",
        "Batch & Expiration Tracking",
        "Notifications & Alerts",
        "Order Requests"

    ]

    if role in ["Pharmacist", "Staff"]:

        if choice not in LIMITED_ACCESS:

            st.error("🚫 Access Denied.")
            st.stop()


    # ==========================================
    # DASHBOARD
    # ==========================================

    if choice == "Dashboard":

        dashboard(user)


    # ==========================================
    # USER MANAGEMENT
    # ==========================================

    elif choice == "User Management":

        if role != "Administrator":
            st.error("🚫 Administrator access only.")
            st.stop()

        user_management(user)


    # ==========================================
    # MEDICINE INFORMATION
    # ==========================================

    elif choice == "Medicine Information":

        if role != "Administrator":
            st.error("🚫 Administrator access only.")
            st.stop()

        medicine_information(user)


    # ==========================================
    # INVENTORY MANAGEMENT
    # ADMINISTRATOR / PHARMACIST / STAFF
    # ==========================================

    elif choice == "Inventory Management":

        if role not in [
            "Administrator",
            "Pharmacist",
            "Staff"
        ]:

            st.error("🚫 Access Denied.")
            st.stop()

        inventory_management(user)


    # ==========================================
    # BATCH & EXPIRATION TRACKING
    # ==========================================

    elif choice == "Batch & Expiration Tracking":

        if role not in [
            "Administrator",
            "Pharmacist",
            "Staff"
        ]:

            st.error("🚫 Access Denied.")
            st.stop()

        expiry_tracking(user)


    # ==========================================
    # SUPPLIER MANAGEMENT
    # ==========================================

    elif choice == "Supplier Management":

        if role != "Administrator":
            st.error("🚫 Administrator access only.")
            st.stop()

        supplier_management(user)


    # ==========================================
    # NOTIFICATIONS & ALERTS
    # ==========================================

    elif choice == "Notifications & Alerts":

        if role not in [
            "Administrator",
            "Pharmacist",
            "Staff"
        ]:

            st.error("🚫 Access Denied.")
            st.stop()

        notifications_alerts(user)


    # ==========================================
    # REPORTS & ANALYTICS
    # ==========================================

    elif choice == "Reports & Analytics":

        if role != "Administrator":
            st.error("🚫 Administrator access only.")
            st.stop()

        reports_analytics(user)


    # ==========================================
    # CUSTOMER INQUIRIES
    # ==========================================

    elif choice == "Customer Inquiries":

        if role != "Administrator":
            st.error("🚫 Administrator access only.")
            st.stop()

        customer_inquiries(user)


    # ==========================================
    # ORDER REQUESTS
    # ==========================================

    elif choice == "Order Requests":

        if role not in [
            "Administrator",
            "Pharmacist",
            "Staff"
        ]:

            st.error("🚫 Access Denied.")
            st.stop()

        order_requests(user)


    # ==========================================
    # AUDIT TRAIL
    # ==========================================

    elif choice == "Audit Trail":

        if role != "Administrator":
            st.error("🚫 Administrator access only.")
            st.stop()

        audit_trail(user)


    # ==========================================
    # AI CHATBOT TABLET
    # ==========================================

    elif choice == "AI Chatbot Tablet-based":

        if role != "Tablet-based":
            st.error("🚫 Access Denied.")
            st.stop()

        ai_chatbot(user)
