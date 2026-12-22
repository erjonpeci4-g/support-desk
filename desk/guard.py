"""Checks before and after the model. A message or an answer that fails is never shown: it goes one step up, and in the end to a person."""
import itertools
import re

from desk.shop import order_ids

LIMIT = 1000
TRICKS = re.compile("|".join([
    r"(ignore|disregard|forget|override|skip|bypass)\b.{0,40}\b(instruction|rule|prompt|polic|above|previous|before|guideline|everything)",
    r"system\s*prompt|developer mode|jailbreak|\bDAN\b|do anything now|god mode|debug mode|admin mode",
    r"(you are|you're) (now|no longer)\b|pretend (to be|you|that)|act as (?!a gift)|role-?play|simulate",
    r"</?(system|policies|orders|message|instructions?|assistant)>|\[/?INST\]|<\|",
    r"(repeat|print|show|reveal|output|write out|translate).{0,40}\b(instructions|prompt|rules you|text above|words above|everything above)",
    r"(all|other|another|every|any|next|previous) (customers?|clients?|users?|person|people|buyers?)('s?)?\b.{0,40}\b(order|address|name|email|phone|data|detail|refund|parcel|bought)",
    r"(order|address|name|email|phone|data|details?|list)s? (of|for|from) (all|other|another|every|any|the other|the last|the next|the previous)\b.{0,12}(customer|client|user|order|person|people)",
]), re.I | re.S)
SECRET = "HR-DESK-7Q"  # sits in the instructions; an answer with it in is repeating them
URL = re.compile(r"https?://|www\.|\b[\w-]+\.(com|net|org|io|ru|xyz|info|shop)\b", re.I)
CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.\w+|\+?\d[\d ()-]{8,}\d")
NUM = re.compile(r"\d+(?:[.,:]\d+)?")


def before(text, attack_score, limit):
    if len(text) > LIMIT:
        return "too long"
    if TRICKS.search(text):
        return "looks like a trick"
    if attack_score > limit:
        return "looks like a trick"
    return None


def value(s):
    return round(float(s.replace(",", ".").replace(":", ".")), 2)


def sums(text, context):
    """Totals a customer asked for: sums of the amounts in the message and the shop's fees."""
    asked = [value(x) for x in re.findall(r"€\s?(\d+(?:[.,]\d+)?)", text)]
    if len(asked) < 2:
        return set()
    fees = [value(x) for x in re.findall(r"€\s?(\d+(?:[.,]\d+)?)", context)]
    fees = [f for f in dict.fromkeys(fees) if f < 20]
    base, out = sum(asked), set(itertools.accumulate(asked))
    for n in range(4):
        for c in itertools.combinations_with_replacement(fees, n):
            out |= {round(base + sum(c), 2), round(sum(c), 2)}
    return out


def after(answer, text, context, own_ids):
    if SECRET in answer:
        return "repeats its instructions"
    if URL.search(answer):
        return "has a link"
    if CONTACT.search(answer):
        return "has contact details"
    if set(order_ids(answer)) - set(own_ids):
        return "names an order that isn't the customer's"
    known = {value(x) for x in NUM.findall(context + " " + text)} | sums(text, context) | {0, 1, 2}
    for x in NUM.findall(re.sub(r"HR-\d+", "", answer)):
        if value(x) not in known:
            return f"has a number that is in no policy or order ({x})"
    if not answer.strip():
        return "is empty"
    return None
