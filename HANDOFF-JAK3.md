# Handoff: Jak 3

The session note for Jak 3 co-op, on `jak3-coop`. Read it first when you work on Jak 3 and rewrite it at the end of every session.
Findings, design and plan: `docs/splitscreen/JAK3.md`. Shared tools, builds and lessons: `HANDOFF.md` on `jak1-coop`; the design this one
follows: `docs/splitscreen/JAK2.md` and `HANDOFF-JAK2.md`.

Last updated 2027-01-01, late evening (#308 eyes and #309 speech, shadows merged; the final boss and other kinds of missions are in work).

## State

- Jak 3 is extracted and compiled in the coordinator's workspace, and starts hidden in about 20 s. Two players walk, fight and
  shoot in the palace, Spargus, the city and the desert at 60 fps, each with their own pad, camera, view, weapon, eco powers
  and displays. A dead player comes back beside the other; both dead start again at the checkpoint.
- They drive a car each or one together, use turrets, lifts, totems and the train, hit each other (switch in the options), and start and leave
  co-op in the main menu and the pause menu. Streets live around both.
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

## Merged, with the owner's OK

- 2026-12-31: #268, #270, #272, #273, then #274 (cameras, time freeze), #276 (menu, saves, friendly fire), #277 (vehicles, turrets), #279
  (crowds, traffic), #280 (using the world), #282 (own skin and eyes), #286 (mission rules, goals for either player, `jak3_missions.py`;
  drawing buffer 5 MB).
- 2027-01-01: #288 (races), #289 (bosses, minigames, actors near two players), #294 (the controller list is locked, the fix from #291 on
  `jak2-coop`), #293 (faults of single missions, borders of districts, what the joined test showed).
- 2027-01-01, evening: #306 (`jak3_play.py` plays missions to their end, platforms, guns after Dark Jak, the car after a won race).
- 2027-01-01, late: #308 (eyes in both views), #309 (speech lines that block each other, `Shadow2` from #297 on `jak2-coop`).
- #282, #294 and #309 change C++: build `gk` again. Jak 2 passes 136 checks with #282.

## Sweep of all 61 missions, 2027-01-01

Two players: 47 pass every automatic step (46 in the sweep, `desert-artifact-race-2` fixed after it). One player: 50.

- Failing with one player, too: `arena-training-1`, `arena-fight-1` to `-3`, `volcano-darkeco`, `city-gun-course-1` and `-2` (closing, task
  managers), `wascity-pre-game`, `city-power-game` (fail by themselves while nobody plays), `desert-course-race`, `palace-ruins-attack`
  (`lookup eye failed`, in upstream, too).
- Only with two: `nest-eggs` (the idle player 2 is killed), `mine-blow` (fails by itself after a while), `desert-catch-lizards` (collision
  messages in the moment a car is wrecked).

## Next

1. Missions to their end with two (#302), `jak3_play.py play <task>`. Done: `arena-training-1`, `arena-fight-1`, `wascity-chase`,
   `desert-artifact-race-1`, `desert-course-race` and `wascity-leaper-race` (moved along the track, not driven), `mine-boss`, `factory-boss`.
   Next: Errol's head in `desert-final-boss` (the walker falls, the climb closes), then `desert-hover`, `desert-rescue`, `wascity-gungame`,
   protecting someone, a glider, Daxter's section, a mech, a turret of the city.
   In work on `Clodmony/j3-play3`. After the leaper race both stand in one point until somebody walks, and beside a player on a car's roof, too.
2. From Jak 2: the later work (crowds, boarding, prompts, races), file by file. Nothing of it is taken over yet but #291 and #297.
3. Not tested yet: real controllers, guards that hunt both, talking to people, companions who get in with two around, the hoverboard challenge,
   faces in cutscenes, changing outfits, a weak graphics card.
4. Before the shared renderer files go into `jak1-coop`: run Jak 1's tests on the new game program.
5. Once the game hung between `mine-blow` and `wascity-gungame`. Not seen again in 10 changes, cause unknown.
6. Once in about 70 deaths player 2 did not come back within 18 s at `desert-start`, player 1 alive beside. Not seen again, cause unknown; `long` prints
   what decides it. Once a sprite texture was missing for a frame while `ctysluma` was loading.

## Working on it

- Mission tests leave their mission open: start the game again before `looks`, `same_picture` or `death`.
- A test run that is stopped goes on in the background: look for it before the next one, two runs in one game spoil each other.
- Driving into people in the city brings the guards, who hurt both: the car tests switch the traffic off.
- `attack-info` of a player nobody has hit yet is empty: printing its mode ends the game.
- `jak3_missions.py check` takes one mission, `sweep` several; `--solo` comes last.
- `*coop-player*` 1 may be gone after a test: ask `(coop-player-target 1)` for #f before using it, or the game ends.

- `workers/setup-jak3.sh` in the project's scratch folder makes a new workspace ready (game, compiler and data as reflinks).
- `scripts/splitscreen/jak3_test.py`, `JAK3_TEST_INSTANCE` 8 to 11, one test game at a time, never beside a build.
- The extractor empties `iso_data/jak3` first, its tracked `.gitignore` too: `git checkout -- iso_data/jak3/.gitignore` afterwards.
- Issue branches come off `jak3-coop` and pull requests go into it. Merges only when the owner says so.
