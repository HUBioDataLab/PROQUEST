"""Memory monitor for vector search and BLAST.

Runs the same sequences through both methods and writes one clean Excel table.
Measures system RAM and GPU memory only.
"""

import argparse
import ast
import os
import shutil
import subprocess
import tempfile
import threading
import time

try:
    import psutil
except ImportError:
    psutil = None

try:
    import requests
except ImportError:
    requests = None

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    Workbook = None


API_URL = "http://localhost:8000/vector_search"
OUTPUT_DIR = "memory_monitoring"
OUTPUT_XLSX = "memory_monitoring.xlsx"
MONITOR_INTERVAL = 0.05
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

    raise RuntimeError("SEQUENCES_TEXT was not found in vector monitoring script.")


SEQUENCES = load_sequences()


def find_pid_by_port(port):
    for conn in psutil.net_connections(kind="inet"):
        if conn.status == psutil.CONN_LISTEN and conn.laddr.port == port:
            return conn.pid
    return None


def process_tree_rss_gb(pid):
    try:
        root = psutil.Process(pid)
        procs = [root] + root.children(recursive=True)
    except psutil.Error:
        return 0.0

    total = 0
    for proc in procs:
        try:
            total += proc.memory_info().rss
        except psutil.Error:
            pass
    return total / (1024 ** 3)


def run_nvidia_smi(args):
    try:
        result = subprocess.run(
            ["nvidia-smi"] + args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=3,
            check=True,
        )
        return result.stdout.strip()
    except Exception:
        return ""


def detect_process_gpu_index(pid):
    pids = process_tree_pids(pid)
    if not pids:
        return None

    app_out = run_nvidia_smi([
        "--query-compute-apps=pid,gpu_uuid,used_memory",
        "--format=csv,noheader,nounits",
    ])
    best_uuid = None
    best_mib = -1.0
    for line in app_out.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 3:
            continue
        try:
            app_pid = int(parts[0])
            used_mib = float(parts[2])
        except ValueError:
            continue
        if app_pid in pids and used_mib > best_mib:
            best_uuid = parts[1]
            best_mib = used_mib

    if not best_uuid:
        return None

    gpu_out = run_nvidia_smi([
        "--query-gpu=index,uuid",
        "--format=csv,noheader,nounits",
    ])
    for line in gpu_out.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 2 or parts[1] != best_uuid:
            continue
        try:
            return int(parts[0])
        except ValueError:
            return None
    return None


def process_tree_pids(pid):
    try:
        root = psutil.Process(pid)
        return {p.pid for p in [root] + root.children(recursive=True)}
    except psutil.Error:
        return set()


def gpu_memory_used_gb(gpu_index):
    """Selected GPU memory.used, matching the old system monitoring style."""
    if gpu_index is None:
        return 0.0

    out = run_nvidia_smi([
        "--query-gpu=memory.used",
        "--format=csv,noheader,nounits",
    ])
    values = []
    for line in out.splitlines():
        try:
            values.append(float(line.strip()) / 1024.0)
        except ValueError:
            pass

    if gpu_index < 0 or gpu_index >= len(values):
        return 0.0
    return values[gpu_index]


class PeakMemorySampler:
    def __init__(self, pid, gpu_index=None):
        self.pid = pid
        self.gpu_index = gpu_index
        self.peak_ram_gb = 0.0
        self.peak_gpu_gb = 0.0
        self.stop_event = threading.Event()
        self.thread = None

    def sample_once(self):
        self.peak_ram_gb = max(self.peak_ram_gb, process_tree_rss_gb(self.pid))
        if self.gpu_index is None:
            self.gpu_index = detect_process_gpu_index(self.pid)
        if self.gpu_index is not None:
            self.peak_gpu_gb = max(self.peak_gpu_gb, gpu_memory_used_gb(self.gpu_index))

    def start(self):
        self.sample_once()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.sample_once()
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)
        self.sample_once()

    def _run(self):
        while not self.stop_event.is_set():
            self.sample_once()
            time.sleep(MONITOR_INTERVAL)


def call_vector_search(sequence):
    response = requests.post(API_URL, json={"sequence": sequence}, timeout=600)
    response.raise_for_status()
    return response.json()


