"""SkillSwap – Peer Skill Exchange & Time-Credit Platform (Streamlit UI).

All rules live in logic.py; this file only draws screens and calls those rules.
"""
import html
from datetime import datetime, time, timedelta

import pandas as pd
import streamlit as st

import logic as L

# Student roll number
ROLL_NUMBER = "2601030167"

st.set_page_config(page_title="SkillSwap", page_icon="🔄", layout="wide")

st.markdown(
    """
<style>
.ss-hero{display:flex;justify-content:space-between;align-items:center;gap:1rem;flex-wrap:wrap;
  padding:1rem 1.25rem;border-radius:14px;background:linear-gradient(135deg,#5b4bdb,#8e6bff);margin-bottom:1rem}
.ss-hero .ss-h{font-size:1.7rem;font-weight:800;color:#fff;line-height:1.2}
.ss-hero .ss-sub{color:#fff;opacity:.95;margin-top:.15rem}
.ss-roll{background:rgba(255,255,255,.22);color:#fff;padding:.4rem .9rem;border-radius:999px;font-weight:600}
.ss-title{font-weight:700;font-size:1.08rem;margin-bottom:.1rem}
.ss-badge{display:inline-block;padding:.12rem .6rem;border-radius:999px;font-size:.8rem;margin:0 .3rem .3rem 0;
  background:rgba(128,128,128,.2)}
.ss-badge.cost{background:rgba(108,92,231,.25);font-weight:600}
.ss-badge.ok{background:rgba(46,160,67,.25)}
.ss-badge.bad{background:rgba(229,62,62,.28);font-weight:700}
.ss-badge.info{background:rgba(31,111,235,.25)}
</style>
""",
    unsafe_allow_html=True,
)

PAGES = ["Marketplace", "Wallet", "My Sessions", "Mentor Desk"]
PAGE_ICONS = {"Marketplace": "🛒", "Wallet": "💳", "My Sessions": "📅", "Mentor Desk": "🎓"}
esc = html.escape


# ------------------------------------------------------------------ helpers
def badge(text, cls=""):
    return f"<span class='ss-badge {cls}'>{esc(str(text))}</span>"


def set_msg(key, ok, msg):
    """Remember a result so it can be shown right next to the button that caused it."""
    st.session_state.setdefault("_msgs", {})[key] = (ok, msg)


def show_msg(key):
    m = st.session_state.get("_msgs", {}).pop(key, None)
    if m:
        (st.success if m[0] else st.error)(m[1], icon="✅" if m[0] else "🚫")


def rating_text(o):
    return f"★ {o['avg']:.1f} ({o['n_ratings']})" if o["avg"] is not None else "No ratings yet"


def status_badge(status):
    return badge(status, {"Booked": "info", "Completed": "ok", "Cancelled": "bad"}.get(status, ""))


def do_reset():
    L.reset()
    st.session_state.update(reset_ok=False, new_slots=[], _msgs={})
    st.session_state["_flash"] = "Demo data restored: all members, offers, bookings and ledgers are back to the start."


# --------------------------------------------------------------------- pages
def page_market(db, me, at):
    st.subheader("🛒 Skill Marketplace")
    recs = L.recommend(db, me, at)
    if recs:
        with st.expander("✨ Recommended for you (categories you've booked before)"):
            for o in recs:
                st.write(f"**{o['title']}** · {o['category']} · {o['level']} · {o['cost']} credit(s) · "
                         f"{rating_text(o)} · by {o['mentor_name']}")

    c1, c2, c3, c4 = st.columns([2, 1.2, 1.2, 1.4])
    q = c1.text_input("Search by title or mentor", key="f_q", placeholder="e.g. Python or Diya")
    cat = c2.selectbox("Category", ["All"] + L.CATEGORIES, key="f_cat")
    lvl = c3.selectbox("Level", ["All"] + L.LEVELS, key="f_lvl")
    sort = c4.selectbox("Sort by", L.SORT_OPTIONS, key="f_sort")

    offers = L.search_offers(db, q, cat, lvl, sort, at)
    st.caption(f"Showing {len(offers)} of {len(db['offers'])} offers · all times IST")
    if not offers:
        st.info("No offers match your search and filters. Try clearing the search box or choosing 'All'.")
        return
    cols = st.columns(2)
    for i, o in enumerate(offers):
        with cols[i % 2]:
            offer_card(db, me, o, at)


