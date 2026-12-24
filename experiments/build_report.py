"""Render the WP23 CSVs, figures and report from the sole delivered WP22 ledger."""

import argparse
import csv
import json
from pathlib import Path
from string import Template
import subprocess

from experiments.paired_analysis import (
    METRICS, MODES, SCENARIOS, SEEDS, SYSTEM, TRAFFIC, analyze,
)

SOURCES = Path(__file__).resolve().parent / "report_sources"
COLORS = ("#315585", "#00796d", "#994500")
MARKERS = ("o", "s", "^")
TITLE = "Gölcük D-130’da eşik tabanlı adaptif sinyal kontrolü"


def number(value, decimals=2, signed=False):
    if value is None:
        return "—"
    if abs(value) < .5 * 10 ** -decimals:
        value = 0
    sign = "+" if signed and value > 0 else ""
    return (sign + f"{value:,.{decimals}f}").translate(str.maketrans(",.-", ".,−"))


def delta_percent(value):
    return number(value, signed=True)


def table(headers, rows):
    return "\n".join([
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
        *("| " + " | ".join(map(str, row)) + " |" for row in rows),
    ])


def summary_table(summary, keys):
    rows = [row for row in summary if row["metric"] in keys]
    return table(("Senaryo", "Ölçüm (birim)", "n", "Sabit ort.", "Adaptif ort.", "Δ ort. ± s", "Δ%"),
                 ((SCENARIOS[r["scenario"]], " · ".join(METRICS[r["metric"]]), r["pairs_n"],
                   number(r["fixed_mean"]), number(r["adaptive_mean"]),
                   f'{number(r["delta_mean"], signed=True)} ± {number(r["delta_sd"])}',
                   delta_percent(r["percent_of_means"])) for r in rows))


def coverage_table(runs):
    rows = []
    for scenario in SCENARIOS:
        for mode, label in zip(MODES, ("Sabit", "Adaptif")):
            group = [r for r in runs if r["scenario"] == scenario and r["mode"] == mode]
            def total(key):
                return number(sum(row[key] for row in group), 0)

            rows.append((SCENARIOS[scenario], label, f"{len(group)}/3", total("departed"), total("arrived"),
                         total("running_at_end"), total("undeparted_in_tripinfo"), total("removed_after_departure"),
                         f'{total("observed_samples")}/{total("expected_samples")}'))
    return table(("Senaryo", "Mod", "Koşu", "Kalkan", "Varan", "Yolda", "Kalkmamış", "Çıkarılan", "Örnek"), rows)


def latency_table(summary):
    return table(("Senaryo", "Uygulama", "Ölçülen", "Dışlanan",
                  "En yeni p50 / p95 (sn)", "En eski p50 / p95 (sn)"),
                 ((SCENARIOS.get(row["scenario"], "Toplam"), row["applied"], row["newest_n"], row["excluded"],
                   f'{number(row["newest_p50"])} / {number(row["newest_p95"])}',
                   f'{number(row["earliest_p50"])} / {number(row["earliest_p95"])}') for row in summary))


