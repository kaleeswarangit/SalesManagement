import pandas as pd
import streamlit as st

_USER_ROLES = ["Admin", "Super Admin"]


def fetch_users(conn):
    return pd.read_sql(
        """
        SELECT u.user_id, u.username, u.role, u.email, b.branch_name
        FROM users u
        LEFT JOIN branches b ON u.branch_id = b.branch_id
        ORDER BY u.username
        """,
        conn,
    )


def fetch_user_records(conn):
    return pd.read_sql(
        """
        SELECT user_id, username, role, email, branch_id
        FROM users
        ORDER BY username
        """,
        conn,
    )


def update_user(conn, editor, user_id, username, email, role, branch_id, new_password):
    if editor["role"] != "Super Admin":
        raise ValueError("Only a Super Admin can manage user accounts.")
    if role not in _USER_ROLES:
        raise ValueError("Select a valid user role.")
    if not username.strip() or not email.strip():
        raise ValueError("Username and email are required.")
    if "@" not in email:
        raise ValueError("Enter a valid email address.")
    if new_password and len(new_password) < 5:
        raise ValueError("Use a password with at least 5 characters.")
    if role == "Admin" and branch_id is None:
        raise ValueError("Assign a branch to an Admin account.")

    assigned_branch_id = int(branch_id) if role == "Admin" else None
    cursor = conn.cursor()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "SELECT user_id, username, role, branch_id FROM users WHERE user_id = ?",
            (user_id,),
        )
        current = cursor.fetchone()
        if current is None:
            raise ValueError("The selected user no longer exists.")
        old_user_id, _, old_role, old_branch_id = current
        if old_role == "Super Admin" and role != "Super Admin":
            cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'Super Admin'")
            if cursor.fetchone()[0] <= 1:
                raise ValueError("The last Super Admin account cannot be changed to Admin.")
        if role == "Admin":
            cursor.execute("SELECT 1 FROM branches WHERE branch_id = ?", (assigned_branch_id,))
            if cursor.fetchone() is None:
                raise ValueError("Select an existing branch for the Admin account.")
            cursor.execute(
                """
                SELECT COUNT(*) FROM users
                WHERE role = 'Admin' AND branch_id = ? AND user_id <> ?
                """,
                (assigned_branch_id, user_id),
            )
            if cursor.fetchone()[0]:
                raise ValueError("This branch already has an Admin account.")

        cursor.execute(
            """
            UPDATE users
            SET username = ?, email = ?, role = ?, branch_id = ?,
                password = COALESCE(?, password)
            WHERE user_id = ?
            """,
            (
                username.strip(),
                email.strip(),
                role,
                assigned_branch_id,
                new_password,
                user_id,
            ),
        )

        if old_role == "Admin" and old_branch_id is not None:
            cursor.execute(
                """
                UPDATE branches SET branch_admin_name = NULL
                WHERE branch_id = ?
                """,
                (old_branch_id,),
            )
        if role == "Admin":
            cursor.execute(
                "UPDATE branches SET branch_admin_name = ? WHERE branch_id = ?",
                (username.strip(), assigned_branch_id),
            )
        conn.commit()
        return {
            "user_id": old_user_id,
            "username": username.strip(),
            "email": email.strip(),
            "role": role,
            "branch_id": assigned_branch_id,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()


def delete_user(conn, editor, user_id):
    if editor["role"] != "Super Admin":
        raise ValueError("Only a Super Admin can manage user accounts.")
    if user_id == editor["user_id"]:
        raise ValueError("You cannot delete the account you are currently signed in with.")

    cursor = conn.cursor()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "SELECT username, role, branch_id FROM users WHERE user_id = ?",
            (user_id,),
        )
        target = cursor.fetchone()
        if target is None:
            raise ValueError("The selected user no longer exists.")
        _, role, branch_id = target
        if role == "Super Admin":
            cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'Super Admin'")
            if cursor.fetchone()[0] <= 1:
                raise ValueError("The last Super Admin account cannot be deleted.")
        if role == "Admin" and branch_id is not None:
            cursor.execute(
                """
                UPDATE branches SET branch_admin_name = NULL
                WHERE branch_id = ?
                """,
                (branch_id,),
            )
        cursor.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()


