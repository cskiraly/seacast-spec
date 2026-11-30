# The protocol, executed: a toy simulator

[`seacast-lite.md`](../seacast-lite.md) is written in Python-like pseudocode, in the style of the consensus
specs. This directory runs it. `extract.py` takes every `python` block of the document, in order.
The toy executes that code once per simulated node, with each node's state in its own namespace.
The document stays the source of truth: change it, and the next run executes the change.

The toy is small: it is pure Python, with no dependencies. So it is a place to try a rule before
anyone implements it, and a check that the document is complete enough to run. It is not a
measurement. The posts' measurements come from a research harness, a Go simulation of the research
implementation (Prysm with a go-libp2p-pubsub fork) on a virtual clock. The toy copies the
harness's model of the network where it can, so that the two can be set side by side. Its network
is simpler, though (below), and its numbers are not to be quoted in place of the harness's.

## Running it

```
python3 run.py --net home --seed 7                 # tier 4 in the all-home network, 500 nodes, 6 payloads
python3 run.py --net dcb20 --seed 7 --without 17   # with a datacenter builder, without card 17
python3 run.py --net home --stripe on              # every source stripes, as the harness's tier-4 cells did
python3 run.py --net home --rebuilt none           # nothing rebuilt, as in the harness's tier-4 cells
python3 run.py --latency-only --seed 7             # the latency summary line only
python3 check.py                                   # the document still runs as recorded (below)
python3 run.py --topology cell.jsonl.gz --rebuilt none --stripe on   # a harness cell's own network (below)
```

`scenario.py` defines four networks:
- `home`: every node at 50/100 Mbps;
- `dc20`: 20 % of the nodes at 1 Gbps, with a home builder;
- `dcb20`: the same, with a 1 Gbps builder;
- `bld`: the 1 Gbps builder alone.

A cell is one run of one configuration. For each payload, it prints what the harness prints: the
receivers' p50 and p99 completion times, and the bytes each node received. A completion time runs
from the publish instant to the K-th distinct chunk, and its percentiles are by nearest rank. The
bytes are given in copies of the compressed payload, with chunks and control counted apart. Payloads
2 to 6 are the warm ones.

A 500-node cell takes about five minutes on one core and about 250 MB.

**A connection's transport takes one entry at a time** (`--send-buffer 1`, since 2026-11-15). So a
writer hands a chunk over only when the previous one has left, as `seacast-lite.md` §7.3 asks and as
the harness's stream writes block. `--send-buffer 0` is the earlier default: a transport that takes
every write at once, which does not meet §7.3's rule. `--uplink rr` has no send buffer and always
runs that way. Figures and comparisons in this README that were measured before that change ran with
the earlier transport, unless they say otherwise.

## Checking a change

`check.py` runs fifteen small cells (60 nodes, three payloads) in parallel and compares each with
`golden.txt`. Each cell's digest hashes every event the simulator processes, in order: its time,
its node, the function it runs, and its int and bytes arguments. A change in what any node does, at
any moment, changes the digest, even when the printed numbers stay the same.

The thirteenth cell, `ihave-limits` (2026-10-27), sets stock gossipsub's two IHAVE limits
(`--ihave-limits 10,5000`).
- The others set none, so it is the one cell where asks are held back to the next heartbeat
  (`seacast-lite.md` §4.4).
- In `seacast-lite.md`'s run, 26 799 asks are held back. The warm median goes from the `push` cell's
  427 ms to 512 ms, and every node completes.
- At `seacast-lite.md`'s reference values (§8.3, `--ihave-limits 4096,5000`), no cell holds an ask
  back, with or without `--doc seacast`. In both cases, every other cell gives its recorded digest at
  those values, and this cell, run at those values instead, gives the `push` cell's (2026-11-18).

The fourteenth cell, `late-block` (2026-11-15), is the one cell where a block installs after its
chunks arrive (`--late-block 30,400`). In it, 18 of the 60 nodes install each block 400 ms after its
publish, and each keeps at most two deferred copies per peer.
- In every other cell, a block installs at its publish at every node. So this is the one cell that
  runs `seacast-lite.md` §4.2's deferral: `defer`, `tie`, `on_block_installed`, and the ties' release
  into offers.
- In `seacast-lite.md`'s run, 491 deferred copies are kept and 347 refused, and 923 ties are
  released. At the end nothing waits: no copy, tie, reservation or block. Every node completes.
  Under `--late-block`, run.py checks both and fails if either does not hold
  (`late_drain_known.py`), since a leak of state changes no event and so no digest. The warm median
  goes from the `push` cell's 427 ms to 635 ms, and not only through the 18. The 41 nodes that
  install on time are slower too: their medians for the three payloads are 628, 616 and 645 ms,
  against 426, 423 and 420 ms for the same nodes without late blocks. The cause is the source's
  sending window (`seacast-lite.md` §7.1), which is one for all its peers. A chunk pushed to a late
  node holds its slot until that node's HAVE covers it, or until `WINDOW_TIMEOUT` ("their window
  slots stay held", §4.2). That HAVE can come only after the node installs, while an on-time peer's
  slot comes back within tens of milliseconds. So for the second payload, in one seed's run, the
  late peers hold 59 of the 69 slots at 450 ms. In that run, the source's sends fall from 30 chunks
  per 50 ms at its start to about 7 from 150 to 450 ms. The push selectors do not apply §3's rule to
  push only with evidence that the peer holds the block.
- The cell does not reach `drop_tie`, which needs a copy that names a root whose bid commits another
  group. Nor does it reach §8.2's limit on ties, which the toy does not set. Nor does it reach what
  `drop_stale_waits` drops: the toy's slots never leave the live window, and its groups never
  expire. A late node asks nothing of a group before its block installs. So the cell also cannot
  show what a tie does to a promise, a park, a last-resort count or the retry's choice: those need a
  node that has one block and waits for another. Known answers on states made by hand cover most of
  these (`tie_helpers_known.py`, `tie_release_known.py`, `deferral_rules_known.py`). They do not
  cover the retry's choice, or `drop_tie` for a root whose bid commits another group.
- `--late-block` can run with `--churn`. Since 2026-11-16, a closed connection's ties go with it,
  with the rest of §8.1's per-connection state (`close_known.py`). No recorded cell combines the two.
  `--late-block` never draws a node that publishes, and at 0 % it draws none (`late_draw_known.py`).

The fifteenth cell, `push-deep` (2026-11-15), is the `push` cell with the earlier transport, which
takes every write at once (`--send-buffer 0`, the default until that day). That transport does not
meet §7.3's rule, a case the document allows and the check keeps. Its line is the `push` cell's line
from before the default changed, in both recordings.

Every cell of `golden.txt` runs the source at `seacast-lite.md`'s reference value, `SOURCE_OFFERS = ACK`
(§5.1). `--source-offers publish` sets `PUBLISH`, the source's other choice. Under it, the source
offers at publish, and its HAVE grows at each chunk's first write, as before v0.9's rule. In all
fifteen cells, `PUBLISH` gives the digest of the document with the source of before that rule put
back (v0.8's `publish` and `origin_sent`, from `c9881d3`'s parent). None of the cells gives its
recorded digest under it (2026-11-18). That match needs the acknowledgement to do nothing at
`PUBLISH`. With `origin_acked` acting, `loss-thin` and `late-block` differ, since in those cells a
chunk is acknowledged before the source writes it. `--doc seacast` takes `publish` too: the draft's
`SOURCE_OFFERS` (§4.7). The option's other values, `off` and `late`, act only on offers that
`publish` itself makes. So since v0.9's rule, they change nothing.

The scripts below hold known answers for what a digest cannot show. Each is a check that can fail.
Where a script has a control that must come out the other way, its entry names the control.
- `own_order_known.py` checks §6.1's reference order. Its control, the rank read big-endian, must
  differ.
- `ihave_id_known.py` checks §4.4's rule for an IHAVE id that is not a chunk's id. A valid id beside
  it must leave an offer. An IHAVE bitmap of an index beyond the group's known count is ignored and
  penalised. Bitmaps within that count, or of a group whose count is not known, leave an offer.
- `have_length_known.py`: in both documents, a HAVE, and an IHAVE's bitmap, longer than
  `MAX_HAVE_BYTES` (index 8192, in 1025 bytes) is ignored and penalised, also where the group's count
  is not known (§2, §8.2). At 1024 bytes, the controls, both are taken. The count's check stays: in
  a group known to have 4 chunks, a HAVE of index 4 is ignored and penalised, and one of index 3 is
  taken.
- `id_parse_known.py`: in both documents, an ask by id names a group and an index only as a
  structured id, of exactly 56 bytes (§2, `group_index`). IWANTs of 36, 40, 55 and 57 bytes that
  begin as a held chunk's id get no answer. One such IWANT, from a peer that claimed the chunk,
  counts nothing against it. In the controls, the chunk's id and a WantIndex of it are answered, a
  20-byte id is not, and the claimant's ask of the chunk's id counts against it.
- `idontwant_id_known.py`: §4.1, an IDONTWANT entry that is not a HAVE bitmap is a stock id, kept in
  `unwanted[p]` with no penalty. A bitmap beside it must still be read as a HAVE, and not be kept in
  `unwanted[p]`. The toy tells a bitmap by its type, not by the string's first bytes and length.
  With `--doc seacast`, the script checks the same on the gossipsub binding (`seacast-bindings.md`
  §4). The toy reads the frame as SEACAST's messages, and keeps the stock id in `unwanted[p]`, which
  SEACAST's `on_want` reads.
- `want_promise_known.py`: `seacast.md` §4.5 and §4.10, an ask sent as a `Want` starts no promise at
  its write. Such an ask, sent through the gossipsub binding and written by `filter_entry`, gets
  none. The control, an ask on an offer written the same way, gets v0.5's promise. A claim's probe
  gets one at its first write, and another when it is written again. The script runs `seacast.md`.
  That document's `filter_entry` started a promise for every ask until the rule was in its code.
  Until then, the toy had kept the rule in a wrapper.
- `write_wait_known.py [--doc seacast]`: under §7.1 and §7.2 (`seacast.md` §4.11), a writer in the
  window's line that writes control wakes the first writer in line that can write when its write
  starts to wait for the transport (`write_waits`), and not before. Two writers wait in line, p
  first, then q. p's writer writes control in each of these ways: an urgent entry, owed offers on
  their own, and under `seacast.md` a control-only entry of the normal lane. For each way, five
  cases run, each on a network built anew. (a) `next_to_send(p)` returns the control, and q gets no
  run. (b) p's writer writes it, the write waits, and q gets a run, in this order: the control
  reaches the transport while q has no run, then `write_waits(p)` is called once, with p's write
  pending. (c) is as (b) with p not in line, and q gets no run. (d) is as (b) with the window full,
  and under `seacast.md` also above its cap, and q gets no run. (e) is as (b) with no send buffer,
  so the write completes at once, and `write_waits` is not called. In (a), (b) and (d), p keeps its
  place. A run for q is read from the simulator's queue of events. Case (a) fails on v0.10.7 and
  v0.10.8, which woke q before the write.
- `queue_edit_wake_known.py`: `seacast.md` §4.11, the wake after a discard. On one node, p's writer
  heads the window's line with a chunk of group g that does not fit the free room. A chunk of group h
  that fits is then queued by hand, with no run for the writer, so that only the discard can wake
  it. An `enqueue` wakes the writer itself (`seacast-lite.md` §7.2). (a) After `drop_group(g)`, p's
  writer has a run queued, and that run writes h's chunk. (b) With the window full, no run is
  queued, and h's chunk stays. Case (a) fails on v0.12.0's document. A group's expiry, which §4.11
  says is followed by the same wake, is not run: the toy's groups never expire.
- `xcheck_observes_known.py [--doc seacast]`: `--xcheck` only observes. `check.py`'s push cell runs with
  and without it, and both give the same digest. Under `seacast.md` it fails on the toy before
  its fix, whose wrapper of `track_in_flight` took two arguments where that document passes three.
- `xcheck_window_known.py [--doc seacast]`: `--xcheck`'s window invariant. `check.py`'s push cell runs
  with it, and every xcheck line must show `inv_window=0` and a `peak` no larger than `w`. `peak`
  and `w` count slots of a chunk (`W`) under `seacast-lite.md`, and bytes (`W_BYTES`, §4.11) under
  `seacast.md`. Under `seacast.md` it fails on the toy before its fix, whose recorder
  compared the bytes in flight with `W` in slots and did not see `acquire_room`.
- `outside_ask_known.py`: `seacast.md` §4.5, an ask outside what a node serves. Once the gate is
  open, a standing WANT for a column the node neither holds nor custodies keeps no standing request
  and draws no penalty. With the gate open, a sampler's WANT for such a column adds no bit to its
  interest. The controls
  are a column the node custodies, a routed WANT to a forwarding node (kept, and marked routed), a
  group the node claimed whole, and an ask that came while the gate was held closed. That ask is
  kept, and then dropped when the header is validated (`on_header_validated`). A sampler's routed
  WANT outside the node's interest, across the gate's opening, is kept standing exactly when the node
  passed it on, as read from the node's own sends. It adds no interest bit. If the next queue refuses
  it, it is neither kept nor counted against `FORWARD_LIMIT`. If it is sent to a node whose duty
  toward the sampler is `NONE`, it is read as having no hops. Two honest runs, custody with samplers
  and the rows, publish their blocks and ignore no ask. The script prints how many asks they tested,
  and fails if none, or if the custody run met no routed request. It fails on the document before
  the rule.
- `sample_cap_known.py`: `seacast.md` §4.10, the second phase's cap. A custody network with
  samplers is built, and one block is published but not run. One sampler's `resample` and
  `ask_sample` are then driven directly on two column groups of that block. The second group is given its
  own copy of the column type's parameters. (a) The node's cap holds across the two groups: a freed
  slot asks the first held sample and stops at the cap, and the other held samples keep their order.
  (b) A slot freed by an ask whose group has expired still asks a live held sample. A refill loop
  that runs past 100 calls is stopped. It fails on the document before the fix, which had a cap per
  type and returned early for an expired group: (a)'s loop does not end, and (b)'s sample stays
  held.
- `relation_limit_known.py`: `seacast.md` §6.3 and §4.1, the pairs of family and colour a link
  may have (`MAX_RELATIONS`). With the limit set to what the link has, a GRAFT for a new column
  family is ignored without an answer, and the node's own GRAFT for one is not sent. At that limit, a
  PRUNE for one sets no backoff, against a control PRUNE for a carried pair that does, and a GRAFT
  for a family the link carries is answered yes again. With no limit, the GRAFT for a new column
  family is answered yes. A backoff not
  yet run out counts toward the limit, one run out does not, and a PRUNE of the node's that is still
  owed counts. The peer's next PRUNE drops a backoff that has run out, with the entry it empties,
  and a backoff of zero stores none. The node's upkeep, offered the peer for every family, grafts no
  pair new to the link at the limit. No case draws a penalty. It fails on the document before the
  limit.
- `relation_types_known.py`: `seacast.md` §2 and §4.1, object types a link has not joined, under
  `--upkeep on`. A JOIN for a type the node does not run stores nothing and draws no JOIN back. With
  the link's rows JOIN taken back, a GRAFT for a row family makes no relation and draws no answer. In
  that state, a PRUNE sets no backoff, even with a backoff of five seconds, and a WANT for a row cell
  keeps no standing request. With the node's own JOIN owed to a second peer, that peer's GRAFT is
  ignored. In the controls, a PRUNE for a joined column family sets its backoff, a GRAFT for one is
  answered, and so is one when only the other type's JOIN is owed. Next, the document's own handlers
  run on a link that joined only rows. A cell that names its column group is verified, stored and
  acknowledged. A holding frees the room of S's copy in flight. So does the same holding again after
  the copy is written again, when its bit is no longer new. A cell naming an index beyond its
  header's count is rejected and counted against its sender, without an error. So is one whose
  descriptor keeps the header's root with a larger count, as level 1 reads the group's own header.
  On a link that joined neither type, a cell is stored and a holding frees the room. A holding that
  claims a column whole is kept, but makes no claimant on the rows-only link. Its control, on a link
  that joined columns, does. No other case draws a penalty. It fails on the document before the
  rule.
- `serve_budget_known.py`: `seacast.md` §4.5, the serving budget (`SERVE_BUDGET`). The budget is
  set to two. Of three asks for cells of distinct columns the node holds, not on its offers, two are
  answered and the third is refused. An ask on an offer the writer wrote, sent or owed is answered
  over the budget. A standing request's answer is dropped, and a kept probe is answered. After the
  heartbeat, asks are answered again. An id asked twice in a frame is answered and charged once.
  With one unit left, one at the stock limit of three answers is refused without spending it, and
  the next is answered with it. With one unit of the group's limit left, a plain ask and a probe of
  the same id in one frame, in either order, give one answer with the probe's exemption, and spend
  no budget. With one unit of the group's limit left, plain asks of A and B and a probe of A in one
  frame answer A as the probe and refuse B. A is written after the asker's holding of it. A standing
  ask beside a probe that does not pass as one keeps its standing request. On a rows network, a
  plain ask of a cell through its column and a probe of it through the node's row in one frame, in
  either order, give one answer with the probe's exemption. That answer is written after the
  asker's holding of the cell. No case draws a penalty. It fails on the document before the budget.
