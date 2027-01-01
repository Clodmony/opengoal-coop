#!/usr/bin/env python3
"""Start Jak 3's story missions with two players and check them, in the game of jak3_test.py (AI-assisted).

  JAK3_TEST_INSTANCE=<8-11> jak3_test.py serve & , then jak3_test.py boot, then with the same instance:
  jak3_missions.py list               every task with its nodes in story order, level and continue point
  jak3_missions.py start <task>       open the mission at its continue point, both players standing
  jak3_missions.py check <task>       start it and try deaths and the end of it; exit code 1 on a failure
  jak3_missions.py sweep [task ...]   check several (none: all main story missions) into build/jak3-test/<instance>/missions.md

--solo: co-op is never started; player 1 dies once, one clean restart, close (sweep: into missions-solo.md). It comes last. Use it in a
freshly booted game, so that co-op was never on.

The checks are those of jak2_missions.py; here is what differs in Jak 3. In a section for one player the partner is held: there
that player's death has to start both again, and the partner's own death is not tried.
"""
import os, re, sys, time

import jak3_test  # noqa: F401  first: it points the tools of jak2_test.py at Jak 3
import jak2_missions as m
import jak2_test as t
from jak2_missions import CouldNotStart, Crashed, describe, running, watch  # noqa: E402

GONE = """(let ((s (process-by-name "scene-player" *active-pool*))) (if s (send-event s 'abort)))"""


def parse_tasks():
    """As in jak2_missions.py, for the way Jak 3's game-task.gc is written"""
    src = open(f"{t.ROOT}/goal_src/jak3/engine/game/task/game-task.gc").read()
    first = src.index("(new 'static 'game-task-node-info")
    play = {}
    for c in src[:first].split("(new 'static 'game-task-info")[1:]:
        cont, node = re.search(r':play-continue "([^"]+)"', c), re.search(r":play-node \(game-task-node ([\w-]+)\)", c)
        play[re.search(r':name "([^"]+)"', c)[1]] = {"continue": cont and cont[1], "play": node and node[1]}
    tasks = {}
    for c in src[first:].split("(new 'static 'game-task-node-info")[1:]:
        task = re.search(r":task \(game-task ([\w-]+)\)", c)
        if not task:
            continue
        flags, level = re.search(r":flags \(game-task-node-flag ([^)]*)\)", c), re.search(r":level '([\w-]+)", c)
        tasks.setdefault(task[1], {**play.get(task[1], {"continue": None, "play": None}), "nodes": []})["nodes"].append(
            (re.search(r':name "([^"]+)"', c)[1], level[1] if level else "-", flags[1].split() if flags else [], ":manager (new" in c))
    assert tasks["arena-training-1"]["continue"] and len(tasks) > 60, "game-task.gc no longer parses"
    return tasks


STATUS = m.STATUS.replace("(get-proc *fail-mission-control*)", "(the-as resetter (get-resetter *resetter-control*))").replace(
    # 1 asks for a button; all others go on by themselves
    "(if f (-> f message) 0)", "(if (and f (or (= (-> f params message) (resetter-message mission-fail-or-retry)) "
    "(not (logtest? (-> f params flags) (resetter-flag auto-reset))))) 1 0)")
assert STATUS.count("resetter") > 3, "the status form of jak2_missions.py has changed"
STATUS = STATUS.replace("(dotimes (i 2)", """(format #t "@H ~D~%" (-> *coop-hold* solo)) (dotimes (i 2)""", 1)


ENDED = "fail", "retry", "restart", "complete", "resolution", "none"  # every other state of a task manager is the mission


def solo():
    """The player in a section for one (1 or 2), or 0"""
    found = re.search(r"@H (-?\d+)", t.ev('(format #t "@H ~D~%" (-> *coop-hold* solo))'))
    return int(found[1]) + 1 if found else 0


