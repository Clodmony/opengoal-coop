#!/usr/bin/env python3
"""Start Jak 2's story missions with two players and check them, in the game of jak2_test.py (AI-assisted).

  JAK2_TEST_INSTANCE=<4-7> jak2_test.py serve & , then jak2_test.py boot, then with the same instance:
  jak2_missions.py list               every task with its nodes in story order, level and continue point
  jak2_missions.py start <task>       open the mission at its continue point, both players standing
  jak2_missions.py check <task>       start it and try deaths and the end of it; exit code 1 on a failure
  jak2_missions.py sweep [task ...]   check several (none: all main story missions) into build/jak2-test/<instance>/missions.md

--solo: co-op is never started; player 1 dies once, one clean restart, close (sweep: into missions-solo.md). Use it in a
freshly booted game, so that co-op was never on.

To use from a test: start(task), status(), move_to(player, actor), kill_enemies(type, radius, player).
"""
import collections, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import jak2_test as t  # noqa: E402

TABLE = os.path.join(t.RUN, "missions.md")
STEPS = ("start", "task manager", "P1 dies", "P2 dies", "both die", "close", "clean")
PLAYERS = 2  # 1 with --solo: co-op stays off


def parse_tasks():
    """{task: {"continue": name or None, "play": the node "play task" opens, "nodes": [(node, level, flags, has a task
    manager)]}}, in the order of the sub-task-list, which is the story's"""
    src = open(f"{t.ROOT}/goal_src/jak2/engine/game/task/game-task.gc").read()
    play = {}
    for c in src.split("(new 'static 'game-task-info")[1:]:
        cont = re.search(r':play-continue (?:"([^"]+)"|#f)', c)
        node = re.search(r":play-node \(game-task-node ([\w-]+)\)", c)
        play[re.search(r':name "([^"]+)"', c)[1]] = {"continue": cont and cont[1], "play": node and node[1]}
    tasks = {}
    for c in src.split("(new 'static 'game-task-node-info")[1:]:
        task = re.search(r":task \(game-task ([\w-]+)\)", c)
        if not task:
            continue
        flags = re.search(r":flags \(game-task-node-flag ([^)]*)\)", c)
        tasks.setdefault(task[1], {**play.get(task[1], {"continue": None, "play": None}), "nodes": []})["nodes"].append(
            (re.search(r':name "([^"]+)"', c)[1], re.search(r":level '([\w-]+)", c)[1],
             flags[1].split() if flags else [], "'task-manager-info" in c))
    assert tasks["city-help-kid"]["continue"] and len(tasks) > 60, "game-task.gc no longer parses"
    return tasks


TASKS = parse_tasks()
MAIN = [name for name, task in TASKS.items() if task["continue"] and "burning-bush" not in name]


class CouldNotStart(Exception):
    pass


class Crashed(Exception):
    pass


# no comments inside: the form is sent as one line. Before the first coop-start, asking for player 2 crashes the game.
STATUS = """(let ((f (get-proc *fail-mission-control*)))
  (format #t "@S ~A ~D ~D ~D ~D ~D~%" (movie?) (-> *coop* views) (if f (-> f pid) 0) (if f (-> f message) 0)
    (-> *game-info* total-deaths) (-> *game-info* total-trys))
  (dotimes (i 2)
    (let ((p (if (or (zero? i) (coop-active?)) (coop-player-target i) (the-as target #f))))
      (when (and p (-> p state))
        (format #t "@P ~D ~A ~D ~f" (+ i 1) (-> p state name) (-> p pid) (-> p fact health))
        (format #t " ~M ~M ~M~%" (-> p control trans x) (-> p control trans y) (-> p control trans z)))))
  (let ((c (the-as connection (-> *task-manager-engine* alive-list next0))))
    (while (!= c (-> *task-manager-engine* alive-list-end))
      (let ((m (the-as task-manager (-> c param1))))
        (format #t "@M ~S ~A ~D~%" (-> m node-info name) (if (-> m next-state) (-> m next-state name) 'none) (-> m pid)))
      (set! c (the-as connection (-> c next0))))))"""


