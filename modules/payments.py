from datetime import date
from decimal import Decimal

import pandas as pd
import streamlit as st


def fetch_payments(conn, user):
    branch_filter = ""
    params = []
    if user["role"] == "Admin":
        branch_filter = "WHERE c.branch_id = ?"
        params.append(user["branch_id"])
    query = """
        SELECT p.payment_id, p.sale_id, b.branch_name, c.customer_name,
               p.amount_paid, p.payment_date, p.payment_mode
        FROM split_payments p
        JOIN customers c ON p.sale_id = c.sale_id
        LEFT JOIN branches b ON c.branch_id = b.branch_id
        {branch_filter}
        ORDER BY p.payment_date DESC, p.payment_id DESC
    """.format(branch_filter=branch_filter)
    return pd.read_sql(query, conn, params=params)


def fetch_sales_for_payment_edit(conn, user):
    branch_filter = ""
    params = []
    if user["role"] == "Admin":
        branch_filter = "WHERE c.branch_id = ?"
        params.append(user["branch_id"])
    return pd.read_sql(
        """
        SELECT c.sale_id, b.branch_name, c.customer_name
        FROM customers c
        LEFT JOIN branches b ON c.branch_id = b.branch_id
        {branch_filter}
        ORDER BY c.sale_date DESC, c.sale_id DESC
        """.format(branch_filter=branch_filter),
        conn,
        params=params,
    )


