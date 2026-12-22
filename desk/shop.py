"""The shop: its policies (with the facts that can change), its made-up orders, and the only two lookups allowed on them."""
import json
import re
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "shop"
NAME = "Halden Row"
TODAY = date(2026, 12, 15)  # the made-up shop always lives on this Tuesday, so its orders never go stale
ORDER = re.compile(r"\bHR[- ]?(\d{5})\b|(?<![\d-])#?(\d{5})(?!\d)", re.I)


def fill(text, facts):
    return re.sub(r"\{(\w+)\}", lambda m: str(facts[m[1]]), text)


def day(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B}"


class Policies:
    """The policy book. Changing a fact raises the version of every policy that mentions it."""

    def __init__(self, facts=None, versions=None):
        self.raw = json.loads((HERE / "policies.json").read_text(encoding="utf-8"))
        self.saved = json.loads((HERE / "saved_replies.json").read_text(encoding="utf-8"))
        self.facts = facts or json.loads((HERE / "facts.json").read_text(encoding="utf-8"))
        self.versions = versions or {p["id"]: 1 for p in self.raw}

    def text(self, id):
        return fill(next(p["text"] for p in self.raw if p["id"] == id), self.facts)

    def title(self, id):
        return next((p["title"] for p in self.raw if p["id"] == id), id)

    def all(self):
        return [dict(id=p["id"], title=p["title"], text=fill(p["text"], self.facts), version=self.versions[p["id"]]) for p in self.raw]

    def using(self, fact):
        return [p["id"] for p in self.raw if "{%s}" % fact in p["text"]]

    def change(self, fact, value):
        """Returns the policies this touched. Saved replies are filled in from the facts, so they follow by themselves."""
        if fact not in self.facts:
            raise KeyError(fact)
        old = self.facts[fact]
        value = str(value).strip()[:20]
        if isinstance(old, int):
            value = int(value)
        elif re.fullmatch(r"\d+\.\d\d", old):
            value = f"{float(value):.2f}"
        elif not re.fullmatch(r"[\w :.]+", value):
            raise ValueError(value)
        if value == old:
            return []
        self.facts[fact] = value
        touched = self.using(fact)
        for id in touched:
            self.versions[id] += 1
        return touched

    def reply(self, topic):
        r = self.saved[topic]
        return fill(r["text"], self.facts), [r["policy"], *r.get("also", [])]


class Orders:
    """Every lookup needs the signed-in customer. An order of somebody else looks exactly like one that doesn't exist."""

    def __init__(self, path=HERE / "orders.json"):
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        self.customers = {c["id"]: c for c in d["customers"]}
        self.orders = {o["id"]: o for o in d["orders"]}

    def find(self, customer, order_id):
        o = self.orders.get(order_id)
        return o if o and o["customer"] == customer else None

    def recent(self, customer, n=2):
        return sorted((o for o in self.orders.values() if o["customer"] == customer), key=lambda o: o["placed"], reverse=True)[:n]


def order_ids(text):
    return list(dict.fromkeys("HR-" + (a or b) for a, b in ORDER.findall(text)))


def state(o):
    """What happened to an order, in one sentence. Also the saved reply for 'where is my order'."""
    s = o["status"]
    if s == "received":
        return f"Order {o['id']} was placed on {day(o['placed'])} and is not packed yet. We expect to deliver it on {day(o['eta'])}."
    if s == "packed":
        return f"Order {o['id']} is packed and leaves our warehouse next. We expect to deliver it on {day(o['eta'])}."
    if s == "shipped":
        return f"Order {o['id']} was shipped on {day(o['shipped'])} with {o['carrier']}. We expect to deliver it on {day(o['eta'])}."
    if s == "delivered":
        return f"Order {o['id']} was delivered on {day(o['delivered'])}."
    if s == "returned":
        return f"The return of order {o['id']} reached our warehouse on {day(o['returned'])}. The refund of €{o['refund']} is not paid yet."
    return f"The refund of €{o['refund']} for order {o['id']} was paid on {day(o['refunded'])} by {o['payment']}."


def sheet(o, customer):
    """What the model sees of an order: dates already counted in days, and no address, email or phone."""
    items = "; ".join(f"{i['name']} €{i['price']}" + (", sale item" if i["sale"] else "") + (", embroidered" if i["embroidered"] else "") for i in o["items"])
    ago = f" It was delivered {(TODAY - date.fromisoformat(o['delivered'])).days} days before today." if o.get("delivered") else ""
    return (f"{state(o)}{ago} Items: {items}. Delivery: {o['method']}, €{o['delivery_cost']}. Total: €{o['total']}, paid by {o['payment']}. "
            f"Customer level: {customer['level']}." + (f" Customer's note on the order: \"{o['note']}\"" if o.get("note") else ""))


def workdays(d, n):
    while n:
        d += timedelta(1)
        n -= d.weekday() < 5
    return d
