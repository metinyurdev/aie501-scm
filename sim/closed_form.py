import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.optimize import minimize_scalar
from statsmodels.stats.proportion import proportion_confint

ROOT = Path(__file__).resolve().parents[1]
sys.path += [str(ROOT / "src"), str(ROOT / "analysis")]

from run_models import OUT, author_clusters, load
from verify_repos import DAY, END, START

MINUTE = 1 / 1440
EXPONENTS = {"log_L": "L", "log_T": "T", "log_S": "S"}
BINS = [0, 0.1, 0.5, 1, 2, 3, 5, 10, 20, 50, np.inf]
RISK_LEVELS = [0.05, 0.10, 0.20]
CHANGE = 0.25
CLOGLOG = sm.families.Binomial(sm.families.links.CLogLog())


def little(repos):
    start, end = pd.Timestamp(START, tz="UTC"), pd.Timestamp(END, tz="UTC")
    weeks = pd.date_range(start, end, freq="7D")
    rows = []
    for repo in repos:
        prs = pd.read_csv(ROOT / "data/raw/prs" / f"{repo.replace('/', '__')}.csv", parse_dates=["olusturma", "birlesme"])
        rate = len(prs) / (end - start).days
        life = ((prs["birlesme"] - prs["olusturma"]).dt.total_seconds() / DAY).mean()
        counted = np.mean([((prs["olusturma"] <= t) & (prs["birlesme"] > t)).sum() for t in weeks])
        rows.append({"repo": repo, "lambda": rate, "W": life, "L_little": rate * life, "L_sayim": counted})
    return pd.DataFrame(rows)


def loglik(y, rate):
    return np.sum(np.where(y == 1, np.log(-np.expm1(-rate) + 1e-300), -rate))


def linear_kappa(y, exposure):
    res = minimize_scalar(lambda k: -loglik(y, np.exp(k) * exposure), bounds=(-25, 2), method="bounded")
    return np.exp(res.x)


def fit_general(d, cols):
    X = pd.concat([d[cols], pd.get_dummies(d["repo"], dtype=float)], axis=1)
    return sm.GLM(d["catisma"], X, family=CLOGLOG).fit(**author_clusters(d))


def conflict(kappa, L, T, S, e):
    return -np.expm1(-kappa * L ** e["L"] * T ** e["T"] * S ** e["S"])


def tornado(base, e):
    def p(**change):
        v = {k: x * change.get(k, 1) for k, x in base.items()}
        return conflict(v["kappa"], v["lambda"] * v["W"] + 1, v["T"], v["S"], e)

    rows = [{"girdi": k, "taban_deger": x, "taban": p(), "dusuk": p(**{k: 1 - CHANGE}), "yuksek": p(**{k: 1 + CHANGE})}
            for k, x in base.items()]
    t = pd.DataFrame(rows)
    return t.iloc[(t["yuksek"] - t["dusuk"]).abs().argsort()[::-1]]


def main():
    d = load("prs.csv")
    y = d["catisma"].to_numpy()
    d["L"], d["T"], d["S"] = d["acik_pr"] + 1, d["dal_omru"].clip(lower=MINUTE), 1 + d["ekleme"] + d["silme"]
    for col, name in EXPONENTS.items():
        d[col] = np.log(d[name])
    exposure = (d["L"] * d["T"]).to_numpy()

    common = linear_kappa(y, exposure) * exposure
    by_repo = np.empty(len(d))
    for i in d.groupby("repo").indices.values():
        by_repo[i] = linear_kappa(y[i], exposure[i]) * exposure[i]
    power, full = fit_general(d, ["log_L", "log_T"]), fit_general(d, list(EXPONENTS))

    n_repo = d["repo"].nunique()
    fits = [("κ·L·T, ortak κ", 1, loglik(y, common)), ("κ·L·T, depoya özgü κ", n_repo, loglik(y, by_repo)),
            ("κ·L^a·T^b", n_repo + 2, power.llf), ("κ·L^a·T^b·S^c", n_repo + 3, full.llf)]
    models = pd.DataFrame(fits, columns=["model", "parametre", "loglik"])
    models["aic"] = 2 * models["parametre"] - 2 * models["loglik"]

    ci = full.conf_int()
    exponents = pd.DataFrame([{"us": n, "deger": full.params[c], "alt": ci.at[c, 0], "ust": ci.at[c, 1]}
                              for c, n in EXPONENTS.items()])
    e = dict(zip(exponents["us"], exponents["deger"]))
    kappa = np.exp(full.params.drop(list(EXPONENTS)))

    d["dogrusal"], d["genel"] = -np.expm1(-by_repo), full.fittedvalues
    g = d.groupby(pd.cut(d["T"], BINS), observed=True)
    calibration = g.agg(n=("catisma", "size"), catisma=("catisma", "sum"), T=("T", "median"),
                        gozlenen=("catisma", "mean"), dogrusal=("dogrusal", "mean"), genel=("genel", "mean"))
    calibration["alt"], calibration["ust"] = proportion_confint(calibration["catisma"], calibration["n"], method="wilson")

    flow = little(d["repo"].unique())
    base = {"kappa": kappa.median(), "lambda": flow["lambda"].median(), "W": flow["W"].median(),
            "T": d["T"].median(), "S": d["S"].median()}

    med = d.groupby("repo")[["L", "S"]].median().loc[kappa.index]
    longest = d.groupby("repo")["T"].quantile(0.99).loc[kappa.index]
    limits = pd.DataFrame({"repo": kappa.index, "kappa": kappa.to_numpy(), "gun_p99": longest.to_numpy()})
    for p in RISK_LEVELS:
        scale = kappa * med["L"] ** e["L"] * med["S"] ** e["S"]
        days = (-np.log1p(-p) / scale) ** (1 / e["T"])
        # Deponun gözlenen dal ömürlerinin dışına taşan eşikler boş bırakılır.
        limits[f"gun_{p:.0%}"] = days.where(days <= longest).to_numpy()

    results = {"little": flow, "poisson_modelleri": models, "poisson_usleri": exponents,
               "poisson_kalibrasyon": calibration.reset_index(drop=True), "tornado": tornado(base, e), "risk_gunleri": limits}
    OUT.mkdir(exist_ok=True)
    for name, table in results.items():
        table.to_csv(OUT / f"{name}.csv", index=False)
        print(f"\n[{name}]\n{table.round(4).to_string(index=False)}")


if __name__ == "__main__":
    main()
