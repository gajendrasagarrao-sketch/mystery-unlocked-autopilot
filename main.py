
import os
import re
import json
import subprocess
from pathlib import Path

from google import genai
from gtts import gTTS


# ============================================================
# CONFIGURATION
# ============================================================

OUTPUT = Path("output")
TEMP = OUTPUT / "tts_temp"

LANGUAGE = os.environ.get("VIDEO_LANGUAGE", "English").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

TEXT_MODEL = os.environ.get("GEMINI_TEXT_MODEL", "gemini-3.8-flash")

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


def normalize(text):
    return re.sub(r"\s+", " ", text).strip().lower()


def generate_json(prompt):
    response = client.models.generate_content(
        model=TEXT_MODEL,
        contents=prompt,
        config={
            "response_mime_type": "application/json"
        }
    )

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    return clean_json(response.text)


# ============================================================
# GENERATE DOCUMENTARY SCRIPT
# ============================================================

def generate_documentary():

    log("Generating documentary narration...")

    prompt = f"""
You are an expert documentary writer for a YouTube channel
called Mystery Unlocked.

Create one highly engaging documentary about a real
historical mystery, unexplained event, lost civilization,
ancient discovery, or historical investigation.

LANGUAGE: {LANGUAGE}

REQUIREMENTS:

1. Write an original documentary narration of 850 to
   1100 words.
2. The narration must be suitable for a 6 to 8 minute video.
3. Start with a powerful curiosity-driven opening.
4. Tell the story chronologically.
5. Include interesting historical context and evidence.
6. Clearly distinguish established facts from theories.
7. Maintain suspense without inventing facts.
8. End with a memorable conclusion.
9. Do not include scene directions or camera instructions
   in the narration.
10. Do not include headings inside the narration.

Return ONLY valid JSON in this format:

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
        raise RuntimeError(
            "The generated narration is too short or incomplete."
        )

    log(f"Documentary created: {title}")
    log(f"Word count: {len(narration.split())}")

    return title, category, narration


# ============================================================
# GENERATE EXACTLY 18 CHRONOLOGICAL SCENES
# ============================================================

def generate_scene_plan(model, narration):

    log("Generating improved cinematic visual scene plan...")

    prompt = f"""
You are a professional documentary film director
and visual storyteller for Mystery Unlocked.

Your task is to divide the COMPLETE narration into
exactly 18 chronological cinematic scenes.

NARRATION LANGUAGE:
{LANGUAGE}

IMPORTANT REQUIREMENTS:

1. Create exactly 18 scenes.
2. Cover the entire narration from beginning to end.
3. Keep every scene in chronological order.
4. Every narration_excerpt must be copied EXACTLY
   from the supplied narration.
5. Each excerpt must be a continuous passage.
6. Each visual_prompt must describe a specific visual
   that matches its narration excerpt.
7. Avoid generic ocean, space, or random landscape images
   unless the narration actually discusses them.
8. Describe documentary-style realistic visuals.
9. Include historical locations, people, architecture,
   objects, maps, and evidence when relevant.
10. Each visual_prompt should be descriptive and useful
    for finding relevant stock footage.

Return ONLY valid JSON:

{{
  "scenes": [
    {{
      "scene_number": 1,
      "narration_excerpt": "Exact words copied from narration",
      "visual_prompt": "Detailed cinematic visual description"
    }}
  ]
}}

NARRATION:

{narration}
"""

    data = generate_json(prompt)
    scenes = data.get("scenes", [])

    if not isinstance(scenes, list) or len(scenes) != 18:
        raise RuntimeError(
            f"Expected exactly 18 scenes, received {len(scenes)}."
        )

    full_text = normalize(narration)
    previous_position = -1

    for index, scene in enumerate(scenes):

        excerpt = str(scene.get("narration_excerpt", "")).strip()
        visual = str(scene.get("visual_prompt", "")).strip()

        if not excerpt or not visual:
            raise RuntimeError(
                f"Scene {index + 1} is missing required information."
            )

        excerpt_normalized = normalize(excerpt)
        position = full_text.find(excerpt_normalized)

        if position < 0:
            raise RuntimeError(
                f"Scene {index + 1} excerpt does not match narration."
            )

        if position < previous_position:
            raise RuntimeError(
                "Scene excerpts are not in chronological order."
            )

        previous_position = position

        scene["scene_number"] = index + 1
        scene["narration_excerpt"] = excerpt
        scene["visual_prompt"] = visual

    log("Exactly 18 chronological scenes generated.")

    return scenes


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

    language_code = language_codes.get(
        LANGUAGE.lower(), "en"
    )

    # Split narration into manageable chunks.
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

    # Generate each audio chunk.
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

    # Create FFmpeg concat list.
    concat_file = TEMP / "audio_list.txt"

    with open(concat_file, "w", encoding="utf-8") as file:
        for audio_file in audio_files:
            file.write(f"file '{audio_file.resolve()}'\n")

    # Join MP3 parts and convert to WAV.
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
    log("18 scenes created.")
    log("Narration audio created.")
    log("output/script.json ready.")
    log("output/narration.wav ready.")
    log("----------------------------------------")


if __name__ == "__main__":
    main()
