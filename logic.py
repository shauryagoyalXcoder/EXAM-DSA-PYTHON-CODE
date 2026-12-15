"""SkillSwap business rules.

Every rule (booking, cancelling, completing, rating, creating offers) lives in
this file, and every credit movement goes through ``_post`` so the wallet balance
and the ledger can never disagree.

Data is persisted in a JSON file (atomic writes, guarded by a lock), so it
survives page refreshes.
"""
from __future__ import annotations

import json
import os
import random
import tempfile
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

# ----------------------------------------------------------------- constants
IST = timezone(timedelta(hours=5, minutes=30))
START_CREDITS = 10
MAX_ACTIVE_BOOKINGS = 3
FULL_REFUND_HOURS = 2
MIN_COST, MAX_COST = 1, 5
CATEGORIES = ["Programming", "Design", "Music", "Languages", "Academics", "Soft Skills", "Productivity"]
LEVELS = ["Beginner", "Intermediate", "Advanced"]
DURATIONS = [30, 60]
SORT_OPTIONS = [
    "Rating: high to low",
    "Rating: low to high",
    "Credit cost: low to high",
    "Credit cost: high to low",
]
ID_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

DB_PATH = os.environ.get("SKILLSWAP_DB") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "data", "skillswap.json"
)
_LOCK = threading.RLock()


@dataclass
class Result:
    ok: bool
    message: str
    data: dict = field(default_factory=dict)


def _fail(msg: str) -> Result:
    return Result(False, msg)


# --------------------------------------------------------------------- time
def now() -> datetime:
    return datetime.now(IST)


def to_dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def to_s(dt: datetime) -> str:
    return dt.astimezone(IST).isoformat(timespec="seconds")


def fmt_dt(dt) -> str:
    if isinstance(dt, str):
        dt = to_dt(dt)
    return dt.astimezone(IST).strftime("%a %d %b, %I:%M %p")


def fmt_range(start, end) -> str:
    start = to_dt(start) if isinstance(start, str) else start
    end = to_dt(end) if isinstance(end, str) else end
    return f"{fmt_dt(start)} – {end.astimezone(IST).strftime('%I:%M %p')}"


# ------------------------------------------------------------- persistence
def save(db: dict) -> None:
    with _LOCK:
        folder = os.path.dirname(DB_PATH)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(db, f, indent=1)
        os.replace(tmp, DB_PATH)


