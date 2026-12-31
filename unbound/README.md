# HX Unbound Floor, the part our NAM builds read

The files here are from [HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor) by Suddl3 and its contributors, commit
`d2aa6b1e19d36278a6b80abfcc2cb9840ad6fec1`, **unchanged**, under the same licence as this repository (GPL-3.0-or-later:
[LICENSE](LICENSE); who made what: [NOTICE](NOTICE)). They hold no Line 6 firmware.

It is NAM A2 Lite for the Helix Floor. `tools/floor_unbound.py` runs these scripts on the user's own stock file, then
`tools/floor_overlay.py` adds our features. The setup page does the same in the browser, which is why the files are here.

- This is a part of that project: only what a build with our settings (`floor_unbound.ENV`) reads, plus the sources (`.s`) of the three
  ARM programs in `helix-floor/floor/m4/`. For the project itself, its own builds and its documentation go to its repository.
- `BLOBS` lists each file with its git blob id at that commit. `tests/test_floor_unbound.py` checks the files against it.
- Never edit a file here. Only this file and `BLOBS` are ours.

## Another commit

1. Read the changes before running them, and check that they hold no Line 6 code.
2. Copy the files a build reads (`floor_web.py --sources` lists them) and write `BLOBS` from `git ls-tree -r <commit>`.
3. Pin the new image in `tools/floor_overlay.py` (`BASES['unbound']`) and measure its room again (`tools/floor_budget.py`,
   `ROOM` in `tools/floor_choice.py`).
4. Change the commit in this file, in `NOTICE` and in `tools/floor_unbound.py`.
