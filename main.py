
import os
import re
import json
import time
import random
import hashlib
from pathlib import Path
from difflib import SequenceMatcher

import subprocess
from google import genai
from gtts import gTTS


# ============================================================
# CONFIGURATION
# ============================================================

OUTPUT = Path("output")
TEMP = OUTPUT / "tts_temp"
HISTORY_FILE = Path("data/topic_history.json")

LANGUAGE = os.environ.get("VIDEO_LANGUAGE", "English").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

TEXT_MODEL = os.environ.get(
    "GEMINI_TEXT_MODEL",
    "gemini-3.5-flash-lite"
)

FALLBACK_MODEL = os.environ.get(
    "GEMINI_FALLBACK_MODEL",
    "gemini-3.5-flash"
)

MAX_RETRIES = 5
MAX_TOPIC_ATTEMPTS = 5

# Known previous documentary: do not generate it again.
KNOWN_PREVIOUS_TOPICS = [
    "The Vanishing Colony of Roanoke: America's First Ghost Story"
]

if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY is missing from GitHub Secrets.")

OUTPUT.mkdir(parents=True, exist_ok=True)
TEMP.mkdir(parents=True, exist_ok=True)

client = genai.Client(api_key=GEMINI_API_KEY)


# ============================================================
# HELPERS
# ============================================================

def log(message):
    print(f"[MYSTERY UNLOCKED] {message}", flush=True)


def clean_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def is_temporary_error(error):

    code = (
        getattr(error, "code", None)
        or getattr(error, "status_code", None)
    )

    try:
        code = int(code)
    except (TypeError, ValueError):
        code = None

    message = str(error).lower()

    temporary_codes = (408, 429, 500, 502, 503, 504)

    if code in temporary_codes:
        return True

    temporary_messages = (
        "503", "429", "500", "502", "504",
        "unavailable", "high demand",
        "resource exhausted", "rate limit",
        "temporarily unavailable",
        "internal server error",
        "deadline exceeded", "timed out", "timeout"
    )

    return any(term in message for term in temporary_messages)


def generate_with_retries(prompt, model_name):

    for attempt in range(1, MAX_RETRIES + 1):

        try:
            log(
                f"Gemini request using {model_name} "
                f"(attempt {attempt}/{MAX_RETRIES})"
            )

            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config={
                    "response_mime_type": "application/json"
                }
            )

            if not response.text:
                raise RuntimeError("Gemini returned an empty response.")

            return response.text

        except Exception as error:

            if not is_temporary_error(error):
                raise

            if attempt == MAX_RETRIES:
                log(f"{model_name} failed after {MAX_RETRIES} attempts.")
                raise

            delay = min(15 * (2 ** (attempt - 1)), 120)
            delay += random.randint(1, 10)

            log(f"Temporary Gemini error: {error}. Retrying in {delay}s.")
            time.sleep(delay)

    raise RuntimeError("Gemini retry attempts exhausted.")


def generate_json(prompt):

    models = [TEXT_MODEL]

    if FALLBACK_MODEL and FALLBACK_MODEL != TEXT_MODEL:
        models.append(FALLBACK_MODEL)

    last_error = None

    for model_name in models:

        try:
            raw_text = generate_with_retries(prompt, model_name)
            data = clean_json(raw_text)

            if not isinstance(data, dict):
                raise RuntimeError("Gemini response is not a JSON object.")

            log(f"Successfully generated JSON using {model_name}.")
            return data

        except Exception as error:

            last_error = error

            if not is_temporary_error(error):
                raise

            log(f"Model {model_name} unavailable. Trying fallback.")

    raise RuntimeError(f"All Gemini models failed. Last error: {last_error}")


# ============================================================
# LOAD PREVIOUSLY PUBLISHED TOPICS
# ============================================================

def load_topic_history():

    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)

    history = []

    if HISTORY_FILE.exists():

        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as file:
                history = json.load(file)

            if not isinstance(history, list):
                raise RuntimeError("Topic history must be a JSON list.")

        except Exception as error:
            raise RuntimeError(
                f"Could not safely read topic history: {error}"
            )

    known_titles = {
        item.get("title", "").strip()
        for item in history
        if isinstance(item, dict)
    }

    for title in KNOWN_PREVIOUS_TOPICS:

        if title not in known_titles:
            history.append({
                "title": title,
                "category": "Historical Mystery",
                "legacy_record": True
            })

    log(f"Loaded {len(history)} previous topic records.")

    for item in history:
        if isinstance(item, dict) and item.get("title"):
            log(f"Previously covered: {item['title']}")

    return history


