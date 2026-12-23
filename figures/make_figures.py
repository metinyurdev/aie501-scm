import sys
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
from statsmodels.stats.proportion import proportion_confint

ROOT = Path(__file__).resolve().parents[1]
sys.path += [str(ROOT / "analysis"), str(ROOT / "sim"), str(ROOT / "src")]

from closed_form import BINS, conflict
from run_models import OUT, load

FIG = ROOT / "figures"
ONE, TWO = 3.5, 7.16
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
STYLE = {"GitFlow": ("#257de0", "o"), "GitHub Flow": ("#f47230", "s"), "TBD benzeri": ("#00b894", "^")}
BANDS = ["#eaf2fc", "#b5d2f5", "#6fa8ea", "#2468b8"]
BLUE, GRAY = "#257de0", "#9a9a9a"
MIN_BIN = 30

mpl.rcParams.update({
    "pdf.fonttype": 42, "ps.fonttype": 42, "figure.constrained_layout.use": True,
    "font.family": "DejaVu Sans", "font.size": 7, "axes.titlesize": 7.5, "axes.labelsize": 7,
    "xtick.labelsize": 6.5, "ytick.labelsize": 6.5, "legend.fontsize": 6.5, "legend.frameon": False,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.linewidth": 0.6,
    "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
    "xtick.labelcolor": INK, "ytick.labelcolor": INK, "axes.grid": True, "axes.axisbelow": True,
    "grid.color": GRID, "grid.linewidth": 0.5, "lines.linewidth": 1.4,
})


def num(x, digits=None):
    text = f"{x:g}" if digits is None else f"{x:.{digits}f}"
    return text.replace(".", ",")


def percent(ax, axis="y", digits=0):
    getattr(ax, f"{axis}axis").set_major_formatter(FuncFormatter(lambda v, _: "%" + num(100 * v, digits)))


def log_ticks(ax, ticks, axis="x"):
    getattr(ax, f"set_{axis}scale")("log")
    a = getattr(ax, f"{axis}axis")
    a.set_major_locator(FixedLocator(ticks))
    a.set_minor_locator(NullLocator())
    a.set_major_formatter(FuncFormatter(lambda v, _: num(v)))


def read(name):
    return pd.read_csv(OUT / f"{name}.csv")


def short(repo):
    return repo if repo in ("cli/cli", "nf-core/tools") else repo.split("/")[1]


def save(fig, name):
    fig.savefig(FIG / f"{name}.pdf")
    plt.close(fig)


def by_strategy(table):
    table = table.assign(sira=table["strateji"].map({s: i for i, s in enumerate(STYLE)}))
    return table.sort_values(["sira", "repo"], key=lambda c: c.str.lower() if c.name == "repo" else c).reset_index(drop=True)


def strategy_legend(fig):
    handles = [Line2D([], [], color=c, marker=m, ms=5, lw=0, label=s) for s, (c, m) in STYLE.items()]
    fig.legend(handles=handles, loc="outside upper center", ncols=3, handletextpad=0.3)


def repo_axis(ax, table):
    ax.set_yticks(range(len(table)), [short(r) for r in table["repo"]])
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)


def fig_life(d):
    fig, axes = plt.subplots(1, 2, figsize=(TWO, 2.05), sharey=True)
    panels = [("dal_omru", "(a) Toplam dal ömrü", "Dal ömrü (gün)"),
              ("ilk_senkron_omru", "(b) İlk senkrona kadar geçen süre", "İlk senkrona kadar süre (gün)")]
    for ax, (col, title, label) in zip(axes, panels):
        for s, (color, marker) in STYLE.items():
            sub = d[d["strateji"] == s]
            g = sub.groupby(pd.cut(sub[col], BINS, include_lowest=True), observed=True)
            t = g.agg(x=(col, "median"), n=("catisma", "size"), k=("catisma", "sum"))
            t = t[t["n"] >= MIN_BIN]
            rate = t["k"] / t["n"]
            lo, hi = proportion_confint(t["k"], t["n"], method="wilson")
            ax.errorbar(t["x"], rate, yerr=[rate - lo, hi - rate], color=color, marker=marker, ms=4.5,
                        mec="white", mew=0.6, elinewidth=0.8, label=s)
        ax.axvline(2, color=MUTED, lw=0.8, ls=(0, (4, 3)))
        ax.annotate("2 gün", (2, 0.98), xycoords=("data", "axes fraction"), xytext=(-3, 0),
                    textcoords="offset points", ha="right", va="top", color=MUTED, fontsize=6.5)
        log_ticks(ax, [0.01, 0.1, 1, 10, 100])
        ax.set(title=title, xlabel=label, ylim=(0, None))
        percent(ax)
    axes[0].set_ylabel("Çatışma yaşayan PR oranı")
    axes[0].legend(loc="upper left")
    save(fig, "sekil_dal_omru")


