# Jak 2 local co-op: proof of concept

Branch `jak2-coop`. The question: does Jak 1's co-op design carry over, in a level and in the city?
Written 2026-12-28 (AI-assisted). Co-op is started in the main menu, switched in the options menu, or with `(coop-start)` and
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
  the world (talking, warp gates, the mech) follow the nearest player.
- **Vehicles and turrets** run with the globals of the player who drives or rides them, else the nearest
  player. The partner gets into a free passenger seat with triangle and out again with triangle; when the
  driver leaves, both get out. `pilot-info` `passenger?` tells the two apart.
- **Death and respawn**: a player who dies while the other plays on (`coop-dies-alone?`) gets a new target in
  the state `target-coop-spawn`, which waits out of play until `coop-place-beside` finds a place: beside the
  other player's last safe ground (at most 8 m from them), else at their position while they stand on
  something. Nothing is reset. When both are dead, or a mission failed (`'bot`), the normal death runs once.
  `start` always makes player 1 at the continue point, and player 2 follows through the same state.
  `*coop-continue*` marks such a spawn for `init-target`.
- **Distance limit**: `coop-leash-loop` runs once per frame while co-op is on. When the players are more than
  `COOP_MAX_DISTANCE` (150 m) apart, or player 2 is gone, player 2 is spawned again through
  `target-coop-spawn`: into the free passenger seat if player 1 drives, else beside player 1 or on the ground
  below their vehicle. A vehicle player 2 drove stays behind. Nothing happens while paused, in a scene, while
  either is dead, spawning or grabbed, or until there is a place.
- **Hud**: each player's target owns its own health, dark eco symbol and gun pieces. Player 2's use the gui
  channels 92 to 94 and are drawn into the second group of buckets (`coop-draw-hud`). Map, gems, orbs,
  counters and timers exist once, in player 1's view.
- **Main menu**: Local co-op, then New Game or Load Game (page `title-coop`). `coop-menu-choose` remembers the choice and
  starts co-op as soon as player 1 is there and no scene runs; opening the main menu itself takes the choice back.
- **Options menu**: Start > Game Options > Miscellaneous > Local co-op, in the game only, to drop in and out. The last
  confirmed choice is carried out by the same function when the menu has closed. **Swap controllers** below it gives player 1's pad to player 2 and back;
  greyed out unless both players have one. It stays through unplugging while co-op is on, not across game starts.
- **Saves**: playing alone and together use the same slots. Auto-save goes on in its slot when co-op is switched. Co-op
  ends at the title. Player 1's ammo and dark eco are saved. A save that was played with co-op on shows a small "Co-op" in
  the save list, for good; it is a label and changes nothing. It is the last number of the save's header (`info-int32` 15,
  `coop` in `game-save` and `mc-file-info`), 1 or 0, the same in Jak 1; `*coop-played?*` holds it during the game.
  Test for menu and mark: `title` (it uses the first slot of the test game).

## What was tried

Two test pads inside the game (`vpad_inner.c`; no other program sees them), hidden test game, debug build, 1920x1080. `scripts/splitscreen/jak2_test.py` repeats the
checks (its docstring says how). A test press lasts 0.1 s: a menu repeats a d-pad held for 0.2 s of game time, so a longer
press can move two lines, and whether it does depends on the timing.
The game remembers a swap of the pads until it is closed, so each run resets the assignment after plugging its pads in.
The test game has its own HOME in `build/jak2-test/<instance>/home`: every start of the game writes a Discord shortcut there.

Two pads of the same model get a port each, and the one connected first is player 1. Pads that are unplugged and plugged in again
while co-op is off still belong to their players when it is turned on (the test pads can't be told apart, so which one gets which
player is not checked).

| Test | Result |
| --- | --- |
| Pumping Station, one view | each pad moves only its own player and camera |
| Pumping Station and slums, two views | complete pictures, 60 fps |
| Player 2 drives a bike, player 1 stands | 33 m driven, player 1 stays; gets off with triangle |
| Both on their own bike | works |
| Partner stands on the middle of a driven car | the driver keeps the controls |
| Riding one car together | in and out with triangle, the driver drives on; both get out when the driver leaves |
| Each player dies, by falling and by damage; both die | the other plays on; both dead: both at the checkpoint |
| Driver or passenger dies while both ride | they come back near each other, nothing is reset |
| Pause, unpause, stop, start again | one view while paused, player 2 gone after stopping |
| Players more than 150 m apart in the city | player 2 comes back beside player 1, or into their car |
| Health and gun hud | each half shows its own player's, hidden with one view |
| Local co-op in the options menu | starts and stops co-op when the menu closes |

