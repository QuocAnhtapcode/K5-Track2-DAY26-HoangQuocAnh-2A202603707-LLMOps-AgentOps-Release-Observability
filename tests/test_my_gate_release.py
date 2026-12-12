"""Test biên tự viết cho CP2 (digest), CP3 (gate), CP4 (release) và B2 (PSI) — bổ sung cho test công khai."""

import json

import pytest

from lab.bundle import compute_digest
from lab.drift import psi
from lab.gate import QUALITY_CHECKS, decide
from lab.release import AUDIT_FIELDS, decide_and_record

BUNDLE = {"name": "x", "model": "logix-mini", "params": {"temperature": 0.2, "max_tokens": 256}, "prompt": "p",
          "tools": [{"name": "lookup_order", "parameters": {"order_id": "string", "b": 1}}]}


# ---------- CP2: digest ----------
def test_digest_ignores_key_order_including_nested():
    reordered = {"tools": [{"parameters": {"b": 1, "order_id": "string"}, "name": "lookup_order"}], "prompt": "p",
                 "params": {"max_tokens": 256, "temperature": 0.2}, "model": "logix-mini"}
    assert compute_digest(reordered) == compute_digest(BUNDLE)


def test_digest_ignores_all_descriptive_fields():
    assert compute_digest({**BUNDLE, "commit_message": "khác", "description": "khác", "name": "y"}) == compute_digest(BUNDLE)


@pytest.mark.parametrize("field,value", [("model", "logix-pro"), ("prompt", "q"), ("tools", [])])
def test_digest_changes_for_every_pinned_field(field, value):
    assert compute_digest({**BUNDLE, field: value}) != compute_digest(BUNDLE)


def test_digest_with_only_required_fields():
    assert compute_digest({"model": "logix-mini", "prompt": "p"}).startswith("sha256:")


# ---------- CP3: gate ----------
def test_small_drop_still_above_absolute_thresholds_fails(policy, metrics):
    g = decide(metrics(score=0.95), metrics(score=0.92), policy)
    assert g["decision"] == "FAIL"
    assert [c["name"] for c in g["checks"] if not c["ok"]] == ["score_drop"]


def test_drop_exactly_at_threshold_passes(policy, metrics):
    assert decide(metrics(score=0.80), metrics(score=0.78), policy)["decision"] == "PASS"


def test_all_five_checks_computed_even_when_first_fails(policy, metrics):
    bad = metrics(json_valid_rate=0.5, tool_error_rate=0.5, score=0.1, p95_latency_ms=5000.0, cost_per_item_usd=1.0)
    g = decide(metrics(), bad, policy)
    assert g["decision"] == "FAIL"
    assert [c["name"] for c in g["checks"]] == list(QUALITY_CHECKS)
    assert not any(c["ok"] for c in g["checks"]) and len(g["reasons"]) == 5


@pytest.mark.parametrize("side", ["baseline", "candidate"])
@pytest.mark.parametrize("override", [{"n": 14}, {"judge_coverage": 0.85}, {"score": None}, {"cost_per_item_usd": None}])
def test_missing_evidence_on_either_side_is_inconclusive(policy, metrics, side, override):
    base, cand = (metrics(**override), metrics()) if side == "baseline" else (metrics(), metrics(**override))
    g = decide(base, cand, policy)
    assert g["decision"] == "INCONCLUSIVE" and g["reasons"]


def test_missing_key_is_inconclusive(policy, metrics):
    cand = metrics()
    del cand["tool_error_rate"]
    assert decide(metrics(), cand, policy)["decision"] == "INCONCLUSIVE"


def test_inconclusive_has_priority_over_fail(policy, metrics):
    assert decide(metrics(), metrics(n=5, tool_error_rate=0.9), policy)["decision"] == "INCONCLUSIVE"


@pytest.mark.parametrize("override", [{"p95_latency_ms": 0}, {"cost_per_item_usd": 0.0}])
def test_zero_baseline_denominator_is_inconclusive(policy, metrics, override):
    assert decide(metrics(**override), metrics(), policy)["decision"] == "INCONCLUSIVE"