- `unknown_groups_known.py`: `seacast-lite.md` §8.2's limit of unknown groups per peer, in both
  documents. With the node's `admitted` refusing one group, a HAVE (a holding claiming the group
  whole) and an offer of it leave nothing in `peer_has`, `holders`, `claims`, `offered` or `offers`.
  The controls, for a group admitted, leave their state. No case draws a penalty. It fails on the
  documents before the rule.
- `want_bounds_known.py`: `seacast.md` §4.5, a WANT's two bounds. A standing WANT at an index beyond
  the group's count keeps no standing request. Nor does one past the type's most before the count is
  known. A routed WANT kept before the count is known, at an index beyond the group's count, is
  dropped with its route mark when the group opens in the run (`fill`, `drop_wants_beyond`). With the asker's limit of
  unknown groups set to one (`MAX_PENDING_GROUPS`), a second unknown group is ignored while a known
  one is kept. Under that limit, a place frees when its group resolves, when its lifetime passes, or
  when the connection closes, which leaves no empty entry. When the lifetime passes, the asker's
  standing request goes with the place, at the next heartbeat or the group's opening, whichever
  comes first. A request another peer's WANT left for an unknown group does not exempt a second peer
  from its limit. Each peer's place for the group goes at its lifetime, with that peer's request. A
  standing WANT kept at the source before its publish is answered by the publish. No case draws a
  penalty. It fails on the document before the bounds.
- `second_id_known.py`: under §4.2, in both documents, a copy under an id the node has not seen, at
  an index it has already received, is acknowledged, and neither forwarded nor put in the gossip
  history. In the controls, a copy of an index held only as rebuilt is still forwarded, and so is
  the publisher's first copy. A further id at that rebuilt index is forwarded by `seacast.md`, which
  stores no copy there, and only acknowledged by `seacast-lite.md`, which stored the first
  (`seacast.md` §6.1). At a rebuilt index, a repeat of a seen id is acknowledged where that id was
  stored, in either order of arrival. Under `seacast-lite.md`, that id is the first network copy's.
  Under `seacast.md`, it is the rebuilt chunk's own. The toy's ids hash the chunk's identity, so the
  second id is made by changing it, and level 1 is taken as passed. `seacast.md` forwarded the
  second id's copy until 2026-11-19.
- `tie_read_known.py`: a peer that was only asked about has no tie. The tied peer beside it must
  lose its park.
- `tie_helpers_known.py`: `tie_room`, `drop_offer`, and `close_promises` with `of`, by the values
  they must leave in every table they touch, the tries, last asks and last-resort counts included.
- `tie_release_known.py` checks what a tie does to its sender's promise, and what its release does
  to the sender's park, last-resort count and offer. A peer parked but not tied beside it must keep
  both.
- `deferral_rules_known.py`: §4.2's rules no honest cell reaches.
  - A copy over its sender's limit of unknown groups is ignored. A peer within the limit beside it
    is kept and tied.
  - At installation, a tied index the group does not have is dropped. The same peer's other index
    is offered.
  - What waits for a root that never installs goes, through `on_heartbeat`, when its slot leaves the
    live window or its group expires. Its slot is its sender's first copy's. A copy of a live slot
    beside it stays.
  - When a group's count becomes known, the offers, asks and ties of an index beyond it go. An offer
    of an index within it stays.
  - Level 1 rejects a copy whose slot is not its block's. The copy as it came passes.

  With `--doc seacast` it runs the same states on `seacast.md`'s own `defer`, `on_heartbeat` and
  `fill`, which carry these rules since 2026-11-16.
- `seacast_carried_known.py`: the same rules where `seacast.md` has its own functions for offers and
  cells, on a small rows run.
  - An offer's bitmap of an index beyond the group's known count is ignored and penalised. One
    within it leaves an offer.
  - At the cell header, a tied index the group does not have is dropped, and the same peer's other
    index is offered.
  - A sender with nothing left tied under the root loses its tie's slot. A peer still tied for
    another group keeps its slot.
  - At the cell header, a peer tied on a link that has not joined columns is not an announcer of
    the tied index. The control, a peer whose link joined columns, is.
  - A cell's level 1 rejects a copy whose slot is not its header's, for its column and its row. The
    copy as it came passes.
- `close_known.py`: a connection's close under `seacast.md` (`--churn`).
  - The closed announcer's offers, tries, promises, last-resort counts and ties go. Its park and the
    kept deferred copy, the controls, stay.
  - A probed claimant that leaves gets no verdict and no penalty. The duty is re-armed at its own
    time, which has already passed here, so at once. A connected claimant beside it, the control, is
    judged.
  - The closed peer leaves the window's line, the writer behind it is woken, and the room its chunk
    held in flight is released.
- `alarm_member_known.py`: the custodian alarm's member (`--alarm-wait`). Its ask's promise and the
  alarm's wait start at the write, not at the decision. A full queue's refusal, and a claimant gone
  before the alarm, before the write or after it, penalise nobody, and the member rebuilds. A close
  before the write also takes the ask out of the stop-pull exemption. In the controls, a silent
  connected claimant is penalised once, and a claimant's own copy leaves no penalty and no rebuild.
  A custodian's WANT on a link that has not joined rows is ignored, and a custodian asks only
  members whose links joined rows.
- `late_drain_known.py`: the `late-block` cell with a leak put in by hand must fail, and so must the
  cell with a node that gets no chunk. As it is, the cell must pass.
- `late_draw_known.py`: `--late-block`'s draw and its argument.
- `bid_gate_known.py`: a late node cannot read the group a block's bid commits before the block
  installs. After the block installs, it can.
- `table_read_known.py`: table by table, a read creates no entry the tables show: no `in`, `len` or
  iteration sees it. One write through the same reads must leave exactly the entry it wrote. The
  script does not test §8.1's "reading it allocates nothing": the toy keeps an entry for each missing
  key read, until it is written (`bits.py`). Held reads share one entry, a held read written after a
  set fails, the collections' own writes join, and an offer list refuses what would bypass `listed`.
  The script also checks the writer after a read of an owed answer. With `--doc seacast`, it also
  reads the tables `seacast.md` adds (§3): the relations, JOINs, backoffs, standing asks, claims, the
  probe's tables, the repair sample's and the sampler's. Those tables read without creating since
  2026-11-16.
- `probe_decode_known.py`: a marked probe that reaches a claimant still decoding is kept, the first
  per asker and group, and answered with its exemption when the decode stores the cell. A second
  probe from the same asker is not kept as a probe and gets no exemption. On its `DECLARED` link it
  stands, and the decode answers it as a standing WANT. A plain ask beside them must not be
  answered.
- `standing_decode_known.py`: standing WANTs for cells of a group the node is still decoding are
  answered when the decode stores the cells, each charged once against the serving limit. They are
  a `DECLARED` link's plain one and a `DERIVED` link's flagged one. A `DERIVED` link's plain WANT
  beside them, the control, must not be answered.
- `probe_write_known.py`: the probe's promise and the verdict's wait start when its WANT is written.
  A probe a full queue refuses, or one still unwritten when the wait ends, gets no verdict and
  penalises nobody. A probe written and not answered beside them must be judged and penalised.
- `probe_settle_known.py`: a probe given no verdict while still queued is not written later. A
  refused probe, and one whose claimant closes, return the duty to its own time when that is later.
  After a probe given no verdict, a plain ask of the probed cell queued to the claimant is not
  written, since stop-pull gates it again. In that case, a promise under the probe's key is closed by
  the claimant's copy. A marked ask kept while decoding is answered and charged once, with its
  exemption. That holds alone, repeated, beside a standing ask of the same asker sent before it or
  after it, and repeated with one slot of the serving limit left. A probe not yet
  settled must still be written, and the claimant's own copy before the write must pass it. Another
  peer's copy must leave a written probe's promise open, a close when the duty was due must
  reconsider at once, and a plain standing ask must be answered once. The script also covers askers
  on links that are not `DECLARED`, whose marked asks do not stand: one, two (each kept and answered
  once), and one that marks another index too (its first stays the one kept). `--controls` runs
  three broken texts, each caught by its own line.
