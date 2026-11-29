import json
import math
import datetime
from typing import Any

# Retail DNA Engine — 10 adaptive retail workspaces (Clothing excluded per spec; Electrical & Fabric included)
BUSINESS_CONFIG: dict[str, dict[str, Any]] = {
    "Medical": {
        "label": "Medical / Pharmacy",
        "fields": ["batch", "expiry", "manufacturer", "schedule"],
        "default_unit": "strip",
        "units": ["strip", "piece", "box", "packet", "bottle", "ml"],
        "categories": ["Analgesics", "Antibiotics", "OTC & First Aid", "Vitamins", "Chronic Care", "Syrups"],
        "innovations": ["fefo_batches", "expiry_loss", "prescription_flag", "smart_reorder", "dead_stock", "supplier_compare"],
        "piece_label": "Batch",
        "tagline": "FEFO Batch Selection · Expiry Loss Guard · Rx Safety",
    },
    "Grocery": {
        "label": "Grocery / Supermarket",
        "fields": ["weight", "expiry", "batch"],
        "default_unit": "kg",
        "units": ["kg", "g", "litre", "ml", "packet", "piece", "box"],
        "categories": ["Staples & Grains", "Oils & Dairy", "Beverages", "Snacks", "Personal Care", "Household"],
        "innovations": ["weight_billing", "expiry_loss", "smart_reorder", "dead_stock", "supplier_compare"],
        "piece_label": "Batch",
        "tagline": "Weight-Based POS · Unit Conversion · Demand Forecasting",
    },
    "Plumbing": {
        "label": "Plumbing & Pipe Store",
        "fields": ["diameter", "material", "length", "pipe_type"],
        "default_unit": "metre",
        "units": ["metre", "foot", "piece", "box", "set"],
        "categories": ["PVC & UPVC Pipes", "CPVC Pipes", "Fittings & Elbows", "Valves & Taps", "Adhesives"],
        "innovations": ["pipe_cut", "wastage_intel", "smart_reorder", "dead_stock", "supplier_compare"],
        "piece_label": "Pipe",
        "tagline": "Individual Pipe Tracking · Best-Fit Cut · Wastage Intelligence",
    },
    "Electrical": {
        "label": "Electrical & Wires",
        "fields": ["gauge", "voltage", "roll_length", "core_type"],
        "default_unit": "metre",
        "units": ["metre", "foot", "piece", "box", "coil"],
        "categories": ["House Wires & Cables", "Switches & Sockets", "MCBs & Panels", "LED Lighting", "Conduits"],
        "innovations": ["pipe_cut", "wastage_intel", "warranty_lookup", "smart_reorder", "dead_stock", "supplier_compare"],
        "piece_label": "Wire Roll",
        "tagline": "Wire Roll Tracking · Remaining-Length POS · Wastage Guard",
    },
    "Fabric": {
        "label": "Fabric & Textile Rolls",
        "fields": ["material", "width", "gsm", "roll_length", "color"],
        "default_unit": "metre",
        "units": ["metre", "foot", "piece", "roll"],
        "categories": ["Cotton & Linen", "Silk & Ethnic", "Suiting & Shirting", "Curtains & Upholstery", "Synthetics"],
        "innovations": ["pipe_cut", "wastage_intel", "smart_reorder", "dead_stock", "supplier_compare"],
        "piece_label": "Fabric Roll",
        "tagline": "Fabric Roll Tracking · Partial-Length Cut · Leftover Reuse",
    },
    "Electronics": {
        "label": "Electronics & Appliances",
        "fields": ["model", "serial", "warranty", "voltage"],
        "default_unit": "piece",
        "units": ["piece", "box", "set"],
        "categories": ["Mobile & Accessories", "Audio & Smart", "Home Appliances", "Cables & Chargers", "Components"],
        "innovations": ["warranty_lookup", "serial_tracking", "smart_reorder", "dead_stock", "supplier_compare"],
        "piece_label": "Serial",
        "tagline": "Serial Number Tracking · Instant Warranty Lookup · Dead-Stock Guard",
    },
    "Hardware": {
        "label": "Hardware & Building Materials",
        "fields": ["dimensions", "material", "grade"],
        "default_unit": "piece",
        "units": ["piece", "kg", "g", "metre", "foot", "box", "packet"],
        "categories": ["Fasteners & Screws", "Hand Tools", "Power Tools", "Rods & Sheets", "Paints & Locks"],
        "innovations": ["pack_conversion", "pipe_cut", "wastage_intel", "warranty_lookup", "smart_reorder", "dead_stock", "supplier_compare"],
        "piece_label": "Rod / Piece",
        "tagline": "Pack-to-Piece Conversion · Length Cut · Smart Reorder",
    },
    "Cosmetics": {
        "label": "Cosmetics & Beauty",
        "fields": ["shade", "expiry", "batch", "skin_type"],
        "default_unit": "piece",
        "units": ["piece", "box", "ml", "g", "packet"],
        "categories": ["Skincare", "Lip & Cheek", "Haircare", "Fragrances", "Tools & Brushes"],
        "innovations": ["fefo_batches", "expiry_loss", "dead_stock", "smart_reorder", "supplier_compare"],
        "piece_label": "Shade Batch",
        "tagline": "Batch & Shade Variants · Expiry Loss Guard · Slow-Mover Alerts",
    },
    "Stationery": {
        "label": "Stationery & Books",
        "fields": ["pack_size", "edition", "grade"],
        "default_unit": "piece",
        "units": ["piece", "packet", "box", "set"],
        "categories": ["Notebooks & Paper", "Pens & Writing", "School Bundles", "Art Supplies", "Office Essentials"],
        "innovations": ["pack_conversion", "smart_reorder", "dead_stock", "supplier_compare"],
        "piece_label": "Pack",
        "tagline": "Pack-to-Piece Conversion · School Bundles · Seasonal Demand",
    },
    "Other": {
        "label": "Custom / General Retail",
        "fields": ["custom"],
        "default_unit": "piece",
        "units": ["piece", "box", "packet", "kg", "g", "litre", "metre", "foot"],
        "categories": ["General", "Featured", "Accessories", "Consumables"],
        "innovations": ["custom_fields", "smart_reorder", "dead_stock", "supplier_compare"],
        "piece_label": "Unit",
        "tagline": "Custom Fields · Adaptive Catalog · Smart Business Insights",
    },
}