def status():
    """The game now: movie, views, fail (pid of the fail screen or 0), message (1: it asks to retry), deaths, trys,
    players {1: {state, pid, health, pos in metres}}, managers {node: (state, pid)}. Raises Crashed."""
    for _ in range(3):
        text = t.ev(f"(begin {STATUS} 0)", 20)
        if head := re.search(r"@S (\S+) (\d+) (\d+) (\d+) (\d+) (\d+)", text):
            break
        time.sleep(2)
    else:
        raise Crashed(text[-300:])
    players = {int(m[1]): {"state": m[2], "pid": int(m[3]), "health": float(m[4]), "pos": [float(v) for v in m.groups()[4:]]}
               for m in re.finditer(r"@P (\d) (\S+) (\d+) " + " ".join([t.F] * 4), text)}
    managers = {m[1]: (m[2], int(m[3])) for m in re.finditer(r'@M "?([\w-]+)"? (\S+) (\d+)', text)}
    return {"movie": head[1] != "#f", "views": int(head[2]), "fail": int(head[3]), "message": int(head[4]),
            "deaths": int(head[5]), "trys": int(head[6]), "players": players, "managers": managers}


def ready(s):
    """All players in play; in a race player 2 is held and rides along"""
    states = [p["state"] for p in s["players"].values()]
    held = r"|^target-grab$" if "target-pilot-stance" in states else ""
    return (len(s["players"]) == PLAYERS and s["views"] == PLAYERS and not s["movie"] and not s["fail"]
            and all(re.search(r"-stance$|^target-tube$" + held, p) for p in states))


def describe(s):
    out = ", ".join(f"P{i} {p['state']}" for i, p in s["players"].items()) or "no players"
    views = ", one view" if s["views"] != 2 else ""
    return out + views + (", in a scene" if s["movie"] else "") + (", fail screen" if s["fail"] else "")


def skip_scene():
    t.ev("""(begin (if (movie?) (let ((s (process-by-name "scene-player" *active-pool*))) (if s (send-event s 'abort)))) 0)""")


def protect():
    """Enemies leave the players alone for a while; kill() still works."""
    t.ev(f"""(begin (dotimes (i {PLAYERS}) (let ((p (coop-player-target i))) (if p (target-timed-invulnerable (seconds 60) p 1)))) 0)""")


def watch(limit, at_least=0.0, pads=None):
    """Poll until both players have been in play for 2 s, `at_least` seconds from now or after `limit`. Scenes are
    skipped, a retry prompt is answered with pad 1, players made anew are protected again. Returns (status, what was
    seen)."""
    seen = {"settled": False, "fails": set(), "pids": {1: [], 2: []}, "died": set()}
    begin, since, pressed = time.monotonic(), None, 0.0
    while True:
        s, now = status(), time.monotonic()
        if s["fail"]:
            seen["fails"].add(s["fail"])
            if pads and s["message"] == 1 and now - pressed > 1.5:
                t.press(pads[0], "cross")
                pressed = now
        for i, p in s["players"].items():
            if p["pid"] not in seen["pids"][i]:
                if seen["pids"][i]:
                    protect()  # enemies would kill a player who stands still, a second time
                seen["pids"][i].append(p["pid"])
            if "death" in p["state"]:
                seen["died"].add(i)
        if s["movie"]:
            skip_scene()
        since = (since or now) if ready(s) else None
        if since and now - since > 2 and now - begin > at_least:
            seen["settled"] = True
            return s, seen
        if now - begin > limit:
            return s, seen
        time.sleep(0.2)


