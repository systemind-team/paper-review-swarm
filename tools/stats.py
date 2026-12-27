"""Recomputes the statistics a paper prints from the numbers beside them, and writes checks/statistics.md.

    python3 kit/tools/stats.py

A test statistic gives its p-value; an estimate lies in its interval, near the middle of it when the interval is
symmetric; an estimate and its standard error give a p-value and an interval. What does not agree is a line to look at,
not yet an error: a one-sided test, a corrected p-value, a skewed posterior or a ratio can explain it.
"""
import math, pathlib, re

NUMBER = r"[-−–‐]?\s?(?:\d[\d,]*\.?\d*|\.\d+)(?:[eE][-−]?\d+)?"
P = re.compile(rf"\bp(?:[- ]?values?)?\s*(<|>|=|≤|≥)\s*({NUMBER})")
TEST = re.compile(rf"(?:\b([tFrz])|(χ2|χ²|χ\^?2|\\chi\^?\{{?2\}}?|(?<![\w.,])2))\s*(?:\(\s*({NUMBER})\s*(?:,\s*(?:N\s*=\s*)?({NUMBER}))?\s*\))?\s*=\s*({NUMBER})")
INTERVAL = re.compile(rf"(\d\d(?:\.\d)?)\s?%\s*(?:CIs?|HPDIs?|HDIs?|CrIs?|(?:confidence|credible|credibility)\s+intervals?)\s*[:=,]?\s*[\[(]\s*({NUMBER})\s*(?:,|;|to|–|—)\s*({NUMBER})\s*[\])]", re.I)
# “B = -.11, SD = .01, p < .001, 95% CI [”: the estimate, and what may stand between it and its interval.
BESIDE = rf"(?:[,;]?\s*\(?\s*(?:S\.?[DE]\.?|s\.e\.|p|t|z|r|F)\s*(?:\([^()]{{0,20}}\))?\s*[<>=≤≥]\s*{NUMBER})*"
ESTIMATE = re.compile(rf"(?<![\w.])(?:(?!(?:p|SE|SD|t|z|F|df|N|n)\b)[A-Za-zβηδθω][\w²]{{0,12}}\s*=|of|was|is|to|by)\s*({NUMBER})\s*(?:%|[A-Za-z/]{{1,6}})?{BESIDE}\s*[,;(]*\s*(?:[Ww]ith\s+)?(?:an?\s+)?$")
AFTER = re.compile(rf"^\s*[,;]\s*(?:mean|median|M|b|B|β|estimate|d|g)\s*=\s*({NUMBER})")
SPREAD = re.compile(rf"(?:=)\s*({NUMBER})\s*,\s*(?:SE|S\.E\.|s\.e\.)\s*=\s*({NUMBER})")


def value(text):
    return float(re.sub(r"[−–‐]", "-", text).replace(",", "").replace(" ", ""))


def slack(text):
    """Half a unit of the last printed digit."""
    digits = re.sub(r"[eE].*", "", text)
    return 0.5 * 10 ** -(len(digits.split(".")[1]) if "." in digits else 0)


def beta(x, a, b):
    """The regularised incomplete beta function, by its continued fraction."""
    if x <= 0 or x >= 1:
        return float(x >= 1)
    if x > (a + 1) / (a + b + 2):
        return 1 - beta(1 - x, b, a)
    tiny, c, d = 1e-300, 1.0, 1 - (a + b) * x / (a + 1)
    d = 1 / (d or tiny)
    out = d
    for m in range(1, 1000):
        for top in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)), -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d, c = 1 / ((1 + top * d) or tiny), (1 + top / c) or tiny
            out *= d * c
        if abs(d * c - 1) < 1e-12:
            break
    return out * math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)) / a


def gamma(a, x):
    """The upper regularised incomplete gamma function."""
    if x <= 0:
        return 1.0
    scale = math.exp(-x + a * math.log(x) - math.lgamma(a))
    if x < a + 1:
        term = total = 1 / a
        for n in range(1, 5000):
            term *= x / (a + n)
            total += term
            if term < total * 1e-14:
                break
        return max(0.0, 1 - total * scale)
    b, c, d = x + 1 - a, 1e300, 1 / (x + 1 - a)
    out = d
    for n in range(1, 5000):
        top = -n * (n - a)
        b += 2
        d, c = 1 / (top * d + b), b + top / c
        out *= d * c
        if abs(d * c - 1) < 1e-14:
            break
    return out * scale


def p_of(kind, x, one, two):
    """The two-sided p-value of a statistic, or nothing where its degrees of freedom are not given."""
    if kind == "z":
        return math.erfc(abs(x) / math.sqrt(2))
    if not one or one <= 0:
        return None
    if kind == "t":
        return beta(one / (one + x * x), one / 2, 0.5)
    if kind == "r":
        return beta(1 - x * x, one / 2, 0.5) if abs(x) < 1 else None
    if kind == "F":
        return beta(two / (two + one * x), two / 2, one / 2) if two and x >= 0 else None
    return gamma(one / 2, x / 2) if x >= 0 else None


