#!/usr/bin/env python3
"""In-game test of Jak 3 local co-op: one hidden game with two test pads inside it (AI-assisted).

  JAK3_TEST_INSTANCE=<8-11> jak3_test.py serve &      compiler and game of this worktree, until `quit`
  jak3_test.py boot                                   compile what changed, (re)start the game, connect
  jak3_test.py eval '<goal form>' [seconds]           run one form, print its output
  jak3_test.py test [name ...]                        the checks (all without names); exit code 1 on a failure;
                                                      solo must be the first after boot, long takes 5 minutes (JAK3_LONG=seconds)
  jak3_test.py shot <out.png>                         a picture of the running game
  jak3_test.py quit

The tools are those of jak2_test.py, with Jak 3's own instances, ports and folder (build/jak3-test/<instance>/).
"""
import os, random, re, signal, sys, time

os.environ["JAK2_TEST_INSTANCE"] = "7"  # only to import it, everything of the instance is set below
import jak2_test as t  # noqa: E402
from jak2_test import NORMAL, Pad, check, dist, ev, kill, ports, press, settings, state, wait, wake  # noqa: E402

N = int(os.environ.get("JAK3_TEST_INSTANCE", "8"))
if N not in (8, 9, 10, 11):
    sys.exit("JAK3_TEST_INSTANCE must be 8 to 11")
t.GAME, t.N = "jak3", N
t.RUN = os.path.join(t.ROOT, f"build/jak3-test/{N}")
t.SOCK, t.PAD_CMDS = os.path.join(t.RUN, "sock"), os.path.join(t.RUN, "pads.cmds")
t.GK_PORT, t.GOALC_PORT, t.DEBUG_PORT = (8400 + 10 * (N - 8) + i for i in range(3))
t.PRODUCT = [0x0B20, 0x0B21, 0x0B22, 0x0B05][N - 8]

NUM = r"(-?\d+\.\d+)"


def player():
    """player 1's (state name, [x, y, z] in metres)"""
    m = re.search(r"@P (\S+) " + " ".join([NUM] * 3), ev("""(if *target* (format #t "@P ~A ~M ~M ~M~%"
      (-> *target* state name) (-> *target* control trans x) (-> *target* control trans y) (-> *target* control trans z)))"""))
    return (m[1], [float(v) for v in m.groups()[1:]]) if m else ("gone", [0.0] * 3)


def go(place):
    """Player 1 alone at a continue point."""
    # a start while the last one still loads the clothes hangs: the loader waits for the old player (the game's own fault)
    wait("player 1 ready", """(format #t "@R~A~%" (if (and *target* (!= (-> *target* state name) 'target-continue)) 'yes 'no))""", "@Ryes", 30)
    ev(f"""(begin (coop-stop) (set-master-mode 'game) (start 'play (get-continue-by-name *game-info* "{place}")) 0)""")
    time.sleep(1)
    wait(f"player 1 at {place}", '(format #t "@~A~%" (if *target* (-> *target* state name) #f))', "@target-stance", 60)
    time.sleep(0.5)


def standing(limit, *players):
    """The state as soon as these players stand, or after `limit` seconds."""
    end = time.monotonic() + limit
    while True:
        s = state()
        if all(s.get(p, ("",))[0] == "target-stance" for p in players) or time.monotonic() > end:
            return s
        time.sleep(0.1)


def both(place):
    """Both players fresh at a continue point."""
    go(place)
    ev("(begin (coop-start) 0)")
    return standing(8, 1, 2)


def friendly_fire(on):
    """Off in tests about one player's own moves: the two start next to each other."""
    ev(f"(begin (set! (-> *pc-settings* coop-friendly-fire?) {on}) 0)")


def arm():
    """All weapons, the hoverboard, Dark and Light Jak and full ammo. Counts from the next `go` on."""
    ev("""(let ((all (game-feature gun gun-red-1 gun-yellow-1 gun-blue-1 gun-dark-1 board sidekick darkjak lightjak lightjak-swoop)))
      (logior! (-> *game-info* debug-features) all) (logior! (-> *game-info* features) all)
      (set! (-> *game-info* gun-type) (pickup-type gun-yellow-1))
      (dotimes (i 4) (set! (-> *game-info* gun-ammo i) 50.0)) 0)""")


def own(field, player):
    """A player's own value of *game-info*, as a number"""
    return float(re.search(r"@O (-?[\d.]+)", ev(f"""(let ((prev (coop-switch-context {player - 1}))) (format #t "@O ~f~%" (-> *game-info* {field}))
      (coop-switch-context prev) 0)"""))[1])


def during(act, seconds=1.5):
    """{player: the states they go through} while act runs and `seconds` in all"""
    ev(f"""(process-spawn-function process (lambda :behavior process () (let ((old (new 'stack-no-clear 'array 'symbol 2))
        (start (-> *display* real-clock frame-counter))) (set! (-> old 0) #f) (set! (-> old 1) #f)
      (while (< (- (-> *display* real-clock frame-counter) start) (seconds {seconds}))
        (dotimes (i 2) (let ((p (coop-player-target i))) (when (and p (-> p state) (!= (-> old i) (-> p state name)))
          (set! (-> old i) (-> p state name)) (format #t "@W ~D ~A~%" (+ i 1) (-> p state name))))) (suspend))) (none)) :name "coop-watch")""")
    seen = len(t.log("goalc"))
    act()
    time.sleep(seconds)
    ev("0")  # the compiler prints the game's text with the next form
    found = re.findall(r"@W (\d) (\S+)", t.log("goalc")[max(0, seen - 400):])
    return {i: [n for p, n in found if p == str(i)] for i in (1, 2)}


def test_solo(pads):
    """Must be the first after boot: player 1 walks, dies and comes back in a game in which co-op was never on."""
    go("waspala-start")
    a = player()
    pads[0].stick("l", 0.0, 1.0)
    time.sleep(1.2)
    pads[0].neutral()
    b = player()
    check("co-op never on: player 1 walks", sum((p - q) ** 2 for p, q in zip(a[1], b[1])) > 1)
    ev("(begin (send-event *target* 'attack-invinc #f (static-attack-info ((id (new-attack-id)) (mode 'endlessfall)))) 0)")
    died = any("target-death" in player()[0] or time.sleep(0.1) for _ in range(20))
    end, back = time.monotonic() + 20, False
    while died and not back and time.monotonic() < end:
        time.sleep(0.3)
        back = player()[0] == "target-stance"
    check("co-op never on: player 1 dies and comes back", died and back, (died, back))
    check("co-op never on", "@#f 0 #f" in ev('(format #t "@~A ~D ~A~%" (-> *coop* active?) *coop-player* *player-context-for-process*)'))
    for p in pads:
        wake(p)
    got = sorted(ports(p) for p in pads)
    check("co-op never on: two pads of one model have a port each", got == [[1], [2]], got)


def test_pads(pads):
    """Each pad moves only its own player and turns only their own camera."""
    for place in ("waspala-start", "ctyslumb-start", "desert-start"):
        s = both(place)
        check(f"{place}: both players are there", len(s) == 2, s)
        for i, pad in enumerate(pads):
            me, other = i + 1, 2 - i
            for stick, xy, cols, what in (("l", (0.0, 1.0), (0, 3), "walks"), ("r", (1.0, 0.0), (3, 5), "camera turns")):
                time.sleep(0.4)
                a = state()
                pad.stick(stick, *xy)
                time.sleep(1)
                pad.neutral()
                time.sleep(0.4)
                b = state()
                mine, theirs = dist(a, b, me, *cols), dist(a, b, other, *cols)
                check(f"{place}, pad {me}: only player {me} {what}", mine > 1 and 0 <= theirs < 0.5, f"({mine:.1f} m, other {theirs:.1f} m)")


def test_moves(pads):
    """Each player jumps, punches, shoots and rides the hoverboard with their own pad, the other does nothing."""
    friendly_fire("#f")
    try:
        arm()
        both("waspala-start")
        for i, pad in enumerate(pads):
            me, other = i + 1, 2 - i
            for button, want in (("cross", "target-jump"), ("square", "target-running-attack"), ("circle", "target-attack")):
                standing(5, 1, 2)
                seen = during(lambda: press(pad, button), 1.2)
                check(f"pad {me}, {button}: only player {me} does {want}", want in seen[me] and seen[other] == ["target-stance"], seen)
            standing(5, 1, 2)
            ammo = [own("gun-ammo 0", p) for p in (me, other)]
            rumble = '(format #t "@B ~D ~D~%" (-> *cpad-list* cpads 0 buzz-time 1) (-> *cpad-list* cpads 1 buzz-time 1))'
            buzz = re.search(r"@B (-?\d+) (-?\d+)", ev(rumble)).groups()
            for _ in range(4):  # the first press takes the gun out
                press(pad, "r1")
                time.sleep(0.5)
            now = [own("gun-ammo 0", p) for p in (me, other)]
            buzz2 = re.search(r"@B (-?\d+) (-?\d+)", ev(rumble)).groups()
            check(f"pad {me}, r1: only player {me} shoots", now[0] < ammo[0] and now[1] == ammo[1], f"({ammo} -> {now})")
            check(f"only pad {me} shakes", buzz[i] != buzz2[i] and buzz[1 - i] == buzz2[1 - i], f"({buzz} -> {buzz2})")
            press(pad, "r2")
            time.sleep(1.5)
            # Jak's streamed animations: 0 normal, 1 hoverboard
            anims = ev("(dotimes (i 2) (let ((p (coop-player-target i))) (format #t \"@E ~D ~D~%\" (-> p ext-anim) (-> p pending-ext-anim))))")
            anims = re.findall(r"@E (-?\d+) (-?\d+)", anims)
            check(f"pad {me}, r2: only player {me} rides the hoverboard, each has their own animations",
                  anims[i] == ("1", "1") and anims[1 - i] == ("0", "0"), f"({anims}, {state()[me][0]})")
            press(pad, "r2")
            time.sleep(1)
    finally:
        friendly_fire("#t")


