"""Unit and integration tests for Phase 6 of Beam Browser Intelligence Engine (BBIE).

Covers:
- BrowserFact: atomic fact extraction, domain attribution, confidence
- BrowserEvidenceGraph: fact storage, retrieval, and conflict detection
- Contradiction Resolution: Latest, Highest Confidence, Authoritative Domain strategies
- StopCondition: Goal completeness evaluation, source diversity checks, conflict enforcement
- Markdown summary generation
"""

import time
import pytest

from tools.browser.bbie.evidence_graph import (
    BrowserEvidenceGraph,
    BrowserFact,
    FactConflict,
    StopCondition,
)


# -----------------------------------------------------------------------------
# 1. Fact Model Tests
# -----------------------------------------------------------------------------

def test_browser_fact_domain_and_serialization():
    fact = BrowserFact(
        subject="Pixel 9 Pro",
        predicate="price",
        object_val="$999.00",
        source_url="https://store.google.com/product/pixel_9_pro",
        tab_id="tab_store",
        confidence=0.98,
    )
    assert fact.source_domain == "store.google.com"
    d = fact.to_dict()
    assert d["subject"] == "Pixel 9 Pro"
    assert d["predicate"] == "price"
    assert d["object_val"] == "$999.00"
    assert d["source_domain"] == "store.google.com"
    assert d["confidence"] == 0.98


# -----------------------------------------------------------------------------
# 2. Evidence Graph & Conflict Detection Tests
# -----------------------------------------------------------------------------

def test_add_fact_and_conflict_detection():
    graph = BrowserEvidenceGraph(task_id="compare_prices")

    # Add first fact from Site A
    _f1, conflict1 = graph.add_fact(
        subject="Logitech MX Master 3S",
        predicate="price",
        object_val="$99.99",
        source_url="https://amazon.com/dp/B09HM94VDS",
        tab_id="tab_1",
    )
    assert conflict1 is None
    assert len(graph.get_all_facts()) == 1

    # Add second fact with identical value from Site B: No conflict
    _f2, conflict2 = graph.add_fact(
        subject="Logitech MX Master 3S",
        predicate="price",
        object_val="$99.99",
        source_url="https://bestbuy.com/site/6502214.p",
        tab_id="tab_2",
    )
    assert conflict2 is None

    # Add third fact with CONTRADICTING value from Site C: Conflict detected!
    _f3, conflict3 = graph.add_fact(
        subject="Logitech MX Master 3S",
        predicate="price",
        object_val="$129.99",
        source_url="https://reseller.com/item/42",
        tab_id="tab_3",
    )
    assert conflict3 is not None
    assert len(graph.conflicts) == 1
    assert conflict3.subject == "Logitech MX Master 3S"
    assert conflict3.existing_fact.object_val == "$99.99"
    assert conflict3.conflicting_fact.object_val == "$129.99"


def test_conflict_resolution_strategies():
    graph = BrowserEvidenceGraph()

    # Fact 1: Earlier timestamp, confidence 0.8
    f1, _ = graph.add_fact(
        subject="Flight DL100",
        predicate="status",
        object_val="Delayed",
        source_url="https://flightaware.com/dl100",
        confidence=0.8,
    )
    f1.extracted_at = time.time() - 300

    # Fact 2: Later timestamp, confidence 0.95, authoritative domain
    _f2, conflict = graph.add_fact(
        subject="Flight DL100",
        predicate="status",
        object_val="Departed",
        source_url="https://delta.com/flight-status",
        confidence=0.95,
    )
    assert conflict is not None

    # 1. Resolve via 'highest_confidence'
    winner = graph.resolve_conflict(conflict, strategy="highest_confidence")
    assert winner.object_val == "Departed"
    assert len(graph.conflicts) == 0
    remaining_facts = graph.get_facts_for_subject("Flight DL100")
    assert len(remaining_facts) == 1
    assert remaining_facts[0].object_val == "Departed"


