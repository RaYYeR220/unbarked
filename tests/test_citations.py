from unbarked.citations import resolve, verify_all
from unbarked.models import Evidence
from unbarked.pack import Pack, RepoFile

FILES = {
    "app/files.py": "def get_file(id, user):\n\tf = db.get(id)\n    if f.owner_id != user.id:\n        raise Forbidden()\n    return f\n",
    "app/admin.py": "def delete_all():\n    db.wipe()\n",
    "app/dup1.py": "return f\n",
    "app/dup2.py": "return f\n",
}


def make_pack() -> Pack:
    files = [RepoFile(p, t, 1) for p, t in sorted(FILES.items())]
    return Pack(repo="r", commit="c", tier=1, files=files, text="", total_tokens=len(files))


def test_exact():
    ev = resolve(Evidence(file="app/files.py", quote="if f.owner_id != user.id:"), make_pack())
    assert (ev.verified, ev.line_start, ev.line_end) == (True, 3, 3)


def test_crlf_and_tabs():
    ev = resolve(Evidence(file="app/files.py", quote="f = db.get(id)\r\n"), make_pack())
    assert (ev.verified, ev.line_start) == (True, 2)
    ev = resolve(Evidence(file="app/files.py", quote="if   f.owner_id   !=  user.id:"), make_pack())
    assert (ev.verified, ev.line_start) == (True, 3)


def test_multiline_first_last():
    q = "if f.owner_id != user.id:\n        raise Forbidden()\n    return f"
    ev = resolve(Evidence(file="app/files.py", quote=q), make_pack())
    assert (ev.verified, ev.line_start, ev.line_end) == (True, 3, 5)
    q2 = "if f.owner_id != user.id:\n  ...\n    return f"
    ev2 = resolve(Evidence(file="app/files.py", quote=q2), make_pack())
    assert (ev2.verified, ev2.line_start, ev2.line_end) == (True, 3, 5)


def test_wrong_file_unique_match_corrected():
    ev = resolve(Evidence(file="app/views.py", quote="db.wipe()"), make_pack())
    assert (ev.verified, ev.file, ev.line_start) == (True, "app/admin.py", 2)


def test_ambiguous_wrong_file_unverified():
    ev = resolve(Evidence(file="app/other.py", quote="return f"), make_pack())
    assert ev.verified is False


def test_absent_quote_unverified():
    ev = resolve(Evidence(file="app/files.py", quote="check_permission(user, f)"), make_pack())
    assert ev.verified is False and ev.line_start is None


def test_verify_all_keeps_order():
    out = verify_all([Evidence(file="app/admin.py", quote="db.wipe()"), Evidence(file="x", quote="nope")], make_pack())
    assert [e.verified for e in out] == [True, False]


def test_cache_never_serves_another_packs_lines():
    import gc

    from unbarked.citations import resolve

    for i in range(60):
        a = Pack(repo="r", commit=f"a{i}", tier=1, files=[RepoFile("x.py", f"value_a_{i} = 1\n", 1)], text="", total_tokens=1)
        assert resolve(Evidence(file="x.py", quote=f"value_a_{i} = 1"), a).verified
        del a
        gc.collect()
        b = Pack(repo="r", commit=f"b{i}", tier=1, files=[RepoFile("x.py", f"value_b_{i} = 2\n", 1)], text="", total_tokens=1)
        assert resolve(Evidence(file="x.py", quote=f"value_b_{i} = 2"), b).verified
        assert not resolve(Evidence(file="x.py", quote=f"value_a_{i} = 1"), b).verified
        del b
        gc.collect()


def test_invented_middle_line_is_not_verified():
    q = "f = db.get(id)\n    if f.owner_id != user.id and not user.is_admin:\n        raise Forbidden()"
    assert resolve(Evidence(file="app/files.py", quote=q), make_pack()).verified is False


def test_tiny_quote_is_not_verified():
    assert resolve(Evidence(file="app/files.py", quote="return"), make_pack()).verified is False
    assert resolve(Evidence(file="app/files.py", quote="f"), make_pack()).verified is False


def test_ellipsis_allows_gap_but_order_matters():
    ok = "def get_file(id, user):\n    ...\n        raise Forbidden()"
    assert resolve(Evidence(file="app/files.py", quote=ok), make_pack()).verified
    wrong_order = "raise Forbidden()\n...\ndef get_file(id, user):"
    assert resolve(Evidence(file="app/files.py", quote=wrong_order), make_pack()).verified is False


def test_truncated_edge_lines_still_verify():
    q = "owner_id != user.id:\n        raise Forbid"
    ev = resolve(Evidence(file="app/files.py", quote=q), make_pack())
    assert (ev.verified, ev.line_start, ev.line_end) == (True, 3, 4)
