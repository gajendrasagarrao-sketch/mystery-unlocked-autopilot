
import os
import json
import random
import subprocess
import requests
import re
from pathlib import Path


# ============================================================
# CONFIGURATION
# ============================================================

OUTPUT = Path("output")
CLIPS_DIR = OUTPUT / "clips"
ASSETS_DIR = Path("assets")

VIDEO_FILE = OUTPUT / "mystery-unlocked.mp4"
AUDIO_FILE = OUTPUT / "narration.wav"
SCRIPT_FILE = OUTPUT / "script.json"
SUBTITLE_FILE = OUTPUT / "subtitles.srt"
THUMBNAIL_FILE = OUTPUT / "thumbnail.jpg"
THUMBNAIL_TITLE_FILE = OUTPUT / "thumbnail-title.txt"

MUSIC_FILE = ASSETS_DIR / "background-music.mp3"

PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY")

WIDTH = 1280
HEIGHT = 720
FPS = 25

OUTPUT.mkdir(exist_ok=True)
CLIPS_DIR.mkdir(parents=True, exist_ok=True)

if not PIXABAY_API_KEY:
    raise RuntimeError("PIXABAY_API_KEY is missing")


# ============================================================
# COMMAND HELPER
# ============================================================

def run_command(command):

    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )

    if result.returncode != 0:

        raise RuntimeError(
            "Command failed:\n"
            + " ".join(command)
            + "\n"
            + result.stderr[-4000:]
        )


# ============================================================
# LOAD SCRIPT
# ============================================================

def load_script():

    if not SCRIPT_FILE.exists():
        raise FileNotFoundError("script.json not found")

    with open(
        SCRIPT_FILE,
        "r",
        encoding="utf-8"
    ) as file:

        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError("Invalid script.json")

    if not data.get("narration"):
        raise ValueError("Narration is missing")

    if not data.get("title"):
        raise ValueError("Video title is missing")

    return data


# ============================================================
# AUDIO DURATION
# ============================================================

def get_audio_duration():

    if not AUDIO_FILE.exists():
        raise FileNotFoundError("narration.wav not found")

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

    duration = float(result.stdout.strip())

    if duration <= 0:
        raise ValueError("Invalid narration duration")

    print(f"Audio duration: {duration:.2f} seconds")

    return duration


# ============================================================
# FALLBACK SEARCH TERMS
# ============================================================

def get_fallback_terms(category):

    category = category.lower()

    if "science" in category:

        return [
            "space galaxy stars",
            "scientific technology laboratory",
            "universe planets astronomy"
        ]

    if "children" in category:

        return [
            "cute animals nature",
            "magical colorful forest",
            "fairytale fantasy landscape"
        ]

    if "devotional" in category or "mythology" in category:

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

    if "fiction" in category or "fantasy" in category:

        return [
            "fantasy castle",
            "magical forest",
            "fantasy landscape"
        ]

    return [
        "mysterious ancient ruins",
        "dark mysterious forest",
        "dramatic cinematic landscape"
    ]


# ============================================================
# PIXABAY SEARCH
# ============================================================

def search_pixabay_video(search_term):

    print(f"Searching Pixabay: {search_term}")

    url = "https://pixabay.com/api/videos/"

    params = {
        "key": PIXABAY_API_KEY,
        "q": search_term,
        "per_page": 12,
        "safesearch": "true"
    }

    try:

        response = requests.get(
            url,
            params=params,
            timeout=45
        )

        response.raise_for_status()

        results = response.json().get("hits", [])

        random.shuffle(results)

        for item in results:

            videos = item.get("videos", {})

            for quality in ("medium", "small", "large"):

                video = videos.get(quality)

                if not video:
                    continue

                video_url = video.get("url")

                if video_url:
                    return video_url

        print("No suitable footage found.")

    except Exception as error:

        print(f"Pixabay search failed: {error}")

    return None


# ============================================================
# DOWNLOAD VIDEO
# ============================================================

