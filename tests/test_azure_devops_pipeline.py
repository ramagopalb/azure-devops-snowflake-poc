"""Tests for Azure DevOps Pipeline Management Module — 38 tests."""

import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from devops_platform.azure_devops_pipeline import (
    PipelineStage,
    PipelineVariable,
    VariableGroup,
    ApprovalGate,
    AzureDevOpsPipeline,
    PipelineFactory,
    PipelineArtifact,
    StageCondition,
)


# ── PipelineVariable ──────────────────────────────────────────────

class TestPipelineVariable:
    def test_create_variable(self):
        v = PipelineVariable("DB_HOST", "localhost")
        assert v.name == "DB_HOST"
        assert v.value == "localhost"
        assert v.is_secret is False

    def test_secret_variable(self):
        v = PipelineVariable("PASSWORD", "s3cret", is_secret=True)
        assert v.is_secret is True

    def test_allow_override(self):
        v = PipelineVariable("ENV", "dev", allow_override=True)
        assert v.allow_override is True


# ── VariableGroup ─────────────────────────────────────────────────

class TestVariableGroup:
    def test_create_group(self):
        g = VariableGroup("my-group")
        assert g.name == "my-group"
        assert len(g.variables) == 0

    def test_add_variable(self):
        g = VariableGroup("grp")
        g.add_variable(PipelineVariable("A", "1"))
        assert len(g.variables) == 1

    def test_get_variable(self):
        g = VariableGroup("grp")
        g.add_variable(PipelineVariable("X", "42"))
        assert g.get_variable("X").value == "42"
        assert g.get_variable("Y") is None

    def test_remove_variable(self):
        g = VariableGroup("grp")
        g.add_variable(PipelineVariable("X", "42"))
        assert g.remove_variable("X") is True
        assert g.remove_variable("X") is False
        assert len(g.variables) == 0


# ── ApprovalGate ──────────────────────────────────────────────────

class TestApprovalGate:
    def test_valid_gate(self):
        gate = ApprovalGate("Deploy", approvers=["admin@co.com"])
        assert gate.validate() == []

    def test_no_approvers(self):
        gate = ApprovalGate("Deploy")
        issues = gate.validate()
        assert any("no approvers" in i for i in issues)

    def test_min_approvers_exceeds_list(self):
        gate = ApprovalGate("Deploy", approvers=["a@b.com"], min_approvers=3)
        issues = gate.validate()
        assert any("3" in i for i in issues)

    def test_invalid_timeout(self):
        gate = ApprovalGate("Deploy", approvers=["a@b.com"], timeout_hours=-1)
        issues = gate.validate()
        assert any("timeout" in i.lower() for i in issues)


# ── PipelineStage ─────────────────────────────────────────────────

class TestPipelineStage:
    def test_create_stage(self):
        s = PipelineStage("Build")
        assert s.name == "Build"
        assert s.jobs == []

    def test_add_job(self):
        s = PipelineStage("Build")
        s.add_job({"job": "compile", "steps": []})
        assert len(s.jobs) == 1

    def test_to_yaml_dict_basic(self):
        s = PipelineStage("Build", jobs=[{"job": "compile", "steps": []}])
        d = s.to_yaml_dict()
        assert d["stage"] == "Build"
        assert "jobs" in d

    def test_to_yaml_dict_with_depends(self):
        s = PipelineStage("Deploy", depends_on=["Build"])
        d = s.to_yaml_dict()
        assert d["dependsOn"] == ["Build"]

    def test_to_yaml_dict_with_condition(self):
        s = PipelineStage("Rollback", condition=StageCondition.FAILED)
        d = s.to_yaml_dict()
        assert d["condition"] == "failed()"

    def test_to_yaml_dict_with_variables(self):
        s = PipelineStage("Build", variables=[PipelineVariable("V", "1")])
        d = s.to_yaml_dict()
        assert d["variables"]["V"] == "1"

    def test_empty_jobs_placeholder(self):
        s = PipelineStage("Empty")
        d = s.to_yaml_dict()
        assert d["jobs"][0]["job"] == "placeholder"


# ── AzureDevOpsPipeline ──────────────────────────────────────────

