# Sales Management Dashboard

A Streamlit application for branch-wise course sales, customer records, installments, and analytics. It uses a local SQLite database and does not require a database server.

## Features

- Record course sales, customer details, gross sales, and initial payments
- Track received amounts through payment-ledger triggers and calculate pending amounts as a generated column
- Secure sign-in with Super Admin and branch-assigned Admin roles
- Restrict Admin sales, payments, and analytics to the assigned branch
- Review customer/sale records, payment history, outstanding balances, and business analytics
- Edit or delete payments and user accounts, with branch and Super Admin safeguards
- Load the included CSV datasets into SQLite on first database initialization

## Technology

- Python and Streamlit
- SQLite via Python's standard-library `sqlite3` module
- pandas for query results and analytics display
- plotly is listed as a dependency but is not directly used by current project code

## Setup

1. Create the virtual environment.
   ```bash
   python -m venv .venv
   ```

2. Install requirements:
   ```bash
   ./.venv/Scripts/python.exe -m pip install -r requirements.txt
   ```

3. Start the app from the project folder:
   ```bash
   ./.venv/Scripts/streamlit.exe run app.py
   ```

On startup, the app creates `sales_management.db` next to `app.py` and imports the CSV files from `Datasets/` once. No MySQL service or `.env` database settings are needed. To reload edited CSV files, close the app and remove the local database file, then start the app again. This recreates the database from the current CSVs.

## Application menu

- **Sales:** create sales and review branch totals.
- **Customers:** review customer/sale rows.
- **Payments:** record installments and review balances and payment history.
- **Analytics:** review date- and branch-based reports.
- **Users:** create accounts and assign branches (Super Admin only).

## Database design

The local database has four application tables:

- `branches`: branch name and assigned Admin name.
- `customers`: one row per sale, including customer/course details and sale balances.
- `users`: Super Admin and branch Admin login accounts.
- `split_payments`: payment date, amount, and payment mode for each installment.

Three SQLite triggers recalculate `customers.received_amount` from the sum of the linked payment rows after a payment is inserted, updated, or deleted. `install_payment_triggers()` installs these trigger definitions during database initialization; it does not itself record payments. SQL `INSERT`, `UPDATE`, and `DELETE` statements on `split_payments` fire their respective triggers automatically. Editing and deleting payments from the Payments page exercise the update and delete triggers. `pending_amount` is a stored generated column equal to `gross_sales - received_amount`. The triggers set status to `Close` when the sale is fully paid and `Open` otherwise.

The Payments page lets an authorized user edit a payment's sale, date, amount, and mode, or delete it after confirmation. The resulting database trigger recalculates the affected sale balances. Super Admins can select a branch Admin account by branch and edit its username, email, assigned branch, or password from the Users page. User-management passwords must contain at least five characters; first-run Super Admin setup still requires at least twelve. 

## Dataset notes

- `customers.csv` has `date` and `name` headers; these are mapped to `sale_date` and `customer_name`.
- The CSV's `received_amount` value is ignored. The imported payment ledger is the source of truth for received amounts.
- `payment_splits.csv` calls the payment mode column `payment_method`; the importer maps it to `payment_mode`.

## Security and operations

- Back up `sales_management.db` before replacing it or changing datasets.
- The database file contains customer and user information. Keep it private and do not commit it; it is excluded by `.gitignore`.
