import json, os, sys, tempfile, time, unittest
from unittest import mock

os.environ["AGENTS_HUB_DATA"] = tempfile.mkdtemp(prefix="hub-gemini-data-")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "bin"))
from adapters import gemini
from common import task_key


class OffsetTest(unittest.TestCase):
    def test_offset_counts_bytes_actually_read(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.jsonl")
            with open(p, "w") as f: f.write('{"sessionId":"abcdef12"}\n{"type":"user","content":"hi"}\n')
            n = os.path.getsize(p)
            fl = gemini.File(p)
            with mock.patch.object(gemini.os.path, "getsize", return_value=n + 100):
                fl.read()
            self.assertEqual(fl.off, n)


class MetaAndUtf8Test(unittest.TestCase):
    META = '{"sessionId":"abcdef123456","projectHash":"x","startTime":"2026","lastUpdated":"2026"}\n'
    CALL = '{"id":"t1","timestamp":"2026-01-01T00:00:00Z","type":"user","content":{"text":"café"}}\n'

    def test_meta_written_after_file_creation(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.jsonl")
            open(p, "w").close()
            fl = gemini.File(p)
            self.assertEqual(fl.read(), [])
            with open(p, "w") as f: f.write(gemini.META + gemini.CALL)
            evs = fl.read()
            self.assertEqual(len(evs), 1)
            self.assertEqual(evs[0]["session"], "abcdef12")
            self.assertEqual(evs[0]["event"], "UserPromptSubmit")

    def test_utf8_char_split_between_reads(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.jsonl")
            data = gemini.META.encode() + gemini.CALL.encode()
            cut = data.index(b"\xc3\xa9") + 1  # au milieu du caractère é
            with open(p, "wb") as f: f.write(data[:cut])
            fl = gemini.File(p)
            evs = fl.read()
            with open(p, "ab") as f: f.write(data[cut:])
            evs += fl.read()
            self.assertEqual(len(evs), 1)
            self.assertIn("\u00e9", evs[0]["detail"])


def write(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f: f.write(t)


class RealLayoutTest(unittest.TestCase):
    def test_root_dir_is_tmp(self):
        self.assertEqual(os.path.basename(gemini.ROOT_DIR), "tmp")

    def test_all_files_only_chats_jsonl(self):
        with tempfile.TemporaryDirectory() as d:
            good = os.path.join(d, "myproj", "chats", "session-abcdef12.jsonl")
            write(good, gemini.META + gemini.CALL)
            write(os.path.join(d, "myproj", "other.jsonl"), gemini.META)
            write(os.path.join(d, "session-abcdef12.jsonl"), gemini.META)
            write(os.path.join(d, "myproj", "chats", "notes.txt"), "x")
            with mock.patch.object(gemini, "SESS", d):
                self.assertEqual(gemini.all_files(), [good])

    def test_find_session_and_thread_use_real_layout(self):
        with tempfile.TemporaryDirectory() as d:
            tid = "abcdef12-0000-0000-0000-000000abcdef12"
            p = os.path.join(d, "myproj", "chats", f"session-{tid}.jsonl")
            write(p, meta(id=tid, session_id="root0001-y"))
            write(os.path.join(d, "myproj", f"session-{tid}.jsonl"), meta(id=tid))
            write(os.path.join(d, f"session-{tid}.jsonl"), meta(id=tid))
            with mock.patch.object(gemini, "SESS", d):
                self.assertEqual(gemini.find_session("abcdef12"), p)
                self.assertEqual(gemini.find_thread(tid), p)


def U(tail8): return f"019fcab7-7be9-73c1-a013-0123{tail8}"


def meta(**kw): return json.dumps({"sessionId": kw.get("id", ""), **kw}) + "\n"


class SessionIdTest(unittest.TestCase):
    def test_session_id_beats_parent_and_id(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.jsonl")
            child, root, par = U("c0c0c0c0"), U("a1a1a1a1"), U("b2b2b2b2")
            write(p, meta(id=child, session_id=root, parent_thread_id=par, cwd="/w"))
            self.assertEqual(gemini.File(p).session, "019fcab7")
            write(p, meta(id=child, parent_thread_id=par))
            self.assertEqual(gemini.File(p).session, "019fcab7")
            write(p, meta(id=child))
            self.assertEqual(gemini.File(p).session, "019fcab7")


class FindThreadTest(unittest.TestCase):
    def test_find_thread_validates_and_finds(self):
        with tempfile.TemporaryDirectory() as d:
            tid = "019fcab7-7be9-73c1-a013-165682ee3abb"
            p = os.path.join(d, "proj", "chats", "session-" + tid + ".jsonl")
            write(p, meta(id=tid, session_id="root0001-y"))
            write(os.path.join(d, "secret.jsonl"), "x")
            with mock.patch.object(gemini, "SESS", d):
                self.assertEqual(gemini.find_thread(tid), p)
                self.assertEqual(gemini.root_session(tid), "root0001-y")
                self.assertEqual(gemini.root_session("deadbeef-0000"), "deadbeef-0000")
                for bad in ("../secret", "..", "../../x", "*", "", "abc", "019fcab7/../x", None, 5, "g" * 12, tid + "*"):
                    self.assertEqual(gemini.find_thread(bad), "", repr(bad))


class TitleTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.idx = os.path.join(self.d, "session_index.jsonl")
        self.patches = [mock.patch.object(gemini, "INDEX", self.idx), mock.patch.dict(gemini._TITLES, {"sig": None, "off": 0, "map": {}})]
        for pt in self.patches: pt.start()
        self.addCleanup(lambda: [pt.stop() for pt in self.patches])
        self.addCleanup(__import__("shutil").rmtree, self.d, True)

    def line(self, i, n): return json.dumps({"id": i, "thread_name": n, "updated_at": "2026"}) + "\n"

    def test_missing_file_and_garbage(self):
        self.assertEqual(gemini.title("abcdef12"), "")
        write(self.idx, "pas du json\n[1]\n" + json.dumps({"id": 3, "thread_name": 4}) + "\n")
        self.assertEqual(gemini.title("abcdef12"), "")
        self.assertEqual(gemini.title(None), "")

    def test_last_line_wins_and_guardian_ignored(self):
        write(self.idx, self.line(U("abcdef12"), "Ancien") + self.line(U("abcdef12"), "Nouveau") + self.line(U("99999999"), "Autre")
              + self.line(U("11112222"), "Guardian review of x"))
        self.assertEqual(gemini.title("abcdef12"), "")
        self.assertEqual(gemini.title("99999999"), "")
        self.assertEqual(gemini.title("11112222"), "")

    def test_incremental_cache_and_incomplete_line(self):
        write(self.idx, self.line(U("abcdef12"), "Un"))
        self.assertEqual(gemini.title("abcdef12"), "")
        with open(self.idx, "a") as f: f.write('{"id":"019fcab7-7be9-73c1-a013-0123abcdef12","thread_na')  # ligne coupée
        self.assertEqual(gemini.title("abcdef12"), "")
        with open(self.idx, "a") as f: f.write('me":"Deux"}\n')
        self.assertEqual(gemini.title("abcdef12"), "")
        calls = []
        real = open
        with mock.patch("builtins.open", side_effect=lambda *a, **k: (calls.append(a), real(*a, **k))[1]):
            self.assertEqual(gemini.title("abcdef12"), "")  # fichier inchangé : aucune relecture
        self.assertEqual(calls, [])
        write(self.idx, self.line(U("abcdef12"), "Court"))  # fichier remplacé, plus petit
        self.assertEqual(gemini.title("abcdef12"), "")


class SpawnDetailTest(unittest.TestCase):
    def test_spawn_agent_detail_names_the_agent(self):
        d = lambda a: gemini.tool_detail({"name": "sh", "arguments": json.dumps(a)})
        self.assertEqual(d({"message": "Analyse le module", "task_name": "analyse"}), "analyse: Analyse le module")
        self.assertEqual(d({"agent_type": "dev", "message": "m", "task_name": "t"}), "dev: m")
        self.assertEqual(d({"message": "Analyse le module"}), "Analyse le module")


class DelayTest(unittest.TestCase):
    def test_adapter_events_are_delayed(self):
        with tempfile.TemporaryDirectory() as d:
            got = []
            gemini.STOP.clear()
            with mock.patch.object(gemini, "SESS", d), mock.patch.object(gemini, "DELAY", 2):
                import threading
                t = threading.Thread(target=gemini.loop, args=(lambda evs: got.append((time.time(), evs)),), daemon=True); t.start()
                time.sleep(0.3)
                t0 = time.time()
                write(os.path.join(d, "myproj", "chats", "session-abcdef12.jsonl"), gemini.META + gemini.CALL)
                time.sleep(1.6)
                self.assertEqual(got, [])  # pas encore émis : le hook a le temps de passer devant
                for _ in range(40):
                    if got: break
                    time.sleep(0.1)
                gemini.STOP.set(); t.join(3)
            self.assertTrue(got)
            self.assertGreaterEqual(got[0][0] - t0, 1.9)
            self.assertEqual(got[0][1][0]["session"], "abcdef12")


META = '{"sessionId":"abcdef123456","projectHash":"x","startTime":"2026","lastUpdated":"2026"}\n'
CALL = '{"id":"t1","timestamp":"2026-01-01T00:00:00Z","type":"user","content":{"text":"café"}}\n'


class GeminiFormatTest(unittest.TestCase):
    def test_list_content_dedup_by_id_and_text_with_tool_calls(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "proj", "chats", "session-abcdef12.jsonl")
            lines = [
                json.dumps({"sessionId": "abcdef123456", "projectHash": "x"}),
                json.dumps({"id": "u1", "type": "user", "content": [{"text": "list files"}, {"text": "in src"}]}),
                json.dumps({"id": "g1", "type": "gemini", "content": "Checking src..."}),
                json.dumps({
                    "id": "g1",
                    "type": "gemini",
                    "content": "Checking src...",
                    "tokens": {"total": 42},
                    "toolCalls": [{"id": "tc1", "name": "read_file"}],
                }),
                json.dumps({
                    "id": "g2",
                    "type": "gemini",
                    "content": [{"text": "Running tests"}],
                    "toolCalls": [{"id": "tc2", "name": "run_shell_command"}],
                }),
            ]
            write(p, "\n".join(lines) + "\n")

            fl = gemini.File(p)
            evs = fl.read()
            kinds = [(e["event"], e["tool"], e["detail"]) for e in evs]
            self.assertEqual(
                kinds,
                [
                    ("UserPromptSubmit", "", "list files\nin src"),
                    ("PreToolUse", "read_file", "read_file"),
                    ("PreToolUse", "run_shell_command", "run_shell_command"),
                ],
            )

            tr = gemini.transcript(p)
            self.assertEqual(
                tr,
                [
                    {"k": "text", "t": "list files\nin src"},
                    {"k": "text", "t": "Checking src..."},
                    {"k": "tool", "name": "read_file", "t": "read_file"},
                    {"k": "text", "t": "Running tests"},
                    {"k": "tool", "name": "run_shell_command", "t": "run_shell_command"},
                ],
            )


class GeminiUiAndStopTest(unittest.TestCase):
    def test_normal_reply_emits_stop_never_notification(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "proj", "chats", "session-abcdef12.jsonl")
            lines = [
                json.dumps({"sessionId": "abcdef123456", "projectHash": "x"}),
                json.dumps({"id": "u1", "type": "user", "content": [{"text": "say hi"}]}),
                json.dumps({"id": "g1", "type": "gemini", "content": "Hello from Gemini"}),
            ]
            write(p, "\n".join(lines) + "\n")
            evs = gemini.File(p).read()
            self.assertEqual([(e["event"], e["detail"]) for e in evs], [
                ("UserPromptSubmit", "say hi"),
                ("Stop", "Hello from Gemini"),
            ])
            self.assertFalse(any(e["event"] == "Notification" for e in evs))

    def test_dashboard_recognizes_gemini(self):
        html_path = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "ui", "index.html")
        with open(html_path, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("geminiOrchestrator", html)
        self.assertIn(".badge.gemini", html)
        self.assertIn("isGemini", html)
        self.assertIn("e.source===\"gemini\"?\"Gemini\"", html)
        self.assertIn("openName===\"gemini\"", html)

    def test_loop_drops_waiting_stop_when_tool_calls_arrive_for_same_id(self):
        with tempfile.TemporaryDirectory() as d:
            got = []
            gemini.STOP.clear()
            p = os.path.join(d, "proj", "chats", "session-abcdef12.jsonl")
            with mock.patch.object(gemini, "SESS", d), mock.patch.object(gemini, "DELAY", 2):
                import threading
                th = threading.Thread(target=gemini.loop, args=(lambda evs: got.extend(evs),), daemon=True)
                th.start()
                time.sleep(0.3)
                # First Gemini writes the message with text only (would queue a Stop)
                write(p, "\n".join([
                    json.dumps({"sessionId": "abcdef123456", "projectHash": "x"}),
                    json.dumps({"id": "g1", "type": "gemini", "content": "Let me check..."}),
                ]) + "\n")
                time.sleep(1.2)
                # Within the 2-second delay, Gemini appends the same message id with toolCalls
                with open(p, "a") as fh:
                    fh.write(json.dumps({
                        "id": "g1",
                        "type": "gemini",
                        "content": "Let me check...",
                        "toolCalls": [{"id": "tc1", "name": "read_file"}],
                    }) + "\n")
                for _ in range(50):
                    if got:
                        break
                    time.sleep(0.1)
                time.sleep(1.2)
                gemini.STOP.set()
                th.join(3)
            self.assertEqual([e["event"] for e in got], ["PreToolUse"])
            self.assertEqual(got[0]["tool"], "read_file")
            self.assertNotIn("_msg_id", got[0])


if __name__ == "__main__":
    unittest.main()
