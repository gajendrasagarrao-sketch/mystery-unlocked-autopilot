
import os
import re
import json
from pathlib import Path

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

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload"
]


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

        # Use the opening narration as the video description.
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

    # Check required files.
    if not VIDEO_FILE.exists():
        raise FileNotFoundError(
            "Video file not found: " + str(VIDEO_FILE)
        )

    if not SCRIPT_FILE.exists():
        raise FileNotFoundError(
            "Script file not found: " + str(SCRIPT_FILE)
        )

    # Load generated documentary data.
    with open(SCRIPT_FILE, "r", encoding="utf-8") as file:
        data = json.load(file)

    title = str(data.get("title", "")).strip()

    if not title:
        raise RuntimeError(
            "The documentary title is missing from script.json."
        )

    title = title[:100]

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

    # Check YouTube credentials.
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

    # Prepare upload information.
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

    # Upload custom thumbnail.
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
        print("The video was uploaded successfully.")

    print("----------------------------------------")
    print("MYSTERY UNLOCKED UPLOAD COMPLETED")
    print(
        "https://www.youtube.com/watch?v=" + video_id
    )
    print("----------------------------------------")


if __name__ == "__main__":
    upload_video()
