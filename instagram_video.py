
import subprocess
from pathlib import Path

OUTPUT = Path("output")
SOURCE_VIDEO = OUTPUT / "mystery-unlocked.mp4"
REEL_VIDEO = OUTPUT / "instagram-reel.mp4"


def create_instagram_video():
    print("Preparing vertical Instagram Reel...")

    if not SOURCE_VIDEO.exists():
        raise FileNotFoundError(
            "YouTube video not found: " + str(SOURCE_VIDEO)
        )

    OUTPUT.mkdir(exist_ok=True)

    command = [
        "ffmpeg",
        "-y",
        "-i", str(SOURCE_VIDEO),
        "-filter_complex",
        (
            "[0:v]split=2[bg][fg];"
            "[bg]scale=1080:1920:"
            "force_original_aspect_ratio=increase,"
            "crop=1080:1920,boxblur=20:10[background];"
            "[fg]scale=1080:1920:"
            "force_original_aspect_ratio=decrease[foreground];"
            "[background][foreground]"
            "overlay=(W-w)/2:(H-h)/2,"
            "setsar=1,fps=30,format=yuv420p[video]"
        ),
        "-map", "[video]",
        "-map", "0:a?",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "23",
        "-c:a", "aac",
        "-b:a", "128k",
        "-shortest",
        "-movflags", "+faststart",
        str(REEL_VIDEO)
    ]

    subprocess.run(command, check=True)

    print("Instagram Reel created:", REEL_VIDEO)


if __name__ == "__main__":
    create_instagram_video()
