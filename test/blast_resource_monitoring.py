"""Simple BLAST monitoring for the vector-search comparison set.

Runs local blastp for the same 20 sequences and writes a clean Excel table.
BLAST is CPU-based here, so the output keeps only time and CPU metrics.
"""

import argparse
import ast
import os
import shutil
import subprocess
import tempfile
import time

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

try:
    import resource
except ImportError:
    resource = None

try:
    import psutil
except ImportError:
    psutil = None


OUTPUT_DIR = "blast_monitoring"
OUTPUT_XLSX = "blast_monitoring.xlsx"
SLEEP_BETWEEN_CALLS = 30


def load_sequences():
    base_dir = os.path.dirname(__file__)
    candidates = [
        os.path.join(base_dir, "vector_search_resource_monitor.py"),
        os.path.join(base_dir, "vector_search_resource_monitoring.py"),
    ]
    vector_script = next((path for path in candidates if os.path.exists(path)), None)
    if vector_script is None:
        names = ", ".join(os.path.basename(path) for path in candidates)
        raise FileNotFoundError(f"Could not find a vector monitoring script with sequences: {names}")

    with open(vector_script, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read())

    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "SEQUENCES_TEXT":
                text = ast.literal_eval(node.value)
                return [line.strip() for line in text.splitlines() if line.strip()]

    raise RuntimeError("SEQUENCES_TEXT was not found in vector_search_resource_monitor.py")


SEQUENCES = load_sequences()


def child_cpu_seconds():
    if resource is None:
        return None
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def process_cpu_seconds(pid):
    if psutil is None:
        return None
    try:
        proc = psutil.Process(pid)
        procs = [proc] + proc.children(recursive=True)
    except psutil.Error:
        return None

    total = 0.0
    for proc in procs:
        try:
            times = proc.cpu_times()
            total += times.user + times.system
        except psutil.Error:
            pass
    return total


def run_with_psutil(command):
    start = time.time()
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    cpu_start = process_cpu_seconds(proc.pid)
    last_cpu = cpu_start
    while proc.poll() is None:
        current_cpu = process_cpu_seconds(proc.pid)
        if current_cpu is not None:
            last_cpu = current_cpu
        time.sleep(0.02)

    stdout, stderr = proc.communicate()
    total_time = time.time() - start
    cpu_time = None
    if cpu_start is not None and last_cpu is not None:
        cpu_time = max(0.0, last_cpu - cpu_start)

    return proc.returncode, stdout, stderr, total_time, cpu_time


def run_blast(sequence, seq_no, args, work_dir):
    query_path = os.path.join(work_dir, f"query_{seq_no}.fasta")
    output_path = os.path.join(work_dir, f"blast_{seq_no}.tsv")

    with open(query_path, "w", encoding="utf-8") as f:
        f.write(f">query_{seq_no}\n{sequence}\n")

    command = [
        args.blastp,
        "-query", query_path,
        "-db", args.blast_db,
        "-out", output_path,
        "-outfmt", "6 qseqid sseqid evalue",
        "-max_target_seqs", str(args.max_hits),
        "-evalue", str(args.evalue),
    ]
    if args.num_threads is not None:
        command.extend(["-num_threads", str(args.num_threads)])

    if resource is not None:
        cpu_before = child_cpu_seconds()
        start = time.time()
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        total_time = time.time() - start
        cpu_after = child_cpu_seconds()
        cpu_time = max(0.0, cpu_after - cpu_before)
        returncode = result.returncode
        stderr = result.stderr
    else:
        returncode, _, stderr, total_time, cpu_time = run_with_psutil(command)

    if returncode != 0:
        raise RuntimeError(f"BLAST failed for query {seq_no}:\n{stderr.strip()}")

    if cpu_time is None:
        cpu_time = 0.0

    return {
        "seq_no": seq_no,
        "seq_len": len(sequence),
        "total_time": round(total_time, 3),
        "cpu_time": round(cpu_time, 3),
        "core_equivalent": round(cpu_time / total_time, 3) if total_time else 0.0,
    }


