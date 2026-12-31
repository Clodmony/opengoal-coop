# Handoff: Jak 3

The session note for Jak 3 co-op, on `jak3-coop`. Read it first when you work on Jak 3 and rewrite it at the end of every session.
Findings, design and plan: `docs/splitscreen/JAK3.md`. Shared tools, builds and lessons: `HANDOFF.md` on `jak1-coop`; the design this one
follows: `docs/splitscreen/JAK2.md` and `HANDOFF-JAK2.md`.

Last updated 2026-12-31 (own displays, death and respawn merged; cars in work).

## State

- Jak 3 is extracted and compiled in the coordinator's workspace, and starts hidden in about 20 s. Two players walk, fight and
  shoot in the palace, Spargus, the city and the desert at 60 fps, each with their own pad, camera, view, weapon, eco powers
  and displays. A dead player comes back beside the other; both dead start again at the checkpoint.
- Jak 2 passes its solo, pads, views, eyes, cameras, lightning, menu and coop_off tests on the new game program. Jak 1 was not run on it.
- Known gaps: the list "Left out so far" in `JAK3.md`.
- The branch was made from `jak2-coop` at `6f6bfed16`. Later Jak 2 work (crowds, boarding, crashes, the passenger's pose) comes in when it is
  merged there. Shared C++ fixes are not made a second time here.
- The open issues with "Jak 3" in the title are the task list.

## Owner decisions

The decisions for Jak 1 and 2 (`HANDOFF-JAK2.md`) are the default. For Jak 3, 2026-12-31:
- Both in one desert car: the passenger aims and fires its gun. Alone, the driver does, as in the original.
- One-seat desert cars: each player can take their own copy of the same car (the original allows one of each type). No riding along on them.
- Light Jak's time freeze slows the world, not the other player.
- `jak3-coop` is protected on GitHub like the other co-op branches: no force push, no deletion.

## In work

- #262, vehicles and turrets: worker branch `Clodmony/j3-cars`.
- Merged with the owner's OK on 2026-12-31: #268 (second player), #270 (two views), #272 (own displays), #273 (respawn).

## Next

1. Free roam: weapons and powers (#263), menu and saves (rest of #264), traffic (#265).
2. Then missions (#266, #267).
3. Before the shared renderer files go into `jak1-coop`: run Jak 1's tests on the new game program.

## Working on it

- `workers/setup-jak3.sh` in the project's scratch folder makes a new workspace ready (game, compiler and data as reflinks).
- `scripts/splitscreen/jak3_test.py`, `JAK3_TEST_INSTANCE` 8 to 11, one test game at a time, never beside a build.
- The extractor empties `iso_data/jak3` first, its tracked `.gitignore` too: `git checkout -- iso_data/jak3/.gitignore` afterwards.
- Issue branches come off `jak3-coop` and pull requests go into it. Merges only when the owner says so.