def load() -> dict:
    with _LOCK:
        if os.path.exists(DB_PATH):
            try:
                with open(DB_PATH, encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                pass
        db = _seed(now())
        save(db)
        return db


def reset() -> None:
    with _LOCK:
        save(_seed(now()))


# ------------------------------------------------------------ ledger/wallet
def _post(db, member_id, kind, amount, booking_id, ts, note):
    """The ONLY place where credits move. Updates ledger and balance together."""
    db["counters"]["ledger"] += 1
    db["ledger"].append({
        "id": f"L{db['counters']['ledger']:04d}",
        "member_id": member_id,
        "ts": to_s(ts),
        "type": kind,  # booking | refund | earning
        "amount": amount,
        "booking_id": booking_id,
        "note": note,
    })
    db["members"][member_id]["balance"] += amount


def ledger_for(db, member_id) -> list:
    rows = [e for e in db["ledger"] if e["member_id"] == member_id]
    return sorted(rows, key=lambda e: (e["ts"], e["id"]))


def reconcile(db, member_id) -> tuple[int, int]:
    """(stored balance, starting credits + sum of ledger)."""
    computed = START_CREDITS + sum(e["amount"] for e in db["ledger"] if e["member_id"] == member_id)
    return db["members"][member_id]["balance"], computed


def active_bookings(db, member_id) -> list:
    return [b for b in db["bookings"].values() if b["learner_id"] == member_id and b["status"] == "Booked"]


# ------------------------------------------------------------------- offers
def offer_view(db, offer, at) -> dict:
    ratings = offer["ratings"]
    v = dict(offer)
    v["avg"] = round(sum(ratings) / len(ratings), 2) if ratings else None
    v["n_ratings"] = len(ratings)
    v["open_slots"] = sum(1 for s in offer["slots"] if not s["booking_id"] and to_dt(s["start"]) > at)
    v["mentor_name"] = db["members"][offer["mentor_id"]]["name"]
    return v


def search_offers(db, query="", category="All", level="All", sort=SORT_OPTIONS[0], at=None) -> list:
    at = at or now()
    q = (query or "").strip().lower()
    out = []
    for o in db["offers"].values():
        v = offer_view(db, o, at)
        if q and q not in v["title"].lower() and q not in v["mentor_name"].lower():
            continue
        if category != "All" and v["category"] != category:
            continue
        if level != "All" and v["level"] != level:
            continue
        out.append(v)
    t = lambda o: o["title"].lower()
    a = lambda o: o["avg"] or 0
    if sort == "Rating: low to high":
        out.sort(key=lambda o: (o["avg"] is None, a(o), t(o)))
    elif sort == "Credit cost: low to high":
        out.sort(key=lambda o: (o["cost"], -a(o), t(o)))
    elif sort == "Credit cost: high to low":
        out.sort(key=lambda o: (-o["cost"], -a(o), t(o)))
    else:
        out.sort(key=lambda o: (-a(o), -o["n_ratings"], t(o)))
    return out


def recommend(db, member_id, at=None, limit=3) -> list:
    """Offers in categories the member has booked before (optional feature)."""
    at = at or now()
    mine = [b for b in db["bookings"].values() if b["learner_id"] == member_id]
    seen = {b["offer_id"] for b in mine}
    cats = Counter(db["offers"][b["offer_id"]]["category"] for b in mine)
    if not cats:
        return []
    cand = [
        offer_view(db, o, at) for o in db["offers"].values()
        if o["category"] in cats and o["mentor_id"] != member_id and o["id"] not in seen
    ]
    cand = [o for o in cand if o["open_slots"] > 0]
    cand.sort(key=lambda o: (-cats[o["category"]], -(o["avg"] or 0), o["title"].lower()))
    return cand[:limit]


def leaderboard(db) -> list:
    counts = Counter(b["mentor_id"] for b in db["bookings"].values() if b["status"] == "Completed")
    rows = [(db["members"][m]["name"], n) for m, n in counts.items()]
    return sorted(rows, key=lambda r: (-r[1], r[0]))


# ------------------------------------------------------------------ booking
def _new_booking_id(db) -> str:
    while True:
        bid = "BK-" + "".join(random.choices(ID_CHARS, k=6))
        if bid not in db["bookings"]:
            return bid


def _create_booking(db, offer, slot, learner_id, ts) -> dict:
    bid = _new_booking_id(db)
    start = to_dt(slot["start"])
    end = start + timedelta(minutes=offer["duration"])
    db["bookings"][bid] = {
        "id": bid, "offer_id": offer["id"], "slot_id": slot["id"], "offer_title": offer["title"],
        "mentor_id": offer["mentor_id"], "learner_id": learner_id, "cost": offer["cost"],
        "start": slot["start"], "end": to_s(end), "status": "Booked", "created_at": to_s(ts),
        "refund": None, "rating": None, "cancelled_at": None, "completed_at": None,
    }
    slot["booking_id"] = bid
    _post(db, learner_id, "booking", -offer["cost"], bid, ts, f"Booked: {offer['title']}")
    return db["bookings"][bid]


def book(member_id, offer_id, slot_id, at=None) -> Result:
    at = at or now()
    with _LOCK:
        db = load()
        me = db["members"].get(member_id)
        offer = db["offers"].get(offer_id)
        if not me or not offer:
            return _fail("Member or offer not found.")
        slot = next((s for s in offer["slots"] if s["id"] == slot_id), None)
        if not slot:
            return _fail("That time slot does not exist.")
        if offer["mentor_id"] == member_id:
            return _fail("You can't book your own offer.")
        start = to_dt(slot["start"])
        if slot["booking_id"]:
            return _fail("Slot unavailable: another learner has already booked this slot.")
        if start <= at:
            return _fail("Slot unavailable: this time slot is in the past.")
        active = active_bookings(db, member_id)
        if len(active) >= MAX_ACTIVE_BOOKINGS:
            return _fail(f"Booking limit reached: you already have {MAX_ACTIVE_BOOKINGS} active bookings. "
                         "Complete or cancel one first.")
        end = start + timedelta(minutes=offer["duration"])
        for b in active:
            if start < to_dt(b["end"]) and to_dt(b["start"]) < end:
                return _fail(f"Time clash: this overlaps your booking {b['id']} "
                             f"({b['offer_title']}, {fmt_range(b['start'], b['end'])}).")
        if me["balance"] < offer["cost"]:
            return _fail(f"Not enough credits: this session costs {offer['cost']} "
                         f"but you only have {me['balance']}.")
        booking = _create_booking(db, offer, slot, member_id, at)
        save(db)
        return Result(True, f"Booking confirmed! Your booking ID is {booking['id']}. "
                            f"{offer['cost']} credit(s) deducted.", {"booking_id": booking["id"]})


# ------------------------------------------------------------- cancellation
def refund_for(booking, at=None):
    """Credits that would be refunded if cancelled at ``at``; None if already started."""
    at = at or now()
    start = to_dt(booking["start"])
    if at >= start:
        return None
    if start - at >= timedelta(hours=FULL_REFUND_HOURS):
        return booking["cost"]
    return booking["cost"] // 2  # 50% rounded down


def cancel(member_id, booking_id, at=None) -> Result:
    at = at or now()
    with _LOCK:
        db = load()
        b = db["bookings"].get(booking_id)
        if not b or b["learner_id"] != member_id:
            return _fail("Booking not found for this member.")
        if b["status"] != "Booked":
            return _fail(f"Only Booked sessions can be cancelled. This one is already {b['status']}.")
        refund = refund_for(b, at)
        if refund is None:
            return _fail("This session has already started, so it can no longer be cancelled.")
        full = refund == b["cost"]
        b["status"], b["refund"], b["cancelled_at"] = "Cancelled", refund, to_s(at)
        offer = db["offers"][b["offer_id"]]
        for s in offer["slots"]:
            if s["id"] == b["slot_id"]:
                s["booking_id"] = None  # slot becomes available again
        kind = "full refund" if full else f"50% refund, rounded down ({b['cost'] - refund} credit(s) not returned)"
        _post(db, member_id, "refund", refund, booking_id, at, f"Cancelled {booking_id}: {kind}")
        save(db)
        return Result(True, f"Booking {booking_id} cancelled. Refunded {refund} of {b['cost']} credit(s) "
                            f"({'full refund' if full else '50% refund'}). The slot is open again.")


# --------------------------------------------------------------- completion
def _complete_core(db, b, ts):
    b["status"], b["completed_at"] = "Completed", to_s(ts)
    _post(db, b["mentor_id"], "earning", b["cost"], b["id"], ts, f"Earned: {b['offer_title']}")


def complete(member_id, booking_id, at=None) -> Result:
    at = at or now()
    with _LOCK:
        db = load()
        b = db["bookings"].get(booking_id)
        if not b or b["mentor_id"] != member_id:
            return _fail("Booking not found on your offers.")
        if b["status"] == "Cancelled":
            return _fail("A cancelled session can't be marked as completed.")
        if b["status"] == "Completed":
            return _fail("This session is already completed.")
        if at < to_dt(b["start"]):
            return _fail(f"Too early: a session can only be completed after it starts ({fmt_dt(b['start'])}).")
        _complete_core(db, b, at)
        save(db)
        return Result(True, f"Session {booking_id} completed. {b['cost']} credit(s) added to your wallet.")


def rate(member_id, booking_id, stars) -> Result:
    with _LOCK:
        db = load()
        b = db["bookings"].get(booking_id)
        if not b or b["learner_id"] != member_id:
            return _fail("Booking not found for this member.")
        if b["status"] != "Completed":
            return _fail("You can only rate a Completed session.")
        if b["rating"] is not None:
            return _fail("You have already rated this session. Each session can be rated only once.")
        if isinstance(stars, bool) or not isinstance(stars, int) or not 1 <= stars <= 5:
            return _fail("Rating must be a whole number from 1 to 5.")
        b["rating"] = stars
        offer = db["offers"][b["offer_id"]]
        offer["ratings"].append(stars)
        save(db)
        avg = sum(offer["ratings"]) / len(offer["ratings"])
        return Result(True, f"Thanks! Rating saved. '{offer['title']}' now averages {avg:.1f}★.")


# ------------------------------------------------------------ create offers
def _add_offer(db, mentor_id, title, category, level, duration, cost, ratings, starts) -> dict:
    db["counters"]["offer"] += 1
    oid = f"o{db['counters']['offer']}"
    offer = {"id": oid, "title": title, "mentor_id": mentor_id, "category": category, "level": level,
             "duration": duration, "cost": cost, "ratings": list(ratings), "slots": []}
    for s in sorted(starts):
        _add_slot(offer, s)
    db["offers"][oid] = offer
    return offer


def _add_slot(offer, start) -> dict:
    slot = {"id": f"{offer['id']}-s{len(offer['slots']) + 1}", "start": to_s(start), "booking_id": None}
    offer["slots"].append(slot)
    return slot


def create_offer(member_id, title, category, level, duration, cost, slot_starts, at=None) -> Result:
    at = at or now()
    errors = []
    with _LOCK:
        db = load()
        if member_id not in db["members"]:
            return _fail("Unknown member.")
        title = (title or "").strip()
        if len(title) < 3:
            errors.append("Title must be at least 3 characters.")
        elif len(title) > 60:
            errors.append("Title must be 60 characters or fewer.")
        if category not in CATEGORIES:
            errors.append("Choose a valid category.")
        if level not in LEVELS:
            errors.append("Choose a valid level.")
        if duration not in DURATIONS:
            errors.append("Duration must be 30 or 60 minutes.")
        if isinstance(cost, bool) or not isinstance(cost, int) or not MIN_COST <= cost <= MAX_COST:
            errors.append(f"Credit cost must be a whole number between {MIN_COST} and {MAX_COST}.")
        starts = sorted(set(slot_starts or []))
        if not starts:
            errors.append("Add at least one time slot.")
        else:
            d = timedelta(minutes=duration if duration in DURATIONS else 60)
            mine = [(to_dt(s["start"]), to_dt(s["start"]) + timedelta(minutes=o["duration"]))
                    for o in db["offers"].values() if o["mentor_id"] == member_id for s in o["slots"]]
            prev_end = None
            for s in starts:
                if s <= at:
                    errors.append(f"Slot {fmt_dt(s)} is in the past.")
                elif s > at + timedelta(days=7):
                    errors.append(f"Slot {fmt_dt(s)} is more than 7 days away.")
                if any(s < e and a < s + d for a, e in mine):
                    errors.append(f"Slot {fmt_dt(s)} overlaps another session you teach.")
                if prev_end and s < prev_end:
                    errors.append(f"Slot {fmt_dt(s)} overlaps another slot in this offer.")
                prev_end = s + d
        if errors:
            return _fail("Offer not created. " + " ".join(f"• {e}" for e in errors))
        offer = _add_offer(db, member_id, title, category, level, duration, cost, [], starts)
        save(db)
        return Result(True, f"Offer '{title}' created with {len(starts)} slot(s).", {"offer_id": offer["id"]})


# --------------------------------------------------------------------- seed
MEMBERS = [("m1", "Aarav Mehta"), ("m2", "Diya Nair"), ("m3", "Rohan Iyer"),
           ("m4", "Sara Khan"), ("m5", "Kabir Singh"), ("m6", "Meera Joshi")]

# title, mentor, category, level, duration, cost, seed ratings, [(day offset, "HH:MM")]
OFFER_SEED = [
    ("Python for Absolute Beginners", "m2", "Programming", "Beginner", 60, 3, [5, 4, 5, 5],
     [(1, "10:00"), (2, "10:00"), (4, "16:00"), (6, "11:00")]),
    ("Guitar Chords in One Hour", "m3", "Music", "Beginner", 60, 2, [4, 5, 4],
     [(1, "18:00"), (3, "18:00"), (5, "17:00")]),
    ("Figma UI Basics", "m4", "Design", "Beginner", 60, 3, [5, 5, 4, 4, 5],
     [(1, "15:00"), (2, "10:30"), (5, "15:00")]),
    ("Spoken Spanish Starter", "m1", "Languages", "Beginner", 30, 1, [4, 4, 5],
     [(1, "09:00"), (2, "09:00"), (3, "09:00"), (4, "09:00")]),
    ("Data Structures Deep Dive", "m5", "Programming", "Advanced", 60, 5, [5, 5, 5, 4],
     [(2, "19:00"), (4, "19:00"), (6, "19:00")]),
    ("Calculus Problem Clinic", "m6", "Academics", "Intermediate", 60, 4, [4, 4, 3, 5],
     [(1, "20:00"), (3, "20:00"), (5, "20:00")]),
    ("Photo Editing with Lightroom", "m1", "Design", "Intermediate", 30, 2, [4, 5],
     [(2, "12:00"), (5, "12:00"), (7, "12:00")]),
    ("Public Speaking Confidence", "m4", "Soft Skills", "Intermediate", 60, 3, [5, 4, 5],
     [(3, "17:00"), (5, "16:00"), (7, "17:00")]),
    ("Excel Formulas & Dashboards", "m3", "Productivity", "Intermediate", 30, 2, [4, 4, 4, 5],
     [(1, "13:00"), (2, "14:00"), (4, "13:00")]),
    ("French Conversation Practice", "m6", "Languages", "Intermediate", 30, 2, [5, 4],
     [(2, "09:30"), (4, "09:30"), (6, "09:30")]),
    ("Machine Learning Foundations", "m2", "Programming", "Advanced", 60, 5, [5, 4, 5],
     [(3, "14:00"), (5, "14:00")]),
    ("Piano: Reading Sheet Music", "m5", "Music", "Intermediate", 60, 3, [4, 3, 4],
     [(1, "11:00"), (3, "11:00"), (6, "16:00")]),
    ("Resume & Interview Coaching", "m1", "Soft Skills", "Advanced", 60, 4, [5, 5, 4],
     [(2, "16:00"), (4, "11:00")]),
    ("Intro to Statistics", "m3", "Academics", "Beginner", 30, 1, [],
     [(3, "10:00"), (5, "10:00")]),
    ("Video Editing with DaVinci", "m4", "Design", "Intermediate", 30, 2, [5, 5],
     [(2, "18:00"), (3, "18:00")]),  # seeded as Fully Booked
    ("Git & GitHub Crash Course", "m2", "Programming", "Beginner", 30, 3, [4, 5], []),  # near-term slots added below
]


def _at(ref, day, hhmm):
    h, m = map(int, hhmm.split(":"))
    return ref.astimezone(IST).replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=day)


