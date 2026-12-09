import hashlib
import json
import logging

import matplotlib
import numpy as np
import pandas as pd
from scipy.stats import t, ttest_ind

from analysis.download import RAW, ROOT, unpack

matplotlib.use("Agg")
import matplotlib.pyplot as plt

RANGES = {
    "age": (15, 22),
    "Medu": (0, 4),
    "Fedu": (0, 4),
    "traveltime": (1, 4),
    "studytime": (1, 4),
    "failures": (0, 4),
    "famrel": (1, 5),
    "freetime": (1, 5),
    "goout": (1, 5),
    "Dalc": (1, 5),
    "Walc": (1, 5),
    "health": (1, 5),
    "absences": (0, 93),
    "G1": (0, 20),
    "G2": (0, 20),
    "G3": (0, 20),
}
CATEGORIES = {
    "school": ["GP", "MS"],
    "sex": ["F", "M"],
    "address": ["U", "R"],
    "famsize": ["LE3", "GT3"],
    "Pstatus": ["T", "A"],
    "Mjob": ["teacher", "health", "services", "at_home", "other"],
    "Fjob": ["teacher", "health", "services", "at_home", "other"],
    "reason": ["home", "reputation", "course", "other"],
    "guardian": ["mother", "father", "other"],
    **{
        name: ["yes", "no"]
        for name in (
            "schoolsup",
            "famsup",
            "paid",
            "activities",
            "nursery",
            "higher",
            "internet",
            "romantic",
        )
    },
}
PROCESSED = ROOT / "data" / "processed"
FIGURES = ROOT / "data" / "figures"


