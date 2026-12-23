import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path += [str(ROOT / "sim"), str(ROOT / "analysis"), str(ROOT / "src")]

from closed_form import conflict
from run_models import OUT, load

PAPER = ROOT / "paper"
STRATEGIES = ["GitFlow", "GitHub Flow", "TBD benzeri"]


def en(x, digits=2):
    whole, _, frac = f"{abs(x):,.{digits}f}".partition(".")
    return ("$-$" if x < 0 else "") + whole.replace(",", r"\,") + (f".{frac}" if frac else "")


def tr(x, digits=2):
    return en(x, digits).replace(".", "{,}")


def interval(r, digits=2, keys=("or_alt", "or_ust"), scale=1, fmt=tr):
    return "--".join(fmt(scale * r[k], digits) for k in keys)


def pvalue(p, fmt=tr):
    return f"$<$\\,{fmt(0.001, 3)}" if p < 0.001 else fmt(p, 2)


def read(name):
    return pd.read_csv(OUT / f"{name}.csv")


def short(repo):
    return repo if repo in ("cli/cli", "nf-core/tools") else repo.split("/")[1]


def collect():
    prs = pd.read_csv(ROOT / "data/processed/prs.csv")
    raw = pd.concat(pd.read_csv(ROOT / "data/raw/prs" / f"{r.replace('/', '__')}.csv") for r in prs["repo"].unique())
    d = load("prs.csv")
    main, tests = read("ana_model").set_index("terim"), read("testler").set_index("test")
    sens, piece = read("duyarlilik").set_index("durum"), read("parcali_regresyon")
    raw_s, adj_s = (read(n).set_index("karsilastirma") for n in ("strateji_ham", "strateji_duzeltilmis"))
    corr, sync, cfr = read("korelasyon"), read("senkron_ayrisma"), read("cfr").set_index("repo")
    cv, cv_small = read("loocv").set_index("repo"), read("loocv_sade").set_index("repo")
    pois, exps = read("poisson_modelleri").set_index("model"), read("poisson_usleri").set_index("us")
    cal, tor = read("poisson_kalibrasyon"), read("tornado").set_index("girdi")
    nb, little, limits = read("negatif_binom").set_index("terim"), read("little"), read("risk_gunleri").set_index("repo")
    lead = read("teslim_suresi")
    lead = lead[lead["repo"] != "TOPLAM"].set_index("repo")
    summary = read("model_ozeti").set_index("model")
    waits = pd.read_csv(ROOT / "data/processed/teslim.csv").dropna(subset=["teslim_suresi"])
    share = (waits["surum_bekleme"] / waits["teslim_suresi"]).groupby(waits["repo"]).median()

    e, base = exps["deger"], tor["taban_deger"]
    L0 = base["lambda"] * base["W"] + 1
    p = lambda T, S: 100 * conflict(base["kappa"], L0, T, S, e)
    knot = lambda measure, k: piece[(piece["olcu"] == measure) & (piece["kirilma_gun"] == k)].iloc[0]
    life, sync_life = main.loc["log_omur"], sens.loc["ömür ilk senkrona kadar"]
    k2, k1, s2 = knot("log_omur", 2), knot("log_omur", 1), knot("log_senkron_omru", 2)
    gap = 100 * (little["L_little"] / little["L_sayim"] - 1).abs()
    repos, total = cv.index[:-1], cv.index[-1]
    only_sync, android = sens.loc["yalnızca senkron içeren PR'lar"], sens.loc["element-android dahil"]
    gf, tbd, tbd_gf = "GitFlow / GitHub Flow", "TBD benzeri / GitHub Flow", "TBD benzeri / GitFlow"

    counts = {
        "nDepo": d["repo"].nunique(), "nHam": len(raw), "nBot": int(raw["bot"].sum()),
        "nSurumDali": int((raw["surum_dali"] & ~raw["bot"]).sum()), "nOrneklem": len(prs),
        "nElenen": int((prs["durum"] != "tamam").sum()), "nPR": len(d), "nCatisma": int(d["catisma"].sum()),
        "nSenkron": int((d["senkron"] > 0).sum()), "nSurum": int(cfr["surum"].sum()),
        "nSansur": int(lead.at["sympy/sympy", "sansurlu"]), "azSurumAlt": int(cfr["surum"].nsmallest(3).min()),
        "azSurumUst": int(cfr["surum"].nsmallest(3).max()),
    }
    # (değer, basamak): Türkçe metin için \ad, İngilizce özet için \adEn üretilir.
    decimals = {
        "oranCatisma": (100 * d["catisma"].mean(), 1), "oranSquash": (100 * (d["yontem"] != "merge").mean(), 1),
        "omurMedyan": (d["dal_omru"].median(), 2),
        "orOmur": (life["or"], 2), "orOmurAlt": (life["or_alt"], 2), "orOmurUst": (life["or_ust"], 2),
        "orIkiKat": (2 ** life["beta"], 2), "orDepoMin": (corr["or_log_omur"].min(), 2),
        "orDepoMax": (corr["or_log_omur"].max(), 2), "rhoMin": (corr["rho"].min(), 2), "rhoMax": (corr["rho"].max(), 2),
        "orSenkron": (sync_life["omur OR"], 2), "orSenkronAlt": (sync_life["omur alt"], 2),
        "orSenkronUst": (sync_life["omur ust"], 2),
        "orSatir": (main.at["log_satir", "or"], 2), "orDosya": (main.at["log_dosya", "or"], 2),
        "orAcik": (main.at["log_acik_pr", "or"], 2), "pAcik": (main.at["log_acik_pr", "p"], 2),
        "kirOnce": (k2["or_once"], 2), "kirSonra": (k2["or_sonra"], 2), "kirAicIki": (k2["aic"], 1),
        "kirAicBir": (k1["aic"], 1), "kirP": (s2["p"], 2),
        "gfHam": (raw_s.at[gf, "or"], 2), "gfHamP": (raw_s.at[gf, "p_holm"], 3),
        "gfDuz": (adj_s.at[gf, "or"], 2), "gfDuzAlt": (adj_s.at[gf, "or_alt"], 2), "gfDuzUst": (adj_s.at[gf, "or_ust"], 1),
        "gfDuzP": (adj_s.at[gf, "p_holm"], 2), "tbdHam": (raw_s.at[tbd, "or"], 2), "tbdDuz": (adj_s.at[tbd, "or"], 2),
        "tbdGf": (adj_s.at[tbd_gf, "or"], 2),
        "permHam": (tests.at["strateji, ham (permütasyon)", "p"], 2),
        "permDuz": (tests.at["strateji, düzeltilmiş (permütasyon)", "p"], 2),
        "icc": (summary.at["boş", "icc"], 2),
        "gfSenkron": (only_sync["GitFlow OR"], 2), "gfSenkronAlt": (only_sync["GitFlow alt"], 2),
        "gfSenkronUst": (only_sync["GitFlow ust"], 2), "tbdSenkron": (only_sync["TBD benzeri OR"], 2),
        "tbdSenkronAlt": (only_sync["TBD benzeri alt"], 2), "tbdSenkronUst": (only_sync["TBD benzeri ust"], 2),
        "androidOmur": (android["omur OR"], 2), "androidGf": (android["GitFlow OR"], 2),
        "senkronMin": (100 * sync["senkron"].min(), 1), "senkronMax": (100 * sync["senkron"].max(), 1),
        "aicDogrusal": (pois.at["κ·L·T, depoya özgü κ", "aic"], 0), "aicUslu": (pois.at["κ·L^a·T^b·S^c", "aic"], 0),
        "usT": (e["T"], 2), "usTAlt": (exps.at["T", "alt"], 2), "usTUst": (exps.at["T", "ust"], 2),
        "usS": (e["S"], 2), "usSAlt": (exps.at["S", "alt"], 2), "usSUst": (exps.at["S", "ust"], 2),
        "usL": (e["L"], 2), "usLAlt": (exps.at["L", "alt"], 2), "usLUst": (exps.at["L", "ust"], 2),
        "kalKisaGoz": (100 * cal["gozlenen"].iloc[2], 1), "kalKisaDog": (100 * cal["dogrusal"].iloc[2], 1),
        "kalUzunGoz": (100 * cal["gozlenen"].iloc[-1], 1), "kalUzunDog": (100 * cal["dogrusal"].iloc[-1], 1),
        "kalUzunUslu": (100 * cal["genel"].iloc[-1], 1), "littleMax": (gap.max(), 1),
        "torTaban": (100 * tor["taban"].iloc[0], 1),
        "torKDusuk": (100 * tor.at["kappa", "dusuk"], 1), "torKYuksek": (100 * tor.at["kappa", "yuksek"], 1),
        "torTDusuk": (100 * tor.at["T", "dusuk"], 1), "torTYuksek": (100 * tor.at["T", "yuksek"], 1),
        "torSDusuk": (100 * tor.at["S", "dusuk"], 1), "torSYuksek": (100 * tor.at["S", "yuksek"], 1),
        "torLDusuk": (100 * tor.at["lambda", "dusuk"], 1), "torLYuksek": (100 * tor.at["lambda", "yuksek"], 1),
        "tabanT": (base["T"], 2), "tabanS": (base["S"], 0), "tabanLambda": (base["lambda"], 1), "tabanW": (base["W"], 1),
        "ikiGunOn": (p(2, 10), 1), "ikiGunBin": (p(2, 1000), 1), "onGunOn": (p(10, 10), 1), "yarimGunBin": (p(0.5, 1000), 1),
        "esikNfcore": (limits.at["nf-core/tools", "gun_10%"], 1), "esikVscode": (limits.at["microsoft/vscode", "gun_10%"], 1),
        "esikSympy": (limits.at["sympy/sympy", "gun_10%"], 0),
        "aucMedyan": (cv.loc[repos, "auc"].median(), 2), "aucMin": (cv.loc[repos, "auc"].min(), 2),
        "aucMax": (cv.loc[repos, "auc"].max(), 2), "aucSade": (cv_small.loc[repos, "auc"].median(), 2),
        "brierAna": (cv.at[total, "brier"], 3), "brierSade": (cv_small.at[total, "brier"], 3),
        "brierTaban": (cv.at[total, "brier_taban"], 3),
        "vscodeGoz": (100 * cv.at["microsoft/vscode", "gozlenen"], 1), "vscodeAna": (100 * cv.at["microsoft/vscode", "tahmin"], 1),
        "vscodeSade": (100 * cv_small.at["microsoft/vscode", "tahmin"], 1),
        "irrOmur": (nb.at["log_omur", "irr"], 2), "irrOmurAlt": (np.exp(nb.at["log_omur", "alt"]), 2),
        "irrOmurUst": (np.exp(nb.at["log_omur", "ust"]), 2),
        "teslimBrew": (lead.at["Homebrew/brew", "medyan"], 1), "teslimSympy": (lead.at["sympy/sympy", "medyan"], 0),
        "teslimVscode": (lead.at["microsoft/vscode", "medyan"], 1),
        "omurVscodeDk": (24 * 60 * lead.at["microsoft/vscode", "dal_omru_medyan"], 0),
        "beklemeMin": (100 * share.min(), 0), "beklemeMax": (100 * share.max(), 0),
        "cfrVscode": (100 * cfr.at["microsoft/vscode", "cfr"], 1), "cfrWoo": (100 * cfr.at["woocommerce/woocommerce-ios", "cfr"], 1),
        "cfrVscodeBes": (100 * cfr.at["microsoft/vscode", "cfr_5_commit"], 1),
        "cfrVscodeYirmi": (100 * cfr.at["microsoft/vscode", "cfr_20_commit"], 1),
    }
    return counts, decimals


