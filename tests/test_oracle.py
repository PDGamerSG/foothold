"""Foothold's Relate path query against an independent depth-first search."""

import importlib.util

from conftest import ROOT

spec = importlib.util.spec_from_file_location("run_oracle", ROOT / "scripts" / "run_oracle.py")
oracle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oracle)


def test_independent_search_finds_the_same_foothold_jewel_pairs():
    counts, stored = oracle.oracle_counts()
    assert set(counts) == set(stored)


def test_independent_search_counts_the_same_routes_per_pair():
    counts, stored = oracle.oracle_counts()
    assert counts == stored
