"""Download the local move gallery. Requires Python 3, Pillow and curl."""
import concurrent.futures
import fcntl
import json
from pathlib import Path
import re
import subprocess
import time

from PIL import Image

BASE = Path(__file__).resolve().parent
OUT = BASE / "public" / "fight-data"
CACHE = BASE / ".film-cache"
CDN = "https://pub-ee8697cf849343ed92fa941ac1f1e94a.r2.dev/gifs"


def verify(path):
    try:
        with Image.open(path) as image:
            if image.format != "WEBP" or image.n_frames < 2:
                return False
            image.seek(image.n_frames - 1)
            image.load()
        return True
    except (ValueError, OSError, EOFError):
        return False


def download(item):
    move, file, *_ = item
    slug = re.sub("[^a-z]", "", move.split("/")[1].lower())
    assert re.fullmatch(r"[a-z0-9+_.-]+", file)
    temp = CACHE / (file + ".part")
    url = f"{CDN}/{slug}/{file}.webp"
    result = subprocess.run(
        ["curl", "--silent", "--show-error", "--max-time", "45",
         "--output", str(temp), "--write-out", "%{http_code}", url],
        capture_output=True, text=True,
    )
    if result.returncode or result.stdout != "200":
        return result.stdout or "network"
    if not verify(temp):
        return "invalid"
    temp.replace(OUT / (file + ".webp"))
    return "ok"


def main():
    CACHE.mkdir(exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    lock = (CACHE / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    rows = json.loads((BASE / "src/fight-data.json").read_text())
    pending = [r for r in rows if not verify(OUT / (r[1] + ".webp"))]
    print(f"local {len(rows)-len(pending)}, pending {len(pending)}", flush=True)
    # Throttle starts, including retries. Never queue a backlog in the executor.
    last_batch = 0
    failures = {}
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for attempt in range(2):
            retry = []
            for offset in range(0, len(pending), 3):
                time.sleep(max(0, last_batch + 10 - time.monotonic()))
                last_batch = time.monotonic()
                batch = pending[offset:offset + 3]
                for item, status in zip(batch, pool.map(download, batch)):
                    print(time.strftime("%T"), status, item[1], flush=True)
                    if status == "ok":
                        continue
                    if not attempt and status not in ("404", "invalid"):
                        retry.append(item)
                    else:
                        failures[item[1]] = status
            pending = retry
    (CACHE / "failures.json").write_text(json.dumps(failures, indent=2))
    print(f"complete {len(rows)-len(failures)}/{len(rows)}", flush=True)


if __name__ == "__main__":
    main()
