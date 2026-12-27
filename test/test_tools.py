import argparse, io, json, os, re, signal, subprocess, sys, tarfile, tempfile, time, unittest, urllib.error, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / "tools"
sys.dont_write_bytecode = True
sys.path.insert(0, str(TOOLS))
import cited, prepare, slips, stats

TEX = r"""\documentclass{article}
\begin{document}
\begin{abstract}We gain 3.1 points.\end{abstract}
\section{Method} See Table~\ref{t}. We we use Adam~\cite{adam}.
% TODO only a comment
As an AI language model, I cannot. Also [insert result here].

This pivotal cornerstone is a testament to a rich tapestry of robust work.

A robust and comprehensive method leverages a pivotal step.
\begin{table}\caption{Unused}\label{unused}\end{table}
\begin{table}\caption{Main}\label{t}\end{table}
\bibliography{refs}
\end{document}
"""
FINDING = {"severity": "high", "kind": "error", "category": "numbers", "title": "t", "file": "paper/main.tex", "line": 3, "page": 1, "quote": [r"\begin{abstract}We gain 3.1 points.\end{abstract}"], "summary": "s", "consequence": "c", "fix": "f", "proof": {"how": "h", "output": "o"}, "found_by": "codex-1", "proved_by": "codex-2"}


class InFolder(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name).resolve()
        for name, value in (("ROOT", self.root), ("PAPER", self.root / "paper"), ("CHECKS", self.root / "checks"), ("PDF", self.root / "paper.pdf"), ("EXTRA", self.root / "supplementary")):
            setattr(prepare, name, value)
        (self.root / "checks").mkdir()

    def tearDown(self):
        self.folder.cleanup()


class Turns(InFolder):
    """Every seat gives the same command, and a seat's turn may end, and its commands with it, while one runs."""

    def setUp(self):
        super().setUp()
        # The tool as it is, with a preparation that takes two seconds and fetches nothing.
        slow = """def prepare(options):
    with open("runs", "a") as runs:
        runs.write(f"{os.getpid()}\\n")
    time.sleep(2)
    DONE.write_text("# Ready\\n")


if __name__"""
        self.tool = self.root / "prepare.py"
        self.tool.write_text((TOOLS / "prepare.py").read_text().replace("if __name__", slow))
        self.seats = []

    def tearDown(self):
        for seat in self.seats:
            seat.kill()
            seat.communicate()
        super().tearDown()

    def seat(self):
        self.seats.append(subprocess.Popen([sys.executable, str(self.tool), "--inputs"], cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True))
        return self.seats[-1]

    def started(self, times):
        runs, end = self.root / "runs", time.time() + 20
        while time.time() < end:
            pids = runs.read_text().split() if runs.exists() else []
            if len(pids) == times:
                return int(pids[-1])
            time.sleep(0.02)
        self.fail(f"not prepared {times} times")

    def test_the_preparation_outlives_the_turn_that_started_it(self):
        first = self.seat()
        self.started(1)
        second = self.seat()
        os.killpg(first.pid, signal.SIGKILL)
        self.assertTrue(second.communicate(timeout=20)[0].endswith("# Ready\n\n"))
        self.started(1)

    def test_one_that_died_is_taken_over_at_once(self):
        first = self.seat()
        worker = self.started(1)
        second = self.seat()
        self.assertEqual(second.stdout.readline(), "The paper is being prepared; waiting for it.\n")
        os.killpg(first.pid, signal.SIGKILL)
        os.kill(worker, signal.SIGKILL)
        self.assertEqual(second.communicate(timeout=10)[0], "# Ready\n\n")
        self.started(2)

    def test_what_stopped_it_is_said_to_whoever_asked(self):
        asked = subprocess.run([sys.executable, str(TOOLS / "prepare.py"), "--inputs"], cwd=self.root, capture_output=True, text=True, timeout=20)
        self.assertEqual((asked.returncode, asked.stderr), (1, "inputs/ holds no paper\n"))


class Source(InFolder):
    def test_an_archive_never_writes_outside_its_folder(self):
        held = io.BytesIO()
        with zipfile.ZipFile(held, "w") as archive:
            archive.writestr("../../escaped.tex", "x")
            archive.writestr("p/.git/hooks/pre-commit", "x")
            archive.writestr("p/main.tex", TEX)
        prepare.unpack(held.getvalue(), self.root / "paper")
        tar = io.BytesIO()
        with tarfile.open(fileobj=tar, mode="w:gz") as archive:
            link = tarfile.TarInfo("link")
            link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
            archive.addfile(link)
        prepare.unpack(tar.getvalue(), self.root / "paper")
        self.assertEqual([path.relative_to(self.root).as_posix() for path in self.root.rglob("*") if path.is_file()], ["paper/p/main.tex"])

    def test_a_private_repository_already_here_is_read_at_the_branch_asked_for(self):
        env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"}
        far = self.root / "far"
        far.mkdir()
        git = lambda *command: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *command], check=True, capture_output=True, env=env)
        git("init", "-q", "-b", "main", far)
        (far / "main.tex").write_text("old")
        git("-C", far, "add", "-A"), git("-C", far, "commit", "-qm", "a"), git("-C", far, "checkout", "-qb", "ready/v2")
        (far / "main.tex").write_text("new")
        git("-C", far, "commit", "-qam", "b"), git("-C", far, "checkout", "-q", "main")
        git("clone", "-q", far, self.root / "repo")
        prepare.from_github("me/paper", "ready/v2")
        self.assertEqual((self.root / "paper" / "main.tex").read_text(), "new")
        self.assertRegex(prepare.head(), "^[0-9a-f]{40}$")
        with self.assertRaises(SystemExit):
            prepare.from_github("me/paper", "gone")
        # A link to a folder names the branch and the folder.
        self.assertEqual(prepare.from_github("me/paper", "ready/v2/drafts/one"), "drafts/one")
        for name in ("one", "two"):
            (self.root / "paper" / "drafts" / name).mkdir(parents=True)
            (self.root / "paper" / "drafts" / name / "main.tex").write_text(TEX * (2 if name == "two" else 1))
        self.assertEqual(prepare.find_main(None, "drafts/one").parent.name, "one")
        self.assertEqual(prepare.find_main(None).parent.name, "two")

    def test_a_large_file_sent_in_parts_is_put_together(self):
        held = io.BytesIO()
        with zipfile.ZipFile(held, "w") as archive:
            archive.writestr("main.tex", TEX)
        (self.root / "inputs").mkdir()
        data = held.getvalue()
        for number, start in enumerate(range(0, len(data), 100), 1):
            (self.root / "inputs" / f"paper.zip.{number:03d}").write_bytes(data[start:start + 100])
        papers, beside = prepare.attached()
        prepare.from_inputs(papers)
        self.assertEqual((self.root / "paper" / "main.tex").read_text(), TEX)
        self.assertEqual(beside, {})

    def test_supplementary_files_stay_apart_from_the_paper(self):
        held = io.BytesIO()
        with zipfile.ZipFile(held, "w") as archive:
            archive.writestr("run.py", "print(1)")
            archive.writestr("main.tex", "not the paper")
        inputs = self.root / "inputs"
        inputs.mkdir()
        (inputs / "main.tex").write_text(TEX)
        (inputs / "supplementary-code.zip.001").write_bytes(held.getvalue()[:90])
        (inputs / "supplementary-code.zip.002").write_bytes(held.getvalue()[90:])
        (inputs / "supplementary-proofs.pdf").write_bytes(b"%PDF-1.4 proofs")
        (inputs / "supplementary-broken.zip").write_bytes(b"PK\x03\x04 cut short")
        papers, beside = prepare.attached()
        notes = prepare.supplement(beside)
        prepare.from_inputs(papers)
        self.assertEqual((self.root / "paper" / "main.tex").read_text(), TEX)
        # A supplementary PDF is never taken for the paper's own.
        self.assertFalse((self.root / "paper.pdf").exists())
        self.assertEqual((self.root / "supplementary" / "code" / "run.py").read_text(), "print(1)")
        self.assertTrue((self.root / "supplementary" / "proofs.pdf").exists())
        self.assertEqual(len(notes), 1)
        self.assertIn("supplementary/broken.zip could not be unpacked", notes[0])

    def test_a_sentence_that_says_what_a_table_shows_is_an_area_of_its_own(self):
        (self.root / "paper").mkdir(exist_ok=True)
        path = self.root / "paper" / "said.tex"
        path.write_text("\\section{Results}\nTable~\\ref{t} lists the tasks.\n\nR2 gained\n3.55 points (Table~\\ref{t}).\n\n% cost fell in Table~\\ref{t}\n\nCosts increased for two hosts, as Table~\\ref{t} shows.\n\n\\begin{table}\\caption{The best, see \\ref{t}}\\end{table}\n\nThe gain is 4.10.\n")
        self.assertEqual(prepare.said_of_results([path]), ["paper/said.tex:4", "paper/said.tex:9"])
        prepare.areas([path], [], {"pages": 1})
        self.assertIn("| paper/said.tex:4, paper/said.tex:9 |", (self.root / "areas.md").read_text())
        prepare.areas([path], [], {"pages": 1}, ["impact"])
        self.assertNotIn("What the text says of its results", (self.root / "areas.md").read_text())

    def test_a_picture_without_a_caption_is_looked_at_too(self):
        held, prepare.PAGES = prepare.PAGES, self.root / "pages"
        prepare.PAGES.mkdir(exist_ok=True)
        try:
            (prepare.PAGES / "p-01.txt").write_text("Figure 1. The spectrum.\n")
            prepare.areas([], [], {"pages": 3, "pictured": [1, 3]})
        finally:
            prepare.PAGES = held
        self.assertIn("| Figure 1, pages/p-01.png |", (self.root / "areas.md").read_text())
        self.assertIn("| the picture on page 3, pages/p-03.png |", (self.root / "areas.md").read_text())

    def test_the_areas_follow_what_was_asked_for(self):
        rows = lambda *focus: prepare.areas([], [], {"pages": 1}, *focus) and (self.root / "areas.md").read_text()
        everything = ["Numbers that must agree", "What is new here", "Its strongest result", "Who would use this", "Passages that read as if a model"]
        for wanted in everything:
            self.assertIn(wanted, rows())
        for focus, kept in (("correctness", everything[:1]), ("impact", everything[1:4]), ("writing", everything[4:])):
            said = rows([focus])
            self.assertEqual([each for each in everything if each in said], kept)
            self.assertIn("The headline claims", said)
        pages = self.root / "supplementary" / "proofs.pdf.pages"
        pages.mkdir(parents=True)
        for page in range(1, 11):
            (pages / f"p-{page:02d}.txt").write_text("x")
        self.assertIn("| proofs.pdf, pages 9 to 10 | supplementary/proofs.pdf.pages/p-09 |", rows(["impact"]))

    def test_the_checks_find_what_is_planted_and_leave_comments_alone(self):
        (self.root / "paper").mkdir()
        main = self.root / "paper" / "main.tex"
        main.write_text(TEX)
        cites, floats = prepare.source_checks([main], main)
        said = (self.root / "checks" / "source.md").read_text()
        for wanted in ("main.tex:6 a chatbot's words", "main.tex:6 a placeholder", "`unused`", "'We we'"):
            self.assertIn(wanted, said)
        self.assertIn("main.tex:8 4 stock words in one paragraph: `cornerstone, pivotal, tapestry, testament`", said)
        # Words ordinary in this field are no sign.
        self.assertNotIn("main.tex:10", said)
        self.assertNotIn("main.tex:5", said)
        self.assertNotIn("table `t`", said)
        self.assertEqual(list(cites), ["adam"])
        self.assertEqual(len(floats), 2)