def ready(s):
    """All players in play; the partner of a player in a section for one is held"""
    states = [p["state"] for p in s["players"].values()]
    alone = any(re.search(r"^target-(mech|indax|flut|pilot|tube|grab-ride|turret)", p) for p in states)
    alone = alone or any(p.endswith("-grab") for p in states) and solo() > 0  # on the shooting course only the game knows
    return (len(s["players"]) == m.PLAYERS and s["views"] == m.PLAYERS and not s["movie"] and not s["fail"]
            and any(not p.endswith("-grab") for p in states)
            and all(re.search(r"-stance(-ambient|-fire)?$|^target-(tube|pilot-daxter-perch|grab-ride)$" + (r"|-grab$" if alone else ""), p) for p in states))


def start(task):
    """Open the mission as the debug menu's "play task" does, from any state; returns the status with both players
    standing. Raises CouldNotStart or Crashed."""
    if task not in m.TASKS or not m.TASKS[task]["continue"]:
        raise CouldNotStart("no such task" if task not in m.TASKS else "the task has no continue point")
    # a failure that is on its way to a restart goes first: without its screen the loader waits for the old player for ever
    end = time.monotonic() + 15
    while time.monotonic() < end and (s := m.status())["fail"] and s["message"] != 1:
        time.sleep(0.3)
    t.ev(f"""(begin (set-master-mode 'game) {GONE} (let ((f (get-resetter *resetter-control*))) (if f (deactivate f)))
      (coop-stop) (set! (-> *game-info* current-vehicle) (vehicle-type-u8 vt27)) 0)""")
    # a start while the last one still loads the clothes hangs, see jak3_test.go
    end = time.monotonic() + 30
    while time.monotonic() < end and m.status()["players"].get(1, {}).get("state", "target-continue") == "target-continue":
        time.sleep(0.5)
    time.sleep(1)
    before = m.status()["players"].get(1, {}).get("pid")
    out = t.ev(f"(begin (dm-play-task-with-continue (game-task {task}) (the-as string #f)) 0)")
    if "Error" in out:
        m.status()  # raises Crashed if it was the game
        raise CouldNotStart(out[-300:])
    end, since, coop = time.monotonic() + 60, None, False
    while time.monotonic() < end:
        s = m.status()
        p1 = s["players"].get(1)
        if s["movie"]:
            m.skip_scene()
        elif not coop and p1 and p1["pid"] != before and re.search(r"-stance$|^target-(tube|pilot-daxter-perch|grab-ride)$", p1["state"]):
            if m.PLAYERS == 2:
                # the debug menu starts from the title's checkpoint, which ends co-op, and a race does not set its own
                t.ev("""(begin (if (logtest? (-> *game-info* current-continue flags) (continue-flags title))
                  (set-continue! *game-info* "desert-start" #f)) (coop-start) 0)""")
            coop = True
        since = (since or time.monotonic()) if coop and ready(s) else None
        if since and time.monotonic() - since > 2:  # a scene may follow the arrival
            m.protect()
            return s
        time.sleep(0.3)
    raise CouldNotStart(describe(m.status()))


def settle():
    """Skip the scenes that run and wait until everybody is in play"""
    return watch(40, 3, m_pads)[1]["settled"]


# who is out stays out until the run ends: the partner's death needs a new one
RACES = "desert-course-race", "desert-artifact-race-1", "desert-artifact-race-2"


def lone_death(n, task):
    if n == 2 and task in RACES:
        start(task)
    one = solo() or (1 if task == "factory-sky-battle" else 0)  # the passenger falls when the pilot of this ship dies
    if one == n:
        return restart(task, m_pads, [n])
    if solo():
        return None, f"player {n} is held, player {one} is in a section for one"
    ok, text = jak2_lone_death(n, task)
    return (None if "did not die" in text else ok), text  # in a turret or a cockpit nobody can be killed


def both_die(task, pads):
    if m.PLAYERS == 2 and task in RACES:
        start(task)
    one = (solo() or (1 if task == "factory-sky-battle" else 0)) if m.PLAYERS == 2 else 0
    return restart(task, pads, [one] if one else [1, 2][:m.PLAYERS])


