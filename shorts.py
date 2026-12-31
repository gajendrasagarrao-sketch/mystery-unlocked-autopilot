
import os
import re
import json
import time
import random
import subprocess
from pathlib import Path

import requests
from google import genai
from gtts import gTTS
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# ============================================================
# MYSTERY UNLOCKED - SHORTS AUTOMATION
# Creates and uploads 3 Shorts in English and Hindi.
# ============================================================

OUTPUT = Path("shorts_output")
OUTPUT.mkdir(exist_ok=True)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY")

MODEL = os.environ.get(
    "GEMINI_TEXT_MODEL",
    "gemini-3.5-flash-lite"
)

if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY is missing.")

if not PIXABAY_API_KEY:
    raise RuntimeError("PIXABAY_API_KEY is missing.")

client = genai.Client(api_key=GEMINI_API_KEY)

# ============================================================
# HELPERS
# ============================================================

def log(message):
    print("[MYSTERY SHORTS] " + str(message), flush=True)


def run(command):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-4000:])


def clean_json(value):
    value = value.strip()
    value = re.sub(r"^```(?:json)?\s*", "", value)
    value = re.sub(r"\s*```$", "", value)
    return json.loads(value)


# ============================================================
# LANGUAGE SCHEDULE
# ============================================================

def get_languages():
    # Alternates 2 English / 1 Hindi, then 1 English / 2 Hindi.
    from datetime import date

    day_number = date.today().toordinal()

    if day_number % 2 == 0:
        return ["English", "English", "Hindi"]

    return ["English", "Hindi", "Hindi"]


# ============================================================
# GENERATE THREE ORIGINAL MYSTERY STORIES
# ============================================================

def generate_shorts(languages):

    log("Generating three original Shorts scripts...")

    prompt = f"""
You are a professional short-form documentary writer
for the YouTube channel Mystery Unlocked.

Create exactly THREE different YouTube Shorts scripts.

Required languages, in order:
{json.dumps(languages)}

RULES:
1. Each script must be 80 to 115 words.
2. Each should take approximately 35 to 60 seconds to narrate.
3. Use the exact language specified for each script.
4. Use fascinating real historical mysteries, discoveries,
   unexplained events or lost civilizations.
5. Do not invent facts or present theories as proven facts.
6. Start with a powerful hook.
7. End with a curiosity-provoking question or conclusion.
8. The three topics must be different.
9. Write natural narration suitable for text-to-speech.
10. Do not include scene directions.

Return ONLY valid JSON:
{{
  "shorts": [
    {{
      "language": "English",
      "title": "Short title",
      "narration": "Complete narration",
      "visual_search": "Pixabay footage search keywords",
      "description": "Short YouTube description"
    }}
  ]
}}
"""

    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config={"response_mime_type": "application/json"}
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    data = clean_json(response.text)
    shorts = data.get("shorts", [])

    if len(shorts) != 3:
        raise RuntimeError("Gemini did not generate exactly 3 Shorts.")

    for index, item in enumerate(shorts):
        if item.get("language") != languages[index]:
            raise RuntimeError("Short language does not match schedule.")

        if len(item.get("narration", "").split()) < 60:
            raise RuntimeError("A Shorts narration is too short.")

        if not item.get("title") or not item.get("visual_search"):
            raise RuntimeError("A Shorts script is incomplete.")

    return shorts


# ============================================================
# DOWNLOAD RELEVANT PIXABAY FOOTAGE
# ============================================================

def download_footage(search_term, destination):

    response = requests.get(
        "https://pixabay.com/api/videos/",
        params={
            "key": PIXABAY_API_KEY,
            "q": search_term,
            "per_page": 20,
            "safesearch": "true"
        },
        timeout=45
    )
    response.raise_for_status()

    hits = response.json().get("hits", [])
    random.shuffle(hits)

    for hit in hits:
        videos = hit.get("videos", {})

        for quality in ("medium", "small", "large"):
            video = videos.get(quality)

            if not video or not video.get("url"):
                continue

            try:
                result = requests.get(
                    video["url"],
                    timeout=90
                )
                result.raise_for_status()

                if len(result.content) > 10000:
                    destination.write_bytes(result.content)
                    return True

            except Exception as error:
                log("Footage download attempt failed: " + str(error))

    raise RuntimeError(
        "No usable Pixabay footage found for: " + search_term
    )


# ============================================================
# CREATE NARRATION
# ============================================================

def create_audio(text, language, destination):

    language_code = "hi" if language == "Hindi" else "en"

    log("Creating " + language + " narration...")

    speech = gTTS(
        text=text,
        lang=language_code,
        slow=False
    )
    speech.save(str(destination))


# ============================================================
# CREATE SUBTITLES
# ============================================================