def get_shop_fields(shop_type: str, custom_fields_json: str = "[]") -> list[str]:
    base = list(BUSINESS_CONFIG.get(shop_type, BUSINESS_CONFIG["Other"])["fields"])
    try:
        extra = json.loads(custom_fields_json or "[]")
        if isinstance(extra, list):
            for f in extra:
                clean = str(f).strip().lower().replace(" ", "_")
                if clean and clean not in base:
                    base.append(clean)
    except Exception:
        pass
    return base


def _parse_date(date_str: str | None) -> datetime.date | None:
    if not date_str:
        return None
    try:
        return datetime.date.fromisoformat(str(date_str)[:10])
    except Exception:
        return None


def analyze_expiry_and_batches(products: list[dict], batches: list[dict], today: datetime.date | None = None) -> dict:
    today = today or datetime.date.today()
    by_prod = {p["id"]: p for p in products}
    expired_items = []
    critical_items = []
    warning_items = []
    total_at_risk_value = 0
    total_expired_value = 0

    prods_with_batches = {b["product"] for b in batches if b["qty"] > 0}
    candidates = []
    for b in batches:
        if b["qty"] <= 0:
            continue
        p = by_prod.get(b["product"])
        if not p:
            continue
        candidates.append({
            "batch_id": b["id"],
            "product_id": p["id"],
            "product_name": p["name"],
            "sku": p["sku"],
            "batch_no": b["batch_no"] or "N/A",
            "expiry": b["expiry"],
            "qty": float(b["qty"]),
            "unit": p["unit"],
            "unit_cost": int(b["cost"] if b["cost"] is not None else p["cost"]),
            "selling_price": int(p["price"]),
        })

    for p in products:
        if p["id"] in prods_with_batches or p["qty"] <= 0:
            continue
        attrs = {}
        try:
            attrs = json.loads(p["attrs"] or "{}")
        except Exception:
            pass
        if attrs.get("expiry"):
            candidates.append({
                "batch_id": None,
                "product_id": p["id"],
                "product_name": p["name"],
                "sku": p["sku"],
                "batch_no": attrs.get("batch", "DEFAULT"),
                "expiry": attrs["expiry"],
                "qty": float(p["qty"]),
                "unit": p["unit"],
                "unit_cost": int(p["cost"]),
                "selling_price": int(p["price"]),
            })

    for item in candidates:
        exp_date = _parse_date(item["expiry"])
        if not exp_date:
            continue
        days_left = (exp_date - today).days
        loss_value = round(item["qty"] * item["unit_cost"])
        item["days_left"] = days_left
        item["loss_value"] = loss_value
        if days_left < 0:
            item["severity"] = "expired"
            item["recommendation"] = "Billing blocked automatically. Quarantine stock & initiate supplier return/write-off."
            expired_items.append(item)
            total_expired_value += loss_value
        elif days_left <= 7:
            item["severity"] = "critical"
            item["recommendation"] = "High loss risk! Contact supplier for return/exchange or apply clearance discount immediately."
            critical_items.append(item)
            total_at_risk_value += loss_value
        elif days_left <= 30:
            item["severity"] = "warning"
            item["recommendation"] = "Prioritise via FEFO billing and pause fresh purchase orders for this SKU."
            warning_items.append(item)
            total_at_risk_value += loss_value

    expired_items.sort(key=lambda x: x["days_left"])
    critical_items.sort(key=lambda x: x["days_left"])
    warning_items.sort(key=lambda x: x["days_left"])

    return {
        "expired": expired_items,
        "critical": critical_items,
        "warning": warning_items,
        "total_expired_value": total_expired_value,
        "total_at_risk_value": total_at_risk_value,
        "total_exposure": total_expired_value + total_at_risk_value,
    }


