#!/usr/bin/env python3
"""Probe read-only Kite account endpoints without printing account data."""

import argparse

import requests

from kite_login import KiteSessionUnavailable, load_saved_session


API_BASE = "https://api.kite.trade"
ENDPOINTS = (
    ("Profile", "/user/profile", "object"),
    ("Holdings", "/portfolio/holdings", "list"),
    ("Positions", "/portfolio/positions", "positions"),
    ("Orders (today)", "/orders", "list"),
    ("Trades (today)", "/trades", "list"),
    ("GTT triggers", "/gtt/triggers", "list"),
    ("Holdings auctions", "/portfolio/holdings/auctions", "list"),
    ("Margins", "/user/margins", "object"),
)


def summarize_data(data, shape):
    if shape == "list" and isinstance(data, list):
        return f"{len(data)} records"
    if shape == "object" and isinstance(data, dict):
        return "available"
    if shape == "positions" and isinstance(data, dict):
        net = data.get("net")
        day = data.get("day")
        if isinstance(net, list) and isinstance(day, list):
            return f"{len(net)} net, {len(day)} day records"
    return None


def check_endpoint(api_key, access_token, label, endpoint, shape):
    try:
        response = requests.get(
            f"{API_BASE}{endpoint}",
            headers={
                "X-Kite-Version": "3",
                "Authorization": f"token {api_key}:{access_token}",
            },
            timeout=(5, 20),
        )
    except requests.RequestException as exc:
        print(f"{label}: request failed ({type(exc).__name__})")
        return False

    try:
        payload = response.json()
    except ValueError:
        print(f"{label}: unexpected response (HTTP {response.status_code})")
        return False

    if response.status_code == 401 or (
        isinstance(payload, dict) and payload.get("error_type") == "TokenException"
    ):
        print(f"{label}: session rejected (HTTP {response.status_code}; run kite_login.py again)")
        return False
    if response.status_code == 403:
        print(f"{label}: unavailable to this app/account (HTTP 403)")
        return False
    if response.status_code != 200 or not isinstance(payload, dict):
        print(f"{label}: API error (HTTP {response.status_code})")
        return False
    if payload.get("status") != "success":
        print(f"{label}: API reported an error (HTTP {response.status_code})")
        return False

    summary = summarize_data(payload.get("data"), shape)
    if summary is None:
        print(f"{label}: unexpected data shape")
        return False
    if summary == "available":
        print(f"{label}: available")
    else:
        print(f"{label}: available ({summary})")
    return True


def main():
    argparse.ArgumentParser(
        description=(
            "Check read-only Kite account API access. Prints endpoint availability and "
            "record counts only; it does not print holdings, balances, or order details."
        )
    ).parse_args()

    try:
        api_key, access_token = load_saved_session()
    except KiteSessionUnavailable as exc:
        raise SystemExit(str(exc)) from None
    print("Read-only Kite account API check")
    failures = 0
    for label, endpoint, shape in ENDPOINTS:
        if not check_endpoint(api_key, access_token, label, endpoint, shape):
            failures += 1

    print("Historical candles and live quotes are not checked; they require the Connect tier.")
    if failures:
        raise SystemExit(f"{failures} endpoint check(s) failed; see results above.")


if __name__ == "__main__":
    main()
