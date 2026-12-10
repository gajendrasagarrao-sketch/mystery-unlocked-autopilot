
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


def generate_script():

    print(f"Generating {LANGUAGE} documentary...")
    print(f"Category: {TODAY_CATEGORY}")

    if LANGUAGE == "hindi":

        language_instruction = """
Write the entire narration in natural, fluent Hindi
using Devanagari script.

Use simple, expressive Indian Hindi suitable for listening.
Keep the title and description in Hindi.

Write approximately 1400 to 1700 Hindi words.
"""

        minimum_words = 1400
        maximum_words = 1700

    else:

        language_instruction = """
Write the entire narration in clear, natural English.

Keep the title and description in English.

Write approximately 1500 to 1900 English words.
"""

        minimum_words = 1500
        maximum_words = 1900

    prompt = f"""
You are the lead storyteller and documentary writer
for the YouTube channel Mystery Unlocked.

Your goal is to create exceptionally engaging,
original and memorable long-form videos.

VIDEO CATEGORY:
{TODAY_CATEGORY}

Choose a fresh, interesting and compelling topic
within this category.

LANGUAGE:
{language_instruction}

VIDEO DURATION:
The finished narration should target approximately
10 to 15 minutes of spoken audio.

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

                data = json.loads(response_text)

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
                        raise ValueError(
                            f"Missing field: {field}"
                        )

                narration = data["narration"]

                if not isinstance(narration, str) or not narration.strip():
                    raise ValueError(
                        "Narration is empty or invalid"
                    )

                word_count = len(narration.split())

                print(
                    f"Narration word count: {word_count}"
                )

                if not minimum_words <= word_count <= maximum_words:

                    raise ValueError(
                        f"Narration length invalid: {word_count} words. "
                        f"Required: {minimum_words}-{maximum_words}."
                    )

                if not isinstance(data["tags"], list):
                    raise ValueError(
                        "Tags must be a JSON array"
                    )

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
        "All configured Gemini models failed after 5 attempts each. "
        "Please try again later."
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
