"""
Snowflake Warehouse, RBAC, Resource Monitor, Snowpipe, and Task Management Module

Pure Python simulation of Snowflake infrastructure management — generates SQL
statements and manages configuration without requiring a Snowflake connection.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Optional, Any, Tuple


class WarehouseSize(Enum):
    XSMALL = "X-Small"
    SMALL = "Small"
    MEDIUM = "Medium"
    LARGE = "Large"
    XLARGE = "X-Large"
    XXLARGE = "2X-Large"
    XXXLARGE = "3X-Large"
    XXXXLARGE = "4X-Large"


# Credits per hour by warehouse size
CREDITS_PER_HOUR = {
    WarehouseSize.XSMALL: 1,
    WarehouseSize.SMALL: 2,
    WarehouseSize.MEDIUM: 4,
    WarehouseSize.LARGE: 8,
    WarehouseSize.XLARGE: 16,
    WarehouseSize.XXLARGE: 32,
    WarehouseSize.XXXLARGE: 64,
    WarehouseSize.XXXXLARGE: 128,
}

CREDIT_COST_USD = 3.0  # per credit


class MonitorAction(Enum):
    NOTIFY = "NOTIFY"
    SUSPEND = "SUSPEND"
    SUSPEND_IMMEDIATE = "SUSPEND_IMMEDIATE"


class TaskState(Enum):
    STARTED = "STARTED"
    SUSPENDED = "SUSPENDED"


class ScheduleFrequency(Enum):
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"


@dataclass
class WarehouseConfig:
    name: str
    size: WarehouseSize = WarehouseSize.XSMALL
    auto_suspend_seconds: int = 300
    auto_resume: bool = True
    max_cluster_count: int = 1
    min_cluster_count: int = 1
    scaling_policy: str = "STANDARD"
    initially_suspended: bool = True
    comment: str = ""

    def validate(self) -> List[str]:
        issues = []
        if not self.name:
            issues.append("Warehouse name is required")
        if self.auto_suspend_seconds < 0:
            issues.append("Auto-suspend seconds cannot be negative")
        if self.max_cluster_count < 1:
            issues.append("Max cluster count must be at least 1")
        if self.min_cluster_count < 1:
            issues.append("Min cluster count must be at least 1")
        if self.min_cluster_count > self.max_cluster_count:
            issues.append("Min cluster count cannot exceed max cluster count")
        if self.scaling_policy not in ("STANDARD", "ECONOMY"):
            issues.append(f"Invalid scaling policy: {self.scaling_policy}")
        return issues

    def generate_sql(self) -> str:
        parts = [
            f"CREATE WAREHOUSE IF NOT EXISTS {self.name}",
            f"  WAREHOUSE_SIZE = '{self.size.value}'",
            f"  AUTO_SUSPEND = {self.auto_suspend_seconds}",
            f"  AUTO_RESUME = {str(self.auto_resume).upper()}",
            f"  MAX_CLUSTER_COUNT = {self.max_cluster_count}",
            f"  MIN_CLUSTER_COUNT = {self.min_cluster_count}",
            f"  SCALING_POLICY = '{self.scaling_policy}'",
            f"  INITIALLY_SUSPENDED = {str(self.initially_suspended).upper()}",
        ]
        if self.comment:
            parts.append(f"  COMMENT = '{self.comment}'")
        return "\n".join(parts) + ";"


@dataclass
class RoleGrant:
    role_name: str
    granted_to: str  # USER or ROLE
    grantee_name: str
    privileges: List[str] = field(default_factory=list)
    on_object: str = ""
    object_type: str = "WAREHOUSE"

    def generate_sql(self) -> List[str]:
        statements = []
        statements.append(f"CREATE ROLE IF NOT EXISTS {self.role_name};")
        statements.append(
            f"GRANT ROLE {self.role_name} TO {self.granted_to} {self.grantee_name};"
        )
        for priv in self.privileges:
            statements.append(
                f"GRANT {priv} ON {self.object_type} {self.on_object} TO ROLE {self.role_name};"
            )
        return statements


@dataclass
class ResourceMonitor:
    name: str
    credit_quota: int
    frequency: ScheduleFrequency = ScheduleFrequency.MONTHLY
    actions: Dict[int, MonitorAction] = field(default_factory=dict)
    warehouses: List[str] = field(default_factory=list)

    def validate(self) -> List[str]:
        issues = []
        if not self.name:
            issues.append("Resource monitor name is required")
        if self.credit_quota <= 0:
            issues.append("Credit quota must be positive")
        for threshold in self.actions:
            if threshold < 0 or threshold > 100:
                issues.append(f"Threshold {threshold} must be between 0 and 100")
        return issues

    def generate_sql(self) -> str:
        parts = [
            f"CREATE RESOURCE MONITOR IF NOT EXISTS {self.name}",
            f"  WITH CREDIT_QUOTA = {self.credit_quota}",
            f"  FREQUENCY = {self.frequency.value}",
            f"  START_TIMESTAMP = IMMEDIATELY",
        ]
        notify_thresholds = []
        suspend_thresholds = []
        suspend_immediate_thresholds = []

        for threshold, action in sorted(self.actions.items()):
            if action == MonitorAction.NOTIFY:
                notify_thresholds.append(str(threshold))
            elif action == MonitorAction.SUSPEND:
                suspend_thresholds.append(str(threshold))
            elif action == MonitorAction.SUSPEND_IMMEDIATE:
                suspend_immediate_thresholds.append(str(threshold))

        triggers = []
        if notify_thresholds:
            triggers.append(f"  TRIGGERS ON {' '.join(notify_thresholds)} PERCENT DO NOTIFY")
        if suspend_thresholds:
            triggers.append(f"  TRIGGERS ON {' '.join(suspend_thresholds)} PERCENT DO SUSPEND")
        if suspend_immediate_thresholds:
            triggers.append(
                f"  TRIGGERS ON {' '.join(suspend_immediate_thresholds)} PERCENT DO SUSPEND_IMMEDIATE"
            )

        parts.extend(triggers)
        return "\n".join(parts) + ";"


@dataclass
class SnowpipeConfig:
    name: str
    stage: str
    table: str
    file_format: str = "CSV"
    auto_ingest: bool = True
    pattern: str = ".*"
    error_integration: str = ""
    comment: str = ""

    def validate(self) -> List[str]:
        issues = []
        if not self.name:
            issues.append("Snowpipe name is required")
        if not self.stage:
            issues.append("Stage is required")
        if not self.table:
            issues.append("Target table is required")
        if self.file_format not in ("CSV", "JSON", "PARQUET", "AVRO", "ORC"):
            issues.append(f"Invalid file format: {self.file_format}")
        return issues

    def generate_sql(self) -> str:
        parts = [
            f"CREATE PIPE IF NOT EXISTS {self.name}",
            f"  AUTO_INGEST = {str(self.auto_ingest).upper()}",
        ]
        if self.comment:
            parts.append(f"  COMMENT = '{self.comment}'")
        if self.error_integration:
            parts.append(f"  ERROR_INTEGRATION = {self.error_integration}")
        parts.append(f"  AS COPY INTO {self.table}")
        parts.append(f"  FROM @{self.stage}")
        parts.append(f"  FILE_FORMAT = (TYPE = '{self.file_format}')")
        parts.append(f"  PATTERN = '{self.pattern}'")
        return "\n".join(parts) + ";"


@dataclass
class TaskConfig:
    name: str
    warehouse: str
    schedule: str = ""
    sql: str = ""
    after: str = ""
    state: TaskState = TaskState.SUSPENDED
    comment: str = ""

    def validate(self) -> List[str]:
        issues = []
        if not self.name:
            issues.append("Task name is required")
        if not self.warehouse:
            issues.append("Warehouse is required for task")
        if not self.sql:
            issues.append("SQL statement is required for task")
        if not self.schedule and not self.after:
            issues.append("Task must have either a schedule or an 'after' dependency")
        return issues

    def generate_sql(self) -> str:
        parts = [
            f"CREATE TASK IF NOT EXISTS {self.name}",
            f"  WAREHOUSE = {self.warehouse}",
        ]
        if self.schedule:
            parts.append(f"  SCHEDULE = '{self.schedule}'")
        if self.after:
            parts.append(f"  AFTER {self.after}")
        if self.comment:
            parts.append(f"  COMMENT = '{self.comment}'")
        parts.append(f"  AS {self.sql}")
        return "\n".join(parts) + ";"


class SnowflakeManager:
    def __init__(self, account: str = "", database: str = "", schema: str = "PUBLIC"):
        self.account = account
        self.database = database
        self.schema = schema
        self.warehouses: Dict[str, WarehouseConfig] = {}
        self.roles: Dict[str, RoleGrant] = {}
        self.monitors: Dict[str, ResourceMonitor] = {}
        self.pipes: Dict[str, SnowpipeConfig] = {}
        self.tasks: Dict[str, TaskConfig] = {}
        self._sql_log: List[str] = []

    def create_warehouse(self, config: WarehouseConfig) -> Dict[str, Any]:
        issues = config.validate()
        if issues:
            return {"success": False, "errors": issues}
        self.warehouses[config.name] = config
        sql = config.generate_sql()
        self._sql_log.append(sql)
        return {"success": True, "sql": sql, "warehouse": config.name}

    def drop_warehouse(self, name: str) -> Dict[str, Any]:
        if name not in self.warehouses:
            return {"success": False, "errors": [f"Warehouse '{name}' not found"]}
        del self.warehouses[name]
        sql = f"DROP WAREHOUSE IF EXISTS {name};"
        self._sql_log.append(sql)
        return {"success": True, "sql": sql}

    def resize_warehouse(self, name: str, new_size: WarehouseSize) -> Dict[str, Any]:
        if name not in self.warehouses:
            return {"success": False, "errors": [f"Warehouse '{name}' not found"]}
        self.warehouses[name].size = new_size
        sql = f"ALTER WAREHOUSE {name} SET WAREHOUSE_SIZE = '{new_size.value}';"
        self._sql_log.append(sql)
        return {"success": True, "sql": sql}

    def grant_role(self, role_grant: RoleGrant) -> Dict[str, Any]:
        self.roles[role_grant.role_name] = role_grant
        statements = role_grant.generate_sql()
        self._sql_log.extend(statements)
        return {"success": True, "sql": statements}

    def set_resource_monitor(self, monitor: ResourceMonitor) -> Dict[str, Any]:
        issues = monitor.validate()
        if issues:
            return {"success": False, "errors": issues}
        self.monitors[monitor.name] = monitor
        sql = monitor.generate_sql()
        self._sql_log.append(sql)

        attach_sqls = []
        for wh in monitor.warehouses:
            attach = f"ALTER WAREHOUSE {wh} SET RESOURCE_MONITOR = {monitor.name};"
            attach_sqls.append(attach)
            self._sql_log.append(attach)

        return {"success": True, "sql": sql, "attach_sql": attach_sqls}

    def create_snowpipe(self, config: SnowpipeConfig) -> Dict[str, Any]:
        issues = config.validate()
        if issues:
            return {"success": False, "errors": issues}
        self.pipes[config.name] = config
        sql = config.generate_sql()
        self._sql_log.append(sql)
        return {"success": True, "sql": sql}

    def create_task(self, config: TaskConfig) -> Dict[str, Any]:
        issues = config.validate()
        if issues:
            return {"success": False, "errors": issues}
        self.tasks[config.name] = config
        sql = config.generate_sql()
        self._sql_log.append(sql)
        return {"success": True, "sql": sql}

    def resume_task(self, name: str) -> Dict[str, Any]:
        if name not in self.tasks:
            return {"success": False, "errors": [f"Task '{name}' not found"]}
        self.tasks[name].state = TaskState.STARTED
        sql = f"ALTER TASK {name} RESUME;"
        self._sql_log.append(sql)
        return {"success": True, "sql": sql}

    def suspend_task(self, name: str) -> Dict[str, Any]:
        if name not in self.tasks:
            return {"success": False, "errors": [f"Task '{name}' not found"]}
        self.tasks[name].state = TaskState.SUSPENDED
        sql = f"ALTER TASK {name} SUSPEND;"
        self._sql_log.append(sql)
        return {"success": True, "sql": sql}

    def generate_sql(self) -> List[str]:
        """Return all SQL statements in execution order."""
        all_sql = []
        for wh in self.warehouses.values():
            all_sql.append(wh.generate_sql())
        for role in self.roles.values():
            all_sql.extend(role.generate_sql())
        for mon in self.monitors.values():
            all_sql.append(mon.generate_sql())
        for pipe in self.pipes.values():
            all_sql.append(pipe.generate_sql())
        for task in self.tasks.values():
            all_sql.append(task.generate_sql())
        return all_sql

    def estimate_monthly_cost(self) -> Dict[str, Any]:
        """Estimate monthly cost based on warehouse sizes, assuming 8h/day usage."""
        hours_per_month = 8 * 22  # 8 hours/day, 22 working days
        breakdown = {}
        total = 0.0
        for name, wh in self.warehouses.items():
            credits = CREDITS_PER_HOUR[wh.size] * hours_per_month * wh.max_cluster_count
            cost = credits * CREDIT_COST_USD
            breakdown[name] = {
                "size": wh.size.value,
                "credits_per_hour": CREDITS_PER_HOUR[wh.size],
                "max_clusters": wh.max_cluster_count,
                "monthly_credits": credits,
                "monthly_cost_usd": cost,
            }
            total += cost

        return {
            "warehouses": breakdown,
            "total_monthly_credits": sum(w["monthly_credits"] for w in breakdown.values()),
            "total_monthly_cost_usd": total,
            "assumptions": "8 hours/day, 22 working days/month",
        }

    def get_sql_log(self) -> List[str]:
        return list(self._sql_log)

    def get_inventory(self) -> Dict[str, int]:
        return {
            "warehouses": len(self.warehouses),
            "roles": len(self.roles),
            "monitors": len(self.monitors),
            "pipes": len(self.pipes),
            "tasks": len(self.tasks),
        }
