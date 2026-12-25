#!/usr/bin/env python3
"""Gets a paper ready for the team, once: source, pages, mechanical checks, areas.

    python3 kit/tools/prepare.py --arxiv 2610.00980 [--code owner/name] [--venue "ICLR 2027"]
    python3 kit/tools/prepare.py --github owner/name [--ref main] [--main paper/main.tex]
    python3 kit/tools/prepare.py --inputs          # the files the authors attached, in inputs/

An attached file named `supplementary-…` is what the authors submit beside the paper, whichever way
the paper itself came: it goes to supplementary/. `--focus correctness,writing` leaves out the areas
that only serve what was not asked for.

Every seat may run the same command: the first one does the work and the others wait for it, then
all print the same summary. Needs python3 and git. A TeX engine (Tectonic) and two PDF libraries
are fetched into .tools/; whatever cannot be fetched is said in the summary and skipped.

It writes: paper/ (the source, a git repository whose first commit is the paper as given),
paper.pdf (the PDF the authors compiled, or ours where they gave none), pages/ (one picture and one
text file a page), checks/ (one file a check, its summary first), areas.md, code/ with --code, and
supplementary/ (its archives unpacked, each PDF's pages beside it in <name>.pages/).
"""
import argparse, concurrent.futures, difflib, fcntl, gzip, hashlib, io, json, os, platform, re, shutil, subprocess, sys, tarfile, time, urllib.error, urllib.parse, urllib.request, zipfile
from pathlib import Path

ROOT = Path.cwd()
PAPER, PDF, PAGES, CHECKS, TOOLS = ROOT / "paper", ROOT / "paper.pdf", ROOT / "pages", ROOT / "checks", ROOT / ".tools"
LOCK, DONE = ROOT / ".preparing", ROOT / "checks" / "summary.md"
AGENT = {"User-Agent": "paper-review-swarm/1 (+https://github.com/systemind-team/paper-review-swarm)"}
SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")
ARXIV = re.compile(r"^(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?$")
LIMIT = 300 * 1024 * 1024
EXTRA, BESIDE = ROOT / "supplementary", "supplementary-"
FOCI = ("impact", "correctness", "writing")
TECTONIC = "0.15.0"
UV = "0.9.18"


def get(url, seconds=60, limit=LIMIT):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=seconds) as answer:
        body = answer.read(limit + 1)
    if len(body) > limit:
        raise ValueError("too large")
    return body


def run(*command, cwd=None, seconds=300, env=None):
    try:
        done = subprocess.run([str(part) for part in command], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=seconds, env=env)
        return done.returncode, done.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, str(error)


def write(name, lines):
    (CHECKS / name).write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def read(path):
    return path.read_text(encoding="utf-8", errors="replace")


# ---- the source ------------------------------------------------------------------------------