class Whole(InFolder):
    """The preparation from end to end, without a network: what is slow is started, and the team is told it is ready."""

    def test_a_pdf_alone(self):
        held = prepare.run, prepare.later, prepare.ROOT, prepare.PDF, prepare.PAPER, prepare.CHECKS, prepare.PAGES, prepare.DONE, prepare.EXTRA
        started, root = [], self.root
        def run(*command, **said):
            if "--pdf-checks" in command:
                (root / "pages").mkdir(exist_ok=True)
                (root / "pages" / "p-01.txt").write_text("1 Introduction\nWe show it [1].\n")
                (root / "checks" / "pdf.json").write_text('{"pages": 1}')
            return 0, ""
        prepare.run, prepare.later = run, lambda *command: started.append(command)
        prepare.ROOT, prepare.PDF, prepare.PAPER, prepare.CHECKS, prepare.PAGES, prepare.DONE, prepare.EXTRA = root, root / "paper.pdf", root / "paper", root / "checks", root / "pages", root / "checks" / "summary.md", root / "supplementary"
        (root / "inputs").mkdir(exist_ok=True)
        (root / "inputs" / "paper.pdf").write_bytes(b"%PDF-1.5")
        before = os.getcwd()
        os.chdir(root)
        try:
            prepare.prepare(argparse.Namespace(arxiv=None, github=None, inputs=True, ref=None, main=None, code=None, venue=None, focus=None))
        finally:
            os.chdir(before)
            prepare.run, prepare.later, prepare.ROOT, prepare.PDF, prepare.PAPER, prepare.CHECKS, prepare.PAGES, prepare.DONE, prepare.EXTRA = held
        self.assertEqual(started, [("--references", ""), ("--pictures",)])
        self.assertTrue((root / "checks" / "summary.md").read_text().startswith("# Ready"))
        self.assertTrue((root / "checks" / "references.md").read_text().startswith("Still being"))
        self.assertIn("| Pages 1 to 1 |", (root / "areas.md").read_text())
        self.assertIn("0 places", (root / "checks" / "slips.md").read_text())
        self.assertIn("0 sentences", (root / "checks" / "asides.md").read_text())


