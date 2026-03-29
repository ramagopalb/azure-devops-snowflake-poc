"""Tests for DBT Orchestrator Module — 38 tests."""

import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from devops_platform.dbt_orchestrator import (
    DbtModel,
    DbtTest,
    DbtSource,
    DbtProject,
    DbtRunner,
    Materialization,
    TestType,
    Severity,
    RunStatus,
)


# ── DbtModel ──────────────────────────────────────────────────────

class TestDbtModel:
    def test_create_default(self):
        m = DbtModel("stg_orders")
        assert m.name == "stg_orders"
        assert m.materialization == Materialization.VIEW

    def test_to_yaml_dict(self):
        m = DbtModel("stg_orders", materialization=Materialization.TABLE, tags=["staging"])
        d = m.to_yaml_dict()
        assert d["name"] == "stg_orders"
        assert d["config"]["materialized"] == "table"
        assert "staging" in d["config"]["tags"]

    def test_disabled_model(self):
        m = DbtModel("old_model", enabled=False)
        d = m.to_yaml_dict()
        assert d["config"]["enabled"] is False

    def test_with_description(self):
        m = DbtModel("model", description="My model")
        d = m.to_yaml_dict()
        assert d["description"] == "My model"

    def test_with_columns(self):
        m = DbtModel("model", columns=[{"name": "id", "type": "int"}])
        d = m.to_yaml_dict()
        assert len(d["columns"]) == 1


# ── DbtTest ───────────────────────────────────────────────────────

class TestDbtTest:
    def test_create(self):
        t = DbtTest("not_null_id", "orders", TestType.NOT_NULL, column="id")
        assert t.name == "not_null_id"
        assert t.severity == Severity.ERROR

    def test_to_yaml_dict(self):
        t = DbtTest("unique_id", "orders", TestType.UNIQUE, column="id")
        d = t.to_yaml_dict()
        assert d["test_type"] == "unique"
        assert d["column"] == "id"

    def test_warn_severity(self):
        t = DbtTest("warn_test", "m", severity=Severity.WARN)
        assert t.to_yaml_dict()["severity"] == "warn"


# ── DbtSource ─────────────────────────────────────────────────────

class TestDbtSource:
    def test_create(self):
        s = DbtSource("raw", "RAW_DB", "PUBLIC", tables=["events", "users"])
        assert s.name == "raw"
        assert len(s.tables) == 2

    def test_freshness_config(self):
        s = DbtSource("raw", "DB", "S", freshness_warn_after=30, freshness_error_after=60, loaded_at_field="ts")
        fc = s.get_freshness_config()
        assert fc["warn_after"]["count"] == 30
        assert fc["error_after"]["count"] == 60

    def test_no_freshness(self):
        s = DbtSource("raw", "DB", "S")
        assert s.get_freshness_config() is None

    def test_to_yaml_dict(self):
        s = DbtSource("raw", "DB", "S", tables=["t1"], description="Raw data")
        d = s.to_yaml_dict()
        assert d["description"] == "Raw data"
        assert len(d["tables"]) == 1


# ── DbtProject ────────────────────────────────────────────────────