def write_xlsx(path, rows):
    headers = [
        "Query No",
        "Sequence Length (aa)",
        "Total Time (s)",
        "CPU Time (s)",
        "CPU Core Equivalent",
    ]

    wb = Workbook()
    ws = wb.active
    ws.title = "BLAST Monitoring"

    header_fill = PatternFill("solid", fgColor="305496")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    avg_fill = PatternFill("solid", fgColor="D9E1F2")
    avg_font = Font(bold=True)
    thin = Side(border_style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")

    for col, name in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col, value=name)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border

    for row_idx, row in enumerate(rows, start=2):
        values = [
            row["seq_no"],
            row["seq_len"],
            row["total_time"],
            row["cpu_time"],
            row["core_equivalent"],
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col, value=value)
            cell.alignment = center
            cell.border = border

    avg_row = len(rows) + 2
    ws.cell(row=avg_row, column=1, value="Average")
    ws.cell(row=avg_row, column=2, value=round(sum(r["seq_len"] for r in rows) / len(rows), 3))
    ws.cell(row=avg_row, column=3, value=round(sum(r["total_time"] for r in rows) / len(rows), 3))
    ws.cell(row=avg_row, column=4, value=round(sum(r["cpu_time"] for r in rows) / len(rows), 3))
    ws.cell(row=avg_row, column=5, value=round(sum(r["core_equivalent"] for r in rows) / len(rows), 3))

    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=avg_row, column=col)
        cell.fill = avg_fill
        cell.font = avg_font
        cell.alignment = center
        cell.border = border

    for col in range(1, len(headers) + 1):
        width = max(len(str(ws.cell(row=row, column=col).value or "")) for row in range(1, avg_row + 1))
        ws.column_dimensions[get_column_letter(col)].width = min(max(width + 2, 12), 28)

    ws.freeze_panes = "A2"
    wb.save(path)


def parse_args():
    parser = argparse.ArgumentParser(description="Run BLAST monitoring for the 20 sequence test set.")
    parser.add_argument("--blastp", default="blastp", help="blastp executable path or command name.")
    parser.add_argument("--blast-db", default="uniprot_sprot", help="BLAST database name or path.")
    parser.add_argument("--max-hits", type=int, default=5, help="Maximum BLAST hits per query.")
    parser.add_argument("--evalue", default="10", help="BLAST e-value threshold.")
    parser.add_argument("--num-threads", type=int, default=None, help="Optional BLAST CPU threads.")
    parser.add_argument("--sleep-between", type=int, default=SLEEP_BETWEEN_CALLS, help="Seconds between queries.")
    parser.add_argument("--output-dir", default=OUTPUT_DIR, help="Output directory.")
    return parser.parse_args()


def main():
    args = parse_args()
    if os.path.sep not in args.blastp and shutil.which(args.blastp) is None:
        raise SystemExit("blastp was not found in PATH. Install BLAST+ or pass --blastp /path/to/blastp.")

    os.makedirs(args.output_dir, exist_ok=True)
    rows = []

    print(f"[INFO] BLAST database: {args.blast_db}")
    print(f"[INFO] Sequence count: {len(SEQUENCES)}")
    print(f"[INFO] Sleep between queries: {args.sleep_between}s")
    print(f"[INFO] BLAST threads: {'default' if args.num_threads is None else args.num_threads}")
    print("[INFO] BLAST is CPU-based; no CPU/GPU settings are changed.")

    with tempfile.TemporaryDirectory(prefix="blast_tmp_", dir=args.output_dir) as work_dir:
        for idx, sequence in enumerate(SEQUENCES, start=1):
            print(f"[INFO] Query {idx}/{len(SEQUENCES)} (length={len(sequence)})")
            row = run_blast(sequence, idx, args, work_dir)
            rows.append(row)
            print(
                "        "
                f"total={row['total_time']:.3f}s, "
                f"cpu={row['cpu_time']:.3f}s, "
                f"core={row['core_equivalent']:.2f}"
            )

            if idx < len(SEQUENCES):
                time.sleep(args.sleep_between)

    output_path = os.path.join(args.output_dir, OUTPUT_XLSX)
    write_xlsx(output_path, rows)
    print(f"[INFO] Saved: {output_path}")


if __name__ == "__main__":
    main()
