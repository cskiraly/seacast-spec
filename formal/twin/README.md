# The Lean twin of the Python in `seacast-lite.md` and `seacast.md`

This directory holds an executable Lean 4 twin of the Python in the code blocks of `seacast-lite.md` and `seacast.md`.
The twin is a transcription of that Python, function by function. It is not an abstract model, and on its own it proves
nothing. Its value is that it can be checked against the Python, which this directory does by trace replay (below), and
linked to the Veil models, a link that `formal/refine/` begins (below).

The record of the twin is in `record/`. It shows that the twin as it stood at v0.11.1 replays the traces of the
toy's cells, of the hand runs and of the directed sets with no mismatch. It also shows which mutants of the twin
part of those traces tell apart from it (below). The twin has changed since v0.11.1, and the record says nothing
about those changes. `record/RECORD.md` says what the record ran, what it shows and what it does not show, and how
its matrix of mutants, which an earlier version made, is tied to it.

The twin has the same branches as the Python, with these restrictions, which its sources name:
- An ask is an IWANT for one chunk. In the twin, an ask's id always has a group and an index. The tracer,
  described below, refuses any other id.
- Three recursions or loops are bounded: the recursion of `defer` through `on_validated`, the loop of
  `on_pace_tick`, and the loop of `next_to_send`. The number of jobs at entry bounds the loop of `on_pace_tick`.
  If a run passes a bound, the twin stops with a crash, which the replay reports as a mismatch.

Some tables use representations specific to the twin.

## How it is checked: trace replay

A tracer runs the toy (`toy/`), which runs the code blocks of `seacast-lite.md`, or with `--doc seacast` those of
`seacast.md`, directly. The tracer writes one record for each top-level call of a function that the twin covers. A call
of such a function from inside another such function is part of the record of its caller. A record holds what the call
read and wrote in the node's own tables, what it asked of the rest of the node, and what it returned. The twin replays
each call from the recorded state, with the recorded answers. It must read the same entries as the Python, though not
necessarily as often or in the same order. It must write what the Python wrote and return what the Python returned.

A mutant is a twin with one rule changed. The mutants are there to show whether the traces are strong enough to
tell a wrong twin from the right one. `check.sh` replays one mutant as a control and requires the replay to tell
it apart from the twin. The matrix of all the mutants is part of the record (below).

The replay is evidence about the scenarios traced, not about all inputs. If the Python has a bug, a faithful twin
copies it: the replay checks the copying, not the rules.

**The replay has a known blind spot.** A trace records what a call read and wrote, but not when, within the call,
each access happened. Suppose a function's own code reads an entry of the twin's own tables, and the function also
asks the rest of the node to do something that writes that entry. If the Python reads the entry before it asks
and the twin reads it after, the replay detects the difference only if the value read changes something that the
replay compares.

**Nor does the replay check that a timer that fires was armed.** Where the twin arms a timer, the replay compares
the timer's delay, target and arguments with those of the call to `after` on the tape. Where the code that a
question runs at the node arms one through the node's `after` or `start`, which the tracer wraps, in a function that
the node replaces or in the toy's own code, the question's log notes the timer. The replay checks only the note's
form: a finite delay, a target that an `after` or a `start` arms, and arguments of that timer's form. The writer's
kick calls `sim.after` outside the wrapped `after` or `start` call, so it produces no timer note. When a timer fires
and the function it runs is one that the twin covers, that call's record is replayed from what the call read. No
earlier record feeds it, and the replay does not look for the `after` or the note that armed the timer. So a trace
in which a `promise_due` fires with no arming before it replays record by record as if the timer had been armed.

**A record is refused where the twin ran its own code for a function the node replaced.** Under `seacast.md`, a
covered record is refused when the twin entered a function that the node's line gives as replaced, since the node
ran something else there. The functions the twin asks where a node replaces them are asked, not entered. The tracer
refuses to write such a record as well, but the replay does not rely on that. The `.kept` route returns through
`Replay.run` before this check. The refusal of a record of a replaced function still applies there. The three v2
forms, `on_pace_tick`, `on_block_installed` and `respond`, reach this check. Where a node replaced `on_iwant`, the
current lite caller asks the node. If a future `.kept` caller entered the document's `on_iwant` body at a node that
replaced it, replay would skip this check. The extra entry would still disagree with `reached` on a trace that
recorded the replacement as a question.

## Scope

Every function that the code blocks of `seacast-lite.md` define has a twin of the same name. The `scope` step of
`check.sh` checks this against the document: for each `def` named `NAME`, there must be an `enter "NAME"` in
`SpecTwin/` and a case for `NAME` in the replay. The table counts the functions by section:

| § | functions | § | functions | § | functions |
|---|---|---|---|---|---|
| 1 | 7 | 4.4 | 4 | 5.4 | 1 |
| 2 | 1 | 4.5 | 1 | 6.1 | 14 |
| 3 | 2 | 4.6 | 4 | 6.2 | 1 |
| 4.1 | 2 | 5.1 | 4 | 6.4 | 3 |
| 4.2 | 12 | 5.2 | 5 | 7.1 | 9 |
| 4.3 | 1 | 5.3 | 2 | 7.2 | 5 |

That makes 78 functions. The other sections (§0, §6.3, §7.3, §8, §9) define none. The twin also replays `held`, a
function of the toy that says what a node holds: whether a chunk is in `mine` (§4.2). The code of §4.4, §6.1 and
§7.2 calls `held`. The files of `SpecTwin/` are named for parts of the document. They do not follow its sections
one to one.

- The twin leaves out the helpers that `seacast-lite.md` names but does not write out, such as `resolve` and
  `chunk_of`. The replay answers calls to them from the trace.
