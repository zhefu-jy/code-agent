"""Git Diff 结构化解析与版本范围界定模块（W13 S1）。

设计原则：
1. 显式建模比对范围（DiffScope）与双侧版本标识（old_ref/new_ref、old_revision/new_revision），
   为下游双侧符号映射提供精确的版本侧来源，杜绝旧版本行号错指当前工作区文件。
2. 默认采用 `--unified=0 -M` 采集纯变更物理行区间，并通过 count==0 -> None 保护，
   避免纯新增/纯删除 Hunk 产生 end < start 的倒置行号。
3. 未跟踪文件（untracked_files）独立采集与记录，仅在目标侧为工作区时生效，不混入已追踪 Diff。
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
import re
import subprocess

# 非 commit 虚拟版本侧哨兵常量
REF_WORKTREE = "WORKTREE"
REF_INDEX = "INDEX"
# Git 内置固定空树哈希（用于无父提交的 root commit 对比边界）
REF_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


class GitDiffError(RuntimeError):
    """Git 仓库探测、范围解析或 Diff 命令执行失败时抛出的明确异常。"""


class DiffScope(str, Enum):
    """明确界定的 Git Diff 比对范围模式。"""

    WORKTREE = "worktree"                  # INDEX -> WORKTREE（未暂存修改：git diff）
    STAGED = "staged"                      # HEAD -> INDEX（暂存区修改：git diff --cached）
    HEAD_TO_WORKTREE = "head_to_worktree"  # HEAD -> WORKTREE（全部未提交修改：git diff HEAD）
    COMMIT = "commit"                      # <rev>^ -> <rev>（单个提交引入的变更）
    RANGE = "range"                        # <old_ref> -> <new_ref>（指定两 commit/分支）


class ChangeType(str, Enum):
    """文件级变更类型（对齐 Git status/diff 语义）。"""

    ADDED = "A"
    MODIFIED = "M"
    DELETED = "D"
    RENAMED = "R"
    COPIED = "C"


@dataclass(frozen=True)
class DiffHunk:
    """单个 Unified Diff Hunk 的结构化物理行号与变更内容。"""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    header: str
    deleted_lines: tuple[str, ...] = ()
    added_lines: tuple[str, ...] = ()

    @property
    def old_end(self) -> int | None:
        """旧侧变更结束物理行号（1-based）；纯新增（old_count==0）时返回 None。"""
        if self.old_count <= 0:
            return None
        return self.old_start + self.old_count - 1

    @property
    def new_end(self) -> int | None:
        """新侧变更结束物理行号（1-based）；纯删除（new_count==0）时返回 None。"""
        if self.new_count <= 0:
            return None
        return self.new_start + self.new_count - 1

    @property
    def old_line_range(self) -> tuple[int, int] | None:
        """旧侧物理闭合区间 (start, end)；无旧侧变更行时为 None。"""
        end = self.old_end
        if end is None:
            return None
        return (self.old_start, end)

    @property
    def new_line_range(self) -> tuple[int, int] | None:
        """新侧物理闭合区间 (start, end)；无新侧变更行时为 None。"""
        end = self.new_end
        if end is None:
            return None
        return (self.new_start, end)


@dataclass(frozen=True)
class FileDiff:
    """单个文件的结构化变更记录。"""

    old_path: str | None
    new_path: str | None
    change_type: ChangeType
    hunks: tuple[DiffHunk, ...] = ()
    is_binary: bool = False
    similarity_index: int | None = None

    @property
    def display_path(self) -> str:
        """面向展示与索引的主路径（优先新路径，纯删除时回退旧路径）。"""
        return self.new_path or self.old_path or ""

    @property
    def is_python_file(self) -> bool:
        """判断旧侧或新侧是否涉及 Python 源码文件。"""
        return any(
            path is not None and path.endswith(".py")
            for path in (self.old_path, self.new_path)
        )

    @property
    def added_line_count(self) -> int:
        return sum(len(hunk.added_lines) for hunk in self.hunks)

    @property
    def deleted_line_count(self) -> int:
        return sum(len(hunk.deleted_lines) for hunk in self.hunks)


@dataclass(frozen=True)
class DiffSnapshot:
    """一次 Git Diff 解析的完整不可变快照。"""

    repo_path: Path
    scope: DiffScope
    old_ref: str
    new_ref: str
    old_revision: str
    new_revision: str
    files: tuple[FileDiff, ...] = ()
    untracked_files: tuple[str, ...] = ()
    raw_command: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def python_files(self) -> tuple[FileDiff, ...]:
        """过滤出涉及 Python 源码的变更文件列表。"""
        return tuple(file_diff for file_diff in self.files if file_diff.is_python_file)

    @property
    def total_added_lines(self) -> int:
        return sum(file_diff.added_line_count for file_diff in self.files)

    @property
    def total_deleted_lines(self) -> int:
        return sum(file_diff.deleted_line_count for file_diff in self.files)

@dataclass(frozen=True)
class _ResolvedDiffPlan:
    """内部使用的已解析 Git Diff 执行计划。"""

    scope: DiffScope
    old_ref: str
    new_ref: str
    old_revision: str
    new_revision: str
    git_diff_args: tuple[str, ...]
    include_untracked: bool
    warnings: tuple[str, ...] = ()


def _normalize_git_path(raw_path: str) -> str:
    """统一将路径分隔符规范为 POSIX 风格，并去掉外层引号与 ./ 前缀。"""
    cleaned = raw_path.strip()
    if len(cleaned) >= 2 and cleaned[0] == '"' and cleaned[-1] == '"':
        cleaned = cleaned[1:-1]
    cleaned = cleaned.replace("\\", "/")
    if cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def _run_git(
    repo_path: Path,
    args: list[str],
    *,
    timeout: int = 10,
) -> subprocess.CompletedProcess[str]:
    """以跨平台安全配置执行 Git 子进程命令。"""
    cmd = ["git", "-C", str(repo_path), "-c", "core.quotepath=false", *args]
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise GitDiffError("系统未安装 git 或 git 不在 PATH 中。") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitDiffError(f"执行 git 命令超时（{timeout}s）: {' '.join(cmd)}") from exc
    except OSError as exc:
        raise GitDiffError(f"执行 git 命令失败: {exc}") from exc


def _resolve_repo_root(repo_path: Path | str) -> Path:
    """校验并解析目标路径所属的 Git 仓库根目录。"""
    candidate = Path(repo_path).resolve()
    if not candidate.exists():
        raise GitDiffError(f"目标路径不存在: {candidate}")
    probe_dir = candidate if candidate.is_dir() else candidate.parent
    proc = _run_git(probe_dir, ["rev-parse", "--show-toplevel"])
    if proc.returncode != 0 or not proc.stdout.strip():
        detail = proc.stderr.strip() or "not a git repository"
        raise GitDiffError(f"目标路径不是有效的 Git 仓库 ({candidate}): {detail}")
    return Path(proc.stdout.strip()).resolve()


def _try_resolve_commit_sha(repo_root: Path, ref: str) -> str | None:
    """尝试将 ref 解析为完整 commit SHA；失败返回 None。"""
    if ref == REF_EMPTY_TREE:
        return REF_EMPTY_TREE
    proc = _run_git(repo_root, ["rev-parse", "--verify", f"{ref}^{{commit}}"])
    if proc.returncode != 0:
        return None
    sha = proc.stdout.strip()
    return sha or None


def _resolve_commit_sha(repo_root: Path, ref: str) -> str:
    """严格将 ref 解析为完整 commit SHA，无法解析时抛 GitDiffError。"""
    sha = _try_resolve_commit_sha(repo_root, ref)
    if sha is None:
        raise GitDiffError(f"无法解析 Git 引用或提交不存在: {ref!r}")
    return sha


def _list_untracked_files(repo_root: Path) -> tuple[str, ...]:
    """列出工作区中符合 .gitignore 规则的未跟踪文件相对路径。"""
    proc = _run_git(repo_root, ["ls-files", "--others", "--exclude-standard"])
    if proc.returncode != 0:
        detail = proc.stderr.strip() or "git ls-files failed"
        raise GitDiffError(f"采集未跟踪文件失败: {detail}")
    paths = [
        _normalize_git_path(line)
        for line in proc.stdout.splitlines()
        if line.strip()
    ]
    return tuple(sorted(set(paths)))


def _resolve_diff_plan(
    repo_root: Path,
    *,
    scope: DiffScope | None,
    revision_range: str | None,
    old_ref: str | None,
    new_ref: str | None,
) -> _ResolvedDiffPlan:
    """将用户输入规范化为唯一的比对计划（明确双侧 ref、真实 revision 与 git diff 参数）。"""
    warnings: list[str] = []

    if (old_ref is not None or new_ref is not None) and revision_range is not None:
        raise GitDiffError("不能同时传入 revision_range 与 old_ref/new_ref。")

    # 1. 显式传入双侧 ref（如 old_ref="main", new_ref="feature"）
    if old_ref is not None or new_ref is not None:
        if not old_ref or not new_ref:
            raise GitDiffError("显式指定范围时必须同时提供 old_ref 与 new_ref。")
        old_sha = _resolve_commit_sha(repo_root, old_ref)
        new_sha = _resolve_commit_sha(repo_root, new_ref)
        return _ResolvedDiffPlan(
            scope=DiffScope.RANGE,
            old_ref=old_ref,
            new_ref=new_ref,
            old_revision=old_sha,
            new_revision=new_sha,
            git_diff_args=(old_sha, new_sha),
            include_untracked=False,
        )

    # 2. 传入 revision_range 字符串（如 "HEAD~1..HEAD"、"main...dev" 或单个提交 "HEAD"）
    if revision_range is not None and revision_range.strip():
        expr = revision_range.strip()
        if "..." in expr:
            left_raw, right_raw = expr.split("...", 1)
            left_ref = left_raw.strip() or "HEAD"
            right_ref = right_raw.strip() or "HEAD"
            left_sha = _resolve_commit_sha(repo_root, left_ref)
            right_sha = _resolve_commit_sha(repo_root, right_ref)
            mb_proc = _run_git(repo_root, ["merge-base", left_sha, right_sha])
            if mb_proc.returncode != 0 or not mb_proc.stdout.strip():
                raise GitDiffError(f"无法计算 {left_ref}...{right_ref} 的共同祖先（merge-base）。")
            base_sha = mb_proc.stdout.strip()
            return _ResolvedDiffPlan(
                scope=DiffScope.RANGE,
                old_ref=f"merge-base({left_ref},{right_ref})",
                new_ref=right_ref,
                old_revision=base_sha,
                new_revision=right_sha,
                git_diff_args=(base_sha, right_sha),
                include_untracked=False,
            )

        if ".." in expr:
            left_raw, right_raw = expr.split("..", 1)
            left_ref = left_raw.strip() or "HEAD"
            right_ref = right_raw.strip() or "HEAD"
            old_sha = _resolve_commit_sha(repo_root, left_ref)
            new_sha = _resolve_commit_sha(repo_root, right_ref)
            return _ResolvedDiffPlan(
                scope=DiffScope.RANGE,
                old_ref=left_ref,
                new_ref=right_ref,
                old_revision=old_sha,
                new_revision=new_sha,
                git_diff_args=(old_sha, new_sha),
                include_untracked=False,
            )

        # 单个 revision 表达式：若显式指定 HEAD_TO_WORKTREE 则比对 <rev> -> WORKTREE，否则按单提交审查
        if scope == DiffScope.HEAD_TO_WORKTREE:
            old_sha = _resolve_commit_sha(repo_root, expr)
            return _ResolvedDiffPlan(
                scope=DiffScope.HEAD_TO_WORKTREE,
                old_ref=expr,
                new_ref=REF_WORKTREE,
                old_revision=old_sha,
                new_revision=REF_WORKTREE,
                git_diff_args=(old_sha,),
                include_untracked=True,
            )

        target_sha = _resolve_commit_sha(repo_root, expr)
        parent_sha = _try_resolve_commit_sha(repo_root, f"{target_sha}^")
        if parent_sha is None:
            parent_ref = REF_EMPTY_TREE
            parent_sha = REF_EMPTY_TREE
            warnings.append(f"提交 {expr} 无父提交（root commit），旧侧已回退至空树边界。")
        else:
            parent_ref = f"{expr}^"
        return _ResolvedDiffPlan(
            scope=DiffScope.COMMIT,
            old_ref=parent_ref,
            new_ref=expr,
            old_revision=parent_sha,
            new_revision=target_sha,
            git_diff_args=(parent_sha, target_sha),
            include_untracked=False,
            warnings=tuple(warnings),
        )

    # 3. 按 scope 枚举分发（默认检查工作区未暂存改动）
    effective_scope = scope or DiffScope.WORKTREE

    if effective_scope == DiffScope.WORKTREE:
        return _ResolvedDiffPlan(
            scope=DiffScope.WORKTREE,
            old_ref=REF_INDEX,
            new_ref=REF_WORKTREE,
            old_revision=REF_INDEX,
            new_revision=REF_WORKTREE,
            git_diff_args=(),
            include_untracked=True,
        )

    if effective_scope == DiffScope.STAGED:
        head_sha = _try_resolve_commit_sha(repo_root, "HEAD")
        if head_sha is None:
            old_r = REF_EMPTY_TREE
            old_rev = REF_EMPTY_TREE
            warnings.append("仓库尚无任何提交，暂存区比对旧侧已回退至空树边界。")
        else:
            old_r = "HEAD"
            old_rev = head_sha
        return _ResolvedDiffPlan(
            scope=DiffScope.STAGED,
            old_ref=old_r,
            new_ref=REF_INDEX,
            old_revision=old_rev,
            new_revision=REF_INDEX,
            git_diff_args=("--cached",),
            include_untracked=False,
            warnings=tuple(warnings),
        )

    if effective_scope == DiffScope.HEAD_TO_WORKTREE:
        head_sha = _resolve_commit_sha(repo_root, "HEAD")
        return _ResolvedDiffPlan(
            scope=DiffScope.HEAD_TO_WORKTREE,
            old_ref="HEAD",
            new_ref=REF_WORKTREE,
            old_revision=head_sha,
            new_revision=REF_WORKTREE,
            git_diff_args=(head_sha,),
            include_untracked=True,
        )

    if effective_scope == DiffScope.COMMIT:
        head_sha = _resolve_commit_sha(repo_root, "HEAD")
        parent_sha = _try_resolve_commit_sha(repo_root, f"{head_sha}^")
        if parent_sha is None:
            parent_ref = REF_EMPTY_TREE
            parent_sha = REF_EMPTY_TREE
            warnings.append("HEAD 为首个 root commit，旧侧已回退至空树边界。")
        else:
            parent_ref = "HEAD^"
        return _ResolvedDiffPlan(
            scope=DiffScope.COMMIT,
            old_ref=parent_ref,
            new_ref="HEAD",
            old_revision=parent_sha,
            new_revision=head_sha,
            git_diff_args=(parent_sha, head_sha),
            include_untracked=False,
            warnings=tuple(warnings),
        )

    raise GitDiffError("DiffScope.RANGE 必须提供 revision_range 或 old_ref/new_ref。")


_DIFF_GIT_HEADER_RE = re.compile(r'^diff --git (?:"?a/(.+?)"?) (?:"?b/(.+?)"?)$')
_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")
_SIMILARITY_RE = re.compile(r"^similarity index (\d+)%$")


@dataclass
class _HunkBuilder:
    """解析单个 Hunk 期间的可变累加器。"""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    header: str
    deleted_lines: list[str]
    added_lines: list[str]

    def build(self) -> DiffHunk:
        return DiffHunk(
            old_start=self.old_start,
            old_count=self.old_count,
            new_start=self.new_start,
            new_count=self.new_count,
            header=self.header,
            deleted_lines=tuple(self.deleted_lines),
            added_lines=tuple(self.added_lines),
        )


@dataclass
class _FileBuilder:
    """解析单个 FileDiff 期间的可变累加器。"""

    old_path: str | None
    new_path: str | None
    change_type: ChangeType
    hunks: list[DiffHunk]
    is_binary: bool = False
    similarity_index: int | None = None

    def build(self) -> FileDiff:
        old_path = None if self.change_type == ChangeType.ADDED else self.old_path
        new_path = None if self.change_type == ChangeType.DELETED else self.new_path
        return FileDiff(
            old_path=old_path,
            new_path=new_path,
            change_type=self.change_type,
            hunks=tuple(self.hunks),
            is_binary=self.is_binary,
            similarity_index=self.similarity_index,
        )


def _strip_diff_prefix(raw_path: str, prefix: str) -> str:
    """剥离 Unified Diff 的 a/ 或 b/ 前缀并规范化为 POSIX 路径。"""
    cleaned = _normalize_git_path(raw_path)
    if cleaned.startswith(prefix):
        return cleaned[len(prefix):]
    return cleaned


def parse_unified_diff(diff_text: str) -> tuple[FileDiff, ...]:
    """将标准 Git Unified Diff 文本解析为结构化 FileDiff 元组（纯函数，便于单测）。"""
    if not diff_text.strip():
        return ()

    files: list[FileDiff] = []
    current_file: _FileBuilder | None = None
    current_hunk: _HunkBuilder | None = None

    def flush_hunk() -> None:
        nonlocal current_hunk
        if current_file is not None and current_hunk is not None:
            current_file.hunks.append(current_hunk.build())
        current_hunk = None

    def flush_file() -> None:
        nonlocal current_file
        flush_hunk()
        if current_file is not None:
            files.append(current_file.build())
        current_file = None

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            flush_file()
            header_match = _DIFF_GIT_HEADER_RE.match(line)
            old_path = _normalize_git_path(header_match.group(1)) if header_match else None
            new_path = _normalize_git_path(header_match.group(2)) if header_match else None
            current_file = _FileBuilder(
                old_path=old_path,
                new_path=new_path,
                change_type=ChangeType.MODIFIED,
                hunks=[],
            )
            continue

        if current_file is None:
            continue

        hunk_match = _HUNK_HEADER_RE.match(line)
        if hunk_match is not None:
            flush_hunk()
            old_start = int(hunk_match.group(1))
            old_count = int(hunk_match.group(2)) if hunk_match.group(2) is not None else 1
            new_start = int(hunk_match.group(3))
            new_count = int(hunk_match.group(4)) if hunk_match.group(4) is not None else 1
            current_hunk = _HunkBuilder(
                old_start=old_start,
                old_count=old_count,
                new_start=new_start,
                new_count=new_count,
                header=line,
                deleted_lines=[],
                added_lines=[],
            )
            continue

        # 已进入 Hunk 正文：仅解析增删行，跳过上下文行与无尾换行提示
        if current_hunk is not None:
            if line.startswith("+"):
                current_hunk.added_lines.append(line[1:])
            elif line.startswith("-"):
                current_hunk.deleted_lines.append(line[1:])
            continue

        # 尚未进入首个 Hunk：解析文件级元数据头
        if line.startswith("new file mode "):
            current_file.change_type = ChangeType.ADDED
            current_file.old_path = None
        elif line.startswith("deleted file mode "):
            current_file.change_type = ChangeType.DELETED
            current_file.new_path = None
        elif line.startswith("rename from "):
            current_file.change_type = ChangeType.RENAMED
            current_file.old_path = _normalize_git_path(line[len("rename from "):])
        elif line.startswith("rename to "):
            current_file.change_type = ChangeType.RENAMED
            current_file.new_path = _normalize_git_path(line[len("rename to "):])
        elif line.startswith("copy from "):
            current_file.change_type = ChangeType.COPIED
            current_file.old_path = _normalize_git_path(line[len("copy from "):])
        elif line.startswith("copy to "):
            current_file.change_type = ChangeType.COPIED
            current_file.new_path = _normalize_git_path(line[len("copy to "):])
        elif line.startswith("Binary files ") or line == "GIT binary patch":
            current_file.is_binary = True
        elif line.startswith("--- "):
            raw_old = line[4:].strip()
            if raw_old == "/dev/null":
                current_file.old_path = None
                if current_file.change_type == ChangeType.MODIFIED:
                    current_file.change_type = ChangeType.ADDED
            else:
                current_file.old_path = _strip_diff_prefix(raw_old, "a/")
        elif line.startswith("+++ "):
            raw_new = line[4:].strip()
            if raw_new == "/dev/null":
                current_file.new_path = None
                if current_file.change_type == ChangeType.MODIFIED:
                    current_file.change_type = ChangeType.DELETED
            else:
                current_file.new_path = _strip_diff_prefix(raw_new, "b/")
        else:
            sim_match = _SIMILARITY_RE.match(line)
            if sim_match is not None:
                current_file.similarity_index = int(sim_match.group(1))

    flush_file()
    return tuple(files)


def parse_git_diff(
    repo_path: Path | str,
    *,
    scope: DiffScope | None = None,
    revision_range: str | None = None,
    old_ref: str | None = None,
    new_ref: str | None = None,
    unified: int = 0,
    detect_renames: bool = True,
) -> DiffSnapshot:
    """在指定 Git 仓库按明确比对范围执行 diff 并返回结构化 DiffSnapshot。"""
    if unified < 0:
        raise GitDiffError(f"unified 上下文行数不能为负数: {unified}")

    repo_root = _resolve_repo_root(repo_path)
    plan = _resolve_diff_plan(
        repo_root,
        scope=scope,
        revision_range=revision_range,
        old_ref=old_ref,
        new_ref=new_ref,
    )

    diff_args: list[str] = [
        "diff",
        "--no-color",
        "--no-ext-diff",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        f"--unified={unified}",
    ]
    if detect_renames:
        diff_args.append("-M")
    diff_args.extend(plan.git_diff_args)

    proc = _run_git(repo_root, diff_args)
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise GitDiffError(f"执行 git diff 失败: {detail}")

    files = parse_unified_diff(proc.stdout)
    warnings = list(plan.warnings)
    binary_paths = [file_diff.display_path for file_diff in files if file_diff.is_binary]
    if binary_paths:
        warnings.append(f"跳过二进制文件行级解析: {', '.join(binary_paths)}")

    untracked_files = _list_untracked_files(repo_root) if plan.include_untracked else ()

    return DiffSnapshot(
        repo_path=repo_root,
        scope=plan.scope,
        old_ref=plan.old_ref,
        new_ref=plan.new_ref,
        old_revision=plan.old_revision,
        new_revision=plan.new_revision,
        files=files,
        untracked_files=untracked_files,
        raw_command=("git", *diff_args),
        warnings=tuple(warnings),
    )


def format_diff_summary(snapshot: DiffSnapshot) -> str:
    """将 DiffSnapshot 渲染为紧凑可读的终端摘要（便于调试与 CLI 复用）。"""
    def _short_rev(rev: str) -> str:
        if rev in {REF_WORKTREE, REF_INDEX}:
            return rev
        return rev[:8]

    lines = [
        f"范围: {snapshot.scope.value} ({snapshot.old_ref} [{_short_rev(snapshot.old_revision)}] "
        f"-> {snapshot.new_ref} [{_short_rev(snapshot.new_revision)}])",
        f"变更文件: {len(snapshot.files)} 个 (Python: {len(snapshot.python_files)} 个, "
        f"+{snapshot.total_added_lines} / -{snapshot.total_deleted_lines})",
    ]
    for file_diff in snapshot.files:
        if file_diff.change_type == ChangeType.RENAMED and file_diff.old_path and file_diff.new_path:
            path_label = f"{file_diff.old_path} -> {file_diff.new_path}"
        else:
            path_label = file_diff.display_path
        if file_diff.is_binary:
            lines.append(f"  [{file_diff.change_type.value}] {path_label} (binary)")
            continue
        hunk_spans = []
        for hunk in file_diff.hunks:
            old_part = f"old:{hunk.old_line_range[0]}-{hunk.old_line_range[1]}" if hunk.old_line_range else "old:none"
            new_part = f"new:{hunk.new_line_range[0]}-{hunk.new_line_range[1]}" if hunk.new_line_range else "new:none"
            hunk_spans.append(f"({old_part}, {new_part})")
        span_text = ", ".join(hunk_spans) if hunk_spans else "无行级改动"
        lines.append(f"  [{file_diff.change_type.value}] {path_label} | {span_text}")

    if snapshot.untracked_files:
        lines.append(f"未跟踪文件 ({len(snapshot.untracked_files)}): {', '.join(snapshot.untracked_files)}")
    for warning in snapshot.warnings:
        lines.append(f"提示: {warning}")
    return "\n".join(lines)