# ============================================================
# DUPLICATE DETECTION
# ============================================================

def normalize_title(title):

    title = title.lower()
    title = re.sub(r"[^a-z0-9\s]", " ", title)

    ignored = {
        "the", "a", "an", "of", "and", "in", "on",
        "to", "for", "story", "mystery", "history",
        "documentary", "untold", "secret"
    }

    return {
        word for word in title.split()
        if word not in ignored and len(word) > 2
    }


def has_similar_title(title, history):

    new_words = normalize_title(title)

    if not new_words:
        return False

    for item in history:

        old_title = str(item.get("title", "")).strip()

        if not old_title:
            continue

        if title.casefold() == old_title.casefold():
            log(f"Exact duplicate title detected: {old_title}")
            return True

        old_words = normalize_title(old_title)

        if not old_words:
            continue

        overlap = len(new_words & old_words) / max(
            1, len(new_words | old_words)
        )

        sequence_score = SequenceMatcher(
            None,
            title.lower(),
            old_title.lower()
        ).ratio()

        if overlap >= 0.65 or sequence_score >= 0.82:
            log(f"Very similar title detected: {old_title}")
            return True

    return False


def has_duplicate_narration(narration, history):

    new_hash = hashlib.sha256(
        narration.lower().encode("utf-8")
    ).hexdigest()

    for item in history:

        old_hash = item.get("narration_sha256")

        if old_hash and old_hash == new_hash:
            log("Exact duplicate narration detected.")
            return True

        old_narration = item.get("narration", "")

        if old_narration:

            old_normalized = re.sub(
                r"\s+", " ", old_narration.lower()
            ).strip()

            new_normalized = re.sub(
                r"\s+", " ", narration.lower()
            ).strip()

            if old_normalized == new_normalized:
                log("Repeated narration detected.")
                return True

    return False


def check_semantic_duplicate(title, category, narration, history):

    previous_titles = [
        item.get("title", "")
        for item in history
        if isinstance(item, dict) and item.get("title")
    ]

    if not previous_titles:
        return False

    prompt = f"""
You are the originality checker for a documentary YouTube channel.

Determine whether the NEW documentary covers the SAME CENTRAL
historical event, person, location, discovery, or mystery as any
PREVIOUSLY PUBLISHED documentary.

A different title or different wording does NOT make a repeated
subject original.

A broad category being the same is NOT enough to call it a duplicate.
For example, two different ancient civilizations are different topics.

PREVIOUSLY PUBLISHED DOCUMENTARY TITLES:
{json.dumps(previous_titles, ensure_ascii=False, indent=2)}

NEW DOCUMENTARY:
Title: {title}
Category: {category}

Opening and subject summary:
{narration[:1800]}

Return ONLY this JSON:
{{
  "duplicate": true,
  "reason": "Short explanation"
}}

Set duplicate to true if the central subject is substantially the same
as an earlier documentary. Otherwise set it to false.
"""

    result = generate_json(prompt)

    duplicate = result.get("duplicate", False)

    if not isinstance(duplicate, bool):
        raise RuntimeError("Duplicate checker returned an invalid result.")

    if duplicate:
        log(
            "Semantic duplicate rejected: "
            + str(result.get("reason", "Previously covered subject."))
        )
        return True

    return False


# ============================================================
# GENERATE ORIGINAL DOCUMENTARY
# ============================================================

