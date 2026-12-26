"""Demo file for the review bot. This change has planted mistakes and is never merged."""

import requests

API = "https://stock.example.com"


def find_orders(db, customer):
    query = f"SELECT * FROM orders WHERE customer = '{customer}'"
    return db.execute(query).fetchall()


def in_stock(items, warehouse, skipped=[]):
    for item in items:
        reply = requests.get(f"{API}/{warehouse}/{item.code}")
        if reply.json()["count"] == 0:
            items.remove(item)
            skipped.append(item.code)
    return items
