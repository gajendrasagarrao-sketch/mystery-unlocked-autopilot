
import os
import json
import base64
import time
from datetime import date
from pathlib import Path

from google import genai


# ============================================================
# CONFIGURATION
# ============================================================

API_KEY = os.environ.get("GEMINI_API_KEY")
LANGUAGE = os.environ.get("VIDEO_LANGUAGE", "English").strip().lower()

if not API_KEY:
    raise RuntimeError("GEMINI_API_KEY is missing")

if LANGUAGE not in ("english", "hindi"):
    raise RuntimeError("VIDEO_LANGUAGE must be English or Hindi")

client = genai.Client(
    api_key=API_KEY,
    http_options={
        "api_version": "v1beta",
        "timeout": 300000
    }
)

OUTPUT = Path("output")
OUTPUT.mkdir(exist_ok=True)

SCRIPT_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite"
]

TTS_MODEL = "gemini-3.8-flash-tts"

CATEGORIES = [
    "Mysteries and unexplained events",
    "Science and amazing facts",
    "Fiction and fantasy stories",
    "Horror stories",
    "Children's bedtime and moral stories",
    "Devotional and Indian mythology stories"
]

TODAY_CATEGORY = CATEGORIES[
    date.today().toordinal() % len(CATEGORIES)
]


def log(message):
    print(message, flush=True)


# ============================================================
# WORD COUNT
# ============================================================

def get_word_limits():
    if LANGUAGE == "hindi":
        return 1400, 1700, 1550

    return 1500, 1900, 1700


def count_words(text):
    return len(text.split())


# ============================================================
# LANGUAGE INSTRUCTIONS
# ============================================================

def get_language_instruction():

    if LANGUAGE == "hindi":
        return """
Write the entire narration in natural, fluent Hindi
using Devanagari script.

Use simple, expressive Indian Hindi suitable for listening.

Keep the title and description in Hindi.

Do not use English words merely to increase word count.
Use English only for unavoidable proper nouns or technical terms.
"""

    return """
Write the entire narration in clear, natural English.

Keep the title and description in English.
"""


# ============================================================
# GEMINI JSON REQUEST
# ============================================================

def request_json(model, prompt):

    response_text = ""

    log(f"Sending request to Gemini: {model}")

    for chunk in client.models.generate_content_stream(
        model=model,
        contents=prompt,
        config={
            "response_mime_type": "application/json"
        }
    ):
        if chunk.text:
            response_text += chunk.text

    if not response_text.strip():
        raise RuntimeError("Gemini returned an empty response")

    response_text = response_text.strip()

    if response_text.startswith("```"):
        response_text = response_text.replace(
            "```json", "", 1
        )

        if response_text.startswith("```"):
            response_text = response_text[3:]

        if response_text.endswith("```"):
            response_text = response_text[:-3]

        response_text = response_text.strip()

    try:
        return json.loads(response_text)

    except json.JSONDecodeError as error:
        raise ValueError(
            f"Gemini returned invalid JSON: {error}"
        )


# ============================================================
# SCRIPT VALIDATION
# ============================================================

def validate_script(data):

    if not isinstance(data, dict):
        raise ValueError("Gemini response must be a JSON object")

    required = [
        "title",
        "description",
        "tags",
        "narration",
        "category",
        "made_for_kids"
    ]

    for field in required:
        if field not in data:
            raise ValueError(f"Missing field: {field}")

    for field in ("title", "description", "narration"):
        if not isinstance(data[field], str):
            raise ValueError(f"{field} must be text")

        if not data[field].strip():
            raise ValueError(f"{field} is empty")

    if not isinstance(data["tags"], list):
        raise ValueError("Tags must be a JSON array")

    if not all(isinstance(tag, str) for tag in data["tags"]):
        raise ValueError("Every tag must be text")

    if not isinstance(data["made_for_kids"], bool):
        raise ValueError("made_for_kids must be true or false")

    return data


# ============================================================
# SCRIPT LENGTH CORRECTION
# ============================================================

