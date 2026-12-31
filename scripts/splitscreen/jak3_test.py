#!/usr/bin/env python3
"""In-game test of Jak 3 local co-op: one hidden game with two test pads inside it (AI-assisted).

  JAK3_TEST_INSTANCE=<8-11> jak3_test.py serve &      compiler and game of this worktree, until `quit`
  jak3_test.py boot                                   compile what changed, (re)start the game, connect
  jak3_test.py eval '<goal form>' [seconds]           run one form, print its output
  jak3_test.py test [name ...]                        the checks (all without names); exit code 1 on a failure
  jak3_test.py shot <out.png>                         a picture of the running game
  jak3_test.py quit

The tools are those of jak2_test.py, with Jak 3's own instances, ports and folder (build/jak3-test/<instance>/).
"""
import os, re, signal, sys, time

os.environ["JAK2_TEST_INSTANCE"] = "7"  # only to import it, everything of the instance is set below
import jak2_test as t  # noqa: E402
from jak2_test import Pad, check, ev, wait, wake  # noqa: E402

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
    ev(f"""(begin (set-master-mode 'game) (start 'play (get-continue-by-name *game-info* "{place}")) 0)""")
    time.sleep(2)
    wait(f"player 1 at {place}", '(format #t "@~A~%" (if *target* (-> *target* state name) #f))', "@target-stance", 60)
    time.sleep(1)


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