class TestDbtProject:
    def _make_project(self):
        p = DbtProject("insurance_dbt")
        p.add_model(DbtModel("stg_claims", Materialization.VIEW, depends_on=[]))
        p.add_model(DbtModel("stg_policies", Materialization.VIEW, depends_on=[]))
        p.add_model(DbtModel("int_claims_enriched", Materialization.TABLE, depends_on=["stg_claims", "stg_policies"]))
        p.add_model(DbtModel("fct_claims", Materialization.INCREMENTAL, depends_on=["int_claims_enriched"], tags=["finance"]))
        p.add_test(DbtTest("not_null_claim_id", "fct_claims", TestType.NOT_NULL, column="claim_id"))
        p.add_source(DbtSource("raw", "RAW_DB", "PUBLIC", tables=["claims", "policies"]))
        return p

    def test_add_and_get_model(self):
        p = self._make_project()
        assert p.get_model("stg_claims") is not None
        assert p.get_model("nonexistent") is None

    def test_remove_model(self):
        p = self._make_project()
        assert p.remove_model("stg_claims") is True
        assert p.remove_model("stg_claims") is False

    def test_add_and_remove_test(self):
        p = self._make_project()
        assert len(p.tests) == 1
        p.remove_test("not_null_claim_id")
        assert len(p.tests) == 0

    def test_get_dag(self):
        p = self._make_project()
        dag = p.get_dag()
        assert "fct_claims" in dag
        assert "int_claims_enriched" in dag["fct_claims"]

    def test_execution_order(self):
        p = self._make_project()
        order = p.get_execution_order()
        assert order.index("stg_claims") < order.index("int_claims_enriched")
        assert order.index("int_claims_enriched") < order.index("fct_claims")

    def test_get_models_by_tag(self):
        p = self._make_project()
        finance = p.get_models_by_tag("finance")
        assert len(finance) == 1
        assert finance[0].name == "fct_claims"

    def test_get_models_by_materialization(self):
        p = self._make_project()
        views = p.get_models_by_materialization(Materialization.VIEW)
        assert len(views) == 2

    def test_freshness_config(self):
        p = DbtProject()
        p.add_source(DbtSource("raw", "DB", "S", freshness_warn_after=30, freshness_error_after=60, loaded_at_field="ts"))
        configs = p.get_freshness_config()
        assert len(configs) == 1

    def test_get_tests_for_model(self):
        p = self._make_project()
        tests = p.get_tests_for_model("fct_claims")
        assert len(tests) == 1

    def test_validate_valid(self):
        p = self._make_project()
        assert p.validate() == []

    def test_validate_duplicate_models(self):
        p = DbtProject()
        p.add_model(DbtModel("m"))
        p.add_model(DbtModel("m"))
        assert any("Duplicate" in i for i in p.validate())

    def test_validate_unknown_dependency(self):
        p = DbtProject()
        p.add_model(DbtModel("m", depends_on=["nonexistent"]))
        assert any("unknown" in i.lower() for i in p.validate())

    def test_validate_unknown_test_model(self):
        p = DbtProject()
        p.add_test(DbtTest("t", "nonexistent"))
        assert any("unknown" in i.lower() for i in p.validate())

    def test_to_project_dict(self):
        p = self._make_project()
        d = p.to_project_dict()
        assert d["name"] == "insurance_dbt"
        assert len(d["models"]) == 4

    def test_get_stats(self):
        p = self._make_project()
        stats = p.get_stats()
        assert stats["total_models"] == 4
        assert stats["total_tests"] == 1

    def test_get_source(self):
        p = self._make_project()
        assert p.get_source("raw") is not None
        assert p.get_source("nope") is None


# ── DbtRunner ─────────────────────────────────────────────────────

class TestDbtRunner:
    def _make_runner(self):
        p = DbtProject("test")
        p.add_model(DbtModel("m1", tags=["core"]))
        p.add_model(DbtModel("m2", enabled=False))
        p.add_model(DbtModel("m3", tags=["core"]))
        p.add_test(DbtTest("t1", "m1", TestType.NOT_NULL, column="id"))
        p.add_test(DbtTest("t2", "m1", TestType.UNIQUE, column="id"))
        p.add_source(DbtSource("src", "DB", "S", tables=["raw"], freshness_warn_after=30, freshness_error_after=60, loaded_at_field="ts"))
        return DbtRunner(p)

    def test_run_all(self):
        r = self._make_runner()
        result = r.run()
        assert result["status"] == "success"
        assert result["total_models"] == 3

    def test_run_specific_models(self):
        r = self._make_runner()
        result = r.run(models=["m1"])
        assert result["total_models"] == 1

    def test_run_by_tag(self):
        r = self._make_runner()
        result = r.run(tags=["core"])
        assert result["total_models"] == 2

    def test_run_skips_disabled(self):
        r = self._make_runner()
        result = r.run()
        skipped = [x for x in result["results"] if x["status"] == "skipped"]
        assert len(skipped) == 1

    def test_test_all(self):
        r = self._make_runner()
        result = r.test()
        assert result["total_tests"] == 2
        assert result["passed"] == 2

    def test_test_specific_model(self):
        r = self._make_runner()
        result = r.test(models=["m1"])
        assert result["total_tests"] == 2

    def test_compile(self):
        r = self._make_runner()
        result = r.compile()
        assert result["total_compiled"] == 3

    def test_docs_generate(self):
        r = self._make_runner()
        result = r.docs_generate()
        assert "m1" in result["catalog"]["models"]
        assert result["total_models"] == 3

    def test_freshness_check(self):
        r = self._make_runner()
        result = r.freshness_check()
        assert result["total_checked"] >= 1

    def test_seed(self):
        r = self._make_runner()
        result = r.seed(select=["seed_countries"])
        assert result["status"] == "success"

    def test_snapshot(self):
        r = self._make_runner()
        result = r.snapshot()
        assert result["status"] == "success"

    def test_run_history(self):
        r = self._make_runner()
        r.run()
        r.test()
        assert len(r.get_run_history()) == 2
