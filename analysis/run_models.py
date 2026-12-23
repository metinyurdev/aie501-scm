from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import chi2, norm, spearmanr
from sklearn.metrics import brier_score_loss, roc_auc_score
from statsmodels.duration.survfunc import SurvfuncRight
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

import glmm

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data/processed", ROOT / "data/processed/sonuclar"
STRATEGIES = ["GitHub Flow", "GitFlow", "TBD benzeri"]
DUMMIES = STRATEGIES[1:]
CONTROLS = ["log_satir", "log_dosya", "log_acik_pr", "log_yazar"]
KNOTS = [1, 2, 3, 5]
DATA_DATE = pd.Timestamp("2026-12-21", tz="UTC")


def load(*files):
    d = pd.concat([pd.read_csv(DATA / f, parse_dates=["birlesme"]) for f in files], ignore_index=True)
    d = d[(d["durum"] == "tamam") & d["dal_omru"].notna()].reset_index(drop=True)
    d["log_omur"] = np.log1p(d["dal_omru"])
    d["log_senkron_omru"] = np.log1p(d["ilk_senkron_omru"])
    raw = {
        "log_satir": np.log1p(d["ekleme"] + d["silme"]), "log_dosya": np.log1p(d["dosya"]),
        "log_acik_pr": np.log1p(d["acik_pr"]), "log_yazar": np.log(d["aktif_yazar"]),
    }
    for name, x in raw.items():
        d[name] = (x - x.mean()) / x.std()
    for s in DUMMIES:
        d[s] = (d["strateji"] == s).astype(float)
    return d


def design(d, cols):
    return sm.add_constant(d[cols], has_constant="add")


def fit(d, cols):
    return glmm.fit(design(d, cols), d["catisma"], d["repo"])


def lrt(small, big, df):
    stat = 2 * (big.loglik - small.loglik)
    return stat, chi2.sf(stat, df)


def contrasts(m):
    ix = {n: i for i, n in enumerate(m.names)}
    rows = []
    for a, b in combinations(STRATEGIES, 2):
        c = np.zeros(len(m.beta))
        for s, sign in ((b, 1), (a, -1)):
            if s in ix:
                c[ix[s]] = sign
        est, se = c @ m.beta, np.sqrt(c @ m.cov @ c)
        rows.append({"karsilastirma": f"{b} / {a}", "or": np.exp(est), "or_alt": np.exp(est - 1.96 * se),
                     "or_ust": np.exp(est + 1.96 * se), "p": 2 * norm.sf(abs(est / se))})
    t = pd.DataFrame(rows)
    t["p_holm"] = multipletests(t["p"], method="holm")[1]
    return t


def with_repo_effects(d, cols):
    return pd.concat([d[cols], pd.get_dummies(d["repo"], dtype=float)], axis=1)


def author_clusters(d):
    return {"cov_type": "cluster", "cov_kwds": {"groups": pd.factorize(d["repo"] + d["yazar"].fillna("").astype(str))[0]}}


def fixed_effects(d, cols):
    return sm.Logit(d["catisma"], with_repo_effects(d, cols)).fit(disp=0, maxiter=200, **author_clusters(d))


def permutation_test(d, cols):
    """Strateji etiketlerini depolar arasında tüm olası biçimlerde yer değiştirir."""
    label = d.groupby("repo")["strateji"].first()
    level = fixed_effects(d, cols).params[label.index].to_numpy()
    sizes = label.value_counts()[STRATEGIES].to_numpy()
    idx = range(len(level))

    def between(groups):
        return sum(len(g) * level[list(g)].mean() ** 2 for g in groups)

    observed = between([np.flatnonzero(label == s) for s in STRATEGIES])
    stats = []
    for a in combinations(idx, sizes[0]):
        rest = [i for i in idx if i not in a]
        for b in combinations(rest, sizes[1]):
            stats.append(between([a, b, [i for i in rest if i not in b]]))
    return np.mean(np.array(stats) >= observed - 1e-12)


def piecewise(d, life):
    rest = [*DUMMIES, *CONTROLS]
    linear, rows = fit(d, [life, *rest]), []
    for k in KNOTS:
        m = fit(d.assign(kirilma=np.maximum(0, d[life] - np.log1p(k))), [life, "kirilma", *rest])
        c = np.array([n in (life, "kirilma") for n in m.names], float)
        before, after, se = m.beta[1], c @ m.beta, np.sqrt(c @ m.cov @ c)
        stat, p = lrt(linear, m, 1)
        rows.append({"olcu": life, "kirilma_gun": k, "or_once": np.exp(before), "or_sonra": np.exp(after),
                     "or_sonra_alt": np.exp(after - 1.96 * se), "or_sonra_ust": np.exp(after + 1.96 * se),
                     "lr": stat, "p": p, "aic": m.aic, "aic_kirilmasiz": linear.aic, "sigma": m.sigma})
    return pd.DataFrame(rows)