def write_macros():
    counts, decimals = collect()
    lines = [f"\\newcommand{{\\{k}}}{{{tr(v, 0)}}}" for k, v in counts.items()]
    for k, (v, digits) in decimals.items():
        lines += [f"\\newcommand{{\\{k}}}{{{tr(v, digits)}}}", f"\\newcommand{{\\{k}En}}{{{en(v, digits)}}}"]
    (PAPER / "macros.tex").write_text("\n".join(lines) + "\n")


def write_repo_table():
    t = read("korelasyon").merge(read("senkron_ayrisma"), on=["strateji", "repo", "n"])
    t = t.merge(read("teslim_suresi")[["repo", "dal_omru_medyan"]], on="repo")
    t = t.merge(read("loocv")[["repo", "tahmin"]], on="repo")
    t = t.merge(read("loocv_sade")[["repo", "tahmin", "auc"]], on="repo", suffixes=("_ana", "_sade"))
    rows = []
    for i, s in enumerate(STRATEGIES):
        g = t[t["strateji"] == s].sort_values("repo", key=lambda c: c.str.lower())
        for j, r in enumerate(g.to_dict("records")):
            cells = [s if j == 0 else "", short(r["repo"]), tr(r["n"], 0), tr(r["dal_omru_medyan"]),
                     tr(100 * r["senkron"], 1), tr(100 * r["catisma"], 1),
                     f"{tr(r['or_log_omur'])} ({interval(r)})", tr(r["auc"]),
                     tr(100 * r["tahmin_ana"], 1), tr(100 * r["tahmin_sade"], 1)]
            rows.append(" & ".join(cells) + r" \\")
        if i < len(STRATEGIES) - 1:
            rows.append(r"\midrule")
    (PAPER / "tablo_depo.tex").write_text("\n".join([*rows, r"\bottomrule"]) + "\n")


