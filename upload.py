
import os
import json
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError

OUTPUT = Path("output")

VIDEO_FILE = OUTPUT / "mystery-unlocked.mp4"
THUMBNAIL_FILE = OUTPUT / "thumbnail.jpg"
SCRIPT_FILE = OUTPUT / "script.json"

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload"
]


def upload_video():

    print("Preparing YouTube upload...")

    if not VIDEO_FILE.exists():
        raise FileNotFoundError("Video file not found")

    if not SCRIPT_FILE.exists():
        raise FileNotFoundError("Script file not found")

    with open(SCRIPT_FILE, "r", encoding="utf-8") as file:
        data = json.load(file)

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

    language = data.get("language", "english").lower()

    title = data["title"][:100]

    description = (
        data["description"]
        + "\n\n"
        + "Mystery Unlocked | "
        + language.upper()
        + "\n"
        + "Subscribe for more stories, mysteries and discoveries."
    )

    privacy = os.environ.get("YOUTUBE_PRIVACY", "public")

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": data.get("tags", []),
            "categoryId": "24"
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": bool(
                data.get("made_for_kids", False)
            )
        }
    }

    print("Uploading video...")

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

    response = request.execute()

    video_id = response["id"]

    print("Video uploaded successfully!")
    print("Language:", language)
    print("Video ID:", video_id)

    print("Uploading custom thumbnail...")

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
            print("You can upload the thumbnail manually later.")
            print("YouTube error:", error)

    else:
        print("WARNING: Thumbnail file not found.")
        print("Video upload was successful.")

    print(
        "YouTube video link:",
        "https://www.youtube.com/watch?v=" + video_id
    )


if __name__ == "__main__":
    upload_video()