Not tried: cutscenes, missions, fights, the gun, dark Jak, the hoverboard, drowning, lava,
a non-debug build, other hardware, two people.

## Night run, 2026-12-29

- **Gun and hoverboard**: player 2 has their own pool for the two processes, the game's has only two slots.
- **Ammo and dark eco** are each player's own: `gun-ammo` and `eco-pill-dark` of `*game-info*` are swapped with the
  player context, the rest is shared. Player 2 starts with a copy of player 1's ammo and no dark eco, also after
  loading. The save file has player 1's; `auto-save-command` always runs in player 1's context.
  A dark eco pill goes to the nearest player, or to the other one in range if the nearest is full or dead (test `pills`).
  Pills sucked in as they spawn still go to the nearest.
- **Missions**: a mission's processes run with player 1's globals, or player 2's while player 1 is dead alone
  (`coop-mission-player`). One dead: the mission goes on, its counters and timers move to the new target. Both dead, or
  a failure for another reason: it fails once and starts again with both. A scene always runs with player 1's globals.
  `coop-hold-update` holds the partner during a scene or a failure and gives them back; if the scene moved player 1,
  player 2 follows. Either pad skips a scene and answers "Try again?".
- **Lifts and grabs**: an elevator checks the player who stands on it (`coop-elevator-committed?`). On a gated or
  level-changing ride a free partner on the same landing comes aboard at departure. A world object that grabs a player
  runs with their globals until it lets go (`coop-note-grab`). Paired air locks, tubes, solo mech and Daxter sections
  and the flooded lock in the underport still need tests.
- **Sections for one player**: while one player is in a mech, turret, tube or plays Daxter, the other is held, hidden and
  carried along (`coop-hold-update`), and is beside them at the end. World objects, missions and regions run with that
  player. Dying in such a section starts both again.
- **Regions** run for both players (`coop-region-partner`). Player 2's pass skips scripts that load levels; an exit script
  waits while the other player is inside.
- **Region exits** that load, display or change sounds run in the first pass; other exits wait for the last player.
- **Escorts**: a bot is too far away only when both players are (`bot-check-too-far` asks for both). Hal belongs to the
  player nearest to his companions (`hal-follow-player`). `coop-either?` asks whether a check about `*target*` holds for
  either player. Ashelin's battle is lost when neither player is on the platform.
- **Cameras of switches and gates** are for the player the object grabbed (`coop-grabbed?`); the partner keeps view and control.
- **Camera regions** run for player 2's camera too, without the scripts that load. `scene-play` does nothing for player 2
  while the scene's level is not there; player 1 starts it.
- **Co-op on or off in the middle of something**: an object that holds player 1 stays theirs when co-op starts
  (`process-grab?` notes every grab, also without co-op). When co-op stops, player 2's minigame or talk ends
  (`coop-pin-view` marks it) and a gun course goes back to its start (`coop-player-gone`). Two deaths that end in the same
  frame start one restart. Test: `holds`. Known: a death on the slide of the fortress exit never ends, also without co-op.
- **Fixed cameras of regions** are for the player inside, each with their own. Exit scripts wait for the last player only in regions
  with an inside (spheres, volumes); a region of planes is left by the first one.
- **Actors**: with co-op all actors of a level exist; the PC port's list of exceptions needs a player within 60 m. Player 2
  has their own 16k pool too (Daxter and the mech).
- **Bosses and minigames**: `coop-pin self` ties a process and its children to the nearest player until the next `coop-pin`,
  `coop-unpin`, or that player's death, which hands it to the survivor. Bosses call it when an attack starts, minigames
  (with `coop-pin-view`) when they take the player. There is one pin. Test: `bosses`.