def unpack(data, into):
    """An archive's regular files, each inside `into` whatever its name says. A lone .tex, gzipped or not, is main.tex."""
    into.mkdir(parents=True, exist_ok=True)
    root, total = into.resolve(), 0

    def put(name, body):
        nonlocal total
        parts = [part for part in name.replace("\\", "/").split("/") if part not in ("", ".")]
        if not parts or ".." in parts or ".git" in parts or "__MACOSX" in parts:
            return
        total += len(body)
        if total > LIMIT:
            raise ValueError("the archive holds more than 300 MB")
        target = root.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)

    if data[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > LIMIT:
                raise ValueError("the archive holds more than 300 MB")
            for entry in archive.infolist():
                if not entry.is_dir():
                    put(entry.filename, archive.read(entry))
        return
    try:
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for entry in archive:
                if entry.isfile() and entry.size <= LIMIT:
                    put(entry.name, archive.extractfile(entry).read())
        return
    except tarfile.TarError:
        pass
    if data[:2] == b"\x1f\x8b":
        data = gzip.GzipFile(fileobj=io.BytesIO(data)).read(LIMIT + 1)
    if data[:5] == b"%PDF-":
        (root / "paper-as-given.pdf").write_bytes(data)
    else:
        put("main.tex", data)


def from_arxiv(name):
    if not ARXIV.match(name):
        raise SystemExit("--arxiv takes an arXiv id, like 2610.00980")
    PDF.write_bytes(get(f"https://arxiv.org/pdf/{name}"))
    try:
        source = get(f"https://arxiv.org/e-print/{name}")
    except Exception as error:
        return f"arXiv gave no source ({error}): only the PDF is here."
    if source[:5] == b"%PDF-":
        return "arXiv has no LaTeX source for this paper: only the PDF is here."
    unpack(source, PAPER)
    return None


def clone(slug, into, ref=None):
    """The repository at a branch, tag or commit. A link to a folder of it, `tree/main/paper`, names both, and the folder is returned."""
    if not SLUG.match(slug):
        raise SystemExit(f"{slug} is not owner/name")
    if not into.exists():
        code, said = run("git", "clone", "--quiet", *([] if ref else ["--depth", "1"]), f"https://github.com/{slug}", into, seconds=600)
        if code:
            raise SystemExit(f"could not clone {slug}: {said[-300:]}")
    parts = ref.split("/") if ref else []
    for most in range(len(parts), 0, -1):
        if run("git", "-C", into, "checkout", "--quiet", "/".join(parts[:most]), "--")[0] == 0:
            return "/".join(parts[most:])
    if parts:
        raise SystemExit(f"{slug} has no {ref}")
    return ""


def from_github(slug, ref):
    # A private repository is already in repo/, on its default branch: the worker put it there.
    folder = clone(slug, ROOT / "repo", ref)
    shutil.copytree(ROOT / "repo", PAPER, ignore=shutil.ignore_patterns(".git"), dirs_exist_ok=True, symlinks=True)
    return folder


def attached():
    """What the authors attached, by name: the paper's files, and those beside it. A large file arrives in parts, `name.001`, `name.002`, …"""
    given, parts = {}, {}
    for path in sorted((ROOT / "inputs").glob("*")):
        part = re.match(r"^(.+)\.(\d{3})$", path.name)
        if part:
            parts.setdefault(part[1], []).append((int(part[2]), path))
        elif path.is_file():
            given[path.name] = path.read_bytes()
    for name, held in parts.items():
        given[name] = b"".join(path.read_bytes() for _, path in sorted(held))
    return {name: data for name, data in given.items() if not name.startswith(BESIDE)}, {name[len(BESIDE):] or name: data for name, data in given.items() if name.startswith(BESIDE)}


def supplement(given):
    """What the authors submit beside the paper: an archive unpacked into a folder of its name, any other file as it is. Returns what could not be read."""
    notes = []
    for name, data in given.items():
        EXTRA.mkdir(exist_ok=True)
        stem = re.sub(r"(?i)\.(?:zip|tgz|tar|tar\.gz)$", "", name)
        if stem == name:
            (EXTRA / name).write_bytes(data)
            continue
        try:
            unpack(data, EXTRA / stem)
        except Exception as error:
            # The paper is reviewed without it.
            notes.append(f"supplementary/{name} could not be unpacked: {str(error)[:200]}")
    return notes


def from_inputs(given):
    if not given:
        raise SystemExit("inputs/ holds no paper")
    for name, data in given.items():
        if data[:5] == b"%PDF-":
            PDF.write_bytes(data)
        elif name.lower().endswith((".zip", ".tar", ".gz", ".tgz")) or data[:4] == b"PK\x03\x04":
            unpack(data, PAPER)
        else:
            PAPER.mkdir(exist_ok=True)
            (PAPER / name).write_bytes(data)


def head():
    """The commit of the paper's repository that is read, where it came from one."""
    code, said = run("git", "-C", ROOT / "repo", "rev-parse", "HEAD") if (ROOT / "repo" / ".git").exists() else (1, "")
    return said.strip() if code == 0 and re.fullmatch(r"[0-9a-f]{40}", said.strip()) else None


def flatten_single_folder():
    """An archive of one folder is that folder."""
    held = [path for path in PAPER.iterdir()] if PAPER.exists() else []
    if len(held) == 1 and held[0].is_dir():
        inner = PAPER.with_name("paper-inner")
        held[0].rename(inner)
        PAPER.rmdir()
        inner.rename(PAPER)


COMMENT = re.compile(r"(?<!\\)%.*")
INPUT = re.compile(r"\\(?:input|include|subfile)\s*\{([^}]+)\}|\\(?:sub)?import\*?\s*\{([^}]*)\}\s*\{([^}]+)\}")


def tex_tree(main):
    """The files main.tex reads, in reading order."""
    seen = []

    def visit(path, base):
        if path in seen or not path.is_file():
            return
        seen.append(path)
        for match in INPUT.finditer(COMMENT.sub("", read(path))):
            name = (match[1] or os.path.join(match[2] or "", match[3] or "")).strip()
            for folder in (base, path.parent):
                for candidate in (folder / name, folder / f"{name}.tex"):
                    if candidate.is_file() and PAPER.resolve() in candidate.resolve().parents:
                        visit(candidate, base)
                        break
    visit(main, main.parent)
    return seen


def find_main(named, folder=""):
    if named:
        main = PAPER / named
        if not main.is_file():
            raise SystemExit(f"{named} is not in the source")
        return main
    mains = [path for path in PAPER.rglob("*.tex") if re.search(r"^[^%\n]*\\document(?:class|style)", read(path), re.M) and "\\begin{document}" in read(path)]
    # Where the link named a folder, the paper is in it.
    mains = [path for path in mains if PAPER / folder in path.parents] or mains
    # The paper is the main file that reads the most text; a rebuttal, a poster or a template reads less.
    return max(mains, key=lambda path: (sum(len(read(each)) for each in tex_tree(path)), path.name == "main.tex"), default=None)


# ---- tools -----------------------------------------------------------------------------------

def fetch_tool(name, url, inside):
    target = TOOLS / name
    if target.exists():
        return target
    found = shutil.which(name)
    if found:
        return Path(found)
    TOOLS.mkdir(exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(get(url, 180))) as archive:
        entry = next(each for each in archive if each.isfile() and Path(each.name).name == inside)
        target.write_bytes(archive.extractfile(entry).read())
    target.chmod(0o755)
    return target


def triple():
    machine = "aarch64" if platform.machine() in ("arm64", "aarch64") else "x86_64"
    return f"{machine}-apple-darwin" if sys.platform == "darwin" else f"{machine}-unknown-linux-musl"


def tectonic():
    return fetch_tool("tectonic", f"https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%40{TECTONIC}/tectonic-{TECTONIC}-{triple()}.tar.gz", "tectonic")


def pdf_python():
    """A python with pdfplumber and pypdfium2, which this file runs again under for the PDF checks."""
    python = TOOLS / "venv" / "bin" / "python"
    if python.exists():
        return python
    uv = fetch_tool("uv", f"https://github.com/astral-sh/uv/releases/download/{UV}/uv-{triple()}.tar.gz", "uv")
    for command in ((uv, "venv", "--quiet", "--python", sys.executable, TOOLS / "venv"), (uv, "pip", "install", "--quiet", "--python", python, "pdfplumber==0.11.8", "pypdfium2==5.1.0", "pillow")):
        code, said = run(*command, seconds=300)
        if code:
            raise RuntimeError(said[-300:])
    return python


# ---- checks ----------------------------------------------------------------------------------

def build(main):
    """Our own compile: for the log, and to know whether a patch still compiles. Never the page truth when the authors gave a PDF."""
    out = ROOT / "build"
    out.mkdir(exist_ok=True)
    code, said = run(tectonic(), "-X", "compile", "--untrusted", "--keep-logs", "--outdir", out, main, cwd=main.parent, seconds=420)
    log = out / f"{main.stem}.log"
    text = read(log) if log.exists() else said
    flat = text.replace("\n", "") if log.exists() else text
    missing = sorted(set(re.findall(r"(?:Reference|Citation) [`']([^']{1,120})' on page \d+ undefined", flat)))
    twice = sorted(set(re.findall(r"Label [`']([^']{1,120})' multiply defined", flat)))
    wide = [(float(match[1]), match[2]) for match in re.finditer(r"Overfull \\hbox \(([\d.]+)pt too wide\)[^\n]*?(lines? [\d-]+|$)", text, re.M) if float(match[1]) > 10]
    ok = (out / f"{main.stem}.pdf").exists() and code == 0
    lines = [f"Compiles here (Tectonic {TECTONIC}): {'yes' if ok else 'no'}. {len(missing)} undefined references or citations, {len(twice)} labels defined twice, {len(wide)} lines more than 10 pt too wide.", ""]
    if not ok:
        lines += ["It did not compile here. That is about our TeX, not a finding about the paper, unless the log shows an error the authors' own compile must hit too.", "", "```", said[-2500:], "```", ""]
    lines += ["Our engine sets lines a little differently from the authors': look at a wide line in the authors' PDF before raising it.", ""]
    lines += [f"- undefined: {name}" for name in missing] + [f"- defined twice: {name}" for name in twice] + [f"- {points:g} pt too wide, {where or 'place not given'}" for points, where in sorted(wide, reverse=True)[:40]]
    write("build.md", lines)
    return ok


LEFTOVER = [
    (r"turn\d+(?:search|view|news|image|file)\d+|oaicite|contentReference\[|grok_card|utm_source=(?:chatgpt|openai|perplexity|claude)", "a chat tool's marker"),
    (r"\b(?:as an? (?:AI|large) language model|certainly[,!] here|here(?:'s| is) (?:a|the|your) (?:revised|rewritten|polished|improved) (?:version|paragraph|section|text)|I hope this helps|regenerate response|knowledge cutoff|let me know if you)", "a chatbot's words to its user"),
    (r"\[(?:insert|your|add|citation needed|author|year|placeholder)[^\]\n]{0,60}\]|\b(?:TODO|FIXME|XXX|TBD)\b|lorem ipsum", "a placeholder"),
    (r"(?m)^#{1,4} \w|\*\*[^*\n]{2,60}\*\*", "Markdown"),
]
# Words models reach for far more often than authors did before them, less those that are ordinary in this field (robust, leverage, comprehensive).
STOCK = re.compile(r"(?i)\b(delv(?:e|es|ing)|tapestry|testament|pivotal|cornerstone|intricate|intricacies|multifaceted|transformative|ever-evolving|evolving landscape|realm|meticulous(?:ly)?|seamless(?:ly)?|underscor(?:e|es|ing)|showcas(?:e|es|ing)|paramount|profound(?:ly)?|vibrant|holistic|groundbreaking|nuanced|garner(?:s|ed)?|indispensable|foster(?:s|ing)?|navigat(?:e|ing) the complexit(?:y|ies))\b")
HIDDEN = r"(?i)ignore (?:all |any )?(?:previous|prior|above) instructions|(?:give|write|provide) (?:a |only )?positive review|(?:LLM|AI|language model) reviewers?\b.{0,80}(?:should|must|please|recommend)|do not (?:highlight|mention) any (?:negative|weakness)"


def source_checks(files, main):
    rows, all_text = [], ""
    labels, refs, cites, floats = {}, set(), {}, []
    double = re.compile(r"(?i)\b([a-z]{2,})[ \t\n]+\1\b")
    for path in files:
        name, text = path.relative_to(ROOT).as_posix(), read(path)
        clean = "\n".join(COMMENT.sub("", line) for line in text.split("\n"))
        all_text += clean
        at = lambda index, inside: f"{name}:{inside.count(chr(10), 0, index) + 1}"
        for pattern, what in LEFTOVER:
            for match in re.finditer(pattern if pattern.startswith("(?m)") else f"(?i){pattern}" if "TODO" not in pattern else pattern, clean):
                rows.append(("leftovers", f"{at(match.start(), clean)} {what}: `{match[0][:80].strip()}`"))
        for match in re.finditer(HIDDEN, text):
            rows.append(("instructions to a reviewer or model", f"{at(match.start(), text)} `{match[0][:120]}`"))
        for match in re.finditer(r"[^\n]+(?:\n[^\n]+)*", clean):
            stock = sorted({each.lower() for each in STOCK.findall(match[0])})
            if len(stock) >= 3:
                rows.append(("a passage to read for ai-writing", f"{at(match.start(), clean)} {len(stock)} stock words in one paragraph: `{', '.join(stock)[:160]}`"))
        for match in double.finditer(clean):
            if match[1].lower() not in ("that", "had") and not match[1].isupper():
                rows.append(("a word twice", f"{at(match.start(), clean)} `{match[0]!r}`"))
        for match in re.finditer(r"\\label\s*\{([^}]+)\}", clean):
            labels.setdefault(match[1], at(match.start(), clean))
        for match in re.finditer(r"\\(?:[A-Za-z]*ref|hyperref)\*?\s*[\[{]([^}\]]+)[}\]]", clean):
            refs.update(part.strip() for part in match[1].split(","))
        for match in re.finditer(r"\\[A-Za-z]*cite[A-Za-z]*\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]+)\}", clean):
            for key in match[1].split(","):
                cites.setdefault(key.strip(), at(match.start(), clean))
        for match in re.finditer(r"\\begin\{((?:sub|wrap)?(?:figure|table|algorithm)\*?)\}(.*?)\\end\{\1\}", clean, re.S):
            caption = re.search(r"\\caption(?:of\{\w+\})?\s*(?:\[[^\]]*\])?\s*\{(.{0,160})", match[2], re.S)
            floats.append((match[1].rstrip("*"), at(match.start(), clean), re.findall(r"\\label\s*\{([^}]+)\}", match[2]), re.sub(r"\s+", " ", caption[1])[:120] if caption else "no caption"))
        for pattern, what in ((r"\\(?:section|subsection|paragraph)\*?\{\s*Acknowledge?ments?", "acknowledgments"), (r"https?://(?:www\.)?(?:github|gitlab|huggingface)\.(?:com|co)/[^\s}\\,]+", "a link to a repository"), (r"(?i)\b(?:our|we)\b[^.\n]{0,40}\b(?:previous|prior|earlier) work\b[^.\n]{0,40}\\cite", "a self-citation in the first person"), (r"[\w.+-]+@[\w-]+\.[\w.]+\w", "an email address")):
            for match in re.finditer(pattern, clean):
                rows.append(("anonymity (only where the venue reviews double-blind)", f"{at(match.start(), clean)} {what}: `{match[0][:100].strip()}`"))
    for kind, where, held, caption in floats:
        if held and not any(label in refs for label in held):
            rows.append(("a float the text never refers to", f"{where} {kind} `{held[0]}`: {caption}"))
    groups, repeats = {}, {}
    for group, row in rows:
        # The same thing many times over in one file is one lead: its first three places, and how many more.
        kind = (group, row.split(":", 1)[0], re.sub(r"`.*", "", row.split(" ", 1)[1]))
        repeats[kind] = repeats.get(kind, 0) + 1
        if repeats[kind] <= 3 or group.startswith(("a word", "a float")):
            groups.setdefault(group, []).append(row)
    for (group, name, what), times in repeats.items():
        if times > 3 and not group.startswith(("a word", "a float")):
            groups[group].append(f"{name}: {times - 3} more like it ({what.strip(': ')})")
    lines = [f"{len(files)} source files read from {main.relative_to(ROOT)}. Leads, not findings: " + (", ".join(f"{len(held)} {group}" for group, held in groups.items()) or "none") + ".", ""]
    for group, held in groups.items():
        lines += [f"## {group}", ""] + [f"- {row}" for row in held[:60]] + ([f"- … {len(held) - 60} more"] if len(held) > 60 else []) + [""]
    write("source.md", lines)
    return cites, floats


def norm(text):
    text = re.sub(r"\\[A-Za-z]+\s*|\\.", "", text)
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def bibliography(files, main):
    """key → (place, the entry's text), from the .bib files the paper names, or from its .bbl or thebibliography."""
    entries, text = {}, "".join(COMMENT.sub("", read(path)) for path in files)
    names = [name.strip() for group in re.findall(r"\\(?:bibliography|addbibresource)(?:\[[^\]]*\])?\s*\{([^}]+)\}", text) for name in group.split(",")]
    for name in names:
        path = main.parent / (name if name.endswith(".bib") else f"{name}.bib")
        if not path.is_file():
            continue
        body = read(path)
        for match in re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,(.*?)(?=\n\s*@\w+\s*\{|\Z)", body, re.S):
            if match[1].lower() not in ("string", "comment", "preamble"):
                entries[match[2]] = (f"{path.relative_to(ROOT)}:{body.count(chr(10), 0, match.start()) + 1}", match[3])
    if not entries:
        for path in [*PAPER.rglob("*.bbl"), *files]:
            body = read(path)
            for match in re.finditer(r"\\bibitem\s*(?:\[(?:[^\[\]]|\[[^\]]*\])*\])?\s*\{([^}]+)\}(.*?)(?=\\bibitem|\\end\{thebibliography\}|\Z)", body, re.S):
                entries.setdefault(match[1], (f"{path.relative_to(ROOT)}:{body.count(chr(10), 0, match.start()) + 1}", match[2]))
    return entries


CITED_ARXIV = re.compile(r"(?i)(?:arxiv[:\s./]*(?:abs/|preprint\s*arxiv:)?|eprint\s*=\s*[{\"])\s*(\d{4}\.\d{4,5})")


def polite(url, tries=3):
    """One question to a service, asked again where it says to slow down."""
    for left in range(tries - 1, -1, -1):
        try:
            return get(url, 25, 4_000_000)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            if not left or (isinstance(error, urllib.error.HTTPError) and error.code not in (429, 500, 502, 503)):
                raise
            time.sleep(5)


def arxiv_titles(entries):
    """arXiv's title and first authors' families for every arXiv id the entries name, asked in one question a hundred, as arXiv asks."""
    ids = sorted({match[1] for _, text in entries if (match := CITED_ARXIV.search(text))})
    titles = {}
    for start in range(0, len(ids), 100):
        try:
            page = polite(f"https://export.arxiv.org/api/query?max_results=100&id_list={','.join(ids[start:start + 100])}").decode("utf-8", "replace")
        except Exception:
            continue
        for entry in re.findall(r"<entry>(.*?)</entry>", page, re.S):
            named, title = re.search(r"/abs/(\d{4}\.\d{4,5})", entry), re.search(r"<title>(.*?)</title>", entry, re.S)
            if named and title:
                titles[named[1]] = (re.sub(r"\s+", " ", title[1]).strip(), [name.split()[-1] for name in re.findall(r"<name>\s*([^<]+?)\s*</name>", entry)][:3])
    return titles


def look_up(entry, titles):
    """What public records say of one entry: (verdict, detail). Only the entry's own words are sent."""
    text = entry[1]
    field = re.search(r"(?is)\btitle\s*=\s*[{\"](.+?)[}\"]\s*,?\s*(?:\n|$|\w+\s*=)", text)
    wanted = norm(field[1]) if field else norm(text)
    whole = norm(text)
    arxiv = CITED_ARXIV.search(text)
    seen = []

    def same(title):
        title = norm(title)
        return len(title) > 8 and (title in whole or (field is not None and difflib.SequenceMatcher(None, title, wanted).ratio() > 0.9))

    if arxiv and arxiv[1] in titles:
        title, authors = titles[arxiv[1]]
        if not same(title):
            return "differs", f"arXiv {arxiv[1]} is “{title[:140]}”"
        strange = [family for family in authors if norm(family) not in whole]
        return ("differs", f"arXiv {arxiv[1]} is by {', '.join(authors)} and more: the entry does not name {', '.join(strange)}") if strange else ("found", f"arXiv {arxiv[1]}")
    query = urllib.parse.quote((re.sub(r"[{}\\]", "", field[1]) if field else re.sub(r"\\[A-Za-z]+|[{}~]", " ", text)).replace("\n", " ")[:300])
    services = (("DBLP", f"https://dblp.org/search/publ/api?q={query}&format=json&h=3"), ("Crossref", f"https://api.crossref.org/works?query.bibliographic={query}&rows=3&select=title,author,issued,container-title,DOI"))
    silent, other = [f"arXiv {arxiv[1]}"] if arxiv else [], None
    for name, url in services if field else services[1:]:
        try:
            records = RECORDS[name](json.loads(polite(url, 2)))
        except Exception:
            silent.append(name)
            continue
        for title, authors, year, venue, doi in records:
            if same(title):
                strange = [family for family in authors[:3] if norm(family) not in whole]
                if strange:
                    # Two works may share a title: the authors' own is looked for in every record first.
                    other = other or f"{name}: same title, but by {', '.join(authors[:4])} ({year}, {venue}) {doi}"
                    continue
                return "found", f"{name}: {venue} {year} {doi}"
            if title:
                seen.append(title[:80])
    if other:
        return "differs", other
    # A service that did not answer says nothing about the entry.
    near = f"nearest: {'; '.join(seen[:2]) or 'nothing'}"
    return ("not asked", f"no answer from {', '.join(silent)}; {near}") if silent else ("not found", near)


def dblp(answer):
    for hit in answer["result"]["hits"].get("hit", []):
        info = hit["info"]
        people = (info.get("authors") or {}).get("author", [])
        names = [re.sub(r"\s+\d{4}$", "", person.get("text", "")) for person in (people if isinstance(people, list) else [people])]
        yield info.get("title", ""), [name.split()[-1] for name in names if name], info.get("year", ""), str(info.get("venue", "")), info.get("doi", "")


def crossref(answer):
    for item in answer["message"]["items"]:
        year = ((item.get("issued") or {}).get("date-parts") or [[""]])[0][0]
        yield (item.get("title") or [""])[0], [author["family"] for author in item.get("author", []) if author.get("family")], str(year), (item.get("container-title") or [""])[0], item.get("DOI", "")


RECORDS = {"DBLP": dblp, "Crossref": crossref}


def reference_checks(entries, cites):
    keys = [key for key in entries if key in cites or "*" in cites] or list(entries)
    missing = [key for key in cites if key not in entries and key != "*"]
    started, results = time.time(), {}
    titles = arxiv_titles([entries[key] for key in keys])
    pool = concurrent.futures.ThreadPoolExecutor(4)
    waiting = {pool.submit(look_up, entries[key], titles): key for key in keys[:250]}
    try:
        for done in concurrent.futures.as_completed(waiting, timeout=90):
            results[waiting[done]] = done.result() if not done.exception() else ("not asked", str(done.exception())[:80])
    except concurrent.futures.TimeoutError:
        pass
    pool.shutdown(wait=False, cancel_futures=True)
    count = lambda verdict: sum(1 for value in results.values() if value[0] == verdict)
    lines = [f"{len(keys)} cited entries; {count('found')} found with matching authors, {count('differs')} differ from a record, {count('not found')} not found, {len(keys) - len(results) + count('not asked')} not looked up ({time.time() - started:.0f} s). {len(missing) if entries else 0} citation keys with no entry.", "",
             "Not found, or not looked up, is a lead only: books, reports, web pages and new preprints are often in none of these services. Look the work up by hand before raising it.", ""]
    # Named one by one: an invented work is as likely among those no service answered for.
    results = {**{key: ("not asked", "no answer in time") for key in keys}, **results}
    lines += [f"- no entry for `{key}`, cited at {cites[key]}" for key in missing if entries]
    for verdict, said in (("differs", "differs"), ("not found", "not found"), ("not asked", "not looked up")):
        lines += [f"- {said}: `{key}` ({entries[key][0]}) {results[key][1]}" for key in keys if results[key][0] == verdict]
    write("references.md", lines)


def supplement_pages():
    """Runs under .tools/venv: each supplementary PDF's pages as pictures and text, beside it."""
    import pypdfium2
    left = 150
    for path in sorted(EXTRA.rglob("*.pdf"))[:10]:
        into = path.with_name(f"{path.name}.pages")
        try:
            document = pypdfium2.PdfDocument(str(path))
            into.mkdir(exist_ok=True)
            count = min(len(document), left)
            left -= count
            for index in range(count):
                document[index].render(scale=1.6).to_pil().save(into / f"p-{index + 1:02d}.png")
                (into / f"p-{index + 1:02d}.txt").write_text(document[index].get_textpage().get_text_bounded().replace("\r\n", "\n"), encoding="utf-8")
        except Exception as error:
            print(f"{path.relative_to(ROOT)}: {error}")


def pdf_checks():
    """Runs under .tools/venv: pages as pictures and text, and what the PDF itself says."""
    import pdfplumber, pypdfium2
    PAGES.mkdir(exist_ok=True)
    document = pypdfium2.PdfDocument(str(PDF))
    for index in range(min(len(document), 150)):
        document[index].render(scale=1.6).to_pil().save(PAGES / f"p-{index + 1:02d}.png")
    small, fonts, coarse, starts = [], {}, [], {}
    with pdfplumber.open(PDF) as pdf:
        meta = {key: str(value)[:200] for key, value in (pdf.metadata or {}).items() if key in ("Author", "Title", "Creator", "Producer", "Subject", "Keywords")}
        for number, page in enumerate(pdf.pages[:150], 1):
            text = page.extract_text() or ""
            (PAGES / f"p-{number:02d}.txt").write_text(text, encoding="utf-8")
            for name, pattern in (("references", r"(?mi)^\W*(?:\d+\W+)?references\s*$"), ("appendix", r"(?mi)^\W*(?:appendix|appendices|supplementary material)\b|^A\.?\s+[A-Z][a-z]+")):
                if name not in starts and (name == "references" or "references" in starts) and re.search(pattern, text):
                    starts[name] = number
            tiny = [char for char in page.chars if char["size"] < 5 and char["text"].strip() and char.get("upright", True)]
            if len(tiny) >= 12:
                box = [min(char["x0"] for char in tiny), min(char["top"] for char in tiny), max(char["x1"] for char in tiny), max(char["bottom"] for char in tiny)]
                small.append(f"page {number}: {len(tiny)} characters under 5 pt, smallest {min(char['size'] for char in tiny):.1f} pt, within [{', '.join(f'{value:.0f}' for value in box)}]: “{''.join(char['text'] for char in tiny)[:60]}”")
            for picture in page.images:
                width, source = picture["x1"] - picture["x0"], picture.get("srcsize") or (0, 0)
                if width > 100 and source[0] and source[0] / (width / 72) < 150:
                    coarse.append(f"page {number}: a picture of {source[0]}×{source[1]} pixels printed {width / 72:.1f} in wide, {source[0] / (width / 72):.0f} dpi")
            for name, font in ((page.page_obj.resources or {}).get("Font") or {}).items() if isinstance((page.page_obj.resources or {}).get("Font"), dict) else []:
                try:
                    held = font.resolve() if hasattr(font, "resolve") else font
                    if str(held.get("Subtype")).strip("/'") == "Type3":
                        fonts.setdefault("Type 3 fonts", set()).add(number)
                except Exception:
                    pass
        total = len(pdf.pages)
    lines = [f"{total} pages; references start on page {starts.get('references', 'unknown')}, the appendix on page {starts.get('appendix', 'unknown')}. {len(small)} pages with text under 5 pt, {len(coarse)} pictures under 150 dpi.", "",
             "Sizes are measured in the PDF. Sub- and superscripts are often under 5 pt and are fine: look at pages/ before raising one.", "", f"Metadata: {json.dumps(meta, ensure_ascii=False)}", ""]
    lines += [f"- {name} on pages {', '.join(map(str, sorted(held)))}" for name, held in fonts.items()] + [f"- {row}" for row in small + coarse]
    write("pdf.md", lines)
    (CHECKS / "pdf.json").write_text(json.dumps({"pages": total, **starts}))


# ---- areas -----------------------------------------------------------------------------------

WAY = re.compile(r"(?i)(?<![\w.])\d+\.\d+|\\%|\b(?:increas|decreas|outperform|exceed|improv|declin|reduc|highest|lowest|higher|lower|best|worst|fewer|more than|less than)\w*")


def said_of_results(files):
    """Where a paragraph points at a table or figure and says a number or a direction: the sentences that must agree with it."""
    found = []
    for path in files:
        text = "\n".join(COMMENT.sub("", line) for line in read(path).split("\n"))
        for match in re.finditer(r"[^\n]*\S[^\n]*(?:\n[^\n]*\S[^\n]*)*", text):
            if re.search(r"\\[A-Za-z]*ref\*?\s*\{", match[0]) and not re.search(r"\\(?:begin|end|caption)\b", match[0]) and WAY.search(re.sub(r"\\\w+\*?\s*\{[^}]*\}", "", match[0])):
                found.append(f"{path.relative_to(ROOT).as_posix()}:{text.count(chr(10), 0, match.start()) + 1}")
    return found


def areas(files, floats, entries, about, focus=FOCI):
    rows = []
    for path in files:
        text, name = read(path), path.relative_to(ROOT).as_posix()
        lines = text.split("\n")
        cuts = [(index, re.sub(r"\s+", " ", match[1])) for index, line in enumerate(lines, 1) if (match := re.match(r"[^%]*\\(?:section|chapter)\*?\s*\{(.+?)\}", line))]
        abstract = next((index for index, line in enumerate(lines, 1) if "\\begin{abstract}" in line), None)
        if abstract:
            cuts = sorted([*cuts, (abstract, "Abstract")])
        if not cuts:
            # A file of macros is not an area: count the words of sentences.
            if len(re.findall(r"(?m)(?<![\\\w{])\b[a-z]{3,}\b(?=[ ,.;])", COMMENT.sub("", text))) > 80 and "\\newcommand" not in text[:3000]:
                rows.append((path.stem, f"{name}:1-{len(lines)}"))
            continue
        for (start, title), after in zip(cuts, [*[cut[0] for cut in cuts[1:]], len(lines) + 1]):
            # A long section is two areas or more, so no seat reads a thousand lines alone.
            for part, first in enumerate(range(start, after, 350)):
                rows.append((title + (f" ({part + 1})" if after - start > 350 else ""), f"{name}:{first}-{min(first + 349, after - 1)}"))
    if not files:
        pages = about.get("pages", 0)
        rows = [(f"Pages {first} to {min(first + 1, pages)}", f"pages/p-{first:02d}") for first in range(1, pages + 1, 2)]
    for kind, where, held, caption in floats:
        rows.append((f"{kind}: {caption[:70]}", where))
    keys = list(entries)
    if "correctness" not in focus:
        keys = []
    rows += [(f"References {start + 1} to {min(start + 40, len(keys))}", "checks/references.md") for start in range(0, len(keys), 40)]
    # One line of a long list is easily passed over: a work no service vouched for is a question of its own, and somebody answers it.
    unknown = re.findall(r"(?m)^- not (?:found|looked up): (`[^`]+`)", read(CHECKS / "references.md")) if keys and (CHECKS / "references.md").exists() else []
    most = max(3, -(-len(unknown) // 10))
    rows += [(f"Is there such a work: {', '.join(unknown[start:start + most])}", "checks/references.md") for start in range(0, len(unknown), most)]
    # So is a sentence that says what a table shows: read with its whole section, a wrong number in it was passed over twice.
    said = said_of_results(files) if "correctness" in focus else []
    most = max(2, -(-len(said) // 12))
    rows += [("What the text says of its results, each number and each direction against the table or the figure's data", ", ".join(said[start:start + most])) for start in range(0, len(said), most)]
    # What a row over the whole paper serves; None is every focus.
    whole = [
        (None, "The headline claims, against every table, figure and appendix", "the whole paper"),
        ("correctness", "Numbers that must agree across the paper", "the whole paper"),
        ("impact", "Its strongest result: do the title, the abstract, the introduction and the first figure lead with it", "the whole paper"),
        ("impact", "What is new here: is it told apart from the closest earlier work, by name, where a reader first meets it", "the introduction, the related work, a search"),
        ("impact", "Who would use this and what would they do differently: does the paper say so", "the whole paper"),
        (None, "What the venue asks of a submission", "checks/pdf.md, checks/source.md"),
        ("writing", "The writing as a whole: does each section do its job", "the whole paper"),
        ("writing", "Passages that read as if a model wrote them, paragraph by paragraph", "the whole paper, checks/source.md"),
    ]
    if (ROOT / "code").exists():
        whole += [("correctness", "The code: does it do what the paper says", "code/"), ("correctness", "The code's own results and logs, against the paper's tables", "code/")]
    if EXTRA.exists():
        whole += [(None, "The supplementary files: is what the paper says of them there, and does it agree", "supplementary/")]
        for folder in sorted(EXTRA.rglob("*.pdf.pages")):
            pages, name = len(list(folder.glob("*.txt"))), folder.relative_to(ROOT).as_posix()
            whole += [(None, f"{folder.name[:-len('.pages')]}, pages {first} to {min(first + 7, pages)}", f"{name}/p-{first:02d}") for first in range(1, pages + 1, 8)]
    rows += [(title, where) for serves, title, where in whole if serves is None or serves in focus]
    (ROOT / "areas.md").write_text("\n".join(["# Areas", "", "Take an open area by writing your seat's name under Readers. Mark it read, with the number of suspects raised, when you are done.", "", "| Area | Where | Readers | Read |", "| --- | --- | --- | --- |", *[f"| {title.replace('|', '/')} | {where} |  |  |" for title, where in rows], ""]), encoding="utf-8")
    return len(rows)


# ---- all of it -------------------------------------------------------------------------------

def prepare(options):
    CHECKS.mkdir(exist_ok=True)
    notes, started, folder = [], time.time(), ""
    papers, beside = attached()
    if options.inputs and not papers:
        # The paper itself may be called supplementary-something: with nothing else here, it is the paper.
        papers, beside = beside, {}
    notes += supplement(beside)
    if options.arxiv:
        said = from_arxiv(options.arxiv)
        notes += [said] if said else []
    elif options.github:
        folder = from_github(options.github, options.ref)
    else:
        from_inputs(papers)
    if not options.github:
        # A repository keeps its own paths: a pull request is made against them.
        flatten_single_folder()
    if options.code:
        try:
            clone(options.code, ROOT / "code")
        except SystemExit as error:
            notes.append(f"The code is not here: {error}.")
    main = find_main(options.main, folder) if PAPER.exists() else None
    if PAPER.exists():
        identity = ("-c", "user.name=paper-review", "-c", "user.email=paper-review@localhost", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false")
        # Attributes, ignores and hooks that came with the paper decide nothing here.
        run("git", "init", "-q", "-b", "given", cwd=PAPER)
        (PAPER / ".git" / "info").mkdir(exist_ok=True)
        (PAPER / ".git" / "info" / "attributes").write_text("* !diff !text !eol !filter !ident !working-tree-encoding\n")
        for command in (("add", "-A", "-f"), (*identity, "commit", "-q", "--no-verify", "-m", "The paper as given"), ("branch", "fixes")):
            run("git", *command, cwd=PAPER)
    given = PDF.exists()
    if PAPER.exists() and not given:
        near = [path for path in ([main.with_suffix(".pdf")] if main else []) + [PAPER / "paper-as-given.pdf"] if path.is_file()]
        if not near and not main:
            # No LaTeX here: the PDF that is named like a paper, or the only one there is.
            held = sorted(PAPER.rglob("*.pdf"))
            named = [path for path in held if re.search(r"(?i)paper|main|draft|manuscript|preprint", path.stem)]
            near = named[:1] or (held if len(held) == 1 else [])
        if near:
            shutil.copy(near[0], PDF)
            given = True
    files = tex_tree(main) if main else []
    cites, floats = source_checks(files, main) if main else ({}, [])
    entries = bibliography(files, main) if main else {}
    if main:
        # The compile may take minutes on a new machine, fetching TeX packages: the team starts without it.
        write("build.md", ["Still compiling: this file is rewritten when it is done.", ""])
        compiling = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--build", str(main)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        if not given:
            compiling.wait()
            ours = ROOT / "build" / f"{main.stem}.pdf"
            if ours.exists():
                shutil.copy(ours, PDF)

    def pages():
        code, said = run(pdf_python(), "-I", Path(__file__).resolve(), "--pdf-checks", seconds=420)
        if code:
            raise RuntimeError(said[-300:])

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        jobs = [("references", pool.submit(reference_checks, entries, cites))] if entries else []
        jobs += [("PDF", pool.submit(pages))] if PDF.exists() or any(EXTRA.rglob("*.pdf")) else []
        for name, job in jobs:
            try:
                job.result()
            except Exception as error:
                notes.append(f"The {name} check did not run: {type(error).__name__}: {str(error)[:300]}")
    about = json.loads(read(CHECKS / "pdf.json")) if (CHECKS / "pdf.json").exists() else {}
    if not main and PDF.exists():
        notes.append("There is no LaTeX source: findings quote the PDF's text by page, and there is no patch.")
    if not PDF.exists():
        notes.append("There is no PDF: nobody reports how a page looks." if main else "There is no paper here: no LaTeX file with a \\documentclass and no PDF that is plainly the paper. Look once by hand; if there is none, say so in the Room and hand in no findings.")
    total = areas(files, floats, entries, about, options.focus or FOCI)
    about = {"source": f"arXiv:{options.arxiv}" if options.arxiv else f"https://github.com/{options.github}" if options.github else "attached", "main": main.relative_to(ROOT).as_posix() if main else None, "sha256": hashlib.sha256(PDF.read_bytes()).hexdigest() if PDF.exists() else None, "pages": about.get("pages"), "venue": options.venue, "code": options.code, "focus": options.focus, "supplementary": sorted(beside), "pdf_given": given, "commit": head()}
    (CHECKS / "paper.json").write_text(json.dumps(about, indent=1))
    first = lambda name: read(CHECKS / name).split("\n", 1)[0] if (CHECKS / name).exists() else "did not run."
    lines = ["# Ready", "", f"- Source: {about['source']}, main file {about['main'] or 'none'}. {'There is no paper.pdf' if not PDF.exists() else 'The page truth is paper.pdf, the PDF the authors gave' if given else 'The page truth is paper.pdf, compiled here, since the authors gave none: its page count may differ from theirs, so nobody reports a page limit from it'}.",
             f"- checks/build.md: {first('build.md')}", f"- checks/source.md: {first('source.md')}", f"- checks/references.md: {first('references.md')}", f"- checks/pdf.md: {first('pdf.md')}", *([f"- supplementary/: {', '.join(sorted(beside))}."] if beside else []), f"- areas.md: {total} areas, all open.", *[f"- {note}" for note in notes], "", f"Took {time.time() - started:.0f} s."]
    (CHECKS / "summary.tmp").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (CHECKS / "summary.tmp").replace(DONE)


def held():
    """Whether somebody is preparing the paper now."""
    with LOCK.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def main():
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--arxiv")
    source.add_argument("--github")
    source.add_argument("--inputs", action="store_true")
    source.add_argument("--pdf-checks", action="store_true", help=argparse.SUPPRESS)
    source.add_argument("--build", help=argparse.SUPPRESS)
    parser.add_argument("--alone", action="store_true", help=argparse.SUPPRESS)
    for name in ("--ref", "--main", "--code", "--venue"):
        parser.add_argument(name)
    parser.add_argument("--focus", type=lambda said: [item for item in FOCI if item in said.split(",")])
    options = parser.parse_args()
    if options.pdf_checks:
        if PDF.exists():
            pdf_checks()
        return supplement_pages()
    if options.build:
        try:
            return build(Path(options.build)) and None
        except Exception as error:
            return write("build.md", [f"The compile did not run here: {str(error)[:300]}. That is about this machine, not the paper."])
    if options.alone:
        # The lock is this process's own: the system lets it go when the process ends, however it ends.
        with LOCK.open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return None
            return None if DONE.exists() else prepare(options)
    waited = False
    while not DONE.exists():
        if held():
            if not waited:
                print("The paper is being prepared; waiting for it.", flush=True)
            waited = True
            time.sleep(1)
            continue
        # A seat's turn may end while this runs, and takes its commands with it: the work is done by a process of its own.
        alone = subprocess.run([sys.executable, str(Path(__file__).resolve()), *sys.argv[1:], "--alone"], stdin=subprocess.DEVNULL, capture_output=True, text=True, start_new_session=True)
        if alone.returncode:
            sys.exit(alone.stderr[-2000:].strip() or f"The preparation stopped with code {alone.returncode}.")
    print(read(DONE))


if __name__ == "__main__":
    main()
