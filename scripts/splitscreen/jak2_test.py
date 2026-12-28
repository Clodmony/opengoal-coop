#!/usr/bin/env python3
"""In-game test of Jak 2 local co-op: one hidden game with two virtual pads (AI-assisted).

  JAK2_TEST_INSTANCE=<4-7> jak2_test.py serve &       compiler and game of this worktree, until `quit`
  jak2_test.py boot                                   compile what changed, (re)start the game, connect
  jak2_test.py eval '<goal form>' [seconds]           run one form, print its output
  jak2_test.py test [pads views drive driver passenger]  the checks (all without names); exit code 1 on a failure
  jak2_test.py shot <out.png>                         a picture of the running game
  jak2_test.py quit

Needs build/game/gk, build/goalc/goalc and the Jak 2 data in this worktree. Logs, settings and pictures go to
build/jak2-test/. Instances use the ports and pad ids of the Jak 1 test tools' instances: never use the same
number in both at once. One game with its compiler needs about 4 GB of memory.
"""
import getpass, glob, os, re, shutil, signal, socket, subprocess, sys, time

ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), "../.."))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import vpad  # noqa: E402

N = int(os.environ.get("JAK2_TEST_INSTANCE", "7"))
if N not in (4, 5, 6, 7):
    sys.exit("JAK2_TEST_INSTANCE must be 4 to 7")
RUN = os.path.join(ROOT, "build/jak2-test")
SOCK = os.path.join(RUN, "sock")
GK_PORT, GOALC_PORT, DEBUG_PORT = 8112 + 10 * N, 8181 + N, 8300 + N
PRODUCT = [0x028F, 0x02E3, 0x0B00, 0x0B12][N - 4]
vpad.MODELS["jak2"] = (0x045E, PRODUCT, "Microsoft X-Box pad")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def log(name):
    return ANSI.sub("", open(f"{RUN}/{name}.log", errors="replace").read())


def serve():
    settings = f"{RUN}/config/OpenGOAL/jak2/settings/pc-settings.gc"
    os.makedirs(os.path.dirname(settings), exist_ok=True)
    if os.path.exists(settings):  # the game writes it; test games stay out of the Discord status
        text = open(settings).read()
        open(settings, "w").write(text.replace("(discord-rpc? #t)", "(discord-rpc? #f)"))
    env = dict(os.environ, SDL_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT=f"0x045e/0x{PRODUCT:04x}")
    screen = ["gamescope", "--backend", "headless", "-W", "1920", "-H", "1080", "-r", "60", "--"]
    for n in ("gk", "goalc"):
        open(f"{RUN}/{n}.log", "w").close()

    def start(name, cmd, **kw):
        return subprocess.Popen(cmd, cwd=ROOT, stdout=open(f"{RUN}/{name}.log", "a"), stderr=subprocess.STDOUT,
                                env=env, start_new_session=True, **kw)

    def stop(p, sig):
        if p and p.poll() is None:
            os.killpg(p.pid, sig)
            p.wait()

    gk = None
    goalc = start("goalc", ["./build/goalc/goalc", "--game", "jak2", "--user", getpass.getuser(), "--proj-path", ROOT,
                            "--port", str(GOALC_PORT), "--debug-port", str(DEBUG_PORT)], stdin=subprocess.PIPE, text=True)
    if os.path.exists(SOCK):
        os.unlink(SOCK)
    s = socket.socket(socket.AF_UNIX)
    s.bind(SOCK)
    s.listen(4)
    try:
        while True:
            c, _ = s.accept()
            line = c.makefile().readline().strip()
            if line == "quit":
                break
            if line == "boot":
                stop(gk, signal.SIGKILL)
                gk = start("gk", screen + ["./build/game/gk", "--proj-path", ROOT, "-v", "--game", "jak2", "--port",
                                           str(GK_PORT), "--config-path", f"{RUN}/config", "--", "-boot", "-fakeiso",
                                           "-debug"], stdin=subprocess.DEVNULL)
            else:
                goalc.stdin.write(line + "\n")
                goalc.stdin.flush()
            c.close()
    finally:
        stop(gk, signal.SIGTERM)
        stop(goalc, signal.SIGTERM)
        os.unlink(SOCK)


def post(line):
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(SOCK)
        s.sendall((line + "\n").encode())