- **Camera settings** are merged once per camera (`*coop-p2-cam-current*` is player 2's). Each view gets the world's settings and
  those of its own target, camera and vehicle; both riders of a vehicle share its settings. So the hoverboard, giant Dark Jak, the
  red gun and a vehicle change only their player's view. Timed settings (`persist-with-delay`) have no process: `coop-own-key`
  puts the player into the key, for vehicles and regions. Turrets, minigames and grabs still use `coop-holds-camera?`. Test: `cameras`.
- **Friendly fire**: attacks, shots and blasts cost the partner a normal hit (2 health), push them 2 m away and leave them safe
  for the usual time. `coop-contact-update` (each frame) decides whether the players can hit each other and sets
  the collide-spec bits 27 (player 1) and 28 (player 2) on their bodies; attack spheres and shots (`coop-shot-spec`) look for the partner's.
  `coop-player-attack` is the hit, `coop-blast-partner` the blasts (10 m). The players still walk through each other, vehicles drive
  through them. Option "Co-op: friendly fire", on by default, in the settings file. Test: `friendly_fire`.
- **Races**: both players race. `*coop-race*` (`race-h.gc`) says which racer is whose; `coop-race-two?` is true while both
  have one. Player 2's is added by `coop-race-add` behind those of `race-info` while the race is idle (the ninth in the
  stadium, the third in the city). `coop-race-update` replaces the end of `active` for two racers: off-track death, who is
  out, each player's counters, and the end. The first player across the line ends the race: won in first place, else lost.
  A dead racer is held beside the partner; both out is a fail. In Errol's challenge each player has their own ring count.
  The race files are level code: nothing in `splitscreen.gc` may call them. Their data starts as zeros each time the level
  loads, and `handle->process` of 0 crashes the game (0 is not `#f`): set handles to `#f` right after the `define`.
  Tests: `races`, `race_first`, `race_early`, `city_missions`.
- **City missions**: a goal that a mission measures itself uses `coop-target-near` / `coop-pos-near` (the nearest living player,
  optionally one in a vehicle) instead of `*target*` / `target-pos`. For a passenger use `coop-ride-vehicle` and
  `coop-abandoned?`: `pilot` is 0, not `#f`, for a player who was never in a vehicle. Test: `city_missions`.
- **Double doors** (air locks) follow whoever leads; the partner is brought through before levels change. Test: `airlock`.
- **Passenger's seat**: the hint and the button share `coop-passenger-check`; the text is in the view of the one getting in.
  The passenger holds the middle riding pose with the hands on the thighs (arm IK targets relative to the seat in
  `target-pilot-post`); impacts, getting in and out and the gun use the driver's code. Test: `passenger`.
- **Danger in the street**: each player's drawn gun, shots and driving are a danger of their own, checked in that player's
  context, so people around either one flee and a shot past a guard raises the shared alarm. Test: `street_danger`.
- **Crowded places**: the collision hash holds 256 solid things. The market alone has more than 500 with co-op on, so they are
  ranked by the distance to the nearer living player. Before, player 2 far from player 1 walked through baskets there and
  could not break them. Test: `market`.
- **Steering**: people and guards in the street walk around both players: `add-all-spheres` adds the partner's sphere to each
  nav mesh. Test: `steer`.
- **Jump shots and direct aim**: the game gives up the whole lock-on search when something is behind the player. With co-op, where
  every actor is alive, that one is skipped instead (`find-nearest-focusable`), so aiming in a crowd locks on better than
  alone. Test: `air_aim`.
- **City traffic** updates once per frame. A cell stays active near either player or in either camera's normal range;
  new traffic appears outside both views only. More than 40 m apart, each street leaves part of each type to the
  other. Guards share the alarm and remember each player's last sighting (`traffic-guard-status`).
- **Vehicle prompts**: each player has their own `vehicle-hud-chooser`, and player 2's prompt does not wait for the game's one
  query channel, so both can be offered a vehicle at once. An empty vehicle offers itself to the nearer player only; a
  driven one offers its free seat within 4 m, once the driver sits. Test: `own_cars`.
- **Dark Jak**: each Jak keeps his own skin (hair, brows, face, fingers) in both views. `pc-merc-draw-request` sends player 2's morph
  with their model; when it differs from player 1's, Merc draws them with four textures of their own
  (`TextureAnimator::prepare_player2_skin`). This needs a `gk` built with it. `coop-darkjak-fade` darkens only the transforming
  player's view. Test: `moves` (reads the hair colour from pictures).
