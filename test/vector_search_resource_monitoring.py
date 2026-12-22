"""Vector search backend için sade CPU/GPU monitoring.

CPU sadece backend server process'i ve child'ları üzerinden ölçülür.
GPU için backend'in göründüğü GPU seçilir ve nvidia-smi memory.used
metriği raporlanır.

Çıktı: okunaklı .xlsx tablosu.
"""

import argparse
import os
import subprocess
import threading
import time

import psutil
import requests
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


API_URL = "http://localhost:8000/vector_search"
OUTPUT_DIR = "vector_search_monitoring"
OUTPUT_XLSX = "vector_search_monitoring.xlsx"
MONITOR_INTERVAL = 0.05
SLEEP_BETWEEN_CALLS = 30


SEQUENCES_TEXT = """
MDPIDPSLEPWNHPGSQPRTPCNKCYCKKCCYHCQQCFVSKGLGISYGRKKRRQRRRAPQGGQVHQDPIPKQPSSQPRGDPTGPKE
MRSSRCARLLLLLLLPPLLLTPPAGDAAVITGACDRDPQCGGGMCCAVSLWVKSIRICTPMGKVGDSCHPMTRKNHFGNGRQERRKRKRRRKKKVPFLGRRMHHTCPCLPGLACSRTSFNRYTCLAQK
MENKWQVMIVWQVDRMKIRTWNSLVKHHMYISRKAMKWVYRHHYESTNPKISSEVHIPLGEDKLVVTTYWGLHTGERDWHLGHGVSIEWRKRSYSTQVDPDLADKLIHLYHFDCFSESAIRNAILGHVVRPKCEYQAGHNKVGSLQYLALTALLTPKKIKPPLPSVRKLTEDRWNKPQKTRGHRGSHTMNGH
MCGALKKKILFVLGGPGAGKGTQCARLVEKYGFVHLSAGDLLREERQSGSENGELIDRMIKEGQIVPVQITLSLLQQAMIVSGRELFLIDGFPRNFDNLQGWQEQMPDEDYHVEGVLFYDCPENVMEERLLERGKTSGRTDDNAEAIRKRFRTYIESTMPVIDYYAKLNKVFKVDATPGPDAVFEATRAFVEPIVNGHTH
MTDSTAASTAAPVSEGPPDGPPDGSAHPQDPARIRAMFNAIAPRYDLMNDMMSGGVHRGWKALLRARAGRPTGQGLALDLAGGTGDVADRLARNGWSVVVCDPSEGMMARGRARTTGGHAAGPPLRWVAGMGEALPFADRTFDLVTVSFGLRNMRDRQGALAEVARVLVPGGRFLCLEFSQPWRPIRGLYGAYSRLTIPRVGAAVAGRPEAYQYLVDSIRAFPDRATVTGWLEQAGLTNVTVRPVSLGIAAIHDGRRAAP
MGLDGADDDVSETQQPQQEEKTNGQSQSNEETQNPSDSFKLKFCTVCASNNNRSMEAHLRLTTAQPTPYPTISFGTGSLVRLPGPSISQPNVYNFNSTSYASMYDELASKDRRLYSANGILPMLERNKNVKFGPERWQDWRVGVPRTEWGDDKGAKGTEAGTVDVVITCEERCWDAVVDDLLTRGSPLNRPVHVFNVDIKDNHEEALVGGRAILELADKLNEVAVEEREAYVKGGGRGFENGEGRSGFDERVPDVLAEWQERWPNLPALWTLAWF
MARDKDLSPYLDFDRETWRHLRMSMPQVLTEQEVVELRGIGENIDLDEVAEVYLPLSRLIHLQVHARQELTQATETFLGEKAPHIPFVIGVAGSVAVGKSTTARLLQVLLQRWDEHPRVDLVTTDGFLHPTEILKKRGILDRKGFPESYDQRALLRFVTDVKAGKAHVKAPVYSHTLYDRVENECVTVSRPDILIVEGLNVLQTGPTLSVSDLFDFSVYVDAALEDIERWYIDRFLKLRQLAFRAPNAHFSHYADMGDRAATDEARRIWQTINLPNLVEHILPTRVRASLVLCKGADHKVARVRMRKI
MNKLISILVPCYQSQPFLDRFFKSLLKQDWNGVKVIFFNDNKPDPTYEILKQFQQAHPQLAIEVHCGEKNVGVGGSRDQLINYVDTPYFYFVDPDDEFSDPNCFKAIVETIQGENFDIAVLNSIVYLQMLKNDFLIKHIPLKNIFQGKVKLNPDNTVNHLHYIQNNDQYIWNIVINTAFFKALDLQFVNRFIEDIAVWFPIMFKAQKVLWIDVNGVNYYLRPNSASTQKNSIKLLSFIEAYERLYFHLKKVGKLADFIDPNNKIESRFWRRQAFIWFSFINVSWMKAEFEQTKSVLQKLFDFMEANGIYDRVFTNKHHGIYLLWVNRLKHFKKLVQAQPHL
MTKQNLLGMSREEIAAFCVALGEKPYRARQLFQWIYGRSAAHFAEMTNLALALRARLAEVAELAPLELVQRKISRNGDTEKLLFRLPDGLQVESVMMAEEGRHTLCLSSQVGCPIDCAFCATGKMGLLRNLTAGEIINQLLTAQRVCGRKVTNVVLMGMGEPLNNYEAVIKACQLMADAEGPNLGQRHIVISTSGLIPKIRQFAAEGHKYRLAISLNATTDEVRDRLMPLNRKYPIADLLAAARDYTRQAKQRVTFEYVLLAGVNDSVQEADRLKKLVAGIPCKINLIPYNAVDENFQRPSAERIEAFYRRLQNLPAPVTLRWSKGDDIDAACGQLWTKAERSVRGRVAV
MQNSIYGLTQAQLQDWMAANDQKKYRAAQVWEWLYQHRVTSFAEMKNLPDALIAQLNDSFTFSPLTVVQKLTATDKTTKWLFRMADGLLIETVLMYMDYGLSVCVTTQSGCNIGCTFCASGLIRKQRDLTAGEIVAQIMQVQHYLDAAGEGERVSHVVVMGIGEPFDNFTNVINFIHIINDQHGLDIGARHITVSTSGLANKIREFADLHLQVNLAISLHAPNNDLRSSIMRINRAWPLEKLFAAIDYYTTTTNRRITFEYIMLNDVNDHPKEAHELVELLTPFKKLAFVNLIPYNTVVEHPQYSRSTPENIAKFHDIVYRGGINCVVRKEHGGDIDAACGQLRSNMLHKKNSIGVRLPENAQAAQ
MTTAAIIVAAGRGQRAGGGVPKQWRELAGRRVADWTIAQFSGRVDHIVLVLSAEDEHFWQEFKQTGFILALGGSDRASSVKNGLDALAGMNIEHVLIHDVARPCVGERVISDVLTALETHAAAAPGLAITDALWRGDGDIVTGVQDRSGLFAAQTPQGFHYDPIVEAHAAHPGGAADDVEVARAAGLDVAIVPGDADNLKITRPEDFARAEQILGQTMDVRLGNGYDVHRFGDGDHVVLCGVDVPHDRGLQGHSDADVGMHAVTDAIYGALAQGDIGRHFPPSDPQWKGAASEIFLRHVVELAGQMGYRISNIDCTLVCEFPKIGPHADAMRAEMARIMDLRVDQVSVKATTSERLGFTGRSEGIAALATACLVKS
MRGGLWQLGQSITRRLAQADKKTIGRRCFASDADLKKTVLYDFHVVNGGKMVPFAGWSMPIQYKDSIMDSTVNCRENGSLFDVSHMCGLSLKGKDTIPFLEKLVIADVAGLAPGTGSLTVFTNEKGGAIDDSVVTKVTNDHIYLVVNAGCRDKDLAHIEEHMKSFKSKGGDVSWHIHDERSLLALQGPLAAPVLQYLTKDDLSKMYFGEFRVLDINGAPCFLTRTGYTGEDGFEISVPSENALDLAKALLEKSEGKIRLTGLGARDSLRLEAGLCLYGNDMEQHTTPVEAGLTWAIGKRRRAEGGFLGAEVILKQIEEGPKIRRVGFFSSGPPPRSHSEIQDSNGQNIGEITSGGFSPCLKKNIAMGYVKTGNHKAGTNVKIVIRGKSYDGVVTKMPFVPTKYYKP
MKNLKGALIFAQSGGPTSVINASAAGVFTEGLASANVTAVYGAAHGIKGILEEEFYDIGKEDPKEIELLKYTPSSALGSVRYKLKDASVDDTDYKRFLEVFKKYDVRYFFYNGGNDSMDTCNKISKYMAKSGYEMNVIGVPKTIDNDLYGTDHCPGFASAAKFIATTIMEINLDAKVYDTGMVCIIEAMGRNAGWLTASAALAGYKGLGADLIYLPETDFDVDKFVADVKEVLKKKNNKCIVCLSEGIHDKNGTLIVESLGKTGARDSFGHAQLGGVAATLASIVKEATGVKTRAVELSLMQRCAAHSASQTDIDETFEAGRQAVKAAVSGETDKMVCYKRKDGDKYECEYTLLPLELAANTEKTVPAEWIINDGTGVSDEFVKYALPLIQGETKMPREDGLPRFARLKKVLVEKR
MPAAPADPLAGKRLLLAVSGSIAAVKVPQLVSALVQRGAQVRCVLTPSAAQLVSASALASLSRNPCYVEADQWLASQPKPLHIELAEWAELVLVVPLSASSLARLVHGLADNLLASTLLASEAPRLLAAAMNTSMWHGPAVQRNWRLLQAEPGLLALEPASAGLLACDRRGAGRMREPAQLLLAAESLALHGANQDLKGLRLLISAGPSREALDPARFLSNPSTGRMGALMALAAQWRGAEVKLLHGPLQLDPAILEGLECHQFTSAADLELLLKQHQAWANGVVMAAAVADHRLQRPNPEKLSKTDLHQQLLQPEAWQTVPDLLQAMVVAKPQQQVLMGFCAHTGDGLAQAQAKLSQKGCDLLFANPIDQADAGFAAPTNKGWLLQQGAAPQQLGPCGKLELAHQLLSQLNRCLQDLNVPTGF
MEETGVKDVRDLCEKFLDFKREKERLEELLKEYFKRLEELERKLRAHEEKLRIEARRRKTLEKELEMERDEKAELREELRRKEVMIEKLRSDLQRMKKPPLIVGTVEEILDDGRVIVKSSTGPKFVSNVSPTVDRNELEPGANVALNQQSMAVVDVLPSEKDSRVLAMEVDESPDVSYDDIGGLDEQIREIREVVEKPLKEPELFEKVGVEPPKGVLLYGPPGTGKTLLAKAVANHADATFIRLAAPELVQKFIGEGARLVRELFELAREKAPSIIFIDEIDAIGARRMRDATSGDREVQRTLTQLLAEMDGFDPLDDIKVIAATNRKDILDPALLRPGRFDRHIKIPLPDEEGRYEIFKIHTRDMNLAEDVDLQKLAKITEGASGADIKAICTEAGMMAIREDRDIVTMDDFLKAVDRVMGKKEEESGEFKRAYH
MRMAHVADVHLGHALMNLRSREEAVMETFERLMEEVRECSVDVLVIAGDLFEHARPKTEALYLAVEKLSELKEDGVEIVATAGNHEIRRRKGAVSPISVLERMGLVRHLYYSERRPERHRYTATFDGVRVTFHGLQYLPKNSFVERAKVIRAKYRPDPEADVNVAIFHQALPGTIPDESEIVEPAYFPEGHDYYAMGHVHVPSREEKIHGSPAPYPGSPEPLTFLEVKDERGAHKRRGFFLVEFDRGGLVEYEFVEVEWSRELSVVEVSGERWEEELRRRVRRGQIVKVVAKDTGASPEEVEKVAIEAGADRCVVELRERRREVEEGDETEGPLDLEGIIREGVKRARAATLTRVDVPDDVVVEVALEILRGVREDNPPDLGDVEGIVAGEPPSEGSEESSEEPEESDGEEVGLEVEEVKVESRGTSSEGMSRAGSKLGSSGRPSLDRWIG
MNLKDVLRGIDYKIIKGKNNLNIGEIQYDSRKVKTGDLFVCIAGYVTDGHKYIESAFKNGAAAIVLSKKVDFIPDCTVIEVKDTRKALALMSSNYYDNPAEDMKIIGITGTNGKTTSTFMVKSILETAGYKVGVVGTISNYIGNKKIPSHRTTPESLELQKLFKEMVDDGVDYCVMEASSHSLYLDRVYGVEFCQALFTNLTRDHLDFHKTFEEYYKSKIILFKNTVNSVINIDDKYGERVYEDAKGKKLTYAIDKNADLMADNLKIHSRGVNFNISYEGNTKHINLNIPGKYNVMNALGSAGVCLAEGIDLNTVKKGLEDMPSVPGRCEIVTKSYNLGYEVVVDYAHTPDGLENILKCAREFTKGKLISVFGCGGDRDSTKRPIMGNIGTKFSDFAVVTSDNPRGEEPMAIIKDILTGIKKNNYIVIENRKEAIKKAMEMAETGDVVVIAGKGHEDYQILKDRTIHFDEREIVAEIIEESTVNN
MRTNRLSWILVLSVVIFLVIINTINASDDEERLMVDVFRGYNSLIQPVRNSSELPLIVKMALQLVLLINVDEKDQVMHTNVWLTLQWHDFQMKWNPVNYGEIKQIRVSPDKVWLPDIVLFNNADGNYEVSFMCNVVINHKGDMLWVPPAIYKSSCIIDVEFFPFDEQVCTLVFGSWTYNENEIKLEFVQAELVDVSEYSASSIWDVIDVPASLVNKRSRIEFQVRIRRKTLFYTVVLIIPTVLMAFLSMAVFFLPTDSGEKITLTISVLLSIVVFLLLVSKILPPTSSTIPLMAKYLLLTFVLNVITILVTVIIINVYFRGPRTHRMPQWVRVVFLQFLPKLVCMKRPKSASERSAVRSGMAQLPGVGQFTLSPSAHHPLCPSADDRTTTIRNTASNETSAYYPLSTDALRAIDAIEYITEHLKRDEQHKSFRDDWKYVAMIIDRLLLYVFFGITVGGTCGILFSAPHVFQRIDQQEMLDRLKEKYDTASNIP
MKVKGIQKNWPPLWTWWTLILGLVIICNADNLWVTVYYGVPVWEDAETPLFCASDAKAYSTEKHNVWATHACVPTDPNPQEIGLENVTEYFNMWKNNMVEQMHEDIISLWDESLKPCVKLTPLCVTLNCVTLNCTDATYIGNYTKTNYTCEEKDKIVNCTFNITTEIRDRRKKEHALFYRLDVIPIDNNNSSEYRLINCNVSTIKQACPKVSFEPIPIHYCAPAGFAILKCRDKNFTGKGECKNVSSVQCTHGIRPVVSTQLLLNGSLAEEEIVIRTENSSQNTKIIIVQLNETIEINCTRPNNNTKRSIRIGPGQTFYAQGDIIGNIRQAHCNVSAAKWKNMIQNVTELLKKTYNKNITFSPPVEGDLEVTTHSFNCRGEFFYCNTTGLFNTSGFNDTITNDTIMLPCRIKQIVRMWQKVGQAMYAPPIEGSITCRSNITGLLLMRDGGNNNTNKTETFRPSGGDMRDNWRSELYKYKIVKIKPLEIAPGKARRRVVQREKRAAVGMGALFLGFLSAAGSTMGAASLTLTVQARQLLSGIVQQQNNLLRAIEAQQHLLQLTVWGIKQLQARVLAMERYLKDQQLLGIWGCSGKLICTTNVPWNVSWSNRSYDQIWDNMTWIQWDREVRNYTQQIYTLIKEAQNQQEKNEQDLLALDSWASLWDWFAISKWLWYIKIFIMIVGGLIGFKIVFAVFSIVNRVRQGYSPLSFQTLPHHQREPDRPERIEEGGGEQDRDRSIRLVSGLLALAWDDVRSLCLFSYHRLRDFI
MRVRGIQRNWPHWWIWGILGFWMLLICRVVGNLWVTVYYGVPVWKEAKTTLFCASDAKAYEKEVHNVWATHACVPTDPNPQEILLGNVTENFNMWKNDMVDQMHEDVISLWDQSLKPCVKLTPLCVTLECTTVKVGNNTDNAKNCSFNTTTEIRDKQQKAYALFYIPDVVPLNRENENGSEYILINCNTSTITQACPKVSFDPIPIHYCAPAGYAILKCNNNKTFNGTGPCTNVSTVQCTHGIKPVVSTQLLLNGSLAEEEIMIRSENLKDNTKTIIVHLNESVEIVCTRPNNNTRKGLRIGPGQTFFANEIIGDIRKAHCNISKANWTKTIKRVKEKLEKLYNNNKTVIFQPHSGGDLEVTTHNFNCMGEFFYCNTSKLFNTTVNGTELEFNTTGRSNKTITLQCKIKQIINMWQEVGRAMYAPPIAGNITCRSNITGLLLTWDGPTNNGTDIFRPGGGNMKDNWRSELYKYKVVEIKPLGIAPTESKRRVVEREKRAVGLGALILGFLGTAGSTMGAASIALTVQARQLLSGIVQQQNNLLRAIEAQQHMLQLTVWGIKQLQTRVLAIERYLQDQQLLGLWGCSGKVICTTAVPWNSTWSNKSQTDIWGNMTWMEWDREINNHTDIIYRLLEDAQNQQEKNEQDLLALDSWKNLWNWFDITKWLWYIKIFIMIVGGLIGLRIIFGVLPIVKRVRQGYSPLSFQTLIPNSRGPDRLGRIEEEGGEQDKDRSIRLVSGFLALAWDDLRSLCLFSYHQLKTFILIVARA
"""
SEQUENCES = [line.strip() for line in SEQUENCES_TEXT.splitlines() if line.strip()]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def find_pid_by_port(port):
    for conn in psutil.net_connections(kind="inet"):
        if conn.status == psutil.CONN_LISTEN and conn.laddr.port == port:
            return conn.pid
    return None


