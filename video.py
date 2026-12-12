
import os
import json
import random
import subprocess
import requests
import textwrap
from pathlib import Path

OUTPUT = Path("output")
CLIPS_DIR = OUTPUT / "clips"
ASSETS_DIR = Path("assets")

VIDEO_FILE = OUTPUT / "mystery-unlocked.mp4"
AUDIO_FILE = OUTPUT / "narration.wav"
SCRIPT_FILE = OUTPUT / "script.json"
SUBTITLE_FILE = OUTPUT / "subtitles.srt"
THUMBNAIL_FILE = OUTPUT / "thumbnail.jpg"
MUSIC_FILE = ASSETS_DIR / "background-music.mp3"

PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY")

WIDTH = 1280
HEIGHT = 720
FPS = 25

if not PIXABAY_API_KEY:
    raise RuntimeError("PIXABAY_API_KEY is missing")


def run_command(command):
    subprocess.run(command, check=True)


def get_search_terms(data):

    category = data.get("category", "").lower()

    if "science" in category:
        return [
            "space galaxy stars",
            "scientific technology",
            "universe planet"
        ]

    if "children" in category:
        return [
            "cute animals nature",
            "magical colorful forest",
            "fairytale fantasy"
        ]

    if "devotional" in category:
        return [
            "Indian temple",
            "Indian mountains sunrise",
            "ancient Indian architecture"
        ]

    if "horror" in category:
        return [
            "dark forest fog",
            "abandoned mansion",
            "mysterious dark road"
        ]

    if "fiction" in category:
        return [
            "fantasy castle",
            "magical forest",
            "fantasy landscape"
        ]

    return [
        "mysterious ancient ruins",
        "foggy forest",
        "dramatic mountains"
    ]


def download_clips(data):

    print("Searching for cinematic footage...")

    CLIPS_DIR.mkdir(parents=True, exist_ok=True)

    downloaded = []

    for term in get_search_terms(data):

        response = requests.get(
            "https://pixabay.com/api/videos/",
            params={
                "key": PIXABAY_API_KEY,
                "q": term,
                "per_page": 10,
                "safesearch": "true"
            },
            timeout=30
        )

        response.raise_for_status()

        videos = response.json().get("hits", [])

        random.shuffle(videos)

        for video in videos:

            if len(downloaded) >= 9:
                break

            variants = video.get("videos", {})

            file_info = (
                variants.get("medium")
                or variants.get("small")
                or variants.get("large")
            )

            if not file_info:
                continue

            filename = CLIPS_DIR / f"clip_{len(downloaded)}.mp4"

            try:

                clip_response = requests.get(
                    file_info["url"],
                    timeout=90
                )

                clip_response.raise_for_status()

                if len(clip_response.content) < 10000:
                    continue

                filename.write_bytes(clip_response.content)

                downloaded.append(filename)

                print("Downloaded:", filename.name)

            except Exception as error:

                print("Clip download failed:", error)

        if len(downloaded) >= 9:
            break

    if not downloaded:
        raise RuntimeError(
            "No Pixabay footage could be downloaded."
        )

    print("Total clips downloaded:", len(downloaded))

    return downloaded


def get_audio_duration():

    result = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(AUDIO_FILE)
        ],
        capture_output=True,
        text=True,
        check=True
    )

    return float(result.stdout.strip())


def normalize_clips(clips):

    print("Preparing cinematic clips...")

    normalized = []

    for index, clip in enumerate(clips):

        output_clip = CLIPS_DIR / f"normalized_{index}.mp4"

        run_command([
            "ffmpeg", "-y",
            "-i", str(clip),
            "-vf",
            "scale=1280:720:force_original_aspect_ratio=increase,"
            "crop=1280:720,"
            "fps=25,"
            "zoompan=z='min(zoom+0.0005,1.08)':"
            "x='iw/2-(iw/zoom/2)':"
            "y='ih/2-(ih/zoom/2)':"
            "d=1:s=1280x720:fps=25,"
            "format=yuv420p",
            "-an",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-r", "25",
            str(output_clip)
        ])

        normalized.append(output_clip)

    return normalized


