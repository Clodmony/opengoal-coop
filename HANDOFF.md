# Handoff

The session note for this fork. Read it first in a fresh session and rewrite
it at the end of every session (issue loop, last step). It lives in the
repository so it survives any worktree path and any tool; per-checkout agent
memory is not read by a session that starts in another worktree. State goes
here; stable recipes go into `docs/splitscreen/`; personal data and hardware
never.

This note is about Jak 1 and what both games share (tools, release, lessons). **Jak 2 has its own:**
`HANDOFF-JAK2.md` on `jak2-coop` (`git show origin/jak2-coop:HANDOFF-JAK2.md`). Rewrite the one of the
game you worked on.

Last updated 2027-01-01 (the whole story played in one save; two bugs from it fixed).

**v0.2.2 beta is public** (2027-01-01, from `02f45f2c3`). New since v0.2.1: zoomer respawn on the pad (#287); the game thread
locks to read the controller list (#292, C++); a prompt per player and each view's own vis file (#295); the oracle (#299, #304).

**Test notes:** `foliage-wind` needs an idle computer: skipped frames break its comparison; run it, and the frame times,
with no other game running (`pgrep -x gk`). Never start two verify runs in one worktree at once: both compile into `out/`.
The beach cannon takes the button only after it has slid the HUD away (`beach-cannon` is the short scenario for it).

The oracle answers player 2 with Mountain Pass loaded (#299). Half of #299 was wrong and is out again
(#304): the continue point's level must not win over player 2's own position, they stayed listed in
Sandover on the way to the beach (`autopilot-beach`, `-fights`, `-apart` check it).

**Whole story:** `campaign-chain` carried one co-op save from the title screen to the credits, nothing blocked it; repeated
with the fixes in two halves (see `TESTING.md`). Open: Sandover's orb cache sometimes gives one orb in time instead of 10
or more.

## Upstream sync (2026-12-28, #184)

- Upstream `b41d85cdb` (57 commits) merged on `coop/184-upstream-sync`; the fork's `master` pushed to
  the same commit. Conflicts as listed in the issue. One more fix: the split view resets its vis in
  upstream's new viewport table (`OpenGLRenderer.cpp`).
- `gk` now loads three ffmpeg libraries from its own folder: `package_mod.py`, the release's bundle
  scripts and the harness's `worktree-setup.sh` copy them.
- The static release build works locally in a container (see "Verify and build"): one build for the
  harness, the tests and a package other people can run.
- Verify: compat check ok, goalc-test 1693 of 1693, scenarios 1393 of 1408 checks. The 15 failures are
  in 7 scenarios; none was traced to the merge:
  - `snowy-mountain`: blue eco breaks a crate within 7.5 m and the walk passed `crate-975` at 7.6 m;
    `lava-tube`: the route dipped into the lava. Both scenarios corrected, both pass.
  - `sky-beach`, `autopilot-beach`: want a fresh game (the level slots depend on the scenario before);
    `volcanic-crater`: a retry that lands in lava; `death-dissolve`: cause unknown. All pass alone.
  - `rock-village`: flaky before the merge too (11 of 13 runs in October, the same two checks: the walk
    back to Fire Canyon, the gambler scene's load of Precursor Basin).
- Players extract their level data again (`TFRAG3_VERSION` 44); the launcher install does it.

Before it, the same day: an audit of all issues (closed #1, #7, #146, #153, #157; opened #183, #184).
Completeness (judgement): playable start to finish 80-90%, ready for a public release 55-70%. The
owner has played the first area in co-op by hand (said on 2026-12-30); the rest only by scripts. The Ponytail plugin is on for this project
(`.claude/settings.json`); the rules in AGENTS.md still apply in full, leave its webhook option empty.

Owner decisions:
- The goal is a public mod in this repository. Replace the public v0.1.1 (2026-10-11, far behind)
  after the owner's playtest. Label the Windows build untested (no tester). No macOS version for now (#196).
- Music, hints and checkpoints keep following player 1.
- #178: fix all three checks in one small PR.
- Saves, both games (2026-12-29): one save list for playing alone and together, no `saves/coop`; co-op starts
  from the main menu; either player drops in and out and the game goes on in the same slot; a save that was played
  together shows a small co-op mark, which blocks nothing. The co-op saves already made are copied over, never lost.
- Players extracting their level data again and shipping the ffmpeg libraries are fine (#184).
- #8: one controller worked as far as the owner remembers; the second controller is still open.
- 2026-12-30: v0.2.0 published as a public **beta** (Linux, Windows marked untested), without waiting for the playtest. Every
  release needs its own final OK (v0.2.2 had it on 2027-01-01). The mod was proposed to the
  Co-op Anything directory with the owner's OK: https://github.com/cranebeaker/coop-anything/issues/534. Jak 2 is worked on before the release, on
  `jak2-coop`; a Jak 1 problem found later goes first.
- Jak 2: in this repository on its own branch; its decisions are in its note.

## Campaign run (2026-10-17, step 2, coordinated)

One coordinator session started a fresh worker session per issue (Superset workspaces, one test
instance per stream) and merged each PR when its verify summary passed and the diff held up. All
merged into `jak1-coop`, in issue order within a stream:

| PR | Issue | Result |
| --- | --- | --- |
| #159 | #59 Citadel | citadel platforms ride both players (`citb-plat`, `coop-put-onto-platform`) |
| #160 | #54 Mountain Pass | no code change (docs) |
| #161 | #50 Rock Village | a cutscene's level load sets only the scene player's level pair (`coop-want-levels`) |
| #162 | #55 Volcanic Crater | no code change (docs) |
| #165 | crash triage | upstream exit segfault: `gl_exit()` before `SDL_Quit` (C++, `opengl.cpp`) |
| #166 | #51 Precursor Basin | dark eco plant, Gorge HUD event per player |
| #167 | #56 Spider Cave | launcher per player (`generic-obs`), dark crystals |
| #168 | #163 (scenario only) | `sky-beach` scenario, test 67; the black sky is not reproduced, #163 stays open |
| #169 | #164 Respawn camera | camera placed for the respawned player, 3 s invulnerability (`hit-invulnerable-timeout`) |
| #170 | #52 Lost Precursor City | sunken elevator, qbert platforms, tube, helix flood respawn (`coop-flood-at`) |
| #171 | #57 Snowy Mountain | snowballs: per-player hit cooldown |
| #172 | #60 Final boss | eco platforms, the sage's platform, a bomb nobody escaped knocks both out |
| #173 | #53 Boggy Swamp | no code change (docs) |
| #174 | #58 Lava Tube | player 2's view picks its own vis (own or adjacent level's, `coop-view-vis-choose`) |

Each area has a campaign scenario in the tools checkout (`demo/campaign/<area>.py`) and a TESTING.md
row (56-67). Tools README's campaign list names them all.

## Open pull requests

- None open. #310 (docs after v0.2.2, merged 2027-01-01).
- #287 (after a zoomer death near a pad the rider comes back on the pad, merged 2026-12-31): in v0.2.2.
- #284 (docs after v0.2.1, merged 2026-12-31).
- #269 (`coop/p2-camera-below-sea`, merged 2026-12-31): player 2's camera started 40 m overhead below sea level (Lost Precursor City), and the docs of
  three new autopilot walks (#180). **Changes game code** (two lines in `splitscreen.gc`): in v0.2.1.
- #245 (`coop/controller-fixes`, merged 2026-12-30): the shared pad fixes of Jak 2's #241 (two pads of one model each get a port; pads replugged with
  co-op off keep their player). **Changes C++**: `tip/` and the package have the new binaries. New scenario `pad-same-model`
  (2 of 4 checks fail on the old `gk`); 68 pad, menu and save checks, compat and goalc-test (1695) pass.
- #240 (`coop/11-package-findings`, merged 2026-12-30; #11: co-op mark in a new game's first save, P1/P2 labels make room for
  subtitles): changes game code, packaged with #245. Found by playing that package in a normal start
  (TESTING.md, result 21).
- #237 (`coop/180-autopilot-special`, merged 2026-12-30; #180 part 3: snakes, driller lurkers, bullies; #29: the touching list overflowed in the
  jungle, now 64 pairs; a crash after a restart or warp while a level was linking, `unload!` now clears `linking`):
  changes game code, packaged from `b2139364e` on 2026-12-30. Whole suite on its first commit:
  1572 of 1581 game checks; the failed scenarios passed when repeated on the second commit (107 of 107), as did compat
  and goalc-test (1694). `enters beach` missing from the game log (6 checks, `autopilot-beach` and `-apart`) was seen only in long
  runs, cause unknown; the check now prints what the log held.
- Harness: `verify.sh` now fails when the game crashed between two scenarios (a warm boot used to hide it), and a boot
  starts a new game when the debug heap (42 MB, filled by listener loads) has under 10 MB left: full, gk crashes in
  `ProcessListenerMessage` (probably #157 too, not proven).
- #235 (`coop/180-autopilot-areas`, merged 2026-12-29; #180: the autopilot on Misty Island and Geyser Rock; #163 checked again): docs only, no game code.
- #234 (`coop/180-autopilot-jungle`, merged 2026-12-29; #180: the autopilot walks Forbidden Jungle): docs only, no game code.
- #233 (`coop/180-autopilot-routes`, merged 2026-12-29; #180: the whole beach, players apart): docs only, no game code.
- #232 (`coop/180-autopilot-fights`, #180 part 2) was merged on 2026-12-29: docs, and `package_mod.py` names the title screen's "Local co-op"
  after packaging (Jak 2 takes that over). No game code.
- #230 (`coop/one-save-list`) was merged on 2026-12-29: one save list, the co-op mark
  (`*coop-played?*`, save `info-int32` 15, same as Jak 2), "Local co-op" > "New game" / "Load game", co-op saves
  of older versions copied into empty slots at the start (`mc_copy_coop_saves`; with full slots only a log
  line, the owner is fine with that). A copy of the owner's three co-op saves was tested; the real ones are copied when the owner
  first starts a new package.
- The whole suite on `cd21de5a8` (with #230), 100 scenarios: 1482 of 1494 checks, goalc-test 1694, compat ok.
  7 scenarios had failures, none traced to the game; all pass when rerun:
  - `translations`: still looked for the two texts #230 removed. `boggy-swamp` (failed twice): enemies killed
    both players at once, the checkpoint restart reloads the crates; the scenario refills their health now.
  - `mountain-pass`: a missed shot at the boulder, then in a rerun village2 stayed loaded after the scripted
    ride (it outruns the cameras; likely cause, not proven). Passes 2 of 2 after that.
  - `foliage-wind`: too few frames recorded, then 0.37 with a limit of 0.30 (a fault gives about 5); passes
    2 of 2 after that. `frame-time-walk`, `misty-island`, `sky-beach`: pass in a fresh game, cause not looked into.
- Building in the container with the worktree as working folder leaves a `.gitconfig` there: don't commit it.
- #189 (#178: swing poles, yeti slaves) and #190 (#183: launcher doors) were merged on 2026-12-28, tested
  together; #192 (#175) and #194 (#191) later that day.
- Orca took #189 for upstream's pull request of that number and pointed the branch at its author's
  repository; its project link is cleared. After opening a pull request check `git branch -vv`.
- 2026-12-28: the co-op branch `feature/jak1-local-splitscreen` is now `jak1-coop`. It, `jak2-coop`
  (since 2026-12-29) and `master` are protected on GitHub: no force push, no deletion; direct pushes still
  work (#187).
- #188 (Orca sets up new workspaces, Superset removed) was merged on 2026-12-28. Not yet seen in a
  workspace created by Orca itself: check for `setup: branch ...` in its first terminal.
- #185 (`coop/184-upstream-sync`, #184, the upstream merge) was merged on 2026-12-28.
- #186 (`coop/audit-fixes`, 12 fixes from a code audit, results in TESTING.md) was merged on 2026-12-28.
- macOS ARM: `goalc-test` crashed in `WithGameTests.Sort` (illegal instruction) on #186; cause unknown,
  the other five builds pass (#193).
- The Build workflow failed on the fork's `master`: the tests look for a folder named `jak-project` and
  the runner's is `opengoal-coop`. #186 finds the project by its marker files.

Later that day: #192 (#175: Daxter crash, gambler intro, idle animations end on the player's own stick)
and #194 (#191: a hanging partner no longer blocks the respawn) merged. Checked together first, all 97
scenarios: 1489 of 1502 checks, goalc-test 1694, compat ok. The failures:
- `mountain-pass`, `autopilot-beach`: mistakes in the scenarios and `route.py`, corrected; both pass.
- `streaming` (one slow frame): passes with no other game running, 3 of 3.
- `snowy-mountain`, `friendly-fire`, `death-dissolve`: pass when rerun, cause unknown.
- `sentinel-beach`, once: after the first scout fly the two players weren't both standing free for
  minutes. Not explained; 5 later runs pass. `sv_unheld` now prints the players' states when it happens.
#197 (#196: no macOS in the release workflow, dry runs from any branch) merged the same day. Its dry run
passed every job: Linux and Windows built, bundled and started, release put together, nothing published.
#198 (#177: the swamp gates stay up in single player too, docs only) and #199 (#195: player 2's first
spawn no longer waits while player 1 hangs) merged after it: 157 of 157 checks in 12 scenarios,
goalc-test 1694, compat ok; not the whole suite.
#201 (#200: player 2's camera no longer starts in the sage's hut or behind a wall; players appear
0.1 m above the ground, was 0.5 m) was merged after them: 22 more scenarios, 382 of 383 checks, goalc-test
1694, compat ok. The failure and one in a rerun are weak `snowy-mountain` checks, noted on #176. Not
tested: tight camera spots outside Sandover.
The whole suite on `81797d918`, 100 scenarios: 1503 of 1528 checks, goalc-test 1694, compat ok. The 14
scenarios with failures all passed when rerun (258 of 258):
- 20 checks read an empty game log: after a restart the last game's gamescope still wrote at its old
  offset, so the harness's read position was past the new lines. The log is opened for appending now.
- `sentinel-beach`: a player who swims is free too; the check only took standing. Corrected.
- `frame-time`: passes with no other game running.
- `friendly-fire` (flut flut attack, 2 of 8 runs) and `respawn-camera` (the waiting body moved 1 m,
  once in 10 runs): cause unknown.
#176 (weak checks) is closed; the causes were all in the harness.
New issues before that: #193 (macOS ARM test crash), #195 (player 2's first spawn while player 1 hangs).

The harness's games run hidden (headless gamescope); `SHOW_GAMES=1` or the file
`~/dev-scratch/jak-project/show-games` shows them. Orca may add a remote `pr-...` and point a branch at
it (it looks our pull request numbers up in the original project): check `git remote` and `git branch -vv`
after opening a pull request.

Merge style: locally as Claude,
`git merge --no-ff -m "Merge pull request #N from Clodmony/<branch> (AI-assisted)"`
on a detached HEAD at `origin/jak1-coop`, then
`git push origin HEAD:jak1-coop`. Only when the owner says so; never
`gh pr merge` (it authors the merge with the owner's account). `gh` without
`--repo Clodmony/opengoal-coop` queries upstream unless `gh repo set-default` was run in the clone.

## Next

1. **Reports on the v0.2.2 beta** (published 2027-01-01 from `02f45f2c3`): look at new issues first, Windows above all (#3).
   New in v0.2.1: player 2's camera overhead below sea level (#269), the crash when both die next to a closed eco
   door, and player 2 on foot when co-op starts while player 1 rides (#278; TESTING 75, 77, 78). New in v0.2.2: see the top of this note.
   The README's download badge counts all releases, which are Jak 1 only so far:
   split it per game when Jak 2 gets its first release.
2. **The owner plays the package** (no date) (`builds/jak1-coop.tar.gz` in the tools checkout, from `02f45f2c3`, the code of
   v0.2.2; its predecessor was played in a normal start on 2026-12-30, not through the launcher's own window; older
   packages in dated folders). One session can cover #163 (sky black? which view, time of day), #11 (non-debug
   build), #8 (two controllers: rumble, light, triggers), a player who gets stuck (place and time) and
   the #180 recording: Misc Options > "Co-op: record route" on, play Sentinel Beach from Sandover,
   alone is fine, then the game log.
3. Fix what the playtest finds, then build a new package.
4. #180: walking, following, fighting common enemies and players apart are done in the harness's `autopilot.gc`,
   on Sentinel Beach, in Forbidden Jungle, on Misty Island and Geyser Rock (scenarios `autopilot-beach`, `-fights`,
   `-west`, `-apart`, `-jungle`, `-misty`, `-geyser`), in Spider Cave, Lost Precursor City and the Citadel (`-cave`, `-sunken`, `-citadel`;
   the harness README says how it works). Next: routes in other areas (the owner's recording, or
   `demo/ground_route.py`: it measures the ground and finds a walk), then the rest of part 3: snakes, driller lurkers and bullies are done (`autopilot-snake`, `-driller`, `-bully`), and so are
   gnawers, puffers and quicksand lurkers (`autopilot-gnawer`, `-puffer`, `-quicksand`); so are
   all three bosses, the Dark Eco Plant, Klaww, and Gol and Maia (`autopilot-plant`, `-klaww`, `-klaww-p2`, `-finalboss`, `-finalboss-p2`). `autopilot-bully` was
   flaky (3 of 5) until the follower left out the path a hit throws the leader along (2026-12-31, then 10 of 10); after a fight
   the autopilot looks at most 30 m ahead for its next waypoint (`autopilot-sunken`, then 6 of 6). A recording goes through
   `demo/route.py <log> -o ...`. Develop with a scratch copy of `autopilot.gc`; after a change to its types
   `restart_compiler`, or the old code keeps running without a clear error.
   Boggy Swamp: no route yet. On foot from `swamp-start` only the west side is reachable, to about (283, -1923); rat
   nests never stop spawning, so a route stays 20 m away from them, and the mud hurts. From `village2-start` and
   `snow-start` only short walks are possible on foot.

Needs a person: #3 (Windows), #8. Not filed: player 2 counts as in Sandover (`enters village1`) for under a
second when wading on the beach near (-243, -1, -488), where the two levels' boxes overlap; it only picks their
endless-fall height, no effect seen; the sage's beach intro leaves Sandover's warp gate
hidden (single player too); the "record route" menu line hasn't been looked at in a screenshot.

## Verify and build

- The verify script and the in-game harness live outside the repository in
  `~/Documents/jak-coop-tools/coop-test-mcp` (its README: "Parallel sessions", "A worktree's
  binaries"): `COOP_TEST_INSTANCE=<n> demo/verify.sh [--tests] [--suite] <worktree> [scenario ...]`,
  run in the background; read only `run/verify/<stamp>-i<n>/summary.txt`. **Flags go before the
  worktree**: after it, `--tests` is read as a scenario name and nothing runs. It starts instance n's
  bridge for the worktree when none runs and stops it afterwards.
- `demo/selftest.py` (about 20 s, no game, instances 6 and 7): run after a change to the bridge or
  the campaign loader.
- A new worktree: `scripts/splitscreen/setup_worktree.sh` (Orca runs it, `orca.yaml`). It copies the
  binaries and game data from `~/dev-scratch/jak-project/tip/` through the harness's
  `demo/worktree-setup.sh <worktree> [<build>]`. `tip/build` is the static build of the commit in
  `tip/build/COMMIT` (`gk`, `goalc`, `goalc-test`, the ffmpeg libraries), `tip/src` the game data and a
  compiled `out/`. **Keep `tip/`**; after a merge that changes C++, copy the new binaries in and update
  `COMMIT`: the script warns when a branch's C++ differs.
- Static build like the release's (this distribution has no static OpenSSL): the Ubuntu 22.04 packages
  of `linux-build-clang.yaml` plus `lld` in a podman image, the worktree, the main checkout's `.git`
  (read-only) and the build folder mounted at their own paths, preset `Release-linux-clang-static`.
  About 4 minutes with 12 jobs. The binaries also run on the host.
- Level data for a worktree: the recipe in TESTING.md ("PAL"), 8 s; needed again after a
  `TFRAG3_VERSION` change. `verify.sh` compiles with the main checkout's old `goalc` unless
  `GOALC=<worktree>/build/goalc/goalc` is set.
- The whole suite in parallel: split the scenario names by their `COST` (`scenarios.py`) over four
  `verify.sh` runs on instances 2-5, `--tests` on instance 1. Not `--jobs`: its first worker is
  instance 0, the owner's own settings and port 8112. Four games plus compilers take about 12 GB.
- After a `kernel-defs.gc` change: `restart_compiler` before `build`. Engine (GAME.CGO) or level
  DGO changes need `boot fresh=True`: a warm boot keeps the old code and loaded levels.
- `goalc-test` leaves a SIGABRT core at exit in `--tests` runs while all tests pass (pre-existing).
- Playtest packages: `scripts/coop-mod/package_mod.py --bin-dir <build> --allow-dynamic --out-dir
  <tools>/builds` (needs `extractor` in the build folder). The newest package:
  `builds/jak1-coop.tar.gz`, a static build (no `--allow-dynamic`).
- Pushes: the owner's global push guard (pre-push) blocks Claude-Session links and secrets, and on
  public pushes runs a headless review. Never `--no-verify`. Its review text comes from `git log -p
  -- .`, which drops a clean `--no-ff` merge whose tree equals the branch's: the review then sees
  nothing and blocks. Push such a merge together with a following commit (e.g. the handoff). The
  review also refused once with no reason and passed on the retry.

## Worktrees and background processes

- Main checkout on `jak1-coop` (the owner's; its `build/` is old, don't copy
  binaries from it).
- Superset is no longer used (2026-12-28).
- A REPL call that crashes the game shows up as "Runtime is not responding", then every call as
  "Compilation generated code, but wasn't supposed to" (goalc lost the listener): `boot fresh=True`.
  Reading `(-> lev info ...)` of an inactive slot crashes the game.

## Lessons (harness)

Crash dumps (#49, #155, crash triage): `coredumpctl list`, gdb on the core: `r13` is the GOAL process,
`r15` the memory base; the function is the symbol whose value is the nearest below `rip - r15`
(names at `sym + 0x20000`). Read `g_ee_main_mem`, `SymbolTable2`, `LastSymbol` from the gk binary
whose build id the core lists (`eu-unstrip -n --core`), map return addresses on the stack to function
entries, and to object files through `g_coop_linked` (40-byte entries: std::string, base, size).
A crash at exit with a page-aligned rip and no native frames was the upstream exit segfault (#165).

Things that crash the game from the REPL: `coop-player-target 1` outside co-op (stale handle: use
`mcp-player-target`); reloading `splitscreen.gc` into a running game with `build <file>` (rebuild `mi`
and boot fresh instead); writing through a field that is still 0 (a player's
`racer` before the first mount: guard with `nonzero?`); walking `(-> l bsp level entity)` of a slot
that isn't `active`; `(go-process ogreboss ogreboss-die)` before clearing `(-> ogreboss boulder)`;
a REPL lambda as a process `trans-hook`; a REPL logger process with `'stack-no-clear` vectors in a
`let` around its loop (use `(new 'global ...)`). Never dereference an actor that may be gone.

Teleports and loads:
- The co-op loader ignores jumps over 10 m: glide in steps under 10 m wherever a boundary matters
  (city, caves, swamp). Boundaries without the `player` flag are crossed by the **camera**: only the
  `teleport` tool brings the camera along; `mcp-glide` leaves it behind. A Python one-off that parses
  `load-boundary-data.gc` lists the boundaries near an area in a minute.
- A level loaded but not displayed: a player put into it falls. Keep players frozen (sleep mask)
  until the level is `active` and displayed; Precursor Basin's village2 shows through short camera
  gates, so ride waypoints through them.
- A teleport doesn't move a held player, and doesn't end an edge grab or a swing pole hang (jump or
  press cross first). A player in an edge grab isn't "ready", so the partner's respawn waits forever.
- A long teleport past a checkpoint boundary leaves the continue point behind.
- In Mountain Pass and Lava Tube a zoomer off the ground and slow for 5 s blows up ("unstuck"); reset
  `(-> p racer unstuck-time)` before waking a frozen rider. Park riders on route points, not off the
  track (pits) or on lava.
- A harness `boot` puts village1 in slot 0; a game started from the title has it in slot 1
  (`sb_start` in `sky_beach.py` gets the owner's order). The harness runs 4:3 side by side; the owner
  plays top-bottom with the window's aspect.

Story state for a later continue point: close the earlier intros through `need-introduction`
(`RV_NEW_GAME`, `PB_INTROS`); tasks that need `real-complete` (flut flut pad, shortcut boulder vents)
don't get it from `close-specific-task!`. Levitator, village3 button: done reads `invalid`; use
`task-closed?`. Rock Village's warp gate exists only when all four levitator stages are closed.

Game behaviour worth knowing: yellow eco shots home in a 45° cone on the target's origin, square in
the air is a ground pound; steel crates need eco, zoomer, flut flut, explosions or a 30 m drop; a
cell born by a scene jumps before it lands (re-find the nearest cell); a cell born where a player
stands is taken at once (check the task); `mcp-kill-enemies-near` wants float arguments and also
kills battle controllers and nav-enemy bosses; idle players in Snowy, the city and on the beach are
killed within a minute (clear the spot first); the respawn rule's distances are horizontal.

Harness mechanics:
- A process or REPL redefinition a scenario starts outlives a warm boot into the next scenario:
  switch it off in a `try`/`finally`, guard counters with a `define-perm` flag, boot `fresh=True`
  after a probe that redefines a function.
- `(movie?)` drops for a moment between a spooled scene's parts; wait for the NPC to enter and leave
  `play-anim`. A cell camera can start and end between two bridge queries: watch it in-game.
- `game_log` hands out each new line once whatever the filter: read once, filter in Python. The
  bridge prints a repl_eval's output after its JSON line (`raw_decode`). `screenshot issue=debug`
  goes to `run/i<n>/shots` only. GOAL `format` takes at most six values.
- The test game runs above 60 fps: bound logger processes by game time, not frames.
- Develop a scenario in scratch with a small runner that imports `scenarios` and loads the file with
  importlib: the shared `demo/campaign/` is imported by every session, so a half-written file there
  breaks the others. A change to a shared harness file is a small finished commit of its own.
- A wait loop on `pgrep -f "[v]erify.sh"` never ended this session (it matched something of its own):
  run `verify.sh` itself as the background command and read the summary when it returns.
- `pkill -f`/`pgrep -f` with a pattern in the shell's own command line matches that shell: bracket a
  letter (`[r]un.py`) or wait on a pid. zsh doesn't split an unquoted `$S`. bash reads a script as it
  runs: never edit a script another session is running.
- A new field in a decompiled type fails goalc-test's type consistency (`all-types.gc` must match);
  the compat check wants `og:preserve-this` on every changed line of a decompiled file.
- Compare against the base with `git worktree add --detach <scratch>/base <sha>` plus
  `worktree-setup.sh` (a minute); compare with a `coop=False` boot before blaming co-op.

Running parallel workers (step 2): one Orca workspace and one test instance per stream, a
fixed TESTING.md row range per stream, merges one at a time in issue order (TESTING.md and
ARCHITECTURE.md conflicts were all "keep both"). Several test games plus compiles at once ran the
machine low on memory once and killed a worker mid-change: close finished workers' terminals.

## Cleanup

Done 2026-10-17 (owner approved): the 14 worker workspaces archived, `~/dev-scratch/jak-project/tip/`
and `streams/` removed, the extra packages removed. Left: `scratch/build-play`
(the mod installed in the launcher loads its libraries from it: delete only once the new package is
installed); the backup bundle in `~/Documents/jak-coop-backup/`; gk core dumps (systemd ages
them out); the test instances' run folders `run/i<n>/` in the tools checkout.
