"""Tests for Data Quality Module — 32 tests."""

import pytest
import sys
import os
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from devops_platform.data_quality import (
    QualityRule,
    QualityCheck,
    QualitySuite,
    DataQualityEngine,
    RuleType,
    CheckStatus,
    Severity,
    detect_pii_columns,
    QualityCheckResult,
)


# ── QualityRule ───────────────────────────────────────────────────

class TestQualityRule:
    def test_create(self):
        r = QualityRule("not_null_id", RuleType.NOT_NULL, "orders", column="id")
        assert r.name == "not_null_id"

    def test_validate_valid(self):
        r = QualityRule("r", RuleType.NOT_NULL, "t", column="c")
        assert r.validate() == []

    def test_validate_no_name(self):
        r = QualityRule("", RuleType.NOT_NULL, "t", column="c")
        assert any("name" in i.lower() for i in r.validate())

    def test_validate_no_table(self):
        r = QualityRule("r", RuleType.NOT_NULL, "", column="c")
        assert any("table" in i.lower() for i in r.validate())

    def test_validate_not_null_no_column(self):
        r = QualityRule("r", RuleType.NOT_NULL, "t")
        assert any("column" in i.lower() for i in r.validate())

    def test_validate_range_no_params(self):
        r = QualityRule("r", RuleType.RANGE, "t", column="c")
        assert any("min" in i.lower() or "max" in i.lower() for i in r.validate())

    def test_validate_freshness_no_hours(self):
        r = QualityRule("r", RuleType.FRESHNESS, "t", column="ts")
        assert any("max_age_hours" in i for i in r.validate())


# ── QualityCheck execution ────────────────────────────────────────

