"""Download exact public listing links for qualified players with remaining quota.

Generate URL candidates with ranked_listings --character-players. This tool
archives one immutable response and receipt per directory URL, then leaves
replay selection and download to ranked_pipeline --per-player.
"""
import argparse
from collections import defaultdict, deque, Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
from pathlib import Path
import json
from threading import Event, Lock
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from .archive_io import digest, encode, save
from .import_sfstats import MAX_BYTES
from .ranked_fetch import NoRedirect
from .ranked_listings import SITE, browse_key
from .ranked_plan import Listing
from .ranked_store import SFSTATS_CHARACTERS


def select_urls(urls, folder, coverage):
    buckets = defaultdict(deque)
    seen = {browse_key(SITE + '/replays/browse?' + path.stem)
            for path in folder.iterdir() if path.suffix in ('.html', '.json', '.download')}
    for url in urls:
        key = browse_key(url)
        if not url.startswith(SITE + '/') or not key or key[0] != 'character-player':
            raise ValueError(f'Expected exact character/player directory link: {url}')
        _, uid, cid = key
        char = SFSTATS_CHARACTERS[int(cid)]
        info = coverage['characters'].get(char, {}).get('player_coverage', {}).get(uid, {})
        if key in seen or not info.get('quota_remaining'):
            continue
        seen.add(key)
        buckets[char].append(url)
    result = []
    order = sorted(buckets, key=lambda c: (c != 'ingrid', c))
    while any(buckets.values()):
        for char in order:
            if buckets[char]:
                result.append(buckets[char].popleft())
    return result


def fetch_listing(url, folder):
    path = folder / (url.partition('?')[2] + '.html')
    receipt = {'url': url, 'utc': datetime.now(timezone.utc).isoformat()}
    try:
        request = Request(url, headers={'User-Agent': 'training-coach-ranked-fetch/1.0',
                                        'Accept-Encoding': 'identity', 'Accept': 'text/html'})
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            receipt['status'] = response.status
            if response.status != 200 or response.geturl() != url:
                raise ValueError('unexpected response URL or status')
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or b'</html>' not in raw:
            raise ValueError('incomplete or oversized listing')
        receipt['sha'] = digest(raw)
        # Preserve rejected originals without exposing them to the listing planner.
        pending = path.with_suffix('.download')
        save(pending, raw, immutable=True)
        receipt['file'] = pending.name
        links = Listing()
        links.feed(raw.decode('utf-8-sig'))
        links.close()
        if links.canonicals != [url]:
            raise ValueError('unexpected canonical')
        save(path, raw, immutable=True)
        pending.unlink(missing_ok=True)
        receipt.update(result='saved', file=path.name)
    except HTTPError as exc:
        receipt.update(status=exc.code, reason=str(exc), retry_after=exc.headers.get('Retry-After'))
        exc.close()
    except (OSError, ValueError) as exc:
        receipt['reason'] = str(exc)
    save(path.with_suffix('.json'), (encode(receipt) + '\n').encode(), immutable=True)
    return receipt


def run(ranked, urls, *, workers=3, interval=1.0):
    folder = ranked / 'listings'
    if not folder.is_dir():
        raise ValueError('Missing existing listings archive')
    if not 1 <= workers <= 4 or interval < 1:
        raise ValueError('Use 1–4 workers and a start interval of at least 1 second')
    coverage = json.loads((ranked / 'coverage.json').read_bytes())
    stop = Event()
    lock = Lock()
    next_start = 0

    def collect(url):
        nonlocal next_start
        with lock:
            if stop.wait(max(0, next_start - time.monotonic())):
                return 'deferred'
            next_start = time.monotonic() + interval
        receipt = fetch_listing(url, folder)
        if receipt.get('status') in (403, 429):
            stop.set()
        print(encode(receipt), flush=True)
        return receipt.get('result', str(receipt.get('status', 'failed')))

    with (folder / 'discovery.lock').open('a+b') as exclusive:
        fcntl.flock(exclusive, fcntl.LOCK_EX)
        planned = select_urls(urls, folder, coverage)
        print(encode({'planned': len(planned)}), flush=True)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            counts = Counter(pool.map(collect, planned))
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ranked', type=Path)
    parser.add_argument('--url-file', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--interval', type=float, default=1)
    args = parser.parse_args()
    result = run(args.ranked.resolve(), args.url_file.read_text().splitlines(),
                 workers=args.workers, interval=args.interval)
    print(encode({'summary': result}), flush=True)


if __name__ == '__main__':
    main()
