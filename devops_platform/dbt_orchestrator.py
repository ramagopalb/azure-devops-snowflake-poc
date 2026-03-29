"""
DBT Project Orchestration Module

Manages DBT models, tests, sources, dependency graphs, freshness monitoring,
and run orchestration — all in pure Python without external dependencies.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Optional, Set, Any
from datetime import datetime, timedelta


class Materialization(Enum):
    TABLE = "table"
    VIEW = "view"
    INCREMENTAL = "incremental"
    EPHEMERAL = "ephemeral"


class TestType(Enum):
    SCHEMA = "schema"
    DATA = "data"
    FRESHNESS = "freshness"
    UNIQUE = "unique"
    NOT_NULL = "not_null"
    ACCEPTED_VALUES = "accepted_values"
    RELATIONSHIPS = "relationships"


class Severity(Enum):
    WARN = "warn"
    ERROR = "error"


class RunStatus(Enum):
    SUCCESS = "success"
    ERROR = "error"
    SKIPPED = "skipped"
    PARTIAL = "partial"


@dataclass
class DbtModel:
    name: str
    materialization: Materialization = Materialization.VIEW
    schema: str = "public"
    depends_on: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    description: str = ""
    columns: List[Dict[str, str]] = field(default_factory=list)
    sql: str = ""
    enabled: bool = True

    def to_yaml_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "name": self.name,
            "config": {
                "materialized": self.materialization.value,
                "schema": self.schema,
            },
        }
        if self.tags:
            d["config"]["tags"] = self.tags
        if self.description:
            d["description"] = self.description
        if self.columns:
            d["columns"] = self.columns
        if not self.enabled:
            d["config"]["enabled"] = False
        return d


@dataclass
class DbtTest:
    name: str
    model: str
    test_type: TestType = TestType.SCHEMA
    severity: Severity = Severity.ERROR
    column: str = ""
    config: Dict[str, Any] = field(default_factory=dict)

    def to_yaml_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "name": self.name,
            "model": self.model,
            "test_type": self.test_type.value,
            "severity": self.severity.value,
        }
        if self.column:
            d["column"] = self.column
        if self.config:
            d["config"] = self.config
        return d


@dataclass
class DbtSource:
    name: str
    database: str
    schema: str
    tables: List[str] = field(default_factory=list)
    freshness_warn_after: Optional[int] = None  # minutes
    freshness_error_after: Optional[int] = None  # minutes
    loaded_at_field: str = ""
    description: str = ""

    def get_freshness_config(self) -> Optional[Dict[str, Any]]:
        if not self.freshness_warn_after and not self.freshness_error_after:
            return None
        config: Dict[str, Any] = {}
        if self.freshness_warn_after:
            config["warn_after"] = {"count": self.freshness_warn_after, "period": "minute"}
        if self.freshness_error_after:
            config["error_after"] = {"count": self.freshness_error_after, "period": "minute"}
        if self.loaded_at_field:
            config["loaded_at_field"] = self.loaded_at_field
        return config

    def to_yaml_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "name": self.name,
            "database": self.database,
            "schema": self.schema,
            "tables": [{"name": t} for t in self.tables],
        }
        freshness = self.get_freshness_config()
        if freshness:
            d["freshness"] = freshness
        if self.description:
            d["description"] = self.description
        return d


class DbtProject:
    def __init__(self, name: str = "dbt_project", version: str = "1.0.0"):
        self.name = name
        self.version = version
        self.models: List[DbtModel] = []
        self.tests: List[DbtTest] = []
        self.sources: List[DbtSource] = []
        self.vars: Dict[str, Any] = {}

    def add_model(self, model: DbtModel):
        self.models.append(model)

    def remove_model(self, name: str) -> bool:
        for i, m in enumerate(self.models):
            if m.name == name:
                self.models.pop(i)
                return True
        return False

    def get_model(self, name: str) -> Optional[DbtModel]:
        for m in self.models:
            if m.name == name:
                return m
        return None

    def add_test(self, test: DbtTest):
        self.tests.append(test)

    def remove_test(self, name: str) -> bool:
        for i, t in enumerate(self.tests):
            if t.name == name:
                self.tests.pop(i)
                return True
        return False

    def add_source(self, source: DbtSource):
        self.sources.append(source)

    def get_source(self, name: str) -> Optional[DbtSource]:
        for s in self.sources:
            if s.name == name:
                return s
        return None

    def get_dag(self) -> Dict[str, List[str]]:
        """Return the dependency graph as adjacency list."""
        dag: Dict[str, List[str]] = {}
        for model in self.models:
            dag[model.name] = list(model.depends_on)
        return dag

    def get_execution_order(self) -> List[str]:
        """Topological sort of model dependencies."""
        dag = self.get_dag()
        all_nodes = set(dag.keys())
        in_degree: Dict[str, int] = {node: 0 for node in all_nodes}

        for node, deps in dag.items():
            for dep in deps:
                if dep in in_degree:
                    in_degree[node] += 1

        queue = sorted([n for n, d in in_degree.items() if d == 0])
        order = []

        while queue:
            node = queue.pop(0)
            order.append(node)
            for other, deps in dag.items():
                if node in deps:
                    in_degree[other] -= 1
                    if in_degree[other] == 0:
                        queue.append(other)
                        queue.sort()
        return order

    def get_models_by_tag(self, tag: str) -> List[DbtModel]:
        return [m for m in self.models if tag in m.tags]

    def get_models_by_materialization(self, mat: Materialization) -> List[DbtModel]:
        return [m for m in self.models if m.materialization == mat]

    def get_freshness_config(self) -> List[Dict[str, Any]]:
        configs = []
        for source in self.sources:
            fc = source.get_freshness_config()
            if fc:
                configs.append({"source": source.name, **fc})
        return configs

    def get_tests_for_model(self, model_name: str) -> List[DbtTest]:
        return [t for t in self.tests if t.model == model_name]

    def validate(self) -> List[str]:
        issues = []
        if not self.name:
            issues.append("Project name is required")
        model_names = [m.name for m in self.models]
        if len(model_names) != len(set(model_names)):
            issues.append("Duplicate model names found")

        for model in self.models:
            for dep in model.depends_on:
                if dep not in model_names:
                    # Could be a source reference, that's okay
                    source_tables = []
                    for s in self.sources:
                        source_tables.extend(s.tables)
                    if dep not in source_tables:
                        issues.append(
                            f"Model '{model.name}' depends on unknown model/source '{dep}'"
                        )

        for test in self.tests:
            if test.model not in model_names:
                issues.append(f"Test '{test.name}' references unknown model '{test.model}'")

        return issues

    def to_project_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "models": [m.to_yaml_dict() for m in self.models],
            "sources": [s.to_yaml_dict() for s in self.sources],
            "tests": [t.to_yaml_dict() for t in self.tests],
            "vars": self.vars,
        }

    def get_stats(self) -> Dict[str, Any]:
        mat_counts = {}
        for m in self.models:
            key = m.materialization.value
            mat_counts[key] = mat_counts.get(key, 0) + 1

        return {
            "total_models": len(self.models),
            "total_tests": len(self.tests),
            "total_sources": len(self.sources),
            "materializations": mat_counts,
            "tags": list(set(tag for m in self.models for tag in m.tags)),
        }


class DbtRunner:
    """Simulates dbt command execution and returns structured results."""

    def __init__(self, project: DbtProject):
        self.project = project
        self.run_history: List[Dict[str, Any]] = []

    def run(
        self,
        models: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
        full_refresh: bool = False,
    ) -> Dict[str, Any]:
        target_models = self._resolve_targets(models, tags)
        results = []
        for model in target_models:
            if not model.enabled:
                results.append({
                    "model": model.name,
                    "status": RunStatus.SKIPPED.value,
                    "message": "Model is disabled",
                })
            else:
                results.append({
                    "model": model.name,
                    "status": RunStatus.SUCCESS.value,
                    "materialization": model.materialization.value,
                    "rows_affected": 1000,
                    "execution_time_seconds": 2.5,
                })

        run_result = {
            "command": "run",
            "timestamp": datetime.now().isoformat(),
            "full_refresh": full_refresh,
            "total_models": len(results),
            "success": sum(1 for r in results if r["status"] == RunStatus.SUCCESS.value),
            "errors": sum(1 for r in results if r["status"] == RunStatus.ERROR.value),
            "skipped": sum(1 for r in results if r["status"] == RunStatus.SKIPPED.value),
            "results": results,
            "status": RunStatus.SUCCESS.value,
        }
        self.run_history.append(run_result)
        return run_result

    def test(
        self,
        models: Optional[List[str]] = None,
        severity: Optional[Severity] = None,
    ) -> Dict[str, Any]:
        target_tests = self.project.tests
        if models:
            target_tests = [t for t in target_tests if t.model in models]
        if severity:
            target_tests = [t for t in target_tests if t.severity == severity]

        results = []
        for test in target_tests:
            results.append({
                "test": test.name,
                "model": test.model,
                "status": "pass",
                "test_type": test.test_type.value,
                "severity": test.severity.value,
                "failures": 0,
            })

        test_result = {
            "command": "test",
            "timestamp": datetime.now().isoformat(),
            "total_tests": len(results),
            "passed": len(results),
            "failed": 0,
            "warned": 0,
            "results": results,
            "status": RunStatus.SUCCESS.value,
        }
        self.run_history.append(test_result)
        return test_result

    def compile(self) -> Dict[str, Any]:
        compiled = []
        for model in self.project.models:
            compiled.append({
                "model": model.name,
                "compiled_sql": model.sql or f"SELECT * FROM {model.schema}.{model.name}",
            })
        result = {
            "command": "compile",
            "timestamp": datetime.now().isoformat(),
            "total_compiled": len(compiled),
            "compiled_models": compiled,
            "status": RunStatus.SUCCESS.value,
        }
        self.run_history.append(result)
        return result

    def docs_generate(self) -> Dict[str, Any]:
        catalog = {
            "models": {
                m.name: {
                    "description": m.description,
                    "materialization": m.materialization.value,
                    "schema": m.schema,
                    "columns": m.columns,
                    "depends_on": m.depends_on,
                    "tags": m.tags,
                }
                for m in self.project.models
            },
            "sources": {
                s.name: {
                    "database": s.database,
                    "schema": s.schema,
                    "tables": s.tables,
                    "freshness": s.get_freshness_config(),
                }
                for s in self.project.sources
            },
        }
        result = {
            "command": "docs_generate",
            "timestamp": datetime.now().isoformat(),
            "catalog": catalog,
            "total_models": len(self.project.models),
            "total_sources": len(self.project.sources),
            "status": RunStatus.SUCCESS.value,
        }
        self.run_history.append(result)
        return result

    def freshness_check(self) -> Dict[str, Any]:
        results = []
        for source in self.project.sources:
            freshness_config = source.get_freshness_config()
            if freshness_config:
                for table in source.tables:
                    results.append({
                        "source": source.name,
                        "table": table,
                        "status": "pass",
                        "max_loaded_at": datetime.now().isoformat(),
                        "snapshotted_at": datetime.now().isoformat(),
                        "age_minutes": 5,
                        "freshness_config": freshness_config,
                    })

        result = {
            "command": "freshness_check",
            "timestamp": datetime.now().isoformat(),
            "total_checked": len(results),
            "passed": len(results),
            "warned": 0,
            "errored": 0,
            "results": results,
            "status": RunStatus.SUCCESS.value,
        }
        self.run_history.append(result)
        return result

    def seed(self, select: Optional[List[str]] = None) -> Dict[str, Any]:
        result = {
            "command": "seed",
            "timestamp": datetime.now().isoformat(),
            "seeds_loaded": select or ["all_seeds"],
            "status": RunStatus.SUCCESS.value,
        }
        self.run_history.append(result)
        return result

    def snapshot(self) -> Dict[str, Any]:
        result = {
            "command": "snapshot",
            "timestamp": datetime.now().isoformat(),
            "snapshots_taken": len(self.project.models),
            "status": RunStatus.SUCCESS.value,
        }
        self.run_history.append(result)
        return result

    def get_run_history(self) -> List[Dict[str, Any]]:
        return list(self.run_history)

    def _resolve_targets(
        self,
        models: Optional[List[str]] = None,
        tags: Optional[List[str]] = None,
    ) -> List[DbtModel]:
        targets = self.project.models
        if models:
            targets = [m for m in targets if m.name in models]
        if tags:
            targets = [m for m in targets if any(t in m.tags for t in tags)]
        return targets
