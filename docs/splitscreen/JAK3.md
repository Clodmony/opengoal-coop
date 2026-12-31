# Jak 3 local co-op: findings and plan

Branch `jak3-coop`, made from `jak2-coop`. Written 2026-12-31 (AI-assisted). The proof of concept is
done: two players, two pads, two views. The design to carry over is Jak 2's: [JAK2.md](JAK2.md), which builds on [ARCHITECTURE.md](ARCHITECTURE.md).

## State of Jak 3 itself

- Extracted from the PAL disc image and compiled without errors (3505 targets, about a minute).
- One player walks in the palace, Spargus, the city and the desert (`jak3_test.py test walk`); pictures of the palace, the city and
  the desert are complete. Not tried: missions, vehicles, scenes, a long session.
- Upstream has open Jak 3 reports of crashes and hangs in missions (for example #4252, #4235, #4231, #4226) and of physics that change
  above 60 fps (#4331, #4196). Compare with one player before blaming co-op.

| Measured with one player, debug build | Palace | City | Desert |
| --- | --- | --- | --- |
| Free global memory | 13.8 MB | 13.8 MB | 13.8 MB |
| Drawing buffer used, of 1.25 MB | 21% | 21% | 20% |

## Two players: how it works

**Players.** `(coop-start)` and `(coop-stop)` in `goal_src/jak3/pc/features/splitscreen.gc`, with Jak 2's names and design: the player
globals are swapped around every process and event. New in the context: light eco, the weapon in hand, three gun globals, and
`*target-anim-control*`.

**Animations are streamed.** Only one of Jak's four sets (normal, hoverboard, dark, light) is loaded at a time and linked into the shared
art groups `jakb` and `daxter`. Player 2 has a buffer of their own (315 KB) and shallow copies of both groups: `coop-own-art` gives them
to player 2's processes, `coop-link-art` links their sets, `coop-sync-art` follows levels and scenes. New code that links art into a
master group has to call `coop-sync-art`.

**Views.** One simulation makes two groups of 586 buckets (`splitscreen-view.gc`); only the last has the end marker `#x24b`. The second
camera only draws. Player 1 decides which levels load. Colour filter, zoom blur and slow time are applied per view before the views are
put together, with the last frame read from the view's own part of the picture. Menus, scenes and films are one full view of player 1.
An effect must set its own blending: a view without HUD ends with additive sprites (slow time made player 2's view white).

**HUD.** Each target owns its health ring with both eco meters and its gun with ammo; `target-init!` makes them, and they go with the
target. The mech adds its own shield meter (not tried). Player 2's pieces use the gui channels 75 to 77 and are drawn into the second group
(`coop-draw-hud`); map, skull gems, orbs, counters, timers and mission texts stay in the first view. A half has 512 units across like the
whole picture, so everything drawn in one is scaled (`with-coop-hud-scale`). In a pause the 3D icons stand still, so they are posed again for
the wide view. L3 shows the HUD of its own player. Test: `hud`.

| Measured, one / two players, debug build | Palace | City | Desert |
| --- | --- | --- | --- |
| Drawing buffer used, of 1280 KB | 275 / 640 KB | 345 / 729 KB | 263 / 634 KB |
| Game code per frame (rough) | 1.2 / 1.6 ms | 1.1 / 1.5 ms | 1.0 / 1.3 ms |

Player 2 costs 495 KB of global memory once; 13.6 MB stay free. Both views run at 60 fps in all four places on the test computer; a weak
graphics card was not tried.

## Left out so far

- When player 2 dies they are gone until co-op is started again. When player 1 dies both go and player 1 comes back alone.
- The red gun, hoverboard or Dark Jak of one player also changes the other's camera.
- Light Jak's time freeze slows both players. Squads hunt player 1, sounds are heard from player 1.
- No rules for vehicles (their health and turbo displays too), turrets and held players. Crates, warp gates, talking and first person view read pad 0.
- The collision list still holds 32 shapes and 64 parts; Jak 2 went to 64 and 128.
- In water player 2 can appear exactly where player 1 is. The title screen does not end co-op.
- `start` while the last start still loads the clothes hangs: the loader waits for the old player. The game's own fault, seen in a test.

## Carries over from Jak 2

- **Player contexts.** `execute-process-tree` and `send-event-function` have the same shape and the player globals the same names.
  The process mask has no free bits either, so a process's player is found through the process tree.
- **Two views.** `display-frame-start`, the draw hook and `display-frame-finish` are built the same way, and the frame ends with the
  same marker that tells the renderer how many views there are.
- **Pads.** The C++ side (`pc-coop-...`) is registered for all games.

## Different in Jak 3

- **Bucket count.** The game makes 586 buckets, the renderer's `MAX_BUCKETS` is 587: its last one is the end marker. With two groups
  the marker comes only after the second, so the first must be drawn with 586. With the profile bars on, every bucket has a mark
  of its own; the end marker's number is `#x24b`.
- **Renderer.** `dispatch_buckets_jak3` has to work per view, as Jak 2's does. It also applies the colour filter, and Jak 3 has its own
  eye renderer, screen copies (`*blit-displays-work*`: pause menu, zoom blur, slow time) and a terrain renderer for the desert (`hfrag`).
- **Player state.** New per player: light eco, light Jak (`target-lightjak.gc`), invisibility, the shield, the air supply. The target's
  process is larger (`*target-dead-pool*` `#x16800`, the 8k pool `#x2800`), so player 2's pools need these sizes.
- **Vehicles have seats.** `rider-array`, `get-best-seat` and `put-rider-in-seat` hold up to four riders, and a player's `pilot-info` has a
  `seat-index` and `gun?`. The desert cars have a gun that turns.
- **Time freeze** of light Jak slows the entity, background and target clocks, which both players share.
- **Levels.** Ten level slots, against Jak 2's six. The desert loads its parts around the player as they drive.
- **Save header.** Number 15 (`info-int32`), the co-op mark of Jak 1 and 2, holds part of `features`. Number 4 looks unused.
- **Size.** `*target*` stands in 1833 lines, in Jak 2 1116 before co-op.

## Plan

1. **Proof of concept:** two players, two pads, two views, in a level, the city and the desert, with numbers for memory and frame time.
2. **Free roam:** death and respawn, distance limit, cars and their guns, weapons and eco powers, HUD, menu, saves, traffic.
3. **Missions:** mission rules, a sweep that starts every mission, bosses, races, sections for one player.

## Testing

`scripts/splitscreen/jak3_test.py` (its docstring says how) uses the tools of `jak2_test.py`: instances 8 to 11, ports from 8400 on,
pads inside the hidden game, a HOME of its own in `build/jak3-test/<instance>/`. `test solo views pads moves modes coop_off same_picture`
checks the proof of concept, `solo` first after a boot; `long` plays five minutes, `measure` prints the numbers. `same_picture` draws both
views from one camera and compares them. It photographs the hidden display (`screen`): the game's own picture is drawn into new buffers
and lacks the effects that mix in the last frame. Plug in both pads or none: a single pad goes to player 2.
