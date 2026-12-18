from unbarked.models import AuthModel, Route
from unbarked.pack import Pack, RepoFile
from unbarked.retrieve import chunk_pack, rag_fork_input, rag_pack

PY = "import os\n\n@router.get('/a')\ndef a():\n    return 1\n\n\ndef b():\n    return 2\n\nclass C:\n    pass\n"
TS = "import x from 'y'\nexport function f() {\n  return 1\n}\nrouter.get('/z', h)\nconst k = 2\n"


def pack_of(files):
    fs = [RepoFile(p, t, 10) for p, t in sorted(files.items())]
    return Pack(repo="r", commit="c", tier=1, files=fs, text="", total_tokens=len(fs) * 10, nonce="n0nce")


def test_chunk_boundaries_python_and_ts():
    chunks = chunk_pack(pack_of({"a.py": PY, "b.ts": TS}))
    py = [(c.start_line, c.end_line) for c in chunks if c.file == "a.py"]
    ts = [(c.start_line, c.end_line) for c in chunks if c.file == "b.ts"]
    assert py == [(1, 2), (3, 7), (8, 10), (11, 12)]
    assert ts == [(1, 1), (2, 4), (5, 6)]


def test_rag_pack_respects_budget_and_keeps_top_chunk():
    files = {f"m{i}.py": f"def f{i}():\n    return {i}\n" * 3 for i in range(200)}
    files["hit.py"] = "def delete_file(id, user):\n    check_owner(file, user)\n    db.delete(id)\n"
    chunks = chunk_pack(pack_of(files))
    text = rag_pack(chunks, "delete file owner check", budget=400, nonce="n0nce")
    assert "check_owner(file, user)" in text
    assert "<<<FILE n0nce path=hit.py lines=1-3>>>" in text
    from unbarked.tokens import count_tokens

    assert count_tokens([text])[0] <= 400


def test_rag_fork_input_contains_task_not_whole_repo():
    files = {f"m{i}.py": f"def f{i}():\n    return {i}\n" for i in range(50)}
    pack = pack_of(files)
    am = AuthModel(principals=["user"], roles=[], ownership="", guards=[], route_patterns=[], route_files=[], notes="")
    batch = [Route(id="R0001", method="GET", path="/f1", file="m1.py", line=1, decl="def f1():")]
    text = rag_fork_input(pack, am, batch, [], 1, 1, budget=200)
    assert "TASK (fork 1 of 1)" in text and "R0001" in text
    assert text.count("<<<FILE n0nce") < 50


def test_rag_chunks_never_come_from_another_pack():
    import gc

    from unbarked.retrieve import rag_single_input

    for i in range(40):
        a = pack_of({"a.py": f"def only_in_repo_a_{i}():\n    return 1\n"})
        assert f"only_in_repo_a_{i}" in rag_single_input(a, budget=5000)
        del a
        gc.collect()
        b = pack_of({"b.py": f"def only_in_repo_b_{i}():\n    return 2\n"})
        text = rag_single_input(b, budget=5000)
        assert f"only_in_repo_b_{i}" in text and "only_in_repo_a" not in text
        del b
        gc.collect()