- **Eyes**: each Jak and Daxter keeps their own gaze, blinks and lids in both views, and only the dark Jak's eyes are black. Player 2
  uses the spare eye pairs 2 and 3 (`merc-eye-control-for`); `pc-merc-draw-request` marks their models so that Merc takes those
  pairs, also when the two skins match. Cutscenes keep their own slots. This needs a `gk` built with it. Test: `eyes`.
- Tried with both pads: four guns, Dark Jak (punch, dive bomb), hoverboard (ride, jump, grind); the partner is not hit.

**Testing a mission:** `scripts/splitscreen/jak2_missions.py` uses the game of `jak2_test.py`: `list` (tasks, nodes, levels,
continue points), `start <task>` (the debug menu's "play task", then co-op), `check <task>` (each player dies, both die, the
last node is closed by script), `sweep [task ...]` (none: all 64 main missions, about 35 s each). All 64 start with two
players. 36 of them have no task manager at their continue point, so for these the deaths only show that both come back.

**Playing alone:** `jak2_missions.py sweep --solo` runs the missions with co-op never started (into `missions-solo.md`; use a
freshly booted game). The test `coop_off` switches co-op on and off again at the start of five missions and plays on with one
player. `city-escort-kid`, `stadium-race-class2` and `fortress-save-friends` fail a check of the sweep, also alone. The race only
hangs when a player is killed in the first two seconds after a restart, before the countdown, which play can not do.

**Test order:** `solo` first after a boot, `saves` last, `lift` before `mission_rules`. That one leaves missions open which
load another version of the sewer shaft, so the lift is unloaded during the ride, also without co-op.

**Mission goals:** a goal to reach a point counts either player, in the city and outside (`coop-pos-near`, or `coop-either?` where the
nearest player is not the one who counts: leaving an area, or being ahead of a companion). Staying near someone needs one player,
being too far away needs both. Test: `goals`.

**The first missions:** `fortress-escape` to `atoll-battle` (seven missions) were taken to their ends with two players by script, with
shortcuts (test `first_missions`). The bridge and the falling platforms of the ruins tower return after 5 s, or a player who comes back
beside the partner could not cross any more (`coop-fallen-again`). The tank in the fortress dump dies only when no player is up on its
way. The 4 s without a player on Ashelin's platform count from the start of her battle. Not walked: the middle of `fortress-dump`, the
way to the valve in `atoll-water`, the way up in `atoll-battle`, and most enemies on the ways.

**The second group of missions:** `mountain-gear` to `forest-scouts` (seven missions) were taken to their ends with two players by script
(test `second_missions`). Messages about passes, guns and missions are drawn into both views (`coop-both-views`). A player who comes back
takes over the partner's `notify`, so a training goes on counting their tricks. A judged run on the hoverboard ends with 0 points when
its player dies, and the 150 m rule waits for its end. The guard turrets of `city-power` look for the nearest player all the time. The
platform between mountain and forest waits for a dead partner, takes both along and holds them. Not walked: some ways, most fights.

**The third group of missions:** `city-escort-kid` to `city-protect-water-slums` (eight missions) were taken to their ends with two players
by script with shortcuts (test `third_missions`). A mission's counters and timers are drawn into both views (`coop-hud-for-both?`); the score
of a minigame stays with the one who plays. People who talk start no scene while a failed mission starts again (`coop-restart-pending?`):
the held partner counts as someone to talk to, and player 1 would come back inside the scene. A camera for one player's move is a setting
with that player's target as its process. A lift goes to the partner when it has stood still for 4 s, except lifts whose ride loads levels.
The sewer stays drained when one player dies.

**The fourth group of missions:** `city-destroy-guard-vehicles` to `drill-mech` (eight missions) were taken to their ends with two players
by script with shortcuts (test `fourth_missions`). Level doors without a second door bring the partner through too when they unload the
level behind the first player: the fortress gates with `on-deactivate` and the drill's lift doors with `on-inside` (`coop-paired?`). The
stair block of the tomb starts again only when nobody is up there. The ban on weapons (`prevent-gun`) is for both players. Player 2's
camera jumps to them when a scene ends. Player 2 is offered no seat in the car of `city-escort-kid` (`*coop-full-car*`).
Not walked: some ways, most fights.

