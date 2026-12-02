from __future__ import annotations

from pathlib import Path
import subprocess

import pytest

from code_agent.vcs import (
    ChangeType,
    DiffScope,
    GitDiffError,
    REF_EMPTY_TREE,
    REF_INDEX,
    REF_WORKTREE,
    format_diff_summary,
    parse_git_diff,
    parse_unified_diff,
)


def _git(repo: Path, *args: str) -> str:
    """在临时仓库执行 git 命令，失败时直接抛 AssertionError 便于定位测试构造问题。"""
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
    """初始化隔离测试用 Git 仓库并写入本地提交者身份。"""
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")
    return repo


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def test_parse_unified_diff_hunk_ranges_and_zero_count_safety() -> None:
    """验证省略 count、纯增/纯删 count==0 保护，以及 Hunk 正文含 ---/+++ 不干扰文件头。"""
    sample_diff = "\n".join(
        [
            "diff --git a/pkg/demo.py b/pkg/demo.py",
            "index 1111111..2222222 100644",
            "--- a/pkg/demo.py",
            "+++ b/pkg/demo.py",
            "@@ -5 +5 @@ def alpha():",
            "-return 1",
            "+return 2",
            "@@ -10,0 +11,3 @@ def beta():",
            "+# +++ marker inside hunk",
            "+x = 1",
            "+y = 2",
            "@@ -20,2 +22,0 @@ def gamma():",
            "---- divider inside hunk",
            "-obsolete = True",
        ]
    )

    files = parse_unified_diff(sample_diff)
    assert len(files) == 1
    file_diff = files[0]
    assert file_diff.change_type == ChangeType.MODIFIED
    assert file_diff.old_path == "pkg/demo.py"
    assert file_diff.new_path == "pkg/demo.py"
    assert len(file_diff.hunks) == 3

    # 1) 省略 count 视为 1
    h1 = file_diff.hunks[0]
    assert h1.old_line_range == (5, 5)
    assert h1.new_line_range == (5, 5)
    assert h1.deleted_lines == ("return 1",)
    assert h1.added_lines == ("return 2",)

    # 2) 纯新增：old_count == 0 -> old_end/old_line_range 必须为 None，禁止倒置区间
    h2 = file_diff.hunks[1]
    assert h2.old_count == 0
    assert h2.old_end is None
    assert h2.old_line_range is None
    assert h2.new_line_range == (11, 13)
    assert h2.added_lines[0] == "# +++ marker inside hunk"

    # 3) 纯删除：new_count == 0 -> new_end/new_line_range 必须为 None
    h3 = file_diff.hunks[2]
    assert h3.new_count == 0
    assert h3.new_end is None
    assert h3.new_line_range is None
    assert h3.old_line_range == (20, 21)
    assert h3.deleted_lines[0] == "--- divider inside hunk"