def correct_script_length(
    model,
    data,
    minimum_words,
    maximum_words,
    target_words
):

    narration = data["narration"]
    current_words = count_words(narration)

    if minimum_words <= current_words <= maximum_words:
        log(f"Script length accepted: {current_words} words")
        return data

    log(f"Script has {current_words} words. Correcting length...")

    if current_words < minimum_words:
        direction = f"""
The narration is too short.

Expand it naturally to approximately {target_words} words.

Add meaningful explanations, examples, context,
story developments and engaging details.

Do not repeat existing paragraphs.
Do not add meaningless filler.
"""
    else:
        direction = f"""
The narration is too long.

Reduce it naturally to approximately {target_words} words.

Remove repetition and unnecessary explanations.

Preserve important facts, emotional moments,
story developments and the conclusion.
"""

    prompt = f"""
You are an expert YouTube storyteller and documentary writer
for Mystery Unlocked.

LANGUAGE:
{get_language_instruction()}

REQUIRED LENGTH:
Between {minimum_words} and {maximum_words} words.

TARGET:
Approximately {target_words} words.

INSTRUCTIONS:

{direction}

1. Rewrite the complete narration.
2. Preserve the original topic and opening hook.
3. Maintain suspense and viewer engagement.
4. Keep the language natural when spoken aloud.
5. Avoid repetition and meaningless filler.
6. Do not introduce unsupported facts.
7. Distinguish facts from speculation.
8. Finish the story or documentary properly.

EXISTING NARRATION:

{narration}

Return valid JSON with exactly these fields:

title,
description,
tags,
narration,
category,
made_for_kids

Keep the existing title, description, tags, category
and made_for_kids values unchanged.

The corrected narration MUST contain between
{minimum_words} and {maximum_words} words.

Do not include Markdown fences or explanations.
"""

    try:
        corrected = request_json(model, prompt)
        validate_script(corrected)

        corrected_words = count_words(corrected["narration"])

        log(f"Corrected narration: {corrected_words} words")

        if minimum_words <= corrected_words <= maximum_words:
            log("Corrected script accepted.")
            return corrected

        raise ValueError(
            f"Corrected script has {corrected_words} words. "
            "It is still outside the required range."
        )

    except Exception as error:
        raise RuntimeError(
            f"Script length correction failed: {error}"
        )


# ============================================================
# GENERATE VISUAL SCENE PLAN
# ============================================================

def generate_scene_plan(model, narration):

    log("Generating visual scene plan...")

    prompt = f"""
You are an expert cinematic video director
for the YouTube channel Mystery Unlocked.

Read the narration and create a chronological visual plan.

NARRATION LANGUAGE:
{LANGUAGE}

REQUIREMENTS:

1. Create exactly 12 scenes.
2. Cover the complete narration from beginning to end.
3. Keep scenes in chronological order.
4. Each scene must represent a meaningful section.
5. Do not invent events.
6. Avoid repeating visual ideas.
7. Choose interesting, realistic cinematic footage.
8. Visual prompts MUST be written in English.
9. Each visual_prompt should contain 4 to 12 words.
10. Prefer specific subjects, locations, objects and actions.
11. Do not include text, logos or watermarks.
12. For mythology, use respectful imagery.
13. For children's stories, use gentle and safe imagery.
14. For horror, use atmospheric suspense rather than gore.

Each scene must contain:

- narration_excerpt: A short exact excerpt from the narration.
- visual_prompt: An English Pixabay-friendly visual search description.

Return valid JSON in exactly this format:

{{
  "scenes": [
    {{
      "narration_excerpt": "Short excerpt from narration",
      "visual_prompt": "Specific cinematic visual keywords"
    }}
  ]
}}

Do not return explanations or Markdown fences.

COMPLETE NARRATION:

{narration}
"""

    result = request_json(model, prompt)

    if not isinstance(result, dict):
        raise ValueError("Scene response must be a JSON object")

    scenes = result.get("scenes")

    if not isinstance(scenes, list):
        raise ValueError("Scene plan is missing its scenes array")

    if not 12 <= len(scenes) <= 18:
        raise ValueError(
            f"Expected 12-18 scenes, received {len(scenes)}"
        )

    for index, scene in enumerate(scenes):

        if not isinstance(scene, dict):
            raise ValueError(f"Scene {index + 1} must be an object")

        excerpt = scene.get("narration_excerpt")
        visual = scene.get("visual_prompt")

        if not isinstance(excerpt, str) or not excerpt.strip():
            raise ValueError(
                f"Scene {index + 1} has no narration excerpt"
            )

        if not isinstance(visual, str) or not visual.strip():
            raise ValueError(
                f"Scene {index + 1} has no visual prompt"
            )

        scene["narration_excerpt"] = excerpt.strip()
        scene["visual_prompt"] = visual.strip()

    log(f"Visual scene plan created: {len(scenes)} scenes.")

    return scenes