def generate_documentary():

    log("Generating a new original documentary...")
    log(f"Primary Gemini model: {TEXT_MODEL}")
    log(f"Fallback Gemini model: {FALLBACK_MODEL}")

    history = load_topic_history()

    previous_titles = [
        item.get("title", "")
        for item in history
        if isinstance(item, dict) and item.get("title")
    ]

    for attempt in range(1, MAX_TOPIC_ATTEMPTS + 1):

        log(
            f"Original topic generation "
            f"(attempt {attempt}/{MAX_TOPIC_ATTEMPTS})"
        )

        prompt = f"""
You are an expert documentary writer for Mystery Unlocked.

Create ONE completely original documentary about a real
historical mystery, unexplained event, lost civilization,
ancient discovery, or historical investigation.

LANGUAGE: {LANGUAGE}

IMPORTANT: THIS MUST BE A NEW SUBJECT.

DO NOT cover any of these previously published subjects:
{json.dumps(previous_titles, ensure_ascii=False, indent=2)}

Do not merely rename an old subject.
Do not retell the same event from another perspective.
Choose a genuinely different central historical event,
person, location, discovery, or mystery.

Choose a specific, interesting subject rather than a broad topic.

REQUIREMENTS:

1. Write an original narration of 850 to 1100 words.
2. Start with a powerful curiosity-driven opening.
3. Tell the story chronologically.
4. Include historical context and evidence.
5. Clearly distinguish established facts from theories.
6. Maintain suspense without inventing facts.
7. End with a memorable conclusion.
8. Do not include scene directions or camera instructions.
9. Do not include headings inside the narration.
10. Do not repeat a previously published documentary subject.

Return ONLY valid JSON:

{{
  "title": "Documentary title",
  "category": "History",
  "narration": "Complete documentary narration"
}}
"""

        data = generate_json(prompt)

        title = str(data.get("title", "")).strip()
        narration = str(data.get("narration", "")).strip()
        category = str(data.get("category", "History")).strip()

        if not title or len(narration.split()) < 750:
            log("Generated script was incomplete. Trying another topic.")
            continue

        if len(narration.split()) > 1200:
            log("Generated script was too long. Trying another topic.")
            continue

        log(f"Candidate documentary: {title}")

        if has_similar_title(title, history):
            log("Rejected duplicate title. Generating another topic.")
            continue

        if has_duplicate_narration(narration, history):
            log("Rejected repeated narration. Generating another topic.")
            continue

        if check_semantic_duplicate(
            title, category, narration, history
        ):
            log("Rejected repeated subject. Generating another topic.")
            continue

        log(f"APPROVED NEW DOCUMENTARY: {title}")
        log(f"Word count: {len(narration.split())}")

        return title, category, narration

    raise RuntimeError(
        "Could not generate a sufficiently different documentary "
        f"after {MAX_TOPIC_ATTEMPTS} attempts. Upload stopped."
    )


# ============================================================
# DIVIDE ORIGINAL NARRATION INTO EXACTLY 18 EXCERPTS
# ============================================================

def split_narration_into_scenes(narration):

    words = list(re.finditer(r"\S+", narration))

    if len(words) < 18:
        raise RuntimeError("Narration is too short for 18 scenes.")

    total_words = len(words)
    boundaries = [0]

    for scene_index in range(1, 18):

        target = round(total_words * scene_index / 18)

        minimum = boundaries[-1] + 1
        maximum = total_words - (18 - scene_index)

        target = max(minimum, min(target, maximum))

        candidates = []

        search_start = max(minimum, target - 12)
        search_end = min(maximum, target + 12)

        for position in range(search_start, search_end + 1):

            token = words[position - 1].group()

            if re.search(r'[.!?]["\')\]]*$', token):
                candidates.append(position)

        if candidates:
            boundary = min(
                candidates,
                key=lambda value: abs(value - target)
            )
        else:
            boundary = target

        boundary = max(minimum, min(boundary, maximum))
        boundaries.append(boundary)

    boundaries.append(total_words)

    scenes = []

    for index in range(18):

        start_word = boundaries[index]
        end_word = boundaries[index + 1]

        start_position = words[start_word].start()
        end_position = words[end_word - 1].end()

        excerpt = narration[start_position:end_position].strip()

        if not excerpt:
            raise RuntimeError(
                f"Could not create narration excerpt for scene {index + 1}."
            )

        scenes.append(excerpt)

    log("Created 18 exact excerpts directly from the narration.")

    return scenes


# ============================================================
# GENERATE EXACTLY 18 CHRONOLOGICAL VISUAL SCENES
# ============================================================