def restart(task, pads, victims):
    """These players die: the mission starts again once, with everybody"""
    m.protect()
    before = m.status()
    for n in victims:
        t.kill(n, "generic")
        time.sleep(1)
    after, seen = watch(40, 8, pads)
    how = ""
    one = victims[0]
    # after a death in a vehicle a player is back at once, only their process tells
    alive = one not in seen["died"] and set(seen["pids"][one]) == {before["players"][one]["pid"]}
    if alive and not seen["fails"] and running(before, task):  # nobody can be killed in a turret or a cockpit
        node, how = next(iter(running(before, task))), ", failed by its task manager"
        t.ev(f"""(let ((c (the-as connection (-> *task-manager-engine* alive-list next0)))) (while (!= c (-> *task-manager-engine* alive-list-end))
          (let ((p (the-as task-manager (-> c param1)))) (set! c (the-as connection (-> c next0)))
            (if (string= "{node}" (-> p node-info name)) (send-event p 'fail)))) 0)""")
        after, seen = watch(40, 8, pads)
    # who dies first may come back beside the partner before the other one dies: only what follows the first fail screen counts
    first = min(seen["fails"], default=0)
    restarts = len([p for p in seen["pids"][1] if p != before["players"][1]["pid"] and p > first])
    both = len(after["players"]) == 2
    gap = t.dist({1: (0, after["players"][1]["pos"])}, {1: (0, after["players"][2]["pos"])}, 1) if both else 0
    problems = []
    if restarts != 1 or len(seen["fails"]) > max(1, len(running(before, task))):  # each manager of the mission answers a death
        problems.append(f"{restarts} restarts, {len(seen['fails'])} fail screens")
    if not seen["settled"]:
        problems.append(f"not all back in play: {describe(after)}")
    elif gap > 10:
        problems.append(f"they stand {gap:.0f} m apart")
    if running(before, task) and not any(s[0] not in ENDED for s in running(after, task).values()):
        problems.append("the task manager does not run again")
    text = "; ".join(problems) or f"{len(seen['fails'])} fail screen" + (f", {gap:.1f} m apart" if both else "")
    return not problems, text + how


def leave_guns():
    """The game takes a player out of a gun before the mission closes: the gun's level holds the code the player runs, without it
    the game crashes. Some guns do not let go, their level stays."""
    end = time.monotonic() + 4
    while time.monotonic() < end and any("target-turret" in p["state"] for p in m.status()["players"].values()):
        t.ev("""(begin (dotimes (i 2) (let ((p (if (or (zero? i) (coop-active?)) (coop-player-target i) (the-as target #f))))
          (if p (send-event p 'end-mode 'turret)))) 0)""")
        time.sleep(0.5)


def close(task, pads):
    node = m.TASKS[task]["nodes"][-1][0]  # closes the ones before it too
    leave_guns()
    m.protect()
    t.ev(f"(begin (task-node-close! (game-task-node {node}) 'event) 0)")
    if task == "factory-sky-battle":  # its last scene puts the players onto the factory: the ship goes, and below it is nothing
        t.ev("""(begin (start 'play (get-continue-by-name *game-info* "factoryc-start-lfacrm2")) 0)""")
    after, seen = watch(40, 5, pads)
    problems = []
    if "@C #t" not in t.ev(f'(format #t "@C ~A~%" (task-node-closed? (game-task-node {node})))'):
        problems.append(f"{node} did not close")
    # a closed game goes on "for fun" while its player is there
    if left := [name for name in running(after, task) if "for-fun" not in name]:
        problems.append(f"still a task manager: {', '.join(left)}")
    if not seen["settled"]:
        problems.append(f"not back in play: {describe(after)}")
    return not problems, "; ".join(problems)