def offer_card(db, me, o, at):
    fully = o["open_slots"] == 0
    with st.container(border=True):
        st.markdown(f"<div class='ss-title'>{esc(o['title'])}</div>", unsafe_allow_html=True)
        st.caption(f"Mentor: {o['mentor_name']}")
        avail = badge("Fully Booked", "bad") if fully else badge(f"{o['open_slots']} open slot(s)", "ok")
        st.markdown(
            badge(o["category"]) + badge(o["level"]) + badge(f"{o['duration']} min")
            + badge(f"{o['cost']} credit(s)", "cost") + badge(rating_text(o)) + avail,
            unsafe_allow_html=True,
        )
        future = [s for s in o["slots"] if L.to_dt(s["start"]) > at]
        if fully:
            st.caption("No open time slots right now.")
        else:
            if o["mentor_id"] == me:
                st.caption("This is your own offer, so you can't book it.")
            labels = {}
            for s in future:
                start = L.to_dt(s["start"])
                end = start + timedelta(minutes=o["duration"])
                tag = "Taken" if s["booking_id"] else "Open"
                labels[s["id"]] = f"{L.fmt_dt(start)} – {end.strftime('%I:%M %p')} · {tag}"
            first_open = next((i for i, s in enumerate(future) if not s["booking_id"]), 0)
            st.selectbox("Time slot", [s["id"] for s in future], index=first_open,
                         format_func=lambda sid, labels=labels: labels[sid], key=f"slot_{o['id']}")
        if st.button("Fully Booked" if fully else "Book this slot", key=f"book_{o['id']}",
                     disabled=fully, type="primary", width="stretch"):
            res = L.book(me, o["id"], st.session_state[f"slot_{o['id']}"])
            set_msg(f"book_{o['id']}", res.ok, res.message)
            st.rerun()
        show_msg(f"book_{o['id']}")


def page_wallet(db, me, at):
    st.subheader("💳 Credit Wallet")
    entries = L.ledger_for(db, me)
    net = sum(e["amount"] for e in entries)
    stored, computed = L.reconcile(db, me)
    c1, c2, c3 = st.columns(3)
    c1.metric("Starting credits", L.START_CREDITS)
    c2.metric("Ledger total", f"{net:+d}")
    c3.metric("Current balance", stored)
    if stored == computed:
        st.success(f"Ledger reconciles: {L.START_CREDITS} starting + ({net:+d}) ledger = {computed} credits.", icon="✅")
    else:
        st.error("Balance does not match the ledger!")
    if not entries:
        st.info("No transactions yet. Book a session in the Marketplace to see your first ledger entry.")
        return
    rows, running = [], L.START_CREDITS
    for e in entries:
        running += e["amount"]
        b = db["bookings"].get(e["booking_id"])
        rows.append({
            "Date": L.fmt_dt(e["ts"]),
            "Type": e["type"].capitalize(),
            "Amount": e["amount"],
            "Session": f"{e['booking_id']} · {b['offer_title']}" if b else "",
            "Details": e["note"],
            "Balance after": running,
        })
    df = pd.DataFrame(rows[::-1])
    st.dataframe(df, hide_index=True, width="stretch",
                 column_config={"Amount": st.column_config.NumberColumn(format="%+d")})
    st.download_button("⬇️ Download ledger (CSV)", df.to_csv(index=False),
                       file_name=f"ledger_{me}.csv", mime="text/csv")


