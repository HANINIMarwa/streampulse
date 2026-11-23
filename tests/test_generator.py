from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from streampulse.generator import make_content, make_subscriptions, make_users, make_watch_events

NOW = datetime(2026, 11, 1, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def world():
    rng = np.random.default_rng(7)
    users = make_users(500, 1, NOW - timedelta(days=200), NOW - timedelta(days=10), rng)
    content = make_content(100, 1, rng)
    events = make_watch_events(20_000, users, content, NOW - timedelta(days=7), NOW, rng)
    return users, content, events


def test_users_have_unique_ids_and_valid_plans(world):
    users, _, _ = world
    assert users["user_id"].is_unique
    assert set(users["plan"]) <= {"free", "basic", "standard", "premium"}


def test_subscriptions_only_for_paying_users(world):
    users, _, _ = world
    subs = make_subscriptions(users, 1, np.random.default_rng(1))
    paying = set(users.loc[users["plan"] != "free", "user_id"])
    assert set(subs["user_id"]) == paying
    cancelled = subs[subs["status"] == "cancelled"]
    assert cancelled["end_date"].notna().all()


def test_events_volume_and_window(world):
    _, _, events = world
    assert 18_000 < len(events) < 22_000  # within 10% of the requested 20k
    assert events["event_ts"].max() <= pd.Timestamp(NOW)


def test_sessions_start_with_play_and_time_moves_forward(world):
    _, _, events = world
    for _, s in events.groupby("session_id"):
        assert s.iloc[0]["event_type"] == "play"
        assert s["event_ts"].is_monotonic_increasing
        assert s["position_sec"].is_monotonic_increasing
        assert s["user_id"].nunique() == 1


def test_no_event_before_signup(world):
    users, _, events = world
    merged = events.merge(users[["user_id", "signup_ts"]], on="user_id")
    assert (merged["event_ts"] >= pd.to_datetime(merged["signup_ts"], utc=True)).all()
