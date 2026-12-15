
import subprocess
import json
import re
import sys

dataset = "payutch/fall-video-dataset"
token = None
fall_videos = []
no_fall_videos = []
pages = 0

while True:
    cmd = [
        sys.executable, "-m", "kaggle", "datasets", "files",
        dataset, "--page-size", "200", "--format", "json"
    ]

    if token:
        cmd += ["--page-token", token]

    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode != 0:
        print("Kaggle listing failed:")
        print((result.stdout + result.stderr)[-2000:])
        break

    output = result.stdout + "\n" + result.stderr

    # Find JSON array
    start = output.find("[")
    if start < 0:
        print("No JSON data found.")
        break

    try:
        items = json.loads(output[start:])
    except json.JSONDecodeError:
        print("Could not parse page", pages + 1)
        break

    for item in items:
        name = item.get("name", "")
        lower = name.lower()

        if lower.endswith((".mp4", ".avi", ".mov")):
            if "/fall/raw_video/" in lower:
                fall_videos.append(name)
            elif "/no_fall/raw_video/" in lower:
                no_fall_videos.append(name)

    pages += 1
    print(
        f"Page {pages} | "
        f"Fall: {len(fall_videos)} | "
        f"No_Fall: {len(no_fall_videos)}"
    )

    match = re.search(r"Next Page Token\s*=\s*(\S+)", output)

    if not match:
        break

    token = match.group(1)

print("\n========== FALL VIDEOS ==========")
for name in fall_videos:
    print(name)

print("\n========== NO_FALL VIDEOS ==========")
for name in no_fall_videos:
    print(name)

print("\n========== TOTALS ==========")
print("Pages checked:", pages)
print("Fall videos:", len(fall_videos))
print("No_Fall videos:", len(no_fall_videos))
