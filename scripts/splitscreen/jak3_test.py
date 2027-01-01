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
import math, os, random, re, signal, sys, time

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
    # without a last car: a start in the desert puts player 1 into it
    ev(f"""(begin (coop-stop) (set-master-mode 'game) (if *traffic-manager* (send-event *traffic-manager* 'enable-spawning))
      (set! (-> *game-info* current-vehicle) (vehicle-type-u8 vt27)) (start 'play (get-continue-by-name *game-info* "{place}")) 0)""")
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


# og:preserve-this coop
def test_looks(_pads):
    """Change one player at a time. Both cameras take the same close-up of each Jak."""
    ev("(begin (send-event (ppointer->process *time-of-day*) 'change 'hour 7) 0)")  # the colours below are those of the morning
    from PIL import Image, ImageChops

    def appearance(pair):
        # Read the controls actually filled by merc-eye-anim, including both overrides.
        data = ev("""(begin
          (dotimes (i 34)
            (let* ((e (if (< i 32) (-> *eye-control-array* data i) (-> *coop-p2-eyes* (- i 32))))
                   (p (handle->process (-> e process))))
              (when (and p (>= (coop-owner-player p) 0))
                (format #t "@E ~D ~A ~D ~f ~f~%" (coop-owner-player p) (-> p type symbol)
                  (-> e eye-slot) (-> e left pupil-scale) (-> e right pupil-scale)))))
          (dotimes (i 2)
            (let ((p (coop-player-target i)))
              (when p (let ((fx (-> p draw global-effect)))
                (format #t "@L ~D ~D ~D~%" i (if (logtest? fx (draw-control-global-effect no-textures)) 1 0)
                  (if (logtest? fx (draw-control-global-effect rim-lights)) 1 0)))))))""")
        found = {(int(i), kind): (int(slot), float(l), float(r))
                 for i, kind, slot, l, r in re.findall(r"@E (\d) (\S+) (\d+) (\S+) (\S+)", data)}
        keys = [(i, k) for i in range(2) for k in ("target", "sidekick")]
        slots = [found.get(k, (-1,))[0] for k in keys]
        check(f"{pair}: four separate pairs of eyes", len(set(slots)) == 4 and -1 not in slots and slots[2:] == [16, 17], found)
        lighting = {int(i): (int(a), int(b)) for i, a, b in re.findall(r"@L (\d) (\d) (\d)", data)}
        for i, mode in enumerate(pair):
            pupils = found.get((i, "target"), ())[1:]
            ok = {"dark": pupils == (2, 2), "light": pupils == (0, 0),
                  "normal": len(pupils) == 2 and all(0 < x < 2 for x in pupils)}
            check(f"{pair}: player {i + 1} has {mode} eyes", ok[mode], pupils)
            check(f"{pair}: player {i + 1} has {mode} lighting", lighting.get(i) == (int(mode == "light"),) * 2, lighting)

    def change(i, old, mode):
        if mode == "normal":
            ev(f"(begin (send-event (coop-player-target {i}) 'end-mode '{old}jak) 0)")
        else:
            stage = "darkjak-stage active" if mode == "dark" else "lightjak-stage ls2 swoop"
            ev(f"""(let ((prev (coop-switch-context {i}))) (set! (-> *game-info* eco-pill-{mode}) 100.0)
              (coop-switch-context prev) (send-event (coop-player-target {i}) 'change-mode '{mode}jak #f ({stage})) 0)""")
        if mode == "dark":
            peak = [0.0] * 3
            end = time.monotonic() + 2
            while time.monotonic() < end:
                out = ev("""(format #t "@F ~f ~f ~f~%" (-> *coop-dark-fade* 0) (-> *coop-dark-fade* 1)
                  (-> *setting-control* user-current bg-a))""")
                sample = re.search(r"@F (\S+) (\S+) (\S+)", out)
                if sample:
                    peak = list(map(max, peak, map(float, sample.groups())))
                time.sleep(0.08)
            check(f"only player {i + 1}'s view darkens", peak[i] > 0.2 and peak[1 - i] == peak[2] == 0, peak)
        else:
            time.sleep(2)
        standing(6, 1, 2)
        time.sleep(1)

    def portraits(name, i):
        ev(f"(set! *looks-player* {i})")
        time.sleep(0.3)
        path = f"looks-{name}-p{i + 1}"
        im = Image.open(screen(path)).convert("RGB")
        w, h = im.size
        v = (w - max(4, w // 320)) // 2
        # Keep the face and hair, clear of the map and meters.
        crops = [im.crop((x + v // 4, h // 5, x + v * 3 // 4, h * 3 // 5)) for x in (0, w - v)]
        diff = ImageChops.difference(*crops).convert("L").point(lambda x: 255 if x > 15 else 0)
        delta = diff.histogram()[255] / (diff.width * diff.height)
        check(f"{name}: player {i + 1} matches in both views", delta < 0.025, f"{delta:.2%} differ")
        histograms = []
        for view, crop in enumerate(crops):
            crop.save(f"{t.RUN}/{path}-view{view + 1}.png")
            # Compare colours with the same player's three reference poses. Idle animation moves the head.
            hist = crop.resize((96, 96)).histogram()
            histograms.append([sum(hist[j:j + 16]) for j in range(0, len(hist), 16)])
        return histograms

    arm()
    both("desert-start")
    time.sleep(1)
    ev("(begin (define *looks-camera* update-camera) (define *looks-player* 0) 0)")
    friendly_fire("#f")
    try:
        # Change only the render cameras, preserving each controller, target and pair of draw lists.
        ev("""(begin
          (set! update-camera (lambda ()
            (let ((p (coop-player-target *looks-player*)))
              (if p
                (protect (*camera-look-through-other* *camera-other-matrix* *camera-other-trans* (-> *camera-other-fov* data))
                  (set! *camera-look-through-other* 2) (set! (-> *camera-other-fov* data) (degrees 55))
                  (set! *camera-other-matrix* (new 'static 'matrix)) (set! *camera-other-trans* (new 'static 'vector))
                  (quaternion->matrix *camera-other-matrix* (-> p control quat-for-control))
                  (vector-negate! (-> *camera-other-matrix* fvec) (-> *camera-other-matrix* fvec))
                  (vector-negate! (-> *camera-other-matrix* rvec) (-> *camera-other-matrix* rvec))
                  (vector+float*! *camera-other-trans* (get-trans p 2) (-> *camera-other-matrix* fvec) (meters -1.35))
                  (+! (-> *camera-other-trans* y) (meters 0.12)) (set! (-> *camera-other-trans* w) 1.0)
                  (*looks-camera*))
                (*looks-camera*)))
            #f)) 0)""")
        normal, dark, light = "normal", "dark", "light"
        sequence = [(normal, normal), (normal, dark), (dark, dark), (dark, normal), (dark, light),
                    (normal, light), (light, light), (light, normal), (light, dark), (normal, dark), (normal, normal)]
        old, refs, samples = sequence[0], {}, []
        for n, pair in enumerate(sequence):
            name = f"{n}-{pair[0]}-{pair[1]}"
            for i in range(2):
                if old[i] != pair[i]:
                    change(i, old[i], pair[i])
            got = modes()
            check(f"{name}: both animations loaded", got == [dict(normal=0, dark=2, light=3)[m] for m in pair], got)
            appearance(pair)
            for i in range(2):
                for view, hist in enumerate(portraits(name, i)):
                    if pair[0] == pair[1] and n != len(sequence) - 1:
                        refs[i, view, pair[i]] = hist
                    else:
                        samples.append((name, i, view, pair[i], hist))
            old = pair
        for name, i, view, expected, hist in samples:
            distance = {m: sum(abs(a - b) for a, b in zip(hist, refs[i, view, m])) for m in (normal, dark, light)}
            check(f"{name}: player {i + 1} looks {expected} in view {view + 1}",
                  distance[expected] < min(d for m, d in distance.items() if m != expected), distance)
    finally:
        ev("(begin (set! update-camera *looks-camera*) 0)")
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


# what decides whether the other player finds a place beside this one
WHY_AWAY = """(dotimes (i 2) (let ((p (coop-player-target i)) (r (new 'stack-no-clear 'vector))) (when p
  (format #t "@W P~D ~A dead ~A away ~A " (+ i 1) (-> p state name) (focus-test? p dead) (focus-test? p teleporting))
  (format #t "ground ~A vehicle ~A water ~A " (logtest? (-> p control status) (collide-status on-surface)) (focus-test? p pilot-riding)
    (focus-test? p on-water under-water))
  (format #t "at ~M ~M ~M " (-> p control trans x) (-> p control trans y) (-> p control trans z))
  (format #t "last ground ~M ~M ~M place ~A~%" (-> p control last-trans-on-ground x) (-> p control last-trans-on-ground y)
    (-> p control last-trans-on-ground z) (coop-place-beside p r)))))"""


def test_long(pads):
    """5 minutes (JAK3_LONG seconds) with both players moving, on foot, in a car each or in one car, every 10 s one or both
    die and come back: no crash, no kind of error line that playing alone does not write."""
    seconds = int(os.environ.get("JAK3_LONG", "300"))
    places = ("waspala-start", "ctyslumb-start", "desert-start")
    arm()

    def play(limit, players):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            for p in pads[:players]:
                p.stick("l", random.uniform(-1, 1), random.uniform(-1, 1))
                p.stick("r", random.uniform(-1, 1), 0.0)
                press(p, random.choice(("cross", "square", "circle", "r1", "r2", "triangle")))
                p.button("cross", random.random() < 0.5)  # gas
            time.sleep(0.4)
        for p in pads[:players]:
            p.neutral()

    def cars(place, players):
        kinds = {"ctyslumb-start": ("h-car-a", "h-car-c", "h-bike-a"), "desert-start": ("v-snake", "v-scorpion", "v-turtle")}
        if place not in kinds:
            return
        no_cars()
        for i in range(players):
            park(random.choice(kinds[place]), i, *PARKING[place][i])
        time.sleep(1)
        how = random.choice(("walk", "each", "together")) if players == 2 else "each"
        for p in range(1, players + 1) if how != "walk" else ():
            ride(p, p - 1 if how == "each" else 0)
            time.sleep(1.5)
        seats[how] = seats.get(how, 0) + 1

    seats = {}
    for place in places:  # what is normal with one player
        go(place)
        cars(place, 1)
        play(12, 1)
    known, size = noise(t.log("gk")), len(t.log("gk"))
    alive = lambda s: len(s) == 2 and not any("death" in v[0] or "spawn" in v[0] or "continue" in v[0] for v in s.values())
    died = {1: 0, 2: 0, 3: 0}
    for place in places:
        both(place)
        end = time.monotonic() + seconds / len(places)
        while time.monotonic() < end:
            cars(place, 2)
            play(min(10, max(1, end - time.monotonic())), 2)
            if "@UP" not in ev('(format #t "@UP~%")', 10):
                check(f"{place}: the game runs", False)
                return
            who, spawns = random.choice((1, 2, 3)), t.log("gk").count("[coop] player ")
            for p in (1, 2):
                if who & p:
                    kill(p, random.choice(("endlessfall", "generic")))
            seen, limit = {}, time.monotonic() + 18
            while not (alive(seen) and t.log("gk").count("[coop] player ") > spawns) and time.monotonic() < limit:
                time.sleep(0.3)
                seen = state()
                if time.monotonic() > limit - 9:  # who hangs somewhere has no place for the other: they climb up or let go
                    for p, v in seen.items():
                        if "grab" in v[0]:
                            press(pads[p - 1], random.choice(("cross", "circle")))
            died[who] += 1
            if not alive(seen) or t.log("gk").count("[coop] player ") <= spawns:
                check(f"{place}: back after a death ({who}, 3 is both)", False, seen)
                print("".join(l + "\n" for l in ev(WHY_AWAY).split("\n") if l.startswith("@W")))
                both(place)
        check(f"{place}: the game runs", True)
    # the game's own, also alone: Jak's streamed animations are swapped in the frame that drew one of them (he is put on another first)
    new = {n for n in noise(t.log("gk")[size:]) - known if "anim-decomp: removing cache entry" not in n}
    check("no new kind of error line", not new, sorted(new) or f"(deaths of player 1, 2, both: {list(died.values())}, rounds: {seats})")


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


CAR = "(the-as vehicle (handle->process (-> *coop-cars* {})))"


def no_cars():
    """Remove every vehicle: they outlive a restart and would stand in the way."""
    ev("(define *coop-cars* (new 'global 'array 'handle 2))")
    ev("""(begin (dotimes (i 2) (set! (-> *coop-cars* i) (the-as handle #f)))
      (when (and (nonzero? *vehicle-manager*) *vehicle-manager*) (let ((c (-> *vehicle-manager* child))) (while c (let ((n (-> c 0 brother)))
        (if (type? (-> c 0) vehicle) (deactivate (-> c 0))) (set! c n))))) 0)""")


def park(car, i=0, side=5, ahead=0):
    """A parked car of the world as car i, facing as player 1 does, this many metres beside and ahead of them."""
    ev(f"""(let ((p (new 'static 'traffic-object-spawn-params)) (c (-> (coop-player-target 0) control)) (o (new 'stack 'vector)))
      (set-vector! o (meters {side}) (meters 1.5) (meters {ahead}) 1.0) (vector-orient-by-quat! o o (-> c quat))
      (vector+! (-> p position) (-> c trans) o) (quaternion-copy! (-> p rotation) (-> c quat)) (set! (-> p behavior) (the-as uint 0))
      (set! (-> p id) (the-as uint 0)) (set! (-> p flags) (traffic-spawn-flags))
      (set! (-> *coop-cars* {i}) (process->handle (vehicle-spawn (vehicle-type {car}) p))) 0)""")


def beside_car(player, x, y, z, car=CAR.format(0)):
    """Put a player at a place given in the car's own axes, in metres."""
    ev(f"""(let ((v {car}) (o (new 'stack 'vector))) (when v
      (set-vector! o (meters {x}) (meters {y}) (meters {z}) 1.0) (vector-matrix*! o o (-> v node-list data 0 bone transform))
      (move-to-point! (-> (coop-player-target {player - 1}) control) o)) 0)""")


def ride(player, i=0):
    """Straight into car i, as its driver or the driver's passenger."""
    ev(f"(begin (send-event (coop-player-target {player - 1}) 'change-mode 'pilot {CAR.format(i)} 0 #f) 0)")


def car_of(player, car=CAR.format(0)):
    """Is the player in this car: "driver", "passenger" or their state"""
    out = ev(f"""(let ((p (coop-player-target {player - 1}))) (if p (format #t "@I ~D ~D ~A~%" (if (and {car} (focus-test? p pilot-riding)
      (= (handle->process (-> p pilot vehicle)) {car})) 1 0) (if (and (nonzero? (-> p pilot)) (-> p pilot passenger?)) 1 0) (-> p state name))))""")
    m = re.search(r"@I (\d) (\d) (\S+)", out)
    return "gone" if not m else m[3] if m[1] == "0" else ("driver", "passenger")[int(m[2])]


def aboard(limit, want, car=CAR.format(0)):
    """[what player 1 is, what player 2 is] in this car, as soon as it is `want` or after `limit` seconds"""
    end = time.monotonic() + limit
    while True:
        now = [car_of(p, car) for p in (1, 2)]
        if now == want or time.monotonic() > end:
            return now
        time.sleep(0.1)


def hold(pad, button, seconds):
    pad.button(button, True)
    time.sleep(seconds)
    pad.button(button, False)


PARKING = {"desert-start": ((5, 2), (-5, 2)), "ctyslumb-start": ((0, 7), (0, -8))}  # the street in the slums is narrow


def in_cars(place, *kinds):
    """Both players at a place, with these cars beside them."""
    go(place)
    # whoever drives into people in the city has the guards after them
    ev("(begin (when *traffic-manager* (send-event *traffic-manager* 'disable-spawning) (send-event *traffic-manager* 'deactivate-all)) 0)")
    no_cars()
    ev("(begin (coop-start) 0)")
    standing(8, 1, 2)
    for i, kind in enumerate(kinds):
        park(kind, i, *PARKING[place][i])
    time.sleep(1.2)


def gun(car=CAR.format(0)):
    """(the turret's angle in degrees, the time of the last shot)"""
    m = re.search(r"@G (-?[\d.]+) (\d+)", ev(f'(format #t "@G ~f ~D~%" (* 0.0054931640625 (-> (the-as wvehicle {car}) gun-yaw)) (-> (the-as wvehicle {car}) shoot-time))'))
    return float(m[1]), int(m[2])


def at_rest(limit=6):
    """The state once nobody moves any more: a car rolls on for a while."""
    end, a = time.monotonic() + limit, state()
    while True:
        time.sleep(0.4)
        b = state()
        if all(dist(a, b, p) < 0.1 for p in (1, 2)) or time.monotonic() > end:
            return b
        a = b


def throttle(cars=2):
    """How far the throttle of cars 0 and 1 is open"""
    return [float(v) for v in re.findall(r"@T (-?[\d.]+)", ev(f"""(dotimes (i {cars}) (format #t "@T ~f~%" (-> {CAR.format("i")} controls throttle)))"""))]


def own_cars(pads, place, kinds):
    in_cars(place, *kinds)
    ride(1, 0)
    ride(2, 1)
    time.sleep(2.5)
    a = [aboard(2, ["driver", "target-pilot-stance"]), aboard(2, ["target-pilot-stance", "driver"], CAR.format(1))]
    check(f"{place}: each drives their own", a == [["driver", "target-pilot-stance"], ["target-pilot-stance", "driver"]], a)
    for me in (1, 2):
        a = at_rest()
        pads[me - 1].button("cross", True)
        time.sleep(0.5)
        gas = throttle()
        time.sleep(0.4)
        pads[me - 1].button("cross", False)
        way = dist(a, state(), me)
        check(f"{place}: pad {me} drives only player {me}'s", way > 1.5 and gas[me - 1] > 0.5 and gas[2 - me] == 0, f"({way:.1f} m, throttles {gas})")
    a = at_rest()
    for p in pads:
        p.button("cross", True)
    time.sleep(0.5)
    gas = throttle()
    time.sleep(0.4)
    for p in pads:
        p.button("cross", False)
    b = state()
    check(f"{place}: both drive at once", max(dist(a, b, 1), dist(a, b, 2)) > 1.5 and min(gas) > 0.5, f"({dist(a, b, 1):.1f} m, {dist(a, b, 2):.1f} m, throttles {gas})")


def together(pads, place, kind, me, side):
    """Player `me` drives, the other one gets in and out again with triangle."""
    other, driver, partner = 3 - me, pads[me - 1], pads[2 - me]
    seats = ["driver", "passenger"] if me == 1 else ["passenger", "driver"]
    in_cars(place, kind)
    ride(me)
    time.sleep(2)
    beside_car(other, side, 0.5, 0)
    time.sleep(0.5)
    press(partner, "triangle")
    now = aboard(4, seats)
    check(f"{kind}: player {other} gets in beside player {me}", now == seats, now)
    if now != seats:
        return
    partner.button("cross", True)
    time.sleep(0.6)
    gas = throttle(1)
    partner.button("cross", False)
    check(f"{kind}: pad {other} does not drive", gas == [0], f"(throttle {gas})")
    b = state()
    hold(driver, "cross", 0.8)
    c = state()
    check(f"{kind}: pad {me} drives both", dist(b, c, 1) > 2 and dist(b, c, 2) > 2, f"({dist(b, c, 1):.1f} m, {dist(b, c, 2):.1f} m)")
    hold(driver, "square", 0.6)  # a hover car would glide on, out over the canal
    if kind == "v-scorpion":
        time.sleep(1)
        g0 = gun()
        driver.stick("r", 1.0, 0.0)
        time.sleep(0.7)
        driver.neutral()
        press(driver, "r1")
        time.sleep(0.4)
        g1 = gun()
        partner.stick("r", 1.0, 0.0)
        time.sleep(0.7)
        partner.neutral()
        time.sleep(0.3)
        press(partner, "r1")
        time.sleep(0.4)
        g2 = gun()
        check(f"{kind}: the driver neither turns nor fires the gun", abs(g1[0] - g0[0]) < 5 and g1[1] == g0[1], (g0, g1))
        look = re.search(r"@A (-?[\d.]+)", ev(f"""(let ((prev (coop-switch-context {other - 1})) (m (new 'stack 'matrix)))
          (matrix-transpose! m (-> {CAR.format(0)} rbody matrix)) (matrix*! m (camera-matrix) m) (coop-switch-context prev)
          (format #t "@A ~f~%" (* 0.0054931640625 (atan (-> m fvec x) (-> m fvec z)))))"""))
        off = abs((g2[0] - float(look[1]) + 180) % 360 - 180)
        check(f"{kind}: the passenger fires where they look", g2[1] > g1[1] and abs(g2[0] - g1[0]) > 20 and off < 10, (g1, g2, look[1]))
    press(partner, "triangle")
    end = time.monotonic() + 4
    now = aboard(0, [])
    while (now[other - 1] == "passenger" or "get-off" in now[other - 1]) and time.monotonic() < end:
        now = aboard(0, [])
    check(f"{kind}: player {other} gets out, the driver stays", now[me - 1] == "driver" and "pilot" not in now[other - 1] and now[other - 1] != "passenger", now)
    beside_car(other, side, 0.5, 0)
    time.sleep(0.5)
    press(partner, "triangle")
    now = aboard(4, seats)
    check(f"{kind}: in again", now == seats, now)
    press(driver, "triangle")
    now = aboard(5, ["target-stance"] * 2)
    # a hover car may have drifted over the canal, or hang over who got out
    check(f"{kind}: both get out with the driver", set(now) <= {"target-stance", "target-duck-stance", "target-swim-stance", "target-swim-walk"}, now)


def garage(pads, late=False):
    """Both take a turtle, the first car of the game, from the same spot of the garage. Late: player 2 joins when player 1 has theirs."""
    mine = "(the-as vehicle (handle->process (-> {} handle-by-vehicle-type 12)))".format
    tables = ("*vehicle-info*", "*coop-vehicle-info*")
    no_cars()
    go("ctyslumb-start")  # a garage that is loaded anew
    go("wasdoors-desert")
    ev("(begin (logior! (-> *game-info* vehicles) (game-vehicles v-turtle)) 0)")  # a start takes what the save has not won
    if not late:
        ev("(begin (coop-start) 0)")
        standing(8, 1, 2)
    time.sleep(1)
    for me in (1, 2):
        if late and me == 2:
            ev("(begin (coop-start) 0)")
            time.sleep(3)
        # the parked one is in whichever table was free
        parked = [mine(k) for k in tables if "@P1" in ev(f'(format #t "@P~D~%" (if (and {mine(k)} (not (logtest? (-> {mine(k)} v-flags) (vehicle-flag coop-taken)))) 1 0))')]
        check(f"garage: one turtle waits for player {me}{', who joined later' if late and me == 2 else ''}", len(parked) == 1, parked)
        if not parked:
            break
        beside_car(me, -4, 0.5, 0, parked[0])
        time.sleep(0.7)
        press(pads[me - 1], "triangle")
        time.sleep(2.5)
        hold(pads[me - 1], "cross", 1.3 if me == 1 else 0.6)
        time.sleep(1.5)
    now = [car_of(1, mine(tables[0])), car_of(2, mine(tables[1]))]
    check("garage: each has their own turtle, player 1's is the one missions ask for", now == ["driver"] * 2, now)
    ev("(begin (set! (-> *game-info* vehicles) (game-vehicles)) 0)")


def test_garage(pads):
    """Two of the same car."""
    garage(pads, late=True)
    garage(pads)
    h = t.huds()
    check("garage: health and turbo of their own car in both halves", all(len([k for k in h[p] if "vehicle" in k]) == 2 for p in (1, 2)), h)


def test_cars(pads):
    """The desert: each in their own car, then together with player 1 as the driver, then player 2; the passenger has the gun."""
    own_cars(pads, "desert-start", ("v-turtle", "v-turtle"))
    for me in (1, 2):
        together(pads, "desert-start", "v-scorpion", me, 3)


def test_cars_city(pads):
    """The same in the city."""
    own_cars(pads, "ctyslumb-start", ("h-car-b", "h-bike-a"))
    together(pads, "ctyslumb-start", "h-car-a", 1, 3)
    together(pads, "ctyslumb-start", "h-car-c", 2, 3)


def test_cars_off(pads):
    """Co-op ends while player 1 is player 2's passenger."""
    in_cars("ctyslumb-start", "h-car-b")
    ride(2)
    time.sleep(2)
    ride(1)
    now = aboard(4, ["passenger", "driver"])
    ev("(begin (coop-stop) 0)")
    after = aboard(5, ["target-stance", "gone"])
    check("co-op off: the passenger stands on the street", now == ["passenger", "driver"] and after == ["target-stance", "gone"], (now, after))
    a = state()
    pads[0].stick("l", 0.0, 1.0)
    time.sleep(1)
    pads[0].neutral()
    check("co-op off: player 1 walks on", dist(a, state(), 1) > 1)


def wreck(how):
    """What happens to car 0: it takes too many hits, or lies in the water"""
    car = CAR.format(0)
    ev({"explodes": f"(begin (set! (-> {car} hit-points) -0.2) 0)",
        "sinks": f"(begin (go-process {car} (method-of-object (the-as wvehicle {car}) sink)) 0)",
        "turns over": f"(begin (quaternion-rotate-local-z! (-> {car} rbody rot) (-> {car} rbody rot) (degrees 180)) (+! (-> {car} rbody position y) (meters 2)) 0)"}[how])


def test_car_deaths(pads):
    """Deaths in a car leave the world alone. The passenger comes back into the seat, the driver beside the passenger."""
    for place, kind in (("desert-start", "v-snake"), ("ctyslumb-start", "h-car-a")):
        for dead in (2, 1):
            in_cars(place, kind)
            ride(1)
            time.sleep(2)
            ride(2)
            aboard(4, ["driver", "passenger"])
            n = int(settings()[5])
            kill(dead, "generic")
            time.sleep(1.2)
            stopped = settings()[3]
            if dead == 2:
                now = aboard(8, ["driver", "passenger"])
                check(f"{kind}: the passenger dies and comes back into the seat", now == ["driver", "passenger"], now)
            else:
                beside_each_other(f"{kind}: the driver dies")
            after = settings()
            check(f"{kind}: the world doesn't stop, nothing is reset", stopped == "0" and after[3] == "0" and int(after[5]) - n in (0, 1), (n, stopped, after))


def beside_each_other(what, near=None):
    s = standing(14, 1, 2)
    gap = dist({1: s[1]}, {1: s[2]}, 1) if len(s) == 2 else -1
    check(f"{what}: both stand beside each other", [v[0] for v in s.values()] == ["target-stance"] * 2 and 0.5 < gap < 8, (f"{gap:.1f} m", s))
    if near:
        far = dist({1: near[1]}, {1: s[1]}, 1)
        check(f"{what}: where it was, not at the checkpoint", far < 40, f"({far:.1f} m)")
    return s


def test_wrecks(pads):
    """The car explodes, sinks or turns over with both in it: both come back there."""
    for how in ("explodes", "sinks", "turns over"):
        in_cars("desert-start", "v-snake")
        ride(1)
        time.sleep(2)
        ride(2)
        aboard(4, ["driver", "passenger"])
        hold(pads[0], "cross", 3)  # away from the checkpoint
        time.sleep(1.5)
        a, n = state(), settings()
        wreck(how)
        if how == "turns over":
            time.sleep(8)
            now = aboard(1, ["driver", "passenger"])
            check("turns over: rights itself, both still in it", now == ["driver", "passenger"], now)
            continue
        time.sleep(2)
        s = beside_each_other(how, a)
        check(f"{how}: nobody is left in the car, nothing is reset", settings()[:5] == NORMAL and aboard(0, []) == ["target-stance"] * 2, (n, settings()))


def test_cars_join(_pads):
    """Co-op starts while player 1 drives: player 2 comes into the free seat, or stands beside a car with one seat."""
    for kind, want in (("v-snake", "passenger"), ("v-turtle", "target-stance")):
        go("desert-start")
        no_cars()
        park(kind, 0, *PARKING["desert-start"][0])
        time.sleep(1.2)
        ride(1)
        time.sleep(2.5)
        ev("(begin (coop-start) 0)")
        now = aboard(8, ["driver", want])
        time.sleep(1)
        s = state()
        check(f"{kind}: co-op starts, player 2 is there", now == ["driver", want] and apart(s) < 8, (now, f"{apart(s):.1f} m", s))
        screen(f"join-{kind}")


def test_cars_distance(pads):
    """In the desert a driver may be 400 m away. Then player 2 comes back, and their car stops."""
    in_cars("desert-start", "v-snake")
    ride(2)
    time.sleep(2)
    car, far, near, end = CAR.format(0), 0, False, time.monotonic() + 25
    pads[1].button("cross", True)
    while time.monotonic() < end:
        m = re.search(r"@D (\S+) (\S+)", ev(f'(format #t "@D ~f ~f~%" (-> {car} rbody matrix fvec x) (-> {car} rbody matrix fvec z))'))
        off = (math.atan2(float(m[1]), float(m[2])) - math.radians(45) + math.pi) % (2 * math.pi) - math.pi  # open desert
        pads[1].stick("l", max(-1, min(1, off * 1.5)), 0.0)
        s = state()
        near = far > 200 and apart(s) < 10
        if near:
            break
        far = max(far, apart(s))
        time.sleep(0.1)
    pads[1].neutral()
    pads[1].button("cross", False)
    s = standing(5, 1, 2)
    check("player 2 drives away and comes back", near and 340 < far < 420 and 0.5 < apart(s) < 3, f"(farthest {far:.0f} m, then {apart(s):.1f} m)")
    speed = None
    for _ in range(12):
        time.sleep(0.5)
        m = re.search(r"@V (\S+) (\S+)", ev(f'(if {car} (format #t "@V ~A ~f~%" (-> {car} state name) (* 0.00024414 (vector-length (-> {car} root transv)))) (format #t "@V gone 0.0~%"))'))
        speed = (m[1], float(m[2]))
        if speed[1] < 0.5:
            break
    check("their car has stopped, without a driver", speed[0] != "player-control" and speed[1] < 0.5, speed)


def test_cars_touch(pads):
    """A car nobody drives hurts the player under it, not the other one; bumping into the partner does not kill."""
    health = lambda: [float(v) for v in re.findall(r"@H (\S+)", ev('(dotimes (i 2) (format #t "@H ~f~%" (-> (coop-player-target i) fact health)))'))]  # noqa: E731
    in_cars("desert-start", "v-snake")
    before = health()
    for _ in range(3):  # run into it
        beside_car(2, 4, 0.5, 0)
        ev(f"""(let ((v (new 'stack 'vector)) (c (-> (coop-player-target 1) control))) (vector-! v (-> {CAR.format(0)} root trans) (-> c trans)) (set! (-> v y) 0.0)
          (vector-normalize! v (meters 12)) (vector-copy! (-> c transv) v) 0)""")
        time.sleep(0.6)
    check("player 2 runs into a parked car: no harm", health() == before, (before, health()))
    under = lambda: re.search(r"@U (\d)", ev(f'(format #t "@U ~D~%" (if (= (coop-player-under {CAR.format(0)}) (coop-player-target 1)) 2 1))'))[1]  # noqa: E731
    who = []
    for me in (2, 1):
        beside_car(me, 0, 1.5, 0)
        beside_car(3 - me, 9, 0.5, 0)
        who.append(under())
    check("the crush of a car goes to the player under it", who == ["2", "1"], who)
    time.sleep(1)
    in_cars("desert-start", "v-snake")
    ride(1)
    time.sleep(2)
    beside_car(2, 0, 0.5, 6)
    time.sleep(0.3)
    a = health()
    hold(pads[0], "cross", 0.35)
    time.sleep(0.8)
    s, b = state(), health()
    check("player 1 bumps into player 2 while setting off: player 2 lives", len(b) == 2 and b[1] > 0 and "death" not in s[2][0], (a, b, s[2][0]))


def test_turrets(pads):
    """Each player on a turret of the forest, with their own pad. The turrets belong to a mission: they are made here."""
    tur = '(the-as target-turret (process-by-name "for-turret-{}" *active-pool*))'.format
    mine = {1: tur(1), 2: tur(3)}
    both("foresta-start")
    ev("""(begin (process-spawn-function process (lambda () (set-setting! 'borrow '((foresta 0 lformach display)) 0.0 0)
      (suspend-for (seconds 40)) (none)) :name "coop-borrow") 0)""")
    wait("the turrets' level", "(format #t \"@~A~%\" (level-status? *level* 'lformach #f))", "@active", 25)
    ev("""(begin (dotimes (i 2) (let ((e (entity-by-name (if (= i 0) "for-turret-1" "for-turret-3")))) (if e (entity-birth-no-kill e)))) 0)""")
    time.sleep(1)
    turn = lambda: [float(v) for v in re.findall(r"@Y (\S+)", ev("(begin " + " ".join(f'(format #t "@Y ~f~%" (* 0.0054931640625 (-> {mine[p]} roty)))' for p in (1, 2)) + " 0)"))]  # noqa: E731
    try:
        for me in (2, 1):  # they need not be near each other: player 1 is moved last, at once
            ev(f"""(let ((t {mine[me]}) (o (new 'stack 'vector))) (set-vector! o 0.0 (meters 1) (meters -3.5) 1.0)
              (vector-orient-by-quat! o o (-> t root quat)) (vector+! o o (-> t root trans)) (move-to-point! (-> (coop-player-target {me - 1}) control) o) 0)""")
        time.sleep(0.8)
        for me in (1, 2):
            press(pads[me - 1], "triangle")
        time.sleep(3)
        s = state()
        check("both sit on a turret", all("turret" in s[p][0] for p in (1, 2)), s)
        screen("turrets")
        for me in (1, 2):
            a = turn()
            pads[me - 1].stick("l", 1.0, 0.0)
            time.sleep(0.8)
            pads[me - 1].neutral()
            time.sleep(1.5)  # it turns on for a moment
            b = turn()
            moved = [abs(x - y) for x, y in zip(a, b)]
            check(f"pad {me} turns only player {me}'s turret", moved[me - 1] > 5 and moved[2 - me] < 0.5, moved)
        for me in (1, 2):
            press(pads[me - 1], "triangle")
        s = standing(5, 1, 2)
        check("both get off again", all(s[p][0] == "target-stance" for p in (1, 2)), s)
    finally:
        ev('(begin (let ((p (process-by-name "coop-borrow" *active-pool*))) (if p (deactivate p))) 0)')


def test_streets(pads):
    """Crowds around both players, more than 100 m apart, in the city and in Spargus: nobody appears in front of either."""
    def street():
        """Player 2 onto the street with ground that is farthest from player 1, up to 145 m: the distance in metres"""
        out = ev("""(let ((q (new 'static 'collide-query)) (p1 (-> (coop-player-target 0) control trans)) (best (new 'static 'vector)) (far 0.0))
          (dotimes (k 2) (let ((info (-> *traffic-engine* level-data-array k city-info))) (when (and info (nonzero? info))
            (dotimes (i (the int (-> info segment-count))) (let* ((c (-> info segment-array i vertex 0)) (d (vector-vector-xz-distance c p1)))
              (when (and (= (-> info segment-array i tracker-id) 1) (> d far) (< d (meters 145)) (< (fabs (- (-> c y) (-> p1 y))) (meters 25)))
                (set-vector! (-> q start-pos) (-> c x) (+ (-> c y) (meters 2)) (-> c z) 1.0)
                (set-vector! (-> q move-dist) 0.0 (meters -5) 0.0 1.0)
                (set! (-> q best-other-tri intersect y) -1000000000.0)
                (coop-probe q (meters 0.3))
                (when (> (-> q best-other-tri intersect y) (meters -100))
                  (set! far d) (set-vector! best (-> c x) (+ (-> q best-other-tri intersect y) (meters 0.5)) (-> c z) 1.0))))))))
          (if (> far 0.0) (move-to-point! (-> (coop-player-target 1) control) best))
          (format #t "@D ~M~%" far))""")
        return float(re.search("@D " + NUM, out)[1])

    def near(p):
        """People and vehicles of the traffic within 70 m of a player"""
        return int(re.search(r"@N (\d+)", ev(f"""(let ((n 0) (at (-> (coop-player-target {p}) control trans)))
          (dotimes (k 2) (let ((tr (-> *traffic-engine* tracker-array k))) (dotimes (i (the int (-> tr active-object-count)))
            (let ((p (the-as process-drawable (handle->process (-> tr active-object-list i)))))
              (if (and p (< (vector-vector-distance (-> p root trans) at) (meters 70))) (+! n 1))))))
          (format #t "@N ~D~%" n))"""))[1])

    # counts who is new in the traffic since the last frame, and who of them is in one of the views (houses do not hide them here)
    ev("""(begin (define *coop-new* 0) (define *coop-popped* 0) 0)""")
    def watch():
        stop()
        ev("""(process-spawn-function process (lambda :behavior process ()
          (let ((old (new 'static 'array int32 252)) (first #t))
            (while #t
              (dotimes (k 2) (let ((tr (-> *traffic-engine* tracker-array k)))
                (dotimes (i (the int (-> tr active-object-count)))
                  (let ((p (the-as process-drawable (handle->process (-> tr active-object-list i)))) (known #f))
                    (when p
                      (dotimes (j 126) (if (= (the int (-> p pid)) (-> old (+ j (* k 126)))) (set! known #t)))
                      (when (and (not known) (not first))
                        (+! *coop-new* 1)
                        (if (coop-traffic-visible? (-> p root trans) (the-as uint k)) (+! *coop-popped* 1))))))
                (dotimes (i 126)
                  (let ((p (if (< i (the int (-> tr active-object-count))) (handle->process (-> tr active-object-list i)) (the-as process #f))))
                    (set! (-> old (+ i (* k 126))) (if p (the int (-> p pid)) 0))))))
              (set! first #f)
              (suspend)))
          (none)) :name "coop-streets-watch")""")

    def stop():
        ev('(let ((p (process-by-name "coop-streets-watch" *active-pool*))) (if p (deactivate p)) 0)')

    try:
        for place in ("ctyslumb-start", "wascitya-start"):
            both(place)
            time.sleep(3)
            far = street()
            time.sleep(2)
            s = standing(5, 1, 2)
            ev("(begin (set! *coop-new* 0) (set! *coop-popped* 0) 0)")
            watch()
            counts = []
            end = time.monotonic() + 40  # both streets fill up after an arrival
            while min(near(0), near(1)) < 4 and time.monotonic() < end:
                time.sleep(1.5)
            for pad in pads:  # look around: streets come into view and go
                pad.stick("r", 0.6, 0.0)
            for _ in range(10):
                time.sleep(1.5)
                counts.append((near(0), near(1)))
            for pad in pads:
                pad.neutral()
            n = [sum(c[i] for c in counts) / len(counts) for i in (0, 1)]
            check(f"{place}: people around both players", far > 90 and min(n) >= 3, f"({far:.0f} m apart, {n[0]:.1f} and {n[1]:.1f}, {s.get(2)})")
            new, popped = re.search(r"@C (\d+) (\d+)", ev('(format #t "@C ~D ~D~%" *coop-new* *coop-popped*)')).groups()
            check(f"{place}: no more appear in a view than alone", int(new) > 0 and int(popped) <= 0.03 * int(new), f"({new} came, {popped} of them in a view)")
            stop()  # the traffic goes away with the city
            rate = lambda: int(re.search(r"@F (\d+)", ev('(format #t "@F ~D~%" (-> *display* base-clock integral-frame-counter))'))[1])  # noqa: E731
            a, start = rate(), time.monotonic()
            time.sleep(4)
            fps = (rate() - a) / (time.monotonic() - start)
            check(f"{place}: 60 frames per second", fps > 57, f"({fps:.1f})")
            screen(f"streets-{place[:8]}")
    finally:
        stop()


def put(player, x, y, z):
    """The player stands there, in metres."""
    ev(f"""(begin (move-to-point! (-> (coop-player-target {player - 1}) control) (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0)) 0)""")


def used(name):
    """A thing of the world: its state, height, who uses it (1, 2, or 0 for nobody) and who is held by anything."""
    m = re.search(r"@O (\S+) (\S+) (\S+) (\S+) (\S+)", ev(f"""(let ((p (the-as process-drawable (process-by-name "{name}" *active-pool*))) (held 0))
      (dotimes (i 2) (let ((tgt (coop-player-target i))) (if (and tgt (focus-test? tgt grabbed)) (+! held (+ i 1)))))
      (if p (format #t "@O ~A ~M ~D ~D ~D~%" (-> p state name) (-> p root trans y) (coop-use-player p) held 0) (format #t "@O none 0.0 -1 ~D 0~%" held)))"""))
    return m[1], float(m[2]), int(m[3]) + 1, int(m[4])


def used_until(name, ok, limit):
    end = time.monotonic() + limit
    u = used(name)
    while not ok(u) and time.monotonic() < end:
        time.sleep(0.3)
        u = used(name)
    return u


LIFT = "waspala-elevator-2"


def walk_to(pad, player, points, limit, drives=False):
    """Walk, or drive with Cross held, through these points (x, z), with the camera's direction in mind. The state at the end"""
    end, points = time.monotonic() + limit, list(points)
    if drives:
        pad.button("cross", True)
    while points and time.monotonic() < end:
        s = state()
        if player in s:
            x, _, z, cx, cz = s[player][1]
            gx, gz, fx, fz = points[0][0] - x, points[0][1] - z, x - cx, z - cz
            if math.hypot(gx, gz) < (8 if drives else 3):
                points.pop(0)
                continue
            n = math.hypot(gx, gz) * (math.hypot(fx, fz) or 1)
            ahead, right = (gx * fx + gz * fz) / n, (gz * fx - gx * fz) / n
            pad.stick("l", max(-1, min(1, right * 1.5)) if drives else right, 0 if drives else ahead)
        time.sleep(0.05)
    pad.neutral()
    return state()


def test_borders(pads):
    """Player 2 goes ahead into a district player 1 is still far from: it is there. Where it is not, they come back beside
    player 1 without a death."""
    def shown(level):
        return "@S active" in ev(f"""(format #t "@S ~A~%" (level-status? *level* '{level} #f))""")

    def put(player, x, y, z):
        ev(f"(begin (move-to-point! (-> (coop-player-target {player - 1}) control) (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0)) 0)")

    def who(player):
        """(process, health)"""
        m = re.search(r"@W (\d+) (\S+)", ev(f'(let ((p (coop-player-target {player - 1}))) (if p (format #t "@W ~D ~f~%" (-> p pid) (-> p fact health))))'))
        return m and m.groups()

    def back(what, a, seat=False):
        """Player 2 is a new process beside player 1, or in their car, as healthy as before: they never died"""
        end, dead, s = time.monotonic() + 12, False, state()
        while time.monotonic() < end:
            s, now = state(), who(2)
            dead = dead or s.get(2, ("",))[0] == "target-death"
            if now and now[0] != a[0] and (aboard(0, ["driver", "passenger"]) == ["driver", "passenger"] if seat else 0.5 < apart(s) < 4):
                break
            time.sleep(0.1)
        now, s = who(2), state()
        check(what, not dead and now and now[0] != a[0] and now[1] == a[1] and 0 <= apart(s) < 6, f"({apart(s):.1f} m apart, {a} -> {now}, died: {dead}, {[s[i][0] for i in sorted(s)]})")

    def hide(level):
        """As if player 2 had come there on another way"""
        ev(f"(begin (set! *coop-ahead* #f) (want-display-level *load-state* '{level} #f) 0)")

    # the street from slums A to industry B; the plane that shows it is at (1016, 344), its ground begins at z 385
    street = (1030, 345), (1060, 335), (1092, 345), (1095, 380), (1095, 425)
    both("ctysluma-bbush-2")
    put(1, 1000, 8, 330)
    put(2, 1000, 8, 334)
    time.sleep(1.5)
    check("city: the next district is not there yet", not shown("ctyindb"))
    a = who(2)
    s = walk_to(pads[1], 2, street, 45)
    check("city: player 2 walks into the next district", shown("ctyindb") and who(2) == a and s[2][1][1] > 4 and s[2][1][2] > 415 and apart(s) > 100,
          f"({apart(s):.0f} m apart, {s.get(2)}, {a} -> {who(2)})")
    walk_to(pads[0], 1, ((1030, 345), (1000, 330)), 20)
    time.sleep(1)
    s = state()
    check("city: player 1 crosses the plane and turns back, the district stays", shown("ctyindb") and who(2) == a and s[2][1][1] > 4, f"({s.get(2)})")
    hide("ctyindb")
    back("city: without the district player 2 comes back", a)
    both("ctysluma-bbush-2")
    put(1, 1000, 8, 330)
    put(2, 1095, 8, 375)
    time.sleep(1)
    hide("ctyindb")
    no_cars()
    park("h-car-a", side=0, ahead=5)
    time.sleep(1)
    ride(1)
    time.sleep(2)
    a = who(2)
    put(2, 1095, 8, 400)
    back("city: player 1 drives, player 2 comes back into the free seat", a, seat=True)
    both("ctysluma-bbush-2")
    put(1, 1095, 8, 375)
    time.sleep(1)
    hide("ctyindb")
    a = who(1)
    put(1, 1095, 8, 400)
    time.sleep(0.5)
    seen, end = set(), time.monotonic() + 6
    while time.monotonic() < end:
        seen.add(state().get(1, ("",))[0])
        time.sleep(0.1)
    check("player 1 falls out of the city: dies as before", "target-death" in seen, seen)
    # Spargus: the plane at (2072, -326), the ground of the other half begins at x 1995
    both("wascitya-bbush-wasa-5")
    put(1, 2112, 27, -290)
    put(2, 2112, 27, -300)
    time.sleep(1.5)
    a = who(2)
    check("Spargus: the other half is not there yet", not shown("wascityb"))
    s = walk_to(pads[1], 2, ((2095, -335), (2065, -343), (2040, -346), (2010, -345), (1990, -335), (1978, -310)), 45)
    check("Spargus: player 2 walks into the other half", shown("wascityb") and who(2) == a and s[2][1][0] < 1985 and apart(s) > 100, f"({apart(s):.0f} m apart, {s.get(2)})")
    a = who(2)
    kill(2, "endlessfall")
    time.sleep(0.3)
    check("a real pit still kills player 2", state().get(2, ("",))[0] == "target-death", state().get(2))
    standing(8, 1, 2)


def test_use(pads):
    """Player 2 uses the world with their own controller: the palace lift, a totem, the train to the city."""
    # alone on the lift: the other is far away and stays free, also when co-op ends on the way
    both("waspala-start")
    time.sleep(0.5)
    put(2, 1989.4, 243.3, -461.2)
    u = used_until(LIFT, lambda u: u[0] == "running" and u[1] < 236, 12)
    s = state()
    check("lift: goes with player 2 alone, player 1 stays free", u[0] == "running" and u[2] == 2 and u[3] == 2 and s[1][1][1] > 240, (u, s))
    ev("(begin (coop-stop) 0)")
    time.sleep(0.5)
    check("lift: co-op ends on the way, player 1 stays free", used(LIFT)[3] == 0 and state()[1][0].startswith("target-stance"), (used(LIFT), state()))

    # one on it, the other beside it: both go down
    both("waspala-start")
    used_until(LIFT, lambda u: u[0] == "waiting" and u[1] > 242, 40)  # it comes back up first
    put(2, 1994.5, 243.6, -452.5)
    put(1, 1989.4, 243.3, -461.2)
    u = used_until(LIFT, lambda u: u[1] < 225, 15)
    s = state()
    check("lift: takes the partner who stands beside it", u[3] == 3 and abs(s[1][1][1] - s[2][1][1]) < 1.5 and s[2][1][1] < 230, (u, s))
    u = used_until(LIFT, lambda u: u[0] != "running" and u[3] == 0, 40)
    time.sleep(1)
    s = state()
    check("lift: both are free below", u[3] == 0 and s[1][1][1] < 45 and s[2][1][1] < 45, (u, s))

    # a totem: whoever presses has it, although the other stands closer, and the other pad does nothing
    for me, pad, other in ((2, pads[1], pads[0]), (1, pads[0], pads[1])):
        both("ctyslumb-start")
        time.sleep(0.5)
        ev("""(set! (-> (get-current-task-event (-> (the-as burning-bush (process-by-name "burning-bush-27" *active-pool*)) task)) action) (game-task-action menu))""")
        ev(f"""(let* ((b (the-as process-drawable (process-by-name "burning-bush-27" *active-pool*))) (f (vector-z-quaternion! (new 'stack 'vector) (-> b root quat))) (v (new 'stack 'vector)))
          (dotimes (i 2) (vector+float*! v (-> b root trans) f (if (= i {me - 1}) (meters 3.5) (meters 2))) (+! (-> v y) (meters 0.3)) (move-to-point! (-> (coop-player-target i) control) v)) 0)""")
        time.sleep(1)
        press(pad, "triangle")
        u = used_until("burning-bush-27", lambda u: u[0] == "menu" and u[3], 4)
        check(f"totem: player {me} opens it", u[0] == "menu" and u[2] == me and u[3] == me, u)
        time.sleep(2.5)  # the camera glides to its place at the totem
        s = state()
        other.stick("r", 1.0, 0.0)
        other.stick("l", 0.0, -1.0)
        time.sleep(1.5)
        if me == 2:
            screen("use-totem")
        other.neutral()
        t = state()
        moved = {k: (dist(s, t, k), dist(s, t, k, 3, 5)) for k in s}
        check(f"totem: the other one walks and looks around, player {me} does not", min(moved[3 - me]) > 1 and max(moved[me]) < 0.5, moved)
        press(other, "triangle")
        time.sleep(1)
        u = used("burning-bush-27")
        check(f"totem: the other controller does not close it", u[0] == "menu" and u[3] == me, u)
        press(pad, "triangle")
        u = used_until("burning-bush-27", lambda u: u[0] == "idle" and not u[3], 6)
        check(f"totem: player {me} closes it, everyone is free", u[0] == "idle" and u[2] == 0 and u[3] == 0, u)

    # the train: player 2 takes both along
    both("desert-warp")
    time.sleep(1)
    before = state()
    # as after the mission that opens it
    ev("""(begin (set! (-> (the-as warp-gate (process-by-name "air-train-5" *active-pool*)) on-notice)
      '(quote ("ctyport-warp" (scene-play '("desert-air-train-in" "city-air-train-out")) #f (want-anim "desert-air-train-in")))) 0)""")
    ev("""(let ((t (the-as process-drawable (process-by-name "air-train-5" *active-pool*))) (v (new 'stack 'vector)) (p (-> (coop-player-target 0) control trans)))
      (vector-! v p (-> t root trans)) (set! (-> v y) 0.0) (vector-normalize! v (meters 6)) (vector+! v v (-> t root trans)) (set! (-> v y) (+ (-> p y) (meters 0.3)))
      (move-to-point! (-> (coop-player-target 1) control) v) 0)""")
    time.sleep(1)
    screen("use-train")
    press(pads[1], "triangle")
    u = used_until("air-train-5", lambda u: u[0] != "idle", 4)
    check("train: player 2 starts it", u[0] in ("use", "none"), u)
    end = time.monotonic() + 60
    s = before
    while time.monotonic() < end and not (len(s) == 2 and all(v[0] == "target-stance" for v in s.values()) and abs(s[1][1][0] - before[1][1][0]) > 200):
        time.sleep(1)
        s = state()
    time.sleep(2)
    s = state()
    check("train: both arrive", used("air-train-1")[3] == 0 and len(s) == 2 and abs(s[1][1][0] - before[1][1][0]) > 200 and abs(s[1][1][0] - s[2][1][0]) < 20, (before, s))


MANAGER = "(coop-test-manager)"


def watch_task(task):
    """MANAGER is from now on the task manager of this mission: others can run beside it"""
    ev(f"""(defun coop-test-manager () (let ((c (the-as connection (-> *task-manager-engine* alive-list next0))) (found (the-as task-manager #f)))
      (while (!= c (-> *task-manager-engine* alive-list-end))
        (if (string-prefix= "{task}" (-> (the-as task-manager (-> c param1)) node-info name)) (set! found (the-as task-manager (-> c param1))))
        (set! c (the-as connection (-> c next0)))) found))""")


def mission():
    """What the running mission, its failure, the scene and the players do"""
    text = ev(f"""(let ((c {MANAGER}) (f (get-resetter *resetter-control*)))
      (format #t "@M ~A" (if c (-> c state name) #f))
      (format #t " ~A ~A ~A" (if f (-> f state name) #f) *master-mode* (if *scene-player* (-> *scene-player* 0 state name) #f))
      (format #t " ~D ~D ~D" (-> *game-info* total-deaths) (-> *game-info* total-trys) (-> *coop* views))
      (dotimes (i 2) (let ((p (coop-player-target i))) (format #t " ~A" (cond ((not p) 'gone) ((focus-test? p dead) 'dead)
        ((focus-test? p grabbed) 'held) (else 'free))))) (format #t " ~D~%" (-> *coop-hold* solo)))""")
    keys = ("manager", "fail", "mode", "scene", "deaths", "tries", "views", "p1", "p2", "solo")
    return dict(zip(keys, (re.search(r"@M (.*)", text) or ["", ""])[1].split()))


def until(limit, ok):
    """The mission as soon as ok(mission), or after `limit` seconds"""
    end = time.monotonic() + limit
    while True:
        m = mission()
        if (m and ok(m)) or time.monotonic() > end:
            return m
        time.sleep(0.1)


def play(task):
    """Start a mission as the debug menu does, both players at its checkpoint"""
    import jak3_missions
    watch_task(task)
    jak3_missions.start(task)
    m = until(5, lambda m: m["manager"] == "active")
    check(f"{task} runs", m.get("manager") == "active", m)
    return m["p1"], m["p2"], settings()[:5]


def gap(s):
    return dist({1: s[1]}, {1: s[2]}, 1) if len(s) == 2 else -1


def test_mission_rules(pads):
    """One dead: the mission goes on. Both dead, or failed for another reason: it starts again once, with both."""
    asks, tells = "wascity-gungame", "forest-kill-plants"  # fails with the question to try again; with a message only

    def event(what):
        ev(f"(begin (send-event {MANAGER} '{what}) 0)")

    def pid():
        return int(re.search(r"@I (\d+)", ev('(let ((p (coop-player-target 0))) (format #t "@I ~D~%" (if p (-> p pid) 0)))'))[1])

    given_up = "free", "free", NORMAL  # before the mission, without its task manager

    def again(what, before, normal, limit=12):
        """The mission has started again, or is given up: once, beside each other, and all is as it was"""
        manager = "#f" if normal is given_up else "active"
        seen, end = [], time.monotonic() + limit
        while time.monotonic() < end:
            if (now := pid()) not in (0, before, *seen):
                seen.append(now)
            m = mission()
            if seen and m["fail"] == "#f" and (m["p1"], m["p2"]) == normal[:2]:
                break
            time.sleep(0.1)
        time.sleep(2)
        s, m, now = state(), mission(), pid()
        check(f"{what}: starts again once, both together", seen == [now] and (m["manager"], m["fail"], m["p1"], m["p2"]) == (manager, "#f", *normal[:2]) and
              0 <= gap(s) < 10, f"({len(seen)} start(s), {gap(s):.1f} m apart, {m})")
        check(f"{what}: settings back", settings()[:5] == normal[2], settings())

    timer = f"""(let* ((m {MANAGER}) (h (handle->process (-> m hud-timer)))) (format #t "@T ~D ~D ~D ~D~%" (if h (-> h pid) 0)
      (if h (coop-owner-player h) 9) (-> m start-time) (logand (-> m info mask) (task-manager-mask time-limit))))"""
    play("mine-blow")
    a = re.search(r"@T (\d+) (-?\d) (\d+) (\d+)", ev(timer)).groups()
    for me in (1, 2):
        before = mission()
        kill(me, "generic")
        time.sleep(0.6)
        if me == 1:  # the train takes the timer away by itself after 8 s
            b = re.search(r"@T (\d+) (-?\d) (\d+) (\d+)", ev(timer)).groups()
            check("the mission's timer outlives player 1, in the first view", a == b and a[0] != "0" and a[1] != "1", f"{a} -> {b}")
        m = mission()
        check(f"player {me} dies: the mission goes on", (m["manager"], m["fail"], m[f"p{me}"], m[f"p{3 - me}"]) == ("active", "#f", "dead", "free"), m)
        standing(8, 1, 2)
        m = mission()
        check(f"player {me} is back: the mission still runs", (m["manager"], m["p1"], m["p2"]) == ("active", "free", "free") and
              (m["deaths"], m["tries"]) == (before["deaths"], before["tries"]), m)

    # nobody can die where the question is asked by itself: player 1 sits in a turret
    normal = play(tells)
    before = pid()
    ev("""(begin (process-spawn-function process (lambda :behavior process ()
      (set-setting! 'death-info (new 'static 'resetter-params :message (resetter-message mission-fail-or-retry) :flags (resetter-flag auto-reset)
        :fail (new 'static 'resetter-spec :continue "foresta-start" :reset-mode 'life :execute #f)
        :retry (new 'static 'resetter-spec :continue "foresta-start" :reset-mode 'try :execute #f) :reset-delay (seconds 6.5)) 0.0 0)
      (suspend-for (seconds 15)) (none)) :name "test-ask") 0)""")
    kill(1, "generic")
    time.sleep(0.5)
    kill(2, "generic")
    until(14, lambda m: m["fail"] == "idle")
    time.sleep(8)  # longer than a failure without a question takes. The world does not freeze when the player is dead
    m = mission()
    check("both dead: the question waits for an answer", (m["manager"], m["fail"], m["p1"], m["p2"]) == ("fail", "idle", "dead", "dead"), m)
    press(pads[1], "cross")
    again("both dead, retry with pad 2", before, normal)

    for pad, name in enumerate(("cross", "triangle")):
        normal = play(asks)
        before = pid()
        event("fail")
        m = until(4, lambda m: m["mode"] == "freeze")
        check("failed: both are held, one view", (m["p1"], m["p2"], m["mode"], m["views"]) == ("held", "held", "freeze", "1"), m)
        press(pads[1 - pad], name)  # pad 2 tries again, pad 1 gives up
        again(f"failed, {name} on pad {2 - pad}", before, given_up if name == "triangle" else normal)
    play(asks)
    before = pid()
    event("fail")
    until(4, lambda m: m["mode"] == "freeze")
    press(pads[1], "triangle")
    again("given up with pad 2", before, given_up)

    normal = play(tells)
    before = pid()
    event("fail")
    m = until(4, lambda m: m["p2"] == "held")
    check("failed without a question: player 2 is held", (m["p1"], m["p2"]) == ("dead", "held"), m)
    again("failed without a question", before, normal)

    normal = play(tells)
    kill(1, "generic")
    time.sleep(0.5)
    before = pid()
    event("fail")
    again("failed while player 1 dies alone", before, normal, 14)


def test_scene_skip(pads):
    """Triangle on either pad skips a scene. Both are held meanwhile, and player 2 follows where the scene moves player 1."""
    watch_task("wascity-gungame")  # mission() calls the function this defines
    # with the shooting game open, leaving its place fails it
    ev("(begin (task-node-close! (game-task-node wascity-gungame-play-for-fun) 'event) (task-node-close! (game-task-node wascity-defend-resolution) 'event) 0)")
    for me, pad in ((1, pads[0]), (2, pads[1])):
        for scene, moves in (("wascity-gun-intro", False), ("wascity-pre-game-intro", True)):
            both("wascityb-gungame")
            ev("(begin (set! (-> (coop-player-target 1) fact health) 5.0) 0)")
            time.sleep(0.5)
            a = state()
            ev(f"""(begin (process-spawn scene-player :init scene-player-init "{scene}" #t #f :name "scene-player") 0)""")
            m = until(25, lambda m: m["scene"] == "play-anim" and m["p2"] == "held")
            check(f"{scene}: both are held, one view", (m["scene"], m["p1"], m["p2"], m["views"]) == ("play-anim", "held", "held", "1"), m)
            time.sleep(1.5)
            press(pad, "triangle")
            m = until(12, lambda m: m["scene"] == "#f" and m["p1"] == m["p2"] == "free")
            standing(8, 1, 2)
            time.sleep(1)
            b = standing(5, 1, 2)
            check(f"{scene}, pad {me} skips it: both are free", (m["scene"], m["p1"], m["p2"]) == ("#f", "free", "free"), m)
            if moves:
                check(f"{scene}: player 2 follows", dist(a, b, 1) > 30 and 0 <= gap(b) < 10, f"(moved {dist(a, b, 1):.1f} m, {gap(b):.1f} m apart)")
            else:
                check(f"{scene}: both are where they were", 0 <= dist(a, b, 1) < 1 and 0 <= dist(a, b, 2) < 1, f"({dist(a, b, 1):.1f} m, {dist(a, b, 2):.1f} m)")
                seen = ev("""(format #t "@D ~A ~f~%" (logtest? (-> (coop-player-target 1) draw status) (draw-control-status no-draw))
                  (-> (coop-player-target 1) fact health))""")
                check(f"{scene}: player 2 is visible again, with their health", "@D #f 5.0000" in seen, seen.split("\n")[0])


def test_one_player(pads):
    """A section for one player (Daxter): the partner waits out of play at their side, is beside them at the end, and a death starts both again."""
    def end(player):
        ev(f"(begin (send-event (coop-player-target {player - 1}) 'end-mode 'indax) 0)")

    def begin(player):
        ev(f"(begin (send-event (coop-player-target {player - 1}) 'change-mode 'indax #f #f) 0)")
        return until(4, lambda m: m["solo"] == str(player - 1) and m[f"p{3 - player}"] == "held")

    import jak3_missions
    watch_task("factory-assault")  # mission() calls the function this defines: without it the game jumps to address 0
    jak3_missions.start("factory-assault")
    if mission()["solo"] != "-1":
        end(int(mission()["solo"]) + 1)
        until(4, lambda m: m["solo"] == "-1")
    for me in (1, 2):
        other = 3 - me
        m = begin(me)
        check(f"player {me} is Daxter: the partner is held", m["solo"] == str(me - 1) and m[f"p{other}"] == "held", m)
        time.sleep(1)
        a = state()
        pads[me - 1].stick("l", 0.0, 1.0)
        time.sleep(1)
        pads[me - 1].neutral()
        time.sleep(0.5)
        b = state()
        hidden = "@D #t" in ev(f'(format #t "@D ~A~%" (logtest? (-> (coop-player-target {other - 1}) draw status) (draw-control-status no-draw)))')
        check(f"player {me} is Daxter: the partner is hidden and comes along", hidden and dist(a, b, me) > 1 and 0 <= gap(b) < 1,
              f"(walked {dist(a, b, me):.1f} m, {gap(b):.1f} m apart, hidden {hidden})")
        end(me)
        m = until(5, lambda m: m["solo"] == "-1" and m["p1"] == m["p2"] == "free")
        s = standing(4, 1, 2)
        check(f"player {me} is Jak again: both are free, together", (m["p1"], m["p2"]) == ("free", "free") and 0 <= gap(s) < 3, f"({gap(s):.1f} m apart, {m})")
    begin(2)
    time.sleep(1)
    seen = {1: set(), 2: set()}
    kill(2, "generic")
    limit = time.monotonic() + 15
    while time.monotonic() < limit:
        for i, pid in re.findall(r"@I (\d) (\d+)", ev('(dotimes (i 2) (let ((p (coop-player-target i))) (if p (format #t "@I ~D ~D~%" (+ i 1) (-> p pid)))))')):
            seen[int(i)].add(pid)
        time.sleep(0.2)
    s = state()
    check("Daxter dies as player 2: both start again once", len(seen[1]) == 2 and len(s) == 2 and 0 <= gap(s) < 5, f"({seen}, {gap(s):.1f} m apart)")


def test_one_gun(pads):
    """Missions that start in a gun nobody gets out of: the partner is held at the gunner's side, also after the mission
    starts again, and both are free and together when it is closed."""
    import jak3_missions
    jak3_missions.m_pads = pads
    for task in ("wascity-gungame", "wascity-defend", "desert-beast-battle", "city-blow-tower"):
        watch_task(task)
        jak3_missions.start(task)
        for when in ("start", "after a failure"):
            if when != "start":
                ok, text = jak3_missions.both_die(task, pads)
                check(f"{task}: fails and starts again once", ok, f"({text})")
                time.sleep(1)
            m, s = mission(), state()
            check(f"{task}, {when}: player 2 is held beside the gunner", m["solo"] == "0" and m["p2"] == "held" and 0 <= gap(s) < 1, f"({gap(s):.1f} m apart, {m})")
        ok, text = jak3_missions.close(task, pads)
        check(f"{task}: closes", ok, f"({text})")
        both("waspala-start")
        m, s = mission(), state()
        check(f"{task}, closed: both are free, together", (m["solo"], m["p1"], m["p2"]) == ("-1", "free", "free") and 0 <= gap(s) < 5, f"({gap(s):.1f} m apart, {m})")


def test_speech(_pads):
    """A line that is asked for and never arrives does not hold back the lines behind it (the overlord's play list)."""
    hold = '"zzhold" (the-as sound-id #x70000001)'  # nothing loads a stream of this name: it waits for ever
    line = "(lookup-gui-connection-id *gui-control* (the-as string #f) (gui-channel sig) (gui-action none))"

    def status():
        m = re.search(r"@ST (\d+)", ev(f"""(let ((s {line})) (format #t "@ST ~D~%"
            (if (nonzero? (the-as int s)) (the-as int (get-status *gui-control* s)) 0)))"""))
        return int(m[1]) if m else -1

    def play(limit=8):
        ev("""(begin (define *coop-test-line* (new 'global 'string 0 "bbotxplo"))
          (add-process *gui-control* *target* (gui-channel sig) (gui-action play) *coop-test-line* -99.0 (the-as time-frame 0)) 0)""")
        seen, end = set(), time.monotonic() + limit
        while 3 not in seen and time.monotonic() < end:  # gui-status: 2 ready, 3 active
            seen.add(status())
            time.sleep(0.2)
        ev("(begin (remove-process *gui-control* *target* (gui-channel sig)) 0)")
        time.sleep(1)
        return seen

    go("ctyslumb-start")
    seen = play()
    check("a line plays", 3 in seen, f"(gui status {sorted(seen)})")
    ev(f"(begin (str-play-async {hold} 1024 2) 0)")
    time.sleep(0.5)
    seen = play()
    ev(f"(begin (str-play-stop {hold}) 0)")
    check("a line plays while one that never arrives waits", 3 in seen, f"(gui status {sorted(seen)})")


def test_eyes(pads):
    """Check the full-screen cast as well as characters drawn in both views."""
    import jak3_missions
    jak3_missions.m_pads = pads

    def check_log(name, start):
        time.sleep(5)
        # Kleever's rider has eyes without an animation: reported with one player, too
        lost = len(re.findall(r"lookup eye failed for (?!17813371018628842126)", t.log("gk")[start:]))
        check(f"{name}: nobody's eyes are missing", not lost, f"({lost} messages)")

    # Mission starts skip the scenes. Play these with co-op already active.
    watch_task("arena-training-1")  # defines the function used by mission()
    for place, scene in (("waspala-intro-training", "arena-training-1-intro"),
                         ("onintent-start", "city-find-catacomb-ent-intro")):
        both(place)
        n = len(t.log("gk"))
        ev(f'(begin (process-spawn scene-player :init scene-player-init "{scene}" #t #f :name "scene-player") 0)')
        m = until(25, lambda m: m["scene"] == "play-anim" and m["p2"] == "held" and m["views"] == "1")
        playing = (m.get("scene"), m.get("p2"), m.get("views")) == ("play-anim", "held", "1")
        check(f"{scene}: full screen with both players", playing, m)
        if playing:
            check_log(scene, n)
            press(pads[0], "triangle")
            m = until(15, lambda m: m["scene"] == "#f" and m["views"] == "2")
            check(f"{scene}: back to two views", m.get("scene") == "#f" and m.get("views") == "2", m)

    for task in ("factory-boss", "city-gun-course-1", "desert-course-race"):
        jak3_missions.start(task)
        check_log(task, len(t.log("gk")))


def pin(p1, p2):
    """Hold both players at points of the world, each a form that yields a vector or #f to let go. In the mission's manager
    only the distances count, so it does not matter that they hang in the air."""
    ev("""(begin (define *test-pin* (new 'global 'vector4w)) (define-extern test-pin-pos (function int vector vector)) 0)""")
    ev(f"""(defun test-pin-pos ((i int) (out vector)) (let ((v (the-as vector (if (zero? i) {p1} {p2})))) (if v (vector-copy! out v) (the-as vector #f))))""")
    ev("""(let ((old (process-by-name "test-pin" *active-pool*))) (if old (deactivate old))
      (process-spawn-function process (lambda :behavior process () (let ((pos (new 'stack-no-clear 'vector))) (loop
        (dotimes (i 2) (let ((p (coop-player-target i))) (when (and p (not (focus-test? p dead)) (test-pin-pos i pos))
          (move-to-point! (-> p control) pos) (vector-reset! (-> p control transv)))))
        (suspend))) (none)) :name "test-pin") 0)""")


def unpin():
    ev("""(let ((old (process-by-name "test-pin" *active-pool*))) (if old (deactivate old)) 0)""")


def off(pos, x, y=0):
    """The point x metres beside a point given as a form, y metres above it"""
    return f"(let ((v (new 'static 'vector))) (vector-copy! v {pos}) (+! (-> v x) (meters {x})) (+! (-> v y) (meters {y})) v)"


def test_mission_goals(_pads):
    """Goals and limits of missions count for either player: reached by one, left only by both"""
    import jak3_missions

    def near(name, pos, reach, wide, done, limit=3):
        """Nobody there: nothing. Player 2 alone there: done(mission)."""
        pin(off(pos, wide, 1), off(pos, -wide, 1))
        time.sleep(1.5)
        m = mission()
        check(f"{name}: nobody there, nothing happens", not done(m), m)
        pin(off(pos, wide, 1), off(pos, reach, 0.5))
        m = until(limit, done)
        check(f"{name}: player 2 alone reaches it", done(m), m)
        unpin()

    def leave(name, pos, limit, step=20):
        """One of them inside the limit: the mission goes on. Both outside: it fails."""
        for me in (1, 2):
            where = [off(pos, limit + step), off(pos, limit + step)]
            where[me - 1] = off(pos, limit - step)
            pin(*where)
            time.sleep(2.5)
            m = mission()
            check(f"{name}: only player {3 - me} is outside, the mission goes on", m["manager"] != "fail" and m["fail"] == "#f", m)
        pin(off(pos, limit + step), off(pos, limit + step + 5))
        m = until(4, lambda m: m["manager"] == "fail")
        check(f"{name}: both are outside, it fails", m["manager"] == "fail", m)
        unpin()

    watch_task("arena-training-1")
    jak3_missions.start("arena-training-1")
    ev(f"(begin (go-process {MANAGER} (method-of-type task-manager-arena-training done)) 0)")
    until(3, lambda m: m["manager"] == "done")
    near("arena training, exit", "(new 'static 'vector :x 9527214.0 :y 196812.8 :z -1693368.4 :w 1.0)", 2, 12,
         lambda m: m["manager"] in ("complete", "resolution", "#f"))
    jak3_missions.settle()  # its last scene ends before the next mission starts

    play("forest-kill-plants")
    time.sleep(3)
    arrow = f"""(if (handle->process (-> (the-as task-manager {MANAGER}) arrow)) 1 0)"""
    near("forest, green vent", '(-> (entity-by-name "ecovent-20") extra trans)', 3, 20,
         lambda m: "@A 0" in ev(f'(format #t "@A ~D~%" {arrow})'))

    watch_task("city-protect-hq")
    jak3_missions.start("city-protect-hq")
    until(8, lambda m: m["manager"] == "fight-gunship")
    leave("HQ, 300 m", "(-> *gunship-start-positions* 0)", 300)

    play("city-destroy-grid")
    leave("Jinx, 200 m", """(let ((p (the-as process-drawable (process-by-name "jinx" *active-pool*)))) (if p (-> p root trans) *zero-vector*))""", 200)


def test_mission_pickups(_pads):
    """The rule by which the beam generator and the stolen artifact are picked up, on foot. Not the objects themselves:
    their levels load only in the middle of their missions."""
    both("wascityb-gungame")
    ev("(define *test-spot* (new 'global 'vector))")
    ev("(begin (vector-copy! *test-spot* (-> (coop-player-target 0) control trans)) (+! (-> *test-spot* y) (meters 5)) 0)")
    for where, one, two, wanted in (("nobody near", 12, -8, "#f"), ("player 1 near", 3, -8, "#t"), ("player 2 near", 12, -3, "#t"),
                                    ("both just outside", 5, -5, "#f")):
        pin(off("*test-spot*", one), off("*test-spot*", two))
        time.sleep(0.5)
        out = ev("""(format #t "@U ~A~%" (if (coop-either? tgt (coop-mission-pickup? tgt *test-spot*)) #t #f))""")
        check(f"pickup, {where}", f"@U {wanted}" in out, out.split("\n")[0])
    unpin()


def test_fights(pads):
    """Shared mine boss, one attack per target, one life per minigame, one restart on a wipe."""
    import jak3_missions

    play("mine-boss")
    # Use the same entity as task-manager-prebot. Check the type before reading level fields.
    boss = """(let ((e (entity-by-name "prebot-2")))
                (the-as prebot (and e (as-type (-> e extra process) prebot))))"""
    snapshot = f"""(let ((b {boss}))
      (when (and b (nonzero? (-> b root)))
        (format #t "@BOSS ~D ~D ~f~%" (-> b pid) (-> b stage) (-> b stage-hit-points))) 0)"""

    def stats():
        match = re.search(r"@BOSS (\d+) (-?\d+) (\S+)", ev(snapshot))
        return match.groups() if match else None

    wait("live mine boss", snapshot, "@BOSS ", 15)
    screen("fights-mine")
    # One non-yielding evaluation. No movement, damage or boss state changes reach the simulation.
    result = ev(f"""(let ((b {boss}) (a (coop-player-target 0)) (c (coop-player-target 1)) (m {MANAGER}))
      (when (and a c b m)
        (let ((old (coop-attack-player b)))
          (protect ((-> a control trans quad) (-> c control trans quad) (-> c focus-status))
            (vector-copy! (-> a control trans) (-> b root trans))
            (vector-copy! (-> c control trans) (-> b root trans))
            (+! (-> a control trans x) (meters 9))
            (+! (-> c control trans x) (meters 2))
            (coop-pin b)
            (format #t "@A ~D" (coop-player-for-process b))
            (+! (-> c control trans x) (meters 20))
            (format #t " ~D" (coop-player-for-process b))
            (coop-pin b)
            (format #t " ~D" (coop-player-for-process b))
            (+! (-> a control trans x) (meters 20))
            (coop-pin b)
            (logior! (-> c focus-status) (focus-status dead))
            (format #t " ~D~%" (coop-player-for-process b)))
          (if (< old 0) (coop-unpin b)
            (dotimes (i COOP_ATTACK_COUNT)
              (if (= b (handle->process (-> *coop-attacks* i boss))) (set! (-> *coop-attacks* i player) old)))))
        (format #t "@HIT ~A ~A~%" (coop-combatant? a) (coop-combatant? c))
        (when (not (handle->process (-> *coop-game* host)))
          (coop-begin-game m 1)
          (coop-begin-game m 0)
          (format #t "@ROUND ~D ~A" (coop-player-for-process m) (coop-game-lost? m))
          (protect ((-> c focus-status))
            (logior! (-> c focus-status) (focus-status dead))
            (format #t " ~A ~D" (coop-game-lost? m) (coop-player-for-process m)))
          (coop-end-game m)
          (format #t " ~D~%" (coop-game-player m)))) 0)""")
    check("P2 nearest, stays through crossing, P1 at next attack, P1 on P2 death", "@A 1 1 0 0" in result, result)
    check("both count as combatants", "@HIT #t #t" in result, result)
    check("a P2 round rejects takeover, reports loss and releases ownership", "@ROUND 1 #f #t 1 -1" in result, result)

    for me in (2, 1):
        before, counters = stats(), mission()
        kill(me, "generic")
        dead = until(2, lambda m: m[f"p{me}"] == "dead")
        check(f"P{me} alone dies during the fight", dead.get(f"p{me}") == "dead" and dead.get("manager") == "active", dead)
        s = standing(10, 1, 2)
        after, now = stats(), mission()
        check(f"P{me} comes back beside the other player", now.get("p1") == now.get("p2") == "free" and 0 <= gap(s) < 10, (s, now))
        check(f"P{me} death preserves boss pid, stage, health and try count", before and before == after and
              now.get("tries") == counters.get("tries") and now.get("manager") == "active", (before, after, now))
    before = stats()
    ok, detail = jak3_missions.both_die("mine-boss", pads)
    wait("boss after both die", snapshot, "@BOSS ", 15)
    after = stats()
    check("one restart with a fresh boss on a wipe", ok and before and after and before[0] != after[0] and
          "failed by its task manager" not in detail, (before, after, detail))


def round_of():
    """The running minigame: its type, state and starter (1, 2, or 0 for none)."""
    m = re.search(r"@ROUND (\S+) (\S+) (-?\d+)", ev("""(let ((h (handle->process (-> *coop-game* host))))
      (format #t "@ROUND ~A ~A ~D~%" (if h (-> h type symbol) #f) (if (and h (-> h state)) (-> h state name) #f) (if h (+ 1 (-> *coop-game* player)) 0)) 0)"""))
    return m and (m[1], m[2], int(m[3]))


def test_machine(pads):
    """The arcade machine belongs to whoever starts it: their pad, their view, their life."""
    piece = """(let ((g (process-by-name "power-game-1" *active-pool*)))
      (if g (let ((p (the-as power-game-player (handle->process (-> (the-as power-game g) player)))))
        (if p (format #t "@P ~f~%" (-> p speed)))) ) 0)"""

    def speed(pad):
        """The piece's speed while this pad holds X: 8, else 4"""
        pad.button("cross", True)
        time.sleep(0.3)
        m = re.search(r"@P (\S+)", ev(piece))
        pad.button("cross", False)
        time.sleep(0.2)
        return m and float(m[1])

    def start(me):
        other = 3 - me
        put(other, 1109.6, 25.6, 1110.2)
        put(me, 1116.0, 25.6, 1116.0)
        # it is made anew after a round and then waits 3 s
        wait("the machine is ready", """(let ((g (the-as power-game (process-by-name "power-game-1" *active-pool*))))
          (if (and g (= (-> g state name) 'idle) (time-elapsed? (-> g state-time) (seconds 3.2))) (format #t "@Ready~%")) 0)""", "@Ready", 20)
        press(pads[me - 1], "triangle")
        got = until_round(lambda r: r and r[1] == "active", 12)
        check(f"P{me} starts the machine", got and got[2] == me, got)

    def until_round(good, limit):
        end = time.monotonic() + limit
        while not good(r := round_of()) and time.monotonic() < end:
            time.sleep(0.2)
        return r

    ev("""(begin (task-node-close! (game-task-node city-power-game-introduction) 'menu) (task-node-close! (game-task-node city-power-game-wait) 'menu)
      (task-node-close! (game-task-node city-power-game-resolution) 'menu) 0)""")
    both("vinroom-start")
    start(2)
    time.sleep(2)
    screen("machine-p2")
    s = state()
    check("P1 can walk meanwhile", s[1][0] == "target-stance" and s[2][0] == "target-grab", s)
    s = speed(pads[0]), speed(pads[1])
    check("only P2's pad drives the piece", s == (4.0, 8.0), s)
    kill(2, "generic")
    r = until_round(lambda r: r and r[2] == 0, 15)
    check("P2's death ends the round", r and r[2] == 0, r)
    s = standing(15, 1, 2)
    check("both stand afterwards", s[1][0] == s[2][0] == "target-stance", s)
    start(1)


def test_range(pads):
    """The shooting range belongs to whoever starts it at the door; the partner waits beside them until the round is over."""
    play("city-gun-course-play-for-fun")
    put(1, 368, 8.6, 1255)
    put(2, 355.25, 8.6, 1246.86)
    ev("""(let ((c (-> (coop-player-target 1) control))) (forward-up->quaternion (-> c quat-for-control)
      (new 'static 'vector :z -1.0 :w 1.0) *up-vector*) (rot->dir-targ! c) 0)""")
    time.sleep(1)
    press(pads[0], "cross")
    time.sleep(0.6)
    check("P1's button away from the door does nothing", round_of()[2] == 0, round_of())
    press(pads[1], "cross")
    time.sleep(5)
    r, m = round_of(), mission()
    check("P2 starts the range, P1 waits beside", r[2] == 2 and m["solo"] == "1" and m["p1"] == "held" and gap(state()) < 4, (r, m))
    kill(2, "generic")
    s = standing(15, 1, 2)
    r, m = round_of(), mission()
    check("P2's death ends the round, both are free", r[2] == 0 and m["p1"] == m["p2"] == "free" and m["solo"] == "-1", (r, m, s))


def test_gun_course(pads):
    """A mission that is a game: its player's death starts it again once, for both, and the partner waits again."""
    import jak3_missions
    jak3_missions.m_pads = pads
    jak3_missions.start("city-gun-course-1")
    for n in 1, 2:
        ok, text = jak3_missions.restart("city-gun-course-1", pads, [1])
        check(f"death {n} on the gun course: one restart, both back", ok, text)
        one, s = jak3_missions.solo(), jak3_missions.m.status()["players"]
        check(f"death {n}: P2 waits again", one == 1 and s[2]["state"] == "target-grab", (one, s[2]["state"]))


def test_race_line(pads):
    """Player 2 starts on the last lap and drives over the real line, player 1 stands still."""
    play("desert-course-race")
    ev("""(let ((r (-> *race-state* racer-array 5))) (set! (-> r lap-count) 2) (set! (-> r lap-quadrant) 3)
      (set! (-> r lap-start) (-> *race-state* race-start-time)) (logior! (-> r flags) (racer-state-flags rsf0)) 0)""")
    out, end = "", time.monotonic() + 15
    pads[1].button("cross", True)
    while "@Lwin" not in out and time.monotonic() < end:
        out = ev("""(let ((rm (process-by-name "race-manager" *active-pool*)))
          (format #t "@L~A result ~D finished ~D~%" (if rm (-> rm state name) #f) *coop-race-result* (-> *race-state* finished-count)) 0)""")
        time.sleep(0.2)
    pads[1].button("cross", False)
    check("player 2 drives over the line and wins", "@Lwin result 5 finished 1" in out, out[-200:])
    time.sleep(2)
    t.shot(f"{t.RUN}/race-win.png")


def test_races(pads):
    """Grid, HUD inputs, two kinds of DNF, a single retry and both results. Shorten laps at the scoring boundary."""
    import jak3_missions as missions

    course = "desert-course-race"
    pair = """(and (coop-race-two?) (= (-> *race-state* racer-count) 6)
      (logtest? (-> *race-state* flags) (race-flag rf1))
      (coop-race-driving? 0 (-> *race-state* racer-array 4 racer))
      (coop-race-driving? 1 (-> *race-state* racer-array 5 racer))
      (!= (-> *race-state* racer-array 4 racer) (-> *race-state* racer-array 5 racer)))"""

    def expect(label, condition, timeout=6):
        form = f'(format #t "@R~D~%" (if {condition} 1 0))'
        end = time.monotonic() + timeout
        while True:
            out = ev(form, 5)
            ok = "@R1" in out
            if ok or time.monotonic() >= end:
                check(label, ok, "" if ok else (out[-200:], mission()))
                return ok
            time.sleep(0.15)

    def finish(slot, ahead):
        ev(f"""(let* ((s *race-state*) (r (-> s racer-array {slot})))
          (set! (-> s finished-count) {ahead}) (set! (-> r lap-count) 2)
          (set! (-> r lap-start) (-> s race-start-time)) (end-lap r s) 0)""")
        result = "lose" if ahead else "win"
        return expect(f"slot {slot} finishes with {ahead} ahead, {result}",
                      f"""(let ((rm (process-by-name "race-manager" *active-pool*)))
                         (and rm (= (-> rm state name) '{result}) (= *coop-race-result* {slot})))""")

    for task, count in (("desert-bbush-time-trial-1", 1), ("desert-bbush-rally", 5)):
        play(task)
        expect(f"{task} has one human entry",
               f"(and (not (coop-race-two?)) (= (-> *race-state* racer-count) {count}))")

    play("wascity-leaper-race")
    m = until(5, lambda x: x["solo"] == "0" and x["p2"] == "held")
    check("leaper race holds the partner", (m["solo"], m["p2"]) == ("0", "held"), m)

    for n in (1, 2):
        task = f"desert-artifact-race-{n}"
        play(task)
        if not expect(f"{task} has two different drivers", """(and (-> *coop-artifact* two?)
                (coop-artifact-driver 0) (coop-artifact-driver 1)
                (!= (-> *coop-artifact* car 0) (-> *coop-artifact* car 1)))"""):
            continue
        # With both cars stationary, put the door through the second without moving either vehicle.
        # Restore all mission geometry in this one listener evaluation.
        expect(f"{task} accepts the second driver at the door", f"""(let* ((task (the-as task-manager-desert-artifact-race {MANAGER}))
            (p2 (coop-artifact-driver 1)) (p1 (coop-artifact-driver 0)) (d (new 'stack 'vector)) (ok #f))
          (protect ((-> task end-pos quad) (-> task door-plane quad))
            (vector-copy! (-> task end-pos) (-> p2 control trans))
            (vector-! d (-> p1 control trans) (-> p2 control trans)) (vector-normalize! d 1.0)
            (vector-copy! (-> task door-plane) d)
            (set! (-> task door-plane w) (- (meters -9) (vector-dot d (-> p2 control trans))))
            (set! ok (= (coop-artifact-return task) p2))) ok)""")
        if n == 2:
            # Move the current item to each car in turn. Only the item process may call its own die state.
            tm = f"(the-as task-manager-desert-artifact-race {MANAGER})"
            for idx in (1, 0):
                if not expect("artifact spawned", f"(handle->process (-> {tm} slave))"):
                    break
                out = ev(f"""(let* ((task {tm}) (item (the-as was-artifact (handle->process (-> task slave))))
                      (v (the-as process-focusable (coop-camera-vehicle (coop-artifact-driver {idx})))))
                    (when (and item v)
                      (vector-copy! (-> item pos) (-> v root root-prim prim-core world-sphere))
                      (set! (-> item pos w) 1.0) (vector-copy! (-> item root trans) (-> item pos))
                      (format #t "@C~D~%" (-> task count))) 0)""")
                count = re.search(r"@C(\d+)", out)
                if not count or not expect(f"player {idx + 1} gets one artifact", f"(= (-> {tm} count) {int(count[1]) + 1})"):
                    check("shared artifact progression", False, out)
                    break
            kill(1, "generic")
            expect("artifact run continues with player 2", """(and (not (coop-artifact-driver 0))
                   (coop-artifact-driver 1) (not (coop-mission-failing?)))""")
            time.sleep(3)
            check("artifact run still active", mission()["manager"] == "active", mission())

    play(course)
    if not expect("six racers and two drivers", pair, 12):
        return
    ev("(begin (set! (-> *race-state* racer-array 5 lap-count) 1) 0)")
    expect("different laps and positions", """(and (= (-> (coop-race-shown 0) lap-count) 0)
        (= (-> (coop-race-shown 1) lap-count) 1)
        (!= (-> (coop-race-shown 0) rank) (-> (coop-race-shown 1) rank)))""")
    kill(2, "generic")
    expect("player 2 out, player 1 races on", """(and (logtest? (-> *race-state* racer-array 5 flags) (racer-state-flags rsf2))
           (coop-race-driving? 0 (-> *race-state* racer-array 4 racer)) (not (coop-mission-failing?)))""")
    time.sleep(4)
    kill(1, "generic")
    after, seen = missions.watch(40, 8, pads)
    # the last one out comes back beside the partner for a moment, then the race fails: count the starts after that
    starts = {pid for pid in seen["pids"][1] if seen["fails"] and pid > max(seen["fails"])}
    check("both out, restart once", seen["settled"] and len(starts) == 1 and len(seen["fails"]) == 1, (after, seen))
    if not seen["settled"] or not expect("pair is back at the grid", pair, 12):
        return
    if not finish(4, 1):
        return
    time.sleep(1.5)
    press(pads[1], "cross")
    after, seen = missions.watch(35, 6, pads)
    check("pad 2 retries", seen["settled"] and bool(seen["fails"]), seen)
    if not seen["settled"] or not expect("two drivers after retry", pair, 12):
        return
    ev("""(let ((v (the-as vehicle (handle->process (-> *race-state* racer-array 4 racer)))))
          (set! (-> v hit-points) -0.2) 0)""")
    expect("player 1 wrecked, player 2 racing", """(and (logtest? (-> *race-state* racer-array 4 flags) (racer-state-flags rsf2))
           (coop-race-driving? 1 (-> *race-state* racer-array 5 racer)) (not (coop-mission-failing?)))""")
    time.sleep(5)
    s = state()
    check("eliminated partner travels with player 2", 0 <= gap(s) < 8 and mission()["manager"] == "active", s)
    if finish(5, 0):
        missions.watch(30, 3, pads)
        time.sleep(1.7)
        press(pads[1], "cross")
        check("course win advances", until(12, lambda x: x["manager"] != "finished")["manager"] != "finished", mission())


TESTS = {k[5:]: v for k, v in globals().items() if k.startswith("test_")}


MISSIONS = ("mission_rules", "scene_skip", "one_player", "one_gun", "eyes", "mission_goals", "mission_pickups", "fights", "machine", "range", "gun_course",
            "races", "race_line")


def new_story():
    """After a mission: a new game, both at a normal place. A closed mission opens the next one, which may put player 1 into its car"""
    wait("player 1 ready", """(format #t "@R~A~%" (if (and *target* (!= (-> *target* state name) 'target-continue)) 'yes 'no))""", "@Ryes", 30)
    ev("""(begin (coop-stop) (set-master-mode 'game) (initialize! *game-info* 'game (the-as game-save #f) "waspala-start" (the-as resetter-spec #f)) 0)""")
    time.sleep(1)
    both("waspala-start")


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
            if n in MISSIONS:
                new_story()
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