class References(unittest.TestCase):
    def test_a_work_no_service_answered_for_is_named(self):
        held = prepare.CHECKS, prepare.look_up, prepare.arxiv_titles
        with tempfile.TemporaryDirectory() as folder:
            prepare.CHECKS = Path(folder)
            prepare.arxiv_titles = lambda entries: {}
            def look_up(entry, titles):
                if entry[1] == "breaks":
                    raise OSError("closed")
                return ("not asked", "no answer from DBLP; nearest: nothing") if entry[1] == "silent" else ("found", "DBLP")
            prepare.look_up = look_up
            try:
                prepare.reference_checks({"a": ("refs.bib:1", "known"), "b": ("refs.bib:5", "silent"), "c": ("refs.bib:9", "breaks")}, {"a": "main.tex:1", "b": "main.tex:2", "c": "main.tex:3"})
                said = (Path(folder) / "references.md").read_text()
            finally:
                prepare.CHECKS, prepare.look_up, prepare.arxiv_titles = held
        self.assertIn("1 found with matching authors, 0 differ from a record, 0 not found, 2 not looked up", said)
        self.assertIn("- not looked up: `b` (refs.bib:5) no answer from DBLP; nearest: nothing", said)
        self.assertIn("- not looked up: `c` (refs.bib:9) closed", said)

    def test_what_is_said_of_a_work_goes_beside_its_abstract(self):
        held = prepare.CHECKS, prepare.look_up, prepare.arxiv_titles, prepare.polite
        with tempfile.TemporaryDirectory() as folder:
            prepare.CHECKS = Path(folder)
            prepare.arxiv_titles = lambda entries: {"2301.00001": ("Q", ["A"], "We quantise during training.")}
            prepare.look_up = lambda entry, titles: ("found", "arXiv 2301.00001")
            prepare.polite = lambda url, tries=3: self.fail("asked for what is held")
            try:
                prepare.reference_checks({"a": ("refs.bib:1", "arXiv:2301.00001")}, {"a": "main.tex:1"}, {"a": [("main.tex:1", "They quantise after training.")]})
                said = (Path(folder) / "cited-1.md").read_text()
            finally:
                prepare.CHECKS, prepare.look_up, prepare.arxiv_titles, prepare.polite = held
        self.assertIn("- main.tex:1 “They quantise after training.”", said)
        self.assertIn("Its abstract: We quantise during training.", said)

    def test_a_work_no_service_knows_is_an_area_of_its_own(self):
        held = prepare.CHECKS, prepare.look_up, prepare.arxiv_titles
        with tempfile.TemporaryDirectory() as folder:
            prepare.CHECKS, prepare.arxiv_titles = Path(folder), lambda entries: {}
            def rows(unknown):
                prepare.look_up = lambda entry, titles: ("not found" if int(entry[1]) % 2 else "not asked", "nearest: nothing") if int(entry[1]) < unknown else ("found", "DBLP")
                added = []
                prepare.reference_checks({f"k{n}": ("refs.bib:1", str(n)) for n in range(41)}, {"*": ""}, {}, added.extend)
                self.assertEqual([title for title, _ in added[:2]], ["References 1 to 40", "References 41 to 41"])
                return [title for title, _ in added[2:]]
            try:
                self.assertEqual(rows(0), [])
                self.assertEqual(rows(1), ["Is there such a work: `k0`"])
                self.assertEqual(len(rows(4)), 2)
                self.assertEqual(len(rows(40)), 10)
            finally:
                prepare.CHECKS, prepare.look_up, prepare.arxiv_titles = held

    def test_many_works_are_asked_for_at_once(self):
        def work(title, year, *people, volume="", page="", abstract=True):
            return {"title": title, "publication_year": year, "doi": f"https://doi.org/10.1/{title[:4].lower()}{year}", "authorships": [{"author": {"display_name": name}} for name in people], "biblio": {"volume": volume, "first_page": page}, "abstract_inverted_index": {"We": [0]} if abstract else None}
        known = [work("Graph Attention Networks", 2018, "Petar Velickovic", abstract=False), work("Graph attention networks", 2017, "Petar Velickovic"), work("The cognitive niche: Coevolution of intelligence", 2010, "Steven Pinker"), work("Relay selection for V2X", 2018, "Ann Other")]
        placed = [work("Coincidence between morphology and star formation", 2022, "P. Dimauro", volume="513", page="256")]
        held, asked = prepare.polite, []
        def polite(url, tries=3):
            asked.append(urllib.parse.unquote_plus(url))
            return json.dumps({"results": placed if "biblio.volume:513,biblio.first_page:256,publication_year:2022" in asked[-1] else known}).encode()
        prepare.polite = polite
        try:
            found = prepare.at_once({"a": ("", "Velickovic et al., “Graph attention networks,” in ICLR, 2018."), "b": ("", "Pinker, S. The cognitive niche: Coevolution of intelligence. PNAS 107, 8993-8999 (2010)."), "c": ("", "Dimauro, P., Daddi, E., et al. 2022, MNRAS, 513, 256"), "d": ("", "L. Cheng et al., “Relay selection for V2X,” IEEE Access, 2018."), "e": ("", "Keras, https://keras.io (2015).")}, {})
        finally:
            prepare.polite = held
        self.assertEqual(len(asked), 2)
        # The copy that has an abstract; and a like title by other people is left to be looked up by itself.
        self.assertEqual(found, {"a": ("found", "OpenAlex:  2017 10.1/grap2017"), "b": ("found", "OpenAlex:  2010 10.1/the 2010"), "c": ("found", "OpenAlex:  2022 10.1/coin2022")})

    def test_one_number_arxiv_refuses_does_not_lose_the_others(self):
        held, asked = prepare.polite, []
        def polite(url, tries=3):
            ids = url.split("id_list=")[1].split(",")
            asked.append(len(ids))
            if "2399.99999" in ids:
                raise urllib.error.HTTPError(url, 400, "Bad Request", {}, None)
            return "".join(f"<entry><id>http://arxiv.org/abs/{each}v1</id><title>T {each}</title><author><name>A. Bell</name></author><summary>S</summary></entry>" for each in ids).encode()
        prepare.polite = polite
        try:
            titles = prepare.arxiv_titles([("p:1", f"arXiv:{each}") for each in ("2301.00001", "2301.00002", "hep-th/9802183", "2399.99999")])
        finally:
            prepare.polite = held
        self.assertEqual(sorted(titles), ["2301.00001", "2301.00002", "hep-th/9802183"])
        self.assertEqual(titles["hep-th/9802183"], ("T hep-th/9802183", ["Bell"], "S"))

    def test_a_name_is_the_same_however_its_accents_are_printed(self):
        titles = {"1710.10903": ("Graph Attention Networks", ["Veličković", "Cucurull"]), "astro-ph/0004016": ("Cosmic Ray Anisotropy Analysis with a Full-Sky Observatory", ["Sommers"])}
        self.assertEqual(prepare.look_up(("p:1", "P. Veli ˇckovi´c, G. Cucurull et al., “Graph attention networks,” arXiv:1710.10903, 2018."), titles)[0], "found")
        # A list that prints no titles is not wrong about one.
        self.assertEqual(prepare.look_up(("p:1", "P. Sommers, [arXiv:astro-ph/0004016 [astro-ph]]."), titles)[0], "found")
        self.assertEqual(prepare.look_up(("p:1", "R. Sommer, [arXiv:astro-ph/0004016 [astro-ph]]."), titles)[0], "differs")

    def test_an_entry_printed_without_its_title_is_known_by_where_it_stands(self):
        held = prepare.polite
        record = {"title": ["The properties of galaxies"], "author": [{"family": "Dimauro"}], "issued": {"date-parts": [[2022]]}, "container-title": ["MNRAS"], "DOI": "10.1093/mnras/stac884", "volume": "513", "page": "256-281"}
        prepare.polite = lambda url, tries=3: json.dumps({"message": {"items": [record]}}).encode()
        try:
            self.assertEqual(prepare.look_up(("p:1", "Dimauro, P., Daddi, E., et al. 2022, MNRAS, 513, 256"), {})[0], "found")
            self.assertEqual(prepare.look_up(("p:1", "Dimauro, P., Daddi, E., et al. 2022, MNRAS, 513, 257"), {})[0], "not found")
        finally:
            prepare.polite = held

    def test_an_entry_under_the_right_title_with_a_wrong_author_is_said(self):
        titles = {"2501.04227": ("Agent Laboratory: Using LLM Agents as Research Assistants", ["Schmidgall", "Su", "Wang"])}
        entry = lambda author: ("k", "@article{k, title={{Agent Laboratory: Using LLM Agents as Research Assistants}}, author={%s and Yusheng Su and Ze Wang and others}, journal={arXiv preprint arXiv:2501.04227}}" % author, "refs.bib:1")
        self.assertEqual(prepare.look_up(entry("Samuel Schmidgall"), titles)[0], "found")
        verdict, detail = prepare.look_up(entry("Daniel Schmidhuber"), titles)
        self.assertEqual(verdict, "differs")
        self.assertIn("Schmidgall", detail)


class Doubts(InFolder):
    """What a check found is a lead in checks/leads.md, once, whatever the check runs again."""

    def test_it_is_said_once(self):
        prepare.doubt("check-1", ["p-02.txt:26 — a"])
        prepare.doubt("check-1", ["p-02.txt:26 — a", "p-03.txt:1 — b"])
        prepare.doubt("check-2", [])
        self.assertEqual((self.root / "checks" / "leads.md").read_text(), "- check-1-1: p-02.txt:26 — a\n- check-1-2: p-03.txt:1 — b\n")