def sync_split(d):
    g = d.assign(senkronlu=d["senkron"] > 0).groupby(["strateji", "repo"])
    synced = g["senkronlu"].sum()
    return pd.DataFrame({"n": g.size(), "catisma": g["catisma"].mean(), "senkron": g["senkronlu"].mean(),
                         "senkronda_catisma": g["catisma"].sum() / synced}).reset_index()


def loocv(d, cols):
    rows, preds = [], np.empty(len(d))
    for repo in d["repo"].unique():
        test = d["repo"] == repo
        m = fit(d[~test], cols)
        p = m.predict(design(d[test], cols))
        y, base = d.loc[test, "catisma"], d.loc[~test, "catisma"].mean()
        preds[test] = p
        rows.append({"repo": repo, "n": int(test.sum()), "gozlenen": y.mean(), "tahmin": p.mean(),
                     "auc": roc_auc_score(y, p), "brier": brier_score_loss(y, p),
                     "brier_taban": np.mean((y - base) ** 2)})
    t = pd.DataFrame(rows)
    total = {"repo": "TOPLAM", "n": len(d), "gozlenen": d["catisma"].mean(), "tahmin": preds.mean(),
             "auc": roc_auc_score(d["catisma"], preds), "brier": brier_score_loss(d["catisma"], preds),
             "brier_taban": np.average(t["brier_taban"], weights=t["n"])}
    return pd.concat([t, pd.DataFrame([total])], ignore_index=True)


def correlations(d):
    rows = []
    for (s, repo), g in d.groupby(["strateji", "repo"]):
        rho, p = spearmanr(g["dal_omru"], g["catisma"])
        slope = sm.Logit(g["catisma"], design(g, ["log_omur", "log_satir", "log_dosya"])).fit(disp=0)
        lo, hi = slope.conf_int().loc["log_omur"]
        rows.append({"strateji": s, "repo": repo, "n": len(g), "rho": rho, "p": p,
                     "or_log_omur": np.exp(slope.params["log_omur"]), "or_alt": np.exp(lo), "or_ust": np.exp(hi)})
    t = pd.DataFrame(rows)
    t["p_holm"] = multipletests(t["p"], method="holm")[1]
    return t


def negative_binomial(d):
    cols = ["log_omur", *CONTROLS]
    X = with_repo_effects(d, cols)
    pois = sm.Poisson(d["catisan_dosya"], X).fit(disp=0, maxiter=200)
    m = sm.NegativeBinomial(d["catisan_dosya"], X).fit(
        start_params=np.append(pois.params, 5.0), disp=0, maxiter=500, method="bfgs", **author_clusters(d))
    if not m.mle_retvals["converged"]:
        raise RuntimeError("negatif binom yakınsamadı")
    ci = m.conf_int()
    keep = [*cols, "alpha"]
    t = pd.DataFrame({"terim": keep, "beta": m.params[keep].to_numpy(), "se": m.bse[keep].to_numpy(),
                      "alt": ci.loc[keep, 0].to_numpy(), "ust": ci.loc[keep, 1].to_numpy(), "p": m.pvalues[keep].to_numpy()})
    t["irr"] = np.where(t["terim"] == "alpha", np.nan, np.exp(t["beta"]))
    return t


def sensitivity(d):
    main = ["log_omur", *DUMMIES, *CONTROLS]
    alt = ["log_senkron_omru", *DUMMIES, *CONTROLS]
    cases = {
        "ana model": (d, main),
        "ömür ilk senkrona kadar": (d, alt),
        "yazar ve açık PR kontrolleri yok": (d, main[:-2]),
        "element-android dahil": (load("prs.csv", "prs_element-android.csv"), main),
        "yalnızca senkron içeren PR'lar": (d[d["senkron"] > 0], main),
        "ömrü 90 günü aşanlar hariç": (d[d["dal_omru"] <= 90], main),
    }
    cases |= {f"{r} hariç": (d[d["repo"] != r], main) for r in d["repo"].unique()}
    rows = []
    for name, (sub, cols) in cases.items():
        t = fit(sub, cols).table().set_index("terim")
        row = {"durum": name, "n": len(sub), "catisma": int(sub["catisma"].sum())}
        for term, key in ((cols[0], "omur"), *((s, s) for s in DUMMIES)):
            row |= {f"{key} OR": t.at[term, "or"], f"{key} alt": t.at[term, "or_alt"], f"{key} ust": t.at[term, "or_ust"]}
        rows.append(row)
    fe = fixed_effects(d, ["log_omur", *CONTROLS])
    lo, hi = fe.conf_int().loc["log_omur"]
    rows.append({"durum": "depo sabit etkili, yazar kümeli", "n": len(d), "catisma": int(d["catisma"].sum()),
                 "omur OR": np.exp(fe.params["log_omur"]), "omur alt": np.exp(lo), "omur ust": np.exp(hi)})
    return pd.DataFrame(rows)


