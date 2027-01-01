#!/usr/bin/env python3
"""Play Jak 3's story missions to their end with two players, in the game of jak3_test.py (AI-assisted).

  JAK3_TEST_INSTANCE=<8-11> jak3_test.py serve & , then jak3_test.py boot, then with the same instance:
  jak3_play.py list            the missions it can play
  jak3_play.py play <task>     start the mission, meet its goals, check its end; exit code 1 on a failure
  --solo                       the same with one player, in a freshly booted game

The goals are met the way a player meets them: somebody stands at the place, hits the enemy with their own pad, picks the thing up.
Players are put to a goal instead of walking there, and do not die meanwhile. No task node is closed and no manager told to complete.
A process in the game (`WATCH`) writes down every node that opens or closes, every scene with its number of views, and every reward.
"""
import math, os, re, sys, time

import jak3_missions as M  # first: it points the tools of jak2_test.py at Jak 3
import jak2_missions as m
import jak2_test as t
import jak3_test as j

ev, press = t.ev, t.press

# no comments inside: the form is sent as one line
WATCH = """(begin
  (let ((old (process-by-name "play-watch" *display-pool*))) (if old (deactivate old)))
  (process-spawn-function process (lambda :behavior process ()
    (let* ((infos (-> *game-info* sub-task-list)) (n (-> infos length)) (was (new 'debug 'boxed-array symbol n)) (film #f) (most 0) (len 0)
           (skill (-> *game-info* skill)) (gem (-> *game-info* gem)) (feat (-> *game-info* features)) (cars (-> *game-info* vehicles)))
      (dotimes (i n) (set! (-> was i) (if (and (-> infos i) (logtest? (-> infos i flags) (game-task-node-flag closed))) #t #f)))
      (loop
        (dotimes (i n)
          (when (-> infos i)
            (let ((now (if (logtest? (-> infos i flags) (game-task-node-flag closed)) #t #f)))
              (when (!= now (-> was i))
                (set! (-> was i) now)
                (format #t "@W node ~S ~A~%" (-> infos i name) (if now 'closed 'opened))))))
        (let ((now (movie?)))
          (when (and now (not film))
            (format #t "@W scene ~S~%" (if *scene-player* (-> *scene-player* 0 name) "-")) (set! most 0) (set! len 0))
          (when now (+! len 1) (if (> len 5) (set! most (max most (-> *coop* views)))))
          (when (and film (not now)) (format #t "@W scene-end ~D views ~D frames~%" most len))
          (set! film now))
        (when (!= skill (-> *game-info* skill)) (format #t "@W orbs ~f~%" (- (-> *game-info* skill) skill)) (set! skill (-> *game-info* skill)))
        (when (!= gem (-> *game-info* gem)) (format #t "@W gems ~f~%" (- (-> *game-info* gem) gem)) (set! gem (-> *game-info* gem)))
        (when (!= feat (-> *game-info* features)) (format #t "@W features #x~X~%" (logxor feat (-> *game-info* features))) (set! feat (-> *game-info* features)))
        (when (!= cars (-> *game-info* vehicles)) (format #t "@W vehicles #x~X~%" (logxor cars (-> *game-info* vehicles))) (set! cars (-> *game-info* vehicles)))
        (suspend)))
    (none)) :name "play-watch" :to *display-pool*) 0)"""


debug = os.environ.get("PLAY_DEBUG")


class Failed(Exception):
    pass


