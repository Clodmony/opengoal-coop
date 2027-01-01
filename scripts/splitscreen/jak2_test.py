#!/usr/bin/env python3
"""In-game test of Jak 2 local co-op: one hidden game with two test pads inside it (AI-assisted).

  JAK2_TEST_INSTANCE=<4-7> jak2_test.py serve &       compiler and game of this worktree, until `quit`
  jak2_test.py boot                                   compile what changed, (re)start the game, connect
  jak2_test.py eval '<goal form>' [seconds]           run one form, print its output
  jak2_test.py test [name ...]                        the checks (all without names); exit code 1 on a failure
  jak2_test.py shot <out.png>                         a picture of the running game
  jak2_test.py quit

Needs cc, nm, build/game/gk, build/goalc/goalc and the Jak 2 data in this worktree. Logs, settings and pictures go to
build/jak2-test/<instance>/ (the game's HOME is home/ in there), so two instances can test at once (boot one after the other). Instances use the
ports and pad ids of the Jak 1 test tools' instances: never use the same number in both at once. One game with its compiler needs about 4 GB of memory.
"""
import getpass, glob, os, re, shutil, signal, socket, subprocess, sys, time

ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), "../.."))

N = int(os.environ.get("JAK2_TEST_INSTANCE", "7"))
if N not in (4, 5, 6, 7):
    sys.exit("JAK2_TEST_INSTANCE must be 4 to 7")
RUN = os.path.join(ROOT, f"build/jak2-test/{N}")
SOCK = os.path.join(RUN, "sock")
GK_PORT, GOALC_PORT, DEBUG_PORT = 8112 + 10 * N, 8181 + N, 8300 + N
PRODUCT = [0x028F, 0x02E3, 0x0B00, 0x0B12][N - 4]
PAD_CMDS = os.path.join(RUN, "pads.cmds")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def log(name):
    return ANSI.sub("", open(f"{RUN}/{name}.log", errors="replace").read())


PAD_BUTTONS = {n: i for i, n in enumerate(  # SDL_GamepadButton
    ("cross", "circle", "square", "triangle", "select", "guide", "start", "l3", "r3", "l1", "r1", "up", "down", "left", "right"))}
PAD_AXES = {"l2": 4, "r2": 5}  # SDL_GamepadAxis; 0-3 are the sticks


class Pad:
    """A pad inside the test game, so no other program sees it: vpad_inner.c follows its commands."""

    def __init__(self, player):
        self.name = "AB"[player - 1]
        self.send("add")

    def send(self, cmd, *args):
        with open(PAD_CMDS, "a") as f:
            f.write(" ".join(map(str, (cmd, self.name, *args))) + "\n")

    def button(self, btn, down):
        if btn in PAD_AXES:
            self.send("a", PAD_AXES[btn], 32767 if down else -32768)
        else:
            self.send("b", PAD_BUTTONS[btn], int(down))

    def stick(self, which, x, y):
        for axis, v in ((0, x), (1, -y)):  # SDL's y grows downwards
            self.send("a", axis + (0 if which == "l" else 2), max(-32768, min(32767, int(v * 32767))))

    def neutral(self):
        for b in (*PAD_BUTTONS, *PAD_AXES):
            self.button(b, False)
        self.stick("l", 0, 0)
        self.stick("r", 0, 0)

    def close(self):
        self.send("remove")


def pad_env():
    """The command prefix that puts the test pads into gk."""
    lib = f"{RUN}/vpad_inner.so"
    subprocess.run(["cc", "-shared", "-fPIC", "-O1", f"-I{ROOT}/third-party/SDL/include", "-o", lib,
                    f"{ROOT}/scripts/splitscreen/vpad_inner.c", "-lpthread"], check=True)
    out = subprocess.run(["nm", f"{ROOT}/build/game/gk"], capture_output=True, text=True, check=True).stdout
    syms = {f[2]: f[0] for l in out.splitlines() if len(f := l.split()) == 3 and f[2].startswith("SDL_")}
    names = ("WasInit", "AttachVirtualJoystick", "DetachVirtualJoystick", "OpenJoystick", "CloseJoystick",
             "SetJoystickVirtualButton", "SetJoystickVirtualAxis")
    return ["env", f"LD_PRELOAD={lib}", f"VPAD_CMDS={PAD_CMDS}", f"VPAD_PRODUCT={PRODUCT:04x}",
            "VPAD_SYMS=" + ",".join(syms["SDL_" + n] for n in names)]


