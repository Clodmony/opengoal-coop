# Handoff: Jak 3

The session note for Jak 3 co-op, on `jak3-coop`. Read it first when you work on Jak 3 and rewrite it at the end of every session.
Findings, design and plan: `docs/splitscreen/JAK3.md`. Shared tools, builds and lessons: `HANDOFF.md` on `jak1-coop`; the design this one
follows: `docs/splitscreen/JAK2.md` and `HANDOFF-JAK2.md`.

Last updated 2026-12-31 (free roam, own skins and eyes, mission rules merged; faults, races and fights in work).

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

## In work

- **#288 races for two** and **#289 bosses and minigames** (contains #288's commits, merge #288 first): tested, open, the owner has not been
  asked yet. #289 also fixes actors that never came back or started anew near two players.
- **Faults** (branch `Clodmony/j3-faults`, worker running): guns nobody gets out of, `factory-sky-battle`, the ground at the district border.
- Then: join all three, run the sweep of all 61 missions with one and with two, compare with the table in `docs/splitscreen/JAK3.md`'s
  mission section, ask the owner about merging all three.
- **From Jak 2, not ours to fix:** a rare crash in the shared controller code (`game/system/hid`, the controller list is rebuilt while the
  game reads it). Fixed on `j2-padlock`; take it over when the Jak 2 coordinator says it is tested, with the owner's approval.
- Merged with the owner's OK on 2026-12-31: #268, #270, #272, #273, and together #274 (cameras, time freeze), #276 (menu, saves, friendly
  fire), #277 (vehicles, turrets), #279 (crowds, traffic), #280 (using the world), then #282 (own skin and eyes) and #286 (mission
  rules, goals for either player, `jak3_missions.py`; drawing buffer 5 MB).
- #282 changes `Merc2` in the shared renderer: build `gk` again. Jak 2 passes 136 checks on it (solo, eyes, moves, views, pads, coop_off, hud,
  cameras, lightning, menu).

## Next

1. Missions (#267): of 61, 48 pass every automatic step with one player, 42 with two. Open: `desert-course-race` fails with one death,
   `city-blow-tower` and `desert-beast-battle` start the two far apart, the latter crashes on a restart with one player, too,
   `factory-sky-battle` crashed when the tool closed it. No mission was played to its end with two.
2. Rest of free roam (#265): levels load around player 1 only. Between the slums and the war zone the ground is missing from 25 m on for a
   player 2 who walks ahead (measured, numbers in the issue). First bring them back instead of letting them fall.
3. Not tested yet: real controllers, guards that hunt both, talking to people, other lifts and gates, a weak graphics card.
4. Before the shared renderer files go into `jak1-coop`: run Jak 1's tests on the new game program.

## Working on it

- Mission tests leave their mission open: start the game again before `looks`, `same_picture` or `death`.
- A test run that is stopped goes on in the background: look for it before the next one, two runs in one game spoil each other.
- `*coop-player*` 1 may be gone after a test: ask `(coop-player-target 1)` for #f before using it, or the game ends.

- `workers/setup-jak3.sh` in the project's scratch folder makes a new workspace ready (game, compiler and data as reflinks).
- `scripts/splitscreen/jak3_test.py`, `JAK3_TEST_INSTANCE` 8 to 11, one test game at a time, never beside a build.
- The extractor empties `iso_data/jak3` first, its tracked `.gitignore` too: `git checkout -- iso_data/jak3/.gitignore` afterwards.
- Issue branches come off `jak3-coop` and pull requests go into it. Merges only when the owner says so.