def read_snapshot():
    manifest = json.loads((RAW / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        payload = (RAW / entry["file"]).read_bytes()
        if hashlib.sha256(payload).hexdigest() != entry["sha256"]:
            raise ValueError(f"Контрольная сумма не совпала: {entry['file']}")
    archived = unpack((RAW / "student-performance.zip").read_bytes())
    for name, payload in archived.items():
        if payload != (RAW / name).read_bytes():
            raise ValueError(f"Файл отличается от архива: {name}")
    return pd.read_csv(RAW / "student-mat.csv", sep=";")


def prepare(table):
    if set(table.columns) != set(RANGES) | set(CATEGORIES):
        raise ValueError("Неверная схема student-mat.csv")
    table = table.copy()
    quality = {
        "rows_raw": len(table),
        "columns_raw": len(table.columns),
        "missing_raw": table.isna().sum().to_dict(),
        "exact_duplicates": int(table.duplicated().sum()),
        "duplicate_policy": (
            "Сохранять: идентификатора ученика нет; совпадения "
            "признаков не доказывают повтор наблюдения"
        ),
    }
    invalid = pd.DataFrame(index=table.index)
    for name, (low, high) in RANGES.items():
        values = pd.to_numeric(table[name], errors="coerce")
        valid = values.between(low, high) & values.mod(1).eq(0)
        invalid[name] = ~valid
        table[name] = values.where(valid).astype("Int64")
    for name, allowed in CATEGORIES.items():
        values = table[name].astype("string").str.strip()
        invalid[name] = ~values.isin(allowed)
        table[name] = pd.Categorical(values, categories=allowed)
    quality["invalid_by_column"] = invalid.sum().astype(int).to_dict()
    valid_rows = ~invalid.any(axis=1)
    table = table.loc[valid_rows].copy()
    if table.empty:
        raise ValueError("После проверки не осталось наблюдений")
    table.insert(0, "row_id", table.index + 1)
    table["paid_binary"] = (
        table["paid"].astype("string").map({"yes": 1, "no": 0}).astype("int64")
    )
    table["grade_change"] = table["G3"] - table["G1"]
    table["G1_band"] = pd.cut(
        table["G1"],
        bins=[-1, 9, 14, 20],
        labels=["0–9", "10–14", "15–20"],
    )
    quality.update(
        {
            "rows_clean": len(table),
            "rows_removed": int((~valid_rows).sum()),
            "missing_clean": table.isna().sum().to_dict(),
            "zero_final_grades": int(table["G3"].eq(0).sum()),
            "zero_policy": (
                "G3=0 является допустимой оценкой; сохраняется в "
                "основном анализе"
            ),
            "row_id_note": (
                "Номер строки исходного CSV; не идентификатор ученика"
            ),
        }
    )
    return table, quality


def welch(table):
    yes = table.loc[table["paid"].eq("yes"), "G3"].to_numpy(dtype=float)
    no = table.loc[table["paid"].eq("no"), "G3"].to_numpy(dtype=float)
    if min(len(yes), len(no)) < 2:
        raise ValueError("Недостаточно данных для сравнения групп")
    result = ttest_ind(yes, no, equal_var=False, alternative="two-sided")
    summary = table.groupby("paid", observed=True)["G3"].agg(
        ["count", "mean", "median", "std"]
    )
    difference = float(summary.loc["yes", "mean"] - summary.loc["no", "mean"])
    variance_yes = yes.var(ddof=1) / len(yes)
    variance_no = no.var(ddof=1) / len(no)
    standard_error = np.sqrt(variance_yes + variance_no)
    if standard_error == 0:
        raise ValueError("Нулевая стандартная ошибка")
    degrees = (variance_yes + variance_no) ** 2 / (
        variance_yes**2 / (len(yes) - 1) + variance_no**2 / (len(no) - 1)
    )
    critical = t.ppf(0.975, degrees)
    return {
        "n": len(table),
        "alpha": 0.05,
        "alternative": "two-sided",
        "h0": "Средние итоговые оценки G3 в группах paid=yes и paid=no равны",
        "h1": (
            "Средние итоговые оценки G3 в группах paid=yes и paid=no "
            "различаются"
        ),
        "method": (
            "Welch two-sample t-test; means and variance in "
            "Pandas/NumPy, p-value in SciPy"
        ),
        "groups": summary.to_dict(orient="index"),
        "mean_difference_yes_minus_no": difference,
        "ci95": [
            float(difference - critical * standard_error),
            float(difference + critical * standard_error),
        ],
        "t_statistic": float(result.statistic),
        "degrees_of_freedom": float(degrees),
        "p_value": float(result.pvalue),
        "reject_h0": bool(result.pvalue < 0.05),
    }


def describe(table):
    summary = table.groupby("paid", observed=True).agg(
        n=("G3", "size"),
        mean_G1=("G1", "mean"),
        mean_G3=("G3", "mean"),
        median_G3=("G3", "median"),
        std_G3=("G3", "std"),
        mean_change=("grade_change", "mean"),
        zero_G3=("G3", lambda values: int(values.eq(0).sum())),
    )
    stratified = (
        table.groupby(["G1_band", "paid"], observed=True)
        .agg(
            n=("G3", "size"),
            mean_G3=("G3", "mean"),
            mean_change=("grade_change", "mean"),
        )
        .reset_index()
    )
    correlation = table[
        ["paid_binary", "G1", "G2", "G3", "grade_change"]
    ].corr()
    return summary, stratified, correlation


def figures(table, summary, stratified):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
    colors = ["#32658a", "#bf7337"]
    labels = ["Платные занятия", "Без платных занятий"]
    groups = [
        table.loc[table["paid"].eq(value), "G3"].to_numpy(dtype=float)
        for value in ("yes", "no")
    ]
    fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
    for values, label, color in zip(groups, labels, colors, strict=True):
        ax.hist(
            values,
            bins=np.arange(-0.5, 21.5),
            weights=np.ones(len(values)) / len(values) * 100,
            alpha=0.55,
            label=f"{label} (n={len(values)})",
            color=color,
            edgecolor="white",
        )
    ax.set(
        xlabel="Итоговая оценка G3, баллы",
        ylabel="Доля внутри группы, %",
        xticks=np.arange(0, 21, 2),
    )
    ax.legend(fontsize=10)
    fig.savefig(FIGURES / "grade_distribution.png", dpi=200)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
    boxes = ax.boxplot(groups, tick_labels=labels, patch_artist=True)
    for patch, color in zip(boxes["boxes"], colors, strict=True):
        patch.set_facecolor(color)
        patch.set_alpha(0.6)
    ax.set(ylabel="Итоговая оценка G3, баллы", ylim=(-1, 21))
    ax.grid(axis="y", alpha=0.2)
    fig.savefig(FIGURES / "paid_comparison.png", dpi=200)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
    for value, label, color in zip(("yes", "no"), labels, colors, strict=True):
        means = table.loc[table["paid"].eq(value), ["G1", "G2", "G3"]].mean()
        ax.plot([1, 2, 3], means, marker="o", color=color, label=label)
    ax.set(
        xticks=[1, 2, 3],
        xticklabels=["G1: первый период", "G2: второй период", "G3: итог"],
        ylabel="Средняя оценка, баллы",
    )
    ax.legend()
    ax.grid(axis="y", alpha=0.2)
    fig.savefig(FIGURES / "grade_progress.png", dpi=200)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
    bands = list(table["G1_band"].cat.categories)
    x = np.arange(len(bands))
    for offset, value, label, color in zip(
        (-0.18, 0.18), ("yes", "no"), labels, colors, strict=True
    ):
        rows = (
            stratified.loc[stratified["paid"].eq(value)]
            .set_index("G1_band")
            .reindex(bands)
        )
        bars = ax.bar(
            x + offset,
            rows["mean_G3"].astype(float),
            width=0.36,
            label=label,
            color=color,
        )
        ax.bar_label(
            bars,
            labels=[
                f"n={int(n)}" if pd.notna(n) else "нет данных"
                for n in rows["n"]
            ],
            fontsize=9,
            padding=3,
        )
    ax.set(
        xticks=x,
        xticklabels=bands,
        xlabel="Диапазон оценки G1, баллы",
        ylabel="Средняя итоговая оценка G3, баллы",
        ylim=(0, 21),
    )
    ax.legend(fontsize=10)
    fig.savefig(FIGURES / "baseline_comparison.png", dpi=200)
    plt.close(fig)


def main():
    table, quality = prepare(read_snapshot())
    summary, stratified, correlation = describe(table)
    statistics = {
        "dataset": "Student Performance / Mathematics",
        "synthetic": False,
        "primary_hypothesis": welch(table),
        "sensitivity_excluding_G3_zero": welch(table.loc[table["G3"].gt(0)]),
        "sensitivity_note": (
            "Дополнительная проверка состава выборки; не замена "
            "основного анализа и не причинный эффект"
        ),
        "description": table[list(RANGES)].describe().to_dict(),
        "paid_G3_point_biserial_pandas": float(
            correlation.loc["paid_binary", "G3"]
        ),
        "schools": table["school"].value_counts().to_dict(),
        "limitations": [
            "Две школы Португалии; выборка не случайная",
            "Занятия не назначались случайно",
            "Нет измерения успеваемости до начала платных занятий",
            "Возможна зависимость наблюдений внутри школ и классов",
        ],
    }
    PROCESSED.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    table.to_csv(PROCESSED / "students.csv", index=False)
    summary.to_csv(PROCESSED / "group_summary.csv")
    stratified.to_csv(PROCESSED / "baseline_summary.csv", index=False)
    correlation.to_csv(PROCESSED / "correlations.csv")
    for name, value in (("quality", quality), ("statistics", statistics)):
        (PROCESSED / f"{name}.json").write_text(
            json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
            + "\n",
            encoding="utf-8",
        )
    figures(table, summary, stratified)
    result = statistics["primary_hypothesis"]
    logging.info(
        "Подготовлено %s учеников; разность средних %.4f; p=%.6f",
        len(table),
        result["mean_difference_yes_minus_no"],
        result["p_value"],
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as error:
        logging.error("Ошибка анализа: %s", error)
        raise SystemExit(1) from None