def figures(data, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.ticker import FuncFormatter

    decimal_format = FuncFormatter(lambda value, _: f"{value:g}".replace(".", ",").replace("-", "−"))

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.grid": True, "grid.alpha": .22,
                         "axes.axisbelow": True, "figure.dpi": 145, "savefig.facecolor": "white"})
    fig, axes = plt.subplots(2, 3, figsize=(12, 5.9), layout="constrained")
    for ax, (metric, (label, _)) in zip(axes.flat, TRAFFIC.items()):
        ax.axvline(0, color="#434a52", linewidth=1)
        for y, scenario in enumerate(SCENARIOS):
            for i, seed in enumerate(SEEDS):
                row = next(r for r in data["pairs"] if (r["scenario"], r["seed"], r["metric"]) == (scenario, seed, metric))
                if row["percentage"] is not None:
                    ax.scatter(row["percentage"], y + (i-1)*.16, color=COLORS[i], marker=MARKERS[i], s=32)
            row = next(r for r in data["summary"] if (r["scenario"], r["metric"]) == (scenario, metric))
            if row["percent_of_means"] is not None:
                ax.scatter(row["percent_of_means"], y, color="#18212a", marker="D", s=38, edgecolors="white", linewidth=.5)
        ax.set_yticks(range(3), SCENARIOS.values())
        ax.set_ylim(2.5, -.5)
        ax.set_title(label, loc="left", fontweight="bold")
        ax.xaxis.set_major_formatter(decimal_format)
        ax.set_xlabel("İşaretli değişim (%)")
        ax.margins(x=.16)
    labels = [Line2D([], [], marker=m, color=c, linestyle="", label=f"Tohum {seed}")
              for m, c, seed in zip(MARKERS, COLORS, SEEDS)]
    labels.append(Line2D([], [], marker="D", color="#18212a", linestyle="", label="Senaryo ortalamalarından Δ%"))
    fig.legend(handles=labels, loc="outside lower center", ncol=4, frameon=False)
    fig.savefig(output / "fig-traffic.png")
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8), layout="constrained")
    for ax, metric in zip(axes, ("raw_rate", "metrics_rate", "continuity_pct")):
        for y, scenario in enumerate(SCENARIOS):
            row = next(r for r in data["summary"] if (r["scenario"], r["metric"]) == (scenario, metric))
            for label, marker, color, off in (("fixed", "o", COLORS[0], -.14), ("adaptive", "^", COLORS[2], .14)):
                ax.scatter(row[label+"_mean"], y+off, marker=marker, color=color, s=46)
        ax.set_yticks(range(3), SCENARIOS.values())
        ax.set_ylim(2.55, -.55)
        ax.set_title(SYSTEM[metric][0], loc="left", fontweight="bold")
        ax.xaxis.set_major_formatter(decimal_format)
        ax.set_xlabel(SYSTEM[metric][1])
        if metric == "continuity_pct":
            ax.set_xlim(98, 100.5)
            ax.set_xticks([98, 99, 100])
    fig.legend(handles=[Line2D([], [], marker="o", color=COLORS[0], linestyle="", label="Sabit"),
                        Line2D([], [], marker="^", color=COLORS[2], linestyle="", label="Adaptif")],
               loc="outside lower center", ncol=2, frameon=False)
    fig.savefig(output / "fig-stream.png")
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.7), sharex=True, layout="constrained")
    for ax, source, label in zip(axes, ("newest", "earliest"), ("En yeni katkı", "En eski katkı")):
        for y, r in enumerate(data["latency_summary"][:-1]):
            ax.hlines(y, r[source+"_p50"], r[source+"_p95"], color="#667381", linewidth=2)
            ax.scatter(r[source+"_p50"], y, color=COLORS[0], marker="o", s=43)
            ax.scatter(r[source+"_p95"], y, color=COLORS[2], marker="^", s=51)
        ax.set_yticks(range(3), [f'{SCENARIOS[r["scenario"]]} (n={r["newest_n"]})' for r in data["latency_summary"][:-1]])
        ax.set_ylim(2.5, -.5)
        ax.set_title(label, loc="left", fontweight="bold")
        ax.xaxis.set_major_formatter(decimal_format)
        ax.set_xlabel("Doğrulanmış uygulamaya kadar (sn)")
    fig.legend(handles=[Line2D([], [], marker="o", color=COLORS[0], linestyle="", label="p50"),
                        Line2D([], [], marker="^", color=COLORS[2], linestyle="", label="p95")],
               loc="outside lower center", ncol=2, frameon=False)
    fig.savefig(output / "fig-latency.png")
    plt.close(fig)


