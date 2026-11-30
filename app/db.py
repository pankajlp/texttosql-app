"""SQLite database: creation, seeding, schema introspection, and safe read-only queries."""
import os
import re
import sqlite3
from pathlib import Path

DB_PATH = os.getenv("DB_PATH", "/data/texttosql.db")


def get_connection() -> sqlite3.Connection:
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create tables and seed sample data if the database is empty."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='customers'"
    )
    if cur.fetchone() is not None:
        conn.close()
        return

    cur.executescript(
        """
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            country TEXT NOT NULL,
            signup_date TEXT NOT NULL
        );

        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL
        );

        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            order_date TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(id),
            FOREIGN KEY (product_id) REFERENCES products(id)
        );

        INSERT INTO customers (id, name, country, signup_date) VALUES
            (1, 'Alice Johnson', 'USA', '2024-01-15'),
            (2, 'Bjorn Pedersen', 'Norway', '2024-02-20'),
            (3, 'Chen Wei', 'China', '2024-03-05'),
            (4, 'Diana Prince', 'USA', '2024-03-18'),
            (5, 'Erik Svensson', 'Sweden', '2024-05-02');

        INSERT INTO products (id, name, category, price) VALUES
            (1, 'Wireless Mouse', 'Electronics', 25.00),
            (2, 'Mechanical Keyboard', 'Electronics', 89.00),
            (3, 'Coffee Mug', 'Home', 12.50),
            (4, 'Desk Lamp', 'Home', 34.00),
            (5, 'USB-C Cable', 'Electronics', 9.00);

        INSERT INTO orders (id, customer_id, product_id, quantity, order_date) VALUES
            (1, 1, 1, 2, '2024-06-01'),
            (2, 1, 3, 1, '2024-06-03'),
            (3, 2, 2, 1, '2024-06-10'),
            (4, 3, 5, 5, '2024-06-12'),
            (5, 4, 4, 2, '2024-06-15'),
            (6, 4, 1, 1, '2024-06-20'),
            (7, 5, 2, 1, '2024-07-01'),
            (8, 2, 3, 3, '2024-07-05');
        """
    )
    conn.commit()
    conn.close()


def get_schema() -> str:
    """Return the CREATE statements for all tables — used to prompt the LLM."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL "
        "ORDER BY name"
    )
    rows = cur.fetchall()
    conn.close()
    return "\n\n".join(r["sql"] for r in rows)


def is_safe_select(sql: str) -> bool:
    """Allow a single read-only SELECT only. Blocks writes and multi-statements."""
    cleaned = sql.strip().rstrip(";").strip()
    if ";" in cleaned:  # no stacked statements
        return False
    if not re.match(r"(?is)^\s*(select|with)\b", cleaned):
        return False
    forbidden = r"(?i)\b(insert|update|delete|drop|alter|create|replace|attach|pragma|vacuum)\b"
    return re.search(forbidden, cleaned) is None


def run_query(sql: str, limit: int = 200):
    """Execute a validated SELECT and return (columns, rows)."""
    if not is_safe_select(sql):
        raise ValueError("Only a single read-only SELECT statement is allowed.")
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(sql)
        rows = cur.fetchmany(limit)
        columns = [d[0] for d in cur.description] if cur.description else []
        return columns, [list(r) for r in rows]
    finally:
        conn.close()