def serve():
    settings = f"{RUN}/config/OpenGOAL/jak2/settings/pc-settings.gc"
    os.makedirs(os.path.dirname(settings), exist_ok=True)
    if os.path.exists(settings):  # the game writes it; test games stay out of the Discord status
        text = open(settings).read()
        open(settings, "w").write(text.replace("(discord-rpc? #t)", "(discord-rpc? #f)"))
    os.makedirs(f"{RUN}/home", exist_ok=True)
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
                open(PAD_CMDS, "w").close()
                # its own home: every start writes a Discord .desktop entry with its path there
                home = [f"HOME={RUN}/home", f"XDG_DATA_HOME={RUN}/home/.local/share"]
                gk = start("gk", screen + pad_env() + home + ["./build/game/gk", "--proj-path", ROOT, "-v", "--game", "jak2", "--port",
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
    if PARKED in form:  # nonzero: a restarted game does not know the name yet, but the compiler does
        form = f'(if (and (nonzero? *coop-parked*) {PARKED}) {form} (format #t "@NOCAR~%"))'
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
    out = log("goalc")[seen:].split(mark)[0].strip()
    if "@NOCAR" in out:
        sys.exit("FAIL no parked car: no memory left for it, or the game started again and removed it")
    return out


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
    # a finished mission's scene would hold the player and set its own continue point
    ev("(begin (if *scene-player* (send-event (ppointer->process *scene-player*) 'abort)) 0)")
    ev("(begin (coop-stop) (set-master-mode 'game) (send-event *traffic-manager* 'set-alert-level 0) 0)")
    time.sleep(0.5)
    ev(f"""(begin (start 'play (get-continue-by-name *game-info* "{place}")) 0)""")
    time.sleep(2)
    wait(f"player 1 at {place}", '(format #t "@~A~%" (if *target* (-> *target* state name) #f))', "@target-stance", 40)
    time.sleep(1)
    ev("(begin (coop-start) 0)")
    time.sleep(2)
    if place == "atoll-start":
        # a metalmonk about 50 m away comes over within a minute and hits a player every 2 s, in the middle of a check
        import jak2_missions as missions
        missions.kill_enemies(radius=100)


def ports(pad):
    """the players whose pad this is"""
    pad.button("l3", True)
    time.sleep(0.3)
    out = ev("""(format #t "@H ~D ~D~%" (if (cpad-hold? 0 l3) 1 0) (if (cpad-hold? 1 l3) 1 0))""")
    pad.button("l3", False)
    time.sleep(0.2)
    return [i + 1 for i, v in enumerate(re.search(r"@H (\d) (\d)", out).groups()) if v == "1"]


def wake(pad):
    """a new pad's first press is lost, buttons and d-pad alike"""
    for b in ("l3", "up"):
        press(pad, b)
        time.sleep(0.4)


def test_solo(pads):
    """Must be the first after boot: a death in a game in which co-op was never on."""
    def tgt():
        return ev('(format #t "@~A~%" (if *target* (-> *target* state name) #f))')
    ev("(begin (set-master-mode 'game) (start 'play (get-continue-by-name *game-info* \"ctysluma-start\")) 0)")
    time.sleep(3)
    wait("player 1 stands", '(format #t "@~A~%" (if *target* (-> *target* state name) #f))', "@target-stance", 40)
    check("co-op never on: the test tools can read player 1", state().get(1, ("",))[0] == "target-stance", state())
    ev("(begin (send-event *target* 'attack-invinc #f (static-attack-info ((id (new-attack-id)) (mode 'endlessfall)))) 0)")
    died = any("target-death" in tgt() or time.sleep(0.1) for _ in range(20))
    end, back = time.monotonic() + 20, False
    while died and not back and time.monotonic() < end:
        time.sleep(0.5)
        back = "@target-stance" in tgt()
    check("co-op never on: player 1 dies and comes back", died and back, (died, back))
    for p in pads:
        wake(p)
    got = sorted(ports(p) for p in pads)
    check("co-op never on: two pads of one model have a port each", got == [[1], [2]], got)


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


def settings():
    """The shared settings and the session's death count"""
    return ev("""(begin (format #t "@S ~A ~A ~A" (-> *setting-control* user-current allow-progress)
      (-> *setting-control* user-current allow-pause) (-> *setting-control* cam-current mode-name))
      (format #t " ~D ~f ~D~%" (logand (-> *setting-control* user-current process-mask) (process-mask enemy platform projectile death))
      (-> *setting-control* user-current bg-a) (-> *game-info* total-deaths)))""").split("@S ")[-1].split("\n")[0].split()


NORMAL = ["#t", "#t", "cam-string", "0", "0.0000"]


def kill(player, mode):
    out = ev(f"""(let ((p (coop-player-target {player - 1}))) (if (not p) (format #t "@GONE~%")) (when p (set! (-> p fact health) 0.0)
      (send-event p 'attack-invinc #f (static-attack-info ((id (new-attack-id)) (mode '{mode}) (damage 10.0))))) 0)""")
    if "@GONE" in out:
        sys.exit(f"FAIL kill: player {player} is not there")


def standing(limit, *players):
    """The state as soon as these players stand, or after `limit` seconds"""
    end = time.monotonic() + limit
    while True:
        s = state()
        if not s and "@UP" not in ev('(format #t "@UP~%")', 5):
            sys.exit("FAIL: no players, is the game gone?")
        if all(s.get(p, ("",))[0] == "target-stance" for p in players) or time.monotonic() > end:
            return s
        time.sleep(0.2)


def test_death(pads):
    """One player's death leaves the other alone, both dead start again once, start brings both."""
    go("atoll-start")
    # on top of a wall, no ground to either side
    ev("""(begin (coop-stop) (quaternion-identity! (-> *target* control quat-for-control)) (move-to-point! (-> *target* control)
      (new 'static 'vector :x (meters 550.78) :y (meters 9.3) :z (meters -835.0) :w 1.0)) 0)""")
    time.sleep(0.5)
    ev("(begin (coop-start) 0)")
    b = standing(5, 1, 2)
    gap = dist({1: b[1]}, {1: b[2]}, 1) if len(b) == 2 else -1
    check("co-op starts at an edge: player 2 on player 1's place", 0 <= gap < 1.2, f"({gap:.1f} m apart)")
    go("atoll-start")
    checkpoint = state()
    # there and back: the enemies are not far from the checkpoint
    for me, mode, way in ((2, "endlessfall", 1.0), (2, "generic", -1.0), (1, "endlessfall", 1.0), (1, "generic", -1.0)):
        other = 3 - me
        pads[other - 1].stick("l", 0.0, way)
        time.sleep(0.8)
        pads[other - 1].neutral()
        time.sleep(0.6)
        # the enemies fight on while the other is dead, a hit would move the one who stays
        ev(f"(begin (target-timed-invulnerable (seconds 20) (coop-player-target {other - 1}) 1) 0)")
        a, before = state(), settings()
        kill(me, mode)
        time.sleep(0.6)
        dying, during = state(), settings()
        b = standing(10, 1, 2)
        time.sleep(0.3)
        name = f"player {me} dies ({mode})"
        check(f"{name}: the world goes on meanwhile", "death" in dying.get(me, ("",))[0] and during[0] == "#t" and
              during[3] == "0" and (me == 1 or during[2] == "cam-string"), f"({dying.get(me, ('gone',))[0]} {during})")
        gap = dist({1: b[1]}, {1: b[2]}, 1) if len(b) == 2 else -1
        check(f"{name}: the other stays, they come back beside them", 0 <= dist(a, b, other) < 0.5 and 0 <= gap < 3,
              f"(other moved {dist(a, b, other):.1f} m, {gap:.1f} m apart)")
        after = settings()
        check(f"{name}: settings back, nothing reset", after == NORMAL + before[5:], f"({after})")
    before = settings()
    kill(1, "generic")
    time.sleep(1)
    kill(2, "generic")
    time.sleep(2)
    b = standing(15, 1, 2)
    after = settings()
    check("both dead: both at the checkpoint", 0 <= dist(checkpoint, b, 1) < 1 and 0 <= dist(checkpoint, b, 2) < 3,
          f"(player 1 {dist(checkpoint, b, 1):.1f} m, player 2 {dist(checkpoint, b, 2):.1f} m)")
    check("both dead: one death, settings back", after == NORMAL + [str(int(before[5]) + 1)], f"({before[5]}: {after})")
    # from player 2's context, as an object next to player 2 would
    ev("""(let ((prev (coop-switch-context 1))) (start 'play (get-continue-by-name *game-info* "ctysluma-start"))
      (coop-switch-context prev) 0)""")
    time.sleep(2)
    b = standing(40, 1, 2)
    gap = dist({1: b[1]}, {1: b[2]}, 1) if len(b) == 2 else -1
    check("start somewhere else: both arrive", dist(checkpoint, b, 1) > 100 and 0 <= gap < 3, f"({gap:.1f} m apart)")


def test_rumble(pads):
    """Player 2's ground pound shakes pad 2 only."""
    go("atoll-start")
    form = '(format #t "@B ~D ~D ~A~%" (-> *cpad-list* cpads 0 buzz-time 1) (-> *cpad-list* cpads 1 buzz-time 1) (-> *cpad-list* cpads 1 buzz))'
    get = lambda: re.search(r"@B (-?\d+) (-?\d+) (\S+)", ev(form)).groups()  # noqa: E731
    a = get()
    pads[1].button("cross", True)
    time.sleep(0.25)
    pads[1].button("cross", False)
    # the game takes a pound only once the jump rises slower than 6.5 m/s, about 0.22 s after it starts; it lands at 0.65 s
    time.sleep(0.15)
    pads[1].button("square", True)
    time.sleep(0.2)
    pads[1].button("square", False)
    time.sleep(1.5)
    b = get()
    check("player 2's ground pound shakes pad 2 only", a[0] == b[0] and a[1] != b[1], f"{a} -> {b}")
    check("rumble is on for pad 2", b[2] != "#f")


def test_marks(pads):
    """A character only one player sees counts as on screen; animated textures keep their speed with two views."""
    go("atoll-start")
    pads[1].stick("l", 0.0, 1.0)
    time.sleep(2.7)  # the camera follows 12 m behind
    pads[1].neutral()
    time.sleep(0.5)
    seen = ev("""(format #t "@S ~A ~A~%" (logtest? (-> (coop-player-target 0) draw status) (draw-control-status on-screen))
      (logtest? (-> (coop-player-target 1) draw status) (draw-control-status on-screen)))""")
    check("player 1, behind player 2's camera, is on screen", "@S #t #t" in seen)
    form = """(let ((a (-> *sky-texture-anim-array* array-data 1))) (format #t "@A ~f ~f ~f ~D~%" (-> a frame-time) (-> a frame-delta)
      (-> a frame-mod) (-> *display* game-clock frame-counter)))"""

    def speed():
        def sample():
            return [float(v) for v in re.search(r"@A " + " ".join([r"(-?[\d.]+)"] * 4), ev(form)).groups()]
        a = sample()
        time.sleep(0.5)
        b = sample()
        want = b[1] * (b[3] - a[3]) / 300
        moved = (b[0] - a[0]) % b[2]
        return moved / want if want else -1.0
    two = speed()
    ev("(begin (coop-stop) 0)")
    time.sleep(0.5)
    one = speed()
    check("the sky moves at the same speed with two views", 0.9 < two < 1.1 and 0.9 < one < 1.1, f"(two views {two:.2f}, one view {one:.2f})")


# by handle: the game moves processes in memory, and once the car is gone its ppointer names another process, which crashed the game
PARKED = "(the-as vehicle (handle->process (-> *coop-parked* 0)))"


def park(car):
    """A parked car of the world, 4 m from player 1, as PARKED (one made by 'change-mode belongs to the player)."""
    ev(f"""(let ((p (new 'static 'traffic-object-spawn-params)) (c (-> (coop-player-target 0) control)))
      (set! (-> p position quad) (-> c trans quad)) (+! (-> p position x) (meters 4)) (+! (-> p position y) (meters 1))
      (quaternion-copy! (-> p rotation) (-> c quat)) (set! (-> p behavior) (the-as uint 0)) (set! (-> p id) (the-as uint 0))
      (define *coop-parked* (new 'global 'array 'handle 1))
      (set! (-> *coop-parked* 0) (process->handle (vehicle-spawn *traffic-manager* {car} p))) 0)""")
    time.sleep(1)
    ev(f"(begin {PARKED} 0)")  # exits without a car


def beside_car(player, x, y, z):
    """Put a player at a place given in the car's own axes, in metres."""
    ev(f"""(let ((v {PARKED}) (o (new 'stack 'vector)))
      (set-vector! o (meters {x}) (meters {y}) (meters {z}) 1.0) (vector-matrix*! o o (-> v node-list data 0 bone transform))
      (move-to-point! (-> (coop-player-target {player - 1}) control) o) 0)""")


def test_parked_car(_pads):
    """A restart removes the parked car: the test tools must stop, and not use the process that has its place now."""
    go("ctysluma-start")
    ev("(begin (coop-stop) 0)")
    park("carb")
    kill(1, "endlessfall")
    time.sleep(1)
    wait("player 1 is back", '(format #t "@~A~%" (if *target* (-> *target* state name) #f))', "@target-stance", 40)
    time.sleep(2)
    try:
        beside_car(1, -2, 0, 0)
        stopped = False
    except SystemExit:
        stopped = True
    check("the parked car is gone after a restart: the tools notice, the game runs on", stopped and "@UP" in ev('(format #t "@UP~%")', 5))


def test_driver(pads):
    """The driver keeps the controls while the partner stands nearer to the middle of the car."""
    for me, other in ((1, 2), (2, 1)):
        go("ctysluma-start")
        park("carb")
        ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'pilot {PARKED} 0 #f) 0)")
        time.sleep(3)
        beside_car(other, 0, 0.8, 0)
        time.sleep(0.3)
        a = state()
        check(f"player {me} sits in the car", a.get(me, ("gone",))[0] == "target-pilot-stance", a.get(me, ("gone",))[0])
        near = re.search(r"@N " + F + " " + F, ev(f"""(let ((c (-> {PARKED} root trans)))
          (format #t "@N ~M ~M~%" (vector-vector-distance c (-> (coop-player-target {me - 1}) control trans))
          (vector-vector-distance c (-> (coop-player-target {other - 1}) control trans))))"""))
        check(f"player {other} is nearer to its middle", near and float(near[2]) < float(near[1]), near and near[0])
        pads[me - 1].button("cross", True)
        time.sleep(1.5)
        pads[me - 1].button("cross", False)
        check(f"pad {me} drives", dist(a, state(), me) > 5, f"({dist(a, state(), me):.1f} m)")


def press(pad, button):
    pad.button(button, True)
    time.sleep(0.1)  # a menu repeats a d-pad held for 0.2 s: one press would move two lines
    pad.button(button, False)


def hands(player):
    """[left, right] hand joint of a rider, [side, up, front] in metres from their seat in the car's axes"""
    text = ev(f"""(let* ((p (coop-player-target {player - 1})) (v (the-as vehicle (handle->process (-> p pilot vehicle))))
      (a (-> v node-list data 0 bone transform)) (w (new 'stack-no-clear 'vector)))
      (dotimes (i 2) (vector<-cspace! w (-> p node-list data (+ 18 (* 4 i)))) (vector-! w w (-> p control trans))
        (format #t "@J ~M ~M ~M~%" (vector-dot w (-> a vector 0)) (vector-dot w (-> a vector 1)) (vector-dot w (-> a vector 2)))))""")
    return [[float(v) for v in m] for m in re.findall("@J " + " ".join([F] * 3), text)]


def test_passenger(pads):
    """The partner rides along: in with triangle, the driver drives on, out with triangle, out when the driver leaves."""
    names = lambda: [state().get(i, ("gone",))[0] for i in (1, 2)]  # noqa: E731
    seats = '(format #t "@S ~D ~D~%" (-> (coop-player-target 0) pilot seat-index) (-> (coop-player-target 1) pilot seat-index))'
    for car, me in (("carb", 1), ("carc", 2)):
        other = 3 - me
        side = 3 if car == "carc" else -3  # carc's second rear seat has no entry in the car's hand joints
        driver, partner = pads[me - 1], pads[other - 1]
        go("ctysluma-start")
        park(car)
        ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'pilot {PARKED} 0 #f) 0)")
        time.sleep(3)
        beside_car(other, side, 0.5, 0)
        time.sleep(0.5)
        press(partner, "triangle")
        time.sleep(3)
        n = names()
        check(f"{car}: player {other} gets in", n == ["target-pilot-stance"] * 2, n)
        if n != ["target-pilot-stance"] * 2:
            continue
        s = re.search(r"@S (\d) (\d)", ev(seats))
        check(f"{car}: in different seats", s and s[1] != s[2], s and s[0])
        c = cams()
        check(f"{car}: both have the car's camera settings", c[1][0]["head-offset"] == c[2][0]["head-offset"] == 8192, [c[p][0]["head-offset"] for p in (1, 2)])
        a = state()
        press(partner, "cross")
        time.sleep(1)
        b = state()
        check(f"{car}: pad {other} does not drive", dist(a, b, me) < 1, f"({dist(a, b, me):.1f} m)")
        held = []
        for x in (-1.0, 1.0):
            driver.stick("l", x, 0.0)
            time.sleep(1.0)
            held.append(hands(other))
            driver.neutral()
        lap = all(len(h) == 2 and all(abs(side) < 0.4 and 0 < up < 0.3 and front < 0 for side, up, front in h) for h in held)
        still = lap and all(abs(a - b) < 0.05 for left, right in zip(*held) for a, b in zip(left, right))
        check(f"{car}: player {other}'s hands stay in the lap while the driver steers", still, held)
        press(partner, "triangle")
        time.sleep(3)
        n = names()
        check(f"{car}: player {other} gets out, the driver stays", n[me - 1] == "target-pilot-stance" and n[other - 1] != "gone" and "pilot" not in n[other - 1], n)
        c = cams()
        check(f"{car}: only the driver has them then", c[me][0]["head-offset"] == 8192 != c[other][0]["head-offset"], [c[p][0]["head-offset"] for p in (1, 2)])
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


def test_prompts(pads):
    """A player at a prompt does not keep the other one from theirs: a burning bush's talk and a car, both ways round."""
    def at_bush(player):  # 2.5 m in front of it
        ev(f"""(let ((b (the-as process-drawable (process-by-ename "burning-bush-9"))) (c (-> (coop-player-target {player - 1}) control))
          (v (new 'stack 'vector))) (vector-z-quaternion! v (-> b root quat)) (vector-normalize! v (meters 2.5))
          (vector+! v v (-> b root trans)) (+! (-> v y) (meters 0.2)) (move-to-point! c v) (vector-reset! (-> c transv)) 0)""")
        time.sleep(3)

    def park_car():
        place(1, 830, 8.4, 262)
        time.sleep(1)
        park("carb")

    def offered():
        """Is the prompt on the query channel, player 1's, the parked car's? It drifts: not at every place beside it"""
        beside_car(1, -2, 0, 0)
        time.sleep(1.5)
        return "@#t" in ev(f"""(let ((v {PARKED}) (id (-> *gui-control* ids (gui-channel query))) (found #f))
          (countdown (i 32) (let ((c (-> *gui-control* connections i)))
            (if (and (nonzero? id) (= (-> c id) id) (= (handle->process (-> c handle)) v)) (set! found #t))))
          (format #t "@~A~%" found))""")

    def start():
        go("ctysluma-start")
        ev("""(begin (send-event *traffic-manager* 'set-alert-level 0)
          (task-node-open! (game-task-node city-burning-bush-get-to-1-introduction)) 0)""")
        place(1, 830, 8.4, 262)
        place(2, 820, 8.4, 262)  # not beside the car: an empty one offers itself to the nearer player
        time.sleep(5)  # the bush is not there from the start point

    def bush():
        m = re.search(r"@B (\S+)", ev("""(let ((p (process-by-ename "burning-bush-9")))
          (format #t "@B ~A~%" (if p (-> p next-state name) #f)))"""))
        return m and m[1]

    def text_pixels():
        """Near-white pixels in the first line of a talk prompt, in player 1's half and in player 2's. A car's prompt,
        e.g. of one of the traffic beside a player, is written lower"""
        from PIL import Image
        time.sleep(0.3)
        shot(f"{RUN}/prompt.png")
        im = Image.open(f"{RUN}/prompt.png").convert("RGB")
        w, h = im.size
        return [sum(n for n, c in im.crop((v * w // 2 + w // 48, h * 67 // 100, v * w // 2 + w * 14 // 48, h * 75 // 100))
                    .getcolors(1 << 20) if min(c) > 200) for v in (0, 1)]

    start()
    at_bush(2)
    seen = text_pixels()
    check("player 2's talk prompt is in player 2's view only", seen[0] < 1000 and seen[1] > 3000, seen)
    park_car()
    for _ in range(5):
        offered()
        press(pads[0], "triangle")
        time.sleep(2.5)
        p1 = state()[1][0]
        if "pilot" in p1:
            break
    check("player 2 at a talk prompt: player 1 gets a car's", "pilot" in p1, p1)

    start()
    for _ in range(3):  # a car that has drifted off offers itself nowhere: then a fresh one
        park_car()
        if had := any(offered() for _ in range(4)):
            break
    at_bush(2)
    before = bush()
    press(pads[1], "triangle")
    time.sleep(1.5)
    check("player 1 at a car's prompt: player 2 gets a talk's", had and before == "idle" and bush() == "talking",
          (had, before, bush()))
    ev("(begin (coop-stop) 0)")


def test_board_run(pads):
    """A judged run on the jetboard after the training: its goal is in the runner's view, and a runner who dies does not
    take the judge with them for good."""
    import jak2_missions as m

    def judge():
        m_ = re.search(r"@J (\S+)", ev("""(format #t "@J ~A~%" (let ((j (process-by-name "judge" *active-pool*)))
          (if j (-> j next-state name) #f)))"""))
        return m_ and m_[1]

    def goal_pixels():
        """Orange pixels where the run's goal is written ("Bronze 50000"), in player 1's half and in player 2's"""
        from PIL import Image
        shot(f"{RUN}/board.png")
        im = Image.open(f"{RUN}/board.png").convert("RGB")
        w, h = im.size
        return [sum(n for n, (r, g, b) in im.crop((v * w // 2, h * 6 // 100, v * w // 2 + w * 17 // 100, h * 20 // 100))
                    .getcolors(1 << 20) if r > 180 and 40 < g < 150 and b < 80) for v in (0, 1)]

    def touch(player):
        """This player to the judge, the partner 5 m away: on the board, the run begins"""
        place(3 - player, 52, -10.5, -524.5)
        time.sleep(0.5)
        place(player, 46.5, -10.9, -524.5)
        end = time.monotonic() + 10
        while judge() != "idle" and time.monotonic() < end:
            time.sleep(0.3)
        time.sleep(3)

    m.start("stadium-burning-bush-race-board")  # its course is the one after the training
    standing(30, 1, 2)
    time.sleep(4)
    touch(2)
    seen = goal_pixels()
    check("player 2's run: its goal is in their view", judge() == "idle" and seen[1] > 3000 and seen[0] < 2000, (judge(), seen))
    kill(2, "endlessfall")
    end = time.monotonic() + 20
    while judge() != "wait" and time.monotonic() < end:
        time.sleep(0.5)
    check("player 2 dies in their run: the judge is back", judge() == "wait", judge())
    standing(20, 1, 2)
    touch(1)
    seen = goal_pixels()
    check("player 1 can run then, in their view", judge() == "idle" and seen[0] > 3000 and seen[1] < 2000, (judge(), seen))
    ev("(begin (coop-stop) 0)")


def test_own_cars(pads):
    """Two empty cars, one player at each: both get into their own (the carc outbids the cara for the prompt)."""
    # by handle: a car that is gone reads as #f, its ppointer would name another process
    cars = [f"(the-as vehicle (handle->process (-> *coop-own* {i})))" for i in (0, 1)]
    ev("(define *coop-own* (new 'global 'array 'handle 2))")
    for kinds, order in ((("cara", "carc"), (1, 2)), (("carc", "cara"), (2, 1))):  # the cara's player presses first
        go("ctysluma-start")
        for i, car, ahead in zip((0, 1), kinds, (0, 12)):
            ev(f"""(let ((p (new 'static 'traffic-object-spawn-params)) (c (-> (coop-player-target 0) control)))
              (set! (-> p position quad) (-> c trans quad)) (+! (-> p position x) (meters 4)) (+! (-> p position y) (meters 1))
              (+! (-> p position z) (meters {ahead}))
              (quaternion-copy! (-> p rotation) (-> c quat)) (set! (-> p behavior) (the-as uint 0)) (set! (-> p id) (the-as uint 0))
              (set! (-> *coop-own* {i}) (process->handle (vehicle-spawn *traffic-manager* {car} p))) 0)""")
        time.sleep(1.5)
        for player, v in zip((1, 2), cars):  # 2 m beside their own car, on the street
            ev(f"""(if {v} (let ((c (-> (coop-player-target {player - 1}) control)) (o (new 'stack 'vector)))
              (set-vector! o (meters -2) 0.0 0.0 1.0) (vector-matrix*! o o (-> {v} node-list data 0 bone transform))
              (set! (-> o y) (-> c trans y)) (move-to-point! c o) 0))""")
        time.sleep(1.5)
        for player in order:
            press(pads[player - 1], "triangle")
            time.sleep(2.5)
            out = ev(f"""(let ((p (coop-player-target {player - 1}))) (format #t "@O ~D ~A~%" (if (and (focus-test? p pilot-riding)
              {cars[player - 1]} (= (handle->process (-> p pilot vehicle)) {cars[player - 1]})) 1 0)
              (-> p state name)))""")
            m = re.search(r"@O (\d) (\S+)", out)
            check(f"{kinds[player - 1]} beside the partner's {kinds[2 - player]}: player {player} gets into their own",
                  m and m[1] == "1", m and m[2])
        ev("(begin (coop-stop) (dotimes (i 2) (let ((v (handle->process (-> *coop-own* i)))) (if v (deactivate v)))) 0)")


def test_ridedeath(pads):
    """A death while both ride one car: the passenger comes back into their seat, a dead driver beside the passenger."""
    for dead in (2, 1):
        go("ctysluma-start")
        park("carb")
        ev(f"(begin (send-event (coop-player-target 0) 'change-mode 'pilot {PARKED} 0 #f) 0)")
        time.sleep(3)
        beside_car(2, -3, 0.5, 0)
        time.sleep(0.5)
        press(pads[1], "triangle")
        time.sleep(3)
        deaths = settings()[5]
        both = [state().get(i, ("gone",))[0] for i in (1, 2)]
        check("both ride", both == ["target-pilot-stance"] * 2, both)
        kill(dead, "generic")
        time.sleep(5)
        if dead == 2:
            s = [state().get(i, ("gone",))[0] for i in (1, 2)]
            check("the passenger dies: the driver stays in the car, they come back into it", s == ["target-pilot-stance"] * 2, s)
            press(pads[0], "triangle")
        s = standing(12, 1, 2)
        gap = dist({1: s[1]}, {1: s[2]}, 1) if len(s) == 2 else -1
        who = "passenger" if dead == 2 else "driver"
        # beside the partner's last ground, which may be 8 m away (coop-place-beside): the car moved since they got in
        check(f"the {who} dies: both stand near each other again", all(v[0] == "target-stance" for v in s.values()) and 0 <= gap < 9.5,
              f"({gap:.1f} m apart, {[v[0] for v in s.values()]})")
        after = settings()
        check(f"the {who} dies: nothing reset, settings back", after == NORMAL + [deaths], f"({deaths}: {after})")


def test_streets(pads):
    """The city lives around player 2 too, 138 m from player 1, and the guards see the player they are after."""
    go("ctysluma-start")
    ev("(begin (move-to-point! (-> (coop-player-target 1) control) (new 'static 'vector :x (meters 924.7) :y (meters 9) :z (meters 242.6) :w 1.0)) 0)")
    time.sleep(12)
    near = lambda p: int(re.search(r"@N (\d+)", ev(f"""(let ((n 0) (at (-> (coop-player-target {p}) control trans)))
      (dotimes (k 2) (let ((tr (if (zero? k) (-> *traffic-engine* citizen-tracker-array) (-> *traffic-engine* vehicle-tracker-array))))
        (dotimes (i (the int (-> tr active-object-count)))
          (let ((p (the-as process-drawable (handle->process (-> tr active-object-list i)))))
            (if (and p (< (vector-vector-distance (-> p root trans) at) (meters 70))) (+! n 1))))))
      (format #t "@N ~D~%" n))"""))[1])  # noqa: E731
    n = [near(0), near(1)]
    check("traffic around both players, 138 m apart", min(n) >= 5, n)
    frames = lambda: int(re.search(r"@F (\d+)", ev('(format #t "@F ~D~%" (-> *display* base-clock integral-frame-counter))'))[1])  # noqa: E731
    a, t = frames(), time.monotonic()
    time.sleep(4)
    fps = (frames() - a) / (time.monotonic() - t)
    check("60 frames per second", fps > 57, f"({fps:.1f})")
    ev("(begin (send-event *traffic-manager* 'increase-alert-level 1 (coop-player-target 1)) 0)")
    seen = False
    for _ in range(20):
        time.sleep(1)
        seen = seen or "@S #t" in ev("""(let ((s (-> *traffic-engine* alert-state target-status-array 1)) (p (coop-player-target 1)))
          (format #t "@S ~A~%" (and p (= (handle->process (-> s handle)) p) (logtest? (-> s flags) (traffic-target-flag visible-ever)))))""")
        if seen:
            break
    check("a guard sees player 2", seen)
    ev("(begin (send-event *traffic-manager* 'set-alert-level 0) 0)")


def test_steer(_pads):
    """People and guards in the street steer around either player: each nav mesh gets a sphere for both."""
    # the spheres are in the scratchpad during the update only: look there, the method is wrapped only once
    ev("""(begin (define-perm *nav-spy-old* object #f) (define-perm *nav-spy-mine* object #f)
      (define-perm *nav-spy* vector (new 'global 'vector))
      (when (!= (the-as object (method-of-type nav-engine add-all-spheres)) *nav-spy-mine*)
        (set! *nav-spy-old* (method-of-type nav-engine add-all-spheres))
        (defmethod add-all-spheres ((this nav-engine))
          ((the-as (function nav-engine none) *nav-spy-old*) this)
          (let ((h (-> this nav-mesh-addr sphere-hash)))
            (+! (-> *nav-spy* z) 1.0)
            (dotimes (j 2)
              (let ((tgt (coop-player-target j)) (found #f))
                (when tgt
                  (dotimes (i (-> h object-count))
                    (if (< (vector-vector-distance (the-as vector (-> h sphere-array i)) (-> tgt control trans)) (meters 0.1))
                        (set! found #t))))
                (if found (+! (-> *nav-spy* data j) 1.0)))))
          (none))
        (set! *nav-spy-mine* (the-as object (method-of-type nav-engine add-all-spheres)))) 0)""")

    def held():
        """shares of the mesh updates in one second with a sphere at [player 1, player 2], standing still"""
        time.sleep(1)
        ev("(begin (vector-reset! *nav-spy*) 0)")
        time.sleep(1)
        x, y, n = [float(v) for v in re.search(r"@S " + " ".join([F] * 3),
                   ev('(format #t "@S ~f ~f ~f~%" (-> *nav-spy* x) (-> *nav-spy* y) (-> *nav-spy* z))')).groups()]
        return [round(x / n, 2), round(y / n, 2)] if n else [-1, -1]

    go("ctysluma-start")
    time.sleep(3)
    n = held()
    check("walkers steer around both players", n == [1.0, 1.0], n)
    ev("(begin (coop-stop) 0)")
    n = held()
    check("co-op off: around player 1", n == [1.0, 0.0], n)


def test_air_aim(_pads):
    """A jump shot's wide cone: with co-op, what is behind the player is skipped and the guard in front is still found."""
    go("ctysluma-start")
    time.sleep(3)
    ev("(begin (define-perm *aim-list* object #f) (set! *aim-list* (the-as object (new 'global 'boxed-array collide-shape 2))) 0)")

    def found():
        """the gun's wide search from between two walkers, toward one of them: which it locks"""
        # get-trans may hand out one shared vector: the first is copied before the second call
        out = ev("""(let ((list (the-as (array collide-shape) *aim-list*)) (tr (-> *traffic-engine* vehicle-tracker-array))
              (at (new 'stack 'vector)) (dir (new 'stack 'vector))
              (front (the-as process-focusable #f)) (back (the-as process-focusable #f)))
          (dotimes (i (the int (-> tr active-object-count)))
            (let ((p (the-as process-focusable (handle->process (-> tr active-object-list i)))))
              (when (and p (= (-> p type) crimson-guard) (not (focus-test? p dead inactive disable)))
                (if (not front) (set! front p) (if (not back) (set! back p))))))
          (when (and front back)
            (set! (-> dir quad) (-> (get-trans front 3) quad))
            (vector-average! at dir (get-trans back 3))
            (vector-! dir dir at)
            (vector-normalize! dir 1.0)
            (set! (-> list 0) (the-as collide-shape (-> front root)))
            (set! (-> list 1) (the-as collide-shape (-> back root)))
            (set! (-> list length) 2)
            (let ((m (find-nearest-focusable list at (meters 1000) (search-info-flag crate enemy cull-angle)
                       (the-as search-info-flag 3) dir at 16384.0)))
              (format #t "@M ~A~%" (cond ((= m front) 'front) ((= m back) 'back) (else 'none))))) (none))""")
        m = re.search(r"@M (\S+)", out)
        return m[1] if m else out[-300:]

    end = time.monotonic() + 20
    while (r := found()) not in ("front", "back", "none") and time.monotonic() < end:
        time.sleep(1)  # two guards must walk there first
    check("air aim: the guard in front, with one behind", r == "front", r)
    ev("(begin (coop-stop) 0)")
    time.sleep(0.5)
    r = found()
    check("co-op off: as the game does, nothing", r == "none", r)


def walk_at(pad, player, x, z, seconds=1.6):
    """Hold the stick toward (x, z), camera relative: how near the player came, in metres"""
    nearest, end = 1000.0, time.monotonic() + seconds
    while time.monotonic() < end:
        px, _, pz, cx, cz = state()[player][1]
        d, n = ((x - px) ** 2 + (z - pz) ** 2) ** 0.5, ((px - cx) ** 2 + (pz - cz) ** 2) ** 0.5 or 1.0
        nearest = min(nearest, d)
        fx, fz, dx, dz = (px - cx) / n, (pz - cz) / n, (x - px) / (d or 1.0), (z - pz) / (d or 1.0)
        pad.stick("l", dz * fx - dx * fz, dx * fx + dz * fz)
        time.sleep(0.05)
    pad.neutral()
    return nearest


def place(player, x, y, z):
    ev(f"""(begin (move-to-point! (-> (coop-player-target {player - 1}) control)
      (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0)) 0)""")


def test_market(pads):
    """The market holds more solid things than the collision hash (256): each player keeps those around them,
    wherever the other one is."""
    tanker, stall, basket = (524.3, 9.0, 475.6), (402.6, 10.0, 519.65), 23706  # 125 m apart; a basket at 399.2, 519.65

    def near(player):
        """(solid things within 25 m, those of them in the hash)"""
        out = ev(f"""(let ((at (-> (coop-player-target {player - 1}) control trans)) (p (-> *collide-hit-by-others-list* alive-list next0))
              (n 0) (k 0))
          (while (!= p (-> *collide-hit-by-others-list* alive-list-end))
            (let* ((s (the-as collide-shape (-> (the-as connection p) param1))) (i (-> s actor-hash-index)))
              (when (< (vector-vector-distance at (-> s trans)) (meters 25))
                (+! n 1)
                (if (and (>= i 0) (< i (-> *actor-hash* object-count)) (= s (-> *actor-hash* object-array i object))) (+! k 1))))
            (set! p (-> p next0)))
          (format #t "@N ~D ~D~%" n k))""")
        return tuple(map(int, re.search(r"@N (\d+) (\d+)", out).groups()))

    def kept(what, player):
        n, k = near(player)
        check(what, n >= 5 and n == k, f"({k} of {n})")

    def broken():
        return "@idle" not in ev(f"""(let ((e (entity-by-aid (the-as uint {basket}))))
          (format #t "@~A~%" (if (and e (-> e extra process)) (-> e extra process state name) 'gone)))""")

    for me, other in ((2, 1), (1, 2)):
        # an earlier run broke the basket for the rest of the game
        ev(f"""(let ((e (entity-by-aid (the-as uint {basket}))))
          (if e (logclear! (-> e extra perm status) (entity-perm-status dead))) 0)""")
        go("ctymarkb-tanker")
        place(me, *stall)
        time.sleep(10)  # the actors are born a few at a time
        n = int(re.search(r"@L (\d+)", ev('(format #t "@L ~D~%" (-> *collide-hit-by-others-list* length))'))[1])
        check("the market is over the hash's limit", n > 256, f"({n} solid things)")
        kept(f"player {me} at the stall, {other} 125 m away: what is around player {me} is in the hash", me)
        kept(f"and what is around player {other}", other)
        d = walk_at(pads[me - 1], me, 399.21, 519.65)
        check(f"player {me} cannot walk through the basket", d > 1.0, f"(came to {d:.1f} m of its middle)")
        press(pads[me - 1], "circle")
        time.sleep(1.2)
        check(f"player {me}'s spin breaks it", broken())
    ev("(begin (coop-stop) 0)")
    time.sleep(8)
    n, k = [int(v) for v in re.search(r"@N (\d+) (\d+)", ev("""(format #t "@N ~D ~D~%" (-> *collide-hit-by-others-list* length)
      (-> *actor-hash* object-count))"""))[0].split()[1:]]
    check("co-op off: the hash is filled as far as it goes", k == min(n, 256), f"({k} of {n})")


def test_street_danger(pads):
    """Either player's drawn gun, shot and driving reach the people in the street, once; the guard sounds the alarm."""
    street, start = (924.7, 9.0, 242.6), (1062.2, 9.0, 221.9)  # 140 m apart
    def spy():
        """Counts what the citizens and guards are told. Their code comes with the city and is wrapped only once."""
        ev("""(begin (define-perm *spy-civ* object #f) (define-perm *spy-guard* object #f) (define-perm *spy-mine* object #f)
          (define-perm *spy-on* object #f) (set! *spy-on* (the-as object #t))
          (when (!= (the-as object (method-of-type civilian general-event-handler)) *spy-mine*)
            (set! *spy-civ* (method-of-type civilian general-event-handler))
            (set! *spy-guard* (method-of-type crimson-guard general-event-handler))
            (defmethod general-event-handler ((this civilian) (arg0 process) (arg1 int) (arg2 symbol) (arg3 event-message-block))
              (if (and *spy-on* (or (= arg2 'clear-path) (= arg2 'avoid) (= arg2 'panic)))
                  (format 0 "@EV ~D ~A ~X ~D~%" (-> *display* base-clock integral-frame-counter) arg2 (-> arg3 param 0) (-> this pid)))
              ((the-as (function civilian process int symbol event-message-block object) *spy-civ*) this arg0 arg1 arg2 arg3))
            (defmethod general-event-handler ((this crimson-guard) (arg0 process) (arg1 int) (arg2 symbol) (arg3 event-message-block))
              (if (and *spy-on* (or (= arg2 'clear-path) (= arg2 'panic)))
                  (format 0 "@EV ~D ~A ~X ~D~%" (-> *display* base-clock integral-frame-counter) arg2 (-> arg3 param 0) (-> this pid)))
              ((the-as (function crimson-guard process int symbol event-message-block object) *spy-guard*) this arg0 arg1 arg2 arg3))
            (set! *spy-mine* (the-as object (method-of-type civilian general-event-handler)))) 0)""")

    def activate(kind, player, ahead, side):
        """A citizen or guard of the test's own from the traffic's reserve, in front of the player: their pid"""
        out = ev(f"""(let* ((s (new 'stack 'traffic-object-spawn-params)) (c (-> (coop-player-target {player - 1}) control))
              (f (new 'stack 'vector)))
          (vector-z-quaternion! f (-> c quat))
          (set! (-> s position quad) (-> c trans quad))
          (+! (-> s position x) (+ (* (-> f x) (meters {ahead})) (* (-> f z) (meters {side}))))
          (+! (-> s position z) (- (* (-> f z) (meters {ahead})) (* (-> f x) (meters {side}))))
          (set! (-> s nav-mesh) (find-nearest-nav-mesh (-> s position) (the-as float #x7f800000)))
          (quaternion-identity! (-> s rotation)) (vector-reset! (-> s velocity)) (set! (-> s nav-branch) #f)
          (set! (-> s object-type) (traffic-type {kind})) (set! (-> s behavior) (the-as uint 0)) (set! (-> s id) (the-as uint 0))
          (set! (-> s flags) (traffic-spawn-flags)) (set! (-> s proc) #f)
          (send-event *traffic-manager* 'activate-object s)
          (format #t "@A ~D~%" (if (-> s proc) (-> s proc pid) -1)))""")
        pid = re.search(r"@A (-?\d+)", out)[1]
        if pid == "-1":
            sys.exit(f"FAIL activate: no {kind} left in the traffic's reserve")
        return pid

    def off(pid):
        ev(f'(begin (let ((p (process-by-pid (the-as int {pid})))) (if p (send-event p (quote traffic-off-force)))) 0)')

    def told(mark, pid):
        """[(frame, message, danger)] since mark"""
        return [(f, m, d) for f, m, d, p in re.findall(r"^@EV (\d+) (\S+) (\S+) (\d+)", log("gk")[mark:], re.M) if p == pid]

    def once(events, dangers=1):
        """No danger told the same thing twice in one frame; a clear-path carries no sign of whose it is, one each"""
        return all(events.count(e) <= (dangers if e[1] == "clear-path" else 1) for e in set(events))

    def alert():
        return int(re.search(r"@AL (\d+)", ev('(format #t "@AL ~D~%" (-> *traffic-engine* alert-state level))'))[1])

    def calm():
        ev("""(begin (send-event *traffic-manager* 'set-alert-level 0)
          (dotimes (i 2) (let ((p (coop-player-target i))) (when p (send-event p 'end-mode)
            (target-timed-invulnerable (seconds 30) p 1)))) 0)""")
        time.sleep(1)

    def draw(player):
        ev(f"""(begin (logior! (-> *game-info* features) (game-feature gun gun-red gun-yellow gun-blue gun-dark))
          (let ((prev (coop-switch-context {player - 1}))) (dotimes (j 4) (set! (-> *game-info* gun-ammo j) 50.0))
          (coop-switch-context prev))
          (send-event (coop-player-target {player - 1}) 'change-mode 'gun #f (pickup-type eco-yellow)) 0)""")

    def stand(player, at):
        place(player, *at)
        ev(f"""(let ((c (-> (coop-player-target {player - 1}) control)))
          (quaternion-axis-angle! (-> c quat-for-control) 0.0 1.0 0.0 (degrees 191.0)) (rot->dir-targ! c) 0)""")
        time.sleep(3)

    def gun(who, player, dangers=1):
        """A drawn gun, then a shot past a guard."""
        calm()
        civ = activate("citizen-norm-1", player, 8.0, 1.5)
        time.sleep(1.5)
        mark = len(log("gk"))
        draw(player)
        time.sleep(1.2)
        got = told(mark, civ)
        check(f"{who} draws a gun: the citizen is told to get away, once a frame", got and once(got, dangers),
              f"({len(got)} times, {sorted({m for _, m, _ in got})})")
        off(civ)  # the shot must not hit anyone
        check(f"{who}: no alarm yet", alert() == 0)
        guard = activate("crimson-guard-1", player, 35.0, 1.0)
        time.sleep(0.5)
        mark = len(log("gk"))
        press(pads[player - 1], "r1")
        time.sleep(1.5)
        got = told(mark, guard)
        check(f"{who} fires past a guard: the guard hears it, once a frame", got and once(got, dangers), f"({len(got)} times)")
        check(f"{who} fires past a guard: the alarm", alert() >= 1, f"(level {alert()})")
        off(guard)
        calm()

    def drive(who, player):
        calm()
        ev(f"(begin (send-event (coop-player-target {player - 1}) 'change-mode 'pilot #f (vehicle-type bikea)) 0)")
        time.sleep(3)
        civ = activate("citizen-norm-1", player, 9.0, 0.5)
        time.sleep(0.3)
        mark = len(log("gk"))
        pads[player - 1].button("cross", True)
        time.sleep(1.2)
        pads[player - 1].button("cross", False)
        got = told(mark, civ)
        check(f"{who} drives at people: they are told to get away, once a frame", got and once(got),
              f"({len(got)} times, {sorted({m for _, m, _ in got})})")
        off(civ)

    go("ctysluma-start")
    spy()
    for me, other in ((2, 1), (1, 2)):
        go("ctysluma-start")
        stand(other, start)
        stand(me, street)
        time.sleep(3)
        gun(f"player {me}", me)
        drive(f"player {me}", me)

    go("ctysluma-start")
    stand(1, start)
    stand(2, street)
    calm()
    kill(2, "generic")
    time.sleep(1)
    standing(15, 1, 2)
    stand(2, street)
    time.sleep(3)
    gun("player 2 after a death", 2)

    go("ctysluma-start")
    stand(1, street)
    stand(2, (street[0] + 3.0, street[1], street[2]))
    calm()
    civ = activate("citizen-norm-1", 1, 8.0, 1.5)
    time.sleep(1.5)
    mark = len(log("gk"))
    draw(1)
    draw(2)
    time.sleep(1.2)
    got = told(mark, civ)
    sources = {d for _, m, d in got if m != "clear-path"}
    check("both draw together: each is a danger of their own, once a frame", len(sources) == 2 and once(got, 2),
          f"({len(got)} times, {len(sources)} sources)")
    off(civ)
    calm()

    go("ctysluma-start")
    ev("(begin (coop-stop) 0)")
    time.sleep(0.5)
    stand(1, street)
    time.sleep(3)
    gun("player 1 with co-op off", 1)
    ev("(begin (set! *spy-on* (the-as object #f)) 0)")


def test_lift(pads):
    """A lift asks the player who stands on it, and takes along the partner, who is nearer to its origin at the gate."""
    lift = '(the-as elevator (-> (entity-by-name "sew-elevator-15") extra process))'
    for rider in (1, 2):
        go("sewer-start")
        ev(f"""(let* ((o (-> {lift} root trans)) (on (new 'stack 'vector)) (off (new 'stack 'vector)))
          (set! (-> on quad) (-> {lift} root root-prim prim-core world-sphere quad)) (set! (-> on y) (+ (-> o y) (meters 0.5))) (set! (-> on w) 1.0)
          (set! (-> off quad) (-> o quad)) (set! (-> off x) (- (-> o x) (meters 3)))
          (move-to-point! (-> (coop-player-target {rider - 1}) control) on) (move-to-point! (-> (coop-player-target {2 - rider}) control) off) 0)""")
        a = state()
        time.sleep(6)
        b = state()
        check(f"player {rider} takes the lift up, both arrive", len(b) == 2 and all(b[i][1][1] - a[rider][1][1] > 35 for i in b),
              [round(b[i][1][1] - a[rider][1][1], 1) for i in b])
        check("both are free", all(v[0] == "target-stance" for v in b.values()), [v[0] for v in b.values()])


def test_airlock(pads):
    """Player 2 leads from the atoll into the city. Both came through the lock before, so its doors are still open."""
    def walk(player, a, b):
        for i in range(int(abs(b - a))):
            z = a + (i + 1) * (1 if b > a else -1)
            ev(f"""(let* ((c (-> (coop-player-target {player - 1}) control)) (p (new 'stack 'vector))) (set! (-> p quad) (-> c trans quad))
              (set! (-> p x) (meters 558.2)) (set! (-> p z) (meters {z})) (+! (-> p y) (meters 0.15)) (move-to-point! c p) 0)""")
            time.sleep(0.08)

    def is_open(door):
        return "@open" in ev(f"""(let ((d (the-as process-drawable (process-by-ename "com-airlock-{door}")))) (format #t "@~A~%" (if d (-> d state name) #f)))""")

    go("ctysluma-start")
    go("atoll-airlock")
    for i in (1, 2):
        walk(i, -811, -845)
    z = -845
    for stop, door in ((-829, "outer-1"), (-825, "inner-18"), (-803, "inner-17")):
        walk(2, z, stop)
        z = stop
        ok = any(is_open(door) or time.sleep(0.5) for _ in range(16))
        check(f"player 2 leads: {door} opens", ok)
        if not ok:
            return
    walk(2, z, -785)
    time.sleep(3)
    s = state()
    check("the partner is through as well", len(s) == 2 and s[1][1][2] > -823, s)


def test_distance(pads):
    """Too far apart: player 2 comes back beside player 1, or into the free seat of the vehicle they drive."""
    far, near = '(-> (get-continue-by-name *game-info* "ctysluma-alley") trans)', "(new 'static 'vector :x (meters 924.7) :y (meters 9) :z (meters 242.6) :w 1.0)"
    move = lambda player, to: ev(f"(begin (move-to-point! (-> (coop-player-target {player - 1}) control) {to}) 0)")  # noqa: E731
    name = lambda s, i: s.get(i, ("gone",))[0]  # noqa: E731

    def back(what, a, want="target-stance", most=3.0, limit=4):
        """Player 2 comes back to player 1, who stays; in time, a fall and a death would take longer on foot"""
        end = time.monotonic() + limit
        while True:
            s = state()
            gap = dist({1: s[1]}, {1: s[2]}, 1) if len(s) == 2 else -1
            ok = name(s, 2) == want and 0 <= gap < most
            if ok or time.monotonic() > end:
                break
            time.sleep(0.2)
        check(what, ok and 0 <= dist(a, s, 1) < 1, f"({gap:.1f} m apart, {name(s, 2)}, player 1 moved {dist(a, s, 1):.1f} m)")

    def stays(what, wait_for=2.0):
        time.sleep(wait_for)
        s = state()
        gap = dist({1: s[1]}, {1: s[2]}, 1) if len(s) == 2 else -1
        check(what, gap > 130, f"({gap:.1f} m apart, {name(s, 2)})")

    go("ctysluma-start")
    a = state()
    move(2, near)
    stays("138 m apart: player 2 stays where they are")
    ev("(begin (set-master-mode 'pause) 0)")
    move(2, far)
    stays("paused: nobody is moved", 1.0)
    move(2, near)
    ev("(begin (set-master-mode 'game) 0)")
    time.sleep(0.3)
    ev("(begin (send-event (coop-player-target 0) 'change-mode 'grab #t) 0)")
    time.sleep(0.3)
    move(2, far)
    stays("player 1 in a scene: nobody is moved", 1.5)
    ev("(begin (send-event (coop-player-target 0) 'end-mode) 0)")
    back("220 m apart: player 2 is brought back", a)
    ev("(begin (deactivate (coop-player-target 1)) 0)")
    back("player 2 is gone: comes back", a)
    ev(f"""(let ((c (-> (coop-player-target 0) control)) (up (new 'stack 'vector))) (set! (-> up quad) (-> c trans quad))
      (+! (-> up y) (meters 14)) (move-to-point! c up) (move-to-point! (-> (coop-player-target 1) control) {far}) 0)""")
    back("player 1 falls from 14 m: player 2 is brought back to the ground", a)

    ev("(begin (send-event (coop-player-target 1) 'change-mode 'pilot #f (vehicle-type bikea)) 0)")
    time.sleep(3)
    check("player 2 drives", name(state(), 2) == "target-pilot-stance", name(state(), 2))
    move(1, far)
    time.sleep(0.3)
    back("player 2 drives, player 1 on foot: brought back on foot", state())

    go("ctysluma-start")
    park("carb")
    ev(f"(begin (send-event (coop-player-target 0) 'change-mode 'pilot {PARKED} 0 #f) 0)")
    time.sleep(3)
    a = state()
    move(2, far)
    back("player 1 drives: player 2 comes into the free seat", a, "target-pilot-stance")
    pads[0].button("cross", True)
    time.sleep(1.5)
    pads[0].button("cross", False)
    b = state()
    check("pad 1 drives both", dist(a, b, 1) > 5 and dist(a, b, 2) > 5, f"({dist(a, b, 1):.1f} m, {dist(a, b, 2):.1f} m)")
    time.sleep(2)
    press(pads[1], "triangle")
    time.sleep(3)
    check("player 2 gets out", "pilot" not in name(state(), 2) and name(state(), 1) == "target-pilot-stance", (name(state(), 1), name(state(), 2)))

    go("ctysluma-start")
    park("bikea")  # player 2's is one of the world: one made by 'change-mode would go away with them
    ev(f"""(begin (send-event (coop-player-target 1) 'change-mode 'pilot {PARKED} 0 #f)
      (send-event (coop-player-target 0) 'change-mode 'pilot #f (vehicle-type bikea)) 0)""")
    time.sleep(3)
    a = state()
    check("both drive a bike", [name(a, i) for i in (1, 2)] == ["target-pilot-stance"] * 2, [name(a, i) for i in (1, 2)])
    ev(f"""(let ((v {PARKED})) (set! (-> v rbody state position quad) (-> {near} quad))
      (+! (-> v rbody state position x) (meters -30)) 0)""")
    back("both drive, no free seat: player 2 is on foot below player 1", a, most=8)
    bike = lambda: [float(v) for v in re.search(rf"@V {F} {F}", ev(f"""(let ((v {PARKED}))
      (if v (format #t "@V ~M ~M~%" (-> v root trans x) (-> v root trans z)) (format #t "@V 0.0 0.0~%")))""")).groups()]
    check("player 1 still drives", name(state(), 1) == "target-pilot-stance", name(state(), 1))
    time.sleep(3)  # the bike rolls out
    c = bike()
    pads[0].button("cross", True)
    time.sleep(1.5)
    pads[0].button("cross", False)
    d, b = bike(), state()
    check("the bike left behind is still there", any(d), d)
    moved = sum((x - y) ** 2 for x, y in zip(c, d)) ** 0.5
    check("pad 1 drives player 1's bike, the one left behind stands", dist(a, b, 1) > 5 and moved < 3,
          f"({dist(a, b, 1):.1f} m, left bike {moved:.1f} m)")


def mission():
    """What the running mission, its failure, the scene and the players do"""
    text = ev("""(let ((c (-> *task-manager-engine* alive-list next0)) (f (the-as process (handle->process (-> *fail-mission-control* process)))))
      (format #t "@M ~A" (if (!= c (-> *task-manager-engine* alive-list-end)) (-> (the-as process (-> (the-as connection c) param1)) state name) #f))
      (format #t " ~A ~A ~A" (if f (-> f state name) #f) *master-mode* (if *scene-player* (-> *scene-player* 0 state name) #f))
      (format #t " ~D ~D ~D" (-> *game-info* total-deaths) (-> *game-info* total-trys) (-> *coop* views))
      (dotimes (i 2) (let ((p (coop-player-target i))) (format #t " ~A" (cond ((not p) 'gone) ((focus-test? p dead) 'dead)
        ((focus-test? p grabbed) 'held) (else 'free))))) (format #t "~%"))""")
    keys = ("manager", "fail", "mode", "scene", "deaths", "tries", "views", "p1", "p2")
    return dict(zip(keys, (re.search(r"@M (.*)", text) or ["", ""])[1].split()))


def until(limit, ok):
    """The mission as soon as ok(mission), or after `limit` seconds"""
    end = time.monotonic() + limit
    while True:
        m = mission()
        if (m and ok(m)) or time.monotonic() > end:
            return m
        time.sleep(0.1)


def play(task, node, place):
    """Start a mission as the debug menu does, both players at its checkpoint"""
    ev("(begin (coop-stop) (set-master-mode 'game) 0)")
    ev(f"""(begin (play-task (game-task {task}) 'debug #f) {f"(task-node-close! (game-task-node {node}))" if node else ""}
      (start 'play (get-continue-by-name *game-info* "{place}")) 0)""")
    time.sleep(2)
    wait(f"{task} starts", '(format #t "@~A~%" (if *target* (-> *target* state name) #f))', "@target-stance", 20)
    ev("(begin (coop-start) 0)")
    standing(6, 1, 2)
    m = until(5, lambda m: m["manager"] == "active")
    check(f"{task} runs", m.get("manager") == "active", m)


def test_mission_rules(pads):
    """One dead: the mission goes on. Both dead, or failed for another reason: it starts again once, with both. Scenes hold both."""
    city = ("city-keira-delivery", "", "ctyport-hiphog-no-hiphog")  # fails with the question to try again
    forest = ("forest-protect", "forest-protect-meeting", "forest-tree")  # fails with a message only

    def event(what):
        ev(f"""(begin (send-event (the-as process (-> (the-as connection (-> *task-manager-engine* alive-list next0)) param1)) '{what}) 0)""")

    def again(what, before, limit=9):
        """The mission has started again: once, both are free, beside each other"""
        m = until(limit, lambda m: m["fail"] == "#f" and m["p1"] == m["p2"] == "free" and m["deaths"] + m["tries"] != before)
        s = standing(5, 1, 2)
        gap = dist({1: s[1]}, {1: s[2]}, 1) if len(s) == 2 else -1
        time.sleep(1)
        m = mission()
        check(f"{what}: starts again once, both together", int(m["deaths"]) + int(m["tries"]) == 1 and
              m["fail"] == "#f" and 0 <= gap < 3, f"({gap:.1f} m apart, {m})")
        check(f"{what}: settings back", settings()[:5] == NORMAL, settings())

    play(*city)
    ev("""(let ((m (the-as task-manager (-> (the-as connection (-> *task-manager-engine* alive-list next0)) param1)))) (set-time! (-> m start-time)) 0)""")
    time.sleep(0.5)
    timer = """(let* ((m (the-as task-manager (-> (the-as connection (-> *task-manager-engine* alive-list next0)) param1)))
      (h (handle->process (-> m hud-timer)))) (format #t "@T ~D ~D~%" (if h (-> h pid) 0) (if h (coop-owner-player h) -1)))"""
    a = re.search(r"@T (\d+) (-?\d)", ev(timer)).groups()
    for me in (1, 2):
        kill(me, "generic")
        time.sleep(0.6)
        m = mission()
        check(f"player {me} dies: the mission goes on", (m["manager"], m["fail"], m[f"p{me}"], m[f"p{3 - me}"]) == ("active", "#f", "dead", "free"), m)
        standing(8, 1, 2)
        m = mission()
        check(f"player {me} is back: the mission still runs", (m["manager"], m["p1"], m["p2"], m["deaths"], m["tries"]) == ("active", "free", "free", "0", "0"), m)
    b = re.search(r"@T (\d+) (-?\d)", ev(timer)).groups()
    check("the mission's timer stays in player 1's view", a == b and a[1] == "0", f"{a} -> {b}")

    kill(1, "generic")
    time.sleep(0.5)
    kill(2, "generic")
    until(12, lambda m: m["mode"] == "freeze")
    press(pads[1], "cross")
    again("both dead", "00")

    play(*city)
    event("fail")
    m = until(4, lambda m: m["mode"] == "freeze")
    check("failed: both are held, one view", (m["p1"], m["p2"], m["mode"], m["views"]) == ("held", "held", "freeze", "1"), m)
    press(pads[1], "triangle")
    m = until(4, lambda m: m["fail"] == "#f" and m["p1"] == m["p2"] == "free")
    check("given up with pad 2: both are free", (m["p1"], m["p2"], m["mode"]) == ("free", "free", "game"), m)

    play(*forest)
    event("fail")
    m = until(4, lambda m: m["mode"] == "freeze")
    check("failed without a question: player 2 is held", (m["p1"], m["p2"]) == ("dead", "held"), m)
    press(pads[1], "cross")
    again("failed without a question", "00")

    play(*forest)
    kill(1, "generic")
    time.sleep(0.5)
    event("fail")
    again("failed while player 1 dies alone", "00", 14)

    play(*forest)
    ev("(begin (set! (-> (coop-player-target 1) fact health) 5.0) 0)")
    a = state()
    event("complete")
    m = until(9, lambda m: m["scene"] == "play-anim")
    check("scene: both are held, one view", (m["scene"], m["p1"], m["p2"], m["views"]) == ("play-anim", "held", "held", "1"), m)
    time.sleep(1)
    press(pads[1], "triangle")
    m = until(6, lambda m: m["scene"] == "#f" and m["p1"] == m["p2"] == "free")
    b = standing(3, 1, 2)
    check("scene skipped with pad 2: both are free where they were", (m["p1"], m["p2"]) == ("free", "free") and
          0 <= dist(a, b, 1) < 1 and 0 <= dist(a, b, 2) < 1, f"(moved {dist(a, b, 1):.1f} m, {dist(a, b, 2):.1f} m, {m})")
    seen = ev("""(format #t "@D ~A ~f~%" (logtest? (-> (coop-player-target 1) draw status) (draw-control-status no-draw))
      (-> (coop-player-target 1) fact health))""")
    check("scene: player 2 is visible again, with their health", "@D #f 5.0000" in seen, seen.split("\n")[0])

    go("ctysluma-start")
    ev('(begin (process-spawn scene-player :init scene-player-init "city-keira-delivery-intro" #t "hiphog-start") 0)')
    until(20, lambda m: m["scene"] == "play-anim")
    time.sleep(1)
    press(pads[1], "triangle")
    until(8, lambda m: m["scene"] == "#f")
    s = standing(6, 1, 2)
    gap = dist({1: s[1]}, {1: s[2]}, 1) if len(s) == 2 else -1
    check("a scene moves player 1: player 2 is there too", 0 <= gap < 10 and dist(s, {1: [0, [1062, 8, 222]]}, 1) > 100, f"({gap:.1f} m apart)")

    for me in (2, 1):
        go("ctysluma-start")
        park("carb")
        ev(f"(begin (send-event (coop-player-target 0) 'change-mode 'pilot {PARKED} 0 #f) 0)")
        time.sleep(3)
        beside_car(2, -3, 0.5, 0)
        time.sleep(0.5)
        press(pads[1], "triangle")
        time.sleep(3)
        kill(me, "explode")
        time.sleep(0.8)
        s, during, other = state(), settings(), 3 - me
        check(f"player {me} explodes in the car: the world goes on, the partner sits on", s[me][0] == "target-pilot-death" and
              s[other][0] == "target-pilot-stance" and during[0] == "#t" and during[3] == "0" and
              (me == 1 or during[2] == "cam-string"), f"({s[1][0]}, {s[2][0]}, {during})")
        time.sleep(4)
        s, after = state(), settings()
        check(f"player {me} is back, nothing reset", len(s) == 2 and "death" not in s[1][0] + s[2][0] and after == NORMAL + ["0"], f"({s[1][0]}, {s[2][0]}, {after})")


MANAGER = "(the-as task-manager (-> (the-as connection (-> *task-manager-engine* alive-list next0)) param1))"


def test_city_missions(pads):
    """Player 2 reaches the goals the city's missions measure: two deliveries and a passenger. Player 1 only stands by.
    Then both race: two deaths start both again, and both are free after a win."""
    import jak2_missions as missions

    def sub_state():
        """The running mission's sub-state, -1 when it is over"""
        m = re.search(r"@N (\d+)", ev(f"""(when (nonzero? (-> *task-manager-engine* length)) (let ((m {MANAGER}))
          (if (and (-> m next-state) (= (-> m next-state name) 'active)) (format #t "@N ~D~%" (-> m sub-state)))))"""))
        return int(m[1]) if m else -1

    def reaches(limit, *wanted):
        end = time.monotonic() + limit
        while (now := sub_state()) not in wanted and time.monotonic() < end:
            time.sleep(0.2)
        return now in wanted, f"(sub-state {now})"

    def move(*places):
        """[(player, form of a vector, x, y, z in metres from it)], in the same frame; a driver takes the car along"""
        ev("(begin " + "".join(f"""(let* ((p (coop-player-target {n - 1})) (v (new 'stack-no-clear 'vector))
          (c (the-as vehicle (if (and (focus-test? p pilot) (nonzero? (-> p pilot))) (handle->process (-> p pilot vehicle)) #f))))
          (set! (-> v quad) (-> {at} quad)) (+! (-> v x) (meters {x})) (+! (-> v y) (meters {y})) (+! (-> v z) (meters {z}))
          (when c (set! (-> c rbody state position quad) (-> v quad)) (vector-reset! (-> c rbody state lin-momentum)))
          (move-to-point! (-> p control) v))""" for n, at, x, y, z in places) + " 0)")

    def drive(car):
        ev(f"(begin (send-event (coop-player-target 1) 'change-mode 'pilot {car} 0 #f) 0)")

    missions.start("city-krew-delivery")
    bike = f"(-> (the-as process-drawable (handle->process (-> {MANAGER} slave 0))) root trans)"
    move((1, bike, 1, 0, 0), (2, bike, 0, 0, 3))
    drive(f"(handle->process (-> {MANAGER} slave 0))")
    check("delivery: it is on the way when player 2 drives, player 1 beside it", *reaches(5, 0))
    ev(f"(begin (set! (-> {MANAGER} end-pos quad) (-> {bike} quad)) 0)")
    check("delivery: done when player 2 arrives", *reaches(5, -1))
    missions.start("city-shuttle")
    park("carb")
    drive(PARKED)
    time.sleep(2)
    rider = f"(-> (the-as process-drawable (handle->process (-> {MANAGER} slave 0))) root trans)"
    end = time.monotonic() + 8
    while "@R #t" not in ev(f'(format #t "@R ~A~%" (if (handle->process (-> {MANAGER} slave 0)) #t #f))') and time.monotonic() < end:
        time.sleep(0.3)
    move((1, rider, 0, 1, 6), (2, rider, 5, 1.5, 0))
    check("shuttle: the passenger gets into player 2's car", *reaches(15, 1))
    move((1, rider, 0.5, 0, 0))
    time.sleep(1.5)
    check("shuttle: they stay in it, player 1 beside them", sub_state() == 1, f"(sub-state {sub_state()})")
    move((1, "(-> *city-shuttle-info* 1 pos)", 0, 1, 6), (2, "(-> *city-shuttle-info* 1 pos)", 2, 1.5, 0))
    check("shuttle: player 2 brings them to their stop", *reaches(15, 2))
    missions.start("city-keira-delivery")
    drive(f"(handle->process (-> {MANAGER} slave 0))")
    time.sleep(2)
    check("timed delivery: the clock starts when player 2 drives", "@T #t" in ev(f'(format #t "@T ~A~%" (nonzero? (-> {MANAGER} start-time)))'))
    # the finish 11 m from player 2, away from player 1: its radius is 12 m
    ev(f"""(let ((d (new 'stack-no-clear 'vector)) (p (-> (coop-player-target 1) control trans)))
      (vector-! d p (-> (coop-player-target 0) control trans)) (set! (-> d y) 0.0) (vector-normalize! d (meters 11))
      (vector+! (-> {MANAGER} end-pos) p d) 0)""")
    check("timed delivery: done when only player 2 is there", *reaches(5, -1))
    s = state()
    check("both are still there", len(s) == 2, f"({s.get(1, ('gone',))[0]}, {s.get(2, ('gone',))[0]})")

    missions.start("stadium-race-class3")
    race_board(2)
    r = race_until(20, both_race)
    check("race: both ride when player 2 gets on", both_race(r), f"({r})")
    kill(2, "instant-death")
    kill(1, "instant-death")
    end = time.monotonic() + 12
    while missions.status()["message"] != 1 and time.monotonic() < end:
        time.sleep(0.3)
    press(pads[0], "cross")
    time.sleep(2)
    r = race_until(20, both_race)
    check("race: both start again after both deaths", both_race(r), f"({r})")
    race_steer(1)
    time.sleep(3)  # over the line for the first time, that begins the race of each racer
    race_last_meters(1)
    r = race_until(15, lambda r: r["state"] != "active")
    time.sleep(1.5)
    press(pads[0], "cross")
    end = time.monotonic() + 5
    while not missions.status()["movie"] and time.monotonic() < end:
        time.sleep(0.2)
    s, seen = missions.watch(20)
    check("race: both stand after the scene that follows a win", r["state"] == "win" and seen["settled"] and race_on_foot(s),
          f"({r['state']}, {missions.describe(s)})")


def race():
    """{state, two (both have a racer), begun, 1 and 2: {riding, dead, lap, first (in the race's order), shown: what their counters show}}"""
    text = ev("""(when (and *race-manager* (-> *race-manager* 0))
      (format #t "@R ~A ~A ~A~%" (-> *race-manager* 0 next-state name) (if (coop-race-two?) #t #f)
        (if (logtest? (-> *race-state* flags) (race-flags begun)) #t #f))
      (when (coop-race-two?) (dotimes (i 2) (let ((prev (coop-switch-context i)) (r (-> *race-state* racer-array (-> *coop-race* racer i))))
        (format #t "@~D ~A ~A ~D " (+ i 1) (if (coop-riding? i (coop-race-bike *race-state* i)) #t #f)
          (if (logtest? (-> r flags) (racer-flags dead)) #t #f) (-> r lap-count))
        (format #t "~D ~D ~D ~D~%" (-> r rank) (-> *game-info* race-position) (-> *game-info* race-current-lap-count) (-> *game-info* race-timer))
        (coop-switch-context prev)))))""")
    head = re.search(r"@R (\S+) (\S+) (\S+)", text)
    result = {"state": head[1] if head else "", "two": bool(head) and head[2] == "#t", "begun": bool(head) and head[3] == "#t"}
    for m in re.finditer(r"@(\d) (\S+) (\S+) (\d+) (-?\d+) (-?\d+) (\d+) (\d+)", text):
        result[int(m[1])] = {"riding": m[2] == "#t", "dead": m[3] == "#t", "lap": int(m[4]), "rank": int(m[5]),
                             "shown": (int(m[6]), int(m[7])), "timer": int(m[8])}
    return result


def race_until(limit, ok):
    """The race as soon as ok(race) holds, or after `limit` seconds"""
    end = time.monotonic() + limit
    while not ok(r := race()) and time.monotonic() < end:
        time.sleep(0.2)
    return r


def both_race(r):
    return r["begun"] and r["two"] and all(r[p]["riding"] and not r[p]["dead"] for p in (1, 2))


def race_board(player):
    """This player gets on their race bike"""
    ev(f"""(begin (send-event (coop-player-target {player - 1}) 'change-mode 'pilot (coop-race-bike *race-state* {player - 1}) 0 #f) 0)""")


def race_steer(*players):
    """The game drives these players' bikes, as after the finish line"""
    for p in players:
        ev(f"""(let ((b (the-as vehicle-racer (coop-race-bike *race-state* {p - 1}))))
          (select-path-randomly-from-mask b (-> *race-state* info safe-paths))
          (logior! (-> b flags) (rigid-body-object-flag player-grabbed)) 0)""")


def race_on_foot(status):
    return len(status["players"]) == 2 and not any("pilot" in p["state"] for p in status["players"].values())


def race_last_meters(player):
    """This player is back at the start of a stadium race, in the last lap, and drives over the line"""
    # root trans too: the bike takes its place from it when its physics go off and on again, far from its driver
    ev(f"""(let* ((r (-> *race-state* racer-array (-> *coop-race* racer {player - 1}))) (b (coop-race-bike *race-state* {player - 1})))
      (set! (-> b rbody state position quad) (-> r start-position quad)) (+! (-> b rbody state position y) (meters 1.5))
      (set! (-> b root trans quad) (-> b rbody state position quad))
      (forward-up-nopitch->quaternion (-> b rbody state rotation) (-> *race-state* info start-dir) *y-vector*)
      (vector-reset! (-> b rbody state lin-momentum)) (vector-reset! (-> b rbody state ang-momentum))
      (set! (-> r lap-count) (-> *race-state* info lap-count)) (+! (-> r lap-count) -1) (set! (-> r lap-quadrant) 3) 0)""")
    race_steer(player)


def race_restart():
    """The race starts again with co-op running, as after "Try again?"; the first start is before co-op is on"""
    before = dict(re.findall(r"@I (\d) (\d+)", ev(PIDS)))
    ev("(begin (send-event (ppointer->process (-> (handle->process (-> *race-state* manager)) parent)) 'retry-immediately) 0)")
    end = time.monotonic() + 25
    while time.monotonic() < end:
        now = dict(re.findall(r"@I (\d) (\d+)", ev(PIDS)))
        if len(now) == 2 and all(now[k] != before.get(k) for k in now) and race()["two"]:
            return
        time.sleep(0.3)


PIDS = '(dotimes (i 2) (let ((p (coop-player-target i))) (if p (format #t "@I ~D ~D~%" (+ i 1) (-> p pid)))))'


def game_runs():
    return "@UP" in ev('(format #t "@UP~%")', 5)


def test_race_first(_pads):
    """The first race after its code was loaded starts with co-op on. The game crashed in the harbor's race."""
    import jak2_missions as missions
    go("ctysluma-start")  # the race's code is loaded again after it
    ev("(begin (dm-play-task-with-continue (game-task city-burning-bush-race-port) (the-as string #f)) 0)", 10)
    time.sleep(5)
    ok = game_runs()
    check("the city race starts with co-op on", ok and missions.watch(25)[1]["settled"], f"(the game runs: {ok})")
    if ok:  # an open mission fails when a test goes somewhere else, and asks to try again
        ev("(begin (task-node-close! (game-task-node city-burning-bush-race-port-resolution)) 0)")
        missions.watch(25, 3)


def test_race_early(_pads):
    """The first race after its code was loaded ends in its first frame, before race-manager has set it up. The game crashed."""
    for coop in (True, False):
        go("ctysluma-start")
        if not coop:
            ev("(begin (coop-stop) 0)")
        ev("""(begin (define *coop-test-early* 0) (process-spawn-function process (lambda :behavior process ()
          (while (zero? *coop-test-early*)
            (when (process-by-name "race-manager" *active-pool*)
              (set! *coop-test-early* 1)
              (start 'play (get-continue-by-name *game-info* "ctysluma-start")))
            (suspend))
          (none)) :name "coop-test-early") 0)""")
        ev("(begin (dm-play-task-with-continue (game-task stadium-race-class3) (the-as string #f)) 0)", 10)
        end, reached = time.monotonic() + 30, False
        while not reached and time.monotonic() < end and game_runs():
            reached = "@E 1" in ev('(format #t "@E ~D~%" *coop-test-early*)', 5)
            time.sleep(0.3)
        time.sleep(3)
        ok = game_runs()
        check(f"a race ends in its first frame, {'co-op' if coop else 'alone'}", ok and reached, f"(reached {reached}, the game runs: {ok})")
        if not ok:
            break


def test_races(pads):
    """Both players race on their own bikes. Class 3: both get on, more than 150 m apart, player 1 dies, player 2 wins.
    Class 2 as Daxter: both die, again, an AI racer wins. The city: a missed ring. Co-op stops during a race."""
    import jak2_missions as missions

    def after(limit=20):
        """Both stand on foot with their own view, no scene"""
        s, seen = missions.watch(limit)
        return seen["settled"] and race_on_foot(s), f"({missions.describe(s)})"

    missions.start("stadium-race-class3")
    race_board(2)
    r = race_until(20, both_race)
    check("class 3: player 2 gets on, player 1 is on their bike too and the race starts", both_race(r), f"({r})")
    race_steer(2)
    end = time.monotonic() + 20
    while (far := dist(state_ := state(), {1: state_.get(2, state_.get(1))}, 1)) < 200 and time.monotonic() < end:
        time.sleep(0.3)
    r = race()
    check("class 3: both race on 200 m apart", far >= 200 and both_race(r), f"({far:.0f} m)")
    check("class 3: each has their own place and lap", r[1]["shown"][0] == r[1]["rank"] and r[2]["shown"][0] == r[2]["rank"]
          and r[1]["rank"] != r[2]["rank"], f"({r[1]['shown']} {r[2]['shown']})")
    race_steer(1)
    time.sleep(3)
    kill(1, "instant-death")
    r = race_until(5, lambda r: r[1]["dead"])
    end = time.monotonic() + 12
    while (s := state()).get(1, ("",))[0] != "target-grab" and time.monotonic() < end:
        time.sleep(0.2)
    r, near = race(), dist(s, {1: s.get(2, s.get(1))}, 1) if s else 999
    check("class 3: player 1 is dead, player 2 races on with them at their side",
          r["state"] == "active" and r[1]["dead"] and r[2]["riding"] and s[1][0] == "target-grab" and near < 8, f"({s}, {near:.0f} m)")
    race_last_meters(2)
    r = race_until(15, lambda r: r["state"] != "active")
    check("class 3: player 2 wins alone", r["state"] == "win", f"({r['state']})")
    time.sleep(1.2)
    press(pads[1], "cross")
    end = time.monotonic() + 8
    while not missions.status()["movie"] and time.monotonic() < end:
        time.sleep(0.2)
    check("class 3: both stand after the scene", *after())

    missions.start("stadium-race-class2")
    race_restart()
    r = race_until(20, both_race)
    check("class 2: both start on their bikes", both_race(r), f"({r})")
    kill(1, "instant-death")
    kill(2, "instant-death")
    end = time.monotonic() + 12
    while missions.status()["message"] != 1 and time.monotonic() < end:
        time.sleep(0.3)
    press(pads[0], "cross")
    time.sleep(2)
    r = race_until(20, both_race)
    check("class 2: both dead, both race again", both_race(r), f"({r})")
    race_steer(1, 2)
    time.sleep(3)
    ev("(begin (set! (-> *race-state* finished-count) 1) 0)")
    race_last_meters(1)
    r = race_until(15, lambda r: r["state"] != "active")
    check("class 2: lost when an AI racer was first", r["state"] == "lose", f"({r['state']})")
    time.sleep(1.2)
    press(pads[1], "triangle")
    check("class 2: both on foot after the answer no", *after(25))

    missions.start("city-errol-challenge")
    race_board(1)
    r = race_until(15, both_race)
    check("city: both race", both_race(r), f"({r})")
    ev("(begin (set! (-> *coop-race* ring 0) 2) 0)")
    time.sleep(0.5)
    count = re.search(r"@C (\S+)", ev("""(let ((tm (the-as task-manager (process-by-name "city-errol-challenge-race" *active-pool*))))
      (format #t "@C ~D~%" (if tm (-> tm sub-state) -1)))"""))[1]
    check("city: the mission counts player 1's rings, for when co-op stops", count == "2", f"({count})")
    ev("(begin (set! (-> *coop-race* ring 1) 1) (coop-ring-pickup 3 (coop-race-bike *race-state* 1)) 0)")
    r = race_until(5, lambda r: r[2]["dead"])
    check("city: a missed ring is the end for player 2 only", r[2]["dead"] and not r[1]["dead"] and r["state"] == "active", f"({r})")
    kill(1, "instant-death")
    r = race_until(5, lambda r: r["state"] == "fail")
    check("city: the race fails with the second", r["state"] == "fail", f"({r['state']})")

    missions.start("stadium-burning-bush-race-class3")
    race_board(1)
    race_until(20, both_race)
    race_steer(1, 2)
    time.sleep(3)
    race_last_meters(1)
    r = race_until(15, lambda r: r["state"] != "active")
    time.sleep(2)
    press(pads[1], "triangle")  # no: the mission ends by killing player 1, while both are still on their bikes
    check("burning bush: after a win and the answer no, both stand", r["state"] == "win" and after(25)[0], f"({r['state']}, {after(1)[1]})")

    missions.start("stadium-race-class3")
    race_board(1)
    race_until(20, both_race)
    ev("(begin (coop-stop) 0)")
    time.sleep(1)
    r = race()
    check("co-op stops: player 1 races on alone", r["state"] == "active" and not r["two"] and state()[1][0].startswith("target-pilot"), f"({r})")
    missions.start("stadium-race-class3")
    race_board(1)
    race_until(20, both_race)
    race_steer(2)
    kill(1, "instant-death")
    end = time.monotonic() + 12
    while state().get(1, ("",))[0] != "target-grab" and time.monotonic() < end:
        time.sleep(0.2)
    ev("(begin (coop-stop) 0)")
    s = standing(15, 1)
    check("co-op stops with player 1 out: they are back on foot at the race's start", s[1][0] == "target-stance"
          and race()["state"] in ("idle", "active") and not race()["begun"], f"({s}, {race()})")


def huds():
    """{player: {hud piece: (is it shown, [its first three values])}}"""
    text = ev("""(let ((c (-> *hud-engine* alive-list next0)))
      (while (!= c (-> *hud-engine* alive-list-end))
        (let ((h (the-as hud (-> (the-as connection c) param1))))
          (format #t "@H ~D ~A ~A ~D ~D ~D~%" (+ 1 (max 0 (coop-owner-player h))) (-> h name) (if (hidden? h) #f #t)
            (-> h values 0 target) (-> h values 1 target) (-> h values 2 target)))
        (set! c (-> c next0))) 0)""")
    out = {1: {}, 2: {}}
    for m in re.finditer(r'@H (\d) "?hud-([\w-]+)"? (#t|#f) (-?\d+) (-?\d+) (-?\d+)', text):
        out[int(m[1])][m[2]] = (m[3] == "#t", [int(v) for v in m.groups()[3:]])
    return out


def health_rings():
    """Which halves of the picture show the green health ring: [left, right]"""
    from PIL import Image
    im = Image.open(shot(f"{RUN}/hud.png")).convert("RGB").resize((1920, 1080))
    return [sum(n for n, (r, g, b) in im.crop((x + 25, 795, x + 145, 1005)).getcolors(1 << 16) if g > 200 and r < 60 and b < 60) > 500 for x in (0, 960)]


def hidden(*players):
    """Wait until the health of these players is hidden"""
    end = time.monotonic() + 6
    while time.monotonic() < end:
        h = huds()
        if not any(h[p].get("health", (False,))[0] for p in players):
            return True
        time.sleep(0.2)
    return False


def test_level_missions(pads):
    """Missions outside the city: actors appear, regions count both players, one player drives a mech and the other is held."""
    import jak2_missions as m

    def actor(name):
        got = re.search(r"@A " + " ".join([F] * 3), ev(f"""(let ((p (process-by-ename "{name}"))) (if p (format #t "@A ~M ~M ~M~%"
            (-> (the-as process-drawable p) root trans x) (-> (the-as process-drawable p) root trans y) (-> (the-as process-drawable p) root trans z))))"""))
        return got and [float(v) for v in got.groups()]

    def put(player, x, y, z):
        ev(f"""(let ((p (coop-player-target {player - 1}))) (if p (move-to-point! (-> p control)
            (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0))) 0)""")

    def region(script, which=0):
        """The middle of the region whose enter script (which=1: the one run inside) contains this, and the script"""
        text = ev(f"""(dotimes (i (-> *level* length)) (let ((l (-> *level* level i))) (when (= (-> l status) 'active)
            (let ((tr (-> l bsp region-trees))) (when (nonzero? tr) (dotimes (k (-> tr length)) (when (= (-> tr k name) 'target)
            (let ((d (the-as drawable-inline-array-region-prim (-> tr k data2 (+ (-> tr k length) -1)))))
            (dotimes (j (-> d length)) (let* ((q (-> d data j)) (r (-> q region))) (when (and r (-> r {("on-enter", "on-inside")[which]}))
            (format #t "@R ~M ~M ~M ~A~%" (-> q bsphere x) (-> q bsphere y) (-> q bsphere z) (-> r {("on-enter", "on-inside")[which]})))))))))))))""", 30)
        return next(([float(v) for v in r[:3]], r[3]) for r in re.findall(r"@R " + " ".join([F] * 3) + r" (.*)", text) if script in r[3])

    def walk(frames, **ways):
        """p1=(from, to), p2=(from, to): in a straight line, a step per frame, both in the same frame (the leash)"""
        steps = ""
        for who, (a, b) in ways.items():
            axes = " ".join(f"(set! (-> v {n}) (lerp (meters {p}) (meters {q}) f))" for n, p, q in zip("xyz", a, b))
            steps += (f"(let ((p (coop-player-target {int(who[1]) - 1}))) {axes} (set! (-> v w) 1.0)"
                      " (if (and p (not (focus-test? p grabbed))) (move-to-point! (-> p control) v)))")
        ev(f"""(process-spawn-function process (lambda () (dotimes (i {frames})
            (let ((v (new 'stack-no-clear 'vector)) (f (/ (the float i) {float(frames)}))) {steps}) (suspend))))""")

    goal = "ruins-mech-move-block-1"
    done = lambda: "@C #t" in ev(f'(format #t "@C ~A~%" (task-node-closed? (game-task-node {goal})))')  # noqa: E731
    for me in (1, 2):
        other = 3 - me
        m.start("ruins-mech")
        mech, (spot, _) = actor("mech-2"), region(goal)
        check("a mech is there while co-op runs", mech)
        if not mech:
            return
        put(me, mech[0] + 1.5, mech[1] + 0.5, mech[2])
        time.sleep(1.5)
        for _ in range(3):  # a prompt or a landing can swallow the button
            press(pads[me - 1], "triangle")
            time.sleep(0.5)
            if "mech" in state().get(me, ("",))[0]:
                break
        time.sleep(3)
        s = state()
        check(f"player {me} drives the mech, the other is held beside them", s.get(me, ("",))[0] == "target-mech-stance" and
              s.get(other, ("",))[0] == "target-grab" and dist({1: s[me]}, {1: s[other]}, 1) < 1, f"({s.get(me)} {s.get(other)})")
        ev("(begin (task-node-close! (game-task-node ruins-mech-break-wall-1)) 0)")
        time.sleep(1)
        before = done()
        put(me, *spot)
        time.sleep(1)
        check(f"player {me} reaches the mission's goal in the mech", done() and not before)
        kill(me, "generic")
        time.sleep(3)
        s = standing(10, 1, 2)
        time.sleep(1)
        check(f"player {me} dies in the mech: both start again, a mech is there", all(s.get(p, ("",))[0] == "target-stance"
              for p in (1, 2)) and actor("mech-2"), f"({s.get(1)} {s.get(2)})")
    m.start("fortress-dump")
    spot, script = region('(want-continue "')
    name = re.search(r'want-continue "([^"]+)', script)[1]
    where = lambda: re.search(r'@N "?([^"\s]*)', ev('(format #t "@N ~A~%" (-> *game-info* current-continue name))'))[1]  # noqa: E731
    start = where()
    put(1, *spot)  # 250 m away: player 2 would be brought back
    time.sleep(2)
    ev(f'(begin (set-continue! *game-info* "{start}" #f) 0)')
    before = where()
    # through it within one frame: the region is a plane, and they fall
    ev(f"""(begin (set! (-> *coop-region-pos* x) (meters {spot[0] + 25})) (set! (-> *coop-region-pos* y) (meters {spot[1]}))
        (set! (-> *coop-region-pos* z) (meters {spot[2]})) (set! (-> *coop-region-pos* w) 1.0)
        (move-to-point! (-> (coop-player-target 1) control)
          (new 'static 'vector :x (meters {spot[0] - 2}) :y (meters {spot[1]}) :z (meters {spot[2]}) :w 1.0)) 0)""")
    time.sleep(0.5)
    check("player 2 on foot sets the checkpoint of a region", before != name and where() == name, f"({before} -> {where()}, {name})")

    m.start("sewer-enemy")  # a region that turns two blades on at its entry and off at its exit
    m.protect()
    on = lambda: "@G 1" in ev("""(let ((p (the-as sew-tri-blade (process-by-ename "sew-tri-blade-20")))) (if p (format #t "@G ~D~%"
        (-> p switch-state))))""")  # noqa: E731
    inside, seen = region("sew-tri-blade-20")[0], []
    outside = [inside[0], inside[1] + 50, inside[2]]
    for stays, leaves in ((2, 1), (1, 2)):
        put(1, *inside)
        put(2, *inside)
        time.sleep(0.5)
        both = on()
        put(leaves, *outside)
        put(stays, *inside)
        time.sleep(0.2)
        one = on()
        put(stays, *outside)
        put(leaves, *outside)
        time.sleep(0.2)
        seen.append((both, one, on()))
    check("a region is left when the last of both leaves it", seen == [(True, True, False)] * 2, seen)

    m.start("dig-knock-down")
    m.protect()
    fixed = lambda: "@C #f" not in ev('(format #t "@C ~A~%" (-> *setting-control* cam-current entity-name))')  # noqa: E731
    spot, back, seen = region('"camera-227"', 1)[0], state(), []
    for me in (2, 1):
        put(me, *spot)
        time.sleep(0.4)
        seen.append(fixed())
        put(me, *back[me][1][:3])
        time.sleep(1)
    check("a region's fixed camera takes player 1's view for player 1 only", seen == [False, True], seen)

    m.start("dig-find-totem")
    ev("""(begin (start 'play (get-continue-by-name *game-info* "dig3b-back-room")) 0)""")
    time.sleep(3)
    standing(30, 1, 2)
    log = lambda: re.search(r"@L (\d+) (\d+) (\S+)", ev("""(let ((p (the-as dig-log (process-by-ename "dig-log-1")))) (if p
        (format #t "@L ~D ~D ~A~%" (-> p pressed-count) (-> p total-buttons) (-> p state name))))"""))  # noqa: E731
    here, there = state()[1][1], actor("dig-log-1")  # the log grabs the nearer player and shows them its own camera
    gap = dist({1: ("", here)}, {1: ("", there)}, 1)
    put(2, here[0] + 4 * (there[0] - here[0]) / gap, here[1] + 0.3, here[2] + 4 * (there[2] - here[2]) / gap)
    time.sleep(1)
    before, cameras = log(), state()
    for button in (0, 8):
        ev(f"""(begin (send-event (process-by-ename "dig-log-1") 'hit {button}) 0)""")
        time.sleep(1.5)
    after, shown = log(), state()
    check("a second button counts while the log still rises", before and after and int(after[1]) - int(before[1]) == 2 and
          after[3] == "moving", f"({before and before[0]} -> {after and after[0]})")
    until(10, lambda _: "@C #f" in ev('(format #t "@C ~A~%" (-> *setting-control* cam-current entity-name))'))
    time.sleep(0.5)
    end = state()
    moved = [dist(cameras, s, p, 3, 5) for s, p in ((shown, 2), (shown, 1), (end, 1))]
    check("the log's camera is for player 2, whom it holds; player 1's view stays, also at its end",
          moved[0] > 50 and 0 <= moved[1] < 1 and 0 <= moved[2] < 1, "({:.1f} m, {:.1f} m, {:.1f} m)".format(*moved))

    m.start("sewer-escort")
    m.protect()
    hal = lambda: "@H #t" in ev("""(let ((p (the-as hal (process-by-ename "hal-sewer-1")))) (if p (format #t "@H ~A~%"
        (or (coop-mission-failing?) (nonzero? (-> p started-warning-time))))))""")  # noqa: E731
    seen = []
    # the companions are 200 m from Hal's own place, waypoint 29 has the course's usual distance check
    companions = """(dotimes (i 3) (send-event (process-by-ename (cond ((= i 0) "jinx-sewer-1") ((= i 1) "mog-sewer-1") (else "grim-sewer-1")))
        'move-trans (new 'static 'vector :x (meters 1361.0) :y (meters -88.5) :z (meters 601.0) :w 1.0)))
        (go-to-waypoint! (the-as hal (process-by-ename "hal-sewer-1")) 29 #f)"""
    near, far = "1361.0 -88.0 606.0".split(), "1241.3 -88.8 597.0".split()
    for places in ((near, far), (far, near), (far, far)):
        ev("(begin " + " ".join(f"""(move-to-point! (-> (coop-player-target {i}) control) (new 'static 'vector :x (meters {x}) :y (meters {y})
            :z (meters {z}) :w 1.0))""" for i, (x, y, z) in enumerate(places)) + companions + " 0)")
        time.sleep(0.6)
        seen.append(hal())
        companions = ""
    check("an escort's companions are too far away only when both players are", seen == [False, False, True], seen)

    m.start("mountain-lens")  # a camera region closes the node
    m.protect()
    started = lambda: "@C #t" in ev('(format #t "@C ~A~%" (task-node-closed? (game-task-node mountain-lens-started)))')  # noqa: E731
    before = started()
    walk(150, p2=((-567.4, 123.8, 209.2), (-646.8, 123.8, 209.2)))
    until(5, lambda _: started())
    check("player 2's camera counts for a mission's camera region", started() and not before)

    m.start("palace-cable")  # last: a scene that hangs stays until the game is started again
    m.protect()
    walk(40, p1=((210.6, 394, 200), (210.6, 394, 160)), p2=((212, 394, 202), (212, 394, 162)))  # loads the scene's level
    until(12, lambda _: "@T loaded" in ev("(format #t \"@T ~A~%\" (level-status *level* 'throne))"))
    # the end; player 1 is 100 m behind, before the place where the level appears
    walk(120, p1=((210.6, 409, 420), (210.6, 409, 420)), p2=((178.4, 427.2, 513.9), (134.4, 424.2, 513.9)))
    time.sleep(1.5)
    free = "@N #f" in ev('(format #t "@N ~A~%" (if *scene-player* #t #f))')
    check("player 2 is first at a scene whose level is not there: it waits for player 1", free and
          "grab" not in state().get(1, ("grab",))[0], f"({state()})")


def test_goals(pads):
    """Player 2 alone reaches the goals of missions, player 1 stays behind, near the companions if there are any."""
    import jak2_missions as m

    def put(*places, also=""):
        """[(player, x, y, z in metres)], all in the same frame"""
        ev("(begin " + "".join(f"""(move-to-point! (-> (coop-player-target {n - 1}) control)
            (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0)) """ for n, x, y, z in places) + also + " 0)")

    def yes(form):
        return "@Y #f" not in ev(f'(format #t "@Y ~A~%" {form})')

    def reached(name, form, before, after, also=""):
        """form is false with the players at `before`, true soon after player 2 went to `after`"""
        put(*before, also=also)
        time.sleep(0.7)
        early = yes(form)
        put(*before[:1], (2, *after))
        end = time.monotonic() + 3
        while not (now := yes(form)) and time.monotonic() < end:
            time.sleep(0.2)
        check(name, now and not early, f"(before: {early}, after: {now})")

    def at_waypoint(bot, n):
        return f"""(let ((b (the-as bot (process-by-ename "{bot}")))) (and b (-> b waypoint) (>= (-> b waypoint waypoint-id) {n})))"""

    for task, form in (("city-krew-collection", f"(>= (-> {MANAGER} count) 0)"), ("city-keira-delivery", f"(nonzero? (-> {MANAGER} start-time))")):
        m.start(task)
        at = [float(v) for v in re.search(r"@B " + " ".join([F] * 3), ev(f"""(let ((b (-> {MANAGER} begin-pos)))
            (format #t "@B ~M ~M ~M~%" (-> b x) (-> b y) (-> b z)))""")).groups()]
        far = [at[0] + 32, at[1] + 1, at[2]]
        reached(f"{task}: it begins when player 2 walks away from the start", form, [(1, *at), (2, *at)], far)

    m.start("city-help-kid")
    m.protect()
    reached("city-help-kid: Hal's scene starts when player 2 gets past him", at_waypoint("hal-help-kid-1", 3),
            [(1, 639, 9, -78), (2, 639, 9, -76)], (612, 9, -86))
    s, seen = m.watch(25)
    gap = dist({1: (0, s["players"][1]["pos"])}, {1: (0, s["players"][2]["pos"])}, 1) if len(s["players"]) == 2 else -1
    check("city-help-kid: after the scene both play on together, the fight has begun", seen["settled"] and 0 <= gap < 15 and
          yes(at_waypoint("hal-help-kid-1", 4)), f"({m.describe(s)}, {gap:.1f} m apart)")

    m.start("sewer-escort")
    m.protect()

    def hal_at(n):
        return f"""(let ((h (the-as hal (process-by-ename "hal-sewer-1")))) (ai-task-control-method-12 (-> h ai-ctrl) h)
            (go-to-waypoint! h {n} #f) (ai-task-control-method-10 (-> h ai-ctrl) h))"""

    companions = "".join(f"""(send-event (process-by-ename "{n}-sewer-1") 'move-trans
        (new 'static 'vector :x (meters 1241.3) :y (meters -88.8) :z (meters 597.0) :w 1.0))""" for n in ("jinx", "mog", "grim"))
    reached("sewer-escort: player 2 gets to the end of a passage first", at_waypoint("hal-sewer-1", 41),
            [(1, 1243, -88, 597), (2, 1244, -88, 597)], (1273, -88, 597), companions + hal_at(37))

    m.start("ruins-mech")
    x, y, z = [float(v) for v in re.search(r"@A " + " ".join([F] * 3), ev(f"""(let ((b (-> {MANAGER} begin-pos)))
        (format #t "@A ~M ~M ~M~%" (-> b x) (-> b y) (-> b z)))""")).groups()]
    reached("ruins-mech: the marker at the mech goes away when player 2 is there", f"(not (handle->process (-> {MANAGER} arrow)))",
            [(1, x + 12, y + 1, z), (2, x + 12, y + 1, z)], (x + 5, y + 1, z))


def test_bosses(pads):
    """Boss fights start with both and a boss stays with the player it attacks, also when the partner is nearer. Both die:
    one restart, with the boss and the floor back. The camera of a minigame is for the player who plays it."""
    import jak2_missions as m
    find = lambda kind: f"(search-process-tree *active-pool* (lambda ((p process)) (= (-> p type symbol) '{kind})))"  # noqa: E731
    cams = """(dotimes (i 2) (let ((c (coop-player-camera i))) (if (and c (-> c slave)) (format #t "@~A " (-> c slave 0 next-state name)))))"""

    def boss(kind):
        """(pinned player or 0, player its code runs for, position)"""
        text = ev(f"""(let ((b (the-as process-drawable {find(kind)}))) (if b (format #t "@B ~D ~D ~M ~M ~M~%"
          (if (= (handle->process (-> *coop-pin* proc)) b) (+ (-> *coop-pin* player) 1) 0) (+ (coop-player-for-process b) 1)
          (-> b root trans x) (-> b root trans y) (-> b root trans z))) 0)""")
        g = re.search(r"@B (\d) (\d) " + " ".join([F] * 3), text)
        return (int(g[1]), int(g[2]), [float(v) for v in g.groups()[2:]]) if g else (0, 0, None)

    for task, kind in (("palace-boss", "squid"), ("castle-boss", "krew-boss")):
        m.start(task)
        end = time.monotonic() + 15
        while not (b := boss(kind))[0] and time.monotonic() < end:
            if kind == "krew-boss":  # he shoots when his clones are gone
                ev(f"(let ((b (the-as krew-boss {find(kind)}))) (if b (set! (-> b num-clones-to-spawn) 0)) 0)")
                m.kill_enemies("krew-boss-clone", 300)
            time.sleep(0.2)
        who, s = b[0], state()
        check(f"{kind}: attacks one of two players", who and len(s) == 2, f"(player {who})")
        if not who:
            continue
        x, y, z = (a + (c - a) * 0.5 for a, c in zip(s[who][1], b[2]))
        ev(f"""(begin (move-to-point! (-> (coop-player-target {2 - who}) control) (new 'static 'vector
          :x (meters {x:.2f}) :y (meters {s[who][1][1] + 1:.2f}) :z (meters {z:.2f}) :w 1.0)) 0)""")
        time.sleep(0.1)
        s, b = state(), boss(kind)
        gap = {i: sum((s[i][1][j] - b[2][j]) ** 2 for j in (0, 2)) ** 0.5 for i in s}
        check(f"{kind}: stays with them, the partner is nearer", b[1] == who and gap[3 - who] < gap[who],
              f"(player {b[1]}, {gap[who]:.0f} m and {gap[3 - who]:.0f} m away)")

    m.start("tomb-boss")
    deaths = m.status()["deaths"]
    kill(1, "generic")
    kill(2, "generic")
    time.sleep(6)
    s = standing(15, 1, 2)
    time.sleep(3)
    deaths = m.status()["deaths"] - deaths
    check("widow: both die, one restart with the boss back", [v[0] for v in s.values()] == ["target-stance"] * 2 and deaths == 1
          and boss("widow")[2], f"({deaths} deaths, {[v[0] for v in s.values()]})")

    m.start("city-whack")
    go("hiphog-start")
    ev("(begin (task-node-close! (game-task-node city-whack-introduction)) (task-node-close! (game-task-node city-whack-wait)) 0)")
    end = time.monotonic() + 15
    while not (b := boss("whack-a-metal"))[0] and time.monotonic() < end:
        time.sleep(0.3)
    time.sleep(1.5)
    got = re.findall(r"@(cam-\S+)", ev(f"(begin {cams} 0)"))
    check("Whack-a-Metal: only the one who plays gets its camera", b[0] and len(got) == 2 and got[b[0] - 1] == "cam-fixed"
          and got[2 - b[0]] == "cam-string", f"(player {b[0]} plays, {got})")
    ev(f"(let ((b {find('whack-a-metal')})) (if b (deactivate b)) (send-event (coop-player-target 1) 'end-mode) 0)")


def test_finale(pads):
    """The final boss with two players: his health in both views, a stage ends while one is dead, both die, the end and its scene."""
    from PIL import Image
    import jak2_missions as m
    kor = '(the-as metalkor (process-by-name "metalkor-1" *active-pool*))'
    scene = "(if *scene-player* (ppointer->process *scene-player*))"

    def boss():
        """(state, stage)"""
        g = re.search(r"@K (\S+) (\d)", ev(f'(let ((b {kor})) (if (and b (-> b next-state)) (format #t "@K ~A ~D~%" (-> b next-state name) (-> b stage))) 0)'))
        return (g[1], int(g[2])) if g else ("gone", 0)

    def until(what, limit):
        """(boss, status) as soon as what(boss, status) is true, or after `limit` seconds"""
        end = time.monotonic() + limit
        while True:
            b, s = boss(), m.status()
            if what(b, s) or time.monotonic() > end:
                return b, s
            time.sleep(0.2)

    def last_hit(player):
        """This player's hit ends the stage: the boss's health is lowered, the rest is his own code."""
        m.protect()
        ev(f"""(let ((b {kor}) (e (new 'stack-no-clear 'event-message-block))) (set! (-> b stage-hit-points) 0.004)
          (set! (-> e from) (process->ppointer (coop-player-target {player - 1}))) (set! (-> e num-params) 2) (set! (-> e message) 'attack)
          (set! (-> e param 0) (the-as uint #f)) (set! (-> e param 1) (the-as uint (static-attack-info ((id (new-attack-id)) (damage 2.0)))))
          (send-event-function b e) 0)""")

    def bars():
        """Is his health bar in the left and in the right view?"""
        im = Image.open(shot(f"{RUN}/finale.png")).convert("RGB").resize((1920, 1080))
        return [max(c := im.getpixel((x, 965))) > 200 and min(c) < 60 for x in (625, 1587)]

    m.start("nest-boss")
    until(lambda b, s: "@#t" in ev(f'(format #t "@~A~%" (if (and {kor} (= (handle->process (-> *coop-pin* proc)) {kor})) #t #f))'), 10)
    time.sleep(0.5)
    got = bars()
    check("final boss: his health is in both views", got == [True, True], got)
    last_hit(1)
    b, _ = until(lambda b, s: b == ("hang-shoot-n-launch", 2), 10)
    check("final boss: player 1 ends the first stage", b == ("hang-shoot-n-launch", 2), b)
    m.protect()
    kill(1, "generic")
    time.sleep(1.2)
    last_hit(2)
    until(lambda b, s: s["movie"], 8)
    b, s = until(lambda b, s: b == ("chase-target", 3) and m.ready(s), 15)
    check("final boss: player 2 ends the second stage while player 1 is dead: both are in the third", b == ("chase-target", 3) and m.ready(s),
          (b, m.describe(s)))
    kill(1, "generic")
    time.sleep(0.8)
    kill(2, "generic")
    time.sleep(3)
    b, now = until(lambda b, s: b[1] == 1 and m.ready(s), 15)
    check("final boss: both die, one restart with the first stage", b[1] == 1 and m.ready(now) and now["deaths"] == s["deaths"] + 1,
          (b, now["deaths"] - s["deaths"], m.describe(now)))

    last_hit(1)
    until(lambda b, s: b == ("hang-shoot-n-launch", 2), 10)
    last_hit(2)
    until(lambda b, s: b == ("chase-target", 3) and m.ready(s), 15)
    m.protect()
    kill(1, "generic")
    time.sleep(1.2)
    last_hit(2)
    time.sleep(5)
    b, s = boss(), m.status()
    cams = re.findall(r"@(cam-\S+)", ev("""(begin (dotimes (i 2) (let ((c (coop-player-camera i))) (if (and c (-> c slave)) (format #t "@~A " (-> c slave 0 next-state name))))) 0)"""))
    check("final boss: his end holds both and shows itself to both, also to player 1 who was dead at the last hit", b == ("last-gasp", 4)
          and [p["state"] for p in s["players"].values()] == ["target-grab"] * 2 and cams == ["cam-circular"] * 2, (b, m.describe(s), cams))
    b, s = until(lambda b, s: s["movie"], 25)
    check("final boss: the ending starts and the story is closed", s["movie"] and s["views"] == 1
          and "@#t" in ev('(format #t "@~A~%" (task-node-closed? (game-task-node nest-boss-resolution)))'), (b, m.describe(s)))
    # the credits, which are five minutes from here, take these two settings away while the scene goes on
    until(lambda b, s: "play-anim" in ev(f'(let ((p {scene})) (format #t "@~A~%" (if (and p (-> p next-state)) (-> p next-state name) #f)))'), 15)
    time.sleep(1)
    ev(f"""(begin (remove-setting *setting-control* {scene} 'movie) (remove-setting *setting-control* {scene} 'process-mask)
      (apply-settings *setting-control*) 0)""")
    time.sleep(1)
    s = m.status()
    check("the credits have the whole picture", not s["movie"] and s["views"] == 1, (s["movie"], s["views"]))
    end = time.monotonic() + 40
    while not m.ready(s := m.status()) and time.monotonic() < end:
        if "@#t" in ev('(format #t "@~A~%" (if *scene-player* #t #f))'):
            press(pads[1], "triangle")
        time.sleep(1)
    port = ev('(format #t "@~S~%" (-> *game-info* current-continue name))')
    check("after the ending both play on in the city", m.ready(s) and "ctyport-start" in port, (m.describe(s), port[:40]))


def test_holds(pads):
    """Nobody stays held, locked out or counted twice: both deaths end in one frame, co-op starts while an object
    holds player 1 and stops during player 2's game or gun course, and the rider of a turret dies."""
    import jak2_missions as m
    find = lambda kind: f"(search-process-tree *active-pool* (lambda ((p process)) (= (-> p type symbol) '{kind})))"  # noqa: E731
    seen = lambda kind: (re.search(r"@K (\S+)", ev(f"""(let ((p {find(kind)})) (format #t "@K ~A~%" (if p (-> p next-state name)
      'gone)))""")) or ["", "?"])[1]  # noqa: E731

    def wait_for(limit, ok):
        end = time.monotonic() + limit
        while not (got := ok()) and time.monotonic() < end:
            time.sleep(0.15)
        return got

    def free(player):
        """In play, visible, solid, with the normal camera and without a minigame's settings, and their pad moves them"""
        text = ev(f"""(let ((p (coop-player-target {player - 1})) (c (coop-player-camera {player - 1}))) (when (and p c)
          (format #t "@F ~A ~A ~A" (focus-test? p grabbed dead) (logtest? (-> p draw status) (draw-control-status no-draw))
            (zero? (-> p control root-prim prim-core collide-as)))
          (format #t " ~A ~A ~A~%" (-> *setting-control* cam-current entity-name) (-> *setting-control* user-current gun)
            (if (-> c slave) (-> c slave 0 next-state name) #f))))""")
        moved, flags = 0, (re.search(r"@F (#.*)", text) or ["", "gone"])[1].strip()
        for way in (1.0, -1.0):  # a wall may be in one way
            a = state()
            pads[player - 1].stick("l", 0.0, way)
            time.sleep(0.6)
            pads[player - 1].neutral()
            moved = max(moved, dist(a, state(), player))
        return flags == "#f #f #f #f #t cam-string" and moved > 1, f"(player {player}: {flags}, {moved:.1f} m)"

    go("atoll-start")
    counts = []
    for _ in range(2):
        before = int(settings()[5])
        # deaths of the same length, from the same frame on
        ev("""(begin (dotimes (i 2) (send-event (coop-player-target i) 'attack-invinc #f (static-attack-info
          ((id (new-attack-id)) (mode 'endlessfall))))) 0)""")
        wait_for(8, lambda: int(settings()[5]) > before)
        standing(10, 1, 2)
        counts.append(int(settings()[5]) - before)
    check("both deaths end in the same frame: one restart is counted", counts == [1, 1], counts)

    m.start("dig-find-totem")
    ev("""(begin (start 'play (get-continue-by-name *game-info* "dig3b-back-room")) 0)""")
    time.sleep(2)
    standing(30, 1, 2)
    ev("(begin (coop-stop) 0)")
    time.sleep(0.3)
    ev("""(begin (send-event (process-by-ename "dig-log-1") 'hit 0) 0)""")  # it holds player 1 for some seconds
    time.sleep(0.3)
    ev("(begin (coop-start) 0)")
    end = time.monotonic() + 3
    while "stance" not in state().get(2, ("",))[0] and time.monotonic() < end:
        time.sleep(0.05)
    log = '(the-as process-drawable (process-by-ename "dig-log-1"))'
    ev(f"(begin (move-to-point! (-> (coop-player-target 1) control) (-> {log} root trans)) 0)")
    held = mission()["p1"]
    who = re.search(r"@R (\d) (\S+)", ev(f'(format #t "@R ~D ~A~%" (+ 1 (coop-player-for-process {log})) (-> {log} next-state name))'))
    wait_for(12, lambda: seen("dig-log") != "moving")
    time.sleep(1)
    ok, text = free(1)
    check("co-op starts while an object holds player 1: it lets go of them, player 2 is nearer", held == "held" and who and
          who[2] == "moving" and who[1] == "1" and ok, f"{text}, {held}, {who and who[0]}")

    m.start("city-play-onin-game")  # she has a game with player 2
    for _ in range(5):
        # player 1 stays where they are: near her nobody has a gun
        ev(f"""(let ((o (the-as process-drawable {find("onin-npc")})) (v (new 'stack-no-clear 'vector))) (vector-z-quaternion! v (-> o root quat))
          (vector-float*! v v (meters 3)) (vector+! v v (-> o root trans)) (+! (-> v y) (meters 0.3))
          (move-to-point! (-> (coop-player-target 1) control) v) 0)""")
        time.sleep(0.6)
        press(pads[1], "triangle")
        if wait_for(1, lambda: seen("onin-game") != "gone"):
            break
    runs = wait_for(6, lambda: seen("onin-game") in ("active", "attack"))
    ev("(begin (coop-stop) 0)")
    time.sleep(1)
    ok, text = free(1)
    check("co-op stops during player 2's game: it is over, player 1 is free", runs and ok and seen("onin-game") == "gone" and
          seen("onin-npc") != "gone", f"{text}, {seen('onin-game')}")

    m.start("city-yellow-gun-training")
    ev("""(begin (task-node-close! (game-task-node city-red-gun-training-introduction))
      (task-node-close! (game-task-node city-yellow-gun-training-introduction)) 0)""")
    manager = f"(the-as training-manager {find('training-manager')})"
    wait_for(4, lambda: seen("training-manager") == "yellow-training")
    ev(f"""(begin (move-to-point! (-> (coop-player-target 1) control) (-> {manager} actor-group 1 data 1 actor extra trans)) 0)""")
    time.sleep(0.5)
    ev(f"""(let ((p {manager})) (set! (-> p start-time) (+ (-> p clock frame-counter) 60)) 0)""")  # as the button at the door does
    runs = wait_for(4, lambda: seen("training-manager") == "course")
    ev("(begin (coop-stop) 0)")
    again = wait_for(5, lambda: seen("training-manager") == "yellow-training")
    ok, text = free(1)
    check("co-op stops during player 2's gun course: player 1 can start one", runs and again and ok, f"{text}, {seen('training-manager')}")

    m.start("drill-ship")
    m.protect()
    turret = '(the-as process-drawable (process-by-ename "turret-14"))'
    for _ in range(3):
        # behind it, the partner farther away, both in the same frame
        ev(f"""(let ((v (new 'stack-no-clear 'vector))) (dotimes (i 2) (let ((p (coop-player-target i))) (when p
          (vector-z-quaternion! v (-> {turret} root quat)) (vector-float*! v v (meters (if (= i 1) -2.8 -7.0)))
          (vector+! v v (-> {turret} root trans)) (move-to-point! (-> p control) v)))) 0)""")
        time.sleep(0.8)
        press(pads[1], "triangle")
        if wait_for(2, lambda: state().get(2, ("",))[0] == "target-turret-stance"):
            break
    s, before = state(), int(settings()[5])
    held = mission()["p1"]
    kill(2, "turret")
    wait_for(8, lambda: int(settings()[5]) > before)
    standing(10, 1, 2)
    (ok1, text1), (ok2, text2) = free(1), free(2)
    check("the rider of a turret dies: one restart, both are free", s[2][0] == "target-turret-stance" and held == "held" and
          int(settings()[5]) == before + 1 and ok1 and ok2, f"{text1} {text2}")


def test_hud(pads):
    """Player 2's half shows their own health and gun; what is shared is in player 1's half only."""
    own, shared = {"health", "dark-eco-symbol", "gun"}, {"map", "skullgem", "skill"}
    shown = lambda h, p: {k for k, v in h[p].items() if v[0]}  # noqa: E731
    go("atoll-start")
    ev("(begin (target-timed-invulnerable (seconds 60) (coop-player-target 0) 1) (target-timed-invulnerable (seconds 60) (coop-player-target 1) 1) 0)")
    h = huds()
    check("player 1 has every piece", own | shared <= set(h[1]), sorted(h[1]))
    check("player 2 has health and gun, nothing shared", set(h[2]) == own, sorted(h[2]))
    check("both hidden", hidden(1, 2) and health_rings() == [False, False])
    for me in (2, 1):
        ev(f"(begin (set! (-> (coop-player-target {me - 1}) fact health) {4 + me}.0) 0)")
        time.sleep(0.7)
        h = huds()
        check(f"player {me} is hurt: only their health shows", "health" in shown(h, me) and "health" not in shown(h, 3 - me) and
              h[me]["health"][1][0] == 40 + 10 * me, h)
        rings = health_rings()
        check(f"player {me} is hurt: drawn in their half only", rings == [me == 1, me == 2], rings)
        check(f"player {me}: health goes away again", hidden(me))
    press(pads[1], "l3")
    time.sleep(0.5)  # a debug build shows it when L3 is let go
    h = huds()
    check("pad 2's L3 shows player 2's health only", "health" in shown(h, 2) and "health" not in shown(h, 1), h)
    hidden(2)
    ev("(begin (logior! (-> *game-info* features) (game-feature gun gun-red gun-yellow gun-blue gun-dark)) 0)")
    for me in (2, 1):
        ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'gun #f (pickup-type eco-yellow)) 0)")
        time.sleep(1)
        h = huds()
        check(f"player {me} takes a gun: ammo shows", "gun" in shown(h, me) and h[me]["gun"][1][1] > 0, h[me])
        if me == 2:
            check("player 1 without a gun: no ammo", "gun" not in shown(h, 1), h[1])
    ev("(begin (show-hud #f) 0)")
    time.sleep(0.5)
    h = huds()
    check("both halves show everything at once", own <= shown(h, 1) and own == shown(h, 2), h)
    rings = health_rings()
    check("both halves draw it", rings == [True, True], rings)
    shutil.copy(f"{RUN}/hud.png", f"{RUN}/hud-both.png")
    ev("(begin (set-master-mode 'pause) 0)")
    time.sleep(0.5)
    check("paused: one view without player 2's health", "@V 1" in ev('(format #t "@V ~D~%" (-> *coop* views))') and not health_rings()[1])
    ev("(begin (set-master-mode 'game) 0)")
    time.sleep(0.5)
    kill(2, "generic")
    time.sleep(1)
    standing(10, 1, 2)
    h = huds()
    check("player 2 comes back: the same pieces, full health", set(h[2]) == own and h[2]["health"][1][0] == 80, h[2])
    ev("(begin (show-hud #f) 0)")
    time.sleep(0.5)
    check("player 2 comes back: health shows", "health" in shown(huds(), 2))
    ev("(begin (coop-stop) 0)")
    time.sleep(0.5)
    h = huds()
    check("co-op stops: player 2's pieces are gone", not h[2] and own | shared <= set(h[1]), h)


def owned():
    """{player: [yellow, red, blue, dark ammo, dark eco]}, each read in that player's context"""
    text = ev("""(dotimes (i 2) (let ((prev (coop-switch-context i)) (g *game-info*))
      (format #t "@A ~D ~f ~f ~f ~f ~f~%" (+ i 1) (-> g gun-ammo 0) (-> g gun-ammo 1) (-> g gun-ammo 2) (-> g gun-ammo 3) (-> g eco-pill-dark))
      (coop-switch-context prev)))""")
    return {int(m[1]): [float(v) for v in m.groups()[1:]] for m in re.finditer(r"@A (\d) " + " ".join([F] * 5), text)}


def test_ammo(pads):
    """Each player has their own ammo and dark eco; the save has player 1's, with a player 2 process around it too."""
    go("atoll-start")
    ev("""(begin (coop-stop) (logior! (-> *game-info* features) (game-feature gun gun-red gun-yellow gun-blue gun-dark))
      (dotimes (i 4) (set! (-> *game-info* gun-ammo i) 10.0)) (set! (-> *game-info* gun-ammo 3) 1.0) (set! (-> *game-info* eco-pill-dark) 40.0) (coop-start) 0)""")
    standing(5, 1, 2)
    ev("(begin (target-timed-invulnerable (seconds 90) (coop-player-target 0) 1) (target-timed-invulnerable (seconds 90) (coop-player-target 1) 1) 0)")
    a = owned()
    check("player 2 starts with player 1's ammo and no dark eco", a == {1: [10.0] * 3 + [1.0, 40.0], 2: [10.0] * 3 + [1.0, 0.0]}, a)
    for me in (2, 1):
        a = owned()
        ev(f"""(let ((p (coop-player-target {me - 1}))) (send-event p 'get-pickup (pickup-type ammo-yellow) {float(4 + me)})
          (send-event p 'get-pickup (pickup-type ammo-dark) 3.0) (send-event p 'get-pickup (pickup-type eco-pill-dark) {float(5 * me)}) 0)""")
        b = owned()
        want = [x + y for x, y in zip(a[me], (4 + me, 0, 0, 3, 5 * me))]
        check(f"player {me} picks up ammo and dark eco: only they get it", b[me] == want and b[3 - me] == a[3 - me], b)
    h, b = huds(), owned()
    for me in (2, 1):
        a = owned()
        ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'gun #f (pickup-type eco-yellow)) 0)")
        time.sleep(1.5)
        press(pads[me - 1], "r1")
        time.sleep(1)
        b, h = owned(), huds()
        check(f"player {me} shoots: only their ammo goes", b[me][0] < a[me][0] and b[3 - me] == a[3 - me], f"{a} -> {b}")
        check(f"player {me}'s hud shows their own", h[me]["gun"][1][1] == int(b[me][0]) and h[me]["dark-eco-symbol"][1][2] == int(b[me][4]), h[me])
    # the auto-save process is made in the target pool of the caller's context
    out = ev("""(let ((prev (coop-switch-context 1)) (p (the-as (pointer process) #f))) (set! p (auto-save-command 'error 0 0 *default-pool* #f))
      (format #t "@O ~D~%" (coop-owner-player (ppointer->process p))) (deactivate (ppointer->process p)) (coop-switch-context prev) 0)""")
    check("a save made near player 2 is player 1's", "@O 0" in out, out[-200:])
    # after many deaths the game gives a minimum of ammo with a new life, here a quarter of what a new game has
    ev("""(begin (define *coop-test-scale* (method-of-type game-info you-suck-scale))
      (method-set! game-info (method-id-of-type game-info you-suck-scale) (lambda ((this game-info) (arg0 object)) 0.25)) 0)""")
    m = re.search("@M " + " ".join([F] * 4), ev("""(let ((b *FACT-bank*)) (format #t "@M ~f ~f ~f ~f~%" (-> b ammo-yellow-start)
      (-> b ammo-red-start) (-> b ammo-blue-start) (-> b ammo-dark-start)))"""))
    least = [0.25 * float(v) for v in m.groups()] + [0]
    a = owned()
    kill(2, "generic")
    time.sleep(1)
    standing(10, 1, 2)
    b = owned()
    check("player 2 dies: they keep theirs or get the minimum, player 1 none", b == {1: a[1], 2: list(map(max, a[2], least))}, f"{a} -> {b}")
    kill(1, "generic")
    time.sleep(1)
    kill(2, "generic")
    time.sleep(2)
    standing(15, 1, 2)
    b = owned()
    check("both die: both keep theirs or get the minimum", b == {i: list(map(max, a[i], least)) for i in a}, f"{a} -> {b}")
    ev("(begin (method-set! game-info (method-id-of-type game-info you-suck-scale) *coop-test-scale*) 0)")
    a = owned()
    ev("""(begin (define *coop-test-save* (new 'debug 'game-save #x20000)) (save-game *game-info* *coop-test-save* "test")
      (initialize! *game-info* 'game *coop-test-save* (the-as string #f)) 0)""")
    time.sleep(3)
    standing(40, 1, 2)
    b = owned()
    check("a loaded game: player 1's from the save, player 2 a copy without dark eco", b == {1: a[1], 2: a[1][:4] + [0.0]}, f"{a} -> {b}")
    ev("(begin (coop-stop) 0)")
    a = {1: b[1]}
    b = re.search(r"@G " + F + " " + F, ev('(format #t "@G ~f ~f~%" (-> *game-info* gun-ammo 0) (-> *game-info* eco-pill-dark))'))
    check("co-op stops: player 1 keeps theirs", b and [float(b[1]), float(b[2])] == [a[1][0], a[1][4]], b and b[0])


def test_pills(_pads):
    """A dark eco pill the nearest player can't take goes to the other one in its range; else to the nearest."""
    def eco(player, amount):
        ev(f"(let ((prev (coop-switch-context {player - 1}))) (set! (-> *game-info* eco-pill-dark) {amount}) (coop-switch-context prev) 0)")

    def drop(me):
        """A pill 3 m from player me, on the way to the other, 8 m away"""
        ev(f"""(let ((a (-> (coop-player-target {me - 1}) control trans)) (b (-> (coop-player-target {2 - me}) control trans))
          (v (new 'stack 'vector))) (vector-lerp! v a b 0.375) (+! (-> v y) (meters 0.5))
          (birth-pickup-at-point v (pickup-type eco-pill-dark) 1.0 #f *entity-pool* (the-as fact-info #f)) 0)""")
        time.sleep(2.5)
        return [owned().get(i, [-1.0] * 5)[4] for i in (1, 2)]

    def apart(me):
        go("atoll-start")
        ev(f"""(let ((p (-> (coop-player-target {me - 1}) control)) (v (new 'stack 'vector)))
          (vector-z-quaternion! v (-> p quat-for-control)) (set! (-> v y) 0.0) (vector-normalize! v (meters 8)) (vector+! v v (-> p trans))
          (+! (-> v y) (meters 0.2)) (move-to-point! (-> (coop-player-target {2 - me}) control) v)
          (target-timed-invulnerable (seconds 30) (coop-player-target 0) 1) (target-timed-invulnerable (seconds 30) (coop-player-target 1) 1) 0)""")
        time.sleep(1)

    for me in (1, 2):
        other = 3 - me
        apart(me)
        eco(me, 10.0)
        eco(other, 10.0)
        a = drop(me)
        check(f"both can take a pill: player {me}, the nearest, gets it", a[me - 1] == 11 and a[other - 1] == 10, a)
        eco(me, 100.0)
        a = drop(me)
        check(f"player {me} is full: the pill goes to player {other}", a[other - 1] == 11, a)
        eco(me, 10.0)
        eco(other, 10.0)
        ev(f"(begin (target-timed-invulnerable 0 (coop-player-target {me - 1}) 1) 0)")
        kill(me, "generic")
        time.sleep(0.3)
        a = drop(me)
        check(f"player {me} is dying: the pill goes to player {other}", a[other - 1] == 11, a)
        standing(10, 1, 2)


def skin(view, jak):
    """How player view's half of the picture shows player jak's Jak: "dark" (white hair), "normal" (green hair), else the
    two pixel counts. Only that Jak is drawn, on the viewer's place or 1.2 m from it towards their camera, their back to it."""
    from PIL import Image
    spots = {i: v[1] for i, v in state().items()}
    x, y, z, cx, cz = spots[view]
    d = ((cx - x) ** 2 + (cz - z) ** 2) ** 0.5
    if jak != view:
        x, z = x + 1.2 * (cx - x) / d, z + 1.2 * (cz - z) / d

    def move(x, y, z):
        ev(f"""(move-to-point! (-> (coop-player-target {jak - 1}) control)
          (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0))""")

    move(x, y, z)
    ev("""(begin (send-event (ppointer->process *time-of-day*) 'change 'hour 12) (set! (-> *mood-control* overide cloud) 0.0)
      (set! (-> *mood-control* overide fog) 0.0) (set! (-> *mood-control* overide-weather-flag) #t) 0)""")  # colours of a clear noon
    ev("(begin (set! (-> *pc-settings* hinttitles?) #f) 0)")  # a spoken hint's white subtitles would be counted as white hair
    ev(f"""(let ((c (-> (coop-player-target {jak - 1}) control)) (a (atan (meters {x - cx}) (meters {z - cz}))))
      (quaternion-axis-angle! (-> c quat-for-control) 0.0 1.0 0.0 a) (quaternion-axis-angle! (-> c quat) 0.0 1.0 0.0 a)
      (rot->dir-targ! c)
      (logior! (-> (coop-player-target {2 - jak}) draw status) (draw-control-status no-draw)))""")  # Daxter goes too
    time.sleep(0.5)
    left = (view - 1) * 960 + 320  # the lower middle of that half, clear of the sky and the hud
    im = Image.open(shot(f"{RUN}/skin-{view}-{jak}.png")).convert("RGB").resize((1920, 1080)).crop((left, 324, left + 480, 1080))
    ev(f"""(begin (logclear! (-> (coop-player-target {2 - jak}) draw status) (draw-control-status no-draw))
      (set! (-> *mood-control* overide-weather-flag) #f) (set! (-> *pc-settings* hinttitles?) #t) 0)""")
    move(*spots[jak][:3])
    colors = im.getcolors(1 << 20)
    green = sum(n for n, (r, g, b) in colors if g > 150 and r > 100 and g > 0.95 * r and b < 0.4 * g)
    white = sum(n for n, c in colors if min(c) > 170 and max(c) - min(c) < 40)  # trousers too, but far fewer
    if white > 2000 and green * 5 < white:  # a yellow pickup in the grass may be in the picture (312 pixels)
        return "dark"
    return "normal" if green > 400 and white < 1500 else (green, white)


def friendly_fire(on):
    ev(f"(begin (set! (-> *pc-settings* coop-friendly-fire?) {on}) 0)")


def mark_spot():
    """Where player 1 stands now and which way: attack() starts from here"""
    ev("""(begin (define *coop-test-pos* (new 'global 'vector)) (define *coop-test-quat* (new 'global 'quaternion))
      (set! (-> *coop-test-pos* quad) (-> (coop-player-target 0) control trans quad))
      (quaternion-copy! *coop-test-quat* (-> (coop-player-target 0) control quat-for-control)) 0)""")


def attack(pads, me, metres, act, wait=1.0, turn=0):
    """Both back at the spot, the partner this far in front of it, the one who acts turned this many degrees left of
    them: (health the partner lost, metres they were moved, health the attacker lost)"""
    standing(8, 3 - me)
    ev(f"""(let ((a (-> (coop-player-target {me - 1}) control)) (v (-> (coop-player-target {2 - me}) control)) (d (new 'stack 'vector)))
      (move-to-point! a *coop-test-pos*) (quaternion-rotate-local-y! (-> a quat-for-control) *coop-test-quat* (degrees {turn}.0)) (rot->dir-targ! a)
      (vector-z-quaternion! d *coop-test-quat*) (vector-xz-normalize! d (meters {metres})) (vector+! d d *coop-test-pos*)
      (move-to-point! v d) (vector-reset! (-> v transv)) (vector-reset! (-> a transv))
      (dotimes (i 2) (let ((p (coop-player-target i))) (set! (-> p fact health) 8.0)
        (logclear! (-> p state-flags) (state-flags tinvul1 tinvul2)))) 0)""")
    time.sleep(0.4)
    a = state()
    act(pads[me - 1])
    time.sleep(wait)
    b, h = state(), [float(v) for v in re.findall("@H " + F, ev(
        '(dotimes (i 2) (format #t "@H ~f~%" (-> (coop-player-target i) fact health)))'))]
    x, z = (b[3 - me][1][k] - a[3 - me][1][k] for k in (0, 2))
    return 8.0 - h[2 - me], round((x * x + z * z) ** 0.5, 2), 8.0 - h[me - 1]


def give_gun(me, colour):
    # the event takes the eco's type; any other leaves the yellow gun in the hand
    ev(f"(begin (send-event (coop-player-target {me - 1}) 'change-mode 'gun #f (pickup-type eco-{colour})) 0)")
    time.sleep(1.2)


def no_gun(me):
    ev(f"(begin (send-event (coop-player-target {me - 1}) 'end-mode) 0)")
    time.sleep(0.8)


def test_moves(pads):
    """Guns, Dark Jak and the hoverboard with each pad: they work, and the partner is left alone."""
    def players():
        """{player: (state, health, last attack taken, vulnerable, dark, board, rail, gun, gun busy)}"""
        text = ev("""(dotimes (i 2) (let ((p (coop-player-target i))) (when p
          (format #t "@M ~D ~A ~f ~D" (+ i 1) (-> p state name) (-> p fact health) (-> p attack-info-rec id))
          (format #t " ~D ~D ~D" (if (logtest? (-> p state-flags) (state-flags sf2 tinvul1 tinvul2 sf4)) 0 1) (if (focus-test? p dark) 1 0) (if (focus-test? p board) 1 0))
          (format #t " ~D ~D ~D~%" (if (focus-test? p rail) 1 0) (-> p gun gun-type) (if (-> p skel top-anim frame-targ) 1 0)))))""")
        return {int(m[0]): (m[1], float(m[2]), *map(int, m[3:])) for m in re.findall(r"@M (\d) (\S+) (\S+)" + r" (-?\d+)" * 7, text)}

    def until(what, limit=3.0):
        """The players as soon as what(players) is true, or after `limit` seconds"""
        end = time.monotonic() + limit
        while True:
            p = players()
            if (len(p) == 2 and what(p)) or time.monotonic() > end:
                return p

    def drawn(me, gun):
        """The game ignores r1 while the gun is drawn, switched or recoils: wait until this one is ready"""
        return until(lambda p: p[me][7] == gun and not p[me][8])

    def in_front(me, metres):
        ev(f"""(let ((p (-> (coop-player-target {me - 1}) control)) (v (new 'stack 'vector)))
          (vector-z-quaternion! v (-> p quat-for-control)) (set! (-> v y) 0.0) (vector-normalize! v (meters {metres})) (vector+! v v (-> p trans))
          (+! (-> v y) (meters 0.2)) (move-to-point! (-> (coop-player-target {2 - me}) control) v) 0)""")
        time.sleep(0.2)

    def eco(me, amount):
        ev(f"(let ((prev (coop-switch-context {me - 1}))) (set! (-> *game-info* eco-pill-dark) {amount}) (coop-switch-context prev) 0)")

    alone = lambda a, b, p: a[p][1:3] == b[p][1:3]  # no damage, no attack taken  # noqa: E731
    ev("(begin (set! (-> *pc-settings* coop-friendly-fire?) #f) 0)")  # test_friendly_fire has it on
    go("atoll-start")
    mark_spot()
    ev("""(begin (coop-stop) (logior! (-> *game-info* features) (game-feature gun gun-red gun-yellow gun-blue gun-dark darkjak darkjak-bomb0))
      (dotimes (i 4) (set! (-> *game-info* gun-ammo i) 5.0)) (coop-start) 0)""")
    until(lambda p: all(v[0].startswith("target-stance") and v[3] for v in p.values()), 12)
    for me in (1, 2):
        other, pad = 3 - me, pads[me - 1]
        for gun, (name, button) in enumerate((("yellow", "down"), ("red", "up"), ("blue", "left"), ("dark", "right"))):
            press(pad, button)
            drawn(me, gun + 1)
            in_front(me, 3)
            a, x = players(), owned()
            pad.button("r1", True)
            time.sleep(0.5 if name == "dark" else 0.1)
            pad.button("r1", False)
            time.sleep(0.7)
            b, y = players(), owned()
            fired = [i for i in range(4) if y[me][i] < x[me][i]]
            check(f"player {me} fires the {name} gun: its ammo goes" + ("" if name == "dark" else ", the partner in front is not hit"),
                  fired == [gun] and y[other] == x[other] and a[other][3] and alone(a, b, other), f"{x[me]} -> {y[me]}, {b[other]}")
        press(pad, "down")
        drawn(me, 1)
        ev(f"(let ((prev (coop-switch-context {me - 1}))) (set! (-> *game-info* gun-ammo 0) 1.0) (coop-switch-context prev) 0)")
        press(pad, "r1")
        time.sleep(0.6)
        drawn(me, 1)
        press(pad, "r1")  # the game changes the gun when an empty one is fired
        p = until(lambda p: p[me][7] != 1)
        check(f"player {me} fires an empty gun: another one comes", owned()[me][0] == 0 and p[me][7] in (2, 3, 4), p[me])

    for me in (1, 2):
        other, pad = 3 - me, pads[me - 1]
        eco(me, 100.0)
        eco(other, 30.0)
        in_front(me, 3)
        a, fade = players(), []
        pad.button("l2", True)
        end = time.monotonic() + 1.2
        while time.monotonic() < end:
            fade.append(re.search(r"@D (\S+) (\S+) (\S+)", ev("""(format #t "@D ~f ~f ~f~%" (-> *setting-control* user-current bg-a)
              (-> *coop-context-p1* dark-fade) (-> *coop-context-p2* dark-fade))""")).groups())
        pad.button("l2", False)
        b, y = until(lambda p: p[me][0].startswith("target-stance")), owned()
        most = [max(float(f[i]) for f in fade) for i in range(3)]
        check(f"player {me} turns into Dark Jak, the partner does not", b[me][4] and not b[other][4] and y[me][4] == 0 and y[other][4] == 30, f"{b} {y}")
        check(f"player {me} turns: only their view darkens", most[0] == 0 and most[me] > 0.2 and most[other] == 0, most)
        time.sleep(1)  # the view is still dark from turning
        seen = (skin(other, me), skin(me, other))
        if seen != ("dark", "normal"):  # keep the pictures, the next check overwrites them
            for view, jak in ((other, me), (me, other)):
                shutil.copy(f"{RUN}/skin-{view}-{jak}.png", f"{RUN}/skin-failed-{int(time.time())}-{view}-{jak}.png")
        check(f"player {me} is dark: the partner's view draws them dark, theirs draws the partner normal",
              seen == ("dark", "normal"), seen)
        ev(f"(set-time! (-> (the-as fact-info-target (-> (coop-player-target {me - 1}) fact)) darkjak-start-time))")  # full time again
        in_front(me, 1.5)
        a = players()
        press(pad, "square")
        time.sleep(0.5)
        # a dive that hits an enemy goes into slow motion: start it at the landing, note the lowest speed of the world and of both dives
        ev("(define *dive-speed* (new 'global 'array 'float 3))")
        ev("(dotimes (i 3) (set! (-> *dive-speed* i) 1.0))")
        ev("""(process-spawn-function process (lambda :behavior process () (let ((hit #f) (start (-> *display* real-clock frame-counter)))
          (while (< (- (-> *display* real-clock frame-counter) start) (seconds 14))
            (min! (-> *dive-speed* 0) (-> *display* target-clock clock-ratio))
            (min! (-> *dive-speed* 0) (-> *display* entity-clock clock-ratio))
            (dotimes (i 2) (let ((p (coop-player-target i))) (when (and p (-> p state) (= (-> p state name) 'target-darkjak-bomb0))
              (when (and (not hit) (logtest? (-> p control status) (collide-status on-surface)))
                (set! hit #t) (set! (-> p darkjak clock-on) #t) (set! (-> p darkjak clock-vel) -8.0))
              (min! (-> *dive-speed* (+ i 1)) (-> p darkjak clock-pos)))))
            (suspend)) (none))))""")
        for _ in range(3):  # the dive needs square at the right moment of the jump
            until(lambda p: p[me][0].startswith("target-stance"))
            in_front(me, 1.5)
            pad.button("cross", True)
            time.sleep(0.25)
            pad.button("cross", False)
            time.sleep(0.15)  # as in test_rumble: earlier in the jump the game does not take it
            press(pad, "square")
            p = until(lambda p: p[me][0] == "target-darkjak-bomb0", 1.5)
            if p[me][0] == "target-darkjak-bomb0":
                break
        check(f"player {me}'s dark bomb goes off", p[me][0] == "target-darkjak-bomb0", p[me])
        b = until(lambda p: not p[me][4], 8)
        check(f"player {me}'s dark punch and bomb: the partner is not hit, the bomb ends it", a[other][3] and alone(a, b, other) and not b[me][4], b)
        until(lambda p: p[me][0].startswith("target-stance"), 5)
        speed = [float(v) for v in re.search(r"@S (\S+) (\S+) (\S+)", ev("""(format #t "@S ~f ~f ~f~%" (-> *dive-speed* 0) (-> *dive-speed* 1)
          (-> *dive-speed* 2))""")).groups()]
        check(f"player {me}'s dive goes into slow motion, the partner and the world do not", speed[me] < 0.5 and speed[0] == speed[other] == 1, speed)

    # the dark shot passes over a partner 3 m ahead and flies on, so "not hit" could not fail there. In friendly_fire's
    # line-up its blast reaches them: with friendly fire on to show that, then off
    for me in (1, 2):
        ev(f"(let ((prev (coop-switch-context {me - 1}))) (set! (-> *game-info* gun-ammo 3) 5.0) (coop-switch-context prev) 0)")
        give_gun(me, "dark")
        for on, cost in (("#t", 2), ("#f", 0)):
            friendly_fire(on)
            a = owned()[me][3]
            lost, pushed, own = attack(pads, me, 3, lambda pad: press(pad, "r1"), 2.5, 90)
            b = owned()[me][3]
            check(f"player {me}'s dark shot at the partner, friendly fire {'on: it costs them a hit' if cost else 'off: nothing'}",
                  b < a and lost == cost and own == 0 and (pushed > 1 if cost else pushed < 0.5), (a, b, lost, pushed, own))
        no_gun(me)

    ev("(begin (coop-stop) (dotimes (i 4) (set! (-> *game-info* gun-ammo i) 50.0)) 0)")  # the tests after this one need some
    go("skatea-start")
    ev("(begin (logior! (-> *game-info* features) (game-feature board)) 0)")
    until(lambda p: all(v[0].startswith("target-stance") for v in p.values()), 8)
    for me in (1, 2):
        press(pads[me - 1], "r2")
        p = until(lambda p: p[me][5] and p[me][0] == "target-board-stance")
        check(f"player {me} gets on the board", p[me][5] and p[3 - me][5] == me - 1, p)
    a = state()
    for pad in pads:
        pad.stick("l", 0.0, 1.0)
    time.sleep(1)
    for pad in pads:
        pad.neutral()
        pad.button("cross", True)
    p = until(lambda p: all(v[0] == "target-board-jump" for v in p.values()), 1)
    for pad in pads:
        pad.button("cross", False)
    b = state()
    check("both ride and jump at once", dist(a, b, 1) > 3 and dist(a, b, 2) > 3 and all(v[0] == "target-board-jump" for v in p.values()), p)
    # onto a rail, behind each other
    for me, pad in enumerate(pads, 1):
        pad.button("square", True)
        pad.stick("l", 0.0, 1.0)
    for me, z in ((1, -578), (2, -588)):
        ev(f"""(let ((c (-> (coop-player-target {me - 1}) control))) (quaternion-identity! (-> c quat-for-control)) (quaternion-identity! (-> c quat))
          (rot->dir-targ! c) (move-to-point! c (new 'static 'vector :x (meters 54.27) :y (meters -11.8) :z (meters {z}) :w 1.0))
          (set-vector! (-> c transv) 0.0 0.0 (meters 10) 1.0) 0)""")
    p = until(lambda p: all(v[6] for v in p.values()), 2)
    check("both grind the same rail at once", all(v[6] for v in p.values()), p)
    for pad in pads:
        pad.neutral()
    until(lambda p: not any(v[6] for v in p.values()), 5)
    for me in (1, 2):
        time.sleep(0.5)
        press(pads[me - 1], "r2")
        p = until(lambda p: not p[me][5], 4)
        check(f"player {me} gets off the board", not p[me][5] and p[3 - me][5] == 2 - me, p)
    ev("(begin (set! (-> *pc-settings* coop-friendly-fire?) #t) 0)")


def eye_slots():
    """[(owner, type of the process, black eyes)] of the eye control slots 0 to 3: -1 and "none" without a process"""
    text = ev("""(dotimes (i 4) (let* ((e (-> *eye-control-arrays* data 0 data i)) (p (handle->process (-> e process))))
      (format #t "@E ~D ~D ~A ~D~%" i (if p (coop-owner-player p) -1) (if p (-> p type symbol) 'none)
        (if (and (= (-> e left pupil-scale) 2.0) (= (-> e right pupil-scale) 2.0)) 1 0))))""")
    return [(int(o), t, b == "1" and t != "none") for _, o, t, b in sorted(re.findall(r"@E (\d) (-?\d+) (\S+) (\d)", text))]


def test_eyes(pads):
    """Each Jak and Daxter has an eye slot of their own, and only a dark Jak's eyes are black (read from the slots, not from pictures)."""
    def dark(me):
        return ev(f'(format #t "@K ~D~%" (if (focus-test? (coop-player-target {me - 1}) dark) 1 0))').count("@K 1") == 1

    def turn(me):
        standing(10, me)
        ev(f"(let ((prev (coop-switch-context {me - 1}))) (set! (-> *game-info* eco-pill-dark) 100.0) (coop-switch-context prev) 0)")
        for _ in range(3):
            pads[me - 1].button("l2", True)
            end = time.monotonic() + 3
            while time.monotonic() < end and not dark(me):
                time.sleep(0.2)
            pads[me - 1].button("l2", False)
            if dark(me):
                break
        standing(10, me)
        ev(f"""(let ((p (coop-player-target {me - 1}))) (when (focus-test? p dark)
          (set! (-> (the-as fact-info-target (-> p fact)) darkjak-effect-time) (seconds 900))) 0)""")
        time.sleep(0.5)

    def back(me):
        ev(f"(begin (set! (-> (the-as fact-info-target (-> (coop-player-target {me - 1}) fact)) darkjak-effect-time) 0) 0)")
        end = time.monotonic() + 15
        while time.monotonic() < end and dark(me):
            time.sleep(0.3)
        standing(10, me)
        time.sleep(1)

    def protect():
        """A dead Jak is not dark any more. The second invulnerability does not make them flicker, so their eyes keep moving."""
        ev("(begin (dotimes (i 2) (target-timed-invulnerable (seconds 600) (coop-player-target i) 2)) 0)")

    def both(name, black1, black2):
        want = [(0, "target", black1), (0, "sidekick", False), (1, "target", black2), (1, "sidekick", False)]
        got = eye_slots()
        check(f"{name}: each Jak and Daxter has their own eyes, black only for a dark Jak", got == want, got)

    go("atoll-start")
    ev("(begin (coop-stop) (logior! (-> *game-info* features) (game-feature darkjak)) (coop-start) 0)")
    standing(12, 1, 2)
    protect()
    time.sleep(1)
    both("nobody dark", False, False)
    turn(1)
    both("player 1 dark", True, False)
    back(1)
    turn(2)
    both("player 2 dark", False, True)
    turn(1)
    both("both dark", True, True)
    back(1)
    back(2)
    both("both back to normal", False, False)

    turn(2)
    ev("(begin (coop-stop) 0)")
    time.sleep(1.5)
    got = eye_slots()
    check("co-op stops while player 2 is dark: player 1 keeps their eyes, player 2's slots are empty",
          got == [(0, "target", False), (0, "sidekick", False), (-1, "none", False), (-1, "none", False)], got)
    ev("(begin (coop-start) 0)")
    standing(12, 1, 2)
    protect()
    time.sleep(1)
    both("co-op starts again", False, False)

    turn(1)
    ev("(begin (target-timed-invulnerable-off (coop-player-target 1) 0) 0)")
    kill(2, "generic")
    time.sleep(1)
    standing(12, 1, 2)
    time.sleep(1)
    both("player 2 comes back while player 1 is dark", True, False)
    back(1)
    ev("(begin (dotimes (i 2) (target-timed-invulnerable-off (coop-player-target i) 0)) 0)")


CAM_FIELDS = ("fov", "string-min-length", "string-max-length", "string-min-height", "string-max-height", "string-camera-ceiling",
              "gun-max-height", "string-spline-max-move", "string-spline-accel", "string-spline-max-move-player",
              "string-spline-accel-player", "matrix-blend-max-angle", "matrix-blend-max-partial", "target-height", "head-offset",
              "foot-offset", "extra-follow-height")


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
    """The board, giant Dark Jak, the red gun and a car change the camera settings of their own player only, and they go back."""
    import jak2_missions as missions

    def until_cams(ok, limit):
        end = time.monotonic() + limit
        while not ((c := cams()) and len(c) == 2 and ok(c)) and time.monotonic() < end:
            time.sleep(0.1)
        return c

    def goes(me, what, expected, start, stop, limit=4):
        """start() changes these settings of `me`, {setting: factor or value}; the partner's camera isn't touched, stop() ends it"""
        other, base = 3 - me, cams()
        start()
        seen, theirs, end = {}, {}, time.monotonic() + limit
        while time.monotonic() < end:  # short changes count too, such as a camera mode of 0.2 s
            c = cams()
            seen = cam_changes(base[me][0], c[me][0])
            theirs.update(cam_changes(base[other][0], c[other][0]))
            if c[other][1] != base[other][1]:
                theirs["camera"] = (base[other][1], c[other][1])
        right = all(k in seen and (v is None or abs(seen[k][1] / seen[k][0] - v) < 0.01) for k, v in expected.items())
        check(f"player {me} {what}: their camera settings change", right, seen)
        stop()
        c = until_cams(lambda c: not cam_changes(base[me][0], c[me][0]), 8)
        check(f"player {me} {what}: and go back", not cam_changes(base[me][0], c[me][0]), cam_changes(base[me][0], c[me][0]))
        theirs.update(cam_changes(base[other][0], c[other][0]))
        if c[other][1] != base[other][1]:
            theirs["camera"] = (base[other][1], c[other][1])
        check(f"player {me} {what}: player {other}'s camera stays as it was", not theirs, theirs)

    def press_until(me, button, form):
        """The game swallows a press now and then, such as the first one on the board"""
        for _ in range(6):
            press(pads[me - 1], button)
            time.sleep(0.7)
            if "@#t" in ev(f'(let ((p (coop-player-target {me - 1}))) (format #t "@~A~%" (if {form} #t #f)))'):
                return

    def giant(*players):
        for _ in range(5):  # dark, then giant; not right after the board
            for p in players:
                ev(f"(let ((prev (coop-switch-context {p - 1}))) (set! (-> *game-info* eco-pill-dark) 100.0) (coop-switch-context prev) 0)")
                pads[p - 1].button("l2", True)
            time.sleep(0.8)
            for p in players:
                pads[p - 1].button("l2", False)
            time.sleep(1)
            if all("@2.0" in ev(f'(format #t "@~f~%" (-> (coop-player-target {p - 1}) darkjak-giant-interp))') for p in players):
                return

    def small(me):
        ev(f"(begin (set! (-> (the-as fact-info-target (-> (coop-player-target {me - 1}) fact)) darkjak-effect-time) 0) 0)")

    spline = dict.fromkeys(("string-spline-max-move", "string-spline-accel", "string-spline-max-move-player", "string-spline-accel-player"))
    big = {"string-min-length": 1.8, "string-max-length": 1.5, **spline}
    on_board, off_board = "(focus-test? p board)", "(or (not (focus-test? p board)) (= (-> p next-state name) 'target-board-get-off))"
    go("atoll-start")
    ev("""(begin (coop-stop) (logior! (-> *game-info* features) (game-feature gun gun-yellow gun-red board darkjak darkjak-giant))
      (dotimes (i 4) (set! (-> *game-info* gun-ammo i) 50.0)) (coop-start) 0)""")
    standing(12, 1, 2)
    time.sleep(2)  # the views have settled
    base = cams()
    check("two players on foot have the same camera settings", len(base) == 2 and not cam_changes(base[1][0], base[2][0]), base)
    for me in (1, 2):
        missions.protect()  # a new game has an enemy here
        goes(me, "rides the board", spline, lambda: press_until(me, "r2", on_board), lambda: press_until(me, "r2", off_board), 1)  # noqa: B023
        goes(me, "is a giant", big, lambda: giant(me), lambda: small(me), 1)  # noqa: B023
        goes(me, "holds the red gun", {"gun-max-height": 0.75}, lambda: press_until(me, "up", "(= (-> p gun gun-type) 2)"),  # noqa: B023
             lambda: press_until(me, "down", "(!= (-> p gun gun-type) 2)"), 1)  # noqa: B023
    a = cams()
    missions.protect()
    giant(1, 2)
    b = cams()
    grown = [cam_changes(a[p][0], b[p][0]) for p in (1, 2)]
    check("two giants: each camera is as far away as for one", all(k in g and abs(g[k][1] / g[k][0] - v) < 0.01
          for g in grown for k, v in big.items() if v), (grown, state()))
    small(1)
    small(2)
    go("ctysluma-start")
    standing(12, 1, 2)
    time.sleep(2)
    for me in (1, 2):
        goes(me, "drives", {"string-max-height": None, "head-offset": None}, lambda: ev(f"""(begin (send-event
          (coop-player-target {me - 1}) 'change-mode 'pilot #f (vehicle-type carb)) 0)"""), lambda: press_until(me, "triangle", "(not (focus-test? p pilot))"), 3)  # noqa: B023

    missions.start("tomb-boss")
    fixed = lambda c, p: "camera-152" in c[p][1] and "cam-string cam-string" not in c[p][1]  # noqa: E731
    c = until_cams(lambda c: fixed(c, 1) and fixed(c, 2), 5)
    check("a region's fixed camera: both have it inside", fixed(c, 1) and fixed(c, 2), [c[p][1] for p in (1, 2)])
    for me in (1, 2):
        ev(f"""(let ((c (-> (coop-player-target {me - 1}) control)) (v (new 'stack 'vector))) (set! (-> v quad) (-> c trans quad))
          (+! (-> v y) (meters 100)) (move-to-point! c v) 0)""")
        c = until_cams(lambda c: not fixed(c, me), 1)
        check(f"a region's fixed camera: player {me} leaves, only theirs is normal", not fixed(c, me) and fixed(c, 3 - me), [c[p][1] for p in (1, 2)])
        until_cams(lambda c: fixed(c, 1) and fixed(c, 2), 10)


def test_lightning(pads):
    """Both players' Dark Jak lightning at once: it fires over many frames, so each needs a list of victims of its own."""
    ev("(begin (set! (-> *pc-settings* coop-friendly-fire?) #f) 0)")
    go("atoll-start")
    ev("""(begin (coop-stop) (logclear! (-> *game-info* features) (game-feature gun)) (logior! (-> *game-info* features) (game-feature darkjak darkjak-bomb1))
      (coop-start) 0)""")
    time.sleep(6)
    ev("""(dotimes (i 2) (let ((prev (coop-switch-context i))) (set! (-> *game-info* eco-pill-dark) 100.0) (coop-switch-context prev)))""")
    # every shot goes through this function: note its list, per player, and the time
    ev("(define *shot-list* (new 'global 'array 'int32 2))")
    ev("(define *shot-time* (new 'global 'array 'int64 4))")
    ev("(dotimes (i 2) (set! (-> *shot-list* i) 0) (set! (-> *shot-time* i) 0) (set! (-> *shot-time* (+ i 2)) 0))")
    ev("(define *shot-real* target-bomb1-fire-shot)")
    ev("""(set! target-bomb1-fire-shot (lambda :behavior target ((a (pointer handle)) (b int) (c int) (d int)) (let ((i (the-as int *coop-player*)))
      (set! (-> *shot-list* i) (the-as int a)) (if (zero? (-> *shot-time* i)) (set! (-> *shot-time* i) (current-time)))
      (set! (-> *shot-time* (+ i 2)) (current-time))) (*shot-real* a b c d) (none)))""")
    try:
        for pad in pads:
            pad.button("l2", True)
        time.sleep(1.2)
        for pad in pads:
            pad.button("l2", False)
        time.sleep(2)
        for pad in pads:
            pad.button("l1", True)
        time.sleep(0.4)
        for pad in pads:
            press(pad, "square")
        time.sleep(3)
    finally:
        for pad in pads:
            pad.neutral()
            pad.button("l1", False)
        ev("(set! target-bomb1-fire-shot *shot-real*)")
    out = ev("""(format #t "@L ~D ~D ~D ~D ~D ~D~%" (-> *shot-list* 0) (-> *shot-list* 1) (-> *shot-time* 0) (-> *shot-time* 1) (-> *shot-time* 2) (-> *shot-time* 3))""")
    m = re.search("@L" + r" (-?\d+)" * 6, out)
    a, b, start1, start2, end1, end2 = map(int, m.groups()) if m else (0,) * 6
    check("both players' lightning runs at the same time", a and b and start1 < end2 and start2 < end1, out)
    check("each player's lightning has its own victims", a and b and a != b, out)
    ev("(begin (logior! (-> *game-info* features) (game-feature gun)) (set! (-> *pc-settings* coop-friendly-fire?) #t) 0)")


def test_menu(pads):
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
        misc(3)
        for _ in range(times):
            tap("cross", "right", "cross")
        during = players()
        tap("start")
        time.sleep(4)
        return during

    go("atoll-start")
    ev("(begin (coop-stop) 0)")
    time.sleep(0.5)
    during = choose(1)
    check("on: nothing happens while the menu is open", during == "#f #f #t", during)
    check("on: co-op runs after the menu", players() == "#t #t #f", players())
    during = choose(2)
    check("off and on again: co-op just goes on", (during, players()) == ("#t #t #t", "#t #t #f"), f"{during} -> {players()}")
    # player 2 between player 1 and the camera: the menu is placed in front of player 1's camera all the same
    ev("""(begin (let ((pos (new 'stack 'vector)))
      (vector-average! pos (-> *target* control trans) (-> *math-camera* trans))
      (set! (-> pos y) (-> *target* control trans y))
      (move-to-point! (-> (coop-player-target 1) control) pos)) 0)""")
    time.sleep(0.5)
    ev("(begin (activate-progress *dproc* 'game-options) (set-master-mode 'progress) 0)")
    time.sleep(2)
    shot(f"{RUN}/menu-middle.png")
    side = re.search(rf"@O {F}", ev("""(when *progress-process* (let ((d (new 'stack 'vector)))
      (vector-! d (-> *progress-process* 0 root trans) (-> *math-camera* trans))
      (format #t "@O ~M~%" (vector-dot d (-> *math-camera* inv-camera-rot vector 0)))))"""))
    check("the menu is in the middle of the picture", side and abs(float(side[1])) < 0.1, side and side[1])
    tap("start")
    time.sleep(2)
    ev("(begin (set! (-> *pc-settings* coop-friendly-fire?) #t) 0)")
    misc(5)
    tap("cross", "right", "cross")
    off = "@F #f" in ev('(format #t "@F ~A~%" (-> *pc-settings* coop-friendly-fire?))')
    kept = "(coop-friendly-fire? #f)" in open(f"{RUN}/config/OpenGOAL/jak2/settings/pc-settings.gc").read()
    tap("cross", "right", "cross", "start")
    time.sleep(4)
    on = "@F #t" in ev('(format #t "@F ~A~%" (-> *pc-settings* coop-friendly-fire?))')
    check("friendly fire: switched off and on, kept in the settings file", off and kept and on, (off, kept, on))
    during = choose(1)
    check("off: co-op ends after the menu", (during, players()) == ("#t #t #t", "#f #f #f"), f"{during} -> {players()}")


def test_coop_off(pads):
    """Co-op on and off again at a mission's start: from then on the mission goes on for one player."""
    import jak2_missions as m
    left = """(format #t "@L ~A ~D ~D~%" (if (coop-player-target 1) 'p2 'none) (-> *coop* views)
      (+ (if (-> *coop-p2-target-pool* child) 1 0) (if (-> *coop-p2-camera-pool* child) 1 0)))"""
    for task in ("city-krew-delivery", "ruins-mech", "tomb-boss", "city-help-kid", "stadium-race-class2"):
        mark = m.log_sizes()
        try:
            m.PLAYERS = 2
            before = m.start(task)
            ev("(begin (coop-stop) 0)")
            m.PLAYERS = 1
            after, seen = m.watch(20, 3, pads)
            check(f"{task}: one player left", "@L none 1 0" in ev(left) and seen["settled"], m.describe(after))
            broken = m.manager_broken(before, after, task)
            check(f"{task}: its task manager runs on", not broken, broken or ", ".join(m.running(after, task)))
            m.protect()
            if task == "ruins-mech":  # the section itself
                m.move_to(1, "mech-2")
                time.sleep(1.5)
                for _ in range(3):  # a landing can swallow the button
                    press(pads[0], "triangle")
                    time.sleep(1)
                    if "mech" in state().get(1, ("",))[0]:
                        break
                time.sleep(2)
                check(f"{task}: player 1 drives the mech", state().get(1, ("",))[0] == "target-mech-stance", state().get(1))
            a = state()
            pads[0].stick("l", 0.0, 1.0)
            pads[0].button("cross", True)  # the throttle in a race
            time.sleep(0.8)  # longer runs off a ledge in the tomb
            pads[0].neutral()
            time.sleep(1)
            b = state()
            check(f"{task}: player 1 moves, the camera with them", dist(a, b, 1) > 1 and dist(a, b, 1, 3, 5) > 0.2,  # the tomb's arena camera barely circles
                  f"{dist(a, b, 1):.1f} m, camera {dist(a, b, 1, 3, 5):.1f} m, {b.get(1, ('gone',))[0]}")
            m.watch(20, 1, pads)  # landed
            check(f"{task}: one death, one restart", *m.both_die(task, pads))
            check(f"{task}: its end", *m.close(task, pads))
            flooded = m.flood(mark)
            check(f"{task}: nothing printed every frame", not flooded, flooded or "")
        except (m.CouldNotStart, m.Crashed, KeyError) as e:
            check(f"{task}: runs", False, repr(e)[-300:])
        finally:
            m.PLAYERS = 2  # for the tests after this one


def test_swap(pads):
    """Start > Game Options > Miscellaneous > Swap controllers, and the pads stay swapped through a replug."""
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
        point(4)  # Swap controllers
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

    go("atoll-start")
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


def test_friendly_fire(pads):
    """A player's attack or shot costs the other one a normal hit and pushes them away; nothing with the option off."""
    punch, spin, fire = (lambda pad, b=b: press(pad, b) for b in ("square", "circle", "r1"))
    go("atoll-start")
    mark_spot()
    ev("""(begin (logior! (-> *game-info* features) (game-feature gun gun-red gun-yellow gun-blue gun-dark))
      (dotimes (i 2) (let ((prev (coop-switch-context i))) (dotimes (j 4) (set! (-> *game-info* gun-ammo j) 50.0)) (coop-switch-context prev))) 0)""")
    kept = "#f" not in ev('(format #t "@F ~A~%" (-> *pc-settings* coop-friendly-fire?))')
    check("friendly fire: on by default", kept)
    try:
        for name, me, metres, act in (("punch", 1, 1.5, punch), ("punch", 2, 1.5, punch), ("spin", 1, 1.5, spin)):
            lost, pushed, own = attack(pads, me, metres, act)
            check(f"friendly fire: player {me}'s {name}", (lost, own) == (2, 0) and pushed > 1, (lost, pushed, own))
        for ammo, (colour, metres) in enumerate((("yellow", 6), ("red", 4), ("blue", 6), ("dark", 3))):
            give_gun(1, colour)
            a = owned()[1]
            # the dark shot leaves 2 m above the feet and climbs, and blasts only where it hits something: to the left of
            # the spot that is 6 m away, with the partner in the blast's reach
            lost, pushed, own = attack(pads, 1, metres, fire, 2.5, 90) if colour == "dark" else attack(pads, 1, metres, fire)
            fired = [i for i in range(4) if owned()[1][i] < a[i]]
            check(f"friendly fire: the {colour} gun", fired == [ammo] and (lost, own) == (2, 0) and pushed > 1, (fired, lost, pushed, own))
        friendly_fire("#f")
        time.sleep(0.2)
        give_gun(1, "yellow")
        lost, pushed, own = attack(pads, 1, 6, fire)
        check("friendly fire off: a shot does nothing", lost == 0 and own == 0 and pushed < 0.5, (lost, pushed, own))
        no_gun(1)
        lost, pushed, own = attack(pads, 1, 1.5, punch)
        check("friendly fire off: a punch does nothing", lost == 0 and own == 0 and pushed < 0.5, (lost, pushed, own))
    finally:
        friendly_fire("#t")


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
        ev("""(begin (start 'play (get-continue-by-name *game-info* "title-start")) 0)""")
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
        return re.search(r"@K (\d+)", ev('(format #t "@K ~D~%" (-> *progress-save-info* file 0 coop))'))[1]

    both, alone = ("target-stance", "target-stance"), ("target-stance", "#f")
    ev("(begin (set! *cheat-mode* #f) 0)")  # a debug game shows the secrets, a new player's menu has no such line
    title()
    line(0)
    seen = []
    for b in ["down"] * 5 + ["up"] * 5:
        press(pads[0], b)
        time.sleep(0.4)
        seen.append(now()[1])
    check("title: the menu skips the hidden secrets", seen == list("1235053210"), seen)
    shot(f"{RUN}/title-menu.png")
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
    m = play(60, *both)
    check("title: a new game together, both stand after the scenes", m[2:] == ("#t",) + both, m)
    time.sleep(4)  # the auto-save's message may come late
    play(10, *both)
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
    shot(f"{RUN}/title-mark.png")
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
    m = play(40, *both)
    check("title: loaded together", m[2:] == ("#t",) + both, m)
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


def test_saves(pads):
    """Alone and together use the same slots, and auto-save goes on when co-op is switched."""
    root = f"{RUN}/config/OpenGOAL/jak2/saves"

    def banks():
        return {os.path.relpath(p, root): (os.stat(p).st_mtime_ns, open(p, "rb").read())
                for p in glob.glob(f"{root}/**/bank*.bin", recursive=True)}

    def save(mode):
        """the save files this changed"""
        before = banks()
        ev(f"(begin (auto-save-command '{mode} 0 0 *default-pool* #f) 0)")
        time.sleep(4)
        return sorted(k for k, v in banks().items() if before.get(k) != v)

    def auto():
        return re.search(r"@S (\S+ \S+)", ev("""(format #t "@S ~D ~A~%" (-> *game-info* auto-save-which)
          (-> *setting-control* user-current auto-save))"""))[1]

    def slot(files):
        return bool(files) and not any(k.startswith("coop/") for k in files) and auto() == "0 #t"

    def gems(v=""):
        return ev(f'(begin {v} (format #t "@K ~f~%" (-> *game-info* gem)))')

    go("atoll-start")
    # the first auto-save of a game asks "Continue" and waits
    ev("(begin (coop-stop) (set! (-> *game-info* auto-save-count) 1) 0)")
    time.sleep(1)
    files = save("save")
    check("saves: alone, a slot is picked", slot(files), (files, auto()))
    ev("(begin (coop-start) 0)")
    time.sleep(2)
    gems("(set! (-> *game-info* gem) 77.0)")
    files = save("auto-save")
    check("saves: co-op starts, auto-save goes on in that slot", slot(files), (files, auto()))
    gems("(set! (-> *game-info* gem) 5.0)")
    ev("(begin (auto-save-command 'restore 0 0 *default-pool* #f) 0)")
    time.sleep(6)
    back = [standing(20, 1, 2).get(p, ("",))[0] for p in (1, 2)] == ["target-stance"] * 2
    k = gems()
    check("saves: it loads with both players", back and "@K 77" in k and "@A #t" in ev('(format #t "@A ~A~%" (coop-active?))'), (k[:12], state()))
    ev("(begin (coop-stop) 0)")
    time.sleep(1)
    files = save("auto-save")
    check("saves: co-op stops, auto-save goes on in that slot", slot(files), (files, auto()))
    ev("(begin (coop-start) 0)")
    time.sleep(2)
    ev("""(begin (start 'play (get-continue-by-name *game-info* "title-start")) 0)""")  # keep it the last step
    time.sleep(8)
    off = ev('(format #t "@A ~A~%" (coop-active?))')
    check("saves: co-op ends at the title", "@A #f" in off, off)


def test_first_missions(pads):
    """The story's first missions with two players: what broke when they were played from their start to their end."""
    import jak2_missions as m

    def state(name):
        """The state of the actor with this name, "#f" without one"""
        return re.search(r"@(\S+)", ev(f'(let ((p (process-by-ename "{name}"))) (format #t "@~A~%" (if (and p (-> p next-state)) (-> p next-state name) #f)))'))[1]

    def until(what, limit):
        end = time.monotonic() + limit
        while not (got := what()) and time.monotonic() < end:
            time.sleep(0.2)
        return got

    def put(player, x, y, z):
        ev(f"""(begin (move-to-point! (-> (coop-player-target {player - 1}) control)
          (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0)) 0)""")

    def begin(task, point):
        m.start(task)
        ev(f"""(begin (start 'play (get-continue-by-name *game-info* "{point}")) 0)""")
        time.sleep(3)
        standing(30, 1, 2)
        m.protect()

    begin("ruins-tower", "ruins-tower")
    # onto the bridge and onto the first platform behind it: both fall below the player on them
    for name, *spot in (("ruins-bridge-1", 1028.5, 25, -254.6), ("ruins-drop-plat-17", 1066.5, 37.2, -223.6)):
        put(1, *spot)
        fell = until(lambda: state(name) == "fall", 5)
        back = until(lambda: state(name) == "idle", 14)
        check(f"ruins-tower: {name} falls and comes back for the partner", fell and back, (fell, back))

    begin("fortress-dump", "fordumpa-start")
    put(1, 731, 9, 240)
    time.sleep(0.3)
    put(2, 730, 9, 242)
    time.sleep(0.3)
    put(2, 730, 9, 251)  # over the line that starts the tank
    moving = until(lambda: state("fort-robotank-2") == "moving", 5)
    time.sleep(3)  # its first camera
    put(2, 730, 9, 268)
    ev("""(let ((k (process-by-ename "fort-robotank-2")) (v (new 'stack-no-clear 'vector))) (vector-copy! v (-> (the-as process-drawable k) root trans))
      (set! (-> v y) (- (-> v y) (meters 7))) (set! (-> v w) 1.0) (move-to-point! (-> (coop-player-target 0) control) v) 0)""")
    time.sleep(0.5)
    check("fortress-dump: a player falls from the tank's way, the tank goes on for the other", moving and state("fort-robotank-2") == "moving",
          (moving, state("fort-robotank-2")))

    begin("fortress-dump", "fordumpc-movie-end")
    before = m.status()["deaths"]
    ev("(begin (send-event (process-by-ename \"fort-missile-2\") 'die) 0)")  # as when the ten seconds are over
    until(lambda: m.status()["deaths"] > before, 15)
    now, _ = m.watch(15, pads=pads)
    check("fortress-dump: the missile explodes, one restart for both", m.ready(now) and now["deaths"] == before + 1,
          (now["deaths"] - before, m.describe(now)))

    begin("atoll-battle", "atoll-battle")
    put(2, 551, 54, -1115)  # the nearest to Ashelin: the scene is this player's
    put(1, 556, 55, -1124)
    time.sleep(1)
    for kind in ("juicer", "spyder"):  # battle-39, the one before the scene
        m.kill_enemies(kind, 80)
    seen, end = False, time.monotonic() + 40
    while time.monotonic() < end:
        now = m.status()
        if seen and not now["movie"]:
            break
        if now["movie"]:
            seen = True
            press(pads[1], "triangle")
        put(2, 551, 50, -1112)  # below the edge all the time: the scene begins and ends in a fall
    time.sleep(1.5)
    now = m.status()
    check("atoll-battle: a player falls through the scene, the battle goes on for the other", seen and not now["fail"], (seen, m.describe(now)))


def test_second_missions(pads):
    """The story's second group of missions with two players: what broke when they were played from their start to their end."""
    import jak2_missions as m
    from PIL import Image

    def until(what, limit):
        end = time.monotonic() + limit
        while not (got := what()) and time.monotonic() < end:
            time.sleep(0.2)
        return got

    def put(*places):
        """(player, x, y, z), ...: in the same frame"""
        ev("(begin " + "".join(f"""(move-to-point! (-> (coop-player-target {n - 1}) control)
          (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0))""" for n, x, y, z in places) + " 0)")

    def begin(task, point):
        m.start(task)
        ev(f"""(begin (start 'play (get-continue-by-name *game-info* "{point}")) 0)""")
        time.sleep(3)
        standing(30, 1, 2)
        m.protect()

    def text():
        """Pixels in the colour of a message's text, in the lower part of each view"""
        im = Image.open(shot(f"{RUN}/message.png")).convert("RGB").resize((1920, 1080))
        return [sum(n for n, c in im.crop((x + 60, 820, x + 900, 990)).getcolors(1 << 18) if c == (224, 240, 224)) for x in (0, 960)]

    # a message about something both get, "Yellow Security Pass Acquired"
    begin("mountain-gear", "mountain-kiosk")
    ev("(begin (talker-spawn-func (-> *talker-speech* 132) *entity-pool* (target-pos 0) (the-as region #f)) 0)")
    time.sleep(4.5)
    pixels = text()
    check("a new pass is announced in both views", min(pixels) > 5000, pixels)

    def trick(player, name, points):
        ev(f"""(let ((prev (coop-switch-context {player - 1}))) (add-to-trick-list (-> *target* board) (board-tricks {name}) {points})
          (coop-switch-context prev) 0)""")

    def training():
        """The training's state and the last trick it was told of, the judge's process during a run, player 2's process"""
        out = ev("""(let ((p (the-as hoverboard-training-manager (process-by-ename "hoverboard-training-manager-1"))) (p2 (coop-player-target 1)))
          (define *test-judge* 0)
          (iterate-process-tree *active-pool* (lambda ((o process)) (if (and (type? o judge) (-> o next-state) (!= (-> o next-state name) 'wait)) (set! *test-judge* (-> o pid))) #t) *null-kernel-context*)
          (when p (format #t "@T ~A ~D ~D ~D~%" (if (-> p next-state) (-> p next-state name) #f) (-> p trick-type) *test-judge* (if p2 (-> p2 pid) 0))))""")
        got = re.search(r"@T (\S+) (\d+) (\d+) (\d+)", out)
        return (got[1], *map(int, got.groups()[1:])) if got else ("gone", 0, 0, 0)

    def anew(point):
        """The training starts from this point: both die, so its manager is made anew"""
        ev(f"""(begin (start 'play (get-continue-by-name *game-info* "{point}")) 0)""")
        time.sleep(3)
        standing(30, 1, 2)
        for i in (1, 2):
            kill(i, "endlessfall")
        time.sleep(3)
        m.watch(20, pads=pads)

    m.start("stadium-board1")
    anew("skatea-training")
    until(lambda: training()[0] == "wait-for-pickup", 10)
    put((1, 121.4, -9.2, -631.8), (2, 123.4, -9.2, -618.6))  # the board lies here
    until(lambda: training()[0] == "jump", 5)
    time.sleep(1)
    press(pads[1], "r2")
    # the lesson begins when one is on the board; it listens to both as soon as its speech is over
    until(lambda: "@#t" in ev("""(let ((p (coop-player-target 1))) (format #t "@~A~%" (if (and p (handle->process (-> p notify))) #t #f)))"""), 30)
    kill(2, "endlessfall")
    time.sleep(1)
    standing(12, 1, 2)
    lesson = training()[0]
    trick(2, "board-jump", 100.0)
    check("stadium-board1: the training counts the jump of a player who died", lesson == "jump" and until(lambda: training()[0] != "jump", 4),
          (lesson, training()))

    ev("(begin (task-node-close! (game-task-node stadium-board1-training)) 0)")
    anew("skatea-training-judge")
    until(lambda: training()[0] == "idle", 25)

    def judged():
        """Player 2 starts the judged run, over its line"""
        m.protect()
        put((1, 70, -12, -530), (2, 60, -12, -530))
        time.sleep(0.7)
        put((2, 46.5, -12, -524.5))
        return until(lambda: training()[2], 5)

    judge, runner = judged(), training()[3]
    put((1, 121, -9, -632), (2, -60, -8, -500))
    trick(2, "board-spin", 100.0)
    time.sleep(3.5)
    now = training()
    check("stadium-board1: player 2's judged run goes on far away from player 1", judge and now[2] == judge and now[3] == runner, (judge, runner, now))
    kill(2, "endlessfall")
    time.sleep(1)
    standing(12, 1, 2)
    ended = until(lambda: training()[2] == 0, 5)
    judge = until(judged, 25)
    check("stadium-board1: a death ends the judged run, the next one can begin", ended and judge, (ended, judge, training()))

    m.start("city-power")
    turret = lambda: re.search(r"@(\S+)", ev("""(let ((p (process-by-ename "cty-guard-turret-3"))) (format #t "@~A~%" (if (and p (-> p next-state)) (-> p next-state name) #f)))"""))[1]  # noqa: E731
    put((1, 966.5, 27.5, 908.6), (2, 963.2, 27.5, 908.6))  # out of its range: it sleeps, with an eye on the nearer one
    asleep = until(lambda: turret() == "idle", 12)
    time.sleep(1)
    for i in (1, 2):
        kill(i, "endlessfall")  # the other one lives on
        time.sleep(1)
        standing(12, 1, 2)
    m.protect()
    put((1, 1059.5, 8.5, 1015.4), (2, 1043.3, 10.3, 1027.5))
    awake = until(lambda: turret() == "hostile", 6)
    check("city-power: a sleeping turret comes out for players who died before, only then it can be destroyed", asleep and awake, (asleep, turret()))

    begin("forest-scouts", "mountain-kiosk")
    lift = """(the-as mtn-plat-return (process-by-ename "trans-plat-1"))"""
    for i in (1, 2):  # the platform is made anew, at the end where they are
        kill(i, "endlessfall")
    time.sleep(3)
    m.watch(20, pads=pads)
    until(lambda: "@0.0" in ev(f"""(let ((p {lift})) (if p (format #t "@~f~%" (-> p path-pos))))"""), 10)
    m.protect()
    pids = {i: p["pid"] for i, p in m.status()["players"].items()}
    put((1, -618, 121.2, 252), (2, -624.5, 121.4, 254.8))  # player 1 stays on the shore
    held = until(lambda: all(p["state"] == "target-grab" for p in m.status()["players"].values()), 5)
    until(lambda: all(p["state"] == "target-stance" for p in m.status()["players"].values()), 30)
    now = m.status()["players"]
    there = [i for i, p in now.items() if p["pid"] == pids[i] and p["state"] == "target-stance" and abs(p["pos"][2] - 548) < 8 and p["pos"][1] > 30]
    check("forest-scouts: one steps on the platform, both reach the forest", held and len(there) == 2, (held, m.describe(m.status()), [p["pos"] for p in now.values()]))


def test_third_missions(pads):
    """The story's third group of missions with two players: what broke when they were played from their start to their end."""
    import jak2_missions as m
    from PIL import Image

    def until(what, limit):
        end = time.monotonic() + limit
        while not (got := what()) and time.monotonic() < end:
            time.sleep(0.2)
        return got

    def put(*places):
        """(player, x, y, z), ...: in the same frame"""
        ev("(begin " + "".join(f"""(move-to-point! (-> (coop-player-target {n - 1}) control)
          (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0))""" for n, x, y, z in places) + " 0)")

    def go_to(point):
        ev(f"""(begin (start 'play (get-continue-by-name *game-info* "{point}")) 0)""")
        time.sleep(3)
        standing(30, 1, 2)
        m.protect()

    def in_views(name, colour, *box):
        """Pixels of a colour in this box of each view"""
        im = Image.open(shot(f"{RUN}/{name}.png")).convert("RGB").resize((1920, 1080))
        x0, y0, x1, y1 = box
        return [sum(n for n, c in im.crop((x + x0, y0, x + x1, y1)).getcolors(1 << 18) if colour(*c)) for x in (0, 960)]

    def cams():
        return re.findall(r"@(cam-\S+)", ev("""(dotimes (i 2) (let ((c (coop-player-camera i))) (if (and c (-> c slave)) (format #t "@~A " (-> c slave 0 next-state name)))))"""))

    m.start("strip-grenade")
    time.sleep(3)
    green = in_views("timer", lambda r, g, b: g > 230 and r < 110 and b < 110, 320, 50, 650, 145)
    check("strip-grenade: the time left is in both views", min(green) > 1500, green)
    # a jump off a ramp at the third egg: it moves the camera of the one who jumps, who throws a grenade at it
    put((1, 2590, 87, 83.6), (2, 2563, 88, 83.6))
    press(pads[1], "r2")
    until(lambda: m.status()["players"][2]["state"] == "target-board-stance", 4)
    ev("""(let ((p (coop-player-target 1)) (prev (coop-switch-context 1)))
      (when (focus-test? p board)
        (move-to-point! (-> p control) (new 'static 'vector :x (meters 2563.0) :y (meters 87.0) :z (meters 83.6) :w 1.0))
        (logclear! (-> p control status) (collide-status on-surface on-ground touch-surface))
        (set-time! (-> p board halfpipe-gspot-time)) (set-time! (-> p board halfpipe-lip-time))
        (set-vector! (-> p control quat-for-control) -0.7071 0.0 0.0 0.7071) (set-vector! (-> p control quat) -0.7071 0.0 0.0 0.7071)
        (go-process p target-board-halfpipe) (set-vector! (-> p control transv) 0.0 (meters 38.0) 0.0 1.0))
      (coop-switch-context prev) 0)""")
    seen = cams()
    check("strip-grenade: a jump at an egg moves the camera of its player only", seen == ["cam-string", "cam-circular"], seen)
    m.start("strip-grenade")
    manager = lambda: re.search(r"@(\S+)", ev(f"""(format #t "@~A~%" (if (nonzero? (-> *task-manager-engine* length)) (-> {MANAGER} next-state name) #f))"""))[1]  # noqa: E731
    x, y, z = m.status()["players"][2]["pos"]
    put((2, x, y + 45, z))
    ev(f"(begin (set! (-> {MANAGER} start-time) (- (-> {MANAGER} clock frame-counter) (seconds 119.8))) 0)")  # its own clock, not the REPL's
    time.sleep(1)
    waits = manager()
    ends = until(lambda: manager() != "active", 12)
    check("strip-grenade: the time waits for a last jump of player 2", waits == "active" and ends, (waits, ends))
    m.watch(20, pads=pads)

    m.start("sewer-board")
    water = lambda: float(re.search(r"@(\S+)", ev('(format #t "@~M~%" (get-base-height *ocean-map-sewer*))'))[1])  # noqa: E731
    for k in range(4):
        put((1, 1350.1, -50.4, 597), (2, 1350.9, -50.4, 598.5))
        time.sleep(0.5)
        press(pads[0], "circle")
        time.sleep(1)
        if water() < -53:
            break
    until(lambda: water() < -64.8, 12)
    levels = [water()]
    for i in (2, 1):
        kill(i, "endlessfall")
        time.sleep(1)
        standing(12, 1, 2)
        time.sleep(0.5)
        levels.append(water())
    check("sewer-board: the water stays low when one player dies", max(levels) < -64, levels)

    m.start("city-escort-kid")
    time.sleep(1)
    ev(f"(begin (send-event {MANAGER} 'fail) 0)")
    pid, scene = m.status()["players"][1]["pid"], False
    end = time.monotonic() + 20
    while time.monotonic() < end:
        s = m.status()
        scene = scene or s["movie"]
        if s["message"] == 1:
            press(pads[0], "cross")
        if s["players"].get(1, {}).get("pid", pid) != pid and m.ready(s):
            break
        time.sleep(0.2)
    time.sleep(2)
    s = m.status()
    check("city-escort-kid: no scene starts while the mission starts again, both stand", not scene and not s["movie"] and m.ready(s), (scene, m.describe(s)))

    m.start("drill-eggs")
    go_to("drill1-warp")
    lift = lambda: [float(v) for v in re.search(r"@(\S+) (\S+)", ev("""(let ((p (the-as elevator (process-by-ename "drill-elevator-25"))))  (format #t "@~f ~M~%" (if p (-> p move-pos 1) 9.0) (if p (-> p basetrans y) 0.0)))""")).groups()]  # noqa: E731
    for low, high in ((1, 2), (2, 1)):
        m.protect()
        put((1, -24, 32.5, 83.5), (2, -24, 32.5, 83.5))
        time.sleep(1)
        put((1, -12, 33, 83), (2, -12, 33, 83))
        up = until(lambda: lift()[1] > 30, 14)
        put((low, -12, 9, 83))
        came = until(lambda: lift()[1] < 9, 14)
        check(f"drill: player {low}, below, calls the lift that waits above with player {high}", up and came, (up, came, lift()))

    m.start("stadium-board1")
    ev("(begin (task-node-close! (game-task-node stadium-board1-training)) 0)")
    go_to("skatea-training-judge")
    for i in (1, 2):  # its manager is made anew
        kill(i, "endlessfall")
    time.sleep(3)
    m.watch(20, pads=pads)
    judge = lambda: "@#t" in ev("""(begin (define *test-judged* #f) (iterate-process-tree *active-pool* (lambda ((o process)) (if (and (type? o judge) (-> o next-state) (!= (-> o next-state name) 'wait)) (set! *test-judged* #t)) #t) *null-kernel-context*) (format #t "@~A~%" *test-judged*))""")  # noqa: E731
    time.sleep(6)
    m.protect()
    put((1, 70, -12, -530), (2, 60, -12, -530))
    time.sleep(0.7)
    put((2, 46.5, -12, -524.5))
    runs = until(judge, 6)
    time.sleep(3)
    goal = in_views("judged", lambda r, g, b: r > 230 and g < 110 and b < 60, 85, 70, 290, 205)
    check("stadium-board1: the score of player 2's judged run is in player 2's view only", runs and goal[0] < 100 and goal[1] > 1500, goal)


def test_fourth_missions(pads):
    """The story's fourth group of missions with two players: what broke when they were played from their start to their end."""
    import jak2_missions as m

    def until(what, limit):
        end = time.monotonic() + limit
        while not (got := what()) and time.monotonic() < end:
            time.sleep(0.2)
        return got

    def put(*places):
        """(player, x, y, z), ...: in the same frame"""
        ev("(begin " + "".join(f"""(let ((p (coop-player-target {n - 1}))) (if p (move-to-point! (-> p control)
          (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0))))""" for n, x, y, z in places) + " 0)")

    def way(player, *points):
        """A few metres at a time: a door sees who goes through it"""
        for a, b in zip(points, points[1:]):
            for k in range(1, 5):
                put((player, *(u + (v - u) * k / 4 for u, v in zip(a, b))))
                time.sleep(0.05)

    def go_to(point):
        ev(f"""(begin (start 'play (get-continue-by-name *game-info* "{point}")) 0)""")
        time.sleep(3)
        standing(30, 1, 2)
        m.protect()

    def cams():
        return re.findall(r"@(cam-\S+)", ev("""(dotimes (i 2) (let ((c (coop-player-camera i))) (if (and c (-> c slave)) (format #t "@~A " (-> c slave 0 next-state name)))))"""))

    def state_of(name):
        return re.search(r"@(\S+)", ev(f"""(let ((p (process-by-ename "{name}"))) (format #t "@~A~%" (if (and p (-> p next-state)) (-> p next-state name) #f)))"""))[1]

    def load(*names):
        """These levels, as a region's want-load and want-display do it. True once all are there"""
        ev(f"""(begin (want-levels *load-state* (-> (new 'static 'boxed-array :type symbol {" ".join(f"'{n}" for n in names)} {"#f " * (6 - len(names))}) data))
          {"".join(f"(want-display-level *load-state* '{n} 'display) " for n in names)} 0)""")
        active = "(format #t \"@~A~%\" (and " + " ".join(f"(let ((l (level-get *level* '{n}))) (and l (= (-> l status) 'active)))" for n in names) + "))"
        return until(lambda: "@#t" in ev(active), 12)

    def places():
        """{player: (state, x, y, z)}"""
        return {n: (p["state"], *p["pos"]) for n, p in m.status()["players"].items()}

    m.start("city-escort-kid")
    ev("(define *fm-kid-car* (the-as vehicle #f))")
    # found and used in the same frame
    seat = """(begin (set! *fm-kid-car* (the-as vehicle #f))
      (iterate-process-tree *active-pool* (lambda ((o process)) (if (and (type? o vehicle) (= (-> o pid) *coop-full-car*)) (set! *fm-kid-car* (the-as vehicle o))) #t) *null-kernel-context*)
      (let ((c *fm-kid-car*) (p (coop-player-target 1)) (v (new 'stack-no-clear 'vector)) (was *coop-full-car*))
        (when (and c p) (compute-seat-position c v 1) (move-to-point! (-> p control) v)
          (let ((now (coop-free-seat? p c))) (set! *coop-full-car* 0) (format #t "@~A ~A~%" now (coop-free-seat? p c)) (set! *coop-full-car* was)))) 0)"""
    offered = until(lambda: re.findall(r"@(#\S) (#\S)", ev(seat)), 15)
    check("city-escort-kid: player 2 is offered no seat in the car the kid and the crocadog need", offered == [("#f", "#t")], offered)

    m.start("tomb-poles")
    go_to("tomb-poles-start")
    put((1, 297, -79, 1278), (2, 350.9, -59.8, 1251.9))
    time.sleep(0.4)
    put((1, 297, -79, 1278))
    sinks = until(lambda: state_of("tomb-stair-block-3") == "moving", 6)
    time.sleep(5)
    for _ in range(4):  # the one below is the nearer one: they fall past the block
        put((1, 340, -80, 1228))
        time.sleep(0.1)
    stays = state_of("tomb-stair-block-3")
    put((1, 297, -79, 1278))
    time.sleep(1.5)
    now = places()
    check("tomb-poles: the stair block goes on for the player up there while the other falls", sinks and stays == "moving" and now[1][0] != "target-grab",
          (sinks, stays, now))

    ev("(begin " + "".join(f"(task-node-close! (game-task-node tomb-poles-{n}))" for n in ("block", "poles", "boulder")) + " 0)")
    go_to("tomb-boulder-end")
    put((1, 290, -53, 1086.5), (2, 278, -53, 1085.2))
    time.sleep(1.5)
    way(2, (278, -54.7, 1085.2), (270, -54.7, 1085.2), (262, -53.7, 1085.2), (254, -53.7, 1085.2), (251.5, -53.7, 1085.2))
    time.sleep(1)
    m.watch(20, pads=pads)
    time.sleep(2)
    eye = float(re.search(r"@(\S+)", ev("""(let ((prev (coop-switch-context 1))) (format #t "@~M~%" (-> (camera-pos) x)) (coop-switch-context prev) 0)"""))[1])
    check("tomb-poles: after the scene player 2's camera is on their side of the door", eye < 262 and places()[2][1] < 262, (eye, places()))

    m.start("tomb-water")
    go_to("tomb-water-start")
    guns = lambda: re.findall(r"@(\S+)", ev("""(dotimes (i 2) (let ((p (coop-player-target i))) (if p (format #t "@~A " (logtest? (state-flags prevent-gun) (-> p state-flags))))))"""))  # noqa: E731
    seen = []
    for one, two in (((-4, -54.8, 1273.4), (36, -54, 1275)), ((36, -54, 1275), (-4, -54.8, 1273.4))):
        put((1, *one), (2, *two))
        time.sleep(1.8)
        seen.append((cams(), guns()))
    check("tomb-water: only who is at the beetle room's button gets its camera",
          [c for c, _ in seen] == [["cam-fixed", "cam-string"], ["cam-string", "cam-fixed"]], seen)
    put((1, 36, -54, 1275), (2, 38, -54.8, 1273.4))
    time.sleep(1.8)
    seen.append((cams(), guns()))
    check("tomb-water: no weapons for both there, and for both again outside", [g for _, g in seen] == [["#t", "#t"], ["#t", "#t"], ["#f", "#f"]], seen)

    m.start("fortress-save-friends")
    go_to("forrescb-mid")
    loaded = load("forresca", "forrescb")
    time.sleep(3)
    m.protect()
    put((2, 403, 18, 88), (1, 405, 18, 95))
    until(lambda: state_of("fort-entry-gate-9") == "open", 6)
    way(2, (403, 17.3, 88), (403, 17.3, 80), (403, 17.3, 73.4), (403, 17.3, 68), (403, 16, 60), (403, 14.5, 52), (403, 13.5, 44))
    shut = until(lambda: state_of("fort-entry-gate-9") == "close", 6)
    time.sleep(1)
    now = places()
    check("fortress-save-friends: the gate that unloads the level brings the other player through", loaded and shut and now[1][3] < 72 and now[2][3] < 72, (loaded, shut, now))

    # the two doors between the fuel dump and the slums have the same data. The scene at the foot of the slums' one counts
    # as seen, or it starts in the passage and removes the doors
    m.start("fortress-dump")
    ev("(begin " + "".join(f"(task-node-close! (game-task-node fortress-dump-{n}))" for n in ("deal", "missile", "resolution")) + " 0)")
    hidden = """(let ((l (level-get *level* 'ctysluma))) (format #t "@~A~%" (and l (-> l display?))))"""
    gone = """(format #t "@~A~%" (level-get *level* 'fordumpc))"""

    def both(y, ok):
        now = places()
        return len(now) == 2 and all(abs(p[2] - y) < 2 and ok(p[1]) and "death" not in p[0] for p in now.values())

    go_to("fordumpc-movie-end")
    put((1, 731, 36.3, 348), (2, 731, 36.3, 350))
    time.sleep(2)
    way(2, (731, 36.3, 349), (741, 36.3, 349), (748, 36.3, 349), (753, 36.3, 349), (758, 36.3, 349))
    time.sleep(3)
    way(2, (759, 8.5, 349), (766, 8.5, 349), (772, 8.5, 349))
    shut = until(lambda: state_of("fort-entry-gate-18") == "close" and "@#f" in ev(gone), 8)
    time.sleep(1.5)
    check("fortress-dump: the slums' gate brings the player up there down before it unloads the dump",
          shut and both(8, lambda x: x > 755), (shut, places()))

    go_to("fordumpc-movie-end")
    put((1, 731, 36.3, 348), (2, 731, 36.3, 350))
    time.sleep(2)
    put((2, 750, 36.3, 349))
    time.sleep(1)
    way(1, (731, 36.3, 348), (741, 36.3, 348), (748, 36.3, 348))
    time.sleep(0.5)
    way(1, (748, 36.3, 348), (741, 36.3, 348), (731, 36.3, 348), (718, 36.3, 348), (704, 36.3, 348))
    shut = until(lambda: state_of("fort-entry-gate-14") == "close" and "@#f" in ev(hidden), 8)
    time.sleep(1.5)
    check("fortress-dump: the dump's gate brings the player outside it in before it hides the city",
          shut and both(36, lambda x: x < 741), (shut, places()))

    m.start("drill-mech")
    m.protect()
    # the regions at the start and on the jump down load the upper level again
    ev("(begin (set! *execute-regions* #f) 0)")
    below = load("drillmid", "drillb", "drillmtn")
    time.sleep(1)
    put((1, 16, -38.9, 212), (2, -10, -38.9, 214))
    time.sleep(0.5)
    ev("(begin (set! *execute-regions* #t) 0)")
    opened = until(lambda: state_of("drill-elevator-doors-3") == "open", 6)
    shaft = lambda: float(re.search(r"@(\S+)", ev("""(let ((p (the-as elevator (process-by-ename "drill-lift-1")))) (format #t "@~M~%" (if p (-> p root trans y) 0.0)))"""))[1])  # noqa: E731
    way(2, (-10, -39.7, 214), (-21, -39.7, 216))
    until(lambda: shaft() < -39, 20)
    time.sleep(1)
    way(2, (-21, -39.7, 216), (-30, -39.5, 212))
    ride = []

    def above():
        ride.append(places())
        return ride[-1].get(2, (0, 0, -99, 0))[2] > 7

    up = until(above, 16)
    now, lost = places(), [r[1] for r in ride if 1 in r and (r[1][2] < -45 or r[1][0] in ("target-death", "target-coop-spawn"))][:1]
    check("drill-mech: the lift takes the other player along, whose level goes away", below and opened and up and now[1][2] > 7 and not lost, (below, opened, up, now, lost))


def test_fifth_missions(pads):
    """The story's fifth and last group of missions with two players: what broke when they were played from their start to their end."""
    import jak2_missions as m

    def until(what, limit):
        end = time.monotonic() + limit
        while not (got := what()) and time.monotonic() < end:
            time.sleep(0.2)
        return got

    def put(*places):
        """(player, x, y, z), ...: in the same frame"""
        ev("(begin " + "".join(f"""(let ((p (coop-player-target {n - 1}))) (if p (move-to-point! (-> p control)
          (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0))))""" for n, x, y, z in places) + " 0)")

    def way(player, *points):
        """At a runner's pace: the camera follows, a region sees who goes through it"""
        for a, b in zip(points, points[1:]):
            steps = max(1, int(sum((u - v) ** 2 for u, v in zip(a, b)) ** 0.5))
            for k in range(1, steps + 1):
                put((player, *(u + (v - u) * k / steps for u, v in zip(a, b))))
                time.sleep(0.07)

    def state_of(name):
        return re.search(r"@(\S+)", ev(f"""(let ((p (process-by-ename "{name}"))) (format #t "@~A~%" (if (and p (-> p next-state)) (-> p next-state name) #f)))"""))[1]

    def closed(node):
        return "@#t" in ev(f"""(format #t "@~A~%" (task-node-closed? (game-task-node {node})))""")

    def script(form):
        ev(f"(begin (script-eval '{form}) 0)")

    def there(name, status="active"):
        return f"@{status}" in ev(f"""(format #t "@~A~%" (level-status *level* '{name}))""")

    # the escape: the lower level is not there and player 1 comes back below the lift, past the region that loads it
    m.start("drill-mech")
    ev("""(begin (task-node-close! (game-task-node drill-mech-started-smashing)) (task-node-close! (game-task-node drill-mech-smash-consoles))
      (set-continue! *game-info* "drill-escape" #f) (initialize! *game-info* 'die (the-as game-save #f) (the-as string #f)) 0)""")
    time.sleep(5)
    standing(20, 1, 2)
    m.protect()
    ev("(begin (set! *execute-regions* #f) 0)")
    script("(want-load 'drillmid 'drillmtn #f)")
    gone = until(lambda: there("drillb", "inactive") or "@#f" in ev("""(format #t "@~A~%" (level-get *level* 'drillb))"""), 10)
    put((2, 131.5, -27.5, -101), (1, 130, -27.5, -102))
    time.sleep(0.5)
    ev("(begin (set! *execute-regions* #t) 0)")
    door = until(lambda: state_of("drill-elevator-doors-1") == "open", 12)
    check("drill-mech: the door below the lift opens for player 1 who came back there", gone and door, (gone, door, m.status()["players"]))

    m.start("city-save-lurkers")
    m.protect()
    ev("""(begin (define *fi-car* (new 'global 'array 'handle 1)) (set! (-> *fi-car* 0) (the-as handle #f)) 0)""")
    manager = "(the-as task-manager (-> (the-as connection (-> *task-manager-engine* alive-list next0)) param1))"
    car = "(the-as vehicle (handle->process (-> *fi-car* 0)))"

    def lurker():
        return (re.findall(r"@(\S+) (\S+) (\S+) (\S+) (\S+)", ev(f"""(let ((lk (the-as city-lurker (handle->process (-> {manager} slave 0)))))
          (when lk (format #t "@~A ~A ~M " (if (-> lk next-state) (-> lk next-state name) #f) (-> lk task-done?) (-> lk root trans x)) (format #t "~M ~M~%" (-> lk root trans y) (-> lk root trans z))) 0)""")) or [None])[0]

    def car_to(x, y, z):
        ev(f"""(let ((fc {car})) (when fc (set! (-> fc damage-factor) 0.0) (set-vector! (-> fc rbody state position) (meters {x}) (meters {y}) (meters {z}) 1.0)
          (vector-reset! (-> fc rbody state lin-momentum)) (vector-reset! (-> fc rbody state ang-momentum))) 0)""")

    script("(want-load 'ctyfarma 'ctywide 'lmeetbrt 'ctymarka)")
    until(lambda: there("ctyfarma", "loaded") or there("ctyfarma"), 15)
    script("(want-display 'ctyfarma 'display)")
    until(lambda: there("ctyfarma"), 10)
    put((1, -43, 8.5, 99), (2, -41, 8.5, 99))
    time.sleep(1)
    for _ in range(10):  # the traffic has to make room
        if "@#t" in ev(f"""(let ((fp (new 'static 'traffic-object-spawn-params)) (fr (-> (coop-player-target 0) control))) (set! (-> fp position quad) (-> fr trans quad)) (+! (-> fp position x) (meters 4)) (+! (-> fp position y) (meters 1))
          (quaternion-copy! (-> fp rotation) (-> fr quat)) (set! (-> fp behavior) (the-as uint 0)) (set! (-> fp id) (the-as uint 0)) (set! (-> *fi-car* 0) (process->handle (vehicle-spawn *traffic-manager* carb fp)))
          (format #t "@~A~%" (if {car} #t #f)))"""):
            break
        time.sleep(1)
    time.sleep(0.8)
    ev(f"(begin (send-event (coop-player-target 0) 'change-mode 'pilot {car} 0 #f) 0)")
    time.sleep(1)
    wagon = re.search(r"@(\S+) (\S+) (\S+)", ev(f"""(let ((fw (the-as process-drawable (handle->process (-> {manager} slave 6))))) (if fw (format #t "@~M ~M ~M~%" (-> fw root trans x) (-> fw root trans y) (-> fw root trans z))))"""))
    x, y, z = (float(v) for v in wagon.groups())
    car_to(x + 14, y - 3, z)
    time.sleep(1.5)
    ev(f"""(begin (let ((fw (handle->process (-> {manager} slave 6)))) (dotimes (fk 6) (if fw (send-event fw 'attack #f (static-attack-info ((id (new-attack-id)) (mode 'explode) (damage 20.0)
      (penetrate-using (penetrate vehicle generic-attack explode)))))))) 0)""")
    time.sleep(2)
    for _ in range(3):
        m.protect()
        if not (at := lurker()) or at[0] == "ride":
            break
        car_to(float(at[2]) + 4, float(at[3]) + 2, float(at[4]) + 2)
        until(lambda: (lurker() or [""])[0] == "ride", 9)
    aboard = lurker()
    time.sleep(1.2)
    # delivered, and the way out was blocked: still in the seat. Asked once more, out where there is room
    ev(f"(let ((lk (the-as city-lurker (handle->process (-> {manager} slave 0))))) (if lk (set! (-> lk task-done?) #t)) 0)")
    out = until(lambda: (lurker() or [""])[0] != "ride", 5)
    check("city-save-lurkers: a delivered lurker who is still in the car is asked to get out again", aboard and aboard[0] == "ride" and out, (aboard, out, lurker()))

    m.start("castle-break-in")
    ev("""(begin (start 'play (get-continue-by-name *game-info* "castle-midpoint")) 0)""")
    time.sleep(3)
    standing(20, 1, 2)
    m.protect()
    belt = lambda: tuple(re.findall(r"@(\S+) (\S+)", ev("""(let ((fb (the-as cas-conveyor (process-by-ename "cas-conveyor-13")))) (if fb (format #t "@~f ~D~%" (-> fb speed) (/ (the-as int *cas-conveyor-room-id*) 8))))""")))  # noqa: E731
    put((1, -255, 55.5, -1741), (2, -277, 69, -1700))
    time.sleep(1.5)
    way(2, (-277, 70, -1702), (-280, 82, -1740), (-286, 81, -1758), (-286, 80.3, -1778))
    other_room = until(lambda: belt() and belt()[0][1] == "2", 5)
    before = belt()
    ev("""(let ((fs (process-by-ename "cas-conveyor-switch-1"))) (if fs (send-event fs 'attack #f (static-attack-info ((id (new-attack-id)) (mode 'eco-yellow))))) 0)""")
    turned = until(lambda: belt() and float(belt()[0][0]) < -30000, 5)
    check("castle-break-in: player 1's belt obeys its switch while player 2 is a room further", other_room and turned, (before, belt()))

    m.start("under-mech")
    m.protect()
    put((1, -8.4, -64.6, 1928), (2, -8.4, -64.6, 1930))
    time.sleep(1.5)
    start = closed("under-mech-resolution")
    put((2, -27, -64.6, 1947))
    done = until(lambda: closed("under-mech-resolution"), 4)
    one = m.status()["players"][1]["pos"]
    check("under-mech: it ends when player 2 is out first", not start and done and one[2] < 1934, (start, done, one))

    m.start("under-sig")
    ev("(begin " + "".join(f"(task-node-close! (game-task-node under-sig-{n}))" for n in ("introduction", "centipede1-start", "centipede1-end", "centipede2-start", "resolution"))
       + """ (let ((sg (process-by-ename "sig-under-1"))) (if sg (deactivate sg))) 0)""")
    put((1, -231, -98.5, 1899), (2, -233, -98.5, 1899))
    lift = until(lambda: state_of("under-lift-4") == "waiting", 6)
    check("under-sig: the lift out of the underport is there for players at its bottom", lift, (lift, m.status()["players"]))


def test_ways_one(pads):
    """The ways and fights of the first two groups of missions that their scripts had skipped: what broke there with two players."""
    import jak2_missions as m

    def until(what, limit):
        end = time.monotonic() + limit
        while not (got := what()) and time.monotonic() < end:
            time.sleep(0.2)
        return got

    def put(*places):
        """(player, x, y, z), ...: in the same frame"""
        ev("(begin " + "".join(f"""(move-to-point! (-> (coop-player-target {n - 1}) control)
          (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0))""" for n, x, y, z in places) + " 0)")

    def begin(task, point):
        m.start(task)
        ev(f"""(begin (start 'play (get-continue-by-name *game-info* "{point}")) 0)""")
        time.sleep(3)
        standing(30, 1, 2)
        m.protect()

    begin("atoll-water", "atoll-start")
    # player 1 is 110 m ahead on the upper way and falls into the sea; player 2 is nearer to the gun buoy's place,
    # and the one it noticed last
    put((1, 590, 37, -1200), (2, 592, 37, -1138))
    time.sleep(0.5)
    put((1, 546, 32, -1221))
    time.sleep(0.5)
    m.kill_enemies(radius=40)
    m.kill_enemies(radius=40, player=2)
    time.sleep(0.5)
    ev("(begin (dotimes (i 2) (target-timed-invulnerable-off (coop-player-target i) 1)) 0)")  # its shots count
    before = {i: p["pid"] for i, p in m.status()["players"].items()}
    ev('''(let ((b (the-as gun-buoy (process-by-ename "gun-buoy-1")))) (if b (set! (-> b focus handle) (process->handle (coop-player-target 1)))) 0)''')
    put((1, 530, 16, -1235))
    shot_down = lambda: [i for i, p in m.status()["players"].items() if "death" in p["state"] or p["pid"] != before[i]]  # noqa: E731
    died = until(shot_down, 12)
    check("atoll: the gun buoy shoots the player who fell into the sea, not the one on the way", died == [1], (died, m.describe(m.status())))

    begin("fortress-dump", "fordumpa-midpoint")
    loaded = lambda: "@#t" in ev("(format #t \"@~A~%\" (if (level-get *level* 'fordumpc) #t #f))")  # noqa: E731
    put((1, 450, 24, 358), (2, 478.9, 25, 374.8))
    time.sleep(0.5)
    put((2, 484, 12, 374.8))  # below the trap door, past the line that loads the next level: that is player 1's to do
    time.sleep(1)
    early = loaded()
    kill(1, "generic")
    time.sleep(1)
    standing(12, 1, 2)
    now = m.status()["players"]
    check("fortress-dump: player 1 dies above the trap door and comes back below, the next level loads", not early and now[1]["pos"][1] < 15
          and until(loaded, 8), (early, [p["pos"] for p in now.values()]))

    begin("atoll-battle", "atoll-battle")
    # player 1 is the nearer one while the monsters of Ashelin's arena appear, and then stays 110 m away
    put((2, 436, 43, -1194), (1, 449, 43, -1186))
    time.sleep(0.5)
    def juicer():
        """Its state and the player it looks at, 0 for nobody"""
        got = re.search(r"@(\S+) (\d)", ev('''(let ((e (the-as enemy (process-by-ename "juicer-2")))) (if (and e (-> e next-state))
          (let ((h (handle->process (-> e focus handle)))) (format #t "@~A ~D~%" (-> e next-state name) (cond ((not h) 0) ((= h (coop-player-target 0)) 1) (else 2))))))'''))
        return (got[1], int(got[2])) if got else ("gone", 0)
    until(lambda: juicer()[1] == 1, 5)
    before = juicer()
    put((2, 550, 55.5, -1122))
    check("atoll-battle: player 2 goes into the arena alone, the monsters notice them", before[1] == 1 and until(lambda: juicer()[1] == 2 and juicer()[0] != "idle", 6),
          (before, juicer()))

    begin("drill-eggs", "drill1-warp")
    def lift():
        """The height of the lift to the second turret in metres, 100 without one"""
        got = re.search(r"@(\S+)", ev('''(let ((p (the-as process-drawable (process-by-ename "drill-elevator-25"))))
          (if p (format #t "@~M~%" (-> p root trans y)) (format #t "@100.0~%")))'''))
        return float(got[1])
    put((1, -22, 33.5, 76), (2, -22, 33.5, 79))  # it comes up for them
    up = until(lambda: lift() > 31.5, 16)
    time.sleep(1)
    put((1, -12, 32.3, 76))  # and takes player 1 down, where it stays as long as they stand on it
    time.sleep(0.3)
    put((2, -22, 8.5, 80))
    down = up and until(lambda: lift() < 8.1, 10)
    put((2, -12, 8.1, 77.5))  # they die on it too
    time.sleep(0.6)
    deaths = m.status()["deaths"]
    kill(2, "generic")
    time.sleep(3)
    standing(6, 1, 2)
    time.sleep(1)
    now = m.status()
    # the waiting blades and wasps have no pose yet: one who came back on the lift touched their broken spheres and lost their own place
    check("drill-eggs: player 2 dies and comes back beside player 1 on the lift, both stand on it", down and m.ready(now) and now["deaths"] == deaths
          and all(abs(p["pos"][0] + 12) < 4 and abs(p["pos"][2] - 76) < 4 for p in now["players"].values()),
          (down, now["deaths"] - deaths, m.describe(now), [p["pos"] for p in now["players"].values()]))


def test_ways_two(pads):
    """The ways and fights of the third and fourth group of missions that their scripts had skipped: what broke there with two players."""
    import jak2_missions as m

    def until(what, limit):
        end = time.monotonic() + limit
        while not (got := what()) and time.monotonic() < end:
            time.sleep(0.2)
        return got

    def put(*places):
        """(player, x, y, z), ...: in the same frame"""
        ev("(begin " + "".join(f"""(move-to-point! (-> (coop-player-target {n - 1}) control)
          (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0))""" for n, x, y, z in places) + " 0)")

    def way(player, *points):
        """At a runner's pace: the camera follows, a region sees who goes through it"""
        for a, b in zip(points, points[1:]):
            steps = max(1, int(sum((u - v) ** 2 for u, v in zip(a, b)) ** 0.5 / 2))
            for k in range(1, steps + 1):
                put((player, *(u + (v - u) * k / steps for u, v in zip(a, b))))

    def place_with_camera(player, x, y, z):
        put((player, x, y, z))
        ev(f"""(let ((prev (coop-switch-context {player - 1}))) (set! (-> *target* control camera-pos quad) (-> *target* control trans quad))
          (send-event *camera* 'teleport) (coop-switch-context prev) 0)""")
        time.sleep(0.5)

    def shown(name):
        return re.search(r"@(\S+)", ev(f"""(format #t "@~A~%" (let ((l (level-get *level* '{name}))) (if l (-> l display?) 'gone)))"""))[1]

    m.start("fortress-save-friends")
    m.protect()
    put((1, 581.9, 12.5, 228), (2, 576, 12.5, 230))
    time.sleep(0.5)
    before = shown("forrescb")
    way(2, (576, 12.5, 230), (570, 12.3, 232), (560, 12.3, 233), (548, 12.3, 235))
    time.sleep(1.5)
    now = m.status()["players"]
    check("fortress-save-friends: player 2 ahead sees the next level and stands in it", before == "#f" and shown("forrescb") == "display"
          and "death" not in now[2]["state"] and abs(now[2]["pos"][1] - 12) < 2, (before, shown("forrescb"), now[2]))

    # the turret hall's line hides the first level, whose button hall the other one is still in
    ev("""(let ((p (process-by-ename "elec-lock-gate-1"))) (if p (deactivate p)) 0)""")
    line = ((530, 12.5, 263.5), (518, 12.5, 263.5), (510, 12.5, 256), (510, 12.5, 240), (510, 12.5, 205), (492, 12.5, 205))
    seen = []
    for first in (1, 2):
        m.protect()
        place_with_camera(3 - first, 600, 12.5, 217)
        place_with_camera(first, *line[0])
        way(first, *line)
        time.sleep(0.7)
        seen.append(shown("forresca"))
        place_with_camera(3 - first, *line[0])
        way(3 - first, *line)
        until(lambda: shown("forresca") == "special", 2)
        seen.append(shown("forresca"))
        way(1, *line[::-1])  # back, and it shows again
        way(2, *line[::-1])
        until(lambda: shown("forresca") == "display", 3)
    check("fortress-save-friends: a level is hidden behind the second player, not behind the first", seen == ["display", "special"] * 2, seen)

    m.start("atoll-sig")
    m.protect()
    sig = lambda: float(re.search(r"@(\S+)", ev("""(let ((b (the-as process-drawable (process-by-ename "sig-atoll-1")))) (format #t "@~M~%" (if b (-> b root trans y) (meters -9999))))"""))[1])  # noqa: E731
    ev("""(let ((b (process-by-ename "sig-atoll-1"))) (if b (send-event b 'skip)) 0)""")  # to the gangway
    time.sleep(1.5)
    start = sig()
    # he is on his way to his spot, 30 m from it
    ev("""(let ((b (the-as process-drawable (process-by-ename "sig-atoll-1")))) (when b (set! (-> b root trans y) (meters -60)) (+! (-> b root trans x) (meters -30))) 0)""")
    fell = until(lambda: sig() < -65, 5)
    back = until(lambda: sig() > start - 3, 5)
    check("atoll-sig: Sig comes back after a fall under the floor", fell and back, (start, fell, sig()))


def test_ways_three(pads):
    """The ways and fights of the fifth group of missions that their scripts had skipped: what broke there with two players."""
    import jak2_missions as m

    def until(what, limit, every=0.1):
        end = time.monotonic() + limit
        while not (got := what()) and time.monotonic() < end:
            time.sleep(every)
        return got

    def put(*places):
        """(player, x, y, z), ...: in the same frame"""
        ev("(begin " + "".join(f"""(let ((p (coop-player-target {n - 1}))) (if p (move-to-point! (-> p control)
          (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0))))""" for n, x, y, z in places) + " 0)")

    # player 1 takes the lift out of the underport alone; the level under player 2 goes, they die while it is still on its way up
    m.start("under-sig")
    ev("(begin " + "".join(f"(task-node-close! (game-task-node under-sig-{n}))" for n in ("introduction", "centipede1-start", "centipede1-end", "centipede2-start", "resolution"))
       + """ (let ((sg (process-by-ename "sig-under-1"))) (if sg (deactivate sg))) 0)""")
    m.protect()
    put((1, -231, -98.5, 1899), (2, -245, -98.5, 1899))

    def lift():
        """Its state and its height in metres"""
        got = re.search(r"@(\S+) (\S+)", ev("""(let ((p (the-as process-drawable (process-by-ename "under-lift-4")))) (if (and p (-> p next-state)) (format #t "@~A ~M~%" (-> p next-state name) (-> p root trans y)) (format #t "@gone 0.0~%")))"""))
        return got[1], float(got[2])

    until(lambda: lift()[0] == "waiting", 8)
    put((1, -215.3, -98.5, 1899.3))
    rides = until(lambda: lift()[1] > -98.6 and lift()[0] == "running", 5, 0.02)
    first = m.status()["players"][2]["pid"]
    kill(2, "generic")
    pids, end = [], time.monotonic() + 10
    while time.monotonic() < end:
        p = m.status()["players"].get(2)
        if p and p["pid"] not in (first, *pids):
            pids.append(p["pid"])
        time.sleep(0.1)
    now = m.status()
    check("under-sig: player 2 dies while player 1 rides the lift and comes back on it, not below it", rides and len(pids) == 1 and m.ready(now)
          and all(p["pos"][1] > 3 for p in now["players"].values()), (rides, len(pids), lift(), [p["pos"] for p in now["players"].values()]))


def test_ways_four(pads):
    """The last skipped ways and fights: what broke there with two players."""
    import jak2_missions as m

    def put(*places):
        """(player, x, y, z), ...: in the same frame"""
        ev("(begin " + "".join(f"""(let ((p (coop-player-target {n - 1}))) (if p (move-to-point! (-> p control)
          (new 'static 'vector :x (meters {x}) :y (meters {y}) :z (meters {z}) :w 1.0))))""" for n, x, y, z in places) + " 0)")

    # Vin has something to say, the warp gate 20 m from him is open; player 2 talks and player 1 warps in the same moment
    m.start("drill-eggs")
    ev("""(begin (start 'play (get-continue-by-name *game-info* "vinroom-start")) 0)""")
    time.sleep(3)
    standing(30, 1, 2)
    m.protect()
    put((2, 1113.7, 25.7, 1130.1), (1, 1118.4, 25.7, 1149.4))
    time.sleep(1.5)
    for down in (True, False):
        for p in pads:
            p.button("triangle", down)
        time.sleep(0.08)
    time.sleep(0.5)
    began = m.describe(m.status())
    now, _ = m.watch(14)  # a scene is skipped
    check("vinroom: one player talks and the other one warps in the same moment, both are free again", "stance, P2 target-stance" not in began and m.ready(now),
          (began, m.describe(now)))

    # the kid's car has no seat for the partner. Player 2 drives it more than 150 m away from player 1
    ev("(begin (send-event *traffic-manager* 'set-alert-level 0) 0)")
    m.start("city-escort-kid")
    m.protect()
    hal = '(the-as hal-escort (process-by-ename "hal-escort-1"))'
    car = f"(the-as vehicle (let ((h {hal})) (if h (handle->process (-> h vehicle-handle)) #f)))"
    put((1, 1133, 8.4, 179), (2, 1131, 8.4, 179))
    ev('(let ((h (process-by-ename "hal-escort-1"))) (if h (send-event h (quote skip))) 0)')  # the kid and the dog come to the car
    end = time.monotonic() + 30
    while (aboard := "@ride-vehicle" in ev("""(let ((k (the-as bot (process-by-ename "kid-escort-1")))) (format #t "@~A~%" (if (and k (-> k next-state)) (-> k next-state name) 'gone)))""")) is False \
            and time.monotonic() < end:
        m.kill_enemies("crimson-guard", 60)  # nobody fights for them here; the kid is an enemy by type
        ev("(begin (send-event *traffic-manager* 'set-alert-level 0) 0)")
        time.sleep(0.5)
    ev(f"(begin (let ((c {car})) (when c (set! (-> c damage-factor) 0.0) (send-event (coop-player-target 1) 'change-mode 'pilot c 0 #f))) 0)")
    time.sleep(2)
    m.protect()
    put((1, 1147, 8.4, 50))
    before = m.status()["players"]
    ev(f"""(begin (let ((c {car})) (when c (set-vector! (-> c rbody state position) (meters 1142) (meters 17.5) (meters 250) 1.0)
      (vector-reset! (-> c rbody state lin-momentum)))) 0)""")
    end = time.monotonic() + 12
    while (now := m.status())["players"].get(1, {"pid": before[1]["pid"]})["pid"] == before[1]["pid"] and time.monotonic() < end:
        time.sleep(0.3)
    time.sleep(2.5)
    now = m.status()
    p = now["players"]
    gap = ((p[1]["pos"][0] - p[2]["pos"][0]) ** 2 + (p[1]["pos"][2] - p[2]["pos"][2]) ** 2) ** 0.5 if len(p) == 2 else -1
    check("city-escort-kid: player 2 drives the kid far away and keeps the wheel, player 1 is brought along", aboard and "pilot" in before[2]["state"]
          and "pilot" in p[2]["state"] and p[2]["pid"] == before[2]["pid"] and 0 <= gap < 40 and not now["fail"],
          (aboard, before[2]["state"], m.describe(now), f"{gap:.0f} m apart", now["fail"]))

    # the port run: two drivers share the harbour, more than 150 m apart
    m.start("city-port-run")
    m.protect()

    def bike(player, x, y, z):
        """Their bike to this place"""
        ev(f"""(let* ((p (coop-player-target {player - 1})) (v (the-as vehicle (if (and p (nonzero? (-> p pilot))) (handle->process (-> p pilot vehicle)) #f))))
          (when v (set-vector! (-> v rbody state position) (meters {x}) (meters {y}) (meters {z}) 1.0) (vector-reset! (-> v rbody state lin-momentum))) 0)""")

    def apart(players):
        return round(sum((players[1]["pos"][i] - players[2]["pos"][i]) ** 2 for i in (0, 2)) ** 0.5) if len(players) == 2 else -1

    for n in (1, 2):
        put((n, -64.3 + 4 * (n - 1), 8, 1337.6))
        time.sleep(0.4)
        ev(f"(begin (send-event (coop-player-target {n - 1}) 'change-mode 'pilot #f (vehicle-type bikea)) 0)")
        time.sleep(1.6)
    before = m.status()["players"]
    bike(2, 445, 2.5, 1540)  # player 1 stays over the quay: there is a place beside them
    time.sleep(3)
    p = m.status()["players"]
    check("city-port-run: both drive 500 m apart and stay there", all("pilot" in before[n]["state"] and "pilot" in p[n]["state"]
          and p[n]["pid"] == before[n]["pid"] for n in (1, 2)) and apart(p) > 400, (apart(p), [q["state"] for q in p.values()]))
    bike(1, 5, 2.5, 1440)  # over open water
    time.sleep(1)
    ev("(begin (dotimes (i 2) (target-timed-invulnerable-off (coop-player-target i) 1)) 0)")
    kill(2, "generic")
    time.sleep(6)
    now = m.status()
    p = now["players"]
    check("city-port-run: player 2 dies while player 1 drives over open water and comes back beside them, swimming", p[1]["pid"] == before[1]["pid"]
          and p[2]["pid"] != before[2]["pid"] and "swim" in p[2]["state"] and 0 <= apart(p) < 40 and not now["fail"], (apart(p), m.describe(now)))

    # player 2 hangs on a swing pole when a line of player 1's drops the pole's level: the game crashed
    m.start("tomb-poles")
    ev("""(begin (start 'play (get-continue-by-name *game-info* "tomb-poles-start")) 0)""")
    time.sleep(3)
    standing(30, 1, 2)
    m.protect()
    on_pole = lambda: "pole-cycle" in m.status()["players"][2]["state"]  # noqa: E731
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):  # beside swingpole-85, as at the top of a jump
        put((2, 380.6 - dx * 1.6, -41.2, 1231.0 - dz * 1.6))
        ev(f"""(let ((c (-> (coop-player-target 1) control))) (set-vector! (-> c transv) (meters {dx * 4}) 0.0 (meters {dz * 4}) 1.0) 0)""")
        if hangs := any(on_pole() or time.sleep(0.1) for _ in range(8)):
            break
    first = m.status()["players"][2]["pid"]
    ev("(begin (script-eval '(want-load 'tomba)) 0)")
    time.sleep(2)
    alive = lambda: "@UP" in ev('(format #t "@UP~%")', 5)  # noqa: E731
    now = m.status() if alive() else None
    if now:
        standing(10, 1, 2)
        now = m.status()
    if not now:
        check("tomb-poles: player 2 hangs on a pole whose level goes", False, "the game is gone")
        sys.exit(1)  # no other test can run
    check("tomb-poles: player 2 hangs on a pole whose level goes, they fall and come back beside player 1", hangs and m.ready(now)
          and now["players"][2]["pid"] != first, (hangs, m.describe(now)))


def test_story(_pads):
    """The story's scenes played to their end, mission after mission: what broke there with two players."""
    import jak2_missions as m

    # the walkway at Vin's warp gate is too narrow for a place to the side
    m.start("drill-eggs")
    ev("""(begin (start 'play (get-continue-by-name *game-info* "vinroom-face-warp")) 0)""")
    time.sleep(3)
    a = standing(30, 1, 2)
    gap = ((a[1][1][0] - a[2][1][0]) ** 2 + (a[1][1][2] - a[2][1][2]) ** 2) ** 0.5 if len(a) == 2 else -1
    check("vinroom: player 2 comes beside player 1 on the narrow walkway, not into them", 1 < gap < 3, f"{gap:.1f} m apart")

    # rocks fall in the mountain: a scene that shows the players where they stand
    m.start("mountain-gear")
    ev("""(begin (start 'play (get-continue-by-name *game-info* "mountain-start")) 0)""")
    time.sleep(3)
    standing(30, 1, 2)
    ev("""(begin (dotimes (i 2) (target-timed-invulnerable-off (coop-player-target i) 1)) (iterate-process-tree *active-pool* (lambda ((o object))
      (if (= (-> (the-as process o) type symbol) 'mtn-plat-buried-rocks) (send-event (the-as process o) 'trigger)) #t) *null-kernel-context*) 0)""")
    seen, end = {1: 0, 2: 0}, time.monotonic() + 12
    while time.monotonic() < end:
        text = ev("""(begin (format #t "@S ~A" (if *scene-player* (-> *scene-player* 0 state name) #f)) (dotimes (i 2) (let ((p (coop-player-target i)))
          (format #t " ~D" (if (and p (not (logtest? (-> p draw status) (draw-control-status no-draw)))) 1 0)))) (format #t "~%"))""")
        now = re.search(r"@S (\S+) (\d) (\d)", text)
        if now[1] == "play-anim":
            seen = {n: seen[n] + int(now[n + 1]) for n in (1, 2)}
        elif seen[1]:
            break
        time.sleep(0.1)
    free = standing(10, 1, 2)
    check("mountain: a scene with the players in the picture shows both, then both are free", seen[1] > 5 and seen[2] > 5
          and [p[0] for p in free.values()] == ["target-stance"] * 2, (seen, [p[0] for p in free.values()]))

    # the avalanche plays as long as player 1 is on its slope, and a scene waits for its end: it never began, and both were held for good
    m.start("mountain-gear")
    ev("""(begin (task-node-close! (game-task-node mountain-gear-find)) (start 'play (get-continue-by-name *game-info* "mountain-aval")) 0)""")
    time.sleep(3)
    standing(30, 1, 2)
    m.protect()
    place(1, -908, 48.5, 168)
    place(2, -862, 134.8, 272)
    time.sleep(1.5)
    place(2, -850, 137.3, 258)  # the place of the gear
    began = False
    end = time.monotonic() + 8
    while not began and time.monotonic() < end:
        began = "@play-anim" in ev('(format #t "@~A~%" (if *scene-player* (-> *scene-player* 0 state name) #f))')
        time.sleep(0.2)
    now, _ = m.watch(12)
    check("mountain: player 2 starts the scene at the gear while player 1 is in the avalanche", began and m.ready(now), (began, m.describe(now)))

    # both come to the hideout and Torn begins to talk. Afterwards player 2's camera, moved to player 1's when they appeared, flew through the walls
    m.start("ruins-enemy")
    ev("""(begin (task-node-open! (game-task-node ruins-enemy-introduction)) (start 'play (get-continue-by-name *game-info* "hideout-start")) 0)""")
    began, far, end = False, 0.0, time.monotonic() + 25
    while time.monotonic() < end:
        scene = re.search(r"@(\S+)", ev('(format #t "@~A~%" (if *scene-player* (-> *scene-player* 0 state name) #f))'))[1]
        if scene == "play-anim" and not began:
            began = True
            time.sleep(1)
            m.skip_scene()
            end = time.monotonic() + 4
        p = state() if began and scene == "#f" else {}
        if 2 in p:
            _, (x, _, z, cx, cz) = p[2]
            far = max(far, ((x - cx) ** 2 + (z - cz) ** 2) ** 0.5)
    check("hideout: player 2's camera stays near them after the scene", began and 0 < far < 15, (began, f"{far:.0f} m"))


TESTS = {k[5:]: v for k, v in list(globals().items()) if k.startswith("test_")}


def open_pads():
    """[player 1's pad, player 2's pad]"""
    pads = []
    for p in (1, 2):  # the pad connected first has port 0, and starting co-op leaves that one with player 1
        pads.append(Pad(p))
        time.sleep(1.5)
    # an earlier run's swap is remembered for its pads, which are gone: new ones would drive nobody until a button press
    ev("(define-extern pc-coop-auto-assign! (function none))")
    ev("(begin (pc-coop-auto-assign!) 0)")
    return pads


def run_tests(names):
    if unknown := set(names) - set(TESTS):
        sys.exit(f"unknown: {', '.join(unknown)}; there are: {', '.join(TESTS)}")
    pads = open_pads()
    try:
        for n in names or TESTS:
            print(f"== {n}", flush=True)
            TESTS[n](pads)
    finally:
        ev("(begin (coop-stop) 0)")
        for p in filter(None, pads):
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
