
import os
import requests
from flask import Flask, jsonify

app = Flask(__name__)

GRAPH_VERSION = "v27.0"
INSTAGRAM_USER_ID = "17841451573346247"
ACCESS_TOKEN = os.environ.get("META_ACCESS_TOKEN")

GRAPH_URL = f"https://graph.facebook.com/{GRAPH_VERSION}"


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

    try:
        response = requests.get(
            f"{GRAPH_URL}/{INSTAGRAM_USER_ID}",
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


@app.route("/permissions")
def check_permissions():
    if not ACCESS_TOKEN:
        return jsonify({
            "status": "error",
            "message": "META_ACCESS_TOKEN is missing in Render."
        }), 500

    try:
        response = requests.get(
            f"{GRAPH_URL}/me/permissions",
            params={"access_token": ACCESS_TOKEN},
            timeout=30
        )

        data = response.json()

        if response.status_code != 200:
            error = data.get("error", {})
            return jsonify({
                "status": "error",
                "message": error.get(
                    "message", "Could not check permissions."
                ),
                "code": error.get("code")
            }), 400

        permissions = data.get("data", [])

        relevant_names = [
            "instagram_basic",
            "instagram_content_publish",
            "pages_show_list",
            "pages_read_engagement"
        ]

        results = {
            item.get("permission"): item.get("status")
            for item in permissions
            if item.get("permission") in relevant_names
        }

        publish_status = results.get(
            "instagram_content_publish", "not_found"
        )

        return jsonify({
            "status": "success",
            "permissions": results,
            "publish_permission": publish_status,
            "publish_ready": publish_status == "granted"
        })

    except requests.RequestException:
        return jsonify({
            "status": "error",
            "message": "Could not connect to Meta. Please try again."
        }), 502


if __name__ == "__main__":
    app.run()
