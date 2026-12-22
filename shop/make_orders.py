"""Makes the made-up customers and orders (shop/orders.json). Nobody in it is real.  python -m shop.make_orders"""
import json
import random
from datetime import timedelta
from pathlib import Path

from desk.shop import TODAY, workdays

r = random.Random(7)
FIRST = "Aoife Ben Clara Daniel Elena Finn Greta Hugo Ines Jonas Katja Liam Mara Niall Orla Pavel Quinn Rosa Sean Tilda Una Victor Wanda Xaver Yara Zoe Anton Bridget Cian Dora Emil Freya Gavin Hanna Ivo Jill Karl Lena Milo Nora".split()
LAST = "Byrne Keller Moran Visser Daly Novak Peeters Quigley Brandt Walsh Janssen Farrell Huber Nolan Claes Doyle Fischer Kearney Maes Tobin".split()
STREET = "Harbour Road,Mill Lane,Chapel Street,Orchard Close,Station Road,Quay Street,Hazel Avenue,Bridge Street".split(",")
TOWN = "Galway,Cork,Limerick,Sligo,Dublin,Ennis,Kilkenny,Athlone".split(",")
ITEMS = [("Wool jumper", 64), ("Linen shirt", 48), ("Straight jeans", 79), ("Slim jeans", 85), ("Waxed jacket", 149), ("Denim jacket", 98), ("Leather boots", 135),
         ("Ankle boots", 119), ("Cotton T-shirt", 22), ("Silk scarf", 35), ("Flannel shirt", 54), ("Corduroy trousers", 72), ("Merino socks", 14), ("Rain jacket", 110)]
customers, orders = [], []
for i, name in enumerate(FIRST):
    last = r.choice(LAST)
    customers.append(dict(id=f"C{i + 1:02d}", name=f"{name} {last}", level=r.choice(["Bronze", "Bronze", "Bronze", "Silver", "Gold"]), email=f"{name.lower()}.{last.lower()}@example.com",
                          address=f"{r.randint(1, 120)} {r.choice(STREET)}, {r.choice(TOWN)}", phone=f"+353 85 555 {r.randint(1000, 9999)}"))
ids = r.sample(range(20000, 89999), 160)
STATUS = ["received", "packed", "shipped", "delivered", "delivered", "delivered", "returned", "refunded"]
for n, num in enumerate(ids):
    c, status = customers[n % 40], r.choice(STATUS)
    o = dict(id=f"HR-{num}", customer=c["id"], status=status, method="standard", carrier=r.choice(["DPD", "An Post", "GLS"]), payment=r.choice(["Visa", "Mastercard", "PayPal", "Apple Pay"]))
    o["items"] = [dict(name=a, price=f"{b * (0.7 if s else 1):.2f}", sale=s, embroidered=e) for a, b in r.sample(ITEMS, r.choice([1, 1, 2, 3]))
                  for s, e in [(r.random() < .3, r.random() < .1)]]
    goods = sum(float(i["price"]) for i in o["items"])
    cost = 0 if goods > 75 or c["level"] != "Bronze" else 3.95
    o.update(delivery_cost=f"{cost:.2f}", total=f"{goods + cost:.2f}")
    d = lambda x: x.isoformat()
    if status == "received":
        p = TODAY - timedelta(r.randint(0, 1)); o.update(placed=d(p), eta=d(workdays(p, 5)))
    elif status == "packed":
        p = TODAY - timedelta(r.randint(1, 2)); o.update(placed=d(p), eta=d(workdays(p, 5)))
    elif status == "shipped":
        p = TODAY - timedelta(r.randint(3, 5)); s = p + timedelta(2); o.update(placed=d(p), shipped=d(s), eta=d(workdays(TODAY, r.randint(1, 3))))
    else:
        got = TODAY - timedelta(r.choice([3, 6, 9, 13, 16, 19, 23, 27, 33, 38, 44, 50, 57, 64, 80]) if status == "delivered" else r.randint(9, 25))
        o.update(delivered=d(got), shipped=d(got - timedelta(3)), placed=d(got - timedelta(5)))
        if status in ("returned", "refunded"):
            b = TODAY - timedelta(r.randint(1, 3) if status == "returned" else r.randint(5, 8))
            o.update(returned=d(b), refund=f"{goods:.2f}")
            if status == "refunded":
                o["refunded"] = d(b + timedelta(3))
    orders.append(o)
Path(__file__).with_name("orders.json").write_text(json.dumps(dict(customers=customers, orders=orders), indent=0), encoding="utf-8")
print(len(customers), len(orders))