class Statistics(unittest.TestCase):
    """A statistic printed with the numbers it comes from can be computed again."""

    def look(self, text):
        seen, odd = stats.look(text)
        return seen, [said for _, said in odd]

    def test_what_agrees_is_counted_and_not_raised(self):
        for text in ("t(32) = 2.23, p = .033", "t(32)=1.05, p=.304", "F(2, 30) = 4.00, p < .05", "χ2(1) = 39.97, p < .001", "z = 2.64, p = .008", "r(20) = .50, p = .018",
                     "mean 4.60 was 4.60 (95% HPDI: (3.9, 5.3))", "B = −.11, SD = .01, p < .001, 95% CI [−.13, −.09]", "OR = 2.0, 95% CI [1.0, 4.0]", "b = 0.40, SE = 0.10, p < .001"):
            self.assertEqual(self.look(text), (1, []), text)

    def test_what_does_not_agree_is_said_with_what_the_numbers_give(self):
        for text, said in (("χ2(3) = 8.74, p = .003", "p = 0.033"), ("t(40) = 1.20, p < .05", "p = 0.237"), ("t(30) = 1.80, p = .041", "one-sided"),
                           ("(95% CI: (-0.54, 0.25), mean = -0.04)", "middle of the interval is -0.145"), ("B = .30, SD = .01, p < .001, 95% CI [.10, .20]", "outside"),
                           ("d = 0.2, 95% CI [0.5, 0.1]", "above the upper"), ("b = 0.10, SE = 0.10, p < .001", "p about 0.32")):
            seen, odd = self.look(text)
            self.assertEqual((seen, len(odd)), (1, 1), (text, odd))
            self.assertIn(said, odd[0])

    def test_what_has_no_numbers_beside_it_is_left_alone(self):
        for text in ("p = 0.0372, p = 0.0044", "Table 2 (3) = 4 runs", "a 95% CI [0.1, 0.2]", "t = 2.0, p = .05", "T = 300 K and P = 1 bar"):
            self.assertEqual(self.look(text), (0, []), text)


class Slips(unittest.TestCase):
    """The small errors an eye passes over, and nothing said of what is right."""

    def said(self, *lines, source=False):
        return [line.split(" ", 2)[2].split(": “")[0] for line in slips.slips([(f"p:{n}", line) for n, line in enumerate(lines, 1)], source)]

    def test_slips(self):
        self.assertEqual(self.said("We describe the", "the method."), ["a word twice"])
        self.assertEqual(self.said("though it’s shape remains"), ["“it's” is “it is”: is “its” meant"])
        self.assertEqual(self.said("see Table ?? for a overview"), ["a reference that did not come out", "“a” before a vowel"])
        self.assertEqual(self.said("an large set"), ["“an” before a consonant"])
        self.assertEqual(self.said("the fraction fMM (E), fMM and fMM", "is FMM (E)"), ["“FMM” here, “fMM” 3 times"])
        self.assertEqual(self.said("received a, received b, received c, recieved d"), ["once, and one letter from a word used often: recieved (received) p:1"])
        self.assertEqual(self.said(r"$f_{MM}$ and $f_{MM}$ or $f_{MM}$", r"\begin{equation} F_{MM}(E)=1", source=True), ["“F_MM” here, “f_MM” 3 times"])

    def test_what_is_right(self):
        for line in ("They had had a unit, a one-way, a European and an hour; an MRI, an x-ray.", "that that is so", "a = b, a is b", "models, model, modelling, modeling, modeling, modeling", "analyse, analyze, analyze, analyze", "SHAP and Shap", "a_{i} a_{j} A_{i}", r"\alpha \alpha"):
            self.assertEqual(self.said(line), [], line)


    def test_what_is_said_to_have_been_seen_and_not_shown(self):
        rows = [("p:1", "Training used Adam (we observed unstable"), ("p:2", "convergence when using SGD with momentum). We found a gain of 3.1 points (Table 2)."), ("p:3", "It was found that both agree [12]. Loss falls."), ("p:4", "References"), ("p:5", "We tested it in all the works named here, A. Author.")]
        self.assertEqual(slips.asides(rows), ["- p:1 “Training used Adam (we observed unstable convergence when using SGD with momentum).”"])


class Cited(unittest.TestCase):
    """What the paper says of a work is read beside that work's own abstract, also where only a PDF was given."""

    def pages(self, *texts):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for number, text in enumerate(texts, 1):
            (Path(folder.name) / f"p-{number:02d}.txt").write_text(text)
        return sorted(Path(folder.name).glob("p-*.txt"))

    def test_a_numbered_list_is_read_from_the_pages(self):
        body, entries, place = cited.printed(self.pages(
            "We follow quantisation-aware training [2, 3].\nOthers prune [4–6]. In 2019 we saw it.",
            "References\n" + "".join(f"[{n}] A. Author{n}, A title that is number {n} of a super-\nconducting list, 20{n:02d}.\n" for n in range(1, 8))))
        self.assertEqual(list(entries), [f"[{n}]" for n in range(1, 8)])
        self.assertEqual(entries["[2]"], ("pages/p-02.txt:4", "A. Author2, A title that is number 2 of a superconducting list, 2002."))
        said = cited.said_in_print(body, entries, place)
        self.assertEqual(said["[3]"], [("pages/p-01.txt:1", "We follow quantisation-aware training [2, 3].")])
        self.assertEqual(sorted(said), ["[2]", "[3]", "[4]", "[5]", "[6]"])

    def test_a_list_by_names_is_read_from_the_pages(self):
        names = ["Abraham", "Bell", "Cole", "Dressler", "Evans", "Faber"]
        body, entries, place = cited.printed(self.pages(
            "Discs fade (Abraham et al. 2007; Bell 2008), as Cole et al. (2009) say.",
            "References\n" + "".join(f"{name}, R. G., Nair, P., et al. {2007 + n}, ApJ, 669, 184\n" for n, name in enumerate(names)) + "Appendix A\nFig. 1: more"))
        self.assertEqual(list(entries)[:2], ["Abraham 2007", "Bell 2008"])
        self.assertEqual(len(entries), 6)
        said = cited.said_in_print(body, entries, place)
        self.assertEqual([key for key in entries if said[key]], ["Abraham 2007", "Bell 2008", "Cole 2009"])

    def test_a_work_in_a_row_of_many_is_not_spoken_of_alone(self):
        self.assertEqual(cited.alone({"a": [("m:1", "A and B say so."), ("m:2", "Many do.")], "b": [("m:1", "A and B say so."), ("m:2", "Many do.")], "c": [("m:2", "Many do.")]}), {"a": [("m:1", "A and B say so.")], "b": [("m:1", "A and B say so.")]})

    def test_another_of_the_same_kind_is_pointed_out(self):
        self.assertEqual(cited.otherwise([("m:1", "Work on 6G and beyond tunes networks [9]–[11].")], "Naumann, V2x in 5g and beyond, 2019"), "the paper says 6G, this work 5G")
        self.assertEqual(cited.otherwise([("m:1", "We follow GPT-4 on CIFAR-10 (Fig. 3).")], "GPT-4 and GPT-3 on CIFAR-100, Fig. 4, 50 ms"), "the paper says CIFAR-10, this work CIFAR-100")
        self.assertEqual(cited.otherwise([("m:1", "5G is fast.")], "5G and 6G"), "")

    def test_a_work_stands_beside_its_abstract_or_its_entry(self):
        entries = {"q": ("refs.bib:1", "arXiv:2301.00001"), "r": ("refs.bib:9", "In a journal"), "s": ("refs.bib:12", "a book")}
        results = {"q": ("found", "arXiv 2301.00001"), "r": ("found", "Crossref: ApJ 2007 10.1086/AB12"), "s": ("not found", "nearest: nothing")}
        said = {"q": [("main.tex:4", "They quantise after training [q].")], "r": [("main.tex:9", "It rises [r].")], "s": [("main.tex:10", "So says the book.")]}
        asked = []
        def ask(url):
            asked.append(url)
            return json.dumps({"results": [{"doi": "https://doi.org/10.1086/ab12", "title": "Rise", "publication_year": 2007, "abstract_inverted_index": {"falls.": [1], "It": [0]}}]})
        (text,), told = cited.gather(entries, results, said, {"2301.00001": ("Q", ["A"], "We quantise during training.")}, prepare.CITED_ARXIV, ask)
        self.assertIn("3 cited works.", text)
        self.assertEqual(told, {"q", "r", "s"})
        self.assertIn("- main.tex:4 “They quantise after training [q].”\n\nIts abstract: We quantise during training.", text)
        self.assertIn("## `r` Rise (2007)", text)
        self.assertIn("Its abstract: It falls.", text)
        self.assertIn("## `s` \n\n- main.tex:10 “So says the book.”\n\nNo abstract was found. The entry: a book", text)
        self.assertEqual(len(asked), 1)
        self.assertEqual(cited.gather(entries, results, {}, {}, prepare.CITED_ARXIV, ask), ([], set()))
        self.assertEqual(cited.gather(entries, {}, said, {"2301.00001": ("Q", ["A"], "We quantise.")}, prepare.CITED_ARXIV, ask, False)[1], {"q"})