class Game:
    """One mission being played"""

    def __init__(self, task, pads):
        self.task, self.pads, self.events, self.notes, self.seen = task, pads, [], [], 0
        self.ok = True
        self.met = {}  # {kind of goal: [how often player 1 met it, player 2]}

    def check(self, what, ok, detail=""):
        self.ok &= bool(ok)
        print(f"{'PASS' if ok else 'FAIL'} {self.task}: {what} {detail}", flush=True)
        return ok

    def note(self, text):
        print(f"     {self.task}: {text}", flush=True)

    def goal(self, kind, n):
        self.met.setdefault(kind, [0, 0])[n - 1] += 1

    def log(self):
        """The new lines of the watcher"""
        ev("0")
        text = t.log("goalc")
        new = [line for line in re.findall(r"@W ([^\n]*)\n", text[self.seen:])]
        self.seen = len(text)
        for line in new:
            self.note(f"[{time.monotonic() - self.t0:5.1f}] {line}")
        self.events += new
        return new

    def start(self):
        s = M.start(self.task)
        ev("""(begin (dotimes (i 2) (if (or (zero? i) (coop-active?)) (let ((p (coop-player-target i))) (if p (set! (-> p fact health) (-> p fact health-max)))))) 0)""")
        self.flood, self.seen, self.t0 = m.log_sizes(), len(t.log("goalc")), time.monotonic()
        open(f"{t.RUN}/{self.task}.trace", "w").close()
        self.procs = processes()
        out = ev(WATCH)
        if "Error" in out or "error" in out:
            raise Failed(out[-600:])
        self.note(f"started: {m.describe(s)}; {', '.join(m.running(s, self.task))}")
        return s

    def until(self, what, ok, limit, step=None):
        """ok(status) within the limit; step(status) between the looks. A failed mission ends it"""
        end = time.monotonic() + limit
        while True:
            s = m.status()
            self.log()
            self.trace(s)
            if ok(s):
                return s
            if s["fail"]:
                raise Failed(f"{what}: the mission failed ({m.describe(s)})")
            if time.monotonic() > end:
                raise Failed(f"{what}: not within {limit} s ({m.describe(s)}, {m.running(s, self.task)})")
            if step:
                step(s)
            time.sleep(0.05)

    def trace(self, s):
        """Every look at the game goes into <task>.trace beside the game's log"""
        line = " | ".join([f"{k} {v[0]}" for k, v in m.running(s, self.task).items()] +
                          [f"P{n} {p['state']} {p['health']:.0f} " + " ".join(f"{v:.1f}" for v in p["pos"]) for n, p in s["players"].items()])
        with open(f"{t.RUN}/{self.task}.trace", "a") as f:
            f.write(f"{time.monotonic() - self.t0:6.1f} {line}{' | movie' if s['movie'] else ''}{' | fail' if s['fail'] else ''}\n")

    def closed(self, node):
        return f"node {node} closed" in self.events

    def end(self, rewards=(), limit=60):
        """The last node closes, the scene runs on the full picture and is skipped with a pad, and both play on"""
        last = m.TASKS[self.task]["nodes"][-1][0]
        skip = {"next": 0.0, "pad": 1}

        def scene(s):
            if s["movie"]:
                if not skip["next"]:
                    skip["next"] = time.monotonic() + 3
                elif time.monotonic() > skip["next"]:
                    press(self.pads[skip["pad"]], "triangle")
                    skip["next"], skip["pad"] = time.monotonic() + 3, (skip["pad"] + 1) % m.PLAYERS
            else:
                skip["next"] = 0.0
        if m.PLAYERS == 1:
            skip["pad"] = 0
        self.until("the last node closes", lambda s: self.closed(last), limit, scene)
        since = [None]

        def settled(s):
            good = M.ready(s) and not s["movie"]
            since[0] = (since[0] or time.monotonic()) if good else None
            return since[0] and time.monotonic() - since[0] > 3
        s = self.until("both play on", settled, 45, scene)
        self.after(s, last, rewards)
        return s

    def after(self, s, last, rewards):
        nodes = [n[0] for n in m.TASKS[self.task]["nodes"]]
        closings = [e.split()[1] for e in self.events if e.startswith("node ") and e.endswith(" closed")]
        mine = [n for n in closings if n in nodes]
        self.check("its nodes close once each", last in mine and len(mine) == len(set(mine)), mine)
        other = [n for n in closings if n not in nodes]
        self.note(f"closed elsewhere: {other}") if other else None
        opened = open_nodes()
        self.check("the next nodes are open", opened, opened)
        scenes = [e for e in self.events if e.startswith("scene")]
        ends = [e for e in scenes if e.startswith("scene-end")]
        self.check("scenes run on the full picture", all(e.split()[1] == "1" for e in ends), scenes)
        got = [e for e in self.events if e.split()[0] in ("orbs", "gems", "features", "vehicles")]
        for want in rewards:
            self.check(f"reward {want}, once", sum(e.startswith(want) for e in got) == 1, got)
        self.note(f"rewards: {got}")
        left = [n for n in m.running(s, self.task) if "for-fun" not in n]
        self.check("no task manager of it is left", not left, left)
        if m.PLAYERS == 2:
            a, b = (s["players"][i]["pos"] for i in (1, 2))
            self.check("they are near each other, not in each other", 0.3 < math.dist(a, b) < (200 if self.in_cars(s) else 15), f"({math.dist(a, b):.1f} m, {a})")
            self.check("nobody is held", "@H #f #f" in ev("""(format #t "@H ~A ~A~%" (focus-test? (coop-player-target 0) grabbed)
              (focus-test? (coop-player-target 1) grabbed))"""))
        self.check("two views again" if m.PLAYERS == 2 else "one view", s["views"] == m.PLAYERS, s["views"])
        self.pads_work()
        new = {k: v - self.procs.get(k, 0) for k, v in processes().items() if v > self.procs.get(k, 0)}
        self.note(f"new processes: {new}")
        f = m.flood(self.flood)
        self.check("no flood in the log", not f, f or "")
        self.note("goals met by player 1 / 2: " + (", ".join(f"{k} {a}/{b}" for k, (a, b) in self.met.items()) or "none"))

    def in_cars(self, s):
        """Each in a car, as after a race: nobody walks, and cars roll on"""
        return all("pilot" in p["state"] for p in s["players"].values())

    def pads_work(self):
        """Each pad walks its own player and turns their own camera. An enemy may push the other one meanwhile: what they do counts,
        not where they are"""
        def angle(s, n):
            x, _, z, cx, cz = s[n][1]
            return math.atan2(cx - x, cz - z)
        for i, pad in enumerate(self.pads[:m.PLAYERS]):
            protect()
            me, other, walked = i + 1, 2 - i, {1: 0, 2: 0}
            pad.stick("l", 0.0, -1.0)
            end = time.monotonic() + 1.2
            while time.monotonic() < end:
                for n, p in m.status()["players"].items():
                    walked[n] += bool(re.search("walk|run", p["state"]))
            pad.neutral()
            if not self.in_cars(m.status()):
                self.check(f"pad {me}: only player {me} walks", walked[me] and not walked[other], walked)
            time.sleep(0.6)
            a = j.state()
            pad.stick("r", 1.0, 0.0)
            time.sleep(0.5)
            b = j.state()
            pad.neutral()
            turned = {n: abs(math.remainder(angle(b, n) - angle(a, n), math.tau)) for n in a if n in b}
            self.check(f"pad {me}: player {me}'s camera turns", turned.get(me, 0) > 0.1 and turned.get(other, 0) < turned[me] / 2,
                       {n: round(v, 2) for n, v in turned.items()})


def processes():
    """{type: how many} of the world's processes"""
    out = ev("""(begin (iterate-process-tree *active-pool* (lambda ((p object)) (if (type-type? (-> (the-as basic p) type) process)
      (format #t "@T ~A~%" (-> (the-as process p) type symbol))) #t) *null-kernel-context*) 0)""")
    found = re.findall(r"@T (\S+)", out)
    return {k: found.count(k) for k in found}


def open_nodes():
    out = ev("""(let ((infos (-> *game-info* sub-task-list))) (dotimes (i (-> infos length)) (let ((n (-> infos i)))
      (when (and n (task-node-open? (the-as game-task-node i))) (format #t "@N ~S~%" (-> n name))))) 0)""")
    return re.findall(r"@N (\S+)", out)


