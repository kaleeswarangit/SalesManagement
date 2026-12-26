import streamlit as st


def get_user_count(conn):
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT COUNT(*) FROM users")
        return cursor.fetchone()[0]
    finally:
        cursor.close()


def authenticate(conn, username, password):
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT user_id, username, password, branch_id, role, email
            FROM users WHERE username = ?
            """,
            (username,),
        )
        user = cursor.fetchone()
        user = dict(user) if user is not None else None
    finally:
        cursor.close()

    if user is None or user["password"] != password:
        return None

    user.pop("password")
    return user


def render_login(conn):
    st.title("Sales Management")
    st.subheader("Sign in")
    with st.form("login_form"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")

    if not submitted:
        return
    user = authenticate(conn, username.strip(), password)
    if user is None:
        st.error("Invalid username or password.")
        return
    st.session_state.user = user
    st.rerun()