def test_conflict_resolution_authoritative_domain():
    graph = BrowserEvidenceGraph()
    _f1, _ = graph.add_fact(
        subject="Framework 13",
        predicate="ram_support",
        object_val="32GB Max",
        source_url="https://tech-blog.example/framework-review",
    )
    _f2, conflict = graph.add_fact(
        subject="Framework 13",
        predicate="ram_support",
        object_val="64GB Max",
        source_url="https://frame.work/products/laptop-13",
    )

    # Favor frame.work over tech-blog.example
    winner = graph.resolve_conflict(
        conflict, strategy="authoritative_domain", preferred_domain="frame.work"
    )
    assert winner.object_val == "64GB Max"
    assert winner.source_domain == "frame.work"


# -----------------------------------------------------------------------------
# 3. Stop Conditions Tests
# -----------------------------------------------------------------------------

def test_stop_condition_missing_fields():
    graph = BrowserEvidenceGraph()
    graph.add_fact(
        subject="Product X",
        predicate="price",
        object_val="$49.00",
        source_url="https://store.example.com",
    )

    condition = StopCondition(
        required_fields={"price", "rating", "shipping"},
        min_distinct_sources=1,
    )

    satisfied, reason, stats = condition.is_satisfied(graph)
    assert satisfied is False
    assert "Missing required information fields" in reason
    assert "rating" in stats["missing_fields"]
    assert "shipping" in stats["missing_fields"]


def test_stop_condition_insufficient_sources():
    graph = BrowserEvidenceGraph()
    # Both facts from same domain
    graph.add_fact("Product X", "price", "$49", "https://store.example.com/p1")
    graph.add_fact("Product X", "shipping", "$5", "https://store.example.com/shipping")

    condition = StopCondition(
        required_fields={"price", "shipping"},
        min_distinct_sources=2,  # Require 2 distinct domains
    )

    satisfied, reason, stats = condition.is_satisfied(graph)
    assert satisfied is False
    assert "at least 2 distinct sources" in reason
    assert stats["distinct_sources"] == 1


def test_stop_condition_unresolved_conflicts():
    graph = BrowserEvidenceGraph()
    graph.add_fact("Hotel Alpha", "room_rate", "$150", "https://site-a.com")
    graph.add_fact("Hotel Alpha", "room_rate", "$180", "https://site-b.com")

    condition = StopCondition(
        required_fields={"room_rate"},
        min_distinct_sources=2,
        allow_conflicts=False,
    )

    satisfied, reason, _stats = condition.is_satisfied(graph)
    assert satisfied is False
    assert "unresolved fact conflicts" in reason


def test_stop_condition_fully_satisfied():
    graph = BrowserEvidenceGraph()
    graph.add_fact("Hotel Alpha", "room_rate", "$150", "https://booking.com")
    graph.add_fact("Hotel Alpha", "free_cancellation", "Yes", "https://expedia.com")

    condition = StopCondition(
        required_fields={"room_rate", "free_cancellation"},
        min_distinct_sources=2,
        allow_conflicts=False,
    )

    satisfied, reason, stats = condition.is_satisfied(graph)
    assert satisfied is True
    assert "Stop conditions fully satisfied" in reason
    assert stats["unresolved_conflicts"] == 0


# -----------------------------------------------------------------------------
# 4. Markdown Table Export Tests
# -----------------------------------------------------------------------------

def test_markdown_table_generation():
    graph = BrowserEvidenceGraph()
    graph.add_fact("GPU", "price", "$599", "https://store.nvidia.com", confidence=1.0)
    graph.add_fact("GPU", "vram", "16GB", "https://store.nvidia.com", confidence=0.99)

    table = graph.to_markdown_table()
    assert "| Subject | Property | Value | Source Domain | Confidence |" in table
    assert "| GPU | price | $599 | store.nvidia.com | 1.00 |" in table
    assert "| GPU | vram | 16GB | store.nvidia.com | 0.99 |" in table