def put(n, pos, face=None):
    """Player n stands there; with a second point they look at it"""
    turn = ""
    if face:
        turn = f"""(let ((d (new 'stack-no-clear 'vector)) (q (new 'stack-no-clear 'quaternion)))
          (set-vector! d {face[0] - pos[0]:.3f} 0.0 {face[2] - pos[2]:.3f} 1.0) (vector-normalize! d 1.0)
          (forward-up->quaternion q d *up-vector*) (quaternion-copy! (-> c quat) q) (quaternion-copy! (-> c dir-targ) q))"""
    ev(f"""(let ((p (coop-player-target {n - 1}))) (when p (let ((c (-> p control)))
      (move-to-point! c (new 'static 'vector :x (meters {pos[0]:.3f}) :y (meters {pos[1]:.3f}) :z (meters {pos[2]:.3f}) :w 1.0))
      (vector-reset! (-> c transv)) {turn})) 0)""")


def grounded(pos):
    """Is there ground at this point, so is its part of the world loaded?"""
    return "@G #t" in ev(f"""(format #t "@G ~A~%" (if (coop-ground-at (new 'static 'vector :x (meters {pos[0]:.3f}) :y (meters {pos[1]:.3f})
      :z (meters {pos[2]:.3f}) :w 1.0) (meters 4) (new 'stack-no-clear 'vector)) #t #f))""")


def beside(pos, away):
    """A point with ground this many metres from pos, or pos"""
    for i in range(8):
        spot = [pos[0] + away * math.cos(i * math.pi / 4), pos[1] + 0.3, pos[2] + away * math.sin(i * math.pi / 4)]
        if grounded(spot):
            return spot
    return [pos[0], pos[1] + 0.3, pos[2]]


def go_near(pos, aways, limit=12):
    """Put players ({n: metres from pos}) beside a point; its part of the world is loaded first"""
    if not grounded(pos):
        arrive({n: [pos[0], pos[1] + 1, pos[2]] for n in aways}, limit)
    spots = {n: beside(pos, d) for n, d in aways.items()}
    for n, spot in spots.items():
        put(n, spot, pos)


def arrive(spots, limit=12):
    """Put players ({n: [x, y, z]}) somewhere else and hold them there until the ground is loaded"""
    if all(grounded(p) for p in spots.values()):
        for n, pos in spots.items():
            put(n, pos)
        return
    forms = [f"(new 'static 'vector :x (meters {p[0]:.3f}) :y (meters {p[1]:.3f}) :z (meters {p[2]:.3f}) :w 1.0)" if (p := spots.get(n)) else "#f"
             for n in (1, 2)]
    j.pin(*forms)
    end = time.monotonic() + limit
    while time.monotonic() < end and not all(grounded(p) for p in spots.values()):
        time.sleep(0.2)
    j.unpin()


def protect():
    """Nobody dies for lack of health or ammunition: both are full, and hits do not count for a while"""
    m.protect()
    ev(f"""(begin (dotimes (i {m.PLAYERS}) (let ((p (coop-player-target i))) (when p (set! (-> p fact health) (-> p fact health-max)))
      (let ((prev (coop-switch-context i))) (dotimes (k 4) (set! (-> *game-info* gun-ammo k) (fmax 40.0 (-> *game-info* gun-ammo k))))
      (coop-switch-context prev)))) 0)""" if m.PLAYERS == 2 else
       "(begin (set! (-> *target* fact health) (-> *target* fact health-max)) (dotimes (k 4) (set! (-> *game-info* gun-ammo k) (fmax 40.0 (-> *game-info* gun-ammo k)))) 0)")


def actors(kind, alive="#t"):
    """[(pid, state, [x, y, z], name)] of the actors of this type that run; `alive` is a form about `a`"""
    out = ev(f"""(begin (iterate-process-tree *active-pool* (lambda ((p object)) (let ((a (the-as {kind} p)))
      (when (and (type-type? (-> (the-as basic p) type) {kind}) (-> a state) (nonzero? (-> a root)) {alive})
        (format #t "@A ~D ~A ~M ~M" (-> a pid) (-> a state name) (-> a root trans x) (-> a root trans y))
        (format #t " ~M ~S~%" (-> a root trans z) (-> a name)))) #t) *null-kernel-context*) 0)""")
    return [(int(a[0]), a[1], [float(v) for v in a[2:5]], a[5])
            for a in re.findall(r"@A (\d+) (\S+) " + " ".join([t.F] * 3) + r" (\S+)", out)]


def enemies(kind="enemy"):
    """Those who can be fought"""
    return [e for e in actors(kind, "(> (-> a hit-points) 0.0) (not (focus-test? a dead inactive))")]


def strike(g, n, pos, buttons=("circle",), near=1.5, middle=None):
    """Player n stands beside the point, on the side of `middle`, and attacks with these buttons of their own pad"""
    p = m.status()["players"].get(n)
    side = middle or (p and p["pos"])
    dx, dz = (side[0] - pos[0], side[2] - pos[2]) if side else (1, 0)
    d = math.hypot(dx, dz) or 1
    put(n, [pos[0] + dx / d * near, pos[1] + 0.2, pos[2] + dz / d * near], pos)
    for button in buttons:
        press(g.pads[n - 1], button)


# --- the missions ---------------------------------------------------------------------------------------------------------------------

def at_arrow(g, what, done, limit=10, n=None):
    """Player n stands where the mission's arrow points until done(status)"""
    n = n or m.PLAYERS
    end = time.monotonic() + 10
    while not (marks := actors("task-arrow")):
        if time.monotonic() > end:
            raise Failed(f"{what}: there is no arrow")
        time.sleep(0.2)
    put(n, marks[0][2])
    g.until(what, done, limit)
    g.goal("place", n)


EXIT = [9527214.0 / 4096, 196812.8 / 4096, -1693368.4 / 4096]  # the door of the arena


