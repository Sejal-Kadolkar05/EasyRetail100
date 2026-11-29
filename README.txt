EasyRetail — Adaptive Retail Intelligence, POS & Business Copilot
===================================================================

Requirements:
- Python 3.10+ (zero external pip dependencies; pure standard library + SQLite).

Quick Start (Windows):
1. Double-click START.bat OR open PowerShell in this folder and run:
      py app.py
2. Open http://localhost:8000 in Google Chrome or Edge.
3. Sign in or register a new shop (choose from 10 Retail DNA store types:
   Medical, Grocery, Plumbing, Electrical, Fabric, Electronics, Hardware,
   Cosmetics, Stationery, Other). Keep "Pre-load realistic sample products"
   checked for instant demo data.

Automated Tests:
   py -m unittest discover -s tests -v

Architecture:
- database.py      : SQLite schema, safe migrations, normalized sale_items,
                     payments, batches, pipe_segments, wastage_logs, alerts.
- smart_engine.py  : Retail DNA Engine (10 store types), Best-Fit Cutting &
                     Wastage Intelligence, FEFO Expiry Loss, Smart Stock
                     Prediction, Supplier Comparison, Alerts & Health Score.
- chatbot.py       : Multilingual (English / हिन्दी / ಕನ್ನಡ) Copilot grounded
                     in live SQLite data with voice input & POS cart actions.
- app.py           : HTTP API server with explicit validation, 24h session
                     expiry, duplicate-checkout idempotency, RBAC & CSV exports.
- index.html, static/styles.css, static/app.js : Responsive SaaS frontend.