def page_sessions(db, me, at):
    st.subheader("📅 My Sessions")
    mine = [b for b in db["bookings"].values() if b["learner_id"] == me]
    status = st.radio("Show", ["All", "Booked", "Completed", "Cancelled"], horizontal=True, key="s_filter")
    if status != "All":
        mine = [b for b in mine if b["status"] == status]
    if not mine:
        st.info("No sessions here yet. Head to the Marketplace to book your first one."
                if status == "All" else f"You have no {status} sessions.")
        return
    order = {"Booked": 0, "Completed": 1, "Cancelled": 2}
    mine.sort(key=lambda b: (order[b["status"]], b["start"]))
    for b in mine:
        mentor = db["members"][b["mentor_id"]]["name"]
        with st.container(border=True):
            left, right = st.columns([3, 2])
            with left:
                st.markdown(f"<div class='ss-title'>{esc(b['offer_title'])}</div>", unsafe_allow_html=True)
                st.markdown(status_badge(b["status"]) + badge(f"ID {b['id']}") + badge(f"{b['cost']} credit(s)", "cost"),
                            unsafe_allow_html=True)
                st.caption(f"Mentor: {mentor} · {L.fmt_range(b['start'], b['end'])}")
            with right:
                if b["status"] == "Booked":
                    refund = L.refund_for(b, at)
                    if refund is None:
                        st.caption("Session already started: it can't be cancelled now. "
                                   "Waiting for the mentor to mark it completed.")
                    else:
                        kind = "full refund" if refund == b["cost"] else "50% refund, rounded down"
                        st.caption(f"Cancel now → {refund} of {b['cost']} credit(s) back ({kind}).")
                    if st.button("Cancel session", key=f"cancel_{b['id']}", disabled=refund is None):
                        res = L.cancel(me, b["id"])
                        set_msg(b["id"], res.ok, res.message)
                        st.rerun()
                elif b["status"] == "Completed":
                    if b["rating"] is None:
                        stars = st.radio("Your rating", [1, 2, 3, 4, 5], horizontal=True,
                                         format_func=lambda n: "★" * n, key=f"stars_{b['id']}", index=4)
                        if st.button("Submit rating", key=f"rate_{b['id']}"):
                            res = L.rate(me, b["id"], stars)
                            set_msg(b["id"], res.ok, res.message)
                            st.rerun()
                    else:
                        st.write("Your rating: " + "★" * b["rating"] + "☆" * (5 - b["rating"]))
                else:
                    st.caption(f"Refunded {b['refund']} of {b['cost']} credit(s).")
            show_msg(b["id"])


def page_mentor(db, me, at):
    st.subheader("🎓 Mentor Desk")

    # --- bookings on my offers
    st.markdown("#### Bookings on my offers")
    incoming = sorted([b for b in db["bookings"].values() if b["mentor_id"] == me], key=lambda b: b["start"])
    if not incoming:
        st.info("No one has booked your offers yet.")
    for b in incoming:
        learner = db["members"][b["learner_id"]]["name"]
        with st.container(border=True):
            left, right = st.columns([3, 2])
            with left:
                st.markdown(f"<div class='ss-title'>{esc(b['offer_title'])}</div>", unsafe_allow_html=True)
                st.markdown(status_badge(b["status"]) + badge(f"ID {b['id']}") + badge(f"{b['cost']} credit(s)", "cost"),
                            unsafe_allow_html=True)
                st.caption(f"Learner: {learner} · {L.fmt_range(b['start'], b['end'])}")
            with right:
                if b["status"] == "Booked":
                    if st.button("Mark as completed", key=f"done_{b['id']}", type="primary"):
                        res = L.complete(me, b["id"])
                        set_msg(f"mb_{b['id']}", res.ok, res.message)
                        st.rerun()
                elif b["status"] == "Completed":
                    st.caption(f"Completed: {b['cost']} credit(s) earned.")
                else:
                    st.button("Mark as completed", key=f"done_{b['id']}", disabled=True)
                    st.caption("Cancelled sessions can't be completed.")
            show_msg(f"mb_{b['id']}")

    # --- create an offer
    st.markdown("#### Create a new offer")
    v = st.session_state.setdefault("form_v", 0)
    slots = st.session_state.setdefault("new_slots", [])
    with st.container(border=True):
        title = st.text_input("Title", key=f"t_{v}", placeholder="e.g. Intro to Docker")
        c1, c2, c3, c4 = st.columns(4)
        category = c1.selectbox("Category", L.CATEGORIES, key=f"c_{v}")
        level = c2.selectbox("Level", L.LEVELS, key=f"l_{v}")
        duration = c3.radio("Duration (minutes)", L.DURATIONS, horizontal=True, key=f"d_{v}")
        cost = c4.number_input("Credit cost (1 to 5)", min_value=0, max_value=20, value=2, step=1, key=f"k_{v}")

        st.markdown("**Time slots** (within the next 7 days; add at least one)")
        s1, s2, s3 = st.columns([2, 2, 1])
        day = s1.date_input("Slot date", value=(at + timedelta(days=1)).date(), min_value=at.date(),
                            max_value=(at + timedelta(days=7)).date(), key=f"sd_{v}")
        tm = s2.time_input("Slot start time", value=time(10, 0), step=900, key=f"st_{v}")
        s3.write("")
        s3.write("")
        if s3.button("➕ Add slot", key=f"add_{v}", width="stretch"):
            iso = L.to_s(datetime.combine(day, tm, tzinfo=L.IST))
            if iso not in slots:
                slots.append(iso)
                slots.sort()
            st.rerun()
        for i, iso in enumerate(list(slots)):
            r1, r2 = st.columns([5, 1])
            r1.write(f"🕒 {L.fmt_dt(iso)}")
            if r2.button("✖", key=f"rm_{v}_{i}", help="Remove this slot"):
                slots.remove(iso)
                st.rerun()
        if not slots:
            st.caption("No slots added yet.")

        if st.button("Create offer", type="primary", key=f"create_{v}"):
            res = L.create_offer(me, title, category, level, duration, int(cost), [L.to_dt(s) for s in slots], at)
            if res.ok:
                st.session_state.new_slots = []
                st.session_state.form_v = v + 1
            set_msg("create", res.ok, res.message)
            st.rerun()
        show_msg("create")

    # --- my offers
    st.markdown("#### My offers")
    mine = [L.offer_view(db, o, at) for o in db["offers"].values() if o["mentor_id"] == me]
    if not mine:
        st.info("You haven't created any offers yet.")
    for o in mine:
        with st.expander(f"{o['title']} · {o['cost']} credit(s) · {o['duration']} min · {o['open_slots']} open slot(s)"):
            for s in o["slots"]:
                start = L.to_dt(s["start"])
                if s["booking_id"]:
                    b = db["bookings"][s["booking_id"]]
                    state = f"Booked by {db['members'][b['learner_id']]['name']} ({b['status']})"
                else:
                    state = "Past, unbooked" if start <= at else "Open"
                st.write(f"• {L.fmt_range(start, start + timedelta(minutes=o['duration']))}: {state}")

    # --- leaderboard
    with st.expander("🏆 Top mentors (by completed sessions)"):
        board = L.leaderboard(db)
        if board:
            st.dataframe(pd.DataFrame(board, columns=["Mentor", "Completed sessions"]), hide_index=True,
                         width="stretch")
        else:
            st.caption("No completed sessions yet.")


