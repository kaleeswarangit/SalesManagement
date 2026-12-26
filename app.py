import streamlit as st

from db import init_db, get_connection
from modules.auth import render_login
from modules.customers import render_customer_manager
from modules.sales import render_sales_dashboard
from modules.payments import render_payment_manager
from modules.analytics import render_analytics
from modules.users import render_user_manager

st.set_page_config(page_title="Sales Management", page_icon=":material/point_of_sale:", layout="wide")


@st.cache_resource
def initialize_database():
    conn = get_connection()
    try:
        init_db(conn)
    finally:
        conn.close()
    return True


def run_app():
    st.sidebar.title("Sales management")

    if "db_ready" not in st.session_state:
        st.session_state.db_ready = False

    try:
        initialize_database()
        conn = get_connection()
        st.session_state.db_ready = True
    except Exception as exc:
        st.session_state.db_ready = False
        st.sidebar.warning(f"Database connection issue: {exc}")

    if not st.session_state.db_ready:
        st.warning("The local SQLite database could not be opened.")
        st.stop()

    try:
        user = st.session_state.get("user")
        if user is None:
            render_login(conn)
            return

        st.sidebar.caption(f"Signed in as {user['username']} ({user['role']})")
        if st.sidebar.button("Sign out"):
            st.session_state.pop("user", None)
            st.rerun()

        modules = ["Sales", "Customers", "Payments", "Analytics"]
        if user["role"] == "Super Admin":
            modules.append("Users")

        st.sidebar.caption("Modules")
        module = st.sidebar.radio("Navigate", modules, index=0)

        if module == "Sales":
            render_sales_dashboard(conn, user)
        elif module == "Customers":
            render_customer_manager(conn, user)
        elif module == "Payments":
            render_payment_manager(conn, user)
        elif module == "Analytics":
            render_analytics(conn, user)
        elif module == "Users" and user["role"] == "Super Admin":
            render_user_manager(conn, user)
        else:
            st.error("You do not have permission to access this module.")
    finally:
        conn.close()


run_app()
