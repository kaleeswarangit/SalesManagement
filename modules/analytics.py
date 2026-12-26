from datetime import date

import pandas as pd
import streamlit as st


def get_date_bounds(conn, user):
    cursor = conn.cursor()
    if user["role"] == "Admin":
        cursor.execute(
            "SELECT MIN(sale_date), MAX(sale_date) FROM customers WHERE branch_id = ?",
            (user["branch_id"],),
        )
    else:
        cursor.execute("SELECT MIN(sale_date), MAX(sale_date) FROM customers")
    bounds = cursor.fetchone()
    cursor.close()
    if bounds and bounds[0] is not None:
        return tuple(date.fromisoformat(value) if isinstance(value, str) else value for value in bounds)
    return bounds


def get_branch_names(conn, user):
    if user["role"] == "Admin":
        branches = pd.read_sql(
            "SELECT branch_name FROM branches WHERE branch_id = ? ORDER BY branch_name",
            conn,
            params=[user["branch_id"]],
        )
    else:
        branches = pd.read_sql("SELECT branch_name FROM branches ORDER BY branch_name", conn)
    return branches["branch_name"].tolist()


def build_sales_filter(start_date, end_date, branch_names, user):
    where_clause = "WHERE c.sale_date BETWEEN ? AND ?"
    params = [start_date, end_date]
    if user["role"] == "Admin":
        where_clause += " AND c.branch_id = ?"
        params.append(user["branch_id"])
    if branch_names:
        placeholders = ", ".join(["?"] * len(branch_names))
        where_clause += f" AND b.branch_name IN ({placeholders})"
        params.extend(branch_names)
    else:
        where_clause += " AND 1 = 0"
    return where_clause, params


def fetch_daily_sales(conn, start_date, end_date, branch_names, user):
    where_clause, params = build_sales_filter(start_date, end_date, branch_names, user)
    query = """
        SELECT c.sale_date, b.branch_name, SUM(c.gross_sales) AS total_sales,
               SUM(c.received_amount) AS total_received,
               SUM(c.pending_amount) AS total_pending
        FROM customers c
        JOIN branches b ON c.branch_id = b.branch_id
        {where_clause}
        GROUP BY c.sale_date, b.branch_name
        ORDER BY c.sale_date DESC
    """.format(where_clause=where_clause)
    return pd.read_sql(query, conn, params=params)


def get_high_performing_branches(conn, start_date, end_date, branch_names, user):
    where_clause, params = build_sales_filter(start_date, end_date, branch_names, user)
    query = """
        SELECT b.branch_name, SUM(c.gross_sales) AS total_sales,
               SUM(c.received_amount) AS collected_amount,
               SUM(c.pending_amount) AS pending_amount
        FROM customers c
        JOIN branches b ON c.branch_id = b.branch_id
        {where_clause}
        GROUP BY b.branch_name
        ORDER BY total_sales DESC
    """.format(where_clause=where_clause)
    return pd.read_sql(query, conn, params=params)


def render_analytics(conn, user):
    st.title("Sales analytics")
    st.caption("Compare branch performance and collections over a selected period.")

    date_bounds = get_date_bounds(conn, user)
    if not date_bounds or date_bounds[0] is None:
        st.info("No sales data available for analysis.")
        return

    branch_names = get_branch_names(conn, user)
    with st.sidebar:
        st.subheader("Analytics filters")
        date_range = st.date_input(
            "Sale date range",
            value=(date_bounds[0], date_bounds[1]),
            min_value=date_bounds[0],
            max_value=date_bounds[1],
        )
        selected_branches = st.multiselect("Branches", branch_names, default=branch_names)

    if len(date_range) != 2:
        st.info("Select both a start and end date.")
        return

    start_date, end_date = date_range
    daily_df = fetch_daily_sales(conn, start_date, end_date, selected_branches, user)
    branches_df = get_high_performing_branches(conn, start_date, end_date, selected_branches, user)
    if daily_df.empty:
        st.info("No sales match this date range and branch selection.")
        return

    total_sales = float(branches_df["total_sales"].sum())
    total_received = float(branches_df["collected_amount"].sum())
    total_pending = float(branches_df["pending_amount"].sum())
    metric_cols = st.columns(3)
    metric_cols[0].metric("Sales", f"₹{total_sales:,.2f}")
    metric_cols[1].metric("Received", f"₹{total_received:,.2f}")
    metric_cols[2].metric("Pending", f"₹{total_pending:,.2f}")

    st.subheader("Sales by date")
    st.dataframe(
        daily_df,
        hide_index=True,
        column_config={
            "sale_date": st.column_config.DateColumn("Date"),
            "total_sales": st.column_config.NumberColumn("Sales", format="₹%.2f"),
            "total_received": st.column_config.NumberColumn("Received", format="₹%.2f"),
            "total_pending": st.column_config.NumberColumn("Pending", format="₹%.2f"),
        },
    )

    st.subheader("Daily trend")
    chart_df = daily_df.pivot_table(index="sale_date", columns="branch_name", values="total_sales", aggfunc="sum").fillna(0)
    st.line_chart(chart_df)

    st.subheader("High-performing branches")
    st.dataframe(
        branches_df,
        hide_index=True,
        column_config={
            "total_sales": st.column_config.NumberColumn("Sales", format="₹%.2f"),
            "collected_amount": st.column_config.NumberColumn("Received", format="₹%.2f"),
            "pending_amount": st.column_config.NumberColumn("Pending", format="₹%.2f"),
        },
    )
    st.bar_chart(branches_df, x="branch_name", y="total_sales")
