# Handoff: Jak 3

The session note for Jak 3 co-op, on `jak3-coop`. Read it first when you work on Jak 3 and rewrite it at the end of every session.
Findings, design and plan: `docs/splitscreen/JAK3.md`. Shared tools, builds and lessons: `HANDOFF.md` on `jak1-coop`; the design this one
follows: `docs/splitscreen/JAK2.md` and `HANDOFF-JAK2.md`.

Last updated 2026-12-31 (branch started; the game runs, no co-op code yet).

## State

- Jak 3 is extracted and compiled in the coordinator's workspace, and starts hidden in about 20 s. One player walks in four places.
- The branch was made from `jak2-coop` at `6f6bfed16`. Later Jak 2 work (crowds, boarding, crashes, the passenger's pose) comes in when it is
  merged there. Shared C++ fixes are not made a second time here.
- The open issues with "Jak 3" in the title are the task list.

## Owner decisions

The decisions for Jak 1 and 2 (`HANDOFF-JAK2.md`) are the default. For Jak 3, 2026-12-31:
- Both in one desert car: the passenger aims and fires its gun. Alone, the driver does, as in the original.
- Light Jak's time freeze slows the world, not the other player.
- `jak3-coop` is protected on GitHub like the other co-op branches: no force push, no deletion.

## In work

- #259, second player, pad and camera (`Clodmony/j3-player2`).
- #260, two views (`Clodmony/j3-views`, by Codex: it is compiled and tested by the coordinator).

## Next

1. Proof of concept: player contexts and pads first, then the two views, then the desert.
2. Then free roam, then missions.

## Working on it

- `workers/setup-jak3.sh` in the project's scratch folder makes a new workspace ready (game, compiler and data as reflinks).
- `scripts/splitscreen/jak3_test.py`, `JAK3_TEST_INSTANCE` 8 to 11, one test game at a time, never beside a build.
- The extractor empties `iso_data/jak3` first, its tracked `.gitignore` too: `git checkout -- iso_data/jak3/.gitignore` afterwards.
- Issue branches come off `jak3-coop` and pull requests go into it. Merges only when the owner says so.
