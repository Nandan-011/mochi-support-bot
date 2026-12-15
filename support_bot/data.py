"""Seed data for the mock Mochi Market backend.

Everything here is fictional. Dates are fixed so tests are deterministic;
the store treats DEMO_TODAY as "today" unless told otherwise.
"""
from datetime import date

DEMO_TODAY = date(2026, 12, 15)

CUSTOMERS = [
    {"id": "C001", "name": "Aiko Tanaka", "email": "aiko@example.jp", "tier": "gold"},
    {"id": "C002", "name": "Kenji Sato", "email": "kenji@example.jp", "tier": "standard"},
    {"id": "C003", "name": "Priya Nair", "email": "priya@example.com", "tier": "standard"},
    {"id": "C004", "name": "Yuki Watanabe", "email": "yuki@example.jp", "tier": "platinum"},
]

PRODUCTS = [
    {"sku": "EL-1001", "name": "Wireless Earbuds Pro", "category": "electronics", "price_jpy": 12800},
    {"sku": "EL-1002", "name": "USB-C Fast Charger 65W", "category": "electronics", "price_jpy": 4200},
    {"sku": "FA-2001", "name": "Merino Wool Sweater", "category": "fashion", "price_jpy": 8900},
    {"sku": "FA-2002", "name": "Canvas Sneakers", "category": "fashion", "price_jpy": 6500},
    {"sku": "HO-3001", "name": "Hinoki Cutting Board", "category": "home", "price_jpy": 5600},
    {"sku": "FO-4001", "name": "Uji Matcha 100g", "category": "food", "price_jpy": 3200},
    {"sku": "DG-5001", "name": "E-book Gift Card", "category": "digital", "price_jpy": 3000},
]

# status: processing | shipped | delivered | delayed | cancelled
ORDERS = [
    {"id": "MM-10001", "customer_id": "C001", "placed": "2026-12-01", "status": "delivered",
     "delivered": "2026-12-04", "items": [("EL-1001", 1), ("EL-1002", 1)]},
    {"id": "MM-10002", "customer_id": "C001", "placed": "2026-12-12", "status": "shipped",
     "delivered": None, "items": [("FO-4001", 2)]},
    {"id": "MM-10003", "customer_id": "C002", "placed": "2026-11-02", "status": "delivered",
     "delivered": "2026-11-06", "items": [("FA-2001", 1)]},
    {"id": "MM-10004", "customer_id": "C002", "placed": "2026-12-08", "status": "delayed",
     "delivered": None, "items": [("HO-3001", 1), ("FA-2002", 1)]},
    {"id": "MM-10005", "customer_id": "C003", "placed": "2026-12-14", "status": "processing",
     "delivered": None, "items": [("FA-2002", 1)]},
    {"id": "MM-10006", "customer_id": "C003", "placed": "2026-12-03", "status": "delivered",
     "delivered": "2026-12-06", "items": [("DG-5001", 1), ("FO-4001", 1)]},
    {"id": "MM-10007", "customer_id": "C004", "placed": "2026-12-10", "status": "cancelled",
     "delivered": None, "items": [("EL-1001", 2)]},
    {"id": "MM-10008", "customer_id": "C004", "placed": "2026-12-05", "status": "delivered",
     "delivered": "2026-12-09", "items": [("FA-2001", 1), ("HO-3001", 1)]},
]

SHIPMENTS = [
    {"order_id": "MM-10001", "carrier": "Yamato Transport", "tracking": "YT-4471-0093",
     "eta": "2026-12-04", "events": [
         ("2026-12-02 09:10", "Tokyo hub", "Picked up"),
         ("2026-12-03 18:40", "Osaka depot", "In transit"),
         ("2026-12-04 11:05", "Osaka", "Delivered, signed by recipient")]},
    {"order_id": "MM-10002", "carrier": "Japan Post", "tracking": "JP-8820-1174",
     "eta": "2026-12-17", "events": [
         ("2026-12-13 08:30", "Kyoto sorting centre", "Picked up"),
         ("2026-12-14 21:15", "Nagoya hub", "In transit")]},
    {"order_id": "MM-10003", "carrier": "Sagawa Express", "tracking": "SG-3312-7781",
     "eta": "2026-11-06", "events": [
         ("2026-11-04 10:00", "Saitama hub", "Picked up"),
         ("2026-11-06 14:20", "Yokohama", "Delivered, left at door")]},
    {"order_id": "MM-10004", "carrier": "Sagawa Express", "tracking": "SG-5590-2201",
     "eta": "2026-12-19", "events": [
         ("2026-12-09 12:00", "Fukuoka hub", "Picked up"),
         ("2026-12-11 07:45", "Hiroshima depot", "Held: weather delay on Sanyo route")]},
    {"order_id": "MM-10006", "carrier": "Japan Post", "tracking": "JP-1102-6643",
     "eta": "2026-12-06", "events": [
         ("2026-12-04 09:00", "Tokyo hub", "Picked up"),
         ("2026-12-06 16:30", "Sendai", "Delivered to post box")]},
    {"order_id": "MM-10008", "carrier": "Yamato Transport", "tracking": "YT-7731-5520",
     "eta": "2026-12-09", "events": [
         ("2026-12-06 10:20", "Chiba hub", "Picked up"),
         ("2026-12-09 13:00", "Sapporo", "Delivered, signed by recipient")]},
]

# Return windows in days after delivery, per category.
RETURN_POLICY = {
    "electronics": {"window_days": 14, "returnable": True,
                    "notes": "Must be unopened or defective. Defective items get free return shipping."},
    "fashion": {"window_days": 30, "returnable": True,
                "notes": "Unworn with tags attached. Free return shipping for gold and platinum members."},
    "home": {"window_days": 30, "returnable": True, "notes": "Unused and in original packaging."},
    "food": {"window_days": 0, "returnable": False,
             "notes": "Food cannot be returned. Damaged or spoiled items are refunded after a photo review by an agent."},
    "digital": {"window_days": 0, "returnable": False,
                "notes": "Digital goods are non-refundable once the code has been issued."},
}