def usage():
    """(processes of the two players, free global memory, used by the process pool, drawing buffer used), bytes"""
    ev("(define *coop-count* 0)")
    ev("(begin " + " ".join(f"(iterate-process-tree {pool} (lambda ((p object)) (+! *coop-count* 1) #t) *null-kernel-context*)" for pool in
       ("*target-pool*", "*camera-pool*", "*coop-p2-target-pool*", "*coop-p2-camera-pool*")) + " 0)")
    out = ev("""(let ((buf (-> *display* frames (-> *display* last-screen) global-buf)))
      (format #t "@U ~D ~D ~D ~D~%" *coop-count* (&- (-> global top) (the-as uint (-> global current))) (memory-used *nk-dead-pool*)
      (&- (-> buf base) (the-as uint (-> buf data)))))""")
    return tuple(int(v) for v in re.search(r"@U (\d+) (\d+) (\d+) (\d+)", out).groups())


def test_coop_off(pads):
    """Start and stop three times: player 1 plays on, nothing of player 2 is left."""
    go("waspala-start")
    alone = usage()
    after = []
    for _ in range(3):
        ev("(begin (coop-start) 0)")
        s = standing(8, 1, 2)
        ev("(begin (coop-stop) 0)")
        time.sleep(0.5)
        after.append(usage())
        gone = 2 not in state()
        check("player 2 comes and goes", len(s) == 2 and gone, s)
    check("no process of player 2 is left", alone[0] > 3 and all(u[0] == alone[0] for u in after), [alone[0]] + [u[0] for u in after])
    check("free global memory stays after the first start", len({u[1] for u in after}) == 1, [alone[1]] + [u[1] for u in after])
    a = player()
    pads[0].stick("l", 0.0, 1.0)
    time.sleep(1)
    pads[0].neutral()
    b = player()
    check("player 1 plays on", sum((p - q) ** 2 for p, q in zip(a[1], b[1])) > 1 and b[0] != "gone", b[0])


def modes():
    """[the streamed animations of each player]: 0 normal, 1 hoverboard, 2 dark, 3 light"""
    out = ev("(dotimes (i 2) (let ((p (coop-player-target i))) (format #t \"@E ~D ~D~%\" (if p (-> p ext-anim) -9) i)))")
    return [int(v) for v in re.findall(r"@E (-?\d+) \d", out)]


def test_modes(pads):
    """The players are in different modes at once: each has the animations of their own mode, and keeps their own eco."""
    friendly_fire("#f")
    try:
        arm()
        for me, other in ((1, 2), (2, 1)):
            both("desert-start")  # dry ground: neither mode works in water
            for p, eco in ((1, "eco-pill-dark"), (1, "eco-pill-light"), (2, "eco-pill-dark"), (2, "eco-pill-light")):
                ev(f"(let ((prev (coop-switch-context {p - 1}))) (set! (-> *game-info* {eco}) 100.0) (coop-switch-context prev) 0)")
            press(pads[other - 1], "r2")
            ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'darkjak #f (darkjak-stage active)) 0)")
            time.sleep(3)
            got = modes()
            press(pads[me - 1], "square")  # an attack costs eco
            time.sleep(1)
            eco = [own("eco-pill-dark", p) for p in (me, other)]
            check(f"player {me} is Dark Jak, player {other} on the hoverboard", got == ([2, 1] if me == 1 else [1, 2]), got)
            check(f"only player {me} uses dark eco", eco[0] < 100 and eco[1] == 100, eco)
            ev(f"(begin (send-event (coop-player-target {me - 1}) 'end-mode 'darkjak) 0)")
            press(pads[other - 1], "r2")
            time.sleep(3)
            got = modes()
            check("both are back to normal", got == [0, 0], got)
            ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'lightjak #f (lightjak-stage ls2 swoop)) 0)")
            time.sleep(3)
            got = modes()
            for _ in range(3):  # each beat of the wings costs eco
                press(pads[me - 1], "cross")
                time.sleep(0.4)
            eco = [own("eco-pill-light", p) for p in (me, other)]
            check(f"player {me} is Light Jak, player {other} normal", got == ([3, 0] if me == 1 else [0, 3]), got)
            check(f"only player {me} uses light eco", eco[0] < 100 and eco[1] == 100, eco)
            ev(f"(begin (send-event (coop-player-target {me - 1}) 'end-mode 'lightjak) 0)")
            time.sleep(3)
        # stopped while player 2's animations are being loaded
        press(pads[1], "r2")
        time.sleep(0.05)
        ev("(begin (coop-stop) (coop-start) 0)")
        s = standing(8, 1, 2)
        time.sleep(1)
        check("co-op off and on while animations load", len(s) == 2 and modes() == [0, 0], (s, modes()))
    finally:
        friendly_fire("#t")


def apart(s):
    """Metres between the players, -1 if one is missing"""
    return dist({1: s[1]}, {1: s[2]}, 1) if len(s) == 2 else -1


def stand_again(limit, me):
    """The state as soon as player `me` has died and both stand, or after `limit` seconds. Also: what was seen while they were dead."""
    end, dying, shared = time.monotonic() + limit, "", []
    while time.monotonic() < end:
        s = state()
        name = s.get(me, ("gone",))[0]
        if "death" in name and not dying:
            dying, shared = name, settings()
        if dying and all(s.get(p, ("",))[0] == "target-stance" for p in (1, 2)):
            return s, dying, shared
        time.sleep(0.1)
    return state(), dying, shared


def deaths(pads, place):
    """One player's death leaves the other alone, both dead start again once."""
    checkpoint = both(place)
    time.sleep(1)
    count = usage()[0]
    for me, mode, way in ((2, "endlessfall", 1.0), (2, "generic", -1.0), (1, "endlessfall", 1.0), (1, "generic", -1.0)):
        other = 3 - me
        pads[other - 1].stick("l", 0.0, way)
        time.sleep(0.8)
        pads[other - 1].neutral()
        time.sleep(0.6)
        ev(f"(begin (target-timed-invulnerable (seconds 20) (coop-player-target {other - 1}) 1) 0)")
        a, before = state(), settings()
        kill(me, mode)
        b, dying, shared = stand_again(10, me)
        time.sleep(0.3)
        name = f"{place}, player {me} dies ({mode})"
        check(f"{name}: the world goes on meanwhile", dying and shared[0] == "#t" and shared[2:4] == ["cam-string", "0"], f"({dying} {shared})")
        check(f"{name}: the other stays, they come back beside them", 0 <= dist(a, b, other) < 0.5 and 0.5 < apart(b) < 3,
              f"(other moved {dist(a, b, other):.1f} m, {apart(b):.1f} m apart)")
        after = settings()
        check(f"{name}: settings back, no death counted", after == NORMAL + before[5:], f"({before[5:]} -> {after})")
    now = usage()[0]
    check(f"{place}: no process left behind", now == count, f"({count} -> {now})")
    out = ev('(format #t "@R ~A ~A~%" (-> *setting-control* user-current region-mode) (-> *game-info* current-continue name))')
    check(f"{place}: the checkpoint stays, regions are on", f'@R #t "{place}"' in out, out.split("@R")[-1].split("\n")[0])
    pads[0].stick("l", 0.0, 1.0)
    time.sleep(1)
    pads[0].neutral()
    for what, act in (("one after the other", lambda: (kill(1, "generic"), time.sleep(1), kill(2, "generic"))),
                      ("in the same frame", lambda: ev("""(dotimes (i 2) (send-event (coop-player-target i) 'attack-invinc #f
                        (static-attack-info ((id (new-attack-id)) (mode 'instant-death)))))"""))):
        before = settings()
        act()
        time.sleep(2)
        b = standing(15, 1, 2)
        time.sleep(0.5)
        after = settings()
        check(f"{place}, both die {what}: both at the checkpoint", 0 <= dist(checkpoint, b, 1) < 1 and 0.5 < apart(b) < 3,
              f"(player 1 {dist(checkpoint, b, 1):.1f} m from it, {apart(b):.1f} m apart)")
        check(f"{place}, both die {what}: one death, settings back", after == NORMAL + [str(int(before[5]) + 1)], f"({before[5]}: {after})")


