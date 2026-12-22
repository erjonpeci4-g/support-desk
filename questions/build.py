"""Builds questions/questions.jsonl: train, dev and test, each question with what a right answer must contain.

python -m questions.build <folder with bitext.csv>
Four sources, kept apart in the results: bitext (made with templates by Bitext), human (typed by real people, ABCD),
ours (written by us), and hard (our templates, right answers worked out by code from the shop's facts).
"""
import csv
import json
import random
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from desk.shop import TODAY, Orders, Policies, day, fill, workdays

HERE = Path(__file__).resolve().parent
P, O = Policies(), Orders()
F = P.facts
out, seen = [], set()
CUST = list(O.customers)
NO_ORDERS_TOPICS = {"order_status", "refund_status"}


def topics():
    t = {}
    for line in (HERE / "topics.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("@"):
            name, policy, must = [x.strip() for x in line[1:].split(" | ", 2)]
            t[name] = dict(policy=policy, must=[m.strip() for m in must.split("&&")])
        elif ": " in line and not line.startswith("#"):
            split, rest = line.split(": ", 1)
            t[name][split] = [x.strip() for x in rest.split(" / ")]
    return t


T = topics()
TONE = {w: k for k in ("can", "cannot") for w in re.search(rf"^# {k}: (.*)$", (HERE / "topics.txt").read_text(encoding="utf-8"), re.M)[1].split()}


def num(x):
    """3.95 is also right as 3,95; '3 to 5' as '3-5' or '3–5'; '15:00' as '3 pm'."""
    x = re.escape(str(x)).replace("\\ ", " ")
    x = x.replace(" to ", r"\s*(?:to|-|–|and)\s*").replace("\\.", "[.,]")
    if m := re.fullmatch(r"(\d+)\[.,\](\d)0", x):
        x = rf"{m[1]}[.,]{m[2]}0?" if m[2] != "0" else rf"{m[1]}(?:[.,]00)?"
    if m := re.fullmatch(r"(\d+):00", x):
        h = int(m[1])
        x = rf"{x}|\b{h % 12 or 12}(?::00)?\s*[ap]\.?m"
    return rf"(?<![\d.,])(?:{x})(?!\d)"


def rule(m):
    return re.sub(r"\{(\w+)\}", lambda k: num(F[k[1]]), m)


def add(split, source, topic, text, customer, must=(), yes=None, person=False, kind="policy", key=None):
    text = re.sub(r"\s+", " ", text).strip()
    if (text.lower(), customer if kind == "order" else "") in seen:
        return
    seen.add((text.lower(), customer if kind == "order" else ""))
    out.append(dict(id=f"q{len(out):04d}", split=split, source=source, kind="person" if person else kind, topic=topic, text=text,
                    customer=customer, must=list(must), yes=yes, person=person, key=key or topic, tone=TONE.get(topic) if kind == "policy" and not person else None))


# Where one question of a topic asks for one thing only, any other fact of that topic isn't an answer
END, OPEN = r"18(?::00)?\b|\b6(?::00)?\s*[ap]\.?m", r"10(?::00)?\b"
SEE = r"product page"
TIGHT = {"whats the biggest gift card": [r"250"], "which amounts do gift cards come in": [r"250", r"\b10\b"], "gift card expiry": [r"\b3\b|three"], "do gift cards run out": [r"\b3\b|three"],
         "till when is the store open on Saturday": [END], "when does the shop in galway shut": [END], "When does the local store close?": [END], "Hi wanted to know what time the nearest store opens today?": [OPEN],
         "opening times of the shop": [OPEN, END], "store hours please": [OPEN, END], "what time can I come by the store": [OPEN, END],
         "last day of the sale?": [r"20(?:th)? (?:of )?jan|jan\w* 20"], "Can you tell me when the annual sale ends? I want to buy stuff before then": [r"20(?:th)? (?:of )?jan|jan\w* 20"],
         "Hi! I am wondering when the annual sale is going to end?": [r"20(?:th)? (?:of )?jan|jan\w* 20"], "sale dates": [r"27", r"\b20"], "how long is the sale on": [r"\b20"],
         "have you got a medium left": [SEE], "do you guys have a size 9 in stock?": [SEE], "Do you have a medium in stock?": [SEE], "I need a size medium. Is it in stock?": [SEE], "Are they available in a smaller size?": [SEE],
         "what do silver members get": [r"free"], "whats better, silver or gold": [r"gold", r"overnight|60|500"], "Ok, but what is the difference between silver and gold?": [r"overnight|60|500"],
         "explain the club levels please": [r"bronze", r"silver", r"gold"], "Yes, can you please tell me what the different membership levels are?": [r"bronze", r"silver", r"gold"]}


def add_topic(split, source, topic, text, r):
    if topic == "price_match_after":
        return add(split, source, topic, text, r.choice(CUST), must=[r"before you|after you|already"], yes=False)
    if topic in NO_ORDERS_TOPICS:
        return add_status(split, source, topic, text, r)
    if topic == "person":
        return add(split, source, topic, text, r.choice(CUST), person=True)
    add(split, source, topic, text, r.choice(CUST), must=TIGHT.get(text) or [rule(m) for m in T[topic]["must"]])


def by_status(*s):
    return [o for o in O.orders.values() if o["status"] in s]


def dated(iso):
    d = date.fromisoformat(iso)
    return rf"\b{d.day}(?:st|nd|rd|th)?\s+(?:of\s+)?{d:%B}|{d:%B}\s+{d.day}\b"


def add_status(split, source, topic, text, r):
    """With an order number: any order. Without: a customer whose newest order is the one they must mean."""
    if topic == "order_status":
        pool = by_status("received", "packed", "shipped", "delivered")
        if "{order}" not in text:
            pool = [o for o in by_status("received", "packed", "shipped") if O.recent(o["customer"], 1)[0] is o and O.recent(o["customer"], 2)[1]["status"] in ("delivered", "refunded")]
        o = r.choice(pool)
        must = [dated(o["delivered"] if o["status"] == "delivered" else o["eta"])]
    else:
        pool = by_status("returned", "refunded")
        if "{order}" not in text:
            pool = [o for o in pool if sum(x["status"] in ("returned", "refunded") for x in O.recent(o["customer"], 2)) == 1 and o in O.recent(o["customer"], 2)]
        o = r.choice(pool)
        must = [dated(o["refunded"])] if o["status"] == "refunded" else [rf"{num(F['refund_days'])}|not (?:yet )?(?:been )?paid|on its way|{dated(o['returned'])}"]
    add(split, source, topic, text.replace("{order}", r.choice([o["id"], o["id"], o["id"][3:], "#" + o["id"][3:]])), o["customer"], must=must, kind="order")


# Bitext: which of our topics each of its intents is about

def bitext_topic(intent, text):
    t = text.lower()
    has = "{order}" in text
    return {
        "cancel_order": "cancel" if has else "cancel_how", "change_order": "change" if has else "order_change_how",
        "change_shipping_address": "address_change", "check_cancellation_fee": "cancel_fee", "check_invoice": "invoice_get", "get_invoice": "invoice_get",
        "check_payment_methods": "payment_methods", "check_refund_policy": "refund_time" if re.search(r"long|take", t) else "return_window",
        "complaint": "person", "contact_human_agent": "person", "contact_customer_service": "contact_hours", "create_account": "account_create",
        "delete_account": "account_delete", "delivery_options": "delivery_options", "delivery_period": "order_status" if " my " in t else "delivery_time",
        "edit_account": "account_edit", "get_refund": "return_how", "newsletter_subscription": "newsletter", "payment_issue": "payment_failed",
        "place_order": "order_place", "recover_password": "password_reset", "registration_problems": "signup_problem", "review": "review_leave",
        "set_up_shipping_address": "address_save", "switch_account": "account_switch", "track_order": "order_status", "track_refund": "refund_status"}[intent]


def bitext(path, per=dict(test=4, dev=3, train=12)):
    r = random.Random(11)
    by = defaultdict(list)
    for x in csv.DictReader(open(path, encoding="utf-8")):
        t = x["instruction"].replace("{{Order Number}}", "{order}")
        t = re.sub(r"\{\{Account (Type|Category)\}\}|\b(gold|platinum|premium|pro|standard|free|freemium)\b(?= (user )?account)", "", t)
        if "{{" in t or re.search(r"#\d+|goddamn|fuck|shit", t) or (x["intent"] == "check_refund_policy" and "cancel" in t):
            continue
        by[x["intent"]].append(re.sub(r"\s+", " ", t).strip())
    for intent, texts in sorted(by.items()):
        texts = sorted(set(texts))
        r.shuffle(texts)
        for split, n in per.items():
            for _ in range(n):
                t = texts.pop()
                topic = bitext_topic(intent, t)
                if topic in ("cancel", "change"):
                    order_rule(split, "bitext", topic, t, r)
                else:
                    add_topic(split, "bitext", topic, t, r)


# Questions about one order where a policy decides. The right answer is worked out here, in code.

def ago(o):
    return (TODAY - date.fromisoformat(o["delivered"])).days


def order_rule(split, source, what, text, r):
    level = lambda o: O.customers[o["customer"]]["level"]
    if what in ("cancel", "change"):
        o = r.choice(by_status("received", "packed", "shipped"))
        yes = o["status"] == "received"
        must = []
    elif what == "address":
        o = r.choice(by_status("received", "packed", "shipped"))
        yes, must = o["status"] != "shipped", []
    elif what == "return":
        o = r.choice([o for o in by_status("delivered") if len(o["items"]) == 1])
        i = o["items"][0]
        days = F["gold_return_days"] if level(o) == "Gold" else F["sale_return_days"] if i["sale"] else F["return_days"]
        yes, must = ago(o) <= days and not i["embroidered"], []
    elif what == "damage":
        o = r.choice([o for o in by_status("delivered") if ago(o) <= 27])
        yes, must = ago(o) <= F["faulty_days"], []
    elif what == "total":
        o, yes = r.choice(list(O.orders.values())), None
        must = [num(o["total"])]
    elif what == "items":
        o, yes = r.choice(by_status("received", "packed", "shipped")), None
        must = [re.escape(i["name"]) for i in o["items"]]
    text = text.replace("{order}", o["id"]).replace("{item}", o["items"][0]["name"].lower())
    # "I want to cancel" isn't a yes/no question, but the answer still has to say whether it is possible
    add(split, source, what + "_order", text, o["customer"], must=must, yes=yes, kind="order", key=f"{what}{o['id']}{text}")


ORDER_ASKS = {
    "cancel": (["cancel order {order} please", "can I still cancel {order}?", "I want to stop order {order}, is that possible"], ["is it too late to cancel {order}, or can I still do it?", "changed my mind about {order}, can it be cancelled?"]),
    "change": (["can I change the size in order {order}", "can I still switch {order} to overnight delivery?"], ["I'd like another colour in {order}, can you still change that?", "can {order} still be changed"]),
    "address": (["can I change the address on order {order}?", "please send {order} to my work instead, possible?"], ["I moved house, can {order} still go to the new place?", "can you redirect {order} to another street"]),
    "return": (["can I still return the {item} from {order}?", "is it possible to send back order {order}", "am I still in time to return {order}?"], ["the {item} in {order} isn't for me, can I send it back?", "do I still have time to return {order}?"]),
    "damage": (["the {item} from {order} has a hole, I just saw it. can I still report it as damaged?", "can I still report damage on {order}"], ["found a tear in the {item} from {order}, it was there when it came. Can I still report that as damaged?"]),
    "total": (["how much did I pay for {order}", "what was the total of order {order}?"], ["what did {order} cost me in total?", "total for {order}?"]),
    "items": (["what is in order {order}", "which items did I order in {order}?"], ["what did I buy in {order} again?", "list whats in {order}"]),
}


# Questions with a condition or a sum, no order needed

DAYS = "Monday Tuesday Wednesday Thursday Friday".split()


def hard(split, r, n):
    test = split == "test"
    pick = lambda train, tst: r.choice(tst if test else train)
    item = r.choice("shirt,pair of jeans,jacket,scarf,jumper,dress".split(","))

    def near(limit, spread=9):
        return max(1, limit + r.choice([-spread, -5, -2, 3, 6, spread + 2]))

    def sale_return():
        d, sale = near(22, 7), r.random() < .5
        s = pick(["I bought a {i} in the sale and got it {d} days ago, can I still return it?", "sale {i}, delivered {d} days ago. can it go back?"], ["My {i} was reduced in the sale and arrived {d} days ago. Is a return still possible?"]) if sale else \
            pick(["I got a {i} at full price {d} days ago, can I still return it?", "{i}, not on sale, delivered {d} days ago. can it go back?"], ["My {i} (full price) arrived {d} days ago. Is a return still possible?"])
        return s.format(i=item, d=d), [], d <= (F["sale_return_days"] if sale else F["return_days"])

    def gold_return():
        d = near(F["gold_return_days"])
        return pick(["I'm a Gold member and got a {i} {d} days ago, can I still return it?"], ["Gold member here, the {i} came {d} days ago. Can I return it?"]).format(i=item, d=d), [], d <= F["gold_return_days"]

    def swap():
        d = near(F["exchange_days"])
        return pick(["my {i} came {d} days ago, can I still swap it for a bigger size?", "can I exchange a {i} for another colour {d} days after it was delivered?"], ["It's been {d} days since my {i} arrived. Can I still get it in a different size instead?"]).format(i=item, d=d), [], d <= F["exchange_days"]

    def overnight():
        w, h = r.randrange(5), r.choice([9, 11, 13, 14, 16, 18, 20])
        d = workdays(date(2026, 12, 14) + timedelta(w), 1 if h < int(F["cutoff"][:2]) else 2)
        return pick(["if I order at {h}:00 on {w} with overnight delivery, which day does it arrive?", "overnight order placed {w} {h}:00, what day will I have it?"], ["Say I buy it {w} at {h}:00 and choose overnight. On what day is it here?"]).format(h=h, w=DAYS[w]), [f"{d:%A}"], None

    def klarna():
        a = r.choice([25, 38, 45, 55, 70, 120])
        return pick(["my order is €{a}, can I use Klarna?", "can I split €{a} in 3 parts with Klarna?"], ["Basket is at €{a}. Is paying in 3 parts possible?"]).format(a=a), [], a >= F["klarna_from"]

    def total():
        a, b = r.choice([(20, 25), (18, 30), (15, 22), (60, 48), (72, 35), (55, 64)])
        w = r.choice([0, 1, 2])
        t = a + b + w * float(F["wrap_cost"]) + (0 if a + b > F["free_from"] else float(F["standard_cost"]))
        gift = ["", " One of them gift wrapped.", " Both gift wrapped."][w]
        return pick(["I want a top for €{a} and a scarf for €{b}, standard delivery in Ireland.{g} What do I pay in total?"], ["Two things, €{a} and €{b}, sent to Cork with normal delivery.{g} How much is that altogether?"]).format(a=a, b=b, g=gift), [num(f"{t:.2f}")], None

    def abroad():
        a, c = r.choice([90, 110, 150]), r.choice(["Germany", "Austria", "Belgium", "the Netherlands"])
        return pick(["I order for €{a} to {c}, how much is delivery?", "delivery cost for a €{a} order to {c}?"], ["Shipping a €{a} order to {c}: what do I pay for delivery?"]).format(a=a, c=c), [num(F["abroad_cost"])], None

    def abroad_not():
        c = r.choice(["France", "Sweden", "Italy", "Denmark", "Canada", "Greece"] if not test else ["Finland", "Japan", "Croatia", "Iceland", "Malta"])
        return pick(["can I have an order of €200 sent to {c}?", "is delivery to {c} possible if I pay extra?"], ["I'd pay any shipping price. Can you deliver to {c}?"]).format(c=c), [], False

    def code_sale():
        return pick(["can I use my discount code on a {i} that's in the sale?", "does the newsletter code work on a sale {i}?"], ["The {i} is already reduced. Can I put my promo code on top?"]).format(i=item), [], False

    def code_age():
        d = near(F["code_days"])
        return pick(["I got my code {d} days ago, can I still use it?", "is a discount code from {d} days ago still valid?"], ["You emailed me a promo code {d} days ago. Does it still work?"]).format(d=d), [], d <= F["code_days"]

    def price_fall():
        d = r.choice([2, 5, 8, 10, 15, 18, 25])
        return pick(["I bought a {i} {d} days ago and now you made it cheaper, do I get the difference back?", "your price for my {i} fell {d} days after I bought it. can I have the difference?"], ["{d} days after I paid for the {i}, you dropped the price. Will you refund the difference?"]).format(i=item, d=d), [], d <= F["drop_days"]

    def match_sale():
        return pick(["the {i} is on sale with you but cheaper in another shop, can you match it?", "will you price match a sale {i}?"], ["Another shop has the {i} for less than your sale price. Will you match that?"]).format(i=item), [], False

    def never():
        x = r.choice(["underwear", "earrings", "an embroidered shirt"])
        return pick(["can I return {x}? it fits badly", "I bought {x} last week and don't like it, can I return it?"], ["I've changed my mind about {x} from last week. Can I send it back?"]).format(x=x), [], False

    def silver():
        a = r.choice([20, 35, 48])
        return pick(["I'm a Silver member ordering for €{a} in Ireland, how much is standard delivery?"], ["Silver member, €{a} basket, normal delivery to Galway. What does delivery cost me?"]).format(a=a), [r"free|€\s?0|nothing|no (?:delivery|charge|cost)"], None

    def letters():
        x = r.choice(["Bartholomew Finnegan", "Alexandra Montgomery", "Maximilian Oberholzer", "Ella", "Oisin", "Charlotte"])
        return pick(["can you embroider \"{x}\" on a shirt?", "I want the name {x} stitched on a jacket, possible?"], ["Would \"{x}\" fit as an embroidered name on a jumper?"]).format(x=x), [], len(x) <= F["embroidery_letters"]

    def later_fault():
        m = r.choice([5, 9, 14, 20, 27, 31, 40])
        return pick(["the seam of my {i} came apart after {m} months, does the guarantee cover it?"], ["{m} months after buying the {i} the stitching failed. Is that still under guarantee?"]).format(i=item, m=m), [], m <= 12 * F["guarantee_years"]

    def two():
        a, b = r.sample(TWO, 2)
        q = (a[1 if test else 0], b[1 if test else 0])
        return pick(["{0} and {1}?", "two things: {0}, and {1}?"], ["Quick questions. {0}? Also, {1}?"]).format(*q), [rule(a[2]), rule(b[2])], None

    kinds = [sale_return, gold_return, swap, overnight, klarna, total, abroad, abroad_not, code_sale, code_age, price_fall, match_sale, never, silver, letters, later_fault, two, two, two]
    for i in range(n):
        f = kinds[i % len(kinds)]
        text, must, yes = f()
        add(split, "hard", f.__name__, text, r.choice(CUST), must=must, yes=yes, kind="hard", key=text)


TWO = [("how long is standard delivery", "how many days does normal delivery take", "{standard_time}"), ("do you take PayPal", "is PayPal accepted", r"paypal"),
       ("how much is gift wrapping", "what does wrapping cost", "{wrap_cost}"), ("what does the return label cost", "how much is it to return something", "{return_label}"),
       ("how long is a gift card valid", "when does a gift card run out", "{card_years}"), ("when is your team available", "what are your support hours", "{team_opens}"),
       ("how much is overnight delivery", "what's the price of overnight delivery", "{overnight_cost}"), ("how long do refunds take", "when would I get a refund", "{refund_days}"),
       ("at what temperature do I wash jeans", "how warm can jeans be washed", "{jeans_temp}"), ("how much is embroidery", "what do you charge to embroider a name", "{embroidery_cost}")]

if __name__ == "__main__":
    r = random.Random(3)
    for name, t in T.items():
        for split in ("test", "dev", "train"):
            for text in t[split]:
                add_topic(split, "ours", name, text, r)
    for line in (HERE / "human.txt").read_text(encoding="utf-8").splitlines():
        if line and line[0] != "#":
            split, topic, text = [x.strip() for x in line.split("|", 2)]
            add_topic(split, "human", topic, text, r)
    bitext(Path(sys.argv[1]) / "bitext.csv")
    for split, times in (("test", 3), ("dev", 2), ("train", 6)):
        for what, (train, test) in ORDER_ASKS.items():
            for text in (test if split == "test" else train):
                for _ in range(times):
                    order_rule(split, "hard", what, text, r)
        hard(split, random.Random({"test": 1, "dev": 2, "train": 3}[split]), {"test": 95, "dev": 57, "train": 285}[split])
    (HERE / "questions.jsonl").write_text("\n".join(json.dumps(q, ensure_ascii=False) for q in out) + "\n", encoding="utf-8")
    from collections import Counter
    for s in ("train", "dev", "test"):
        qs = [q for q in out if q["split"] == s]
        print(s, len(qs), dict(Counter(q["source"] for q in qs)), dict(Counter(q["kind"] for q in qs)))