def generate_scene_plan(model, narration):

    log("Dividing narration into 18 exact scenes...")

    excerpts = split_narration_into_scenes(narration)

    numbered_excerpts = []

    for index, excerpt in enumerate(excerpts):

        numbered_excerpts.append({
            "scene_number": index + 1,
            "narration_excerpt": excerpt
        })

    prompt = f"""
You are a professional documentary film director
and visual storyteller for Mystery Unlocked.

Create one cinematic visual description for each of
the 18 supplied narration excerpts.

LANGUAGE:
{LANGUAGE}

REQUIREMENTS:

1. Return exactly 18 visual descriptions.
2. Keep the original scene order.
3. Do not rewrite or change any narration excerpt.
4. Each visual_prompt must match its corresponding excerpt.
5. Describe specific historical locations, people,
   architecture, objects, maps, and evidence when relevant.
6. Avoid unrelated generic landscapes or random visuals.
7. Use realistic documentary-style cinematic imagery.
8. Each visual_prompt should be detailed and useful
   for finding relevant stock footage.

Return ONLY valid JSON:

{{
  "scenes": [
    {{
      "scene_number": 1,
      "visual_prompt": "Detailed cinematic visual description"
    }}
  ]
}}

THE 18 ORIGINAL NARRATION EXCERPTS:

{json.dumps(numbered_excerpts, ensure_ascii=False, indent=2)}
"""

    data = generate_json(prompt)

    visual_scenes = data.get("scenes", [])

    if not isinstance(visual_scenes, list):
        raise RuntimeError("Gemini did not return a valid scenes list.")

    if len(visual_scenes) != 18:
        raise RuntimeError(
            f"Expected 18 visual descriptions, received {len(visual_scenes)}."
        )

    final_scenes = []

    for index in range(18):

        visual = str(
            visual_scenes[index].get("visual_prompt", "")
        ).strip()

        if not visual:
            raise RuntimeError(
                f"Scene {index + 1} has an empty visual description."
            )

        final_scenes.append({
            "scene_number": index + 1,
            "narration_excerpt": excerpts[index],
            "visual_prompt": visual
        })

    log("Exactly 18 chronological cinematic scenes generated.")

    return final_scenes


# ============================================================
# GENERATE NARRATION AUDIO
# ============================================================

def generate_narration_audio(narration):

    log("Generating narration audio...")

    language_codes = {
        "english": "en",
        "hindi": "hi",
        "spanish": "es",
        "french": "fr",
        "german": "de",
        "portuguese": "pt",
        "italian": "it"
    }

    language_code = language_codes.get(LANGUAGE.lower(), "en")

    sentences = re.split(r"(?<=[.!?])\s+", narration)

    chunks = []
    current = ""

    for sentence in sentences:

        if not sentence.strip():
            continue

        if len(current) + len(sentence) > 3000 and current:
            chunks.append(current.strip())
            current = sentence
        else:
            current += " " + sentence

    if current.strip():
        chunks.append(current.strip())

    if not chunks:
        raise RuntimeError("No narration text available for audio.")

    audio_files = []

    for index, chunk in enumerate(chunks):

        log(f"Generating audio part {index + 1}/{len(chunks)}...")

        mp3_path = TEMP / f"part_{index:03d}.mp3"

        speech = gTTS(
            text=chunk,
            lang=language_code,
            slow=False
        )

        speech.save(str(mp3_path))
        audio_files.append(mp3_path)

    concat_file = TEMP / "audio_list.txt"

    with open(concat_file, "w", encoding="utf-8") as file:

        for audio_file in audio_files:
            file.write(f"file '{audio_file.resolve()}'\n")

    output_wav = OUTPUT / "narration.wav"
    joined_mp3 = TEMP / "joined.mp3"

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_file),
            "-c", "copy",
            str(joined_mp3)
        ],
        check=True
    )

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i", str(joined_mp3),
            "-ar", "24000",
            "-ac", "1",
            "-c:a", "pcm_s16le",
            str(output_wav)
        ],
        check=True
    )

    if not output_wav.exists() or output_wav.stat().st_size == 0:
        raise RuntimeError("Narration WAV was not created.")

    log("Narration audio successfully created.")

    return output_wav


# ============================================================
# MAIN PROGRAM
# ============================================================

def main():

    log("Starting Mystery Unlocked video generation...")
    log("Duplicate-topic protection is enabled.")

    title, category, narration = generate_documentary()

    scenes = generate_scene_plan(
        client,
        narration
    )

    script_data = {
        "title": title,
        "category": category,
        "narration": narration,
        "scenes": scenes
    }

    script_path = OUTPUT / "script.json"

    with open(script_path, "w", encoding="utf-8") as file:

        json.dump(
            script_data,
            file,
            ensure_ascii=False,
            indent=2
        )

    log("output/script.json saved.")

    generate_narration_audio(narration)

    log("----------------------------------------")
    log("SCRIPT GENERATION COMPLETED")
    log("New topic approved.")
    log("18 scenes created.")
    log("Narration audio created.")
    log("output/script.json ready.")
    log("output/narration.wav ready.")
    log("----------------------------------------")


if __name__ == "__main__":
    main()