def arena_training_1(g):
    """Tokens of the arena: player 2 takes two of three. Player 2 leaves through the door"""
    g.start()
    at_arrow(g, "the start mark", lambda s: any(a[1] == "idle" for a in actors("arena-token")), 15)
    turn = [0]

    def take(_):
        tokens = [a for a in actors("arena-token") if a[1] == "idle"]
        if tokens:
            n = 1 if turn[0] % 3 == 2 or m.PLAYERS == 1 else 2
            turn[0] += 1
            put(n, tokens[0][2])
            end = time.monotonic() + 1.5
            while time.monotonic() < end and any(a[0] == tokens[0][0] and a[1] == "idle" for a in actors("arena-token")):
                time.sleep(0.05)
            else:
                if time.monotonic() < end:
                    g.goal("token", n)
    g.until("all tokens", lambda s: g.closed("arena-training-1-collect"), 60, take)
    n = m.PLAYERS
    time.sleep(1)
    put(n, EXIT)
    g.goal("exit", n)
    g.end()


def fight(g, kind, middle=None, buttons=("r1", "circle"), near=2.0, share=3, reach=1000):
    """A step for until(): one player after the other goes to the nearest enemy of this type and hits it with their pad. Player 1 has
    every `share`th turn. Only enemies within `reach` metres of `middle` count"""
    state = {"turn": 0, "safe": 0.0, "last": {}}

    def step(_):
        if time.monotonic() > state["safe"]:
            protect()
            state["safe"] = time.monotonic() + 3
        now = {e[0]: e for e in enemies(kind)}
        for pid, n in list(state["last"].items()):
            if pid not in now:
                g.goal(kind, n)
                del state["last"][pid]
        now = {k: e for k, e in now.items() if math.dist(e[2], middle or e[2]) < reach}
        if not now:
            return
        n = 1 if m.PLAYERS == 1 or state["turn"] % share == 0 else 2
        state["turn"] += 1
        pid, _, pos, _ = min(now.values(), key=lambda e: math.dist(e[2], middle or e[2]))
        state["last"][pid] = n
        strike(g, n, pos, buttons, near, middle)
        time.sleep(0.35)
    return step


def guns():
    """Each player's gun, whether they are Dark Jak (who has none), whether they may use one, and the guns they have"""
    return re.findall(r"@G ([^\n]*)", ev("""(begin (dotimes (i 2) (when (or (zero? i) (coop-active?)) (let ((prev (coop-switch-context i)))
      (format #t "@G type ~D dark ~A may ~A has #x~X~%" (-> *game-info* gun-type) (if *target* (focus-test? *target* dark) #f) (-> *setting-control* user-current gun) (-> *game-info* features))
      (coop-switch-context prev)))) 0)"""))


ARENA = [9515008.0 / 4096, 51814.4 / 4096, -1835008.0 / 4096]  # the middle of the fighting platform


def box_top(i):
    """On one of the four boxes of the fighting platform: 4.1 m high, they stay above the lava when it goes down"""
    pos = actors("wstd-fight-plat-box")[i][2]
    return [pos[0], pos[1] + 4.3, pos[2]]


def arena_fight_1(g):
    """20 marauders, hit by both, the last ones as Dark Jak; on the boxes while the platform is down. Player 2 goes to the throne
    and changes the gun"""
    g.start()
    hit, down = fight(g, "marauder", ARENA, reach=22.6), [False]

    def step(s):
        node = s["managers"].get("arena-fight-1-fight", ("",))[0]
        if node != "go-down":
            down[0] = False
            return hit(s)
        for n in range(1, m.PLAYERS + 1):
            if not down[0]:
                put(n, box_top(n - 1))
        down[0] = True
    g.until("20 marauders", lambda s: g.closed("arena-fight-1-fight"), 120, step)
    at_arrow(g, "the throne", lambda s: s["movie"], 20)
    buttons = ["up", "left", "right", "down"]

    def change(s):
        """After the throne's scene the game holds player 1 and asks for another gun"""
        if s["movie"]:
            press(g.pads[m.PLAYERS - 1], "triangle")
            time.sleep(1)
        elif g.closed("arena-fight-1-throne"):
            buttons.append(buttons.pop(0))
            tries[0] += 1
            who[0] = m.PLAYERS if tries[0] < 20 else 1
            press(g.pads[who[0] - 1], buttons[-1])
            time.sleep(0.5)
            g.note(f"P{who[0]} {buttons[-1]}: {guns()}") if tries[0] % 5 == 0 else None
    tries, who = [0], [0]
    g.until("another gun", lambda s: g.closed("arena-fight-1-resolution"), 40, change)
    g.goal("gun change", who[0])
    g.end()


def mount(g, n, limit=12):
    """Player n stands beside a free leaper and presses triangle"""
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if "-flut" in m.status()["players"].get(n, {}).get("state", ""):
            return g.goal("leaper", n)
        if birds := [a for a in actors("flut") if a[1] == "idle"]:
            at = m.status()["players"][n]["pos"]
            pos = min(birds, key=lambda b: math.dist(b[2], at))[2]
            put(n, [pos[0] + 2, pos[1] + 0.3, pos[2]], pos)
            time.sleep(0.6)
            press(g.pads[n - 1], "triangle")
        time.sleep(1)
    raise Failed(f"player {n} gets no leaper: {actors('flut')}, {m.describe(m.status())}")


def rats():
    """{entity name: [x, y, z]} of the kanga rats that still live, with a process or not"""
    out = ev("""(let* ((e (entity-by-name "flut-1")) (group (res-lump-data e 'actor-groups (pointer actor-group)))) (when group
      (dotimes (i (-> group 0 length)) (let ((a (-> group 0 data i actor))) (when (not (logtest? (-> a extra perm status) (entity-perm-status subtask-complete)))
        (let ((pos (if (-> a extra process) (-> (the-as process-drawable (-> a extra process)) root trans) (-> a extra trans))))
        (format #t "@R ~D ~M ~M ~M~%" i (-> pos x) (-> pos y) (-> pos z))))))) 0)""")
    return {int(r[0]): [float(v) for v in r[1:]] for r in re.findall(r"@R (\d+) " + " ".join([t.F] * 3), out)}


