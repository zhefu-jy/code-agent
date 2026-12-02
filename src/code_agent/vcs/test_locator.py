"""候选相关测试定位与受控前后基线对比执行探针（W14 S2）。

核心铁律：
1. 所有定位结果严格标注为“候选相关测试”，不盲目断言已完全覆盖变更路径；
2. 测试探针必须获得显式授权（authorized=True）且只在独立临时副本中执行，
   严禁切换、覆盖或清理用户当前工作区；
3. 同环境前后基线对比：
   - 修改前通过、修改后失败 -> NEW_FAILURE_EVIDENCE（新增失败证据，可附重复验证）
   - 修改前已失败、修改后仍失败 -> PREEXISTING_FAILURE（既有失败）
   - 若候选测试文件本身在 Diff 中发生修改 -> TEST_FILE_MODIFIED_SEPARATE_REPORT（分别报告，不直接比较红绿）
   - 无法执行 / 未授权 / 超时 -> UNCONFIRMED
4. 测试通过仅说明已执行测试未发现问题，不证明整体无影响；缺少测试也不否定静态破坏证据。
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from code_agent.analyzer.project_scanner import IGNORED_DIRS
from code_agent.vcs.diff_parser import (
    REF_EMPTY_TREE,
    REF_INDEX,
    REF_WORKTREE,
    _normalize_git_path,
    _run_git,
)
from code_agent.vcs.impact_fanout import ImpactFanoutReport, _is_test_path


class TestComparisonVerdict(str, Enum):
    """前后基线测试对比的严谨结论枚举。"""

    __test__ = False

    NEW_FAILURE_EVIDENCE = "new_failure_evidence"
    PREEXISTING_FAILURE = "preexisting_failure"
    NO_REGRESSION_IN_EXECUTED_TESTS = "no_regression_in_executed_tests"
    FIXED_OR_CHANGED = "fixed_or_changed"
    TEST_FILE_MODIFIED_SEPARATE_REPORT = "test_file_modified_separate_report"
    UNCONFIRMED = "unconfirmed"


@dataclass(frozen=True)
class CandidateTestPlan:
    """候选相关测试定位结果（显式声明为候选，非完整覆盖断言）。"""

    direct_test_files: tuple[str, ...] = ()
    suspect_test_files: tuple[str, ...] = ()
    modified_test_files: tuple[str, ...] = ()
    note: str = "以上均为候选相关测试，不代表已完整覆盖本次变更的全部行为路径。"

    @property
    def all_candidate_files(self) -> tuple[str, ...]:
        return tuple(sorted(set(self.direct_test_files) | set(self.suspect_test_files)))


@dataclass(frozen=True)
class SingleTestRunResult:
    """单个独立副本中的测试执行记录。"""

    revision: str
    command: tuple[str, ...]
    exit_code: int | None  # None 表示超时或启动失败
    passed: bool
    timed_out: bool
    duration_seconds: float
    stdout_tail: str
    stderr_tail: str


@dataclass(frozen=True)
class TestProbeReport:
    """同环境修改前后对比的受控测试探针报告。"""

    __test__ = False

    plan: CandidateTestPlan
    verdict: TestComparisonVerdict
    authorized: bool
    target_tests: tuple[str, ...] = ()
    old_run: SingleTestRunResult | None = None
    new_run: SingleTestRunResult | None = None
    repeat_new_run: SingleTestRunResult | None = None
    python_executable: str = ""
    summary: str = ""
    environment_notes: tuple[str, ...] = ()


def locate_candidate_tests(fanout: ImpactFanoutReport) -> CandidateTestPlan:
    """基于 S3 扇出结果与 Diff 文件列表，定位候选相关测试并识别测试文件自身变更。"""
    direct_files = sorted({hit.file_path for hit in fanout.all_test_direct})
    direct_set = set(direct_files)
    suspect_files = sorted(
        {
            hit.file_path
            for hit in fanout.all_test_suspect
            if hit.file_path not in direct_set
        }
    )

    modified_tests: set[str] = set()
    for file_diff in fanout.symbol_map.snapshot.files:
        for path_str in (file_diff.old_path, file_diff.new_path):
            if path_str and path_str.endswith(".py") and _is_test_path(Path(path_str)):
                modified_tests.add(path_str)

    return CandidateTestPlan(
        direct_test_files=tuple(direct_files),
        suspect_test_files=tuple(suspect_files),
        modified_test_files=tuple(sorted(modified_tests)),
    )


def _materialize_revision_copy(repo_root: Path, revision: str, dest_dir: Path) -> None:
    """将指定版本侧源码导出到独立临时副本目录，绝对不触碰或切换原工作区。"""
    dest_dir.mkdir(parents=True, exist_ok=True)
    if revision == REF_EMPTY_TREE:
        return

    if revision == REF_WORKTREE:
        for root_str, dir_names, file_names in os.walk(repo_root):
            dir_names[:] = [d for d in dir_names if d not in IGNORED_DIRS]
            cur = Path(root_str)
            rel_dir = cur.relative_to(repo_root)
            target_dir = dest_dir / rel_dir
            target_dir.mkdir(parents=True, exist_ok=True)
            for fname in file_names:
                src_file = cur / fname
                if src_file.is_symlink():
                    continue
                shutil.copy2(src_file, target_dir / fname)
        return

    if revision == REF_INDEX:
        ls_proc = _run_git(repo_root, ["ls-files"])
        if ls_proc.returncode != 0:
            raise RuntimeError(f"无法枚举暂存区文件: {ls_proc.stderr.strip()}")
        for raw_line in ls_proc.stdout.splitlines():
            rel_posix = _normalize_git_path(raw_line)
            if not rel_posix:
                continue
            blob_proc = subprocess.run(
                ["git", "-C", str(repo_root), "show", f":{rel_posix}"],
                capture_output=True,
                check=False,
            )
            if blob_proc.returncode != 0:
                continue
            out_path = dest_dir / rel_posix
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(blob_proc.stdout)
        return

    # 普通 commit SHA：通过 git ls-tree + cat-file/show 导出字节，零工作区切换且跨平台稳定
    tree_proc = _run_git(repo_root, ["ls-tree", "-r", "--name-only", revision])
    if tree_proc.returncode != 0:
        raise RuntimeError(f"无法读取提交 {revision} 文件树: {tree_proc.stderr.strip()}")
    for raw_line in tree_proc.stdout.splitlines():
        rel_posix = _normalize_git_path(raw_line)
        if not rel_posix:
            continue
        blob_proc = subprocess.run(
            ["git", "-C", str(repo_root), "show", f"{revision}:{rel_posix}"],
            capture_output=True,
            check=False,
        )
        if blob_proc.returncode != 0:
            continue
        out_path = dest_dir / rel_posix
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(blob_proc.stdout)


def _execute_pytest_in_copy(
    copy_root: Path,
    *,
    revision: str,
    target_tests: tuple[str, ...],
    python_executable: str,
    timeout_seconds: int,
) -> SingleTestRunResult:
    """在隔离副本目录中以统一环境执行 pytest，防止前次残留污染后次结果。"""
    existing_targets = [path for path in target_tests if (copy_root / path).is_file()]
    cmd = (python_executable, "-m", "pytest", *existing_targets, "-q", "--tb=short")
    if not existing_targets:
        return SingleTestRunResult(
            revision=revision,
            command=cmd,
            exit_code=None,
            passed=False,
            timed_out=False,
            duration_seconds=0.0,
            stdout_tail="",
            stderr_tail="该版本副本中不存在目标候选测试文件。",
        )

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    python_paths = [str(copy_root)]
    if (copy_root / "src").is_dir():
        python_paths.insert(0, str(copy_root / "src"))
    if env.get("PYTHONPATH"):
        python_paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(python_paths)

    start = time.perf_counter()
    try:
        proc = subprocess.run(
            list(cmd),
            cwd=str(copy_root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
        )
        elapsed = round(time.perf_counter() - start, 3)
        return SingleTestRunResult(
            revision=revision,
            command=cmd,
            exit_code=proc.returncode,
            passed=proc.returncode == 0,
            timed_out=False,
            duration_seconds=elapsed,
            stdout_tail=proc.stdout[-2000:],
            stderr_tail=proc.stderr[-1000:],
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = round(time.perf_counter() - start, 3)
        return SingleTestRunResult(
            revision=revision,
            command=cmd,
            exit_code=None,
            passed=False,
            timed_out=True,
            duration_seconds=elapsed,
            stdout_tail=str(exc.stdout or "")[-1000:],
            stderr_tail=f"测试执行超时（>{timeout_seconds}s）。",
        )
    except OSError as exc:
        elapsed = round(time.perf_counter() - start, 3)
        return SingleTestRunResult(
            revision=revision,
            command=cmd,
            exit_code=None,
            passed=False,
            timed_out=False,
            duration_seconds=elapsed,
            stdout_tail="",
            stderr_tail=f"启动测试进程失败: {exc}",
        )


def run_before_after_test_probe(
    fanout: ImpactFanoutReport,
    *,
    authorized: bool = False,
    timeout_seconds: int = 30,
    python_executable: str | None = None,
    repeat_on_new_failure: bool = True,
) -> TestProbeReport:
    """在用户明确授权的独立测试副本中执行修改前/后同环境对比测试。"""
    plan = locate_candidate_tests(fanout)
    py_exec = python_executable or sys.executable
    target_tests = plan.direct_test_files or plan.all_candidate_files

    if not authorized:
        return TestProbeReport(
            plan=plan,
            verdict=TestComparisonVerdict.UNCONFIRMED,
            authorized=False,
            target_tests=target_tests,
            python_executable=py_exec,
            summary="未获得用户明确授权（authorized=False），已跳过测试执行，未触碰当前工作区。",
            environment_notes=("可通过显式授权参数（CLI `--run-tests`）在隔离副本中执行前后对比。",),
        )

    if not target_tests:
        return TestProbeReport(
            plan=plan,
            verdict=TestComparisonVerdict.UNCONFIRMED,
            authorized=True,
            target_tests=(),
            python_executable=py_exec,
            summary="未定位到与变更符号直接关联的候选测试文件（缺少测试不否定已有静态破坏证据）。",
        )

    # 若候选测试文件本身在本次 Diff 中发生变化，分别报告测试内容变化与实现变化，不直接比较不同断言红绿
    overlap_modified = sorted(set(target_tests) & set(plan.modified_test_files))
    if overlap_modified:
        return TestProbeReport(
            plan=plan,
            verdict=TestComparisonVerdict.TEST_FILE_MODIFIED_SEPARATE_REPORT,
            authorized=True,
            target_tests=target_tests,
            python_executable=py_exec,
            summary=(
                f"候选测试文件本身在本次 Diff 中发生修改（{', '.join(overlap_modified)}），"
                "按规则分别报告测试内容变更与实现变更，不直接对比不同断言的前后红绿。"
            ),
            environment_notes=("已阻止直接将不同断言版本的红绿结果混同为回归证据。",),
        )

    snapshot = fanout.symbol_map.snapshot
    env_notes = (
        f"解释器: {py_exec}",
        f"隔离策略: 独立临时副本（不切换/覆盖/清理原工作区），超时上限 {timeout_seconds}s，PYTHONDONTWRITEBYTECODE=1",
    )

    try:
        with tempfile.TemporaryDirectory(prefix="code_agent_probe_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            old_copy = tmp_root / "old_copy"
            new_copy = tmp_root / "new_copy"
            _materialize_revision_copy(snapshot.repo_path, snapshot.old_revision, old_copy)
            _materialize_revision_copy(snapshot.repo_path, snapshot.new_revision, new_copy)

            old_run = _execute_pytest_in_copy(
                old_copy,
                revision=snapshot.old_revision,
                target_tests=target_tests,
                python_executable=py_exec,
                timeout_seconds=timeout_seconds,
            )
            new_run = _execute_pytest_in_copy(
                new_copy,
                revision=snapshot.new_revision,
                target_tests=target_tests,
                python_executable=py_exec,
                timeout_seconds=timeout_seconds,
            )

            repeat_run: SingleTestRunResult | None = None
            if old_run.exit_code is None or new_run.exit_code is None:
                verdict = TestComparisonVerdict.UNCONFIRMED
                summary = "修改前或修改后测试副本无法正常执行（缺失文件/超时/环境异常），结果记为未确认。"
            elif old_run.passed and not new_run.passed:
                if repeat_on_new_failure:
                    repeat_run = _execute_pytest_in_copy(
                        new_copy,
                        revision=snapshot.new_revision,
                        target_tests=target_tests,
                        python_executable=py_exec,
                        timeout_seconds=timeout_seconds,
                    )
                if repeat_run is not None and repeat_run.passed:
                    verdict = TestComparisonVerdict.UNCONFIRMED
                    summary = "修改后首次失败但重复验证通过（疑似偶发/环境波动），记为未确认。"
                else:
                    verdict = TestComparisonVerdict.NEW_FAILURE_EVIDENCE
                    summary = (
                        f"同环境前后对比确认新增失败证据（修改前 PASS -> 修改后 FAIL，测试: {', '.join(target_tests)}）。"
                    )
            elif not old_run.passed and not new_run.passed:
                verdict = TestComparisonVerdict.PREEXISTING_FAILURE
                summary = (
                    f"修改前基线已失败、修改后仍失败（记为既有失败，不直接归因于本次改动；测试: {', '.join(target_tests)}）。"
                )
            elif old_run.passed and new_run.passed:
                verdict = TestComparisonVerdict.NO_REGRESSION_IN_EXECUTED_TESTS
                summary = (
                    f"已执行候选测试修改前后均通过（{', '.join(target_tests)}）；"
                    "仅表示已执行测试未发现问题，不证明整体无影响。"
                )
            else:
                verdict = TestComparisonVerdict.FIXED_OR_CHANGED
                summary = f"修改前失败、修改后通过（{', '.join(target_tests)}）。"

            return TestProbeReport(
                plan=plan,
                verdict=verdict,
                authorized=True,
                target_tests=target_tests,
                old_run=old_run,
                new_run=new_run,
                repeat_new_run=repeat_run,
                python_executable=py_exec,
                summary=summary,
                environment_notes=env_notes,
            )
    except Exception as exc:
        return TestProbeReport(
            plan=plan,
            verdict=TestComparisonVerdict.UNCONFIRMED,
            authorized=True,
            target_tests=target_tests,
            python_executable=py_exec,
            summary=f"准备隔离测试副本失败，结果记为未确认: {exc}",
            environment_notes=env_notes,
        )
