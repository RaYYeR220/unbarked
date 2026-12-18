from unbarked.inventory import batch_routes, build_inventory
from unbarked.models import Route, RoutePattern
from unbarked.pack import Pack, RepoFile

FASTAPI = 'from fastapi import APIRouter\nrouter = APIRouter()\n\n@router.get("/files/{id}")\ndef get_file(id): ...\n\n@router.delete("/files/{id}")\ndef del_file(id): ...\n'
EXPRESS = "const r = express.Router()\nr.delete('/items/:id', auth, del)\nr.get('/items', list)\n"
DRF = "router = DefaultRouter()\nrouter.register(r'recipes', RecipeViewSet)\n"


def pack_of(files: dict[str, str]) -> Pack:
    fs = [RepoFile(p, t, 1) for p, t in sorted(files.items())]
    return Pack(repo="r", commit="c", tier=1, files=fs, text="", total_tokens=len(fs))


def pat(regex, globs, m=None, p=None):
    return RoutePattern(regex=regex, globs=globs, method_group=m, path_group=p, note="")


def test_fastapi_routes_with_lines():
    pack = pack_of({"api/files.py": FASTAPI})
    routes, unmatched = build_inventory(pack, [pat(r'@router\.(get|post|put|patch|delete)\("([^"]+)"', ["**/*.py"], 1, 2)])
    assert [(r.method, r.path, r.line) for r in routes] == [("GET", "/files/{id}", 4), ("DELETE", "/files/{id}", 7)]
    assert [r.id for r in routes] == ["R0001", "R0002"]
    assert routes[0].decl == '@router.get("/files/{id}")'
    assert unmatched == []


def test_express_routes():
    pack = pack_of({"server/items.js": EXPRESS})
    routes, _ = build_inventory(pack, [pat(r"\br\.(get|post|put|patch|delete)\('([^']+)'", ["server/*.js"], 1, 2)])
    assert [(r.method, r.path) for r in routes] == [("DELETE", "/items/:id"), ("GET", "/items")]


def test_drf_register_without_method():
    pack = pack_of({"cookbook/urls.py": DRF})
    routes, _ = build_inventory(pack, [pat(r"router\.register\(r?'([^']+)'", ["**/urls.py", "urls.py"], None, 1)])
    assert [(r.method, r.path, r.file) for r in routes] == [(None, "recipes", "cookbook/urls.py")]


def test_invalid_regex_skipped():
    pack = pack_of({"api/files.py": FASTAPI})
    routes, _ = build_inventory(pack, [pat(r"([unclosed", ["**/*.py"]), pat(r'@router\.(get)\("([^"]+)"', ["**/*.py"], 1, 2)])
    assert len(routes) == 1


def test_glob_matches_root_files():
    pack = pack_of({"main.py": FASTAPI})
    routes, _ = build_inventory(pack, [pat(r'@router\.(get|delete)\("([^"]+)"', ["**/*.py"], 1, 2)])
    assert len(routes) == 2


def test_unmatched_route_files_returned():
    pack = pack_of({"api/files.py": FASTAPI, "api/odd.py": "app.add_api_route('/x', h)\n"})
    routes, unmatched = build_inventory(
        pack, [pat(r'@router\.(get|delete)\("([^"]+)"', ["**/*.py"], 1, 2)], route_files=["api/files.py", "api/odd.py", "nope.py"]
    )
    assert len(routes) == 2
    assert unmatched == ["api/odd.py"]


def _routes(spec: list[tuple[str, int]]) -> list[Route]:
    out, n = [], 0
    for file, count in spec:
        for _ in range(count):
            n += 1
            out.append(Route(id=f"R{n:04d}", method="GET", path=f"/{n}", file=file, line=n, decl=""))
    return out


def test_batching_keeps_files_together_and_respects_max():
    batches = batch_routes(_routes([("a.py", 10), ("b.py", 15), ("c.py", 12), ("d.py", 70)]), max_per_batch=30)
    for b in batches:
        assert len(b) <= 30
    files_per_batch = [sorted({r.file for r in b}) for b in batches]
    assert ["a.py", "b.py"] in files_per_batch
    assert sum(1 for b in batches if {r.file for r in b} == {"d.py"}) == 3
    assert sum(len(b) for b in batches) == 107


def test_route_file_paths_are_normalized():
    pack = pack_of({"api/files.py": FASTAPI, "api/odd.py": "x = 1\n"})
    _, unmatched = build_inventory(pack, [pat(r'@router\.(get)\("([^"]+)"', ["**/*.py"], 1, 2)],
                                   route_files=["./api/odd.py", "api\\files.py"])
    assert unmatched == ["api/odd.py"]
