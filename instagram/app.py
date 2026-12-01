
import os
import secrets
from urllib.parse import urlencode

import requests
from flask import Flask, request, redirect, session

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)

APP_ID = os.environ.get("META_APP_ID")
APP_SECRET = os.environ.get("META_APP_SECRET")
CONFIG_ID = os.environ.get("META_CONFIG_ID")
REDIRECT_URI = os.environ.get("META_REDIRECT_URI")

GRAPH_VERSION = "v25.0"


@app.route("/")
def home():
    return "Mystery Unlocked Instagram API is running."


@app.route("/login")
def login():
    if not all([APP_ID, CONFIG_ID, REDIRECT_URI]):
        return "Meta environment variables are missing.", 500

    state = secrets.token_urlsafe(32)
    session["oauth_state"] = state

    params = {
        "client_id": APP_ID,
        "config_id": CONFIG_ID,
        "display": "popup",
        "override_default_response_type": "true",
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "state": state,
        "prompt": "login"
    }

    login_url = (
        "https://www.facebook.com/dialog/oauth?"
        + urlencode(params)
    )

    return redirect(login_url)


@app.route("/callback")
def callback():
    if request.args.get("error"):
        return (
            "Login failed: "
            + request.args.get("error_description", "Login cancelled or denied.")
        ), 400

    code = request.args.get("code")
    returned_state = request.args.get("state")
    saved_state = session.pop("oauth_state", None)

    if not code or not saved_state or returned_state != saved_state:
        return "Invalid login response. Please try again.", 400

    if not all([APP_ID, APP_SECRET, REDIRECT_URI]):
        return "Meta environment variables are missing.", 500

    try:
        response = requests.get(
            f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token",
            params={
                "client_id": APP_ID,
                "client_secret": APP_SECRET,
                "redirect_uri": REDIRECT_URI,
                "code": code
            },
            timeout=30
        )

        data = response.json()

        if response.status_code != 200 or "access_token" not in data:
            return "Token exchange failed. Check Render logs.", 400

        return (
            "Instagram login and token exchange successful! "
            "The token has not yet been saved for automation."
        )

    except requests.RequestException:
        return "Could not contact Meta. Please try again.", 502


if __name__ == "__main__":
    app.run()
