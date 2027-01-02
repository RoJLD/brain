"""What an item waits on and what it frees (brain.chain, wi-brain-next-all): the one walk the queue, the cockpit, the
status, the waves and the backlog's ranking share. Fixtures only."""

from brain import chain, cockpit, queue, resume, status, waves

EDGES = [{"from": "wi-b", "to": "wi-a", "type": "depends_on"}, {"from": "wi-c", "to": "wi-b", "type": "gated_by"},
         {"from": "wi-d", "to": "wi-a", "type": "depends_on"}, {"from": "wi-d", "to": "wi-b", "type": "depends_on"},
         {"from": "wi-c", "to": "ms-x", "type": "part_of"}, {"from": "wi-e", "to": "wi-done", "type": "depends_on"},
         {"from": "wi-done", "to": "wi-a", "type": "depends_on"}]
STATUS = {"wi-a": "todo", "wi-b": "todo", "wi-c": "blocked", "wi-d": "doing", "wi-e": "todo", "wi-done": "done",
          "ms-x": "pending"}
NODES = {k: {"id": k, "type": "Milestone" if k.startswith("ms-") else "WorkItem", "status": s}
         for k, s in STATUS.items()}


def _kind(nid):
    return (NODES.get(nid) or {}).get("type", "")


def _open(nid):
    return STATUS.get(nid) in ("todo", "doing", "blocked")


def test_each_open_item_downstream_is_counted_once_and_a_closed_one_ends_the_walk():
    down = chain.dependents(EDGES)
    assert chain.downstream(["wi-a"], down, _open) == {"wi-b", "wi-c", "wi-d"}   # wi-d by two ways; wi-e not through
    assert chain.downstream(["wi-c"], down, _open) == set()


def test_a_cycle_is_walked_once_and_the_item_never_frees_itself():
    edges = [{"from": a, "to": b, "type": "depends_on"} for a, b in (("wi-b", "wi-a"), ("wi-a", "wi-b"),
                                                                     ("wi-c", "wi-b"), ("wi-b", "wi-b"))]
    down = chain.dependents(edges)
    assert chain.downstream(["wi-a"], down, _open) == {"wi-b", "wi-c"}
    assert chain.downstream(["wi-b"], down, _open) == {"wi-a", "wi-c"}


def test_can_start_is_a_todo_item_with_every_prerequisite_satisfied():
    deps = chain.prerequisites(EDGES)
    assert deps["wi-d"] == ["wi-a", "wi-b"]
    unmet = {k: chain.unmet(deps.get(k, ()), lambda i: STATUS.get(i, ""), _kind) for k in STATUS}
    assert unmet["wi-d"] == ["wi-a", "wi-b"] and unmet["wi-e"] == []
    assert [k for k in STATUS if chain.can_start(STATUS[k], unmet[k])] == ["wi-a", "wi-e"]
    assert chain.unmet(["wi-nowhere"], lambda i: "", lambda i: "") == ["wi-nowhere"]   # an unknown one is never satisfied


def test_the_status_and_the_waves_say_the_same_startable_items():
    st = resume.Store(dict(NODES), EDGES)
    pl = waves.build(dict(NODES), EDGES)
    assert [n["id"] for n in status.frontier(st)] == ["wi-a", "wi-e"]
    assert [k for k in NODES if pl.is_item(k) and pl.startable(k)] == ["wi-a", "wi-e"]


def test_the_queue_and_the_cockpit_keep_their_own_edges():
    """The cockpit counts what a gate holds and the milestones; the queue follows depends_on and part_of alone and
    counts the item its entry is on."""
    st = resume.Store(dict(NODES), EDGES)
    assert cockpit.unblocks(st, "wi-a", cockpit.downstream(st)) == 4   # wi-b, wi-c (by the gate), wi-d, ms-x
    g = queue.Graph(nodes=dict(NODES), down=chain.dependents(EDGES, kinds=("depends_on",), up=("part_of",)))
    assert g.unblocks(["wi-a"]) == ["wi-a", "wi-b", "wi-d"]
    assert g.unblocks(["wi-c", "wi-done"]) == ["ms-x", "wi-c"]