class Worked(InFolder):
    """Mathematics is worked again by somebody: each theorem and each displayed equation is in an area."""

    def rows(self, files, about):
        held = prepare.ROOT, prepare.CHECKS, prepare.PAGES
        prepare.ROOT, prepare.CHECKS, prepare.PAGES = self.root, self.root / "checks", self.root / "pages"
        try:
            prepare.areas(files, [], about)
        finally:
            prepare.ROOT, prepare.CHECKS, prepare.PAGES = held
        return (self.root / "areas.md").read_text()

    def test_from_a_source(self):
        (self.root / "main.tex").write_text("\\newtheorem{thm}{Theorem}\n\\section{A}\n\\begin{thm}\\label{t:one}\nx\n\\end{thm}\n\\begin{align}\nx\n\\end{align}\n\\begin{lemma}[Short]\n")
        said = self.rows([self.root / "main.tex"], {"pages": 1})
        self.assertIn("| Theorem t:one, main.tex:3 |", said)
        self.assertIn("| Lemma Short, main.tex:9 |", said)
        self.assertIn("and what each symbol is elsewhere | main.tex:6 |", said)

    def test_from_pages(self):
        (self.root / "pages").mkdir()
        (self.root / "pages" / "p-01.txt").write_text("## Theorem 4.2. Let x be so.\nBy Theorem 4.2 it holds.\na = b + c (12)\nFigure 3: The rate falls\nas Figure 3 shows")
        said = self.rows([], {"pages": 1})
        self.assertEqual(said.count("Theorem 4.2, pages/p-01.txt:1"), 1)
        self.assertIn("elsewhere | pages/p-01.txt:3 |", said)
        self.assertEqual(said.count("Figure 3, pages/p-01.png"), 1)


class Board(InFolder):
    """Each begins with a review of their own; then what one finds the others read, join, doubt and answer."""

    def board(self, seat, *words, given="", **env):
        done = subprocess.run([sys.executable, "-B", str(TOOLS / "board.py"), *words], cwd=self.root, input=given, capture_output=True, text=True, env={**os.environ, "SEAT": seat, **env})
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def view(self, *seats):
        (self.root / "views").mkdir(exist_ok=True)
        for seat in seats:
            (self.root / "views" / f"{seat}.md").write_text("What I make of it.")

    def two(self):
        self.board("codex-1", "add", given="p. 3 — Table 2 prints a mean of 3.4 and its rows give 3.1\n\np. 5 — seventy people in fourteen chains are tested as independent\n")
        self.board("codex-2", "add", given="p. 3 — the mean in Table 2 is 3.4, its rows give 3.1\np. 6 — nobody ruled out learning by doing\n")

    def test_the_others_open_when_ones_own_review_is_down(self):
        self.two()
        said = self.board("codex-1")
        self.assertIn("2 are yours. The others' open to you when your view is in views/codex-1.md.", said)
        self.assertNotIn("learning by doing", said)
        self.view("codex-1")
        said = self.board("codex-1")
        self.assertIn("codex-2-2 · p. 6 — nobody ruled out learning by doing", said)
        # What is likely the same is pointed out beside it.
        self.assertRegex(said, r"codex-2-1 · .*\[like codex-1-1\?\]")
        # Who still reads is said, and until then nothing is owed.
        self.assertIn("Still at a review of their own: codex-2", said)
        self.assertNotIn("Without a kind", said)
        self.view("codex-2")
        said = self.board("codex-1")
        self.assertNotIn("Found by the others", said)
        self.assertIn("Without a kind, how grave it is, or a Fix: codex-1-1, codex-1-2, codex-2-1, codex-2-2", said)

    def test_one_after_another_each_sees_what_was_found_before(self):
        self.board("codex-1", "add", given="p. 3 — Table 2 prints a mean of 3.4 and its rows give 3.1\n")
        self.assertNotIn("Table 2 prints", self.board("codex-2"))
        self.view("codex-1")
        said = self.board("codex-2", SHAREDNET_FIRST_TURN="relay")
        self.assertIn("codex-1-1 · p. 3 — Table 2 prints", said)
        # What is left to do with it is not said to who still looks, and is when the Room is open.
        self.assertNotIn("Without a kind", said)
        self.assertIn("Without a kind, how grave it is, or a Fix: codex-1-1", self.board("codex-2"))

    def test_who_comes_when_the_review_is_written_out_sees_it_at_once(self):
        self.board("codex-1", "add", given="p. 3 — Table 2 prints a mean of 3.4 and its rows give 3.1\n")
        self.view("codex-1")
        self.assertIn("0 are yours. The others' open to you", self.board("codex-2"))
        (self.root / "findings").mkdir(exist_ok=True)
        (self.root / "findings" / "codex-1-1.json").write_text(json.dumps(FINDING))
        self.assertIn("codex-1-1 · p. 3 — Table 2 prints", self.board("codex-2"))
        # It adds what is missing, and stays with the others: nobody waits for a view of its own.
        self.assertIn("2 stand", self.board("codex-2", "add", given="p. 6 — nobody ruled out learning by doing\n"))
        said = self.board("codex-2")
        self.assertNotIn("Still at a review of their own", said)
        self.assertIn("Without a kind, how grave it is, or a Fix: codex-2-1", said)

    def test_a_long_list_comes_in_parts_a_terminal_shows_whole(self):
        self.board("codex-2", "add", given="".join(f"p. {n} — problem{n} " + "word " * 50 + "\n" for n in range(1, 201)))
        self.view("codex-1", "codex-2")
        seen, prints = [], 0
        while "more with the same command again" in (said := self.board("codex-1")) or not prints:
            prints += 1
            self.assertLess(len(said), 27_000)
            seen += re.findall(r"problem(\d+) ", said)
        seen += re.findall(r"problem(\d+) ", said)
        self.assertGreater(prints, 1)
        self.assertEqual(seen, [str(n) for n in range(1, 201)])

    def test_the_report_stands_from_the_beginning(self):
        said = self.board("codex-1", SHAREDNET_FIRST_TURN="relay")
        self.assertIn("nobody has said yet", said)
        self.assertRegex(said, r"writing \(.*\): 0, nobody has looked")
        self.assertNotIn("submission", said)
        self.assertIn("c1: We gain 3.1 points", self.board("codex-1", "claim", given="We gain 3.1 points — abstract\n"))
        self.assertRegex(self.board("codex-1", SHAREDNET_FIRST_TURN="relay"), "c1 nobody has looked · We gain 3.1 points")
        said = self.board("codex-1", "add", given="[numbers high] p. 1, abstract — “a gain of 3.1”, and Table 2 gives 1.3. Fix: “a gain of 1.3”.\n[ai writing] p. 2 — three signs in one passage. Fix: say it plainly.\n[style] p. 3 — x\n")
        self.assertIn("codex-1-3: style is not a kind of finding", said)
        self.board("codex-1", "looked", given="reference — all 40 entries against their records\n")
        self.board("codex-1", "claim", given="c1 fails — Table 2 gives 1.3 (codex-1-1)\nc7 holds — x\n")
        self.board("codex-2", "claim", given="c1: partly: true of one task\n")
        said = self.board("codex-2", SHAREDNET_FIRST_TURN="relay")
        self.assertIn("codex-1-1 · [numbers high] p. 1, abstract — “a gain", said)
        self.assertIn("c1 partly (codex-1 says fails, codex-2) · We gain 3.1 points", said)
        self.assertRegex(said, r"numbers \(.*\): 1, looked at by codex-1\n")
        self.assertRegex(said, r"ai-writing \(.*\): 1, looked at by codex-1\n")
        self.assertRegex(said, r"reference \(.*\): 0, looked at by codex-1\n")
        self.assertRegex(said, r"theory \(.*\): 0, nobody has looked\n")
        self.assertIn("of no kind yet: 1", said)
        self.assertIn("3 stand, 0 of them seen by a second reviewer; critical or high and seen by nobody but who found them: codex-1-1", said)
        # Somebody who sees it for themselves is a second reviewer of it.
        self.board("codex-2", "yes", given="codex-1-1 — worked out again\n")
        self.assertIn("3 stand, 1 of them seen by a second reviewer\n", self.board("codex-2", SHAREDNET_FIRST_TURN="relay"))

    def test_lines_that_are_one_problem_are_joined_under_the_first(self):
        self.two()
        self.view("codex-1", "codex-2")
        said = self.board("codex-2", "same", given="codex-1-1 codex-2-1\ncodex-1-2, codex-9-9\ncodex-2-2\n")
        self.assertIn("Not joined, not on the board: codex-9-9", said)
        self.assertIn("Not joined, one id alone: codex-2-2", said)
        self.assertIn("3 stand", said)
        self.assertIn("codex-1-1, codex-1-2, codex-2-2", self.board("codex-1"))
        shown = self.board("codex-1", "show", "codex-1-1")
        self.assertIn("prints a mean of 3.4", shown)
        self.assertIn("codex-2-1: p. 3 — the mean in Table 2 is 3.4", shown)

    def test_a_doubt_reaches_who_found_it_and_stands_until_one_gives_way(self):
        self.two()
        self.view("codex-1", "codex-2")
        self.board("codex-1")
        self.assertIn("codex-8-8 is not on the board", self.board("codex-2", "no", given="codex-1-2 — p. 7 fits an effect for each chain\ncodex-8-8 — x\n"))
        said = self.board("codex-1")
        self.assertIn("codex-2 on codex-1-2 (does not hold): p. 7 fits an effect for each chain", said)
        self.assertIn("not agreed on: codex-1-2", said)
        self.board("codex-1", "on", given="codex-1-2 — not for Table 4\n")
        self.board("codex-2", "yes", given="codex-1-2 — right, Table 4 has none\n")
        self.assertNotIn("not agreed on", self.board("codex-1"))
        # One's own is withdrawn, and stands no more.
        self.assertIn("3 stand", self.board("codex-2", "no", given="codex-2-2 — p. 9 tests it\n"))