def wascity_chase(g):
    """Both ride a leaper and catch the kanga rats with its bite, player 1 every third"""
    g.start()
    who = range(1, m.PLAYERS + 1)
    for n in who:
        mount(g, n)
    turn, last = [0], {}

    def catch(s):
        left = rats()
        for rat in [r for r in last if r not in left]:
            g.goal("kanga rat", last.pop(rat))
        if not left:
            return
        n = 1 if m.PLAYERS == 1 or turn[0] % 3 == 0 else 2
        turn[0] += 1
        rat = min(left)
        for p in who:  # the other one waits near by: too far from each other, player 2 is brought back and loses the leaper
            if "-flut" not in s["players"].get(p, {}).get("state", ""):
                mount(g, p)
        go_near(left[rat], {p: 2.5 if p == n else 9 for p in who})
        last[rat] = n
        time.sleep(0.1)
        press(g.pads[n - 1], "square")
        time.sleep(0.6)
    g.until("all kanga rats", lambda s: not rats(), 75, catch)
    g.end()


def car(n):
    """A form for the vehicle player n sits in, or #f"""
    return f"(the-as vehicle (coop-camera-vehicle (coop-player-target {n - 1})))"


def car_form(n, pos, aim):
    """A form that puts the car of player n, whole and at rest, at a point and turns it to another"""
    d = math.hypot(aim[0] - pos[0], aim[2] - pos[2]) or 1
    return f"""(let ((v {car(n)}) (d (new 'stack-no-clear 'vector))) (when v
          (set-vector! d {(aim[0] - pos[0]) / d:.4f} 0.0 {(aim[2] - pos[2]) / d:.4f} 1.0)
          (set-vector! (-> v rbody position) (meters {pos[0]:.3f}) (meters {pos[1]:.3f}) (meters {pos[2]:.3f}) 1.0)
          (forward-up->quaternion (-> v rbody rotation) d *up-vector*)
          (vector-reset! (-> v rbody lin-momentum)) (vector-reset! (-> v rbody ang-momentum))
          (vector-reset! (-> v rbody lin-velocity)) (vector-reset! (-> v rbody ang-velocity))
          (set! (-> v root trans quad) (-> v rbody position quad)) (quaternion-copy! (-> v root quat) (-> v rbody rotation))))"""


def cars_to(spots, aim):
    """The players' cars stand at these points ({n: [x, y, z]}) and look at `aim`. All in one frame: a car whose partner is suddenly
    hundreds of metres away would be given up"""
    ev("(begin " + " ".join(car_form(n, pos, aim) for n, pos in spots.items()) + " 0)")


def cars_near(pos, aways):
    """Put the players' cars ({n: metres from pos}) beside a point, looking at it; held in the air until the desert is loaded there"""
    end = time.monotonic() + 10
    while not grounded(pos) and time.monotonic() < end:
        cars_to({n: [pos[0] + d, pos[1] + 6, pos[2]] for n, d in aways.items()}, pos)
        time.sleep(0.1)
    spots = {}
    for n, d in aways.items():
        spot = beside(pos, d)
        if math.dist(spot, pos) < 2:  # no ground around: still not into each other
            spot = [pos[0] + d, pos[1] + 2, pos[2]]
        spots[n] = [spot[0], spot[1] + 1.2, spot[2]]
    cars_to(spots, pos)


def mend():
    """The cars of both are whole again"""
    ev(f"""(begin (dotimes (i {m.PLAYERS}) (let ((v (the-as vehicle (coop-camera-vehicle (coop-player-target i))))) (if v (set! (-> v hit-points) 1.0)))) 0)""")


def drive(g, n, aim, seconds, done=lambda: False):
    """Player n holds cross and steers at a point until done() or the time is over"""
    pad, end = g.pads[n - 1], time.monotonic() + seconds
    pad.button("cross", True)
    try:
        while time.monotonic() < end and not done():
            found = re.search(r"@D (\S+) (\S+) (\S+) (\S+)", ev(f"""(let ((v {car(n)})) (if v (format #t "@D ~M ~M ~f ~f~%" (-> v root trans x) (-> v root trans z)
              (-> v rbody matrix fvec x) (-> v rbody matrix fvec z))))"""))
            if not found:
                return False
            x, z, fx, fz = map(float, found.groups())
            off = math.remainder(math.atan2(fx, fz) - math.atan2(aim[0] - x, aim[2] - z), math.tau)
            pad.stick("l", max(-1, min(1, off * 1.5)), 0.0)
            time.sleep(0.04)
    finally:
        pad.button("cross", False)
        pad.stick("l", 0, 0)
    return done()


GATE = [9277440.0 / 4096, 127795.2 / 4096, 957235.2 / 4096]  # of Spargus, inside is towards smaller z


def artifact_run(g, name):
    """Through the real gate, the artifacts one after the other, and home through the gate"""
    g.start()
    outside = [GATE[0], GATE[1], GATE[2] + 60]

    g.until("both have a car", lambda s: all("pilot" in p["state"] for p in s["players"].values()), 10)
    for n in range(1, m.PLAYERS + 1):
        out = lambda: g.log() is None or any(True for p in [m.status()["players"][n]["pos"]] if p[2] > GATE[2] + 20)
        if drive(g, n, outside, 12, out):
            g.goal("gate, out", n)
    if not any(k == "gate, out" for k in g.met):
        raise Failed(f"nobody gets out of the gate: {m.status()['players']}")
    turn, had = [0], set()

    def take(s):
        mend()
        items = [a for a in actors("was-artifact") if a[1] == "idle"]
        if not items or items[0][0] in had:
            return
        n = 1 if m.PLAYERS == 1 or turn[0] % 3 == 2 else 2
        turn[0] += 1
        pos = items[0][2]
        cars_near(pos, {p: 14 if p == n else 30 for p in range(1, m.PLAYERS + 1)})
        gone = lambda: not any(a[0] == items[0][0] and a[1] == "idle" for a in actors("was-artifact"))
        if drive(g, n, pos, 5, gone):
            had.add(items[0][0])
            g.goal("artifact", n)
    g.until("all artifacts", lambda s: any(math.dist(a[2], GATE) < 80 for a in actors("task-arrow")), 90, take)  # it points home
    n = m.PLAYERS
    cars_to({p: [GATE[0] + 8 * (n - p), GATE[1] + 1.5, GATE[2] + 45] for p in range(1, n + 1)}, GATE)
    if drive(g, n, [GATE[0], GATE[1], GATE[2] - 40], 12, lambda: g.log() is None or g.closed(f"{name}-resolution") or m.running(m.status(), name).get(f"{name}-race", ("",))[0] != "active"):
        g.goal("gate, home", n)
    g.end()


