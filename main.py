
import os
import json
import base64
import time
from datetime import date
from pathlib import Path
from google import genai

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


def get_word_limits():

    if LANGUAGE == "hindi":
        return 1400, 1700, 1550

    return 1500, 1900, 1700


def count_words(text):

    return len(text.split())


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

    return json.loads(response_text)


def validate_script(data):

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

    if not isinstance(data["narration"], str):
        raise ValueError("Narration must be text")

    if not data["narration"].strip():
        raise ValueError("Narration is empty")

    if not isinstance(data["tags"], list):
        raise ValueError("Tags must be a JSON array")

    return data


def correct_script_length(model, data, minimum_words,
                          maximum_words, target_words):

    narration = data["narration"]
    current_words = count_words(narration)

    print(
        f"Checking script length: {current_words} words"
    )

    if minimum_words <= current_words <= maximum_words:
        return data

    print("Script is outside the required word range.")
    print("Requesting a length correction from Gemini...")

    if LANGUAGE == "hindi":

        language_rule = (
            "Write entirely in natural Hindi using Devanagari script. "
            "Do not use English to increase the word count."
        )

    else:

        language_rule = (
            "Write entirely in clear, natural English."
        )

    correction_prompt = f"""
You are revising a YouTube documentary narration
for the channel Mystery Unlocked.

The existing narration has {current_words} words.

It must be rewritten to contain between
{minimum_words} and {maximum_words} words.

Aim for approximately {target_words} words.

LANGUAGE:
{language_rule}

IMPORTANT:
1. Rewrite the complete narration.
2. If it is too short, add meaningful details,
   explanations, scenes, examples and developments.
3. If it is too long, remove repetition and unnecessary details.
4. Never add meaningless filler.
5. Preserve the original topic and central story.
6. Preserve the strong opening hook.
7. Preserve suspense, emotional moments and the conclusion.
8. Keep the narration natural when spoken aloud.
9. Do not add headings that are not meant to be narrated.
10. Do not change the title or video topic.

EXISTING NARRATION:

{narration}

Return valid JSON with exactly these fields:

title,
description,
tags,
narration,
category,
made_for_kids

Keep the existing title, description, tags,
category and made_for_kids values.

The corrected narration MUST contain
between {minimum_words} and {maximum_words} words.

Do not include Markdown fences or explanations.
"""

    corrected = request_json(model, correction_prompt)

    validate_script(corrected)

    corrected_words = count_words(corrected["narration"])

    print(
        f"Corrected narration word count: {corrected_words}"
    )

    if not minimum_words <= corrected_words <= maximum_words:

        raise ValueError(
            f"Corrected narration has {corrected_words} words. "
            f"Required: {minimum_words}-{maximum_words}."
        )

    return corrected


def save_script(data):

    data["language"] = LANGUAGE
    data["category"] = TODAY_CATEGORY

    with open(
        OUTPUT / "script.json",
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            data,
            file,
            indent=2,
            ensure_ascii=False
        )

    print("Script saved successfully.")


def generate_script():

    print(f"Generating {LANGUAGE} documentary...")
    print(f"Category: {TODAY_CATEGORY}")

    minimum_words, maximum_words, target_words = (
        get_word_limits()
    )

    if LANGUAGE == "hindi":

        language_instruction = """
Write the entire narration in natural, fluent Hindi
using Devanagari script.

Use simple, expressive Indian Hindi suitable for listening.

Keep the title and description in Hindi.

Do not write the narration in English.
"""

    else:

        language_instruction = """
Write the entire narration in clear, natural English.

Keep the title and description in English.
"""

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
{language_instruction}

STRICT WORD COUNT REQUIREMENT:

The narration must contain between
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
- A shocking but truthful discovery.
- An intriguing mystery.
- An unexpected event.
- A powerful question.
- A dramatic moment from the story.

Do not begin with greetings.
Do not begin with a long introduction.
Do not introduce the channel at the beginning.
Do not waste the opening with unnecessary background.

Create curiosity so viewers feel compelled
to continue watching.

STORYTELLING REQUIREMENTS:

1. Build a strong beginning, middle and ending.
2. Introduce the subject naturally and clearly.
3. Develop the story with interesting details.
4. Keep viewers curious throughout the narration.
5. Use suspense, emotional moments and surprises
   wherever appropriate.
6. Include meaningful developments throughout.
7. Use natural transitions between sections.
8. Include a memorable climax or important discovery.
9. Finish with a satisfying and meaningful conclusion.
10. Avoid repetitive sentences and unnecessary filler.
11. Never stretch a story using meaningless repetition.

CATEGORY-SPECIFIC RULES:

- Science must be scientifically responsible.
- Mysteries must distinguish established facts
  from theories and speculation.
- Fiction must be clearly fictional.
- Horror must avoid graphic violence.
- Children's stories must be gentle, safe,
  entertaining and age-appropriate.
- Devotional stories must be respectful.
- Do not invent religious quotations.
- Do not present uncertain traditions as established facts.

RETENTION:

Create natural curiosity throughout the video.
Use occasional intriguing questions and story developments.
Do not reveal the entire mystery too early.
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

Return valid JSON with exactly these fields:

title,
description,
tags,
narration,
category,
made_for_kids

Set made_for_kids to true only for children's bedtime
and moral stories. Otherwise set it to false.

Set tags as a JSON array of strings.

Do not include Markdown fences around the JSON.
Do not add explanations outside the JSON.
"""

    for model in SCRIPT_MODELS:

        for attempt in range(5):

            try:

                print(
                    f"Attempt {attempt + 1} of 5 "
                    f"using {model}..."
                )

                data = request_json(model, prompt)

                validate_script(data)

                word_count = count_words(data["narration"])

                print(
                    f"Initial narration word count: {word_count}"
                )

                data = correct_script_length(
                    model,
                    data,
                    minimum_words,
                    maximum_words,
                    target_words
                )

                final_count = count_words(data["narration"])

                if not minimum_words <= final_count <= maximum_words:

                    raise ValueError(
                        f"Final narration has {final_count} words."
                    )

                save_script(data)

                print(f"Script generated using {model}")
                print("Script generated successfully.")

                return data

            except Exception as error:

                print(
                    f"Attempt {attempt + 1} using {model} failed: "
                    f"{error}"
                )

                if attempt < 4:

                    wait_time = 30 * (2 ** attempt)

                    print(
                        f"Waiting {wait_time} seconds..."
                    )

                    time.sleep(wait_time)

        print(
            f"{model} unavailable. Trying the next model..."
        )

    raise RuntimeError(
        "All configured Gemini models failed after "
        "5 attempts each. Please try again later."
    )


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

    with open(
        OUTPUT / "narration.wav",
        "wb"
    ) as file:

        file.write(
            base64.b64decode(audio.data)
        )

    print("Narration generated successfully.")


def main():

    data = generate_script()

    generate_voice(data["narration"])

    print(
        "Content generation completed successfully."
    )


if __name__ == "__main__":
    main()
