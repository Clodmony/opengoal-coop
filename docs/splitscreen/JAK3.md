# Jak 3 local co-op: findings and plan

Branch `jak3-coop`, made from `jak2-coop`. Written 2026-12-31 (AI-assisted). No co-op code for Jak 3 exists yet; this is what was
found out before starting. The design to carry over is Jak 2's: [JAK2.md](JAK2.md), which builds on [ARCHITECTURE.md](ARCHITECTURE.md).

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

Frame time and memory with two players are not measured yet.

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
pads inside the hidden game, a HOME of its own in `build/jak3-test/<instance>/`.