def desert_artifact_race_1(g):
    """Both in a car. Player 2 takes two of three artifacts and brings them home"""
    artifact_run(g, "desert-artifact-race-1")


def gun(n, kind="gun-yellow-1"):
    """Player n takes this gun out, if the mission has given it, with r1"""
    ev(f"""(let ((p (coop-player-target {n - 1}))) (if p (send-event p 'change-mode 'gun #f (pickup-type {kind}))) 0)""")


def point(g, n, aim, seconds=0.12, much=0.6):
    """Player n pushes the stick towards a point, seen from their own camera: only then the gun looks for a target"""
    found = re.search(r"@C (\S+) (\S+) (\S+) (\S+)", ev(f"""(let ((p (coop-player-target {n - 1})) (c (if (= {n - 1} *coop-player*) *camera-combiner*
      (the-as camera-combiner (handle->process (-> (coop-context {n - 1}) combiner-handle)))))) (when (and p c) (format #t "@C ~M ~M ~f ~f~%"
      (-> p control trans x) (-> p control trans z) (-> c inv-camera-rot fvec x) (-> c inv-camera-rot fvec z))))"""))
    x, z, fx, fz = map(float, found.groups())
    turn = math.atan2(aim[0] - x, aim[2] - z) - math.atan2(fx, fz)
    g.pads[n - 1].stick("l", -math.sin(turn) * much, math.cos(turn) * much)
    time.sleep(seconds)


def shoot(g, n, aim, times=3, top=None):
    """Player n (on `top`, if they are not there yet) turns to a point, aims with the stick and fires with r1"""
    at = m.status()["players"][n]["pos"]
    if top and math.dist(at, top) > 1.5:
        at = [top[0], top[1] + 0.2, top[2]]
        put(n, at, aim)
        gun(n)
        time.sleep(0.5)
    else:
        put(n, at, aim)
    point(g, n, aim)
    for i in range(times):
        press(g.pads[n - 1], "r1")
        g.pads[n - 1].stick("l", 0, 0) if i == 0 else None
        time.sleep(0.12)


def tracked(n):
    """What the gun of player n has locked on to"""
    return re.findall(r"@L (\S+)", ev(f"""(let ((p (coop-player-target {n - 1}))) (if p (format #t "@L ~A~%" (let ((h (handle->process (-> p gun track-target 0 handle)))) (if h (-> h type symbol) #f)))) 0)"""))


def mine_boss(g):
    """The Precursor robot: while it shoots at the hot pillars somebody stands on one and shoots the block that holds a mine car, three
    times. Player 2 takes two of three"""
    g.start()
    last, safe, seen = [None], [0], [""]

    def step(s):
        if time.monotonic() > safe[0]:
            protect()
            safe[0] = time.monotonic() + 2
        boss = actors("prebot")
        blocks = actors("cav-railblocker", "(!= (-> a state name) 'fall)")
        if boss and boss[0][1] != seen[0]:
            seen[0] = boss[0][1]
            g.note(f"[{time.monotonic() - g.t0:5.1f}] boss {seen[0]}, {len(blocks)} blocks")
        if last[0] and len(blocks) < last[0][0]:
            g.goal("mine car", last[0][1])
            last[0] = None
        if s["movie"]:
            return press(g.pads[m.PLAYERS - 1], "triangle")
        if not boss or boss[0][1] not in ("watch-pillars", "destroy-pillars"):
            return hit(s)
        pillars = actors("prebot-eco-pillar", "(not (-> a hot))")
        if not pillars or not blocks:
            return
        n = 1 if m.PLAYERS == 1 or len(blocks) == 2 else 2
        block, top = min(((b[2], p[2]) for b in blocks for p in pillars), key=lambda c: math.dist(c[0], c[1]))
        last[0] = (len(blocks), n)
        shoot(g, n, block, 5, top)
        g.note(f"P{n} on {[round(v) for v in top]} shoots at {[round(v) for v in block]}, locked on to {tracked(n)}") if debug else None
    hit = fight(g, "enemy", [313.5, 61.8, -210.0], reach=22)  # behind that is the chasm
    g.until("the robot is dead", lambda s: g.closed("mine-boss-resolution"), 400, step)
    g.end()


