"""Verify a CI checkout with vt and summarize its reports."""

import argparse
import html
import json
import os
from pathlib import Path
import re
import subprocess
import tomllib
from urllib.parse import urlsplit


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def vt(*args, output=None):
    if output is None:
        return subprocess.run(["vt", *args], check=False).returncode == 0
    with output.open("w", encoding="utf-8") as stream:
        return subprocess.run(["vt", *args], stdout=stream, check=False).returncode == 0


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() and path.stat().st_size else {}


def verify_revision(plan_path):
    if not vt("init") or not vt("requirements", "import", "--apply"):
        return False
    if not vt("verify", "--all", "--dry-run", "--format", "json", output=plan_path):
        return False
    approval = read_json(plan_path).get("approval")
    return bool(approval) and vt("verify", "--all", "--approve", approval)


GATE_RESULTS = ("PASSED", "FAILED", "INDETERMINATE")


def gate_decision(exit_code, decision, badge):
    """Return the gate result when the exit code, the gate JSON and the gate badge agree."""
    result = decision.get("result")
    if exit_code not in (0, 1, 2) or result != GATE_RESULTS[exit_code] or badge.get("message") != result.lower():
        return ""
    return result


def comparison_base(env):
    if env.get("CI_PIPELINE_SOURCE") == "merge_request_event":
        event_type = env.get("CI_MERGE_REQUEST_EVENT_TYPE")
        if event_type in ("merged_result", "merge_train"):
            return "HEAD^1"
        base = env.get("CI_MERGE_REQUEST_DIFF_BASE_SHA", "")
        if not re.fullmatch(r"[a-fA-F0-9]{40}", base):
            raise ValueError("GitLab merge request requires CI_MERGE_REQUEST_DIFF_BASE_SHA")
        return base
    return "HEAD^1"


def resolve_base(base_revision):
    resolved = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "--end-of-options",
                               base_revision + "^{commit}"], text=True, capture_output=True, check=False)
    if resolved.returncode:
        print(f"Base revision {base_revision} is unavailable. The gate cannot confirm regressions.", flush=True)
        return ""
    return resolved.stdout.strip()


def verify(directory, base_revision, policy):
    base = resolve_base(base_revision) if base_revision else ""
    if base:
        head = git("rev-parse", "HEAD")
        baseline = subprocess.run(["git", "show", f"{base}:veritrellis.toml"], text=True,
                                  capture_output=True, check=False)
        config = Path("veritrellis.toml")
        default_database = ".veritrellis/state.db"
        if baseline.returncode == 0 and config.is_file():
            base_database = tomllib.loads(baseline.stdout).get("storage", {}).get("database", default_database)
            head_database = tomllib.loads(config.read_text(encoding="utf-8")).get("storage", {}).get("database", default_database)
        else:
            base_database, head_database = None, default_database
        if base_database == head_database:
            try:
                git("switch", "--detach", base)
                if not verify_revision(directory / "vt-base-plan.json"):
                    print("Baseline verification did not pass. Continuing with the proposed revision.", flush=True)
            finally:
                git("switch", "--detach", head)
        else:
            print("The revisions do not share a VeriTrellis database configuration. No baseline batch was run.", flush=True)

    if not verify_revision(directory / "vt-plan.json"):
        print("Verification of the proposed revision did not pass. The quality gate decides the result.", flush=True)
    revision = ["--base", base] if base else []
    json_ok = vt("report", "--format", "json", *revision, output=directory / "vt-report.json")
    html_ok = vt("report", "--format", "html", *revision, output=directory / "vt-report.html")
    gate_path = directory / "vt-gate.json"
    with gate_path.open("w", encoding="utf-8") as stream:
        exit_code = subprocess.run(["vt", "gate", "--policy", str(policy), "--format", "json", *revision],
                                   stdout=stream, check=False).returncode
    badges = directory / "vt-badges"
    badges_ok = vt("badges", "--output", str(badges), "--policy", str(policy),
                   "--report-url", "../vt-report.html", *revision)
    result = gate_decision(exit_code, read_json(gate_path), read_json(badges / "gate.json"))
    print(f"Quality gate: {result or 'unavailable'} (vt gate exit {exit_code})", flush=True)
    return json_ok and html_ok and badges_ok and result == "PASSED"