def plan_pipe_cut(segments: list[dict], requested_length: float, scrap_threshold: float = 0.3, piece_label: str = "Piece") -> dict:
    """
    Best-Fit Decreasing / Shortest-Suitable-Piece algorithm for physical pipe, wire roll, and fabric roll cutting.
    Selects the shortest available piece >= requested_length (preferring existing remnants) before cutting a full piece.
    """
    req = round(float(requested_length), 4)
    if req <= 0:
        return {"ok": False, "error": "Requested length must be positive"}

    usable = [
        dict(s)
        for s in segments
        if s["status"] in ("available", "remnant") and float(s["remaining_length"]) > 1e-6
    ]
    total_available = round(sum(float(s["remaining_length"]) for s in usable), 4)
    if total_available + 1e-6 < req:
        return {
            "ok": False,
            "error": f"Insufficient {piece_label.lower()} stock: need {req:g}m, only {total_available:g}m available across {len(usable)} piece(s)",
        }

    exact_or_larger = [s for s in usable if round(float(s["remaining_length"]), 4) >= req]
    if exact_or_larger:
        exact_or_larger.sort(key=lambda s: (float(s["remaining_length"]), 0 if s["status"] == "remnant" else 1, s["id"]))
        chosen = exact_or_larger[0]
        before_len = float(chosen["remaining_length"])
        after_len = round(before_len - req, 4)
        new_status = "consumed" if after_len <= 1e-6 else ("scrap" if after_len < scrap_threshold else "remnant")
        untouched_full = sum(1 for s in usable if s["status"] == "available" and s["id"] != chosen["id"])
        reason = (
            f"Best-fit {'leftover remnant' if chosen['status'] == 'remnant' else piece_label.lower()} "
            f"#{chosen['id']} ({before_len:g}m) -> cut {req:g}m, leaves {after_len:g}m ({new_status}). "
            f"{untouched_full} full {piece_label.lower()}(s) preserved untouched."
        )
        return {
            "ok": True,
            "mode": "single_segment",
            "requested_length": req,
            "cuts": [
                {
                    "segment_id": chosen["id"],
                    "before_length": before_len,
                    "cut_length": req,
                    "after_length": after_len,
                    "previous_status": chosen["status"],
                    "new_status": new_status,
                    "original_length": float(chosen["original_length"]),
                    "cost_per_unit": int(chosen.get("cost_per_unit") or 0),
                }
            ],
            "scrap_created": after_len if new_status == "scrap" else 0.0,
            "untouched_full_pipes": untouched_full,
            "recommendation": reason,
        }

    usable.sort(key=lambda s: float(s["remaining_length"]), reverse=True)
    rem_need = req
    cuts = []
    scrap_created = 0.0
    i = 0
    while rem_need > 1e-6 and i < len(usable):
        seg = usable[i]
        seg_len = float(seg["remaining_length"])
        if seg_len <= rem_need + 1e-6:
            cut_len = seg_len
            cuts.append({
                "segment_id": seg["id"],
                "before_length": seg_len,
                "cut_length": cut_len,
                "after_length": 0.0,
                "previous_status": seg["status"],
                "new_status": "consumed",
                "original_length": float(seg["original_length"]),
                "cost_per_unit": int(seg.get("cost_per_unit") or 0),
            })
            rem_need = round(rem_need - cut_len, 4)
            i += 1
        else:
            tail_candidates = [s for s in usable[i:] if float(s["remaining_length"]) >= rem_need]
            tail_candidates.sort(key=lambda s: (float(s["remaining_length"]), 0 if s["status"] == "remnant" else 1))
            chosen = tail_candidates[0]
            before_len = float(chosen["remaining_length"])
            after_len = round(before_len - rem_need, 4)
            new_status = "consumed" if after_len <= 1e-6 else ("scrap" if after_len < scrap_threshold else "remnant")
            if new_status == "scrap":
                scrap_created += after_len
            cuts.append({
                "segment_id": chosen["id"],
                "before_length": before_len,
                "cut_length": rem_need,
                "after_length": after_len,
                "previous_status": chosen["status"],
                "new_status": new_status,
                "original_length": float(chosen["original_length"]),
                "cost_per_unit": int(chosen.get("cost_per_unit") or 0),
            })
            rem_need = 0.0
            break

    return {
        "ok": True,
        "mode": "multi_segment",
        "requested_length": req,
        "cuts": cuts,
        "scrap_created": round(scrap_created, 4),
        "untouched_full_pipes": 0,
        "recommendation": f"Split across {len(cuts)} {piece_label.lower()}(s) using available remnants first to minimise waste.",
    }


