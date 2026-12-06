from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import bootstrap_lists as bl  # noqa: E402


def test_build_batch_repo_query_splits_bare_and_qualified_slugs():
    query, variables = bl.build_batch_repo_query(["git-suite", "d3/d3"])
    assert "r0: repository(owner: $o0, name: $n0)" in query
    assert "r1: repository(owner: $o1, name: $n1)" in query
    assert variables == {
        "o0": "StuartJAtkinson",
        "n0": "git-suite",
        "o1": "d3",
        "n1": "d3",
    }


def test_compute_membership_mutations_preserves_unmanaged_and_diffs_managed():
    existing = {
        "repo_same": {"L_managed_1", "L_custom"},
        "repo_move": {"L_managed_1", "L_custom"},
        "repo_prune": {"L_managed_2"},
    }
    desired = {
        "repo_same": {"L_managed_1"},
        "repo_move": {"L_managed_2"},
        "repo_new": {"L_managed_1", "L_managed_2"},
    }
    managed = {"L_managed_1", "L_managed_2"}

    muts = dict(bl.compute_membership_mutations(existing, desired, managed))
    assert "repo_same" not in muts
    assert muts["repo_move"] == ["L_custom", "L_managed_2"]
    assert muts["repo_prune"] == []
    assert muts["repo_new"] == ["L_managed_1", "L_managed_2"]


def test_fetch_existing_lists_paginates_items_past_100():
    class FakeGQL:
        def __init__(self):
            self.calls = []

        def call(self, query, variables, *, allow_not_found=False):
            self.calls.append(dict(variables))
            if not variables:
                return {
                    "viewer": {
                        "lists": {
                            "nodes": [
                                {
                                    "id": "UL_1",
                                    "name": "Ai — Agent Tooling",
                                    "slug": "ai-agent-tooling",
                                    "description": "desc",
                                    "isPrivate": False,
                                }
                            ]
                        }
                    }
                }
            if variables["cursor"] is None:
                return {
                    "node": {
                        "items": {
                            "pageInfo": {"hasNextPage": True, "endCursor": "cur_1"},
                            "nodes": [{"id": f"R_{i}"} for i in range(100)],
                        }
                    }
                }
            return {
                "node": {
                    "items": {
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                        "nodes": [{"id": "R_100"}, {"id": "R_101"}],
                    }
                }
            }

    fake = FakeGQL()
    lists = bl.fetch_existing_lists(fake)
    nodes = lists["Ai — Agent Tooling"]["items"]["nodes"]
    assert len(nodes) == 102
    assert nodes[-1] == {"id": "R_101"}
    assert len(fake.calls) == 3
