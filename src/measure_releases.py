import re
from collections import defaultdict

import pandas as pd

from verify_repos import DAY, END, ROOT, START, clone, epoch, run

FOLLOW_UP_DAYS = 7
HOTFIX_MAX_COMMITS = 10

STABLE = re.compile(r"^(?:[a-z]+-)?v?(\d+(?:\.\d+){1,2})$")
REVERT_SHA = re.compile(r"This reverts commit ([0-9a-f]{7,40})")
REVERT_TITLE = re.compile(r'^Revert "(.+)"')
PR_NUMBER = re.compile(r"^Merge pull request #(\d+)|\(#(\d+)\)$")


def load_commits(path):
    out = run("git", "-C", str(path), "log", "--branches", "--tags", "--format=%x1e%H%x1f%ct%x1f%P%x1f%s%x1f%b")
    commits = {}
    for entry in out.split("\x1e")[1:]:
        sha, ts, parents, subject, body = entry.split("\x1f", 4)
        commits[sha] = int(ts), parents.split(), subject, body
    return commits


def load_releases(path):
    out = run("git", "-C", str(path), "for-each-ref", "refs/tags", "--sort=creatordate",
              "--format=%(creatordate:unix) %(objectname) %(*objectname) %(refname:lstrip=2)")
    releases = {}
    for line in out.splitlines():
        ts, *shas, tag = line.split()
        m = STABLE.match(tag)
        if m:
            releases.setdefault(m[1], {"surum": m[1], "zaman": int(ts), "sha": shas[-1]})
    return sorted(releases.values(), key=lambda r: r["zaman"])


def assign_releases(commits, releases):
    first = {}
    for i, release in enumerate(releases):
        stack, new = [release["sha"]], 0
        while stack:
            sha = stack.pop()
            if sha in first or sha not in commits:
                continue
            first[sha] = i
            parents = commits[sha][1]
            new += len(parents) < 2
            stack.extend(parents)
        release["yeni_commit"] = new
    return first


def mark_hotfixes(releases):
    series = defaultdict(list)
    for r in releases:
        r["hotfix"] = False
        series[tuple(r["surum"].split(".")[:2])].append(r)
    for line in series.values():
        for r, nxt in zip(line, line[1:]):
            soon = nxt["zaman"] - r["zaman"] <= FOLLOW_UP_DAYS * DAY
            r["hotfix"] = soon and nxt["yeni_commit"] <= HOTFIX_MAX_COMMITS


def mark_reverts(commits, releases, first):
    by_prefix = {sha[:7]: sha for sha in commits}
    by_title = defaultdict(list)
    for sha, (ts, parents, subject, body) in commits.items():
        title = body.strip().split("\n")[0] if len(parents) > 1 else subject
        by_title[title].append((ts, sha))

    for r in releases:
        r["geri_alma"] = False
    for ts, _, subject, body in commits.values():
        m, t = REVERT_SHA.search(body), REVERT_TITLE.match(subject)
        target = by_prefix.get(m[1][:7]) if m else None
        if not target and t:
            earlier = [c for c in by_title.get(t[1], []) if c[0] < ts]
            target = max(earlier)[1] if earlier else None
        if target in first:
            release = releases[first[target]]
            if 0 <= ts - release["zaman"] <= FOLLOW_UP_DAYS * DAY:
                release["geri_alma"] = True


def delivery(prs, commits, releases, first):
    by_number = {}
    for sha, (_, _, subject, _) in commits.items():
        m = PR_NUMBER.search(subject)
        if m:
            by_number.setdefault(int(m[1] or m[2]), sha)

    rows = []
    for pr in prs.itertuples():
        sha = pr.birlestirme_sha if pr.birlestirme_sha in commits else by_number.get(pr.pr)
        i = first.get(sha)
        wait = max(0, releases[i]["zaman"] - pr.birlesme.timestamp()) / DAY if i is not None else None
        rows.append({
            "pr": pr.pr,
            "surum": releases[i]["surum"] if i is not None else "",
            "surum_bekleme": wait,
            "teslim_suresi": wait + pr.dal_omru if wait is not None else None,
        })
    return pd.DataFrame(rows)


def process(row, prs):
    repo = row["repo"]
    path = clone(repo, full=True, branch=row["ana_dal"])
    commits, releases = load_commits(path), load_releases(path)
    first = assign_releases(commits, releases)
    mark_hotfixes(releases)
    mark_reverts(commits, releases, first)

    raw = pd.read_csv(ROOT / "data/raw/prs" / f"{repo.replace('/', '__')}.csv", usecols=["pr", "birlestirme_sha"])
    deliveries = delivery(prs.merge(raw, on="pr"), commits, releases, first)

    start, end = epoch(START), epoch(END)
    table = pd.DataFrame([r for r in releases if start <= r["zaman"] < end])
    table["tarih"] = pd.to_datetime(table.pop("zaman"), unit="s", utc=True)
    table["basarisiz"] = table["hotfix"] | table["geri_alma"]
    for t in (table, deliveries):
        t.insert(0, "repo", repo)
        t.insert(1, "strateji", row["strateji"])
    return table.drop(columns="sha"), deliveries


def main():
    repos = pd.read_csv(ROOT / "repos.csv")
    prs = pd.read_csv(ROOT / "data/processed/prs.csv", parse_dates=["birlesme"])
    prs = prs[prs["durum"] == "tamam"]
    parts = []
    for row in repos.to_dict("records"):
        parts.append(process(row, prs[prs["repo"] == row["repo"]]))
        print(f"tamam  {row['repo']}", flush=True)

    releases, deliveries = (pd.concat(p, ignore_index=True) for p in zip(*parts))
    releases.to_csv(ROOT / "data/processed/surumler.csv", index=False)
    deliveries.to_csv(ROOT / "data/processed/teslim.csv", index=False)

    keys = ["strateji", "repo"]
    g, d = releases.groupby(keys), deliveries.groupby(keys)
    print("\n" + pd.DataFrame({
        "surum": g.size(),
        "hotfix": g["hotfix"].sum(),
        "geri_alma": g["geri_alma"].sum(),
        "cfr_pct": 100 * g["basarisiz"].mean(),
        "pr": d.size(),
        "surumsuz_pr": d["surum_bekleme"].agg(lambda s: s.isna().sum()),
        "bekleme_medyan": d["surum_bekleme"].median(),
        "teslim_medyan": d["teslim_suresi"].median(),
    }).round(2).to_string())


if __name__ == "__main__":
    main()