def test_death(pads):
    """Deaths in the city, a failed mission, and a start called by something near player 2."""
    deaths(pads, "ctyslumb-start")
    before = settings()
    kill(1, "bot")
    time.sleep(1)
    s = state()
    check("mission failed: player 1 waits for its end", "death" in s.get(1, ("",))[0], s)
    ev("""(let ((r (new 'static 'resetter-spec :continue #f :reset-mode 'life :execute #f))) (send-event (coop-player-target 0) 'end-mode 'bot r) 0)""")
    time.sleep(2)
    b = standing(15, 1, 2)
    after = settings()
    check("mission failed: both start again, once", 0.5 < apart(b) < 3 and after == NORMAL + [str(int(before[5]) + 1)], f"({apart(b):.1f} m apart, {before[5]}: {after})")


def test_death_desert(pads):
    """Deaths in the desert."""
    deaths(pads, "desert-start")


def test_distance(_pads):
    """Beyond 150 m player 2 comes back beside player 1, not in a menu or a scene."""
    def move(player, x, z, y=None):
        """`x` and `z` metres from player 1, on the ground there, or at height y"""
        ev(f"""(let ((q (new 'static 'collide-query)) (c (-> (coop-player-target 0) control trans)) (v (new 'static 'vector :w 1.0)))
          (set-vector! (-> q start-pos) (+ (-> c x) (meters {x})) (+ (-> c y) (meters 80)) (+ (-> c z) (meters {z})) 1.0)
          (set-vector! (-> q move-dist) 0.0 (meters -160) 0.0 1.0) (coop-probe q (meters 0.3))
          (set-vector! v (-> q start-pos x) {f"(meters {y})" if y is not None else "(+ (-> q best-other-tri intersect y) (meters 0.5))"} (-> q start-pos z) 1.0)
          (move-to-point! (-> (coop-player-target {player - 1}) control) v) 0)""")

    def back(what, a=None, limit=4.0):
        end, s = time.monotonic() + limit, state()
        while not (0.5 < apart(s) < 3 and s[2][0] == "target-stance") and time.monotonic() < end:
            time.sleep(0.1)
            s = state()
        still = dist(a, s, 1) if a else 0
        check(what, 0.5 < apart(s) < 3 and s[2][0] == "target-stance" and 0 <= still < 1, f"({apart(s):.1f} m apart, player 1 moved {still:.1f} m)")

    def stays(what, seconds=1.5):
        time.sleep(seconds)
        s = state()
        check(what, apart(s) > 130, f"({apart(s):.1f} m apart, {s.get(2, ('gone',))[0]})")

    a = both("desert-start")
    move(2, 142, 0)
    stays("desert, 142 m apart: player 2 stays", 2)
    ev("(begin (set-master-mode 'pause) 0)")
    move(2, 170, 0)
    stays("170 m apart, paused: nobody is moved")
    ev("(begin (set-master-mode 'game) 0)")
    back("170 m apart: player 2 is brought back", a)
    ev("(begin (send-event (coop-player-target 0) 'change-mode 'grab #t) 0)")
    time.sleep(0.3)
    move(2, 170, 0)
    stays("player 1 in a scene: nobody is moved")
    ev("(begin (send-event (coop-player-target 0) 'end-mode 'grab) 0)")
    back("the scene is over: player 2 is brought back", a)
    ev("(begin (deactivate (coop-player-target 1)) 0)")
    back("player 2 is gone: comes back", a)
    for x in (300, 400):
        move(1, x, 0)
        time.sleep(0.2)
        back(f"player 1 jumps {x} m away: player 2 follows")
    a = both("ctyslumb-bbush-4")
    move(2, -3, -140, 1.0)  # water
    stays("city, 140 m apart: player 2 stays", 2)
    move(2, -5, -175, 1.0)
    back("city, 175 m apart: player 2 is brought back", a)


def test_places(pads):
    """Player 2 beside a swimming player 1, two starts in a row, and the end of co-op at the title."""
    both("ctyslumb-start")
    ev("""(begin (move-to-point! (-> (coop-player-target 0) control) (new 'static 'vector :x (meters 423.5) :y (meters 0) :z (meters -236) :w 1.0)) 0)""")
    time.sleep(2)
    s = state()
    check("player 1 swims", "swim" in s.get(1, ("",))[0], s.get(1))
    ev("(begin (deactivate (coop-player-target 1)) 0)")
    time.sleep(2)
    s = state()
    check("player 2 comes back beside player 1 in the water", 0.5 < apart(s) < 4 and "swim" in s[2][0], f"({apart(s):.1f} m apart, {s.get(2)})")
    # the second start comes while the clothes are loaded for the first one's player
    ev("""(let ((buf *target-geo-control*)) (unload-from-heap *anim-manager* (-> buf heap)) (unlink-shaders-in-heap *texture-page-dir* (-> buf heap))
      (set-pending-file buf (the-as string #f) -1 (the-as handle #f) 100000000.0) (update buf) (define *coop-second-start* #f)
      (start 'play (get-continue-by-name *game-info* "waspala-start"))
      (process-spawn-function process (lambda :behavior process ((buf external-art-buffer)) (suspend-for (seconds 10) (when (= (-> buf status) 'loading)
        (set! *coop-second-start* #t) (start 'play (get-continue-by-name *game-info* "desert-start")) (return #f))) (none)) buf) 0)""")
    time.sleep(3)
    s = standing(30, 1, 2)
    second = "@S #t" in ev('(format #t "@S ~A~%" *coop-second-start*)')
    check("a second start while the clothes load: both arrive", second and 0.5 < apart(s) < 3 and s[1][1][0] > 2200, (second, s))
    ev("""(begin (initialize! *game-info* 'game (the-as game-save #f) "title-start" (the-as resetter-spec #f)) 0)""")
    time.sleep(1.5)
    out = ev('(format #t "@T ~A ~A ~A~%" (-> *coop* active?) (coop-player-target 1) (process-by-name "coop-leash" *default-pool*))')
    check("the title ends co-op", "@T #f #f #f" in out, out)
    time.sleep(3)


def noise(text):
    """The kinds of error lines in a log, without their numbers"""
    return {re.sub(r"0x[0-9a-f]+|#x[0-9a-f]+|\d+", "N", re.sub(r"^\[[\d:]+\]", "", line)).strip()
            for line in text.splitlines() if re.search(r"error|fail|invalid|assert", line, re.I)}


def test_long(pads):
    """5 minutes (JAK3_LONG seconds) with both players moving, every 10 s one or both die and come back: no crash, no kind of
    error line that playing alone does not write."""
    seconds = int(os.environ.get("JAK3_LONG", "300"))
    places = ("waspala-start", "ctyslumb-start", "desert-start")
    arm()

    def play(limit, players):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            for p in pads[:players]:
                p.stick("l", random.uniform(-1, 1), random.uniform(-1, 1))
                p.stick("r", random.uniform(-1, 1), 0.0)
                press(p, random.choice(("cross", "square", "circle", "r1", "r2")))
            time.sleep(0.4)
        for p in pads[:players]:
            p.neutral()

    for place in places:  # what is normal with one player
        go(place)
        play(12, 1)
    known, size = noise(t.log("gk")), len(t.log("gk"))
    alive = lambda s: len(s) == 2 and not any("death" in v[0] or "spawn" in v[0] or "continue" in v[0] for v in s.values())
    died = {1: 0, 2: 0, 3: 0}
    for place in places:
        both(place)
        end = time.monotonic() + seconds / len(places)
        while time.monotonic() < end:
            play(min(10, max(1, end - time.monotonic())), 2)
            if "@UP" not in ev('(format #t "@UP~%")', 10):
                check(f"{place}: the game runs", False)
                return
            who, spawns = random.choice((1, 2, 3)), t.log("gk").count("[coop] player ")
            for p in (1, 2):
                if who & p:
                    kill(p, random.choice(("endlessfall", "generic")))
            seen, limit = {}, time.monotonic() + 15
            while not (alive(seen) and t.log("gk").count("[coop] player ") > spawns) and time.monotonic() < limit:
                time.sleep(0.3)
                seen = state()
            died[who] += 1
            if not alive(seen) or t.log("gk").count("[coop] player ") <= spawns:
                check(f"{place}: back after a death ({who}, 3 is both)", False, seen)
                both(place)
        check(f"{place}: the game runs", True)
    # the game's own, also alone: Jak's streamed animations are swapped in the frame that drew one of them (he is put on another first)
    new = {n for n in noise(t.log("gk")[size:]) - known if "anim-decomp: removing cache entry" not in n}
    check("no new kind of error line", not new, sorted(new) or f"(deaths of player 1, 2, both: {list(died.values())})")


WAITS = """(begin (define *coop-wait* (the-as uint 0)) (define *coop-frames* 0) (define *coop-syncv* syncv)
  (define *coop-sync-path* sync-path)
  (set! syncv (lambda ((a int)) (let* ((start (__read-ee-timer)) (r (*coop-syncv* a))) (+! *coop-wait* (- (__read-ee-timer) start))
    (+! *coop-frames* 1) r)))
  (set! sync-path (lambda ((a int) (b int)) (let* ((start (__read-ee-timer)) (r (*coop-sync-path* a b)))
    (+! *coop-wait* (- (__read-ee-timer) start)) r))) 0)"""