class TestAzureDevOpsPipeline:
    def test_create_pipeline(self):
        p = AzureDevOpsPipeline("test-pipe")
        assert p.name == "test-pipe"
        assert p.triggers == ["main"]

    def test_add_and_get_stage(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("Build"))
        assert p.get_stage("Build") is not None
        assert p.get_stage("Deploy") is None

    def test_remove_stage(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("Build"))
        assert p.remove_stage("Build") is True
        assert p.remove_stage("Build") is False

    def test_validate_empty_pipeline(self):
        p = AzureDevOpsPipeline("p")
        issues = p.validate()
        assert any("at least one stage" in i for i in issues)

    def test_validate_no_name(self):
        p = AzureDevOpsPipeline("")
        issues = p.validate()
        assert any("name" in i.lower() for i in issues)

    def test_validate_duplicate_stages(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("Build", jobs=[{"job": "j", "steps": []}]))
        p.add_stage(PipelineStage("Build", jobs=[{"job": "j", "steps": []}]))
        issues = p.validate()
        assert any("Duplicate" in i for i in issues)

    def test_validate_unknown_dependency(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("Deploy", depends_on=["NonExistent"], jobs=[{"job": "j", "steps": []}]))
        issues = p.validate()
        assert any("unknown stage" in i.lower() for i in issues)

    def test_validate_empty_jobs_warning(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("Build"))
        issues = p.validate()
        assert any("no jobs" in i.lower() for i in issues)

    def test_generate_yaml(self):
        p = AzureDevOpsPipeline("p", trigger_branches=["main"])
        p.add_stage(PipelineStage("Build", jobs=[{"job": "j", "steps": []}]))
        y = p.generate_yaml()
        assert y["name"] == "p"
        assert "stages" in y
        assert y["trigger"]["branches"]["include"] == ["main"]

    def test_generate_yaml_with_variable_groups(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("Build", jobs=[{"job": "j", "steps": []}]))
        p.add_variable_group(VariableGroup("creds"))
        y = p.generate_yaml()
        assert any(v["group"] == "creds" for v in y["variables"])

    def test_generate_yaml_with_pr_triggers(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("B", jobs=[{"job": "j", "steps": []}]))
        p.set_pr_triggers(["develop"])
        y = p.generate_yaml()
        assert y["pr"]["branches"]["include"] == ["develop"]

    def test_generate_yaml_with_schedules(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("B", jobs=[{"job": "j", "steps": []}]))
        p.add_schedule("0 0 * * *", ["main"])
        y = p.generate_yaml()
        assert len(y["schedules"]) == 1

    def test_generate_yaml_with_artifacts(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("B", jobs=[{"job": "j", "steps": []}]))
        p.add_artifact(PipelineArtifact("build-output", "$(Build.ArtifactStagingDirectory)"))
        y = p.generate_yaml()
        assert len(y["artifacts"]) == 1

    def test_execution_order_linear(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("C", depends_on=["B"]))
        p.add_stage(PipelineStage("B", depends_on=["A"]))
        p.add_stage(PipelineStage("A"))
        order = p.get_execution_order()
        assert order.index("A") < order.index("B") < order.index("C")

    def test_execution_order_parallel(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("A"))
        p.add_stage(PipelineStage("B"))
        order = p.get_execution_order()
        assert set(order) == {"A", "B"}

    def test_clone_pipeline(self):
        p = AzureDevOpsPipeline("original")
        p.add_stage(PipelineStage("Build", jobs=[{"job": "j", "steps": []}]))
        clone = p.clone("copy")
        assert clone.name == "copy"
        assert len(clone.stages) == 1
        clone.stages[0].name = "Modified"
        assert p.stages[0].name == "Build"

    def test_approval_gate_unknown_stage(self):
        p = AzureDevOpsPipeline("p")
        p.add_stage(PipelineStage("Build", jobs=[{"job": "j", "steps": []}]))
        p.add_approval_gate(ApprovalGate("NonExistent", approvers=["a@b.com"]))
        issues = p.validate()
        assert any("unknown stage" in i.lower() for i in issues)


# ── PipelineFactory ───────────────────────────────────────────────

class TestPipelineFactory:
    def test_snowflake_migration_pipeline(self):
        p = PipelineFactory.build_snowflake_migration_pipeline()
        assert "snowflake-migration" in p.name
        assert len(p.stages) == 3
        assert p.validate() == []

    def test_snowflake_migration_custom_env(self):
        p = PipelineFactory.build_snowflake_migration_pipeline("staging")
        assert "staging" in p.name

    def test_dbt_pipeline(self):
        p = PipelineFactory.build_dbt_pipeline()
        assert len(p.stages) == 4
        assert p.validate() == []

    def test_terraform_pipeline(self):
        p = PipelineFactory.build_terraform_pipeline()
        assert len(p.stages) == 3
        assert len(p.approval_gates) == 1
        assert p.validate() == []

    def test_full_data_platform_pipeline(self):
        p = PipelineFactory.build_full_data_platform_pipeline()
        assert len(p.stages) == 4
        order = p.get_execution_order()
        assert order[0] == "Infrastructure"
        assert p.validate() == []
