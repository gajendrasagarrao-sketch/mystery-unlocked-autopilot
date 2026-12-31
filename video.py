import os
import json
import random
import re
import subprocess
from pathlib import Path
from difflib import SequenceMatcher

import requests
from faster_whisper import WhisperModel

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
MUSIC_FILE = OUTPUT / "generated-ambient-music.wav"

PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY")
WHISPER_MODEL_SIZE = os.environ.get("WHISPER_MODEL_SIZE", "base.en")

WIDTH = 1280
HEIGHT = 720
FPS = 25
MUSIC_VOLUME = 0.16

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
            + " ".join(map(str, command))
            + "\n"
            + result.stderr[-5000:]
        )


# ============================================================
# LOAD SCRIPT AND AUDIO DURATION
# ============================================================

def load_script():
    if not SCRIPT_FILE.exists():
        raise FileNotFoundError("script.json not found")

    with open(SCRIPT_FILE, "r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError("Invalid script.json")
    if not data.get("narration"):
        raise ValueError("Narration is missing")
    if not data.get("title"):
        raise ValueError("Video title is missing")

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

    print(f"Audio duration: {duration:.2f} seconds")
    return duration


# ============================================================
# SPEECH RECOGNITION: REAL WORD TIMESTAMPS
# ============================================================

def transcribe_with_word_timestamps():
    if not AUDIO_FILE.exists():
        raise FileNotFoundError("narration.wav not found")

    print(f"Loading Faster-Whisper model: {WHISPER_MODEL_SIZE}")
    model = WhisperModel(
        WHISPER_MODEL_SIZE,
        device="cpu",
        compute_type="int8"
    )

    segments, info = model.transcribe(
        str(AUDIO_FILE),
        word_timestamps=True,
        vad_filter=True,
        beam_size=5
    )

    words = []
    transcript_parts = []

    for segment in segments:
        if segment.text:
            transcript_parts.append(segment.text.strip())

        for word in (segment.words or []):
            token = (word.word or "").strip()
            if token:
                words.append({
                    "text": token,
                    "start": max(0.0, float(word.start)),
                    "end": max(float(word.start), float(word.end))
                })

    if not words:
        raise RuntimeError(
            "Whisper returned no word timestamps. "
            "Check that narration.wav contains valid audio."
        )

    print(
        f"Speech recognized: {len(words)} words; "
        f"detected language: {info.language}"
    )
    return words, " ".join(transcript_parts)


def clean_token(value):
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def find_excerpt_time(excerpt, words, search_from=0):
    """Find the closest occurrence of a scene excerpt in recognized words."""
    target = [
        clean_token(token)
        for token in excerpt.split()
        if clean_token(token)
    ]
    spoken = [clean_token(item["text"]) for item in words]

    if not target:
        return None

    # Exact contiguous match first.
    max_start = max(0, len(spoken) - len(target) + 1)
    for start in range(max(0, search_from), max_start):
        if spoken[start:start + len(target)] == target:
            end_index = start + len(target) - 1
            return (
                words[start]["start"],
                words[end_index]["end"],
                end_index + 1
            )

    # Fuzzy window match handles punctuation and small ASR differences.
    best = None
    best_score = 0.0
    target_text = " ".join(target)
    min_window = max(1, len(target) - 3)
    max_window = len(target) + 4

    for start in range(max(0, search_from), len(spoken)):
        for size in range(min_window, max_window + 1):
            end = start + size
            if end > len(spoken):
                break
            candidate = " ".join(spoken[start:end])
            score = SequenceMatcher(
                None, target_text, candidate
            ).ratio()
            if score > best_score:
                best_score = score
                best = (start, end - 1, end)

    if best and best_score >= 0.72:
        start, end_index, next_index = best
        return (
            words[start]["start"],
            words[end_index]["end"],
            next_index
        )

    return None


def align_scenes_to_audio(scenes, words, duration):
    """Use the narration excerpts to locate scene boundaries in the audio."""
    aligned = []
    cursor = 0

    for index, scene in enumerate(scenes):
        match = find_excerpt_time(
            scene["narration_excerpt"],
            words,
            search_from=cursor
        )

        if match:
            start, end, next_cursor = match
            cursor = max(cursor, next_cursor)
            aligned.append({
                **scene,
                "start": start,
                "end": end,
                "matched": True
            })
        else:
            print(
                f"WARNING: Could not locate excerpt for scene {index + 1}; "
                "will estimate its timing."
            )
            aligned.append({
                **scene,
                "start": None,
                "end": None,
                "matched": False
            })

    # Fill unmatched scene times between matched anchors using narration
    # excerpt word counts. This is only a fallback for imperfect ASR matches.
    known = [
        i for i, scene in enumerate(aligned)
        if scene["start"] is not None
    ]

    if not known:
        total_weight = sum(
            max(1, len(s["narration_excerpt"].split()))
            for s in aligned
        )
        t = 0.0
        for scene in aligned:
            weight = max(1, len(scene["narration_excerpt"].split()))
            span = duration * weight / total_weight
            scene["start"] = t
            scene["end"] = min(duration, t + span)
            t += span
    else:
        # Before first anchor.
        first = known[0]
        if first > 0:
            boundary = aligned[first]["start"]
            weights = [
                max(1, len(aligned[i]["narration_excerpt"].split()))
                for i in range(first)
            ]
            total = sum(weights)
            t = 0.0
            for i, weight in enumerate(weights):
                span = boundary * weight / total
                aligned[i]["start"] = t
                aligned[i]["end"] = t + span
                t += span

        # Between anchors.
        for left, right in zip(known, known[1:]):
            gap_start = aligned[left]["end"]
            gap_end = aligned[right]["start"]
            missing = list(range(left + 1, right))
            if not missing:
                continue
            weights = [
                max(1, len(aligned[i]["narration_excerpt"].split()))
                for i in missing
            ]
            total = sum(weights)
            t = gap_start
            for i, weight in zip(missing, weights):
                span = max(0.1, (gap_end - gap_start) * weight / total)
                aligned[i]["start"] = t
                aligned[i]["end"] = t + span
                t += span

        # After last anchor.
        last = known[-1]
        if last < len(aligned) - 1:
            missing = list(range(last + 1, len(aligned)))
            start_time = aligned[last]["end"]
            remaining = max(0.1, duration - start_time)
            weights = [
                max(1, len(aligned[i]["narration_excerpt"].split()))
                for i in missing
            ]
            total = sum(weights)
            t = start_time
            for i, weight in zip(missing, weights):
                span = remaining * weight / total
                aligned[i]["start"] = t
                aligned[i]["end"] = t + span
                t += span

    # Enforce monotonic, positive, non-overlapping scene intervals.
    previous_end = 0.0
    for i, scene in enumerate(aligned):
        start = max(previous_end, float(scene["start"] or 0.0))
        end = float(scene["end"] or start + 1.0)
        if i == len(aligned) - 1:
            end = duration
        end = min(duration, max(start + 0.5, end))
        scene["start"] = min(start, max(0.0, duration - 0.5))
        scene["end"] = end
        previous_end = end

    print("Scene timing aligned to recognized narration.")
    return aligned


# ============================================================
# PIXABAY FOOTAGE
# ============================================================

def get_fallback_terms(category):
    category = str(category).lower()

    if "science" in category:
        return ["scientific laboratory experiment", "astronomy telescope observatory"]
    if "children" in category:
        return ["storybook illustration animation", "cute woodland animals"]
    if "devotional" in category or "mythology" in category:
        return ["Indian temple architecture", "ancient Indian sculpture"]
    if "horror" in category:
        return ["abandoned house dark hallway", "foggy forest at night"]
    if "fiction" in category or "fantasy" in category:
        return ["fantasy castle cinematic", "enchanted forest fantasy"]
    return ["ancient historical ruins", "archival historical documents"]


def search_pixabay_video(search_term):
    print(f"Searching Pixabay: {search_term}")
    url = "https://pixabay.com/api/videos/"
    params = {
        "key": PIXABAY_API_KEY,
        "q": search_term,
        "per_page": 20,
        "safesearch": "true"
    }

    try:
        response = requests.get(url, params=params, timeout=45)
        response.raise_for_status()
        results = response.json().get("hits", [])
        random.shuffle(results)

        for item in results:
            videos = item.get("videos", {})
            for quality in ("medium", "small", "large"):
                video = videos.get(quality)
                if video and video.get("url"):
                    return video["url"]
    except Exception as error:
        print(f"Pixabay search failed: {error}")

    print("No footage found for this search.")
    return None


def download_video(video_url, destination):
    try:
        response = requests.get(
            video_url, stream=True, timeout=90
        )
        response.raise_for_status()

        with open(destination, "wb") as file:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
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


def get_scenes(data):
    scenes = data.get("scenes", [])
    if not isinstance(scenes, list) or not scenes:
        raise ValueError(
            "No AI scene plan found. Refusing to use unrelated generic footage."
        )

    valid = []
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        excerpt = scene.get("narration_excerpt")
        visual = scene.get("visual_prompt")
        if (
            isinstance(excerpt, str) and excerpt.strip()
            and isinstance(visual, str) and visual.strip()
        ):
            valid.append({
                "narration_excerpt": excerpt.strip(),
                "visual_prompt": visual.strip()
            })

    if not valid:
        raise ValueError("No valid visual scenes available")

    print(f"Visual scenes available: {len(valid)}")
    return valid


def download_scene_clips(aligned_scenes, category):
    fallback_terms = get_fallback_terms(category)
    downloaded = []

    for index, scene in enumerate(aligned_scenes):
        duration = scene["end"] - scene["start"]
        if duration < 0.5:
            continue

        print(
            f"\nPreparing scene {index + 1}/{len(aligned_scenes)} "
            f"({duration:.1f}s)"
        )

        video_url = search_pixabay_video(scene["visual_prompt"])

        if not video_url:
            # Use category fallback only as a last resort; never generic nature.
            fallback = fallback_terms[index % len(fallback_terms)]
            print(f"Trying category fallback: {fallback}")
            video_url = search_pixabay_video(fallback)

        if not video_url:
            raise RuntimeError(
                f"No relevant footage found for scene {index + 1}: "
                f"{scene['visual_prompt']}"
            )

        destination = CLIPS_DIR / f"scene_{index:03d}.mp4"
        if not download_video(video_url, destination):
            raise RuntimeError(f"Could not download scene {index + 1}")

        downloaded.append({
            "path": destination,
            "duration": duration
        })

    if not downloaded:
        raise RuntimeError("No scene clips were downloaded")

    return downloaded


# ============================================================
# VIDEO PROCESSING
# ============================================================

def normalize_scenes(downloaded):
    normalized = []

    for index, item in enumerate(downloaded):
        source = item["path"]
        duration = item["duration"]
        destination = CLIPS_DIR / f"normalized_{index:03d}.mp4"

        print(f"Processing visual scene {index + 1}...")
        video_filter = (
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT},fps={FPS},setsar=1,"
            "zoompan=z='min(zoom+0.0005,1.08)':d=1:"
            f"s={WIDTH}x{HEIGHT}:fps={FPS}"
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
            "-movflags", "+faststart",
            str(destination)
        ])
        normalized.append(destination)

    return normalized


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
        "-f", "concat", "-safe", "0",
        "-i", str(list_file),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        "-an",
        str(silent_video)
    ])
    print("Scene footage assembled.")
    return silent_video