**The fifth group of missions:** `city-save-lurkers` to `consite-find-baron` (seven missions) were taken to their ends with two players by
script with shortcuts (test `fifth_missions`). A delivered lurker who finds no ground beside the car is asked again until they are out
(`coop-lurkers-out`). The castle's conveyor belts obey their switches in every room, not only where the last camera is. `under-mech` ends
when either player is outside the exit lock (`underb-master-post`), because region 832 is for player 1's camera only. `under-lift-4`
appears by horizontal distance (`entity.gc`): its place is the top of the shaft. In the drill's escape the level behind the door below
the second lift is also loaded when player 1 comes back there. Not walked: some ways, most fights.

**The story's end:** `nest-get-to-gun`, `nest-enter` and `nest-boss` were taken through to the credits with two players by script, with
shortcuts (test `finale`). Either player can press the switch, start the scene at the gun and enter the arena. The boss attacks the
nearest player and both can hit him. One who dies comes back beside the other and the boss keeps his stage and health; when both die the
fight starts again at stage 1, as alone. At his end both are held and see the same picture (`metalkor-coop-hold`, also for one who
was dead at the last hit). Not walked: the way through the nest with its enemies.

**A boss's health bar** is drawn into both views (`coop-draw-hud`): it runs with the attacked player and would jump between the views. A
minigame's stays in its player's view. The picture is not split while a scene's animation is on (`coop-scene-plays?`): the credits take
the `movie` setting away while the last scene goes on, so `(movie?)` alone is not enough.

**Shadows** (`Shadow2.cpp`): each view builds its own shadows and spotlight, with room for 49152 vertices and 49152 indices a buffer. A
bucket that does not fit, or fails a check, is not drawn for that view and frame, and the game's log says why (`no shadows for a view: ...`,
at most every 300 frames). Before, the game closed. Highest seen with two players: 25256 vertices. The one crash, while the ammo dump
loaded, was not reproduced and its cause is unknown.

**Collision contacts:** both players share one touching list. It holds 64 pairs of shapes and 128 primitive contacts, up from 32 and
64 (in Jak 1 the old size overflowed with two players and dropped attacks; not seen in Jak 2). When full it logs
`touching-list::get-shapes-entry() failed!` and drops the new touch.

**Dark Jak's lightning** hits its victims one after the other over many frames, from a list of 128. Each player has a list of their
own: with one list, a second player's lightning replaced the first one's victims (test `lightning`).

**Dark Jak's dive bomb:** when it hits an enemy, only the diving player's landing and blast go into slow motion. The partner, the enemies
and the vehicles keep their speed (alone, the whole world slows): both players share one clock, so the dive uses its own rate instead.

**Vehicle physics:** the queues of the city traffic and of races hold 128 vehicles each. A new one takes a dead one's place first and is
skipped when all 128 are alive. The city's traffic hash (253 places) was checked too: normal play stays far below it.

**Prompts** (talk, car, turret, mech, warp gate): each player gets their own, in their own view. The gui's `query` channel has one owner,
so player 2's prompts have theirs in `ambient.gc` (`coop-can-display-query?`), and the callers write through `coop-print-prompt`. Keep
that a function call: the view switch written out in a caller's loop overflowed its stack at `suspend`. Test `prompts` (car and burning
bush; turret, mech, warp gate and talking to a person were not played).

**The jetboard judge's runs after the training:** score and goal are in the runner's view, and a runner who dies ends the run. Test
`board_run`.

**Quitting a won race** (answer no) restarts both players; `coop-solo-player` does not count the partner of a just killed player as
racing alone. Test `races`.

**Skipped ways and fights, part 1** (test `ways_one`): in the first two groups of missions lifts, platforms, trap doors and fights with live
enemies were played by script.
- An enemy that does not notice its target looks at the nearer player (`enemy-method-129`).
- Level loads that player 2 passes while ahead are kept and done when player 1 is put beside them (`coop-missed-loads`).
- The gun buoy hunts the player who crossed its line.
- Enemies without a pose are not solid (`coop-sphere-valid?`): their spheres are NaN, and so was the position of a player who touched one.
- Not played: some platforms.

