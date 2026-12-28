# Jak 2 local co-op: proof of concept

Branch `jak2-coop`. The question: does Jak 1's co-op design carry over, in a level and in the city?
Written 2026-12-28 (AI-assisted). There is no menu entry: co-op starts with `(coop-start)` and stops with
`(coop-stop)` in the REPL.

## How it works

The design is Jak 1's (see [ARCHITECTURE.md](ARCHITECTURE.md)); only the differences are listed here.

- **Player contexts** (`goal_src/jak2/pc/features/splitscreen.gc`): the player globals are swapped around
  each process run (`execute-process-tree`) and event (`send-event-function`). Jak 2's process mask has
  no free bits, so a process's player is found by walking up the process tree to a target or camera
  pool. World processes run with the nearest player's globals.
- **Two views**: on split-screen frames `display-frame-start` makes two contiguous groups of buckets
  (587 each, `calc-buf` was doubled for it). `coop-draw-player2-view` fills the second one after
  `*draw-hook*`, `coop-finish-player2-view` adds its texture uploads. The renderer counts the groups
  (`count_jak2_views`) and uses the same `dispatch_split_views` as Jak 1.
  A character counts as on screen if either player sees it. What advances once per frame (animated
  textures, lightning, death countdowns, shadow directions) advances in the first view that draws it.
- **Pads**: code that runs for a player reads `(coop-pad)` instead of pad 0, rumble included. Objects in
  the world (talking, warp gates, turrets, the mech) follow the nearest player.

## What was tried

Two virtual pads, hidden test game, debug build, 1920x1080. `scripts/splitscreen/jak2_test.py` repeats the
pads, views and bike checks (its docstring says how).

| Test | Result |
| --- | --- |
| Pumping Station, one view | each pad moves only its own player and camera |
| Pumping Station and slums, two views | complete pictures, 60 fps |
| Player 2 drives a bike, player 1 stands | 33 m driven, player 1 stays; gets off with triangle |
| Both on their own bike | works |
| Pause, unpause, stop, start again | one view while paused, player 2 gone after stopping |
| Players 281 m apart in the city | player 2's streets are drawn, but no traffic and no citizens near them |
| Players 670 m apart in the city | the area isn't loaded, player 2 is gone |

Not tried: cutscenes, missions, fights, the gun, dark Jak, the hoverboard, riding one vehicle together,
a non-debug build, other hardware, two people.

## Known gaps

- When player 2 dies, the whole session resets to the checkpoint, player 1 too, and co-op loses player 2
  (found by reading: `target-death-reset` ends in `stop`, which removes everyone called "target").
- Player 2 has no hud.
- Traffic, citizens and level loading follow player 1 (`traffic-engine.gc`, the cell update uses
  `math-camera-pos`). Two of the six level slots were free in the slums.
- Precomputed visibility is off with co-op, everything loaded is drawn twice.
- Missions, minigames and scenes still read only pad 1 (about 110 lines).
