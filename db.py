import csv
import sqlite3
from pathlib import Path


DATABASE_PATH = Path(__file__).with_name("sales_management.db")
DATASETS_PATH = Path(__file__).with_name("Datasets")
_PAYMENT_TRIGGERS = (
    "trg_split_payments_after_insert",
    "trg_split_payments_after_update",
    "trg_split_payments_after_delete",
)


def get_connection():
    conn = sqlite3.connect(DATABASE_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def init_db(conn):
    cursor = conn.cursor()
    cursor.executescript(
        """
        CREATE TABLE IF NOT EXISTS branches (
            branch_id INTEGER PRIMARY KEY,
            branch_name TEXT NOT NULL,
            branch_admin_name TEXT
        );

        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            branch_id INTEGER,
            role TEXT NOT NULL CHECK (role IN ('Super Admin', 'Admin')),
            email TEXT NOT NULL UNIQUE,
            FOREIGN KEY (branch_id) REFERENCES branches(branch_id)
        );

        CREATE TABLE IF NOT EXISTS customers (
            sale_id INTEGER PRIMARY KEY,
            branch_id INTEGER,
            sale_date TEXT,
            customer_name TEXT NOT NULL,
            mobile_number TEXT,
            product_name TEXT CHECK (
                product_name IS NULL OR product_name IN ('DS', 'DA', 'BA', 'FSD', 'ML', 'AI', 'BI', 'SQL')
            ),
            gross_sales NUMERIC NOT NULL DEFAULT 0,
            received_amount NUMERIC NOT NULL DEFAULT 0,
            pending_amount NUMERIC
                GENERATED ALWAYS AS (gross_sales - received_amount) STORED,
            status TEXT NOT NULL DEFAULT 'Open' CHECK (status IN ('Open', 'Close')),
            FOREIGN KEY (branch_id) REFERENCES branches(branch_id)
        );

        CREATE TABLE IF NOT EXISTS split_payments (
            payment_id INTEGER PRIMARY KEY,
            sale_id INTEGER NOT NULL,
            payment_date TEXT NOT NULL,
            amount_paid NUMERIC NOT NULL,
            payment_mode TEXT NOT NULL DEFAULT 'Cash',
            FOREIGN KEY (sale_id) REFERENCES customers(sale_id)
        );

        CREATE INDEX IF NOT EXISTS idx_split_payments_sale_id
            ON split_payments(sale_id);

        CREATE TABLE IF NOT EXISTS app_metadata (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """
    )
    install_payment_triggers(conn)
    import_datasets_if_needed(conn)
    recalculate_payment_totals(conn)


def install_payment_triggers(conn):
    cursor = conn.cursor()
    for trigger_name in _PAYMENT_TRIGGERS:
        cursor.execute(f"DROP TRIGGER IF EXISTS {trigger_name}")

    cursor.executescript(
        """
        CREATE TRIGGER trg_split_payments_after_insert
        AFTER INSERT ON split_payments
        BEGIN
            UPDATE customers
            SET received_amount = (
                    SELECT COALESCE(SUM(amount_paid), 0)
                    FROM split_payments
                    WHERE sale_id = NEW.sale_id
                ),
                status = CASE
                    WHEN (
                        SELECT COALESCE(SUM(amount_paid), 0)
                        FROM split_payments
                        WHERE sale_id = NEW.sale_id
                    ) >= gross_sales THEN 'Close'
                    ELSE 'Open'
                END
            WHERE sale_id = NEW.sale_id;
        END;

        CREATE TRIGGER trg_split_payments_after_update
        AFTER UPDATE ON split_payments
        BEGIN
            UPDATE customers
            SET received_amount = (
                    SELECT COALESCE(SUM(amount_paid), 0)
                    FROM split_payments
                    WHERE sale_id = OLD.sale_id
                ),
                status = CASE
                    WHEN (
                        SELECT COALESCE(SUM(amount_paid), 0)
                        FROM split_payments
                        WHERE sale_id = OLD.sale_id
                    ) >= gross_sales THEN 'Close'
                    ELSE 'Open'
                END
            WHERE sale_id = OLD.sale_id;

            UPDATE customers
            SET received_amount = (
                    SELECT COALESCE(SUM(amount_paid), 0)
                    FROM split_payments
                    WHERE sale_id = NEW.sale_id
                ),
                status = CASE
                    WHEN (
                        SELECT COALESCE(SUM(amount_paid), 0)
                        FROM split_payments
                        WHERE sale_id = NEW.sale_id
                    ) >= gross_sales THEN 'Close'
                    ELSE 'Open'
                END
            WHERE sale_id = NEW.sale_id
              AND NEW.sale_id <> OLD.sale_id;
        END;

        CREATE TRIGGER trg_split_payments_after_delete
        AFTER DELETE ON split_payments
        BEGIN
            UPDATE customers
            SET received_amount = (
                    SELECT COALESCE(SUM(amount_paid), 0)
                    FROM split_payments
                    WHERE sale_id = OLD.sale_id
                ),
                status = CASE
                    WHEN (
                        SELECT COALESCE(SUM(amount_paid), 0)
                        FROM split_payments
                        WHERE sale_id = OLD.sale_id
                    ) >= gross_sales THEN 'Close'
                    ELSE 'Open'
                END
            WHERE sale_id = OLD.sale_id;
        END;
        """
    )


def import_datasets_if_needed(conn):
    imported = conn.execute(
        "SELECT value FROM app_metadata WHERE key = 'datasets_imported'"
    ).fetchone()
    if imported:
        return

    dataset_files = {
        "branches": DATASETS_PATH / "branches.csv",
        "customers": DATASETS_PATH / "customers.csv",
        "payment_splits": DATASETS_PATH / "payment_splits.csv",
        "users": DATASETS_PATH / "users.csv",
    }
    missing_files = [str(path) for path in dataset_files.values() if not path.is_file()]
    if missing_files:
        raise FileNotFoundError("Required dataset CSV file(s) not found: " + ", ".join(missing_files))

    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        if any(
            conn.execute(f"SELECT EXISTS(SELECT 1 FROM {table})").fetchone()[0]
            for table in ("branches", "customers", "split_payments", "users")
        ):
            raise RuntimeError(
                "The local database has records but is not marked as dataset-imported. "
                "Refusing to import CSV data over existing records."
            )

        with dataset_files["branches"].open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                cursor.execute(
                    """
                    INSERT INTO branches (branch_id, branch_name, branch_admin_name)
                    VALUES (?, ?, ?)
                    """,
                    (
                        int(row["branch_id"]),
                        row["branch_name"].strip(),
                        row["branch_admin_name"].strip() or None,
                    ),
                )

        with dataset_files["customers"].open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                cursor.execute(
                    """
                    INSERT INTO customers
                        (sale_id, branch_id, sale_date, customer_name, mobile_number,
                         product_name, gross_sales, received_amount, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'Open')
                    """,
                    (
                        int(row["sale_id"]),
                        int(row["branch_id"]) if row["branch_id"].strip() else None,
                        row["date"].strip() or None,
                        row["name"].strip(),
                        row["mobile_number"].strip() or None,
                        row["product_name"].strip() or None,
                        float(row["gross_sales"]),
                    ),
                )

        with dataset_files["payment_splits"].open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                cursor.execute(
                    """
                    INSERT INTO split_payments
                        (payment_id, sale_id, payment_date, amount_paid, payment_mode)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        int(row["payment_id"]),
                        int(row["sale_id"]),
                        row["payment_date"].strip(),
                        float(row["amount_paid"]),
                        row["payment_method"].strip() or "Cash",
                    ),
                )

        with dataset_files["users"].open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                cursor.execute(
                    """
                    INSERT INTO users (user_id, username, password, branch_id, role, email)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(row["user_id"]),
                        row["username"].strip(),
                        row["password"],
                        int(row["branch_id"]) if row["branch_id"].strip() else None,
                        row["role"].strip(),
                        row["email"].strip(),
                    ),
                )

        cursor.execute(
            "INSERT INTO app_metadata (key, value) VALUES ('datasets_imported', '1')"
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def recalculate_payment_totals(conn):
    conn.execute(
        """
        UPDATE customers
        SET received_amount = COALESCE(
                (SELECT SUM(amount_paid)
                 FROM split_payments
                 WHERE split_payments.sale_id = customers.sale_id),
                0
            ),
            status = CASE
                WHEN COALESCE(
                    (SELECT SUM(amount_paid)
                     FROM split_payments
                     WHERE split_payments.sale_id = customers.sale_id),
                    0
                ) >= gross_sales THEN 'Close'
                ELSE 'Open'
            END
        """
    )
    conn.commit()