def download_video(video_url, destination):

    try:

        response = requests.get(
            video_url,
            stream=True,
            timeout=90
        )

        response.raise_for_status()

        with open(destination, "wb") as file:

            for chunk in response.iter_content(
                chunk_size=1024 * 1024
            ):

                if chunk:
                    file.write(chunk)

        if destination.exists() and destination.stat().st_size > 10000:

            print(f"Downloaded: {destination.name}")

            return True

        destination.unlink(missing_ok=True)

    except Exception as error:

        print(f"Download failed: {error}")

        destination.unlink(missing_ok=True)

    return False


# ============================================================
# SCENE PLAN
# ============================================================

def get_scenes(data):

    scenes = data.get("scenes", [])

    if not isinstance(scenes, list) or not scenes:

        print(
            "WARNING: No AI scene plan found. "
            "Using category-based fallback footage."
        )

        terms = get_fallback_terms(
            data.get("category", "")
        )

        scenes = [
            {
                "narration_excerpt": data["narration"],
                "visual_prompt": term
            }
            for term in terms
        ]

    valid_scenes = []

    for scene in scenes:

        if not isinstance(scene, dict):
            continue

        excerpt = scene.get("narration_excerpt", "")
        visual = scene.get("visual_prompt", "")

        if not isinstance(excerpt, str):
            continue

        if not isinstance(visual, str):
            continue

        if not visual.strip():
            continue

        valid_scenes.append({
            "narration_excerpt": excerpt.strip(),
            "visual_prompt": visual.strip()
        })

    if not valid_scenes:
        raise ValueError("No valid visual scenes available")

    print(f"Visual scenes available: {len(valid_scenes)}")

    return valid_scenes


# ============================================================
# SCENE DURATION ESTIMATION
# ============================================================

def calculate_scene_durations(scenes, narration, total_duration):

    weights = []

    for scene in scenes:

        excerpt = scene["narration_excerpt"]

        weight = max(len(excerpt.split()), 1)

        weights.append(weight)

    weight_total = sum(weights)

    durations = [
        total_duration * weight / weight_total
        for weight in weights
    ]

    durations = [
        max(duration, 1.0)
        for duration in durations
    ]

    difference = total_duration - sum(durations)

    durations[-1] += difference

    if durations[-1] <= 0:
        raise ValueError("Invalid scene duration calculation")

    print("Approximate scene durations calculated.")

    return durations


# ============================================================
# DOWNLOAD NARRATION-MATCHED SCENES
# ============================================================

def download_scene_clips(data):

    scenes = get_scenes(data)

    narration = data["narration"]

    total_duration = get_audio_duration()

    durations = calculate_scene_durations(
        scenes,
        narration,
        total_duration
    )

    fallback_terms = get_fallback_terms(
        data.get("category", "")
    )

    downloaded = []

    for index, scene in enumerate(scenes):

        print("")
        print(
            f"Preparing scene {index + 1} of {len(scenes)}"
        )

        visual_prompt = scene["visual_prompt"]

        video_url = search_pixabay_video(
            visual_prompt
        )

        if not video_url:

            fallback = fallback_terms[
                index % len(fallback_terms)
            ]

            print(f"Trying fallback: {fallback}")

            video_url = search_pixabay_video(
                fallback
            )

        if not video_url:

            video_url = search_pixabay_video(
                "cinematic nature landscape"
            )

        if not video_url:

            raise RuntimeError(
                f"Could not find footage for scene {index + 1}"
            )

        destination = CLIPS_DIR / f"scene_{index:03d}.mp4"

        if not download_video(video_url, destination):

            raise RuntimeError(
                f"Could not download scene {index + 1}"
            )

        downloaded.append({
            "path": destination,
            "duration": durations[index]
        })

    print("")
    print(f"Downloaded {len(downloaded)} scene clips.")

    return downloaded


# ============================================================
# NORMALIZE EACH SCENE
# ============================================================

