"""Synthetic data generator for the StreamPulse source database.

Two modes:
  backfill     create users, the content catalogue, subscriptions and N days of watch events
  incremental  simulate the last few minutes of activity (new events, sign-ups, plan changes)

Run from the repo root (or inside the Airflow container):
  python -m streampulse.generator backfill --users 50000 --content 3000 --events 2000000 --days 90
  python -m streampulse.generator incremental --events 5000 --minutes 15
"""
from __future__ import annotations

import argparse
import io
import logging
import uuid
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

PLAN_PRICES = {"free": 0.0, "basic": 7.99, "standard": 12.99, "premium": 17.99}
PLANS = list(PLAN_PRICES)
PLAN_WEIGHTS = [0.35, 0.25, 0.25, 0.15]

COUNTRIES = ["MA", "FR", "ES", "BE", "SN", "CI", "TN", "CA", "US", "GB"]
COUNTRY_WEIGHTS = [0.30, 0.20, 0.08, 0.06, 0.07, 0.06, 0.06, 0.06, 0.06, 0.05]

DEVICES = ["smart_tv", "mobile", "web", "tablet", "console"]
DEVICE_WEIGHTS = [0.38, 0.32, 0.18, 0.08, 0.04]
DEVICE_BITRATE = {"smart_tv": 8000, "mobile": 2500, "web": 5000, "tablet": 4000, "console": 7000}

CONTENT_TYPES = ["movie", "episode", "documentary", "kids"]
CONTENT_TYPE_WEIGHTS = [0.30, 0.50, 0.10, 0.10]
CONTENT_DURATION_MIN = {"movie": (85, 160), "episode": (22, 60), "documentary": (45, 110), "kids": (10, 30)}
GENRES = ["drama", "comedy", "action", "thriller", "sci-fi", "romance", "horror", "animation", "crime", "family"]
LANGUAGES = ["fr", "en", "ar", "es", "ko", "tr"]
LANGUAGE_WEIGHTS = [0.30, 0.35, 0.15, 0.08, 0.07, 0.05]

# Viewing is concentrated in the evening (index = hour of day, UTC)
HOUR_WEIGHTS = np.array([3, 2, 1, 1, 1, 1, 1, 2, 3, 3, 3, 4, 5, 5, 4, 4, 5, 6, 8, 10, 12, 12, 9, 5], float)
HOUR_WEIGHTS /= HOUR_WEIGHTS.sum()

EVENTS_PER_SESSION = 3.8  # play + ~0.9 pause/resume pairs + stop|complete

EVENT_COLUMNS = [
    "session_id", "user_id", "content_id", "event_type", "event_ts",
    "position_sec", "device", "country", "bitrate_kbps", "buffering_ms",
]


# --------------------------------------------------------------------------- builders (pure)

def make_users(n: int, start_id: int, signup_from: datetime, signup_to: datetime,
               rng: np.random.Generator, seed: int = 42) -> pd.DataFrame:
    from faker import Faker

    fake = Faker(["fr_FR", "en_US"])
    Faker.seed(seed + start_id)
    ids = np.arange(start_id, start_id + n)
    span = max((signup_to - signup_from).total_seconds(), 1)
    signup = [signup_from + timedelta(seconds=float(s)) for s in rng.uniform(0, span, n)]
    names = [fake.name() for _ in range(n)]
    emails = [f"user{uid}@example.com" for uid in ids]
    return pd.DataFrame({
        "user_id": ids,
        "email": emails,
        "full_name": names,
        "country": rng.choice(COUNTRIES, n, p=COUNTRY_WEIGHTS),
        "birth_year": rng.integers(1960, 2009, n),
        "plan": rng.choice(PLANS, n, p=PLAN_WEIGHTS),
        "signup_ts": signup,
    })


