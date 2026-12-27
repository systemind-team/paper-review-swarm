"""What the paper says of each work it cites, beside that work's own abstract: checks/cited-1.md and on, a dozen works each.

prepare.py calls gather() for the works that carry a number of their own, and again when it has looked the others up. The list is the .bib's or, where there is no source, the
one printed in the PDF. Abstracts come from arXiv and OpenAlex; only the works' own DOIs and arXiv numbers are sent.
"""
import json, re, urllib.parse

DOI = re.compile(r"(?i)\b10\.\d{4,9}/[^\s\"<>{}“”]+[^\s\"<>{}“”.,;)]")
SOME, MOST_SAID = 12, 4
# A name that carries a number: 5G, GPT-4, CIFAR-10.
NAMED = re.compile(r"\b(?:\d[A-Z]|(?!(?:Fig|Eq|Tab|Sec|Ref|App)s?\W?\d)[A-Za-z]{2,}-?\d+(?:\.\d+)?)\b")


def lines_of(pages):
    """The pages' text as one string, and what tells a place in it: pages/p-03.txt:12."""
    texts, starts, at = [], [], 0
    for path in pages:
        text = path.read_text(encoding="utf-8", errors="replace").rstrip("\n") + "\n"
        starts.append((at, path.name, text))
        texts.append(text)
        at += len(text)
    def place(index):
        start, name, text = next(each for each in reversed(starts) if each[0] <= index)
        return f"pages/{name}:{text.count(chr(10), 0, index - start) + 1}"
    return "".join(texts), place


def printed(pages):
    """(the text before the list, {key: (place, entry)}, place) from a PDF's pages."""
    text, place = lines_of(pages)
    heading = None
    for heading in re.finditer(r"(?mi)^\W*(?:\d+\W+)?(?:references(?: and notes)?|bibliography|literature cited|works cited)\W*$", text):
        pass
    after = heading.end() if heading else 0
    best = []
    for pattern in (r"(?m)^\s*\[(\d{1,3})\]\s", r"(?m)^\s*(\d{1,3})\.?\s+(?=[A-Z])"):
        run = []
        for match in re.finditer(pattern, text[after:]):
            if int(match[1]) == 1:
                run = [match]
            elif run and int(match[1]) == int(run[-1][1]) + 1:
                run.append(match)
            if len(run) > len(best):
                best = list(run)
        if len(best) >= 5 or not heading:
            break
    if len(best) >= 5:
        cuts = [(f"[{match[1]}]", after + match.start(), after + match.end()) for match in best]
    elif heading:
        cuts, last = [], ""
        for match in re.finditer(r"(?m)^(.*)$", text[after:]):
            line = match[1].strip()
            if re.match(r"(?!Fig|Table|Appendix|Section)[A-Z][\w'’.-]+(?:\s[A-Z][\w'’.-]+)?(?:,| [A-Z]\.|\s+et al|\s+and\s)", line) and (not last or re.search(r"[\d.)\]]$", last)):
                cuts.append((None, after + match.start(), after + match.start()))
            last = line or last
        if len(cuts) < 5:
            return text, {}, place
    else:
        return text, {}, place
    entries = {}
    for (key, start, begin), end in zip(cuts, [*[cut[1] for cut in cuts[1:]], len(text)]):
        entry = re.sub(r"\s+", " ", re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text[begin:min(end, begin + 700)])).strip()
        if not key:
            year = re.search(r"\b(?:19|20)\d\d[a-z]?\b", entry)
            key = " ".join(filter(None, [re.match(r"[^\s,]+", entry)[0], year and year[0]]))
        entries.setdefault(key, (place(start), entry))
    return text[:cuts[0][1]], entries, place


def sentence(text, start, end):
    """The sentence around a place, or as much of it as 400 characters hold."""
    before = [match.end() for match in re.finditer(r"(?<![A-Z])(?<!al)(?<!Fig)(?<!Eq)[.?!]\s+(?=[A-Z\\])|\n\s*\n", text[max(0, start - 400):start])]
    begin = max(0, start - 400) + before[-1] if before else max(0, start - 250)
    after = re.search(r"(?<![A-Z])(?<!al)(?<!Fig)(?<!Eq)[.?!](?=\s|$)|\n\s*\n", text[end:end + 300])
    return re.sub(r"\s+", " ", text[begin:end + (after.end() if after else 150)]).strip()[:450]


def said_in_print(body, entries, place):
    said = {}
    if all(re.fullmatch(r"\[\d+\]", key) for key in entries):
        for match in re.finditer(r"\[(\d{1,3}(?:\s*[,;–-]\s*\d{1,3})*)\]", body):
            for part in re.split(r"[,;]", match[1]):
                ends = [int(number) for number in re.findall(r"\d+", part)]
                for number in range(ends[0], min(ends[-1], ends[0] + 30) + 1) if ends else ():
                    said.setdefault(f"[{number}]", []).append((place(match.start()), sentence(body, match.start(), match.end())))
    else:
        for key in entries:
            name, _, year = key.rpartition(" ")
            if name and year:
                said[key] = [(place(match.start()), sentence(body, match.start(), match.end())) for match in re.finditer(rf"\b{re.escape(name)}\b[^;()]{{0,45}}?\(?{re.escape(year)}", body)]
    return said