# ============================================================
# SAVE SCRIPT
# ============================================================

def save_script(data):

    data["language"] = LANGUAGE
    data["category"] = TODAY_CATEGORY

    data["made_for_kids"] = (
        TODAY_CATEGORY == "Children's bedtime and moral stories"
    )

    script_path = OUTPUT / "script.json"
    temporary_path = OUTPUT / "script.tmp"

    with open(temporary_path, "w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            indent=2,
            ensure_ascii=False
        )

    temporary_path.replace(script_path)

    log("Script and visual scene plan saved successfully.")


# ============================================================
# CREATE SCRIPT PROMPT
# ============================================================

def create_script_prompt():

    minimum_words, maximum_words, target_words = get_word_limits()

    return f"""
You are the lead storyteller and documentary writer
for the YouTube channel Mystery Unlocked.

Create an engaging, original long-form YouTube narration.

VIDEO CATEGORY:

{TODAY_CATEGORY}

Choose a fresh, interesting and compelling topic
within this category.

LANGUAGE:

{get_language_instruction()}

STRICT WORD COUNT:

The narration MUST contain between
{minimum_words} and {maximum_words} words.

Aim for approximately {target_words} words.

Do not produce a short summary.
Complete the entire story or documentary.

VIDEO DURATION:

Target approximately 10 to 15 minutes
of spoken narration.

OPENING HOOK:

The first 20 to 30 seconds must capture attention.

Start with an intriguing mystery, unexpected event,
powerful question, dramatic moment or surprising discovery.

Do not begin with greetings.
Do not begin with a long introduction.
Do not introduce the channel at the beginning.

STORYTELLING:

1. Build a strong beginning, middle and ending.
2. Introduce the subject naturally.
3. Develop the story with meaningful details.
4. Keep viewers curious.
5. Use suspense and emotional moments where appropriate.
6. Include meaningful developments throughout.
7. Use natural transitions.
8. Include a memorable climax or discovery.
9. Finish with a satisfying conclusion.
10. Avoid repetition and unnecessary filler.
11. Make the narration engaging without visuals.
12. Use paragraphs suitable for voice narration.

CATEGORY RULES:

MYSTERIES:
Distinguish established facts from theories and speculation.

SCIENCE:
Use scientifically responsible explanations.
Do not invent discoveries.

FICTION AND FANTASY:
Create original characters and events.
Make the fictional nature clear in the description.

HORROR:
Build suspense without excessive graphic violence.

CHILDREN'S STORIES:
Use gentle, safe, age-appropriate language.
Include an entertaining plot and meaningful moral.

DEVOTIONAL AND INDIAN MYTHOLOGY:
Respect religious traditions.
Do not invent religious quotations.
Distinguish traditional beliefs from historical evidence.

RETENTION:

Create natural curiosity throughout the video.
Use occasional intriguing questions and developments.
Do not reveal every mystery too early.

QUALITY:

Write naturally for spoken narration.
Avoid robotic language.
Avoid unnecessary headings.
Make every section valuable.

ENDING:

Give viewers a satisfying conclusion
and one memorable final thought.

Return valid JSON with exactly these fields:

title,
description,
tags,
narration,
category,
made_for_kids

Set made_for_kids to true only for
Children's bedtime and moral stories.

Set tags as a JSON array of strings.

Do not include Markdown fences.
Do not add explanations outside the JSON.
"""


