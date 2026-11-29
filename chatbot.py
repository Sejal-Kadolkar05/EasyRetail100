import re
import json
import datetime
from typing import Any
from smart_engine import (
    BUSINESS_CONFIG,
    analyze_expiry_and_batches,
    analyze_reorder_and_dead_stock,
    analyze_supplier_comparison,
    analyze_wastage,
    compute_business_health_score,
    plan_pipe_cut,
)


def fmt_rs(paise: int | float) -> str:
    return f"₹{(float(paise or 0) / 100.0):,.2f}"


def detect_language(text: str, preferred: str = "en") -> str:
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        return "hi"
    if any("\u0c80" <= ch <= "\u0cff" for ch in text):
        return "kn"
    low = text.lower()
    if any(w in low for w in ("munafa", "kitna", "khata", "udhaar", "dawai", "becha", "aaj ka", "kya")):
        return "hi" if preferred == "en" else preferred
    if any(w in low for w in ("laabha", "eshtu", "yaaru", "baki", "indina", "hege")):
        return "kn" if preferred == "en" else preferred
    return preferred if preferred in ("en", "hi", "kn") else "en"


def _t(lang: str, en: str, hi: str, kn: str) -> str:
    return {"en": en, "hi": hi, "kn": kn}.get(lang, en)


