"""
scan.py: the scan of a WDC schema.org release (Section 3.1, "Construction"): stream every class-specific N-Quads part and
classify every literal of every schema.org property whose range includes Date, DateTime or Time (data/date_properties.txt,
78 properties) on any subject type. The paper's scan_nquads_full.py, unchanged in what it reads and writes; the release,
the known forms and the cap are arguments instead of constants.

Per part <Class>/part_<n> it writes, under OUT:
    counts/<Class>__part_<n>.json   lines, pages, per (property, subject type): canonical (and its precision) /
                                    noncanonical / empty ...; known_forms {"<sk_id>|<property>": n}; new_forms {form: n}
    occ/<Class>__part_<n>.tsv.gz    value property subj_hash page_key site lang part row_iso subj_type: the rows of the
                                    non-canonical values whose form is NOT known, at most CAP rows per form and part

A known form (the extraction harvest's 109,488 forms for 2024-12, purity/skeletons.jsonl) only increments a
(form, property) counter: its strings come from the extraction. With no known forms (a new release), every non-canonical
form keeps up to CAP exemplar rows per part, and its records are counted in full either way.

Digit-masked form = the value with real line breaks/tabs re-escaped as in the extraction (literal \\n), padding trimmed
(whitespace incl. Unicode spaces, literal \\n \\r \\t), ASCII digits -> 9.

The WDC server allows a single connection (it answers 429 even to a HEAD while a download runs): one downloader thread
fills OUT/buffer, bounded to WORKERS + 3 parts and MIN_FREE_GB of free disk, and WORKERS processes parse the local copies
and delete them. A part with a counts file is done; a failed part is retried in the next pass.
"""
import gzip
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.request
import zlib
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

from messy_datetimes.rebuild.dtlex import canonical_date_part, canonical_precision, classify

HERE = Path(__file__).resolve().parent
BASE = "https://data.dws.informatik.uni-mannheim.de/structureddata/{release}/quads/classspecific"
VOCAB = HERE / "data" / "date_properties.txt"
RDF_TYPE = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
NEW_CAP = 20
_PAD = re.compile(r"^([\s  -​ 　﻿]|\\[nrt])+|([\s  -​ 　﻿]|\\[nrt])+$")
_DIG = re.compile(r"[0-9]")
_REESC = str.maketrans({"\n": "\\n", "\t": "\\t", "\r": "\\r"})
ESC = str.maketrans({"\\": "\\\\", "\t": "\\t", "\n": "\\n", "\r": "\\r"})
_KNOWN = {}                                       # known-forms file -> {form: sk_id}, per process


def form_of(v: str) -> str:
    """the digit-masked form of a value, as purity/make_skeletons.py builds it from the extraction strings"""
    return _DIG.sub("9", _PAD.sub("", v.translate(_REESC)))


def h64(s: str) -> str:
    return hashlib.blake2b(s.encode("utf-8", "surrogatepass"), digest_size=8).hexdigest()


def unescape_literal(obj: str):
    """(value, lang) of an N-Quads literal "..."@lang or "..."^^<dt>"""
    end = obj.rfind('"')
    body = obj[1:end]
    tail = obj[end + 1:]
    lang = tail[1:] if tail.startswith("@") else ""
    if "\\" not in body:
        return body, lang
    out = []
    i, n = 0, len(body)
    while i < n:
        c = body[i]
        if c == "\\" and i + 1 < n:
            d = body[i + 1]
            if d == "u" and i + 5 < n:
                try:
                    out.append(chr(int(body[i + 2:i + 6], 16)))
                    i += 6
                    continue
                except ValueError:
                    pass
            elif d == "U" and i + 9 < n:
                try:
                    out.append(chr(int(body[i + 2:i + 10], 16)))
                    i += 10
                    continue
                except ValueError:
                    pass
            out.append({"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\",
                        "b": "\b", "f": "\f", "'": "'"}.get(d, "\\" + d))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out), lang


def local(iri: str) -> str:
    iri = iri.strip("<>")
    return iri[max(iri.rfind("/"), iri.rfind("#")) + 1:]