**Skipped ways and fights, part 2** (test `ways_two`): the same for most missions of the third and fourth group, `atoll-sig`, the drive of
`city-power` and the way through the forest in `forest-scouts`.
- A region line that only shows a wanted level works for player 2 too; one that only hides levels waits for the second player
  (`coop-display-script`, `coop-hide-now?`, list `*coop-hides*`). Lines that load a level or change the sound still run for player 1 only,
  so player 2 far ahead can still reach a level that is not loaded.
- A companion who falls faster than 100 m/s goes back to his spot (`common-post` of `bot`).

**Skipped ways and fights, part 3** (test `ways_three`): the nest with its monsters, the castle's robot doors, the centipede's chase, the palace's
guards, the first walk of `city-escort-kid` and the rest of `atoll-sig`; each player died once at most kinds of blades, saws and traps.
- Nobody comes back onto something that rises faster than about 3 m/s (`coop-place-beside`): it is above them before they stand. They wait.
- Player 1 crossing a line that drops the level player 2 is in: player 2 falls, dies and comes back beside player 1 (tried in `fortress-dump`).
- Not played: the route of `under-mech`, `city-meet-brutter`, `city-destroy-guard-vehicles`, live enemies in `city-defend-stadium`, the drive of
  `city-save-lurkers`, the poles and the second half of the chase in `tomb-poles`. Played but not won by script: `city-port-run`, `city-stop-bomb-bots`.

**Skipped ways and fights, part 4** (test `ways_four`): the route of `under-mech`, the drives and fights in the city, the stadium, Ashelin's
second battle, belts, poles and plates were played by pad.
- Nobody starts to talk while a player is in a warp gate, and no gate starts while a scene begins (`coop-warping?`): each waited for the
  other for good.
- The driver of a mission's full car (`*coop-full-car*`) keeps the wheel: if that is player 2, the 150 m rule brings player 1. The drive of
  `city-escort-kid` was not played in one piece with player 2 driving.
- Both players get `level-deactivate`. One who plays an animation that lies in that level, e.g. on a swing pole, drops it and falls.
- Prompts at a mech, a turret, a warp gate and a person were played with both players at once.
- `city-port-run`: the 150 m rule is off while both players drive in the harbour (`coop-port-driver?`, `coop-port-run?`), so they can share
  the cargos. One who loses their vehicle farther away than that is brought to the partner, who keeps driving, as soon as there is
  ground. One who dies comes back beside them, over open water in the water below the vehicle (`coop-water-beside`). Not won by script:
  14 of 16 before this change, 12 with the work split.
- Not managed: the second half of the chase in `tomb-poles`, standing on a castle bridge while it turns.

**Speech stalls (sound overlord).** A line that cannot start yet no longer holds back the lines behind it: before, one
request whose stream never arrived, or could not start, used up every check of the play list. Such a request stays queued
until the game stops it; there is no expiry. Volume and pitch messages give their control slot back (before, up to 30 of
31 stayed taken; speech still played). Both also happened without co-op. That this caused the stall at Sig's waypoint 17
after a long session is likely, not proven.
To diagnose: `(list-sounds)` (debug menu: List Sounds) writes `[streams]` lines to the game log: the stream lists, the four
voices, control slots, buffers and pages. A voice with ready=1 running=0 paused=1 whose name is in `play` waits for its
start; look at the entries before it. **Not while the music changes: the game hangs** (older than co-op, debug menu only).
In scripts: `(if (not (check-busy *sound-loader-rpc*)) (list-sounds))`. Check: `jak2_test.py test speech`.

## Known gaps

- Other grabs than scenes (doors, lifts, talks) hold only the player they grab.
- In the cara and carb the passenger's side has its own handlebar, just above the passenger's hands.
- Dark Jak's lightning slows the world for both.
- Police vehicles shoot faster at both players while player 1 drives (every 3.2 s instead of 4.0 s), not while player 2 does.
- Player 2 comes back with full health at the distance limit, and on foot if they drove.
- Level loading follows player 1. Loading around player 2 too would take about 200 to 350 lines and is risky: the
  six `load-state` entries share a few heaps, and the traffic engine has room for two city grids.
- Precomputed visibility is off with co-op, everything loaded is drawn twice.
- A dead player's surroundings leave a full collision hash until they are back beside their partner.
