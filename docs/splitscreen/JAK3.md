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
| Drawing buffer used, of 5120 KB per frame | 275 / 640 KB | 345 / 729 KB | 263 / 634 KB |
| Game code per frame (rough) | 1.2 / 1.6 ms | 1.1 / 1.5 ms | 1.0 / 1.3 ms |

The original's drawing buffer has 1280 KB. Two views need more in places (1670 KB after both died in `forest-kill-plants`), and what is over was
written into the memory behind it and crashed the game. It is now four times as large, as in Jak 2 (`DMA_BUFFER_GLOBAL_SIZE` in `display.gc`), with
co-op off too. The two buffers take 7.5 MB more.

Player 2 costs 495 KB of global memory once; about 5.5 MB stay free. Both views run at 60 fps in all four places on the test computer; a weak
graphics card was not tried.

## Camera settings and time freeze

**Camera settings** are merged once per view, as in Jak 2 (`coop-camera-setting?`, `*coop-p2-cam-current*`; Jak 3 also reads the target values,
so player 2 has `*coop-p2-cam-target*`). A view gets the settings of the world and of its own target, camera and vehicle; both riders of a
vehicle share its settings, a turret's go to its rider. Timed settings (`persist-with-delay`) carry the player or the vehicle in their key
(`coop-own-key`), so two cars can start at once. Test: `cameras`.

**Light Jak's time freeze** slows the clocks of the world and the background to 5 %. Players, Daxter, guns, shots and hoverboards run on
`target-clock` at 90 %, for both players; the original already does that. Both views show the picture effect. With two freezes the stronger one
counts, and when one ends (time, death, co-op off) the other goes on; the last one sets everything back. The warp mesh stands in front of one
camera, so it is moved for each view (`coop-pose-freeze-screen`). Test: `freeze`.

## Death, respawn and distance limit

As in Jak 2: a player who dies while the other plays on comes back beside them, and nothing is reset. When both are dead, or a mission
fails, both start again at the checkpoint, once. `start` brings player 2 along (`coop-start-player2`). Beyond 150 m (`COOP_MAX_DISTANCE`)
player 2 comes back beside player 1 (`coop-leash-loop`), not while paused, in a scene, dead or held.

- The desert has ground for 500 m and more, the city for about 180 to 250 m. Beside a part that is not loaded yet it can be missing from
  57 m on; player 2 swims there.
- A new player takes the clothes of the partner and waits for no load. `external-art-buffer update` hands a load whose owner is gone to
  the player who wants the same file; without co-op a second `start` during that load still hangs, as in the original.
- Regions are off until player 1's new target has its place, else its first position crosses some and moves the checkpoint.
- The sea's tentacle gives the moves back after a kill. If both swim, its kill restarts both.
- The title screen ends co-op.

Tests: `death`, `death_desert`, `distance`, `places`, `hud_deaths`.

## Menu, saves and friendly fire

- **Main menu.** Local co-op leads to New Game and Load Game; going back to the first page cancels the choice. Player 2 joins at the first
  moment without a scene. In the pause menu, Options > Game Options > Miscellaneous has Local co-op, Swap controllers and Co-op: friendly
  fire. The last choice counts when the menu closes (`coop-menu-choose`). The title's options have none of these. Tests: `title`, `options`, `swap`.
- **Saves.** One list for both; a game played together keeps a small "Co-op" there, also after it is played alone. The mark is number 4 of
  `info-int32` in the save header (`COOP_SAVE_MARK`): the original neither writes nor reads it, so it is 0 in old saves. The version and
  size of the file stay. It holds player 1's ammo and eco; on loading, player 2 gets the same weapon and ammo and empty eco meters.
- **Friendly fire** (`coop-friendly-fire?`, on by default) costs a normal hit, with shove and invulnerability. Jak 3 uses all 32 bits of
  `collide-spec`, so the partner is not in the collision masks: attacks compare their spheres with the partner's three body spheres
  (`coop-contact-update`), shots test the way they travelled in a frame (`coop-shot-hit?`), blasts reach 10 m at most
  (`coop-blast-partner`), without looking for walls between. Turning into Dark or Light Jak does not hurt the
  partner. No aim at the partner; players walk through each other. Test: `friendly_fire`.

