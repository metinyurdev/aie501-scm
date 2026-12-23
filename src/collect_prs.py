import argparse
import hashlib
import hmac
import json
import secrets
import time
from datetime import date, timedelta

import pandas as pd

from verify_repos import BOT, END, MAIN, RELEASE, ROOT, START, gh_json

RAW = ROOT / "data/raw/prs"
SEARCH_LIMIT = 1000
PAUSE = 0.5

QUERY = """query($q: String!, $after: String) {
  search(type: ISSUE, query: $q, first: 100, after: $after) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest {
      number createdAt mergedAt headRefName additions deletions changedFiles
      author { __typename login }
      commits { totalCount }
      mergeCommit { oid parents(first: 2) { totalCount } } } } } }"""


def load_salt():
    path = ROOT / "data/raw/.salt"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32))
    return path.read_text().encode()


def search(q, after=None):
    args = ["-f", f"query={QUERY}", "-f", f"q={q}"]
    if after:
        args += ["-f", f"after={after}"]
    time.sleep(PAUSE)
    return gh_json("graphql", *args)["data"]["search"]


def fetch(repo, branch, start, end):
    q = f"repo:{repo} is:pr is:merged base:{branch} merged:{start}..{end} sort:created-asc"
    page = search(q)
    # Arama en fazla 1000 sonuç döndürdüğü için kalabalık aralıklar ikiye bölünür.
    if page["issueCount"] > SEARCH_LIMIT and start < end:
        mid = start + (end - start) // 2
        return fetch(repo, branch, start, mid) + fetch(repo, branch, mid + timedelta(days=1), end)
    nodes, expected = page["nodes"], page["issueCount"]
    while page["pageInfo"]["hasNextPage"]:
        page = search(q, page["pageInfo"]["endCursor"])
        nodes += page["nodes"]
    if len(nodes) != expected:
        print(f"uyarı  {repo} {start}..{end}: {expected} PR beklenirken {len(nodes)} geldi", flush=True)
    return nodes


def flatten(pr, salt):
    author = pr["author"] or {"__typename": "User", "login": ""}
    login, commit = author["login"], pr["mergeCommit"] or {}
    head = pr["headRefName"]
    return {
        "pr": pr["number"],
        "olusturma": pr["createdAt"],
        "birlesme": pr["mergedAt"],
        "yazar": hmac.new(salt, login.encode(), hashlib.sha256).hexdigest()[:16] if login else "",
        "bot": author["__typename"] == "Bot" or bool(BOT.search(login)),
        "surum_dali": bool(MAIN.match(head) or RELEASE.match(head)),
        "ekleme": pr["additions"],
        "silme": pr["deletions"],
        "dosya": pr["changedFiles"],
        "commit": pr["commits"]["totalCount"],
        "birlestirme_sha": commit.get("oid", ""),
        "ebeveyn": commit["parents"]["totalCount"] if commit else 0,
    }


def fetch_month(repo, branch, month, salt):
    part = RAW / "aylik" / repo.replace("/", "__") / f"{branch.replace('/', '_')}_{month}.json"
    if not part.exists():
        nodes = fetch(repo, branch, month.start_time.date(), month.end_time.date())
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_text(json.dumps([flatten(pr, salt) for pr in nodes]))
    return json.loads(part.read_text())


def collect(row, salt):
    out = RAW / f"{row['repo'].replace('/', '__')}.csv"
    if not out.exists():
        last = date.fromisoformat(END) - timedelta(days=1)
        branches = [b for b in (row["ana_dal"], row["eski_dal"]) if pd.notna(b)]
        prs = [
            pr for branch in branches
            for month in pd.period_range(START, last, freq="M")
            for pr in fetch_month(row["repo"], branch, month, salt)
        ]
        pd.DataFrame(prs).drop_duplicates("pr").sort_values("pr").to_csv(out, index=False)
    return pd.read_csv(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", help="tek depo (owner/name)")
    args = ap.parse_args()

    repos = pd.read_csv(ROOT / "repos.csv")
    if args.repo:
        repos = repos[repos["repo"] == args.repo]
    RAW.mkdir(parents=True, exist_ok=True)
    salt, failed = load_salt(), 0
    total = len(pd.period_range(START, date.fromisoformat(END) - timedelta(days=1), freq="M"))
    for row in repos.to_dict("records"):
        repo = row["repo"]
        try:
            t = collect(row, salt)
            empty = total - t["birlesme"].str[:7].nunique()
            print(f"tamam  {repo}: {len(t)} PR, {t['bot'].sum()} bot, {(t['ebeveyn'] == 1).sum()} squash/rebase, {empty} boş ay", flush=True)
        except Exception as e:
            failed += 1
            print(f"HATA   {repo}: {e}", flush=True)
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