def normalize_scenes(downloaded):

    normalized = []

    for index, item in enumerate(downloaded):

        source = item["path"]
        duration = item["duration"]

        destination = (
            CLIPS_DIR / f"normalized_{index:03d}.mp4"
        )

        print(
            f"Processing scene {index + 1} "
            f"({duration:.1f} seconds)..."
        )

        video_filter = (
            f"scale={WIDTH}:{HEIGHT}:"
            "force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT},"
            f"fps={FPS},"
            "setsar=1,"
            "zoompan="
            "z='min(zoom+0.0005,1.08)':"
            "d=1:"
            f"s={WIDTH}x{HEIGHT}:"
            f"fps={FPS}"
        )

        command = [
            "ffmpeg",
            "-y",
            "-stream_loop", "-1",
            "-i", str(source),
            "-t", f"{duration:.3f}",
            "-vf", video_filter,
            "-an",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-pix_fmt", "yuv420p",
            "-r", str(FPS),
            "-movflags", "+faststart",
            str(destination)
        ]

        run_command(command)

        normalized.append(destination)

    print("All scene clips normalized.")

    return normalized


# ============================================================
# CONCATENATE SCENES
# ============================================================

def concatenate_scenes(normalized):

    list_file = CLIPS_DIR / "scene_list.txt"

    with open(
        list_file,
        "w",
        encoding="utf-8"
    ) as file:

        for clip in normalized:

            path = str(clip.resolve())

            path = path.replace("\\", "/")
            path = path.replace("'", "'\\''")

            file.write(
                f"file '{path}'\n"
            )

    silent_video = OUTPUT / "silent-video.mp4"

    command = [
        "ffmpeg",
        "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(list_file),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        "-an",
        str(silent_video)
    ]

    run_command(command)

    print("Scene footage assembled.")

    return silent_video


# ============================================================
# SUBTITLES
# ============================================================

def format_timestamp(seconds):

    milliseconds = int(round(seconds * 1000))

    hours = milliseconds // 3600000

    milliseconds %= 3600000

    minutes = milliseconds // 60000

    milliseconds %= 60000

    secs = milliseconds // 1000

    milliseconds %= 1000

    return (
        f"{hours:02}:"
        f"{minutes:02}:"
        f"{secs:02},"
        f"{milliseconds:03}"
    )