def analyze_wastage(products: list[dict], segments: list[dict], wastage_logs: list[dict], scrap_threshold: float = 0.3) -> dict:
    by_prod = {p["id"]: p for p in products}
    month_prefix = datetime.date.today().isoformat()[:7]
    total_scrap_length = 0.0
    total_scrap_value = 0
    month_scrap_length = 0.0
    month_scrap_value = 0

    for w in wastage_logs:
        wl = float(w.get("wasted_length") or 0)
        cv = int(w.get("cost_value") or 0)
        total_scrap_length += wl
        total_scrap_value += cv
        if (w.get("created_at") or "").startswith(month_prefix):
            month_scrap_length += wl
            month_scrap_value += cv

    reusable_remnants = []
    scrap_pieces = []
    full_pieces = 0
    reusable_value = 0
    for s in segments:
        p = by_prod.get(s["product"])
        if not p:
            continue
        ucost = int(s.get("cost_per_unit") or p["cost"] or 0)
        rem = float(s.get("remaining_length") or 0)
        if s["status"] == "available":
            full_pieces += 1
        elif s["status"] == "remnant":
            val = round(rem * ucost)
            reusable_value += val
            reusable_remnants.append({
                "segment_id": s["id"],
                "product_id": p["id"],
                "product_name": p["name"],
                "unit": p["unit"],
                "remaining_length": rem,
                "original_length": float(s["original_length"]),
                "value": val,
            })
        elif s["status"] == "scrap":
            scrap_pieces.append({
                "segment_id": s["id"],
                "product_id": p["id"],
                "product_name": p["name"],
                "unit": p["unit"],
                "wasted_length": rem,
                "value": round(rem * ucost),
            })

    return {
        "scrap_threshold": scrap_threshold,
        "full_pieces_count": full_pieces,
        "reusable_remnants": reusable_remnants,
        "reusable_value": reusable_value,
        "scrap_pieces": scrap_pieces,
        "total_scrap_length": round(total_scrap_length, 3),
        "total_scrap_value": total_scrap_value,
        "month_scrap_length": round(month_scrap_length, 3),
        "month_scrap_value": month_scrap_value,
        "recent_logs": wastage_logs[:25],
    }