def frame_ms(samples=9):
    """Milliseconds of a frame in which the game's code does not wait for the picture: the middle one of some samples"""
    def sample():
        return [int(v) for v in re.search(r"@T (\d+) (\d+) (\d+)", ev(
            '(format #t "@T ~D ~D ~D~%" (__read-ee-timer) *coop-wait* *coop-frames*)')).groups()]
    found, a = [], sample()
    for _ in range(samples):
        time.sleep(0.6)
        b = sample()
        # a global holds 32 bits: the counter starts again every 14 s
        found.append(((b[0] - a[0]) - (b[1] - a[1]) % 2**32) / (b[2] - a[2]) / 300000)
        a = b
    return sorted(found)[samples // 2]


def test_measure(_pads):
    """Not a check: memory and frame time with one player and with two."""
    ev(WAITS)
    try:
        for place in ("waspala-start", "ctyslumb-start", "desert-start"):
            go(place)
            for who in ("one player", "two players"):
                if who == "two players":
                    ev("(begin (coop-start) 0)")
                    standing(8, 1, 2)
                time.sleep(2)
                u, ms = usage(), frame_ms()
                print(f"{place}, {who}: {u[1] / 1e6:.2f} MB global free, {u[2] / 1e6:.2f} MB process pool used, "
                      f"{u[3] / 1024:.0f} KB drawing buffer, {ms:.2f} ms game code per frame")
    finally:
        ev("(begin (set! syncv *coop-syncv*) (set! sync-path *coop-sync-path*) 0)")


def test_walk(pads):
    """Playing alone: pad 1 walks player 1 in two levels, the city and the desert."""
    for place in ("waspala-start", "wascitya-start", "ctyslumb-start", "desert-start"):
        go(place)
        a = player()
        pads[0].stick("l", 0.0, 1.0)
        time.sleep(1.2)
        pads[0].neutral()
        time.sleep(0.5)
        b = player()
        d = sum((p - q) ** 2 for p, q in zip(a[1], b[1])) ** 0.5
        check(f"{place}: player 1 walks", d > 1, f"({d:.1f} m, {a[0]} -> {b[0]})")


def test_views(_pads):
    """Two views in the four places, one view while paused and after co-op. Pictures go to the instance's folder."""
    views = '(format #t "@V ~D ~A ~A~%" (-> *coop* views) (if (coop-player-target 1) #t #f) (-> *display* dma-buffer-overflow))'
    frames = '(format #t "@T ~D ~D~%" (-> *display* real-clock integral-frame-counter) (-> *display* frames (-> *display* last-screen) global-buf base))'
    for place in ("waspala-start", "wascitya-start", "ctyslumb-start", "desert-start"):
        both(place)
        time.sleep(1)
        check(f"{place}: two views, no drawing buffer overflow", "@V 2 #t #f" in ev(views), ev(views))
        count = lambda: int(re.search(r"@T (\d+)", ev(frames))[1])  # noqa: E731
        a, start = count(), time.monotonic()
        time.sleep(3)
        fps = (count() - a) / (time.monotonic() - start)
        check(f"{place}: full speed", fps > 57, f"({fps:.1f} fps; other load on the computer lowers it)")
        t.shot(f"{t.RUN}/views-{place}.png")
    ev("(begin (set-master-mode 'pause) 0)")
    time.sleep(0.5)
    check("one view while paused", "@V 1 #t" in ev(views), ev(views))
    ev("(begin (set-master-mode 'game) 0)")
    time.sleep(0.5)
    check("two views again", "@V 2 #t" in ev(views), ev(views))
    ev("(begin (coop-stop) 0)")
    time.sleep(0.5)
    check("one view and no player 2 after co-op", "@V 1 #f" in ev(views), ev(views))


def screen(name):
    """The picture on the test game's hidden display. The game's own picture (t.shot) is drawn into new buffers, so
    the effects that mix in the last frame (zoom blur, slow time) are missing in it."""
    import glob, subprocess
    out = f"{t.RUN}/{name}.png"
    if os.path.exists(out):
        os.unlink(out)
    for env in glob.glob("/proc/[0-9]*/environ"):
        try:
            args = open(env.replace("environ", "cmdline")).read().split("\0")
            if args[0].endswith("build/game/gk") and str(t.GK_PORT) in args:
                display = re.search(r"GAMESCOPE_WAYLAND_DISPLAY=([^\0]+)", open(env).read())[1]
        except OSError:
            continue
    subprocess.run(["gamescopectl", "screenshot", out], env=dict(os.environ, GAMESCOPE_WAYLAND_DISPLAY=display),
                   stdout=subprocess.DEVNULL, timeout=10)
    for _ in range(30):
        time.sleep(0.1)
        if os.path.exists(out) and os.path.getsize(out) and open(out, "rb").read()[-8:-4] == b"IEND":
            return out
    sys.exit("FAIL screen: no picture")


def changed(a, b):
    """The part of the pixels that differ between two saved pictures"""
    from PIL import Image, ImageChops
    a, b = (Image.open(f"{t.RUN}/{n}.png").convert("RGB") for n in (a, b))
    return ImageChops.difference(a, b).convert("L").point(lambda x: 255 if x > 15 else 0).histogram()[255] / (a.width * a.height)


def halves(name):
    """The part of the picture's pixels in which the two views differ, without the map, the version text
    and the profile bars, which are drawn over player 1's view only"""
    from PIL import Image, ImageChops
    im = Image.open(screen(name)).convert("RGB")
    w, h = im.size
    v = (w - max(4, w // 320)) // 2
    left, right = im.crop((0, 0, v, h)), im.crop((w - v, 0, w, h))
    diff = ImageChops.difference(left, right).convert("L").point(lambda x: 255 if x > 15 else 0)
    diff.paste(0, (int(v * 0.58), int(h * 0.6), v, h))
    diff.paste(0, (0, int(h * 0.95), v, h))
    if "bars" in name:
        diff.paste(0, (0, 0, v, int(h * 0.12)))
    return diff.histogram()[255] / (v * h)


def test_same_picture(_pads):
    """Both views drawn from player 1's camera must be the same picture, whatever effect is on."""
    ev("""(begin (define *test-draw* coop-draw-player2-view) (set! coop-draw-player2-view (lambda () (let ((own (-> *coop-context-p2* combiner-handle)))
      (set! (-> *coop-context-p2* combiner-handle) (process->handle *camera-combiner*)) (*test-draw*)
      (set! (-> *coop-context-p2* combiner-handle) own)) (none))) 0)""")
    msaa = int(re.search(r"@M (\d+)", ev('(format #t "@M ~D~%" (-> *pc-settings* gfx-msaa))'))[1])
    slow = "(process-spawn-function process (lambda :behavior process () (set-setting! 'slow-time #f 0.5 0) (loop (suspend))) :name \"test-slow\")"
    blur = "(process-spawn-function process (lambda :behavior process () (loop (setup-zoom-blur-2d *blit-displays-work* (-> *target* control trans) 12 0.2 #f) (suspend))) :name \"test-blur\")"
    kill = lambda name: f'(let ((p (process-by-name "{name}" *active-pool*))) (if p (deactivate p)))'  # noqa: E731
    cases = (("anti-aliasing changed", f"(set! (-> *pc-settings* gfx-msaa) {1 if msaa > 1 else 4})", f"(set! (-> *pc-settings* gfx-msaa) {msaa})"),
             ("profile bars", "(set! *display-profile* #t)", "(set! *display-profile* #f)"),
             ("slow time", slow, kill("test-slow")), ("zoom blur", blur, kill("test-blur") + "(setup-zoom-blur-2d *blit-displays-work* (new 'static 'vector) 0 1.0 #f)"))
    try:
        for place in ("waspala-start", "wascitya-start", "ctyslumb-start", "desert-start"):
            both(place)
            time.sleep(1)
            d = halves(f"same-{place}")
            check(f"{place}: both views show the same from one camera", d < 0.01, f"({d:.2%} of the pixels differ)")
        for name, on, off in cases:
            ev(f"(begin {on} 0)")
            time.sleep(0.7)
            d = halves(f"same-{name.replace(' ', '-')}")
            ev(f"(begin {off} 0)")
            time.sleep(0.4)
            check(f"{name}: both views show the same", d < 0.01, f"({d:.2%} of the pixels differ)")
        d = halves("same-after")
        check("after the effects both views are normal", d < 0.01, f"({d:.2%} of the pixels differ)")
        for name in ("profile bars", "slow time", "zoom blur"):
            c = changed(f"same-{name.replace(' ', '-')}", "same-after")
            check(f"{name}: was visible in the picture", c > 0.01, f"({c:.2%} changed)")
    finally:
        ev("(begin (set! coop-draw-player2-view *test-draw*) 0)")


def corner(name, box):
    """[left, right]: does this box (parts of a half's width and height) of each half change between two pictures?"""
    from PIL import Image, ImageChops
    out = []
    a, b = (Image.open(f"{t.RUN}/{n}.png").convert("RGB") for n in name)
    w, h = a.size
    v = (w - max(4, w // 320)) // 2
    for x in (0, w - v):
        r = (x + int(box[0] * v), int(box[1] * h), x + int(box[2] * v), int(box[3] * h))
        diff = ImageChops.difference(a.crop(r), b.crop(r)).convert("L").point(lambda c: 255 if c > 40 else 0)
        out.append(diff.histogram()[255] / (diff.width * diff.height) > 0.03)
    return out


HEALTH, GUN = (0.03, 0.72, 0.32, 0.95), (0.6, 0.0, 1.0, 0.25)


def part_changed(names, box):
    """How much of this box (parts of the whole picture) differs between two pictures"""
    from PIL import Image, ImageChops
    a, b = (Image.open(f"{t.RUN}/{n}.png").convert("RGB") for n in names)
    r = tuple(int(x * s) for x, s in zip(box, a.size * 2))
    diff = ImageChops.difference(a.crop(r), b.crop(r)).convert("L").point(lambda c: 255 if c > 40 else 0)
    return diff.histogram()[255] / (diff.width * diff.height)


def test_hud(pads):
    """Player 2's half shows their own health, eco and gun; what is shared is in player 1's half only."""
    own_pieces, shared = {"health", "gun"}, {"map", "skullgem", "skill"}
    shown = lambda h, p: {k for k, v in h[p].items() if v[0]}  # noqa: E731
    arm()
    both("waspala-start")
    ev("(begin (dotimes (i 2) (target-timed-invulnerable (seconds 90) (coop-player-target i) 1)) 0)")
    ev("(let ((prev (coop-switch-context 1))) (dotimes (i 4) (set! (-> *game-info* gun-ammo i) 33.0)) (coop-switch-context prev) 0)")
    h = t.huds()
    check("player 1 has every piece", own_pieces | shared <= set(h[1]), sorted(h[1]))
    check("player 2 has health and gun, nothing shared", set(h[2]) == own_pieces, sorted(h[2]))
    for me in (2, 1):
        time.sleep(4)
        screen("hud-0")
        ev(f"(begin (set! (-> (coop-player-target {me - 1}) fact health) {2 + me}.0) 0)")
        time.sleep(0.8)
        h = t.huds()
        check(f"player {me} is hurt: only their health shows", "health" in shown(h, me) and "health" not in shown(h, 3 - me) and
              h[me]["health"][1][0] != h[3 - me]["health"][1][0], h)
        screen("hud-1")
        rings = corner(("hud-0", "hud-1"), HEALTH)
        check(f"player {me} is hurt: drawn in their half only", rings == [me == 1, me == 2], rings)
    time.sleep(4)
    press(pads[1], "l3")
    time.sleep(0.6)  # a debug build shows it when L3 is let go
    h = t.huds()
    check("pad 2's L3 shows player 2's health only", "health" in shown(h, 2) and "health" not in shown(h, 1), h)
    time.sleep(4)
    screen("hud-0")
    press(pads[1], "r1")
    time.sleep(0.8)
    h = t.huds()
    check("player 2 draws their gun: only their ammo shows", "gun" in shown(h, 2) and "gun" not in shown(h, 1), h)
    check("player 2's number is their own ammo", h[2]["gun"][1][1] == int(own("gun-ammo 0", 2)) != int(own("gun-ammo 0", 1)), h[2])
    screen("hud-1")
    guns = corner(("hud-0", "hud-1"), GUN)
    check("player 2's gun is drawn in their half only", guns == [False, True], guns)
    press(pads[0], "r1")
    ev("(begin (show-hud #f) 0)")
    time.sleep(0.8)
    h = t.huds()
    check("both halves show everything at once", own_pieces <= shown(h, 1) and own_pieces == shown(h, 2), h)
    screen("hud-both")
    ev("(begin (set-master-mode 'pause) 0)")
    time.sleep(0.6)
    check("paused: one view", "@V 1" in ev('(format #t "@V ~D~%" (-> *coop* views))'))
    screen("hud-paused")
    # the gem and the orb inside their rings, not beside them: these boxes right of the rings look as without a hud
    ev("(begin (hide-hud-quick #f) 0)")
    time.sleep(0.4)
    screen("hud-paused-0")
    beside = part_changed(("hud-paused-0", "hud-paused"), (0.13, 0.4, 0.25, 0.66))
    check("paused: the gem and the orb are inside their rings", beside < 0.02, f"({beside:.1%} changed beside them)")
    ev("(begin (set-master-mode 'game) 0)")
    time.sleep(0.6)
    screen("hud-after")
    for _ in range(3):
        ev("(begin (coop-stop) 0)")
        time.sleep(0.5)
        h = t.huds()
        ev("(begin (coop-start) 0)")
        standing(8, 1, 2)
    check("co-op stops: player 2's pieces are gone", not h[2] and own_pieces | shared <= set(h[1]), h)
    h = t.huds()
    check("and starts again: they are back, once", set(h[2]) == own_pieces and own_pieces | shared <= set(h[1]), h)
    n = pieces()
    check("seven pieces in all", n == len(h[1]) + len(h[2]) == 7, n)


def pieces():
    """How many HUD pieces exist"""
    out = ev('(let ((n 0) (c (-> *hud-engine* alive-list next0))) (while (!= c (-> *hud-engine* alive-list-end)) (+! n 1) (set! c (-> c next0))) (format #t "@N ~D~%" n))')
    return int(re.search(r"@N (\d+)", out)[1])


def test_menu(pads):
    """The menu opens and closes with either player's guns out: one view while it is open, two after it."""
    view = lambda: ev('(format #t "@V ~D ~A~%" (-> *coop* views) *master-mode*)').split("@V ")[1].split("\n")[0]  # noqa: E731

    def until(want):
        end = time.monotonic() + 8
        while time.monotonic() < end and view() != want:
            time.sleep(0.1)
        return view()
    arm()
    both("ctyslumb-start")
    press(pads[0], "r1")
    press(pads[1], "r1")
    time.sleep(0.8)
    for n in (1, 2):
        press(pads[0], "start")
        now = until("1 progress")
        check(f"menu {n}: open, one view", now == "1 progress", now)
        time.sleep(2)
        press(pads[0], "start")
        now = until("2 game")
        check(f"menu {n}: closed with the pad, two views", now == "2 game", now)
        time.sleep(1)
    h = t.huds()
    check("menu: every piece still there once", len(h[1]) + len(h[2]) == pieces() == 7, h)


def test_hud_deaths(pads):
    """Each player's pieces go and come back with them, and belong to the player who stands there now."""
    both("ctyslumb-start")
    for who in ((2,), (1,), (1, 2), (2,), (1,)):
        for p in who:
            kill(p, "generic")
        time.sleep(1.5)
        s = standing(15, 1, 2)
        time.sleep(0.5)
        h = t.huds()
        check(f"after the death of {who}: seven pieces, five and two", len(s) == 2 and (len(h[1]), len(h[2]), pieces()) == (5, 2, 7), (sorted(h[1]), sorted(h[2])))
    time.sleep(4)
    press(pads[1], "l3")
    time.sleep(0.6)
    h = t.huds()
    check("after that, pad 2's L3 shows player 2's health only", h[2]["health"][0] and not h[1]["health"][0], h)


CAM_FIELDS = ("fov", "string-min-height", "string-max-height", "string-min-length", "string-max-length", "gun-max-height", "target-height",
              "head-offset", "foot-offset", "string-spline-max-move", "string-spline-accel", "string-spline-max-move-player",
              "string-spline-accel-player", "matrix-blend-max-angle", "matrix-blend-max-partial", "extra-follow-height")


def cams():
    """{player: ({camera setting: its value}, "fixed camera and mode of the settings, state and process id of the camera at work")}"""
    text = ev(f"""(dotimes (i 2) (let ((c (coop-player-camera i))) (when c (format #t "@C ~D" (+ i 1))
      (format #t " ~D ~D" (-> c settings slave-options) (-> c settings master-options))
      {" ".join(f'(format #t " ~f" (-> c settings {f}))' for f in CAM_FIELDS)}
      (format #t " | ~A ~A ~A ~D~%" (-> c settings entity-name) (-> c settings mode-name) (if (-> c slave) (-> c slave 0 next-state name) #f) (if (-> c slave) (-> c slave 0 pid) 0)))))""")
    return {int(m[1]): (dict(zip(("slave-options", "master-options") + CAM_FIELDS, map(float, m[2].split()))), m[3])
            for m in re.finditer(r"@C (\d)((?: -?[\d.]+)+) \| (.*)", text)}


def cam_changes(a, b):
    """{setting: (before, now)}"""
    return {k: (a[k], b[k]) for k in a if abs(a[k] - b[k]) > 0.001 * max(1.0, abs(a[k]))}


def test_cameras(pads):
    """The hoverboard, the red gun and a car change the camera settings of their own player only, and they go back."""
    def goes(me, what, expected, start, stop, limit=1.5):
        """start() changes these settings of `me`, {setting: factor or None}; the partner's camera isn't touched, stop() ends it"""
        other, base = 3 - me, cams()
        seen, theirs = {}, {}

        def look(c):
            theirs.update(cam_changes(base[other][0], c[other][0]))
            if c[other][1] != base[other][1]:
                theirs["camera"] = (base[other][1], c[other][1])
            return cam_changes(base[me][0], c[me][0])
        start()
        end = time.monotonic() + limit
        while time.monotonic() < end:  # short changes count too, such as a camera mode of 0.2 s
            seen.update(look(cams()))
        check(f"player {me} {what}: their camera settings change", all(k in seen and (v is None or abs(seen[k][1] / seen[k][0] - v) < 0.01)
              for k, v in expected.items()), seen)
        stop()
        end = time.monotonic() + 8
        while (left := look(cams())) and time.monotonic() < end:
            pass
        check(f"player {me} {what}: and go back", not left, left)
        check(f"player {me} {what}: player {other}'s camera stays as it was", not theirs, theirs)

    def press_until(me, button, form):
        """The game swallows a press now and then"""
        for _ in range(6):
            press(pads[me - 1], button)
            time.sleep(0.7)
            if "@#t" in ev(f'(let ((p (coop-player-target {me - 1}))) (format #t "@~A~%" (if {form} #t #f)))'):
                return

    arm()
    both("desert-start")
    time.sleep(2)  # the views have settled
    base = cams()
    check("two players on foot have the same camera settings", len(base) == 2 and not cam_changes(base[1][0], base[2][0]), base)
    red = "(= (-> p gun gun-type) (pickup-type gun-red-1))"
    for me in (1, 2):
        goes(me, "rides the hoverboard", {"string-spline-max-move": None}, lambda: press_until(me, "r2", "(focus-test? p board)"),  # noqa: B023
             lambda: press_until(me, "r2", "(not (focus-test? p board))"))  # noqa: B023
        goes(me, "holds the red gun", {"gun-max-height": 0.75}, lambda: press_until(me, "up", red),  # noqa: B023
             lambda: press_until(me, "down", f"(not {red})"))  # noqa: B023
        goes(me, "drives", {"head-offset": None}, lambda: ev(f"""(begin (send-event (coop-player-target {me - 1})
          'change-mode 'pilot #f (vehicle-type v-turtle)) 0)"""), lambda: press_until(me, "triangle", "(not (focus-test? p pilot))"), 3)  # noqa: B023


def clocks():
    """(world, players, picture effect, freezes): the speeds are 1.0 without a freeze"""
    out = ev("""(let ((n 0)) (dotimes (i 2) (let ((p (coop-player-target i)))
        (if (and p (nonzero? (-> p lightjak)) (handle->process (-> p lightjak freeze-control))) (+! n 1))))
      (format #t "@K ~f ~f ~f ~D~%" (-> *display* entity-clock clock-ratio) (-> *display* target-clock clock-ratio)
        (-> *setting-control* user-current slow-time) n))""")
    return tuple(map(float, out.split("@K ")[1].split("\n")[0].split()))


def test_freeze(pads):
    """Light Jak's time freeze: the world stops, both players move on. However it ends, time is normal again."""
    def freeze(me, wait=1.6):
        ev(f"(let ((prev (coop-switch-context {me - 1}))) (set! (-> *game-info* eco-pill-light) 100.0) (coop-switch-context prev) 0)")
        ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'lightjak #f (lightjak-stage ls2 freeze)) 0)")
        end = time.monotonic() + 6
        n = clocks()[3]
        while clocks()[3] <= n and time.monotonic() < end:
            time.sleep(0.05)
        time.sleep(wait)

    def release(me):
        ev(f"(begin (send-event (coop-player-target {me - 1}) 'end-mode 'lightjak) 0)")

    def normal(limit=5):
        end = time.monotonic() + limit
        while (c := clocks()) != (1.0, 1.0, 0.0, 0.0) and time.monotonic() < end:
            time.sleep(0.05)
        return c

    def walk(me, way):
        a = state()
        pads[me - 1].stick("l", 0.0, way)
        time.sleep(1)
        b = state()
        pads[me - 1].neutral()
        time.sleep(0.5)
        return dist(a, b, me)
    frozen = lambda c: abs(c[0] - 0.05) < 0.01 and abs(c[1] - 0.905) < 0.01  # noqa: E731
    arm()
    both("desert-start")
    for me, other in ((1, 2), (2, 1)):
        usual = walk(other, 1.0)
        freeze(me)
        c = clocks()
        check(f"player {me} freezes time: the world nearly stops", frozen(c) and c[2] > 0.9, c)
        slow = walk(other, -1.0)
        check(f"player {me} freezes time: player {other} walks on", slow > 0.75 * usual > 1, f"({usual:.1f} m in a second before, {slow:.1f} m now)")
        screen(f"freeze-{me}")
        release(me)
        c = normal()
        check(f"player {me} ends it: time is normal", c == (1.0, 1.0, 0.0, 0.0), c)
        time.sleep(1.5)
    for first, second in ((1, 2), (2, 1)):
        freeze(first, 0.4)
        freeze(second)
        release(first)
        time.sleep(1.2)
        c = clocks()
        check(f"both freeze, player {first} ends theirs: the other's goes on", frozen(c) and c[3] == 1, c)
        release(second)
        c = normal()
        check(f"then player {second} ends theirs: time is normal", c == (1.0, 1.0, 0.0, 0.0), c)
        time.sleep(1.5)
    for me in (1, 2):
        freeze(me, 0.3 if me == 1 else 1.6)
        kill(me, "generic")
        c = normal()
        s = standing(15, 1, 2)
        check(f"player {me} dies while they freeze time: time is normal", c == (1.0, 1.0, 0.0, 0.0) and len(s) == 2, (c, s))
        time.sleep(1.5)
    freeze(1)
    ev("""(dotimes (i 2) (send-event (coop-player-target i) 'attack-invinc #f (static-attack-info ((id (new-attack-id)) (mode 'instant-death)))))""")
    c = normal(12)
    s = standing(15, 1, 2)
    check("both die in a freeze: time is normal", c == (1.0, 1.0, 0.0, 0.0) and len(s) == 2, (c, s))
    time.sleep(1.5)
    for who in ((1,), (2,), (1, 2)):
        for p in who:
            freeze(p, 0.8)
        ev("(begin (coop-stop) 0)")
        c = normal(2)
        check(f"co-op ends while {who} freeze time: time is normal", c == (1.0, 1.0, 0.0, 0.0), c)
        time.sleep(1)
        both("desert-start")
        time.sleep(1)
    ev("(begin (coop-stop) 0)")
    time.sleep(0.5)
    freeze(1)
    c = clocks()
    release(1)
    d = normal()
    check("alone: a freeze starts and ends as always", frozen(c) and d == (1.0, 1.0, 0.0, 0.0), (c, d))


def test_options(pads):
    """Options > Game Options > Miscellaneous > Local co-op: the last choice counts, once the menu is closed."""
    def tap(*buttons):
        for b in buttons:
            press(pads[0], b)
            time.sleep(0.4)

    def line(n):
        """Down to this line: the menu does not always open at the first one"""
        for _ in range(20):
            if f"@L {n} " in ev('(format #t "@L ~D ~%" (-> *progress-pc-generic-store* current-menu-hover-index))'):
                return
            tap("down")

    def misc(n):
        """Open Options > Game Options > Miscellaneous at this line"""
        ev("(begin (activate-progress *dproc* 'game-options) (set-master-mode 'progress) 0)")
        time.sleep(2.5)
        line(7)
        tap("cross")
        line(n)

    def players():
        return re.search(r"@C (\S+ \S+ \S+)", ev("""(format #t "@C ~A ~A ~A~%" (coop-active?) (if (coop-player-target 1) #t #f)
          (if *progress-process* #t #f))"""))[1]

    def choose(times):
        """Open the entry, change and confirm it this many times, close the menu; what was true while it was open"""
        misc(4)
        for _ in range(times):
            tap("cross", "right", "cross")
        screen("options")
        during = players()
        tap("start")
        time.sleep(4)
        return during

    go("waspala-start")
    during = choose(1)
    check("on: nothing happens while the menu is open", during == "#f #f #t", during)
    check("on: co-op runs after the menu", players() == "#t #t #f", players())
    during = choose(2)
    check("off and on again: co-op just goes on", (during, players()) == ("#t #t #t", "#t #t #f"), f"{during} -> {players()}")
    fire = lambda: "@F #t" in ev('(format #t "@F ~A~%" (-> *pc-settings* coop-friendly-fire?))')  # noqa: E731
    misc(6)
    tap("cross", "right", "cross", "start")
    time.sleep(1.5)
    saved = open(f"{t.RUN}/config/OpenGOAL/jak3/settings/pc-settings.gc").read()
    check("friendly fire off: at once, and in the settings file", not fire() and "(coop-friendly-fire? #f)" in saved, fire())
    misc(6)
    tap("cross", "right", "cross", "start")
    time.sleep(1.5)
    check("friendly fire on again", fire())
    during = choose(1)
    check("off: player 2 is there until the menu closes, then gone", (during, players()) == ("#t #t #t", "#f #f #f"), f"{during} -> {players()}")


def test_friendly_fire(pads):
    """A player's attack or shot costs the other one a normal hit and pushes them away; nothing with the option off."""
    def setting(on):
        ev(f"(begin (set! (-> *pc-settings* coop-friendly-fire?) {on}) 0)")

    def attack(me, metres, act, wait=1.0):
        """Both back at the start, the partner this far in front of the one who acts: (health the partner lost, metres
        they were moved, health the attacker lost)"""
        standing(8, 3 - me)
        ev(f"""(let ((a (-> (coop-player-target {me - 1}) control)) (v (-> (coop-player-target {2 - me}) control)) (d (new 'stack 'vector)))
          (move-to-point! a *coop-test-pos*) (quaternion-copy! (-> a quat-for-control) *coop-test-quat*) (rot->dir-targ! a)
          (vector-z-quaternion! d *coop-test-quat*) (vector-xz-normalize! d (meters {metres})) (vector+! d d *coop-test-pos*)
          (move-to-point! v d) (vector-reset! (-> v transv)) (vector-reset! (-> a transv))
          (dotimes (i 2) (let ((p (coop-player-target i))) (set! (-> p fact health) 8.0)
            (logclear! (-> p target-flags) (target-flags tinvuln1 tinvuln2)))) 0)""")
        time.sleep(0.4)
        a = state()
        act(pads[me - 1])
        time.sleep(wait)
        b, h = state(), [float(v) for v in re.findall("@H " + NUM, ev(
            '(dotimes (i 2) (format #t "@H ~f~%" (-> (coop-player-target i) fact health)))'))]
        x, z = (b[3 - me][1][k] - a[3 - me][1][k] for k in (0, 2))
        return 8.0 - h[2 - me], round((x * x + z * z) ** 0.5, 2), 8.0 - h[me - 1]

    def gun(me, colour):
        ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'gun #f (pickup-type gun-{colour})) 0)")
        time.sleep(1.2)

    def no_gun(me):
        ev(f"(begin (send-event (coop-player-target {me - 1}) 'end-mode) 0)")
        time.sleep(0.8)

    punch, spin, fire = (lambda pad, b=b: press(pad, b) for b in ("square", "circle", "r1"))
    arm()
    ev("""(let ((all (game-feature gun-red-2 gun-red-3 gun-yellow-2 gun-yellow-3 gun-blue-2 gun-blue-3 gun-dark-2 gun-dark-3
        darkjak-bomb0 darkjak-bomb1)))
      (logior! (-> *game-info* debug-features) all) (logior! (-> *game-info* features) all) 0)""")
    both("waspala-start")
    ev("""(begin (define *coop-test-pos* (new 'global 'vector)) (define *coop-test-quat* (new 'global 'quaternion))
      (set! (-> *coop-test-pos* quad) (-> (coop-player-target 0) control trans quad))
      (quaternion-copy! *coop-test-quat* (-> (coop-player-target 0) control quat-for-control))
      (dotimes (i 2) (let ((prev (coop-switch-context i))) (dotimes (j 4) (set! (-> *game-info* gun-ammo j) 50.0)) (coop-switch-context prev))) 0)""")
    check("friendly fire: on by default", "#f" not in ev('(format #t "@F ~A~%" (-> *pc-settings* coop-friendly-fire?))'))
    try:
        for name, me, metres, act in (("punch", 1, 1.5, punch), ("punch", 2, 1.5, punch), ("spin", 1, 1.5, spin)):
            lost, pushed, own_lost = attack(me, metres, act)
            check(f"friendly fire: player {me}'s {name}", (lost, own_lost) == (2, 0) and pushed > 1, (lost, pushed, own_lost))
        for gun_type, metres in (("yellow-1", 4), ("yellow-2", 4), ("red-1", 3), ("red-2", 3), ("red-3", 4), ("blue-1", 4), ("blue-2", 4), ("blue-3", 4),
                                 ("dark-1", 4), ("dark-2", 4)):
            gun(1, gun_type)
            lost, pushed, own_lost = attack(1, metres, fire, 2.5 if gun_type[:4] == "dark" or gun_type == "red-3" else 1)
            check(f"friendly fire: the gun {gun_type}", (lost, own_lost) == (2, 0) and pushed > 1, (lost, pushed, own_lost))
        gun(1, "yellow-3")  # a saucer that shoots by itself: how often it hits is up to it
        lost, pushed, own_lost = attack(1, 4, fire, 3)
        print(f"     the gun yellow-3: {lost, pushed, own_lost}")
        gun(1, "dark-3")
        lost, pushed, own_lost = attack(1, 8, fire, 6)
        check("friendly fire: the gun dark-3, one hit", (lost, own_lost) == (2, 0), (lost, pushed, own_lost))
        no_gun(1)
        press(pads[0], "r2")
        time.sleep(1.5)
        lost, pushed, own_lost = attack(1, 1.5, spin)
        check("friendly fire: a spin on the hoverboard", (lost, own_lost) == (2, 0), (lost, pushed, own_lost))
        press(pads[0], "r2")
        time.sleep(1.5)

        def two(first, then):
            def act(pad):
                press(pad, first)
                time.sleep(0.15)
                press(pad, then)
            return act
        for mode, stage in (("darkjak", "darkjak-stage active"), ("lightjak", "lightjak-stage ls2 swoop")):
            ev("""(let ((prev (coop-switch-context 0))) (set! (-> *game-info* eco-pill-dark) 100.0)
              (set! (-> *game-info* eco-pill-light) 100.0) (coop-switch-context prev) 0)""")
            lost, pushed, own_lost = attack(1, 1.5, lambda pad: ev(
                f"(begin (send-event (coop-player-target 0) 'change-mode '{mode} #f ({stage})) 0)"), 3)
            check(f"friendly fire: turning into {mode} does not hurt the partner", (lost, own_lost) == (0, 0) and pushed < 0.5,
                  (lost, pushed, own_lost))
            ev(f"(begin (send-event (coop-player-target 0) 'end-mode '{mode}) 0)")
            time.sleep(3)
        for name, act, metres in (("punch", punch, 1.5), ("bomb", two("cross", "square"), 5), ("blast", two("square", "cross"), 9)):
            ev("""(let ((prev (coop-switch-context 0))) (set! (-> *game-info* eco-pill-dark) 100.0) (coop-switch-context prev)
              (send-event (coop-player-target 0) 'change-mode 'darkjak #f (darkjak-stage active bomb0 bomb1)) 0)""")
            time.sleep(3)
            seen = {}
            lost, pushed, own_lost = attack(1, metres, lambda pad: seen.update(during(lambda: act(pad), 4)), 0.5)
            check(f"friendly fire: Dark Jak's {name}, one hit", (lost, own_lost) == (2, 0), (lost, pushed, own_lost, seen[1]))
            ev("(begin (send-event (coop-player-target 0) 'end-mode 'darkjak) 0)")
            time.sleep(3)
        setting("#f")
        time.sleep(0.2)
        gun(1, "yellow-1")
        lost, pushed, own_lost = attack(1, 4, fire)
        check("friendly fire off: a shot does nothing", lost == 0 and own_lost == 0 and pushed < 0.5, (lost, pushed, own_lost))
        no_gun(1)
        lost, pushed, own_lost = attack(1, 1.5, punch)
        check("friendly fire off: a punch does nothing", lost == 0 and own_lost == 0 and pushed < 0.5, (lost, pushed, own_lost))
    finally:
        setting("#t")


def test_title(pads):
    """Main menu > Local co-op: a new game up to the first free moment, the mark in the save list, loading together and alone.
    Uses the first save slot."""
    def now():
        """[menu page, line, co-op, player 1's state, player 2's]"""
        return re.search(r"@M (\S+) (\S+) (\S+) (\S+) (\S+)", ev("""(let ((p (the-as progress (if *progress-process* (-> *progress-process* 0) #f)))
          (p1 (coop-player-target 0)) (p2 (coop-player-target 1)))
          (format #t "@M ~A ~D ~A ~A " (if p (-> p current) #f) (if p (-> p option-index) -1) (coop-active?) (if p1 (-> p1 state name) #f))
          (format #t "~A ~%" (if p2 (-> p2 state name) #f)))""", 10)).groups()

    def page(name, limit=20):
        end = time.monotonic() + limit
        while now()[0] != name:
            if time.monotonic() > end:
                sys.exit(f"FAIL title: no menu page {name}, but {now()}")
            time.sleep(0.2)
        # it takes no button while it moves in
        wait(f"menu page {name}", """(format #t "@~A~%" (and *progress-process* (= (-> *progress-process* 0 menu-transition) 0.0)
          (= (-> *progress-process* 0 ring-angle) (-> *progress-process* 0 ring-want-angle)) (= (-> *progress-process* 0 next) 'none)))""", "@#t", 10)
        time.sleep(0.5)

    def title():
        # an open menu, such as the auto-save's message, would stay over the title
        ev("(begin (if *progress-process* (deactivate (-> *progress-process* 0))) (set-master-mode 'game) 0)")
        ev("""(begin (start 'play (get-continue-by-name *game-info* "title-restart")) 0)""")
        wait("the title", '(format #t "@~A~%" (if *target* (-> *target* state name) #f))', "@target-title", 20)
        time.sleep(1)
        end = time.monotonic() + 15
        while now()[0] != "title" and time.monotonic() < end:
            press(pads[0], "start")
            time.sleep(0.5)
        page("title")

    def line(n):
        for _ in range(12):
            if now()[1] == str(n):
                return
            press(pads[0], "down")
            time.sleep(0.4)
        sys.exit(f"FAIL title: line {n} not reached")

    def enter(n, name):
        line(n)
        press(pads[0], "cross")
        page(name)

    def play(limit, *states):
        """Skip the scenes, answer the auto-save's message, until the players stand"""
        end = time.monotonic() + limit
        while time.monotonic() < end:
            m = now()
            if m[0] == "icon-info":
                press(pads[0], "cross")
            elif "@Y #t" in ev('(format #t "@Y ~A~%" (if *scene-player* #t #f))'):
                press(pads[0], "triangle")
            elif m[0] == "#f" and m[3:] == states:
                return m
            time.sleep(0.3)
        return now()

    def marks():
        """The number in the header of the first slot, as the save list reads it"""
        return re.search(r"@K (\d+)", ev('(format #t "@K ~D~%" (if (= (the-as int (-> *progress-save-info* file 0 blind-data 4)) COOP_SAVE_MARK) 1 0))'))[1]

    two, alone = ("target-stance", "target-stance"), ("target-stance", "#f")
    ev("(begin (set! *cheat-mode* #f) 0)")  # a debug game shows the secrets, a new player's menu has no such line
    title()
    line(0)
    seen = []
    for b in ["down"] * 5 + ["up"] * 5:
        press(pads[0], b)
        time.sleep(0.4)
        seen.append(now()[1])
    check("title: the menu skips the hidden secrets", seen == list("1235053210"), seen)
    screen("title-menu")
    enter(2, "title-coop")
    press(pads[0], "triangle")
    page("title")
    check("title: back from Local co-op", now()[1] == "2", now())
    enter(2, "title-coop")
    enter(0, "select-save-title")
    press(pads[0], "cross")
    time.sleep(1)
    if now()[0] == "already-exists":
        for b in ("left", "cross"):
            press(pads[0], b)
            time.sleep(0.4)
    m = play(60, *two)
    check("title: a new game together, both stand after the scenes", m[2:] == ("#t",) + two, m)
    time.sleep(4)  # the auto-save's message may come late
    play(10, *two)
    for i, pad in enumerate(pads):
        a = state()
        pad.stick("l", 0.0, 1.0)
        time.sleep(0.8)
        pad.neutral()
        time.sleep(0.4)
        b = state()
        check(f"title: pad {i + 1} moves player {i + 1} only", dist(a, b, i + 1) > 0.5 and 0 <= dist(a, b, 2 - i) < 0.3,
              f"({dist(a, b, 1):.1f} m, {dist(a, b, 2):.1f} m)")
    ev("(begin (auto-save-command 'auto-save 0 0 *default-pool* #f) 0)")
    time.sleep(3)
    title()
    check("title: co-op is off again", now()[2] == "#f", now())
    enter(1, "select-load")
    check("title: the save has the co-op mark", marks() == "1", marks())
    screen("title-mark")
    press(pads[0], "cross")
    m = play(40, *alone)
    check("title: loaded alone", m[2:] == ("#f",) + alone, m)
    ev("(begin (auto-save-command 'auto-save 0 0 *default-pool* #f) 0)")
    time.sleep(3)
    title()
    enter(2, "title-coop")
    enter(1, "select-load")
    check("title: the mark stays after playing alone", marks() == "1", marks())
    press(pads[0], "cross")
    m = play(40, *two)
    check("title: loaded together", m[2:] == ("#t",) + two, m)
    title()
    enter(0, "select-save-title")
    press(pads[0], "cross")
    time.sleep(1)
    for b in ("left", "cross"):  # replace the save
        press(pads[0], b)
        time.sleep(0.4)
    m = play(60, *alone)
    check("title: a new game alone", m[2:] == ("#f",) + alone, m)
    ev("(begin (auto-save-command 'auto-save 0 0 *default-pool* #f) 0)")
    time.sleep(3)
    title()
    enter(1, "select-load")
    check("title: its save has no mark", marks() == "0", marks())
    ev("(begin (set! *cheat-mode* #t) 0)")


def test_swap(pads):
    """Options > Game Options > Miscellaneous > Swap controllers, and the pads stay swapped through a replug."""
    def owners():
        return [ports(p) for p in pads]

    def replug(i):
        pads[i].close()
        time.sleep(1.5)
        pads[i] = Pad(i + 1)
        time.sleep(1.5)
        wake(pads[i])

    def swap(pad):
        """Choose the entry with `pad`; then close the menu with whichever pad is player 1's. True if that closed it."""
        def tap(p, *buttons):
            for b in buttons:
                press(p, b)
                time.sleep(0.4)

        def point(index):
            """down until the cursor is on this row: a d-pad press can get lost"""
            for _ in range(12):
                if f"@I {index}\n" in ev('(format #t "@I ~D~%" (-> *progress-pc-generic-store* current-menu-hover-index))') + "\n":
                    return
                tap(pad, "down")

        # the menu does not open while a player is still spawning
        wait("the menu opens", """(format #t "@~A~%" (if *progress-process* 'open
          (begin (activate-progress *dproc* 'game-options) (set-master-mode 'progress) 'closed)))""", "@open", 20)
        time.sleep(2.5)
        point(7)  # Miscellaneous
        tap(pad, "cross")
        point(5)  # Swap controllers
        tap(pad, "cross", "right", "cross")
        first = next((p for p in pads if p and 1 in ports(p)), None)
        if not first:
            return False  # no pad is player 1's: the check after this one says which
        tap(first, "start")
        time.sleep(3)
        closed = "@C #f" in ev('(format #t "@C ~A~%" (if *progress-process* #t #f))')
        ev("(begin (set-master-mode 'game) 0)")  # one start leaves this debug game paused, with or without a swap
        time.sleep(1)
        return closed

    both("waspala-start")
    for p in pads:
        wake(p)
    check("swap: at first pad 1 is player 1's", owners() == [[1], [2]], owners())
    check("swap: the other pad has the menu afterwards", swap(pads[0]))
    check("swap: the pads change players", owners() == [[2], [1]], owners())
    a = state()
    pads[0].stick("l", 0.0, 1.0)
    time.sleep(1.2)
    pads[0].neutral()
    time.sleep(0.5)
    b = state()
    check("swap: pad 1 now walks player 2", dist(a, b, 2) > 1.0 and dist(a, b, 1) < 0.5, (dist(a, b, 1), dist(a, b, 2)))
    for i in (0, 1):
        replug(i)
        check(f"swap: kept after pad {i + 1} is plugged in again", owners() == [[2], [1]], owners())
    ev("(begin (coop-stop) 0)")
    time.sleep(1)
    ev("(begin (coop-start) 0)")
    time.sleep(2)
    check("swap: kept after co-op off and on", owners() == [[2], [1]], owners())
    swap(pads[1])
    check("swap: again gives them back", owners() == [[1], [2]], owners())
    pads[1].close()
    pads[1] = None
    time.sleep(1.5)
    swap(pads[0])
    check("swap: not with a pad missing, player 1 keeps theirs", ports(pads[0]) == [1], ports(pads[0]))
    pads[1] = Pad(2)
    time.sleep(1.5)
    # both pads are plugged in again while co-op is off: they are there at once, without a button press
    ev("(begin (coop-stop) 0)")
    time.sleep(1)
    for i in (0, 1):
        pads[i].close()
        time.sleep(1.5)
        pads[i] = None
    for i in (0, 1):  # as open_pads does: player 1's pad connects first, so it has port 0 without co-op
        pads[i] = Pad(i + 1)
        time.sleep(1.5)
    ev("(begin (coop-start) 0)")
    time.sleep(2)
    bits = ev('(format #t "@B ~D ~D~%" (logand 4 (pc-coop-slot-status 0)) (logand 4 (pc-coop-slot-status 1)))')
    check("replug with co-op off: both ports are connected", "@B 4 4" in bits, bits)
    for p in pads:
        wake(p)
    check("replug with co-op off: each pad drives one player", sorted(owners()) == [[1], [2]], owners())
    ev("(begin (pc-coop-auto-assign!) 0)")  # which pad got which slot is open: back to the start for the next checks


TESTS = {k[5:]: v for k, v in globals().items() if k.startswith("test_")}


def run_tests(names):
    pads = [Pad(1), Pad(2)]
    try:
        time.sleep(1)
        for p in pads:
            wake(p)
        # the game remembers which pad belongs to whom until it is closed
        ev("(define-extern pc-coop-auto-assign! (function none))")
        ev("(begin (pc-coop-auto-assign!) 0)")
        for n in names or TESTS:
            TESTS[n](pads)
    finally:
        ev("(begin (coop-stop) 0)")
        for p in pads:
            p.close()
    print(f"{sum(t.results)} of {len(t.results)} checks passed")
    sys.exit(not all(t.results))


if __name__ == "__main__":
    cmd, args = (sys.argv + ["help"])[1], sys.argv[2:]
    if cmd == "serve":
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        t.serve()
    elif cmd == "boot":
        t.boot()
    elif cmd == "eval":
        print(ev(args[0], float(args[1]) if len(args) > 1 else 60.0)[-6000:])
    elif cmd == "test":
        run_tests(args)
    elif cmd == "shot":
        t.shot(args[0])
    elif cmd == "quit":
        t.post("quit")
    else:
        print(__doc__)