def run_vector_search(sequence, backend_pid, gpu_index):
    ram_before_gb = process_tree_rss_gb(backend_pid)
    gpu_index = gpu_index if gpu_index is not None else detect_process_gpu_index(backend_pid)
    gpu_before_gb = gpu_memory_used_gb(gpu_index)

    sampler = PeakMemorySampler(backend_pid, gpu_index)
    start = time.time()
    sampler.start()
    try:
        call_vector_search(sequence)
    finally:
        sampler.stop()
    return (
        round(time.time() - start, 3),
        round(ram_before_gb, 3),
        round(sampler.peak_ram_gb, 3),
        round(max(0.0, sampler.peak_ram_gb - ram_before_gb), 3),
        round(gpu_before_gb, 3),
        round(sampler.peak_gpu_gb, 3),
        round(max(0.0, sampler.peak_gpu_gb - gpu_before_gb), 3),
    )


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

    start = time.time()
    ram_before_gb = 0.0
    gpu_before_gb = gpu_memory_used_gb(args.gpu_index)
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    sampler = PeakMemorySampler(proc.pid, args.gpu_index)
    sampler.start()
    while proc.poll() is None:
        time.sleep(MONITOR_INTERVAL)
    sampler.stop()

    _, stderr = proc.communicate()
    total_time = time.time() - start
    if proc.returncode != 0:
        raise RuntimeError(f"BLAST failed for query {seq_no}:\n{stderr.strip()}")

    return (
        round(total_time, 3),
        round(ram_before_gb, 3),
        round(sampler.peak_ram_gb, 3),
        round(max(0.0, sampler.peak_ram_gb - ram_before_gb), 3),
        round(gpu_before_gb, 3),
        round(sampler.peak_gpu_gb, 3),
        round(max(0.0, sampler.peak_gpu_gb - gpu_before_gb), 3),
    )


def write_xlsx(path, rows):
    vector_headers = [
        "Query No",
        "Sequence Length (aa)",
        "Query Time (s)",
        "System RAM Before (GB)",
        "System RAM Max (GB)",
        "System RAM Delta (GB)",
        "GPU Memory Used Before (GB)",
        "GPU Memory Used Max (GB)",
        "GPU Memory Used Delta (GB)",
    ]
    blast_headers = [
        "Query No",
        "Sequence Length (aa)",
        "Query Time (s)",
        "System RAM Before (GB)",
        "System RAM Max (GB)",
        "System RAM Delta (GB)",
        "GPU Memory Used Before (GB)",
        "GPU Memory Used Max (GB)",
        "GPU Memory Used Delta (GB)",
    ]

    wb = Workbook()
    header_fill = PatternFill("solid", fgColor="305496")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    avg_fill = PatternFill("solid", fgColor="D9E1F2")
    avg_font = Font(bold=True)
    thin = Side(border_style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")

    def fill_sheet(ws, headers, value_builder):
        for col, name in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col, value=name)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border

        sheet_values = []
        for row_idx, row in enumerate(rows, start=2):
            values = value_builder(row)
            sheet_values.append(values)
            for col, value in enumerate(values, start=1):
                cell = ws.cell(row=row_idx, column=col, value=value)
                cell.alignment = center
                cell.border = border

        avg_row = len(rows) + 2
        ws.cell(row=avg_row, column=1, value="Average")
        for col in range(2, len(headers) + 1):
            values = [row[col - 1] for row in sheet_values if isinstance(row[col - 1], (int, float))]
            ws.cell(row=avg_row, column=col, value=round(sum(values) / len(values), 3) if values else "")

        for col in range(1, len(headers) + 1):
            cell = ws.cell(row=avg_row, column=col)
            cell.fill = avg_fill
            cell.font = avg_font
            cell.alignment = center
            cell.border = border

        for col in range(1, len(headers) + 1):
            width = max(len(str(ws.cell(row=row, column=col).value or "")) for row in range(1, avg_row + 1))
            ws.column_dimensions[get_column_letter(col)].width = min(max(width + 2, 12), 30)

        ws.freeze_panes = "A2"

    vector_ws = wb.active
    vector_ws.title = "Vector Search"
    fill_sheet(
        vector_ws,
        vector_headers,
        lambda row: [
            row["seq_no"],
            row["seq_len"],
            row["vector_time"],
            row["vector_ram_before_gb"],
            row["vector_ram_gb"],
            row["vector_ram_delta_gb"],
            row["vector_gpu_before_gb"],
            row["vector_gpu_gb"],
            row["vector_gpu_delta_gb"],
        ],
    )

    blast_ws = wb.create_sheet("BLAST")
    fill_sheet(
        blast_ws,
        blast_headers,
        lambda row: [
            row["seq_no"],
            row["seq_len"],
            row["blast_time"],
            row["blast_ram_before_gb"],
            row["blast_ram_gb"],
            row["blast_ram_delta_gb"],
            row["blast_gpu_before_gb"],
            row["blast_gpu_gb"],
            row["blast_gpu_delta_gb"],
        ],
    )

    wb.save(path)