class Reading(InFolder):
    """What an agent's terminal cuts out of a long print is never seen: the paper comes in parts that are not cut."""

    def parts(self):
        tool = lambda *numbers: subprocess.run([sys.executable, "-B", str(self.root / "kit" / "read.py"), *numbers], cwd=self.root, capture_output=True, text=True)
        (self.root / "kit").mkdir(exist_ok=True)
        for name in ("read.py", "prepare.py", "readers.py"):
            (self.root / "kit" / name).write_text((TOOLS / name).read_text())
        first = tool().stdout
        return [first, *[tool(str(number)).stdout for number in range(2, int(re.search(r"\[part 1 of (\d+)\]", first)[1]) + 1)]]

    def test_every_page_is_there_once_and_no_part_is_too_long_to_print(self):
        (self.root / "pages").mkdir()
        words = [f"word{number}" for number in range(12_000)]
        for page in range(3):
            # A page set as one line, as some PDFs give, is cut between its sentences.
            (self.root / "pages" / f"p-{page + 1:02d}.txt").write_text(" ".join(words[page * 4000:(page + 1) * 4000]).replace("9 ", "9. "))
        made = self.parts()
        self.assertGreater(len(made), 2)
        self.assertTrue(all(len(part.encode()) < 29_000 for part in made), [len(part) for part in made])
        self.assertEqual([word.strip(".") for part in made for word in part.split() if re.match(r"word\d", word)], words)
        self.assertEqual(["That was the whole paper." in part for part in made], [False] * (len(made) - 1) + [True])

    def test_a_source_is_read_in_its_own_order_with_its_line_numbers(self):
        paper = self.root / "paper"
        paper.mkdir()
        (paper / "main.tex").write_text("\\documentclass{article}\n\\begin{document}\n% a note to self\n\\input{method}\nEnd.\n")
        (paper / "method.tex").write_text("We use Adam.\n")
        (self.root / "checks" / "paper.json").write_text(json.dumps({"main": "paper/main.tex"}))
        said = self.parts()[0]
        self.assertIn("== paper/main.tex\n1\t\\documentclass", said)
        self.assertIn("5\tEnd.", said)
        self.assertIn("== paper/method.tex\n1\tWe use Adam.", said)
        self.assertNotIn("a note to self", said)