# ============================================================
# SCRIPT GENERATION
# ============================================================

def generate_script():

    log("")
    log("====================================")
    log("MYSTERY UNLOCKED SCRIPT GENERATION")
    log("====================================")

    log(f"Language: {LANGUAGE}")
    log(f"Category: {TODAY_CATEGORY}")

    minimum_words, maximum_words, target_words = get_word_limits()

    prompt = create_script_prompt()

    last_error = None

    for model in SCRIPT_MODELS:

        log("")
        log(f"Trying Gemini model: {model}")

        # Maximum two attempts per model.
        for attempt in range(2):

            try:
                log(f"Generation attempt {attempt + 1} of 2")

                data = request_json(model, prompt)
                validate_script(data)

                initial_words = count_words(data["narration"])

                log(f"Initial narration: {initial_words} words")

                data = correct_script_length(
                    model,
                    data,
                    minimum_words,
                    maximum_words,
                    target_words
                )

                final_words = count_words(data["narration"])

                if not minimum_words <= final_words <= maximum_words:
                    raise ValueError(
                        f"Final narration has {final_words} words."
                    )

                log("Narration length verified.")

                data["scenes"] = generate_scene_plan(
                    model,
                    data["narration"]
                )

                save_script(data)

                log(f"Script generated successfully using {model}.")
                log(f"Final narration: {final_words} words.")
                log(f"Visual scenes: {len(data['scenes'])}")

                return data

            except Exception as error:

                last_error = error

                log(
                    f"Attempt {attempt + 1} failed: {error}"
                )

                if attempt == 0:
                    log("Waiting 15 seconds before retry...")
                    time.sleep(15)

        log(f"{model} could not complete the request.")

    raise RuntimeError(
        f"All configured Gemini models failed. Last error: {last_error}"
    )


# ============================================================
# VOICE GENERATION
# ============================================================

def generate_voice(narration):

    log("")
    log("====================================")
    log("GENERATING DOCUMENTARY NARRATION")
    log("====================================")

    log(f"Language: {LANGUAGE}")
    log(f"Word count: {count_words(narration)}")

    interaction = client.interactions.create(
        model=TTS_MODEL,
        input=[{
            "type": "user_input",
            "content": [{
                "type": "text",
                "text": narration,
                "annotations": [{
                    "type": "speech_metadata",
                    "style": (
                        "Deep, calm, engaging male documentary narration "
                        "with expressive storytelling and natural pacing"
                    )
                }]
            }]
        }],
        response_format={"type": "audio"},
        generation_config={
            "speech_config": [
                {"voice": "Charon"}
            ]
        }
    )

    audio = interaction.output_audio

    if not audio or not audio.data:
        raise RuntimeError("Gemini returned no narration audio")

    audio_path = OUTPUT / "narration.wav"

    with open(audio_path, "wb") as file:
        file.write(base64.b64decode(audio.data))

    log("Narration audio saved successfully.")
    log(f"Audio file: {audio_path}")


# ============================================================
# MAIN
# ============================================================

def main():

    start_time = time.time()

    log("")
    log("====================================")
    log("MYSTERY UNLOCKED AUTOMATION STARTED")
    log("====================================")

    log(f"Date: {date.today()}")
    log(f"Language: {LANGUAGE}")

    data = generate_script()

    log("Script generation completed.")
    log("Starting narration generation...")

    generate_voice(data["narration"])

    elapsed = round(time.time() - start_time, 2)

    log("")
    log("====================================")
    log("CONTENT GENERATION COMPLETED")
    log("====================================")

    log(f"Total generation time: {elapsed} seconds")
    log("Script: output/script.json")
    log("Narration: output/narration.wav")


if __name__ == "__main__":
    main()
