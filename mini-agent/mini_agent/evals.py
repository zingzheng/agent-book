"""Agent 评测框架与回归对比（对应《驾驭 Agent》第22章）。

提供：
- EvalCase: 版本化评测用例（支持确定性断言与加权规则评分）
- EvalRunner: 执行 k 次独立试验，计算 pass^k / pass@k / 平均分
- diff_reports / EvalDiff: 基线与候选版本的回归 diff 报告
"""

from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from mini_agent.types import Message, ToolCall, ToolResult

AssertionFn = Callable[["EvalOutput"], bool]
ScoreFn = Callable[["EvalOutput"], float]
SubjectFn = Callable[[str], Any]


@dataclass
class EvalOutput:
    """被测 Agent 单次试验的归一化输出。"""

    text: str
    messages: list[Message] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)
    steps: int = 1
    tokens: int = 0
    stopped_reason: str = "done"
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ScoringRule:
    """可加权的规则评分项，fn 返回 [0.0, 1.0] 之间的得分。"""

    name: str
    fn: ScoreFn
    weight: float = 1.0


@dataclass
class EvalCase:
    """版本化评测用例。"""

    id: str
    task: str
    version: str = "1.0"
    expected: str | None = None
    must_contain: list[str] = field(default_factory=list)
    must_not_contain: list[str] = field(default_factory=list)
    regex_patterns: list[str] = field(default_factory=list)
    expected_tools: list[str] = field(default_factory=list)
    max_steps: int | None = None
    max_tokens: int | None = None
    assertions: list[tuple[str, AssertionFn]] = field(default_factory=list)
    rules: list[ScoringRule] = field(default_factory=list)
    pass_threshold: float = 1.0
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CheckResult:
    """单条确定性断言的执行结果。"""

    name: str
    passed: bool
    detail: str = ""


@dataclass
class TrialResult:
    """单次试验的断言、规则评分与最终判定。"""

    trial_index: int
    passed: bool
    score: float
    checks: list[CheckResult]
    rule_scores: dict[str, float]
    output: EvalOutput
    duration_s: float


