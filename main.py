
def generate_scene_plan(model, narration):

    log("Generating improved cinematic visual scene plan...")

    prompt = f"""
You are a professional documentary film director
and visual storyteller for Mystery Unlocked.

Your task is to divide the COMPLETE narration into
18 chronological cinematic scenes.

NARRATION LANGUAGE:
{LANGUAGE}

IMPORTANT REQUIREMENTS:

1. Create exactly 18 scenes.
2. Cover the entire narration from beginning to end.
3. Keep every scene in the correct narration order.
4. Each narration_excerpt must be copied EXACTLY
   from the original narration.
5. Do not rewrite, summarize or invent narration excerpts.
6. Each excerpt should cover a meaningful passage.
7. Avoid overlapping or repeating excerpts.
8. Keep scenes visually distinct.
9. Every visual_prompt must be written in English.
10. Each visual_prompt must contain 5 to 12 words.
11. Describe real, searchable footage suitable for Pixabay.
12. Prefer specific people, objects, locations,
    environments and actions.
13. Avoid vague prompts such as beautiful nature,
    cinematic background or random landscape.
14. Do not request text, captions, logos or watermarks.
15. Do not invent historical evidence or events.
16. For mysteries, use visuals connected to the
    actual subject being discussed.
17. For science, use relevant scientific equipment,
    experiments or phenomena.
18. For horror, use atmospheric suspense without gore.
19. For mythology, use respectful relevant imagery.
20. For children's stories, use gentle safe imagery.

VISUAL QUALITY:

- Think like a documentary cinematographer.
- Use a mixture of wide shots, close-ups,
  archival-style footage and atmospheric details.
- Match the visual subject to the exact narration.
- Do not reuse the same visual idea unnecessarily.
- Avoid generic ocean, mountain and forest footage
  unless the narration specifically discusses them.

Return valid JSON in exactly this format:

{
  "scenes": [
    {
      "narration_excerpt": "Exact words copied from narration",
      "visual_prompt": "Specific searchable visual footage"
    }
  ]
}

Return exactly 18 scenes.
Do not include explanations or Markdown fences.

COMPLETE NARRATION:

{narration}
"""

    result = request_json(model, prompt)

    if not isinstance(result, dict):
        raise ValueError("Scene response must be a JSON object")

    scenes = result.get("scenes")

    if not isinstance(scenes, list):
        raise ValueError("Scene plan is missing its scenes array")

    if len(scenes) != 18:
        raise ValueError(
            f"Expected exactly 18 scenes, received {len(scenes)}"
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

        if len(scene["visual_prompt"].split()) < 4:
            raise ValueError(
                f"Scene {index + 1} visual prompt is too short"
            )

    log(f"Improved visual scene plan created: {len(scenes)} scenes.")

    return scenes
