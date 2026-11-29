import http.cookiejar
import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as easyretail_app
import database


class EasyRetailEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = Path(tempfile.mkdtemp(prefix="er_unittest_"))
        cls.test_db = cls.tmp_dir / "easyretail.db"
        orig_db = ROOT / "easyretail.db"
        if orig_db.exists():
            shutil.copy2(orig_db, cls.test_db)
        database.DB_PATH = cls.test_db
        database.init_db()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), easyretail_app.EasyRetailHandler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    def make_client(self):
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def req(self, opener, method, path, data=None, expect_status=200):
        body = json.dumps(data).encode("utf-8") if data is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        r = urllib.request.Request(self.base + path, data=body, headers=headers, method=method)
        try:
            resp = opener.open(r, timeout=10)
            self.assertEqual(resp.status, expect_status)
            return resp.headers.get("Content-Type", ""), resp.read()
        except urllib.error.HTTPError as e:
            err_body = e.read()
            self.assertEqual(e.code, expect_status, f"{path} failed with {e.code}: {err_body.decode('utf-8', 'ignore')}")
            return e.headers.get("Content-Type", ""), err_body

    def api(self, opener, path, data=None, expect_status=200):
        _, raw = self.req(opener, "GET" if data is None else "POST", "/api/" + path, data, expect_status)
        return json.loads(raw.decode("utf-8"))

    def test_01_retail_dna_and_assets(self):
        for route in ["/", "/static/styles.css", "/static/app.js"]:
            _, raw = self.req(self.make_client(), "GET", route)
            self.assertGreater(len(raw), 100)
        cfg = self.api(self.make_client(), "config")
        biz = cfg["businesses"]
        self.assertEqual(len(biz), 10)
        self.assertIn("Electrical", biz)
        self.assertIn("Fabric", biz)
        self.assertNotIn("Clothing", biz)

    def test_02_medical_fefo_alerts_split_payment_returns_and_rename(self):
        med = self.make_client()
        self.api(med, "register", {
            "name": "Sri Lakshmi Medicals", "type": "Medical", "email": "med_test@shop.com",
            "password": "Password@123", "seed_demo": True,
        })
        self.api(med, "login", {"email": "med_test@shop.com", "password": "Password@123"})
        st = self.api(med, "state")

        # Low stock & overdue alerts should exist from demo seed
        alert_cats = {a["category"] for a in st["alerts"]}
        self.assertIn("Stock", alert_cats)
        self.assertIn("Expiry", alert_cats)
        self.assertIn("Khata", alert_cats)

        # Acknowledge & restore alert
        first_key = st["alerts"][0]["key"]
        self.api(med, "alerts/ack", {"alert_key": first_key})
        st_ack = self.api(med, "state")
        self.assertTrue(next(a for a in st_ack["alerts"] if a["key"] == first_key)["acknowledged"])
        self.api(med, "alerts/ack", {"alert_key": first_key, "unack": True})

        # Expired product sale must be blocked
        expired_prod = next(p for p in st["products"] if p["sku"] == "MED-COUG")
        err = self.api(med, "sale", {"items": [{"id": expired_prod["id"], "qty": 1}], "payment": "Cash"}, expect_status=400)
        self.assertIn("expired", err["error"].lower())

        # FEFO + Split payment + Idempotency duplicate protection
        dolo = next(p for p in st["products"] if p["sku"] == "MED-DOLO")
        cust = st["customers"][0]
        tx_id = "idem-med-001"
        sale_payload = {
            "client_tx_id": tx_id,
            "items": [{"id": dolo["id"], "qty": 10, "discount": 5}],
            "payment": "Split",
            "split_paid_amount": 100,
            "split_paid_method": "UPI",
            "customer": cust["id"],
        }
        s1 = self.api(med, "sale", sale_payload)
        self.assertEqual(s1["items"][0]["batches"][0]["batch_no"], "DL099")
        # Duplicate submit with same client_tx_id must not deduct stock again
        s_dup = self.api(med, "sale", sale_payload)
        self.assertTrue(s_dup.get("duplicate_prevented"))
        self.assertEqual(s_dup["id"], s1["id"])

        # Product ID-based stock prediction survives product rename
        self.api(med, "product", {
            "id": dolo["id"], "name": "Dolo 650mg Renamed", "sku": dolo["sku"],
            "price": dolo["price"] / 100, "cost": dolo["cost"] / 100,
            "qty": 85, "minimum": dolo["minimum"], "unit": dolo["unit"], "attrs": json.loads(dolo["attrs"]),
        })
        st_renamed = self.api(med, "state")
        top_names = [t["name"] for t in st_renamed["insights"]["analytics"]["top_products"]]
        self.assertTrue(len(top_names) > 0)

        # Over-return protection + Resellable restock
        self.api(med, "return", {
            "sale_id": s1["id"], "items": [{"id": dolo["id"], "qty": 99}],
            "condition": "Resellable", "refund_method": "Cash",
        }, expect_status=400)
        self.api(med, "return", {
            "sale_id": s1["id"], "items": [{"id": dolo["id"], "qty": 3}],
            "condition": "Resellable", "refund_method": "Credit Adjustment",
        })
        st_after_ret = self.api(med, "state")
        dolo_now = next(p for p in st_after_ret["products"] if p["id"] == dolo["id"])
        self.assertEqual(dolo_now["qty"], 88.0)

        # CSV customer statement & sales export
        ct_cust, raw_cust = self.req(med, "GET", f"/api/export?type=customer&id={cust['id']}")
        self.assertIn("text/csv", ct_cust)
        self.assertIn(cust["name"].encode("utf-8"), raw_cust)

    def test_03_electrical_and_fabric_wastage_intelligence(self):
        elx = self.make_client()
        self.api(elx, "register", {"name": "Shakti Wires", "type": "Electrical", "email": "elx@shop.com", "password": "Password@123", "seed_demo": True})
        self.api(elx, "login", {"email": "elx@shop.com", "password": "Password@123"})
        est = self.api(elx, "state")
        wire = next(p for p in est["products"] if p["sku"] == "ELX-FIN25")
        # Demo wire has 10m, 10m, 4m remnant. Selling 3.85m leaves 0.15m < 0.3m threshold -> scrap logged!
        prev = self.api(elx, "pipe-cut-preview", {"product_id": wire["id"], "length": 3.85})
        self.assertTrue(prev["ok"])
        self.assertEqual(prev["cuts"][0]["before_length"], 4.0)
        self.assertEqual(prev["cuts"][0]["new_status"], "scrap")
        self.api(elx, "sale", {"items": [{"id": wire["id"], "qty": 3.85}], "payment": "Cash"})
        est2 = self.api(elx, "state")
        self.assertGreater(est2["insights"]["wastage"]["month_scrap_value"], 0)
        chat_w = self.api(elx, "chat", {"message": "Show wastage summary", "language": "en"})
        self.assertEqual(chat_w["intent"], "wastage_summary")

        fab = self.make_client()
        self.api(fab, "register", {"name": "Kaveri Silks", "type": "Fabric", "email": "fab@shop.com", "password": "Password@123", "seed_demo": True})
        self.api(fab, "login", {"email": "fab@shop.com", "password": "Password@123"})
        fst = self.api(fab, "state")
        cot = next(p for p in fst["products"] if p["sku"] == "FAB-COT1")
        f_prev = self.api(fab, "pipe-cut-preview", {"product_id": cot["id"], "length": 2.5})
        self.assertEqual(f_prev["cuts"][0]["before_length"], 3.5)

    def test_04_cashier_rbac_and_multilingual_copilot(self):
        adm = self.make_client()
        self.api(adm, "register", {"name": "Nandi Mart", "type": "Grocery", "email": "nandi@mart.com", "password": "Password@123", "seed_demo": True})
        self.api(adm, "login", {"email": "nandi@mart.com", "password": "Password@123"})
        self.api(adm, "cashier", {"name": "Sita", "email": "sita@mart.com", "password": "Cashier@123"})

        cash = self.make_client()
        self.api(cash, "login", {"email": "sita@mart.com", "password": "Cashier@123"})
        cst = self.api(cash, "state")
        self.assertEqual(cst["role"], "Cashier")
        self.assertNotIn("cost", cst["products"][0])
        self.assertEqual(cst["expenses"], [])

        # Multilingual assistant queries as Admin
        r_hi = self.api(adm, "chat", {"message": "आज का मुनाफा कितना हुआ?", "language": "hi"})
        self.assertEqual(r_hi["language"], "hi")
        self.assertEqual(r_hi["intent"], "profit_summary")
        r_kn = self.api(adm, "chat", {"message": "ಯಾರಿಂದ ಬಾಕಿ ಹಣ ಬರಬೇಕು?", "language": "kn"})
        self.assertEqual(r_kn["language"], "kn")
        self.assertEqual(r_kn["intent"], "khata_summary")


if __name__ == "__main__":
    unittest.main(verbosity=2)
