import csv
import json
import statistics
import time
from pathlib import Path

from odenc.langs import LangCond
from odenc.langs.lang_cond.compiler import Compiler as BaselineCompiler
from odenc.langs.lang_cond_fto.compiler import Compiler as FTOCompiler
from odenc.x86_ast import Jump, JumpIf, X86Function


ROOT = Path(__file__).resolve().parents[1]
PROGRAM_DIR = ROOT / "progs" / "cond"
OUTPUT_FILE = ROOT / "experiments" / "fto_results.csv"

REPETITIONS = 5


def load_program(path):
    lines = path.read_text().splitlines()

    if lines and lines[0].startswith("// TEST"):
        metadata = json.loads(lines.pop(0)[7:])
    else:
        metadata = {}

    return "\n".join(lines), metadata


def measure_compiler(compiler_class, code):
    times = []
    result = None

    for _ in range(REPETITIONS):
        # Parsing is excluded from compilation timing.
        ast = LangCond().parse(code)
        compiler = compiler_class()

        start = time.perf_counter()
        result = compiler.compile_program(ast)
        elapsed = time.perf_counter() - start

        times.append(elapsed)

    return result, statistics.median(times)


def count_metrics(program):
    blocks = 0
    instructions = 0
    unconditional_jumps = 0
    conditional_jumps = 0

    for body in program.bodies.values():
        block = body.block if isinstance(body, X86Function) else body

        blocks += 1
        instructions += len(block.get_instructions())

        for instr in block.instrs:
            if isinstance(instr, Jump):
                unconditional_jumps += 1
            elif isinstance(instr, JumpIf):
                conditional_jumps += 1

    assembly_size = len(str(program).encode("utf-8"))

    return {
        "blocks": blocks,
        "instructions": instructions,
        "unconditional_jumps": unconditional_jumps,
        "conditional_jumps": conditional_jumps,
        "assembly_bytes": assembly_size,
    }


def percentage_change(before, after):
    if before == 0:
        return 0.0

    return (before - after) / before * 100


def main():
    files = sorted(PROGRAM_DIR.glob("*.odc"))

    if not files:
        print(f"No benchmark programs found in {PROGRAM_DIR}")
        return

    rows = []

    print(f"Found {len(files)} programs.")
    print(f"Running {REPETITIONS} repetitions per compiler.\n")

    for path in files:
        code, metadata = load_program(path)

        if metadata.get("expected_err"):
            continue

        try:
            baseline_program, baseline_time = measure_compiler(
                BaselineCompiler, code
            )

            optimized_program, optimized_time = measure_compiler(
                FTOCompiler, code
            )

        except Exception as error:
            print(f"Skipping {path.name}: {error}")
            continue

        baseline = count_metrics(baseline_program)
        optimized = count_metrics(optimized_program)

        row = {
            "program": path.name,
            "baseline_time_ms": baseline_time * 1000,
            "optimized_time_ms": optimized_time * 1000,
        }

        for metric in baseline:
            row[f"baseline_{metric}"] = baseline[metric]
            row[f"optimized_{metric}"] = optimized[metric]
            row[f"{metric}_improvement_percent"] = percentage_change(
                baseline[metric], optimized[metric]
            )

        rows.append(row)

        print(
            f"{path.name:45} "
            f"jumps: {baseline['unconditional_jumps']:3} -> "
            f"{optimized['unconditional_jumps']:3} | "
            f"size: {baseline['assembly_bytes']:5} -> "
            f"{optimized['assembly_bytes']:5} bytes"
        )

    if not rows:
        print("No programs were successfully benchmarked.")
        return

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_FILE.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print("\n========== AGGREGATE RESULTS ==========")

    metrics = [
        "blocks",
        "instructions",
        "unconditional_jumps",
        "conditional_jumps",
        "assembly_bytes",
    ]

    for metric in metrics:
        before = statistics.mean(
            row[f"baseline_{metric}"] for row in rows
        )
        after = statistics.mean(
            row[f"optimized_{metric}"] for row in rows
        )

        improvement = percentage_change(before, after)

        print(
            f"{metric:25} "
            f"{before:10.2f} -> {after:10.2f} "
            f"({improvement:+.2f}%)"
        )

    baseline_time = statistics.mean(
        row["baseline_time_ms"] for row in rows
    )
    optimized_time = statistics.mean(
        row["optimized_time_ms"] for row in rows
    )

    print(
        f"\nCompilation time (ms): "
        f"{baseline_time:.3f} -> {optimized_time:.3f}"
    )

    print(f"\nResults saved to: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