def analyze_reorder_and_dead_stock(
    products: list[dict],
    sales: list[dict],
    sale_items: list[dict] | None = None,
    today: datetime.date | None = None,
) -> dict:
    today = today or datetime.date.today()
    sale_by_id = {s["id"]: s for s in sales}
    sold_7d: dict[int, float] = {}
    sold_30d: dict[int, float] = {}
    sold_90d: dict[int, float] = {}
    last_sold_date: dict[int, str] = {}

    if sale_items:
        for si in sale_items:
            s = sale_by_id.get(si["sale_id"])
            if not s or s.get("status") == "Cancelled":
                continue
            s_date = _parse_date(s.get("created"))
            if not s_date:
                continue
            age_days = (today - s_date).days
            pid = int(si["product_id"])
            q = float(si["qty"] or 0)
            if age_days <= 7:
                sold_7d[pid] = sold_7d.get(pid, 0.0) + q
            if age_days <= 30:
                sold_30d[pid] = sold_30d.get(pid, 0.0) + q
            if age_days <= 90:
                sold_90d[pid] = sold_90d.get(pid, 0.0) + q
            prev = last_sold_date.get(pid)
            if not prev or s["created"][:10] > prev:
                last_sold_date[pid] = s["created"][:10]
    else:
        for s in sales:
            if s.get("status") == "Cancelled":
                continue
            s_date = _parse_date(s.get("created"))
            if not s_date:
                continue
            age_days = (today - s_date).days
            try:
                items = json.loads(s["items"] or "[]")
            except Exception:
                items = []
            for it in items:
                pid = it.get("id")
                if pid is None:
                    continue
                q = float(it.get("qty", 0))
                if age_days <= 7:
                    sold_7d[pid] = sold_7d.get(pid, 0.0) + q
                if age_days <= 30:
                    sold_30d[pid] = sold_30d.get(pid, 0.0) + q
                if age_days <= 90:
                    sold_90d[pid] = sold_90d.get(pid, 0.0) + q
                prev = last_sold_date.get(pid)
                if not prev or s["created"][:10] > prev:
                    last_sold_date[pid] = s["created"][:10]

    reorder_list = []
    dead_stock_list = []
    overstock_list = []
    fast_movers = []
    slow_movers = []
    total_reorder_budget = 0
    total_capital_blocked = 0

    for p in products:
        pid = p["id"]
        q = float(p["qty"])
        minimum = float(p["minimum"] or 0)
        lead_time = int(p.get("lead_time_days") or 3)
        q7 = sold_7d.get(pid, 0.0)
        q30 = sold_30d.get(pid, 0.0)
        q90 = sold_90d.get(pid, 0.0)

        ads = (q7 / 7.0) if q7 > 0 else (q30 / 30.0)
        days_left = round(q / ads, 1) if ads > 0 else None
        stockout_date = (today + datetime.timedelta(days=int(round(days_left)))).isoformat() if days_left is not None else None
        safety_stock = max(minimum, round(ads * max(2, lead_time), 1))

        if ads >= 2.0:
            fast_movers.append({"product_id": pid, "name": p["name"], "sku": p["sku"], "daily_demand": round(ads, 2), "qty": q, "unit": p["unit"]})
        elif q > 0 and ads < 0.2:
            slow_movers.append({"product_id": pid, "name": p["name"], "sku": p["sku"], "daily_demand": round(ads, 2), "qty": q, "unit": p["unit"]})

        needs_reorder = q <= minimum or (days_left is not None and days_left <= lead_time + 3)
        if needs_reorder:
            target_days = lead_time + 7
            target_stock = max(minimum * 2, target_days * ads) if ads > 0 else max(minimum * 2, 10.0)
            rec_qty = max(1, math.ceil(target_stock - q))
            if p["unit"] in ("piece", "box", "packet", "strip", "bottle", "set", "roll", "coil"):
                rec_qty = int(rec_qty)
            est_cost = round(rec_qty * int(p["cost"]))
            total_reorder_budget += est_cost
            urgency = "Critical" if (q <= 0 or (days_left is not None and days_left <= lead_time)) else "Reorder Soon"
            reorder_list.append({
                "product_id": pid,
                "name": p["name"],
                "sku": p["sku"],
                "unit": p["unit"],
                "current_qty": q,
                "minimum": minimum,
                "safety_stock": safety_stock,
                "avg_daily_sales": round(ads, 2),
                "days_left": days_left,
                "stockout_date": stockout_date,
                "lead_time_days": lead_time,
                "recommended_qty": rec_qty,
                "unit_cost": int(p["cost"]),
                "estimated_cost": est_cost,
                "urgency": urgency,
                "reason": (
                    f"Stock lasts ~{days_left}d (est. out {stockout_date}) vs {lead_time}d lead time"
                    if days_left is not None
                    else f"At/below minimum ({q:g} <= {minimum:g})"
                ),
            })

        if days_left is not None and days_left > 60 and q > minimum * 3:
            overstock_list.append({
                "product_id": pid,
                "name": p["name"],
                "qty": q,
                "unit": p["unit"],
                "days_left": days_left,
                "excess_value": round((q - (ads * 30)) * int(p["cost"])),
            })

        created_date = _parse_date(p.get("created_at"))
        age = (today - created_date).days if created_date else 30
        if q > 0 and q30 == 0 and (age >= 14 or q > max(minimum * 2, 5)):
            blocked = round(q * int(p["cost"]))
            total_capital_blocked += blocked
            sell_through = round((q90 / (q + q90)) * 100, 1) if (q + q90) > 0 else 0.0
            dead_stock_list.append({
                "product_id": pid,
                "name": p["name"],
                "sku": p["sku"],
                "qty": q,
                "unit": p["unit"],
                "capital_blocked": blocked,
                "sell_through_pct": sell_through,
                "last_sold": last_sold_date.get(pid, "Never"),
                "recommendation": "Run 10–15% bundle offer, check supplier return, and pause restocking.",
            })

    reorder_list.sort(key=lambda x: (0 if x["urgency"] == "Critical" else 1, x["days_left"] if x["days_left"] is not None else 999))
    dead_stock_list.sort(key=lambda x: x["capital_blocked"], reverse=True)
    fast_movers.sort(key=lambda x: x["daily_demand"], reverse=True)

    return {
        "reorder": reorder_list,
        "dead_stock": dead_stock_list,
        "overstock": overstock_list,
        "fast_movers": fast_movers[:6],
        "slow_movers": slow_movers[:6],
        "total_reorder_budget": total_reorder_budget,
        "total_capital_blocked": total_capital_blocked,
    }


