"""Tests for Terraform Deployer Module — 30 tests."""

import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from devops_platform.terraform_deployer import (
    TerraformModule,
    TerraformState,
    TerraformResource,
    TerraformPlan,
    TerraformDeployer,
    TerraformModuleLibrary,
    ResourceAction,
    DeploymentStatus,
    ResourceChange,
)


# ── TerraformModule ──────────────────────────────────────────────

class TestTerraformModule:
    def test_create(self):
        m = TerraformModule("vpc", "hashicorp/aws//modules/vpc")
        assert m.name == "vpc"

    def test_validate_valid(self):
        m = TerraformModule("vpc", "source")
        assert m.validate() == []

    def test_validate_no_name(self):
        m = TerraformModule("", "source")
        assert any("name" in i.lower() for i in m.validate())

    def test_validate_no_source(self):
        m = TerraformModule("vpc", "")
        assert any("source" in i.lower() for i in m.validate())

    def test_to_hcl_dict(self):
        m = TerraformModule("vpc", "src", variables={"cidr": "10.0.0.0/16"})
        d = m.to_hcl_dict()
        assert d["module"]["vpc"]["source"] == "src"
        assert d["module"]["vpc"]["cidr"] == "10.0.0.0/16"

    def test_fingerprint(self):
        m = TerraformModule("vpc", "src", variables={"a": "1"})
        fp = m.get_fingerprint()
        assert len(fp) == 12
        # Same config = same fingerprint
        m2 = TerraformModule("vpc", "src", variables={"a": "1"})
        assert m.get_fingerprint() == m2.get_fingerprint()

    def test_fingerprint_changes(self):
        m1 = TerraformModule("vpc", "src", variables={"a": "1"})
        m2 = TerraformModule("vpc", "src", variables={"a": "2"})
        assert m1.get_fingerprint() != m2.get_fingerprint()


# ── TerraformState ────────────────────────────────────────────────

class TestTerraformState:
    def test_add_resource(self):
        s = TerraformState()
        s.add_resource(TerraformResource("module.vpc", "module", "vpc"))
        assert len(s.resources) == 1
        assert s.serial == 1

    def test_remove_resource(self):
        s = TerraformState()
        s.add_resource(TerraformResource("module.vpc", "module", "vpc"))
        assert s.remove_resource("module.vpc") is True
        assert s.remove_resource("module.vpc") is False

    def test_get_resource(self):
        s = TerraformState()
        s.add_resource(TerraformResource("module.vpc", "module", "vpc"))
        assert s.get_resource("module.vpc") is not None
        assert s.get_resource("missing") is None

    def test_list_resources(self):
        s = TerraformState()
        s.add_resource(TerraformResource("module.a", "module", "a"))
        s.add_resource(TerraformResource("module.b", "module", "b"))
        assert s.list_resources() == ["module.a", "module.b"]

    def test_to_dict(self):
        s = TerraformState()
        s.add_resource(TerraformResource("module.vpc", "module", "vpc", {"cidr": "10.0.0.0/16"}))
        d = s.to_dict()
        assert d["version"] == 4
        assert len(d["resources"]) == 1


# ── TerraformPlan ─────────────────────────────────────────────────

class TestTerraformPlan:
    def test_summary(self):
        p = TerraformPlan(changes=[
            ResourceChange("a", ResourceAction.CREATE),
            ResourceChange("b", ResourceAction.UPDATE),
            ResourceChange("c", ResourceAction.DELETE),
        ], has_changes=True)
        s = p.summary()
        assert s["create"] == 1
        assert s["update"] == 1
        assert s["delete"] == 1

    def test_to_dict(self):
        p = TerraformPlan(changes=[], has_changes=False, timestamp="now")
        d = p.to_dict()
        assert d["has_changes"] is False


# ── TerraformDeployer ────────────────────────────────────────────