def said_in_source(files, root, comment):
    said = {}
    for path in files:
        text = "\n".join(comment.sub("", line) for line in path.read_text(encoding="utf-8", errors="replace").split("\n"))
        for match in re.finditer(r"\\[A-Za-z]*cite[A-Za-z]*\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]+)\}", text):
            where = f"{path.relative_to(root).as_posix()}:{text.count(chr(10), 0, match.start()) + 1}"
            for key in match[1].split(","):
                said.setdefault(key.strip(), []).append((where, sentence(text, match.start(), match.end())))
    return said


def alone(said):
    """The works of which some sentence speaks by themselves, or with one other."""
    together = {}
    for key, rows in said.items():
        for _, line in rows:
            together.setdefault(line, set()).add(key)
    return {key: [row for row in dict.fromkeys(rows) if len(together[row[1]]) < 3] for key, rows in said.items() if any(len(together[line]) < 3 for _, line in rows)}


def otherwise(rows, work):
    """Where the paper names one of a kind and the work it cites another: 6G for 5G."""
    kinds = lambda text: {re.sub(r"[\d.]+", "#", name).lower().replace("-", ""): name for name in NAMED.findall(text)}
    # Lists of references often print a title without its capitals.
    said, held = kinds(" ".join(line for _, line in rows)), kinds(re.sub(r"\b\d[a-z]\b", lambda name: name[0].upper(), work))
    return "; ".join(f"the paper says {name}, this work {held[kind]}" for kind, name in said.items() if kind in held and not re.search(rf"(?i)\b{re.escape(name)}\b", work))


def abstracts(dois, ask):
    """DOI → (title, year, abstract), fifty works a question."""
    found, dois = {}, sorted({doi.lower() for doi in dois if "|" not in doi and "," not in doi})
    for start in range(0, min(len(dois), 300), 50):
        query = urllib.parse.quote("|".join(dois[start:start + 50]), safe="|/.:()")
        try:
            answer = json.loads(ask(f"https://api.openalex.org/works?filter=doi:{query}&select=doi,title,publication_year,abstract_inverted_index&per-page=50"))
        except Exception:
            continue
        for work in answer.get("results", []):
            words = sorted((at, word) for word, places in (work.get("abstract_inverted_index") or {}).items() for at in places)
            if work.get("doi") and words:
                found[work["doi"].lower().split("doi.org/", 1)[-1]] = (work.get("title") or "", work.get("publication_year") or "", " ".join(word for _, word in words))
    return found


def gather(entries, results, said, titles, arxiv, ask, bare=True):
    """The files' texts, and the works in them; without `bare`, only works whose abstract is there. results: key → (verdict, detail) of the look-up; titles: arXiv number → (title, authors, abstract)."""
    ids = {}
    for key, (_, text) in entries.items():
        number, named = arxiv.search(text), DOI.search(f"{results.get(key, ('', ''))[1]} {text}")
        if number or named:
            ids[key] = (number[1] if number else None, named[0] if named else None)
    held = abstracts([doi for _, doi in ids.values() if doi], ask)
    works, own, told = [], alone(said), set()
    for key in entries:
        number, doi = ids.get(key, (None, None))
        title, year, words = (titles[number][0], "", titles[number][2]) if number in titles and len(titles[number]) > 2 and titles[number][2] else held.get((doi or "").lower(), ("", "", ""))
        rows = list(dict.fromkeys(said.get(key, []))) if words else own.get(key) if bare else None
        if not rows:
            continue
        told.add(key)
        differs = otherwise(rows, f"{title} {entries[key][1]} {words}")
        works.append("\n".join([f"## `{key}` {title}{f' ({year})' if year else ''}", "", *[f"- {where} “{line}”" for where, line in rows[:MOST_SAID]], *([f"- and {len(rows) - MOST_SAID} more places"] if len(rows) > MOST_SAID else []), "", "Its abstract: " + re.sub(r"<[^>]+>", " ", words)[:1500].strip() if words else "No abstract was found. The entry: " + entries[key][1][:300], *(["", f"Note: {differs}."] if differs else [])]))
    head = "What the paper says of each work, beside that work's own abstract. An abstract does not hold all a paper says: what it contradicts, or gives as another method, number, setting or subject, is a suspect; where it is silent, or none was found, look the work up if you can, or go by what you know of it, and otherwise leave it."
    return ["\n\n".join([f"{len(works[start:start + SOME])} cited works. {head}", *works[start:start + SOME]]) + "\n" for start in range(0, len(works), SOME)], told