def start(task):
    """Open the mission as the debug menu's "play task" does, from any state; returns the status with both players
    standing. Raises CouldNotStart or Crashed."""
    if task not in TASKS or not TASKS[task]["continue"]:
        raise CouldNotStart("no such task" if task not in TASKS else "the task has no continue point")
    t.ev("""(begin (set-master-mode 'game) (let ((s (process-by-name "scene-player" *active-pool*))) (if s (send-event s 'abort)))
      (let ((f (get-proc *fail-mission-control*))) (if f (deactivate f)))
      (coop-stop) (send-event *traffic-manager* 'set-alert-level 0) 0)""")
    time.sleep(1)
    before = status()["players"].get(1, {}).get("pid")
    out = t.ev(f"(begin (dm-play-task-with-continue (game-task {task}) (the-as string #f)) 0)")
    if "Error" in out:
        status()  # raises Crashed if it was the game
        raise CouldNotStart(out[-300:])
    end, since, coop = time.monotonic() + 60, None, False
    while time.monotonic() < end:
        s = status()
        p1 = s["players"].get(1)
        if s["movie"]:
            skip_scene()
        elif not coop and p1 and p1["pid"] != before and re.search(r"-stance$|^target-tube$", p1["state"]):
            if PLAYERS == 2:
                t.ev("(begin (coop-start) 0)")
            coop = True
        since = (since or time.monotonic()) if coop and ready(s) else None
        if since and time.monotonic() - since > 2:  # a scene may follow the arrival
            protect()
            return s
        time.sleep(0.3)
    raise CouldNotStart(describe(status()))


def move_to(player, actor):
    """Put a player where the actor of this name is. False if there is none. More than 150 m from the other one,
    player 2 is brought back by the game."""
    return "@MOVED" in t.ev(f"""(let ((p (process-by-ename "{actor}")) (e (entity-by-name "{actor}"))
      (tgt (coop-player-target {player - 1})) (to (new 'stack-no-clear 'vector)))
      (when (and tgt (or p e))
        (set! (-> to quad) (-> (if (and p (type? p process-drawable)) (-> (the-as process-drawable p) root trans)
                                   (-> (the-as entity-actor e) trans)) quad))
        (+! (-> to y) (meters 1))
        (move-to-point! (-> tgt control) to)
        (format #t "@MOVED~%"))
      0)""")


def kill_enemies(kind="enemy", radius=30, player=1):
    """Kill the enemies of this type (or a subtype) within radius metres of a player. Returns how many."""
    out = t.ev(f"""(begin (define *test-kills* 0)
      (iterate-process-tree *active-pool*
        (lambda ((obj object))
          (let ((p (the-as process obj)) (tgt (coop-player-target {player - 1})))
            (when (and tgt (type-type? (-> p type) enemy) (type-type? (-> p type) {kind})
                       (< (vector-vector-distance (-> (the-as process-drawable p) root trans) (-> tgt control trans))
                          (meters {radius})))
              (send-event p 'attack-invinc #f (static-attack-info ((id (new-attack-id)) (mode 'endlessfall))))
              (+! *test-kills* 1)))
          #t)
        *null-kernel-context*)
      (format #t "@K ~D~%" *test-kills*))""")
    if not (m := re.search(r"@K (\d+)", out)):
        raise ValueError(f"kill_enemies {kind}: {out[-300:]}")
    return int(m[1])


def running(s, task):
    """The task managers of this task"""
    nodes = {n[0] for n in TASKS[task]["nodes"]}
    return {node: m for node, m in s["managers"].items() if node in nodes}


def manager_broken(before, after, task):
    """What happened to the managers that ran before, or None"""
    now = running(after, task)
    for node, (_, pid) in running(before, task).items():
        if node not in now or now[node][1] != pid:
            return f"the task manager of {node} is gone or new"
        if now[node][0] in ("fail", "retry", "complete"):
            return f"the task manager of {node} is in {now[node][0]}"
    return None


def lone_death(n, task):
    other = 3 - n
    protect()
    before = status()
    t.kill(n, "generic")
    after, seen = watch(20, 5, None)
    old = before["players"][n]["pid"]
    if n not in seen["died"] and seen["pids"][n] in ([], [old]):
        return False, f"player {n} did not die ({before['players'][n]['state']})"
    problems = []
    if seen["fails"]:
        problems.append("the mission failed")
    if [p for p in seen["pids"][other] if p != before["players"][other]["pid"]]:
        problems.append(f"player {other} was restarted too")
    if broken := manager_broken(before, after, task):
        problems.append(broken)
    if not seen["settled"]:
        problems.append(f"not both back in play: {describe(after)}")
    return not problems, "; ".join(problems)