def fig_repo_or():
    t, pooled = by_strategy(read("korelasyon")), read("ana_model").set_index("terim").loc["log_omur"]
    fig, ax = plt.subplots(figsize=(ONE, 2.75))
    for i, r in t.iterrows():
        color, marker = STYLE[r["strateji"]]
        ax.plot([r["or_alt"], r["or_ust"]], [i, i], color=color, lw=1.4)
        ax.plot(r["or_log_omur"], i, marker, color=color, ms=5.5, mec="white", mew=0.6)
    n = len(t)
    ax.plot([pooled["or_alt"], pooled["or_ust"]], [n, n], color=INK, lw=1.8)
    ax.plot(pooled["or"], n, "D", color=INK, ms=5.5, mec="white", mew=0.6)
    ax.axvline(1, color=MUTED, lw=0.8)
    repo_axis(ax, t)
    ax.set_yticks(range(n + 1), [*(short(r) for r in t["repo"]), "Ana model"])
    log_ticks(ax, [1, 1.5, 2, 3])
    ax.set(xlabel="Dal ömrü için odds oranı (%95 GA)", xlim=(0.93, 3.3))
    strategy_legend(fig)
    save(fig, "sekil_depo_or")


def fig_loocv():
    main, simple = read("loocv").set_index("repo"), read("loocv_sade").set_index("repo")
    t = by_strategy(read("korelasyon")[["strateji", "repo"]])
    fig, ax = plt.subplots(figsize=(ONE, 2.75))
    for i, repo in enumerate(t["repo"]):
        a, b = main.loc[repo], simple.loc[repo]
        xs = [a["gozlenen"], a["tahmin"], b["tahmin"]]
        ax.plot([min(xs), max(xs)], [i, i], color=GRID, lw=2.2, zorder=1)
        ax.plot(a["tahmin"], i - 0.2, "s", mfc="white", mec=GRAY, mew=1.1, ms=5, zorder=2)
        ax.plot(b["tahmin"], i + 0.2, "o", color=BLUE, mec="white", mew=0.6, ms=6, zorder=3)
        ax.plot(a["gozlenen"], i, "D", color=INK, mec="white", mew=0.6, ms=5, zorder=4)
        ax.annotate(num(b["auc"], 2), (1.02, i), xycoords=("axes fraction", "data"), va="center", fontsize=6.5)
    ax.annotate("AUC\n(sade)", (1.02, 1.01), xycoords="axes fraction", va="bottom", fontsize=6.5, color=MUTED)
    repo_axis(ax, t)
    ax.set(xlabel="Çatışma oranı", xlim=(-0.012, 0.36))
    percent(ax, "x")
    handles = [Line2D([], [], marker="D", color=INK, lw=0, ms=5, label="Gözlenen"),
               Line2D([], [], marker="s", mfc="white", mec=GRAY, lw=0, ms=5, label="Ana model"),
               Line2D([], [], marker="o", color=BLUE, lw=0, ms=5.5, label="Sade model")]
    fig.legend(handles=handles, loc="outside upper center", ncols=3, handletextpad=0.3)
    save(fig, "sekil_loocv")


def fig_poisson():
    t = read("poisson_kalibrasyon")
    fig, ax = plt.subplots(figsize=(ONE, 1.95))
    ax.plot(t["T"], t["dogrusal"], color=GRAY, ls=(0, (4, 2)), label="Doğrusal: κ·L·T")
    ax.plot(t["T"], t["genel"], color=BLUE, label="Üslü: κ·L$^a$·T$^b$·S$^c$")
    ax.errorbar(t["T"], t["gozlenen"], yerr=[t["gozlenen"] - t["alt"], t["ust"] - t["gozlenen"]], fmt="o", color=INK,
                ms=4.5, mec="white", mew=0.6, elinewidth=0.8, label="Gözlenen (%95 GA)")
    log_ticks(ax, [0.01, 0.1, 1, 10, 100])
    percent(ax)
    ax.set(xlabel="Dal ömrü (gün)", ylabel="Çatışma olasılığı", ylim=(0, None))
    ax.legend(loc="upper left")
    save(fig, "sekil_poisson")


def fig_tornado():
    names = {"kappa": "Taban çatışma hızı (κ)", "T": "Dal ömrü (T)", "S": "Değişen satır (S)",
             "W": "Ortalama PR ömrü (W)", "lambda": "Birleşme hızı (λ)"}
    t = read("tornado")
    base = t["taban"].iloc[0]
    fig, ax = plt.subplots(figsize=(ONE, 1.8))
    for i, r in t.iterrows():
        for key, color, label in (("dusuk", "#b5d2f5", "−%25"), ("yuksek", BLUE, "+%25")):
            ax.barh(i, r[key] - base, left=base, height=0.55, color=color, label=label if i == 0 else None)
            left = r[key] < base
            ax.annotate("%" + num(100 * r[key], 1), (r[key], i), xytext=(-3 if left else 3, 0),
                        textcoords="offset points", ha="right" if left else "left", va="center", fontsize=6.5)
    ax.axvline(base, color=INK, lw=0.8)
    ax.set_yticks(range(len(t)), [names[k] for k in t["girdi"]])
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.xaxis.set_major_locator(FixedLocator([0.03, 0.035, 0.04, 0.045, 0.05]))
    percent(ax, "x", 1)
    ax.set(xlabel=f"PR başına çatışma olasılığı (taban %{num(100 * base, 1)})", xlim=(0.026, 0.055))
    ax.legend(loc="lower right", handlelength=1, title="Girdi değişimi", title_fontsize=6.5)
    save(fig, "sekil_tornado")