def ev(form, limit=60.0):
    """Run one form; returns its output as soon as it is done, or after `limit` seconds."""
    seen, mark = len(log("goalc")), f"@@DONE{time.time_ns()}"
    post(" ".join(form.split()))
    post(f'(format #t "{mark}~%")')
    end = time.monotonic() + limit
    while time.monotonic() < end:
        text = log("goalc")[seen:]
        # the last two: the marker can't be printed without a game, or after a compiler error
        if "\n" + mark in text or text.startswith(mark) or "supposed to" in text or "Compiler Exception" in text:
            break
        time.sleep(0.05)
    return log("goalc")[seen:].split(mark)[0].strip()


def wait(what, form, want, limit):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if want in ev(form, 5):
            return
        time.sleep(0.5)
    sys.exit(f"FAIL {what}: not within {limit} s")


def boot():
    out = ev("(mi)", 900)
    if "Successfully built" not in out:
        sys.exit(out[-3000:])
    post("boot")
    end = time.monotonic() + 60
    while time.monotonic() < end:
        time.sleep(2)
        ev(f'(lt "127.0.0.1" {GK_PORT})', 5)
        if "@UP" in ev('(format #t "@UP~%")', 5):
            wait("the game starts", "(format #t \"@~A~%\" (if *target* 'up #f))", "@up", 60)
            return
    sys.exit("FAIL boot: no connection to the game")


F = r"(-?\d+\.\d+)"


def state():
    """{player: (state name, [x y z, camera x z])} in metres"""
    text = ev("""(dotimes (i 2) (let ((p (coop-player-target i)) (c (if (= i *coop-player*) *camera-combiner*
      (the-as camera-combiner (handle->process (-> (coop-context i) combiner-handle))))))
      (when (and p c)
        (format #t "@P ~D ~A ~M ~M ~M" (+ i 1) (-> p state name) (-> p control trans x) (-> p control trans y) (-> p control trans z))
        (format #t " ~M ~M~%" (-> c trans x) (-> c trans z)))))""")
    return {int(m[1]): (m[2], [float(v) for v in m.groups()[2:]])
            for m in re.finditer(r"@P (\d) (\S+) " + " ".join([F] * 5), text)}


def dist(a, b, player, i=0, j=3):
    if player not in a or player not in b:
        return -1.0
    return sum((a[player][1][k] - b[player][1][k]) ** 2 for k in range(i, j)) ** 0.5


results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)


def go(place):
    """Both players fresh at a continue point."""
    # guards called by the test before would fill the memory for actors
    ev("(begin (coop-stop) (set-master-mode 'game) (send-event *traffic-manager* 'set-alert-level 0) 0)")
    time.sleep(0.5)
    ev(f"""(begin (start 'play (get-continue-by-name *game-info* "{place}")) 0)""")
    time.sleep(2)
    wait(f"player 1 at {place}", '(format #t "@~A~%" (if *target* (-> *target* state name) #f))', "@target-stance", 40)
    time.sleep(1)
    ev("(begin (coop-start) 0)")
    time.sleep(2)


def test_pads(pads):
    """Each pad moves only its own player and turns only their own camera."""
    go("atoll-start")
    check("both players are there", len(state()) == 2)
    for i, pad in enumerate(pads):
        me, other = i + 1, 2 - i
        for stick, xy, cols, what in (("l", (0.0, 1.0), (0, 3), "walks"), ("r", (1.0, 0.0), (3, 5), "camera turns")):
            a = state()
            pad.stick(stick, *xy)
            time.sleep(1.2)
            pad.neutral()
            time.sleep(0.5)
            b = state()
            mine, theirs = dist(a, b, me, *cols), dist(a, b, other, *cols)
            check(f"pad {me}: only player {me} {what}", mine > 1 and 0 <= theirs < 0.5, f"({mine:.1f} m, other {theirs:.1f} m)")