class TestQualityCheck:
    def test_not_null_pass(self):
        rule = QualityRule("r", RuleType.NOT_NULL, "t", column="id")
        data = [{"id": 1}, {"id": 2}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.PASS

    def test_not_null_fail(self):
        rule = QualityRule("r", RuleType.NOT_NULL, "t", column="id")
        data = [{"id": 1}, {"id": None}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.FAIL
        assert result.rows_failed == 1

    def test_unique_pass(self):
        rule = QualityRule("r", RuleType.UNIQUE, "t", column="id")
        data = [{"id": 1}, {"id": 2}, {"id": 3}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.PASS

    def test_unique_fail(self):
        rule = QualityRule("r", RuleType.UNIQUE, "t", column="id")
        data = [{"id": 1}, {"id": 1}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.FAIL

    def test_pii_detected(self):
        rule = QualityRule("r", RuleType.PII_CHECK, "t", column="email_address")
        data = [{"email_address": "a@b.com"}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.FAIL
        assert "email" in result.details["pii_types"]

    def test_pii_not_detected(self):
        rule = QualityRule("r", RuleType.PII_CHECK, "t", column="order_total")
        data = [{"order_total": 100}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.PASS

    def test_range_pass(self):
        rule = QualityRule("r", RuleType.RANGE, "t", column="amount", parameters={"min": 0, "max": 1000})
        data = [{"amount": 50}, {"amount": 500}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.PASS

    def test_range_fail(self):
        rule = QualityRule("r", RuleType.RANGE, "t", column="amount", parameters={"min": 0, "max": 100})
        data = [{"amount": 50}, {"amount": 200}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.FAIL

    def test_row_count_pass(self):
        rule = QualityRule("r", RuleType.ROW_COUNT, "t", parameters={"min_rows": 1, "max_rows": 10})
        data = [{"a": 1}, {"a": 2}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.PASS

    def test_row_count_fail(self):
        rule = QualityRule("r", RuleType.ROW_COUNT, "t", parameters={"min_rows": 5, "max_rows": 10})
        data = [{"a": 1}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.FAIL

    def test_regex_pass(self):
        rule = QualityRule("r", RuleType.REGEX, "t", column="code", parameters={"pattern": r"^[A-Z]{3}\d{3}$"})
        data = [{"code": "ABC123"}, {"code": "XYZ999"}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.PASS

    def test_regex_fail(self):
        rule = QualityRule("r", RuleType.REGEX, "t", column="code", parameters={"pattern": r"^[A-Z]{3}$"})
        data = [{"code": "AB"}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.FAIL

    def test_disabled_rule_skipped(self):
        rule = QualityRule("r", RuleType.NOT_NULL, "t", column="c", enabled=False)
        result = QualityCheck.execute(rule)
        assert result.status == CheckStatus.SKIP

    def test_simulated_pass_no_data(self):
        rule = QualityRule("r", RuleType.NOT_NULL, "t", column="c")
        result = QualityCheck.execute(rule, None)
        assert result.status == CheckStatus.PASS

    def test_pass_rate_property(self):
        result = QualityCheckResult(
            rule=QualityRule("r", RuleType.NOT_NULL, "t", column="c"),
            status=CheckStatus.FAIL,
            rows_checked=100,
            rows_failed=25,
        )
        assert result.pass_rate == 75.0

    def test_freshness_pass(self):
        rule = QualityRule("r", RuleType.FRESHNESS, "t", column="updated_at", parameters={"max_age_hours": 24})
        now = datetime.now().isoformat()
        data = [{"updated_at": now}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.PASS

    def test_freshness_fail(self):
        rule = QualityRule("r", RuleType.FRESHNESS, "t", column="updated_at", parameters={"max_age_hours": 1})
        old = (datetime.now() - timedelta(hours=48)).isoformat()
        data = [{"updated_at": old}]
        result = QualityCheck.execute(rule, data)
        assert result.status == CheckStatus.FAIL


# ── QualitySuite ──────────────────────────────────────────────────

class TestQualitySuite:
    def _make_suite(self):
        s = QualitySuite("claims_quality", description="Claims table checks")
        s.add_rule(QualityRule("nn_id", RuleType.NOT_NULL, "claims", column="id", severity=Severity.CRITICAL))
        s.add_rule(QualityRule("unique_id", RuleType.UNIQUE, "claims", column="id"))
        s.add_rule(QualityRule("pii_email", RuleType.PII_CHECK, "claims", column="claimant_email"))
        return s

    def test_add_and_get_rule(self):
        s = self._make_suite()
        assert s.get_rule("nn_id") is not None
        assert s.get_rule("nope") is None

    def test_remove_rule(self):
        s = self._make_suite()
        assert s.remove_rule("nn_id") is True
        assert s.remove_rule("nn_id") is False

    def test_run_all_no_data(self):
        s = self._make_suite()
        results = s.run_all()
        assert len(results) == 3

    def test_run_all_with_data(self):
        s = QualitySuite("test")
        s.add_rule(QualityRule("nn", RuleType.NOT_NULL, "t", column="id"))
        data = {"t": [{"id": 1}, {"id": 2}]}
        results = s.run_all(data)
        assert results[0].status == CheckStatus.PASS

    def test_pass_rate(self):
        s = self._make_suite()
        s.run_all()
        assert s.pass_rate > 0

    def test_generate_report(self):
        s = self._make_suite()
        s.run_all()
        report = s.generate_report()
        assert report["suite_name"] == "claims_quality"
        assert "pass_rate" in report

    def test_get_failures(self):
        s = QualitySuite("test")
        s.add_rule(QualityRule("nn", RuleType.NOT_NULL, "t", column="id"))
        data = {"t": [{"id": None}]}
        s.run_all(data)
        assert len(s.get_failures()) == 1

    def test_get_critical_failures(self):
        s = QualitySuite("test")
        s.add_rule(QualityRule("nn", RuleType.NOT_NULL, "t", column="id", severity=Severity.CRITICAL))
        data = {"t": [{"id": None}]}
        s.run_all(data)
        assert len(s.get_critical_failures()) == 1


# ── DataQualityEngine ────────────────────────────────────────────

class TestDataQualityEngine:
    def test_register_and_get_suite(self):
        e = DataQualityEngine()
        e.register_suite(QualitySuite("s1"))
        assert e.get_suite("s1") is not None

    def test_remove_suite(self):
        e = DataQualityEngine()
        e.register_suite(QualitySuite("s1"))
        assert e.remove_suite("s1") is True
        assert e.remove_suite("s1") is False

    def test_run_suite(self):
        e = DataQualityEngine()
        s = QualitySuite("s1")
        s.add_rule(QualityRule("r", RuleType.NOT_NULL, "t", column="c"))
        e.register_suite(s)
        result = e.run_suite("s1")
        assert result["success"] is True

    def test_run_suite_not_found(self):
        e = DataQualityEngine()
        result = e.run_suite("missing")
        assert result["success"] is False

    def test_run_all_suites(self):
        e = DataQualityEngine()
        for name in ["s1", "s2"]:
            s = QualitySuite(name)
            s.add_rule(QualityRule("r", RuleType.NOT_NULL, name, column="c"))
            e.register_suite(s)
        results = e.run_all_suites()
        assert len(results) == 2

    def test_sla_compliance_met(self):
        e = DataQualityEngine()
        s = QualitySuite("s1")
        s.add_rule(QualityRule("r", RuleType.NOT_NULL, "t", column="c"))
        e.register_suite(s)
        e.run_suite("s1")
        e.set_sla_target("s1", 90.0)
        compliance = e.sla_compliance()
        assert compliance["s1"]["compliant"] is True

    def test_sla_compliance_not_met(self):
        e = DataQualityEngine()
        s = QualitySuite("s1")
        s.add_rule(QualityRule("r", RuleType.NOT_NULL, "t", column="id"))
        e.register_suite(s)
        data = {"t": [{"id": None}]}
        e.run_suite("s1", data)
        e.set_sla_target("s1", 100.0)
        compliance = e.sla_compliance()
        assert compliance["s1"]["compliant"] is False

    def test_get_history(self):
        e = DataQualityEngine()
        s = QualitySuite("s1")
        s.add_rule(QualityRule("r", RuleType.NOT_NULL, "t", column="c"))
        e.register_suite(s)
        e.run_suite("s1")
        e.run_suite("s1")
        assert len(e.get_history("s1")) == 2
        assert len(e.get_history()) == 2

    def test_get_summary(self):
        e = DataQualityEngine()
        s = QualitySuite("s1")
        s.add_rule(QualityRule("r", RuleType.NOT_NULL, "t", column="c"))
        e.register_suite(s)
        summary = e.get_summary()
        assert summary["total_suites"] == 1
        assert summary["total_rules"] == 1


# ── detect_pii_columns ───────────────────────────────────────────

class TestDetectPiiColumns:
    def test_detect_email(self):
        result = detect_pii_columns(["user_email", "order_id"])
        assert "user_email" in result
        assert "email" in result["user_email"]

    def test_detect_phone(self):
        result = detect_pii_columns(["phone_number"])
        assert "phone_number" in result

    def test_detect_ssn(self):
        result = detect_pii_columns(["ssn", "name"])
        assert "ssn" in result

    def test_no_pii(self):
        result = detect_pii_columns(["order_id", "total_amount", "created_at"])
        assert len(result) == 0