def fig_maturity():
    e = read("poisson_usleri").set_index("us")["deger"]
    base = read("tornado").set_index("girdi")["taban_deger"]
    L0 = base["lambda"] * base["W"] + 1
    T = np.geomspace(0.05, 100, 300)
    panels = [("(a) Eşzamanlı açık PR", "Eşzamanlı açık PR sayısı (L)", np.geomspace(1, 100, 200), [1, 3, 10, 30, 100],
               lambda t, v: conflict(base["kappa"], v, t, base["S"], e)),
              ("(b) PR boyutu", "Değişen satır sayısı (S)", np.geomspace(1, 3000, 200), [1, 10, 100, 1000],
               lambda t, v: conflict(base["kappa"], L0, t, v, e))]
    fig, axes = plt.subplots(1, 2, figsize=(TWO, 2.1))
    for ax, (title, label, v, ticks, f) in zip(axes, panels):
        X, Y = np.meshgrid(T, v)
        Z = f(X, Y)
        ax.contourf(X, Y, Z, levels=[0, 0.05, 0.10, 0.20, 1], colors=BANDS)
        ax.contour(X, Y, Z, levels=[0.05, 0.10, 0.20], colors="white", linewidths=1.2)
        ax.axvline(2, color=INK, lw=0.9, ls=(0, (4, 3)))
        ax.annotate("2 gün (referans)", (2, 0.02), xycoords=("data", "axes fraction"), xytext=(-3, 0),
                    textcoords="offset points", ha="right", va="bottom", fontsize=6.5)
        log_ticks(ax, [0.1, 1, 10, 100])
        log_ticks(ax, ticks, "y")
        ax.set(title=title, xlabel="Dal ömrü (gün)", ylabel=label)
        ax.grid(False)
    handles = [plt.Rectangle((0, 0), 1, 1, fc=c, ec=MUTED, lw=0.4) for c in BANDS]
    fig.legend(handles, ["< %5", "%5–10", "%10–20", "> %20"], loc="outside upper center", ncols=4,
               title="Çatışma olasılığı", title_fontsize=6.5)
    save(fig, "sekil_olgunluk")


def fig_delivery():
    t = read("teslim_suresi")
    t = by_strategy(t[t["repo"] != "TOPLAM"].merge(read("cfr"), on=["strateji", "repo"], suffixes=("", "_cfr")))
    fig, (a, b) = plt.subplots(1, 2, figsize=(TWO, 2.2), sharey=True)
    for i, r in t.iterrows():
        color, marker = STYLE[r["strateji"]]
        a.plot([r["dal_omru_medyan"], r["medyan"]], [i, i], color=color, lw=1.2, alpha=0.5)
        a.plot(r["dal_omru_medyan"], i, marker, mfc="white", mec=color, mew=1.2, ms=5)
        a.plot(r["medyan"], i, marker, color=color, mec="white", mew=0.6, ms=6)
        b.plot([r["alt_cfr"], r["ust_cfr"]], [i, i], color=color, lw=1.4)
        b.plot(r["cfr"], i, marker, color=color, mec="white", mew=0.6, ms=6)
        b.annotate(f"n = {r['surum']}", (1.01, i), xycoords=("axes fraction", "data"), va="center", fontsize=6.5)
    repo_axis(a, t)
    b.grid(axis="y", visible=False)
    log_ticks(a, [0.03, 0.1, 1, 10, 100])
    a.set(title="(a) Dal ömrü (boş) ve değişiklik teslim süresi (dolu)", xlabel="Medyan süre (gün)")
    b.set(title="(b) Değişiklik başarısızlık oranı (CFR)", xlabel="CFR (%95 GA); n: sürüm sayısı", xlim=(-0.01, 0.62))
    percent(b, "x")
    strategy_legend(fig)
    save(fig, "sekil_teslim_cfr")


def main():
    fig_life(load("prs.csv"))
    for draw in (fig_repo_or, fig_loocv, fig_poisson, fig_tornado, fig_maturity, fig_delivery):
        draw()
    print("\n".join(sorted(p.name for p in FIG.glob("*.pdf"))))


if __name__ == "__main__":
    main()