def test_views(_pads):
    """Two views at 60 fps, one while paused, player 2 gone after co-op stops."""
    views = '(format #t "@V ~D ~A~%" (-> *coop* views) (if (coop-player-target 1) #t #f))'
    ticks = '(format #t "@T ~D~%" (-> *game-info* task-counter))'
    go("ctysluma-start")
    check("two views in the city", "@V 2 #t" in ev(views))
    count = lambda: int(re.search(r"@T (\d+)", ev(ticks))[1])  # noqa: E731
    a, t = count(), time.monotonic()
    time.sleep(4)
    fps = (count() - a) / (time.monotonic() - t)
    check("two views run at full speed", fps > 57, f"({fps:.1f} fps; other load on the computer lowers it)")
    ev("(begin (set-master-mode 'pause) 0)")
    time.sleep(0.5)
    check("one view while paused", "@V 1 #t" in ev(views))
    ev("(begin (set-master-mode 'game) 0)")
    time.sleep(0.5)
    check("two views again", "@V 2 #t" in ev(views))
    ev("(begin (coop-stop) 0)")
    time.sleep(0.5)
    check("one view and no player 2 after co-op", "@V 1 #f" in ev(views))


def test_drive(pads):
    """Player 2 drives a bike while player 1 stands, and gets off."""
    go("ctysluma-start")
    ev("(begin (send-event (coop-player-target 1) 'change-mode 'pilot #f (vehicle-type bikea)) 0)")
    time.sleep(4)
    a = state()
    check("player 2 sits on a bike", "pilot" in a.get(2, ("",))[0], a.get(2, ("gone",))[0])
    pads[1].button("cross", True)
    time.sleep(2)
    b = state()
    pads[1].button("cross", False)
    check("pad 2 drives player 2's bike only", dist(a, b, 2) > 10 and 0 <= dist(a, b, 1) < 1,
          f"(player 2 {dist(a, b, 2):.1f} m, player 1 {dist(a, b, 1):.1f} m)")
    time.sleep(2)
    pads[1].button("triangle", True)
    time.sleep(0.3)
    pads[1].button("triangle", False)
    time.sleep(3)
    s = state().get(2, ("gone",))[0]
    check("player 2 gets off", s != "gone" and "pilot" not in s, s)


def park(car):
    """A parked car of the world, 4 m from player 1, as *coop-parked-car* (one made by 'change-mode belongs to the player)."""
    ev(f"""(let ((p (new 'static 'traffic-object-spawn-params)) (c (-> (coop-player-target 0) control)))
      (set! (-> p position quad) (-> c trans quad)) (+! (-> p position x) (meters 4)) (+! (-> p position y) (meters 1))
      (quaternion-copy! (-> p rotation) (-> c quat)) (set! (-> p behavior) (the-as uint 0)) (set! (-> p id) (the-as uint 0))
      (define *coop-parked-car* (the-as vehicle (vehicle-spawn *traffic-manager* {car} p))) 0)""")
    time.sleep(1)
    if "@CAR #t" not in ev('(format #t "@CAR ~A~%" (if *coop-parked-car* #t #f))'):
        sys.exit("FAIL park: no memory left for the car")


def beside_car(player, x, y, z):
    """Put a player at a place given in the car's own axes, in metres."""
    ev(f"""(let ((v *coop-parked-car*) (o (new 'stack 'vector)))
      (set-vector! o (meters {x}) (meters {y}) (meters {z}) 1.0) (vector-matrix*! o o (-> v node-list data 0 bone transform))
      (move-to-point! (-> (coop-player-target {player - 1}) control) o) 0)""")


def test_driver(pads):
    """The driver keeps the controls while the partner stands nearer to the middle of the car."""
    for me, other in ((1, 2), (2, 1)):
        go("ctysluma-start")
        park("carb")
        ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'pilot *coop-parked-car* 0 #f) 0)")
        time.sleep(3)
        beside_car(other, 0, 0.8, 0)
        time.sleep(0.3)
        a = state()
        check(f"player {me} sits in the car", a.get(me, ("gone",))[0] == "target-pilot-stance", a.get(me, ("gone",))[0])
        near = re.search(r"@N " + F + " " + F, ev(f"""(let ((c (-> *coop-parked-car* root trans)))
          (format #t "@N ~M ~M~%" (vector-vector-distance c (-> (coop-player-target {me - 1}) control trans))
          (vector-vector-distance c (-> (coop-player-target {other - 1}) control trans))))"""))
        check(f"player {other} is nearer to its middle", near and float(near[2]) < float(near[1]), near and near[0])
        pads[me - 1].button("cross", True)
        time.sleep(1.5)
        pads[me - 1].button("cross", False)
        check(f"pad {me} drives", dist(a, state(), me) > 5, f"({dist(a, state(), me):.1f} m)")