def markdown_text(value):
    return re.sub(r"[\\`*_{}\[\]()|!~]", lambda match: f"&#{ord(match[0])};",
                  html.escape(" ".join(str(value).split())))


def summarize_gate(decision):
    lines = ["", "#### Quality gate", ""]
    if not decision.get("result"):
        return lines + ["No quality gate decision was produced."]
    lines.extend([f"Decision: **{markdown_text(decision['result'])}**", "",
                  "| Rule | Threshold | Observed | Result | Reason |", "|---|---|---|---|---|"])
    for rule in decision.get("rules", []):
        observed = "—" if rule.get("observed") is None else f"{rule['observed']:g}"
        result = rule["result"] + (" (waived)" if rule.get("waived") else "")
        cells = (rule["name"], rule["threshold"], observed, result, rule.get("reason", ""))
        lines.append("| " + " | ".join(map(markdown_text, cells)) + " |")
    return lines


def summarize(report, plan, pull_request, artifact_url, decision=None):
    lines = ["### VeriTrellis verification", ""]
    if not report:
        lines.append("No verification report was produced.")
    else:
        for result, count in sorted(report["summary"]["current_test_outcomes"].items()):
            lines.append(f"- {markdown_text(result)}: {count}")
        lines.append(f"- Excluded checks: {len(plan.get('excluded', []))}")

    if pull_request:
        lines.extend(["", "#### Verification evolution", ""])
        evolution = report.get("evolution")
        if evolution is None:
            reason = report.get("comparison_issue", "")
            lines.append(markdown_text(reason) if reason else "Evolution is unavailable in this report.")
        else:
            lines.append(f"Base `{markdown_text(evolution['base'])}` → proposed revision `{markdown_text(evolution['head'])}`")
            lines.append("")
            for state, count in sorted(evolution["counts"].items()):
                lines.append(f"- {markdown_text(state)}: {count}")
            if not evolution["counts"]:
                lines.append("No outcome changes or evidence gaps.")
            affected = (report.get("comparison") or {}).get("potentially_affected", [])
            if affected:
                lines.extend(["", "Potentially affected: " + ", ".join(map(markdown_text, affected))])
            if evolution["requirements"]:
                lines.extend(["", "| Requirement | Criterion | Check | Change | Base | Head | Reason |",
                              "|---|---|---|---|---|---|---|"])
                for requirement in evolution["requirements"]:
                    for change in requirement["changes"]:
                        evidence = [(change.get(side) or {}) for side in ("base_evidence", "head_evidence")]
                        outcomes = [f"{record['result']} #{record['id']}" if record else "—" for record in evidence]
                        checks = " / ".join(filter(None, (change.get("selector"), change.get("profile"))))
                        cells = (requirement["id"], change["criterion"], checks or change["kind"], change["state"],
                                 *outcomes, change.get("reason", ""))
                        lines.append("| " + " | ".join(map(markdown_text, cells)) + " |")

    lines.extend(summarize_gate(decision or {}))
    if artifact_url and urlsplit(artifact_url).scheme == "https":
        lines.extend(["", f"[Download the full HTML and JSON reports, gate decision and badges](<{artifact_url}>)"])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "summary"))
    parser.add_argument("--directory", type=Path, default=Path(os.environ.get("RUNNER_TEMP", ".")))
    parser.add_argument("--policy", type=Path, default=Path("release.toml"))
    args = parser.parse_args()
    merge_request = os.environ.get("CI_PIPELINE_SOURCE") == "merge_request_event"
    pull_request = os.environ.get("GITHUB_EVENT_NAME") == "pull_request" or merge_request
    if args.command == "verify":
        return 0 if verify(args.directory, comparison_base(os.environ), args.policy) else 1
    report = read_json(args.directory / "vt-report.json")
    plan = read_json(args.directory / "vt-plan.json")
    decision = read_json(args.directory / "vt-gate.json")
    summary = summarize(report, plan, pull_request, os.environ.get("VT_ARTIFACT_URL", ""), decision)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf-8") as output:
            output.write(summary)
    else:
        (args.directory / "vt-summary.md").write_text(summary, encoding="utf-8")
    print(summary, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