def render_user_manager(conn, current_user):
    if current_user["role"] != "Super Admin":
        st.error("Only a Super Admin can manage user accounts.")
        return

    st.title("User management")
    st.caption("Create, edit, or delete user accounts and branch assignments.")
    success_message = st.session_state.pop("_user_manager_message", None)
    if success_message:
        st.success(success_message)

    branches_df = pd.read_sql(
        "SELECT branch_id, branch_name FROM branches ORDER BY branch_name",
        conn,
    )
    branches = [(int(row.branch_id), row.branch_name) for row in branches_df.itertuples(index=False)]
    branch_names = {branch_id: name for branch_id, name in branches}

    with st.expander("Create user"):
        with st.form("create_user_form"):
            username = st.text_input("Username", max_chars=100)
            email = st.text_input("Email", max_chars=255)
            password = st.text_input(
                "Temporary password (minimum 5 characters)",
                type="password",
            )
            role = st.selectbox("Role", _USER_ROLES)
            branch = None
            if role == "Admin":
                if branches:
                    branch = st.selectbox(
                        "Assigned branch",
                        branches,
                        format_func=lambda item: item[1],
                    )
                else:
                    st.warning("Add a branch before creating an Admin account.")
            submitted = st.form_submit_button(
                "Create user",
                disabled=(role == "Admin" and not branches),
            )

        if submitted:
            username = username.strip()
            email = email.strip()
            if not username or not email or not password:
                st.error("Username, email, and password are required.")
            elif "@" not in email:
                st.error("Enter a valid email address.")
            elif len(password) < 5:
                st.error("Use a password with at least 5 characters.")
            else:
                cursor = conn.cursor()
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    if role == "Admin":
                        cursor.execute(
                            "SELECT COUNT(*) FROM users WHERE branch_id = ? AND role = 'Admin'",
                            (branch[0],),
                        )
                        if cursor.fetchone()[0] > 0:
                            raise ValueError("This branch already has an Admin account.")
                    cursor.execute(
                        """
                        INSERT INTO users (username, password, branch_id, role, email)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            username,
                            password,
                            branch[0] if role == "Admin" else None,
                            role,
                            email,
                        ),
                    )
                    if role == "Admin":
                        cursor.execute(
                            "UPDATE branches SET branch_admin_name = ? WHERE branch_id = ?",
                            (username, branch[0]),
                        )
                    conn.commit()
                    st.success(f"User '{username}' created.")
                except Exception as exc:
                    conn.rollback()
                    st.error(f"The user could not be created: {exc}")
                finally:
                    cursor.close()

    st.subheader("Users")
    users_df = fetch_users(conn)
    st.dataframe(
        users_df,
        hide_index=True,
        column_config={"user_id": st.column_config.NumberColumn("User #", format="%d")},
    )
    user_records_df = fetch_user_records(conn)
    user_records = user_records_df.set_index("user_id").to_dict(orient="index")
    user_ids = [int(user_id) for user_id in user_records_df["user_id"]]
    if not user_ids:
        st.info("No user accounts are available.")
        return
    if st.session_state.get("manage_user_id") not in user_ids:
        st.session_state.pop("manage_user_id", None)

    user_id = st.selectbox(
        "Account to edit",
        user_ids,
        key="manage_user_id",
        format_func=lambda selected_id: _format_user_option(
            user_records[selected_id],
            branch_names,
        ),
    )
    selected_user = user_records[user_id]
    branch_options = [None] + [branch_id for branch_id, _ in branches]
    role_index = _USER_ROLES.index(selected_user["role"])
    branch_index = branch_options.index(
        int(selected_user["branch_id"]) if pd.notna(selected_user["branch_id"]) else None
    )

    st.subheader("Edit user")
    with st.form(f"edit_user_form_{user_id}"):
        updated_username = st.text_input(
            "Admin username" if selected_user["role"] == "Admin" else "Username",
            value=selected_user["username"],
            max_chars=100,
            key=f"edit_username_{user_id}",
        )
        updated_email = st.text_input(
            "Admin email" if selected_user["role"] == "Admin" else "Email",
            value=selected_user["email"],
            max_chars=255,
            key=f"edit_email_{user_id}",
        )
        updated_role = st.selectbox(
            "Role",
            _USER_ROLES,
            index=role_index,
            key=f"edit_role_{user_id}",
        )
        updated_branch_id = st.selectbox(
            "Assigned branch",
            branch_options,
            index=branch_index,
            key=f"edit_branch_{user_id}",
            format_func=lambda branch_id: (
                "No branch" if branch_id is None else branch_names[branch_id]
            ),
            help="Admin accounts require a branch; Super Admin accounts do not use one.",
        )
        new_password = st.text_input(
            "New password (minimum 5 characters)",
            type="password",
            key=f"edit_password_{user_id}",
            help="Leave blank to keep the current password.",
        )
        update_submitted = st.form_submit_button("Save user changes")

    if update_submitted:
        try:
            updated_user = update_user(
                conn,
                current_user,
                user_id,
                updated_username,
                updated_email,
                updated_role,
                updated_branch_id,
                new_password,
            )
        except Exception as exc:
            st.error(f"The user could not be updated: {exc}")
        else:
            if user_id == current_user["user_id"]:
                st.session_state.user = updated_user
            st.session_state["_user_manager_message"] = f"User '{updated_user['username']}' updated."
            st.rerun()
    with st.form(f"delete_user_form_{user_id}"):
        confirm_delete = st.checkbox(
            f"Confirm deletion of user '{selected_user['username']}'",
            key=f"confirm_delete_user_{user_id}",
        )
        delete_submitted = st.form_submit_button(
            "Delete user",
            type="secondary",
            disabled=(user_id == current_user["user_id"]),
        )
    if user_id == current_user["user_id"]:
        st.caption("You cannot delete the account you are currently signed in with.")

    if delete_submitted:
        if not confirm_delete:
            st.error("Confirm the user deletion before continuing.")
        else:
            try:
                delete_user(conn, current_user, user_id)
            except Exception as exc:
                st.error(f"The user could not be deleted: {exc}")
            else:
                st.session_state.pop("manage_user_id", None)
                st.session_state["_user_manager_message"] = (
                    f"User '{selected_user['username']}' deleted."
                )
                st.rerun()


def _format_user_option(user, branch_names):
    if user["role"] == "Admin" and pd.notna(user["branch_id"]):
        branch_name = branch_names.get(int(user["branch_id"]), "Unassigned branch")
        return f"{branch_name} Admin — {user['username']}"
    return f"{user['role']} — {user['username']}"