def press(pad, button):
    pad.button(button, True)
    time.sleep(0.2)
    pad.button(button, False)


def test_passenger(pads):
    """The partner rides along: in with triangle, the driver drives on, out with triangle, out when the driver leaves."""
    names = lambda: [state().get(i, ("gone",))[0] for i in (1, 2)]  # noqa: E731
    seats = '(format #t "@S ~D ~D~%" (-> (coop-player-target 0) pilot seat-index) (-> (coop-player-target 1) pilot seat-index))'
    for car, me in (("carb", 1), ("carc", 2)):
        other = 3 - me
        driver, partner = pads[me - 1], pads[other - 1]
        go("ctysluma-start")
        park(car)
        ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'pilot *coop-parked-car* 0 #f) 0)")
        time.sleep(3)
        beside_car(other, -3, 0.5, 0)
        time.sleep(0.5)
        press(partner, "triangle")
        time.sleep(3)
        n = names()
        check(f"{car}: player {other} gets in", n == ["target-pilot-stance"] * 2, n)
        if n != ["target-pilot-stance"] * 2:
            continue
        s = re.search(r"@S (\d) (\d)", ev(seats))
        check(f"{car}: in different seats", s and s[1] != s[2], s and s[0])
        a = state()
        press(partner, "cross")
        time.sleep(1)
        b = state()
        check(f"{car}: pad {other} does not drive", dist(a, b, me) < 1, f"({dist(a, b, me):.1f} m)")
        press(partner, "triangle")
        time.sleep(3)
        n = names()
        check(f"{car}: player {other} gets out, the driver stays", n[me - 1] == "target-pilot-stance" and n[other - 1] != "gone" and "pilot" not in n[other - 1], n)
        beside_car(other, -3, 0.5, 0)
        time.sleep(0.5)
        press(partner, "triangle")
        time.sleep(3)
        check(f"{car}: gets in again", names() == ["target-pilot-stance"] * 2, names())
        b = state()
        driver.button("cross", True)
        time.sleep(1.5)
        driver.button("cross", False)
        c = state()
        check(f"{car}: pad {me} drives both", dist(b, c, 1) > 5 and dist(b, c, 2) > 5, f"({dist(b, c, 1):.1f} m, {dist(b, c, 2):.1f} m)")
        time.sleep(2)
        press(driver, "triangle")
        time.sleep(3)
        check(f"{car}: both are out after the driver leaves", not any("pilot" in x or x == "gone" for x in names()), names())


TESTS = {k[5:]: v for k, v in list(globals().items()) if k.startswith("test_")}


def run_tests(names):
    if unknown := set(names) - set(TESTS):
        sys.exit(f"unknown: {', '.join(unknown)}; there are: {', '.join(TESTS)}")
    pads = []
    for p in (2, 1):  # the pad connected last has port 0, and starting co-op leaves that one with player 1
        pads.insert(0, vpad.Pad(f"jak2-{N}-{p}", "jak2"))
        time.sleep(1.5)
    try:
        for n in names or TESTS:
            print(f"== {n}", flush=True)
            TESTS[n](pads)
    finally:
        ev("(begin (coop-stop) 0)")
        for p in pads:
            p.neutral()
            p.close()
    print(f"RESULT {sum(results)}/{len(results)} checks passed")
    sys.exit(0 if results and all(results) else 1)


def shot(out):
    t = time.time()
    ev("(begin (pc-screen-shot) 0)")
    for _ in range(50):
        time.sleep(0.1)
        new = [f for f in glob.glob(f"{RUN}/config/OpenGOAL/jak2/screenshots/*.png") if os.path.getmtime(f) >= t - 1]
        if new:
            time.sleep(0.5)
            return shutil.copy(max(new, key=os.path.getmtime), out)
    sys.exit("FAIL shot: no picture")


if __name__ == "__main__":
    cmd, args = (sys.argv + ["help"])[1], sys.argv[2:]
    if cmd == "serve":
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        serve()
    elif cmd == "boot":
        boot()
    elif cmd == "eval":
        print(ev(args[0], float(args[1]) if len(args) > 1 else 60.0)[-6000:])
    elif cmd == "test":
        run_tests(args)
    elif cmd == "shot":
        shot(args[0])
    elif cmd == "quit":
        post("quit")
    else:
        print(__doc__)