def create_subtitles(narration, duration):

    print("Creating subtitles...")

    words = narration.split()

    if not words:
        raise RuntimeError("Narration is empty.")

    chunks = []

    current = []

    for word in words:

        current.append(word)

        if len(current) >= 9:
            chunks.append(" ".join(current))
            current = []

    if current:
        chunks.append(" ".join(current))

    total_words = len(words)
    current_time = 0.0

    def timestamp(seconds):

        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        milliseconds = int((seconds % 1) * 1000)

        return (
            f"{hours:02d}:{minutes:02d}:"
            f"{secs:02d},{milliseconds:03d}"
        )

    with open(
        SUBTITLE_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        for index, chunk in enumerate(chunks):

            word_count = len(chunk.split())

            segment_duration = (
                duration * word_count / total_words
            )

            start = current_time
            end = min(duration, start + segment_duration)

            file.write(f"{index + 1}\n")
            file.write(
                f"{timestamp(start)} --> {timestamp(end)}\n"
            )
            file.write(chunk + "\n\n")

            current_time = end

    print("Subtitles saved:", SUBTITLE_FILE)


def escape_filter_path(path):

    return str(path.resolve()).replace("\\", "\\\\").replace(":", "\\:")


def create_video(normalized, duration):

    print("Creating final cinematic video...")

    list_file = CLIPS_DIR / "list.txt"

    with open(
        list_file,
        "w",
        encoding="utf-8"
    ) as file:

        for clip in normalized:
            file.write(f"file '{clip.resolve()}'\n")

    silent_video = CLIPS_DIR / "silent.mp4"

    run_command([
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(list_file),
        "-c", "copy",
        str(silent_video)
    ])

    subtitle_path = escape_filter_path(SUBTITLE_FILE)

    subtitle_filter = (
        f"subtitles=filename='{subtitle_path}':"
        "force_style='FontName=Noto Sans Devanagari,"
        "FontSize=24,Outline=2,Shadow=1,"
        "Alignment=2,MarginV=35'"
    )

    if MUSIC_FILE.exists():

        print("Adding background music...")

        run_command([
            "ffmpeg", "-y",
            "-stream_loop", "-1",
            "-i", str(silent_video),
            "-i", str(AUDIO_FILE),
            "-stream_loop", "-1",
            "-i", str(MUSIC_FILE),
            "-filter_complex",
            "[1:a]volume=1.0[narr];"
            "[2:a]volume=0.10[music];"
            "[narr][music]amix=inputs=2:"
            "duration=first:dropout_transition=2[a]",
            "-map", "0:v:0",
            "-map", "[a]",
            "-vf", subtitle_filter,
            "-t", str(duration),
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-c:a", "aac",
            "-b:a", "192k",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(VIDEO_FILE)
        ])

    else:

        print("No background music found. Using narration only.")

        run_command([
            "ffmpeg", "-y",
            "-stream_loop", "-1",
            "-i", str(silent_video),
            "-i", str(AUDIO_FILE),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-vf", subtitle_filter,
            "-shortest",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-c:a", "aac",
            "-b:a", "192k",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(VIDEO_FILE)
        ])

    print("Final video created:", VIDEO_FILE)


def create_thumbnail(title):

    print("Creating custom thumbnail...")

    font_candidates = [
        "/usr/share/fonts/truetype/noto/"
        "NotoSansDevanagari-Regular.ttf",

        "/usr/share/fonts/truetype/dejavu/"
        "DejaVuSans-Bold.ttf"
    ]

    font_file = next(
        (font for font in font_candidates if Path(font).exists()),
        None
    )

    if not font_file:
        raise RuntimeError("Thumbnail font not found.")

    thumbnail_text = textwrap.fill(
        title.strip(),
        width=24
    )

    text_file = OUTPUT / "thumbnail-title.txt"

    text_file.write_text(
        thumbnail_text,
        encoding="utf-8"
    )

    run_command([
        "ffmpeg", "-y",
        "-ss", "5",
        "-i", str(VIDEO_FILE),
        "-frames:v", "1",
        "-vf",
        "drawbox=x=0:y=430:w=1280:h=290:"
        "color=black@0.65:t=fill,"
        f"drawtext=fontfile='{font_file}':"
        f"textfile='{text_file}':"
        "text_shaping=1:"
        "fontcolor=white:"
        "fontsize=58:"
        "line_spacing=12:"
        "x=(w-text_w)/2:"
        "y=470",
        "-q:v", "2",
        str(THUMBNAIL_FILE)
    ])

    text_file.unlink(missing_ok=True)

    print("Thumbnail created:", THUMBNAIL_FILE)


def main():

    print("Mystery Unlocked video production started.")

    with open(
        SCRIPT_FILE,
        "r",
        encoding="utf-8"
    ) as file:

        data = json.load(file)

    narration = data.get("narration", "")

    if not narration.strip():
        raise RuntimeError("Narration is missing from script.json")

    if not AUDIO_FILE.exists():
        raise FileNotFoundError("Narration audio is missing.")

    duration = get_audio_duration()

    print(f"Narration duration: {duration / 60:.2f} minutes")

    clips = download_clips(data)

    normalized = normalize_clips(clips)

    create_subtitles(narration, duration)

    create_video(normalized, duration)

    create_thumbnail(data.get("title", "Mystery Unlocked"))

    print("")
    print("====================================")
    print("VIDEO PRODUCTION COMPLETED")
    print("====================================")


if __name__ == "__main__":
    main()