# ============================================================
# WORD-TIMED SUBTITLES
# ============================================================

def format_timestamp(seconds):
    milliseconds = int(round(max(0.0, seconds) * 1000))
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


def create_subtitles_from_words(words, duration):
    print("Creating word-timestamped subtitles...")
    subtitle_lines = []
    chunks = []
    current = []

    for item in words:
        current.append(item)
        # Short readable subtitle phrases, with natural punctuation breaks.
        punctuation = item["text"].endswith((".", "?", "!", ",", ";", ":"))
        if len(current) >= 7 or (len(current) >= 3 and punctuation):
            chunks.append(current)
            current = []

    if current:
        chunks.append(current)

    for index, chunk in enumerate(chunks, start=1):
        start = max(0.0, chunk[0]["start"])
        end = min(duration, chunk[-1]["end"])
        if end <= start:
            end = min(duration, start + 0.25)

        text = " ".join(item["text"] for item in chunk).strip()
        subtitle_lines.extend([
            str(index),
            f"{format_timestamp(start)} --> {format_timestamp(end)}",
            text,
            ""
        ])

    with open(SUBTITLE_FILE, "w", encoding="utf-8") as file:
        file.write("\n".join(subtitle_lines))

    print(f"Created {len(chunks)} synchronized subtitle cues.")
    return SUBTITLE_FILE


