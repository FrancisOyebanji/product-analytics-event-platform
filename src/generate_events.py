"""Synthetic client event stream for a family-of-apps social product.

Users generate sessions and events (session_start -> impressions -> engagements
-> occasional post_create) across surfaces and apps over a date range. The
generator injects realistic LOGGING DEFECTS (missing fields, bad enums, wrong
types, unknown event types, a schema-drift day) so the logging validator and the
AI log-assistant have real issues to catch. Includes PII fields to govern.

All data is synthetic; no real users or events are represented.
"""
from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 1337
N_USERS = 6000
DAYS = 30
START = date(2025, 6, 1)

APPS = ["facebook", "instagram", "threads", "messenger"]
SURFACES = ["feed", "reels", "stories", "messenger", "search"]
DEVICES = ["ios", "android", "web"]
COUNTRIES = ["US", "IN", "BR", "ID", "MX", "NG", "GB", "DE"]
CONTENT_TYPES = ["post", "reel", "ad", "story"]
ACTIONS = ["like", "comment", "share", "save", "click"]


def _uid(i): return f"u{i:07d}"


def generate(out_dir: str = "data") -> None:
    rng = random.Random(SEED)
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)

    # Assign each user a signup day and an engagement propensity (for retention curves)
    users = {}
    for i in range(N_USERS):
        signup = START + timedelta(days=rng.randrange(DAYS))
        users[_uid(i)] = {
            "signup": signup,
            "engagement": rng.betavariate(2, 3),          # 0..1 stickiness
            "home_app": rng.choice(APPS),
            "country": rng.choice(COUNTRIES),
            "device": rng.choice(DEVICES),
        }

    events = []
    eid = 0

    def emit(ev):
        nonlocal eid
        ev["event_id"] = f"e{eid:09d}"
        eid += 1
        events.append(ev)

    for d in range(DAYS):
        day = START + timedelta(days=d)
        drift_day = (d == 18)   # a logging regression on day 18 (bad enum rollout)
        for uid, u in users.items():
            if day < u["signup"]:
                continue
            # daily active with prob tied to engagement, decaying since signup
            days_since = (day - u["signup"]).days
            p_active = u["engagement"] * (0.9 ** (days_since / 7))
            if rng.random() > p_active:
                continue
            sid = f"s{uid}_{d}"
            ts = f"{day.isoformat()}T{rng.randint(0,23):02d}:{rng.randint(0,59):02d}:00"
            app = u["home_app"] if rng.random() < 0.8 else rng.choice(APPS)
            base = {"user_id": uid, "session_id": sid, "event_ts": ts,
                    "surface": rng.choice(SURFACES), "app": app, "country": u["country"]}

            emit({**base, "event_type": "session_start", "device": u["device"]})
            n_imp = rng.randint(3, 25)
            for pos in range(n_imp):
                ctype = rng.choice(CONTENT_TYPES)
                if drift_day and rng.random() < 0.4:
                    ctype = "REEL_V2"   # drift: new unregistered enum value
                emit({**base, "event_type": "impression",
                      "content_id": f"c{rng.randrange(500000)}", "position": pos,
                      "content_type": ctype})
                if rng.random() < 0.18 * (0.5 + u["engagement"]):
                    emit({**base, "event_type": "engagement",
                          "content_id": f"c{rng.randrange(500000)}",
                          "action": rng.choice(ACTIONS)})
            if rng.random() < 0.05 * u["engagement"]:
                emit({**base, "event_type": "post_create",
                      "content_id": f"c{rng.randrange(500000)}", "has_media": rng.random() < 0.7})

    # Inject additional logging defects (~1.5%)
    for _ in range(int(len(events) * 0.006)):
        events[rng.randrange(len(events))].pop("user_id", None)        # missing required
    for _ in range(int(len(events) * 0.004)):
        events[rng.randrange(len(events))]["surface"] = "unknown_surf"  # bad enum
    for _ in range(int(len(events) * 0.003)):
        ev = events[rng.randrange(len(events))]
        if ev.get("event_type") == "impression":
            ev["position"] = "3"                                       # wrong type (str)
    for _ in range(60):
        events.append({"event_type": "mystery_click", "user_id": _uid(rng.randrange(N_USERS)),
                       "session_id": "sX", "event_ts": "2025-06-10T00:00:00"})  # unknown type

    rng.shuffle(events)
    Path(out / "raw_events.json").write_text(json.dumps(events))
    # user dim for joins
    with open(out / "users.csv", "w") as fh:
        fh.write("user_id,signup_date,home_app,country,device\n")
        for uid, u in users.items():
            fh.write(f"{uid},{u['signup'].isoformat()},{u['home_app']},{u['country']},{u['device']}\n")
    print(f"Wrote {len(events):,} raw events and {N_USERS:,} users to {out}/")


if __name__ == "__main__":
    generate()