def test_worktree_staged_and_head_to_worktree_scopes(tmp_path: Path) -> None:
    """验证工作区未暂存、暂存区与 HEAD->工作区三口径隔离及未跟踪文件记录。"""
    repo = _init_repo(tmp_path / "repo_scopes")
    (repo / ".gitignore").write_text("*.log\n", encoding="utf-8")
    (repo / "app.py").write_text("a = 1\nb = 2\n", encoding="utf-8")
    (repo / "utils.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    head_sha = _commit_all(repo, "init")

    # app.py 修改并暂存；utils.py 仅在工作区修改；新建未跟踪文件与被忽略文件
    (repo / "app.py").write_text("a = 10\nb = 2\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    (repo / "utils.py").write_text("def f():\n    return 2\n", encoding="utf-8")
    (repo / "scratch_new.py").write_text("print('hi')\n", encoding="utf-8")
    (repo / "ignored.log").write_text("noise\n", encoding="utf-8")

    # 1) WORKTREE: INDEX -> WORKTREE
    wt = parse_git_diff(repo, scope=DiffScope.WORKTREE)
    assert wt.old_ref == REF_INDEX
    assert wt.new_ref == REF_WORKTREE
    assert wt.old_revision == REF_INDEX
    assert wt.new_revision == REF_WORKTREE
    assert [f.display_path for f in wt.files] == ["utils.py"]
    assert wt.untracked_files == ("scratch_new.py",)

    # 2) STAGED: HEAD -> INDEX
    staged = parse_git_diff(repo, scope=DiffScope.STAGED)
    assert staged.old_ref == "HEAD"
    assert staged.old_revision == head_sha
    assert staged.new_ref == REF_INDEX
    assert staged.new_revision == REF_INDEX
    assert [f.display_path for f in staged.files] == ["app.py"]
    assert staged.untracked_files == ()

    # 3) HEAD_TO_WORKTREE: HEAD -> WORKTREE（同时包含已暂存与未暂存）
    all_local = parse_git_diff(repo, scope=DiffScope.HEAD_TO_WORKTREE)
    assert all_local.old_revision == head_sha
    assert all_local.new_revision == REF_WORKTREE
    assert {f.display_path for f in all_local.files} == {"app.py", "utils.py"}
    assert all_local.untracked_files == ("scratch_new.py",)


def test_commit_and_range_scopes_with_add_delete_rename(tmp_path: Path) -> None:
    """验证 root commit 空树回退、A..B 区间增删重命名与单提交多 Hunk 行号对齐。"""
    repo = _init_repo(tmp_path / "repo_commits")
    (repo / "core.py").write_text(
        "def one():\n    return 1\n\ndef two():\n    return 2\n\ndef three():\n    return 3\n",
        encoding="utf-8",
    )
    (repo / "legacy.py").write_text("OLD = True\n", encoding="utf-8")
    (repo / "helper.py").write_text(
        "def h1():\n    return 1\n\ndef h2():\n    return 2\n\ndef h3():\n    return 3\n",
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1: initial")

    # c2: 删除 legacy.py，重命名 helper.py -> helpers_v2.py 并微调 1 行，新增 new_feature.py
    (repo / "legacy.py").unlink()
    (repo / "helper.py").rename(repo / "helpers_v2.py")
    (repo / "helpers_v2.py").write_text(
        "def h1():\n    return 1\n\ndef h2():\n    return 20\n\ndef h3():\n    return 3\n",
        encoding="utf-8",
    )
    (repo / "new_feature.py").write_text("FEATURE = 'on'\n", encoding="utf-8")
    c2 = _commit_all(repo, "c2: add delete rename")

    # c3: 修改 core.py 的第 2 行和第 8 行（两个不连续 Hunk）
    (repo / "core.py").write_text(
        "def one():\n    return 100\n\ndef two():\n    return 2\n\ndef three():\n    return 300\n",
        encoding="utf-8",
    )
    c3 = _commit_all(repo, "c3: edit two hunks")

    # 1) root commit 回退空树边界
    root_snap = parse_git_diff(repo, revision_range=c1)
    assert root_snap.scope == DiffScope.COMMIT
    assert root_snap.old_revision == REF_EMPTY_TREE
    assert root_snap.new_revision == c1
    assert all(f.change_type == ChangeType.ADDED for f in root_snap.files)
    assert any("root commit" in w for w in root_snap.warnings)

    # 2) c1..c2: 增/删/重命名精确识别
    range_snap = parse_git_diff(repo, revision_range=f"{c1}..{c2}")
    assert range_snap.scope == DiffScope.RANGE
    assert range_snap.old_revision == c1
    assert range_snap.new_revision == c2
    by_path = {f.display_path: f for f in range_snap.files}

    assert by_path["legacy.py"].change_type == ChangeType.DELETED
    assert by_path["legacy.py"].old_path == "legacy.py"
    assert by_path["legacy.py"].new_path is None

    assert by_path["helpers_v2.py"].change_type == ChangeType.RENAMED
    assert by_path["helpers_v2.py"].old_path == "helper.py"
    assert by_path["helpers_v2.py"].new_path == "helpers_v2.py"
    assert by_path["helpers_v2.py"].hunks[0].old_line_range == (5, 5)
    assert by_path["helpers_v2.py"].hunks[0].new_line_range == (5, 5)

    assert by_path["new_feature.py"].change_type == ChangeType.ADDED
    assert by_path["new_feature.py"].old_path is None
    assert by_path["new_feature.py"].new_path == "new_feature.py"

    # 3) HEAD 单提交（c3）：验证两个独立 Hunk 的物理起止行号
    head_snap = parse_git_diff(repo, scope=DiffScope.COMMIT)
    assert head_snap.old_revision == c2
    assert head_snap.new_revision == c3
    assert len(head_snap.python_files) == 1
    core_diff = head_snap.python_files[0]
    assert [h.old_line_range for h in core_diff.hunks] == [(2, 2), (8, 8)]
    assert [h.new_line_range for h in core_diff.hunks] == [(2, 2), (8, 8)]
    assert "core.py" in format_diff_summary(head_snap)


def test_branch_three_dot_merge_base_and_explicit_refs(tmp_path: Path) -> None:
    """验证三点语法 main...feature 基于 merge-base 只取分支改动，以及显式 old_ref/new_ref。"""
    repo = _init_repo(tmp_path / "repo_branches")
    (repo / "base.py").write_text("V = 1\n", encoding="utf-8")
    base_sha = _commit_all(repo, "base")

    _git(repo, "checkout", "-b", "feature")
    (repo / "feat.py").write_text("FEAT = True\n", encoding="utf-8")
    feat_sha = _commit_all(repo, "feature change")

    _git(repo, "checkout", "main")
    (repo / "main_only.py").write_text("MAIN = True\n", encoding="utf-8")
    main_sha = _commit_all(repo, "main advance")

    # 三点语法：old_revision 必须是共同祖先 base_sha，仅包含 feat.py（不含 main_only.py）
    three_dot = parse_git_diff(repo, revision_range="main...feature")
    assert three_dot.old_revision == base_sha
    assert three_dot.new_revision == feat_sha
    assert [f.display_path for f in three_dot.files] == ["feat.py"]

    # 显式双侧 ref：直接比对 main -> feature（含删除 main_only.py 与新增 feat.py）
    explicit = parse_git_diff(repo, old_ref="main", new_ref="feature")
    assert explicit.old_revision == main_sha
    assert explicit.new_revision == feat_sha
    assert {f.display_path for f in explicit.files} == {"main_only.py", "feat.py"}


def test_binary_file_and_chinese_filename_handling(tmp_path: Path) -> None:
    """验证二进制文件跳过行解析并告警，以及中文路径不被八进制转义。"""
    repo = _init_repo(tmp_path / "repo_unicode")
    (repo / "readme.txt").write_text("hello\n", encoding="utf-8")
    _commit_all(repo, "init")

    (repo / "logo.bin").write_bytes(b"\x00\x01\x02\x03PNG\x00\xff")
    (repo / "模块说明.md").write_text("# 标题\n内容\n", encoding="utf-8")
    _commit_all(repo, "add binary and chinese doc")

    snap = parse_git_diff(repo, scope=DiffScope.COMMIT)
    by_path = {f.display_path: f for f in snap.files}

    assert "logo.bin" in by_path
    assert by_path["logo.bin"].is_binary is True
    assert by_path["logo.bin"].hunks == ()
    assert any("二进制" in w for w in snap.warnings)

    assert "模块说明.md" in by_path
    assert by_path["模块说明.md"].change_type == ChangeType.ADDED
    assert by_path["模块说明.md"].hunks[0].new_line_range == (1, 2)


def test_error_boundaries_and_subdirectory_resolution(tmp_path: Path) -> None:
    """验证非 Git 目录、不存在路径、非法 ref、参数冲突报错与子目录自动回溯仓库根。"""
    non_git = tmp_path / "plain_dir"
    non_git.mkdir()
    with pytest.raises(GitDiffError, match="不是有效的 Git 仓库"):
        parse_git_diff(non_git)

    with pytest.raises(GitDiffError, match="目标路径不存在"):
        parse_git_diff(tmp_path / "missing_dir")

    repo = _init_repo(tmp_path / "repo_sub")
    sub = repo / "src" / "pkg"
    sub.mkdir(parents=True)
    (sub / "mod.py").write_text("X = 1\n", encoding="utf-8")
    _commit_all(repo, "init")

    with pytest.raises(GitDiffError, match="无法解析 Git 引用"):
        parse_git_diff(repo, revision_range="nonexistent_ref_xyz")

    with pytest.raises(GitDiffError, match="不能同时传入"):
        parse_git_diff(repo, revision_range="HEAD", old_ref="HEAD", new_ref="HEAD")

    # 传入仓库内子目录，应自动归一化到仓库根且输出相对仓库根的路径
    (sub / "mod.py").write_text("X = 2\n", encoding="utf-8")
    snap = parse_git_diff(sub, scope=DiffScope.WORKTREE)
    assert snap.repo_path == repo.resolve()
    assert [f.display_path for f in snap.files] == ["src/pkg/mod.py"]