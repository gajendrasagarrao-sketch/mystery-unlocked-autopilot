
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
    http_options={"api_version": "v1beta"}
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

Do not use English words merely to increase the word count.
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

        print(
            f"Script length accepted: {current_words} words"
        )

        return data

    print(
        f"Script has {current_words} words. "
        "Requesting correction..."
    )

    if current_words < minimum_words:

        correction_direction = f"""
The narration is TOO SHORT.

Expand it naturally to approximately {target_words} words.

Add meaningful explanations, examples, story developments,
historical context where relevant, and engaging details.

Do not repeat existing paragraphs.
Do not add meaningless filler.
"""

    else:

        correction_direction = f"""
The narration is TOO LONG.

Reduce it naturally to approximately {target_words} words.

Remove repetition, unnecessary explanations and weak passages.

Preserve the important facts, emotional moments,
story developments and conclusion.
"""

    correction_prompt = f"""
You are an expert YouTube storyteller and documentary writer
for the channel Mystery Unlocked.

Your task is to improve the length of an existing narration.

LANGUAGE:
{get_language_instruction()}

CURRENT WORD COUNT:
{current_words}

REQUIRED WORD COUNT:
Between {minimum_words} and {maximum_words} words.

TARGET:
Approximately {target_words} words.

INSTRUCTIONS:

{correction_direction}

1. Rewrite the COMPLETE narration.
2. Preserve the original topic.
3. Preserve the opening hook.
4. Maintain suspense and viewer engagement.
5. Keep the language natural when spoken aloud.
6. Avoid repetition and meaningless filler.
7. Do not introduce unsupported facts.
8. Distinguish facts from beliefs and speculation.
9. Do not add headings that should not be narrated.
10. Finish the story or documentary properly.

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

    for attempt in range(2):

        try:

            print(
                f"Length correction attempt {attempt + 1} of 2 "
                f"using {model}..."
            )

            corrected = request_json(
                model,
                correction_prompt
            )

            validate_script(corrected)

            corrected_words = count_words(
                corrected["narration"]
            )

            print(
                f"Corrected narration: {corrected_words} words"
            )

            if minimum_words <= corrected_words <= maximum_words:

                print("Corrected script accepted.")

                return corrected

            print(
                "Corrected script is still outside "
                "the required word range."
            )

        except Exception as error:

            print(
                f"Correction attempt {attempt + 1} failed: {error}"
            )

        if attempt == 0:
            time.sleep(20)

    raise ValueError(
        "Gemini could not correct the narration "
        f"to {minimum_words}-{maximum_words} words."
    )


# ============================================================
# GENERATE NARRATION-MATCHED VISUAL SCENES
# ============================================================

def generate_scene_plan(model, narration):

    print("Generating narration-matched visual scene plan...")

    scene_prompt = f"""
You are an expert cinematic video director
for the YouTube channel Mystery Unlocked.

Read the complete narration below and create
a chronological visual scene plan for a long-form video.

NARRATION LANGUAGE:
{LANGUAGE}

IMPORTANT REQUIREMENTS:

1. Create between 12 and 18 scenes.
2. Cover the COMPLETE narration from beginning to end.
3. Keep the scenes in the same chronological order as the narration.
4. Each scene must represent a meaningful part of the narration.
5. Do not invent events that are not in the narration.
6. Avoid repeating the same visual idea unnecessarily.
7. Choose visually interesting, realistic and cinematic footage.
8. Visual prompts MUST be written in English,
   even when the narration is Hindi.
9. Each visual_prompt should be a concise Pixabay-friendly
   search description of approximately 4 to 12 words.
10. Prefer specific subjects, locations, objects and actions.
11. Do not include text, captions, logos or watermarks
    in the visual prompts.
12. Do not use vague prompts such as "beautiful scene"
    or "dramatic background".
13. For devotional and mythology content, use respectful imagery.
14. For children's stories, use colourful, gentle and safe imagery.
15. For horror, use atmospheric suspense rather than graphic gore.