class Assemble(InFolder):
    def setUp(self):
        super().setUp()
        paper = self.root / "paper"
        paper.mkdir()
        (paper / "main.tex").write_text(TEX)
        env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"}
        git = lambda *command: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *command], cwd=paper, check=True, capture_output=True, env=env)
        git("init", "-q", "-b", "given"), git("add", "-A"), git("commit", "-qm", "given"), git("checkout", "-qb", "fixes")
        (paper / "main.tex").write_text(TEX.replace("We we use", "We use"))
        git("commit", "-qam", "typo")
        (self.root / "checks" / "paper.json").write_text(json.dumps({"pages": 4, "source": "attached"}))
        (self.root / "findings").mkdir()
        (self.root / "areas.md").write_text("| Area | Where | Readers | Read |\n| --- | --- | --- | --- |\n| Method | paper/main.tex:4 | codex-1 | yes |\n")
        (self.root / "claims.json").write_text(json.dumps([{"claim": "We gain 3.1 points", "where": "abstract", "verdict": "fails", "because": "Table 1 gives 1.3", "findings": ["codex-1-1"]}, {"claim": "Adam is used", "where": "Method", "verdict": "holds", "because": "the script sets it"}]))
        self.said({"add": "codex-1-1", "by": "codex-1", "text": "paper/main.tex:3 — a"}, {"add": "codex-1-2", "by": "codex-1", "text": "c"}, {"on": "codex-1-2", "by": "codex-1", "holds": False, "said": "d"})

    def said(self, *events):
        with (self.root / "board.jsonl").open("a") as board:
            board.write("".join(json.dumps(event) + "\n" for event in events))

    def run_it(self, *flags, **changes):
        (self.root / "findings" / "codex-1-1.json").write_text(json.dumps({**FINDING, **changes}))
        done = subprocess.run([sys.executable, str(TOOLS / "assemble.py"), *flags], cwd=self.root, capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def test_a_good_review_is_delivered_whole(self):
        code, said = self.run_it("--final")
        self.assertEqual(code, 0, said)
        held = json.loads((self.root / "deliverables" / "findings.json").read_text())
        self.assertEqual((held["suspected"], held["dismissed"], held["corrected_lines"], held["findings"][0]["id"]), (2, 1, 1, "F-01"))
        self.assertEqual(held["unfinished"], [])
        self.assertIn("F-01 · high", (self.root / "deliverables" / "report.md").read_text())
        self.assertIn("# Paper review\n\n1 serious problem.\n", (self.root / "deliverables" / "report.md").read_text())
        patch = (self.root / "deliverables" / "fixes.patch").read_text()
        self.assertIn("+\\section{Method} See Table~\\ref{t}. We use Adam", patch)

    def test_the_file_says_what_is_unfinished_and_only_the_final_run_says_so(self):
        held = lambda: json.loads((self.root / "deliverables" / "findings.json").read_text())
        self.run_it()
        self.assertNotIn("unfinished", held())
        self.said({"add": "codex-1-3", "by": "codex-1", "text": "paper/main.tex:3 — not written out"})
        code, said = self.run_it("--final")
        self.assertEqual((code, len(held()["unfinished"])), (1, 1), said)
        self.assertIn(held()["unfinished"][0], said)
        self.assertRegex(held()["unfinished"][0], "^OPEN   codex-1-3 ")

    def test_small_things_stand_apart(self):
        self.assertEqual(self.run_it(severity="low")[0], 0)
        report = (self.root / "deliverables" / "report.md").read_text()
        self.assertIn("1 smaller thing.\n", report)
        self.assertRegex(report, r"Nothing found that has to change before you submit\.\n(.|\n)*## Smaller things\n\n- F-01 · low")
        self.assertNotIn("## The rest", report)

    def test_which_claims_hold_is_delivered_and_the_end_waits_for_it(self):
        self.assertEqual(self.run_it("--final")[0], 0)
        held = self.delivered()
        self.assertEqual([(each["verdict"], each["findings"]) for each in held["claims"]], [("fails", ["codex-1-1"]), ("holds", [])])
        self.assertEqual(held["areas"][0]["checked"], "yes")
        self.assertIn("1 of 2 hold as written", (self.root / "deliverables" / "report.md").read_text())
        unnamed = {"claim": "c", "where": "w", "verdict": "partly", "because": "b", "findings": ["codex-9-9"]}
        for claims, words in (([unnamed], "no finding is named"), ([{**unnamed, "verdict": "maybe"}], "a verdict of"), ({}, "claims.json: a list"), (None, "nobody has said which")):
            (self.root / "claims.json").unlink(missing_ok=True)
            if claims is not None:
                (self.root / "claims.json").write_text(json.dumps(claims))
            code, said = self.run_it("--final")
            self.assertEqual(code, 1, words)
            self.assertIn(words, said)
            self.assertEqual(len(self.delivered()["findings"]), 1)

    def test_what_stands_and_is_not_written_out_holds_the_end(self):
        self.said({"add": "codex-2-1", "by": "codex-2", "text": "p. 3 — the same"}, {"add": "codex-2-2", "by": "codex-2", "text": "p. 7 — another"})
        code, said = self.run_it("--final")
        self.assertEqual(code, 1)
        self.assertEqual(re.findall(r"(?m)^OPEN   (\S+)", said), ["codex-2-1", "codex-2-2"])
        self.said({"same": ["codex-1-1", "codex-2-1"], "by": "codex-2"}, {"on": "codex-2-2", "by": "codex-2", "holds": False, "said": "p. 9 has it"})
        code, said = self.run_it("--final")
        self.assertEqual(code, 0, said)
        self.assertEqual((self.delivered()["suspected"], self.delivered()["dismissed"], self.delivered()["findings"][0]["proved_by"]), (3, 2, "codex-2"))
        self.assertEqual([(line["id"], line["state"]) for line in self.delivered()["board"]], [("codex-1-1", "written"), ("codex-1-2", "withdrawn"), ("codex-2-1", "joined"), ("codex-2-2", "withdrawn")])
        # What each of them wrote goes to the authors as it was written, the one that was joined too.
        self.assertEqual([(line["by"], line["text"]) for line in self.delivered()["findings"][0]["lines"]][-1], ("codex-2", "p. 3 — the same"))
        report = (self.root / "deliverables" / "report.md").read_text()
        self.assertIn("- F-01 · codex-2: p. 3 — the same", report)
        self.assertNotIn("no other checked it", report)
        # A finding goes by its line on the board.
        (self.root / "findings" / "codex-7-1.json").write_text(json.dumps(FINDING))
        self.assertIn("the board has no codex-7-1", self.run_it()[1])

    def test_a_line_that_says_all_is_a_finding_and_the_claims_come_from_the_board(self):
        (self.root / "claims.json").unlink()
        (self.root / "pages").mkdir(exist_ok=True)
        (self.root / "pages" / "p-01.txt").write_text("We report a gain of\n3.1 points overall.")
        self.said({"add": "codex-2-1", "by": "codex-2", "kind": "numbers", "severity": "high", "sort": "error", "text": "p. 1, abstract — “a gain of 3.1 points” is 1.3 in Table 2. Read twice. Fix: “a gain of 1.3 points”."},
                  {"claim": "c1", "by": "codex-1", "text": "We gain 3.1 points", "where": "abstract"}, {"claim": "c2", "by": "codex-1", "text": "Nobody looked at it", "where": "p. 9"},
                  {"claim": "c1", "by": "codex-2", "verdict": "fails", "because": "Table 2 gives 1.3 (codex-2-1)"})
        code, said = self.run_it("--final")
        self.assertEqual(code, 0, said)
        held = self.delivered()
        line = next(each for each in held["findings"] if each["suspect"] == "codex-2-1")
        self.assertEqual((line["severity"], line["category"], line["page"], line["quote"], line["fix"]), ("high", "numbers", 1, ["a gain of 3.1 points"], "“a gain of 1.3 points”."))
        self.assertNotIn("Fix:", line["summary"])
        self.assertEqual([(each["claim"], each["verdict"], each["findings"]) for each in held["claims"]], [("We gain 3.1 points", "fails", ["codex-2-1"])])

    def test_what_more_of_them_found_by_themselves_comes_first(self):
        self.said({"add": "codex-2-1", "by": "codex-2", "text": "p. 3 — b"}, {"add": "codex-3-1", "by": "codex-3", "text": "p. 3 — the same b"}, {"same": ["codex-2-1", "codex-3-1"], "by": "codex-3"})
        (self.root / "findings" / "codex-2-1.json").write_text(json.dumps(FINDING))
        self.assertEqual(self.run_it("--final")[0], 0)
        self.assertEqual([each["suspect"] for each in self.delivered()["findings"]], ["codex-2-1", "codex-1-1"])

    def test_where_reviewers_differ_both_are_heard(self):
        (self.root / "views").mkdir()
        (self.root / "views" / "codex-2.md").write_text("The gain rests on one task.\n")
        self.said({"on": "codex-1-1", "by": "codex-2", "holds": False, "said": "Table 1 rounds up"})
        self.assertEqual(self.run_it("--final")[0], 0)
        self.assertEqual(self.delivered()["findings"][0]["against"], [{"by": "codex-2", "why": "Table 1 rounds up"}])
        self.assertEqual(self.delivered()["views"], [{"by": "codex-2", "view": "The gain rests on one task."}])
        report = (self.root / "deliverables" / "report.md").read_text()
        self.assertIn("**Reviewer 1.** The gain rests on one task.", report)
        self.assertIn("*Another reviewer does not agree:* Table 1 rounds up", report)
        self.assertNotIn("no other checked it", report)

    def test_the_report_says_which_findings_nobody_else_has_checked(self):
        self.assertEqual(self.run_it("--final")[0], 0)
        self.assertIn("*One reviewer saw this and no other checked it.*", (self.root / "deliverables" / "report.md").read_text())

    def test_what_nobody_could_settle_is_left_as_a_question(self):
        code, said = self.run_it("--final", kind="question", title="The cited chapter may not say 80.3%", summary="It is not open here.", fix="The chapter itself.")
        self.assertEqual(self.delivered()["questions"], [{"question": "The cited chapter may not say 80.3%. It is not open here.", "needs": "The chapter itself."}], said)
        self.assertNotIn("open", [line["state"] for line in self.delivered()["board"]])
        self.assertIn("*What would settle it:* The chapter itself.", (self.root / "deliverables" / "report.md").read_text())

    def test_what_an_agent_got_wrong_is_said_and_what_can_be_read_of_it_delivered(self):
        for changes, words in (({"quote": ["We gain 9 points."]}, "quote is not what"), ({"line": 999}, "which has"), ({"file": "paper/../secret"}, "not in the paper"), ({"file": "supplementary/none.py"}, "not among the supplementary"), ({"page": 9}, "page is a page"), ({"kind": "suggestion"}, "medium at most"), ({"proof": {"how": "h"}}, "proof needs")):
            code, said = self.run_it("--final", **changes)
            self.assertEqual(code, 1, words)
            self.assertIn(words, said)
            self.assertEqual([each["title"] for each in self.delivered()["findings"]], ["t"])
        # Of one that cannot be read, its line on the board is delivered.
        self.assertEqual((self.run_it(summary="")[0], [each["summary"] for each in self.delivered()["findings"]]), (0, ["paper/main.tex:3 — a"]))

    def test_no_line_that_stands_is_lost_when_the_run_is_stopped(self):
        self.said({"add": "codex-2-1", "by": "codex-2", "text": "p. 3 — Lemma 2 needs n > 1; it is used at n = 1. Say so."}, {"add": "codex-2-2", "by": "codex-2", "text": "p. 3 — the gain again"}, {"add": "codex-2-3", "by": "codex-2", "text": "p. 4 — a third"}, {"same": ["codex-2-2", "codex-1-1"], "by": "codex-2"}, {"on": "codex-2-3", "by": "codex-2", "holds": False, "said": "p. 5 has it"})
        code, said = self.run_it("--final")
        self.assertEqual((code, re.findall(r"(?m)^OPEN   (\S+)", said)), (1, ["codex-2-1", "codex-2-2"]))
        # The one written out under the line that was joined is delivered for the line it was joined under.
        self.assertEqual([(each["suspect"], each["title"], each["severity"], each["page"]) for each in self.delivered()["findings"]], [("codex-2-2", "t", "high", 1), ("codex-2-1", "Lemma 2 needs n > 1", "medium", 3)])
        # A claim that names the line that was joined names the one it stands under.
        self.assertEqual(self.delivered()["claims"][0]["findings"], ["codex-2-2"])
        self.assertEqual([(line["id"], line["state"]) for line in self.delivered()["board"]], [("codex-1-1", "joined"), ("codex-1-2", "withdrawn"), ("codex-2-1", "open"), ("codex-2-2", "open"), ("codex-2-3", "withdrawn")])

    def test_edits_are_delivered_with_the_files_they_touch(self):
        edit = {"file": "paper/main.tex", "line": 3, "old": [r"\begin{abstract}We  gain 3.1 points.\end{abstract}"], "new": [r"\begin{abstract}We gain 1.3 points.\end{abstract}"]}
        code, said = self.run_it("--final", edits=[edit])
        self.assertEqual(code, 0, said)
        held = json.loads((self.root / "deliverables" / "findings.json").read_text())
        self.assertEqual(held["findings"][0]["edits"][0]["old"], [TEX.split("\n")[2]])
        self.assertEqual([(each["line"], each["new"][0][:30]) for each in held["corrections"]], [(4, TEX.split("\n")[3][:30])])
        self.assertEqual(json.loads((self.root / "deliverables" / "source.json").read_text()), {"paper/main.tex": TEX})
        # A finding's own edit of a line stands, and the small correction of that line is left out.
        self.run_it(edits=[{**edit, "line": 4, "old": [TEX.split("\n")[3]]}])
        self.assertEqual(json.loads((self.root / "deliverables" / "findings.json").read_text())["corrections"], [])

    def test_the_changes_are_made_in_the_authors_own_copy(self):
        edit = {"file": "paper/main.tex", "line": 3, "old": [TEX.split("\n")[2]], "new": ["% gone"]}
        self.run_it("--final", edits=[edit])
        mine = self.root / "mine"
        mine.mkdir()
        apply = lambda *names: subprocess.run([sys.executable, str(TOOLS / "apply.py"), "deliverables", "mine", *names], cwd=self.root, capture_output=True, text=True)
        (mine / "main.tex").write_bytes(TEX.replace("\n", "\r\n").encode())
        self.assertEqual(apply("F-01").returncode, 0)
        self.assertEqual((mine / "main.tex").read_bytes().decode(), TEX.replace(TEX.split("\n")[2], "% gone").replace("\n", "\r\n"))
        # A copy that changed since the review is left alone.
        self.assertEqual(apply("F-01").returncode, 1)
        self.assertEqual(apply("small").returncode, 0)
        self.assertIn("We use Adam", (mine / "main.tex").read_text())
        self.assertIn("No change for F-09", apply("F-09").stderr)

    def test_an_edit_that_cannot_be_made_is_said(self):
        good = {"file": "paper/main.tex", "line": 2, "old": [r"\begin{document}"], "new": ["x"]}
        for wrong, words in (({"old": ["other"]}, "are not what"), ({"file": "paper/none.tex"}, "of a file of the paper"), ({"new": ["a\nb"]}, "of a file of the paper"), ({"new": good["old"]}, "changes nothing")):
            code, said = self.run_it("--final", edits=[{**good, **wrong}])
            self.assertEqual(code, 1)
            self.assertIn(words, said)
            # What was proved is there though its change is not: the run may end before it is right.
            held = json.loads((self.root / "deliverables" / "findings.json").read_text())["findings"]
            self.assertEqual([each["edits"] for each in held], [[]])
        self.assertIn("change the same words", self.run_it(edits=[good, {**good, "new": ["y"]}])[1])

    def small(self, name, given, fixed):
        """A second file of the paper as given, with a small correction of it on `fixes`."""
        paper = self.root / "paper"
        env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"}
        git = lambda *command: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *command], cwd=paper, check=True, capture_output=True, env=env)
        git("checkout", "-q", "given")
        (paper / name).write_bytes(given)
        git("add", "-A"), git("commit", "-qm", "more"), git("checkout", "-qB", "fixes")
        (paper / name).write_bytes(fixed)
        git("commit", "-qam", "typo")

    def delivered(self, name="findings.json"):
        return json.loads((self.root / "deliverables" / name).read_text())

    def test_a_file_that_is_not_utf8_is_never_offered_back(self):
        self.small("refs.bib", "Gödel teh\n".encode("latin-1"), "Gödel the\n".encode("latin-1"))
        self.assertEqual(self.run_it("--final")[0], 0)
        self.assertEqual((self.delivered()["corrections"], self.delivered("source.json")), ([], {}))
        self.assertTrue((self.root / "deliverables" / "fixes.patch").exists())

    def test_only_the_papers_text_is_offered(self):
        self.small("requirements.txt", b"a\n", b"b\n")
        self.assertEqual(self.run_it("--final")[0], 0)
        self.assertEqual(self.delivered()["corrections"], [])

    def test_a_file_too_large_to_deliver_leaves_its_changes_out(self):
        self.small("refs.bib", b"teh\n" + b"x" * 1_600_000, b"the\n" + b"x" * 1_600_000)
        code, said = self.run_it("--final", edits=[{"file": "paper/main.tex", "line": 3, "old": [TEX.split("\n")[2]], "new": ["y"]}])
        self.assertEqual(code, 0, said)
        self.assertIn("refs.bib is too large", said)
        self.assertEqual((self.delivered()["corrections"], list(self.delivered("source.json"))), ([], ["paper/main.tex"]))

    def test_the_empty_piece_after_the_last_line_is_not_a_line(self):
        count = len(TEX.split("\n"))
        for old, new, kept in (([r"\end{document}", ""], ["x", ""], ([r"\end{document}"], ["x"])), ([""], ["% end", ""], ([], ["% end"])), ([r"\end{document}", ""], ["x"], ([r"\end{document}"], ["x"]))):
            code, said = self.run_it("--final", edits=[{"file": "paper/main.tex", "line": count + 1 - len(old), "old": old, "new": new}])
            self.assertEqual(code, 0, said)
            edit = self.delivered()["findings"][0]["edits"][0]
            self.assertEqual((edit["old"], edit["new"]), kept)

    def test_the_end_waits_for_a_paper_that_compiles_with_every_edit_made(self):
        (self.root / ".tools").mkdir()
        tool = self.root / ".tools" / "tectonic"
        # A compiler that takes any paper but one that says "broken".
        tool.write_text('#!/bin/sh\nfor last; do :; done\n! grep -q broken "$last"\n')
        tool.chmod(0o755)
        (self.root / "checks" / "build.md").write_text("Compiles here (Tectonic 0): yes. 0 undefined\n")
        (self.root / "checks" / "paper.json").write_text(json.dumps({"pages": 4, "source": "attached", "main": "paper/main.tex"}))
        edit = {"file": "paper/main.tex", "line": 2, "old": [r"\begin{document}"]}
        code, said = self.run_it("--final", edits=[{**edit, "new": ["broken"]}])
        self.assertEqual(code, 1)
        self.assertIn("no longer compiles", said)
        self.assertEqual(self.run_it("--final", edits=[{**edit, "new": [r"\begin{document} "]}])[0], 0)

    def test_what_nobody_opened_is_said_in_the_report_and_holds_nothing_up(self):
        with (self.root / "areas.md").open("a") as table:
            table.write("| Page 4 | pages/p-04 |  |  |\n| The conclusions | the whole paper |  |  |\n")
        self.assertEqual(self.run_it("--final")[0], 0)
        report = (self.root / "deliverables" / "report.md").read_text()
        self.assertIn("| Page 4 | not read |", report)
        self.assertNotIn("The conclusions", report)


if __name__ == "__main__":
    unittest.main()
