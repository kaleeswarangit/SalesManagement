from decimal import Decimal

import pandas as pd
import streamlit as st


def fetch_sales(conn, user):
    branch_filter = ""
    params = []
    if user["role"] == "Admin":
        branch_filter = "WHERE c.branch_id = ?"
        params.append(user["branch_id"])
    query = """
        SELECT c.sale_id, b.branch_name, c.customer_name, c.mobile_number,
               c.product_name, c.sale_date, c.gross_sales, c.received_amount,
               c.pending_amount, c.status
        FROM customers c
        LEFT JOIN branches b ON c.branch_id = b.branch_id
        {branch_filter}
        ORDER BY c.sale_date DESC, c.sale_id DESC
    """.format(branch_filter=branch_filter)
    return pd.read_sql(query, conn, params=params)


def add_sale(conn, user):
    branches = get_branches(conn, user)
    if not branches:
        st.warning("Add or assign a branch before recording a sale.")
        return

    with st.form("add_sale_form"):
        if user["role"] == "Admin":
            branch = branches[0]
            st.text_input("Branch", value=branch[1], disabled=True)
        else:
            branch = st.selectbox("Branch", branches, format_func=lambda item: item[1])
        customer_name = st.text_input("Customer name", max_chars=150)
        mobile_number = st.text_input("Mobile number", max_chars=30)
        product_name = st.selectbox("Course", ["DS", "DA", "BA", "FSD", "ML", "AI", "BI", "SQL"])
        sale_date = st.date_input("Sale date")
        gross_sales = st.number_input("Gross sales", min_value=0.01, value=100000.0, step=100.0)
        received_amount = st.number_input(
            "Initial amount received",
            min_value=0.0,
            max_value=gross_sales,
            step=100.0,
        )
        payment_mode = st.selectbox("Initial payment mode", ["Cash", "Bank Transfer", "UPI", "Card", "Cheque"])
        submitted = st.form_submit_button("Save sale")

    if not submitted:
        return
    customer_name = customer_name.strip()
    if not customer_name:
        st.error("Customer name is required.")
        return

    gross = Decimal(str(gross_sales)).quantize(Decimal("0.01"))
    received = Decimal(str(received_amount)).quantize(Decimal("0.01"))
    cursor = conn.cursor()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cursor.execute(
            """
            INSERT INTO customers
                (branch_id, sale_date, customer_name, mobile_number, product_name,
                 gross_sales, received_amount, status)
            VALUES (?, ?, ?, ?, ?, ?, 0, 'Open')
            """,
            (
                branch[0],
                sale_date.isoformat(),
                customer_name,
                mobile_number.strip() or None,
                product_name,
                float(gross),
            ),
        )
        sale_id = cursor.lastrowid
        if received > 0:
            cursor.execute(
                """
                INSERT INTO split_payments (sale_id, payment_date, amount_paid, payment_mode)
                VALUES (?, ?, ?, ?)
                """,
                (sale_id, sale_date.isoformat(), float(received), payment_mode),
            )
        conn.commit()
        st.success(f"Sale #{sale_id} saved successfully.")
    except Exception as exc:
        conn.rollback()
        st.error(f"The sale could not be saved: {exc}")
    finally:
        cursor.close()


def get_branches(conn, user):
    if user["role"] == "Admin":
        df = pd.read_sql(
            "SELECT branch_id, branch_name FROM branches WHERE branch_id = ?",
            conn,
            params=[user["branch_id"]],
        )
    else:
        df = pd.read_sql("SELECT branch_id, branch_name FROM branches ORDER BY branch_name", conn)
    return [(int(row.branch_id), row.branch_name) for row in df.itertuples(index=False)]


def render_sales_dashboard(conn, user):
    st.title("Sales")
    st.caption("Record customer course sales and review received and pending amounts.")

    with st.expander("Add new sale"):
        add_sale(conn, user)

    sales_df = fetch_sales(conn, user)
    if sales_df.empty:
        st.info("No sales available yet.")
        return

    filter_col, status_col = st.columns(2)
    branch_names = sorted(sales_df["branch_name"].dropna().unique().tolist())
    selected_branches = filter_col.multiselect("Branches", branch_names, default=branch_names)
    statuses = sorted(sales_df["status"].dropna().unique().tolist())
    selected_statuses = status_col.multiselect("Status", statuses, default=statuses)
    filtered_sales = sales_df[
        sales_df["branch_name"].isin(selected_branches)
        & sales_df["status"].isin(selected_statuses)
    ]

    total_sales = float(filtered_sales["gross_sales"].sum())
    total_received = float(filtered_sales["received_amount"].sum())
    total_pending = float(filtered_sales["pending_amount"].sum())
    metric_cols = st.columns(3)
    metric_cols[0].metric("Gross sales", f"₹{total_sales:,.2f}")
    metric_cols[1].metric("Received", f"₹{total_received:,.2f}")
    metric_cols[2].metric("Pending", f"₹{total_pending:,.2f}")

    if filtered_sales.empty:
        st.info("No sales match these filters.")
        return

    st.subheader("Branch-wise sales overview")
    branch_summary = filtered_sales.groupby("branch_name", as_index=False)[
        ["gross_sales", "received_amount", "pending_amount"]
    ].sum()
    st.dataframe(
        branch_summary,
        hide_index=True,
        column_config={
            "gross_sales": st.column_config.NumberColumn("Gross sales", format="₹%.2f"),
            "received_amount": st.column_config.NumberColumn("Received", format="₹%.2f"),
            "pending_amount": st.column_config.NumberColumn("Pending", format="₹%.2f"),
        },
    )

    st.subheader("Customer sales")
    st.dataframe(
        filtered_sales,
        hide_index=True,
        column_config={
            "sale_id": st.column_config.NumberColumn("Sale #", format="%d"),
            "sale_date": st.column_config.DateColumn("Date"),
            "gross_sales": st.column_config.NumberColumn("Gross sales", format="₹%.2f"),
            "received_amount": st.column_config.NumberColumn("Received", format="₹%.2f"),
            "pending_amount": st.column_config.NumberColumn("Pending", format="₹%.2f"),
        },
    )
    st.bar_chart(branch_summary, x="branch_name", y="gross_sales")
