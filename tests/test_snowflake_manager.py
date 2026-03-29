"""Tests for Snowflake Manager Module — 38 tests."""

import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from devops_platform.snowflake_manager import (
    WarehouseConfig,
    WarehouseSize,
    RoleGrant,
    ResourceMonitor,
    MonitorAction,
    ScheduleFrequency,
    SnowpipeConfig,
    TaskConfig,
    TaskState,
    SnowflakeManager,
    CREDITS_PER_HOUR,
)


# ── WarehouseConfig ───────────────────────────────────────────────

class TestWarehouseConfig:
    def test_create_default(self):
        w = WarehouseConfig("ETL_WH")
        assert w.name == "ETL_WH"
        assert w.size == WarehouseSize.XSMALL
        assert w.auto_resume is True

    def test_validate_valid(self):
        w = WarehouseConfig("WH")
        assert w.validate() == []

    def test_validate_no_name(self):
        w = WarehouseConfig("")
        assert any("name" in i.lower() for i in w.validate())

    def test_validate_negative_suspend(self):
        w = WarehouseConfig("WH", auto_suspend_seconds=-1)
        assert any("negative" in i.lower() for i in w.validate())

    def test_validate_min_exceeds_max_cluster(self):
        w = WarehouseConfig("WH", min_cluster_count=4, max_cluster_count=2)
        assert any("exceed" in i.lower() for i in w.validate())

    def test_validate_invalid_scaling_policy(self):
        w = WarehouseConfig("WH", scaling_policy="INVALID")
        assert any("scaling" in i.lower() for i in w.validate())

    def test_generate_sql(self):
        w = WarehouseConfig("TRANSFORM_WH", size=WarehouseSize.MEDIUM)
        sql = w.generate_sql()
        assert "CREATE WAREHOUSE" in sql
        assert "TRANSFORM_WH" in sql
        assert "Medium" in sql

    def test_generate_sql_with_comment(self):
        w = WarehouseConfig("WH", comment="ETL warehouse")
        sql = w.generate_sql()
        assert "COMMENT" in sql


# ── RoleGrant ─────────────────────────────────────────────────────

class TestRoleGrant:
    def test_generate_sql_basic(self):
        r = RoleGrant("ANALYST", "USER", "john")
        sqls = r.generate_sql()
        assert any("CREATE ROLE" in s for s in sqls)
        assert any("GRANT ROLE" in s for s in sqls)

    def test_generate_sql_with_privileges(self):
        r = RoleGrant("ANALYST", "USER", "john", privileges=["USAGE", "OPERATE"], on_object="ETL_WH")
        sqls = r.generate_sql()
        assert any("GRANT USAGE" in s for s in sqls)
        assert any("GRANT OPERATE" in s for s in sqls)


# ── ResourceMonitor ───────────────────────────────────────────────

class TestResourceMonitor:
    def test_validate_valid(self):
        m = ResourceMonitor("mon", credit_quota=100)
        assert m.validate() == []

    def test_validate_no_name(self):
        m = ResourceMonitor("", credit_quota=100)
        assert any("name" in i.lower() for i in m.validate())

    def test_validate_zero_quota(self):
        m = ResourceMonitor("mon", credit_quota=0)
        assert any("positive" in i.lower() for i in m.validate())

    def test_validate_bad_threshold(self):
        m = ResourceMonitor("mon", credit_quota=100, actions={150: MonitorAction.NOTIFY})
        assert any("between" in i.lower() for i in m.validate())

    def test_generate_sql(self):
        m = ResourceMonitor("mon", credit_quota=500, actions={80: MonitorAction.NOTIFY, 100: MonitorAction.SUSPEND})
        sql = m.generate_sql()
        assert "CREATE RESOURCE MONITOR" in sql
        assert "500" in sql


# ── SnowpipeConfig ────────────────────────────────────────────────

class TestSnowpipeConfig:
    def test_validate_valid(self):
        p = SnowpipeConfig("pipe1", stage="s3_stage", table="raw.events")
        assert p.validate() == []

    def test_validate_no_name(self):
        p = SnowpipeConfig("", stage="s", table="t")
        assert any("name" in i.lower() for i in p.validate())

    def test_validate_no_stage(self):
        p = SnowpipeConfig("p", stage="", table="t")
        assert any("stage" in i.lower() for i in p.validate())

    def test_validate_no_table(self):
        p = SnowpipeConfig("p", stage="s", table="")
        assert any("table" in i.lower() for i in p.validate())

    def test_validate_bad_format(self):
        p = SnowpipeConfig("p", stage="s", table="t", file_format="XML")
        assert any("format" in i.lower() for i in p.validate())

    def test_generate_sql(self):
        p = SnowpipeConfig("pipe1", stage="s3_stage", table="raw.events", file_format="JSON")
        sql = p.generate_sql()
        assert "CREATE PIPE" in sql
        assert "JSON" in sql


