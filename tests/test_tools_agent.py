import json

from unbarked.llm import LLMResult
from unbarked.models import AuthModel, CallLog, Route
from unbarked.pack import Pack, RepoFile
from unbarked.tools_agent import _trim, run_fork

FILES = {"api/files.py": "def get_file(id, user):\n    check_owner(f, user)\n\ndef del_file(id, user):\n    db.delete(id)\n"}
AM = AuthModel(principals=["user"], roles=[], ownership="", guards=[], route_patterns=[], route_files=[], notes="")
BATCH = [Route(id="R0002", method="DELETE", path="/files/{id}", file="api/files.py", line=4, decl="def del_file")]
SUBMIT = {"verdicts": [{"route_id": "R0002", "status": "flagged", "invariant": "owner", "enforcement": [],
                        "violation": "no owner check", "request_shape": "DELETE /files/9", "evidence": [], "siblings": []}],
          "extra_routes": []}


def pack():
    fs = [RepoFile(p, t, 10) for p, t in FILES.items()]
    return Pack(repo="r", commit="c", tier=1, files=fs, text="", total_tokens=10, nonce="n")


def call(name, args, cid):
    return {"type": "function_call", "call_id": cid, "name": name, "arguments": json.dumps(args)}


class ScriptedSavant:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.requests = []

    async def respond(self, input, *, label, tools=None, tool_choice=None, **kw):
        self.requests.append({"input": json.loads(json.dumps(input)), "tool_choice": tool_choice, "tools": tools})
        out = self.outputs.pop(0)
        log = CallLog(label=label, model="fake", response_id="r", input_tokens=1, cached_tokens=0, output_tokens=1,
                      reasoning_tokens=0, latency_s=0, cost_usd=0, ok=True, error=None)
        return LLMResult(response_id="r", text="", parsed=None, log=log, raw={"output": out})


async def test_grep_then_submit():
    sav = ScriptedSavant([[call("grep", {"pattern": "db\\.delete", "glob": "**/*.py"}, "c1")],
                          [call("submit_verdicts", SUBMIT, "c2")]])
    out, logs = await run_fork(BATCH, AM, pack(), savant=sav, unmatched=[], k=1, n=1)
    assert out.verdicts[0].route_id == "R0002" and len(logs) == 2
    second = sav.requests[1]["input"]
    outputs = [i for i in second if i.get("type") == "function_call_output"]
    assert outputs and "api/files.py:5" in outputs[0]["output"]
    assert {t["name"] for t in sav.requests[0]["tools"]} == {"list_dir", "grep", "read_file", "submit_verdicts"}


async def test_read_file_numbers_lines_and_last_turn_forces_submit():
    sav = ScriptedSavant([[call("read_file", {"path": "api/files.py", "start": 4, "end": 5}, "c1")],
                          [{"type": "message", "content": [{"type": "output_text", "text": "thinking"}]}],
                          [call("submit_verdicts", SUBMIT, "c3")]])
    out, _ = await run_fork(BATCH, AM, pack(), savant=sav, unmatched=[], k=1, n=1, max_turns=3)
    assert "5| " in [i for i in sav.requests[1]["input"] if i.get("type") == "function_call_output"][0]["output"]
    assert sav.requests[2]["tool_choice"] == {"type": "function", "name": "submit_verdicts"}
    assert len(out.verdicts) == 1


async def test_no_submit_returns_empty_forkout():
    sav = ScriptedSavant([[{"type": "message", "content": [{"type": "output_text", "text": "x"}]}]] * 2)
    out, _ = await run_fork(BATCH, AM, pack(), savant=sav, unmatched=[], k=1, n=1, max_turns=2)
    assert out.verdicts == []


def test_trim_keeps_latest_outputs_within_window():
    items = [{"role": "user", "content": "task"}]
    for i in range(10):
        items.append({"type": "function_call", "call_id": f"c{i}", "name": "grep", "arguments": "{}"})
        items.append({"type": "function_call_output", "call_id": f"c{i}", "output": "word " * 2000})
    trimmed = _trim(items, window=5000)
    outs = [i["output"] for i in trimmed if i.get("type") == "function_call_output"]
    assert outs[-1].startswith("word") and outs[0].startswith("[trimmed")
    from unbarked.tokens import count_tokens

    assert count_tokens([json.dumps(trimmed)])[0] <= 5000
