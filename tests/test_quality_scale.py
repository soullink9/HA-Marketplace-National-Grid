"""quality_scale.yaml: every rule of Home Assistant's integration quality scale is listed, done or exempt with a
reason, and the manifest claims the tier the file supports."""

import ast
import json
from pathlib import Path

from homeassistant.util.yaml import load_yaml_dict

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "nationalgrid"

# Every rule, by tier, as Home Assistant 2026.12 lists them (script/hassfest/quality_scale.py in core). When Home
# Assistant adds a rule, add it here and to quality_scale.yaml, and meet it or explain the exemption.
TIERS = {
    "bronze": [
        "action-setup",
        "appropriate-polling",
        "brands",
        "common-modules",
        "config-flow",
        "config-flow-test-coverage",
        "dependency-transparency",
        "docs-actions",
        "docs-conditions",
        "docs-high-level-description",
        "docs-installation-instructions",
        "docs-removal-instructions",
        "docs-triggers",
        "entity-event-setup",
        "entity-unique-id",
        "has-entity-name",
        "runtime-data",
        "test-before-configure",
        "test-before-setup",
        "unique-config-entry",
    ],
    "silver": [
        "action-exceptions",
        "config-entry-unloading",
        "docs-configuration-parameters",
        "docs-installation-parameters",
        "entity-unavailable",
        "integration-owner",
        "log-when-unavailable",
        "parallel-updates",
        "reauthentication-flow",
        "test-coverage",
    ],
    "gold": [
        "devices",
        "diagnostics",
        "discovery",
        "discovery-update-info",
        "docs-data-update",
        "docs-examples",
        "docs-known-limitations",
        "docs-supported-devices",
        "docs-supported-functions",
        "docs-troubleshooting",
        "docs-use-cases",
        "dynamic-devices",
        "entity-category",
        "entity-device-class",
        "entity-disabled-by-default",
        "entity-translations",
        "exception-translations",
        "icon-translations",
        "reconfiguration-flow",
        "repair-issues",
        "stale-devices",
    ],
    "platinum": ["async-dependency", "inject-websession", "strict-typing"],
}
ALL_RULES = [rule for rules in TIERS.values() for rule in rules]
RULES = load_yaml_dict(str(ROOT / "quality_scale.yaml"))["rules"]
MANIFEST = json.loads((ROOT / "manifest.json").read_text())


def status(rule):
    """A rule's status, whether it's written as a plain value or with a comment."""
    value = RULES[rule]
    return value["status"] if isinstance(value, dict) else value


def test_every_rule_listed_once():
    """The file lists exactly the current rules, so a rule Home Assistant adds or drops is noticed."""
    assert sorted(RULES) == sorted(ALL_RULES)


def test_every_rule_met_or_explained():
    """Up to Platinum, every rule is done, or exempt with the reason written down."""
    for rule in ALL_RULES:
        assert status(rule) in ("done", "exempt"), rule
        if status(rule) == "exempt":
            assert RULES[rule].get("comment", "").strip(), f"{rule} is exempt without a reason"


def test_manifest_claims_platinum():
    """The manifest's tier is the one the file supports, and a Silver-or-better integration has a code owner."""
    assert MANIFEST["quality_scale"] == "platinum"
    assert MANIFEST["codeowners"]


def test_exemptions_hold():
    """The exemptions for actions, triggers, conditions and the options form are still true."""
    files = {path.name for path in ROOT.iterdir()}
    assert "services.yaml" not in files and "trigger.py" not in files and "condition.py" not in files
    config_flow = (ROOT / "config_flow.py").read_text()
    assert "async_register" not in (ROOT / "__init__.py").read_text()
    assert "async_get_options_flow" not in config_flow and "OptionsFlow" not in config_flow


def test_config_entry_typed_everywhere():
    """Strict typing with runtime data means the typed entry is used in every Home Assistant entry point (the check
    hassfest makes for core integrations)."""
    entry_points = {
        "__init__.py": ("async_setup_entry", "async_unload_entry", "async_remove_config_entry_device"),
        "sensor.py": ("async_setup_entry",),
        "diagnostics.py": ("async_get_config_entry_diagnostics",),
    }
    for file, names in entry_points.items():
        module = ast.parse((ROOT / file).read_text())
        functions = {node.name: node for node in module.body if isinstance(node, ast.AsyncFunctionDef)}
        for name in names:
            annotation = functions[name].args.args[1].annotation
            assert isinstance(annotation, ast.Name) and annotation.id == "NationalGridConfigEntry", (file, name)
