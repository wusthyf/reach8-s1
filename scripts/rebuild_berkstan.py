"""Rebuild the Reach8 BerkStan512 input from Stanford SNAP (Python 3.10+, standard library)."""
import argparse
from array import array
from collections import deque
import gzip
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

URL = 'https://snap.stanford.edu/data/web-BerkStan.txt.gz'
SIZE = 19_657_604
SOURCE_SHA = '760a1de92b8f5a68616254f1eafce337cc924a095c0af636a0337294a27fbb1b'
ID_SHA = '52ea2bc14d0f35b79bbdba9439fa1d536c25bf22a9d91cbf350093425cb432c4'
ROWS_SHA = 'dee8734b1ed77787b584a752df21dc382c5887e35a88c8503635069144eec76c'
CSR_SHA = '6f1aecea402091bd6854173700469f109519ffee45a16e7c048003544eb2002f'
NODES, EDGES, K = 685_230, 7_600_595, 512


def require(condition, message):
    if not condition:
        raise ValueError(message)


def compact(obj):
    return json.dumps(obj, separators=(',', ':')).encode('ascii')


def digest(data):
    return sha256(data).hexdigest()


def put(path, data):
    # Never overwrite a different file, including a previously downloaded snapshot.
    if path.exists():
        require(path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data,
                f'Conflicting file: {path}. Choose an empty --out-dir.')
    else:
        with path.open('xb') as f:
            f.write(data)


def download(path):
    print(f'Downloading {URL}', file=sys.stderr, flush=True)
    request = Request(URL, headers={'Accept-Encoding': 'identity', 'User-Agent': 'Reach8-S1/1.2'})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=90) as response:
                require(response.status == 200 and response.geturl().startswith('https://'),
                        'Expected an HTTPS response containing the full SNAP file.')
                raw = response.read(SIZE + 1)
            if len(raw) < SIZE:
                raise OSError('Incomplete download')
            break
        except (URLError, OSError) as exc:
            if attempt == 2:
                raise OSError(f'Download failed: {exc}. Use --source with the pinned .gz file.') from exc
            time.sleep(2 ** attempt)
    require(len(raw) == SIZE and digest(raw) == SOURCE_SHA,
            'SNAP download differs from the pinned input. No file was saved. Check README.md.')
    put(path, raw)


def reconstruct(path):
    # A compact forward-star list avoids millions of Python tuples. File order is irrelevant.
    require(path.stat().st_size == SIZE and digest(path.read_bytes()) == SOURCE_SHA,
            'Wrong compressed input. Use the original SNAP .gz file, not a recompressed copy.')
    head = array('I', [0]) * (NODES + 1)
    target, link = array('I', [0]), array('I', [0])
    with gzip.open(path, 'rb') as f:
        for line in f:
            if line.startswith(b'#'):
                continue
            u, v = map(int, line.split())
            if not (1 <= u <= NODES and 1 <= v <= NODES):
                raise ValueError('Endpoint outside the SNAP ID range.')
            target.append(v)
            link.append(head[u])
            head[u] = len(target) - 1
    require(len(target) - 1 == EDGES, 'Unexpected number of directed edges.')

    def neighbors(u):
        out = set()
        p = head[u]
        while p:
            out.add(target[p])
            p = link[p]
        return out

    # Original SNAP IDs are one-based; the first vertex becomes local ID zero.
    selected, seen, queue = [1], {1}, deque([1])
    while queue and len(selected) < K:
        for v in sorted(neighbors(queue.popleft())):
            if v not in seen:
                selected.append(v)
                seen.add(v)
                queue.append(v)
                if len(selected) == K:
                    break
    require(len(selected) == K and digest(compact(selected)) == ID_SHA, 'Vertex mapping mismatch.')
    rank = {v: i for i, v in enumerate(selected)}
    # All induced directed edges, not just the BFS discovery edges. Keep self-loops.
    rows = [sorted(rank[v] for v in neighbors(u) if v in rank) for u in selected]
    require(digest(compact(rows)) == ROWS_SHA, 'Ordered adjacency mismatch.')
    offsets = list(accumulate(map(len, rows), initial=0))
    require(offsets[-1] == 5938, 'Wrong induced graph size.')
    obj = {'graph': 'BerkStan512', 'id_base': 0, 'vertices': K, 'entries': offsets[-1],
           'sha256_csr_rows': ROWS_SHA, 'offset': offsets, 'target': [v for row in rows for v in row]}
    data = compact(obj) + b'\n'
    require(digest(data) == CSR_SHA, 'Serialized CSR differs from the experimental image.')
    return data, compact(selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, help='Use an existing web-BerkStan.txt.gz; never go online.')
    parser.add_argument('--out-dir', type=Path, default=Path('build'), help='Local output/cache (default: build)')
    args = parser.parse_args()
    folder = args.out_dir
    folder.mkdir(parents=True, exist_ok=True)
    source = args.source if args.source is not None else folder / 'web-BerkStan.txt.gz'
    if args.source is None and not source.exists():
        download(source)
    csr, mapping = reconstruct(source)
    put(folder / 'BerkStan512.csr.json', csr)
    put(folder / 'BerkStan512.snap-ids.json', mapping)
    print('Verified: 512 vertices, 5938 directed entries. Output:', folder)
    for label, h in [('Source .gz', SOURCE_SHA), ('Local-to-SNAP ID list', ID_SHA),
                     ('Ordered rows', ROWS_SHA), ('CSR file', CSR_SHA)]:
        print(f'{label} SHA-256: {h}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, EOFError, ValueError) as error:
        sys.exit(f'BerkStan512 reconstruction failed: {error}')
