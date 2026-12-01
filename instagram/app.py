
import os
import secrets
import requests
from flask import Flask, request, redirect, session

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", secrets.token_hex(32))

APP_ID = os.environ.get("META_APP_ID")
APP_SECRET = os.environ.get("META_APP_SECRET")
CONFIG_ID = os.environ.get("META_CONFIG_ID")
REDIRECT_URI = os.environ.get("META_REDIRECT_URI")

@app.route("/")
def home():
    return "Mystery Unlocked Instagram API is running."

@app.route("/login")
def login():
    if not all([APP_ID, CONFIG_ID, REDIRECT_URI]):
        return "Missing Meta environment settings.", 500

    state = secrets.token_urlsafe(24)
    session["oauth_state"] = state

    url = "https://www.facebook.com/v25.0/dialog/oauth"
    params = {
        "client_id": APP_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "config_id": CONFIG_ID,
        "state": state
    }

    from urllib.parse import urlencode
    return redirect(url + "?" + urlencode(params))

@app.route("/callback")
def callback():
    if request.args.get("error"):
        return "Instagram login was cancelled or denied.", 400

    code = request.args.get("code")
    state = request.args.get("state")

    if not code or state != session.get("oauth_state"):
        return "Invalid login response. Please try again.", 400

    if not all([APP_ID, APP_SECRET, REDIRECT_URI]):
        return "Missing Meta environment settings.", 500

    response = requests.get(
        "https://graph.facebook.com/v25.0/oauth/access_token",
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
        return "Token exchange failed. Check server logs and Meta settings.", 400

    session.pop("oauth_state", None)

    return (
        "Login successful. Your access token was received. "
        "Do not share it with anyone. Save it securely."
    )