## Vehicles and turrets

A vehicle or turret belongs to the player who drives it: pad, camera, settings, rumble. Triangle at the partner's car gets a player into
its free passenger seat, triangle gets them out; when the driver leaves, both get out. Bikes, turtle, toad, fox and x-ride have no such seat.
The passenger fires the gun of a desert car and the driver doesn't. The guns of scorpion and rhino turn to where the passenger looks. Snake
and mirage fire forward and aim by themselves. Alone, the driver fires.

Each player can take their own copy of a car from the garage. `*vehicle-info*` has player 1's cars, `*coop-vehicle-info*` player 2's.
Missions ask for player 1's. Player 2's old copy goes when they take a new one.
A car player 1 took before player 2 joined counts as taken (`coop-taken`), so one waits for player 2.

Death: a passenger comes back into the seat. When the driver dies, both stand beside each other. When a car explodes or sinks with both, both
come back at the last dry ground, not at the checkpoint. Player 2 joins into the free seat of a car player 1 drives, or stands beside it.
In the desert the players may be 400 m apart while one of them drives, else 150 m. Player 2's car stops when they are brought back.
A car does not put out a passenger who is dead: a failed mission kills them in the same frame as the driver dies, and getting out would
cancel that death and the restart with it.

Tests: `cars`, `cars_city`, `cars_off`, `cars_join`, `cars_distance`, `cars_touch`, `garage`, `car_deaths`, `wrecks`, `turrets`.

## Crowds, traffic and guards

Traffic is simulated once. Street cells near either player or in either view are active, and people and cars come and go only where neither
looks (`coop-traffic-visible?`; the original lets 1 or 2 in 100 slip through, also alone). More than 40 m apart, each street keeps at least a
third of every pool (`coop-traffic-over-share?`); after an arrival it can take 20 seconds until both are filled. Both players hold cars and
people off the road (`coop-traffic-danger`). The city has one alarm, with a record of where each player was last seen; one player's death or
hiding does not end it for the other. The squads of the factions can choose either player. Test: `streets`; the alarm is not in it, the free
city has none.

## Using the world

- **Who acts.** Whoever presses triangle has the talk, totem, train or look-around, with their own controller and the prompt in their view, until
  it ends (`*coop-use*`, `coop-begin-use`, `coop-finish-use`). The other's controller can neither steer nor end it. Before that, an object
  runs as the player who presses, else as the nearest (`coop-world-player`). When player 2 leaves, their use is undone; when a scene removes what holds them (the train), they come back beside player 1 (`coop-left-held?`).
- **Lifts** hold the rider and a partner on the deck. A partner who stands on the same landing is taken along when it departs (`coop-elevator-board-partner`),
  one farther away is not. Below, the distance limit counts again: from the palace's foot player 2 comes back to player 1 at the top.
- **Regions** (scripts of places) run for player 2 in a second pass, without those that load levels, set checkpoints or change missions
  (`coop-region-shared?`): these stay with player 1.
- **Eco pills** fly to the partner within 8 m when the nearer player's meter is full.
- **Contact lists** hold 64 pairs of shapes and 128 of parts, twice the original, as in Jak 2. This moves types: compile everything anew.

Test: `use`.

## Races for two

- **Desert race** (`course-race.gc`, `race-manager.gc`): player 2 is a sixth racer in a copy of the car (`coop-race-copy-car`, second garage
  list), 7 m to the right of the grid. `race-info` keeps its five entries, only the runtime `race-state` has the sixth
  (`*coop-race-second*`), so `init-racers!` is never called for it. The first player over the line ends the race; the result is their place.
- **Out of the race** (`coop-race-update`): dead, out of the car, off the track or over the exit plane. The other one races on and carries
  the partner along (`coop-race-follow`). Both out: the usual failure, once. The last one out can appear beside the partner just before it.