def delivery(d):
    t = pd.read_csv(DATA / "teslim.csv").merge(d[["repo", "pr", "birlesme", "dal_omru"]], on=["repo", "pr"])
    event = t["teslim_suresi"].notna()
    censored = (DATA_DATE - t["birlesme"]).dt.total_seconds() / 86400 + t["dal_omru"]
    t["sure"], t["olay"] = t["teslim_suresi"].where(event, censored), event.astype(int)
    rows = []
    for keys in (["strateji"], ["strateji", "repo"]):
        for name, g in t.groupby(keys):
            sf = SurvfuncRight(g["sure"], g["olay"])
            with np.errstate(divide="ignore", invalid="ignore"):
                lo, hi = sf.quantile_ci(0.5)
            rows.append({"strateji": name[0], "repo": name[1] if len(name) > 1 else "TOPLAM", "n": len(g),
                         "sansurlu": int((1 - g["olay"]).sum()), "medyan": sf.quantile(0.5), "alt": lo, "ust": hi,
                         "dal_omru_medyan": g["dal_omru"].median()})
    return pd.DataFrame(rows)


def cfr():
    s = pd.read_csv(DATA / "surumler.csv", parse_dates=["tarih"], dtype={"surum": str})
    s["seri"] = s["surum"].str.split(".").str[:2].str.join(".")
    nxt = s.sort_values("tarih").groupby(["repo", "seri"])[["tarih", "yeni_commit"]].shift(-1)
    soon = (nxt["tarih"] - s["tarih"]).dt.total_seconds() <= 7 * 86400
    rows = []
    for (strategy, repo), g in s.groupby(["strateji", "repo"]):
        lo, hi = proportion_confint(g["basarisiz"].sum(), len(g), method="wilson")
        row = {"strateji": strategy, "repo": repo, "surum": len(g), "cfr": g["basarisiz"].mean(), "alt": lo, "ust": hi}
        for limit in (5, 20):
            hot = soon[g.index] & (nxt.loc[g.index, "yeni_commit"] <= limit)
            row[f"cfr_{limit}_commit"] = (hot | g["geri_alma"]).mean()
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    OUT.mkdir(exist_ok=True)
    d = load("prs.csv")
    life, controls = ["log_omur"], CONTROLS

    m_null, m_strategy = fit(d, []), fit(d, DUMMIES)
    m_no_strategy, m_main = fit(d, life + controls), fit(d, life + DUMMIES + controls)
    m_no_life = fit(d, DUMMIES + controls)

    perm_raw, perm_adj = permutation_test(d, []), permutation_test(d, life + controls[:2])
    tests = pd.DataFrame([
        ("H1 dal ömrü", *lrt(m_no_life, m_main, 1)),
        ("strateji, ham (LRT)", *lrt(m_null, m_strategy, 2)),
        ("strateji, düzeltilmiş (LRT)", *lrt(m_no_strategy, m_main, 2)),
        ("strateji, ham (permütasyon)", np.nan, perm_raw),
        ("strateji, düzeltilmiş (permütasyon)", np.nan, perm_adj),
    ], columns=["test", "lr", "p"])
    summary = pd.DataFrame([
        {"model": n, "parametre": len(m.beta) + 1, "loglik": m.loglik, "aic": m.aic, "sigma": m.sigma, "icc": m.icc}
        for n, m in (("boş", m_null), ("strateji", m_strategy), ("ömür + kontroller", m_no_strategy),
                     ("ana model", m_main))
    ])

    cv_main = loocv(d, life + DUMMIES + controls)
    cv_small = loocv(d, life + DUMMIES + controls[:2])

    results = {
        "model_ozeti": summary, "testler": tests, "ana_model": m_main.table(),
        "strateji_ham": contrasts(m_strategy), "strateji_duzeltilmis": contrasts(m_main),
        "parcali_regresyon": pd.concat([piecewise(d, "log_omur"), piecewise(d, "log_senkron_omru")]),
        "korelasyon": correlations(d), "senkron_ayrisma": sync_split(d), "loocv": cv_main, "loocv_sade": cv_small,
        "negatif_binom": negative_binomial(d), "duyarlilik": sensitivity(d),
        "teslim_suresi": delivery(d), "cfr": cfr(),
    }
    for name, table in results.items():
        table.to_csv(OUT / f"{name}.csv", index=False)
        print(f"\n[{name}]\n{table.round(4).to_string(index=False)}")


if __name__ == "__main__":
    main()