# ── TaskConfig ────────────────────────────────────────────────────

class TestTaskConfig:
    def test_validate_valid_scheduled(self):
        t = TaskConfig("task1", warehouse="WH", schedule="USING CRON 0 * * * *", sql="CALL proc()")
        assert t.validate() == []

    def test_validate_valid_after(self):
        t = TaskConfig("task2", warehouse="WH", after="task1", sql="CALL proc()")
        assert t.validate() == []

    def test_validate_no_schedule_or_after(self):
        t = TaskConfig("task3", warehouse="WH", sql="SELECT 1")
        assert any("schedule" in i.lower() for i in t.validate())

    def test_validate_no_sql(self):
        t = TaskConfig("task3", warehouse="WH", schedule="1 MINUTE")
        assert any("sql" in i.lower() for i in t.validate())

    def test_generate_sql(self):
        t = TaskConfig("task1", warehouse="WH", schedule="1 HOUR", sql="CALL refresh()")
        sql = t.generate_sql()
        assert "CREATE TASK" in sql
        assert "CALL refresh()" in sql


# ── SnowflakeManager ─────────────────────────────────────────────

class TestSnowflakeManager:
    def test_create_warehouse_success(self):
        mgr = SnowflakeManager()
        result = mgr.create_warehouse(WarehouseConfig("WH"))
        assert result["success"] is True
        assert "WH" in mgr.warehouses

    def test_create_warehouse_invalid(self):
        mgr = SnowflakeManager()
        result = mgr.create_warehouse(WarehouseConfig(""))
        assert result["success"] is False

    def test_drop_warehouse(self):
        mgr = SnowflakeManager()
        mgr.create_warehouse(WarehouseConfig("WH"))
        result = mgr.drop_warehouse("WH")
        assert result["success"] is True
        assert "WH" not in mgr.warehouses

    def test_drop_warehouse_not_found(self):
        mgr = SnowflakeManager()
        result = mgr.drop_warehouse("MISSING")
        assert result["success"] is False

    def test_resize_warehouse(self):
        mgr = SnowflakeManager()
        mgr.create_warehouse(WarehouseConfig("WH"))
        result = mgr.resize_warehouse("WH", WarehouseSize.LARGE)
        assert result["success"] is True
        assert mgr.warehouses["WH"].size == WarehouseSize.LARGE

    def test_grant_role(self):
        mgr = SnowflakeManager()
        r = RoleGrant("ANALYST", "USER", "john")
        result = mgr.grant_role(r)
        assert result["success"] is True

    def test_set_resource_monitor(self):
        mgr = SnowflakeManager()
        mgr.create_warehouse(WarehouseConfig("WH"))
        m = ResourceMonitor("mon", 100, warehouses=["WH"])
        result = mgr.set_resource_monitor(m)
        assert result["success"] is True

    def test_create_snowpipe(self):
        mgr = SnowflakeManager()
        result = mgr.create_snowpipe(SnowpipeConfig("p", "s", "t"))
        assert result["success"] is True

    def test_create_task(self):
        mgr = SnowflakeManager()
        result = mgr.create_task(TaskConfig("t", "WH", schedule="1 HOUR", sql="CALL x()"))
        assert result["success"] is True

    def test_resume_and_suspend_task(self):
        mgr = SnowflakeManager()
        mgr.create_task(TaskConfig("t", "WH", schedule="1 HOUR", sql="CALL x()"))
        mgr.resume_task("t")
        assert mgr.tasks["t"].state == TaskState.STARTED
        mgr.suspend_task("t")
        assert mgr.tasks["t"].state == TaskState.SUSPENDED

    def test_resume_task_not_found(self):
        mgr = SnowflakeManager()
        assert mgr.resume_task("nope")["success"] is False

    def test_generate_all_sql(self):
        mgr = SnowflakeManager()
        mgr.create_warehouse(WarehouseConfig("WH"))
        mgr.grant_role(RoleGrant("R", "USER", "u"))
        sqls = mgr.generate_sql()
        assert len(sqls) >= 2

    def test_estimate_monthly_cost(self):
        mgr = SnowflakeManager()
        mgr.create_warehouse(WarehouseConfig("WH", size=WarehouseSize.XSMALL))
        cost = mgr.estimate_monthly_cost()
        assert cost["total_monthly_cost_usd"] > 0
        assert "WH" in cost["warehouses"]

    def test_get_inventory(self):
        mgr = SnowflakeManager()
        mgr.create_warehouse(WarehouseConfig("WH"))
        inv = mgr.get_inventory()
        assert inv["warehouses"] == 1

    def test_sql_log(self):
        mgr = SnowflakeManager()
        mgr.create_warehouse(WarehouseConfig("WH"))
        assert len(mgr.get_sql_log()) >= 1