def write_csv(output, name, rows):
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with (output / name).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def discussion(data):
    indexed = {(r["scenario"], r["metric"]): r for r in data["summary"]}
    normal, main, side = SCENARIOS
    def change(scenario, metric):
        value = indexed[scenario, metric]["percent_of_means"]
        if value is None:
            return "için yüzde değişim hesaplanamadı"
        if value == 0:
            return "değişmedi"
        return f"%{number(abs(value))} " + ("arttı" if value > 0 else "azaldı")

    queue_positive = sum(row["delta"] > 0 for row in data["pairs"] if row["metric"] == "queue_m")
    return (
        f"Ortalama bekleme süresi normal trafikte {change(normal, 'waiting_s')}, "
        f"ana yol talebi arttığında {change(main, 'waiting_s')}. Yan yol talebi arttığında "
        f"bekleme süresi {change(side, 'waiting_s')}, seyahat süresi {change(side, 'trip_s')} "
        f"ve saatte varan araç sayısı {change(side, 'throughput')}. "
        f"Ortalama kavşak kuyruğu normal trafikte {change(normal, 'queue_m')}, ana yol senaryosunda "
        f"{change(main, 'queue_m')}, yan yol senaryosunda {change(side, 'queue_m')}. "
        f"Kuyruk farkı {queue_positive}/9 tohum çiftinde pozitifti. Yolculuk bazında daha az bekleme ile "
        f"daha yüksek örneklenmiş kavşak kuyruğu aynı koşuda görülebilir. Ölçümler farklı araç kümeleri ve "
        f"zaman ağırlıkları taşır."
    )


def build(evidence, output):
    if output.resolve().is_relative_to(evidence.resolve()):
        raise ValueError("Report output must be outside the immutable WP22 evidence directory")
    data = analyze(evidence)
    output.mkdir(parents=True, exist_ok=True)
    for name, key in (("run-ledger.csv", "runs"), ("paired-results.csv", "pairs"), ("scenario-summary.csv", "summary"),
                      ("latency-events.csv", "latency_events"), ("latency-summary.csv", "latency_summary")):
        write_csv(output, name, data[key])
    (output / "analysis.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                                         encoding="utf-8")
    figures(data, output)
    for name in ("architecture", "data-flow"):
        subprocess.run(["dot", "-Tpng", "-Gdpi=150", SOURCES / f"{name}.dot", "-o", output / f"fig-{name}.png"],
                       check=True, timeout=20)
    overall = data["latency_summary"][-1]
    report = Template((SOURCES / "report-tr.md.in").read_text(encoding="utf-8")).substitute(
        title=TITLE, coverage=coverage_table(data["runs"]), traffic=summary_table(data["summary"], TRAFFIC),
        system=summary_table(data["summary"], SYSTEM), latency=latency_table(data["latency_summary"]),
        discussion=discussion(data), applied=number(overall["applied"], 0), excluded=number(overall["excluded"], 0),
        p50=number(overall["newest_p50"]), p95=number(overall["newest_p95"]),
        raw=number(sum(r["raw_records"] for r in data["runs"]), 0),
        finalized=number(sum(r["metrics_records"] for r in data["runs"]), 0),
        samples=number(sum(r["observed_samples"] for r in data["runs"]), 0),
        manifest_hash=data["source_manifest_sha256"], archive_hash=data["source_archive_sha256"],
    )
    (output / "report.md").write_text(report, encoding="utf-8")
    subprocess.run(["pandoc", "report.md", "--from=gfm", "--to=html5", "--standalone", "--embed-resources",
                    "--toc", "--metadata", "lang=tr", "--metadata", f"pagetitle={TITLE}",
                    "--css", SOURCES / "report.css", "-o", "report.html"], cwd=output, check=True, timeout=45)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=Path("experiments/evidence/wp22"))
    parser.add_argument("--output", type=Path, default=Path("docs/wp23"))
    args = parser.parse_args()
    try:
        build(args.evidence, args.output)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"WP23: {error}\n")


if __name__ == "__main__":
    main()
