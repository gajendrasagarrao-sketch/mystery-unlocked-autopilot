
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

TEXT_MODEL = os.environ.get(
    "GEMINI_TEXT_MODEL",
    "gemini-3.5-flash-lite"
)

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
    log(f"Using Gemini model: {TEXT_MODEL}")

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

        # Prefer ending a scene at a sentence boundary.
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

IMPORTANT REQUIREMENTS:

1. Return exactly 18 visual descriptions.
2. Keep the original scene order.
3. Do not rewrite, shorten, or change any narration excerpt.
4. Do not create new narration excerpts.
5. Each visual_prompt must match its corresponding excerpt.
6. Describe specific historical locations, people,
   architecture, objects, maps, and evidence when relevant.
7. Avoid unrelated generic landscapes or random visuals.
8. Use realistic documentary-style cinematic imagery.
9. Each visual_prompt should be detailed and useful
   for finding relevant stock footage.

Return ONLY valid JSON in this format:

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

    language_code = language_codes.get(
        LANGUAGE.lower(), "en"
    )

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
