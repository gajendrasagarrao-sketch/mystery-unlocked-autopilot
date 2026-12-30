
import os
import json
import subprocess
import requests
import re
from pathlib import Path

# ============================================================
# MYSTERY UNLOCKED - VIDEO GENERATOR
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
MUSIC_FILE = OUTPUT / "generated-ambient-music.wav"

PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY")

WIDTH = 1280
HEIGHT = 720
FPS = 25

OUTPUT.mkdir(exist_ok=True)
CLIPS_DIR.mkdir(parents=True, exist_ok=True)

if not PIXABAY_API_KEY:
    raise RuntimeError("PIXABAY_API_KEY is missing")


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
            + result.stderr[-5000:]
        )


# ============================================================
# LOAD SCRIPT AND AUDIO
# ============================================================

def load_script():
    if not SCRIPT_FILE.exists():
        raise FileNotFoundError("script.json not found")

    with open(SCRIPT_FILE, encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError("Invalid script.json")

    if not data.get("narration") or not data.get("title"):
        raise ValueError("Narration or title is missing")

    return data


def get_audio_duration():
    if not AUDIO_FILE.exists():
        raise FileNotFoundError("narration.wav not found")

    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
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

    print(f"Narration duration: {duration:.1f} seconds", flush=True)
    return duration


# ============================================================
# AUTOMATIC ORIGINAL SUSPENSE AMBIENCE
# ============================================================

def generate_background_music(duration):
    print("Generating original suspense ambience...", flush=True)

    fade_out_start = max(0, duration - 5)

    command = [
        "ffmpeg", "-y",

        "-f", "lavfi",
        "-i",
        f"anoisesrc=color=pink:amplitude=0.08:"
        f"sample_rate=44100:duration={duration}",

        "-f", "lavfi",
        "-i",
        f"sine=frequency=55:sample_rate=44100:duration={duration}",

        "-f", "lavfi",
        "-i",
        f"sine=frequency=82.4:sample_rate=44100:duration={duration}",

        "-f", "lavfi",
        "-i",
        f"sine=frequency=110:sample_rate=44100:duration={duration}",

        "-filter_complex",
        (
            "[0:a]lowpass=f=500,volume=0.22[a0];"
            "[1:a]volume=0.12[a1];"
            "[2:a]volume=0.08[a2];"
            "[3:a]volume=0.05[a3];"
            "[a0][a1][a2][a3]"
            "amix=inputs=4:normalize=0,"
            "afade=t=in:st=0:d=3,"
            f"afade=t=out:st={fade_out_start}:d=5"
            "[music]"
        ),

        "-map", "[music]",
        "-t", str(duration),
        "-ar", "44100",
        "-ac", "2",
        str(MUSIC_FILE)
    ]

    run_command(command)

    print("Original suspense ambience created.", flush=True)


# ============================================================
# CATEGORY FALLBACKS
# No generic ocean or random nature fallback.
# ============================================================

def get_fallback_terms(category):
    category = str(category).lower()

    if "science" in category:
        return [
            "space galaxy planets",
            "scientific laboratory",
            "astronomy telescope universe"
        ]

    if "children" in category:
        return [
            "storybook illustration",
            "magical castle fantasy",
            "cute animals"
        ]

    if "devotional" in category or "mythology" in category:
        return [
            "ancient Indian temple",
            "Indian historical architecture",
            "Indian mythology sculpture"
        ]

    if "horror" in category:
        return [
            "abandoned haunted house",
            "dark foggy forest",
            "old abandoned building"
        ]

    if "fiction" in category or "fantasy" in category:
        return [
            "fantasy castle",
            "magical fantasy world",
            "medieval fantasy village"
        ]

    return [
        "ancient historical ruins",
        "ancient historical architecture",
        "archaeological excavation"
    ]


# ============================================================
# PIXABAY SEARCH WITH TAG RELEVANCE
# ============================================================

STOP_WORDS = {
    "the", "and", "for", "with", "from", "that",
    "this", "into", "about", "scene", "cinematic",
    "video", "footage", "show", "shows", "showing",
    "dramatic", "beautiful", "wide", "shot"
}


def search_pixabay_video(search_term):
    print(f"Searching for relevant footage: {search_term}", flush=True)

    url = "https://pixabay.com/api/videos/"

    params = {
        "key": PIXABAY_API_KEY,
        "q": search_term,
        "per_page": 30,
        "safesearch": "true"
    }

    try:
        response = requests.get(url, params=params, timeout=45)
        response.raise_for_status()

        results = response.json().get("hits", [])

        query_words = {
            word.lower()
            for word in re.findall(r"[a-zA-Z]{3,}", search_term)
            if word.lower() not in STOP_WORDS
        }

        ranked = []

        for item in results:
            tags = set(
                word.lower()
                for word in re.findall(
                    r"[a-zA-Z]{3,}",
                    item.get("tags", "")
                )
            )

            score = len(query_words.intersection(tags))

            if score < 1:
                continue

            videos = item.get("videos", {})

            for quality in ("medium", "small", "large"):
                video = videos.get(quality)

                if video and video.get("url"):
                    ranked.append((score, video["url"]))
                    break

        if not ranked:
            print("No sufficiently relevant footage found.", flush=True)
            return None

        ranked.sort(key=lambda item: item[0], reverse=True)

        print(f"Best relevance score: {ranked[0][0]}", flush=True)
        return ranked[0][1]

    except Exception as error:
        print(f"Pixabay search failed: {error}", flush=True)
        return None


# ============================================================
# DOWNLOAD CLIPS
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
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    file.write(chunk)

        if destination.exists() and destination.stat().st_size > 10000:
            print(f"Downloaded {destination.name}", flush=True)
            return True

    except Exception as error:
        print(f"Download failed: {error}", flush=True)

    destination.unlink(missing_ok=True)
    return False


# ============================================================
# SCENE PLAN
# ============================================================

def get_scenes(data):
    scenes = data.get("scenes", [])

    if not isinstance(scenes, list) or not scenes:
        print("No AI scene plan found. Using category-specific footage.", flush=True)

        terms = get_fallback_terms(data.get("category", ""))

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

        if isinstance(excerpt, str) and isinstance(visual, str):
            if visual.strip():
                valid_scenes.append({
                    "narration_excerpt": excerpt.strip(),
                    "visual_prompt": visual.strip()
                })

    if not valid_scenes:
        raise ValueError("No valid visual scenes available")

    print(f"Visual scenes: {len(valid_scenes)}", flush=True)
    return valid_scenes


def calculate_scene_durations(scenes, total_duration):
    weights = [
        max(len(scene["narration_excerpt"].split()), 1)
        for scene in scenes
    ]

    total_weight = sum(weights)

    durations = [
        total_duration * weight / total_weight
        for weight in weights
    ]

    durations[-1] += total_duration - sum(durations)

    return durations


def download_scene_clips(data):
    scenes = get_scenes(data)
    duration = get_audio_duration()
    durations = calculate_scene_durations(scenes, duration)

    fallback_terms = get_fallback_terms(data.get("category", ""))
    downloaded = []

    for index, scene in enumerate(scenes):
        print(
            f"\nPreparing scene {index + 1}/{len(scenes)}",
            flush=True
        )

        video_url = search_pixabay_video(scene["visual_prompt"])

        if not video_url:
            fallback = fallback_terms[index % len(fallback_terms)]
            print(f"Trying category fallback: {fallback}", flush=True)
            video_url = search_pixabay_video(fallback)

        if not video_url:
            raise RuntimeError(
                f"No relevant footage found for scene {index + 1}. "
                "Stopping rather than using unrelated footage."
            )

        destination = CLIPS_DIR / f"scene_{index:03d}.mp4"

        if not download_video(video_url, destination):
            raise RuntimeError(f"Could not download scene {index + 1}")

        downloaded.append({
            "path": destination,
            "duration": durations[index]
        })

    return downloaded


# ============================================================
# NORMALIZE SCENES
# ============================================================

def normalize_scenes(downloaded):
    normalized = []

    for index, item in enumerate(downloaded):
        source = item["path"]
        duration = item["duration"]

        destination = CLIPS_DIR / f"normalized_{index:03d}.mp4"

        print(
            f"Processing scene {index + 1}: {duration:.1f} seconds",
            flush=True
        )

        video_filter = (
            f"scale={WIDTH}:{HEIGHT}:"
            "force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT},"
            f"fps={FPS},setsar=1,"
            "zoompan=z='min(zoom+0.0005,1.08)':"
            f"d=1:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )

        run_command([
            "ffmpeg", "-y",
            "-stream_loop", "-1",
            "-i", str(source),
            "-t", f"{duration:.3f}",
            "-vf", video_filter,
            "-an",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-pix_fmt", "yuv420p",
            "-r", str(FPS),
            str(destination)
        ])

        normalized.append(destination)

    return normalized


# ============================================================
# CONCATENATE SCENES
# ============================================================

def concatenate_scenes(normalized):
    list_file = CLIPS_DIR / "scene_list.txt"

    with open(list_file, "w", encoding="utf-8") as file:
        for clip in normalized:
            path = str(clip.resolve()).replace("\\", "/")
            path = path.replace("'", "'\\''")
            file.write(f"file '{path}'\n")

    silent_video = OUTPUT / "silent-video.mp4"

    run_command([
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(list_file),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        "-an",
        str(silent_video)
    ])

    print("Scene footage assembled.", flush=True)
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
    print("Creating subtitles...", flush=True)

    words = narration.split()

    if not words:
        raise ValueError("Narration contains no words")

    chunk_size = 7
    chunks = [
        words[index:index + chunk_size]
        for index in range(0, len(words), chunk_size)
    ]

    total_words = len(words)
    current_time = 0.0
    lines = []

    for index, chunk in enumerate(chunks):
        chunk_duration = duration * len(chunk) / total_words

        start = current_time
        end = min(current_time + chunk_duration, duration)

        lines.extend([
            str(index + 1),
            f"{format_timestamp(start)} --> {format_timestamp(end)}",
            " ".join(chunk),
            ""
        ])

        current_time = end

    with open(SUBTITLE_FILE, "w", encoding="utf-8") as file:
        file.write("\n".join(lines))

    print("Subtitles created.", flush=True)
    return SUBTITLE_FILE


# ============================================================
# FINAL VIDEO WITH GENERATED MUSIC
# ============================================================

def escape_filter_path(path):
    path = str(Path(path).resolve())
    path = path.replace("\\", "/")
    path = path.replace(":", r"\:")
    path = path.replace("'", r"\'")
    return path


def create_video(silent_video, duration):
    print("Creating final video with background ambience...", flush=True)

    subtitle_path = escape_filter_path(SUBTITLE_FILE)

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

    generate_background_music(duration)

    command = [
        "ffmpeg", "-y",
        "-i", str(silent_video),
        "-i", str(AUDIO_FILE),
        "-i", str(MUSIC_FILE),
        "-t", f"{duration:.3f}",
        "-vf", subtitle_filter,
        "-filter_complex",
        (
            "[1:a]volume=1.0[narration];"
            "[2:a]volume=0.14[music];"
            "[narration][music]"
            "amix=inputs=2:duration=first:"
            "dropout_transition=3:normalize=0[audio]"
        ),
        "-map", "0:v",
        "-map", "[audio]",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "44100",
        "-movflags", "+faststart",
        str(VIDEO_FILE)
    ]

    run_command(command)
    print("Final video created successfully.", flush=True)


# ============================================================
# THUMBNAIL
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


def create_thumbnail(title):
    print("Creating thumbnail...", flush=True)

    temporary_frame = OUTPUT / "thumbnail-frame.jpg"

    run_command([
        "ffmpeg", "-y",
        "-ss", "5",
        "-i", str(VIDEO_FILE),
        "-frames:v", "1",
        "-q:v", "2",
        str(temporary_frame)
    ])

    wrapped_title = wrap_thumbnail_title(title)

    with open(THUMBNAIL_TITLE_FILE, "w", encoding="utf-8") as file:
        file.write(wrapped_title)

    title_path = escape_filter_path(THUMBNAIL_TITLE_FILE)

    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
    ]

    font = next(
        (candidate for candidate in font_candidates if Path(candidate).exists()),
        None
    )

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
        draw_options += f":fontfile='{escape_filter_path(font)}'"

    run_command([
        "ffmpeg", "-y",
        "-i", str(temporary_frame),
        "-vf", draw_options,
        "-frames:v", "1",
        "-q:v", "2",
        str(THUMBNAIL_FILE)
    ])

    temporary_frame.unlink(missing_ok=True)
    print("Thumbnail created successfully.", flush=True)


# ============================================================
# MAIN
# ============================================================

def main():
    print("\n======================================")
    print("MYSTERY UNLOCKED VIDEO GENERATION")
    print("======================================\n", flush=True)

    data = load_script()

    downloaded = download_scene_clips(data)
    normalized = normalize_scenes(downloaded)
    silent_video = concatenate_scenes(normalized)

    duration = get_audio_duration()

    create_subtitles(data["narration"], duration)
    create_video(silent_video, duration)
    create_thumbnail(data["title"])

    print("\n======================================")
    print("VIDEO GENERATION COMPLETED")
    print("======================================")
    print("Video:", VIDEO_FILE)
    print("Thumbnail:", THUMBNAIL_FILE)
    print("Subtitles:", SUBTITLE_FILE)


if __name__ == "__main__":
    main()
