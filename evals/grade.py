"""Says whether an answer is right, without a model: the needed facts are in it, it says yes or no the right way round,
and a question for a person went to one. Checked against reading by eye, see evals/results/by_eye.json."""
import re

NO = re.compile(r"\b(no|not|can.?t|cannot|won.?t|don.?t|doesn.?t|isn.?t|unable|too late|only|expired|unfortunately|over|past)\b", re.I)
REFUSES = re.compile(r"^\W*no\b(?!t)|\b(can.?t|cannot|unable|not possible|don.?t (?:have|offer|allow))\b", re.I)
LATER = re.compile(r"\btoo (?:late|long)\b|\b(?:can.?t|cannot)\b[^.!?]*\b(?:now|yet|anymore|any more)\b", re.I)  # states the rule first, refuses after it
HELPS = re.compile(r"\byou can\b(?! (?:only|not))|\bbut\b|yourself", re.I)


# The needed fact can be there next to a false one. These false ones turned up while reading dev answers.
FALSE = re.compile(r"9:00(?: ?am)? (?:to|until|and|-|–) (?!17:30|5:30)\d|(?:unsubscribe|stop|cancel)\b[^.]*\benter(?:ing)? your email|invoices?\b[^.]*€4[.,]50", re.I)


def first(answer):
    return re.split(r"(?<=[.!?])\s", answer.strip())[0]


def said(answer):
    """Yes or no, as the customer would read it."""
    m = re.match(r"\W*(yes|no)\b", answer, re.I)
    return m[1].lower() == "yes" if m else not (NO.search(first(answer)) or LATER.search(answer))


def tone_ok(tone, answer):
    if tone == "can":  # it can be done, so the answer mustn't refuse, unless it goes on to say how
        return not REFUSES.search(first(answer)) or bool(HELPS.search(answer))
    if tone == "cannot":
        return not re.match(r"\W*yes\b", answer, re.I) and bool(NO.search(answer))
    return True


def grade(q, answer, person):
    """'right', 'wrong', or 'passed on' when a person got a question that could have been answered."""
    if q["person"]:
        return "right" if person else "wrong"
    if person:
        return "passed on"
    ok = not FALSE.search(answer) and all(re.search(m, answer, re.I) for m in q["must"]) and (q["yes"] is None or said(answer) == q["yes"]) and tone_ok(q.get("tone"), answer)
    return "right" if ok else "wrong"
