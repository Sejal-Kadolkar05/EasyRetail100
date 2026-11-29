import sqlite3
import json
import secrets
import hashlib
import datetime
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).parent
DB_PATH = ROOT / "easyretail.db"


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
    finally:
        conn.close()


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 200000).hex()
    return f"{salt}:{digest}"


def now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def today_iso() -> str:
    return datetime.date.today().isoformat()


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_column_if_missing(conn: sqlite3.Connection, table: str, column: str, definition: str):
    if column not in _table_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    with get_db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS shops(
                id INTEGER PRIMARY KEY,
                name TEXT,
                type TEXT
            );
            CREATE TABLE IF NOT EXISTS users(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                email TEXT UNIQUE,
                password TEXT,
                role TEXT
            );
            CREATE TABLE IF NOT EXISTS sessions(
                token TEXT PRIMARY KEY,
                user INTEGER REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS products(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                name TEXT,
                sku TEXT,
                price INTEGER,
                cost INTEGER,
                qty REAL,
                minimum REAL,
                unit TEXT,
                attrs TEXT,
                active INTEGER DEFAULT 1,
                UNIQUE(shop, sku)
            );
            CREATE TABLE IF NOT EXISTS sales(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                user INTEGER,
                total INTEGER,
                cost INTEGER,
                discount INTEGER,
                created TEXT,
                payment TEXT,
                customer INTEGER,
                items TEXT
            );
            CREATE TABLE IF NOT EXISTS movements(
                id INTEGER PRIMARY KEY,
                shop INTEGER,
                product INTEGER,
                user INTEGER,
                delta REAL,
                reason TEXT,
                created TEXT
            );
            CREATE TABLE IF NOT EXISTS customers(
                id INTEGER PRIMARY KEY,
                shop INTEGER,
                name TEXT,
                phone TEXT,
                balance INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS suppliers(
                id INTEGER PRIMARY KEY,
                shop INTEGER,
                name TEXT,
                phone TEXT
            );
            CREATE TABLE IF NOT EXISTS expenses(
                id INTEGER PRIMARY KEY,
                shop INTEGER,
                name TEXT,
                amount INTEGER,
                created TEXT
            );
            CREATE TABLE IF NOT EXISTS credits(
                id INTEGER PRIMARY KEY,
                shop INTEGER,
                customer INTEGER,
                amount INTEGER,
                created TEXT
            );
            """
        )

        # Safe backward-compatible column additions
        _add_column_if_missing(conn, "shops", "owner_name", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "shops", "phone", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "shops", "address", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "shops", "gstin", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "shops", "upi_id", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "shops", "tax_rate", "REAL DEFAULT 0")
        _add_column_if_missing(conn, "shops", "custom_fields", "TEXT DEFAULT '[]'")
        _add_column_if_missing(conn, "shops", "scrap_threshold", "REAL DEFAULT 0.3")
        _add_column_if_missing(conn, "shops", "created_at", "TEXT DEFAULT ''")

        _add_column_if_missing(conn, "users", "name", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "users", "active", "INTEGER DEFAULT 1")
        _add_column_if_missing(conn, "users", "created_at", "TEXT DEFAULT ''")

        _add_column_if_missing(conn, "sessions", "created_at", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "sessions", "expires_at", "TEXT DEFAULT ''")

        _add_column_if_missing(conn, "products", "category", "TEXT DEFAULT 'General'")
        _add_column_if_missing(conn, "products", "brand", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "products", "gst_rate", "REAL DEFAULT 0")
        _add_column_if_missing(conn, "products", "lead_time_days", "INTEGER DEFAULT 3")
        _add_column_if_missing(conn, "products", "prescription_req", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "products", "warranty_months", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "products", "pack_size", "INTEGER DEFAULT 1")
        _add_column_if_missing(conn, "products", "standard_length", "REAL DEFAULT 6.0")
        _add_column_if_missing(conn, "products", "created_at", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "products", "updated_at", "TEXT DEFAULT ''")

        _add_column_if_missing(conn, "sales", "subtotal", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "sales", "tax_total", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "sales", "cash_received", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "sales", "upi_ref", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "sales", "status", "TEXT DEFAULT 'Completed'")
        _add_column_if_missing(conn, "sales", "notes", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "sales", "client_tx_id", "TEXT DEFAULT ''")

        _add_column_if_missing(conn, "movements", "action", "TEXT DEFAULT 'Stock Update'")
        _add_column_if_missing(conn, "movements", "prev_value", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "movements", "new_value", "TEXT DEFAULT ''")

        _add_column_if_missing(conn, "customers", "email", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "customers", "address", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "customers", "credit_limit", "INTEGER DEFAULT 5000000")
        _add_column_if_missing(conn, "customers", "due_date", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "customers", "created_at", "TEXT DEFAULT ''")

        _add_column_if_missing(conn, "suppliers", "email", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "suppliers", "address", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "suppliers", "gstin", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "suppliers", "lead_time_days", "INTEGER DEFAULT 3")
        _add_column_if_missing(conn, "suppliers", "notes", "TEXT DEFAULT ''")

        _add_column_if_missing(conn, "expenses", "category", "TEXT DEFAULT 'Operations'")
        _add_column_if_missing(conn, "credits", "note", "TEXT DEFAULT ''")
        _add_column_if_missing(conn, "credits", "sale_id", "INTEGER")
        _add_column_if_missing(conn, "credits", "due_date", "TEXT DEFAULT ''")

        # Normalized relational tables
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sale_items(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                sale_id INTEGER REFERENCES sales(id),
                product_id INTEGER REFERENCES products(id),
                product_name TEXT,
                sku TEXT,
                qty REAL,
                unit TEXT,
                price INTEGER,
                cost INTEGER,
                discount INTEGER DEFAULT 0,
                gst_rate REAL DEFAULT 0,
                tax INTEGER DEFAULT 0,
                subtotal INTEGER DEFAULT 0,
                total INTEGER DEFAULT 0,
                serial_no TEXT DEFAULT '',
                batch_summary TEXT DEFAULT '',
                pipe_summary TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS payments(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                sale_id INTEGER REFERENCES sales(id),
                customer_id INTEGER,
                method TEXT,
                amount INTEGER,
                reference TEXT DEFAULT '',
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS batches(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                product INTEGER REFERENCES products(id),
                batch_no TEXT,
                expiry TEXT,
                qty REAL,
                cost INTEGER,
                supplier_id INTEGER,
                received_at TEXT
            );
            CREATE TABLE IF NOT EXISTS pipe_segments(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                product INTEGER REFERENCES products(id),
                original_length REAL,
                remaining_length REAL,
                cost_per_unit INTEGER DEFAULT 0,
                status TEXT DEFAULT 'available',
                source_segment_id INTEGER,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS wastage_logs(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                product_id INTEGER REFERENCES products(id),
                piece_id INTEGER,
                sale_id INTEGER,
                user_id INTEGER,
                original_length REAL,
                cut_length REAL,
                wasted_length REAL,
                cost_value INTEGER DEFAULT 0,
                reason TEXT DEFAULT '',
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS purchases(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                supplier_id INTEGER,
                user_id INTEGER,
                total INTEGER,
                status TEXT DEFAULT 'Received',
                notes TEXT DEFAULT '',
                items TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS supplier_quotes(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                product INTEGER REFERENCES products(id),
                supplier_id INTEGER REFERENCES suppliers(id),
                unit_price INTEGER,
                lead_time_days INTEGER DEFAULT 3,
                min_order_qty REAL DEFAULT 1,
                notes TEXT DEFAULT '',
                updated_at TEXT,
                UNIQUE(shop, product, supplier_id)
            );
            CREATE TABLE IF NOT EXISTS returns(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                sale_id INTEGER REFERENCES sales(id),
                user_id INTEGER,
                total_refund INTEGER,
                refund_method TEXT,
                restocked INTEGER DEFAULT 1,
                condition TEXT DEFAULT 'Resellable',
                reason TEXT DEFAULT '',
                items TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS warranties(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                sale_id INTEGER,
                product_id INTEGER,
                customer_id INTEGER,
                customer_name TEXT DEFAULT '',
                customer_phone TEXT DEFAULT '',
                serial_no TEXT DEFAULT '',
                purchase_date TEXT,
                warranty_months INTEGER DEFAULT 12,
                expiry_date TEXT,
                status TEXT DEFAULT 'Active'
            );
            CREATE TABLE IF NOT EXISTS alert_acks(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                alert_key TEXT,
                user_id INTEGER,
                acked_at TEXT,
                UNIQUE(shop, alert_key)
            );
            CREATE TABLE IF NOT EXISTS chat_history(
                id INTEGER PRIMARY KEY,
                shop INTEGER REFERENCES shops(id),
                user INTEGER REFERENCES users(id),
                role TEXT,
                language TEXT DEFAULT 'en',
                message TEXT,
                payload TEXT DEFAULT '{}',
                created_at TEXT
            );
            """
        )

        _add_column_if_missing(conn, "pipe_segments", "cost_per_unit", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "returns", "condition", "TEXT DEFAULT 'Resellable'")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sale_items_shop_prod ON sale_items(shop, product_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_payments_sale ON payments(sale_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_wastage_shop_date ON wastage_logs(shop, created_at)")

        _backfill_existing_records(conn)
        conn.commit()


def _backfill_existing_records(conn: sqlite3.Connection):
    now = now_iso()
    shops = {r["id"]: r["type"] for r in conn.execute("SELECT id, type FROM shops").fetchall()}
    products = conn.execute("SELECT * FROM products WHERE active=1").fetchall()
    for p in products:
        if not p["created_at"]:
            conn.execute("UPDATE products SET created_at=?, updated_at=? WHERE id=?", (now, now, p["id"]))
        attrs = {}
        try:
            attrs = json.loads(p["attrs"] or "{}")
        except Exception:
            attrs = {}
        stype = shops.get(p["shop"], "Other")
        if stype in ("Medical", "Grocery", "Cosmetics") and p["qty"] > 0 and (attrs.get("batch") or attrs.get("expiry")):
            cnt = conn.execute("SELECT COUNT(*) FROM batches WHERE product=?", (p["id"],)).fetchone()[0]
            if cnt == 0:
                conn.execute(
                    "INSERT INTO batches(shop,product,batch_no,expiry,qty,cost,received_at) VALUES(?,?,?,?,?,?,?)",
                    (p["shop"], p["id"], attrs.get("batch", f"B-{p['id']}"), attrs.get("expiry", ""), p["qty"], p["cost"], now),
                )
        if stype in ("Plumbing", "Hardware", "Electrical", "Fabric") and p["unit"] in ("metre", "foot") and p["qty"] > 0:
            cnt = conn.execute("SELECT COUNT(*) FROM pipe_segments WHERE product=?", (p["id"],)).fetchone()[0]
            if cnt == 0:
                raw_len = str(attrs.get("length", attrs.get("roll_length", "6"))).lower()
                for token in ("meter", "metre", "meters", "metres", "m", "ft", "foot"):
                    raw_len = raw_len.replace(token, "")
                raw_len = raw_len.strip()
                try:
                    std_len = float(raw_len)
                    if std_len <= 0:
                        std_len = 6.0
                except Exception:
                    std_len = 6.0
                conn.execute("UPDATE products SET standard_length=? WHERE id=?", (std_len, p["id"]))
                rem = float(p["qty"])
                while rem > 1e-6:
                    seg = min(std_len, round(rem, 4))
                    status = "available" if abs(seg - std_len) < 1e-6 else "remnant"
                    conn.execute(
                        "INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)",
                        (p["shop"], p["id"], std_len, seg, p["cost"], status, now),
                    )
                    rem = round(rem - seg, 4)

    # Backfill normalized sale_items & payments for pre-existing sales rows
    sales = conn.execute("SELECT * FROM sales").fetchall()
    for s in sales:
        si_cnt = conn.execute("SELECT COUNT(*) FROM sale_items WHERE sale_id=?", (s["id"],)).fetchone()[0]
        if si_cnt == 0:
            try:
                items = json.loads(s["items"] or "[]")
            except Exception:
                items = []
            for it in items:
                pid = it.get("id")
                if not pid:
                    row_p = conn.execute("SELECT id, sku, cost FROM products WHERE shop=? AND name=?", (s["shop"], it.get("name", ""))).fetchone()
                    pid = row_p["id"] if row_p else None
                if pid:
                    conn.execute(
                        """INSERT INTO sale_items(shop,sale_id,product_id,product_name,sku,qty,unit,price,cost,discount,gst_rate,tax,subtotal,total,serial_no)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            s["shop"], s["id"], pid, it.get("name", ""), it.get("sku", ""),
                            float(it.get("qty") or 0), it.get("unit", "piece"), int(it.get("price") or 0),
                            int(it.get("cost") or 0), int(it.get("discount") or 0), float(it.get("gst_rate") or 0),
                            int(it.get("tax") or 0), int(it.get("subtotal") or it.get("total") or 0), int(it.get("total") or 0),
                            it.get("serial_no", ""),
                        ),
                    )
        p_cnt = conn.execute("SELECT COUNT(*) FROM payments WHERE sale_id=?", (s["id"],)).fetchone()[0]
        if p_cnt == 0 and int(s["total"] or 0) > 0:
            conn.execute(
                "INSERT INTO payments(shop,sale_id,customer_id,method,amount,reference,created_at) VALUES(?,?,?,?,?,?,?)",
                (s["shop"], s["id"], s["customer"], s["payment"] or "Cash", int(s["total"]), s["upi_ref"] or "", s["created"] or now),
            )
