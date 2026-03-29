"""
Azure DevOps Pipeline Management Module

Provides YAML pipeline generation, multi-stage pipelines, variable groups,
approval gates, and artifact management for Azure DevOps CI/CD workflows.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Optional, Any
import copy


class StageCondition(Enum):
    ALWAYS = "always()"
    SUCCEEDED = "succeeded()"
    FAILED = "failed()"
    CANCELED = "canceled()"
    SUCCEEDED_OR_FAILED = "succeededOrFailed()"


@dataclass
class PipelineVariable:
    name: str
    value: str
    is_secret: bool = False
    allow_override: bool = False


@dataclass
class VariableGroup:
    name: str
    variables: List[PipelineVariable] = field(default_factory=list)
    description: str = ""

    def add_variable(self, variable: PipelineVariable):
        self.variables.append(variable)

    def get_variable(self, name: str) -> Optional[PipelineVariable]:
        for v in self.variables:
            if v.name == name:
                return v
        return None

    def remove_variable(self, name: str) -> bool:
        for i, v in enumerate(self.variables):
            if v.name == name:
                self.variables.pop(i)
                return True
        return False


@dataclass
class ApprovalGate:
    stage_name: str
    approvers: List[str] = field(default_factory=list)
    timeout_hours: int = 72
    min_approvers: int = 1
    instructions: str = ""

    def validate(self) -> List[str]:
        issues = []
        if not self.approvers:
            issues.append(f"Approval gate for '{self.stage_name}' has no approvers")
        if self.min_approvers > len(self.approvers):
            issues.append(
                f"Approval gate for '{self.stage_name}' requires {self.min_approvers} "
                f"approvers but only {len(self.approvers)} are configured"
            )
        if self.timeout_hours <= 0:
            issues.append(f"Approval gate for '{self.stage_name}' has invalid timeout")
        return issues


@dataclass
class PipelineStage:
    name: str
    jobs: List[Dict[str, Any]] = field(default_factory=list)
    depends_on: List[str] = field(default_factory=list)
    condition: Optional[StageCondition] = None
    variables: List[PipelineVariable] = field(default_factory=list)
    pool: str = "ubuntu-latest"

    def add_job(self, job: Dict[str, Any]):
        self.jobs.append(job)

    def to_yaml_dict(self) -> Dict[str, Any]:
        stage_dict: Dict[str, Any] = {
            "stage": self.name,
            "pool": {"vmImage": self.pool},
            "jobs": self.jobs if self.jobs else [{"job": "placeholder", "steps": []}],
        }
        if self.depends_on:
            stage_dict["dependsOn"] = self.depends_on
        if self.condition:
            stage_dict["condition"] = self.condition.value
        if self.variables:
            stage_dict["variables"] = {
                v.name: v.value for v in self.variables
            }
        return stage_dict


@dataclass
class PipelineArtifact:
    name: str
    path: str
    artifact_type: str = "pipeline"  # pipeline, build, or filepath


class AzureDevOpsPipeline:
    def __init__(self, name: str, trigger_branches: Optional[List[str]] = None):
        self.name = name
        self.stages: List[PipelineStage] = []
        self.variable_groups: List[VariableGroup] = []
        self.approval_gates: List[ApprovalGate] = []
        self.artifacts: List[PipelineArtifact] = []
        self.triggers = trigger_branches or ["main"]
        self.pr_triggers: List[str] = []
        self.schedules: List[Dict[str, Any]] = []

    def add_stage(self, stage: PipelineStage):
        self.stages.append(stage)

    def remove_stage(self, name: str) -> bool:
        for i, s in enumerate(self.stages):
            if s.name == name:
                self.stages.pop(i)
                return True
        return False

    def get_stage(self, name: str) -> Optional[PipelineStage]:
        for s in self.stages:
            if s.name == name:
                return s
        return None

    def add_variable_group(self, group: VariableGroup):
        self.variable_groups.append(group)

    def add_approval_gate(self, gate: ApprovalGate):
        self.approval_gates.append(gate)

    def add_artifact(self, artifact: PipelineArtifact):
        self.artifacts.append(artifact)

    def add_schedule(self, cron: str, branches: List[str], always_run: bool = False):
        self.schedules.append({
            "cron": cron,
            "displayName": f"Scheduled run ({cron})",
            "branches": {"include": branches},
            "always": always_run,
        })

    def set_pr_triggers(self, branches: List[str]):
        self.pr_triggers = branches

    def validate(self) -> List[str]:
        issues = []
        if not self.name:
            issues.append("Pipeline name is required")
        if not self.stages:
            issues.append("Pipeline must have at least one stage")

        stage_names = [s.name for s in self.stages]
        if len(stage_names) != len(set(stage_names)):
            issues.append("Duplicate stage names found")

        for stage in self.stages:
            for dep in stage.depends_on:
                if dep not in stage_names:
                    issues.append(f"Stage '{stage.name}' depends on unknown stage '{dep}'")
            if not stage.jobs:
                issues.append(f"Stage '{stage.name}' has no jobs")

        for gate in self.approval_gates:
            gate_issues = gate.validate()
            issues.extend(gate_issues)
            if gate.stage_name not in stage_names:
                issues.append(f"Approval gate references unknown stage '{gate.stage_name}'")

        # Check for circular dependencies
        visited = set()
        rec_stack = set()

        def has_cycle(stage_name):
            visited.add(stage_name)
            rec_stack.add(stage_name)
            stage = self.get_stage(stage_name)
            if stage:
                for dep in stage.depends_on:
                    if dep not in visited:
                        if has_cycle(dep):
                            return True
                    elif dep in rec_stack:
                        return True
            rec_stack.discard(stage_name)
            return False

        for s in self.stages:
            if s.name not in visited:
                if has_cycle(s.name):
                    issues.append("Circular dependency detected in pipeline stages")
                    break

        return issues

    def generate_yaml(self) -> Dict[str, Any]:
        yaml_dict: Dict[str, Any] = {
            "name": self.name,
            "trigger": {"branches": {"include": self.triggers}},
            "stages": [s.to_yaml_dict() for s in self.stages],
        }

        if self.pr_triggers:
            yaml_dict["pr"] = {"branches": {"include": self.pr_triggers}}

        if self.variable_groups:
            yaml_dict["variables"] = []
            for group in self.variable_groups:
                yaml_dict["variables"].append({"group": group.name})

        if self.schedules:
            yaml_dict["schedules"] = self.schedules

        if self.artifacts:
            yaml_dict["artifacts"] = [
                {"name": a.name, "path": a.path, "type": a.artifact_type}
                for a in self.artifacts
            ]

        return yaml_dict

    def get_execution_order(self) -> List[str]:
        """Topological sort of stages."""
        in_degree = {s.name: 0 for s in self.stages}
        for s in self.stages:
            for dep in s.depends_on:
                if dep in in_degree:
                    in_degree[s.name] += 1

        queue = [name for name, deg in in_degree.items() if deg == 0]
        order = []
        while queue:
            queue.sort()
            node = queue.pop(0)
            order.append(node)
            for s in self.stages:
                if node in s.depends_on:
                    in_degree[s.name] -= 1
                    if in_degree[s.name] == 0:
                        queue.append(s.name)
        return order

    def clone(self, new_name: str) -> "AzureDevOpsPipeline":
        new_pipeline = AzureDevOpsPipeline(new_name, list(self.triggers))
        new_pipeline.stages = [copy.deepcopy(s) for s in self.stages]
        new_pipeline.variable_groups = [copy.deepcopy(g) for g in self.variable_groups]
        new_pipeline.approval_gates = [copy.deepcopy(g) for g in self.approval_gates]
        new_pipeline.artifacts = [copy.deepcopy(a) for a in self.artifacts]
        new_pipeline.pr_triggers = list(self.pr_triggers)
        new_pipeline.schedules = [copy.deepcopy(s) for s in self.schedules]
        return new_pipeline


class PipelineFactory:
    """Factory for creating pre-configured pipelines."""

    @staticmethod
    def build_snowflake_migration_pipeline(
        environment: str = "production",
    ) -> AzureDevOpsPipeline:
        pipeline = AzureDevOpsPipeline(
            f"snowflake-migration-{environment}",
            trigger_branches=["main", "develop"],
        )

        validate_stage = PipelineStage(
            name="Validate",
            jobs=[
                {"job": "lint_sql", "steps": [{"script": "sqlfluff lint migrations/"}]},
                {"job": "dry_run", "steps": [{"script": "snowsql --dry-run"}]},
            ],
        )

        deploy_stage = PipelineStage(
            name="Deploy",
            jobs=[
                {"job": "run_migrations", "steps": [{"script": "snowsql -f migrations/"}]},
            ],
            depends_on=["Validate"],
        )

        verify_stage = PipelineStage(
            name="Verify",
            jobs=[
                {"job": "smoke_tests", "steps": [{"script": "pytest tests/smoke/"}]},
            ],
            depends_on=["Deploy"],
        )

        pipeline.add_stage(validate_stage)
        pipeline.add_stage(deploy_stage)
        pipeline.add_stage(verify_stage)

        pipeline.add_approval_gate(ApprovalGate(
            stage_name="Deploy",
            approvers=["data-team-lead@company.com"],
            timeout_hours=24,
        ))

        vg = VariableGroup("snowflake-credentials", description="Snowflake connection details")
        vg.add_variable(PipelineVariable("SNOWFLAKE_ACCOUNT", "company.snowflakecomputing.com"))
        vg.add_variable(PipelineVariable("SNOWFLAKE_PASSWORD", "***", is_secret=True))
        pipeline.add_variable_group(vg)

        return pipeline

    @staticmethod
    def build_dbt_pipeline() -> AzureDevOpsPipeline:
        pipeline = AzureDevOpsPipeline("dbt-pipeline", trigger_branches=["main"])

        install_stage = PipelineStage(
            name="Install",
            jobs=[{"job": "install_dbt", "steps": [{"script": "pip install dbt-snowflake"}]}],
        )

        build_stage = PipelineStage(
            name="Build",
            jobs=[
                {"job": "dbt_run", "steps": [{"script": "dbt run --profiles-dir ."}]},
            ],
            depends_on=["Install"],
        )

        test_stage = PipelineStage(
            name="Test",
            jobs=[
                {"job": "dbt_test", "steps": [{"script": "dbt test --profiles-dir ."}]},
            ],
            depends_on=["Build"],
        )

        docs_stage = PipelineStage(
            name="Docs",
            jobs=[
                {"job": "dbt_docs", "steps": [{"script": "dbt docs generate"}]},
            ],
            depends_on=["Test"],
        )

        pipeline.add_stage(install_stage)
        pipeline.add_stage(build_stage)
        pipeline.add_stage(test_stage)
        pipeline.add_stage(docs_stage)

        return pipeline

    @staticmethod
    def build_terraform_pipeline() -> AzureDevOpsPipeline:
        pipeline = AzureDevOpsPipeline("terraform-infra", trigger_branches=["main"])

        init_stage = PipelineStage(
            name="Init",
            jobs=[{"job": "tf_init", "steps": [{"script": "terraform init"}]}],
        )

        plan_stage = PipelineStage(
            name="Plan",
            jobs=[{"job": "tf_plan", "steps": [{"script": "terraform plan -out=tfplan"}]}],
            depends_on=["Init"],
        )

        apply_stage = PipelineStage(
            name="Apply",
            jobs=[{"job": "tf_apply", "steps": [{"script": "terraform apply tfplan"}]}],
            depends_on=["Plan"],
        )

        pipeline.add_stage(init_stage)
        pipeline.add_stage(plan_stage)
        pipeline.add_stage(apply_stage)

        pipeline.add_approval_gate(ApprovalGate(
            stage_name="Apply",
            approvers=["infra-lead@company.com", "security@company.com"],
            min_approvers=2,
            timeout_hours=48,
        ))

        return pipeline

    @staticmethod
    def build_full_data_platform_pipeline() -> AzureDevOpsPipeline:
        pipeline = AzureDevOpsPipeline(
            "data-platform-pipeline",
            trigger_branches=["main", "release/*"],
        )

        infra_stage = PipelineStage(
            name="Infrastructure",
            jobs=[
                {"job": "terraform_apply", "steps": [{"script": "terraform apply -auto-approve"}]},
            ],
        )

        migration_stage = PipelineStage(
            name="Migration",
            jobs=[
                {"job": "run_migrations", "steps": [{"script": "snowsql -f migrations/"}]},
            ],
            depends_on=["Infrastructure"],
        )

        dbt_stage = PipelineStage(
            name="DBT",
            jobs=[
                {"job": "dbt_build", "steps": [{"script": "dbt build"}]},
            ],
            depends_on=["Migration"],
        )

        quality_stage = PipelineStage(
            name="QualityGate",
            jobs=[
                {"job": "data_quality", "steps": [{"script": "python -m data_quality"}]},
            ],
            depends_on=["DBT"],
        )

        pipeline.add_stage(infra_stage)
        pipeline.add_stage(migration_stage)
        pipeline.add_stage(dbt_stage)
        pipeline.add_stage(quality_stage)

        return pipeline