def factory_boss(g):
    """Errol on his gallery: both fight his robots, and a spin from behind knocks a stunned one to him, four times. Player 1 does the first"""
    g.start()
    hit, safe, last, seen = fight(g, "enemy"), [0], [0, 1], [""]

    def step(s):
        if time.monotonic() > safe[0]:
            protect()
            safe[0] = time.monotonic() + 2
        errol = actors("factory-boss")
        if s["movie"]:
            return press(g.pads[m.PLAYERS - 1], "triangle")
        if not errol:
            return
        _, state, at, _ = errol[0]
        if state != seen[0]:
            seen[0] = state
            g.note(f"[{time.monotonic() - g.t0:5.1f}] Errol: {state}")
            if state in ("get-hit", "beaten"):
                g.goal("bot into Errol", last[1])
                last[0] += 1
        if any("grab" in p["state"] for p in s["players"].values()):
            return
        stunned = actors("missile-bot", "(= (-> a state name) 'fizzle)")
        if not stunned:
            return hit(s)
        bot = min(stunned, key=lambda b: math.dist(b[2], at))[2]
        n = last[1] = 1 if m.PLAYERS == 1 or last[0] == 0 else 2
        d = math.hypot(bot[0] - at[0], bot[2] - at[2]) or 1
        put(n, [bot[0] + (bot[0] - at[0]) / d * 2, bot[1] + 0.3, bot[2] + (bot[2] - at[2]) / d * 2], bot)
        press(g.pads[n - 1], "circle")
        time.sleep(0.4)
    g.until("Errol is beaten", lambda s: g.closed("factory-boss-resolution"), 400, step)
    g.end()


def race_line(path=0):
    """The line of the race that the makers drove: [[x, y, z], ...], 15 points a second"""
    line = []
    while True:
        out = ev(f"""(let ((p (-> *race-state* info mesh path-groups 0 paths {path}))) (dotimes (i 60) (let ((k (+ i {len(line)})))
          (if (< k (-> p sample-count)) (let ((v (-> p samples k pos))) (format #t "@L ~M ~M ~M~%" (-> v x) (-> v y) (-> v z)))))) 0)""")
        found = re.findall(r"@L " + " ".join([t.F] * 3), out)
        line += [[float(v) for v in f] for f in found]
        if len(found) < 60:
            return line


def race(g, move, who):
    """All laps: the players ({n: points behind the first}) are moved along the line of the makers, `move(spots, aim)`. They do not drive:
    the countdown, the laps and the finish are the game's. Then a pad says go on"""
    g.start()
    going = '(format #t "@S ~D~%" (the-as int (-> *race-state* state)))'

    def waits(s):
        if s["movie"]:
            press(g.pads[m.PLAYERS - 1], "triangle")
    g.until("the race begins", lambda s: int(re.search(r"@S (\d+)", ev(going))[1]) == 7, 60, waits)
    line, step = race_line(), 6
    g.note(f"line of {len(line)} points, {ev(going)[-8:].strip()}")
    first = min(who, key=who.get)
    near = lambda p: min(range(len(line)), key=lambda i: math.dist(line[i], p))
    at, safe = near(m.status()["players"][first]["pos"]), 0
    end = time.monotonic() + 200
    while time.monotonic() < end:
        if time.monotonic() > safe:
            s, safe = m.status(), time.monotonic() + 2
            protect()
            mend()
            g.log()
            g.trace(s)
            state = ev("""(let ((p (process-by-name "race-manager" *active-pool*))) (format #t "@S ~A~%" (if p (-> p state name))))""")
            if s["fail"] or "lose" in state or "fail" in state:
                raise Failed(f"the race is lost: {state[-40:]} {m.describe(s)}")
            if "win" in state or s["movie"] or g.closed(g.task + "-race"):
                break
        at += step
        ahead = lambda k: line[(at - k) % len(line)]
        move({n: ahead(k) for n, k in who.items()}, {n: ahead(k - step) for n, k in who.items()})
    else:
        raise Failed("the race does not end")
    g.goal("laps", first)

    def go_on(s):
        press(g.pads[m.PLAYERS - 1], "triangle" if s["movie"] else "cross")
        time.sleep(1)
    g.until("the last node closes", lambda s: g.closed(m.TASKS[g.task]["nodes"][-1][0]), 60, go_on)
    g.end()


def cars_on(spots, aims):
    """Each car at its point and turned to its aim"""
    ev("(begin " + " ".join(car_form(n, [p[0], p[1] + 0.8, p[2]], aims[n]) for n, p in spots.items()) + " 0)")


def desert_course_race(g):
    """Two cars, all laps, moved along the line of the makers. Player 2 is in front and wins"""
    race(g, cars_on, {1: 40, 2: 0} if m.PLAYERS == 2 else {1: 0})


def wascity_leaper_race(g):
    """Player 1 rides the leaper, player 2 waits. Player 1 is put in front of the next ring and through it, they do not ride there"""
    g.start()

    def through(s):
        if s["movie"]:
            return press(g.pads[m.PLAYERS - 1], "triangle")
        found = re.search(r"@R (\S+) (\S+) (\S+) (\S+) (\S+)", ev("""(iterate-process-tree *active-pool* (lambda ((p object))
          (when (type-type? (-> (the-as basic p) type) wascity-race-ring) (let ((a (the-as wascity-race-ring p)) (v (new 'stack-no-clear 'vector)))
            (when (and (-> a player-ring?) (= (send-event (handle->process (-> a taskman)) 'target-current-ring-ent) (-> a entity)))
              (vector-z-quaternion! v (-> a root quat))
              (format #t "@R ~M ~M ~M" (-> a root trans x) (-> a root trans y) (-> a root trans z)) (format #t " ~f ~f~%" (-> v x) (-> v z))))) #t)
          *null-kernel-context*)"""))
        if not found or "-grab" in s["players"][1]["state"]:
            return
        x, y, z, fx, fz = map(float, found.groups())
        for d in (-3, -0.5, 0, 0.5, 3):
            put(1, [x + fx * d, y - 1.5, z + fz * d])
            time.sleep(0.05)
        g.goal("ring", 1)
    g.until("all rings", lambda s: g.closed("wascity-leaper-race-resolution"), 150, through)
    g.end()