def create_subtitles(narration, duration):

    print("Creating subtitles...")

    words = narration.split()

    if not words:
        raise ValueError("Narration contains no words")

    chunk_size = 9

    chunks = [
        words[index:index + chunk_size]
        for index in range(0, len(words), chunk_size)
    ]

    total_words = len(words)

    current_time = 0.0

    subtitle_lines = []

    for index, chunk in enumerate(chunks):

        chunk_duration = (
            duration * len(chunk) / total_words
        )

        start = current_time

        end = min(
            current_time + chunk_duration,
            duration
        )

        subtitle_lines.extend([
            str(index + 1),
            (
                f"{format_timestamp(start)} --> "
                f"{format_timestamp(end)}"
            ),
            " ".join(chunk),
            ""
        ])

        current_time = end

    with open(
        SUBTITLE_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        file.write("\n".join(subtitle_lines))

    print("Subtitles created.")

    return SUBTITLE_FILE


# ============================================================
# FILTER PATH ESCAPING
# ============================================================

def escape_filter_path(path):

    path = str(Path(path).resolve())

    path = path.replace("\\", "/")
    path = path.replace(":", r"\:")
    path = path.replace("'", r"\'")

    return path


# ============================================================
# FINAL VIDEO
# ============================================================

def create_video(silent_video, duration):

    print("Creating final cinematic video...")

    subtitle_path = escape_filter_path(
        SUBTITLE_FILE
    )

    subtitle_filter = (
        f"subtitles='{subtitle_path}':"
        "force_style="
        "'FontName=DejaVu Sans,"
        "FontSize=22,"
        "PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,"
        "BorderStyle=1,"
        "Outline=2,"
        "Shadow=1,"
        "Alignment=2,"
        "MarginV=35'"
    )

    music_exists = MUSIC_FILE.exists()

    command = [
        "ffmpeg",
        "-y",
        "-stream_loop", "-1",
        "-i", str(silent_video),
        "-i", str(AUDIO_FILE)
    ]

    if music_exists:
        command.extend([
            "-stream_loop", "-1",
            "-i", str(MUSIC_FILE)
        ])

    command.extend([
        "-t", f"{duration:.3f}",
        "-vf", subtitle_filter,
    ])

    if music_exists:

        command.extend([
            "-filter_complex",
            "[1:a]volume=1.0[narration];"
            "[2:a]volume=0.10[music];"
            "[narration][music]amix="
            "inputs=2:duration=first:dropout_transition=2[audio]",
            "-map", "0:v",
            "-map", "[audio]"
        ])

    else:

        command.extend([
            "-map", "0:v",
            "-map", "1:a"
        ])

    command.extend([
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "44100",
        "-movflags", "+faststart",
        str(VIDEO_FILE)
    ])

    run_command(command)

    print("Final video created successfully.")


# ============================================================
# THUMBNAIL TITLE WRAPPING
# ============================================================

def wrap_thumbnail_title(title, max_characters=30):

    words = str(title).split()

    lines = []
    current_line = ""

    for word in words:

        if not current_line:

            current_line = word

        elif len(current_line) + len(word) + 1 <= max_characters:

            current_line += " " + word

        else:

            lines.append(current_line)
            current_line = word

    if current_line:
        lines.append(current_line)

    return "\n".join(lines[:4])


# ============================================================
# THUMBNAIL
# ============================================================

def create_thumbnail(title):

    print("Creating custom thumbnail...")

    temporary_frame = OUTPUT / "thumbnail-frame.jpg"

    run_command([
        "ffmpeg",
        "-y",
        "-ss", "5",
        "-i", str(VIDEO_FILE),
        "-frames:v", "1",
        "-q:v", "2",
        str(temporary_frame)
    ])

    # Save title as a separate UTF-8 file.
    # This avoids complicated FFmpeg escaping problems
    # with apostrophes, colons, Hindi and other characters.

    wrapped_title = wrap_thumbnail_title(title)

    with open(
        THUMBNAIL_TITLE_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        file.write(wrapped_title)

    title_path = escape_filter_path(
        THUMBNAIL_TITLE_FILE
    )

    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    ]

    font = next(
        (
            candidate
            for candidate in font_candidates
            if Path(candidate).exists()
        ),
        None
    )

    # Important:
    # Each drawtext option is separated by exactly one colon.
    # There is no trailing colon before fontfile.

    draw_options = (
        "drawbox=x=0:y=430:w=1280:h=290:"
        "color=black@0.72:t=fill,"
        f"drawtext=textfile='{title_path}':"
        "fontcolor=white:"
        "fontsize=46:"
        "line_spacing=12:"
        "x=(w-text_w)/2:"
        "y=465"
    )

    if font:

        font_path = escape_filter_path(font)

        draw_options += (
            f":fontfile='{font_path}'"
        )

    run_command([
        "ffmpeg",
        "-y",
        "-i", str(temporary_frame),
        "-vf", draw_options,
        "-frames:v", "1",
        "-q:v", "2",
        str(THUMBNAIL_FILE)
    ])

    temporary_frame.unlink(missing_ok=True)

    print("Thumbnail created successfully.")


# ============================================================
# MAIN
# ============================================================

def main():

    print("")
    print("======================================")
    print("MYSTERY UNLOCKED VIDEO GENERATION")
    print("======================================")

    data = load_script()

    duration = get_audio_duration()

    downloaded = download_scene_clips(data)

    normalized = normalize_scenes(downloaded)

    silent_video = concatenate_scenes(normalized)

    create_subtitles(
        data["narration"],
        duration
    )

    create_video(
        silent_video,
        duration
    )

    create_thumbnail(
        data["title"]
    )

    print("")
    print("======================================")
    print("VIDEO GENERATION COMPLETED")
    print("======================================")

    print("Video:", VIDEO_FILE)
    print("Thumbnail:", THUMBNAIL_FILE)
    print("Subtitles:", SUBTITLE_FILE)


if __name__ == "__main__":
    main()