- The twin leaves out the events that `seacast-lite.md` gives in prose: a connection closing, an announcer's offers
  ageing out, and a group expiring.
- The twin of `seacast.md`'s functions is in `SpecTwin/Seacast/`, and its manifest (`SpecTwin/Seacast/Manifest.lean`,
  generated from `tools/gen/manifest_seacast.py`) lists them, and the questions a trace under it asks. The replay reads
  a trace's document from its header. A trace under `seacast.md` replays through those functions and through
  the functions of `seacast-lite.md` that `seacast.md` keeps. A record of a function that `seacast.md`
  redefines and the twin does not cover is refused. Before a trace under `seacast.md` starts, the tracer
  checks that everything a covered function reads from outside is accounted for (`tools/closure_seacast.py`): a table
  the twin has, a constant of the trace's nodes line, a function in the manifest's lists, a question, or a value
  that holds no node state. A function that a covered or kept function calls must itself be covered, kept or a
  question. `gen.py --check` holds the manifest's questions to what the code asks.
- A limit: no check holds `seacast.md`'s functions to the manifest's lists. The closure check starts from the
  covered and kept functions and follows their calls, so it never reaches a function that nothing calls. A function
  added to `seacast.md` that nothing calls and no list names passes every step.

## The record

The record (`record/`) holds outputs of one run of `record.sh`, and the matrix of the mutants, which runs of its
own make. It names every trace of every cell of the toy's `check.py` under both documents, the hand traces and the
directed sets, each by its hashes. The traces themselves are not kept. A directed set is a set of generated states,
made to reach what the cells do not, with the toy's own functions called on them. The record also holds the reports
of the replays and of the controls. The matrix shows which mutants the replay tells apart from the twin on the cells
under `seacast-lite.md`, two hand traces and the directed sets. `record.sh` run from a fresh clone of `9f33f60`, as
the record's run was, makes the traces again, and `record.sh --matrix K/N` makes each part of the matrix.
`tools/mutants3.py --merge` reads the parts as one.

## The link to the Veil models

A refinement from the twin to the Veil models (`formal/veil/`) is under way. A first piece of it is in
`formal/refine/`, and its README states the piece's scope.

## Running it

`check.sh` needs Lean 4 at the version that `lean-toolchain` names, Python 3, and bash with `zcat`. With elan,
`lake` and `lean` come from that version. Run it from the top of the repository:

    bash formal/twin/check.sh            # ends "check.sh: PASS"
    bash formal/twin/check.sh --help     # its options; the steps are described at the top of the script

By default, `check.sh` builds the twin from scratch into `formal/twin/out/check/` and writes its output there. The
self-tests of two tools write fixtures to the system's temporary directory: `content.py` removes its own, and
`matrixdiff.py` leaves its fixtures there. `check.sh` runs these steps:

- **build** builds a copy of the twin's sources with `lake build replay`.
- **selftests** runs the tools' own cases.
- **tables** checks that the generated Lean matches its schema, and tests the tracer's views against their
  contract.
- **scope** checks that every function of the document's code blocks has a twin of the same name and a case in
  the replay, and prints the count by section (the table above).
- **mutants** checks that the text of each mutant occurs once in the twin, and that each mutant type-checks.
- **screen** traces every cell, under both documents, with no message published, to get its header and its nodes
  line. The replay reads those two lines.
- **cells** traces and replays the toy's cell `none` (under `seacast-lite.md`). Its digest must be the one in the
  toy's `golden.txt`.
- **small** traces and replays small hand runs (under both documents). The digest of each must be that of the
  same run untraced.
- **directed** traces and replays the directed sets.
- **replays** checks that every replay read its trace to the end, with no record mismatched, and made every read
  that the Python made.
- **headers** checks that every trace names the tree it was made from.
- **picks** checks the replay's choice of records where the node may replace a function with its own, and the
  draw of a directed set.
- **controls** and **perturbed** run checks with a result written for each. Most must fail, each for its own
  reason: they replay a mutant, alter records and headers, cut a trace short, use a trace of another tree, and run
  a tracer that perturbs what the toy reads. A few of the content line's controls must pass instead, each leaving
  the trace as it was:
  - the same tree traced from another place;
  - a bytecode file planted beside a source of the toy;
  - a planted module on `PYTHONPATH`, which the isolated tracer does not load;
  - edits of prose and of READMEs.

`record.sh` runs `check.sh --record`. It covers every cell, under both documents, with more controls, and takes
hours on a server.

The first line of a trace names what the trace was made from: each document by the sha256 of its code, which is
the text that the toy's `extract.py` makes of it, and each file of the toy and of the tools by the sha256 of its
bytes. Files whose names end in `.md`, and directories named `__pycache__`, are left out. The prose of a document
is not named either, but a heading over a code block is part of the document's code. A checkout that changes line
endings (CRLF) changes the hash of each file whose bytes it changes, but not the hash of a document's code:
`extract.py` reads a document as text, which turns CRLF into LF.

## Layout

- `SpecTwin/` holds the twin, and `Replay.lean`, which reads the records of a trace. `SpecTwin/Seacast/` holds the twin
  of `seacast.md`'s functions, and `Header.lean` the readers of a trace's header and nodes line, for both
  documents.
- `Main.lean` is the replay: the executable that a trace is piped through.
- `tools/` holds the tracer, the mutants, the directed sets and the checks of the checks (`tools/README.md`).
- `record/` holds the record (`record/RECORD.md`).
- `check.sh` runs the quick check. `record.sh` runs `check.sh --record` (above).
