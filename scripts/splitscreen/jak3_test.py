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
from jak2_test import Pad, check, dist, ev, ports, press, state, wait, wake  # noqa: E402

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


def noise(text):
    """The kinds of error lines in a log, without their numbers"""
    return {re.sub(r"0x[0-9a-f]+|#x[0-9a-f]+|\d+", "N", re.sub(r"^\[[\d:]+\]", "", line)).strip()
            for line in text.splitlines() if re.search(r"error|fail|invalid|assert", line, re.I)}


def test_long(pads):
    """5 minutes (JAK3_LONG seconds) with both players moving: no crash, no kind of error line that playing alone does not write."""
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
    gone = 0
    for place in places:
        both(place)
        end = time.monotonic() + seconds / len(places)
        while time.monotonic() < end:
            play(min(10, max(1, end - time.monotonic())), 2)
            if "@UP" not in ev('(format #t "@UP~%")', 10):
                check(f"{place}: the game runs", False)
                return
            if len(state()) < 2:  # a dead player 2 does not come back yet
                gone += 1
                both(place)
        check(f"{place}: the game runs", True)
    new = noise(t.log("gk")[size:]) - known
    check("no new kind of error line", not new, sorted(new) or f"(player 2 was gone {gone} times)")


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


TESTS = {k[5:]: v for k, v in globals().items() if k.startswith("test_")}


def run_tests(names):
    pads = [Pad(1), Pad(2)]
    try:
        time.sleep(1)
        for p in pads:
            wake(p)
        for n in names or TESTS:
            TESTS[n](pads)
    finally:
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