def update_payment(conn, user, payment_id, sale_id, payment_date, amount, payment_mode):
    payment_amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    if payment_amount <= 0:
        raise ValueError("Payment amount must be greater than zero.")
    if payment_mode not in ["Cash", "Bank Transfer", "UPI", "Card", "Cheque"]:
        raise ValueError("Select a valid payment mode.")

    cursor = conn.cursor()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute(
            """
            SELECT p.sale_id, p.amount_paid, c.branch_id
            FROM split_payments p
            JOIN customers c ON c.sale_id = p.sale_id
            WHERE p.payment_id = ?
            """,
            (payment_id,),
        )
        current_payment = cursor.fetchone()
        if current_payment is None:
            raise ValueError("The selected payment no longer exists.")
        old_sale_id, old_amount, old_branch_id = current_payment
        if user["role"] == "Admin" and old_branch_id != user["branch_id"]:
            raise ValueError("You can only edit payments for sales in your assigned branch.")

        cursor.execute(
            "SELECT branch_id, pending_amount FROM customers WHERE sale_id = ?",
            (sale_id,),
        )
        target_sale = cursor.fetchone()
        if target_sale is None:
            raise ValueError("The selected sale no longer exists.")
        target_branch_id, target_pending = target_sale
        if user["role"] == "Admin" and target_branch_id != user["branch_id"]:
            raise ValueError("You can only assign payments to sales in your assigned branch.")

        available_amount = Decimal(str(target_pending))
        if sale_id == old_sale_id:
            available_amount += Decimal(str(old_amount))
        if payment_amount > available_amount:
            raise ValueError(
                f"Payment exceeds the available balance of ₹{available_amount:,.2f}."
            )

        cursor.execute(
            """
            UPDATE split_payments
            SET sale_id = ?, payment_date = ?, amount_paid = ?, payment_mode = ?
            WHERE payment_id = ?
            """,
            (sale_id, payment_date.isoformat(), float(payment_amount), payment_mode, payment_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()


def delete_payment(conn, user, payment_id):
    cursor = conn.cursor()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute(
            """
            SELECT c.branch_id
            FROM split_payments p
            JOIN customers c ON c.sale_id = p.sale_id
            WHERE p.payment_id = ?
            """,
            (payment_id,),
        )
        payment = cursor.fetchone()
        if payment is None:
            raise ValueError("The selected payment no longer exists.")
        if user["role"] == "Admin" and payment[0] != user["branch_id"]:
            raise ValueError("You can only delete payments for sales in your assigned branch.")
        cursor.execute("DELETE FROM split_payments WHERE payment_id = ?", (payment_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()


def add_split_payment(conn, user):
    amount_key_to_reset = st.session_state.pop("_reset_payment_amount_key", None)
    if amount_key_to_reset is not None:
        st.session_state[amount_key_to_reset] = 0.0
    success_message = st.session_state.pop("_payment_success_message", None)
    if success_message:
        st.success(success_message)

    branch_filter = ""
    params = []
    if user["role"] == "Admin":
        branch_filter = "AND c.branch_id = ?"
        params.append(user["branch_id"])
    sales = pd.read_sql(
        """
        SELECT c.sale_id, b.branch_name, c.customer_name, c.gross_sales,
               c.received_amount, c.pending_amount
        FROM customers c
        LEFT JOIN branches b ON c.branch_id = b.branch_id
        WHERE c.pending_amount > 0
        {branch_filter}
        ORDER BY c.sale_date DESC, c.sale_id DESC
        """.format(branch_filter=branch_filter),
        conn,
        params=params,
    )
    if sales.empty:
        st.info("There are no outstanding sales to collect.")
        return

    sales_by_id = sales.set_index("sale_id").to_dict(orient="index")
    sale_ids = [int(sale_id) for sale_id in sales["sale_id"]]
    sale_selection_key = "outstanding_sale_id"
    if st.session_state.get(sale_selection_key) not in sale_ids:
        st.session_state.pop(sale_selection_key, None)

    with st.form("split_payment_form"):
        sale_id = st.selectbox(
            "Outstanding sale",
            sale_ids,
            key=sale_selection_key,
            format_func=lambda selected_id: (
                f"{selected_id} | {sales_by_id[selected_id]['branch_name'] or 'Unassigned'} | "
                f"{sales_by_id[selected_id]['customer_name']} | "
                f"pending ₹{sales_by_id[selected_id]['pending_amount']:,.2f}"
            ),
        )
        selected_sale = sales_by_id[sale_id]
        amount_key = "payment_amount"
        if amount_key_to_reset is not None:
            st.session_state[amount_key] = 0.0
        pending_amount = Decimal(str(selected_sale["pending_amount"]))
        amount = st.number_input(
            "Amount paid",
            min_value=0.0,
            max_value=float(pending_amount),
            step=50.0,
            key=amount_key,
        )
        payment_date = st.date_input("Payment date")
        payment_mode = st.selectbox("Payment mode", ["Cash", "Bank Transfer", "UPI", "Card", "Cheque"])
        submitted = st.form_submit_button("Record payment")

    if not submitted:
        return

    cursor = conn.cursor()
    payment_saved = False
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute(
            "SELECT branch_id, pending_amount FROM customers WHERE sale_id = ?",
            (sale_id,),
        )
        sale = cursor.fetchone()
        if sale is None:
            raise ValueError("The selected sale no longer exists.")
        branch_id, pending_amount = sale
        if user["role"] == "Admin" and branch_id != user["branch_id"]:
            raise ValueError("You can only record payments for sales in your assigned branch.")
        payment_amount = Decimal(str(amount)).quantize(Decimal("0.01"))
        pending = Decimal(str(pending_amount))
        if payment_amount <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        if payment_amount > pending:
            raise ValueError(f"Payment exceeds the outstanding balance of ₹{pending:,.2f}.")
        cursor.execute(
            """
            INSERT INTO split_payments (sale_id, payment_date, amount_paid, payment_mode)
            VALUES (?, ?, ?, ?)
            """,
            (sale_id, payment_date.isoformat(), float(payment_amount), payment_mode),
        )
        conn.commit()
        st.session_state["_reset_payment_amount_key"] = amount_key
        st.session_state["_payment_success_message"] = (
            f"Payment of ₹{payment_amount:,.2f} recorded; "
            "the sale balances were updated by the database trigger."
        )
        payment_saved = True
    except Exception as exc:
        conn.rollback()
        st.error(f"The payment could not be recorded: {exc}")
    finally:
        cursor.close()
    if payment_saved:
        st.rerun()


def fetch_outstanding_sales(conn, user):
    branch_filter = ""
    params = []
    if user["role"] == "Admin":
        branch_filter = "AND c.branch_id = ?"
        params.append(user["branch_id"])
    return pd.read_sql(
        """
        SELECT c.sale_id, b.branch_name, c.customer_name, c.sale_date,
               c.gross_sales, c.received_amount, c.pending_amount
        FROM customers c
        LEFT JOIN branches b ON c.branch_id = b.branch_id
        WHERE c.pending_amount > 0
        {branch_filter}
        ORDER BY c.sale_date
        """.format(branch_filter=branch_filter),
        conn,
        params=params,
    )


def render_payment_manager(conn, user):
    st.title("Payments")
    st.caption("Record customer installments and review balances.")
    success_message = st.session_state.pop("_payment_manager_message", None)
    if success_message:
        st.success(success_message)

    with st.expander("Add split payment"):
        add_split_payment(conn, user)

    st.subheader("Outstanding balances")
    outstanding_df = fetch_outstanding_sales(conn, user)
    if outstanding_df.empty:
        st.success("All sales are fully paid.")
    else:
        st.dataframe(
            outstanding_df,
            hide_index=True,
            column_config={
                "sale_id": st.column_config.NumberColumn("Sale #", format="%d"),
                "sale_date": st.column_config.DateColumn("Date"),
                "gross_sales": st.column_config.NumberColumn("Gross sales", format="₹%.2f"),
                "received_amount": st.column_config.NumberColumn("Received", format="₹%.2f"),
                "pending_amount": st.column_config.NumberColumn("Pending", format="₹%.2f"),
            },
        )

    payments_df = fetch_payments(conn, user)
    if payments_df.empty:
        st.info("No payments recorded yet.")
        return

    st.subheader("Payment history")
    st.dataframe(
        payments_df,
        hide_index=True,
        column_config={
            "payment_id": None,
            "sale_id": st.column_config.NumberColumn("Sale #", format="%d"),
            "amount_paid": st.column_config.NumberColumn("Amount paid", format="₹%.2f"),
            "payment_date": st.column_config.DateColumn("Date"),
        },
    )

    st.subheader("Edit or delete a payment")
    payment_records = payments_df.set_index("payment_id").to_dict(orient="index")
    payment_ids = [int(payment_id) for payment_id in payments_df["payment_id"]]
    if st.session_state.get("manage_payment_id") not in payment_ids:
        st.session_state.pop("manage_payment_id", None)
    payment_id = st.selectbox(
        "Payment to manage",
        payment_ids,
        key="manage_payment_id",
        format_func=lambda selected_id: (
            f"#{selected_id} | sale #{payment_records[selected_id]['sale_id']} | "
            f"{payment_records[selected_id]['customer_name']} | "
            f"₹{payment_records[selected_id]['amount_paid']:,.2f}"
        ),
    )
    selected_payment = payment_records[payment_id]

    sale_df = fetch_sales_for_payment_edit(conn, user)
    sale_records = sale_df.set_index("sale_id").to_dict(orient="index")
    sale_ids = [int(sale_id) for sale_id in sale_df["sale_id"]]
    if selected_payment["sale_id"] not in sale_ids:
        st.error("The payment's sale is not available to your account.")
        return

    with st.form(f"edit_payment_form_{payment_id}"):
        updated_sale_id = st.selectbox(
            "Sale",
            sale_ids,
            index=sale_ids.index(int(selected_payment["sale_id"])),
            key=f"edit_payment_sale_{payment_id}",
            format_func=lambda selected_id: (
                f"{selected_id} | {sale_records[selected_id]['branch_name'] or 'Unassigned'} | "
                f"{sale_records[selected_id]['customer_name']}"
            ),
        )
        updated_date = st.date_input(
            "Payment date",
            value=date.fromisoformat(str(selected_payment["payment_date"])),
            key=f"edit_payment_date_{payment_id}",
        )
        updated_amount = st.number_input(
            "Amount paid",
            min_value=0.01,
            value=float(selected_payment["amount_paid"]),
            step=50.0,
            key=f"edit_payment_amount_{payment_id}",
        )
        updated_mode = st.selectbox(
            "Payment mode",
            ["Cash", "Bank Transfer", "UPI", "Card", "Cheque"],
            index=["Cash", "Bank Transfer", "UPI", "Card", "Cheque"].index(
                selected_payment["payment_mode"]
            ),
            key=f"edit_payment_mode_{payment_id}",
        )
        update_submitted = st.form_submit_button("Save payment changes")

    if update_submitted:
        try:
            update_payment(
                conn,
                user,
                payment_id,
                updated_sale_id,
                updated_date,
                updated_amount,
                updated_mode,
            )
        except Exception as exc:
            st.error(f"The payment could not be updated: {exc}")
        else:
            st.session_state["_payment_manager_message"] = "Payment updated."
            st.rerun()

    with st.form(f"delete_payment_form_{payment_id}"):
        confirm_delete = st.checkbox(
            f"Confirm deletion of payment #{payment_id}",
            key=f"confirm_delete_payment_{payment_id}",
        )
        delete_submitted = st.form_submit_button("Delete payment", type="secondary")

    if delete_submitted:
        if not confirm_delete:
            st.error("Confirm the payment deletion before continuing.")
        else:
            try:
                delete_payment(conn, user, payment_id)
            except Exception as exc:
                st.error(f"The payment could not be deleted: {exc}")
            else:
                st.session_state.pop("manage_payment_id", None)
                st.session_state["_payment_manager_message"] = "Payment deleted."
                st.rerun()

    summary = (
        payments_df.groupby("branch_name", as_index=False)["amount_paid"]
        .sum()
        .rename(columns={"amount_paid": "total_collected"})
    )
    st.bar_chart(summary, x="branch_name", y="total_collected")
