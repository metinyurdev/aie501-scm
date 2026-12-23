import argparse
import calendar
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
START, END = "2023-01-01", "2026-01-01"
MIN_PR_MERGES = 200
MIN_SYNC_PCT = 1.0
MAX_SIZE_MB = 2048
MAX_TBD_PR_DAYS = 2.0
PRS_PER_MONTH = 40
DAY = 86400

BOT = re.compile(r"(\[bot\]|[-_]bot|Bot|mobilebot|github-ci)$")
DEVELOP = re.compile(r"^(dev|devel|develop|development)$")
MAIN = re.compile(r"^(main|master|trunk)$")
RELEASE = re.compile(r"^releases?[/-]")

PR_FIELDS = """nodes { ... on PullRequest {
  createdAt mergedAt author { __typename login }
  mergeCommit { parents(first: 1) { totalCount } } } }"""


def run(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout).strip()[-300:])
    return p.stdout


def gh_json(*args, retries=6):
    for attempt in range(retries):
        try:
            return json.loads(run("gh", "api", *args))
        except RuntimeError as e:
            if attempt == retries - 1:
                raise
            limited = re.search(r"HTTP (403|429)|rate limit", str(e))
            wait = min(60 * 2**attempt, 900) if limited else 5 * 2**attempt
            if limited:
                print(f"bekle  istek sınırı, {wait} sn", flush=True)
            time.sleep(wait)


def epoch(date):
    return datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp()


def clone(repo, full, branch=None):
    path = ROOT / "repos" / ("full" if full else "graph") / f"{repo.replace('/', '__')}.git"
    if not path.exists():
        tmp = path.with_suffix(".tmp")
        run("rm", "-rf", str(tmp))
        tmp.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/{repo}.git"
        scope = [] if full else ["--filter=tree:0"]
        if branch:
            scope += ["--single-branch", "--branch", branch]
        run("git", "clone", "-q", "--bare", *scope, url, str(tmp))
        if branch:
            run("git", "-C", str(tmp), "fetch", "-q", url, "+refs/tags/*:refs/tags/*")
        tmp.rename(path)
    return path


def merge_stats(path, branch):
    commits, order = {}, []
    log = run("git", "-C", str(path), "log", "--format=%H %ct %at %P", f"refs/heads/{branch}")
    for line in log.splitlines():
        sha, committed, authored, *parents = line.split()
        commits[sha] = int(committed), int(authored), parents

    sha = run("git", "-C", str(path), "rev-parse", f"refs/heads/{branch}").strip()
    while sha:
        order.append(sha)
        sha = next(iter(commits[sha][2]), None)

    start, end = epoch(START), epoch(END)
    seen, ages, main_commits, synced = set(), [], 0, 0
    for sha in reversed(order):
        committed, _, parents = commits[sha]
        seen.add(sha)
        # Ana dalın önceki geçmişi "seen" içinde olduğundan kalanlar yalnızca bu PR'ın commit'leridir.
        stack, authored, has_sync = list(parents[1:]), [], False
        while stack:
            c = stack.pop()
            if c in seen:
                continue
            seen.add(c)
            _, at, ps = commits[c]
            if len(ps) > 1:
                has_sync = True
            else:
                authored.append(at)
            stack.extend(ps)
        if start <= committed < end:
            main_commits += 1
            if len(parents) == 2:
                synced += has_sync
                ages.append((committed - min(authored)) / DAY if authored else None)

    n = len(ages)
    return {
        "pr_birlestirme": n,
        "birlestirme_pct": 100 * n / main_commits if main_commits else 0,
        "senkron_pct": 100 * synced / n if n else 0,
        "dal_omru_medyan_gun": pd.Series(ages, dtype=float).median(),
    }


def branch_stats(path):
    refs = run("git", "-C", str(path), "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads")
    names = refs.splitlines()
    return {
        "develop": next((n for n in names if DEVELOP.match(n)), ""),
        "main": next((n for n in names if MAIN.match(n)), ""),
        "release_dali": sum(bool(RELEASE.match(n)) for n in names),
    }