PAGE_FUNCS = {"Marketplace": page_market, "Wallet": page_wallet,
              "My Sessions": page_sessions, "Mentor Desk": page_mentor}

# --------------------------------------------------------------------- shell
db = L.load()
members = db["members"]
ids = list(members)
qp = st.query_params
if "member" not in st.session_state:
    st.session_state.member = qp.get("member") if qp.get("member") in members else ids[0]
if "page" not in st.session_state:
    st.session_state.page = qp.get("page") if qp.get("page") in PAGES else PAGES[0]

with st.sidebar:
    st.markdown("### 🔄 SkillSwap")
    st.selectbox("Acting as (demo member)", ids, key="member",
                 format_func=lambda i: f"{members[i]['name']} ({members[i]['balance']} cr)")
    me = st.session_state.member
    n_active = len(L.active_bookings(db, me))
    c1, c2 = st.columns(2)
    c1.metric("Balance", f"{members[me]['balance']} cr")
    c2.metric("Active", f"{n_active}/{L.MAX_ACTIVE_BOOKINGS}")
    st.radio("Go to", PAGES, key="page", format_func=lambda p: f"{PAGE_ICONS[p]} {p}")
    st.caption("All times are IST (UTC+5:30).")
    with st.expander("⚙️ Demo controls"):
        st.caption("Restores sample members, offers and fresh near-term slots. Use it right before a demo.")
        st.checkbox("Yes, wipe all data and restore the sample data", key="reset_ok")
        st.button("Reset demo", disabled=not st.session_state.get("reset_ok", False), on_click=do_reset)

st.query_params["member"] = st.session_state.member
st.query_params["page"] = st.session_state.page

# Landing header with roll number (visible on every page).
st.markdown(
    f"""<div class='ss-hero'><div><div class='ss-h'>🔄 SkillSwap</div>
<div class='ss-sub'>Peer skill exchange &amp; time-credit platform · Teach one hour. Learn one hour. Keep every credit honest.</div></div>
<div class='ss-roll'>Roll No: {esc(ROLL_NUMBER)}</div></div>""",
    unsafe_allow_html=True,
)
st.caption(f"Signed in as **{members[me]['name']}** (demo member, no login needed). Switch members from the sidebar to test both sides of a session.")
if "_flash" in st.session_state:
    st.success(st.session_state.pop("_flash"), icon="✅")

PAGE_FUNCS[st.session_state.page](db, me, L.now())