Each scene must contain:

- narration_excerpt: A short exact excerpt from the narration
  that identifies the section represented by this scene.
- visual_prompt: A concise English visual search description
  suitable for finding relevant stock video footage.

The narration excerpts must follow the narration's order
and collectively represent its beginning, middle and ending.

Return valid JSON in exactly this format:

{{
  "scenes": [
    {{
      "narration_excerpt": "Short excerpt from the narration",
      "visual_prompt": "Specific cinematic visual search keywords"
    }}
  ]
}}

Do not return explanations or Markdown fences.

COMPLETE NARRATION:

{narration}
"""

    last_error = None

    for attempt in range(3):

        try:

            print(
                f"Scene planning attempt {attempt + 1} of 3..."
            )

            result = request_json(
                model,
                scene_prompt
            )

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
                    raise ValueError(
                        f"Scene {index + 1} must be an object"
                    )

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

            print(
                f"Visual scene plan created: {len(scenes)} scenes."
            )

            return scenes

        except Exception as error:

            last_error = error

            print(
                f"Scene planning attempt {attempt + 1} failed: {error}"
            )

            if attempt < 2:
                time.sleep(15)

    raise RuntimeError(
        f"Could not generate a valid visual scene plan: {last_error}"
    )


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

    with open(
        temporary_path,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            data,
            file,
            indent=2,
            ensure_ascii=False
        )

    temporary_path.replace(script_path)

    print("Script and visual scene plan saved successfully.")


# ============================================================
# GENERATE SCRIPT PROMPT
# ============================================================

def create_script_prompt():

    minimum_words, maximum_words, target_words = (
        get_word_limits()
    )

    prompt = f"""
You are the lead storyteller and documentary writer
for the YouTube channel Mystery Unlocked.

Create an exceptionally engaging, original
and memorable long-form YouTube narration.

VIDEO CATEGORY:

{TODAY_CATEGORY}

Choose a fresh, interesting and compelling topic
within this category.

LANGUAGE:

{get_language_instruction()}

STRICT WORD COUNT REQUIREMENT:

The narration MUST contain between
{minimum_words} and {maximum_words} words.

Aim for approximately {target_words} words.

Do not produce a short summary.
Do not stop the story prematurely.
Complete the entire story or documentary.

VIDEO DURATION:

Target approximately 10 to 15 minutes
of spoken narration.

OPENING HOOK — EXTREMELY IMPORTANT:

The first 20 to 30 seconds must immediately capture
the viewer's attention.

Start with one of these:

- An intriguing mystery.
- An unexpected event.
- A powerful question.
- A dramatic moment.
- A surprising but truthful discovery.

Do not begin with greetings.
Do not begin with a long introduction.
Do not introduce the channel at the beginning.
Do not waste the opening with unnecessary background.

Create curiosity so viewers want to continue watching.

STORYTELLING REQUIREMENTS:

1. Build a strong beginning, middle and ending.
2. Introduce the subject naturally and clearly.
3. Develop the story with meaningful details.
4. Keep viewers curious throughout the narration.
5. Use suspense, emotional moments and surprises
   wherever appropriate.
6. Include meaningful developments throughout.
7. Use natural transitions.
8. Include a memorable climax or important discovery.
9. Finish with a satisfying conclusion.
10. Avoid repetitive sentences and unnecessary filler.
11. Never stretch a story using meaningless repetition.
12. Make the narration engaging when heard without visuals.
13. Use paragraphs suitable for voice narration.

CATEGORY-SPECIFIC RULES:

MYSTERIES:
Distinguish established facts from theories and speculation.
Never present rumours as confirmed facts.

SCIENCE:
Use scientifically responsible explanations.
Do not invent experiments or discoveries.

FICTION AND FANTASY:
Create original characters, settings and events.
Make the fictional nature clear in the description.

HORROR:
Build atmosphere and suspense.
Avoid graphic violence and excessive gore.

