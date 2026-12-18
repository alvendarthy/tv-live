#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scheduled scan on aiserver: aggregate + probe (CN vantage), push if changed.

Run by the aiserver systemd user timer every 2 hours (user muse).
Deterministic end to end: prints one JSON summary whose notify_text is
the exact message to post (empty = stay silent). Exits 0 with the JSON
even on failure so the caller can report the encoded error.
"""
import fcntl
import json
import os
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROXY = "http://127.0.0.1:7890"
SSH_KEY = os.environ.get("TV_LIVE_SSH_KEY",
                         os.path.expanduser("~/.ssh/github-key"))


def env():
    e = dict(os.environ)
    e["https_proxy"] = PROXY
    e["http_proxy"] = PROXY
    e["GIT_SSH_COMMAND"] = (
        f'ssh -i {SSH_KEY} -o IdentitiesOnly=yes '
        f'-o ProxyCommand="nc -X 5 -x 127.0.0.1:7890 %h %p" '
        f'-o StrictHostKeyChecking=accept-new'
    )
    return e


def run(cmd, retries=1, timeout=3600):
    last = None
    for attempt in range(retries + 1):
        try:
            p = subprocess.run(cmd, cwd=REPO, env=env(), capture_output=True,
                               text=True, timeout=timeout)
            if p.returncode == 0:
                return p
            last = p
        except subprocess.TimeoutExpired as exc:
            last = exc
        if attempt < retries:
            time.sleep(10)
    return last


def tail(text, n=400):
    return (text or "")[-n:].strip()


def main():
    summary = {"changed": False, "pushed": False, "commit": "", "pull_warning": "", "channels": 0,
               "lines": 0, "lines_live": 0, "lines_dead": 0,
               "live_emitted_lines": 0, "full_emitted_lines": 0, "probe": {},
               "notify_text": "", "error": ""}
    lock_path = os.path.join(REPO, ".scan.lock")
    lock_file = open(lock_path, "w")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        summary["error"] = "another scan is running"
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    pull = run(["git", "pull", "--ff-only"], retries=3, timeout=300)
    if not isinstance(pull, subprocess.CompletedProcess) or pull.returncode != 0:
        # HTTPS fetch can fail intermittently (TLS resets via proxy);
        # fall back to SSH fetch with the deploy key, then to local code.
        ssh_pull = run(["git", "pull", "--ff-only",
                        "git@github.com:alvendarthy/tv-live.git", "master"],
                       retries=1, timeout=300)
        if isinstance(ssh_pull, subprocess.CompletedProcess) and ssh_pull.returncode == 0:
            summary["pull_warning"] = "https pull failed, ssh pull ok"
        else:
            summary["pull_warning"] = (
                "pull failed (https+ssh), scanning with local code: "
                + tail(getattr(pull, "stderr", str(pull)), 200))

    agg = run([sys.executable, "merge_sources.py", "--fetch", "--probe",
               "--out", "output"], retries=1, timeout=3600)
    if not isinstance(agg, subprocess.CompletedProcess) or agg.returncode != 0:
        summary["error"] = "aggregator failed: " + tail(
            getattr(agg, "stderr", "") + getattr(agg, "stdout", ""))
        summary["notify_text"] = f"tv-live 扫描失败（聚合）：{summary['error']}"
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    try:
        with open(os.path.join(REPO, "output", "report.json"), encoding="utf-8") as f:
            report = json.load(f)
        totals = report.get("totals", {})
        summary["channels"] = totals.get("channels", 0)
        summary["lines"] = totals.get("lines", 0)
        summary["lines_live"] = totals.get("lines_live", 0)
        summary["lines_dead"] = totals.get("lines_dead", 0)
        emitted = {i.get("path"): i for i in report.get("emitted", [])}
        summary["live_emitted_lines"] = emitted.get("live.m3u", {}).get("lines", 0)
        summary["full_emitted_lines"] = emitted.get("full.m3u", {}).get("lines", 0)
        summary["probe"] = report.get("probe", {})
    except Exception as exc:
        summary["error"] = f"report read failed: {exc}"

    run(["git", "add", "output"], timeout=120)
    diff = run(["git", "diff", "--cached", "--quiet"], timeout=120)
    if isinstance(diff, subprocess.CompletedProcess) and diff.returncode == 0:
        # no new change; still push any earlier unpushed commit
        unpushed = run(["git", "log", "--oneline", "origin/master..HEAD"], timeout=60)
        if isinstance(unpushed, subprocess.CompletedProcess) and unpushed.stdout.strip():
            push = run(["git", "push"], retries=2, timeout=600)
            if isinstance(push, subprocess.CompletedProcess) and push.returncode == 0:
                summary["pushed"] = True
            else:
                summary["error"] = "git push failed: " + tail(getattr(push, "stderr", str(push)))
                summary["notify_text"] = f"tv-live 推送失败：{summary['error']}"
        print(json.dumps(summary, ensure_ascii=False))  # silent unless push failed
        return 0

    summary["changed"] = True
    commit = run(["git", "commit", "-m",
                  "chore: update aggregated live sources (aiserver scan)"],
                 timeout=120)
    if not isinstance(commit, subprocess.CompletedProcess) or commit.returncode != 0:
        summary["error"] = "git commit failed: " + tail(getattr(commit, "stderr", ""))
        summary["notify_text"] = f"tv-live 扫描有变化但提交失败：{summary['error']}"
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    head = run(["git", "rev-parse", "--short", "HEAD"], timeout=60)
    if isinstance(head, subprocess.CompletedProcess):
        summary["commit"] = head.stdout.strip()

    push = run(["git", "push"], retries=2, timeout=600)
    if isinstance(push, subprocess.CompletedProcess) and push.returncode == 0:
        summary["pushed"] = True
        # quantity changes are not notified; notify_text stays empty
    else:
        summary["error"] = "git push failed: " + tail(getattr(push, "stderr", str(push)))
        summary["notify_text"] = (
            f"tv-live 扫描完成并已本地提交（{summary['commit']}），但推送失败："
            f"{summary['error']}")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