def agrees(sign, printed, low, high):
    """Whether a printed p can be the p-value of a statistic that, as rounded, gives one between low and high."""
    p, half = value(printed), slack(printed)
    if sign in "<≤":
        return low <= p
    if sign in ">≥":
        return high >= p
    return low - half <= p <= high + half


def look(text):
    """(how many were recomputed, [(where in the text, what does not agree)])."""
    seen, odd = 0, []
    for test in TEST.finditer(text):
        p = P.search(text, test.end(), test.end() + 40)
        if not p or TEST.search(text, test.end(), p.start()) or not re.fullmatch(r"[\s,;()]*(?:\w+\s*=\s*\S+[\s,;]*)?", text[test.end():p.start()]):
            continue
        kind = test[1] or "chi2"
        one, two = (value(test[n]) if test[n] else None for n in (3, 4))
        x, half = value(test[5]), slack(test[5])
        ends = [p_of(kind, each, one, two) for each in ((abs(x) + half), max(abs(x) - half, 0))]
        if None in ends or value(p[2]) > 1:
            continue
        seen += 1
        if not agrees(p[1], p[2], *ends):
            half_p = " (its half, a one-sided p, does)" if agrees(p[1], p[2], ends[0] / 2, ends[1] / 2) else ""
            odd.append((test.start(), f"“{' '.join(text[test.start():p.end()].split())}”: the statistic gives p = {p_of(kind, x, one, two):.3g}{half_p}"))
    centred, off = 0, []
    for found in INTERVAL.finditer(text):
        low, high = value(found[2]), value(found[3])
        before = ESTIMATE.search(text[max(0, found.start() - 90):found.start()])
        after = AFTER.search(text[found.end():found.end() + 40])
        told = (after or before)
        if low > high:
            seen += 1
            odd.append((found.start(), f"“{' '.join(found[0].split())}”: the lower end is above the upper"))
            continue
        if not told:
            continue
        seen += 1
        middle, half, est, give = (low + high) / 2, (high - low) / 2, value(told[1]), slack(told[1]) + slack(found[2])
        begin, end = (found.start(), found.end() + after.end()) if after else (max(0, found.start() - 90) + before.start(), found.end())
        words = f"“{' '.join(text[begin:end].split())}”"
        if not low - give <= est <= high + give:
            odd.append((found.start(), f"{words}: the estimate is outside its interval"))
        elif abs(est - middle) > give + 0.2 * half and not (low > 0 and abs(math.log(est / math.sqrt(low * high))) < 0.2 * math.log(high / low) / 2 + give / est):
            off.append((found.start(), f"{words}: the middle of the interval is {middle:.3g}, so it reaches {est - low:.3g} below the estimate and {high - est:.3g} above"))
        else:
            centred += 1
    # A skewed interval among centred ones is a slip more often than a skewed posterior.
    odd += [(at, f"{said}; of the page's other intervals {centred} are centred on their estimate, {len(off) - 1} are not") for at, said in off]
    for found in SPREAD.finditer(text):
        p = P.search(text, found.end(), found.end() + 40)
        est, error = value(found[1]), value(found[2])
        if not p or error <= slack(found[2]) or TEST.search(text, found.end(), p.start()):
            continue
        seen += 1
        low, high = (math.erfc(z / math.sqrt(2)) for z in ((abs(est) + slack(found[1])) / (error - slack(found[2])), max(abs(est) - slack(found[1]), 0) / (error + slack(found[2]))))
        # Few degrees of freedom raise the p-value: only what a normal cannot give at twice the size either.
        if not agrees(p[1], p[2], low, min(1, high * 2)):
            odd.append((found.start(), f"“{' '.join(text[found.start():p.end()].split())}”: estimate over standard error is {abs(est / error):.3g}, p about {math.erfc(abs(est / error) / math.sqrt(2)):.2g}"))
    return seen, sorted(odd)


def main():
    root = pathlib.Path.cwd()
    total, lines = 0, []
    for page in sorted((root / "pages").glob("p-*.txt")):
        text = page.read_text(encoding="utf-8", errors="replace")
        seen, odd = look(text)
        total += seen
        lines += [f"- pages/{page.name}:{text.count(chr(10), 0, at) + 1} {said}" for at, said in odd]
    first = f"{total} printed statistics recomputed from the numbers beside them, {len(lines)} do not agree."
    note = "Only what stands in a sentence with its own numbers is read here; tables, and figures against the text, are not. A one-sided test, a corrected p-value, a skewed posterior or a ratio can explain a line: look before raising it."
    (root / "checks").mkdir(exist_ok=True)
    (root / "checks" / "statistics.md").write_text("\n".join([first, "", note, "", *lines]).rstrip() + "\n", encoding="utf-8")
    print(first)


if __name__ == "__main__":
    main()