def test_every_threshold_exactly_met_passes(policy, metrics):
    cand = metrics(n=15, judge_coverage=0.9, json_valid_rate=0.95, tool_error_rate=0.05, p95_latency_ms=1300.0,
                   cost_per_item_usd=0.0002, score=0.78)
    assert decide(metrics(), cand, policy)["decision"] == "PASS"


# ---------- CP4: release ----------
class FakeRegistry:
    def __init__(self):
        self.labels = {"production": 1}
        self.versions = {1: {"version": 1, "digest": "sha256:aaaa"}}

    def register(self, bundle):
        for e in self.versions.values():
            if e["digest"] == bundle.digest:
                return e
        v = max(self.versions) + 1
        self.versions[v] = {"version": v, "digest": bundle.digest}
        return self.versions[v]

    def set_label(self, version, label="production", reason=""):
        self.labels[label] = version
        return self.versions[version]

    def by_label(self, label="production"):
        return self.versions[self.labels[label]]


class FakeBundle:
    digest = "sha256:bbbb"
    data = {}
    path = None


OVERRIDE = {"name": "emergency-promotion-v1", "reason": "sales ép", "ticket": "INC-1"}


def _run(tmp_path, policy, decision, override=None):
    reg = FakeRegistry()
    rec = decide_and_record(release_id="rel-x", gate_result={"decision": decision}, candidate=FakeBundle(),
                            baseline_entry=reg.by_label(), registry=reg, audit_path=tmp_path / "audit.jsonl",
                            policy=policy, dataset_version="ds-x", evidence={"gate": "g.json"}, actor="me",
                            override=override)
    return reg, rec


def test_inconclusive_pauses_without_touching_production(tmp_path, policy):
    reg, rec = _run(tmp_path, policy, "INCONCLUSIVE")
    assert rec["action"] == "paused" and reg.labels["production"] == 1 and rec["production_version_after"] == 1
    assert 2 in reg.versions  # candidate vẫn được đăng ký


@pytest.mark.parametrize("decision", ["FAIL", "INCONCLUSIVE"])
def test_valid_override_promotes(tmp_path, policy, decision):
    reg, rec = _run(tmp_path, policy, decision, OVERRIDE)
    assert rec["action"] == "override-promoted" and reg.labels["production"] == 2
    assert rec["override"] == OVERRIDE and rec["production_version_after"] == 2


@pytest.mark.parametrize("bad", [
    {**OVERRIDE, "name": "yolo"},
    {**OVERRIDE, "reason": ""},
    {**OVERRIDE, "reason": "   "},
    {**OVERRIDE, "ticket": None},
    {"name": "emergency-promotion-v1", "ticket": "INC-1"},
])
def test_invalid_override_raises_and_writes_nothing(tmp_path, policy, bad):
    reg = FakeRegistry()
    with pytest.raises(ValueError):
        decide_and_record(release_id="rel-x", gate_result={"decision": "FAIL"}, candidate=FakeBundle(),
                          baseline_entry=reg.by_label(), registry=reg, audit_path=tmp_path / "audit.jsonl",
                          policy=policy, dataset_version="ds-x", evidence={}, actor="me", override=bad)
    assert reg.labels["production"] == 1
    assert not (tmp_path / "audit.jsonl").exists()


def test_audit_record_has_all_fields(tmp_path, policy):
    _, rec = _run(tmp_path, policy, "PASS")
    assert set(AUDIT_FIELDS) <= set(rec)
    assert rec["stage"] == "production" and rec["override"] is None and rec["policy_version"] == policy["policy_version"]
    line = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    assert line["release_id"] == "rel-x" and line["candidate_version"] == 2 and line["baseline_version"] == 1


# ---------- B2: PSI ----------
def test_psi_properties():
    e = {"a": 0.5, "b": 0.5}
    assert psi(e, e) == 0
    assert psi(e, {"a": 0.9, "b": 0.1}) > 0.2
    assert psi({"a": 1.0}, {"b": 1.0}) > 0          # key thiếu ở một phía -> coi là 0 rồi áp eps
    assert psi(e, {"a": 0.6, "b": 0.4}) == pytest.approx(psi({"b": 0.5, "a": 0.5}, {"b": 0.4, "a": 0.6}))
