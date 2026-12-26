import pandas as pd
import streamlit as st


def fetch_customers(conn, user):
    branch_filter = ""
    params = []
    if user["role"] == "Admin":
        branch_filter = "WHERE c.branch_id = ?"
        params.append(user["branch_id"])
    return pd.read_sql(
        """
        SELECT c.sale_id, b.branch_name, c.sale_date, c.customer_name,
               c.mobile_number, c.product_name, c.gross_sales,
               c.received_amount, c.pending_amount, c.status
        FROM customers c
        LEFT JOIN branches b ON c.branch_id = b.branch_id
        {branch_filter}
        ORDER BY c.customer_name, c.sale_date DESC
        """.format(branch_filter=branch_filter),
        conn,
        params=params,
    )


def render_customer_manager(conn, user):
    st.title("Customers")
    st.caption("Customer profiles and their sale details are stored together. Add a customer and sale from Sales.")
    customers_df = fetch_customers(conn, user)
    if customers_df.empty:
        st.info("No customer records yet. Use Sales > Add new sale to create one.")
        return

    st.dataframe(
        customers_df,
        hide_index=True,
        column_config={
            "sale_id": st.column_config.NumberColumn("Sale #", format="%d"),
            "sale_date": st.column_config.DateColumn("Date"),
            "gross_sales": st.column_config.NumberColumn("Gross sales", format="₹%.2f"),
            "received_amount": st.column_config.NumberColumn("Received", format="₹%.2f"),
            "pending_amount": st.column_config.NumberColumn("Pending", format="₹%.2f"),
        },
    )