def make_content(n: int, start_id: int, rng: np.random.Generator) -> pd.DataFrame:
    adjectives = ["Silent", "Last", "Hidden", "Golden", "Broken", "Wild", "Midnight", "Lost", "Red", "Endless"]
    nouns = ["Horizon", "City", "Ocean", "Signal", "Kingdom", "Dream", "Road", "Secret", "Storm", "Garden"]
    types = rng.choice(CONTENT_TYPES, n, p=CONTENT_TYPE_WEIGHTS)
    durations = [int(rng.integers(*CONTENT_DURATION_MIN[t]) * 60) for t in types]
    titles = [f"{rng.choice(adjectives)} {rng.choice(nouns)} {i}" for i in range(start_id, start_id + n)]
    return pd.DataFrame({
        "content_id": np.arange(start_id, start_id + n),
        "title": titles,
        "content_type": types,
        "genre": rng.choice(GENRES, n),
        "release_year": rng.integers(1990, 2027, n),
        "duration_sec": durations,
        "language": rng.choice(LANGUAGES, n, p=LANGUAGE_WEIGHTS),
        "is_original": rng.random(n) < 0.15,
    })


def make_subscriptions(users: pd.DataFrame, start_id: int, rng: np.random.Generator,
                       churn_rate: float = 0.12) -> pd.DataFrame:
    """One subscription per paying user; a share of them already cancelled."""
    paid = users[users["plan"] != "free"].reset_index(drop=True)
    n = len(paid)
    start_dates = pd.to_datetime(paid["signup_ts"], utc=True).dt.date
    cancelled = rng.random(n) < churn_rate
    today = datetime.now(timezone.utc).date()
    end_dates = []
    for s, c in zip(start_dates, cancelled, strict=True):
        if c:
            max_days = max((today - s).days, 1)
            end_dates.append(s + timedelta(days=int(rng.integers(1, max_days + 1))))
        else:
            end_dates.append(None)
    return pd.DataFrame({
        "subscription_id": np.arange(start_id, start_id + n),
        "user_id": paid["user_id"].to_numpy(),
        "plan": paid["plan"].to_numpy(),
        "monthly_price": [PLAN_PRICES[p] for p in paid["plan"]],
        "status": np.where(cancelled, "cancelled", "active"),
        "start_date": start_dates.to_numpy(),
        "end_date": end_dates,
    })