def list_backend_processes(pid):
    try:
        root = psutil.Process(pid)
        return [root] + root.children(recursive=True)
    except psutil.Error:
        return []


def backend_cpu_seconds(pid):
    """Backend PID + tüm child'lar için toplam CPU saniyesi (user + system)."""
    total = 0.0
    for proc in list_backend_processes(pid):
        try:
            times = proc.cpu_times()
            total += times.user + times.system
        except psutil.Error:
            pass
    return total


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


# ---------------------------------------------------------------------------
# GPU monitor
# ---------------------------------------------------------------------------

class BackendGpuMemoryMonitor:
    """Backend GPU'su için nvidia-smi memory.used örnekler."""

    def __init__(self, pid):
        self.pid = pid
        self.samples = []  # list of (sequence_index, gpu_memory_gb)
        self.stop_event = threading.Event()
        self.seq_index = None
        self.last_gpu_uuid = None
        self.active_gpu_uuid = None

    def start_sequence(self, idx):
        self.active_gpu_uuid = self._backend_gpu_uuid(self._backend_pids())
        self.seq_index = idx
        self.sample_once()

    def finish_sequence(self):
        self.sample_once()
        self.seq_index = None
        self.active_gpu_uuid = None

    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.thread.join(timeout=5)

    def _backend_pids(self):
        return {p.pid for p in list_backend_processes(self.pid)}

    def _backend_gpu_uuid(self, pids):
        out = run_nvidia_smi([
            "--query-compute-apps=pid,gpu_uuid,used_memory",
            "--format=csv,noheader,nounits",
        ])
        best_uuid = None
        best_mib = -1.0
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 3:
                continue
            try:
                pid = int(parts[0])
                mib = float(parts[2])
            except ValueError:
                continue
            if pid not in pids:
                continue
            if mib > best_mib:
                best_uuid = parts[1]
                best_mib = mib

        if best_uuid:
            self.last_gpu_uuid = best_uuid
        return self.last_gpu_uuid

    def _gpu_memory_gb(self, gpu_uuid):
        if not gpu_uuid:
            return None

        out = run_nvidia_smi([
            "--query-gpu=uuid,memory.used",
            "--format=csv,noheader,nounits",
        ])
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 2 or parts[0] != gpu_uuid:
                continue
            try:
                return float(parts[1]) / 1024.0
            except ValueError:
                return None
        return None

    def _sample(self):
        if self.seq_index is None:
            return
        gpu_memory_gb = self.current_memory_gb()
        if gpu_memory_gb is None:
            return
        self.samples.append((self.seq_index, gpu_memory_gb))

    def sample_once(self):
        self._sample()

    def current_memory_gb(self):
        gpu_uuid = self.active_gpu_uuid or self._backend_gpu_uuid(self._backend_pids())
        return self._gpu_memory_gb(gpu_uuid) if gpu_uuid else None

    def _run(self):
        while not self.stop_event.is_set():
            self._sample()
            time.sleep(MONITOR_INTERVAL)

    def summary_for(self, seq_index):
        rows = [row for row in self.samples if row[0] == seq_index]
        if not rows:
            return {"gpu_memory_gb": 0.0}
        return {"gpu_memory_gb": max(row[1] for row in rows)}


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