# ============================================================
# BACKGROUND MUSIC
# ============================================================

def generate_background_music(duration):
    print("Generating original ambient suspense music...")
    MUSIC_FILE.parent.mkdir(parents=True, exist_ok=True)

    # Original generated ambience; no external music file or paid service.
    filter_complex = (
        "[0:a]volume=0.10,lowpass=f=700[n];"
        "[1:a]volume=0.13,lowpass=f=180[s];"
        "[n][s]amix=inputs=2:duration=longest,"
        "afade=t=in:st=0:d=3,"
        f"afade=t=out:st={max(0, duration - 5):.2f}:d=5,"
        "volume=1.0[out]"
    )

    run_command([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i",
        f"anoisesrc=color=pink:sample_rate=44100:duration={duration:.3f}",
        "-f", "lavfi", "-i",
        f"sine=frequency=55:sample_rate=44100:duration={duration:.3f}",
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-c:a", "pcm_s16le",
        str(MUSIC_FILE)
    ])

    return MUSIC_FILE


# ============================================================
# FINAL VIDEO
# ============================================================

def escape_filter_path(path):
    value = str(Path(path).resolve()).replace("\\", "/")
    value = value.replace(":", r"\:")
    value = value.replace("'", r"\'")
    return value


def create_video(silent_video, duration):
    print("Creating final documentary video...")
    generate_background_music(duration)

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

    command = [
        "ffmpeg", "-y",
        "-i", str(silent_video),
        "-i", str(AUDIO_FILE),
        "-i", str(MUSIC_FILE),
        "-t", f"{duration:.3f}",
        "-vf", subtitle_filter,
        "-filter_complex",
        f"[1:a]volume=1.0[narration];"
        f"[2:a]volume={MUSIC_VOLUME}[music];"
        "[narration][music]amix=inputs=2:duration=first:"
        "dropout_transition=2:normalize=0,"
        "alimiter=limit=0.95[audio]",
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
    print("Final video created successfully.")


# ============================================================
# CINEMATIC MYSTERY UNLOCKED THUMBNAIL
# ============================================================

def create_thumbnail_hook(title, max_words=4):
    """Create a short, readable thumbnail headline."""

    stopwords = {
        "the", "of", "a", "an", "and", "in",
        "to", "for", "is", "was", "are", "were",
        "its", "on", "with", "how", "why"
    }

    words = re.findall(r"[A-Za-z0-9]+", str(title))
    meaningful = [word for word in words if word.lower() not in stopwords]

    if not meaningful:
        meaningful = words

    selected = meaningful[:max_words]
    lines = []
    current = ""

    for word in selected:
        candidate = (current + " " + word).strip()
        if len(candidate) <= 17:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word

    if current:
        lines.append(current)

    return "\n".join(lines[:3]).upper()


def create_thumbnail(title, clean_video=None):
    print("Creating cinematic Mystery Unlocked thumbnail...")
    temporary_frame = OUTPUT / "thumbnail-frame.jpg"

    # Use the video BEFORE subtitles are burned in. This prevents subtitle
    # words from appearing behind the thumbnail headline.
    source_video = Path(clean_video) if clean_video else VIDEO_FILE
    if not source_video.exists():
        source_video = VIDEO_FILE
    if not source_video.exists():
        raise FileNotFoundError("Video file not found for thumbnail.")

    # Extract a clean frame from the documentary footage.
    run_command([
        "ffmpeg", "-y",
        "-ss", "5",
        "-i", str(source_video),
        "-frames:v", "1",
        "-vf",
        "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720",
        "-q:v", "2",
        str(temporary_frame)
    ])

    if not temporary_frame.exists():
        raise RuntimeError("Could not extract thumbnail frame.")

    headline = create_thumbnail_hook(title)
    # Keep only common ASCII characters supported by the thumbnail font.
    headline = re.sub(r"[^A-Z0-9 \n!?'&-]", "", headline.upper())

    with open(THUMBNAIL_TITLE_FILE, "w", encoding="ascii") as file:
        file.write(headline)

    title_path = escape_filter_path(THUMBNAIL_TITLE_FILE)

    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"
    ]
    font = next(
        (candidate for candidate in font_candidates if Path(candidate).exists()),
        None
    )

    font_option = ""
    if font:
        font_option = f"fontfile='{escape_filter_path(font)}':"

    # Cinematic colour treatment, dark title panel, yellow accent,
    # and bold headline that remains readable on mobile screens.
    draw_options = (
        "eq=contrast=1.12:saturation=1.18:brightness=-0.02,"
        "drawbox=x=0:y=365:w=1280:h=355:color=0x07111F@0.88:t=fill,"
        "drawbox=x=0:y=365:w=16:h=355:color=0xFFD447@1:t=fill,"
        f"drawtext={font_option}text='MYSTERY UNLOCKED':"
        "fontcolor=0xFFD447:fontsize=27:x=70:y=405:"
        "borderw=1:bordercolor=black,"
        f"drawtext={font_option}textfile='{title_path}':"
        "fontcolor=white:fontsize=68:line_spacing=8:"
        "x=70:y=455:borderw=3:bordercolor=black:"
        "shadowcolor=black@0.8:shadowx=3:shadowy=3"
    )

    run_command([
        "ffmpeg", "-y",
        "-i", str(temporary_frame),
        "-vf", draw_options,
        "-frames:v", "1",
        "-q:v", "2",
        str(THUMBNAIL_FILE)
    ])

    if not THUMBNAIL_FILE.exists() or THUMBNAIL_FILE.stat().st_size < 10000:
        raise RuntimeError("Thumbnail creation failed.")

    temporary_frame.unlink(missing_ok=True)
    print("Cinematic thumbnail created successfully.")
    print("Thumbnail:", THUMBNAIL_FILE)
    print("Headline:", headline)


# ============================================================
# MAIN
# ============================================================

def main():
    print("\n======================================")
    print("MYSTERY UNLOCKED VIDEO GENERATION")
    print("======================================")

    data = load_script()
    duration = get_audio_duration()

    scenes = get_scenes(data)
    words, recognized_text = transcribe_with_word_timestamps()
    aligned_scenes = align_scenes_to_audio(scenes, words, duration)

    downloaded = download_scene_clips(
        aligned_scenes,
        data.get("category", "")
    )
    normalized = normalize_scenes(downloaded)
    silent_video = concatenate_scenes(normalized)

    create_subtitles_from_words(words, duration)
    create_video(silent_video, duration)
    create_thumbnail(data["title"], silent_video)

    print("\n======================================")
    print("VIDEO GENERATION COMPLETED")
    print("======================================")
    print("Video:", VIDEO_FILE)
    print("Thumbnail:", THUMBNAIL_FILE)
    print("Subtitles:", SUBTITLE_FILE)


if __name__ == "__main__":
    main()
