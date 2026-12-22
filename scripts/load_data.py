"""Load the Olist CSVs from data/raw/ into the `raw` schema (runs as the admin user).
  uv run python -m scripts.load_data               → drops `raw` and loads everything again
  uv run python -m scripts.load_data --if-missing  → does nothing if the data is already there
"""
import argparse
import csv
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from faker import Faker

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
DB_DIR = ROOT / "db"

# table -> (csv file, columns in the SAME order as the CSV header)
TABLES = {
    "sellers": ("olist_sellers_dataset.csv",
                ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"]),
    "product_category_translation": ("product_category_name_translation.csv",
                ["product_category_name", "product_category_name_english"]),
    "products": ("olist_products_dataset.csv",
                ["product_id", "product_category_name", "product_name_length",
                 "product_description_length", "product_photos_qty", "product_weight_g",
                 "product_length_cm", "product_height_cm", "product_width_cm"]),
    "orders": ("olist_orders_dataset.csv",
                ["order_id", "customer_id", "order_status", "order_purchase_timestamp",
                 "order_approved_at", "order_delivered_carrier_date",
                 "order_delivered_customer_date", "order_estimated_delivery_date"]),
    "order_items": ("olist_order_items_dataset.csv",
                ["order_id", "order_item_id", "product_id", "seller_id",
                 "shipping_limit_date", "price", "freight_value"]),
    "order_payments": ("olist_order_payments_dataset.csv",
                ["order_id", "payment_sequential", "payment_type",
                 "payment_installments", "payment_value"]),
    "order_reviews": ("olist_order_reviews_dataset.csv",
                ["review_id", "order_id", "review_score", "review_comment_title",
                 "review_comment_message", "review_creation_date", "review_answer_timestamp"]),
    "geolocation": ("olist_geolocation_dataset.csv",
                ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng",
                 "geolocation_city", "geolocation_state"]),
}

CUSTOMER_COLS = ["customer_id", "customer_unique_id", "customer_zip_code_prefix",
                 "customer_city", "customer_state", "customer_email", "customer_phone"]


def connect() -> psycopg.Connection:
    load_dotenv(ROOT / ".env")
    return psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ["POSTGRES_PORT"],
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_ADMIN_USER"],
        password=os.environ["POSTGRES_ADMIN_PASSWORD"],
    )


def run_sql_file(cur: psycopg.Cursor, name: str) -> None:
    cur.execute((DB_DIR / name).read_text(encoding="utf-8"))


def copy_csv(cur: psycopg.Cursor, table: str, filename: str, columns: list[str]) -> None:
    sql = f"COPY raw.{table} ({', '.join(columns)}) FROM STDIN WITH (FORMAT csv, HEADER true)"
    with cur.copy(sql) as copy, open(RAW_DIR / filename, "rb") as f:
        while chunk := f.read(1 << 20):  # stream 1 MB at a time
            copy.write(chunk)


def copy_customers(cur: psycopg.Cursor) -> None:
    """Customers get fake email + phone so we have PII to hide in Step 3."""
    Faker.seed(42)  # same fake data on every run
    fake = Faker("pt_BR")
    sql = f"COPY raw.customers ({', '.join(CUSTOMER_COLS)}) FROM STDIN"
    with cur.copy(sql) as copy, open(RAW_DIR / "olist_customers_dataset.csv",
                                     newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        next(reader)  # skip header
        for i, row in enumerate(reader):
            email = f"{fake.user_name()}.{i}@example.com"  # example.com = clearly fake
            copy.write_row([*row, email, fake.phone_number()])


def already_loaded(cur: psycopg.Cursor) -> bool:
    """The load is one transaction, so if the table exists, all the data is there."""
    cur.execute("SELECT to_regclass('raw.customers') IS NOT NULL")
    return cur.fetchone()[0]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--if-missing", action="store_true", help="keep existing data")
    args = parser.parse_args()

    with connect() as conn, conn.cursor() as cur:  # one transaction: all or nothing
        if args.if_missing and already_loaded(cur):
            print("raw data is already loaded: skipped")
            return
        run_sql_file(cur, "01_raw_schema.sql")
        copy_customers(cur)
        for table, (filename, columns) in TABLES.items():
            print(f"loading {table} ...")
            copy_csv(cur, table, filename, columns)
        run_sql_file(cur, "02_raw_constraints.sql")

        print("\nrow counts:")
        for table in ["customers", *TABLES]:
            cur.execute(f"SELECT count(*) FROM raw.{table}")
            print(f"  {table:30} {cur.fetchone()[0]:>10,}")


if __name__ == "__main__":
    main()