def make_watch_events(n_events: int, users: pd.DataFrame, content: pd.DataFrame,
                      window_from: datetime, window_to: datetime,
                      rng: np.random.Generator) -> pd.DataFrame:
    """Generate viewing sessions (play -> pause/resume -> stop|complete) inside a time window.

    A session has play + 2 events per pause (~0.9 pauses) + stop/complete, i.e. ~3.8 events.
    Events after window_to are dropped, which models sessions still in progress at the end of the window.
    """
    n_sessions = max(1, int(n_events / EVENTS_PER_SESSION))

    # Heavy-tailed activity: a few users and titles get most of the views
    user_w = rng.pareto(1.5, len(users)) + 1
    content_w = rng.pareto(1.2, len(content)) + 1
    u_idx = rng.choice(len(users), n_sessions, p=user_w / user_w.sum())
    c_idx = rng.choice(len(content), n_sessions, p=content_w / content_w.sum())

    # Session start times (epoch seconds), with an evening peak when the window spans whole days
    t_from, t_to = window_from.timestamp(), window_to.timestamp()
    span_s = t_to - t_from
    if span_s >= 86_400:
        days = rng.integers(0, int(span_s // 86_400), n_sessions)
        hours = rng.choice(24, n_sessions, p=HOUR_WEIGHTS)
        offsets = days * 86_400 + hours * 3_600 + rng.integers(0, 3_600, n_sessions)
    else:
        offsets = rng.uniform(0, span_s, n_sessions)
    start_epoch = t_from + offsets.astype(float)

    # Nobody watches before signing up: move those sessions after the signup time
    signup_epoch = (pd.to_datetime(users["signup_ts"], utc=True).astype("int64") // 10**9).to_numpy()[u_idx]
    too_early = start_epoch < signup_epoch
    room = np.clip(t_to - signup_epoch, 1, None)
    start_epoch = np.where(too_early, signup_epoch + rng.uniform(0, 1, n_sessions) * room, start_epoch)

    durations = content["duration_sec"].to_numpy()[c_idx]
    watched_frac = np.minimum(rng.beta(2.2, 1.3, n_sessions) * 1.08, 1.0)
    completed = watched_frac >= 0.95
    watched = (durations * watched_frac).astype(int).clip(min=30)
    n_pauses = np.minimum(rng.poisson(0.9, n_sessions), 4)
    devices = rng.choice(DEVICES, n_sessions, p=DEVICE_WEIGHTS)
    countries = users["country"].to_numpy()[u_idx]
    user_ids = users["user_id"].to_numpy()[u_idx]
    content_ids = content["content_id"].to_numpy()[c_idx]

    rows_session, rows_type, rows_ts, rows_pos, rows_sidx = [], [], [], [], []

    def add(session: int, sid: str, event_type: str, ts: float, position: int) -> None:
        rows_session.append(sid)
        rows_type.append(event_type)
        rows_ts.append(ts)
        rows_pos.append(position)
        rows_sidx.append(session)

    for i in range(n_sessions):
        sid = str(uuid.uuid4())
        t = float(start_epoch[i])  # wall-clock time (epoch seconds)
        pos = 0                    # playback position in the video (seconds)
        add(i, sid, "play", t, 0)
        for p in np.sort(rng.uniform(0, watched[i], n_pauses[i])).astype(int):
            t += p - pos           # time passes while the video plays
            pos = int(p)
            add(i, sid, "pause", t, pos)
            t += float(rng.exponential(120)) + 2   # pause length, position does not move
            add(i, sid, "resume", t, pos)
        t += watched[i] - pos
        add(i, sid, "complete" if completed[i] else "stop", t, int(watched[i]))

    sidx = np.array(rows_sidx)
    n_rows = len(sidx)
    buffering = np.where(rng.random(n_rows) < 0.7, 0, rng.exponential(600, n_rows)).astype(int)
    base_bitrate = np.array([DEVICE_BITRATE[d] for d in devices])[sidx]
    bitrate = (base_bitrate * rng.uniform(0.6, 1.1, n_rows)).astype(int)

    events = pd.DataFrame({
        "session_id": rows_session,
        "user_id": user_ids[sidx],
        "content_id": content_ids[sidx],
        "event_type": rows_type,
        "event_ts": pd.to_datetime(np.array(rows_ts), unit="s", utc=True),
        "position_sec": rows_pos,
        "device": devices[sidx],
        "country": countries[sidx],
        "bitrate_kbps": bitrate,
        "buffering_ms": buffering,
    })
    return events[events["event_ts"] <= pd.Timestamp(window_to)].reset_index(drop=True)


# --------------------------------------------------------------------------- database I/O

def _connect():
    import psycopg2

    from streampulse.config import source_pg_params

    return psycopg2.connect(**source_pg_params())


def _copy_df(cur, table: str, df: pd.DataFrame, chunk_rows: int = 200_000) -> None:
    """Bulk insert with COPY FROM STDIN (much faster than INSERT for millions of rows)."""
    cols = ", ".join(df.columns)
    for start in range(0, len(df), chunk_rows):
        buf = io.StringIO()
        df.iloc[start:start + chunk_rows].to_csv(buf, index=False, header=False, na_rep="\\N")
        buf.seek(0)
        cur.copy_expert(f"COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv, NULL '\\N')", buf)


def run_backfill(users: int, content: int, events: int, days: int, reset: bool, seed: int = 42) -> dict:
    rng = np.random.default_rng(seed)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    window_from = now - timedelta(days=days)
    with _connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM users")
        if cur.fetchone()[0] and not reset:
            raise SystemExit("Source DB already has data. Re-run with --reset to wipe it first.")
        if reset:
            cur.execute("TRUNCATE watch_events, subscriptions, users, content RESTART IDENTITY")

        log.info("Generating %s users, %s titles...", users, content)
        # 80% of users signed up before the window, 20% during it
        n_old = int(users * 0.8)
        df_users = pd.concat([
            make_users(n_old, 1, window_from - timedelta(days=365), window_from, rng, seed),
            make_users(users - n_old, n_old + 1, window_from, now, rng, seed),
        ], ignore_index=True)
        df_content = make_content(content, 1, rng)
        df_subs = make_subscriptions(df_users, 1, rng)

        log.info("Generating ~%s watch events over %s days...", events, days)
        df_events = make_watch_events(events, df_users, df_content, window_from, now, rng)

        _copy_df(cur, "users", df_users)
        _copy_df(cur, "content", df_content)
        _copy_df(cur, "subscriptions", df_subs)
        _copy_df(cur, "watch_events", df_events[EVENT_COLUMNS])
    stats = {"users": len(df_users), "content": len(df_content),
             "subscriptions": len(df_subs), "watch_events": len(df_events)}
    log.info("Backfill done: %s", stats)
    return stats


def run_incremental(events: int, minutes: int = 15, new_users: int | None = None, seed: int | None = None) -> dict:
    """Simulate recent activity: new sign-ups, plan changes/churn, and fresh watch events."""
    rng = np.random.default_rng(seed)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    window_from = now - timedelta(minutes=minutes)
    new_users = new_users if new_users is not None else max(1, events // 500)

    with _connect() as conn, conn.cursor() as cur:
        df_users = pd.read_sql("SELECT user_id, country, plan, signup_ts FROM users", conn)
        df_content = pd.read_sql("SELECT content_id, duration_sec FROM content", conn)
        if df_users.empty or df_content.empty:
            raise SystemExit("Source DB is empty. Run the backfill first.")
        cur.execute("SELECT COALESCE(max(subscription_id), 0) FROM subscriptions")
        next_sub_id = cur.fetchone()[0] + 1

        # 1. New sign-ups (paying ones get a subscription)
        fresh = make_users(new_users, int(df_users["user_id"].max()) + 1, window_from, now, rng)
        _copy_df(cur, "users", fresh)
        fresh_subs = make_subscriptions(fresh, next_sub_id, rng, churn_rate=0.0)
        _copy_df(cur, "subscriptions", fresh_subs)
        next_sub_id += len(fresh_subs)

        # 2. Plan changes: a few paying users churn, a few free users upgrade
        changes = 0
        paying = df_users[df_users["plan"] != "free"]["user_id"].to_numpy()
        free = df_users[df_users["plan"] == "free"]["user_id"].to_numpy()
        churners = rng.choice(paying, min(len(paying), max(1, new_users // 2)), replace=False) if len(paying) else []
        upgraders = rng.choice(free, min(len(free), new_users), replace=False) if len(free) else []
        for uid in churners:
            cur.execute("UPDATE subscriptions SET status='cancelled', end_date=CURRENT_DATE, updated_at=now() "
                        "WHERE user_id=%s AND status='active'", (int(uid),))
            cur.execute("UPDATE users SET plan='free', updated_at=now() WHERE user_id=%s", (int(uid),))
            changes += 1
        for uid in upgraders:
            plan = str(rng.choice(PLANS[1:], p=[0.4, 0.4, 0.2]))
            cur.execute("UPDATE users SET plan=%s, updated_at=now() WHERE user_id=%s", (plan, int(uid)))
            cur.execute("INSERT INTO subscriptions (subscription_id, user_id, plan, monthly_price, status, start_date) "
                        "VALUES (%s, %s, %s, %s, 'active', CURRENT_DATE)",
                        (next_sub_id, int(uid), plan, PLAN_PRICES[plan]))
            next_sub_id += 1
            changes += 1

        # 3. Watch events in the last `minutes`
        all_users = pd.concat([df_users, fresh[df_users.columns]], ignore_index=True)
        df_events = make_watch_events(events, all_users, df_content, window_from, now, rng)
        _copy_df(cur, "watch_events", df_events[EVENT_COLUMNS])

    stats = {"new_users": len(fresh), "plan_changes": changes, "watch_events": len(df_events)}
    log.info("Incremental run done: %s", stats)
    return stats


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="mode", required=True)
    b = sub.add_parser("backfill")
    b.add_argument("--users", type=int, default=50_000)
    b.add_argument("--content", type=int, default=3_000)
    b.add_argument("--events", type=int, default=2_000_000)
    b.add_argument("--days", type=int, default=90)
    b.add_argument("--reset", action="store_true", help="wipe the source tables first")
    i = sub.add_parser("incremental")
    i.add_argument("--events", type=int, default=5_000)
    i.add_argument("--minutes", type=int, default=15)
    args = parser.parse_args()
    if args.mode == "backfill":
        print(run_backfill(args.users, args.content, args.events, args.days, args.reset))
    else:
        print(run_incremental(args.events, args.minutes))


if __name__ == "__main__":
    main()
