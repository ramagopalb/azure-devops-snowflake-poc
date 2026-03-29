"""
Terraform Module Management for Azure + Snowflake Infrastructure

Pure Python simulation of Terraform operations — plan, apply, destroy,
drift detection, and pre-built modules for common Azure/Snowflake resources.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Optional, Any
from datetime import datetime
import hashlib
import json


class ResourceAction(Enum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    NO_OP = "no-op"
    REPLACE = "replace"


class DeploymentStatus(Enum):
    PENDING = "pending"
    PLANNING = "planning"
    APPLYING = "applying"
    APPLIED = "applied"
    FAILED = "failed"
    DESTROYED = "destroyed"


@dataclass
class TerraformModule:
    name: str
    source: str
    variables: Dict[str, Any] = field(default_factory=dict)
    outputs: Dict[str, str] = field(default_factory=dict)
    providers: List[str] = field(default_factory=list)
    version: str = ""
    depends_on: List[str] = field(default_factory=list)

    def validate(self) -> List[str]:
        issues = []
        if not self.name:
            issues.append("Module name is required")
        if not self.source:
            issues.append("Module source is required")
        return issues

    def to_hcl_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "module": {
                self.name: {
                    "source": self.source,
                }
            }
        }
        if self.version:
            d["module"][self.name]["version"] = self.version
        if self.variables:
            d["module"][self.name].update(self.variables)
        if self.depends_on:
            d["module"][self.name]["depends_on"] = self.depends_on
        if self.providers:
            d["module"][self.name]["providers"] = self.providers
        return d

    def get_fingerprint(self) -> str:
        content = json.dumps(
            {"name": self.name, "source": self.source, "variables": self.variables},
            sort_keys=True,
        )
        return hashlib.sha256(content.encode()).hexdigest()[:12]


@dataclass
class TerraformResource:
    address: str
    resource_type: str
    name: str
    attributes: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TerraformState:
    resources: List[TerraformResource] = field(default_factory=list)
    serial: int = 0
    version: int = 4
    terraform_version: str = "1.6.0"

    def add_resource(self, resource: TerraformResource):
        self.resources.append(resource)
        self.serial += 1

    def remove_resource(self, address: str) -> bool:
        for i, r in enumerate(self.resources):
            if r.address == address:
                self.resources.pop(i)
                self.serial += 1
                return True
        return False

    def get_resource(self, address: str) -> Optional[TerraformResource]:
        for r in self.resources:
            if r.address == address:
                return r
        return None

    def list_resources(self) -> List[str]:
        return [r.address for r in self.resources]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "serial": self.serial,
            "terraform_version": self.terraform_version,
            "resources": [
                {
                    "address": r.address,
                    "type": r.resource_type,
                    "name": r.name,
                    "attributes": r.attributes,
                }
                for r in self.resources
            ],
        }


@dataclass
class ResourceChange:
    address: str
    action: ResourceAction
    before: Optional[Dict[str, Any]] = None
    after: Optional[Dict[str, Any]] = None


@dataclass
class TerraformPlan:
    changes: List[ResourceChange] = field(default_factory=list)
    timestamp: str = ""
    has_changes: bool = False

    def summary(self) -> Dict[str, int]:
        counts = {a.value: 0 for a in ResourceAction}
        for change in self.changes:
            counts[change.action.value] += 1
        return counts

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "has_changes": self.has_changes,
            "changes": [
                {
                    "address": c.address,
                    "action": c.action.value,
                    "before": c.before,
                    "after": c.after,
                }
                for c in self.changes
            ],
            "summary": self.summary(),
        }


class TerraformDeployer:
    def __init__(self, working_dir: str = "."):
        self.working_dir = working_dir
        self.modules: Dict[str, TerraformModule] = {}
        self.state = TerraformState()
        self.status = DeploymentStatus.PENDING
        self.plan_history: List[TerraformPlan] = []
        self.apply_history: List[Dict[str, Any]] = []
        self._initialized = False

    def add_module(self, module: TerraformModule) -> Dict[str, Any]:
        issues = module.validate()
        if issues:
            return {"success": False, "errors": issues}
        self.modules[module.name] = module
        return {"success": True, "module": module.name}

    def remove_module(self, name: str) -> bool:
        if name in self.modules:
            del self.modules[name]
            return True
        return False

    def get_module(self, name: str) -> Optional[TerraformModule]:
        return self.modules.get(name)

    def init(self) -> Dict[str, Any]:
        self._initialized = True
        providers = set()
        for module in self.modules.values():
            providers.update(module.providers)

        return {
            "success": True,
            "message": "Terraform initialized successfully",
            "providers_installed": list(providers) or ["hashicorp/azurerm", "Snowflake-Labs/snowflake"],
            "modules_downloaded": len(self.modules),
            "backend": "azurerm",
        }

    def plan(self) -> TerraformPlan:
        if not self._initialized:
            self.init()

        self.status = DeploymentStatus.PLANNING
        changes = []

        # Check for new resources to create
        existing_addresses = {r.address for r in self.state.resources}
        for name, module in self.modules.items():
            address = f"module.{name}"
            if address not in existing_addresses:
                changes.append(ResourceChange(
                    address=address,
                    action=ResourceAction.CREATE,
                    after=module.variables,
                ))
            else:
                # Check for drift
                resource = self.state.get_resource(address)
                if resource and resource.attributes != module.variables:
                    changes.append(ResourceChange(
                        address=address,
                        action=ResourceAction.UPDATE,
                        before=resource.attributes,
                        after=module.variables,
                    ))

        # Check for resources to destroy
        module_addresses = {f"module.{n}" for n in self.modules}
        for resource in self.state.resources:
            if resource.address not in module_addresses:
                changes.append(ResourceChange(
                    address=resource.address,
                    action=ResourceAction.DELETE,
                    before=resource.attributes,
                ))

        plan = TerraformPlan(
            changes=changes,
            timestamp=datetime.now().isoformat(),
            has_changes=len(changes) > 0,
        )
        self.plan_history.append(plan)
        return plan

    def apply(self, plan: Optional[TerraformPlan] = None) -> Dict[str, Any]:
        if plan is None:
            plan = self.plan()

        self.status = DeploymentStatus.APPLYING
        applied = []

        for change in plan.changes:
            if change.action == ResourceAction.CREATE:
                resource = TerraformResource(
                    address=change.address,
                    resource_type="module",
                    name=change.address.split(".")[-1],
                    attributes=dict(change.after) if change.after else {},
                )
                self.state.add_resource(resource)
                applied.append({"address": change.address, "action": "created"})

            elif change.action == ResourceAction.UPDATE:
                resource = self.state.get_resource(change.address)
                if resource:
                    resource.attributes = dict(change.after) if change.after else {}
                    self.state.serial += 1
                    applied.append({"address": change.address, "action": "updated"})

            elif change.action == ResourceAction.DELETE:
                self.state.remove_resource(change.address)
                applied.append({"address": change.address, "action": "destroyed"})

        self.status = DeploymentStatus.APPLIED
        result = {
            "success": True,
            "timestamp": datetime.now().isoformat(),
            "applied": applied,
            "total_changes": len(applied),
            "state_serial": self.state.serial,
        }
        self.apply_history.append(result)
        return result

    def destroy(self) -> Dict[str, Any]:
        destroyed = []
        for resource in list(self.state.resources):
            destroyed.append(resource.address)
        self.state.resources.clear()
        self.state.serial += 1
        self.modules.clear()
        self.status = DeploymentStatus.DESTROYED

        return {
            "success": True,
            "timestamp": datetime.now().isoformat(),
            "destroyed": destroyed,
            "total_destroyed": len(destroyed),
        }

    def drift_detect(self) -> Dict[str, Any]:
        """Detect configuration drift between desired and actual state."""
        drifts = []
        for name, module in self.modules.items():
            address = f"module.{name}"
            resource = self.state.get_resource(address)
            if resource is None:
                drifts.append({
                    "address": address,
                    "type": "missing",
                    "message": f"Resource {address} exists in config but not in state",
                })
            elif resource.attributes != module.variables:
                drifts.append({
                    "address": address,
                    "type": "changed",
                    "expected": module.variables,
                    "actual": resource.attributes,
                })

        for resource in self.state.resources:
            if resource.address.startswith("module."):
                mod_name = resource.address.split(".")[-1]
                if mod_name not in self.modules:
                    drifts.append({
                        "address": resource.address,
                        "type": "orphaned",
                        "message": f"Resource {resource.address} exists in state but not in config",
                    })

        return {
            "has_drift": len(drifts) > 0,
            "drifts": drifts,
            "total_resources": len(self.state.resources),
            "total_modules": len(self.modules),
            "timestamp": datetime.now().isoformat(),
        }

    def output(self) -> Dict[str, Any]:
        outputs = {}
        for name, module in self.modules.items():
            for out_name, out_desc in module.outputs.items():
                outputs[f"{name}.{out_name}"] = {
                    "description": out_desc,
                    "value": f"<computed:{name}.{out_name}>",
                }
        return outputs

    def get_status(self) -> Dict[str, Any]:
        return {
            "status": self.status.value,
            "modules": len(self.modules),
            "state_resources": len(self.state.resources),
            "state_serial": self.state.serial,
            "initialized": self._initialized,
            "plan_count": len(self.plan_history),
            "apply_count": len(self.apply_history),
        }


class TerraformModuleLibrary:
    """Pre-built Terraform modules for Azure + Snowflake."""

    @staticmethod
    def azure_snowflake_account(
        account_name: str = "mycompany",
        edition: str = "ENTERPRISE",
        region: str = "azure_uksouth",
        admin_name: str = "admin",
    ) -> TerraformModule:
        return TerraformModule(
            name="snowflake_account",
            source="Snowflake-Labs/snowflake//modules/account",
            version="0.90.0",
            variables={
                "account_name": account_name,
                "edition": edition,
                "region": region,
                "admin_name": admin_name,
            },
            outputs={
                "account_url": "Snowflake account URL",
                "account_locator": "Snowflake account locator",
            },
            providers=["Snowflake-Labs/snowflake"],
        )

    @staticmethod
    def azure_devops_project(
        project_name: str = "data-platform",
        visibility: str = "private",
        version_control: str = "Git",
    ) -> TerraformModule:
        return TerraformModule(
            name="devops_project",
            source="microsoft/azuredevops//modules/project",
            version="0.11.0",
            variables={
                "project_name": project_name,
                "visibility": visibility,
                "version_control": version_control,
                "work_item_template": "Agile",
            },
            outputs={
                "project_id": "Azure DevOps project ID",
                "project_url": "Azure DevOps project URL",
            },
            providers=["microsoft/azuredevops"],
        )

    @staticmethod
    def azure_key_vault(
        name: str = "data-platform-kv",
        resource_group: str = "rg-data-platform",
        location: str = "uksouth",
        sku: str = "standard",
    ) -> TerraformModule:
        return TerraformModule(
            name="key_vault",
            source="Azure/keyvault/azurerm",
            version="2.1.0",
            variables={
                "name": name,
                "resource_group_name": resource_group,
                "location": location,
                "sku_name": sku,
                "purge_protection_enabled": True,
                "soft_delete_retention_days": 90,
            },
            outputs={
                "vault_id": "Key Vault resource ID",
                "vault_uri": "Key Vault URI",
            },
            providers=["hashicorp/azurerm"],
        )

    @staticmethod
    def azure_storage_account(
        name: str = "dataplatformsa",
        resource_group: str = "rg-data-platform",
        location: str = "uksouth",
    ) -> TerraformModule:
        return TerraformModule(
            name="storage_account",
            source="Azure/storage/azurerm",
            version="4.0.0",
            variables={
                "name": name,
                "resource_group_name": resource_group,
                "location": location,
                "account_tier": "Standard",
                "account_replication_type": "GRS",
                "enable_blob_encryption": True,
            },
            outputs={
                "storage_id": "Storage Account resource ID",
                "primary_connection_string": "Primary connection string",
            },
            providers=["hashicorp/azurerm"],
        )

    @staticmethod
    def snowflake_warehouse(
        name: str = "TRANSFORM_WH",
        size: str = "X-Small",
        auto_suspend: int = 300,
    ) -> TerraformModule:
        return TerraformModule(
            name="snowflake_warehouse",
            source="Snowflake-Labs/snowflake//modules/warehouse",
            version="0.90.0",
            variables={
                "name": name,
                "warehouse_size": size,
                "auto_suspend": auto_suspend,
                "auto_resume": True,
                "initially_suspended": True,
            },
            outputs={
                "warehouse_name": "Warehouse name",
            },
            providers=["Snowflake-Labs/snowflake"],
        )