def both_die(task, pads):
    protect()
    before = status()
    t.kill(1, "generic")
    if PLAYERS == 2:
        time.sleep(1)
        t.kill(2, "generic")
    after, seen = watch(40, 8, pads)
    restarts = len([p for p in seen["pids"][1] if p != before["players"][1]["pid"]])
    gap = t.dist({1: (0, after["players"][1]["pos"])}, {1: (0, after["players"][2]["pos"])}, 1) if len(after["players"]) == 2 else 0
    problems = []
    if restarts != 1 or len(seen["fails"]) > 1:
        problems.append(f"{restarts} restarts, {len(seen['fails'])} fail screens")
    if not seen["settled"]:
        problems.append(f"not both back in play: {describe(after)}")
    elif gap > (20 if "race" in task else 10):  # the first and the last row of the starting grid
        problems.append(f"they stand {gap:.0f} m apart")
    if running(before, task) and not any(m[0] in ("wait", "active") for m in running(after, task).values()):
        problems.append("the task manager does not run again")
    apart = f", {gap:.1f} m apart" if PLAYERS == 2 else ""
    return not problems, "; ".join(problems) or f"{len(seen['fails'])} fail screen{apart}"


def close(task, pads):
    node = TASKS[task]["nodes"][-1][0]  # closes the ones before it too
    protect()
    before = status()
    t.ev(f"(begin (task-node-close! (game-task-node {node})) 0)")
    after, seen = watch(40, 5, pads)
    problems = []
    if "@C #t" not in t.ev(f'(format #t "@C ~A~%" (task-node-closed? (game-task-node {node})))'):
        problems.append(f"{node} did not close")
    if left := running(after, task):
        problems.append(f"still a task manager: {', '.join(left)}")
    if not seen["settled"]:
        problems.append(f"not back in play: {describe(after)}")
    return not problems, "; ".join(problems)


def log_sizes():
    return {n: len(t.log(n)) for n in ("gk", "goalc")}


def flood(since, known=None):
    """A line the game printed again and again, as an error every frame does, or None. Lines that match `known` do not count"""
    lines = collections.Counter()
    for name, size in since.items():
        for line in t.log(name)[size:].split("\n"):
            # level loads, shader compiles and this script's own answers repeat by nature
            if line.strip() and not re.search(r"@|link finish|OpenGL notification|Got message|^\s*[\d\s.]+$|#x0 ", line) and not (known and re.search(known, line)):
                lines[re.sub(r"#x[0-9a-f]+|\d+", "N", line.strip())] += 1
    line, count = max(lines.items(), key=lambda kv: kv[1], default=("", 0))
    return f"{count} times: {line[:120]}" if count > 150 else None


def check(task, pads, result):
    """Fills result with {step: (True, False or None for "not there", detail)} and prints each as it comes.
    Raises Crashed."""

    def report(step, ok, detail=""):
        result[step] = (ok, detail)
        word = "n/a " if ok is None else "PASS" if ok else "FAIL"
        print(f"{word} {task}: {step} {detail}", flush=True)

    mark = log_sizes()
    try:
        s = start(task)
    except CouldNotStart as e:
        report("start", False, f"could not start: {e}")
        return
    report("start", s["views"] == PLAYERS, f"{len(s['players'])} player(s), {s['views']} view{'s' * (s['views'] != 1)}")
    managers = running(s, task)
    owners = [n[0] for n in TASKS[task]["nodes"] if n[3]]
    # "play task" may open a node before or after the one with the manager: then nothing is expected to run
    expected = TASKS[task]["play"] in owners
    report("task manager", True if managers else False if expected else None,
           ", ".join(f"{node}: {m[0]}" for node, m in managers.items()) or
           (f"none runs; {TASKS[task]['play']} has one" if expected else
            f"play task opens {TASKS[task]['play']}, the manager is on {', '.join(owners)}" if owners else "the task has none"))
    missing = []
    steps = [("P1 dies", lambda: lone_death(1, task)), ("P2 dies", lambda: lone_death(2, task)),
             ("both die", lambda: both_die(task, pads))] if PLAYERS == 2 else [("P1 dies", lambda: both_die(task, pads))]
    for step, run in steps + [("close", lambda: close(task, pads))]:
        report(step, *run())
        if len(status()["players"]) != PLAYERS:
            missing.append(step)
        if not result[step][0] and step != "close":  # the next step starts clean
            try:
                start(task)
            except CouldNotStart as e:
                report("clean", False, f"could not start again after {step}: {e}")
                return
    problems = ([f"a player is missing after {', '.join(missing)}"] if missing else []) + ([f"flood, {f}"] if (f := flood(mark)) else [])
    report("clean", not problems, "; ".join(problems))