def analyze_supplier_comparison(products: list[dict], suppliers: list[dict], quotes: list[dict]) -> list[dict]:
    by_prod = {p["id"]: p for p in products}
    by_sup = {s["id"]: s for s in suppliers}
    grouped: dict[int, list[dict]] = {}
    for q in quotes:
        grouped.setdefault(q["product"], []).append(q)

    comparisons = []
    for pid, qlist in grouped.items():
        p = by_prod.get(pid)
        if not p or len(qlist) < 1:
            continue
        enriched = []
        for q in qlist:
            sup = by_sup.get(q["supplier_id"])
            if not sup:
                continue
            enriched.append({
                "quote_id": q["id"],
                "supplier_id": sup["id"],
                "supplier_name": sup["name"],
                "supplier_phone": sup["phone"],
                "unit_price": int(q["unit_price"]),
                "lead_time_days": int(q["lead_time_days"]),
                "min_order_qty": float(q["min_order_qty"]),
                "cost_100_units": int(q["unit_price"]) * 100,
            })
        if not enriched:
            continue
        enriched.sort(key=lambda x: (x["unit_price"], x["lead_time_days"]))
        best = enriched[0]
        highest = enriched[-1]
        savings_per_unit = highest["unit_price"] - best["unit_price"]
        comparisons.append({
            "product_id": pid,
            "product_name": p["name"],
            "sku": p["sku"],
            "unit": p["unit"],
            "current_cost": int(p["cost"]),
            "best_supplier": best["supplier_name"],
            "best_supplier_id": best["supplier_id"],
            "best_unit_price": best["unit_price"],
            "savings_per_unit": savings_per_unit,
            "savings_100_units": savings_per_unit * 100,
            "quotes": enriched,
        })
    comparisons.sort(key=lambda x: x["savings_100_units"], reverse=True)
    return comparisons


