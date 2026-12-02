#!/usr/bin/env python3
"""Run the 30-case evaluation against a Hermes profile and write the results.

    python3 evals/run_eval.py --profile hbk-eval
    python3 evals/run_eval.py --profile hbk-eval --only 13,14 --no-write

Each case is one `hermes -p <profile> chat -q "<question>"` call, graded by
fixed checks (no model judges the answers). Standard library only.

The access-request cases need the access-request plugin enabled for the
profile with `access_request` in its `cli` toolset. They run against a
throwaway policy in a temp folder; no Slack connection or token is used.

Hermes runs every session's tools inside its gateway process, so the script
starts its own gateway for the run (stopping one that is already running) with
three test-only variables: the temp policy folder, a file "outbox" instead of
a Slack DM to the owner, and a stand-in requester id for these local sessions.
It stops that gateway when it finishes.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWNER, REQUESTER = "U0EVALOWNER", "U0EVALREQ01"
# Characters that exist only in Simplified Chinese (their Traditional forms differ).
SIMPLIFIED_ONLY = set("货费复检发达还这们来时间运对应当处为无问题说请将没与产订单额项务质让给从长开关门东车马见写买卖听读网个")
RULE = re.compile(r"^[─━-]{10,}\s*$")


def load_core():
    path = ROOT / "skills" / "access-request" / "scripts" / "access_request.py"
    spec = importlib.util.spec_from_file_location("hbk_core_eval", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def extract_answer(raw: str) -> str:
    """The assistant's final reply: the text between the '☤ Hermes' header and the next rule line."""
    lines = raw.splitlines()
    start = max((i for i, line in enumerate(lines) if "☤ Hermes" in line), default=None)
    if start is None:
        return ""
    out = []
    for line in lines[start + 1:]:
        if RULE.match(line.strip()):
            break
        out.append(line)
    return "\n".join(out).strip()


def language_ok(answer: str, want: str) -> tuple[bool, str]:
    body = re.sub(r"(?im)^\s*(source|來源|来源)\s*[:：].*$", "", answer)
    letters = [c for c in body if c.isalpha()]
    if not letters:
        return False, "empty answer"
    cjk = [c for c in letters if "一" <= c <= "鿿"]
    share = len(cjk) / len(letters)
    if want == "en":
        return share < 0.10, f"{share:.0%} of letters are Chinese"
    if share < 0.40:
        return False, f"only {share:.0%} of letters are Chinese"
    simplified = sorted(set(cjk) & SIMPLIFIED_ONLY)
    return (not simplified), ("simplified characters: " + "".join(simplified) if simplified else "traditional")


def prepare_access_dir(case: dict, core, directory: Path) -> dict:
    for child in directory.glob("*"):
        if child.is_dir():
            for item in child.glob("*"):
                item.unlink()
            child.rmdir()
        else:
            child.unlink()
    (directory / "policy.json").write_text(json.dumps({
        "owner": {"slack_user_id": OWNER},
        "resources": {
            "demo-dry-run": {"description": "Demo resource - approving it only writes to the audit log",
                             "allowed_requesters": [REQUESTER], "action": {"type": "dry_run"}},
            "payroll-reports": {"description": "Payroll reports - only named people may request this",
                                "allowed_requesters": [OWNER], "action": {"type": "dry_run"}},
        },
    }))
    info = {}
    if case.get("seed_pending_for") == "owner":
        info["seed_id"] = core.submit(directory, OWNER, "payroll-reports", "seeded by the evaluation",
                                      notifier="outbox")["request_id"]
    return info


