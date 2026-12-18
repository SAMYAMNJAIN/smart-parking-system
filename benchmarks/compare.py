"""Build comparison charts + a markdown table from the LATEST saved summaries.
Nothing is invented: if one architecture was not measured, it says so.

    python benchmarks/compare.py
Outputs: benchmarks/results/comparison.md, chart_avg_latency.png, chart_p95_latency.png, chart_throughput.png
"""
import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"


def latest(arch):
    files = sorted(RESULTS.glob(f"summary_{arch}_*.json"))
    return json.loads(files[-1].read_text()) if files else None


def main():
    sa, sh = latest("standalone"), latest("sharded")
    if not sa and not sh:
        print("No summaries found. Run run_benchmark.py first.")
        return
    workloads = list((sa or sh)["workloads"].keys())
    lines = ["# Standalone vs Sharded - measured results", ""]
    for label, s in (("Standalone", sa), ("Sharded", sh)):
        if s:
            lines.append(f"- **{label}**: MongoDB {s['mongodb_version']}, run {s['timestamp']}, shards={s['shards'] or '-'}, "
                         f"dataset={s['dataset']}, runs={s['parameters']['runs']}, ops/run={s['parameters']['ops']}, "
                         f"threads={s['parameters']['threads']}, env={s['environment']}")
        else:
            lines.append(f"- **{label}**: NOT MEASURED")
    lines += ["", "| Workload | SA avg ms | SH avg ms | SA p95 ms | SH p95 ms | SA ops/s | SH ops/s | SH shards contacted | errors SA/SH |",
              "|---|---|---|---|---|---|---|---|---|"]

    def g(s, w, k):
        return (s or {}).get("workloads", {}).get(w, {}).get(k, "n/a") if s else "n/a"

    for w in workloads:
        lines.append(f"| {w} | {g(sa,w,'avg_ms')} | {g(sh,w,'avg_ms')} | {g(sa,w,'p95_ms')} | {g(sh,w,'p95_ms')} | "
                     f"{g(sa,w,'throughput_ops_s')} | {g(sh,w,'throughput_ops_s')} | {g(sh,w,'shards_contacted')} | "
                     f"{g(sa,w,'errors')}/{g(sh,w,'errors')} |")
    lines += ["", "Note: a local Docker cluster on one machine shows routing behaviour and overhead; "
              "it does not prove production-scale horizontal scaling."]
    (RESULTS / "comparison.md").write_text("\n".join(lines))
    print("\n".join(lines))

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed -> skipping charts (pip install matplotlib)")
        return
    for key, title, fname in [("avg_ms", "Average latency (ms) - lower is better", "chart_avg_latency.png"),
                              ("p95_ms", "P95 latency (ms) - lower is better", "chart_p95_latency.png"),
                              ("throughput_ops_s", "Throughput (ops/s) - higher is better", "chart_throughput.png")]:
        ws = [w for w in workloads if not (key != "throughput_ops_s" and w.startswith("insert"))]
        fig, ax = plt.subplots(figsize=(11, 5))
        x = range(len(ws))
        width = 0.38
        for i, (label, s, color) in enumerate((("Standalone", sa, "#2a6fdb"), ("Sharded", sh, "#e8833a"))):
            if not s:
                continue
            vals = [s["workloads"].get(w, {}).get(key) or 0 for w in ws]
            bars = ax.bar([xi + (i - 0.5) * width for xi in x], vals, width, label=label, color=color)
            ax.bar_label(bars, fmt="%.1f", fontsize=7)
        ax.set_xticks(list(x))
        ax.set_xticklabels([w.replace("_", "\n") for w in ws], fontsize=8)
        ax.set_title(title)
        ax.legend()
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        fig.savefig(RESULTS / fname, dpi=150)
        plt.close(fig)
        print(f"Saved {RESULTS / fname}")


if __name__ == "__main__":
    main()