def process_chat_query(
    message: str,
    language: str,
    user: dict,
    shop: dict,
    products: list[dict],
    sales: list[dict],
    sale_items: list[dict],
    customers: list[dict],
    suppliers: list[dict],
    expenses: list[dict],
    batches: list[dict],
    pipe_segments: list[dict],
    wastage_logs: list[dict],
    quotes: list[dict],
    warranties: list[dict],
) -> dict[str, Any]:
    text = (message or "").strip()
    lang = detect_language(text, language)
    low = text.lower()
    is_admin = user["role"] == "Admin"
    today = datetime.date.today()
    today_str = today.isoformat()
    piece_label = BUSINESS_CONFIG.get(shop["type"], BUSINESS_CONFIG["Other"]).get("piece_label", "Piece")

    expiry_rep = analyze_expiry_and_batches(products, batches, today)
    stock_rep = analyze_reorder_and_dead_stock(products, sales, sale_items, today)
    wastage_rep = analyze_wastage(products, pipe_segments, wastage_logs, float(shop.get("scrap_threshold") or 0.3))
    sup_comp = analyze_supplier_comparison(products, suppliers, quotes)
    health = compute_business_health_score(products, sales, customers, expenses, expiry_rep, stock_rep)

    def match_product() -> dict | None:
        best = None
        best_score = 0
        tokens = set(re.findall(r"[a-z0-9]+", low))
        for p in products:
            pname = p["name"].lower()
            psku = p["sku"].lower()
            if psku in low or pname in low:
                return p
            p_tokens = set(re.findall(r"[a-z0-9]+", pname))
            overlap = len(tokens & p_tokens)
            if overlap > best_score:
                best_score = overlap
                best = p
        return best if best_score > 0 else None

    # 1. Add to POS cart
    add_match = re.search(r"\b(?:add|bill|sell)\s+(\d+(?:\.\d+)?)\s+(?:x\s+)?(.+?)(?:\s+to\s+(?:cart|bill))?$", low)
    if add_match:
        qty_val = float(add_match.group(1))
        target_p = match_product()
        if target_p:
            if target_p["qty"] < qty_val:
                return {
                    "reply": _t(
                        lang,
                        f"Cannot add {qty_val:g} {target_p['unit']} of {target_p['name']} — only {target_p['qty']:g} {target_p['unit']} in stock.",
                        f"{target_p['name']} के {qty_val:g} {target_p['unit']} बिल में नहीं जोड़ सकते — केवल {target_p['qty']:g} स्टॉक में है।",
                        f"{target_p['name']} ನ {qty_val:g} {target_p['unit']} ಸೇರಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ — ಸ್ಟಾಕ್‌ನಲ್ಲಿ {target_p['qty']:g} ಮಾತ್ರ ಇದೆ.",
                    ),
                    "language": lang,
                    "intent": "cart_add_failed",
                    "cards": [],
                    "suggestions": ["Open Alerts", "Which products should I reorder?"],
                }
            return {
                "reply": _t(
                    lang,
                    f"Added {qty_val:g} {target_p['unit']} of **{target_p['name']}** ({fmt_rs(target_p['price'])}/{target_p['unit']}) to your active POS bill.",
                    f"**{target_p['name']}** की {qty_val:g} {target_p['unit']} ({fmt_rs(target_p['price'])}) आपके POS बिल में जोड़ दी गई है।",
                    f"**{target_p['name']}** ನ {qty_val:g} {target_p['unit']} ({fmt_rs(target_p['price'])}) ನಿಮ್ಮ POS ಬಿಲ್‌ಗೆ ಸೇರಿಸಲಾಗಿದೆ.",
                ),
                "language": lang,
                "intent": "cart_add",
                "action": {"type": "add_to_cart", "product_id": target_p["id"], "qty": qty_val, "navigate": "Billing"},
                "cards": [
                    {
                        "title": target_p["name"],
                        "metric": fmt_rs(round(target_p["price"] * qty_val)),
                        "subtitle": f"SKU: {target_p['sku']} · Stock: {target_p['qty']:g} {target_p['unit']}",
                    }
                ],
                "suggestions": ["Open Billing", "Today's profit", "Check low stock"],
            }

    # 2. Wastage Summary Query
    if any(k in low for k in ("wastage", "waste", "scrap", "leftover", "बर्बादी", "ವ್ಯರ್ಥ")):
        if not is_admin:
            return {"reply": "Wastage value reports are restricted to Admin.", "language": lang, "intent": "rbac_restricted", "cards": [], "suggestions": ["Open Billing"]}
        return {
            "reply": _t(
                lang,
                f"**Wastage Intelligence Summary:**\n- Monthly Scrap: **{wastage_rep['month_scrap_length']:g}m** (Loss {fmt_rs(wastage_rep['month_scrap_value'])})\n- Reusable Leftovers Ready: **{len(wastage_rep['reusable_remnants'])} piece(s)** worth **{fmt_rs(wastage_rep['reusable_value'])}**",
                f"**वेस्टेज रिपोर्ट:**\n- इस महीने का स्क्रैप: **{wastage_rep['month_scrap_length']:g}m** (नुकसान {fmt_rs(wastage_rep['month_scrap_value'])})\n- दोबारा इस्तेमाल योग्य टुकड़े: **{len(wastage_rep['reusable_remnants'])}** ({fmt_rs(wastage_rep['reusable_value'])})",
                f"**ವ್ಯರ್ಥ ವರದಿ:**\n- ಈ ತಿಂಗಳ ಸ್ಕ್ರ್ಯಾಪ್: **{wastage_rep['month_scrap_length']:g}m** (ನಷ್ಟ {fmt_rs(wastage_rep['month_scrap_value'])})\n- ಮರುಬಳಕೆ ತುಂಡುಗಳು: **{len(wastage_rep['reusable_remnants'])}** ({fmt_rs(wastage_rep['reusable_value'])})",
            ),
            "language": lang,
            "intent": "wastage_summary",
            "cards": [
                {"title": "Month Scrap", "metric": f"{wastage_rep['month_scrap_length']:g}m", "subtitle": fmt_rs(wastage_rep["month_scrap_value"])},
                {"title": "Reusable Remnants", "metric": str(len(wastage_rep["reusable_remnants"])), "subtitle": fmt_rs(wastage_rep["reusable_value"])},
            ],
            "action": {"type": "navigate", "navigate": "Wastage Intelligence"},
            "suggestions": ["Open Wastage Intelligence", "Cut 2m piece"],
        }

    # 3. Pipe / Wire / Fabric Best-Fit Cutting Optimization Query
    if any(k in low for k in ("pipe", "wire", "fabric", "cloth", "roll", "cut", "segment", "remnant", "पाइप", "ಪೈಪ್")) or re.search(r"\b\d+(?:\.\d+)?\s*(?:m|metre|meter|ft|foot)\b", low):
        len_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|metre|meter|metres|meters|ft|foot)?\b", low)
        pipe_products = [p for p in products if p["unit"] in ("metre", "foot")]
        scored_pipes = []
        tokens = set(re.findall(r"[a-z0-9]+", low))
        for pp in pipe_products:
            pname = pp["name"].lower()
            psku = pp["sku"].lower()
            if psku in low or pname in low:
                scored_pipes.append((100, pp))
            else:
                ov = len(tokens & set(re.findall(r"[a-z0-9]+", pname)))
                has_rem = 1 if any(s["product"] == pp["id"] and s["status"] == "remnant" for s in pipe_segments) else 0
                scored_pipes.append((ov * 10 + has_rem, pp))
        scored_pipes.sort(key=lambda x: x[0], reverse=True)
        target_p = scored_pipes[0][1] if scored_pipes else None

        if target_p:
            segs = [s for s in pipe_segments if s["product"] == target_p["id"] and s["status"] in ("available", "remnant")]
            if len_match:
                req_len = float(len_match.group(1))
                plan = plan_pipe_cut(segs, req_len, float(shop.get("scrap_threshold") or 0.3), piece_label)
                if plan["ok"]:
                    cuts_desc = ", ".join(
                        f"#{c['segment_id']} ({c['before_length']:g}m -> cut {c['cut_length']:g}m, left {c['after_length']:g}m)"
                        for c in plan["cuts"]
                    )
                    return {
                        "reply": _t(
                            lang,
                            f"**Best-Fit Cut Recommendation for {target_p['name']} ({req_len:g}m):**\n{plan['recommendation']}\nPlan: {cuts_desc}",
                            f"**{target_p['name']} ({req_len:g}m) के लिए कट सलाह:**\n{plan['recommendation']}\nप्लान: {cuts_desc}",
                            f"**{target_p['name']} ({req_len:g}m) ಕಟ್ ಸಲಹೆ:**\n{plan['recommendation']}\nಯೋಜನೆ: {cuts_desc}",
                        ),
                        "language": lang,
                        "intent": "pipe_cut",
                        "cards": [
                            {"title": f"Cut Plan ({req_len:g}m)", "metric": f"{plan['untouched_full_pipes']} untouched", "subtitle": cuts_desc}
                        ],
                        "action": {"type": "navigate", "navigate": "Wastage Intelligence"},
                        "suggestions": ["Open Wastage Intelligence", "Open Billing"],
                    }
                return {"reply": plan["error"], "language": lang, "intent": "pipe_cut_error", "cards": [], "suggestions": ["Open Inventory"]}

    # 4. Warranty Lookup
    if any(k in low for k in ("warranty", "serial", "garanty", "guarantee", "वारंटी", "ವಾರಂಟಿ")):
        phone_m = re.search(r"\b(\d{7,12})\b", low)
        found = []
        if phone_m:
            q = phone_m.group(1)
            found = [w for w in warranties if q in (w.get("customer_phone") or "") or q in (w.get("serial_no") or "").lower()]
        if not found:
            words = [w for w in re.findall(r"[a-z0-9-]+", low) if len(w) >= 4 and w not in ("warranty", "check", "serial", "number", "lookup")]
            for w in warranties:
                hay = f"{w.get('serial_no','')} {w.get('customer_name','')} {w.get('customer_phone','')}".lower()
                if any(tok in hay for tok in words):
                    found.append(w)
        show_list = found if found else warranties[:5]
        if not show_list:
            return {
                "reply": "No warranty records yet. Record a sale with a serial number in Billing to track warranties automatically.",
                "language": lang, "intent": "warranty_empty", "cards": [],
                "action": {"type": "navigate", "navigate": "Billing"},
                "suggestions": ["Open Billing", "Business health score"],
            }
        cards = []
        for w in show_list[:4]:
            exp = datetime.date.fromisoformat(w["expiry_date"][:10]) if w.get("expiry_date") else today
            days_left = (exp - today).days
            cards.append({
                "title": f"{w.get('serial_no') or 'Invoice #' + str(w['sale_id'])}",
                "metric": f"{max(0, days_left)}d left" if days_left >= 0 else "Expired",
                "subtitle": f"{w.get('customer_name') or 'Customer'} · {w.get('customer_phone') or ''} · Exp {w.get('expiry_date','')}",
            })
        return {
            "reply": f"Found {len(show_list)} warranty record(s):",
            "language": lang, "intent": "warranty_lookup", "cards": cards,
            "suggestions": ["Today's sales", "Dead stock report"],
        }

    # 5. Expiry & Batch Risk
    if any(k in low for k in ("expir", "batch", "fefo", "medicine", "loss", "एक्सपायरी", "दवा", "ಅವಧಿ")):
        exp_cnt = len(expiry_rep["expired"])
        crit_cnt = len(expiry_rep["critical"])
        warn_cnt = len(expiry_rep["warning"])
        exposure = expiry_rep["total_exposure"]
        if exp_cnt + crit_cnt + warn_cnt == 0:
            reply = _t(lang, "Zero expired or near-expiry batches within the next 30 days.", "अगले 30 दिनों में कोई बैच एक्सपायर नहीं हो रहा है।", "ಮುಂದಿನ 30 ದಿನಗಳಲ್ಲಿ ಯಾವುದೇ ಬ್ಯಾಚ್ ಅವಧಿ ಮುಗಿಯುವುದಿಲ್ಲ.")
        else:
            top = (expiry_rep["expired"] + expiry_rep["critical"] + expiry_rep["warning"])[:4]
            lines = [f"- **{x['product_name']}** (Batch {x['batch_no']}): {x['days_left']}d · Risk {fmt_rs(x['loss_value'])}" for x in top]
            reply = _t(
                lang,
                f"**Expiry Risk Summary:** {exp_cnt} expired, {crit_cnt} critical (<=7d), {warn_cnt} warning (<=30d).\nTotal capital at risk: **{fmt_rs(exposure)}**\n" + "\n".join(lines),
                f"**एक्सपायरी जोखिम:** {exp_cnt} एक्सपायर, {crit_cnt} क्रिटिकल (<=7 दिन), {warn_cnt} चेतावनी।\nकुल जोखिम: **{fmt_rs(exposure)}**\n" + "\n".join(lines),
                f"**ಅವಧಿ ಮೀರುವ ಅಪಾಯ:** {exp_cnt} ಅವಧಿ ಮೀರಿದೆ, {crit_cnt} ತುರ್ತು.\nಒಟ್ಟು ಅಪಾಯ: **{fmt_rs(exposure)}**\n" + "\n".join(lines),
            )
        return {
            "reply": reply, "language": lang, "intent": "expiry_risk",
            "cards": [
                {"title": "Expired Stock", "metric": str(exp_cnt), "subtitle": fmt_rs(expiry_rep["total_expired_value"])},
                {"title": "At Risk (<=30d)", "metric": str(crit_cnt + warn_cnt), "subtitle": fmt_rs(expiry_rep["total_at_risk_value"])},
            ],
            "action": {"type": "navigate", "navigate": "Alerts"},
            "suggestions": ["Open Alerts", "Which products should I reorder?"],
        }

    # 6. Smart Reorder & Low Stock Alerts
    if any(k in low for k in ("alert", "reorder", "low stock", "purchase", "buy", "order", "shortage", "खरीद", "कम स्टॉक", "ಸ್ಟಾಕ್ ಕಡಿಮೆ", "ಎಚ್ಚರಿಕೆ")):
        reorders = stock_rep["reorder"]
        if not reorders:
            reply = _t(lang, "All products are comfortably stocked! No urgent low-stock alerts today.", "सभी प्रोडक्ट्स का स्टॉक पर्याप्त है!", "ಎಲ್ಲಾ ಉತ್ಪನ್ನಗಳ ಸ್ಟಾಕ್ ಸಾಕಷ್ಟಿದೆ!")
        else:
            lines = [f"- **{r['name']}**: {r['current_qty']:g} {r['unit']} left -> Order **{r['recommended_qty']} {r['unit']}**" + (f" (~{fmt_rs(r['estimated_cost'])})" if is_admin else "") for r in reorders[:5]]
            budget_note = f" Est. budget **{fmt_rs(stock_rep['total_reorder_budget'])}**" if is_admin else ""
            reply = _t(
                lang,
                f"**Low-Stock & Smart Reorder Plan ({len(reorders)} SKU(s)):**{budget_note}\n" + "\n".join(lines),
                f"**स्मार्ट रीऑर्डर प्लान ({len(reorders)} प्रोडक्ट):**{budget_note}\n" + "\n".join(lines),
                f"**ಸ್ಮಾರ್ಟ್ ರೀಆರ್ಡರ್ ಯೋಜನೆ ({len(reorders)} ಉತ್ಪನ್ನಗಳು):**{budget_note}\n" + "\n".join(lines),
            )
        return {
            "reply": reply, "language": lang, "intent": "smart_reorder",
            "cards": [{"title": r["name"], "metric": f"Order {r['recommended_qty']} {r['unit']}", "subtitle": r["reason"]} for r in reorders[:4]],
            "action": {"type": "navigate", "navigate": "Alerts"},
            "suggestions": ["Open Alerts", "Open Smart Stock"],
        }

    # 7. Dead Stock
    if any(k in low for k in ("dead", "slow", "unsold", "stuck", "blocked", "फंसा", "बिका नहीं", "ಮಾರಾಟವಾಗದ")):
        if not is_admin:
            return {"reply": "Dead-stock valuation is restricted to Admin accounts.", "language": lang, "intent": "rbac_restricted", "cards": [], "suggestions": ["Check low stock"]}
        ds = stock_rep["dead_stock"]
        reply = (
            "No dead stock detected! Your inventory is moving smoothly."
            if not ds else
            f"**Dead-Stock Alert:** {len(ds)} slow-moving SKU(s) tying up **{fmt_rs(stock_rep['total_capital_blocked'])}**:\n" +
            "\n".join(f"- **{d['name']}**: {d['qty']:g} {d['unit']} unsold ({fmt_rs(d['capital_blocked'])} blocked)" for d in ds[:4])
        )
        return {
            "reply": reply, "language": lang, "intent": "dead_stock",
            "cards": [{"title": d["name"], "metric": fmt_rs(d["capital_blocked"]), "subtitle": d["recommendation"]} for d in ds[:3]],
            "action": {"type": "navigate", "navigate": "Smart Stock"},
            "suggestions": ["Business health score", "Who has pending payments?"],
        }

    # 8. Digital Khata / Pending Payments
    if any(k in low for k in ("khata", "credit", "pending", "owe", "due", "overdue", "udhaar", "baki", "payment", "बाकी", "उधार", "ಬಾಕಿ", "ಸಾಲ")):
        if not is_admin:
            return {"reply": "Customer Khata ledger balances are restricted to Admin.", "language": lang, "intent": "rbac_restricted", "cards": [], "suggestions": ["My sales today"]}
        named = [c for c in customers if c["name"].lower() in low or (c.get("phone") and c["phone"] in low)]
        if named:
            c = named[0]
            return {
                "reply": f"**{c['name']}** ({c['phone']}) has an outstanding Khata balance of **{fmt_rs(c['balance'])}**" + (f" (Due: {c['due_date']})." if c.get("due_date") else "."),
                "language": lang, "intent": "khata_customer",
                "cards": [{"title": c["name"], "metric": fmt_rs(c["balance"]), "subtitle": c["phone"]}],
                "action": {"type": "navigate", "navigate": "Digital Khata"},
                "suggestions": ["Open Digital Khata", "Today's profit"],
            }
        debtors = sorted([c for c in customers if c["balance"] > 0], key=lambda x: x["balance"], reverse=True)
        total_due = sum(c["balance"] for c in debtors)
        if not debtors:
            reply = _t(lang, "All clear! No customers have pending Khata payments right now.", "अभी किसी ग्राहक पर कोई उधार बाकी नहीं है।", "ಈಗ ಯಾರಿಂದಲೂ ಬಾಕಿ ಹಣ ಬರಬೇಕಾಗಿಲ್ಲ.")
        else:
            lines = [f"- **{c['name']}** ({c['phone']}): **{fmt_rs(c['balance'])}**" for c in debtors[:5]]
            reply = _t(
                lang,
                f"You have **{len(debtors)} customer(s)** with pending payments totalling **{fmt_rs(total_due)}**:\n" + "\n".join(lines),
                f"**{len(debtors)} ग्राहकों** पर कुल **{fmt_rs(total_due)}** बकाया है:\n" + "\n".join(lines),
                f"**{len(debtors)} ಗ್ರಾಹಕರಿಂದ** ಒಟ್ಟು **{fmt_rs(total_due)}** ಬಾಕಿ ಬರಬೇಕಿದೆ:\n" + "\n".join(lines),
            )
        return {
            "reply": reply, "language": lang, "intent": "khata_summary",
            "cards": [{"title": c["name"], "metric": fmt_rs(c["balance"]), "subtitle": c["phone"]} for c in debtors[:4]],
            "action": {"type": "navigate", "navigate": "Digital Khata"},
            "suggestions": ["Open Digital Khata", "Today's profit"],
        }

    # 9. Supplier Price Comparison
    if any(k in low for k in ("supplier", "cheapest", "quote", "vendor", "सप्लायर", "ವಿತರಕ")):
        if not is_admin:
            return {"reply": "Supplier pricing is restricted to Admin accounts.", "language": lang, "intent": "rbac_restricted", "cards": [], "suggestions": ["Open Billing"]}
        if not sup_comp:
            return {
                "reply": "No supplier quotes recorded yet. Add quotes in Suppliers & PO to compare prices!",
                "language": lang, "intent": "supplier_empty", "cards": [],
                "action": {"type": "navigate", "navigate": "Suppliers"},
                "suggestions": ["Open Suppliers", "Which products should I reorder?"],
            }
        return {
            "reply": f"Top supplier savings: **{sup_comp[0]['product_name']}** -> Best: **{sup_comp[0]['best_supplier']}** ({fmt_rs(sup_comp[0]['best_unit_price'])}/{sup_comp[0]['unit']}).",
            "language": lang, "intent": "supplier_compare",
            "cards": [{"title": sc["product_name"], "metric": f"{sc['best_supplier']} @ {fmt_rs(sc['best_unit_price'])}", "subtitle": f"Save {fmt_rs(sc['savings_100_units'])} per 100 {sc['unit']}"} for sc in sup_comp[:4]],
            "action": {"type": "navigate", "navigate": "Suppliers"},
            "suggestions": ["Open Suppliers", "Which products should I reorder?"],
        }

    # 10. Profit, Revenue, Sales Summary
    if any(k in low for k in ("profit", "revenue", "sale", "sales", "earn", "income", "today", "margin", "मुनाफा", "कमाई", "बिक्री", "आज", "ಲಾಭ", "ಮಾರಾಟ", "ಇಂದಿನ")):
        use_all = any(k in low for k in ("total", "overall", "all time", "month", "week", "कुल", "ಒಟ್ಟು"))
        filtered_sales = [s for s in sales if s.get("status") != "Cancelled" and (use_all or s["created"][:10] == today_str)]
        filtered_exp = [e for e in expenses if use_all or e["created"][:10] == today_str]
        rev = sum(int(s["total"]) for s in filtered_sales)
        if not is_admin:
            return {
                "reply": f"You have completed **{len(filtered_sales)} bill(s)** totalling **{fmt_rs(rev)}** {'overall' if use_all else 'today'}.",
                "language": lang, "intent": "cashier_sales",
                "cards": [{"title": "Bills", "metric": str(len(filtered_sales)), "subtitle": fmt_rs(rev)}],
                "suggestions": ["Open Billing", "Check low stock"],
            }
        cogs = sum(int(s["cost"]) for s in filtered_sales)
        exp = sum(int(e["amount"]) for e in filtered_exp)
        net = rev - cogs - exp
        scope_label = _t(lang, "overall" if use_all else "today", "कुल" if use_all else "आज", "ಒಟ್ಟು" if use_all else "ಇಂದು")
        return {
            "reply": _t(
                lang,
                f"**{scope_label.title()} Financial Snapshot ({len(filtered_sales)} bills):**\n- Revenue: **{fmt_rs(rev)}**\n- COGS: {fmt_rs(cogs)} · Expenses: {fmt_rs(exp)}\n- **Estimated Net Profit: {fmt_rs(net)}**",
                f"**{scope_label} की रिपोर्ट ({len(filtered_sales)} बिल):**\n- कुल बिक्री: **{fmt_rs(rev)}**\n- लागत: {fmt_rs(cogs)} · खर्च: {fmt_rs(exp)}\n- **अनुमानित शुद्ध लाभ: {fmt_rs(net)}**",
                f"**{scope_label} ವರದಿ ({len(filtered_sales)} ಬಿಲ್‌ಗಳು):**\n- ಮಾರಾಟ: **{fmt_rs(rev)}**\n- ವೆಚ್ಚ: {fmt_rs(cogs + exp)}\n- **ಅಂದಾಜು ನಿವ್ವಳ ಲಾಭ: {fmt_rs(net)}**",
            ),
            "language": lang, "intent": "profit_summary",
            "cards": [
                {"title": "Revenue", "metric": fmt_rs(rev), "subtitle": f"{len(filtered_sales)} bill(s)"},
                {"title": "Net Profit", "metric": fmt_rs(net), "subtitle": f"Expenses {fmt_rs(exp)}"},
            ],
            "action": {"type": "navigate", "navigate": "Reports"},
            "suggestions": ["Who has pending payments?", "Which products should I reorder?", "Business health score"],
        }

    # 11. Business Health Score
    if any(k in low for k in ("health", "score", "summary", "action plan", "advice", "improve", "doing", "स्टेटस", "स्कोर", "ಆರೋಗ್ಯ", "ಸಲಹೆ")):
        tips_str = "\n".join(f"- {tip}" for tip in health["tips"])
        return {
            "reply": _t(
                lang,
                f"**Business Health Score: {health['score']}/100 ({health['grade']})**\n{tips_str}",
                f"**बिजनेस हेल्थ स्कोर: {health['score']}/100 ({health['grade']})**\n{tips_str}",
                f"**ವ್ಯವಹಾರ ಆರೋಗ್ಯ ಸ್ಕೋರ್: {health['score']}/100 ({health['grade']})**\n{tips_str}",
            ),
            "language": lang, "intent": "health_score",
            "cards": [
                {"title": "Health Score", "metric": f"{health['score']}/100", "subtitle": health["grade"]},
                {"title": "Reorder Needed", "metric": str(len(stock_rep["reorder"])), "subtitle": "SKUs"},
            ],
            "action": {"type": "navigate", "navigate": "Alerts"},
            "suggestions": ["Today's profit", "Open Alerts", "Who has pending payments?"],
        }

    # 12. Product Stock / Price Lookup
    p_match = match_product()
    if p_match:
        return {
            "reply": f"**{p_match['name']}** (`{p_match['sku']}`)\n- Selling Price: **{fmt_rs(p_match['price'])}** / {p_match['unit']}\n- Available Stock: **{p_match['qty']:g} {p_match['unit']}** (Min: {p_match['minimum']:g})",
            "language": lang, "intent": "product_lookup",
            "cards": [{"title": p_match["name"], "metric": fmt_rs(p_match["price"]), "subtitle": f"{p_match['qty']:g} {p_match['unit']} available"}],
            "suggestions": [f"Add 1 {p_match['name']} to bill", "Which products should I reorder?"],
        }

    # 13. Help
    return {
        "reply": _t(
            lang,
            f"I'm **EasyRetail Copilot** for **{shop['name']}** ({shop['type']}). Ask me in **English, हिन्दी, or ಕನ್ನಡ** about profit, low-stock alerts, wastage, pipe/wire/fabric cutting, expiry risks, Khata dues, or warranties!",
            f"मैं **{shop['name']}** का **EasyRetail Copilot** हूँ। आप हिंदी, English या ಕನ್ನಡ में मुनाफा, कम स्टॉक अलर्ट, उधार, एक्सपायरी या वेस्टेज के बारे में पूछ सकते हैं!",
            f"ನಾನು **{shop['name']}** ನ **EasyRetail Copilot**. ಕನ್ನಡ, English ಅಥವಾ हिन्दी ನಲ್ಲಿ ಲಾಭ, ಕಡಿಮೆ ಸ್ಟಾಕ್ ಎಚ್ಚರಿಕೆ, ಬಾಕಿ, ಅವಧಿ ಅಥವಾ ವ್ಯರ್ಥದ ಬಗ್ಗೆ ಕೇಳಿ!",
        ),
        "language": lang, "intent": "help",
        "cards": [
            {"title": "Health Score", "metric": f"{health['score']}/100", "subtitle": health["grade"]},
            {"title": "Active SKUs", "metric": str(len(products)), "subtitle": f"{len(stock_rep['reorder'])} low-stock"},
        ],
        "suggestions": ["How much profit did I make today?", "Which products should I reorder?", "Who has pending payments?", "Business health score"],
    }
