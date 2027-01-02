
import os
import re
import json
import hashlib
from pathlib import Path
from difflib import SequenceMatcher

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError


# ============================================================
# CONFIGURATION
# ============================================================

OUTPUT = Path("output")

VIDEO_FILE = OUTPUT / "mystery-unlocked.mp4"
THUMBNAIL_FILE = OUTPUT / "thumbnail.jpg"
SCRIPT_FILE = OUTPUT / "script.json"

HISTORY_FILE = Path("data/topic_history.json")

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload"
]


# ============================================================
# DUPLICATE PROTECTION
# ============================================================

def normalize_text(value):
    value = value.lower()
    value = re.sub(r"[^a-z0-9\s]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def title_is_duplicate(title, history):

    ignored = {
        "the", "a", "an", "of", "and", "in",
        "on", "to", "for", "story", "mystery",
        "history", "documentary", "untold", "secret"
    }

    new_words = {
        word for word in normalize_text(title).split()
        if len(word) > 2 and word not in ignored
    }

    for item in history:

        old_title = str(item.get("title", "")).strip()

        if not old_title:
            continue

        if title.casefold() == old_title.casefold():
            return True, old_title

        old_words = {
            word for word in normalize_text(old_title).split()
            if len(word) > 2 and word not in ignored
        }

        if new_words and old_words:

            overlap = len(new_words & old_words) / max(
                1, len(new_words | old_words)
            )

            similarity = SequenceMatcher(
                None,
                normalize_text(title),
                normalize_text(old_title)
            ).ratio()

            if overlap >= 0.80 or similarity >= 0.90:
                return True, old_title

    return False, ""


def check_duplicate_before_upload(data):

    print("Checking documentary originality...", flush=True)

    title = str(data.get("title", "")).strip()
    narration = str(data.get("narration", "")).strip()

    if not title or not narration:
        raise RuntimeError(
            "Upload blocked: title or narration is missing."
        )

    if len(narration.split()) < 750:
        raise RuntimeError(
            "Upload blocked: narration is incomplete."
        )

    if not HISTORY_FILE.exists():
        print(
            "No previous topic-history file found. "
            "Checking known legacy topics.",
            flush=True
        )
        history = [
            {
                "title": (
                    "The Vanishing Colony of Roanoke: "
                    "America's First Ghost Story"
                )
            }
        ]

    else:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            history = json.load(file)

        if not isinstance(history, list):
            raise RuntimeError(
                "Upload blocked: topic history is invalid."
            )

    duplicate, previous_title = title_is_duplicate(
        title, history
    )

    if duplicate:
        raise RuntimeError(
            "UPLOAD BLOCKED: This title is too similar to "
            f"a previously published documentary: {previous_title}"
        )

    normalized_narration = normalize_text(narration)

    narration_hash = hashlib.sha256(
        normalized_narration.encode("utf-8")
    ).hexdigest()

    for item in history:

        previous_hash = item.get("narration_sha256")

        if previous_hash and previous_hash == narration_hash:
            raise RuntimeError(
                "UPLOAD BLOCKED: This narration has already "
                "been published."
            )

        previous_narration = item.get("narration", "")

        if previous_narration:

            previous_normalized = normalize_text(
                previous_narration
            )

            if previous_normalized == normalized_narration:
                raise RuntimeError(
                    "UPLOAD BLOCKED: Duplicate narration detected."
                )

    print("Duplicate check passed.", flush=True)
    print("Approved documentary:", title, flush=True)


# ============================================================
# GENERATE YOUTUBE DESCRIPTION
# ============================================================

def create_description(data, language):

    existing_description = str(
        data.get("description", "")
    ).strip()

    if existing_description:
        description = existing_description

    else:
        narration = str(
            data.get("narration", "")
        ).strip()

        summary = re.sub(r"\s+", " ", narration)

        if len(summary) > 900:
            summary = summary[:900].rsplit(" ", 1)[0] + "..."

        category = str(
            data.get("category", "Documentary")
        ).strip()

        description = (
            f"{data.get('title', 'Mystery Unlocked')}\n\n"
            f"{summary}\n\n"
            f"Category: {category}"
        )

    description += (
        "\n\nMystery Unlocked | "
        + language.upper()
        + "\n\nSubscribe for more stories, mysteries "
        "and discoveries.\n\n"
        "#MysteryUnlocked #Documentary #History"
    )

    return description[:5000]


# ============================================================
# YOUTUBE UPLOAD
# ============================================================

def upload_video():

    print("Preparing YouTube upload...", flush=True)

    if not VIDEO_FILE.exists():
        raise FileNotFoundError(
            "Video file not found: " + str(VIDEO_FILE)
        )

    if VIDEO_FILE.stat().st_size == 0:
        raise RuntimeError("Upload blocked: video file is empty.")

    if not SCRIPT_FILE.exists():
        raise FileNotFoundError(
            "Script file not found: " + str(SCRIPT_FILE)
        )

    with open(SCRIPT_FILE, "r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise RuntimeError("Invalid documentary script.")

    # Final duplicate check BEFORE YouTube upload.
    check_duplicate_before_upload(data)

    title = str(data.get("title", "")).strip()[:100]

    language = os.environ.get(
        "VIDEO_LANGUAGE",
        data.get("language", "English")
    ).strip().lower()

    description = create_description(data, language)

    tags = data.get("tags", [])

    if not isinstance(tags, list):
        tags = []

    if not tags:
        tags = [
            "Mystery Unlocked",
            "Historical Mystery",
            "Documentary",
            "Unsolved Mysteries",
            "History",
            "Ancient Discoveries"
        ]

    tags = [
        str(tag).strip()
        for tag in tags
        if str(tag).strip()
    ]

    privacy = os.environ.get(
        "YOUTUBE_PRIVACY",
        "public"
    ).strip().lower()

    if privacy not in ("public", "private", "unlisted"):
        raise ValueError(
            "Invalid YOUTUBE_PRIVACY setting: " + privacy
        )

    required_secrets = [
        "YT_REFRESH_TOKEN",
        "YT_CLIENT_ID",
        "YT_CLIENT_SECRET"
    ]

    for secret in required_secrets:
        if not os.environ.get(secret):
            raise RuntimeError(
                secret + " is missing from GitHub Secrets."
            )

    credentials = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=SCOPES
    )

    youtube = build(
        "youtube",
        "v3",
        credentials=credentials
    )

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "24"
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": bool(
                data.get("made_for_kids", False)
            )
        }
    }

    print("Documentary title:", title)
    print("Language:", language)
    print("Privacy:", privacy)
    print("Preparing video file...", flush=True)

    media = MediaFileUpload(
        str(VIDEO_FILE),
        mimetype="video/mp4",
        resumable=True
    )

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media
    )

    print("Uploading video to YouTube...", flush=True)

    response = request.execute()

    video_id = response["id"]

    print("----------------------------------------")
    print("VIDEO UPLOADED SUCCESSFULLY!")
    print("Video ID:", video_id)
    print(
        "Video link:",
        "https://www.youtube.com/watch?v=" + video_id
    )
    print("----------------------------------------")

    print("Uploading custom thumbnail...", flush=True)

    if THUMBNAIL_FILE.exists():

        try:
            thumbnail_media = MediaFileUpload(
                str(THUMBNAIL_FILE),
                mimetype="image/jpeg"
            )

            youtube.thumbnails().set(
                videoId=video_id,
                media_body=thumbnail_media
            ).execute()

            print("Custom thumbnail uploaded successfully!")

        except HttpError as error:
            print("WARNING: Thumbnail upload failed.")
            print("The video was uploaded successfully.")
            print("YouTube error:", error)

    else:
        print("WARNING: Thumbnail file not found.")

    print("----------------------------------------")
    print("MYSTERY UNLOCKED UPLOAD COMPLETED")
    print(
        "https://www.youtube.com/watch?v=" + video_id
    )
    print("----------------------------------------")


if __name__ == "__main__":
    upload_video()