class TestTerraformDeployer:
    def test_add_module(self):
        d = TerraformDeployer()
        result = d.add_module(TerraformModule("vpc", "src"))
        assert result["success"] is True

    def test_add_invalid_module(self):
        d = TerraformDeployer()
        result = d.add_module(TerraformModule("", ""))
        assert result["success"] is False

    def test_remove_module(self):
        d = TerraformDeployer()
        d.add_module(TerraformModule("vpc", "src"))
        assert d.remove_module("vpc") is True
        assert d.remove_module("vpc") is False

    def test_init(self):
        d = TerraformDeployer()
        result = d.init()
        assert result["success"] is True
        assert d._initialized is True

    def test_plan_new_resources(self):
        d = TerraformDeployer()
        d.add_module(TerraformModule("vpc", "src", variables={"cidr": "10.0.0.0/16"}))
        plan = d.plan()
        assert plan.has_changes is True
        assert len(plan.changes) == 1
        assert plan.changes[0].action == ResourceAction.CREATE

    def test_plan_no_changes(self):
        d = TerraformDeployer()
        d.add_module(TerraformModule("vpc", "src", variables={"cidr": "10.0.0.0/16"}))
        d.apply()
        plan = d.plan()
        assert plan.has_changes is False

    def test_apply(self):
        d = TerraformDeployer()
        d.add_module(TerraformModule("vpc", "src"))
        result = d.apply()
        assert result["success"] is True
        assert result["total_changes"] == 1
        assert d.status == DeploymentStatus.APPLIED

    def test_apply_update(self):
        d = TerraformDeployer()
        d.add_module(TerraformModule("vpc", "src", variables={"cidr": "10.0.0.0/16"}))
        d.apply()
        d.modules["vpc"].variables["cidr"] = "10.1.0.0/16"
        result = d.apply()
        assert result["total_changes"] == 1

    def test_destroy(self):
        d = TerraformDeployer()
        d.add_module(TerraformModule("vpc", "src"))
        d.apply()
        result = d.destroy()
        assert result["success"] is True
        assert result["total_destroyed"] == 1
        assert d.status == DeploymentStatus.DESTROYED

    def test_drift_detect_no_drift(self):
        d = TerraformDeployer()
        d.add_module(TerraformModule("vpc", "src", variables={"a": "1"}))
        d.apply()
        drift = d.drift_detect()
        assert drift["has_drift"] is False

    def test_drift_detect_changed(self):
        d = TerraformDeployer()
        d.add_module(TerraformModule("vpc", "src", variables={"a": "1"}))
        d.apply()
        d.modules["vpc"].variables["a"] = "2"
        drift = d.drift_detect()
        assert drift["has_drift"] is True

    def test_drift_detect_orphaned(self):
        d = TerraformDeployer()
        d.add_module(TerraformModule("vpc", "src"))
        d.apply()
        d.remove_module("vpc")
        drift = d.drift_detect()
        assert drift["has_drift"] is True
        assert drift["drifts"][0]["type"] == "orphaned"

    def test_output(self):
        d = TerraformDeployer()
        d.add_module(TerraformModule("vpc", "src", outputs={"id": "VPC ID"}))
        outs = d.output()
        assert "vpc.id" in outs

    def test_get_status(self):
        d = TerraformDeployer()
        status = d.get_status()
        assert status["status"] == "pending"


# ── TerraformModuleLibrary ───────────────────────────────────────

class TestTerraformModuleLibrary:
    def test_azure_snowflake_account(self):
        m = TerraformModuleLibrary.azure_snowflake_account()
        assert m.name == "snowflake_account"
        assert "Snowflake-Labs" in m.source

    def test_azure_devops_project(self):
        m = TerraformModuleLibrary.azure_devops_project()
        assert m.name == "devops_project"

    def test_azure_key_vault(self):
        m = TerraformModuleLibrary.azure_key_vault()
        assert m.name == "key_vault"
        assert m.variables["purge_protection_enabled"] is True

    def test_azure_storage_account(self):
        m = TerraformModuleLibrary.azure_storage_account()
        assert m.name == "storage_account"

    def test_snowflake_warehouse(self):
        m = TerraformModuleLibrary.snowflake_warehouse()
        assert m.name == "snowflake_warehouse"
