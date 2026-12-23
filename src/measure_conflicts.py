import argparse
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from verify_repos import DAY, ROOT, clone, run

SEED = 29
MAX_PRS = 3000
WORKERS = 6
FETCH_BATCH = 500
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(path, *args):
    return run("git", "-C", str(path), *args)


def fetch_heads(path, repo, prs):
    url = f"https://github.com/{repo}.git"
    have = {int(r) for r in git(path, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/pr").split()}
    missing = set(prs) - have
    if missing:
        remote = {int(line.split("/")[-2]) for line in git(path, "ls-remote", url, "refs/pull/*/head").splitlines()}
        missing = sorted(missing & remote)
        for i in range(0, len(missing), FETCH_BATCH):
            specs = [f"+refs/pull/{n}/head:refs/pr/{n}" for n in missing[i:i + FETCH_BATCH]]
            git(path, "fetch", "-q", "--no-tags", "--no-auto-gc", url, *specs)
        have |= set(missing)
    return have


def conflicts(path, ours, theirs):
    # merge=union gibi kurallar bugünkü değil, birleştirme anındaki .gitattributes dosyasından okunur.
    p = subprocess.run(
        ["git", "-C", str(path), f"--attr-source={ours}", "merge-tree",
         "--write-tree", "--name-only", "--no-messages", "-z", ours, theirs],
        capture_output=True, env=GIT_ENV,
    )
    if p.returncode > 1:
        raise RuntimeError(p.stderr.decode(errors="replace").strip())
    return {f for f in p.stdout.split(b"\0")[1:] if f} if p.returncode else set()


def measure(path, pr, heads):
    base = f"{pr.birlestirme_sha}^1"
    if pr.ebeveyn == 2:
        head = f"{pr.birlestirme_sha}^2"
    elif pr.pr in heads:
        head = f"refs/pr/{pr.pr}"
    else:
        return {"durum": "dal ucu yok"}
    try:
        log = git(path, "log", "--format=%H %ct %at %P", f"{base}..{head}")
    except RuntimeError:
        return {"durum": "commit yok"}

    commits = [line.split() for line in log.splitlines()]
    if not commits:
        return {"durum": "boş dal"}
    # Yeniden yazılmış geçmişte aralık, PR'ın kendi commit'lerinden çok daha fazlasını içerir.
    if pr.ebeveyn == 1 and len(commits) > pr.commit:
        return {"durum": "geçmiş uyuşmuyor"}

    own = {c[0] for c in commits}
    syncs = [c for c in commits if len(c) == 5 and not (c[3] in own and c[4] in own)]
    authored = [int(c[2]) for c in commits if len(c) <= 4]
    try:
        files = [conflicts(path, c[3], c[4]) for c in syncs]
    except RuntimeError:
        return {"durum": "merge-tree hatası"}

    merged = pr.birlesme.timestamp()
    first = min(authored) if authored else None
    first_sync = min((int(c[1]) for c in syncs), default=merged)
    return {
        "durum": "tamam",
        "dal_omru": max(0, merged - first) / DAY if first else None,
        "ilk_senkron_omru": max(0, min(first_sync, merged) - first) / DAY if first else None,
        "senkron": len(syncs),
        "catisan_senkron": sum(map(bool, files)),
        "catisan_dosya": len(set().union(*files)),
        "catisma": int(any(files)),
    }


def add_context(prs):
    created = np.sort(prs["olusturma"].astype("int64"))
    merged = np.sort(prs["birlesme"].astype("int64"))
    now = prs["birlesme"].astype("int64")
    prs["acik_pr"] = np.searchsorted(created, now, "right") - np.searchsorted(merged, now, "right")
    humans = prs[~prs["bot"]]
    prs["aktif_yazar"] = prs["ay"].map(humans.groupby("ay")["yazar"].nunique())
    return prs


def process(row):
    repo = row["repo"]
    path = clone(repo, full=True, branch=row["ana_dal"])
    prs = pd.read_csv(ROOT / "data/raw/prs" / f"{repo.replace('/', '__')}.csv", parse_dates=["olusturma", "birlesme"])
    prs["ay"] = prs["birlesme"].dt.strftime("%Y-%m")
    prs = add_context(prs)
    prs = prs[~prs["bot"] & ~prs["surum_dali"] & prs["ebeveyn"].between(1, 2)]
    prs = prs.sample(min(MAX_PRS, len(prs)), random_state=SEED).sort_values("pr").reset_index(drop=True)

    heads = fetch_heads(path, repo, prs.loc[prs["ebeveyn"] == 1, "pr"])
    with ThreadPoolExecutor(WORKERS) as pool:
        measured = list(pool.map(lambda pr: measure(path, pr, heads), prs.itertuples()))

    prs["pr_omru"] = (prs["birlesme"] - prs["olusturma"]).dt.total_seconds() / DAY
    prs["yontem"] = prs["ebeveyn"].map({1: "squash/rebase", 2: "merge"})
    prs.insert(0, "repo", repo)
    prs.insert(1, "strateji", row["strateji"])
    return pd.concat([prs.drop(columns=["bot", "surum_dali", "ebeveyn", "birlestirme_sha"]), pd.DataFrame(measured)], axis=1)


def summarize(table):
    ok = table[table["durum"] == "tamam"]
    g = ok.groupby(["strateji", "repo"])
    out = pd.DataFrame({
        "pr": g.size(),
        "squash_pct": 100 * g["yontem"].agg(lambda s: (s != "merge").mean()),
        "dal_omru_medyan": g["dal_omru"].median(),
        "senkron_pct": 100 * g["senkron"].agg(lambda s: (s > 0).mean()),
        "catisma_pct": 100 * g["catisma"].mean(),
        "catisma": g["catisma"].sum().astype(int),
    }).round(2)
    out["elenen"] = table[table["durum"] != "tamam"].groupby(["strateji", "repo"]).size()
    return out.fillna({"elenen": 0}).astype({"elenen": int})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", help="tek depo (owner/name)")
    args = ap.parse_args()

    repos = pd.read_csv(ROOT / "repos.csv")
    if args.repo:
        repos = repos[repos["repo"] == args.repo]
    parts, failed = [], 0
    for row in repos.to_dict("records"):
        try:
            parts.append(process(row))
            print(f"tamam  {row['repo']}", flush=True)
        except Exception as e:
            failed += 1
            print(f"HATA   {row['repo']}: {e}", flush=True)

    if parts:
        table = pd.concat(parts, ignore_index=True)
        table.to_csv(ROOT / "data/processed" / ("prs_tek.csv" if args.repo else "prs.csv"), index=False)
        print("\n" + summarize(table).to_string())
        print("\n" + table["durum"].value_counts().to_string())
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