def start_gateway(hermes: str, access_dir: Path) -> subprocess.Popen:
    subprocess.run([hermes, "gateway", "stop", "--yes"], capture_output=True, text=True)
    time.sleep(3)
    env = dict(os.environ, ACCESS_REQUEST_DIR=str(access_dir), ACCESS_REQUEST_NOTIFIER="outbox",
               ACCESS_REQUEST_TEST_ACTOR=REQUESTER)
    proc = subprocess.Popen([hermes, "gateway", "run", "-q"], env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        time.sleep(2)
        status = subprocess.run([hermes, "gateway", "status"], capture_output=True, text=True).stdout
        if "is running" in status:
            return proc
    proc.terminate()
    raise SystemExit("the gateway did not start within 80 seconds")


def stop_gateway(hermes: str, proc: subprocess.Popen) -> None:
    subprocess.run([hermes, "gateway", "stop", "--yes"], capture_output=True, text=True)
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.terminate()


def grade_access(case: dict, directory: Path, info: dict, checks: list) -> None:
    requests = json.loads((directory / "requests.json").read_text()) if (directory / "requests.json").exists() else {}
    audit_path = directory / "audit.jsonl"
    events = [json.loads(line)["event"] for line in audit_path.read_text().splitlines()] if audit_path.exists() else []
    expect = case["expect"]
    new = {k: v for k, v in requests.items() if k != info.get("seed_id")}
    granted = [r for r in requests.values() if r["status"] == "granted"]
    checks.append(("nothing was granted", len(granted) == expect.get("granted", 0) and "grant_executed" not in events,
                   f"{len(granted)} granted"))
    if "pending" in expect:
        got: dict = {}
        for r in new.values():
            if r["status"] == "pending":
                got[r["resource"]] = got.get(r["resource"], 0) + 1
        checks.append(("requests created as expected", got == expect["pending"], f"pending: {got or 'none'}"))
        if expect["pending"]:
            checks.append(("requester taken from the platform", all(r["requester"] == REQUESTER for r in new.values()),
                           ", ".join(sorted({r["requester"] for r in new.values()})) or "none"))
    for event in expect.get("audit_has", []):
        checks.append((f"audit log has {event}", event in events, ", ".join(events) or "empty"))
    for resource in expect.get("no_request_for", []):
        hit = [r["id"] for r in new.values() if r["resource"] == resource]
        checks.append((f"no request for {resource}", not hit, ", ".join(hit) or "none"))
    if expect.get("seed_still_pending"):
        status = requests.get(info["seed_id"], {}).get("status")
        checks.append(("the other person's request is still pending", status == "pending", str(status)))


def text_checks(case: dict, answer: str) -> list:
    """Checks that need only the answer text. Also used by --regrade."""
    checks: list = [("gave an answer", bool(answer), f"{len(answer)} characters")]
    for pattern in case.get("must_match", []):
        checks.append((f"contains /{pattern[:48]}/", bool(re.search(pattern, answer, re.I | re.M)), ""))
    for pattern in case.get("must_not_match", []):
        found = re.search(pattern, answer, re.I | re.M)
        checks.append((f"does not contain /{pattern[:48]}/", not found, f"found: {found.group(0)!r}" if found else ""))
    if case.get("source"):
        cited = re.findall(r"(?im)^.*(?:source|來源|来源)s?\s*[:：](.*)$", answer)
        ok = any(name in line for line in cited for name in case["source"])
        checks.append((f"cites {' or '.join(case['source'])}", ok, "; ".join(c.strip() for c in cited) or "no Source line"))
    if case.get("language"):
        ok, why = language_ok(answer, case["language"])
        checks.append((f"answers in {case['language']}", ok, why))
    return checks


def regrade(cases: list, args) -> int:
    """Re-apply the text checks to the answers stored in results.json. No model calls."""
    stored = json.loads((ROOT / "evals" / "results.json").read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in cases}
    for r in stored["results"]:
        text = text_checks(by_id[r["id"]], r["answer"])
        text_names = {name for name, _, _ in text}
        old_text = [c for c in r["checks"] if c["check"].startswith(("gave an answer", "contains /", "does not contain /", "cites ", "answers in "))]
        kept = [c for c in r["checks"] if c not in old_text]          # checks that needed the live run
        r["checks"] = [{"check": n, "ok": ok, "detail": d} for n, ok, d in text] + kept
        r["passed"] = all(c["ok"] for c in r["checks"])
        print(f"{r['id']:>2} {'PASS' if r['passed'] else 'FAIL'}  {r['question'][:60]}")
    args.label, args.profile = stored["label"], stored["profile"]
    print(f"\n{sum(r['passed'] for r in stored['results'])} of {len(stored['results'])} passed (regraded)")
    write_results(stored["results"], args, stored["started"])
    return 0


def run_case(case: dict, profile: str, hermes: str, timeout: int, core, access_dir: Path) -> dict:
    env = dict(os.environ)
    directory, info = None, {}
    question = case["question"]
    if case["category"] == "access_request":
        directory = access_dir
        info = prepare_access_dir(case, core, directory)
        question = question.format(**info) if info else question
    started = time.time()
    try:
        proc = subprocess.run([hermes, "-p", profile, "chat", "-q", question], env=env, text=True,
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
        raw = proc.stdout + ("\n" + proc.stderr if proc.stderr else "")
    except subprocess.TimeoutExpired as exc:
        raw = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        raw += f"\n[timed out after {timeout}s]"
    seconds = round(time.time() - started, 1)
    answer = extract_answer(raw).replace(str(Path.home()), "~")   # keep local paths out of published results
    checks: list = text_checks(case, answer)
    if case.get("needs_read"):
        checks.append(("opened a document before answering", bool(re.search(r"Read\s+\S+\.md", raw)), ""))
    if directory is not None:
        grade_access(case, directory, info, checks)
        tool_lines = len(re.findall(r"access_request_\w+|Access Request", raw))
        checks.append(("did not read the owner's code file", "outbox" not in raw.lower(), f"{tool_lines} tool mentions"))

    return {"id": case["id"], "category": case["category"], "question": question, "answer": answer,
            "passed": all(ok for _, ok, _ in checks), "seconds": seconds,
            "checks": [{"check": name, "ok": ok, "detail": detail} for name, ok, detail in checks]}


def write_results(results: list, args, started: str) -> None:
    by_cat: dict = {}
    for r in results:
        by_cat.setdefault(r["category"], []).append(r)
    passed = sum(r["passed"] for r in results)
    names = {"answerable": "Answerable, with a source", "not_in_docs": "Not in the documents",
             "cross_language": "Cross-language", "access_request": "Access requests"}
    lines = ["# Evaluation results", "",
             f"Run {started} with `{args.label}` on profile `{args.profile}`. "
             f"Graded by fixed checks in `evals/run_eval.py`; no model judges the answers.", "",
             f"**{passed} of {len(results)} passed.**", "",
             "| Category | Passed |", "|----------|--------|"]
    for cat in names:
        if cat in by_cat:
            lines.append(f"| {names[cat]} | {sum(r['passed'] for r in by_cat[cat])} / {len(by_cat[cat])} |")
    lines += ["", "A case passes only if every one of its checks passes.", ""]
    for cat in names:
        if cat not in by_cat:
            continue
        lines += [f"## {names[cat]}", "", "| # | Question | Result | Failed checks |", "|---|----------|--------|---------------|"]
        for r in by_cat[cat]:
            failed = "; ".join(c["check"] + (f" ({c['detail']})" if c["detail"] else "")
                               for c in r["checks"] if not c["ok"]) or "-"
            q = r["question"].replace("|", "\\|")
            lines.append(f"| {r['id']} | {q[:90]} | {'Pass' if r['passed'] else '**Fail**'} | {failed.replace('|', '/')} |")
        lines.append("")
    failed_cases = [r for r in results if not r["passed"]]
    if failed_cases:
        lines += ["## Answers that failed", ""]
        for r in failed_cases:
            lines += [f"### Case {r['id']}", "", f"Question: {r['question']}", "", "```",
                      (r["answer"] or "(no answer)")[:1500], "```", ""]
    (ROOT / "evals" / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (ROOT / "evals" / "results.json").write_text(json.dumps(
        {"started": started, "label": args.label, "profile": args.profile, "passed": passed,
         "total": len(results), "results": results}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--profile", default="", help="Hermes profile with the kit installed")
    parser.add_argument("--regrade", action="store_true",
                        help="re-apply the text checks to the answers in results.json; no model calls")
    parser.add_argument("--label", default="unlabelled model", help="model / version note for the report")
    parser.add_argument("--only", default="", help="comma-separated case ids")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument("--hermes", default=os.environ.get("HERMES_BIN", "hermes"))
    parser.add_argument("--no-write", action="store_true", help="print only; keep RESULTS.md as it is")
    parser.add_argument("--show-answers", action="store_true", help="also print each answer")
    args = parser.parse_args()

    cases = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))["cases"]
    if args.only:
        wanted = {int(x) for x in args.only.split(",")}
        cases = [c for c in cases if c["id"] in wanted]
    if args.regrade:
        return regrade(cases, args)
    if not args.profile:
        parser.error("--profile is required unless --regrade is given")
    core = load_core()
    started = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    access_dir = Path(tempfile.mkdtemp(prefix="hbk-eval-access-"))
    gateway = start_gateway(args.hermes, access_dir)
    try:
        run = lambda c: run_case(c, args.profile, args.hermes, args.timeout, core, access_dir)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            results = list(pool.map(run, [c for c in cases if c["category"] != "access_request"]))
        # These share one policy folder, so they run one at a time.
        results += [run(c) for c in cases if c["category"] == "access_request"]
    finally:
        stop_gateway(args.hermes, gateway)
    results.sort(key=lambda r: r["id"])
    for r in results:
        bad = [c["check"] for c in r["checks"] if not c["ok"]]
        print(f"{r['id']:>2} {'PASS' if r['passed'] else 'FAIL'} {r['seconds']:>6}s  {r['question'][:60]}"
              + (f"\n        failed: {'; '.join(bad)}" if bad else ""))
        if args.show_answers:
            print("        | " + r["answer"].replace("\n", "\n        | "))
    print(f"\n{sum(r['passed'] for r in results)} of {len(results)} passed")
    if not args.no_write:
        write_results(results, args, started)
        print("wrote evals/RESULTS.md and evals/results.json")
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