def _ceil5(dt):
    dt = dt.replace(second=0, microsecond=0)
    return dt + timedelta(minutes=(-dt.minute) % 5)


def _seed(ref) -> dict:
    db = {"version": 1, "members": {}, "offers": {}, "bookings": {}, "ledger": [],
          "counters": {"ledger": 0, "offer": 0}}
    for mid, name in MEMBERS:
        db["members"][mid] = {"id": mid, "name": name, "balance": START_CREDITS}
    by_title = {}
    for title, mentor, cat, lvl, dur, cost, ratings, slots in OFFER_SEED:
        by_title[title] = _add_offer(db, mentor, title, cat, lvl, dur, cost, ratings,
                                     [_at(ref, d, t) for d, t in slots])

    # Near-term slots so the 2-hour refund rule can be tried right away.
    git = by_title["Git & GitHub Crash Course"]
    _add_slot(git, _ceil5(ref + timedelta(minutes=95)))   # < 2 h away  -> 50% refund if cancelled
    _add_slot(git, _ceil5(ref + timedelta(hours=5)))      # > 2 h away  -> full refund if cancelled

    # History so the mentor/rating flows can be tried without waiting.
    # 1) Kabir booked a session that has just started -> mentor Diya can complete it now.
    py = by_title["Python for Absolute Beginners"]
    running = _add_slot(py, (ref - timedelta(minutes=40)).replace(second=0, microsecond=0))
    _create_booking(db, py, running, "m5", ref - timedelta(days=2))

    # 2) Meera's piano session (mentor Kabir) finished yesterday and is waiting for her rating.
    #    Members m1-m4 stay "clean" with exactly 10 credits.
    pn = by_title["Piano: Reading Sheet Music"]
    past = _add_slot(pn, (ref - timedelta(hours=26)).replace(second=0, microsecond=0))
    bk = _create_booking(db, pn, past, "m6", ref - timedelta(days=3))
    _complete_core(db, bk, ref - timedelta(hours=25))

    # 3) A fully booked offer.
    fb = by_title["Video Editing with DaVinci"]
    _create_booking(db, fb, fb["slots"][0], "m5", ref - timedelta(days=1))
    _create_booking(db, fb, fb["slots"][1], "m6", ref - timedelta(hours=20))
    return db
