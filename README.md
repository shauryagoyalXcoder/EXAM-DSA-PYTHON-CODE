# SkillSwap – Peer Skill Exchange & Time-Credit Platform (Streamlit)

Roll number: 2601030167 (shown in the header of every page).

## Run locally
```
pip install -r requirements.txt
streamlit run app.py
python test_logic.py      # business rule regression tests
python smoke_test.py      # UI smoke test
```

## Deploy on Streamlit Community Cloud
1. Roll number is already configured in `app.py`.
2. Push this folder to a public GitHub repo (`data/` is git-ignored on purpose).
3. Go to share.streamlit.io → **Create app** → pick the repo, branch, main file `app.py` → **Deploy**.
4. Open the URL in an incognito window to confirm it works without sign-in.
5. Right before your demo, open the sidebar → Demo controls → **Reset demo** to get fresh near-term slots.

## Files
- `logic.py` – every rule (booking blocks, 2-hour refund, completion, rating, offer validation) and the only place credits move (`_post`), so wallet and ledger cannot disagree.
- `app.py` – Streamlit screens (Marketplace, Wallet, My Sessions, Mentor Desk).
- `data/skillswap.json` – created on first run; this is the persistence layer.

## Demo members
| Member | Notes |
|---|---|
| Aarav, Diya, Rohan, Sara | Fresh: exactly 10 credits |
| Kabir | Has a session that just started (Diya can complete it) and is a mentor |
| Meera | Has a completed Piano session waiting for her rating |

## Self-test walkthrough
| Scenario | How |
|---|---|
| Book 3-credit with 10 credits → 7 | Aarav → Marketplace → Python for Absolute Beginners → Book |
| Not enough credits | Sara books two 5-credit sessions (ML, Data Structures), then any other |
| Own offer | Diya → Python offer → Book |
| Slot taken | After Aarav books a slot, Rohan picks the same slot (labelled "Taken") |
| 4th active booking | Rohan books 3 non-overlapping sessions, then a 4th |
| Overlap | Python day-2 10:00 (60 min) vs Figma day-2 10:30 |
| Fully Booked | "Video Editing with DaVinci" (button disabled) |
| 50% refund | Book "Git & GitHub Crash Course" first slot (starts in ~95 min), cancel → 3 cr gives 1 back |
| Full refund | Same offer, second slot (starts in ~5 h), cancel → 3 back; slot reopens |
| Mentor completes | Diya → Mentor Desk → Kabir's running Python session → Mark as completed |
| Too early / cancelled | Mark a future booking completed → blocked; cancelled → button disabled |
| Rate once | Meera → My Sessions → rate Piano; second attempt impossible |
| No slot offer | Mentor Desk → Create offer without slots → rejected |
| Refresh | Reload the page: balances, bookings, ratings, offers remain |

## Short note for submission
**Completed:** all 5 modules, 14+ validations with clear messages, wallet/ledger reconciliation shown live, persistence, reset-demo, CSV ledger export, recommendations, leaderboard.
**AI tools used:** Claude.
**Known issues / design choices:**
- Persistence is a JSON file on the server. It survives refreshes, but Streamlit Community Cloud may wipe it when the app sleeps/reboots (use Reset demo to restore). All visitors share one dataset.
- On a 50% refund the un-refunded credits are not paid to anyone (credits go to the mentor only on completion, per the brief); the ledger note says how many were kept back.
- A session that has already started can't be cancelled by the learner.
- Slots can only be created within the next 7 days. Times use IST.