def iter_lines(url: str):
    """decompressed lines of a remote .gz, streamed with curl; a local path is read directly"""
    if url.startswith("/"):
        with gzip.open(url, "rt", encoding="utf-8", errors="surrogateescape") as fi:
            for line in fi:
                yield line.rstrip("\n")
        return
    p = subprocess.Popen(["curl", "-sS", "--fail", "-m", "3600", url], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    rest = b""
    while True:
        chunk = p.stdout.read(1 << 20)
        if not chunk:
            break
        data = rest + d.decompress(chunk)
        while d.unused_data:          # a multi-member gzip
            u = d.unused_data
            d = zlib.decompressobj(16 + zlib.MAX_WBITS)
            data += d.decompress(u)
        lines = data.split(b"\n")
        rest = lines.pop()
        for ln in lines:
            yield ln.decode("utf-8", "replace")
    if rest:
        yield rest.decode("utf-8", "replace")
    p.wait()
    if p.returncode != 0:
        raise RuntimeError(f"curl exit {p.returncode} for {url}")


def known_forms(path: str) -> dict:
    """{form: sk_id} of a known-forms file (JSONL with skeleton and sk_id, gzipped or not); {} for none"""
    if not path:
        return {}
    if path not in _KNOWN:
        opener = gzip.open if str(path).endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8") as f:
            _KNOWN[path] = {r["skeleton"]: r["sk_id"] for r in map(json.loads, f)}
    return _KNOWN[path]


def scan_part(job):
    """
    :param job: (spec "Class:part", out dir, config {"base", "known", "cap"})
    :return: (tag, message); writes the part's counts and occ files
    """
    spec, out, cfg = job
    cls, part = spec.split(":")
    out = Path(out)
    tag = f"{cls}__part_{part}"
    cpath = out / "counts" / f"{tag}.json"
    if cpath.exists():
        return tag, "skip"
    props = set(VOCAB.read_text().split())
    known = known_forms(cfg["known"])
    cap = cfg["cap"]
    known_counts = Counter()      # (sk_id, property) -> occurrences of a known form
    new_counts = Counter()        # form -> occurrences of a new form (all, beyond the cap too)
    t0 = time.time()
    counts = Counter()
    stats = Counter()
    otmp = out / "occ" / f"{tag}.tsv.gz.tmp"
    url = f"{cfg['base']}/{cls}/part_{part}.gz"
    local_copy = (out / "buffer" / f"{tag}.gz").resolve()
    if local_copy.exists():          # downloaded by the downloader thread; absolute, so read locally
        url = str(local_copy)

    with gzip.open(otmp, "wt", encoding="utf-8", compresslevel=3) as fo:
        cur_graph = None
        types = defaultdict(set)          # subject -> type local names (this page)
        vals = defaultdict(list)          # subject -> [(prop, value, lang)]

        def flush(graph):
            if not vals:
                return
            base = graph.strip("<>")
            site = base.split("://", 1)[1].split("/", 1)[0].lower() if "://" in base else ""
            page = "u:" + h64(base.split("#", 1)[0])
            for subj, lst in vals.items():
                st = "|".join(sorted(types.get(subj, ()))) or "?"
                ks = [classify(v) for _, v, _ in lst]
                isos = None
                for (prop, v, lang), k in zip(lst, ks):
                    counts[(prop, st, k)] += 1
                    if k == "canonical":
                        counts[(prop, st, "canonical_" + canonical_precision(v))] += 1
                    elif k == "noncanonical":
                        fid = known.get(form_of(v))
                        if fid is not None:
                            known_counts[(fid, prop)] += 1
                            continue
                        f = form_of(v)
                        new_counts[f] += 1
                        if new_counts[f] > cap:
                            continue
                        if isos is None:
                            isos = ",".join(sorted({canonical_date_part(x) for (_, x, _), kk in zip(lst, ks)
                                                    if kk == "canonical" and canonical_date_part(x)}))
                        fo.write(f"{v.translate(ESC)}\t{prop}\t{h64(subj)}\t{page}\t{site}\t{lang}\t"
                                 f"{cls}/part_{part}\t{isos}\t{st}\n")

        for line in iter_lines(url):
            stats["lines"] += 1
            if not line or line[0] == "#":
                continue
            try:
                body = line.rstrip()
                if body.endswith("."):
                    body = body[:-1].rstrip()
                head, graph = body.rsplit(" ", 1)
                subj, pred, obj = head.split(" ", 2)
                obj = obj.rstrip()
            except ValueError:
                stats["lines_unparsed"] += 1
                continue
            if graph != cur_graph:
                if cur_graph is not None:
                    flush(cur_graph)
                types.clear()
                vals.clear()
                cur_graph = graph
                stats["pages"] += 1
            if pred == RDF_TYPE:
                types[subj].add(local(obj))
                continue
            p = local(pred)
            if p not in props:
                continue
            if not obj.startswith('"'):
                stats["date_prop_non_literal"] += 1
                continue
            v, lang = unescape_literal(obj)
            vals[subj].append((p, v, lang))
        if cur_graph is not None:
            flush(cur_graph)

    os.replace(otmp, out / "occ" / f"{tag}.tsv.gz")
    res = {"class": cls, "part": part, "url": url, "seconds": round(time.time() - t0, 1),
           "stats": dict(stats), "props": {}}
    for (prop, st, k), n in counts.items():
        res["props"].setdefault(prop, {}).setdefault(st, {})[k] = n
    res["known_forms"] = {f"{fid}|{prop}": n for (fid, prop), n in known_counts.items()}
    res["new_forms"] = dict(new_counts)
    tmp = cpath.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(res))
    os.replace(tmp, cpath)
    return tag, f"{res['seconds']}s lines={stats['lines']:,} pages={stats['pages']:,}"