def write_model_table():
    names = {"log_omur": "Dal ömrü, $\\ln(1+T)$", "GitFlow": "GitFlow", "TBD benzeri": "TBD benzeri",
             "log_satir": "Değişen satır$^{\\dagger}$", "log_dosya": "Değişen dosya$^{\\dagger}$",
             "log_acik_pr": "Açık PR sayısı$^{\\dagger}$", "log_yazar": "Aktif yazar sayısı$^{\\dagger}$"}
    t = read("ana_model").set_index("terim")
    rows = [f"{label} & {tr(t.at[k, 'or'])} & {interval(t.loc[k])} & {pvalue(t.at[k, 'p'])} \\\\" for k, label in names.items()]
    (PAPER / "tablo_model.tex").write_text("\n".join([*rows, r"\bottomrule"]) + "\n")


def write_piecewise_table():
    labels = {"log_omur": "Toplam ömür", "log_senkron_omru": "İlk senkrona kadar"}
    t, rows = read("parcali_regresyon"), []
    for i, (measure, label) in enumerate(labels.items()):
        for j, r in enumerate(t[t["olcu"] == measure].to_dict("records")):
            rows.append(f"{label if j == 0 else ''} & {r['kirilma_gun']} & {tr(r['or_once'])} & {tr(r['or_sonra'])} "
                        f"({interval(r, keys=('or_sonra_alt', 'or_sonra_ust'))}) & {pvalue(r['p'])} \\\\")
        if i == 0:
            rows.append(r"\midrule")
    (PAPER / "tablo_parcali.tex").write_text("\n".join([*rows, r"\bottomrule"]) + "\n")


if __name__ == "__main__":
    write_macros()
    write_repo_table()
    write_model_table()
    write_piecewise_table()