def write_table(results):
    cell = lambda r, step: {True: "ok", False: "**FAIL**", None: "n/a"}[r[step][0]] if step in r else "-"  # noqa: E731
    steps = STEPS if PLAYERS == 2 else [s for s in STEPS if s not in ("P2 dies", "both die")]
    lines = [f"| task | {' | '.join(steps)} |", "| --- " * (len(steps) + 1) + "|"]
    lines += [f"| {task} | {' | '.join(cell(r, s) for s in steps)} |" for task, r in results.items()]
    passed = [f"{s}: {sum(r.get(s, (0,))[0] is True for r in results.values())}/{sum(s in r and r[s][0] is not None for r in results.values())}"
              for s in steps]
    lines += ["", f"{len(results)} missions. Passed: {', '.join(passed)}.", "", "Failures:", ""]
    lines += [f"- {task}, {s}: {d}" for task, r in results.items() for s, (ok, d) in r.items() if ok is False]
    open(TABLE, "w").write("\n".join(lines) + "\n")


def sweep(tasks, pads):
    results = {}
    for n, task in enumerate(tasks):
        print(f"== {n + 1}/{len(tasks)} {task}", flush=True)
        begin, result = time.monotonic(), results.setdefault(task, {})
        try:
            check(task, pads, result)
        except Exception as e:  # one mission's trouble must not end the sweep
            alive = "@UP" in t.ev('(format #t "@UP~%")', 10)
            what = f"broke off, {type(e).__name__}" if alive else "the game crashed or hangs"
            result["clean"] = (False, f"{what} after {list(result)[-1] if result else 'nothing'}")
            print(f"FAIL {task}: {result['clean'][1]} {e!r}", flush=True)
            if not alive:
                os.replace(f"{t.RUN}/gk.log", f"{t.RUN}/crash-{task}.log")
                t.boot()
        print(f"   {time.monotonic() - begin:.0f} s", flush=True)
        write_table(results)
    return results


def print_list():
    for n, (task, info) in enumerate(TASKS.items(), 1):
        print(f"{n:3} {task}  continue: {info['continue'] or '-'}")
        for node, level, flags, manager in info["nodes"]:
            marks = [m for m, there in (("play task opens it", node == info["play"]), ("task manager", manager),
                                        ("closes the task", "close-task" in flags)) if there]
            print(f"      {node}  {level}{'  (' + ', '.join(marks) + ')' if marks else ''}")


if __name__ == "__main__":
    cmd, args = (sys.argv + ["help"])[1], [a for a in sys.argv[2:] if a != "--solo"]
    if "--solo" in sys.argv:
        PLAYERS, TABLE = 1, os.path.join(t.RUN, "missions-solo.md")
    if cmd == "list":
        print_list()
    elif cmd in ("start", "check") and len(args) == 1 or cmd == "sweep":
        if unknown := set(args) - set(TASKS):
            sys.exit(f"could not start: unknown task {', '.join(unknown)} (see list)")
        pads = t.open_pads()
        try:
            if cmd == "start":
                try:
                    print(f"started {args[0]}: {describe(start(args[0]))}")
                except (CouldNotStart, Crashed) as e:
                    sys.exit(f"could not start {args[0]}: {e}")
                sys.exit(0)
            if cmd == "check":
                results = {args[0]: {}}
                try:
                    check(args[0], pads, results[args[0]])
                except (Crashed, KeyError) as e:  # KeyError: a player went missing in the middle of a step
                    sys.exit(f"FAIL {args[0]}: the game crashed, hangs or lost a player: {e!r}")
            else:
                results = sweep(args or MAIN, pads)
            sys.exit(0 if all(ok is not False for r in results.values() for ok, _ in r.values()) else 1)
        finally:
            for p in pads:
                p.neutral()
                p.close()
    else:
        print(__doc__)