CHILDREN'S STORIES:
Use gentle, safe, age-appropriate language.
Include an entertaining plot and meaningful moral.
Avoid frightening or unsuitable content.

DEVOTIONAL AND INDIAN MYTHOLOGY:
Be respectful of religious traditions.
Do not invent religious quotations.
Do not present uncertain traditions as established facts.
Distinguish traditional beliefs from historical evidence.

RETENTION:

Create natural curiosity throughout the video.

Use occasional intriguing questions and story developments.

Do not reveal every mystery too early.

Give viewers a reason to keep listening.

QUALITY:

Write narration that sounds natural when spoken aloud.

Avoid robotic language.

Avoid unnecessary headings inside the narration.

Use clear paragraphs.

Make every section contribute something valuable.

ENDING:

Give the viewer a satisfying conclusion.

For educational and mystery videos, leave one memorable
idea or thought.

For fictional and children's stories, provide an
emotionally satisfying ending.

FINAL WORD COUNT CHECK:

Before returning your answer, check the narration length.

If it is too short, expand it with meaningful content.

If it is too long, remove repetition.

Do not return a narration outside the required word range.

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

    return prompt


# ============================================================
# SCRIPT GENERATION WITH MODEL FALLBACK
# ============================================================

def generate_script():

    print(f"Generating {LANGUAGE} documentary...")
    print(f"Category: {TODAY_CATEGORY}")

    minimum_words, maximum_words, target_words = (
        get_word_limits()
    )

    prompt = create_script_prompt()

    for model in SCRIPT_MODELS:

        print("")
        print(f"Trying Gemini model: {model}")

        for attempt in range(5):

            try:

                print(
                    f"Generation attempt {attempt + 1} of 5..."
                )

                data = request_json(
                    model,
                    prompt
                )

                validate_script(data)

                initial_words = count_words(
                    data["narration"]
                )

                print(
                    f"Initial narration word count: {initial_words}"
                )

                data = correct_script_length(
                    model,
                    data,
                    minimum_words,
                    maximum_words,
                    target_words
                )

                final_words = count_words(
                    data["narration"]
                )

                if not minimum_words <= final_words <= maximum_words:

                    raise ValueError(
                        f"Final narration has {final_words} words. "
                        f"Required: {minimum_words}-{maximum_words}."
                    )

                # Generate visual scenes only after the narration
                # has passed the word-count validation.
                data["scenes"] = generate_scene_plan(
                    model,
                    data["narration"]
                )

                save_script(data)

                print(f"Script generated using {model}.")
                print(
                    f"Final narration length: {final_words} words."
                )
                print(
                    f"Visual scenes: {len(data['scenes'])}"
                )
                print("Script generation completed successfully.")

                return data

            except Exception as error:

                print(
                    f"Attempt {attempt + 1} using {model} failed: "
                    f"{error}"
                )

                if attempt < 4:

                    wait_time = 30 * (2 ** attempt)

                    print(
                        f"Waiting {wait_time} seconds before retry..."
                    )

                    time.sleep(wait_time)

        print(
            f"{model} failed. Trying the next configured model..."
        )

    raise RuntimeError(
        "All configured Gemini models failed. "
        "Please try again later."
    )


# ============================================================
# VOICE GENERATION
# ============================================================

def generate_voice(narration):

    print(f"Generating {LANGUAGE} narration...")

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
        raise RuntimeError("No audio was generated")

    audio_path = OUTPUT / "narration.wav"

    with open(
        audio_path,
        "wb"
    ) as file:

        file.write(
            base64.b64decode(audio.data)
        )

    print("Narration generated successfully.")


# ============================================================
# MAIN
# ============================================================

def main():

    data = generate_script()

    generate_voice(
        data["narration"]
    )

    print("")
    print("====================================")
    print("CONTENT GENERATION COMPLETED")
    print("====================================")


if __name__ == "__main__":
    main()
