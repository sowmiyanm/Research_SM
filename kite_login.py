#!/usr/bin/env python3
"""Complete a local Kite Connect login and save the daily token to .env."""

import argparse
import hashlib
import os
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests


HERE = Path(__file__).resolve().parent
ENV_FILE = HERE / ".env"
REDIRECT_URL = "http://localhost:8765/"
LOGIN_URL = "https://kite.zerodha.com/connect/login"
TOKEN_URL = "https://api.kite.trade/session/token"
PROFILE_URL = "https://api.kite.trade/user/profile"
CALLBACK_TIMEOUT_SECONDS = 300


class KiteSessionUnavailable(RuntimeError):
    """Raised when local Kite credentials or a saved session token are missing."""


def load_credentials():
    if not ENV_FILE.is_file():
        raise SystemExit(
            "Missing .env. Copy .env.example to .env, add your Kite API key and "
            "secret, then run this command again."
        )

    for line_number, raw_line in enumerate(
        ENV_FILE.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise SystemExit(f"Invalid .env entry on line {line_number}: expected NAME=value.")

        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if name in {"KITE_API_KEY", "KITE_API_SECRET", "KITE_ACCESS_TOKEN"}:
            os.environ.setdefault(name, value)

    api_key = os.environ.get("KITE_API_KEY", "").strip()
    api_secret = os.environ.get("KITE_API_SECRET", "").strip()
    if not api_key or not api_secret:
        raise SystemExit("Set both KITE_API_KEY and KITE_API_SECRET in .env.")
    return api_key, api_secret


def load_saved_session():
    try:
        api_key, _api_secret = load_credentials()
    except SystemExit as exc:
        raise KiteSessionUnavailable(str(exc)) from exc
    access_token = os.environ.get("KITE_ACCESS_TOKEN", "").strip()
    if not access_token:
        raise KiteSessionUnavailable(
            "No KITE_ACCESS_TOKEN found. Run kite_login.py to authenticate first."
        )
    return api_key, access_token


def save_access_token(token):
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    updated = False
    for index, line in enumerate(lines):
        name, separator, _ = line.partition("=")
        if separator and name.strip() == "KITE_ACCESS_TOKEN":
            lines[index] = f"KITE_ACCESS_TOKEN={token}"
            updated = True
            break
    if not updated:
        lines.append(f"KITE_ACCESS_TOKEN={token}")

    temporary_file = ENV_FILE.with_name(".env.tmp")
    temporary_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary_file.replace(ENV_FILE)


class KiteCallbackServer(HTTPServer):
    callback_result = None


class KiteCallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed_url = urlparse(self.path)
        if self.headers.get("Host") != "localhost:8765" or parsed_url.path != "/":
            self.send_error(404)
            return

        query = parse_qs(parsed_url.query)
        status = query.get("status", [""])[0]
        request_token = query.get("request_token", [""])[0]

        if status == "success" and request_token:
            self.server.callback_result = (request_token, None)
            response = "Kite login received. You can close this tab and return to the terminal."
            response_code = 200
        else:
            self.server.callback_result = (None, "Kite did not return a successful login token.")
            response = "Kite login was not completed. Return to the terminal for details."
            response_code = 400

        body = response.encode("utf-8")
        self.send_response(response_code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format, *_args):
        return


def get_request_token(api_key):
    server = KiteCallbackServer(("localhost", 8765), KiteCallbackHandler)
    server.timeout = 1
    login_url = f"{LOGIN_URL}?{urlencode({'v': '3', 'api_key': api_key})}"
    print(f"Waiting for Kite login at {REDIRECT_URL}")
    if not webbrowser.open(login_url, new=1):
        server.server_close()
        raise RuntimeError("Could not open a browser for Kite login. Configure a default browser and retry.")

    deadline = time.monotonic() + CALLBACK_TIMEOUT_SECONDS
    try:
        while server.callback_result is None:
            if time.monotonic() >= deadline:
                raise TimeoutError("Kite login timed out after five minutes.")
            server.handle_request()
    finally:
        server.server_close()

    request_token, error = server.callback_result
    if error:
        raise RuntimeError(error)
    return request_token


def exchange_request_token(api_key, api_secret, request_token):
    checksum = hashlib.sha256(
        f"{api_key}{request_token}{api_secret}".encode("utf-8")
    ).hexdigest()
    response = requests.post(
        TOKEN_URL,
        headers={"X-Kite-Version": "3"},
        data={
            "api_key": api_key,
            "request_token": request_token,
            "checksum": checksum,
        },
        timeout=(5, 20),
    )
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError(
            f"Kite token exchange returned invalid JSON (HTTP {response.status_code})."
        ) from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Kite token exchange returned an unexpected response.")

    if response.status_code != 200 or payload.get("status") != "success":
        message = payload.get("message", "Kite rejected the login request.")
        raise RuntimeError(f"Kite token exchange failed: {message}")

    data = payload.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("Kite reported success but returned no session data.")
    access_token = data.get("access_token")
    if not access_token:
        raise RuntimeError("Kite reported success but did not return an access token.")
    return access_token


def verify_access_token(api_key, access_token):
    response = requests.get(
        PROFILE_URL,
        headers={
            "X-Kite-Version": "3",
            "Authorization": f"token {api_key}:{access_token}",
        },
        timeout=(5, 20),
    )
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError(
            f"Kite profile request returned invalid JSON (HTTP {response.status_code})."
        ) from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Kite profile request returned an unexpected response.")

    if response.status_code != 200 or payload.get("status") != "success":
        message = payload.get("message", "Kite profile verification failed.")
        raise RuntimeError(f"Kite profile verification failed: {message}")


def main():
    argparse.ArgumentParser(
        description="Log in to Kite locally, verify the session, and save today's token to .env."
    ).parse_args()
    api_key, api_secret = load_credentials()
    request_token = get_request_token(api_key)
    access_token = exchange_request_token(api_key, api_secret, request_token)
    verify_access_token(api_key, access_token)
    save_access_token(access_token)
    print("Kite login verified. Today's access token was saved in the local .env file.")
    print("The access token expires at 6 AM the next day; run this script again after expiry.")


if __name__ == "__main__":
    main()