def pr_stats(repo):
    first, last = int(START[:4]), int(END[:4])
    months = [(y, m) for y in range(first, last) for m in range(1, 13)]
    prs = []
    for i in range(0, len(months), 6):
        parts = []
        for y, m in months[i:i + 6]:
            span = f"{y}-{m:02}-01..{y}-{m:02}-{calendar.monthrange(y, m)[1]}"
            q = f"repo:{repo} is:pr is:merged created:{span} sort:created-asc"
            parts.append(f'm{y}{m:02}: search(type: ISSUE, first: {PRS_PER_MONTH}, query: "{q}") {{ {PR_FIELDS} }}')
        data = gh_json("graphql", "-f", f"query={{ {' '.join(parts)} }}")["data"]
        prs += [pr for month in data.values() for pr in month["nodes"]]

    humans = [
        pr for pr in prs
        if not pr["author"]
        or (pr["author"]["__typename"] != "Bot" and not BOT.search(pr["author"]["login"]))
    ]
    if not humans:
        return {"pr_orneklem": 0}
    t = pd.DataFrame(humans)
    days = (pd.to_datetime(t["mergedAt"]) - pd.to_datetime(t["createdAt"])).dt.total_seconds() / DAY
    parents = [pr["mergeCommit"]["parents"]["totalCount"] for pr in humans if pr["mergeCommit"]]
    return {
        "pr_orneklem": len(humans),
        "pr_omru_medyan_gun": days.median(),
        "pr_2gun_alti_pct": 100 * (days < 2).mean(),
        "iki_ebeveynli_pr_pct": 100 * sum(p == 2 for p in parents) / len(parents) if parents else None,
    }


def warnings(r):
    w = []
    if r["pr_birlestirme"] < MIN_PR_MERGES:
        w.append("az birleştirme")
    if r["senkron_pct"] < MIN_SYNC_PCT:
        w.append("senkron birleştirme yok denecek kadar az")
    if (r.get("klon_mb") or r.get("api_boyut_mb") or 0) > MAX_SIZE_MB:
        w.append("boyut sınırı aşıldı")
    if r["strateji"] == "GitFlow" and not (r["develop"] and r["main"]):
        w.append("develop/main çifti yok")
    if r["strateji"] != "GitFlow" and r["develop"]:
        w.append("develop dalı var")
    if r["strateji"] == "TBD benzeri" and r.get("pr_omru_medyan_gun", 0) > MAX_TBD_PR_DAYS:
        w.append("PR ömrü TBD için uzun")
    return w


def verify(row, full, api):
    repo, errors = row["repo"], []
    path = clone(repo, full)
    out = {"repo": repo, "strateji": row["strateji"]}
    out |= merge_stats(path, row["ana_dal"]) | branch_stats(path)
    if full:
        out["klon_mb"] = sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 2**20
    if api:
        try:
            out["api_boyut_mb"] = gh_json(f"repos/{repo}")["size"] / 1024
            out |= pr_stats(repo)
        except RuntimeError as e:
            errors.append(f"API: {e}")
    out["uyari"] = "; ".join(warnings(out) + errors)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="tam klon al ve gerçek boyutu ölç")
    ap.add_argument("--no-api", action="store_true", help="yalnızca git ölçümleri")
    ap.add_argument("--repo", help="tek depo (owner/name)")
    args = ap.parse_args()

    repos = pd.read_csv(ROOT / "repos.csv")
    if args.repo:
        repos = repos[repos["repo"] == args.repo]
        if repos.empty:
            ap.error(f"{args.repo} repos.csv içinde yok")

    results, failed = [], []
    with ThreadPoolExecutor(3) as pool:
        jobs = {r["repo"]: pool.submit(verify, r, args.full, not args.no_api) for r in repos.to_dict("records")}
        for repo, job in jobs.items():
            try:
                results.append(job.result())
                print(f"tamam  {repo}", flush=True)
            except Exception as e:
                failed.append(repo)
                print(f"HATA   {repo}: {e}", flush=True)

    if results:
        table = pd.DataFrame(results).round(2)
        name = "repo_dogrulama_tek.csv" if args.repo else "repo_dogrulama.csv"
        table.to_csv(ROOT / "data/processed" / name, index=False)
        print("\n" + table.to_string(index=False))
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
