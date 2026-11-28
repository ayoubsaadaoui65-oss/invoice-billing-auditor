import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).resolve().parent.parent / "billing_demo.db"


def init_billing_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS purchase_orders (
            po_number TEXT PRIMARY KEY,
            vendor_name TEXT NOT NULL,
            approved_budget_usd REAL NOT NULL,
            tax_exempt INTEGER NOT NULL DEFAULT 1,
            payment_terms TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS rate_card_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            po_number TEXT NOT NULL,
            sku_code TEXT NOT NULL,
            service_name TEXT NOT NULL,
            contracted_rate_usd REAL NOT NULL,
            max_approved_qty REAL NOT NULL,
            FOREIGN KEY (po_number) REFERENCES purchase_orders(po_number)
        )
    """)

    cur.execute("SELECT COUNT(*) FROM purchase_orders")
    if cur.fetchone()[0] == 0:
        cur.executemany(
            "INSERT INTO purchase_orders VALUES (?, ?, ?, ?, ?)",
            [
                ("PO-2026-884", "Apex Cloud Infrastructure", 6400.00, 1, "Net 30"),
                ("PO-2026-912", "Beacon Freight & Logistics", 3250.00, 0, "Net 15"),
            ],
        )
        cur.executemany(
            "INSERT INTO rate_card_items (po_number, sku_code, service_name, contracted_rate_usd, max_approved_qty) VALUES (?, ?, ?, ?, ?)",
            [
                ("PO-2026-884", "CLD-GPU-01", "Dedicated GPU Compute Node (Hourly)", 2.50, 1600),
                ("PO-2026-884", "CLD-STR-02", "NVMe Block Storage (TB/Month)", 80.00, 20),
                ("PO-2026-884", "CLD-SUP-03", "24/7 Priority Engineering Support", 800.00, 1),
                ("PO-2026-912", "FRT-LTL-01", "Regional Pallet Freight", 250.00, 10),
                ("PO-2026-912", "FRT-FSC-02", "Fuel Surcharge Cap", 35.00, 10),
            ],
        )

    conn.commit()
    conn.close()


def get_po_details(po_number: str) -> Optional[Dict[str, Any]]:
    init_billing_db()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("SELECT * FROM purchase_orders WHERE po_number = ?", (po_number.strip().upper(),))
    po = cur.fetchone()
    if not po:
        conn.close()
        return None

    cur.execute("SELECT * FROM rate_card_items WHERE po_number = ?", (po["po_number"],))
    items = [dict(row) for row in cur.fetchall()]
    conn.close()

    return {**dict(po), "rate_card": items}


def list_all_pos() -> List[Dict[str, Any]]:
    init_billing_db()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM purchase_orders")
    pos = [dict(r) for r in cur.fetchall()]
    for po in pos:
        cur.execute("SELECT * FROM rate_card_items WHERE po_number = ?", (po["po_number"],))
        po["rate_card"] = [dict(i) for i in cur.fetchall()]
    conn.close()
    return pos