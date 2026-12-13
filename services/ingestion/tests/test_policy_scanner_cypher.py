"""The Apex SOQL-in-loop policy query must be valid Cypher on Neo4j 5.

It applied `type()` to a node, which Neo4j 5 rejects ("Type mismatch: expected Relationship
but was Node"). `_run` swallows a failed query as a WARNING, so the policy silently found
nothing on every scan.
"""
from __future__ import annotations

import re

import policy_scanner


class _Session:
    def __init__(self, seen):
        self.seen = seen

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def run(self, cypher, **params):
        self.seen.append(cypher)
        return []


class _Driver:
    def __init__(self):
        self.seen: list[str] = []

    def session(self):
        return _Session(self.seen)


def test_the_soql_in_loop_query_applies_type_only_to_relationships():
    driver = _Driver()
    policy_scanner._policy_apex_soql_in_loop(driver, "r")
    cypher = "\n".join(driver.seen)
    # `q` is the node a method CALLS; `type()` takes a relationship.
    assert not re.search(r"type\(\s*q\s*\)", cypher), cypher
    assert "e.type = 'QUERIES'" in cypher