- `probe_asks_known.py`: the script takes a probe settled by a failure or by no verdict (the probe
  still queued, the claimant closed, or a full queue refusing it). Once the probe is settled so, a
  complete member does not ask for the probed cell when another peer offers it. In the controls, the
  offer is asked for before the verdict (the probe's exemption), an offer of another lacked cell
  never is (stop-pull), and after a pass the cell is held.
- `note_push_known.py`: a send is noted under every group the chunk fills from the ids alone. So a
  chunk of a dropped group, not stored, can be noted. `unpush` clears every mark `note_push` made,
  the row's as well as the column's. The control is the payload's push, undone as before.
- `dropped_group_known.py`: a chunk of a group the node dropped is not stored, sent under the group
  to anyone, or put in the gossip history, as `seacast-lite.md`'s `on_validated` returns. In the
  control, with the group live, the same chunk is stored, pushed or offered, and put there. A row's
  repair (`push_rebuilt`) sends nothing under a dropped column. Its control, with the column live,
  sends.
- `dropped_dup_known.py`: in both documents, after a node drops a group, a copy of a chunk it stored
  before is still acknowledged with a HAVE, since `accepted` is "the id was stored" (§4.2, §8.1).
  The group is dropped after its decode claim, as the documents drop one, in two ways: by a decode
  that finds no codeword (level 2), and by the application's check failing (level 3). After either
  drop, the HAVE names every index. The level-2 failure is put in by hand, since the toy's decode
  always succeeds. In the controls, a copy after the claim and before the drop is acknowledged the
  same way. A copy of a chunk whose first copy came after the drop, seen and not stored, is not.
- `accepted_id_known.py`: in both documents, `accepted(mid)` asks after the id, not the index (§8.1:
  "the id was stored"). Two ids can name one index, since the id holds the content id (§2). A later
  copy of a copy level 1 rejected is not acknowledged, though its index is stored. Nor is a later
  copy of a second copy with its own id. That second copy was acknowledged once and not stored: by
  `on_validated` under seacast-lite.md, and by `fill` under seacast.md. A rebuilt chunk,
  stored and never seen, is accepted. In the controls, copies of the stored chunks are acknowledged.
  `accepted` reads `known_id`, the id stored at the index now. Where a copy with its own id is
  stored over a rebuilt one, the rebuilt id is no longer accepted. That happens only under
  seacast-lite.md, and no run does it. The case belongs to relabelled copies, which seacast-lite.md
  names open.
- `probe_replay_known.py`: under seacast.md, the claimant's copy of the probed cell that level 1
  rejected does not pass the probe (§4.6, R5) when it comes again. This holds though another peer's
  good copy of the cell was stored meanwhile. The rejected copy's id, of the same group and index,
  was seen and never stored. That copy has other content and another slot, which the cell's slot
  check rejects. So `accepted` says no, and the duplicate path neither answers the probe nor
  acknowledges the copy. The script runs on one node of a small rows run, made by hand as in
  `probe_settle_known.py`. In the controls, the probe is written. The rejected copy costs a penalty,
  and is seen and not stored. The good copy, stored in both its groups, leaves the probe's promise
  open with no verdict. The claimant's copy of the cell as stored passes the probe and is
  acknowledged. The script fails on the toy whose `accepted` asked whether the index was stored.
- `discard_queued_known.py`: in both documents, `drop_group` takes the group's chunks, IHAVEs and
  IWANTs out of both lanes of every queue, by index and by id, with what is owed of it. It keeps the
  group's HAVEs (§4.6, §8.1). Where an entry carries another group's part too (an answer with the
  frame's asks and PRUNE, the IHAVEs of what is owed), that part stays, and the entry with it. The
  controls are the other group's pushes, asks, IHAVEs and owed bits, which stay. An entry kept
  without its chunk is no longer an answer. So with `--doc seacast`, §4.12's `choose` under
  `ANSWERS_FIRST` takes the other group's answer. The other group's answer keeps its mark. Three
  entries are queued by hand in shapes the documents' code does not queue here, each named in the
  script. The first is `with_owed`'s entry with an IHAVE of each group, built by `with_owed` itself,
  which builds it only at the write. The second is an IHAVE by id, as a peer without card 7 sends,
  with the ask by id it brings. The third is an urgent HAVE with an IHAVE beside it.
- `discard_paced_known.py`: in both documents, after `drop_group`, the pace ticks (card 15, §6.4)
  announce the group to nobody. Its ids leave every paced job, and a job that named it alone goes
  (§4.6, §8.1). In the controls, the other group's ids in the same jobs are still announced, and a
  job that was empty before the drop still takes its tick.
- `close_source_known.py`: when a source's link closes with a copy in flight, the close releases the
  copy's room, and the chunk is not acknowledged for it. It does not join the source's holding and
  is not offered. In the control, the copy's window timeout does acknowledge it.
- `source_offers_known.py`: at `SOURCE_OFFERS = PUBLISH`, an acknowledgement neither grows the
  source's holding nor offers. That holds also for a chunk a peer rebuilt before the source wrote it
  (a 10 Mbps source among faster peers). In the control, at `ACK`, the same run's acknowledgements
  act, some before a first write.
- `pull_source_known.py`: the source of a pull-only type (`EAGER` off) pushes nothing at its publish
  and offers every chunk, and its holding names every chunk. Every node completes by asks alone. In
  the control, with the type eager, the source pushes.
- `rebuilt_once_known.py`: a cell is answered through its row, to a peer that stands for it there.
  In the cell's column, that peer is a custodian short of it. The repair does not push the cell to
  it again through the column (`note_push` under every group the chunk fills). In the control, a
  custodian that made no WANT is pushed the cell once.
- `standalone_wire_known.py`: an encoder written from `seacast-bindings.md` §1 to §3.
  - Every message kind round-trips at its smallest and largest.
  - §1.2's layout, read from the document, must be the encoder's, field by field, with its fixed
    sizes. The largest bodies equal §1.4's bounds, and §1.5's sizes hold. Both tables are read from
    the document.
  - A reader refuses a frame over its kind's bound before reading its body, and an unknown kind's
    frame over the largest known kind's room. It refuses a chunk whose stated decompressed length
    is over the bound, snappy input that ends inside an element, and bodies that do not decode.
  - It skips an unknown kind, on the stream and in Waggle's carriage, which reads every kind back.
  - `BINDINGS_DOC=<path>` reads another copy of the document. A copy with a wrong number, a widened
    field, two fields swapped, a line the check cannot read, or a name defined twice must fail.
  - snappy's reader refuses a length preamble over five bytes, and Waggle's carriage holds an unknown
    kind to the largest known room.
- `standalone_charge_known.py`: under `--wire standalone`, every message kind is charged the length
  of the frame the encoder writes. The kinds are JOIN, GRAFT, PRUNE, a holding and an offer, WANTs
  plain and flagged, the payload's chunk, and a cell. The cell carries its header on the first push
  of its group to a peer, not on the next push nor on an answer, and again to another peer. An
  entry is charged the sum of its messages. The window's size of a cell is what its write will
  charge: the header with a first push, and none with an answer or a later push.
- `probe_kept_known.py`: while a claimant still decoding keeps an asker's marked probe, that asker's
  marked ask of another, stored, cell of the group is answered as a plain ask, without the
  exemption. The kept probe is answered with it when its cell is stored. The same holds
  when a standing ask comes first, then the marked ask, then the other marked ask. The control is
  one marked probe alone.
- `refusal_report_known.py`: the report of asks left unanswered does not count a marked probe of a
  claimed index as claimed, since it is answered (R5). A plain ask beside it, and a second marked
  probe past the cap, must be counted.
- `line_stall_known.py`: a peer that stops reading does not hold the node's chunks to its other peers
  (§7.1, §7.3). The script runs on the cell `push`'s network. When the source's line first holds two
  writers, the peer at its head stops reading, and an urgent entry for it is written. So its writer
  blocks while it heads the line. In the script, the peer's link stops draining, and the toy is not
  changed. The source still sends its other peers their chunks, or has none left for them. The
  stalled peer gets no more chunks, and control still flows. The control is the same run with the
  peer reading. The script fails on the toy whose `acquire_slot` admitted only the line's first
  writer. On that toy, every slot was free, the line was held, and chunks were left waiting in the
  other peers' queues. With `--doc seacast`, the script checks the same on `seacast.md`'s window in
  bytes (its §4.11, `acquire_room`). The window failed the same way before it took the rule.

An edit that should change nothing must leave every digest as it is. An edit that changes behaviour
shows which cells moved, with their warm medians before and after. `python3 check.py --update` then
records the new digests, to be committed with the edit. The cells `hold` and `none` have the same
digest: a chunk that is held and never announced is never asked for (§4.6).

A change of names moves every cell without changing a rule. A chunk's push rank (§5.3) hashes its
id, as admission loss does. The payloads and peer ids are the same at every seed, so a naming is one
draw that seeds do not average out. The group's key (2026-10-23, §1) re-recorded both recordings
this way. With the key replaced by the group id, every cell of both documents kept its digest. With
the key, the cells moved at seed 7 by −10 to +69 ms at the median in `golden.txt` (`silent` 579 →
648 ms), and by −6 to +74 ms in `golden-seacast.txt`. Over seeds 1 to 20 of `push`, `silent`,
`cap-wait` and `without-a`, the mean of the 80 warm medians was 486 to 498 ms across seven namings.
It was 486 ms for the descriptor's group id, the naming until then. It was 491 and 493 ms for the
same construction under two other domain bytes. It was 498 ms for the key, and 489 to 497 ms for
three other keys. The key and another key differ by +1.1 ± 3.5 ms (mean ± standard error over the
20 seeds, each seed's four cells averaged). SEACAST's column and row groups keep their names. Its
custody and row settings keep their digests at seed 7, with and without supernodes, samplers and
withheld columns.

Ties, and the rule against a second ask of a peer at once (2026-10-26, §4.2, §6.1), re-recorded both
recordings. No copy waited for its block in the toy then, so nothing was tied. The rule against a
second ask changes the events of all twelve cells of `golden.txt` and eleven of
`golden-seacast.txt`. At seed 7, the change is −7 to +3 ms at the median and −15 to +13 ms at the
tail in `golden.txt`, and −6 to +3 ms and −10 to +19 ms in `golden-seacast.txt`. Over seeds 7 to 9
of the twelve cells, it moved them by −8 to +6 ms at p50, −15 to +34 ms at p99 and −0.04 to +0.03
copies. Over the same seeds and cells, `--check-ms 5.01`, a change that alters no rule, moved them
by −1 to +5 ms, −13 to +10 ms and −0.05 to +0.01. The rule's digests at seed 7 are those of the run
that measured it.

Asks that go with their announcer's dropped offers (2026-10-28, §6.1) change no event in either
recording. Nothing was tied in the toy then, and its offers expire only after their group has
completed.

The source's announcement and HAVE at the acknowledgement (2026-11-10, §5.1) re-recorded every cell
of `golden.txt`. At seed 7, the cells moved by −14 to +1 ms at the median, −47 to +12 ms at the
tail and −0.11 to +0.06 copies. The toy's transport then took a write at once (`--send-buffer 0`,
its default until 2026-11-15). So at publish, the source's offers used to leave with its pushes
still queued, and drew asks for them. At 60 nodes and degree 30, the asks the publisher receives
fall to about a third, and its upload falls by about one payload. One cost appears with it. The
publisher's HAVE names a chunk about a round trip later than before. A mesh peer that got the chunk
from a forwarder meanwhile may push it back to the publisher. That happens to a few chunks a payload
at that size. Cancel drops the pushes still queued when the HAVE arrives. `golden-seacast.txt` was
unchanged by it: SEACAST kept its own source until it took the rule for every object type
(2026-11-11) and was recorded again.

## How it maps onto the document

| file | what it holds |
|---|---|
| `extract.py` | the document's code blocks, in order, and a table of rewrites, each of which must match exactly once (empty: the document runs as written) |
| `node.py` | a node: the document's code executed in its namespace, and the helpers §8.1 lists as "not written out" |
| `bits.py` | bitmaps, and maps whose missing entries read as empty without being created (§8.1) |
| `wire.py` | stand-ins for the wire types of §1 and §2, and the bytes each message is charged |
| `sim.py` | the event loop, the links, the source, the heartbeat and the measurements |
| `scenario.py` | latency, connections, the mesh and the bandwidth classes |
| `run.py` | the command line |
| `check.py`, `golden.txt` | the check above, and its recorded digests |
| `xcheck.py` | the harness's network loaded from its dump, and the counters and invariants it prints, counted here the same way (below) |
| `graft_check.py` | `seacast.md` §4.1's JOIN and answered GRAFT: its functions as written, on two nodes, over every interleaving from the link's first JOIN, for one link and one relation, with `--both` for a `SYMMETRIC` type's relation (an end that holds it one way acts on it at any count), `--diverged` to start from linked ends that disagree (the yes again; with `--both`, every way but whole or empty at both), `--doc` for another version of the text (its three controls in `controls/` must fail) and `--model` for the abstract comparison of the three ways (`python3 graft_check.py`: "ok", about 2.5 minutes and 2.3 GiB) |

The toy adds these to the document, and nothing else:
- **The environment the document assumes.** The toy supplies the clock (`now`, `after`), the
  per-peer queues and their writer (`wake`), the stock heartbeat duties (the message cache's
  windows, TTLs counted in heartbeats), and §8.1's helpers.
- **A measurement hook.** `claim_group` is wrapped to record when each node reaches K.
- **Stand-ins.** Chunks carry no bytes, only their length and identity. The Merkle proof always
  checks: only honest nodes run here. A decode returns the source's chunks and takes 5 ms
  (`--check-ms`). The document leaves a decode's duration to the implementation. `HaveBitmap` and
  `WantIndex` are replaced by classes that know their wire size and compare asks by value.
- **Card switches.** `--without N` turns card N off where the document reads a switch (`CANCEL`,
  `RAREST`, `PROJECT`, `PACED`), a constant (`R`, `STRIPE_UPLINK`, `R_NODE`) or the window (`W`).
- **Variants and stresses the document does not specify.** Rebuilt chunks can be held or announced
  instead of pushed, or none rebuilt at all (`--rebuilt`). The toy can cap the chunks pushed per
  peer (`--rb-max`) and put a random wait before the push (`--rb-jitter-ms`). It has the harness's
  withholders and silent nodes (`--fault`), and a silent node pushes nothing it rebuilt, as in the
  harness. It has chunks lost at admission (`--loss-data`) and thin links (`--up`, `--down`). The
  loss is a refusal at admission (`enqueue` returns false), so a lost push is offered instead
  (§5.2). The loss hashes the node, the peer and the chunk. So a chunk lost once to a peer is lost
  every time, and an answer owed for it (§4.1) is dropped when the writer queues it again.
- **What the runs leave out.** Every block installs at its publish, at every node, so nothing is
  deferred or asked for at installation, except under `--late-block` (the `late-block` cell,
  above). Groups do not expire, and none is dropped, since a decode always returns the source's
  chunks and nothing fails level 3 (§4.6). Connections do not close. The queues have no limit but
  the loss above. Neither IHAVE limit is set (§8.2) but in the `ihave-limits` cell, so elsewhere
  nothing is held back to the next heartbeat (§4.4). Set to §8.3's reference values, the limits
  would hold nothing back either ("Checking a change"). The document's rules for the other cases
  are not exercised here.

## The network

- **Latency.** The toy uses the harness's geographic model
  ([`testing/gossipsim/geo.go`](https://github.com/cskiraly/prysm/blob/followup-part1/testing/gossipsim/geo.go)),
  reproduced exactly: five regions, the same base matrix and the same per-pair jitter, from the
  same seed. Seed 7 prints the harness's own line, one-way mean 56 ms, p10 8, p50 61, p90 99.
- **Connections and mesh.** The connections form a random 70-regular graph: a circulant mixed by
  edge swaps, as the harness builds it, though not the harness's graph for the seed. A gossipsub
  mesh is kept between 6 and 12 by grafting and pruning, around D = 8. The mesh is built before the
  first publish and no connection closes, so §5.4, a peer joining the mesh, never runs here.
- **Links.** Each node has an uplink and a downlink. A writer hands its entries to the connection's
  transport, one at a time by default (below), as `seacast-lite.md` §7.3 asks. The window (card 14)
  is what holds chunks back, as in the document. The uplink is shared equally by the connections
  with something to send (processor sharing). That is the fluid limit of the harness's FQ-CoDel,
  which serves per-peer flows a packet at a time. `--uplink rr` sends whole entries in turn
  instead. The downlink is a FIFO over the entries that reach it.
- **Not modelled.** QUIC's congestion control and CoDel's drops are not modelled, so a fast sender
  is never slowed by a slow receiver's link. Processing time is not modelled either: the harness
  runs on a virtual clock, where processing is free too.
- **The transport's buffer.** The transport takes one entry at a time per connection
  (`--send-buffer 1`, the default since 2026-11-15). `--send-buffer 0` takes every write at once,
  as `--uplink rr` always does (below).

## Side by side with the harness

The harness can write the network a cell ran on (`SEGMENT_XC_DUMP=<path>`). The dump holds each
node's uplink and downlink, its connections with the latency model's one-way delays, each node's
push degree, and the faulty set. At every publish, it also holds the publisher and every node's
mesh. `--topology <path>` runs the toy on exactly that network, so what still differs is the link
model and the rules. Node ids are the harness's indices plus one.

With `--topology`, or `--xcheck` alone, the toy prints the harness's own `xcheck` line per
population after each message. The line gives what the nodes sent, what they received, and the
invariants the document's rules imply. The toy counts what was sent at the sender's transmit, after
the writer's filter, where the harness counts at the stream write. Each invariant is a count that
must be zero, apart from the lawful cases that the `budget`, `window` and `late` entries name:

- `budget`: a forwarding node that sent one chunk unasked more often than its push degree. Like the
  harness's line, it counts every copy sent unasked, so the copies of a rebuilt chunk that repair
  pushes count too. Under `seacast-lite.md`, and under `seacast.md` with `REPAIR_BUDGET` off,
  repair's pushes of rebuilt chunks go to peers short of K, each up to its shortfall. There, no
  push-degree bound holds on one chunk's copies, so what repair adds to the count breaks no rule.
- `window`: a node with more room in flight than its window. The window is `W` slots under
  `seacast-lite.md`, and `W_BYTES` bytes under `seacast.md` (§4.11 there). An empty window there
  takes one chunk of any size, so a window smaller than a chunk can count a node that broke no
  rule.
- `overlap`: an ask for a chunk decided while an earlier ask for it is open (inside `IWANT_WINDOW`,
  not yet held). The ask is timed at `may_ask`, where the harness's request ledger times its asks
  too.
- `late`: a chunk sent to a mesh peer whose HAVE for it had reached the sender earlier in the
  message, held or since expired, as the harness's ledger reads it. That HAVE comes in an IDONTWANT,
  the only carrier that feeds `peer_has`. Under `--churn`, it also counts a chunk sent after a HAVE
  the sender never held. The recorder notes a frame as it arrives, before the simulator discards one
  whose connection closed while it travelled. `late_live` counts those whose HAVE the sender still
  held. Cancel (card 8), when it is on, drops such a send and, under `seacast.md`, lets a probe's
  exempt answer through. A send that cancel would not drop complies with card 8.
- `fault`: a chunk from a silent node, or an answer from a withholder.

The recorder reads node state without creating entries and schedules nothing, so a run's events
and digest are the same with it or without it. A duplicate is a chunk the node received before, or
one delivered to its publisher, as the harness's seen cache counts it. A chunk held only since the
decode is not a duplicate. The recorder counts tier 4's events, and variant C's (`--setting c`) by
the same rules. Where a count names the mesh (`late`, and `asks_in_mesh`, the asks received from a
mesh peer), it reads `mesh`. Under variant C, `mesh` is the union of the colours' meshes. Under
both documents, `xcheck_observes_known.py` and `xcheck_window_known.py` run it on `check.py`'s push
cell.

**A DAS dump** (the research harness's column proxy, 2026-11-01) runs under `--doc seacast --setting
custody` or `rows`. Besides `net`, it has records of its own:
- `network`: the base graph;
- `shape`: the links the harness added, each with its pass (custody floor, the proposer's fanout,
  the repair floor);
- `faults`;
- `das`: each node's custody as its columns, the supernodes, the reconstructors and the row subnets;
- from a running cell, a `block` record and a mesh per column topic.

The toy takes these in place of its own draws, and the protocol's derived interest reads the dump's
custody and row subnets. The graph is taken whole: no floor link is added. The meshes are the
running cell's first block's, or are built on the graph where the dump has none (one resolved
without a run). The proposer's relation stays the toy's: its custodian links per column. The dump
gives `--cgc`, `--blobs`, `--row-subnets`, `--reconstructors`, `--repair-floor`, `--source-floor`,
`--supernodes` and `--samplers`, so these are refused. A running cell's blocks give `--withhold`,
and cap `--msgs` at the blocks dumped. `--fault`, if given, names what the dump's faulty set does,
and the toy's draw of that share must then be the dump's set (both are the harness's failSelect).

The load stops where the records disagree:
- `net`'s edges must be `network`'s plus `shape`'s, one-way delays included;
- `faults` must repeat `net`'s fault fields;
- the supernodes must be exactly the nodes custodying all 128 columns;
- a node's mesh on a column must be empty unless it custodies the column, and hold links only;
- the proposer must be node 0 in every block (per-block proposers are not run yet);
- the withheld columns must be the last ones;
- nothing may be preseeded, and there may be no samplers.

The `dump graph:` line reads the graph as the harness's `graphLine()` does. It also says how far the
graph falls short of the floors `custody_topology` builds. On the rows network of 2026-11-01, 482
of 499 row members have fewer than the floor's 6 fellow members as links: the harness adds no
subnet floor.

## Known differences from the harness

- **Bytes.** Without congestion control, a sender is never held back by a slow receiver, so the
  toy's byte counts run above the harness's.
- **Repair.** A decoded node pushes the chunks it rebuilt (§4.6, `push_rebuilt`), and so does the
  toy by default. The toy's repair costs more extra bytes than the harness's, on a clean network
  too. Why is not known yet: its repair bytes are not the protocol's.
- **The transport.** Since 2026-11-15, a connection's transport takes one entry at a time
  (`--send-buffer 1`). That matches the harness on the source's asks, answers and cancels, and on
  the forwarding nodes' cancels (n = 100). The harness's stream writes block, so its writers
  interleave and its queues hold their backlog, where cancel acts. The earlier default,
  `--send-buffer 0`, completes a write at once, as if a connection's transport took any amount
  ahead of the link. A writer woken first can then hand its whole queue over while window slots
  remain, and the entries behind it go straight after. At publish, the source's mesh peers then get
  their few pushes and every announcement at once, and ask the source for most chunks.
- **The graph.** The latencies are the harness's for the same seed. The connection graph and the
  mesh are the toy's own, unless `--topology` loads the harness's.

## What running it found in the document

The document's code runs as written: `extract.py` rewrites nothing. Making it run first found nine
places where it was not yet executable or left a choice open. All were fixed in the document on
2026-10-03:

1. **A literal with a unit** (§6.1). The code had `IWANT_WINDOW + 5ms`. Its literal is now the
   constant `RETRY_SLACK` (§8.3).
2. **Declarations without constructors** (§1, §2). `Shard`, `HaveBitmap` and `WantIndex` declared
   fields only. The code built `HaveBitmap(g, b)` positionally against a declaration whose first
   fields were `magic` and `version`. All three are now containers built by field name, with
   `MAGIC` and `VERSION` fixed by the type.
3. **Set literals where bitmaps are meant** (§5.1, §5.2). `announce(p, g, {i})` passed a set into
   bitmap arithmetic. The code now passes `bitmap({i})`.
4. **A blocking call** (§7.2). `slot_held[p] = acquire_slot(p); continue` had to wait for a slot.
   `next_to_send` now returns `WAIT`, and the window's functions are written out (§7.1).
5. **Whether a waiting writer keeps its place** when an urgent entry wakes it: it does, and §9 says
   the measured writer lost it. Writing the window out also showed a stall the prose hid: when the
   first writer in line leaves with nothing to send, the next must be woken if a slot is free.
6. **Empty responses** (§4.1). `respond` queued an entry with no asks, answers or prunes. It now
   sends nothing.
7. **A snapshot or a live bitmap** (§4.2). `send_have` passed `mine[g]` itself. It now copies it
   when the HAVE is made.
8. **Which untried announcer to ask** (§6.1). `untried` and `least_recently_tried` were named, not
   defined, and `untried(...) or least_recently_tried(...)` failed on a peer id that reads as false.
   Both are written out: the earliest announcer not asked yet, else the one asked longest ago. §9
   notes the measured order, by peer id.
9. **How long the check takes** (§4.2, §8.1). `start` now runs a task for as long as it takes, and
   the document says it does not fix a decode's duration.

With these, the toy's 60-node smoke cell printed the same results as before, down to the number of
events processed: the fixes wrote down the choices the toy had made.

A tenth was found on 2026-10-07 by running the custody setting of `seacast.md` (below). It was
fixed in `seacast-lite.md`, since the window is v0.3's:

10. **The line of writers stalled while slots were free** (§7.1). A writer that took a slot did not
    wake the next writer in line. So when several slots freed at one instant (a holding bitmap
    acknowledging several chunks, several window timeouts), only one chunk went out, and the line
    waited for the next release. Under tier 4, this throttled the source a little without costing
    time. Under 128 column groups from one proposer, the window sat at ten chunks in flight of 1375,
    and the second block barely left the source. `acquire_slot` now wakes the next writer when slots
    remain. The twelve cells were re-recorded. Completion times moved by at most 17 ms either way.
    Copies rose by 0.03 to 0.12 (`cap-wait` 1.64 → 1.66, `dcb20` 3.20 → 3.32, `push` 2.35 → 2.41),
    since chunks that had waited in the line, and were pulled meanwhile, now go out.

## SEACAST (`--doc seacast`)

*This toy runs SEACAST's code, and the Lean twin replays the toy's traces of it (`seacast.md`'s
opening note). Figures below from fewer than ten seeds, a single seed unless stated, are toy checks
of a mechanism, not measurements. Of these, those of runs with a payload (tier 4, variant C) were
recorded before 2026-10-23, under the descriptor's group id as the payload's name. Under the group's
key, their exact values move as any renaming's do ("Checking a change"). Column and row groups are
named as before.*

[`seacast.md`](../seacast.md) is run on top of `seacast-lite.md`. `extract.py` pulls both
documents' blocks. The toy executes v0.3's first, and SEACAST's after them in the same namespace.
So SEACAST redefines what it changes (`on_frame`, `on_chunk`, `forward`, `announce`, the holding
and offer handlers, `on_want`, completion and repair, `publish`, the heartbeat). It keeps what it
says carries over: the ask discipline and `choose_push`, and the window and the writer as its §4.11
and §4.12 adapt them. `node.py` supplies what SEACAST leaves to the environment under its tier 4
setting (its §6.1). That is the payload object type with its parameters, the join tables, the push
relation behind the mesh, and the gossipsub binding of its messages (`seacast-bindings.md` §4). In
that binding, a holding is an IDONTWANT bitmap, an offer is an IHAVE bitmap, and an ask is a
`WantIndex`. Relations are static, as the mesh is for v0.3.

`check.py --doc seacast` runs the fifteen cells against SEACAST's own recording,
`golden-seacast.txt` (`--update` records it, as for v0.3). `check.py --doc seacast --golden
golden.txt` compares SEACAST against `seacast-lite.md`'s cells instead (v0.3's until 2026-10-13,
v0.4's until 2026-10-21, v0.5's until 2026-10-25, v0.7's until 2026-10-26, v0.8's until
2026-11-12, v0.9's since). There, a cell whose digest moved but whose numbers did not is reported
as such. It does not count, since SEACAST iterates the relation in peer order where v0.3 iterates
the mesh set, which reorders same-instant sends. On 2026-10-07, with v0.3's slot window, eleven
cells reproduced v0.3's numbers exactly, and `rr-stripe` differed by 3 ms at the median. With the
window in bytes (`seacast.md` §4.11), the cells differ from v0.3's by at most 7 ms at the median,
15 ms at the tail and 0.04 copies either way. The difference is the writer choosing the entry
before taking room, and control taking none, not the unit.

**v0.4's P4 in SEACAST** (2026-10-21, `seacast.md` §4.7). The source's holding names only the chunks
it has sent. Against v0.4's recording, the twelve cells now sit within 3 ms at the median, 16 ms at
the tail and 0.03 copies, `loss-thin` aside (§4.13's ask window, at 20 Mbps). Without P4, the
medians had been up to 102 ms behind. On the settings, it costs a slow proposer of columns. The
table compares warm medians at 60 nodes, before and after, and gives the median and the range over
several seeds:

| cell | seeds | p50 | p99 | copies |
|---|---|---|---|---|
| custody, 50 Mbps proposer | 7 to 16 | +116 ms (+53 to +164) | +106 ms (−4 to +175) | +0.02 |
| custody, 1 Gbps proposer (`--net bld`) | 7 to 16 | +6 ms (−1 to +7) | +6 ms (−17 to +27) | +0.02 |
| custody with samplers (20 %) | 7 | +64 ms | +104 ms | +0.02 |
| custody, half withheld, 10 % supernodes | 7 | +58 ms | +40 ms | −0.04 |
| rows | 7 to 16 | +98 ms (+4 to +180) | +132 ms (+96 to +157) | +0.01 |
| rows, `hoardm20`, without and with the repair sample | 7 | +107, +111 ms | +182, +155 ms | +0.02, +0.01 |

The cost is the paced holdings themselves. A proposer of 128 column groups sends one holding per
cell to each peer of that column's scope. That is about 37 500 more urgent messages over the run at
seed 7 (210 153 → 247 686). At 52 bytes each, its holdings come to 2.0 MB over the three blocks,
0.68 MB a block. That is about 108 ms of its 50 Mbps uplink, which is the cost. Urgent entries go
first, so its first copies wait longer in its queue (1 179 → 1 225 ms at the median). Its peers,
no longer told it holds every cell, also offer it cells (84 700 → 94 117 offers). With a 1 Gbps
proposer, the holdings cost nothing measurable.

`--merge-holdings on` merges them as v0.4 allows (its §5.1). It is `seacast.md` §6.3's
`MERGE_HOLDINGS`, an option, off by default. A holding of a group the node publishes that is still
in its queue takes the newer chunks, instead of a second holding going out. Merging takes back
little. The table compares P4 against P4 with merging, over seeds 7 to 16, and `--send-buffer 1`
has its own P4 baseline:

| cell | transport | holdings merged | p50 | p99 | copies |
|---|---|---|---|---|---|
| custody, 50 Mbps proposer | writes complete at once | 7.1 % | −10 ms (−18 to −1) | −12 ms (−54 to +7) | 0.00 |
| | `--send-buffer 1` | 17.8 % | −16 ms (−24 to +13) | −18 ms (−55 to 0) | −0.01 |
| custody, 1 Gbps proposer | at once | 68.7 % | −4 ms (−8 to +1) | −2 ms (−14 to +30) | −0.01 |
| | `--send-buffer 1` | 18.5 % | 0 ms (−5 to +3) | −2 ms (−11 to +35) | 0.00 |
| rows | at once | 6.3 % | −4 ms (−44 to +16) | −20 ms (−85 to +30) | 0.00 |
| | `--send-buffer 1` | 11.9 % | −4 ms (−29 to +39) | −19 ms (−83 to +72) | 0.00 |
| rows, liar (`claim20`) | at once | 6.4 % | −8 ms (−38 to +12) | −1 ms | 0.00 |
| | `--send-buffer 1` | 12.1 % | −18 ms (−29 to +9) | −19 ms | 0.00 |

Under `--send-buffer 1`, P4 itself costs less (the custody block +80 ms at the median, the rows
+76 ms), since holdings and chunks take turns on each connection there. A fast proposer merges most
of its holdings, since its writer sends many cells in one instant, but it had nothing to take back.
Under the liar fault, merging leaves 100 (member, row) pairs short against P4's 108 (80 without P4)
with writes at once. Under that fault with `--send-buffer 1`, it leaves 57 against 68 (55). Merging takes back
little because most holdings would leave alone. With writes at once, 59 % of the source's holdings
at seed 7 find no earlier holding of their group still waiting, in its queue or in the transport.
Another 9.6 % follow one made in the same instant, which merging catches. And 31 % follow one still
waiting in the transport, which merging cannot reach there.

In the liar cell (`--fault claim20`), the row members already fail to complete on nine seeds of
ten, and P4 leaves more of them short. Over seeds 7 to 16, 108 (member, row) pairs never completed,
against 80. There were more on seven seeds, as many on two, and fewer on one (not traced). Its
custody completes as before, on every seed but 13, where two custodians stay short either way.
Tables further down that predate 2026-10-21 were recorded without P4.

**v0.5 in SEACAST** (2026-10-21, `seacast.md` §5 and the functions it names in its header). A
refused push or offer is offered with the next write, and parked announcers are asked once more.
The gate is per object type, and the promise starts at the write (a WANT starts none). The table
compares it with SEACAST just before the merge, with P4. It gives warm medians at 60 nodes, and over
several seeds the median and the range:

| cell | seeds | p50 | p99 | copies | (node, group) pairs short |
|---|---|---|---|---|---|
| custody, 50 Mbps proposer | 7 to 16 | −2 ms (−5 to +16) | +3 ms (−61 to +75) | 0.00 | 0 → 0 |
| custody, 1 Gbps proposer (`--net bld`) | 7 to 16 | the same events | | | 0 → 0 |
| rows | 7 to 16 | +8 ms (−35 to +37) | +12 ms (−39 to +45) | 0.00 | 0 → 0 |
| rows, liars (`claim20`) | 7 to 16 | +4 ms (−18 to +24) | −18 ms (−393 to +638), 9 seeds | 0.00 | 110 → 4 |
| custody with samplers (20 %) | 7 | −7 ms | +7 ms | 0.00 | 0 → 0 |
| custody, half withheld, 10 % supernodes | 7 | −3 ms | +2 ms | −0.01 | 0 → 0 |
| rows, `hoardm20`, without and with the repair sample | 7 | +9, +8 ms | +8, +22 ms | −0.01 | 0 → 0 |
| custody, `--merge-holdings on --send-buffer 1` | 7 | 0 ms | −9 ms | 0.00 | 0 → 0 |
| custody, `--promise-mode peer` | 7 | +19 ms | −20 ms | 0.00 | 0 → 0 |
| variant C (`--setting c`) | 7 | +1 ms | +5 ms | 0.00 | 0 → 0 |

In the liar cell, the row members' short pairs fall from 108 to 2, with none on eight seeds. There,
seed 13's p99 is infinite both ways, through its two custodians that stay short either way. In that
cell, the rows' own tail, infinite on every seed before, is finite on eight after, at 2.2 to 8.4 s.
A toy check at seeds 9, 14 and 15 names the cause. With v0.5's last resort switched off (no parked
announcer asked once more), the short pairs are 12, 24 and 18, as before v0.5 (12, 22, 20). With the
candidates limited to the ordered list of the first sixteen announcers, they stay at 0, 1 and 0, as
with all of v0.5. The asks of the last resort delivered 274 and 351 cells at seeds 14 and 15. With
half the columns withheld and supernodes, 107 (peer, group) pairs are parked on a broken promise
against 283. Custody with `--loss-data 10` leaves 149 (node, group) pairs short over three blocks,
against 150 before the merge. The loss refuses a chunk on a link every time, which the custody
setting does not get around either way (not traced).

Every `--doc seacast` run ends with the **invariants report** (`invariants.py`; `--no-invariants`
skips it). It checks the invariants `seacast.md` §6.2 asks of every setting, on the links and the
nodes' state, without scheduling anything, so the digest is unchanged. It reports:
- chunks pushed outside the receiver's interest (I3: must be none);
- offers for indices the receiver does not want (waste, counted);
- eager pushes of one chunk by one node above its budget (R_NODE for a forwarding node, R for a
  source: must be none);
- repair copies;
- the upload per message by bandwidth class, in units of the node's own interest, with the duty
  spread (max over median);
- the source's upload in copies of the message;
- and whether every node completed its interest.

The other two of the invariants `seacast.md` §6.2 lists are a claim whose probe goes unanswered and
a cell filling both of its groups. They are checked under the row setting, where deferral and
cross-fill exist. Three lines on the queues follow. They give how long each class of entry waited
from being queued to being handed to the link, how long each took on the link, and what the asks
experienced. The classes are urgent control, asks, offers, answers, the source's answers of chunks
it held from the start, pushes, the source's first copies, and repair. For the asks, the lines give
the time from a chunk's first ask to its arrival from anyone, whether the asked peer or another
delivered it first, the (peer, group) pairs parked on a broken promise, and the chunks that arrived
at a node already holding them, by class.

`--setting c` (with `--doc seacast`) is variant C as a setting of the same document. It has a
colour per index (`M = N`) and a mesh per colour, built on the same connections. So each chunk's
pushers are its own colour's mesh, and a node's holdings go to every peer that may push it
something. The toy's indications on the 60-node check cell (degree 30, three payloads, seed 7)
follow. They are not measurements:

| setting | net | warm p50 | warm p99 | copies |
|---|---|---|---|---|
| t4 | home | 493 ms | 577 ms | 2.43 |
| c | home | 424 ms | 519 ms | 3.27 |
| t4 | dcb20 | 246 ms | 349 ms | 3.31 |
| c | dcb20 | 242 ms | 292 ms | 4.79 |

With v0.3's slot window, the same cells gave t4 491 / 570 ms / 2.41 and 247 / 353 / 3.32, and c
426 / 528 / 3.30 and 242 / 294 / 4.85. The payload's chunks are the slot's size, so the unit does
not move them.

The direction is the harness's: a faster tail, and more bytes and control. The sizes are the
toy's. The per-colour heartbeat gossip of variant C is not modelled: a peer in any colour's mesh
counts as related, so the heartbeat has nobody to gossip to.

`--setting custody` (with `--doc seacast`) is the PeerDAS custody row of `seacast.md` §6.2. It has
these parts:
- a block of `--blobs` blobs (32), published as 128 column groups whose header is a
  descriptor-shaped object with the blob count as N and K = N (no code within a column,
  `sim.publish_block`);
- a derived interest of `--cgc` columns (8) per node, from das-core's `get_custody_groups` over the
  toy's peer ids;
- duty FORWARD, and `ANNOUNCE_EXTRA = ALL_JOINED`;
- repair only through supernodes (`--supernodes`, below);
- cells of 2048 + 48 bytes, with a stub verifier.

Node 1 is the proposer and holds every column. The connection graph is the random regular graph
plus the edges subnet peer search would add. Each node keeps `--floor` (6) custodian peers for every
column it custodies, or all there are, and the proposer keeps `--source-floor` (2) for every column.
The push relation of a column is a gossipsub mesh built on its custodians' subgraph
(`scenario.custody_topology`). The proposer's relation is its custodian links per column. A node's
completion is the last of its custody columns to complete, and copies are in units of its own
custody's chunks. Executing this setting found the window stall (item 10 above). It also found that
card 12's projection assumes a code (`seacast.md` §4.9). The table gives the indications, from one
seed, with the invariants holding (nothing pushed outside interest, no push above budget, every
custodian complete):

| nodes | degree | proposer | custodians per column | warm p50 | warm p99 | copies of own custody | other nodes' upload per block | proposer upload |
|---|---|---|---|---|---|---|---|---|
| 60 | 30 | 1 Gbps | about 4 | 347 ms | 456 ms | 2.14 | median 1.27 | 2.6 blocks |
| 60 | 30 | 50 Mbps | about 4 | 2 220 ms | 2 479 ms | 1.82 | median 1.24 | 1.6 blocks |
| 500 | 70 | 1 Gbps | about 31 | 531 ms | 697 ms | 1.84 | median 1.05, max 4.1 | 4.4 blocks |

The proposer's upload counts its first copies (two per cell) and the asks it answers. A 1 Gbps
proposer among custodians that pull serves about as much again as it pushes. These are the numbers
with the window in bytes (`seacast.md` §4.11) and a source's own chunks first (§4.12). With v0.3's
slot window, the same cells gave 777 / 963 ms and 1.90 copies, 9 173 / 9 475 ms and 1.75, and
1 011 / 1 207 ms and 1.78. A cell is a sixth of a payload chunk, so the slot window admitted a
sixth of the bytes per round trip. It held the 50 Mbps proposer to about 10 Mbps, and the 1 Gbps
one to about a fifth of its uplink. A 9 MB block at 50 Mbps needs about 2 s, and it now takes 2.2.
The byte window costs a few hundredths of a copy in duplicates, since more pushes complete before a
holding can cancel them. The source rule moves the 50 Mbps row from 2 444 / 2 907 ms, 1.88 copies
and 1.9 blocks under v0.3's order of the queue (`--answers-first v03`). It moves the 500-node row's
tail from 680 ms at this seed. Over seeds 7 to 9, that tail moves between 5 ms sooner and 17 ms
later.

At 500 nodes, most cells arrive by pull: under the slot window, there were 221 000 answers against
115 000 eager pushes, for 128 000 cells needed. Control is 0.4 copies of a node's custody, which is
where the announce width `[D5]` and the push budget act.

`--samplers PCT` (with `--setting custody`) turns that share of the nodes into samplers, the
FullDAS sampling row of `seacast.md` §6.2. A sampler has interest `DECLARED` and duty `NONE`, no
custody, no place in any column's mesh and no top-up edges. So a sampler reaches a column only
through the custodians among its random peers. At block arrival, each sampler draws `--samples` (8)
cells of the block at random. It declares each to one link whose interest includes it, as §4.10
says. The WANT is a standing request, answered when the custodian holds the cell, with no promise
timer. After `--sample-retry` (2 s), an unanswered sample is declared to another link, and the
first is parked.

A sample that no link can serve is counted as unreachable and dropped from the sampler's interest
(`unreachable`, the application's decision in the document). No link can serve it when no link
custodies its column, or when every one that does was parked. The sampler then confirms nothing for
that block. The `samples` line counts a sampler as complete only once every cell it declared
arrived. So its `missing` is the samplers that did not confirm, and the time over the samples that
arrived follows on the same line. The `sampling` line gives the samplers, the samples declared and
unreachable, and the custodians' serving load towards samplers. The table gives indications on the
60-node cell (12 samplers), from one seed. They were recorded before 2026-10-23, when the `samples`
line still left out the samples given up. The table's "samples missing" counts samples, and its
times are over the samples that arrived:

| cell | custodians p50 / p99 | samples p50 / p99 | samples missing | unreachable | chunks to samplers per custodian |
|---|---|---|---|---|---|
| 1 Gbps proposer | 334 / 433 ms | 277 / 440 ms | 0 of 167 | 25 of 192 | median 3, max 6 |
| the same, 30 % withholding custodians (`--fault wh30`) | 336 ms / never (one withholder whose three pushers all withhold) | 2 090 / 4 016 ms | 0 of 149 | 43 of 192 | median 2, max 6 |
| 500 nodes, degree 70, 100 samplers, 1 Gbps proposer, slot window | 1 014 / 1 216 ms | 918 / 1 146 ms | 0 of 1 553 | 47 of 1 600 | median 3, max 11 |

The first two rows are with the window in bytes (`seacast.md` §4.11). With v0.3's slot window, they
gave 752 / 910 and 750 / 828 ms, and 809 / 1 482 and 798 / 4 197 ms. Under withholders, a
sampler's completion is the retry. With eight samples each and 30 % of custodians withholding,
nearly every sampler declares at least one sample to a withholder first. It waits the 2 s before
declaring it again, so the median of sampler completion is the retry delay, not the custodians'
speed. The 4 s tail is two retries.

A sample completes when its custodian receives that cell, so samples finish a little before the
custodians' columns do. Under withholders, the retry path shows. A sample declared to a custodian
that never answers is declared again after 2 s to another link, and twice when the second withholds
too (the 4 s tail). A sample whose every custodian link was parked becomes unreachable, which is
the rise from 25 to 43. The unreachable samples of the honest cells are the connection graph's. A
column is custodied by none of a sampler's peers 14 % of the time at degree 30, and about 3 % at
degree 70 when a fifth of those peers are samplers themselves.

Counted the current way (2026-10-23), in runs of 60 nodes, degree 30, 12 samplers and a 1 Gbps
proposer with `--net bld`, at seed 7, a sampler with a sample given up confirms nothing, and at
degree 30 that is most of them. In the honest cell, 7, 7 and 5 of the 12 samplers do not confirm in
its three blocks, with 35 of 288 samples unreachable. With 14 % of columns custodied by none of a
sampler's peers, 1 − 0.86⁸ ≈ 70 % of samplers would hold at least one such sample. Under 30 %
withholders, 8, 8 and 7 do not confirm (63 unreachable). With half the columns withheld and no
supernodes (`--withhold 64`, two blocks), 12 and 11 of the 12 do not confirm (105 of 192 samples
unreachable). The line had read 200 ms at the median there, and nobody missing. The runs' event
digests are those of the earlier report: only the counting changed. The document leaves to the
application (§4.10) what a sampler does with a sample no link can serve: a verdict of unavailable,
or another round through other peers.

**A sampler's reach** (`seacast.md` `[D12]`: the coverage floor of §1.3, routed sample requests and
LiteDAS's two phases in §4.10). `--sample-cover T` builds the floor with the graph. Each sampler
adds sampling-only links, the custodian covering the most columns still short first, until every
column has T custodians among its links. They are counted by distinct links. A node of high custody
(more than `--cgc` columns, the proposer included) counts for at most `--cover-high` (1) of the
columns. The floor's draws are its own, after the meshes, so that the graph and the meshes are those
of a run without it. The proposer counts where it already is a link, and is never added (proposers
rotate). `--route on|off` (on) lets a sample that no link serves go as a routed request to a link
with duty `FORWARD`. That link passes it one step on (§4.5), and the request is passed on for at
most `--route-hops` (1) steps. With `off`, a link that only forwards is no candidate (`route_next`
gives none), so a sample's hunt ends once no link that serves it is left to ask. `--sample-retry2`
(0.5 s), `--sample-outstanding` (4) and `--forward-limit` (none) are the second phase's wait per
peer, its cap on asks in flight per block and the forwarders' limit. That cap is the node's. It
counts the asks across the block's sampled types, and it is at least 1. A sampler asks a peer for at
most one sample of a block, and it asks a peer of high custody directly only in the second phase.
The `reach` line gives:
- the floor's links per sampler;
- how each sample first arrived;
- the asks per sample;
- the routed requests passed on per node;
- the most samples of a block one peer was asked for by one sampler;
- and how many were asked of the block's source.

How a sample arrived is read from the sampler's asks for it (`report_reach` in invariants.py). It
is "routed" if the deliverer's first ask was a routed request, "first phase" if that ask was the
sample's first, "second phase" if a later one, and "unasked" if the deliverer was never asked. The
label follows the order of the asks, not the phase. So a sample first asked in the second phase,
having had no peer to declare it to in the first, counts as "first phase". A forwarder's routed
requests are counted when it hands them to its queue. A sample nobody delivered is missing (the
document no longer gives one up). Missing samples are counted per sample, not per sampler and
group. They are reported on a line of their own, not as a completion violation, which stays the
custodians' invariant.

The known answers of 2026-10-23 ran 60 nodes, degree 30, 12 samplers and `--net bld`, at seed 7.
Without samplers, the custody and row cells' digests are those from before the change, and both
`check.py` runs pass. With the samplers, no peer is asked for more than one of a sampler's samples
in a block, in every cell. With neither the floor nor routed requests, 9, 9 and 8 of the 12 do not
confirm. The causes are the 35 samples that no link serves, and those whose only serving links had
been asked for another of the sampler's samples. Still with neither, but when a peer could be asked
again, 7, 7 and 5 did not confirm. With routed requests alone, every sampler confirms (71 samples
routed, the source asked for none). With the floor alone (two covers), 7 of the 36 do not confirm,
since seven of the 128 columns are custodied by nobody but the proposer at 60 nodes, and the floor
never adds it. With both, every sampler confirms. Then 14 samples are routed, the source is asked
for none, and the samples' p50 and p99 are 292 and 376 ms, against the custodians' 339 and 437. With
half the columns withheld, 12 and 11 of 12 do not confirm under every combination. There, the hunt
is bounded by one sample per peer: 1.3 to 1.7 asks per sample without routed requests, 3.0 with
them, and 5.2 with the floor as well. With `--route-hops 2`, one request took a second step, and its
sample came at 468 ms, where it had waited for the second phase.

At 500 nodes, the floor of one cover added 0 / 0 / 2 / 3 / 5 links per sampler at degree 70 (min,
p10, median, p90, max; mean 1.8), and 0 / 12 / 13 / 15 / 18 (mean 13.0) at degree 16. That count is
of the graph only, over seeds 7 to 16, with high custody counted in full (the earlier rule). Under
the same conditions, `sampler_graph.py a`, with its own greedy cover, counts 0 / 0 / 2 / 3 / 6 and 0
/ 12 / 13 / 15 / 17. Before one sample per peer, the proposer was asked for 28 of the 288 samples in
the honest cell with both, up to 5 of one sampler's 8. With 30 % withholders, both (one cover) and
seed 8, every sample arrived, at a median of 2.7 to 3.7 s and a 99th percentile up to 7.7 s. When a
peer could be asked again, these were 2.2 to 2.7 s and 4.9 s.

The document's graph figures for `[D12]` (§1.3, §4.10, the `SAMPLE_COVER` and `ROUTE_FLOOR` rows of
§6.3, §8) come from two scripts. Both build the toy's networks and run no events, at 500 nodes with
a fifth samplers, over seeds 7 to 16:
- `python3 sampler_graph.py a|c|e`: the floor's links, routed requests' hops under the routing
  rules, and rows as a second axis (2 to 3 minutes each);
- `python3 sampler_match.py custody 70|16`: eight and sixteen samples matched to distinct serving
  links under each floor, 400 draws per sampler (about a minute).

Both print markdown tables.

The matrix below ran on 2026-10-23, on that day's draft, with `[D12]` as proposed then. It has 60
nodes, degree 30, 12 samplers and `--net bld`, over seeds 7 to 9, with three blocks each, and two
with half withheld. The seed-7 cells' digests equal the local runs'. The matrix gives:
- the samplers that did not confirm, of the sampler-blocks;
- the samples' p50 and p99 over the blocks (inf where most did not confirm);
- the custodians' p50 and p99;
- the samples routed per run;
- the asks per sample.

"Off" is neither the floor nor routed requests. A is the floor of two covers: the draft then
proposed one, and two were decided later. C is routed requests, one step.

| network | off | A | C | A+C | samples p50 / p99, C and A+C | custodians p50 / p99 | routed, C / A+C | asks per sample, off / A / C / A+C |
|---|---|---|---|---|---|---|---|---|
| honest | 76 of 108 | 24 of 108 | 0 | 0 | 321 / 411 and 292 / 406 ms | 327–335 / 439–466 ms | 73 / 18 | 1.00 throughout |
| 30 % withholders (`wh30`) | 99 of 108 | 61 of 108 | 0 | 0 | 2 749 / 4 732 and 2 682 / 4 539 ms | 353–370 / 1 035–1 208 ms, 2 or 3 missing | 119 / 50 | 1.20 / 1.30 / 1.63 / 1.54 |
| half withheld (`--withhold 64`) | 71 of 72 | 70 of 72 | 70 of 72 | 70 of 72 | – | never (276 missing) | 25 / 7 | 1.36 / 1.72 / 3.01 / 5.28 |

With routed requests, every sampler confirmed in every honest and withholding block, and the block's
source was asked for no sample. Without them, one sample per peer leaves a sample nowhere to go once
its serving links were asked for others or withhold. So without them, under 30 % withholders, 99 and
61 of 108 did not confirm. Under withholders, the samplers' median is the first phase's 2 s wait
(`--sample-retry`). The reason is that with eight samples and 30 % withholders, nearly every sampler
declares one sample to a withholder first: all eight escape with probability 0.7⁸ ≈ 6 %. With half
withheld, the one or two sampler blocks that confirm are those whose eight samples all fell in the
published half (2⁻⁸ per sampler and block). There, availability is never confirmed by reaching more
custodians. The floor's 24 and 61 honest and withholding misses at 60 nodes are the columns only the
proposer custodies (above).

The matrix at 500 nodes ran on 2026-10-26, on the draft of 2026-10-23. It has degree 70 and 16, a
fifth of the nodes sampling, `--setting custody --net bld --msgs 2`, seeds 7 to 16, and honest
networks and networks with 30 % withholders. Off is set against A+C with the floor of one cover and
of two. One cover was then the draft's proposal, and two were decided later. The batch's first
cell, the 60-node `r-honest-AC-s7`, printed its digest again. Every A+C cell's floor links equal
those of a build of its graph alone. They add 2 and 8 links per sampler on top of 70, and 13 and 29
on top of 16, as `seacast.md` §6.3 counts.

The table gives, over 2 000 sampler-blocks per row:
- short: samplers that did not confirm;
- the samples' p50 and p99 at one cover and at two, medians over the 20 blocks;
- the custodians' p50 and p99 over the three arms, and their missing summed over the blocks (off,
  one, two);
- samples routed per run;
- asks per sample;
- the data copies per node.

| network | short: off / one / two | samples, one; two | custodians p50 / p99; missing | routed, one / two | asks per sample, off / one / two | data copies, off / one / two |
|---|---|---|---|---|---|---|
| degree 70, honest | 461 / 0 / 0 | 482 / 648; 486 / 660 ms | 520–522 / 666–678 ms; none | 16 / 2 | 1.00 throughout | 1.34 / 1.35 / 1.35 |
| degree 70, `wh30` | 1 103 / 0 / 0 | 2 604 / 5 638; 2 528 / 5 054 ms | 939–946 / 1 390–1 419 ms; 26 / 26 / 26 | 136 / 79 | 1.34 / 1.50 / 1.47 | 1.23 / 1.24 / 1.25 |
| degree 16, honest | 1 994 / 0 / 0 | 520 / 2 197; 502 / 679 ms | 544–546 / 694–702 ms; none | 140 / 7 | 1.00 throughout | 1.25 / 1.35 / 1.35 |
| degree 16, `wh30` | 1 999 / 7 / 0 | 2 856 / 6 116; 2 667 / 6 004 ms | 945–954 / 1 386–1 412 ms; 39 / 43 / 49 | 470 / 179 | 1.08 / 1.65 / 1.54 | 1.12 / 1.24 / 1.24 |

**Two covers.** Every sampler confirmed in every block, and the block's source was asked for no
sample (off asked it for 6 to 16 a run).

**One cover.**
- At 70 links it did as well as two.
- At 16 it cost the tail. Honest, the samples' p99 rose to 2.2 s against 0.7 s, above 2 s in 16 of
  the 20 blocks: a few samples a block are asked again after the first phase's 2 s wait. The most
  asks of one sample is 2 or 3 in every run, against 1 or 2 with two covers. A trace of seed 7
  names them. In all seven slow samples, the sampler's only serving link was taken by another of
  its samples. The sample went routed through a forwarding link drawn at random, which had no link
  serving the column and dropped it silently. The second routed request delivered it after the
  wait. 7 of 132 routed first asks found no route. No custodian was slow.
- Under withholders, at 16 links, 7 sampler-blocks in five of the ten seeds did not confirm (10
  samples never delivered, one sample asked up to 19 times). In seed 12's trace, the two samples
  never delivered belong to the two samplers of 100 with the most withholders among their links
  (53 % and 52 %, median 30 %). Their hunts ended with no fresh link left.

**The custodians** were not slowed: within 30 ms of off. Their missing at degree 16 under
withholders differ only in two seeds, in opposite directions:
- seed 7: 6 off, 29 with two covers;
- seed 15: 27 off, 14 with two covers.

**The data copies** rise by 0.10 at 16 links and 0.01 at 70. These are the samples that now
arrive. Each node's bytes count against its own interest, and a sampler's interest is its eight
sampled cells. So each sample that arrives adds 1/8 to its sampler's ratio, and samplers are a fifth
of the nodes. At 16 links, (1 600 − 806) / 1 600 × 1/5 = 0.099. The custodians' own data barely
move.

**Under withholders,** the samplers' median is again the first phase's 2 s wait.

`--setting rows` is the RowDAS row of `seacast.md` §6.2 on top of custody (EIP-8371 as the
pinned draft reads). It sets these:
- A second object type, the row, has N = 128 cells and K = 64. Every cell is index b of column c
  and index c of row b, so one arrival fills both groups (R4).
- Each node has one designated row subnet from its id (`--row-subnets`: 32 by default, against the
  EIP's 128, so that every subnet is active with 32 blobs). Blob rows map to subnets by a draw per
  block.
- Members keep `--floor` fellow members as peers. A gossipsub mesh per subnet carries holdings and
  offers but no pushes (`EAGER` off).
- Members complete at 64 cells and claim nothing.
- `--reconstructors` percent of nodes custody 64 columns and decode their subnet's row at K (phase
  1).
- Any member decodes at `--phase3` seconds from the block plus a jitter, if the row is still short
  in the subnet's view (phase 3).
- Rebuilt cells are pushed to the custodians of their columns and offered to row members.
- A peer's claim defers an armed duty by `--defer-window`, during which one probe ask verifies it
  (R5).
- Row offers are asked only after `--row-delay` (R7).
- A peer serves at most 64 cells of a row (R6).
- Each member keeps `--repair-floor` (1) custodian peers for every column it does not custody
  (`seacast.md` §4.6). These peers are drawn after the meshes, from a generator of the floor's own,
  so that the graph and the meshes are the same with and without them, and these links are in no
  mesh. `--repair-floor 0` leaves a member the links the graph gives it.

`--withhold N` makes the proposer keep the last N columns, so that only reconstruction can fill
them. `--fault claimNN` makes that share of the nodes claim every cell of their row at the first one
and never answer. The report adds the cross-fill check (cells not mirrored in their other group:
must be none) and the rows line. The rows line gives decodes at K and later, duties deferred, claims
verified by the probe, re-arms with the claimant penalised, and the links the repair floor added.
`--col-announce` and `--row-announce` set the columns' and the rows' `ANNOUNCE_EXTRA` (`seacast.md`
`[D5]`): `ALL_JOINED`, the default, `SAMPLE` or `NONE`. A cell is published under its column, and
its message id names that group. So the heartbeat's gossip offers cells under their columns, and so
the rows' `SAMPLE` runs as `NONE` (the same events in the rows cell at seed 7). The table gives
indications at 60 nodes (degree 30, a 1 Gbps proposer, 6 reconstructors), from one seed:

| cell | custodians p50 / p99 | rows at 64 p50 / p99 | decodes at K / later | deferred / verified / re-armed | completion |
|---|---|---|---|---|---|
| honest, 32 subnets | 620 / 1 085 ms | 1 098 / 1 186 ms | 12 / 0 | 25 / 25 / 0 | all |
| half the columns withheld, 16 subnets | 2 408 / 2 740 ms | 1 363 / 1 571 ms | 24 / 71 | 141 / 141 / 0 | all, through the rows, on all thirteen seeds from 7 to 19 (below) |
| the same, 32 subnets | never | 1 223 / 1 260 ms | 12 / 63 | 43 / 43 / 0 | 3 subnets have no member, their 3 rows are never rebuilt, every withheld column stays 3 cells short |
| half withheld, 16 subnets, 20 % liars | 2 957 / 3 873 ms | 1 776 ms / never | 24 / 90 | 137 / 82 / 55 | all but 4 custody groups; the rows of 2 members short of 64 in the first block, of 1 in the second |
| 500 nodes, degree 70, half withheld, 32 subnets, 50 reconstructors | 2 360 / 2 504 ms | 1 219 / 1 302 ms | 100 / 215 | 680 / 680 / 0 | all, through the rows; copies 2.28 of own custody, control 0.72; the proposer served 4.7 copies of the block |

These are the numbers with the window in bytes (`seacast.md` §4.11) and the repair floor (§4.6).
Without the floor, the seed-7 cells gave 632 / 1 095 ms (honest), 2 438 / 2 750 ms (withheld, 16
subnets), 3 101 / 3 315 ms (liars) and 2 368 / 2 505 ms at 500 nodes, with the same completions.
With v0.3's slot window and no floor, the same 60-node cells gave:
- honest: 848 / 2 037 ms, with 37 later decodes and 1 re-arm;
- withheld with 16 subnets: 2 735 / 3 104 ms, with 84 later decodes and 8 re-arms against honest
  claimants;
- the liar cell: 4 541 ms / never, with a second block that lost three rows.

The slot window held a reconstructor's answers behind its burst of rebuilt cells (the re-arms). It
also slowed the column path enough that members' subnet views were still short at the third phase
(the later decodes in the honest cell). With bytes, neither happens, and both blocks of the liar
cell complete but for the few groups the table lists, because the honest members reach 64 before the
liars' broken promises park every peer they have.

At 500 nodes, with about fifteen members per subnet, every custodian of a withheld column completes
through the rows in 2.4 s at the median and 2.5 s at the tail (2.5 and 3.0 under the slot window).
Every one of the 680 claims is verified and none re-armed, and the rows themselves are at 64 in 1.2
s. The cost shows in three places. Control (the rows' holdings and offers) is 0.72 copies of a
node's custody. The proposer's serving load is 4.7 copies of the block, most of it answers to pulls,
since it is the one holder its custodian links can ask for the published half. And there are 215
later decodes for 64 rows: members of one subnet decode in parallel, because the 200 ms jitter is
shorter than a claim's trip plus the probe. The duty spread is 3.8, with a reconstructor uploading
six times its interest. The probe's promise is the deferral window (1 s), not v0.3's 400 ms. The
reason is that under the slot window, a reconstructor's answer to a probe left 450 ms after it was
decided, behind its burst of rebuilt cells. In the liar cell, the probe parks the liars it meets (44
of 50 parked claimants in one block under the slot window), and the re-arms decode the rows the
liars claimed. The rows still missing are the liars' own. The empty subnets of the 32-subnet cell
are the EIP's team-size floor seen at toy scale: 59 members over 32 subnets leave some with none.

**The probe of a claim** (R5, since 2026-11-15; `seacast.md` §4.6). The claimant passes only on its
own copy. The probe's WANT carries `probe`. The toy's binding carries it beside the index
(`wire.FlaggedWant`), as it carries `standing` and `hops`, and charges no bytes for any of them. The
probed index is drawn at random among those lacked. The toy draws that index from a generator of its
own, seeded by the run's seed and the node (`probe-index/<seed>/<node>` in `node.py`), so that the
draw moves no other. The claimant is then drawn from the node's own generator, as before. Five cells
of the row setting ran at 60 nodes, degree 30, with three blocks, over seeds 7 to 9, with
`--send-buffer 0`:
- `--setting rows`;
- `--fault claim20`;
- the same with `--row-subnets 16 --withhold 64`;
- the same with `--fault hoard20` in place of the liars;
- and the liars' withheld cell with `--supernodes 5`.

Over these five cells, no honest or hoarding claimant failed its probe: none of 1 298 verdicts with
the rules of 2026-11-16. Liars passed 3, 1 and 61 times in the three liar cells, where any peer's
copy passed at least 57, 115 and 558 (measured before 2026-11-16). Before the rules of 2026-11-16, 3
of 1 289 honest or hoarding verdicts failed with the claimant's own copy alone. Figures in this
section measured before 2026-11-15 ran with the lowest index, without the mark and the kept WANT,
and with any peer's copy passing the claimant, unless they say otherwise.

The table's rows are seed 7. Over seeds 7 to 19, the withheld 16-subnet cell completes on every seed
with the repair floor. Without it (`--repair-floor 0`), the cell leaves custodians short in five of
the thirteen runs, each for a missing link, traced cell by cell. In four of them (seeds 10, 12, 16
and 18), a withheld column with two custodians missed one or two cells, because the only member that
rebuilt the row was linked to neither custodian. Nothing else brings the cell, for two reasons.
Members stop pulling a row at 64 cells, which the published half gives them before the third phase.
And the deferral on a claim, which cancels a second decode once the first is verified, makes single
rebuilders common. In the fifth (seed 15), a subnet had two members, linked to each other and to no
other member. Each gathered 63 cells of its two rows from the columns' custodians, one short,
because neither was linked to the only custodian of published column 24. So neither row was rebuilt,
and every custodian of a withheld column stayed two cells short. EIP-8371 has a rebuilder give its
cells to the column subnets it is not in through gossipsub's fanout, which reaches connected peers
only. The toy's rebuilders push to the custodians among their links (`REPAIR_TO`). The floor gives
every member one for each column, which serves the row's gathering as much as its repair. The floor
adds 1 to 30 links per run (2 to 8 in the honest cell). On the eight seeds that complete either way,
it moves the median by −54 to +34 ms, the tail by −65 to +129 ms and the copies by at most 0.07,
within the seeds' spread. With the floor, the run at seed 7 found a node that held every cell of a
custody column and never completed it. It had rebuilt the row that supplied the column's last cell,
and `decode_group` filled the column without checking its completion. `seacast.md` §4.6 now checks
it. Without the floor, the fix changes one event in one of the thirteen runs, and no result.

`--supernodes PCT` (custody and rows) makes that share of the nodes custody all 128 columns, on the
datacenter link (`--supernode-link home` for the home one). The supernodes are drawn by a generator
of their own, so that the other draws stay those of a run without them. A supernode keeps every row
group, filled from its columns, with interest declared on no link. It rebuilds a row still short
`--phase2` seconds (1) after the block plus up to `--phase2-jitter` (0.2). This is EIP-8371's second
phase, and under custody alone PeerDAS's reconstruction with a delay (`seacast.md` §4.6). Under
rows, a supernode is also a row reconstructor of its own subnet. A row whose missing cells its
column peers hold waits once, `--defer-window`, before it is rebuilt (`known_across`).
`--repair-budget on` pushes each rebuilt cell to `R_NODE` custodians lacking it and offers it to the
rest. The rows line adds the second phase's decodes, and under custody alone a reconstruction line
counts them. Over seeds 7 to 19 at 60 nodes (degree 30, a 1 Gbps proposer, 6 row reconstructors
where there are rows), with three supernodes, the table gives the medians over the seeds and the
tail's worst seed:

| cell | supernodes | p50 | p99, median / worst | copies of own custody | second-phase decodes of 192 | completion |
|---|---|---|---|---|---|---|
| custody, honest | none | 344 ms | 459 / 512 ms | 2.14 | – | all |
| custody, honest | 3 | 334 ms | 459 / 508 ms | 3.10 | 0 on every seed | all |
| custody, half the columns withheld | none | never | – | – | – | 58 of 59 custodians short (seed 7) |
| custody, half withheld | 3 | 1 196 ms | 1 251 / 1 318 ms | 3.76 | 143 to 167 | all, every seed |
| the same, `--repair-budget on` | 3 | 1 215 ms | 1 304 / 1 400 ms | 3.71 | 149 (median) | all |
| rows, honest | none | 459 ms | 1 143 / 1 390 ms | 2.16 | – | all |
| rows, honest | 3 | 428 ms | 1 674 / 1 846 ms | 2.88 | 0 on every seed | all |
| rows, 16 subnets, half withheld | none | 2 442 ms | 2 709 / 2 816 ms | 2.36 | – | all |
| the same, `--repair-budget on` | none | 2 423 ms | 2 623 / 2 677 ms | 2.19 | – | all |
| rows, 16 subnets, half withheld | 3 | 1 200 ms | 1 756 / 1 922 ms | 3.33 | 131 to 153 | all |
| the same, `--repair-budget on` | 3 | 1 263 ms | 2 002 / 2 123 ms | 3.18 | 138 (median) | all |
| rows, 32 subnets, half withheld | none | never | – | – | – | 3 subnets without members (seed 7) |
| rows, 32 subnets, half withheld | 3 | 1 202 ms | 1 833 / 1 948 ms | 3.32 | 144 to 165 | all, every seed |
| the same, `--repair-budget on` | 3 | 1 257 ms | 2 041 / 2 188 ms | 3.15 | 150 (median) | all |

The no-supernode 16-subnet row is the repair floor's thirteen runs above, which the new code
reproduces event for event (every cell without supernodes keeps its digest at seed 7). The second
phase recovers what nothing else could, and halves the withheld cells' time. In the honest cells, no
supernode rebuilds a row, which is what `known_across` is for. Before it, three supernodes on home
links, still receiving their 128 columns at the second phase's timer, rebuilt 186 rows of the honest
row cell at seed 7 and took its tail from 1.09 to 1.49 s. With it, still on home links, they rebuild
139 rows of the honest custody cell at seed 7 and hold its median at 584 ms. The reason is that a
supernode on a home downlink is still receiving its columns at the timer and after the one wait (the
cell's tail is 1.8 s). That is why a supernode is on the datacenter link by default.

The cost is bytes, in every cell with supernodes. Where the cell completes without them, they cost
0.7 to 1.0 copies more per node, mostly duplicate pushes (87 000 against 22 000 in the honest
custody cell at the median). In the honest row cell, they also cost half a second of tail. The
duplicates are the fast class's: a supernode on a datacenter link is in card 17's fast class, and
pushes each chunk it receives to six peers (`R_FAST`), into columns of about ten custodians at this
scale. `--without 17` turns the fast class off, and leaves these cells without supernodes as they
were, to the millisecond and the count at seeds 7 to 9. With the fast class off, over seeds 7 to 19
and with supernodes, the cells give the figures below. Each bracket gives the same cell with the
fast class and, for the honest cells, then without supernodes:
- the honest custody cell: 365 / 532 ms and 1.93 copies (334 / 459 ms and 3.10; 344 / 459 ms and
  2.14);
- the honest row cell: 467 / 1 133 ms and 2.22 copies (428 / 1 674 ms and 2.88; 459 / 1 143 ms and
  2.16);
- the withheld custody cell: 1 198 / 1 247 ms and 2.60 copies (1 196 / 1 251 ms and 3.76);
- the withheld row cell with 16 subnets: 1 203 / 1 642 ms and 2.76 copies (1 200 / 1 756 and 3.33);
- the withheld row cell with 32 subnets: 1 192 / 1 685 ms and 2.66 copies (1 202 / 1 833 and 3.32).

The repair budget pays where members on home links rebuild, and loses tail where datacenter
supernodes do. With the fast class off, it saves 0.41 copies in the 16-subnet cell for 0.1 s at
seeds 7 to 9 (1 305 / 1 728 ms and 2.37 copies, `seacast.md` §4.6 and §6.3).

`--promise` sets v0.3's promise (0.4 s). The asks line now matches an answer to an ask on either
axis. A row ask is answered with a column chunk, and the earlier report counted every row ask as
never delivered. Two lines were added to find where the row cells' parks came from. One gives the
asks the asked node left unanswered, by reason (none in the honest and withheld row cells or the
custody cell at seed 7). The other gives the broken promises, with how much later the asked node's
answer came. In the honest row cell at seeds 7 to 9, the 400 ms promise broke 3 321 to 4 204 times
and parked 804 to 1 039 (peer, group) pairs. At seed 7, 3 522 of the 3 580 broken promises were
column asks the asked node answered later: 448 ms after the ask at the median and 824 ms at the 99th
percentile, behind the rows' pulls on its uplink. With `--promise 0.8`, the promise in the honest
row cell broke 1 to 3 times and parked as many pairs, and the withheld 16-subnet cell parked none,
where it had parked 41 to 127. With the longer promise, the honest row cell's medians moved by at
most 3 ms, its copies not at all and its tails by at most 20 ms. That is because the asker moves on
after `IWANT_WINDOW` either way, and the promise decides only whom it parks (`seacast.md` §6.3,
`PROMISE`, for later study).

Whom rebuilt cells go to was explored on 2026-10-08. Supernodes keep every row, so a rebuilder's
push into a column reaches them too. With several rebuilders, the pushes cross in flight, so that at
500 nodes (seed 7), 88 % of the rebuilt cells pushed in the withheld custody cell arrived as
duplicates. That is the whole of that cell's extra cost over the honest one (3.76 against 2.83
copies). These options change how rebuilt cells are sent:
- `--repair-keepers offer` leaves the nodes that keep every row out of the pushes, and offers them
  the cells;
- `skip` leaves them out entirely;
- `--repair-push offer` offers every rebuilt cell instead of pushing it, as a row's are
  (`--keeper-claims ignore` makes a supernode's second phase ignore claims, kept for the
  measurement).

Over seeds 7 to 19 at 60 nodes with three supernodes, the table gives the medians, as p50 / p99 and
copies of own custody:

| cell | pushed (`seacast.md`) | keepers offered | keepers skipped | all offered |
|---|---|---|---|---|
| custody, half withheld | 1 196 / 1 251 ms, 3.76 | 1 195 / 1 290 ms, 3.43 | 1 199 / 2 309 ms, 3.38 | 1 264 / 1 386 ms, 3.04 |
| rows, 16 subnets, half withheld | 1 203 / 1 767 ms, 3.34 | 1 185 / 1 647 ms, 3.16 | 1 194 / 1 693 ms, 3.16 | 1 313 / 1 782 ms, 2.80 |
| rows, 32 subnets, half withheld | 1 208 / 1 811 ms, 3.34 | 1 201 / 1 718 ms, 3.17 | 1 204 / 1 910 ms, 3.16 | 1 304 / 1 756 ms, 2.70 |
| rows, honest | 428 / 1 674 ms, 2.88 | 433 / 1 705 ms, 2.87 | 417 / 1 654 ms, 2.87 | 436 / 1 674 ms, 2.81 |

The honest custody cell rebuilds nothing and is unchanged (334 / 459 ms, 3.10). Offering to the
keepers saves 0.17 to 0.33 copies at no cost in time. Offering everything saves the most bytes, and
costs 60 to 110 ms at the median. Skipping the keepers saves as much as offering to them. But a
skipped supernode in the custody cell gets its missing cells only from its own rebuild, after it has
waited out a deferral on the claims it heard, which is the 2.3 s tail. None of these is in
`seacast.md`, whose §4.6 keeps the push (options).

R5's verdict is the rule of `seacast.md` §4.6, "The verdict, by what the node can see". Draft 1
ended a deferred duty when the probed cell arrived. When the explorations above stopped pushing to
supernodes, supernodes deferred on a claim that came in an acknowledgement, received the probed
cell, and ended one cell short of a column. The rule now has two parts. A row member ends its duty
on a verified claim, as in draft 1. A node that keeps the row on no link (a supernode's rows of
other subnets, every row under custody alone) goes by the cells it holds.

A first version counted a verified claim only from a peer that pushes the row to the node. With it,
members decoded 31 rows per run against draft 1's 9 with 16 subnets, and 38 against 16 with 32 (the
medians over seeds 7 to 19), for no change in time or bytes. The reason, traced in three runs, is
that the claimants were supernodes rebuilding in the second phase, whose claims reach a member only
in the acknowledgement of a column chunk. A second version told a member by a non-empty suppression
scope. With it, members decoded 9 (16 subnets) and 20 (32 subnets) per run, because with 32 subnets,
members with no peer pushing the row to them counted as keeping the row on no link. The rule now
tells a member by the family it takes part in (`wants_family`, its own subnet's row), and members
decode 9 and 16, as in draft 1. With the member check below:
- the row cells with supernodes (honest, and withheld with 16 and with 32 subnets) and the withheld
  custody cell with 20 % hoarders are event for event draft 1's on all 13 seeds;
- the row cells with supernodes and hoarders are event for event draft 1's on 48 of 52 seed-cells;
- every cell without supernodes is unchanged by the new wording;
- the liar cell with supernodes changes on six seeds, and its few short pairs change with them.

The liar cell ran over seeds 7 to 19 (`--fault claim20`, 16 subnets, half withheld). Without
supernodes, it leaves 797 to 1 058 (node, column) pairs short on five of the thirteen seeds, with
and without the rule. On seeds 9, 14, 15 and 17, a published column's custodians are all liars,
which never answer. On those seeds, with exactly half the columns published, a row needs every
published one, so no row reaches 64 cells anywhere. On seed 18, one subnet's members are all liars,
so its rows are never rebuilt. The seed-7 row of the first table is one of the eight seeds without
such a failure (its few short groups aside). With three supernodes, every custodian completes on
every seed, and 1 to 7 (node, row) pairs stay short of 64 cells on twelve of the thirteen, with and
without the rule. On seeds 7 and 8, the first of them is a liar's own row, as in the first table
(the others not checked). The cell's median is bimodal by seed, near 1.4 s or near 2.1 s, and a seed
changes mode with small changes in the code. So the cell's median over seeds moves by half a second
between versions that differ in nothing the liars touch.

`--fault hoard<pct>` is the claimant the probe cannot catch. It is a node that does the following:
- it rebuilds and claims as the document says;
- it pushes none of its rebuilt cells;
- it drops a standing WANT for one;
- it answers an ask for one only once per peer and group, and only when it is the frame's one ask
  on that group, which is what a probe looks like;
- it forwards what it receives.

The hoarders line counts them by role, the rows they rebuilt, and the asks for their rebuilt cells
answered (the probes) and refused.

The member check (`seacast.md` §4.6, decided 2026-10-09, on by default, and removed by
`--member-check off`) ends a member's duty on its own subnet's row on a verified claim only if the
row's cells in the member's custody columns are held. Those are the cells an honest claimant's
repair brings it. Otherwise, the member goes by the cells it holds and rebuilds. Over seeds 7 to 19
at 60 nodes with half the columns withheld, the table gives the medians (p50 / p99) where every seed
completes:

| cell | hoarders | draft 1 | R5's second wording, no check | `seacast.md` (the check, R5's wording fixed) |
|---|---|---|---|---|
| rows, 16 subnets, 3 supernodes | 20 % | 1 215 / 1 816 ms, all | 1 215 / 1 796 ms, all | 1 215 / 1 816 ms, all; draft 1's events on 12 of 13 seeds |
| | 50 % | short on seed 14 | short on seed 14 | short on seed 14 |
| rows, 32 subnets, 3 supernodes | 20 % | 1 207 / 1 836 ms, all | 1 216 / 1 822 ms, all | 1 207 / 1 836 ms, all; draft 1's events on every seed |
| | 50 % | short on seed 14 | short on seed 14 | short on seed 14 |
| rows, 16 subnets, no supernodes | 20 % | short on every seed (371 to 810 pairs) | the same | short on seeds 14, 17, 18; 3 254 / 3 438 ms, 2.33 copies |
| | 50 % | short on every seed | the same | short on 10 of 13 seeds |
| custody, 3 supernodes | 20 % | 1 216 / 1 271 ms, all | the same | the same (no row subnets) |
| | 50 % | 1 255 / 1 327 ms, all | the same | the same |

Without the fault, the check never fires and changes no event in any of the five cells run (rows
honest, with and without supernodes; withheld with 16 and 32 subnets; withheld with 16 and none),
and with the check off, under R5's second wording, the toy reproduced the runs before the check
event for event (three cells over the 13 seeds). The table's last column is the current text. Fixing
R5's wording changed no cell without supernodes, so the figures below hold for it.

Where an honest supernode keeps a row, its second phase repairs what a hoarder withholds, under
draft 1 as under the current rule: in three traced runs, no supernode ended its duty on a verified
claim, and the check never fired there. Without supernodes, a hoarder's verified claim ends the
duties of its subnet's honest members, and nobody else keeps the row: at seed 7, the four short rows
were all of subnet 13, rebuilt only by a hoarding row reconstructor to which 15 duties had deferred.
The check rescues every seed on which each subnet has an honest member, and none on which one has
none: seeds 14, 17 and 18 at 20 % (one subnet each), and at 50 % the ten seeds with one to four such
subnets. On seed 14 at 50 %, the three supernodes are hoarders too. The rescued runs are slower
(3.25 s against 2.44 s without hoarders, the rebuilds coming at the third phase plus a deferral) and
no dearer (2.33 copies against 2.36), since hoarders repair nothing.

In the liar cell without supernodes, the check fires 1 to 3 times per run on 5 of 13 seeds. Each
time (traced at seeds 8, 11 and 12), it fires on a liar's claim that passed the probe because
another peer brought the probed cell (measured when such a copy also passed the claimant, before
2026-11-15). The member then rebuilds instead of trusting it. The check moved the few pairs short in
that cell on those three seeds by one or two (4 to 5, 0 to 1, 3 to 5). In the three traces, every
short pair, with and without the check, is a liar's own row, which the toy's liars never rebuild.
In the liar cell with supernodes, the check never fires.

`--fault hoardm<pct>` is a hoarder that pushes to each member of the row's subnet among its peers
the row's cells of that member's custody columns, and nobody else anything. So every member check
passes, and the columns no member keeps stay short. `--repair-sample S1:L1,S2:L2` (`seacast.md`
§4.6, "Sampling the repair", an option) samples the repair after a verified claim and a passed
member check, in these steps:
- the member asks for `S1` cells of the row it lacks, each asked of a custodian of its column that
  is not a claimant;
- it judges them `--sample-wait` (0.5 s) later, and the sample passes with at most `L1` missing;
- else the sample is extended to `S2` and judged again, and the member rebuilds the row with more
  than `L2` missing.

The repair sample line counts the cells asked and the verdicts by step. The table's runs are over
seeds 7 to 19 at 60 nodes, with half the columns withheld, 16 subnets and the member check on
throughout. It gives the seeds short, p50 and p99 (where every seed completes), and the sample cells
asked per run (median):

| cell | supernodes | member check alone | `3:1,6:2` | `4:0,8:1` | `6:0,12:1` |
|---|---|---|---|---|---|
| no fault | none | 0 / 2 442 / 2 709 ms / – | 0 / 2 436 / 2 726 / 399 | 0 / 2 437 / 2 729 / 532 | 0 / 2 434 / 2 725 / 786 |
| | 3 | 0 / 1 200 / 1 756 / – | 0 / 1 202 / 1 794 / 155 | 0 / 1 199 / 1 744 / 199 | 0 / 1 203 / 1 793 / 262 |
| hoard20 | none | 3 / 3 254 / 3 438 / – | 3 / 3 228 / 3 443 / 351 | 3 / 3 224 / 3 412 / 472 | 3 / 3 239 / 3 433 / 726 |
| | 3 | 0 / 1 215 / 1 816 / – | 0 / 1 223 / 1 760 / 163 | 0 / 1 206 / 1 803 / 208 | 0 / 1 217 / 1 833 / 259 |
| hoardm20 | none | 13 / – | 5 / 4 231 / 4 395 / 441 | 3 / 4 184 / 4 326 / 576 | 3 / 4 198 / 4 370 / 864 |
| | 3 | 0 / 1 211 / 1 809 / – | 0 / 1 223 / 1 891 / 179 | 0 / 1 214 / 1 802 / 224 | 0 / 1 217 / 1 778 / 331 |
| claim20 | none | 13 (5 large) / – | 12 / – / 258 | 12 / – / 456 | 12 / – / 690 |
| | 3 | 12 / – / – | 12 / – / 212 | 11 / – / 382 | 12 / – / 579 |

The member check alone reproduces the runs before the sample event for event in the six cells they
share. No sample failed without a fault in any form, and the copies moved by at most 0.02. Against
`hoardm20` without supernodes, the strict forms leave short only seeds 14, 17 and 18, where a subnet
has no honest member. In that cell's run traced at seed 7 (`4:0,8:1`), all 14 failed samples were on
hoarders' claims, and all 112 verdicts on honest claimants passed. In that cell, `3:1,6:2` passes
partial repairs: at seed 7, the one honest member of subnet 13 got 4 of 6 cells, which the hoarding
members' own pushes had brought into some columns. With `hoard20`, the member check catches the
claimant before the sample is asked. In the liar cells, a sample cell asked of a liar, which answers
no ask, is lost: at `4:0,8:1`, 18 of 41 verdicts on honest claimants failed at seed 7, and 46 of 48
at seed 8 with supernodes, where a liar is a supernode and custodian of every column. In the liar
cells' strict forms, members rebuilt 21 to 26 more rows per run.

`--repair-reask on` (`REPAIR_REASK`) re-asks each sample cell still missing when a step is judged,
of another custodian of its column. It does so with the extension, and at the last step in one more
wait. The repair sample line adds the re-asks. Over the same seeds and cells, the table gives the
runs with re-ask, as failed samples per run (median) and member decodes per run:

| cell | supernodes | `3:1,6:2` | `4:0,8:1` | `6:0,12:1` |
|---|---|---|---|---|
| claim20 | none | 1 → 0; 79 → 76 | 15 → 0; 101 → 74 | 20 → 0; 101 → 79 |
| | 3 | 3 → 0; 47 → 43 | 17 → 0; 67 → 46 | 27 → 0; 71 → 47 |

With the member check alone, the liar cells decode 80 and 45 rows per run. Where no sample cell was
lost (no fault, and `hoard20`, which the member check catches first), re-ask changes no event.
Against `hoardm20` without supernodes, `4:0,8:1` and `6:0,12:1` with re-ask leave short the same
three seeds (14, 17, 18). The two forms' rescued blocks complete at 4 714 / 4 876 ms and 4 688 / 4
915 ms (p50 / p99), about 0.5 s later than without re-ask, the one more wait. In that cell with
re-ask, `3:1,6:2` is short on 4 seeds. In the liar cells, completion is as without the sample. Their
medians are bimodal by seed, and are not compared.

At 500 nodes (degree 70, 32 subnets, half the columns withheld, seeds 7, 8 and 9, 47 to 105
minutes a run), the table sets the member check alone against `4:0,8:1` with re-ask. It gives p50 /
p99 ms and copies per seed:

| cell | supernodes | member check alone | `4:0,8:1`, re-ask |
|---|---|---|---|
| no fault | none | 2 360 / 2 504, 2.28; 2 312 / 2 488, 2.28; 2 309 / 2 484, 2.29 | 2 348 / 2 513, 2.30; 2 316 / 2 493, 2.28; 2 332 / 2 510, 2.30 |
| | 25 | 1 178 / 2 211, 3.62; 1 178 / 2 251, 3.63; 1 170 / 2 415, 3.66 | 1 179 / 2 235, 3.62; 1 173 / 2 292, 3.65; 1 170 / 2 440, 3.66 |
| hoardm20 | none | 2 371 / 2 521, 2.24; 2 388 / 2 609, 2.25; 2 354 / 2 514, 2.25 | 4 650 / 4 894, 2.26; 2 410 / 2 583, 2.25; 2 389 / 2 578, 2.27 |

Every run completed. The member check fired in none, and no sample failed without the fault. Without
the fault, the sample asked 2 687 to 2 788 cells per run without supernodes, and 172 to 258 with
them. At seed 7 with the targeted hoarder, 9 samples failed, all on subnet 23's row of the second
block, and its members rebuilt it at 19.5 s. In a diagnostic trace of that run, every late node's
last custody cell was of that row, and the block's last custody cells came at 19.65 s at the median.
In the trace of the run with the member check alone, they came at 17.37 s, and the late nodes' last
cells were of several rows. So that row had been rebuilt earlier there (the runs diverge from the
first block).

**A custodian's alarm** (`--alarm-wait S`, an option proposed on 2026-10-28). It is off by default,
which changes no event.
- **The custodian.** When an honest custodian still lacks, `S` seconds after `known_at` (plus up to
  `--alarm-jitter`), a cell of its custody columns that no peer's holding shows, it sends a standing
  WANT for it. The WANT names the row's group at the column's index, and goes to a member of the
  row's subnet among its links. Every `--alarm-next` seconds it asks another member, up to
  `--alarm-max`.
- **The member.** A member that deferred on a claim its probe verified asks that claimant for the
  index, once, as the probe is asked. If that promise breaks, it penalises the claimant and
  rebuilds. Since 2026-11-17 the promise starts at the ask's write, as the probe's does. A claimant
  is not judged if it cannot be asked (its connection closed, or a full queue refuses the ask), or
  if its connection closes before the ask is written or before the promise ends. In each of these
  cases, the member rebuilds if the cell is still missing. The figures below were measured before.
- Faulty nodes neither alarm nor act on one (`node.py`, `_alarm`).

**`--fault hoardcol<pct>`**, with `--rebuilt-seen on`, is a hoarder that repairs every withheld
column of its row but one, the document's `push_rebuilt` for the rest.
- The hidden column is, per subnet, the highest withheld column no honest member custodies. When a
  member probed the lowest index it lacked, the hidden one was never a probe, and the figures below
  were measured so. Since the probed index is drawn at random (2026-11-15), a member can probe the
  hidden cell. The hoarder, which serves it to nobody, then fails the probe. Such a probe of the
  hidden cell is not measured.
- The hoarder serves the hidden cell to nobody.
- It passes the member check and the repair sample's one lost cell.
- The report gives the fault's known answer per block: the custodians of the hidden columns of the
  rows no honest node rebuilt, the rebuilders aside. With the alarm off, that is the block's
  `missing`.

At 60 nodes (degree 20, 4 subnets, half the columns withheld, the repair sample with re-ask), the
fault bites only where a subnet's row reconstructors are hoarders alone (`seed 22`). At seeds 9 and
11 in the same setting, every row was rebuilt by an honest node.
- **Seed 22, alarm off:** 8 and 5 rows were not rebuilt by an honest node. 5 custodians are short in
  each block, as predicted.
- **Alarm at 3.5 s:** none is short, and the p99 is 4.90 and 4.92 s.
  - 42 alarms went from 3 custodians for 42 cells, against a bound of 126. 27 were kept by honest
    members as standing asks, and 15 were refused by hoarders.
  - There were 26 asks of a claimant (at most the 27 kept), all broken, so 26 members rebuilt their
    row: about two per row.
- Without a fault, under `hoardm20` with the member check alone, and under `claim20`, no alarm was
  sent at seed 11.

**`--wire standalone`** (with `--doc seacast`) charges the links the bytes of the libp2p stream
binding (`seacast-bindings.md` §1 and §2) in place of the gossipsub binding, which stays the default
and the recordings'. The standalone wire is a model of bytes: what reaches the receiver, and when,
follows from those bytes, but an entry is still delivered as one unit, as on the gossipsub binding.
The toy's two wires model two header forms for comparison, not one object type's definition: this
wire charges form (b), and the gossipsub binding charges form (a) (`seacast-bindings.md` §1.6).
- *Each message is a frame of its own:* a uvarint length, a kind byte and its SSZ, sized before
  compression. The payload's chunk is `seacast-lite.md`'s `Chunk`; a cell is a `CellChunk`.
- *One WANT per ask:* several asks of one group to one peer are charged a frame each, where one
  bitmap could carry them, so the asks' bytes are an upper bound.
- *An entry is delivered as one unit:* `on_frame` sees the entry's messages together, so the IHAVE
  limits (`seacast.md` §4.3) count entries, not each offer's frame. Only the `ihave-limits` cell
  sets them.
- *A cell carries the block's header* (every blob's commitment) with the first eager push of its
  group on a link: an unsolicited cell, once per group and connection. The default wire charges none.
  The header's bytes are an upper bound: consensus's partial columns also skip it for a peer that
  has already sent a message of the block, which the toy does not.
- *The window's chunk size follows the wire* (`wire_size(p, entry)`), a first push's header
  included. "copies" keeps its denominators, so a cell's copies compare bytes on both wires.
- *Measured* (2026-11-17, seed 7, one run each): the toy ran `check.py`'s 15 cells under `--doc
  seacast`, and two 60-node custody cells, one with a fifth of the nodes sampling. The numbers were
  the same, to the byte, after the window began counting the header: in the custody cell, the window
  sized 5 649 writes with a header and never refused one, so its size changed no event.
  - control bytes −30 to −36 %: no topic in an offer, no protobuf tags, a few bytes a relation
    message;
  - data within ±0.8 %;
  - all bytes −1.5 to −3.0 % in the 15 cells and −4.2 % in both custody cells;
  - the warm medians within 11 ms and the 99th percentiles within 28 ms, either way, one seed each.
  - In the custody cells, data moved by +0.0 and −0.7 %. At 32 blobs, one header (1 880 bytes)
    costs what about 13 cells save (143 bytes each), and the header goes once per group and link
    (`seacast.md` §2). This is a balance of magnitudes at one seed, with the two wires running
    different events, not a measurement of either. Sending the header once per block and link,
    instead of once per group and link, as consensus's partial columns allow, is for later study.

`--answers-first` sets the writer's order (`seacast.md` §4.12). The default sends a source's own
chunks first, past its offers and answers, by rarity, and `on` adds the option of answers before
pushes. `v03` is v0.3's order, rarest-first up to the first control-only entry. The other values are
forms checked against it on 2026-10-07, kept so that the check can be repeated (`node.py`,
`_writer_variants`):
- `oldest` sends the oldest answer first, before a source's own chunks too;
- `line` does that, and puts the answer's writer ahead of the window's line;
- `others`, `fresh`, `late` and `othersans` protect a source's own chunks in weaker ways.

`--source-offers off` drops the source's offers, and `--source-offers late` queues them after the
pushes of every group it published at the same instant. Both act only on offers `publish` itself
makes. So since v0.9's rule moved the offers to the acknowledgement, they change nothing, and their
columns are from before it. The table gives each form's change against v0.3's order, at the median
and the 99th percentile in ms. Each figure is the mean over seeds 7, 8 and 9, paired by seed, at 60
nodes:

| cell | own chunks first (default) | and answers first (`on`) | oldest answer first (`oldest`) | ahead of the line (`line`) | no source offers | source offers late |
|---|---|---|---|---|---|---|
| tier 4, home builder (`push`) | 0 / 0 | −2 / −6 | +2 / −4 | −3 / −8 | −3 / −4 | 0 / 0 |
| tier 4, fast builder (`dcb20`) | 0 / 0 | 0 / +5 | −1 / +7 | +1 / −3 | +10 / +8 | 0 / 0 |
| tier 4, thin and lossy (`loss-thin`) | 0 / 0 | +12 / −2 | +18 / +12 | +91 / +75 | +8 / −12 | – |
| tier 4, withholders | 0 / 0 | +3 / +1 | +2 / −4 | +4 / +1 | +5 / +6 | – |
| variant C, home | 0 / 0 | +1 / +11 | +1 / −1 | +9 / +7 | 0 / −7 | – |
| custody, 1 Gbps proposer | 0 / 0 | 0 / 0 | +2 / −4 | 0 / −2 | +75 / +59 | +17 / +3 |
| custody, 50 Mbps proposer | −247 / −430 | −247 / −430 | +315 / +125 | +215 / +76 | −282 / −526 | −266 / −493 |
| sampling | 0 / 0 | 0 / 0 | 0 / 0 | +4 / 0 | +72 / +48 | +7 / 0 |
| rows, honest | +15 / −22 | −24 / −4 | −33 / −1 | +46 / +39 | +355 / +409 | +59 / −38 |

The source rule is the only form that gains where there is something to gain. Elsewhere, its
effects in these three-seed toy checks are small and mixed. With a 50 Mbps proposer of 128 column
groups, it saves a quarter of a second at the median and nearly half a second at the tail, on every
seed. v0.3's rarest-first stops at the first group's offers in each queue. Those offers draw asks
early, and the answers and the second copies take the proposer's window from its first copies. At
seed 7, with the rule:
- the proposer's last first copy leaves 0.3 s sooner;
- it sends 1 992 second copies where it sent 2 400;
- it answers 518 asks where it answered 1 212;
- over both blocks, it sends 15 % fewer chunks, since more of its queued pushes are dropped by a
  holding while they wait.

In every single-group cell, the rule changes no event (`check.py --doc seacast` passes unchanged).
With a 1 Gbps proposer, it changes nothing but the honest row cell. Dropping the source's offers, or
deferring them, gains as much with the slow proposer, and loses with a fast one, whose offers let
custodians pull from it while its uplink has room. Answers first is a wash. Against the source rule:
- it moves the median within 5 ms in every tier 4 and variant C cell but the thin lossy one, which
  it slows by 12 ms on every seed;
- it helps the honest row cell's median by 39 ms;
- it shortens the asks' round trip at the 99th percentile in most cells, by up to 44 ms;
- and it saves a few hundredths of a copy.

The stronger forms lose: the oldest answer first takes the slow proposer's uplink from its first
copies, and an answer's writer ahead of the window's line starves the other writers at thin links.
Each of `others`, `fresh`, `late` and `othersans` loses all or most of the slow proposer's gain.
None is ahead of the source rule with `on` in the row cells by more than a few ms.

The same runs checked the source's offers in tier 4, where a source's offers draw asks that it
answers after its first copies. A home builder answers 0.34 to 1.35 copies of the message over
seeds 7 to 9, and 81 to 94 % of those answers arrive as duplicates. Without its offers, it uploads
1.6 to 1.8 copies of the message instead of 2.1 to 2.9 (1.9 instead of 3.2 at 500 nodes), and its
cells' medians move by less than 10 ms. A fast builder uploads 9.7 to 12.0 copies with its offers
and 2.0 without, and then completes 10 ms later at the median. A rule keyed on the configured
uplink, as striping's is, could save the home builder's bytes where they are scarce. Such a rule is
not in the document. v0.9's timing of the source's offers, below, saves most of them instead.

**v0.9 in SEACAST** (2026-11-11, `seacast.md` §4.7, §4.11). SEACAST takes these from v0.9, as
written:
- the source's holding grows at a chunk's acknowledgement, not at its write;
- its offers wait for the acknowledgement, for every object type;
- §4.11 takes v0.9's rule below the writer, which the toy runs as `--send-buffer 1`.

The choice follows a toy check of v0.9's rules in this document, at 60 nodes (seeds 7 to 16) and at
500 (seeds 7 to 9). Offers per object type (the payload's at the acknowledgement, a column's at
publish) were chosen first, on 2026-11-10. They were replaced on 2026-11-11, once the 500-node
seeds showed the rows' cost to be a 60-node finding. The tables keep them as "offers per type".

`--source-offers publish` (2026-11-18) is the draft's `SOURCE_OFFERS = PUBLISH` (§4.7). That value
makes what the document did before these rules (spec 11b9143) a source's choice: the source offers
each chunk at publish, to the peers it offers it to at the acknowledgement, and its holding grows at
a chunk's first write. It gives 11b9143's digests in two runs:
- the custody cell above at seed 7 with `--send-buffer 0` (`a5260b63…`);
- the research harness's 100-node custody graph at seed 7 (`--topology`,
  `--ihave-limits 4096,5000`, `--send-buffer 0`: `05f64359…`).

At 60 nodes, the table gives the median of the seeds and its range, as p50 in ms against the
document before:

| cell | as taken: offers at the acknowledgement for every type | offers per type | no source offers | `--send-buffer 1` | as taken, with `--send-buffer 1` |
|---|---|---|---|---|---|
| payload, `push` | −4 (−12 to +1) | the same | – | −42 (−53 to −12) | −42 (−53 to −15) |
| payload, `--rebuilt none` | −4 (−9 to +6) | the same | – | −38 (−54 to −6) | −39 (−52 to −12) |
| payload, `sil30` | −8 (−19 to +4) | the same | – | −48 (−98 to −5) | −54 (−102 to −8) |
| payload, 1 Gbps builder (`dcb20`) | 0 (−4 to +4) | the same | – | −3 (−8 to +2) | −2 (−7 to +2) |
| rows | +178 (+69 to +304) | 0 (−20 to +34) | +128 (−10 to +235) | −109 (−171 to −65) | +199 (−24 to +318) |
| rows, liars (`claim20`) | +214 (+39 to +429) | −1 (−32 to +9) | – | −97 (−184 to −44) | +255 (−42 to +384) |
| custody, 50 Mbps proposer | −24 (−46 to +10) | −5 (−34 to 0) | −38 (−61 to −6) | +22 (−77 to +69) | +10 (−48 to +61) |
| custody, 1 Gbps proposer (`--net bld`) | +38 (+24 to +114) | −6 (−9 to +4) | +47 (+14 to +127) | +4 (−2 to +14) | +37 (+6 to +106) |

**The payload's source, at the acknowledgement**, with writes that complete at once:
- it is asked 61 % less (222 ids over three payloads against 572);
- it uploads 2.07 copies of the message instead of 2.50, and a 1 Gbps builder 5.9 instead of 10.0;
- 2 to 6 of its chunks come back a message at the median of the seeds, and up to 59 at one seed,
  since its holding names them a round trip later.

With `--send-buffer 1`, the offers' timing changes nothing measurable there (40 asks against 45, the
medians within 4 ms), and 0 to 2 chunks come back.

**Why the rows pay at 60 nodes.** At seed 7, with the offers at publish, the proposer's relation
peers pulled from it, while it pushed, the cells it did not push them, and completed at 1.8 to 2.0
s. Offered each cell only at its acknowledgement, they completed 410 to 470 ms later, and the other
nodes 56 ms later. Those pulls are also what a column's source saves at the acknowledgement (the
medians of the seeds):
- it is asked 88 to 99 % less (the rows' proposer 214 ids over three blocks against 6 241);
- it uploads 5 to 28 % less (the rows' proposer 1.49 copies of its block instead of 2.07, a 1 Gbps
  proposer 1.96 instead of 2.74, a 50 Mbps proposer 1.46 instead of 1.54).

With `--send-buffer 1`, the savings are about the same: 87 to 96 % of the asks and 5 to 29 % of the
upload, against `--send-buffer 1` alone.

**At 500 nodes**, each cell ran once, at degree 70 and seed 7. The table gives p50 in ms against the
document before:

| cell | as taken | offers per type | `--send-buffer 1` | as taken, with `--send-buffer 1` |
|---|---|---|---|---|
| payload, tier 4 in the all-home network | −4 | the same | −19 | −22 |
| rows | −8 | −15 | −31 | −9 |
| custody, 50 Mbps proposer | −48 | −30 | – | – |
| custody, 1 Gbps proposer, a fifth of the nodes sampling | +5 | −1 | −9 | – |

- **The payload's source, as taken,** is asked 22 % less (2 139 ids over six payloads against
  2 733) and uploads 3.06 copies of the message instead of 3.24.
- **`--send-buffer 1`** saves 0.31 copies of the payload, with v0.9's offers or without.

**The two options at 500 nodes, over seeds 7 to 9.** The table sets offers at the acknowledgement
for every type, as taken, against offers per type, paired by seed. It gives the median of the seeds
and its range, in ms, and the range over the seeds of what a column's source saves.

| cell | p50 | seeds later | p99 | the source's upload | its asks |
|---|---|---|---|---|---|
| rows | +7 (−15 to +17) | 2 of 3 | −7 (−34 to +19) | 14 to 23 % less | 95 to 97 % less |
| rows, `--send-buffer 1` | +28 (+18 to +54) | 3 of 3 | +33 (+23 to +37) | 14 to 18 % less | 92 to 98 % less |
| custody, 50 Mbps proposer | −26 (−38 to −18) | 0 of 3 | −41 (−62 to −30) | 8 to 9 % less | 91 to 96 % less |
| custody, 1 Gbps proposer, a fifth of the nodes sampling | +9 (+6 to +15) | 3 of 3 | +22 (+9 to +31) | 28 to 33 % less | 57 to 69 % less |

- **The rows' cost** of a column's offers at the acknowledgement is 175 ms against offers per type
  at 60 nodes (seeds 7 to 16; 300 with `--send-buffer 1`), and 7 ms here (28).
- **The proposer's relation peers.** At seed 7, 12 of the 499 nodes pull more than 20 cells from the
  rows' proposer with offers per type, against 26 of 59 at 60 nodes in the document before. With
  offers at the acknowledgement for every type, they complete 18 ms later at the median (−140 to
  +292). The two of them that completed first, at 1.79 and 2.05 s, are 292 and 253 ms later. The 449
  nodes that pull nothing from the proposer move by 5 ms.
- **`--send-buffer 1` on the rows** brings them 2 ms sooner (1 to 21) as taken, and 45 ms sooner
  (12 to 58) with offers per type.

**`golden-seacast.txt` is re-recorded.**
- At seed 7 every cell moves, by −10 to +2 ms at the median, −35 to +9 ms at the tail and −0.13 to
  +0.06 copies. `golden.txt` is unchanged.
- Against v0.9's own recording, eleven cells are within 13 ms at the median, 18 ms at the tail and
  0.06 copies. `loss-thin` is 6 ms later and 0.14 copies lighter.

**The announce relation's width and the row pull delay** (`seacast.md` §8, `[D5]` and `[D8]`,
decided 2026-11-14). Each arm is run against `base` (`ALL_JOINED` on both axes, a 1 s row delay),
and paired with it by seed. A figure is the median over the seeds of the arm's change. The arms are
`--col-announce SAMPLE` or `NONE`, `--row-announce NONE`, and `--row-delay 0`, `0.5` or `2`. The
custodians' times are their warm p50 and p99, and a row member's are those of its 64th cell, with ∞
where a node never got there. *Short* counts the nodes with a group incomplete in a block, summed
over the seeds and blocks, the arm's against `base`'s. *Copies* are data and control, and *offers*
are the arm's total against `base`'s. §8 reads them by its rule.

The runs at 60 nodes have degree 30, three blocks and seeds 7 to 16. The table's settings combine
these cases, each set by its own flags:
- `--setting custody` or `rows`;
- the 1 Gbps proposer: `--net bld`;
- half withheld: `--withhold 64`, with `--supernodes 10` in custody and `--row-subnets 16` in rows;
- liars: `--fault claim20`, a fifth of the nodes lying about their row holdings.

| setting | arm | custodians p50 / p99 (ms) | row member's 64th cell p50 / p99 (ms) | short: custodians; row members (arm / `base`) | copies | offers |
|---|---|---|---|---|---|---|
| custody | columns `SAMPLE` | +1 / +3 | – | 0 / 0 | +0.00 | −29.5 % |
| custody | columns `NONE` | +1 / +0 | – | 0 / 0 | +0.00 | −29.6 % |
| custody, 1 Gbps proposer | columns `SAMPLE` | −1 / −0 | – | 0 / 0 | −0.00 | −29.2 % |
| custody, 1 Gbps proposer | columns `NONE` | −1 / −0 | – | 0 / 0 | −0.00 | −29.2 % |
| custody, half withheld | columns `SAMPLE` | +2 / −5 | – | 0 / 0 | −0.04 | −19.4 % |
| custody, half withheld | columns `NONE` | +4 / −4 | – | 0 / 0 | −0.04 | −19.7 % |
| rows | columns `SAMPLE` | −10 / −26 | −13 / −14 | 0 / 0; 0 / 0 | −0.02 | −21.4 % |
| rows | columns `NONE` | −11 / −45 | −10 / −12 | 0 / 0; 0 / 0 | −0.03 | −24.6 % |
| rows | rows `NONE` | +156 / +138 | +∞ / +∞ | 0 / 0; 1365 / 0 | −0.45 | −31.2 % |
| rows | delay 0 s | −4 / −5 | −28 / +9 | 0 / 0; 0 / 0 | +0.01 | −0.6 % |
| rows | delay 0.5 s | +10 / −8 | −47 / −10 | 0 / 0; 0 / 0 | +0.02 | −0.5 % |
| rows | delay 2 s | +161 / +181 | +893 / +888 | 0 / 0; 0 / 0 | +0.21 | +3.8 % |
| rows, liars | columns `SAMPLE` | −12 / −15 | −11 / −414 | 3 / 1; 0 / 1 | −0.03 | −21.3 % |
| rows, liars | columns `NONE` | −12 / −26 | −20 / −361 | 2 / 1; 1 / 1 | −0.04 | −24.5 % |
| rows, liars | rows `NONE` | +144 / +201 | +∞ / +∞ | 3 / 1; 1444 / 1 | −0.39 | −31.5 % |
| rows, liars | delay 0 s | −10 / −15 | −85 / +∞ | 2 / 1; 219 / 1 | +0.00 | −1.6 % |
| rows, liars | delay 0.5 s | −7 / −14 | −80 / +∞ | 1 / 1; 154 / 1 | +0.00 | −1.2 % |
| rows, liars | delay 2 s | +147 / +194 | +846 / −1872 | 0 / 1; 0 / 1 | +0.13 | +4.7 % |
| rows, half withheld | columns `SAMPLE` | +8 / +16 | −21 / −40 | 0 / 0; 0 / 0 | −0.04 | −22.8 % |
| rows, half withheld | columns `NONE` | −2 / −2 | −34 / −48 | 0 / 0; 0 / 0 | −0.06 | −25.3 % |
| rows, half withheld | rows `NONE` | +∞ / +∞ | +∞ / +∞ | 1743 / 0; 1770 / 0 | −1.47 | −68.7 % |
| rows, half withheld | delay 0 s | +10 / +1 | +2 / −30 | 0 / 0; 0 / 0 | −0.00 | −0.1 % |
| rows, half withheld | delay 0.5 s | −6 / +6 | −24 / −55 | 0 / 0; 0 / 0 | −0.01 | +0.1 % |
| rows, half withheld | delay 2 s | +386 / +333 | +860 / +818 | 0 / 0; 0 / 0 | −0.03 | +2.6 % |

With liars, a row member's p99 is ∞ on some seeds of `base` as well as of the arm, so its median
change there (−414, −361, −1872) compares finite with infinite seeds and says little.

The runs at 500 nodes have degree 70, two blocks (`--msgs 2`) and seeds 7 to 9, and half withheld is
`--withhold 64 --row-subnets 32 --net bld`. Three seeds show a pass or a fail by the rule, not a
comparison:

| setting | arm | custodians p50 / p99 (ms) | row member's 64th cell p50 / p99 (ms) | short: custodians; row members (arm / `base`) | copies | offers |
|---|---|---|---|---|---|---|
| custody | columns `SAMPLE` | +3 / +6 | – | 0 / 0 | −0.03 | −7.1 % |
| custody | columns `NONE` | +2 / −7 | – | 0 / 0 | −0.03 | −7.2 % |
| rows, half withheld, 1 Gbps proposer | columns `SAMPLE` | +11 / +26 | +0 / +1 | 0 / 0; 0 / 0 | −0.14 | −26.9 % |
| rows, half withheld, 1 Gbps proposer | columns `NONE` | +11 / +7 | −1 / −8 | 0 / 0; 0 / 0 | −0.15 | −28.5 % |
| rows, liars | columns `NONE` | +19 / +16 | −6 / −2 | 0 / 0; 0 / 0 | −0.17 | −30.6 % |
| rows, half withheld, 1 Gbps proposer, liars | columns `NONE` | +40 / +13 | +11 / +18 | 0 / 0; 0 / 0 | −0.17 | −30.0 % |
