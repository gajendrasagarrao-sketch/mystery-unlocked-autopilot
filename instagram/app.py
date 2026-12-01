
import os
import requests
from flask import Flask, jsonify

app = Flask(__name__)

GRAPH_VERSION = "v27.0"
INSTAGRAM_USER_ID = "17841451573346247"
ACCESS_TOKEN = os.environ.get("META_ACCESS_TOKEN")


@app.route("/")
def home():
    return "Mystery Unlocked Instagram API is running."


@app.route("/health")
def health():
    return jsonify({"status": "running"})


@app.route("/check")
def check_instagram():
    if not ACCESS_TOKEN:
        return jsonify({
            "status": "error",
            "message": "META_ACCESS_TOKEN is missing in Render."
        }), 500

    url = (
        f"https://graph.facebook.com/"
        f"{GRAPH_VERSION}/{INSTAGRAM_USER_ID}"
    )

    try:
        response = requests.get(
            url,
            params={
                "fields": "id,username",
                "access_token": ACCESS_TOKEN
            },
            timeout=30
        )

        data = response.json()

        if response.status_code != 200:
            error = data.get("error", {})
            return jsonify({
                "status": "error",
                "message": error.get(
                    "message", "Instagram API request failed."
                ),
                "code": error.get("code")
            }), 400

        return jsonify({
            "status": "success",
            "message": "Instagram account connected successfully.",
            "instagram_id": data.get("id"),
            "username": data.get("username")
        })

    except requests.RequestException:
        return jsonify({
            "status": "error",
            "message": "Could not connect to Meta. Please try again."
        }), 502


if __name__ == "__main__":
    app.run()