def create_srt(text, duration, destination):

    words = text.split()
    groups = []

    for index in range(0, len(words), 6):
        groups.append(" ".join(words[index:index + 6]))

    total_words = max(1, len(words))
    lines = []

    def timestamp(seconds):
        milliseconds = int(seconds * 1000)
        hours = milliseconds // 3600000
        milliseconds %= 3600000
        minutes = milliseconds // 60000
        milliseconds %= 60000
        seconds_part = milliseconds // 1000
        milliseconds %= 1000

        return (
            f"{hours:02}:{minutes:02}:"
            f"{seconds_part:02},{milliseconds:03}"
        )

    current_word = 0

    for index, group in enumerate(groups, 1):
        count = len(group.split())

        start = duration * current_word / total_words
        current_word += count
        end = duration * current_word / total_words

        lines.extend([
            str(index),
            f"{timestamp(start)} --> {timestamp(end)}",
            group,
            ""
        ])

    destination.write_text(
        "\n".join(lines),
        encoding="utf-8"
    )


# ============================================================
# BUILD VERTICAL SHORTS VIDEO
# ============================================================

def create_video(index, item):

    folder = OUTPUT / f"short_{index}"
    folder.mkdir(exist_ok=True)

    footage = folder / "footage.mp4"
    audio = folder / "narration.mp3"
    subtitles = folder / "subtitles.srt"
    final_video = folder / f"mystery-short-{index}.mp4"

    download_footage(
        item["visual_search"],
        footage
    )

    create_audio(
        item["narration"],
        item["language"],
        audio
    )

    # Determine actual narration duration.
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(audio)
        ],
        capture_output=True,
        text=True,
        check=True
    )

    duration = float(result.stdout.strip())

    if duration < 15 or duration > 65:
        raise RuntimeError(
            f"Short {index} duration is outside 15-65 seconds: "
            f"{duration:.1f}s"
        )

    create_srt(
        item["narration"],
        duration,
        subtitles
    )

    subtitle_path = str(subtitles.resolve())
    subtitle_path = subtitle_path.replace("\\", "/")
    subtitle_path = subtitle_path.replace(":", r"\:")
    subtitle_path = subtitle_path.replace("'", r"\'")

    font_name = (
        "Noto Sans Devanagari"
        if item["language"] == "Hindi"
        else "DejaVu Sans"
    )

    subtitle_filter = (
        f"subtitles='{subtitle_path}':"
        "force_style="
        f"'FontName={font_name},"
        "FontSize=19,"
        "Bold=1,"
        "PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,"
        "BorderStyle=1,"
        "Outline=3,"
        "Shadow=1,"
        "Alignment=2,"
        "MarginV=180'"
    )

    log(f"Rendering vertical Short {index}...")

    run([
        "ffmpeg", "-y",
        "-stream_loop", "-1",
        "-i", str(footage),
        "-i", str(audio),
        "-t", f"{duration:.3f}",
        "-vf",
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,fps=30," + subtitle_filter,
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-shortest",
        "-movflags", "+faststart",
        str(final_video)
    ])

    if not final_video.exists() or final_video.stat().st_size < 10000:
        raise RuntimeError("Short video creation failed.")

    return final_video


# ============================================================
# UPLOAD SHORT TO YOUTUBE
# ============================================================

def upload_short(video_path, item, index):

    required = [
        "YT_REFRESH_TOKEN",
        "YT_CLIENT_ID",
        "YT_CLIENT_SECRET"
    ]

    for key in required:
        if not os.environ.get(key):
            raise RuntimeError(key + " is missing.")

    credentials = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"]
    )

    youtube = build(
        "youtube",
        "v3",
        credentials=credentials
    )

    language = item["language"]

    description = (
        item.get("description", "").strip()
        + "\n\n#Shorts #MysteryUnlocked #"
        + ("Hindi" if language == "Hindi" else "History")
    )

    body = {
        "snippet": {
            "title": item["title"][:95] + " #Shorts",
            "description": description[:5000],
            "tags": [
                "Mystery Unlocked",
                "Shorts",
                "Historical Mysteries",
                "History",
                language
            ],
            "categoryId": "27",
            "defaultLanguage": (
                "hi" if language == "Hindi" else "en"
            )
        },
        "status": {
            "privacyStatus": os.environ.get(
                "YOUTUBE_PRIVACY", "public"
            ),
            "selfDeclaredMadeForKids": False
        }
    }

    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        resumable=True
    )

    log(f"Uploading Short {index}: {item['title']}")

    response = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media
    ).execute()

    video_id = response["id"]

    log("SHORT UPLOADED SUCCESSFULLY!")
    log("Language: " + language)
    log("Link: https://youtu.be/" + video_id)


# ============================================================
# MAIN
# ============================================================

def main():

    log("Starting daily Shorts automation.")

    languages = get_languages()

    log("Today's language schedule: " + ", ".join(languages))

    shorts = generate_shorts(languages)

    for index, item in enumerate(shorts, 1):

        log(f"Processing Short {index} of 3.")

        video_path = create_video(index, item)

        upload_short(video_path, item, index)

        time.sleep(3)

    log("ALL THREE DAILY SHORTS COMPLETED SUCCESSFULLY!")


if __name__ == "__main__":
    main()
