import csv
import datetime
import hmac
import io
import json
import secrets
import sqlite3
from decimal import Decimal, ROUND_HALF_UP
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from chatbot import process_chat_query
from database import get_db, hash_password, init_db, now_iso, today_iso
from smart_engine import (
    BUSINESS_CONFIG,
    analyze_expiry_and_batches,
    analyze_reorder_and_dead_stock,
    analyze_supplier_comparison,
    analyze_wastage,
    build_alerts_feed,
    compute_business_health_score,
    get_shop_fields,
    plan_pipe_cut,
)

ROOT = Path(__file__).parent
DISCRETE_UNITS = {"piece", "box", "packet", "strip", "bottle", "set", "roll", "coil"}
ALL_UNITS = DISCRETE_UNITS | {"kg", "g", "litre", "ml", "metre", "foot"}
SESSION_TTL_HOURS = 24


class ValidationError(ValueError):
    pass


def require(cond: bool, msg: str):
    if not cond:
        raise ValidationError(msg)


def money(val) -> int:
    try:
        x = Decimal(str(val if val not in (None, "") else 0))
    except Exception as exc:
        raise ValidationError("Invalid monetary amount") from exc
    require(x.is_finite() and Decimal(0) <= x <= Decimal(100000000), "Invalid monetary amount")
    return int((x * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def qty_val(val) -> float:
    try:
        x = Decimal(str(val))
    except Exception as exc:
        raise ValidationError("Invalid quantity") from exc
    require(x.is_finite() and Decimal(0) <= x <= Decimal(100000000), "Invalid quantity")
    return float(x.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def add_months(date_obj: datetime.date, months: int) -> str:
    m = date_obj.month - 1 + months
    y = date_obj.year + m // 12
    m = m % 12 + 1
    days_in_m = [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return datetime.date(y, m, min(date_obj.day, days_in_m)).isoformat()


def log_movement(conn: sqlite3.Connection, shop_id: int, prod_id: int, user_id: int, delta: float, action: str, prev_val, new_val, reason: str, ts: str):
    conn.execute(
        "INSERT INTO movements(shop,product,user,delta,reason,created,action,prev_value,new_value) VALUES(?,?,?,?,?,?,?,?,?)",
        (shop_id, prod_id, user_id, delta, reason, ts, action, str(prev_val), str(new_val)),
    )


def build_analytics(sales: list[dict], expenses: list[dict], is_admin: bool) -> dict:
    today = datetime.date.today()
    days_30 = [(today - datetime.timedelta(days=i)).isoformat() for i in range(29, -1, -1)]
    day_map = {d: {"date": d, "revenue": 0, "profit": 0, "bills": 0} for d in days_30}
    pay_map = {"Cash": 0, "UPI": 0, "Card": 0, "Credit": 0, "Split": 0}
    prod_map: dict[str, dict] = {}

    for s in sales:
        if s.get("status") == "Cancelled":
            continue
        d = (s.get("created") or "")[:10]
        total = int(s.get("total") or 0)
        cost = int(s.get("cost") or 0)
        if d in day_map:
            day_map[d]["revenue"] += total
            day_map[d]["profit"] += (total - cost) if is_admin else 0
            day_map[d]["bills"] += 1
        pm = s.get("payment") or "Cash"
        pay_map[pm] = pay_map.get(pm, 0) + total
        try:
            for it in json.loads(s.get("items") or "[]"):
                name = it.get("name") or "Item"
                rec = prod_map.setdefault(name, {"name": name, "qty": 0.0, "revenue": 0})
                rec["qty"] += float(it.get("qty") or 0)
                rec["revenue"] += int(it.get("total") or 0)
        except Exception:
            pass

    if is_admin:
        for e in expenses:
            d = (e.get("created") or "")[:10]
            if d in day_map:
                day_map[d]["profit"] -= int(e.get("amount") or 0)

    series_30 = [day_map[d] for d in days_30]
    return {
        "daily_series": series_30[-14:],
        "weekly_series": series_30[-7:],
        "monthly_series": series_30,
        "payment_split": pay_map,
        "top_products": sorted(prod_map.values(), key=lambda x: x["revenue"], reverse=True)[:6],
    }


def seed_shop_demo_data(conn: sqlite3.Connection, shop_id: int, shop_type: str, user_id: int):
    now = now_iso()
    today = datetime.date.today()

    def ins_sup(name, phone, lead=3):
        conn.execute("INSERT INTO suppliers(shop,name,phone,lead_time_days) VALUES(?,?,?,?)", (shop_id, name, phone, lead))
        return conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    def ins_cust(name, phone, balance=0, due_date=""):
        conn.execute("INSERT INTO customers(shop,name,phone,balance,due_date,created_at) VALUES(?,?,?,?,?,?)", (shop_id, name, phone, balance, due_date, now))
        return conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    def ins_prod(name, sku, price_rs, cost_rs, qty, minimum, unit, category, brand, attrs, gst=5, lead=3, rx=0, warranty=0, pack_size=1, std_len=6.0):
        existing = conn.execute("SELECT id FROM products WHERE shop=? AND sku=?", (shop_id, sku)).fetchone()
        if existing:
            return existing["id"]
        conn.execute(
            """INSERT INTO products(shop,name,sku,price,cost,qty,minimum,unit,attrs,active,category,brand,gst_rate,lead_time_days,prescription_req,warranty_months,pack_size,standard_length,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?,?,?,?)""",
            (shop_id, name, sku, int(price_rs * 100), int(cost_rs * 100), qty, minimum, unit, json.dumps(attrs), category, brand, gst, lead, rx, warranty, pack_size, std_len, (today - datetime.timedelta(days=35)).isoformat(), now),
        )
        pid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        log_movement(conn, shop_id, pid, user_id, qty, "Demo Setup", 0, qty, "Demo initial stock", now)
        return pid

    c1 = ins_cust("Ramesh Kumar", "9876543210", 45000, (today - datetime.timedelta(days=4)).isoformat())
    c2 = ins_cust("Anita Sharma", "9845012345", 22000, (today + datetime.timedelta(days=5)).isoformat())
    conn.execute("INSERT INTO credits(shop,customer,amount,created,note,due_date) VALUES(?,?,?,?,?,?)", (shop_id, c1, 45000, now, "Opening credit balance (overdue)", (today - datetime.timedelta(days=4)).isoformat()))
    conn.execute("INSERT INTO credits(shop,customer,amount,created,note,due_date) VALUES(?,?,?,?,?,?)", (shop_id, c2, 22000, now, "Pending invoice", (today + datetime.timedelta(days=5)).isoformat()))

    s1 = ins_sup("Apex Wholesale Distributors", "9811122233", 2)
    s2 = ins_sup("Metro Direct Traders", "9822233344", 3)
    s3 = ins_sup("Prime Supply Co.", "9833344455", 4)

    p_ids = []
    if shop_type == "Medical":
        p1 = ins_prod("Dolo 650 Strip", "MED-DOLO", 33, 24, 95, 15, "strip", "Analgesics", "Micro Labs", {"batch": "DL101", "expiry": (today + datetime.timedelta(days=240)).isoformat(), "manufacturer": "Micro Labs", "schedule": "OTC"}, gst=12, lead=2)
        p2 = ins_prod("Azithral 500mg", "MED-AZI5", 132, 96, 12, 15, "strip", "Antibiotics", "Alembic", {"batch": "AZ09", "expiry": (today + datetime.timedelta(days=5)).isoformat(), "manufacturer": "Alembic", "schedule": "Rx"}, gst=12, lead=3, rx=1)
        p3 = ins_prod("ORS Rehydrate Sachet", "MED-ORS1", 22, 14, 8, 20, "packet", "OTC & First Aid", "FDC", {"batch": "OR22", "expiry": (today + datetime.timedelta(days=120)).isoformat(), "manufacturer": "FDC", "schedule": "OTC"}, gst=5, lead=2)
        p4 = ins_prod("Herbal Cough Drops", "MED-COUG", 85, 55, 45, 10, "bottle", "Syrups", "Himalaya", {"batch": "HC02", "expiry": (today - datetime.timedelta(days=3)).isoformat(), "manufacturer": "Himalaya", "schedule": "OTC"}, gst=12, lead=3)
        for pid, bno, exp, q, c in [
            (p1, "DL101", (today + datetime.timedelta(days=240)).isoformat(), 75, 2400),
            (p1, "DL099", (today + datetime.timedelta(days=22)).isoformat(), 20, 2400),
            (p2, "AZ09", (today + datetime.timedelta(days=5)).isoformat(), 12, 9600),
            (p3, "OR22", (today + datetime.timedelta(days=120)).isoformat(), 8, 1400),
            (p4, "HC02", (today - datetime.timedelta(days=3)).isoformat(), 45, 5500),
        ]:
            conn.execute("INSERT INTO batches(shop,product,batch_no,expiry,qty,cost,supplier_id,received_at) VALUES(?,?,?,?,?,?,?,?)", (shop_id, pid, bno, exp, q, c, s1, now))
        p_ids = [p1, p2, p3, p4]
    elif shop_type == "Plumbing":
        p1 = ins_prod("Astral UPVC Pipe 1-inch", "PLM-UPVC1", 120, 85, 16.0, 6.0, "metre", "PVC & UPVC Pipes", "Astral", {"diameter": "1 inch", "material": "UPVC", "length": "6m", "pipe_type": "Schedule 40"}, gst=18, lead=3, std_len=6.0)
        p2 = ins_prod("Ashirvad CPVC Pipe 3/4-inch", "PLM-CPVC", 165, 118, 12.0, 6.0, "metre", "CPVC Pipes", "Ashirvad", {"diameter": "0.75 inch", "material": "CPVC", "length": "6m", "pipe_type": "Hot & Cold"}, gst=18, lead=3, std_len=6.0)
        p3 = ins_prod("Brass Ball Valve 1-inch", "PLM-VALV", 340, 230, 5, 10, "piece", "Valves & Taps", "Zoloto", {"diameter": "1 inch", "material": "Brass", "length": "N/A", "pipe_type": "Valve"}, gst=18, lead=4)
        for seg_len, st in [(6.0, "available"), (6.0, "available"), (4.0, "remnant")]:
            conn.execute("INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)", (shop_id, p1, 6.0, seg_len, 8500, st, now))
        for seg_len, st in [(6.0, "available"), (6.0, "available")]:
            conn.execute("INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)", (shop_id, p2, 6.0, seg_len, 11800, st, now))
        conn.execute("INSERT INTO wastage_logs(shop,product_id,piece_id,user_id,original_length,cut_length,wasted_length,cost_value,reason,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)", (shop_id, p1, None, user_id, 2.0, 1.8, 0.2, 1700, "End trim scrap", now))
        p_ids = [p1, p2, p3]
    elif shop_type == "Electrical":
        p1 = ins_prod("Finolex 2.5sqmm Wire", "ELX-FIN25", 48, 34, 24.0, 10.0, "metre", "House Wires & Cables", "Finolex", {"gauge": "2.5 sqmm", "voltage": "1100V", "roll_length": "90m", "core_type": "Copper FR"}, gst=18, lead=2, std_len=10.0)
        p2 = ins_prod("Havells 1.5sqmm Wire", "ELX-HAV15", 32, 22, 18.0, 10.0, "metre", "House Wires & Cables", "Havells", {"gauge": "1.5 sqmm", "voltage": "1100V", "roll_length": "90m", "core_type": "Copper FRLS"}, gst=18, lead=2, std_len=10.0)
        p3 = ins_prod("Anchor Modular Switch 6A", "ELX-ANC6", 55, 36, 8, 15, "piece", "Switches & Sockets", "Anchor", {"gauge": "6A", "voltage": "240V", "roll_length": "N/A", "core_type": "Modular"}, gst=18, lead=3, warranty=24)
        for seg_len, st in [(10.0, "available"), (10.0, "available"), (4.0, "remnant")]:
            conn.execute("INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)", (shop_id, p1, 10.0, seg_len, 3400, st, now))
        for seg_len, st in [(10.0, "available"), (8.0, "remnant")]:
            conn.execute("INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)", (shop_id, p2, 10.0, seg_len, 2200, st, now))
        p_ids = [p1, p2, p3]
    elif shop_type == "Fabric":
        p1 = ins_prod("Pure Cotton Poplin", "FAB-COT1", 210, 145, 19.5, 8.0, "metre", "Cotton & Linen", "Raymond", {"material": "100% Cotton", "width": "44 inch", "gsm": "135", "roll_length": "10m", "color": "Ivory"}, gst=5, lead=4, std_len=10.0)
        p2 = ins_prod("Banarasi Brocade Silk", "FAB-SLK2", 680, 480, 12.0, 5.0, "metre", "Silk & Ethnic", "KalaNiketan", {"material": "Silk Blend", "width": "42 inch", "gsm": "180", "roll_length": "6m", "color": "Emerald"}, gst=5, lead=5, std_len=6.0)
        p3 = ins_prod("Linen Suiting Classic", "FAB-LIN3", 520, 360, 4.0, 6.0, "metre", "Suiting & Shirting", "LinenClub", {"material": "Linen", "width": "58 inch", "gsm": "210", "roll_length": "10m", "color": "Sand"}, gst=5, lead=4, std_len=10.0)
        for seg_len, st in [(10.0, "available"), (6.0, "remnant"), (3.5, "remnant")]:
            conn.execute("INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)", (shop_id, p1, 10.0, seg_len, 14500, st, now))
        for seg_len, st in [(6.0, "available"), (6.0, "available")]:
            conn.execute("INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)", (shop_id, p2, 6.0, seg_len, 48000, st, now))
        conn.execute("INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)", (shop_id, p3, 10.0, 4.0, 36000, "remnant", now))
        p_ids = [p1, p2, p3]
    elif shop_type == "Electronics":
        p1 = ins_prod("boAt Airdopes 141", "ELC-BOAT141", 1299, 890, 14, 5, "piece", "Audio & Smart", "boAt", {"model": "AD-141", "serial": "BT141-SERIES", "warranty": "12 months", "voltage": "5V USB-C"}, gst=18, lead=3, warranty=12)
        p2 = ins_prod("Philips 12W LED Bulb", "ELC-LED12", 140, 92, 40, 10, "piece", "Home Appliances", "Philips", {"model": "ACE-12W", "serial": "PH12W", "warranty": "24 months", "voltage": "230V"}, gst=12, lead=2, warranty=24)
        p3 = ins_prod("Mi 20W Fast Charger", "ELC-MI20W", 599, 410, 3, 8, "piece", "Cables & Chargers", "Xiaomi", {"model": "MDY-11", "serial": "MI20W", "warranty": "6 months", "voltage": "20W PD"}, gst=18, lead=3, warranty=6)
        p_ids = [p1, p2, p3]
    elif shop_type == "Grocery":
        p1 = ins_prod("Sona Masoori Rice", "GRC-RICE", 64, 48, 12.0, 15.0, "kg", "Staples & Grains", "Royal Harvest", {"weight": "Loose/kg", "expiry": (today + datetime.timedelta(days=180)).isoformat(), "batch": "RM04"}, gst=0, lead=3)
        p2 = ins_prod("Fortune Sunflower Oil 1L", "GRC-OIL1L", 145, 118, 22, 8, "litre", "Oils & Dairy", "Fortune", {"weight": "1L", "expiry": (today + datetime.timedelta(days=90)).isoformat(), "batch": "FO11"}, gst=5, lead=2)
        p3 = ins_prod("Fresh Paneer Pack 200g", "GRC-PAN", 95, 72, 10, 5, "packet", "Oils & Dairy", "Nandini", {"weight": "200g", "expiry": (today + datetime.timedelta(days=4)).isoformat(), "batch": "PN08"}, gst=5, lead=1)
        conn.execute("INSERT INTO batches(shop,product,batch_no,expiry,qty,cost,supplier_id,received_at) VALUES(?,?,?,?,?,?,?,?)", (shop_id, p3, "PN08", (today + datetime.timedelta(days=4)).isoformat(), 10, 7200, s1, now))
        p_ids = [p1, p2, p3]
    else:
        p1 = ins_prod(f"{shop_type} Starter Item A", f"{shop_type[:3].upper()}-001", 250, 175, 25, 8, "piece", "General", "EasyBrand", {"custom": "Standard"}, gst=12, lead=3, warranty=6 if shop_type == "Hardware" else 0, pack_size=10 if shop_type in ("Hardware", "Stationery") else 1)
        p2 = ins_prod(f"{shop_type} Fast Mover B", f"{shop_type[:3].upper()}-002", 120, 80, 6, 10, "piece", "General", "EasyBrand", {"custom": "Popular"}, gst=5, lead=2)
        p3 = ins_prod(f"{shop_type} Slow Mover C", f"{shop_type[:3].upper()}-003", 450, 310, 30, 5, "piece", "General", "EasyBrand", {"custom": "Bulk"}, gst=18, lead=4)
        p_ids = [p1, p2, p3]

    base_p = conn.execute("SELECT * FROM products WHERE id=?", (p_ids[0],)).fetchone()
    if base_p:
        c0 = int(base_p["cost"])
        for sup_id, mult, lt in [(s1, 1.0, 2), (s2, 0.9, 3), (s3, 0.96, 4)]:
            conn.execute(
                "INSERT OR REPLACE INTO supplier_quotes(shop,product,supplier_id,unit_price,lead_time_days,min_order_qty,updated_at) VALUES(?,?,?,?,?,?,?)",
                (shop_id, base_p["id"], sup_id, max(100, int(round(c0 * mult))), lt, 10, now),
            )

    for day_offset, pay in [(4, "Cash"), (3, "UPI"), (2, "Cash"), (1, "UPI"), (0, "Cash")]:
        prod = conn.execute("SELECT * FROM products WHERE id=?", (p_ids[0],)).fetchone()
        if not prod:
            continue
        q = 2.0 if prod["unit"] not in ("metre", "foot") else 1.5
        line_total = round(prod["price"] * q)
        line_cost = round(prod["cost"] * q)
        ts = (today - datetime.timedelta(days=day_offset)).isoformat() + "T14:30:00"
        items = [{"id": prod["id"], "name": prod["name"], "sku": prod["sku"], "qty": q, "unit": prod["unit"], "price": prod["price"], "cost": prod["cost"], "discount": 0, "gst_rate": prod["gst_rate"], "tax": 0, "subtotal": line_total, "total": line_total}]
        sid = conn.execute(
            "INSERT INTO sales(shop,user,total,cost,discount,created,payment,customer,items,subtotal,tax_total,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (shop_id, user_id, line_total, line_cost, 0, ts, pay, None, json.dumps(items), line_total, 0, "Completed"),
        ).lastrowid
        conn.execute(
            "INSERT INTO sale_items(shop,sale_id,product_id,product_name,sku,qty,unit,price,cost,discount,gst_rate,tax,subtotal,total) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (shop_id, sid, prod["id"], prod["name"], prod["sku"], q, prod["unit"], prod["price"], prod["cost"], 0, prod["gst_rate"], 0, line_total, line_total),
        )
        conn.execute("INSERT INTO payments(shop,sale_id,customer_id,method,amount,created_at) VALUES(?,?,?,?,?,?)", (shop_id, sid, None, pay, line_total, ts))
        if prod["warranty_months"] and prod["warranty_months"] > 0:
            conn.execute(
                "INSERT INTO warranties(shop,sale_id,product_id,customer_id,customer_name,customer_phone,serial_no,purchase_date,warranty_months,expiry_date,status) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (shop_id, sid, prod["id"], c1, "Ramesh Kumar", "9876543210", f"SN-{sid}-001", ts[:10], prod["warranty_months"], add_months(today - datetime.timedelta(days=day_offset), prod["warranty_months"]), "Active"),
            )

    conn.execute("INSERT INTO expenses(shop,name,amount,created,category) VALUES(?,?,?,?,?)", (shop_id, "Electricity & Counter Supplies", 45000, now, "Utilities"))


class EasyRetailHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send_json(self, payload, status=200, cookie=None):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, content: bytes, content_type: str, headers: dict | None = None):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        if headers:
            for k, v in headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(content)

    def _auth_user(self, conn: sqlite3.Connection):
        ck = SimpleCookie(self.headers.get("Cookie", ""))
        token = ck["session"].value if "session" in ck else ""
        if not token:
            return None
        row = conn.execute(
            """SELECT users.*, sessions.expires_at, shops.name AS shop_name, shops.type AS shop_type,
                      shops.owner_name, shops.phone AS shop_phone, shops.address AS shop_address,
                      shops.gstin, shops.upi_id, shops.tax_rate, shops.custom_fields, shops.scrap_threshold
               FROM sessions
               JOIN users ON users.id = sessions.user
               JOIN shops ON shops.id = users.shop
               WHERE sessions.token = ? AND COALESCE(users.active, 1) = 1""",
            (token,),
        ).fetchone()
        if not row:
            return None
        exp = row["expires_at"]
        if exp and exp < now_iso():
            conn.execute("DELETE FROM sessions WHERE token=?", (token,))
            conn.commit()
            return None
        return row

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/":
            self.send_bytes((ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
            return
        if path == "/static/styles.css":
            self.send_bytes((ROOT / "static" / "styles.css").read_bytes(), "text/css; charset=utf-8")
            return
        if path == "/static/app.js":
            self.send_bytes((ROOT / "static" / "app.js").read_bytes(), "application/javascript; charset=utf-8")
            return
        if path == "/api/config":
            self.send_json({"businesses": BUSINESS_CONFIG})
            return
        if path == "/api/export":
            self.handle_export(parse_qs(parsed.query))
            return
        self.handle_api({})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            data = json.loads(raw.decode("utf-8"))
            self.handle_api(data)
        except Exception:
            self.send_json({"error": "Invalid JSON request"}, 400)

    def handle_export(self, query: dict):
        export_type = (query.get("type") or ["sales"])[0]
        with get_db() as conn:
            u = self._auth_user(conn)
            if not u:
                return self.send_json({"error": "Please log in"}, 401)
            if u["role"] != "Admin":
                return self.send_json({"error": "Admin access required for exports"}, 403)
            shop_id = u["shop"]
            buf = io.StringIO()
            writer = csv.writer(buf)
            if export_type == "sales":
                writer.writerow(["Invoice ID", "Date", "Payment", "Status", "Subtotal (INR)", "GST (INR)", "Discount (INR)", "Total (INR)", "Cost (INR)", "Items"])
                for r in conn.execute("SELECT * FROM sales WHERE shop=? ORDER BY id DESC", (shop_id,)):
                    writer.writerow([r["id"], r["created"], r["payment"], r["status"], f"{(r['subtotal'] or r['total'])/100:.2f}", f"{(r['tax_total'] or 0)/100:.2f}", f"{r['discount']/100:.2f}", f"{r['total']/100:.2f}", f"{r['cost']/100:.2f}", r["items"]])
            elif export_type == "inventory":
                writer.writerow(["ID", "SKU", "Name", "Category", "Brand", "Qty", "Unit", "Min", "Price (INR)", "Cost (INR)", "GST %", "Attrs"])
                for r in conn.execute("SELECT * FROM products WHERE shop=? AND active=1 ORDER BY name", (shop_id,)):
                    writer.writerow([r["id"], r["sku"], r["name"], r["category"], r["brand"], r["qty"], r["unit"], r["minimum"], f"{r['price']/100:.2f}", f"{r['cost']/100:.2f}", r["gst_rate"], r["attrs"]])
            elif export_type == "audit":
                writer.writerow(["ID", "Product", "Action", "Prev", "New", "Delta", "User ID", "Reason", "Timestamp"])
                for r in conn.execute("SELECT m.*, p.name FROM movements m JOIN products p ON p.id=m.product WHERE m.shop=? ORDER BY m.id DESC", (shop_id,)):
                    writer.writerow([r["id"], r["name"], r["action"], r["prev_value"], r["new_value"], r["delta"], r["user"], r["reason"], r["created"]])
            elif export_type == "customer":
                cid = int((query.get("id") or ["0"])[0])
                cust = conn.execute("SELECT * FROM customers WHERE id=? AND shop=?", (cid, shop_id)).fetchone()
                if not cust:
                    return self.send_json({"error": "Customer not found"}, 404)
                writer.writerow(["Customer", cust["name"], "Phone", cust["phone"], "Current Balance (INR)", f"{cust['balance']/100:.2f}"])
                writer.writerow([])
                writer.writerow(["Date", "Amount (INR)", "Note", "Due Date"])
                for r in conn.execute("SELECT * FROM credits WHERE shop=? AND customer=? ORDER BY id DESC", (shop_id, cid)):
                    writer.writerow([r["created"], f"{r['amount']/100:.2f}", r["note"], r["due_date"]])
            else:
                return self.send_json({"error": "Unknown export type"}, 400)
            self.send_bytes(
                buf.getvalue().encode("utf-8-sig"),
                "text/csv; charset=utf-8",
                {"Content-Disposition": f'attachment; filename="easyretail_{export_type}.csv"'},
            )

    def handle_api(self, d: dict):
        try:
            with get_db() as conn:
                p = urlparse(self.path).path
                post = self.command == "POST"

                if p == "/api/register" and post:
                    btype = d.get("type", "")
                    email = (d.get("email") or "").strip().lower()
                    password = d.get("password") or ""
                    shop_name = (d.get("name") or "").strip()
                    require(btype in BUSINESS_CONFIG, "Select a valid business type")
                    require(len(password) >= 8, "Password must be at least 8 characters")
                    require("@" in email and "." in email.split("@")[-1], "Enter a valid email address")
                    require(bool(shop_name), "Shop name is required")
                    now = now_iso()
                    shop_id = conn.execute(
                        "INSERT INTO shops(name,type,owner_name,phone,address,gstin,upi_id,created_at) VALUES(?,?,?,?,?,?,?,?)",
                        (
                            shop_name, btype, (d.get("owner_name") or "").strip(),
                            (d.get("phone") or "").strip(), (d.get("address") or "").strip(),
                            (d.get("gstin") or "").strip().upper(), (d.get("upi_id") or "").strip(), now,
                        ),
                    ).lastrowid
                    user_id = conn.execute(
                        "INSERT INTO users(shop,email,password,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)",
                        (shop_id, email, hash_password(password), "Admin", (d.get("owner_name") or "Owner").strip(), now),
                    ).lastrowid
                    if d.get("seed_demo"):
                        seed_shop_demo_data(conn, shop_id, btype, user_id)
                    conn.commit()
                    return self.send_json({"ok": True})

                if p == "/api/login" and post:
                    email = (d.get("email") or "").strip().lower()
                    password = d.get("password") or ""
                    u = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
                    require(bool(u) and hmac.compare_digest(u["password"], hash_password(password, u["password"].split(":")[0])), "Invalid email or password")
                    require((u["active"] if "active" in u.keys() else 1) == 1, "Account has been deactivated by shop admin")
                    token = secrets.token_hex(32)
                    exp = (datetime.datetime.now() + datetime.timedelta(hours=SESSION_TTL_HOURS)).isoformat(timespec="seconds")
                    conn.execute("INSERT INTO sessions(token,user,created_at,expires_at) VALUES(?,?,?,?)", (token, u["id"], now_iso(), exp))
                    conn.commit()
                    return self.send_json({"ok": True}, cookie=f"session={token}; HttpOnly; SameSite=Strict; Path=/")

                if p == "/api/reset-password" and post:
                    email = (d.get("email") or "").strip().lower()
                    shop_name = (d.get("shop_name") or "").strip().lower()
                    new_pw = d.get("new_password") or ""
                    require(len(new_pw) >= 8, "New password must be at least 8 characters")
                    u = conn.execute(
                        "SELECT users.*, shops.name AS sname FROM users JOIN shops ON shops.id=users.shop WHERE users.email=?",
                        (email,),
                    ).fetchone()
                    require(bool(u) and u["sname"].strip().lower() == shop_name and u["role"] == "Admin", "Verification failed: email and shop name did not match an Admin account")
                    conn.execute("UPDATE users SET password=? WHERE id=?", (hash_password(new_pw), u["id"]))
                    conn.execute("DELETE FROM sessions WHERE user=?", (u["id"],))
                    conn.commit()
                    return self.send_json({"ok": True})

                u = self._auth_user(conn)
                if not u:
                    return self.send_json({"error": "Session expired or not logged in"}, 401)
                s = u["shop"]
                admin = u["role"] == "Admin"

                if p == "/api/logout" and post:
                    ck = SimpleCookie(self.headers.get("Cookie", ""))
                    if "session" in ck:
                        conn.execute("DELETE FROM sessions WHERE token=?", (ck["session"].value,))
                        conn.commit()
                    return self.send_json({"ok": True}, cookie="session=; Max-Age=0; Path=/")

                def rows(sql, args=(s,)):
                    return [dict(r) for r in conn.execute(sql, args).fetchall()]

                if p == "/api/state" and not post:
                    products = rows("SELECT * FROM products WHERE shop=? AND active=1 ORDER BY id DESC")
                    batches = rows("SELECT * FROM batches WHERE shop=? AND qty>0 ORDER BY CASE WHEN expiry='' OR expiry IS NULL THEN '9999-12-31' ELSE expiry END ASC", (s,))
                    pipe_segments = rows("SELECT * FROM pipe_segments WHERE shop=? ORDER BY id ASC")
                    wastage_logs = rows("SELECT w.*, p.name AS product_name FROM wastage_logs w LEFT JOIN products p ON p.id=w.product_id WHERE w.shop=? ORDER BY w.id DESC LIMIT 100") if admin else []
                    sales = rows("SELECT * FROM sales WHERE shop=? ORDER BY id DESC") if admin else rows("SELECT * FROM sales WHERE shop=? AND user=? ORDER BY id DESC", (s, u["id"]))
                    all_sales = rows("SELECT * FROM sales WHERE shop=? ORDER BY id DESC")
                    all_sale_items = rows("SELECT * FROM sale_items WHERE shop=?")
                    payments = rows("SELECT * FROM payments WHERE shop=? ORDER BY id DESC LIMIT 200") if admin else []
                    customers = rows("SELECT * FROM customers WHERE shop=? ORDER BY name ASC")
                    suppliers = rows("SELECT * FROM suppliers WHERE shop=? ORDER BY name ASC") if admin else []
                    expenses = rows("SELECT * FROM expenses WHERE shop=? ORDER BY id DESC") if admin else []
                    movements = rows("SELECT movements.*, products.name, users.email AS user_email FROM movements JOIN products ON products.id=movements.product LEFT JOIN users ON users.id=movements.user WHERE movements.shop=? ORDER BY movements.id DESC LIMIT 250") if admin else []
                    credits = rows("SELECT credits.*, customers.name AS customer_name FROM credits LEFT JOIN customers ON customers.id=credits.customer WHERE credits.shop=? ORDER BY credits.id DESC") if admin else []
                    purchases = rows("SELECT purchases.*, suppliers.name AS supplier_name FROM purchases LEFT JOIN suppliers ON suppliers.id=purchases.supplier_id WHERE purchases.shop=? ORDER BY purchases.id DESC") if admin else []
                    quotes = rows("SELECT * FROM supplier_quotes WHERE shop=?") if admin else []
                    returns = rows("SELECT * FROM returns WHERE shop=? ORDER BY id DESC")
                    warranties = rows("SELECT warranties.*, products.name AS product_name FROM warranties LEFT JOIN products ON products.id=warranties.product_id WHERE warranties.shop=? ORDER BY warranties.id DESC")
                    employees = rows("SELECT id, email, name, role, active, created_at FROM users WHERE shop=? ORDER BY id ASC") if admin else []
                    acked_keys = {r["alert_key"] for r in conn.execute("SELECT alert_key FROM alert_acks WHERE shop=?", (s,)).fetchall()}
                    chat_msgs = rows("SELECT id, role, language, message, payload, created_at FROM chat_history WHERE shop=? AND user=? ORDER BY id ASC LIMIT 60", (s, u["id"]))

                    expiry_rep = analyze_expiry_and_batches(products, batches)
                    stock_rep = analyze_reorder_and_dead_stock(products, all_sales, all_sale_items)
                    wastage_rep = analyze_wastage(products, pipe_segments, wastage_logs, float(u["scrap_threshold"] or 0.3))
                    sup_comp = analyze_supplier_comparison(products, suppliers, quotes) if admin else []
                    alerts_feed = build_alerts_feed(u["shop_type"], products, customers, expiry_rep, stock_rep, wastage_rep, acked_keys, admin)
                    health = compute_business_health_score(products, all_sales, customers, expenses, expiry_rep, stock_rep) if admin else None
                    analytics = build_analytics(sales, expenses, admin)

                    if not admin:
                        for r in products:
                            r.pop("cost", None)
                        for r in sales:
                            r.pop("cost", None)
                        for r in batches:
                            r.pop("cost", None)
                        stock_rep["dead_stock"] = []
                        stock_rep["total_capital_blocked"] = 0
                        stock_rep["total_reorder_budget"] = 0
                        for item in stock_rep["reorder"]:
                            item.pop("unit_cost", None)
                            item.pop("estimated_cost", None)

                    cfg = BUSINESS_CONFIG.get(u["shop_type"], BUSINESS_CONFIG["Other"])
                    return self.send_json({
                        "shop": {
                            "id": s,
                            "name": u["shop_name"],
                            "type": u["shop_type"],
                            "label": cfg["label"],
                            "tagline": cfg["tagline"],
                            "piece_label": cfg.get("piece_label", "Piece"),
                            "owner_name": u["owner_name"],
                            "phone": u["shop_phone"],
                            "address": u["shop_address"],
                            "gstin": u["gstin"],
                            "upi_id": u["upi_id"],
                            "tax_rate": u["tax_rate"],
                            "scrap_threshold": u["scrap_threshold"],
                            "custom_fields": json.loads(u["custom_fields"] or "[]"),
                        },
                        "user": {"id": u["id"], "email": u["email"], "name": u["name"] or u["email"].split("@")[0], "role": u["role"]},
                        "role": u["role"],
                        "type": u["shop_type"],
                        "fields": get_shop_fields(u["shop_type"], u["custom_fields"]),
                        "units": cfg["units"],
                        "categories": cfg["categories"],
                        "innovations": cfg["innovations"],
                        "products": products,
                        "batches": batches,
                        "pipe_segments": pipe_segments,
                        "wastage_logs": wastage_logs,
                        "sales": sales,
                        "payments": payments,
                        "customers": customers,
                        "suppliers": suppliers,
                        "supplier_quotes": quotes,
                        "purchases": purchases,
                        "returns": returns,
                        "warranties": warranties,
                        "expenses": expenses,
                        "movements": movements,
                        "credits": credits,
                        "employees": employees,
                        "alerts": alerts_feed,
                        "chat_history": chat_msgs,
                        "insights": {
                            "expiry": expiry_rep,
                            "stock": stock_rep,
                            "wastage": wastage_rep,
                            "supplier_comparison": sup_comp,
                            "health": health,
                            "analytics": analytics,
                        },
                    })

                require(post, "Unknown endpoint")

                if p == "/api/pipe-cut-preview":
                    pid = int(d["product_id"])
                    req_len = qty_val(d["length"])
                    segs = rows("SELECT * FROM pipe_segments WHERE shop=? AND product=?", (s, pid))
                    if not segs:
                        return self.send_json({"ok": False, "error": "No individual pieces tracked for this SKU yet"})
                    piece_label = BUSINESS_CONFIG.get(u["shop_type"], BUSINESS_CONFIG["Other"]).get("piece_label", "Piece")
                    return self.send_json(plan_pipe_cut(segs, req_len, float(u["scrap_threshold"] or 0.3), piece_label))

                if p == "/api/alerts/ack":
                    key = (d.get("alert_key") or "").strip()
                    require(bool(key), "Alert key required")
                    if d.get("unack"):
                        conn.execute("DELETE FROM alert_acks WHERE shop=? AND alert_key=?", (s, key))
                    else:
                        conn.execute("INSERT OR IGNORE INTO alert_acks(shop,alert_key,user_id,acked_at) VALUES(?,?,?,?)", (s, key, u["id"], now_iso()))
                    conn.commit()
                    return self.send_json({"ok": True})

                if p == "/api/chat":
                    msg_text = (d.get("message") or "").strip()
                    require(bool(msg_text), "Message cannot be empty")
                    lang = (d.get("language") or "en").lower()
                    shop_dict = {"id": s, "name": u["shop_name"], "type": u["shop_type"], "scrap_threshold": u["scrap_threshold"]}
                    resp = process_chat_query(
                        message=msg_text,
                        language=lang,
                        user=dict(u),
                        shop=shop_dict,
                        products=rows("SELECT * FROM products WHERE shop=? AND active=1"),
                        sales=rows("SELECT * FROM sales WHERE shop=? ORDER BY id DESC"),
                        sale_items=rows("SELECT * FROM sale_items WHERE shop=?"),
                        customers=rows("SELECT * FROM customers WHERE shop=?"),
                        suppliers=rows("SELECT * FROM suppliers WHERE shop=?"),
                        expenses=rows("SELECT * FROM expenses WHERE shop=?"),
                        batches=rows("SELECT * FROM batches WHERE shop=? AND qty>0"),
                        pipe_segments=rows("SELECT * FROM pipe_segments WHERE shop=?"),
                        wastage_logs=rows("SELECT * FROM wastage_logs WHERE shop=? ORDER BY id DESC"),
                        quotes=rows("SELECT * FROM supplier_quotes WHERE shop=?"),
                        warranties=rows("SELECT * FROM warranties WHERE shop=? ORDER BY id DESC"),
                    )
                    now = now_iso()
                    conn.execute("INSERT INTO chat_history(shop,user,role,language,message,payload,created_at) VALUES(?,?,?,?,?,?,?)", (s, u["id"], "user", resp["language"], msg_text, "{}", now))
                    conn.execute("INSERT INTO chat_history(shop,user,role,language,message,payload,created_at) VALUES(?,?,?,?,?,?,?)", (s, u["id"], "assistant", resp["language"], resp["reply"], json.dumps(resp), now))
                    conn.commit()
                    return self.send_json(resp)

                if p == "/api/chat/clear":
                    conn.execute("DELETE FROM chat_history WHERE shop=? AND user=?", (s, u["id"]))
                    conn.commit()
                    return self.send_json({"ok": True})

                conn.execute("BEGIN IMMEDIATE")

                # POS Checkout with Idempotency, Split Payments, Item Discounts, FEFO & Wastage Tracking
                if p == "/api/sale":
                    client_tx_id = (d.get("client_tx_id") or "").strip()
                    if client_tx_id:
                        dup = conn.execute("SELECT * FROM sales WHERE shop=? AND client_tx_id=?", (s, client_tx_id)).fetchone()
                        if dup:
                            conn.commit()
                            return self.send_json({
                                "id": dup["id"], "total": dup["total"], "subtotal": dup["subtotal"],
                                "tax_total": dup["tax_total"], "discount": dup["discount"],
                                "items": json.loads(dup["items"] or "[]"), "payment": dup["payment"],
                                "created": dup["created"], "duplicate_prevented": True,
                            })

                    req_items = d.get("items") or []
                    require(bool(req_items), "Cart is empty")
                    items_out = []
                    subtotal = 0
                    item_discounts_total = 0
                    tax_total = 0
                    total_cost = 0
                    today_date = datetime.date.today()
                    today_str = today_date.isoformat()
                    now = now_iso()
                    serial_map = d.get("serials") or {}
                    pipe_cut_notes = []
                    piece_label = BUSINESS_CONFIG.get(u["shop_type"], BUSINESS_CONFIG["Other"]).get("piece_label", "Piece")
                    pending_wastage = []

                    for item in req_items:
                        pid = int(item["id"])
                        r = conn.execute("SELECT * FROM products WHERE id=? AND shop=? AND active=1", (pid, s)).fetchone()
                        require(bool(r), "Product not found")
                        q = qty_val(item["qty"])
                        require(q > 0 and r["qty"] + 1e-6 >= q, f"Insufficient stock for {r['name']}")
                        if r["unit"] in DISCRETE_UNITS:
                            require(abs(q - round(q)) < 1e-6, f"Whole units required for {r['name']} ({r['unit']})")
                            q = float(round(q))

                        attrs = json.loads(r["attrs"] or "{}")
                        prod_batches = conn.execute(
                            "SELECT * FROM batches WHERE product=? AND shop=? AND qty>0 ORDER BY CASE WHEN expiry='' OR expiry IS NULL THEN '9999-12-31' ELSE expiry END ASC, id ASC",
                            (pid, s),
                        ).fetchall()
                        used_batches = []
                        if prod_batches:
                            valid_batches = [b for b in prod_batches if not b["expiry"] or b["expiry"] >= today_str]
                            valid_qty = sum(float(b["qty"]) for b in valid_batches)
                            require(valid_qty + 1e-6 >= q, f"Expired or insufficient valid batches for {r['name']} (valid: {valid_qty:g})")
                            rem = q
                            for b in valid_batches:
                                if rem <= 1e-6:
                                    break
                                take = min(rem, float(b["qty"]))
                                conn.execute("UPDATE batches SET qty=ROUND(qty-?, 4) WHERE id=?", (take, b["id"]))
                                used_batches.append({"batch_no": b["batch_no"], "expiry": b["expiry"], "qty": take})
                                rem = round(rem - take, 4)
                        elif attrs.get("expiry"):
                            require(attrs["expiry"] >= today_str, f"Blocked: {r['name']} expired on {attrs['expiry']}")

                        cut_plan = None
                        segs = conn.execute("SELECT * FROM pipe_segments WHERE product=? AND shop=?", (pid, s)).fetchall()
                        if segs and r["unit"] in ("metre", "foot"):
                            cut_plan = plan_pipe_cut([dict(sg) for sg in segs], q, float(u["scrap_threshold"] or 0.3), piece_label)
                            require(cut_plan["ok"], cut_plan.get("error", "Material piece error"))
                            for cut in cut_plan["cuts"]:
                                conn.execute(
                                    "UPDATE pipe_segments SET remaining_length=?, status=? WHERE id=?",
                                    (cut["after_length"], cut["new_status"], cut["segment_id"]),
                                )
                                if cut["new_status"] == "scrap" and cut["after_length"] > 0:
                                    uc = int(cut.get("cost_per_unit") or r["cost"] or 0)
                                    pending_wastage.append((pid, cut["segment_id"], cut["before_length"], cut["cut_length"], cut["after_length"], round(cut["after_length"] * uc)))
                            pipe_cut_notes.append(f"{r['name']}: {cut_plan['recommendation']}")

                        line_sub = round(r["price"] * q)
                        item_disc = money(item.get("discount", 0))
                        require(item_disc <= line_sub, f"Item discount exceeds line total for {r['name']}")
                        net_line_sub = line_sub - item_disc
                        gst_rate = float(r["gst_rate"] or u["tax_rate"] or 0)
                        line_tax = round(net_line_sub * gst_rate / 100.0)
                        line_total = net_line_sub + line_tax

                        subtotal += line_sub
                        item_discounts_total += item_disc
                        tax_total += line_tax
                        total_cost += round(r["cost"] * q)

                        serial_no = (item.get("serial_no") or serial_map.get(str(pid)) or "").strip()
                        items_out.append({
                            "id": pid,
                            "name": r["name"],
                            "sku": r["sku"],
                            "qty": q,
                            "unit": r["unit"],
                            "price": r["price"],
                            "cost": r["cost"],
                            "discount": item_disc,
                            "gst_rate": gst_rate,
                            "tax": line_tax,
                            "subtotal": line_sub,
                            "total": line_total,
                            "batches": used_batches,
                            "pipe_cuts": cut_plan["cuts"] if cut_plan else [],
                            "serial_no": serial_no,
                            "warranty_months": int(r["warranty_months"] or 0),
                            "prescription_req": int(r["prescription_req"] or 0),
                        })

                        new_qty = max(0.0, round(float(r["qty"]) - q, 4))
                        conn.execute("UPDATE products SET qty=?, updated_at=? WHERE id=?", (new_qty, now, pid))
                        reason = "Sale"
                        if cut_plan:
                            reason = "Sale · Cut: " + ", ".join(f"#{c['segment_id']}({c['cut_length']:g}m)" for c in cut_plan["cuts"])
                        elif used_batches:
                            reason = "Sale · FEFO: " + ", ".join(f"{b['batch_no']}({b['qty']:g})" for b in used_batches)
                        log_movement(conn, s, pid, u["id"], -q, "POS Sale", r["qty"], new_qty, reason, now)

                    gross_after_item_disc = (subtotal - item_discounts_total) + tax_total
                    bill_discount = money(d.get("discount", 0))
                    total_discount = item_discounts_total + bill_discount
                    gross_before_all_disc = subtotal + tax_total
                    require(bill_discount <= gross_after_item_disc, "Discount cannot exceed bill total")
                    require(admin or total_discount <= round(gross_before_all_disc * 0.10), "Cashier total discount limit is 10%")
                    final_total = gross_after_item_disc - bill_discount

                    payment = d.get("payment")
                    require(payment in ("Cash", "UPI", "Card", "Credit", "Split"), "Invalid payment method")
                    customer_id = int(d["customer"]) if d.get("customer") else None
                    cust_row = None
                    if customer_id:
                        cust_row = conn.execute("SELECT * FROM customers WHERE id=? AND shop=?", (customer_id, s)).fetchone()
                        require(bool(cust_row), "Invalid customer")

                    split_payments = []
                    credit_added = 0
                    if payment == "Split":
                        paid_now = money(d.get("split_paid_amount", 0))
                        paid_method = d.get("split_paid_method", "UPI")
                        require(paid_method in ("Cash", "UPI", "Card"), "Invalid split upfront method")
                        require(0 <= paid_now <= final_total, "Split paid amount out of range")
                        credit_added = final_total - paid_now
                        if paid_now > 0:
                            split_payments.append({"method": paid_method, "amount": paid_now, "reference": (d.get("upi_ref") or "").strip()})
                        if credit_added > 0:
                            require(bool(cust_row), "Select a customer for the Credit portion of a Split payment")
                            split_payments.append({"method": "Credit", "amount": credit_added, "reference": "Khata Split"})
                    elif payment == "Credit":
                        require(bool(cust_row), "Select a registered customer for Credit (Digital Khata) billing")
                        credit_added = final_total
                        split_payments.append({"method": "Credit", "amount": final_total, "reference": "Khata"})
                    else:
                        split_payments.append({"method": payment, "amount": final_total, "reference": (d.get("upi_ref") or "").strip()})

                    due_date = (d.get("due_date") or "").strip() or (today_date + datetime.timedelta(days=15)).isoformat()
                    if credit_added > 0 and cust_row:
                        new_bal = int(cust_row["balance"]) + credit_added
                        limit = int(cust_row["credit_limit"] or 5000000)
                        require(new_bal <= limit, f"Credit limit exceeded for {cust_row['name']} (Limit: ₹{limit/100:,.2f})")
                        conn.execute("UPDATE customers SET balance=?, due_date=? WHERE id=?", (new_bal, due_date, customer_id))

                    cash_received = money(d.get("cash_received", 0)) if payment == "Cash" and d.get("cash_received") else final_total
                    upi_ref = (d.get("upi_ref") or "").strip()

                    sale_id = conn.execute(
                        """INSERT INTO sales(shop,user,total,cost,discount,created,payment,customer,items,subtotal,tax_total,cash_received,upi_ref,status,notes,client_tx_id)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (s, u["id"], final_total, total_cost, total_discount, now, payment, customer_id, json.dumps(items_out), subtotal, tax_total, cash_received, upi_ref, "Completed", (d.get("notes") or "").strip(), client_tx_id),
                    ).lastrowid

                    for it in items_out:
                        conn.execute(
                            """INSERT INTO sale_items(shop,sale_id,product_id,product_name,sku,qty,unit,price,cost,discount,gst_rate,tax,subtotal,total,serial_no,batch_summary,pipe_summary)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (
                                s, sale_id, it["id"], it["name"], it["sku"], it["qty"], it["unit"], it["price"],
                                it["cost"], it["discount"], it["gst_rate"], it["tax"], it["subtotal"], it["total"],
                                it["serial_no"],
                                ", ".join(b["batch_no"] for b in it["batches"]),
                                ", ".join(f"#{c['segment_id']}:{c['cut_length']}m" for c in it["pipe_cuts"]),
                            ),
                        )

                    for sp in split_payments:
                        conn.execute(
                            "INSERT INTO payments(shop,sale_id,customer_id,method,amount,reference,created_at) VALUES(?,?,?,?,?,?,?)",
                            (s, sale_id, customer_id, sp["method"], sp["amount"], sp["reference"], now),
                        )

                    for pid_w, seg_id_w, orig_l, cut_l, waste_l, cost_v in pending_wastage:
                        conn.execute(
                            "INSERT INTO wastage_logs(shop,product_id,piece_id,sale_id,user_id,original_length,cut_length,wasted_length,cost_value,reason,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (s, pid_w, seg_id_w, sale_id, u["id"], orig_l, cut_l, waste_l, cost_v, "Cut remnant below reusable threshold", now),
                        )

                    if credit_added > 0:
                        conn.execute(
                            "INSERT INTO credits(shop,customer,amount,created,note,sale_id,due_date) VALUES(?,?,?,?,?,?,?)",
                            (s, customer_id, credit_added, now, f"Bill #{sale_id} ({payment})", sale_id, due_date),
                        )

                    for idx, it in enumerate(items_out):
                        if it["warranty_months"] > 0 or it["serial_no"]:
                            w_months = it["warranty_months"] if it["warranty_months"] > 0 else 12
                            ser = it["serial_no"] or f"INV{sale_id}-{it['sku']}-{idx+1}"
                            conn.execute(
                                """INSERT INTO warranties(shop,sale_id,product_id,customer_id,customer_name,customer_phone,serial_no,purchase_date,warranty_months,expiry_date,status)
                                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                                (
                                    s, sale_id, it["id"], customer_id,
                                    cust_row["name"] if cust_row else (d.get("customer_name") or "Walk-in"),
                                    cust_row["phone"] if cust_row else (d.get("customer_phone") or ""),
                                    ser, today_str, w_months, add_months(today_date, w_months), "Active",
                                ),
                            )

                    conn.commit()
                    return self.send_json({
                        "id": sale_id, "total": final_total, "subtotal": subtotal,
                        "tax_total": tax_total, "discount": total_discount, "items": items_out,
                        "payment": payment, "payments": split_payments, "created": now, "pipe_cut_notes": pipe_cut_notes,
                    })

                require(admin, "Admin access required")

                if p == "/api/product":
                    allowed_fields = set(get_shop_fields(u["shop_type"], u["custom_fields"]))
                    attrs = d.get("attrs", {})
                    require(set(attrs) <= allowed_fields, "Invalid business-specific attributes")
                    name = (d.get("name") or "").strip()
                    sku = (d.get("sku") or "").strip()
                    require(bool(name and sku), "Product name and SKU are required")
                    unit = d.get("unit")
                    require(unit in ALL_UNITS, "Invalid measurement unit")
                    q = qty_val(d["qty"])
                    if unit in DISCRETE_UNITS:
                        require(abs(q - round(q)) < 1e-6, "Whole units required for discrete products")
                        q = float(round(q))
                    price_p = money(d["price"])
                    cost_p = money(d["cost"])
                    min_q = qty_val(d.get("minimum", 5))
                    category = (d.get("category") or "General").strip()
                    brand = (d.get("brand") or "").strip()
                    gst_rate = float(d.get("gst_rate") or 0)
                    lead_days = max(1, int(d.get("lead_time_days") or 3))
                    rx_req = 1 if d.get("prescription_req") else 0
                    war_months = max(0, int(d.get("warranty_months") or 0))
                    pack_sz = max(1, int(d.get("pack_size") or 1))
                    std_len = float(d.get("standard_length") or 6.0)
                    now = now_iso()
                    pid = d.get("id")
                    old_qty = 0.0
                    if pid:
                        existing = conn.execute("SELECT qty FROM products WHERE id=? AND shop=?", (pid, s)).fetchone()
                        require(bool(existing), "Unknown product")
                        old_qty = float(existing["qty"])
                        conn.execute(
                            """UPDATE products SET name=?,sku=?,price=?,cost=?,qty=?,minimum=?,unit=?,attrs=?,category=?,brand=?,gst_rate=?,lead_time_days=?,prescription_req=?,warranty_months=?,pack_size=?,standard_length=?,updated_at=?
                               WHERE id=? AND shop=?""",
                            (name, sku, price_p, cost_p, q, min_q, unit, json.dumps(attrs), category, brand, gst_rate, lead_days, rx_req, war_months, pack_sz, std_len, now, pid, s),
                        )
                    else:
                        pid = conn.execute(
                            """INSERT INTO products(shop,name,sku,price,cost,qty,minimum,unit,attrs,active,category,brand,gst_rate,lead_time_days,prescription_req,warranty_months,pack_size,standard_length,created_at,updated_at)
                               VALUES(?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?,?,?,?)""",
                            (s, name, sku, price_p, cost_p, q, min_q, unit, json.dumps(attrs), category, brand, gst_rate, lead_days, rx_req, war_months, pack_sz, std_len, now, now),
                        ).lastrowid
                        if (attrs.get("batch") or attrs.get("expiry")) and q > 0:
                            conn.execute(
                                "INSERT INTO batches(shop,product,batch_no,expiry,qty,cost,received_at) VALUES(?,?,?,?,?,?,?)",
                                (s, pid, attrs.get("batch", f"B-{pid}"), attrs.get("expiry", ""), q, cost_p, now),
                            )
                        if u["shop_type"] in ("Plumbing", "Hardware", "Electrical", "Fabric") and unit in ("metre", "foot") and q > 0:
                            rem = q
                            while rem > 1e-6:
                                seg = min(std_len, round(rem, 4))
                                st = "available" if abs(seg - std_len) < 1e-6 else "remnant"
                                conn.execute(
                                    "INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)",
                                    (s, pid, std_len, seg, cost_p, st, now),
                                )
                                rem = round(rem - seg, 4)

                    log_movement(conn, s, pid, u["id"], round(q - old_qty, 4), "Product Edit" if d.get("id") else "Product Create", old_qty, q, "Product setup / adjustment", now)

                elif p == "/api/batch":
                    pid = int(d["product_id"])
                    prod = conn.execute("SELECT * FROM products WHERE id=? AND shop=? AND active=1", (pid, s)).fetchone()
                    require(bool(prod), "Unknown product")
                    q = qty_val(d["qty"])
                    require(q > 0, "Quantity must be positive")
                    bno = (d.get("batch_no") or "").strip() or f"B-{secrets.token_hex(2).upper()}"
                    exp = (d.get("expiry") or "").strip()
                    cost_p = money(d["cost"]) if d.get("cost") not in (None, "") else prod["cost"]
                    now = now_iso()
                    conn.execute("INSERT INTO batches(shop,product,batch_no,expiry,qty,cost,received_at) VALUES(?,?,?,?,?,?,?)", (s, pid, bno, exp, q, cost_p, now))
                    new_q = round(float(prod["qty"]) + q, 4)
                    conn.execute("UPDATE products SET qty=?, updated_at=? WHERE id=?", (new_q, now, pid))
                    log_movement(conn, s, pid, u["id"], q, "Batch Added", prod["qty"], new_q, f"Batch added ({bno})", now)

                elif p == "/api/pipe-segments":
                    action = d.get("action", "add")
                    now = now_iso()
                    if action == "add":
                        pid = int(d["product_id"])
                        prod = conn.execute("SELECT * FROM products WHERE id=? AND shop=? AND active=1", (pid, s)).fetchone()
                        require(bool(prod), "Unknown product")
                        count = max(1, int(d.get("count") or 1))
                        seg_len = qty_val(d.get("length") or prod["standard_length"] or 6.0)
                        require(seg_len > 0, "Length must be positive")
                        for _ in range(count):
                            conn.execute(
                                "INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)",
                                (s, pid, seg_len, seg_len, prod["cost"], "available", now),
                            )
                        added = round(count * seg_len, 4)
                        new_q = round(float(prod["qty"]) + added, 4)
                        conn.execute("UPDATE products SET qty=?, updated_at=? WHERE id=?", (new_q, now, pid))
                        log_movement(conn, s, pid, u["id"], added, "Pieces Added", prod["qty"], new_q, f"Added {count}x {seg_len:g}{prod['unit']}", now)
                    elif action == "scrap":
                        seg_id = int(d["segment_id"])
                        seg = conn.execute("SELECT * FROM pipe_segments WHERE id=? AND shop=?", (seg_id, s)).fetchone()
                        require(bool(seg) and seg["status"] in ("available", "remnant"), "Piece not active")
                        prod = conn.execute("SELECT * FROM products WHERE id=?", (seg["product"],)).fetchone()
                        rem = float(seg["remaining_length"])
                        uc = int(seg["cost_per_unit"] or (prod["cost"] if prod else 0) or 0)
                        conn.execute("UPDATE pipe_segments SET status='scrap' WHERE id=?", (seg_id,))
                        new_q = max(0.0, round(float(prod["qty"]) - rem, 4)) if prod else 0.0
                        conn.execute("UPDATE products SET qty=?, updated_at=? WHERE id=?", (new_q, now, seg["product"]))
                        conn.execute(
                            "INSERT INTO wastage_logs(shop,product_id,piece_id,user_id,original_length,cut_length,wasted_length,cost_value,reason,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (s, seg["product"], seg_id, u["id"], float(seg["original_length"]), 0.0, rem, round(rem * uc), "Marked remnant as scrap", now),
                        )
                        log_movement(conn, s, seg["product"], u["id"], -rem, "Scrap Write-Off", prod["qty"] if prod else rem, new_q, f"Marked piece #{seg_id} as scrap", now)

                elif p == "/api/purchase":
                    sup_id = int(d["supplier_id"]) if d.get("supplier_id") else None
                    if sup_id:
                        require(bool(conn.execute("SELECT id FROM suppliers WHERE id=? AND shop=?", (sup_id, s)).fetchone()), "Invalid supplier")
                    items_in = d.get("items") or []
                    require(bool(items_in), "Add at least one item to purchase order")
                    status = d.get("status", "Received")
                    require(status in ("Draft", "Pending", "Received"), "Invalid PO status")
                    now = now_iso()
                    po_items = []
                    po_total = 0
                    for it in items_in:
                        pid = int(it["product_id"])
                        prod = conn.execute("SELECT * FROM products WHERE id=? AND shop=? AND active=1", (pid, s)).fetchone()
                        require(bool(prod), "Unknown product")
                        q = qty_val(it["qty"])
                        require(q > 0, "Purchase qty must be positive")
                        ucost = money(it["unit_cost"])
                        line_tot = round(ucost * q)
                        po_total += line_tot
                        bno = (it.get("batch_no") or "").strip()
                        exp = (it.get("expiry") or "").strip()
                        if status == "Received":
                            new_q = round(float(prod["qty"]) + q, 4)
                            conn.execute("UPDATE products SET qty=?, cost=?, updated_at=? WHERE id=?", (new_q, ucost, now, pid))
                            if bno or exp or u["shop_type"] in ("Medical", "Grocery", "Cosmetics"):
                                conn.execute(
                                    "INSERT INTO batches(shop,product,batch_no,expiry,qty,cost,supplier_id,received_at) VALUES(?,?,?,?,?,?,?,?)",
                                    (s, pid, bno or f"PO-{today_iso()}", exp, q, ucost, sup_id, now),
                                )
                            if u["shop_type"] in ("Plumbing", "Hardware", "Electrical", "Fabric") and prod["unit"] in ("metre", "foot"):
                                std_len = float(prod["standard_length"] or 6.0)
                                rem = q
                                while rem > 1e-6:
                                    seg = min(std_len, round(rem, 4))
                                    st = "available" if abs(seg - std_len) < 1e-6 else "remnant"
                                    conn.execute(
                                        "INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)",
                                        (s, pid, std_len, seg, ucost, st, now),
                                    )
                                    rem = round(rem - seg, 4)
                            log_movement(conn, s, pid, u["id"], q, "Purchase Stock-In", prod["qty"], new_q, "Purchase Order received", now)
                        if sup_id:
                            conn.execute(
                                "INSERT OR REPLACE INTO supplier_quotes(shop,product,supplier_id,unit_price,lead_time_days,min_order_qty,updated_at) VALUES(?,?,?,?,?,?,?)",
                                (s, pid, sup_id, ucost, int(prod["lead_time_days"] or 3), 1, now),
                            )
                        po_items.append({"product_id": pid, "name": prod["name"], "qty": q, "unit": prod["unit"], "unit_cost": ucost, "batch_no": bno, "expiry": exp, "total": line_tot})
                    conn.execute(
                        "INSERT INTO purchases(shop,supplier_id,user_id,total,status,notes,items,created_at) VALUES(?,?,?,?,?,?,?,?)",
                        (s, sup_id, u["id"], po_total, status, (d.get("notes") or "").strip(), json.dumps(po_items), now),
                    )

                elif p == "/api/purchase/receive":
                    po_id = int(d["id"])
                    po = conn.execute("SELECT * FROM purchases WHERE id=? AND shop=?", (po_id, s)).fetchone()
                    require(bool(po) and po["status"] != "Received", "Purchase order already received or not found")
                    now = now_iso()
                    for it in json.loads(po["items"] or "[]"):
                        pid = int(it["product_id"])
                        prod = conn.execute("SELECT * FROM products WHERE id=? AND shop=?", (pid, s)).fetchone()
                        if not prod:
                            continue
                        q = float(it["qty"])
                        ucost = int(it["unit_cost"])
                        new_q = round(float(prod["qty"]) + q, 4)
                        conn.execute("UPDATE products SET qty=?, cost=?, updated_at=? WHERE id=?", (new_q, ucost, now, pid))
                        if u["shop_type"] in ("Medical", "Grocery", "Cosmetics"):
                            conn.execute(
                                "INSERT INTO batches(shop,product,batch_no,expiry,qty,cost,supplier_id,received_at) VALUES(?,?,?,?,?,?,?,?)",
                                (s, pid, it.get("batch_no") or f"PO-{po_id}", it.get("expiry") or "", q, ucost, po["supplier_id"], now),
                            )
                        if u["shop_type"] in ("Plumbing", "Hardware", "Electrical", "Fabric") and prod["unit"] in ("metre", "foot"):
                            std_len = float(prod["standard_length"] or 6.0)
                            rem = q
                            while rem > 1e-6:
                                seg = min(std_len, round(rem, 4))
                                st = "available" if abs(seg - std_len) < 1e-6 else "remnant"
                                conn.execute("INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)", (s, pid, std_len, seg, ucost, st, now))
                                rem = round(rem - seg, 4)
                        log_movement(conn, s, pid, u["id"], q, "PO Received", prod["qty"], new_q, f"Received PO #{po_id}", now)
                    conn.execute("UPDATE purchases SET status='Received' WHERE id=?", (po_id,))

                elif p == "/api/supplier-quote":
                    pid = int(d["product_id"])
                    sup_id = int(d["supplier_id"])
                    require(bool(conn.execute("SELECT id FROM products WHERE id=? AND shop=?", (pid, s)).fetchone()), "Invalid product")
                    require(bool(conn.execute("SELECT id FROM suppliers WHERE id=? AND shop=?", (sup_id, s)).fetchone()), "Invalid supplier")
                    conn.execute(
                        "INSERT OR REPLACE INTO supplier_quotes(shop,product,supplier_id,unit_price,lead_time_days,min_order_qty,notes,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                        (s, pid, sup_id, money(d["unit_price"]), max(1, int(d.get("lead_time_days") or 3)), qty_val(d.get("min_order_qty") or 1), (d.get("notes") or "").strip(), now_iso()),
                    )

                elif p == "/api/return":
                    sale_id = int(d["sale_id"])
                    sale = conn.execute("SELECT * FROM sales WHERE id=? AND shop=?", (sale_id, s)).fetchone()
                    require(bool(sale), "Invoice not found")
                    sale_items = json.loads(sale["items"] or "[]")
                    prev_returns = conn.execute("SELECT items FROM returns WHERE shop=? AND sale_id=?", (s, sale_id)).fetchall()
                    already_ret: dict[int, float] = {}
                    for pr in prev_returns:
                        for rit in json.loads(pr["items"] or "[]"):
                            already_ret[int(rit["id"])] = already_ret.get(int(rit["id"]), 0.0) + float(rit["qty"])

                    ret_items_req = d.get("items") or []
                    require(bool(ret_items_req), "Select at least one item to return")
                    condition = d.get("condition", "Resellable")
                    require(condition in ("Resellable", "Damaged"), "Invalid item condition")
                    restock = (condition == "Resellable") and bool(d.get("restock", True))
                    refund_method = d.get("refund_method", "Cash")
                    require(refund_method in ("Cash", "UPI", "Credit Adjustment"), "Invalid refund method")
                    now = now_iso()
                    total_refund = 0
                    ret_out = []
                    for rreq in ret_items_req:
                        pid = int(rreq["id"])
                        rq = qty_val(rreq["qty"])
                        if rq <= 0:
                            continue
                        orig = next((x for x in sale_items if int(x.get("id", -1)) == pid), None)
                        require(bool(orig), f"Item {pid} not in invoice #{sale_id}")
                        max_allowed = round(float(orig["qty"]) - already_ret.get(pid, 0.0), 4)
                        require(rq <= max_allowed + 1e-6, f"Return qty ({rq}) exceeds remaining returnable qty ({max_allowed}) for {orig['name']}")
                        unit_gross = orig["total"] / float(orig["qty"])
                        line_ref = round(unit_gross * rq)
                        total_refund += line_ref
                        ret_out.append({"id": pid, "name": orig["name"], "qty": rq, "unit": orig["unit"], "refund": line_ref})
                        prod = conn.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
                        if restock and prod:
                            new_q = round(float(prod["qty"]) + rq, 4)
                            conn.execute("UPDATE products SET qty=?, updated_at=? WHERE id=? AND shop=?", (new_q, now, pid, s))
                            if prod["unit"] in ("metre", "foot") and u["shop_type"] in ("Plumbing", "Hardware", "Electrical", "Fabric"):
                                conn.execute("INSERT INTO pipe_segments(shop,product,original_length,remaining_length,cost_per_unit,status,created_at) VALUES(?,?,?,?,?,?,?)", (s, pid, rq, rq, prod["cost"], "remnant", now))
                            log_movement(conn, s, pid, u["id"], rq, "Customer Return (Restocked)", prod["qty"], new_q, f"Return Invoice #{sale_id}", now)
                        else:
                            if prod:
                                conn.execute("INSERT INTO wastage_logs(shop,product_id,user_id,original_length,cut_length,wasted_length,cost_value,reason,created_at) VALUES(?,?,?,?,?,?,?,?,?)", (s, pid, u["id"], rq, 0.0, rq, round(rq * int(prod["cost"])), f"Damaged Return #{sale_id}", now))
                            log_movement(conn, s, pid, u["id"], 0, "Customer Return (Damaged)", prod["qty"] if prod else 0, prod["qty"] if prod else 0, f"Damaged return Invoice #{sale_id}", now)

                    require(total_refund > 0, "Return quantity must be greater than zero")
                    if refund_method == "Credit Adjustment" and sale["customer"]:
                        cust = conn.execute("SELECT balance FROM customers WHERE id=?", (sale["customer"],)).fetchone()
                        if cust and cust["balance"] > 0:
                            adj = min(total_refund, int(cust["balance"]))
                            conn.execute("UPDATE customers SET balance=balance-? WHERE id=?", (adj, sale["customer"]))
                            conn.execute("INSERT INTO credits(shop,customer,amount,created,note,sale_id) VALUES(?,?,?,?,?,?)", (s, sale["customer"], -adj, now, f"Return credit #{sale_id}", sale_id))

                    conn.execute(
                        "INSERT INTO returns(shop,sale_id,user_id,total_refund,refund_method,restocked,condition,reason,items,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (s, sale_id, u["id"], total_refund, refund_method, 1 if restock else 0, condition, (d.get("reason") or "").strip(), json.dumps(ret_out), now),
                    )
                    total_ret_so_far = sum(int(x["total_refund"]) for x in conn.execute("SELECT total_refund FROM returns WHERE shop=? AND sale_id=?", (s, sale_id)).fetchall())
                    new_status = "Returned" if total_ret_so_far >= int(sale["total"]) else "Partially Returned"
                    conn.execute("UPDATE sales SET status=? WHERE id=?", (new_status, sale_id))

                elif p == "/api/archive":
                    conn.execute("UPDATE products SET active=0 WHERE id=? AND shop=?", (int(d["id"]), s))

                elif p == "/api/customer":
                    name = (d.get("name") or "").strip()
                    require(bool(name), "Customer name required")
                    conn.execute(
                        "INSERT INTO customers(shop,name,phone,email,address,credit_limit,due_date,created_at) VALUES(?,?,?,?,?,?,?,?)",
                        (s, name, (d.get("phone") or "").strip(), (d.get("email") or "").strip(), (d.get("address") or "").strip(), money(d.get("credit_limit") or 50000), (d.get("due_date") or "").strip(), now_iso()),
                    )

                elif p == "/api/supplier":
                    name = (d.get("name") or "").strip()
                    require(bool(name), "Supplier name required")
                    conn.execute(
                        "INSERT INTO suppliers(shop,name,phone,email,address,gstin,lead_time_days) VALUES(?,?,?,?,?,?,?)",
                        (s, name, (d.get("phone") or "").strip(), (d.get("email") or "").strip(), (d.get("address") or "").strip(), (d.get("gstin") or "").strip().upper(), max(1, int(d.get("lead_time_days") or 3))),
                    )

                elif p == "/api/expense":
                    name = (d.get("name") or "").strip()
                    require(bool(name), "Expense description required")
                    conn.execute(
                        "INSERT INTO expenses(shop,name,amount,created,category) VALUES(?,?,?,?,?)",
                        (s, name, money(d["amount"]), now_iso(), (d.get("category") or "Operations").strip()),
                    )

                elif p == "/api/repay":
                    amt = money(d["amount"])
                    cid = int(d["id"])
                    r = conn.execute("SELECT balance FROM customers WHERE id=? AND shop=?", (cid, s)).fetchone()
                    require(bool(r) and 0 < amt <= r["balance"], "Invalid repayment amount")
                    new_bal = int(r["balance"]) - amt
                    conn.execute("UPDATE customers SET balance=?, due_date=CASE WHEN ?=0 THEN '' ELSE due_date END WHERE id=?", (new_bal, new_bal, cid))
                    conn.execute("INSERT INTO credits(shop,customer,amount,created,note) VALUES(?,?,?,?,?)", (s, cid, -amt, now_iso(), (d.get("note") or "Payment received").strip()))

                elif p == "/api/cashier":
                    email = (d.get("email") or "").strip().lower()
                    password = d.get("password") or ""
                    require(len(password) >= 8 and "@" in email, "Valid email and 8+ character password required")
                    conn.execute(
                        "INSERT INTO users(shop,email,password,role,name,active,created_at) VALUES(?,?,?,?,?,1,?)",
                        (s, email, hash_password(password), "Cashier", (d.get("name") or email.split("@")[0]).strip(), now_iso()),
                    )

                elif p == "/api/employee/toggle":
                    uid = int(d["id"])
                    require(uid != u["id"], "Cannot deactivate yourself")
                    target = conn.execute("SELECT active FROM users WHERE id=? AND shop=?", (uid, s)).fetchone()
                    require(bool(target), "Employee not found")
                    conn.execute("UPDATE users SET active=? WHERE id=? AND shop=?", (0 if target["active"] else 1, uid, s))

                elif p == "/api/employee/reset-password":
                    uid = int(d["id"])
                    new_pw = d.get("password") or ""
                    require(len(new_pw) >= 8, "Password must be at least 8 characters")
                    conn.execute("UPDATE users SET password=? WHERE id=? AND shop=?", (hash_password(new_pw), uid, s))
                    conn.execute("DELETE FROM sessions WHERE user=?", (uid,))

                elif p == "/api/settings/shop":
                    cf = d.get("custom_fields", [])
                    if isinstance(cf, str):
                        cf = [x.strip() for x in cf.split(",") if x.strip()]
                    conn.execute(
                        """UPDATE shops SET name=?,owner_name=?,phone=?,address=?,gstin=?,upi_id=?,tax_rate=?,scrap_threshold=?,custom_fields=?
                           WHERE id=?""",
                        (
                            (d.get("name") or u["shop_name"]).strip(),
                            (d.get("owner_name") or "").strip(),
                            (d.get("phone") or "").strip(),
                            (d.get("address") or "").strip(),
                            (d.get("gstin") or "").strip().upper(),
                            (d.get("upi_id") or "").strip(),
                            float(d.get("tax_rate") or 0),
                            max(0.05, float(d.get("scrap_threshold") or 0.3)),
                            json.dumps(cf),
                            s,
                        ),
                    )

                elif p == "/api/seed-demo":
                    seed_shop_demo_data(conn, s, u["shop_type"], u["id"])

                else:
                    raise ValidationError("Unknown endpoint")

                conn.commit()
                return self.send_json({"ok": True})
        except (ValidationError, ValueError, KeyError, sqlite3.Error) as e:
            self.send_json({"error": str(e) or "Invalid request"}, 400)


if __name__ == "__main__":
    import os

    init_db()
    port = int(os.environ.get("PORT", 8000))

    print(f"EasyRetail running on port {port}")

    ThreadingHTTPServer(
        ("0.0.0.0", port),
        EasyRetailHandler
    ).serve_forever()