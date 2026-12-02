from __future__ import annotations

from pathlib import Path
import subprocess

from code_agent.vcs import (
    DiffScope,
    REF_INDEX,
    REF_WORKTREE,
    SymbolChangeKind,
    VersionSide,
    format_symbol_diff_report,
    map_diff_to_symbols,
    parse_git_diff,
)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc.stdout.strip()


def _init_repo(repo: Path) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")
    return repo


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def test_deleted_function_anchored_to_old_revision_and_added_to_new(tmp_path: Path) -> None:
    """验证删除函数严格锚定旧版本行号、新增函数锚定新版本行号、签名变化准确标出且未改动函数不被误报。"""
    repo = _init_repo(tmp_path / "repo_basic")
    (repo / "service.py").write_text(
        "\n".join(
            [
                "def keep() -> int:",
                "    return 0",
                "",
                "def to_delete(x: int) -> int:",
                "    return x + 1",
                "",
                "def to_modify(x: int) -> int:",
                "    return x * 2",
                "",
            ]
        ),
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    (repo / "service.py").write_text(
        "\n".join(
            [
                "def keep() -> int:",
                "    return 0",
                "",
                "def to_modify(x: int, y: int) -> int:",
                "    return x * y",
                "",
                "def brand_new() -> str:",
                "    return 'ok'",
                "",
            ]
        ),
        encoding="utf-8",
    )
    c2 = _commit_all(repo, "c2")

    snap = parse_git_diff(repo, revision_range=f"{c1}..{c2}")
    sym_map = map_diff_to_symbols(snap)
    by_name = {item.name: item for item in sym_map.changed_symbols}

    assert "keep" not in by_name
    assert set(by_name.keys()) == {"to_delete", "to_modify", "brand_new"}

    # 删除函数只在旧侧定位，引用带 old@<c1> 标签，绝不指向新文件
    deleted = by_name["to_delete"]
    assert deleted.change_kind == SymbolChangeKind.DELETED
    assert deleted.new_location is None
    assert deleted.old_location is not None
    assert deleted.old_location.side == VersionSide.OLD
    assert deleted.old_location.revision == c1
    assert (deleted.old_location.start_line, deleted.old_location.end_line) == (4, 5)
    assert deleted.old_location.format_citation() == f"[old@{c1[:8]}:service.py:4-5]"

    # 新增函数只在新侧定位，引用带 new@<c2> 标签
    added = by_name["brand_new"]
    assert added.change_kind == SymbolChangeKind.ADDED
    assert added.old_location is None
    assert added.new_location is not None
    assert added.new_location.side == VersionSide.NEW
    assert added.new_location.revision == c2
    assert (added.new_location.start_line, added.new_location.end_line) == (7, 8)
    assert added.new_location.format_citation() == f"[new@{c2[:8]}:service.py:7-8]"

    # 修改函数双侧坐标各自对应本版本物理行号，并检测到签名变化
    modified = by_name["to_modify"]
    assert modified.change_kind == SymbolChangeKind.MODIFIED
    assert modified.signature_changed is True
    assert modified.old_location is not None and modified.new_location is not None
    assert (modified.old_location.start_line, modified.old_location.end_line) == (7, 8)
    assert (modified.new_location.start_line, modified.new_location.end_line) == (4, 5)
    assert modified.old_location.signature == "(x: int) -> int"
    assert modified.new_location.signature == "(x: int, y: int) -> int"
    assert "sig_changed" in format_symbol_diff_report(sym_map)


def test_method_edit_is_fine_grained_and_decorator_edit_maps_to_symbol(tmp_path: Path) -> None:
    """验证方法体内修改不误伤整个类、仅改 @decorator 行能准确归属到方法，类体常量修改归属类。"""
    repo = _init_repo(tmp_path / "repo_class")
    (repo / "worker.py").write_text(
        "\n".join(
            [
                "class Worker:",
                "    MODE = 'a'",
                "",
                "    def alpha(self) -> int:",
                "        return 1",
                "",
                "    @staticmethod",
                "    def beta() -> str:",
                "        return 'b'",
                "",
            ]
        ),
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    # c2: 仅修改 alpha 方法体与 beta 的装饰器行
    (repo / "worker.py").write_text(
        "\n".join(
            [
                "class Worker:",
                "    MODE = 'a'",
                "",
                "    def alpha(self) -> int:",
                "        return 2",
                "",
                "    @classmethod",
                "    def beta(cls) -> str:",
                "        return 'b'",
                "",
            ]
        ),
        encoding="utf-8",
    )
    c2 = _commit_all(repo, "c2")

    map_c2 = map_diff_to_symbols(parse_git_diff(repo, revision_range=f"{c1}..{c2}"))
    fqns_c2 = {item.primary_fqn for item in map_c2.changed_symbols}
    assert fqns_c2 == {"worker.Worker.alpha", "worker.Worker.beta"}
    assert "worker.Worker" not in fqns_c2

    # c3: 修改类体常量 MODE -> 应命中 class 本身
    (repo / "worker.py").write_text(
        "\n".join(
            [
                "class Worker:",
                "    MODE = 'z'",
                "",
                "    def alpha(self) -> int:",
                "        return 2",
                "",
                "    @classmethod",
                "    def beta(cls) -> str:",
                "        return 'b'",
                "",
            ]
        ),
        encoding="utf-8",
    )
    c3 = _commit_all(repo, "c3")

    map_c3 = map_diff_to_symbols(parse_git_diff(repo, revision_range=f"{c2}..{c3}"))
    assert [item.primary_fqn for item in map_c3.changed_symbols] == ["worker.Worker"]


def test_whole_file_add_delete_and_rename_alignment(tmp_path: Path) -> None:
    """验证整文件新增/删除与重命名文件的跨路径符号对齐。"""
    repo = _init_repo(tmp_path / "repo_rename")
    (repo / "legacy.py").write_text("def old_api() -> None:\n    pass\n", encoding="utf-8")
    (repo / "helper.py").write_text(
        "\n".join(
            [
                "def calc(x: int) -> int:",
                "    return x + 1",
                "",
                "def untouched() -> int:",
                "    return 42",
                "",
                "def also_untouched() -> int:",
                "    return 99",
                "",
            ]
        ),
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    (repo / "legacy.py").unlink()
    (repo / "helper.py").rename(repo / "helpers_v2.py")
    (repo / "helpers_v2.py").write_text(
        "\n".join(
            [
                "def calc(x: int) -> int:",
                "    return x + 10",
                "",
                "def untouched() -> int:",
                "    return 42",
                "",
                "def also_untouched() -> int:",
                "    return 99",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (repo / "fresh.py").write_text("def create() -> bool:\n    return True\n", encoding="utf-8")
    c2 = _commit_all(repo, "c2")

    sym_map = map_diff_to_symbols(parse_git_diff(repo, revision_range=f"{c1}..{c2}"))
    by_name = {item.name: item for item in sym_map.changed_symbols}

    assert by_name["old_api"].change_kind == SymbolChangeKind.DELETED
    assert by_name["old_api"].old_location is not None
    assert by_name["old_api"].old_location.file_path == "legacy.py"
    assert by_name["old_api"].old_location.revision == c1
    assert by_name["old_api"].new_location is None

    assert by_name["create"].change_kind == SymbolChangeKind.ADDED
    assert by_name["create"].old_location is None
    assert by_name["create"].new_location is not None
    assert by_name["create"].new_location.file_path == "fresh.py"

    # 重命名且改动代码的函数：配对双侧 FQN，标为 MODIFIED + file_renamed
    calc_item = by_name["calc"]
    assert calc_item.change_kind == SymbolChangeKind.MODIFIED
    assert calc_item.file_renamed is True
    assert calc_item.old_location is not None and calc_item.new_location is not None
    assert calc_item.old_location.fqn == "helper.calc"
    assert calc_item.new_location.fqn == "helpers_v2.calc"

    # 重命名但代码未改的函数：配对双侧 FQN，标为 RENAMED + file_renamed
    untouched_item = by_name["untouched"]
    assert untouched_item.change_kind == SymbolChangeKind.RENAMED
    assert untouched_item.file_renamed is True
    assert untouched_item.old_location is not None and untouched_item.new_location is not None
    assert untouched_item.old_location.fqn == "helper.untouched"
    assert untouched_item.new_location.fqn == "helpers_v2.untouched"


def test_staged_and_worktree_source_isolation(tmp_path: Path) -> None:
    """验证 STAGED 读取暂存区 blob 而不误读工作区磁盘，WORKTREE 以 INDEX 为旧侧。"""
    repo = _init_repo(tmp_path / "repo_isolation")
    (repo / "app.py").write_text("def run() -> int:\n    return 1\n", encoding="utf-8")
    _commit_all(repo, "c1")

    # 暂存区只改了 run()
    (repo / "app.py").write_text("def run() -> int:\n    return 2\n", encoding="utf-8")
    _git(repo, "add", "app.py")

    # 工作区继续改了 run() 并新增仅在工作区的 wt_only()
    (repo / "app.py").write_text(
        "def run() -> int:\n    return 3\n\ndef wt_only() -> int:\n    return 4\n",
        encoding="utf-8",
    )

    staged_map = map_diff_to_symbols(parse_git_diff(repo, scope=DiffScope.STAGED))
    assert [item.name for item in staged_map.changed_symbols] == ["run"]
    assert staged_map.changed_symbols[0].new_location is not None
    assert staged_map.changed_symbols[0].new_location.revision == REF_INDEX

    wt_map = map_diff_to_symbols(parse_git_diff(repo, scope=DiffScope.WORKTREE))
    by_name = {item.name: item for item in wt_map.changed_symbols}
    assert set(by_name.keys()) == {"run", "wt_only"}
    assert by_name["run"].old_location is not None
    assert by_name["run"].old_location.revision == REF_INDEX
    assert by_name["wt_only"].change_kind == SymbolChangeKind.ADDED
    assert by_name["wt_only"].new_location is not None
    assert by_name["wt_only"].new_location.revision == REF_WORKTREE


def test_module_level_edit_and_non_python_binary_skipped(tmp_path: Path) -> None:
    """验证模块顶层 import 改动归属到 module，非 Python 与二进制文件明确跳过。"""
    repo = _init_repo(tmp_path / "repo_module")
    (repo / "mod.py").write_text("import os\n\ndef ping() -> str:\n    return 'ok'\n", encoding="utf-8")
    (repo / "README.md").write_text("# Doc\n", encoding="utf-8")
    _commit_all(repo, "c1")

    (repo / "mod.py").write_text(
        "import json\nimport os\n\ndef ping() -> str:\n    return 'ok'\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# Doc v2\n", encoding="utf-8")
    (repo / "raw.bin").write_bytes(b"\x00\x01\x02\xff")
    _commit_all(repo, "c2")

    sym_map = map_diff_to_symbols(parse_git_diff(repo, scope=DiffScope.COMMIT))
    assert len(sym_map.changed_symbols) == 1
    assert sym_map.changed_symbols[0].symbol_kind == "module"
    assert sym_map.changed_symbols[0].primary_fqn == "mod"

    reasons = {res.file_diff.display_path: res.skipped_reason for res in sym_map.file_results}
    assert reasons["README.md"] == "non_python_file"
    assert reasons["raw.bin"] == "binary_file"
    assert reasons["mod.py"] is None


def test_syntax_error_recorded_as_unresolved_without_crashing(tmp_path: Path) -> None:
    """验证新侧存在语法错误时不崩溃，诚实记录 syntax_error 到 unresolved 与 warnings。"""
    repo = _init_repo(tmp_path / "repo_syntax")
    (repo / "broken.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
    _commit_all(repo, "c1")

    (repo / "broken.py").write_text("def bad(:\n    pass\n", encoding="utf-8")
    sym_map = map_diff_to_symbols(parse_git_diff(repo, scope=DiffScope.WORKTREE))

    assert any(item.reason_code == "syntax_error" for item in sym_map.unresolved)
    assert any("语法解析失败" in warning for warning in sym_map.warnings)
