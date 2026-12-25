import io, json, os, signal, subprocess, sys, tarfile, tempfile, time, unittest, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / "tools"
sys.dont_write_bytecode = True
sys.path.insert(0, str(TOOLS))
import prepare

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
        prepare.areas([path], [], {}, {"pages": 1})
        self.assertIn("| paper/said.tex:4, paper/said.tex:9 |", (self.root / "areas.md").read_text())
        prepare.areas([path], [], {}, {"pages": 1}, ["impact"])
        self.assertNotIn("What the text says of its results", (self.root / "areas.md").read_text())

    def test_the_areas_follow_what_was_asked_for(self):
        rows = lambda *focus: prepare.areas([], [], {"k": ()}, {"pages": 1}, *focus) and (self.root / "areas.md").read_text()
        (self.root / "checks" / "references.md").write_text("1 cited entry\n\n- not found: `k` (refs.bib:1) nearest: nothing\n")
        everything = ["Is there such a work: `k`", "References 1 to 1", "Numbers that must agree", "What is new here", "Its strongest result", "Who would use this", "Passages that read as if a model"]
        for wanted in everything:
            self.assertIn(wanted, rows())
        for focus, kept in (("correctness", everything[:3]), ("impact", everything[3:6]), ("writing", everything[6:])):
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

    def test_a_work_no_service_knows_is_an_area_of_its_own(self):
        held = prepare.ROOT, prepare.CHECKS
        with tempfile.TemporaryDirectory() as folder:
            prepare.ROOT, prepare.CHECKS = Path(folder), Path(folder) / "checks"
            prepare.CHECKS.mkdir()
            try:
                def rows(unknown):
                    (prepare.CHECKS / "references.md").write_text("40 cited entries\n\n- differs: `a` (refs.bib:1) authors\n" + "".join(f"- {'not found' if n % 2 else 'not looked up'}: `k{n}` (refs.bib:{n}) nearest: nothing\n" for n in range(unknown)))
                    prepare.areas([], [], {f"k{n}": () for n in range(40)}, {"pages": 1})
                    return [line for line in (Path(folder) / "areas.md").read_text().split("\n") if "Is there such a work" in line]
                self.assertEqual(rows(0), [])
                self.assertEqual(rows(1), ["| Is there such a work: `k0` | checks/references.md |  |  |"])
                self.assertEqual(len(rows(4)), 2)
                self.assertEqual(len(rows(40)), 10)
            finally:
                prepare.ROOT, prepare.CHECKS = held

    def test_an_entry_under_the_right_title_with_a_wrong_author_is_said(self):
        titles = {"2501.04227": ("Agent Laboratory: Using LLM Agents as Research Assistants", ["Schmidgall", "Su", "Wang"])}
        entry = lambda author: ("k", "@article{k, title={{Agent Laboratory: Using LLM Agents as Research Assistants}}, author={%s and Yusheng Su and Ze Wang and others}, journal={arXiv preprint arXiv:2501.04227}}" % author, "refs.bib:1")
        self.assertEqual(prepare.look_up(entry("Samuel Schmidgall"), titles)[0], "found")
        verdict, detail = prepare.look_up(entry("Daniel Schmidhuber"), titles)
        self.assertEqual(verdict, "differs")
        self.assertIn("Schmidgall", detail)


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
        (self.root / "suspects.md").write_text("SUSPECT codex-1-1 paper/main.tex:3 — a\nPROVED codex-1-1 — b\nSUSPECT codex-1-2 x — c\nDISMISSED codex-1-2 — d\n")

    def run_it(self, *flags, **changes):
        (self.root / "findings" / "codex-1-1.json").write_text(json.dumps({**FINDING, **changes}))
        done = subprocess.run([sys.executable, str(TOOLS / "assemble.py"), *flags], cwd=self.root, capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def test_a_good_review_is_delivered_whole(self):
        code, said = self.run_it("--final")
        self.assertEqual(code, 0, said)
        held = json.loads((self.root / "deliverables" / "findings.json").read_text())
        self.assertEqual((held["suspected"], held["dismissed"], held["corrected_lines"], held["findings"][0]["id"]), (2, 1, 1, "F-01"))
        self.assertIn("F-01 · high", (self.root / "deliverables" / "report.md").read_text())
        patch = (self.root / "deliverables" / "fixes.patch").read_text()
        self.assertIn("+\\section{Method} See Table~\\ref{t}. We use Adam", patch)

    def test_what_an_agent_got_wrong_is_said_and_not_delivered(self):
        for changes, words in (({"quote": ["We gain 9 points."]}, "quote is not what"), ({"line": 999}, "which has"), ({"file": "paper/../secret"}, "not in the paper"), ({"file": "supplementary/none.py"}, "not among the supplementary"), ({"proved_by": "codex-1"}, "their own suspect"), ({"page": 9}, "page is a page"), ({"kind": "suggestion"}, "medium at most"), ({"proof": {"how": "h"}}, "proof needs")):
            code, said = self.run_it("--final", **changes)
            self.assertEqual(code, 1, words)
            self.assertIn(words, said)
            self.assertEqual(json.loads((self.root / "deliverables" / "findings.json").read_text())["findings"], [])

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

    def test_open_suspects_and_unread_areas_hold_the_end(self):
        with (self.root / "suspects.md").open("a") as ledger:
            ledger.write("SUSPECT codex-2-1 x — y\n")
        with (self.root / "areas.md").open("a") as table:
            table.write("| Results | x |  |  |\n")
        code, said = self.run_it("--final")
        self.assertEqual(code, 1)
        self.assertIn("OPEN   codex-2-1", said)
        self.assertIn("UNREAD Results", said)
        self.assertEqual(self.run_it()[0], 0)


if __name__ == "__main__":
    unittest.main()