def call_vector_search(sequence):
    response = requests.post(API_URL, json={"sequence": sequence}, timeout=600)
    response.raise_for_status()
    return response.json()


# ---------------------------------------------------------------------------
# Excel output
# ---------------------------------------------------------------------------

def write_xlsx(path, rows):
    headers = [
        "Query No",
        "Sequence Length (aa)",
        "Total Time (s)",
        "Embedding Time (s)",
        "Search Time (s)",
        "CPU Time (s)",
        "CPU Core Equivalent",
        "GPU Memory Used (GB)",
    ]

    wb = Workbook()
    ws = wb.active
    ws.title = "Vector Search Monitoring"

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
        cell.alignment = center
        cell.border = border
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for i, row in enumerate(rows, start=2):
        values = [
            row["seq_no"],
            row["seq_len"],
            row["total_time"],
            row["embedding_time"],
            row["search_time"],
            row["cpu_time"],
            row["core_eq"],
            row["gpu_memory_gb"],
        ]
        for col, v in enumerate(values, start=1):
            cell = ws.cell(row=i, column=col, value=v)
            cell.alignment = center
            cell.border = border
            if col == 3:  # total_time
                cell.number_format = "0.000"
            elif col == 4:  # embedding_time
                cell.number_format = "0.0000"
            elif col == 5:  # search_time
                cell.number_format = "0.0000"
            elif col == 6:  # cpu time
                cell.number_format = "0.000"
            elif col == 7:  # core eq
                cell.number_format = "0.00"
            elif col == 8:  # gpu memory
                cell.number_format = "0.00"

    # Ortalama satırı
    if rows:
        avg_row = {
            "seq_no": "Average",
            "seq_len": round(sum(r["seq_len"] for r in rows) / len(rows)),
            "total_time": sum(r["total_time"] for r in rows) / len(rows),
            "embedding_time": sum(r["embedding_time"] for r in rows) / len(rows),
            "search_time": sum(r["search_time"] for r in rows) / len(rows),
            "cpu_time": sum(r["cpu_time"] for r in rows) / len(rows),
            "core_eq": sum(r["core_eq"] for r in rows) / len(rows),
            "gpu_memory_gb": sum(r["gpu_memory_gb"] for r in rows) / len(rows),
        }
        last = len(rows) + 2
        values = [
            avg_row["seq_no"],
            avg_row["seq_len"],
            avg_row["total_time"],
            avg_row["embedding_time"],
            avg_row["search_time"],
            avg_row["cpu_time"],
            avg_row["core_eq"],
            avg_row["gpu_memory_gb"],
        ]
        for col, v in enumerate(values, start=1):
            cell = ws.cell(row=last, column=col, value=v)
            cell.fill = avg_fill
            cell.font = avg_font
            cell.alignment = center
            cell.border = border
            if col == 3:
                cell.number_format = "0.000"
            elif col == 4:
                cell.number_format = "0.0000"
            elif col == 5:
                cell.number_format = "0.0000"
            elif col == 6:
                cell.number_format = "0.000"
            elif col == 7:
                cell.number_format = "0.00"
            elif col == 8:
                cell.number_format = "0.00"

    widths = [12, 14, 16, 22, 18, 16, 18, 22]
    for col, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = w

    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "A2"

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    wb.save(path)


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def run_test(args):
    os.makedirs(args.output_dir, exist_ok=True)

    server_pid = args.server_pid or find_pid_by_port(args.server_port)
    if not server_pid:
        raise RuntimeError("Backend PID bulunamadı. --server-pid veya --server-port verin.")

    print(f"[INFO] Backend PID: {server_pid}")
    print(f"[INFO] Sekans sayısı: {len(SEQUENCES)}")
    print(f"[INFO] Monitor interval: {MONITOR_INTERVAL}s, sekanslar arası bekleme: {args.sleep_between}s")

    monitor = BackendGpuMemoryMonitor(server_pid)
    monitor.start()

    rows = []
    try:
        for idx, sequence in enumerate(SEQUENCES, start=1):
            seq_len = len(sequence)
            monitor.start_sequence(idx)

            print(f"[INFO] Sekans {idx}/{len(SEQUENCES)} (uzunluk={seq_len})")

            wall_start = time.time()
            cpu_start = backend_cpu_seconds(server_pid)

            try:
                data = call_vector_search(sequence)
            except Exception as exc:
                monitor.finish_sequence()
                print(f"[ERROR] Sekans {idx} hata: {exc}")
                continue

            total_time = time.time() - wall_start
            backend_cpu_time = backend_cpu_seconds(server_pid) - cpu_start
            core_eq = backend_cpu_time / total_time if total_time > 0 else 0.0
            embedding_time = float(data.get("embedding_time") or 0.0)
            search_time = float(data.get("search_time") or 0.0)
            monitor.finish_sequence()
            gpu_summary = monitor.summary_for(idx)

            rows.append({
                "seq_no": idx,
                "seq_len": seq_len,
                "total_time": total_time,
                "embedding_time": embedding_time,
                "search_time": search_time,
                "cpu_time": backend_cpu_time,
                "core_eq": core_eq,
                "gpu_memory_gb": gpu_summary["gpu_memory_gb"],
            })

            print(
                f"        toplam={total_time:.3f}s, "
                f"embedding={embedding_time:.3f}s, "
                f"search={search_time:.3f}s, "
                f"cpu={backend_cpu_time:.3f}s, "
                f"core={core_eq:.2f}, "
                f"gpu_mem={gpu_summary['gpu_memory_gb']:.2f} GB"
            )

            # Incremental kayıt — uzun koşuda erken çıkışta da veri korunsun.
            write_xlsx(os.path.join(args.output_dir, OUTPUT_XLSX), rows)

            time.sleep(args.sleep_between)
    finally:
        monitor.stop()

    out_path = os.path.join(args.output_dir, OUTPUT_XLSX)
    write_xlsx(out_path, rows)
    print(f"[INFO] Tablo yazıldı: {os.path.abspath(out_path)}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server-port", type=int, default=8000)
    parser.add_argument("--server-pid", type=int)
    parser.add_argument("--sleep-between", type=float, default=SLEEP_BETWEEN_CALLS)
    parser.add_argument("--output-dir", default=OUTPUT_DIR)
    args = parser.parse_args()
    run_test(args)


if __name__ == "__main__":
    main()