- **HUD:** both views draw the manager's pieces, each with its own lap and place; whoever is out sees the other's.
- **Artifact runs** (`artifact-race.gc`, `*coop-artifact*`): two cars, one set of artifacts, one clock. Either car can start the run and
  bring it home; the same car has to pass both door tests.
- **No distance limit** while the manager in `*coop-race-task*` lives: a player brought back beside the partner would lose their car.
- **One driver:** time trial and rally count one driver, the partner is free. In the leaper race the partner is held, because there is no
  second start that was tried.
- Tests: `races` (ends laps with the game's own method), `race_line` (drives over the line). Nobody has driven a whole race or gone through
  the real gate of an artifact run.

## Bosses and minigames

- **Who a boss attacks** (`coop-pin`, `*coop-attacks*`): the nearest living player when the attack begins, until it ends; the other one if
  that player dies. Swords, guns and tentacles follow their owner. Contact counts for whoever is touched (`coop-combatant?`), blasts for
  everybody in range (`with-coop-fighters`). Both views draw the boss's health (`coop-draw-hud`). One dead: the fight goes on as it is.
- **A minigame belongs to a life** (`*coop-game*`, `coop-begin-game`): the pad, view, HUD, hints (`coop-print-hint`) and score of the player
  who started it. It is lost when that player dies and never passes to the partner. The partner is free at the arcade machine and held at
  the shooting range (`coop-fight-solo?`).
- **Companions** keep their seat (`coop-claim-seat`, `coop-mission-seat?`): Jinx, the rescued wanderer, Sig in the Scorpion.
- **Rumble** goes to the pad of whoever is hit (`coop-victim-pad`).
- Tests: `fights` (mine boss), `machine`, `range`; the mine boss and Errol in the factory were fought to their end by two (`jak3_play.py`); of the final boss only the walker. Not tried: the machine in Spargus, the hoverboard
  challenge, companions getting in with two players around.

## Actors near two players

- `actors-update` (`entity.gc`): in co-op `all-visible?` is always `#t` once a level is there, and the original then stops all birth and
  death of actors. As in Jak 2 only `'loading` stops it. Levels without visibility data go by distance: near either player.
- A new target's camera starts at the partner's (`coop-camera-from-partner`). From the zero point every actor around was out of range and
  started anew, a boss lost its progress.

## Skin and eyes

- **Skin.** Dark Jak's five animated skin textures exist once. Player 1 sets them; player 2 sends the strength of his change with each draw
  (`pc-merc-draw-request`) and gets textures of his own when the two differ (`TextureAnimator::prepare_player2_skin`). Light Jak's glow, wings and
  shield belong to each player already.
- **Eyes.** Player 2's Jak and Daxter have two extra eye controls (`*coop-p2-eyes*`) and the free pairs 16 and 17, told apart by the inverted hash of
  the model's name. This needs a `gk` built with it. Everybody else keeps the original pair. Characters share pairs: each is drawn just before its
  model, so `update-eyes` puts the same eye pictures into both views' buckets (`coop-draw-eye-pair`), 2.3 KB per pair and view. Blinking moves on once per frame.
  `lookup eye failed` for 17813371018628842126 (`kleever-rider-lod0`, the course race) is the original's: with one player, too.
- **Darkening** while turning dark or charging is drawn per view (`coop-darkjak-fade`), not with the background colour both share.
- Test: `looks`, all mixes of normal, dark and light, each Jak seen from both views. `eyes`: nobody's are missing, in two scenes and three missions.

## Missions for two

- **Who a mission counts on** (`coop-mission-player`): the player in a section for one, else player 1, or player 2 while player 1 is
  dead alone. The task manager and the failure (`resetter`) run with that player's globals.
- **Death.** One dead: the mission goes on, its timer and distance display live on (they hang on the task manager in co-op). Both dead,
  or a failure for another reason: it starts again once, with both. The pilot of the ship above the factory (`h-warf`) never dies alone.
- **Failure and scenes** (`coop-hold-update`, every frame in `coop-leash-loop`): the partner is held and given back afterwards. If a scene
  has moved player 1 by more than 10 m, player 2 follows. `coop-left-held?` stays for the train.
- **Pads** (`coop-cpad-take?`): "Try again?", giving up and skipping a scene take either pad and clear only the one that pressed.
  Subtitles in a scene (Square) and the debug speed keys still read pad 1.
- **Sections for one** (`coop-in-solo?`): mech, tube, Daxter, glider, sled, torpedo, a leaper that may not be left, the ride on a bomb robot.
  The partner is hidden at the player's side, without collision, and beside them at the end. Dying there starts both again.
- **Regions** run in the context of the player who counts (`coop-region-player`).
- Tests: `mission_rules`, `scene_skip`, `one_player`, `mission_goals`, `mission_pickups`; every mission with the starter, see Testing.
- **No early start.** A change of levels or settings starts the managers of open missions. While the restart after a failure is on its way
  it does not (`coop-restart-coming?`): the held partner keeps the game running, and the mission would fail a second time.
- **Platforms.** Beside a player on a moving object (`coop-platform-at`) the partner gets a place of their own, no longer the same point: the
  arena began with both inside each other.
- **After a scene** player 2 keeps their car when both sit in one: player 1's rolls on through the scene of a won race. After a section for one both
  stand in one point until somebody walks (seen after the leaper race).
- **Bans on jump, duck, attack, board and guns** go to the player in whose turn they began; `apply-settings` lifts them for both. Before, the one on
  guns stayed with player 2 after Dark Jak: no gun in the lesson after the arena's first fight.
- **Minigames.** A restarted mission begins its game before its player has arrived; only who has been there can leave it (`there?`).

## Speech

- A line that cannot start yet no longer holds back the lines behind it (`CheckPlayList` in `game/overlord/jak3/streamlist.cpp`, the fault and the
  fix are Jak 2's). It happened with one player, too; two ask for more lines at once. Test: `speech`.

## Left out so far

- Mech, tube and leaper sections follow the rule for one player, but only Daxter, the glider and the bomb robot were tried.
- Sounds are heard from player 1. Scripted, sniper and minigame cameras have no owner.
- Marauders' cars and the catapult have not been looked at. There is one channel for prompts: two at once take turns.
- The leaper race is for one. Not tried: a whole race of three laps, a boss fought to the end, the arcade machine in Spargus, the hoverboard challenge.
- No mission was played from start to end with two.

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
- **Save header.** Number 15 (`info-int32`), the co-op mark of Jak 1 and 2, holds part of `features`. Jak 3's mark is number 4.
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

### Testing a mission

`scripts/splitscreen/jak3_missions.py list | start <task> | check <task> | sweep [task ...] [--solo]`, on top of `jak3_test.py` (`serve` and
`boot` first). It starts a mission as the debug menu does, kills one player, the other, both, closes the mission and looks for floods in the
log. Where nobody can be killed (turret, cockpit) the task manager is told to fail. The table with the drawing buffer's peak goes into
`build/jak3-test/<n>/missions.md` (`missions-solo.md`) after every mission; after a crash the game starts again by itself.
Run `--solo` in a freshly booted game.

### Playing a mission to its end

`scripts/splitscreen/jak3_play.py list | play <task> [--solo]`, on top of `jak3_test.py`. It starts a mission with two and meets its goals through
the game's own conditions: a player is put to the place, enemy or object, and their own pad attacks, drives or presses the button. Health and
ammunition stay full. No node is closed and no manager told to complete. A process in the game notes every node, scene (with its views) and
reward; then nodes, rewards, scenes, both players, pads, views and the log are checked. `<task>.trace` in the run folder has every look at the game.

- Hold players until the ground is loaded (`go_near`, `cars_near`); more than 150 m apart, player 2 comes back and loses a leaper.
- The arena's platform sinks every 15 s: stand on its boxes. After the throne the game holds player 1 until either player changes the gun.
- A gun looks for a target only while its player moves the stick: `point` pushes it towards the enemy, seen from the player's own camera.
- Two dead at once start the fight again: keep players on solid ground (`reach` of `fight`), a robot over a chasm takes both with it.
- In the races the players do not drive: `race` moves them along the line the makers drove; countdown, laps and finish are the game's.
