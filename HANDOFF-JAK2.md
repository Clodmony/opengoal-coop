# Handoff: Jak 2

The session note for Jak 2 co-op, on `jak2-coop`. Read it first when you work on Jak 2 and rewrite it at the end of
every session. Jak 1, the release, the shared tools and the general lessons are in `HANDOFF.md` on `jak1-coop`; the
copy of that file on this branch is old. Design, results and known gaps: `docs/splitscreen/JAK2.md`.

Last updated 2027-01-01 (the ways and fights the scripts had skipped, shadow crash and stuck speech merged).

## State

- Free roam (#202 to #207) and the night run (#224, which holds #208 to #223, #225 and #226) are merged: own gun,
  hoverboard, ammo and dark eco, traffic around both players, mission rules, bosses, lifts and air locks, races for
  both players, friendly fire, controller swap.
- Co-op from the main menu and the "Co-op" mark in the save list are merged (#229). Jak 1 uses the same header number (15)
  and texts. A new game was started from the menu up to the first free moment in the prison, both can move.
- Checks on the merged version: the whole `jak2_test.py` list (one mistake found and fixed, the parts that use that code
  run again), all 64 story missions start with two players. `city-escort-kid` restarts as a whole and
  `fortress-save-friends` has no task manager at its start point, both as with one player.
- Nobody has played a mission by hand. Not tested: real controllers, the opening scenes watched in full, hero
  mode, a whole race ridden by hand, Errol's challenge to its finish, friendly fire during missions, Windows.
- Two crashes of test games on 2026-12-29 (09:51, 09:56) are unexplained; none in the full test after them.
- Menus are placed in player 1's view (#231); their frame was off to the side when player 2 stood nearer to the camera.
- The package in the tools checkout, `builds/jak2-coop.tar.gz`, is a static build of `9f6a1aa16`: everything merged here.
  It was installed as the launcher does and started; a new co-op game began from its menu and both players walked. `builds/jak2-city-save/` is a save in the city, to skip the prologue.
- The list of touching things holds two players' worth (#236, a precaution: no overflow was seen in Jak 2), and
  `all-types.gc` matches the co-op types again.
- The test pads live inside the test game (#238), so no other program sees them: never use `vpad.py` for Jak 2.
  The whole list passed on #238 without #236 (302 checks), then the related tests on both together (103 checks).
  Unexplained, each seen once before that: player 1's camera moved 0.7 m while player 2 turned theirs; a test game closed
  by itself during `menu`; player 2 had 32 dark eco, not 30.
- Both players can use Dark Jak's lightning at once, and the vehicle queue counts to its 128 places (#239).
- Two pads of the same model both work in the main menu, the one connected first is player 1; pads plugged in again while
  co-op is off work when it is turned on (#241). That C++ is shared with Jak 1, which has not taken it over yet.
  #239 and #241 were tested together (116 checks). Test games have their own HOME.
- Player 2 alone reaches the five mission goals that still counted one player (#242), a dark eco pill goes to the player who can
  take it (#243), and the dive bomb slows only the diving player (#244). Not seen on a real enemy yet.
- Each player's camera settings stay with their own camera (#246): the board, giant Dark Jak, the red gun, vehicles, fixed cameras of
  regions. The whole list passed 354 of 355 checks; player 2's ground pound did not shake pad 2 once, then passed 16 times, cause not
  known. `atoll-start` has an attacker that hits a player every 2 s in a new game: tests there need `jak2_missions.protect()`.
- Each Jak keeps his own Dark Jak skin in both views (#247, C++ renderer). Not tested:
  the transformation in motion, giant Dark Jak's skin, cutscenes, frame time, Jak 1 and Jak 3 with this renderer.
- Each Jak and Daxter has his own eyes (#250, C++ renderer too). Whole list 359 of 360 checks.
- Merged on 2026-12-31: steady `moves` test (#251), the passenger's pose (#252), a prompt for each player's own car (#254), the harbor
  race (`city-burning-bush-race-port`) no longer crashes at its start with co-op on (#255), crowded places and street danger count
  both players (#256), people walk around player 2 and jump shots lock on in crowds (#258). The whole list passed on the first
  five together (403 checks); the tests around #258 ran on all six.
- Six test games crashed on 2026-12-31, all from test scripts: keep processes by handle, never by address or ppointer.
- The last three story missions, the final boss and the ending were taken to the end by script with two players (#271; the
  boss's health was lowered and other shortcuts used). Fixed: the boss's health bar shows in both views, the credits use the
  whole screen, a player who was dead at the last hit gets the end camera. The whole list passed (415 checks). Not tested: the way
  through the nest with its enemies, the whole credits again after the fix.
- The first 14 story missions, `fortress-escape` to `forest-scouts`, were taken to their ends by script with two players and shortcuts
  (#275, #281). The whole list passed (426 checks, in two parts because of a test tool bug, fixed in #281).
- The other story missions, `city-escort-kid` to `consite-find-baron`, were taken to their ends the same way (#283, #285, #290).
- A crash when the controller list is rebuilt (co-op turned off, a pad plugged in or out) while the game reads it is fixed (#291, C++
  shared with Jak 1 and 3; Jak 1 has taken it over).
- The whole list on the merged version: 441 of 446 checks. The five that failed were mistakes of three tests (`rumble` and `moves` press
  too early in the jump, `air_aim` measures before two guards are there); corrected, they passed 8, 5 and 8 repeats. The corrections, and
  one for the skin picture check in `moves`, go in with the branch `Clodmony/j2-gaps`.
- Merged on 2027-01-01: own prompts for each player, won stadium races and jetboard runs end properly, test gaps (#296); a full shadow
  buffer no longer closes the game (#297, C++ shared with Jak 3); the ways and fights the mission scripts had skipped, parts 1 to 4
  (#298, #300, #301, #307); a stuck speech line no longer silences the others (#305, C++). The whole list passed on exactly this
  version, 474 of 474 checks. Not won or managed by script: `city-port-run` (14 of 16 cargos), the second half of the chase in
  `tomb-poles`, the whole drive of `city-escort-kid` with player 2 driving.
- In work on `Clodmony/j2-story`: every story scene played unskipped, in story order, and whether each mission opens the next.
- Coverage of the 64 story missions: all start with two players and have a test of at least some part of them; none was played from
  start to finish by two people.

## Owner decisions

- Free roam before missions. Separate and shared vehicles. A distance limit (150 m).
- A dead player respawns; a mission fails when both are dead. Everything is shared but ammo and dark eco.
- One player waits while the other is in a mech, a turret or a section for one.
- Friendly fire as in Jak 1: on by default, a switch in the menu.
- Both players race.
- Saves (2026-12-29, both games): one save list for playing alone and together, no `saves/coop`; co-op starts from the
  main menu; drop in and out, the game goes on in the same slot; a save played together shows a small co-op mark.

## Next

1. The owner plays the package. Fix what that finds.
2. Review and merge `Clodmony/j2-story`.
3. Starting `title-start` from the compiler while the title menu is already up ends the game, also in older versions. Not
   seen in play.
4. Later, small: Dark Jak's lightning slows the world for both, a hint of who is player 1 and 2.

## Working on it

- `scripts/splitscreen/jak2_test.py` (its docstring says how), `JAK2_TEST_INSTANCE` 4 to 7, one game per folder.
  `solo` first after a boot, `title` and `saves` last, `lift` before `mission_rules`. `jak2_missions.py sweep` for the missions.
- Never run a build beside a test: at a load above 30 presses get lost and `moves` failed 12 checks; without the build it passed.
- Boot one test game alone after a change or in a fresh workspace: two compilers writing the same `out/` break level files.
- Per change only the tests that belong to it; the whole list once, on the combined version.
- A game with its compiler takes 4 GB and more, and the compiler grows with every build: `quit` after each round. After
  a change to a level file boot fresh: a swapped traffic file broke driving in a running game.
- After a type change run `build/goalc-test --gtest_filter='Jak2TypeConsistency.TypeConsistency'` (15 s) and update
  `decompiler/config/jak2/all-types.gc` with it.
- The coordinator plans, reviews and merges; workers write the code, each task with the model the owner's table names.
- Codex runs in a sandbox without network, GPU or virtual pads: it writes code, Claude compiles, tests and commits.
- Issue branches come off `jak2-coop` and pull requests go into it. Merges only when the owner says so, locally with
  `git merge --no-ff`. The push guard sees nothing in a clean merge and blocks it: push it with a commit after it.
