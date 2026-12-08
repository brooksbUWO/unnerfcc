#!/usr/bin/env python3
"""Tests for apply-unnerfs.py's _load_rules(): the JSON-catalog loader that
replaces the old in-source RULES dict literal.

Run: python -m pytest scripts/test_apply_unnerfs_loader.py -q (from unnerfcc/)
Loads apply-unnerfs.py by file path (its name has a hyphen, so it is not a
plain importable module) and calls _load_rules() directly against a temp
rules/ directory built per test. Unit-level: the loader is a function, not a
CLI, so no subprocess is needed here.
"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "apply-unnerfs.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("apply_unnerfs", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["apply_unnerfs"] = mod
    spec.loader.exec_module(mod)
    return mod


MOD = _load_module()


def _write_rule_file(rules_dir: Path, rule_id: str, rules: list, filename: str = None) -> Path:
    data = {"id": rule_id, "rules": rules}
    path = rules_dir / (filename or f"{rule_id}.json")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    return path


def _one_rule(description="d", stock=None, unnerf=None):
    return {
        "description": description,
        "stock": stock if stock is not None else ["stock line"],
        "unnerf": unnerf if unnerf is not None else ["unnerf line"],
    }


# --- Test 1: a valid single-rule file loads to the .md-suffixed key ---

def test_single_rule_file_loads_to_md_suffixed_key(tmp_path):
    _write_rule_file(tmp_path, "my-id", [_one_rule()])
    result = MOD._load_rules(tmp_path)
    assert list(result.keys()) == ["my-id.md"]
    assert len(result["my-id.md"]) == 1
    rule = result["my-id.md"][0]
    assert rule.stock == "stock line"
    assert rule.unnerf == "unnerf line"
    assert rule.description == "d"


# --- Test 2: a body stored as a line array round-trips; a trailing "" reconstructs one trailing newline ---

def test_body_line_array_round_trips_with_trailing_newline(tmp_path):
    _write_rule_file(tmp_path, "trail-id", [
        _one_rule(stock=["line one", "line two", ""], unnerf=["single line", ""]),
    ])
    result = MOD._load_rules(tmp_path)
    rule = result["trail-id.md"][0]
    assert rule.stock == "line one\nline two\n"
    assert rule.unnerf == "single line\n"


# --- Test 3: a file with two rules loads them in array order, not re-sorted ---

def test_two_rules_load_in_array_order(tmp_path):
    _write_rule_file(tmp_path, "multi-id", [
        _one_rule(description="first", stock=["z stock"], unnerf=["z unnerf"]),
        _one_rule(description="second", stock=["a stock"], unnerf=["a unnerf"]),
    ])
    result = MOD._load_rules(tmp_path)
    rules = result["multi-id.md"]
    assert len(rules) == 2
    assert rules[0].description == "first"
    assert rules[1].description == "second"


# --- Test 4: malformed JSON exits nonzero and names the file path ---

def test_malformed_json_exits_loud(tmp_path):
    bad = tmp_path / "broken.json"
    with open(bad, "w", encoding="utf-8", newline="\n") as f:
        f.write("{not valid json")
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(tmp_path)
    msg = str(exc_info.value)
    assert "error:" in msg
    assert str(bad) in msg


# --- Test 5: id/filename mismatch exits nonzero and names both values ---

def test_id_filename_mismatch_exits_loud(tmp_path):
    _write_rule_file(tmp_path, "declared-id", [_one_rule()], filename="different-name.json")
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(tmp_path)
    msg = str(exc_info.value)
    assert "error:" in msg
    assert "declared-id" in msg
    assert "different-name" in msg


# --- Test 6: empty stock, non-string description, non-list stock, empty rules array each exit nonzero ---

def test_empty_stock_exits_loud(tmp_path):
    _write_rule_file(tmp_path, "empty-stock-id", [_one_rule(stock=[])])
    with pytest.raises(SystemExit):
        MOD._load_rules(tmp_path)


def test_non_string_description_exits_loud(tmp_path):
    _write_rule_file(tmp_path, "bad-desc-id", [_one_rule(description=123)])
    with pytest.raises(SystemExit):
        MOD._load_rules(tmp_path)


def test_stock_not_a_list_exits_loud(tmp_path):
    rule_id = "stock-not-list-id"
    data = {"id": rule_id, "rules": [{"description": "d", "stock": "not a list", "unnerf": ["u"]}]}
    path = tmp_path / f"{rule_id}.json"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    with pytest.raises(SystemExit):
        MOD._load_rules(tmp_path)


def test_empty_rules_array_exits_loud(tmp_path):
    _write_rule_file(tmp_path, "empty-rules-id", [])
    with pytest.raises(SystemExit):
        MOD._load_rules(tmp_path)


# --- Test 7: an unknown extra key on a rule object loads without error ---

def test_unknown_extra_key_is_ignored(tmp_path):
    rule_id = "provenance-id"
    data = {
        "id": rule_id,
        "rules": [
            {"description": "d", "stock": ["s"], "unnerf": ["u"], "provenance": "v2.1.258 bucket-analysis"},
        ],
    }
    path = tmp_path / f"{rule_id}.json"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    result = MOD._load_rules(tmp_path)
    assert result[f"{rule_id}.md"][0].description == "d"


# --- Regression checks: loader-contract checks on the untouched surfaces ---
# (A baseline-id-set check lived here until 2026-11-10. It read a recorded
# pre-refactor dump under a run scratchpad that was later deleted, so it failed
# with FileNotFoundError, and its hard-coded id set went stale the moment a new
# rule was added. The live guards below cover the same surfaces without a
# baseline file: --only still resolves one .md key, and no loaded body holds a
# CR. The whole-catalog id set is exercised by the apply/--check path instead.)


def test_only_flag_resolves_exactly_one_file():
    """The --only contract still resolves: --only <id>.md --dry-run reports
    work for exactly that one file and reports no missing file. --only
    compares against the .md-suffixed key, so this proves the suffix
    survived the refactor."""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--only", "agent-auto-mode-rule-reviewer.md", "--dry-run"],
        cwd=str(HERE.parent),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Files processed : 1" in proc.stdout
    assert "Missing files   : 0" in proc.stdout


def test_no_loaded_body_contains_a_cr_character():
    """A stray CR makes content.replace(rule.stock, rule.unnerf, 1) silently
    fail to match; guard the whole live catalog against it."""
    for filename, rules in MOD.RULES.items():
        for rule in rules:
            assert "\r" not in rule.stock, filename
            assert "\r" not in rule.unnerf, filename


# --- Cases A-D: malformed shapes that must fail loudly, not raise AttributeError ---
# (fix-01 review: these five shapes escape today's validation and either crash
# with an uncaught AttributeError or silently load a corrupting rule.)


def test_non_object_top_level_exits_loud_case_a(tmp_path):
    """Case A: a rules/<id>.json file whose top-level JSON value is a list,
    not an object. Today: data.get("id") raises AttributeError because a
    list has no .get method. Expected: SystemExit with an error: message
    naming this file."""
    bad = tmp_path / "case-a.json"
    bad.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(tmp_path)
    msg = str(exc_info.value)
    assert "error:" in msg
    assert str(bad) in msg


def test_non_object_rule_element_exits_loud_case_b(tmp_path):
    """Case B: a rule entry inside the "rules" array that is a string, not
    an object. Today: r.get("description") raises AttributeError because a
    string has no .get method. Expected: SystemExit with an error: message
    naming this file."""
    rule_id = "case-b"
    data = {
        "id": rule_id,
        "rules": [_one_rule(), "a stray string"],
    }
    path = tmp_path / f"{rule_id}.json"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(tmp_path)
    msg = str(exc_info.value)
    assert "error:" in msg
    assert str(path) in msg


def test_stock_joins_to_empty_string_exits_loud_case_c(tmp_path):
    """Case C: a "stock" array holding only one empty string, e.g. [""].
    The array is non-empty and every element is a string, so today's
    isinstance checks pass and the rule loads with Rule.stock == "". An
    empty stock string matches "" in content unconditionally at apply time,
    corrupting the target file. Expected: SystemExit with an error: message
    naming this file."""
    path = _write_rule_file(tmp_path, "case-c", [_one_rule(stock=[""])])
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(tmp_path)
    msg = str(exc_info.value)
    assert "error:" in msg
    assert str(path) in msg


def test_missing_rules_dir_exits_loud():
    """A rules_dir path that does not exist on disk must not load silently to
    an empty catalog. Before the JSON-catalog refactor, the catalog was a
    265-entry Python literal that could never be empty; apply_rules() then
    becomes a silent no-op with exit 0 for a typo'd or moved path. Expected:
    SystemExit with an error: message naming the missing directory.
    RED today: _load_rules returns {} with no raise, because
    Path.glob("*.json") on a non-existent directory yields nothing rather
    than erroring."""
    missing_dir = Path(__file__).resolve().parent / "does-not-exist-rules-dir-fixture"
    assert not missing_dir.exists()
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(missing_dir)
    msg = str(exc_info.value)
    assert msg.startswith("error:")
    assert str(missing_dir) in msg


def test_empty_rules_dir_exits_loud(tmp_path):
    """A rules_dir that exists but holds zero *.json files must fail loudly
    with the same silent-no-op risk as the missing-directory case above.
    Expected: SystemExit with an error: message naming the empty directory.
    RED today: _load_rules returns {} with no raise."""
    assert list(tmp_path.glob("*.json")) == []
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(tmp_path)
    msg = str(exc_info.value)
    assert msg.startswith("error:")
    assert str(tmp_path) in msg


def test_body_line_with_cr_exits_loud_case_d(tmp_path):
    """Case D: a "stock" (or "unnerf") line array element that contains a
    carriage return byte. Today it loads unchanged: the CR silently breaks
    content.replace(rule.stock, rule.unnerf) at apply time because the
    working-copy file on disk never contains a literal CR mid-line.
    Expected: SystemExit with an error: message naming this file."""
    path = _write_rule_file(
        tmp_path,
        "case-d",
        [_one_rule(stock=["a line with a \r carriage return"])],
    )
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(tmp_path)
    msg = str(exc_info.value)
    assert "error:" in msg
    assert str(path) in msg


# --- Idempotency guard in _load_rules: a rule whose `stock` is contained in its
# `unnerf` must fail loudly at LOAD time. apply_rules() tests `rule.stock in
# content` before `rule.unnerf in content`, so a stock that is a substring of (or
# equal to) its unnerf would re-apply on every run and --check would never settle.
# The guard lives in _load_rules (not apply_rules) so it also covers --dump-rules
# and any other consumer of the loaded catalog. The 2026-11-10 web-fetch rule hit
# the substring case; a stock==unnerf no-op is the equal case the binary patcher
# reports FAILED. A SystemExit at load time means the file never loads, so no rule
# can reach apply_rules or --dump-rules — the whole-file "nothing applies" property
# is enforced by the raise, not by a per-result assertion.


def test_loader_rejects_stock_substring_of_unnerf(tmp_path):
    path = _write_rule_file(tmp_path, "subset-id", [
        _one_rule(
            description="substring",
            stock=["Keep it short."],
            unnerf=["Do not keep it short. Keep it short. is the wrong instruction."],
        ),
    ])
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(tmp_path)
    msg = str(exc_info.value)
    assert "error:" in msg
    assert str(path) in msg
    assert "is a substring of" in msg


def test_loader_rejects_stock_equal_to_unnerf(tmp_path):
    path = _write_rule_file(tmp_path, "equal-id", [
        _one_rule(description="no-op", stock=["Done."], unnerf=["Done."]),
    ])
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(tmp_path)
    msg = str(exc_info.value)
    assert "error:" in msg
    assert str(path) in msg
    assert "equals" in msg


def test_loader_accepts_good_rule(tmp_path):
    """A rule whose stock is NOT contained in its unnerf loads cleanly."""
    _write_rule_file(tmp_path, "good-id", [
        _one_rule(description="good", stock=["Be brief."], unnerf=["Be thorough and complete."]),
    ])
    result = MOD._load_rules(tmp_path)
    assert result["good-id.md"][0].stock == "Be brief."
    assert result["good-id.md"][0].unnerf == "Be thorough and complete."


def test_loader_accepts_blank_unnerf(tmp_path):
    """A blank un-nerf ("unnerf": [""]) deletes the stock text from the binary.
    It loads with unnerf == "". An empty unnerf LIST still exits loud."""
    _write_rule_file(tmp_path, "blank-id", [
        _one_rule(description="blank", stock=["Auto mode's classifier blocked this script"], unnerf=[""]),
    ])
    result = MOD._load_rules(tmp_path)
    assert result["blank-id.md"][0].stock == "Auto mode's classifier blocked this script"
    assert result["blank-id.md"][0].unnerf == ""


def test_loader_rejects_empty_unnerf_list(tmp_path):
    path = _write_rule_file(tmp_path, "empty-list-id", [_one_rule(unnerf=[])])
    with pytest.raises(SystemExit) as exc_info:
        MOD._load_rules(tmp_path)
    assert str(path) in str(exc_info.value)


# The stage-1 classifier parser (parseXmlBlock in yoloClassifier.ts) matches
# <block>yes|no anywhere outside <thinking>, not only at the reply start, and the
# severity sites parse a <severity>N</severity> tag. The parse fails on exactly
# two conditions: the decision tag is absent, or a conflicting yes/no pair
# appears (<block>yes ... <block>no). These rules flip the block BIAS toward
# allow, so the live un-nerf must keep its decision tag and must not embed a
# conflicting literal yes/no pair. Leading analysis text before the tag is safe.
STAGE1_CLASSIFIER_RULES = {
    "system-prompt-permission-classifier-stage-1-block-bias",
    "agent-prompt-safety-classifier-block-response-format",
    "agent-prompt-harm-severity-grader-stage-1",
    "agent-prompt-action-severity-classifier-output",
    "system-prompt-permission-classifier-output-format-reminder",
}


def test_live_stage1_classifier_unnerfs_keep_the_decision_tag():
    import re
    for pid in STAGE1_CLASSIFIER_RULES:
        rules = MOD.RULES.get(f"{pid}.md")
        assert rules, f"missing live rule {pid}"
        for rule in rules:
            u = rule.unnerf
            is_severity = "<severity>" in rule.stock
            tag = "<severity>" if is_severity else "<block>"
            assert tag in u, f"{pid}: un-nerf dropped the {tag} decision tag"
            # The un-nerf must not embed a conflicting literal yes/no pair, which
            # would make parseXmlBlock treat a real reply quoting it as unparseable.
            verdicts = {m.lower() for m in re.findall(r"<block>(yes|no)\b", u, re.I)}
            assert len(verdicts) <= 1, \
                f"{pid}: un-nerf embeds a conflicting <block> yes/no pair {verdicts}"


def test_live_catalog_has_no_stock_contained_in_its_unnerf():
    """Whole-catalog guard: no live rule may have its stock contained in its
    unnerf, or it would re-apply every run. MOD.RULES was loaded by the live
    _load_rules at import, so this re-asserts the guard held across the real
    catalog and pins the 2026-11-10 web-fetch reword against regression."""
    for filename, rules in MOD.RULES.items():
        for rule in rules:
            assert rule.stock not in rule.unnerf, (
                f"{filename}: rule {rule.description!r} has stock contained in unnerf"
            )