def _parse_local(job):
    """parse one downloaded part, then delete the local copy; on failure too (a truncated copy fails again), so the
    next pass downloads it afresh"""
    spec, out, _ = job
    cls, part = spec.split(":")
    try:
        r = scan_part(job)
    except Exception as e:
        r = spec, "FAIL " + repr(e)
    (Path(out) / "buffer" / f"{cls}__part_{part}.gz").unlink(missing_ok=True)
    return r


def tag_of(spec: str) -> str:
    return "{}__part_{}".format(*spec.split(":"))


def one_pass(out: Path, workers: int, specs: list, cfg: dict, min_free_gb: int = 40, log=print) -> int:
    """
    one pass of the scan: a single downloader thread fills out/buffer, `workers` processes parse the local copies

    :return: the number of parts still without a counts file
    """
    for d in ("counts", "occ", "buffer"):
        (out / d).mkdir(parents=True, exist_ok=True)
    for pattern in ("occ/*.tmp", "buffer/*.part", "counts/*.json.tmp"):
        for p in out.glob(pattern):
            p.unlink()
    todo = [s for s in specs if not (out / "counts" / f"{tag_of(s)}.json").exists()]
    buffered = {p.name[:-3] for p in (out / "buffer").glob("*.gz")}
    todo.sort(key=lambda s: tag_of(s) not in buffered)          # stable: buffered parts first, then the given order
    log(time.strftime("%H:%M:%S"), f"{len(todo)} parts to scan ({len(specs) - len(todo)} done, "
        f"{sum(tag_of(s) in buffered for s in todo)} already downloaded)")
    ready = queue.Queue()
    bound, min_free = workers + 3, min_free_gb << 30

    def downloader():
        for spec in todo:
            cls, part = spec.split(":")
            dst = out / "buffer" / f"{tag_of(spec)}.gz"
            if not dst.exists():
                while (sum(1 for _ in (out / "buffer").glob("*.gz")) >= bound
                       or shutil.disk_usage(out).free < min_free):
                    time.sleep(10)
                for attempt in range(10):
                    tmp = dst.with_suffix(".gz.part")
                    r = subprocess.run(["curl", "-sS", "--fail", "-m", "3600", "-o", str(tmp),
                                        f"{cfg['base']}/{cls}/part_{part}.gz"])
                    if r.returncode == 0:
                        os.replace(tmp, dst)
                        break
                    tmp.unlink(missing_ok=True)
                    time.sleep(min(600, 30 * 2 ** attempt))
                else:
                    log(time.strftime("%H:%M:%S"), spec, "DOWNLOAD FAIL")
                    continue
                time.sleep(1)
            ready.put(spec)
        for _ in range(workers):
            ready.put(None)

    def jobs():
        done_markers = 0
        while done_markers < workers:
            spec = ready.get()
            if spec is None:
                done_markers += 1
                continue
            yield spec, str(out), cfg

    # the workers fork before the downloader starts: a worker forked while the downloader spawns curl would inherit
    # the spawn's error pipe and hang the downloader (the paper's scan started the thread first and raced)
    with Pool(workers) as pool:
        threading.Thread(target=downloader, daemon=True).start()
        for tag, msg in pool.imap_unordered(_parse_local, jobs()):
            log(time.strftime("%H:%M:%S"), tag, msg)
    return sum(not (out / "counts" / f"{tag_of(s)}.json").exists() for s in specs)


def list_parts(release: str, classes=None) -> list:
    """
    :param release: a WDC release (2024-12, ...)
    :param classes: the class names to keep, None for all
    :return: ["Class:part", ...]: the shipped list for 2024-12, else read from the server's directory listings
    """
    shipped = HERE / "data" / f"parts_{release}.txt"
    if shipped.exists():
        specs = [s.strip() for s in shipped.read_text().splitlines() if s.strip()]
    else:
        base = BASE.format(release=release)
        index = urllib.request.urlopen(base + "/", timeout=60).read().decode()
        specs = []
        for cls in re.findall(r'href="([A-Za-z]+)/"', index):
            if classes and cls not in classes:
                continue
            time.sleep(2)                                    # the server rate-limits rapid requests
            page = urllib.request.urlopen(f"{base}/{cls}/", timeout=60).read().decode()
            parts = sorted(int(n) for n in re.findall(r'href="part_(\d+)\.gz"', page))
            specs += [f"{cls}:{n}" for n in parts]
    return [s for s in specs if not classes or s.split(":")[0] in classes]