def meter():
    """The highest use of a frame's drawing buffer in KB since the last call, and the free global memory in KB. A process
    in the game looks at every frame: the worst one follows a restart and lasts a moment."""
    form = """(begin
      (when (not (handle->process *test-meter*))
        (set! *test-meter* (ppointer->handle (process-spawn-function process (lambda :behavior process ()
          (loop (let ((b (-> *display* frames (-> *display* last-screen) global-buf)))
              (set! *test-peak* (max *test-peak* (the-as int (&- (-> b base) (the-as uint (-> b data))))))) (suspend)) (none))
          :name "test-meter" :to *display-pool*))))
      (format #t "@B ~D ~D~%" (/ *test-peak* 1024) (/ (&- (-> global top) (the-as uint (-> global current))) 1024))
      (set! *test-peak* 0) 0)"""
    if "@DEF #t" not in t.ev("(format #t \"@DEF ~A~%\" (if (nonzero? (-> '*test-meter* value)) #t #f))"):
        t.ev("(define *test-peak* 0)")
        t.ev("(define *test-meter* (the-as handle #f))")
    found = re.search(r"@B (\d+) (\d+)", t.ev(form))
    return (int(found[1]), int(found[2])) if found else (0, 0)


def check(task, pads, result):
    meter()
    try:
        jak2_check(task, pads, result)
    finally:
        peak, free = meter()
        if peak:
            result["buffer KB"] = (True, f"{peak} KB drawing buffer at most, {free} KB global memory free")
            print(f"     {task}: {result['buffer KB'][1]}", flush=True)


def write_table(results):
    """As in Jak 2, with the drawing buffer's peak per mission"""
    jak2_write_table({task: {k: v for k, v in r.items() if k != "buffer KB"} for task, r in results.items()})
    use = {task: r["buffer KB"][1] for task, r in results.items() if "buffer KB" in r}
    with open(m.TABLE, "a") as f:
        f.write("\nDrawing buffer:\n\n" + "".join(f"- {task}: {text}\n" for task, text in use.items()))


# the functions of jak2_missions.py look these up in their own module
jak2_lone_death, jak2_check, jak2_write_table, m_pads = m.lone_death, m.check, m.write_table, None
m.check, m.write_table = check, write_table
m.TABLE = os.path.join(t.RUN, "missions.md")
m.STATUS, m.TASKS = STATUS, parse_tasks()
m.MAIN = [name for name, task in m.TASKS.items() if task["continue"] and "bbush" not in name and "for-fun" not in name]
m.ready, m.start, m.lone_death, m.both_die, m.close = ready, start, lone_death, both_die, close


def connect():
    for p in m_pads or ():
        t.wake(p)
    t.ev("(define-extern pc-coop-auto-assign! (function none))")
    t.ev("(begin (pc-coop-auto-assign!) 0)")


def boot():
    """The sweep starts the game again after a crash: with the pads"""
    jak2_boot()
    connect()


jak2_boot, t.boot = t.boot, boot


def main(cmd, args):
    global m_pads
    if cmd == "list":
        return m.print_list()
    if not (cmd in ("start", "check") and len(args) == 1 or cmd == "sweep"):
        return print(__doc__)
    if unknown := set(args) - set(m.TASKS):
        sys.exit(f"could not start: unknown task {', '.join(unknown)} (see list)")
    m_pads = pads = [t.Pad(1), t.Pad(2)]
    try:
        time.sleep(1)
        connect()
        if cmd == "start":
            print(f"started {args[0]}: {describe(start(args[0]))}")
        elif cmd == "check":
            results = {args[0]: {}}
            check(args[0], pads, results[args[0]])
        else:
            results = m.sweep(args or m.MAIN, pads)
    except (CouldNotStart, Crashed, KeyError) as e:  # KeyError: a player went missing in the middle of a step
        sys.exit(f"FAIL {' '.join(args)}: {e!r}")
    finally:
        for p in pads:
            p.neutral()
            p.close()
    if cmd != "start":
        sys.exit(0 if all(ok is not False for r in results.values() for ok, _ in r.values()) else 1)


if __name__ == "__main__":
    if "--solo" in sys.argv:
        m.PLAYERS, m.TABLE = 1, os.path.join(t.RUN, "missions-solo.md")
    main((sys.argv + ["help"])[1], [a for a in sys.argv[2:] if a != "--solo"])
