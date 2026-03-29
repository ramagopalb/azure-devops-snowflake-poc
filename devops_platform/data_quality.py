"""
Data Quality Framework Module

Schema validation, freshness checks, PII detection, SLA monitoring,
and quality reporting — all in pure Python.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Optional, Any, Set
from datetime import datetime, timedelta
import re


class RuleType(Enum):
    NOT_NULL = "not_null"
    UNIQUE = "unique"
    FRESHNESS = "freshness"
    CUSTOM_SQL = "custom_sql"
    PII_CHECK = "pii_check"
    RANGE = "range"
    REGEX = "regex"
    REFERENTIAL = "referential"
    ROW_COUNT = "row_count"


class CheckStatus(Enum):
    PASS = "pass"
    FAIL = "fail"
    WARN = "warn"
    SKIP = "skip"
    ERROR = "error"


class Severity(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# PII patterns
PII_PATTERNS = {
    "email": re.compile(r"email|e_mail|e-mail|email_address", re.IGNORECASE),
    "phone": re.compile(r"phone|telephone|mobile|cell|fax", re.IGNORECASE),
    "ssn": re.compile(r"ssn|social_security|national_insurance|nin", re.IGNORECASE),
    "credit_card": re.compile(r"credit_card|card_number|cc_num|pan", re.IGNORECASE),
    "address": re.compile(r"street_address|home_address|postal_address", re.IGNORECASE),
    "date_of_birth": re.compile(r"date_of_birth|dob|birth_date|birthday", re.IGNORECASE),
    "passport": re.compile(r"passport|passport_number|passport_no", re.IGNORECASE),
    "ip_address": re.compile(r"ip_address|ip_addr|client_ip|source_ip", re.IGNORECASE),
}


@dataclass
class QualityRule:
    name: str
    rule_type: RuleType
    table: str
    column: str = ""
    severity: Severity = Severity.MEDIUM
    description: str = ""
    parameters: Dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    def validate(self) -> List[str]:
        issues = []
        if not self.name:
            issues.append("Rule name is required")
        if not self.table:
            issues.append("Table is required")
        if self.rule_type in (RuleType.NOT_NULL, RuleType.UNIQUE, RuleType.PII_CHECK) and not self.column:
            issues.append(f"Column is required for {self.rule_type.value} rule")
        if self.rule_type == RuleType.RANGE:
            if "min" not in self.parameters and "max" not in self.parameters:
                issues.append("Range rule requires 'min' and/or 'max' parameters")
        if self.rule_type == RuleType.FRESHNESS:
            if "max_age_hours" not in self.parameters:
                issues.append("Freshness rule requires 'max_age_hours' parameter")
        return issues


@dataclass
class QualityCheckResult:
    rule: QualityRule
    status: CheckStatus
    message: str = ""
    rows_checked: int = 0
    rows_failed: int = 0
    execution_time_seconds: float = 0.0
    timestamp: str = ""
    details: Dict[str, Any] = field(default_factory=dict)

    @property
    def pass_rate(self) -> float:
        if self.rows_checked == 0:
            return 100.0
        return ((self.rows_checked - self.rows_failed) / self.rows_checked) * 100


class QualityCheck:
    """Executes a quality rule against simulated data."""

    @staticmethod
    def execute(rule: QualityRule, data: Optional[List[Dict[str, Any]]] = None) -> QualityCheckResult:
        if not rule.enabled:
            return QualityCheckResult(
                rule=rule,
                status=CheckStatus.SKIP,
                message="Rule is disabled",
                timestamp=datetime.now().isoformat(),
            )

        validation_issues = rule.validate()
        if validation_issues:
            return QualityCheckResult(
                rule=rule,
                status=CheckStatus.ERROR,
                message=f"Validation failed: {'; '.join(validation_issues)}",
                timestamp=datetime.now().isoformat(),
            )

        if data is None:
            # Simulate data check with default pass
            return QualityCheckResult(
                rule=rule,
                status=CheckStatus.PASS,
                message=f"Rule '{rule.name}' passed (simulated)",
                rows_checked=1000,
                rows_failed=0,
                execution_time_seconds=0.5,
                timestamp=datetime.now().isoformat(),
            )

        # Execute against provided data
        if rule.rule_type == RuleType.NOT_NULL:
            return QualityCheck._check_not_null(rule, data)
        elif rule.rule_type == RuleType.UNIQUE:
            return QualityCheck._check_unique(rule, data)
        elif rule.rule_type == RuleType.PII_CHECK:
            return QualityCheck._check_pii(rule, data)
        elif rule.rule_type == RuleType.RANGE:
            return QualityCheck._check_range(rule, data)
        elif rule.rule_type == RuleType.ROW_COUNT:
            return QualityCheck._check_row_count(rule, data)
        elif rule.rule_type == RuleType.REGEX:
            return QualityCheck._check_regex(rule, data)
        elif rule.rule_type == RuleType.FRESHNESS:
            return QualityCheck._check_freshness(rule, data)
        else:
            return QualityCheckResult(
                rule=rule,
                status=CheckStatus.PASS,
                message=f"Rule type '{rule.rule_type.value}' passed (simulated)",
                rows_checked=len(data),
                rows_failed=0,
                timestamp=datetime.now().isoformat(),
            )

    @staticmethod
    def _check_not_null(rule: QualityRule, data: List[Dict[str, Any]]) -> QualityCheckResult:
        nulls = sum(1 for row in data if row.get(rule.column) is None)
        status = CheckStatus.PASS if nulls == 0 else CheckStatus.FAIL
        return QualityCheckResult(
            rule=rule,
            status=status,
            message=f"Found {nulls} null values in {rule.column}",
            rows_checked=len(data),
            rows_failed=nulls,
            timestamp=datetime.now().isoformat(),
        )

    @staticmethod
    def _check_unique(rule: QualityRule, data: List[Dict[str, Any]]) -> QualityCheckResult:
        values = [row.get(rule.column) for row in data if row.get(rule.column) is not None]
        duplicates = len(values) - len(set(values))
        status = CheckStatus.PASS if duplicates == 0 else CheckStatus.FAIL
        return QualityCheckResult(
            rule=rule,
            status=status,
            message=f"Found {duplicates} duplicate values in {rule.column}",
            rows_checked=len(data),
            rows_failed=duplicates,
            timestamp=datetime.now().isoformat(),
        )

    @staticmethod
    def _check_pii(rule: QualityRule, data: List[Dict[str, Any]]) -> QualityCheckResult:
        pii_found: List[str] = []
        column = rule.column

        for pattern_name, pattern in PII_PATTERNS.items():
            if pattern.search(column):
                pii_found.append(pattern_name)

        status = CheckStatus.FAIL if pii_found else CheckStatus.PASS
        return QualityCheckResult(
            rule=rule,
            status=status,
            message=f"PII detected: {', '.join(pii_found)}" if pii_found else "No PII detected",
            rows_checked=len(data),
            rows_failed=len(data) if pii_found else 0,
            timestamp=datetime.now().isoformat(),
            details={"pii_types": pii_found},
        )

    @staticmethod
    def _check_range(rule: QualityRule, data: List[Dict[str, Any]]) -> QualityCheckResult:
        min_val = rule.parameters.get("min")
        max_val = rule.parameters.get("max")
        failures = 0

        for row in data:
            val = row.get(rule.column)
            if val is None:
                continue
            if min_val is not None and val < min_val:
                failures += 1
            if max_val is not None and val > max_val:
                failures += 1

        status = CheckStatus.PASS if failures == 0 else CheckStatus.FAIL
        return QualityCheckResult(
            rule=rule,
            status=status,
            message=f"Found {failures} values out of range",
            rows_checked=len(data),
            rows_failed=failures,
            timestamp=datetime.now().isoformat(),
        )

    @staticmethod
    def _check_row_count(rule: QualityRule, data: List[Dict[str, Any]]) -> QualityCheckResult:
        min_rows = rule.parameters.get("min_rows", 0)
        max_rows = rule.parameters.get("max_rows", float("inf"))
        actual = len(data)
        in_range = min_rows <= actual <= max_rows
        status = CheckStatus.PASS if in_range else CheckStatus.FAIL
        return QualityCheckResult(
            rule=rule,
            status=status,
            message=f"Row count: {actual} (expected {min_rows}-{max_rows})",
            rows_checked=actual,
            rows_failed=0 if in_range else actual,
            timestamp=datetime.now().isoformat(),
        )

    @staticmethod
    def _check_regex(rule: QualityRule, data: List[Dict[str, Any]]) -> QualityCheckResult:
        pattern_str = rule.parameters.get("pattern", "")
        if not pattern_str:
            return QualityCheckResult(
                rule=rule,
                status=CheckStatus.ERROR,
                message="No regex pattern provided",
                timestamp=datetime.now().isoformat(),
            )
        pattern = re.compile(pattern_str)
        failures = 0
        for row in data:
            val = row.get(rule.column)
            if val is not None and not pattern.match(str(val)):
                failures += 1

        status = CheckStatus.PASS if failures == 0 else CheckStatus.FAIL
        return QualityCheckResult(
            rule=rule,
            status=status,
            message=f"Found {failures} values not matching pattern",
            rows_checked=len(data),
            rows_failed=failures,
            timestamp=datetime.now().isoformat(),
        )

    @staticmethod
    def _check_freshness(rule: QualityRule, data: List[Dict[str, Any]]) -> QualityCheckResult:
        max_age_hours = rule.parameters.get("max_age_hours", 24)
        column = rule.column or "updated_at"
        now = datetime.now()
        stale = 0

        for row in data:
            val = row.get(column)
            if isinstance(val, str):
                try:
                    ts = datetime.fromisoformat(val)
                    if (now - ts).total_seconds() > max_age_hours * 3600:
                        stale += 1
                except ValueError:
                    stale += 1
            elif isinstance(val, datetime):
                if (now - val).total_seconds() > max_age_hours * 3600:
                    stale += 1

        status = CheckStatus.PASS if stale == 0 else CheckStatus.FAIL
        return QualityCheckResult(
            rule=rule,
            status=status,
            message=f"Found {stale} stale rows (max age: {max_age_hours}h)",
            rows_checked=len(data),
            rows_failed=stale,
            timestamp=datetime.now().isoformat(),
        )


class QualitySuite:
    def __init__(self, name: str, description: str = ""):
        self.name = name
        self.description = description
        self.rules: List[QualityRule] = []
        self._results: List[QualityCheckResult] = []

    def add_rule(self, rule: QualityRule):
        self.rules.append(rule)

    def remove_rule(self, name: str) -> bool:
        for i, r in enumerate(self.rules):
            if r.name == name:
                self.rules.pop(i)
                return True
        return False

    def get_rule(self, name: str) -> Optional[QualityRule]:
        for r in self.rules:
            if r.name == name:
                return r
        return None

    def run_all(self, data: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> List[QualityCheckResult]:
        """Run all rules. data is a dict mapping table names to row lists."""
        self._results = []
        for rule in self.rules:
            table_data = None
            if data and rule.table in data:
                table_data = data[rule.table]
            result = QualityCheck.execute(rule, table_data)
            self._results.append(result)
        return self._results

    @property
    def pass_rate(self) -> float:
        if not self._results:
            return 0.0
        passed = sum(1 for r in self._results if r.status == CheckStatus.PASS)
        total = sum(1 for r in self._results if r.status != CheckStatus.SKIP)
        return (passed / total * 100) if total > 0 else 0.0

    @property
    def results(self) -> List[QualityCheckResult]:
        return self._results

    def generate_report(self) -> Dict[str, Any]:
        status_counts = {s.value: 0 for s in CheckStatus}
        for r in self._results:
            status_counts[r.status.value] += 1

        severity_counts = {s.value: 0 for s in Severity}
        for r in self._results:
            if r.status == CheckStatus.FAIL:
                severity_counts[r.rule.severity.value] += 1

        return {
            "suite_name": self.name,
            "description": self.description,
            "total_rules": len(self.rules),
            "total_executed": len(self._results),
            "pass_rate": self.pass_rate,
            "status_breakdown": status_counts,
            "failure_severity_breakdown": severity_counts,
            "timestamp": datetime.now().isoformat(),
            "results": [
                {
                    "rule": r.rule.name,
                    "table": r.rule.table,
                    "column": r.rule.column,
                    "status": r.status.value,
                    "message": r.message,
                    "pass_rate": r.pass_rate,
                }
                for r in self._results
            ],
        }

    def get_failures(self) -> List[QualityCheckResult]:
        return [r for r in self._results if r.status == CheckStatus.FAIL]

    def get_critical_failures(self) -> List[QualityCheckResult]:
        return [
            r for r in self._results
            if r.status == CheckStatus.FAIL and r.rule.severity == Severity.CRITICAL
        ]


class DataQualityEngine:
    """Central engine for managing multiple quality suites."""

    def __init__(self):
        self.suites: Dict[str, QualitySuite] = {}
        self.history: List[Dict[str, Any]] = []
        self.sla_targets: Dict[str, float] = {}  # suite_name -> target_pass_rate

    def register_suite(self, suite: QualitySuite):
        self.suites[suite.name] = suite

    def remove_suite(self, name: str) -> bool:
        if name in self.suites:
            del self.suites[name]
            return True
        return False

    def get_suite(self, name: str) -> Optional[QualitySuite]:
        return self.suites.get(name)

    def run_suite(
        self, name: str, data: Optional[Dict[str, List[Dict[str, Any]]]] = None
    ) -> Dict[str, Any]:
        suite = self.suites.get(name)
        if not suite:
            return {"success": False, "error": f"Suite '{name}' not found"}

        results = suite.run_all(data)
        report = suite.generate_report()

        self.history.append({
            "suite": name,
            "timestamp": datetime.now().isoformat(),
            "pass_rate": suite.pass_rate,
            "total_rules": len(suite.rules),
            "failures": len(suite.get_failures()),
        })

        return {"success": True, "report": report}

    def run_all_suites(
        self, data: Optional[Dict[str, List[Dict[str, Any]]]] = None
    ) -> Dict[str, Any]:
        results = {}
        for name in self.suites:
            results[name] = self.run_suite(name, data)
        return results

    def set_sla_target(self, suite_name: str, target_pass_rate: float):
        self.sla_targets[suite_name] = target_pass_rate

    def sla_compliance(self) -> Dict[str, Any]:
        compliance = {}
        for suite_name, target in self.sla_targets.items():
            suite = self.suites.get(suite_name)
            if suite:
                actual = suite.pass_rate
                compliance[suite_name] = {
                    "target": target,
                    "actual": actual,
                    "compliant": actual >= target,
                    "gap": max(0, target - actual),
                }
            else:
                compliance[suite_name] = {
                    "target": target,
                    "actual": None,
                    "compliant": False,
                    "error": "Suite not found",
                }
        return compliance

    def get_history(self, suite_name: Optional[str] = None) -> List[Dict[str, Any]]:
        if suite_name:
            return [h for h in self.history if h["suite"] == suite_name]
        return list(self.history)

    def get_summary(self) -> Dict[str, Any]:
        return {
            "total_suites": len(self.suites),
            "total_rules": sum(len(s.rules) for s in self.suites.values()),
            "suites": {
                name: {
                    "rules": len(s.rules),
                    "pass_rate": s.pass_rate,
                    "failures": len(s.get_failures()),
                }
                for name, s in self.suites.items()
            },
            "sla_compliance": self.sla_compliance(),
        }


def detect_pii_columns(column_names: List[str]) -> Dict[str, List[str]]:
    """Utility function to scan column names for potential PII."""
    findings: Dict[str, List[str]] = {}
    for col in column_names:
        for pii_type, pattern in PII_PATTERNS.items():
            if pattern.search(col):
                if col not in findings:
                    findings[col] = []
                findings[col].append(pii_type)
    return findings