def build_alerts_feed(
    shop_type: str,
    products: list[dict],
    customers: list[dict],
    expiry_rep: dict,
    stock_rep: dict,
    wastage_rep: dict,
    acked_keys: set[str],
    is_admin: bool,
    today: datetime.date | None = None,
) -> list[dict]:
    today = today or datetime.date.today()
    today_str = today.isoformat()
    alerts: list[dict] = []

    def push(key: str, category: str, severity: str, title: str, detail: str, action_page: str, action_label: str, meta: dict | None = None):
        alerts.append({
            "key": key,
            "category": category,
            "severity": severity,
            "title": title,
            "detail": detail,
            "action_page": action_page,
            "action_label": action_label,
            "acknowledged": key in acked_keys,
            "meta": meta or {},
        })

    # 1. Expired & Critical Expiry Alerts
    for x in expiry_rep.get("expired", []):
        push(
            f"exp_dead_{x['product_id']}_{x['batch_no']}",
            "Expiry",
            "critical",
            f"EXPIRED: {x['product_name']} (Batch {x['batch_no']})",
            f"Expired {abs(x['days_left'])}d ago · {x['qty']:g} {x['unit']} blocked from billing" + (f" · Loss ₹{x['loss_value']/100:,.2f}" if is_admin else ""),
            "Smart Insights",
            "Inspect Expiry Risk",
        )
    for x in expiry_rep.get("critical", []):
        push(
            f"exp_crit_{x['product_id']}_{x['batch_no']}",
            "Expiry",
            "critical",
            f"Expiring in {x['days_left']}d: {x['product_name']}",
            f"Batch {x['batch_no']} ({x['qty']:g} {x['unit']}) · " + (f"Capital at risk ₹{x['loss_value']/100:,.2f}" if is_admin else "Prioritise via FEFO"),
            "Smart Insights",
            "Manage FEFO",
        )
    for x in expiry_rep.get("warning", []):
        push(
            f"exp_warn_{x['product_id']}_{x['batch_no']}",
            "Expiry",
            "warning",
            f"Expiring soon ({x['days_left']}d): {x['product_name']}",
            f"Batch {x['batch_no']} · {x['qty']:g} {x['unit']} remaining",
            "Inventory",
            "View Batches",
        )

    # 2. Stockout & Low-Stock Reorder Alerts
    for r in stock_rep.get("reorder", []):
        sev = "critical" if r["urgency"] == "Critical" else "warning"
        push(
            f"stk_{r['product_id']}",
            "Stock",
            sev,
            f"{'Out / Critical' if sev == 'critical' else 'Low Stock'}: {r['name']}",
            f"{r['current_qty']:g} {r['unit']} left · Recommended order: {r['recommended_qty']} {r['unit']} ({r['reason']})",
            "Suppliers" if is_admin else "Billing",
            "Draft PO" if is_admin else "View POS",
            {"product_id": r["product_id"], "recommended_qty": r["recommended_qty"]},
        )

    # 3. Overdue Digital Khata & Credit Limit Alerts (Admin)
    if is_admin:
        for c in customers:
            bal = int(c.get("balance") or 0)
            if bal <= 0:
                continue
            due = (c.get("due_date") or "").strip()
            limit = int(c.get("credit_limit") or 5000000)
            if due and due < today_str:
                overdue_days = (today - datetime.date.fromisoformat(due[:10])).days
                push(
                    f"khata_overdue_{c['id']}_{due}",
                    "Khata",
                    "critical",
                    f"Overdue Payment ({overdue_days}d): {c['name']}",
                    f"₹{bal/100:,.2f} overdue since {due} · Phone {c.get('phone') or 'N/A'}",
                    "Digital Khata",
                    "Send Reminder",
                    {"customer_id": c["id"]},
                )
            elif limit > 0 and bal >= limit * 0.8:
                push(
                    f"khata_limit_{c['id']}",
                    "Khata",
                    "warning",
                    f"Credit Limit Near Max: {c['name']}",
                    f"Balance ₹{bal/100:,.2f} / Limit ₹{limit/100:,.2f}",
                    "Digital Khata",
                    "Open Khata",
                    {"customer_id": c["id"]},
                )

    # 4. Wastage & Remnant Alerts (Plumbing, Electrical, Fabric, Hardware)
    if is_admin and shop_type in ("Plumbing", "Electrical", "Fabric", "Hardware"):
        if wastage_rep.get("month_scrap_value", 0) > 0:
            push(
                f"waste_month_{today_str[:7]}",
                "Wastage",
                "warning",
                f"Monthly Material Scrap: {wastage_rep['month_scrap_length']:g}m",
                f"Wastage cost this month: ₹{wastage_rep['month_scrap_value']/100:,.2f}. Review cutting plans to reuse remnants.",
                "Wastage Intelligence",
                "Open Wastage",
            )
        if wastage_rep.get("reusable_remnants"):
            cnt = len(wastage_rep["reusable_remnants"])
            push(
                f"remnants_active_{cnt}",
                "Wastage",
                "info",
                f"{cnt} Reusable Leftover Piece(s) Ready",
                f"Worth ₹{wastage_rep['reusable_value']/100:,.2f} — EasyRetail automatically prioritises these before cutting full stock.",
                "Wastage Intelligence",
                "View Remnants",
            )

    # 5. Dead Stock & Overstock (Admin)
    if is_admin:
        for d in stock_rep.get("dead_stock", [])[:5]:
            push(
                f"dead_{d['product_id']}",
                "Dead Stock",
                "info",
                f"Slow / Dead Stock: {d['name']}",
                f"{d['qty']:g} {d['unit']} unsold · Capital tied up: ₹{d['capital_blocked']/100:,.2f}",
                "Smart Insights",
                "Inspect Dead Stock",
            )
        for o in stock_rep.get("overstock", [])[:3]:
            push(
                f"over_{o['product_id']}",
                "Overstock",
                "info",
                f"Overstocked: {o['name']}",
                f"~{o['days_left']} days of supply on hand — pause reordering",
                "Smart Insights",
                "Review Stock",
            )

    sev_rank = {"critical": 0, "warning": 1, "info": 2}
    alerts.sort(key=lambda a: (1 if a["acknowledged"] else 0, sev_rank.get(a["severity"], 9)))
    return alerts