def parse_args():
    parser = argparse.ArgumentParser(description="Measure system RAM and GPU memory for vector search and BLAST.")
    parser.add_argument("--api-url", default=API_URL, help="Vector search API URL.")
    parser.add_argument("--port", type=int, default=8000, help="Backend server port.")
    parser.add_argument("--blastp", default="blastp", help="blastp executable path or command name.")
    parser.add_argument("--blast-db", default="uniprot_sprot", help="BLAST database name or path.")
    parser.add_argument("--max-hits", type=int, default=5, help="Maximum BLAST hits per query.")
    parser.add_argument("--evalue", default="10", help="BLAST e-value threshold.")
    parser.add_argument("--num-threads", type=int, default=None, help="Optional BLAST CPU threads.")
    parser.add_argument(
        "--gpu-index",
        type=int,
        default=None,
        help="Optional GPU index override. By default, the script detects the GPU used by the process.",
    )
    parser.add_argument("--sleep-between", type=int, default=SLEEP_BETWEEN_CALLS, help="Seconds between queries.")
    parser.add_argument("--output-dir", default=OUTPUT_DIR, help="Output directory.")
    return parser.parse_args()


def main():
    args = parse_args()
    global API_URL
    API_URL = args.api_url

    if psutil is None:
        raise SystemExit("psutil is required for system RAM monitoring. Install it in this Python environment.")
    if requests is None:
        raise SystemExit("requests is required for vector search calls. Install it in this Python environment.")
    if Workbook is None:
        raise SystemExit("openpyxl is required for Excel output. Install it in this Python environment.")

    if os.path.sep not in args.blastp and shutil.which(args.blastp) is None:
        raise SystemExit("blastp was not found in PATH. Install BLAST+ or pass --blastp /path/to/blastp.")

    backend_pid = find_pid_by_port(args.port)
    if backend_pid is None:
        raise SystemExit(f"No backend process found on port {args.port}. Start the vector search backend first.")

    os.makedirs(args.output_dir, exist_ok=True)
    rows = []

    print(f"[INFO] Backend PID: {backend_pid}")
    print(f"[INFO] Vector API: {API_URL}")
    print(f"[INFO] BLAST database: {args.blast_db}")
    print(f"[INFO] BLAST threads: {'default' if args.num_threads is None else args.num_threads}")
    print(f"[INFO] GPU index for memory.used: {'auto' if args.gpu_index is None else args.gpu_index}")
    print(f"[INFO] Sequence count: {len(SEQUENCES)}")
    print(f"[INFO] Sleep between queries: {args.sleep_between}s")
    print("[INFO] Measuring system RAM and GPU memory only; CPU/GPU settings are not changed.")

    with tempfile.TemporaryDirectory(prefix="ram_blast_tmp_", dir=args.output_dir) as work_dir:
        for idx, sequence in enumerate(SEQUENCES, start=1):
            print(f"[INFO] Query {idx}/{len(SEQUENCES)} (length={len(sequence)})")

            (
                vector_time,
                vector_ram_before_gb,
                vector_ram_gb,
                vector_ram_delta_gb,
                vector_gpu_before_gb,
                vector_gpu_gb,
                vector_gpu_delta_gb,
            ) = run_vector_search(sequence, backend_pid, args.gpu_index)
            time.sleep(args.sleep_between)
            (
                blast_time,
                blast_ram_before_gb,
                blast_ram_gb,
                blast_ram_delta_gb,
                blast_gpu_before_gb,
                blast_gpu_gb,
                blast_gpu_delta_gb,
            ) = run_blast(sequence, idx, args, work_dir)

            row = {
                "seq_no": idx,
                "seq_len": len(sequence),
                "vector_time": vector_time,
                "vector_ram_before_gb": vector_ram_before_gb,
                "vector_ram_gb": vector_ram_gb,
                "vector_ram_delta_gb": vector_ram_delta_gb,
                "vector_gpu_before_gb": vector_gpu_before_gb,
                "vector_gpu_gb": vector_gpu_gb,
                "vector_gpu_delta_gb": vector_gpu_delta_gb,
                "blast_time": blast_time,
                "blast_ram_before_gb": blast_ram_before_gb,
                "blast_ram_gb": blast_ram_gb,
                "blast_ram_delta_gb": blast_ram_delta_gb,
                "blast_gpu_before_gb": blast_gpu_before_gb,
                "blast_gpu_gb": blast_gpu_gb,
                "blast_gpu_delta_gb": blast_gpu_delta_gb,
            }
            rows.append(row)

            print(
                "        "
                f"vector_ram={vector_ram_gb:.3f} GB "
                f"(delta={vector_ram_delta_gb:.3f}), "
                f"vector_gpu={vector_gpu_gb:.3f} GB "
                f"(delta={vector_gpu_delta_gb:.3f}), "
                f"blast_ram={blast_ram_gb:.3f} GB "
                f"(delta={blast_ram_delta_gb:.3f}), "
                f"blast_gpu={blast_gpu_gb:.3f} GB "
                f"(delta={blast_gpu_delta_gb:.3f})"
            )

            if idx < len(SEQUENCES):
                time.sleep(args.sleep_between)

    output_path = os.path.join(args.output_dir, OUTPUT_XLSX)
    write_xlsx(output_path, rows)
    print(f"[INFO] Saved: {output_path}")


if __name__ == "__main__":
    main()
