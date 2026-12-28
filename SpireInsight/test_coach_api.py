import json
import unittest
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from . import coach_api as api, server


class FakeModel(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.events.append((self.path,self.headers["Authorization"],body))
        code, message = self.server.replies.pop(0)
        self.send_response(code)
        if code==302:
            self.send_header("Location","/redirect")
        self.end_headers()
        self.wfile.write(json.dumps({"choices":[{"message":message,
                        "finish_reason":message.pop("_finish","stop")}]}).encode())


def tool(name="probe_hp",args='{"hp":40}'):
    return dict(tool_calls=[dict(type="function",id="c1",function=dict(name=name,arguments=args))])


class CoachApiTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(api,"CONFIG",Path(tmp.name)/"coach.local.json"))
        mock = self.enterContext(ThreadingHTTPServer(("127.0.0.1",0),FakeModel))
        self.mock = mock
        mock.events, mock.replies = [], []
        thread = threading.Thread(target=mock.serve_forever,kwargs=dict(poll_interval=.02),daemon=True)
        thread.start()
        self.addCleanup(mock.shutdown)
        self.data = dict(enabled=True,base_url=f"http://127.0.0.1:{mock.server_port}/v1",
                         api_key="fake-local-testing-token",model="unit-test")
        self.write()

    def write(self,**changes):
        api.CONFIG.write_text(json.dumps({**self.data,**changes}),encoding="utf8")

    def test_no_implicit_request(self):
        self.assertTrue(api.status()["ready"])
        self.assertNotIn(self.data["api_key"],str(api.status()))
        self.assertNotIn("127.0.0.1",str(api.status()))
        self.write(enabled=False)
        with self.assertRaises(api.CoachError):
            api.ask(92,"为什么",[])
        for url in ("http://example.org","https://x@host","https://host/?key=bad","file:///secret"):
            self.write(base_url=url)
            self.assertFalse(api.status()["ready"])
        self.assertFalse(self.mock.events)

    def test_sidebar_line_breaks(self):
        self.mock.replies=[(200,dict(content="攻</br></br>守")),(200,dict(content="<br />"))]
        self.assertEqual(api.ask(92,"为什么",[])['answer'],"攻\n\n守")
        self.assertTrue(api.ask(92,"为什么",[])['invalid'])

    def test_actual_tool_and_minimal_context(self):
        self.mock.replies=[(200,tool()),(200,dict(content="回复"))]
        out=api.ask(92,"40 血呢？",[])
        self.assertEqual(out["requests"],2)
        self.assertEqual(out["tools"][0]["result"]["hp_after"],40)
        path,auth,body=self.mock.events[1]
        self.assertEqual(path,"/v1/chat/completions")
        self.assertEqual(auth,"Bearer "+self.data["api_key"])
        self.assertEqual(body["messages"][-1]["role"],"tool")
        for forbidden in ("seed","trace_sha256","observation","chosen","terminal",self.data["api_key"]):
            self.assertNotIn(forbidden,json.dumps(body))

    def test_reject_history_and_untrusted_call(self):
        with self.assertRaises(api.CoachError):
            api.ask(92,"question",[dict(role="system",content="hey"),{}])
        self.mock.replies=[(200,tool("read_file"))]
        with self.assertRaises(api.CoachError):
            api.ask(92,"question",[])
        self.assertEqual(len(self.mock.events),1)

    def test_no_redirect_or_raw_error(self):
        for code in [302,401,429,500,200]:
            self.mock.replies=[(code,dict(content=self.data["api_key"]))]
            with self.assertRaises(api.CoachError) as cm:
                api.ask(92,"question",[])
            self.assertNotIn(self.data["api_key"],str(cm.exception))
        self.assertEqual(len(self.mock.events),5)

    def test_late_failure_preserves_successful_tool_without_retry(self):
        for response in [(200,tool("read_file")),(200,dict(tool_calls="invalid")),
                         (500,dict(content=self.data['api_key']))]:
            self.mock.replies=[(200,tool()),response]
            out=api.ask(92,'为什么',[])
            self.assertTrue(out['invalid'])
            self.assertEqual(out['requests'],2)
            self.assertEqual(len(out['tools']),1)
            self.assertEqual(out['tools'][0]['result']['hp_after'],40)
            self.assertNotIn(self.data['api_key'],str(out))
        self.assertEqual(len(self.mock.events),6)

    def test_budget(self):
        self.mock.replies=[(200,tool(args='{}'))]*3
        out=api.ask(92,"question",[])
        self.assertTrue(out["invalid"])
        self.assertEqual(len(out["tools"]),2)
        self.assertEqual(len(self.mock.events),3)
        self.assertNotIn("tools",self.mock.events[-1][-1])
        self.assertIn("已有一项结果",self.mock.events[1][-1]["messages"][0]["content"])
        self.assertIn("工具阶段已结束",self.mock.events[-1][-1]["messages"][0]["content"])
        self.assertNotIn("已有一项结果",self.mock.events[-1][-1]["messages"][0]["content"])
        self.assertEqual(self.mock.events[-1][-1]["messages"][-1]["role"],"tool")

    def test_truncation_keeps_evidence_and_never_executes_partial_call(self):
        self.mock.replies=[(200,tool()),(200,dict(tool(),_finish="length",content="截断"))]
        out=api.ask(92,"40 血呢？",[])
        self.assertTrue(out["invalid"])
        self.assertIn("上限",out["answer"])
        self.assertNotIn("截断",out["answer"])
        self.assertEqual(len(out["tools"]),1)
        self.assertEqual(len(self.mock.events),2)
        self.assertNotIn("thinking",self.mock.events[0][-1])

    def test_flash_budget_only_for_official_api(self):
        for host in ("api.deepseek.com","api.deepseek.com.example.org"):
            self.write(base_url="https://"+host,model="deepseek-flash")
            with patch.object(api,"_request",return_value={"content":""}) as request:
                self.assertTrue(api.ask(92,"为什么",[])["invalid"])
                payload=request.call_args.args[1]
                self.assertEqual(payload.get("thinking"),{"type":"disabled"} if host=="api.deepseek.com" else None)
                self.assertEqual(payload["max_tokens"],1200)

    def test_accidental_key_is_blocked(self):
        key=self.data["api_key"]
        with self.assertRaises(api.CoachError):
            api.ask(92,key,[])
        with self.assertRaises(api.CoachError):
            api.ask(92,"?",[dict(role="user",content=key),dict(role="assistant",content="ok")])
        self.assertFalse(self.mock.events)

    def test_wrong_trace_no_request(self):
        class Sink:
            def send(self,data):
                self.data=data
            def close(self):
                pass
        sink=Sink()
        from . import timeline
        with patch.object(timeline,"TRACE",timeline.TRACE):
            server.worker(sink,"/ask-coach",dict(index=92,trace_sha256="stale",question="?",history=[]),timeline.TRACE)
        self.assertEqual(sink.data[0],422)
        self.assertFalse(self.mock.events)