def compute_business_health_score(
    products: list[dict],
    sales: list[dict],
    customers: list[dict],
    expenses: list[dict],
    expiry_report: dict,
    stock_report: dict,
) -> dict:
    total_p = max(1, len(products))
    low_count = sum(1 for p in products if p["qty"] <= p["minimum"])
    stock_score = round(max(0.0, 25.0 * (1.0 - (low_count / total_p))))

    inv_value = sum(max(0.0, float(p["qty"])) * int(p["cost"]) for p in products)
    exposure = expiry_report.get("total_exposure", 0)
    if inv_value <= 0:
        expiry_score = 25
    else:
        ratio = min(1.0, exposure / inv_value)
        expiry_score = round(25.0 * (1.0 - ratio))

    rev = sum(int(s["total"]) for s in sales if s.get("status") != "Cancelled")
    cost = sum(int(s["cost"]) for s in sales if s.get("status") != "Cancelled")
    exp = sum(int(e["amount"]) for e in expenses)
    net_profit = rev - cost - exp
    if rev <= 0:
        profit_score = 15
    else:
        margin = net_profit / rev
        profit_score = round(max(0.0, min(25.0, (margin / 0.25) * 25.0)))

    outstanding = sum(int(c["balance"]) for c in customers)
    blocked = stock_report.get("total_capital_blocked", 0)
    denom = max(1.0, inv_value + rev)
    drag = min(1.0, (outstanding + blocked) / denom)
    efficiency_score = round(25.0 * (1.0 - 0.7 * drag))

    total_score = max(0, min(100, stock_score + expiry_score + profit_score + efficiency_score))
    grade = "Excellent" if total_score >= 85 else ("Good" if total_score >= 70 else ("Fair" if total_score >= 50 else "Needs Attention"))

    tips = []
    if low_count > 0:
        tips.append(f"Restock {low_count} low-stock SKU(s) using Smart Stock predictions.")
    if expiry_report.get("expired") or expiry_report.get("critical"):
        tips.append("Clear or return expiring/expired batches to recover blocked value.")
    if outstanding > 0:
        tips.append("Follow up on Digital Khata pending dues to boost cashflow.")
    if blocked > 0:
        tips.append("Run clearance discounts on slow-moving dead stock.")
    if not tips:
        tips.append("Operations look healthy! Keep recording daily sales and supplier quotes.")

    return {
        "score": total_score,
        "grade": grade,
        "breakdown": {
            "stock_health": {"score": stock_score, "max": 25},
            "expiry_hygiene": {"score": expiry_score, "max": 25},
            "profit_margin": {"score": profit_score, "max": 25},
            "capital_efficiency": {"score": efficiency_score, "max": 25},
        },
        "tips": tips,
    }