@dataclass
class CaseEvalSummary:
    """单个用例在 n 次试验下的汇总指标（含 pass^k 与 pass@k）。"""

    case_id: str
    case_version: str
    n: int
    k: int
    passed_count: int
    pass_rate: float
    pass_pow_k: float
    pass_at_k: float
    avg_score: float
    trials: list[TrialResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "case_version": self.case_version,
            "n": self.n,
            "k": self.k,
            "passed_count": self.passed_count,
            "pass_rate": self.pass_rate,
            "pass_pow_k": self.pass_pow_k,
            "pass_at_k": self.pass_at_k,
            "avg_score": self.avg_score,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CaseEvalSummary:
        return cls(
            case_id=str(data["case_id"]),
            case_version=str(data.get("case_version", "1.0")),
            n=int(data["n"]),
            k=int(data["k"]),
            passed_count=int(data["passed_count"]),
            pass_rate=float(data["pass_rate"]),
            pass_pow_k=float(data["pass_pow_k"]),
            pass_at_k=float(data.get("pass_at_k", data["pass_rate"])),
            avg_score=float(data["avg_score"]),
            trials=[],
        )


@dataclass
class EvalReport:
    """一次完整评测套件运行的报告，可序列化为基线用于回归对比。"""

    suite_version: str
    k: int
    n: int
    cases: list[CaseEvalSummary]
    pass_rate: float
    pass_pow_k: float
    pass_at_k: float
    avg_score: float
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "suite_version": self.suite_version,
            "k": self.k,
            "n": self.n,
            "pass_rate": self.pass_rate,
            "pass_pow_k": self.pass_pow_k,
            "pass_at_k": self.pass_at_k,
            "avg_score": self.avg_score,
            "metadata": dict(self.metadata),
            "cases": [c.to_dict() for c in self.cases],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvalReport:
        cases = [CaseEvalSummary.from_dict(c) for c in data.get("cases", [])]
        return cls(
            suite_version=str(data.get("suite_version", "1.0")),
            k=int(data.get("k", 1)),
            n=int(data.get("n", data.get("k", 1))),
            cases=cases,
            pass_rate=float(data.get("pass_rate", 0.0)),
            pass_pow_k=float(data.get("pass_pow_k", 0.0)),
            pass_at_k=float(data.get("pass_at_k", 0.0)),
            avg_score=float(data.get("avg_score", 0.0)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass
class CaseDiff:
    """单个用例在基线与候选报告之间的差异。"""

    case_id: str
    status: str  # regressed / improved / unchanged / added / removed
    baseline_version: str | None
    candidate_version: str | None
    version_changed: bool
    baseline_pass_pow_k: float | None
    candidate_pass_pow_k: float | None
    baseline_score: float | None
    candidate_score: float | None


@dataclass
class EvalDiff:
    """回归 diff 报告。"""

    baseline_version: str
    candidate_version: str
    pass_rate_delta: float
    pass_pow_k_delta: float
    avg_score_delta: float
    regressed: list[CaseDiff] = field(default_factory=list)
    improved: list[CaseDiff] = field(default_factory=list)
    unchanged: list[CaseDiff] = field(default_factory=list)
    added: list[CaseDiff] = field(default_factory=list)
    removed: list[CaseDiff] = field(default_factory=list)
    version_changed: list[CaseDiff] = field(default_factory=list)

    @property
    def has_regression(self) -> bool:
        return len(self.regressed) > 0

    def to_dict(self) -> dict[str, Any]:
        def _pack(items: list[CaseDiff]) -> list[dict[str, Any]]:
            return [
                {
                    "case_id": d.case_id,
                    "status": d.status,
                    "baseline_version": d.baseline_version,
                    "candidate_version": d.candidate_version,
                    "version_changed": d.version_changed,
                    "baseline_pass_pow_k": d.baseline_pass_pow_k,
                    "candidate_pass_pow_k": d.candidate_pass_pow_k,
                    "baseline_score": d.baseline_score,
                    "candidate_score": d.candidate_score,
                }
                for d in items
            ]

        return {
            "baseline_version": self.baseline_version,
            "candidate_version": self.candidate_version,
            "has_regression": self.has_regression,
            "pass_rate_delta": self.pass_rate_delta,
            "pass_pow_k_delta": self.pass_pow_k_delta,
            "avg_score_delta": self.avg_score_delta,
            "regressed": _pack(self.regressed),
            "improved": _pack(self.improved),
            "unchanged": _pack(self.unchanged),
            "added": _pack(self.added),
            "removed": _pack(self.removed),
            "version_changed": _pack(self.version_changed),
        }

    def format_markdown(self) -> str:
        """生成便于阅读与 CI 存档的 Markdown 回归报告。"""
        lines = [
            f"# Eval Regression Diff ({self.baseline_version} -> {self.candidate_version})",
            "",
            f"- Regression detected: **{'YES' if self.has_regression else 'NO'}**",
            f"- pass_rate delta: `{self.pass_rate_delta:+.3f}`",
            f"- pass^k delta: `{self.pass_pow_k_delta:+.3f}`",
            f"- avg_score delta: `{self.avg_score_delta:+.3f}`",
            f"- Counts: regressed={len(self.regressed)}, improved={len(self.improved)}, "
            f"unchanged={len(self.unchanged)}, added={len(self.added)}, removed={len(self.removed)}",
        ]
        if self.version_changed:
            lines.append(
                "- Version-changed cases: "
                + ", ".join(
                    f"{d.case_id} ({d.baseline_version}->{d.candidate_version})"
                    for d in self.version_changed
                )
            )
        if self.regressed:
            lines.append("")
            lines.append("## Regressed Cases")
            for d in self.regressed:
                lines.append(
                    f"- `{d.case_id}`: pass^k {d.baseline_pass_pow_k:.3f} -> {d.candidate_pass_pow_k:.3f}, "
                    f"score {d.baseline_score:.3f} -> {d.candidate_score:.3f}"
                )
        if self.improved:
            lines.append("")
            lines.append("## Improved Cases")
            for d in self.improved:
                lines.append(
                    f"- `{d.case_id}`: pass^k {d.baseline_pass_pow_k:.3f} -> {d.candidate_pass_pow_k:.3f}, "
                    f"score {d.baseline_score:.3f} -> {d.candidate_score:.3f}"
                )
        return "\n".join(lines)


def pass_pow_k(n: int, c: int, k: int) -> float:
    """计算 pass^k 无偏估计：C(c, k) / C(n, k)（衡量连续 k 次全部稳定的可靠性）。"""
    if k <= 0 or n <= 0 or k > n:
        raise ValueError(f"invalid pass^k params: n={n}, c={c}, k={k}")
    if c < k:
        return 0.0
    return math.comb(c, k) / math.comb(n, k)


def pass_at_k(n: int, c: int, k: int) -> float:
    """计算 pass@k 无偏估计：1 - C(n - c, k) / C(n, k)（衡量 k 次中至少成功一次的能力上限）。"""
    if k <= 0 or n <= 0 or k > n:
        raise ValueError(f"invalid pass@k params: n={n}, c={c}, k={k}")
    if n - c < k:
        return 1.0
    return 1.0 - (math.comb(n - c, k) / math.comb(n, k))


def _extract_tool_names(messages: list[Message], explicit_tools: Any = None) -> list[str]:
    names: list[str] = []
    if explicit_tools:
        for item in explicit_tools:
            if isinstance(item, ToolCall):
                names.append(item.name)
            elif isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict) and "name" in item:
                names.append(str(item["name"]))
    for msg in messages:
        if msg.role == "tool" and msg.name:
            names.append(msg.name)
    return names


def _extract_tokens(usage: dict[str, Any] | None) -> int:
    if not usage:
        return 0
    if "total_tokens" in usage:
        return int(usage["total_tokens"])
    return int(usage.get("input_tokens", usage.get("prompt_tokens", 0))) + int(
        usage.get("output_tokens", usage.get("completion_tokens", 0))
    )


def _normalize_eval_output(raw: Any) -> EvalOutput:
    """将 Runtime.run 返回值、ToolResult、dict 或字符串统一为 EvalOutput。"""
    if isinstance(raw, EvalOutput):
        return raw

    if isinstance(raw, ToolResult):
        return EvalOutput(
            text=raw.content,
            stopped_reason="done" if raw.ok else "error",
            error=raw.error,
        )

    if hasattr(raw, "final_text") and hasattr(raw, "messages"):
        msgs = list(getattr(raw, "messages", []) or [])
        usage = getattr(raw, "usage", None) or {}
        return EvalOutput(
            text=str(getattr(raw, "final_text", "")),
            messages=msgs,
            tool_calls=_extract_tool_names(msgs, getattr(raw, "tool_calls", None)),
            steps=int(getattr(raw, "steps", 1)),
            tokens=_extract_tokens(usage),
            stopped_reason=str(getattr(raw, "stopped_reason", "done")),
        )

    if isinstance(raw, dict):
        msgs = list(raw.get("messages", []))
        usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else None
        return EvalOutput(
            text=str(raw.get("text", raw.get("final_text", raw.get("output", "")))),
            messages=msgs,
            tool_calls=_extract_tool_names(msgs, raw.get("tool_calls")),
            steps=int(raw.get("steps", 1)),
            tokens=int(raw.get("tokens", _extract_tokens(usage))),
            stopped_reason=str(raw.get("stopped_reason", "done")),
            error=raw.get("error"),
            metadata=dict(raw.get("metadata", {})),
        )

    return EvalOutput(text=str(raw))


def diff_reports(
    baseline: EvalReport,
    candidate: EvalReport,
    *,
    score_eps: float = 1e-6,
) -> EvalDiff:
    """比较基线报告与候选报告，识别退化、改进、增删与用例版本变化。"""
    base_map = {c.case_id: c for c in baseline.cases}
    cand_map = {c.case_id: c for c in candidate.cases}
    all_ids = sorted(set(base_map) | set(cand_map))

    diff = EvalDiff(
        baseline_version=baseline.suite_version,
        candidate_version=candidate.suite_version,
        pass_rate_delta=candidate.pass_rate - baseline.pass_rate,
        pass_pow_k_delta=candidate.pass_pow_k - baseline.pass_pow_k,
        avg_score_delta=candidate.avg_score - baseline.avg_score,
    )

    for cid in all_ids:
        b = base_map.get(cid)
        c = cand_map.get(cid)
        if b is None and c is not None:
            diff.added.append(
                CaseDiff(
                    case_id=cid,
                    status="added",
                    baseline_version=None,
                    candidate_version=c.case_version,
                    version_changed=False,
                    baseline_pass_pow_k=None,
                    candidate_pass_pow_k=c.pass_pow_k,
                    baseline_score=None,
                    candidate_score=c.avg_score,
                )
            )
            continue
        if b is not None and c is None:
            diff.removed.append(
                CaseDiff(
                    case_id=cid,
                    status="removed",
                    baseline_version=b.case_version,
                    candidate_version=None,
                    version_changed=False,
                    baseline_pass_pow_k=b.pass_pow_k,
                    candidate_pass_pow_k=None,
                    baseline_score=b.avg_score,
                    candidate_score=None,
                )
            )
            continue

        assert b is not None and c is not None
        ver_changed = b.case_version != c.case_version
        pow_delta = c.pass_pow_k - b.pass_pow_k
        rate_delta = c.pass_rate - b.pass_rate
        score_delta = c.avg_score - b.avg_score

        if pow_delta < -score_eps or rate_delta < -score_eps or score_delta < -score_eps:
            status = "regressed"
        elif pow_delta > score_eps or rate_delta > score_eps or score_delta > score_eps:
            status = "improved"
        else:
            status = "unchanged"

        entry = CaseDiff(
            case_id=cid,
            status=status,
            baseline_version=b.case_version,
            candidate_version=c.case_version,
            version_changed=ver_changed,
            baseline_pass_pow_k=b.pass_pow_k,
            candidate_pass_pow_k=c.pass_pow_k,
            baseline_score=b.avg_score,
            candidate_score=c.avg_score,
        )
        if ver_changed:
            diff.version_changed.append(entry)
        getattr(diff, status).append(entry)

    return diff


class EvalRunner:
    """离线评测执行器：运行版本化用例、确定性断言、规则评分与 pass^k 统计。"""

    def __init__(self, *, suite_version: str = "1.0", tracer: Any | None = None) -> None:
        self.suite_version = suite_version
        self.tracer = tracer

    def evaluate_output(self, case: EvalCase, output: EvalOutput) -> tuple[bool, float, list[CheckResult], dict[str, float]]:
        """对单次输出执行确定性断言与规则评分。"""
        checks: list[CheckResult] = []
        if output.error is not None:
            checks.append(CheckResult("no_runtime_error", False, output.error))

        if case.expected is not None:
            ok = output.text.strip() == case.expected.strip()
            checks.append(
                CheckResult("exact_match", ok, "" if ok else f"expected={case.expected!r}, got={output.text!r}")
            )

        for needle in case.must_contain:
            ok = needle in output.text
            checks.append(CheckResult(f"must_contain:{needle}", ok, "" if ok else f"missing {needle!r}"))

        for forbidden in case.must_not_contain:
            ok = forbidden not in output.text
            checks.append(CheckResult(f"must_not_contain:{forbidden}", ok, "" if ok else f"found {forbidden!r}"))

        for pattern in case.regex_patterns:
            ok = re.search(pattern, output.text) is not None
            checks.append(CheckResult(f"regex:{pattern}", ok, "" if ok else f"pattern {pattern!r} not matched"))

        for tool_name in case.expected_tools:
            ok = tool_name in output.tool_calls
            checks.append(
                CheckResult(f"expected_tool:{tool_name}", ok, "" if ok else f"tools={output.tool_calls}")
            )

        if case.max_steps is not None:
            ok = output.steps <= case.max_steps
            checks.append(
                CheckResult("max_steps", ok, "" if ok else f"steps={output.steps} > {case.max_steps}")
            )

        if case.max_tokens is not None:
            ok = output.tokens <= case.max_tokens
            checks.append(
                CheckResult("max_tokens", ok, "" if ok else f"tokens={output.tokens} > {case.max_tokens}")
            )

        for name, fn in case.assertions:
            try:
                ok = bool(fn(output))
                detail = "" if ok else "assertion returned False"
            except Exception as exc:
                ok = False
                detail = f"{type(exc).__name__}: {exc}"
            checks.append(CheckResult(name, ok, detail))

        rule_scores: dict[str, float] = {}
        if case.rules:
            total_weight = 0.0
            weighted_sum = 0.0
            for rule in case.rules:
                raw_score = float(rule.fn(output))
                clamped = max(0.0, min(1.0, raw_score))
                rule_scores[rule.name] = clamped
                weighted_sum += clamped * rule.weight
                total_weight += rule.weight
            score = weighted_sum / total_weight if total_weight > 0 else 0.0
        elif checks:
            score = sum(1.0 for c in checks if c.passed) / len(checks)
        else:
            score = 1.0

        all_checks_ok = all(c.passed for c in checks)
        passed = all_checks_ok and score >= case.pass_threshold
        return passed, score, checks, rule_scores

    def run_case(
        self,
        subject: SubjectFn,
        case: EvalCase,
        *,
        k: int = 1,
        n: int | None = None,
    ) -> CaseEvalSummary:
        """对单个用例运行 n 次（默认 n=k），计算 pass^k 与平均分。"""
        trials_n = k if n is None else n
        if k <= 0 or trials_n < k:
            raise ValueError(f"require n >= k >= 1, got n={trials_n}, k={k}")

        trials: list[TrialResult] = []
        for idx in range(trials_n):
            t0 = time.monotonic()
            try:
                if self.tracer is not None:
                    with self.tracer.span(
                        "eval.trial",
                        attributes={"case_id": case.id, "case_version": case.version, "trial": idx},
                    ):
                        raw = subject(case.task)
                else:
                    raw = subject(case.task)
                output = _normalize_eval_output(raw)
            except Exception as exc:
                output = EvalOutput(text="", stopped_reason="error", error=f"{type(exc).__name__}: {exc}")
            duration_s = time.monotonic() - t0
            passed, score, checks, rule_scores = self.evaluate_output(case, output)
            trials.append(
                TrialResult(
                    trial_index=idx,
                    passed=passed,
                    score=score,
                    checks=checks,
                    rule_scores=rule_scores,
                    output=output,
                    duration_s=duration_s,
                )
            )

        passed_count = sum(1 for t in trials if t.passed)
        return CaseEvalSummary(
            case_id=case.id,
            case_version=case.version,
            n=trials_n,
            k=k,
            passed_count=passed_count,
            pass_rate=passed_count / trials_n,
            pass_pow_k=pass_pow_k(trials_n, passed_count, k),
            pass_at_k=pass_at_k(trials_n, passed_count, k),
            avg_score=sum(t.score for t in trials) / trials_n,
            trials=trials,
        )

    def run(
        self,
        subject: SubjectFn,
        cases: list[EvalCase],
        *,
        k: int = 1,
        n: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> EvalReport:
        """执行整套评测用例并生成 EvalReport。"""
        trials_n = k if n is None else n
        summaries = [self.run_case(subject, case, k=k, n=trials_n) for case in cases]
        if summaries:
            avg_pass_rate = sum(s.pass_rate for s in summaries) / len(summaries)
            avg_pass_pow_k = sum(s.pass_pow_k for s in summaries) / len(summaries)
            avg_pass_at_k = sum(s.pass_at_k for s in summaries) / len(summaries)
            avg_score = sum(s.avg_score for s in summaries) / len(summaries)
        else:
            avg_pass_rate = avg_pass_pow_k = avg_pass_at_k = avg_score = 0.0

        return EvalReport(
            suite_version=self.suite_version,
            k=k,
            n=trials_n,
            cases=summaries,
            pass_rate=avg_pass_rate,
            pass_pow_k=avg_pass_pow_k,
            pass_at_k=avg_pass_at_k,
            avg_score=avg_score,
            metadata=dict(metadata or {}),
        )

    @staticmethod
    def diff(baseline: EvalReport, candidate: EvalReport, *, score_eps: float = 1e-6) -> EvalDiff:
        """对比基线与候选评测报告。"""
        return diff_reports(baseline, candidate, score_eps=score_eps)
