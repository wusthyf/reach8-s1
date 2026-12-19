# Reach8 | Supplementary material S1, v1.2

**Row-Level Offload for Eight-Source Two-Hop Reachability on a Single-Port RISC-V Core**

S1 contains the processed measurements, the query lists for BerkStan512, and Python scripts for reanalysis and input reconstruction. Neither the parent graph nor its induced subgraph is distributed. The scripts use only the Python 3.10+ standard library. No RTL simulator or external Python package is required.

## Download the complete release

[**Reach8-S1-v1.2.zip**](https://github.com/wusthyf/reach8-s1/releases/download/v1.2/Reach8-S1-v1.2.zip) · [SHA256SUMS.txt](https://github.com/wusthyf/reach8-s1/releases/download/v1.2/SHA256SUMS.txt) · [Release notes](https://github.com/wusthyf/reach8-s1/releases/tag/v1.2)

Use the two linked release assets, not GitHub's automatic *Source code* archives. The repository shows the three scripts for inspection. The ZIP also contains the measured data, the ordered query batches, reference results and a member manifest. Keep the two assets in one directory and follow the steps below.

ZIP SHA-256: `d8c02759cac3c8d13599576320a42c9ba6085d6c8670bb54ffd061cf9afd2edf`

## Run the checks

1. Save `Reach8-S1-v1.2.zip` and the **separate** `SHA256SUMS.txt` in the same directory. Check the ZIP against that checksum and the digest in the manuscript. Keep the ZIP intact. From that directory, run:

```text
python -m zipfile -e Reach8-S1-v1.2.zip s1
cd s1
python scripts/recompute.py ../Reach8-S1-v1.2.zip --out summary.json
python scripts/rebuild_berkstan.py
python scripts/verify_inputs.py ../Reach8-S1-v1.2.zip --out inputs-and-index.json
```

2. `recompute.py` runs **offline** on the saved measurements, independent of graph access. Compare `summary.json` with `expected/summary.json`. The following command exits with status 0 on a match:

```text
python -c "import json, pathlib, sys; read=lambda p: json.loads(pathlib.Path(p).read_bytes()); sys.exit(read('summary.json') != read('expected/summary.json'))"
```

3. `rebuild_berkstan.py` downloads the original compressed file from Stanford SNAP (19,657,604 bytes) on first use and writes the verified input and ID map to `build/`. To run offline instead, give the script the original compressed file, e.g. `python scripts/rebuild_berkstan.py --source ../web-BerkStan.txt.gz`. A nonmatching download is rejected. Do not unzip or recompress the file. With `--out-dir PATH`, use the same path for `verify_inputs.py --graph-dir PATH`.
4. `verify_inputs.py` checks the rebuilt files, derives masks and command counts for all 64 BerkStan512 batches, and recomputes graph exclusions and fixed-layout statistics. It checks its result against `expected/inputs-and-index.json`. Both analysis scripts read the saved ZIP and verify its member list and **internal** `SHA256SUMS.txt`. The internal manifest covers every member except itself; it is not the checksum of the ZIP.

Expected checks include 704 primary batches, 70 strict on-demand reversals, a median on-demand software/full-engine ratio of 2.122, 118 software wins when eligible prebuilt indices are admitted, and 32,768 checked mask bytes. The fixed flat layout on BerkStan512 breaks even at an estimated 2,127 equally weighted queries, not necessarily at that point in a particular query sequence.

## Source and deterministic reconstruction

- Stanford SNAP, [Berkeley–Stanford web graph](https://snap.stanford.edu/data/web-BerkStan.html) · [original compressed edge list](https://snap.stanford.edu/data/web-BerkStan.txt.gz). Download the input from Stanford; it is not a release asset. Use of the external dataset is separate from the Reach8 materials.
- J. Leskovec and A. Krevl, [SNAP Datasets: Stanford Large Network Dataset Collection](https://snap.stanford.edu/data/), June 2014.
- Study cited by the dataset page: J. Leskovec, K.J. Lang, A. Dasgupta and M.W. Mahoney, [Community Structure in Large Networks: Natural Cluster Sizes and the Absence of Large Well-Defined Clusters](https://doi.org/10.1080/15427951.2009.10129177), Internet Mathematics 6(1), 29–123 (2009).

Read the 7,600,595 directed pairs on 685,230 vertices using the original one-based IDs. Start a FIFO breadth-first search at **SNAP ID 1**, including the source. Scan each vertex's distinct outgoing neighbors in ascending original-ID order. Mark vertices when enqueued and stop on the 512th discovery. Number vertices 0–511 in discovery order. Retain every original directed edge with both endpoints selected, not just BFS tree edges. Keep self-loops, collapse duplicate targets within a row, and sort each row by **local** destination ID. The resulting 512 rows have 5,938 entries. The operation constructs the benchmark input and is not part of query timing.

`build/BerkStan512.snap-ids.json` maps local ID `i` to the original SNAP ID at position `i`. In `build/BerkStan512.csr.json`, row `i` is `target[offset[i]:offset[i+1]]`. Offsets count entries, not bytes. No ID list or adjacency arrays are embedded in the distributed files.

| SHA-256 covers | Expected hex digest |
| --- | --- |
| Original `web-BerkStan.txt.gz` | `760a1de92b8f5a68616254f1eafce337cc924a095c0af636a0337294a27fbb1b` |
| Ordered ID list, compact JSON without a newline | `52ea2bc14d0f35b79bbdba9439fa1d536c25bf22a9d91cbf350093425cb432c4` |
| Ordered list of adjacency rows, compact JSON without a newline | `dee8734b1ed77787b584a752df21dc382c5887e35a88c8503635069144eec76c` |
| Rebuilt CSR file, compact JSON object followed by one LF | `6f1aecea402091bd6854173700469f109519ffee45a16e7c048003544eb2002f` |

Compact JSON means `json.dumps(obj, separators=(',', ':')).encode('ascii')`. The CSR file matches the archived experimental input byte for byte. Its hash is different from the ordered-row hash. If the upstream file changes or is unavailable, the input checks require a saved copy with the stated digest; the measurement analysis does not.

## Evidence and limits

- `data/primary_cycles.csv`: 704 zero-added-wait batches. E and S are the per-entry and whole-row simple engines. F is the whole-row engine with reuse and conditional stores. A blank index-cycle field indicates an ineligible layout. The five on-demand methods and the expanded set including fitting prebuilt indices are minimized separately for each batch, with no selection or construction charge (Tables 2–3, Sections 6.1–6.2). These are not fixed layouts or online dispatch results.
- `data/factorial_cycles.csv`: four configurations for the zero-wait traffic identity in Section 6.3: simple (`always`), conditional stores (`scatter`), packed-identifier reuse (`reuse_always`) and both (`buffer`). A joint S-to-F contrast does not prove that both optimizations were individually necessary in every reversal.
- `data/wait_cycles.csv.gz`: stored observations for 115,764 batches at each of 0, 1 and 4 cycles of added wait. `data/ondemand_dispatch.csv` and `data/resident_dispatch.csv`: four on-demand examples and 128 resident-index queries. Standalone and forced times refer to different linked-image comparisons. `raw_timing_verified` is an earlier audit indicator, not a raw trace.
- `data/fixed_index.csv`: capacities, archived build costs and comparison summaries. `verify_inputs.py` uses per-query F and fixed-layout cycles and the stored build cost to recompute each fitting layout's wins, mean savings, finite break-even point where applicable and leave-one-out range (Section 7.2 and Table A.1). Each graph version is held fixed, with 64 equally weighted queries.
- `data/physical_summary.csv`: selected implementation figures, not a physical-design replay. `data/provenance.json` identifies the archived sources of the processed tables by name and digest; these source archives are not required to run S1.
- `inputs/BerkStan512.batches.csv`: 64 ordered lists keyed by `batch` in the BerkStan512 rows of `data/primary_cycles.csv`. Column `source_k` corresponds to bit k. `mask_sha256` covers 512 raw bytes in ascending local destination order, including zero masks and zero-hop reachability. `inputs/held-out-digests.json` gives only sizes and ordered-row digests of four held-out inputs, not their adjacency lists.

All eight `data/` files, both `expected/` outputs, the two non-graph input records and `scripts/recompute.py` retain their v1.1 bytes. `verify_inputs.py` now reads locally reconstructed files instead of an embedded CSR. The collection contains no graph snapshots, raw simulation logs, firmware, RTL or physical-design project. It supports reanalysis of stored measurements and reconstruction of BerkStan512, not regeneration of the cycle or implementation measurements.
