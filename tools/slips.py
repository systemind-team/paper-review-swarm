"""Leads for what a reader's eye passes over: small errors in checks/slips.md, things said to have been seen in checks/asides.md.

A word printed twice, “it's” for “its”, “a” before a vowel, a cross-reference that came out as “??”, a word used once that is
one letter from a word the paper uses often, a symbol or an acronym written once in another case. Each is a line with its
place and its words. Many are right as they are: a reader decides.
"""
import re, unicodedata
from collections import defaultdict

import prepare

MOST = 40
SPOKEN_U = r"(?:uni|use|usu|uti|eu|one\b|once\b|ubiq|ur[ai]|ufo|u-)"
SILENT_H = r"(?:hour|honest|honou?r|heir)"


def rows_of(files):
    """[(place, line)] of the paper, without its list of references."""
    if files:
        rows = []
        for path in files:
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
                line = re.sub(r"(?<!\\)%.*", "", line)
                if "\\begin{thebibliography}" in line:
                    break
                rows.append((f"{path.relative_to(prepare.ROOT).as_posix()}:{number}", line))
        return rows
    rows = [(f"pages/{path.name}:{number}", unicodedata.normalize("NFKC", line)) for path in sorted(prepare.PAGES.glob("p-*.txt")) for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").split("\n"), 1)]
    ends = [at for at, (_, line) in enumerate(rows) if re.match(r"(?i)^\W*(?:\d+\W+)?(?:references(?: and notes)?|bibliography)\W*$", line)]
    return rows[:ends[-1]] if ends and ends[-1] > len(rows) // 3 else rows


def near(one, other):
    """Whether one letter put in, left out, changed, or two swapped, makes one word the other."""
    if one == other or abs(len(one) - len(other)) > 1:
        return False
    start = next((at for at, (a, b) in enumerate(zip(one, other)) if a != b), min(len(one), len(other)))
    a, b = one[start:], other[start:]
    return a[1:] == b or a == b[1:] or a[1:] == b[1:] or (a[:2] == b[:2][::-1] and a[2:] == b[2:])


def slips(rows, source):
    found, twins = [], []
    # A word at a line's end meets the one that begins the next.
    text, starts = "", []
    for place, line in rows:
        starts.append((len(text), place))
        text += line + "\n"
    def where(index):
        low, high = 0, len(starts)
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (middle, high) if starts[middle][0] <= index else (low, middle)
        return starts[low][1]
    around = lambda match: re.sub(r"\s+", " ", text[max(0, match.start() - 45):match.end() + 45]).strip()
    def each(pattern, what, but=None):
        for match in re.finditer(pattern, text):
            if not (but and re.search(but, match[0])):
                found.append(f"- {where(match.start())} {what}: “{around(match)}”")
    each(r"(?<![\\\w{-])([A-Za-z]{2,})[ \n]+\1\b(?!\s*[=^_&}-])", "a word twice", r"(?i)^(?:that|had|very|bla|log|ln|exp|do)\b")
    each(r"\?\?|\[\?\]", "a reference that did not come out")
    each(r"\b[Ii]t['’]s\b", "“it's” is “it is”: is “its” meant")
    each(r"\bits (?:been|a|an|the|not|is|important|possible|likely)\b", "“its” where “it's” or “it is” may be meant")
    each(rf"(?<![\w.$\\-])[Aa] (?!{SPOKEN_U})[aeiou][a-z]{{2,}}", "“a” before a vowel", r"(?i)^a (?:and|or|as|is|in|if|at|also|are|on|over|other|under|only|even|each|about|after|against|among)\b")
    each(rf"(?<![\w.$\\-])[Aa]n (?!{SILENT_H})(?:[bcdfghjklmnpqrstvwxz][a-z]{{2,}}|{SPOKEN_U}[a-z]+)", "“an” before a consonant")
    # A word used once, one letter from a word used often.
    plain = re.sub(r"\\[A-Za-z]+\*?|\$[^$\n]*\$", lambda match: " " * len(match[0]), text) if source else re.sub(r"-\n(?=[a-z])", "\0\0", text)
    seen = defaultdict(list)
    for match in re.finditer(r"(?<![\w\0\\@./-])[a-z]{6,}(?![\w\0@./-])", plain):
        seen[match[0]].append(match)
    often = [word for word, held in seen.items() if len(held) >= 3]
    # British or American is the authors' to choose.
    alike = lambda word: word.replace("z", "s").replace("ou", "o").replace("ll", "l")
    ends = re.compile(r"(?:s|es|d|r|y|ed|er|ly|ing|al|ic|n|ity|ion|ions|or|ors|e|es)$")
    for word, held in seen.items():
        if len(held) == 1:
            for other in often:
                if near(word, other) and ends.sub("", word) != ends.sub("", other) and alike(word) != alike(other):
                    twins.append(f"{word} ({other}) {where(held[0].start())}")
                    break
    # A symbol or an acronym written once in another case.
    signs = defaultdict(lambda: defaultdict(list))
    for match in re.finditer(r"(?<![\w\\])(?:[A-Za-z]_\{?(?:\\[a-z]+\s*\{)?[A-Za-z0-9]{1,6}|[A-Za-z]{2,6})(?!\w)", text):
        sign = re.sub(r"\\[a-z]+\s*|[{}]", "", match[0])
        if sum(letter.isupper() for letter in sign) >= 2 or "_" in sign:
            signs[sign.lower()][sign].append(match)
    for forms in signs.values():
        most = max(forms, key=lambda form: len(forms[form]))
        if len(forms) > 1 and len(forms[most]) >= 3:
            for form, held in forms.items():
                if form != most and len(held) <= 2:
                    found += [f"- {where(match.start())} “{form}” here, “{most}” {len(forms[most])} times: “{around(match)}”, and {where(forms[most][0].start())} “{around(forms[most][0])}”. The same thing?" for match in held]
    # Most of these are words of their own: together on one line, the one that is no word is seen at once.
    return found + ([f"- used once, and one letter from a word used often: {'; '.join(twins)}"] if twins else [])


SEEN = re.compile(r"(?i)\b(?:we|was|were|been|authors?)\b[^.;]{0,30}?\b(?:observed?|found|find|tried|tested|verified|verify|confirmed?|checked|noticed|noted|repeated|explored|experimented|saw|compared)\b|\bnot shown\b|\bin (?:our |all |some |additional |preliminary |separate |initial |other )+(?:tests|experiments|experience|trials|runs|analys[ei]s)\b")
SHOWN = re.compile(r"(?i)\b(?:fig(?:ure)?s?|tables?|tab|sec(?:tion)?s?|appendix|appendices|eqs?|equations?|suppl\w*|et al|video|movie|panel)\b|\\[A-Za-z]*(?:ref|cite)|§|\[\d|\(\d{4}\)|\bp\s*[<=>]|\d+(?:\.\d+)?\s*\\?%")


def asides(rows):
    """Sentences that say a thing was seen, tried or found, and point at nothing that shows it."""
    text, starts = "", []
    for place, line in rows:
        starts.append((len(text), place))
        text += line + "\n"
    # What comes after the paper is not the paper's own word.
    last = [match.start() for match in re.finditer(r"(?mi)^\W*(?:\d+\W+)?(?:references|bibliography|acknowledge?ments?)\s*$|\\begin\{thebibliography\}", text)]
    text, found = text[:last[-1]] if last and last[-1] > len(text) // 3 else text, []
    for match in re.finditer(r"[^.?!]+(?:[.?!](?=\S)[^.?!]*)*[.?!]?", text):
        said = re.sub(r"\s+", " ", re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", match[0])).strip()
        if SEEN.search(said) and not SHOWN.search(said) and len(said) > 40:
            at = match.start() + SEEN.search(match[0]).start() if SEEN.search(match[0]) else match.start()
            found.append(f"- {next(place for start, place in reversed(starts) if start <= at)} “{said[-330:]}”")
    return found


def main(files):
    rows = rows_of(files)
    said = asides(rows)
    prepare.write("asides.md", [f"{len(said)} sentences that say something was seen, tried, checked or found and name no table, figure, section or source for it. Many are shown nearby: for each, look where. What the paper shows nowhere is a suspect, a small one unless something rests on it: the authors give what they saw, or leave the sentence out.", "", *said[:MOST], *([f"- and {len(said) - MOST} more"] if len(said) > MOST else [])])
    found = slips(rows, bool(files))
    prepare.write("slips.md", [f"{len(found)} places that may be small slips. Many are right as they are: look at each in the paper.", "", *found[:MOST], *([f"- and {len(found) - MOST} more"] if len(found) > MOST else [])])
