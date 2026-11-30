#!/usr/bin/env python3
"""A known answer for `seacast.md` §4.11's wake after a discard: `drop_group` ends with `wake_front()`, so if room is
free, the first writer in line that can write chooses again, and an entry the discard left it that fits the free room
goes out.

    python3 queue_edit_wake_known.py

`seacast-lite.md` counts its window in slots, and any chunk fits a free slot, so the case is `seacast.md`'s alone.

The check, on one node of a small network under `seacast.md` that is built and not run, a new network for each case.
Chunks are stand-ins that name their group and index and have the size wanted: g's chunk does not fit the room that
is free, and h's fits it exactly; neither group is one a block commits. Both are queued as answers, so that no
projection or source order applies. Peer p's normal lane holds g's chunk; p's writer runs once, chooses it, and
waits in the window's line, with nothing written. h's chunk is then queued by hand, with no run for p's writer,
so that only the discard can wake it: an `enqueue` wakes the writer itself (`seacast-lite.md` §7.2). Then
`drop_group(g)`.
- (a) room is free for h's chunk but not for g's: after the drop, g's chunk has left p's queue and p's writer has a
  run queued. That run, made as the simulator makes it, writes h's chunk, which takes its room and leaves the
  window full. On the document before the wake (v0.12.0), no run is queued and h's chunk stays, and this case fails.
- (b) the control: as (a) with the window full. No run is queued for p, and h's chunk stays queued.
A run queued for p is an event in the simulator's queue that runs p's writer, and the check reads the queue itself.
The writer's handoff to the transport is recorded, not made. The toy is not changed: the check builds the network
with `run.py`'s own options and sets the node's tables. A group's expiry, which `seacast.md` §4.11 says is followed
by the same wake, is prose: the toy's groups never expire, so nothing here runs it.
"""
import sys
from pathlib import Path

SEED, NODE, P = 7, 2, 1
G, H = bytes([0x37]) * 32, bytes([0x38]) * 32              # g is dropped, h is kept; no block commits either


def build():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import run
    import sim as S
    got = {}
    saved = run.run
    run.run = lambda cfg, out=sys.stdout: got.setdefault("sim", S.Sim(cfg))
    try:
        run.main(["--doc", "seacast", "--nodes", "5", "--degree", "4", "--msgs", "1", "--payload", "16384",
                  "--seed", str(SEED)])
    finally:
        run.run = saved
    return got["sim"]


def runs(sim, node, peer):
    """The simulator's queued runs of node's writer for peer (Node.kick's events)."""
    return [e for e in sim.q if e[2] is node and e[3] == node._write and e[4] == (peer,)]


def case(full):
    sim = build()
    import wire as Wm
    node = sim.nodes[NODE]
    ns = node.ns
    if runs(sim, node, P) or P in node.writer_kicked:
        raise SystemExit("queue_edit_wake_known.py: the network as built already has a run of p's writer queued")
    chunk = lambda g, i, n: type("Chunk", (), {"group": g, "index": i, "proof": [], "data": bytes(n)})()
    g0, h0 = chunk(G, 0, 12000), chunk(H, 0, 2000)
    eg, eh = Wm.Entry(chunk=g0, solicited=True), Wm.Entry(chunk=h0, solicited=True)
    need_g, need_h = ns["wire_size"](P, eg), ns["wire_size"](P, eh)
    if not need_h < need_g < ns["W_BYTES"]:
        raise SystemExit(f"queue_edit_wake_known.py: sizes not as the case needs: h {need_h}, g {need_g}, "
                         f"W_BYTES {ns['W_BYTES']}")
    q = ns["queue"][P]
    q.urgent.clear()
    q.normal.clear()
    for t in ("owed", "owed_answers"):
        ns[t][P].clear()
    ns["owed_relations"][P].clear()
    ns["waiters"].clear()
    ns["in_flight"] = ns["W_BYTES"] if full else ns["W_BYTES"] - need_h      # h's chunk fits exactly, g's does not
    handed = []
    sim.transmit = lambda nd, peer, e: handed.append((peer, e.chunk))        # recorded, not made
    q.normal.append(eg)
    node._write(P)                                  # p's writer chooses g's chunk, which does not fit: it waits
    waiting = list(ns["waiters"]) == [P] and q.normal == [eg] and not handed
    if not waiting:
        raise SystemExit("queue_edit_wake_known.py: p's writer is not waiting with g's chunk as the case needs")
    q.normal.append(eh)                             # by hand: no run queued for p's writer
    node.writer_kicked.discard(P)
    if runs(sim, node, P):
        raise SystemExit("queue_edit_wake_known.py: a run of p's writer is queued before the drop")
    before = ns["in_flight"]
    ns["drop_group"](G)
    g_gone = eg not in q.normal or eg.chunk is None
    queued = runs(sim, node, P)
    woken = bool(queued) and P in node.writer_kicked
    if bool(queued) != (P in node.writer_kicked):
        raise SystemExit("queue_edit_wake_known.py: p's flag and the simulator's queue disagree")
    if queued:
        sim.q.remove(queued[0])
        node._write(P)                              # the queued run, as the simulator makes it
    written = handed == [(P, h0)]
    return {"g gone": g_gone, "woken": woken, "h written": written, "h queued": eh in q.normal,
            "room taken": ns["in_flight"] - before, "need_h": need_h}


def main():
    if sys.argv[1:]:
        print("usage: queue_edit_wake_known.py")
        return 2
    bad = 0
    a = case(full=False)
    ok = a["g gone"] and a["woken"] and a["h written"] and not a["h queued"] and a["room taken"] == a["need_h"]
    print(f"(a) room for h's chunk, not g's; drop_group(g): g's chunk gone {a['g gone']}, p's writer woken "
          f"{a['woken']}, h's chunk written {a['h written']}, still queued {a['h queued']}, room taken "
          f"{a['room taken']} of {a['need_h']}: "
          f"{'the writer chose again and wrote h' if ok else 'not as the rule says  <-- FAIL'}")
    bad += not ok
    b = case(full=True)
    ok = b["g gone"] and not b["woken"] and not b["h written"] and b["h queued"] and b["room taken"] == 0
    print(f"(b) the window full; drop_group(g): g's chunk gone {b['g gone']}, p's writer woken {b['woken']}, "
          f"h's chunk written {b['h written']}, still queued {b['h queued']}, room taken {b['room taken']}: "
          f"{'no wake while no room is free' if ok else 'not as the rule says  <-- FAIL'}")
    bad += not ok
    print("ok" if not bad else "FAIL")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