def desert_final_boss(g):
    """The walker: both drive up to its legs in turns and shoot the targets off with the car's gun. On its back both fight, and shoot
    at the head whenever it swings its laser. The head was not beaten yet"""
    g.start()
    turn, last, tries, safe = [0], {}, {}, [0]

    def step(s):
        if time.monotonic() > safe[0]:
            protect()
            mend()
            safe[0] = time.monotonic() + 2
        targets = {a[0]: a[2] for a in actors("terraformer-target")}
        for pid in [k for k in last if k not in targets]:
            g.goal("leg target", last.pop(pid))
        if not targets or s["movie"]:
            return
        n = 1 if m.PLAYERS == 1 or turn[0] % 3 == 2 else 2
        turn[0] += 1
        here = m.status()["players"]
        # a foot on the ground first, and one that does not fall after some bursts later
        pid, pos = min(targets.items(), key=lambda a: math.dist(a[1], here[n]["pos"]) + 3 * abs(a[1][1] - here[n]["pos"][1]) + 60 * tries.get(a[0], 0))
        last[pid], tries[pid] = n, tries.get(pid, 0) + 1
        side = math.atan2(here[n]["pos"][2] - pos[2], here[n]["pos"][0] - pos[0])
        for k in (0, 1, -1, 2, -2, 3, -3, 4):  # from the side they are on, 30 m away; the other one 15 m further
            turned = side + k * math.pi / 4
            if cars_on_ground({p: [pos[0] + math.cos(turned) * d, here[p]["pos"][1], pos[2] + math.sin(turned) * d]
                               for p, d in ((p, 30 if p == n else 45) for p in range(1, m.PLAYERS + 1))}, pos):
                break
        else:
            return
        g.pads[n - 1].button("r1", True)
        time.sleep(1.2)
        g.pads[n - 1].button("r1", False)
        g.note(f"P{n} at {pos}: {len(targets)} targets, {describe_cars()}") if debug else None
    g.until("the walker falls", lambda s: g.closed("desert-final-boss-walker"), 450, step)
    g.until("both are at the climb", lambda s: M.ready(s) and "desert-final-boss-climb" in m.running(s, g.task), 60,
            lambda s: press(g.pads[m.PLAYERS - 1], "triangle") if s["movie"] else None)
    top, turn[0] = [2456, 96.5, 590], 0
    arrive({n: [top[0], top[1], top[2] + 2 * n] for n in range(1, m.PLAYERS + 1)})
    g.goal("top of the walker", m.PLAYERS)
    hit, hits = fight(g, "enemy", top, reach=25), [None]  # he waits until few of his robots are left
    edge = next(([x, 96.5, z] for x in range(2412, 2458, 3) for z in (575, 582, 568, 590, 560, 598) if grounded([x, 96.5, z])), top)
    g.note(f"the edge next to the head: {edge}")

    def head(s):
        if s["movie"]:
            return press(g.pads[m.PLAYERS - 1], "triangle")
        for n, p in s["players"].items():  # nobody stays down where the walker's feet are
            if p["pos"][1] < 90 and p["health"] > 0:
                put(n, [top[0], top[1], top[2] + 2 * n])
        weak = actors("terraformer-head-target", "(not (-> a been-hit))")
        boss = actors("terraformer-head")
        life = re.search(r"@H (\S+)", ev('(format #t "@H ~f~%" (-> *game-info* counter))'))[1]
        if hits[0] and float(life) < hits[0][0]:
            g.goal("Errol's head", hits[0][1])
            g.note(f"[{time.monotonic() - g.t0:5.1f}] the head has {life} left")
        hits[0] = None
        if not weak:
            return hit(s)
        protect()
        n = 1 if m.PLAYERS == 1 or turn[0] % 3 == 1 else 2
        turn[0] += 1
        hits[0] = (float(life), n)
        shoot(g, n, weak[0][2], 6, edge)
        g.note(f"P{n} shoots at {weak[0][2]} (head {boss and boss[0][1]}), locked on to {tracked(n)}") if debug else None
    g.until("Errol is dead", lambda s: g.closed("desert-final-boss-resolution"), 600, head)
    g.end()


def cars_on_ground(spots, aim):
    """cars_to, each car on the ground at its point. False, and nobody moves, if one of them has none there or it is the sea's"""
    found = re.findall(r"@Y (\d) " + t.F, ev("(begin " + " ".join(f"""(let ((v (new 'stack-no-clear 'vector))) (if (coop-ground-at (new 'static 'vector
      :x (meters {p[0]:.3f}) :y (meters {p[1] + 25:.3f}) :z (meters {p[2]:.3f}) :w 1.0) (meters 60) v) (format #t "@Y {n} ~M~%" (-> v y))))""" for n, p in spots.items()) + " 0)"))
    if len(found) < len(spots) or any(float(y) < 12 for _, y in found):
        return False
    cars_to({int(n): [spots[int(n)][0], float(y) + 1.2, spots[int(n)][2]] for n, y in found}, aim)
    return True


def describe_cars():
    return {n: p["state"] + str([round(v) for v in p["pos"]]) for n, p in m.status()["players"].items()}


PLAY = {"desert-final-boss": desert_final_boss, "desert-course-race": desert_course_race, "wascity-leaper-race": wascity_leaper_race, "factory-boss": factory_boss, "mine-boss": mine_boss, "desert-artifact-race-1": desert_artifact_race_1, "arena-training-1": arena_training_1, "arena-fight-1": arena_fight_1, "wascity-chase": wascity_chase}


def main(cmd, args):
    if cmd == "list":
        for name, how in PLAY.items():
            print(f"{name}: {how.__doc__}")
        return
    if cmd != "play" or len(args) != 1 or args[0] not in PLAY:
        return print(__doc__)
    M.m_pads = pads = [t.Pad(1), t.Pad(2)]
    g = Game(args[0], pads)
    try:
        time.sleep(1)
        M.connect()
        PLAY[args[0]](g)
    except (Failed, m.CouldNotStart, m.Crashed, KeyError) as e:
        g.check("finished", False, repr(e))
    else:
        g.check("finished", True)
    finally:
        for p in pads:
            p.neutral()
            p.close()
    sys.exit(not g.ok)


if __name__ == "__main__":
    if "--solo" in sys.argv:
        m.PLAYERS = 1
    main((sys.argv + ["help"])[1], [a for a in sys.argv[2:] if a != "--solo"])
