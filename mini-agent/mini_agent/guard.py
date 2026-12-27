"""生产级运行护栏：预算熔断、幂等去重与断路器（对应《驾驭 Agent》第23章）。

提供：
- BudgetGuard: Token 与费用上限熔断
- IdempotencyStore: 幂等键去重与结果缓存（防写工具重试重复扣费/重复写入）
- CircuitBreaker: 滑动窗口失败率熔断与半开试探恢复
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

from mini_agent.types import ToolResult

T = TypeVar("T")


class GuardError(RuntimeError):
    """护栏拦截基类异常。"""


class BudgetExceededError(GuardError):
    """超出 Token 或费用预算上限时抛出。"""


class CircuitOpenError(GuardError):
    """断路器处于熔断（open）或半开配额已满状态时抛出。"""


@dataclass
class BudgetSnapshot:
    """当前预算消耗快照。"""

    tokens_used: int
    cost_used: float
    max_tokens: int | None
    max_cost: float | None
    tripped: bool
    reason: str | None = None


class BudgetGuard:
    """Token 与费用预算熔断器。"""

    def __init__(
        self,
        max_cost: float | None = None,
        max_tokens: int | None = None,
        *,
        price_per_1k_input: float = 0.0,
        price_per_1k_output: float = 0.0,
    ) -> None:
        if max_cost is not None and max_cost < 0:
            raise ValueError("max_cost must be non-negative")
        if max_tokens is not None and max_tokens < 0:
            raise ValueError("max_tokens must be non-negative")
        self.max_cost = max_cost
        self.max_tokens = max_tokens
        self.price_per_1k_input = float(price_per_1k_input)
        self.price_per_1k_output = float(price_per_1k_output)
        self._tokens_used = 0
        self._cost_used = 0.0
        self._tripped = False
        self._reason: str | None = None
        self._lock = threading.Lock()

    @property
    def tokens_used(self) -> int:
        with self._lock:
            return self._tokens_used

    @property
    def cost_used(self) -> float:
        with self._lock:
            return self._cost_used

    @property
    def is_tripped(self) -> bool:
        with self._lock:
            return self._tripped

    @property
    def remaining_tokens(self) -> int | None:
        if self.max_tokens is None:
            return None
        with self._lock:
            return max(0, self.max_tokens - self._tokens_used)

    @property
    def remaining_cost(self) -> float | None:
        if self.max_cost is None:
            return None
        with self._lock:
            return max(0.0, self.max_cost - self._cost_used)

    def estimate_cost(self, usage: dict[str, Any]) -> float:
        """根据 ModelResponse.usage 估算单次调用费用。"""
        if "cost" in usage:
            return float(usage["cost"])
        in_tok = int(usage.get("input_tokens", usage.get("prompt_tokens", 0)))
        out_tok = int(usage.get("output_tokens", usage.get("completion_tokens", 0)))
        return (in_tok / 1000.0) * self.price_per_1k_input + (out_tok / 1000.0) * self.price_per_1k_output

    def check(self, *, extra_tokens: int = 0, extra_cost: float = 0.0) -> None:
        """调用前预检：若已熔断或本次预估超限则抛出 BudgetExceededError。"""
        with self._lock:
            if self._tripped:
                raise BudgetExceededError(self._reason or "budget already tripped")
            if self.max_tokens is not None and self._tokens_used + extra_tokens > self.max_tokens:
                raise BudgetExceededError(
                    f"token budget exceeded: {self._tokens_used + extra_tokens} > {self.max_tokens}"
                )
            if self.max_cost is not None and self._cost_used + extra_cost > self.max_cost:
                raise BudgetExceededError(
                    f"cost budget exceeded: {self._cost_used + extra_cost:.6f} > {self.max_cost:.6f}"
                )

    def record(
        self,
        *,
        tokens: int = 0,
        cost: float = 0.0,
        usage: dict[str, Any] | None = None,
    ) -> BudgetSnapshot:
        """记账并检查是否触发熔断；超限时置 tripped=True 并抛出 BudgetExceededError。"""
        if usage is not None:
            if tokens == 0:
                if "total_tokens" in usage:
                    tokens = int(usage["total_tokens"])
                else:
                    tokens = int(usage.get("input_tokens", usage.get("prompt_tokens", 0))) + int(
                        usage.get("output_tokens", usage.get("completion_tokens", 0))
                    )
            if cost == 0.0:
                cost = self.estimate_cost(usage)

        with self._lock:
            self._tokens_used += int(tokens)
            self._cost_used += float(cost)
            if self.max_tokens is not None and self._tokens_used > self.max_tokens:
                self._tripped = True
                self._reason = f"token budget exceeded: {self._tokens_used} > {self.max_tokens}"
                raise BudgetExceededError(self._reason)
            if self.max_cost is not None and self._cost_used > self.max_cost:
                self._tripped = True
                self._reason = f"cost budget exceeded: {self._cost_used:.6f} > {self.max_cost:.6f}"
                raise BudgetExceededError(self._reason)
            return BudgetSnapshot(
                tokens_used=self._tokens_used,
                cost_used=self._cost_used,
                max_tokens=self.max_tokens,
                max_cost=self.max_cost,
                tripped=self._tripped,
                reason=self._reason,
            )

    def snapshot(self) -> BudgetSnapshot:
        with self._lock:
            return BudgetSnapshot(
                tokens_used=self._tokens_used,
                cost_used=self._cost_used,
                max_tokens=self.max_tokens,
                max_cost=self.max_cost,
                tripped=self._tripped,
                reason=self._reason,
            )

    def reset(self) -> None:
        with self._lock:
            self._tokens_used = 0
            self._cost_used = 0.0
            self._tripped = False
            self._reason = None


@dataclass
class IdempotencyEntry:
    """幂等存储中的单条记录。"""

    key: str
    value: Any
    created_at: float
    expires_at: float | None = None


class IdempotencyStore:
    """基于幂等键的去重存储：同一键在有效期内只执行一次，后续重放缓存结果。"""

    def __init__(
        self,
        ttl_s: float | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_s is not None and ttl_s <= 0:
            raise ValueError("ttl_s must be positive")
        self.ttl_s = ttl_s
        self._clock = clock
        self._entries: dict[str, IdempotencyEntry] = {}
        self._lock = threading.Lock()
        self._key_locks: dict[str, threading.Lock] = {}

    @staticmethod
    def make_key(tool_name: str, arguments: dict[str, Any], scope: str = "") -> str:
        """由工具名、规范化参数与作用域生成稳定的 SHA-256 幂等键。"""
        canonical = json.dumps(
            {"scope": scope, "tool": tool_name, "arguments": arguments},
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]

    def _is_expired(self, entry: IdempotencyEntry, now: float) -> bool:
        return entry.expires_at is not None and now >= entry.expires_at

    def _get_key_lock(self, key: str) -> threading.Lock:
        with self._lock:
            lock = self._key_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._key_locks[key] = lock
            return lock

    def get(self, key: str) -> tuple[bool, Any]:
        """查询幂等键，返回 (hit, value)；过期条目自动淘汰。"""
        now = float(self._clock())
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return False, None
            if self._is_expired(entry, now):
                del self._entries[key]
                return False, None
            return True, entry.value

    def contains(self, key: str) -> bool:
        hit, _ = self.get(key)
        return hit

    def put(self, key: str, value: Any, *, ttl_s: float | None = None) -> None:
        now = float(self._clock())
        eff_ttl = self.ttl_s if ttl_s is None else ttl_s
        expires_at = (now + eff_ttl) if eff_ttl is not None else None
        with self._lock:
            self._entries[key] = IdempotencyEntry(
                key=key,
                value=value,
                created_at=now,
                expires_at=expires_at,
            )

    def execute(
        self,
        key: str,
        fn: Callable[[], T],
        *,
        ttl_s: float | None = None,
        should_cache: Callable[[T], bool] | None = None,
    ) -> tuple[T, bool]:
        """按幂等键执行 fn，返回 (result, deduplicated)。

        - 若命中未过期缓存：直接返回 (cached_value, True)，不重复调用 fn。
        - 若未命中：对同一 key 串行加锁后执行 fn；抛异常时不缓存。
        """
        hit, cached = self.get(key)
        if hit:
            return cached, True

        key_lock = self._get_key_lock(key)
        with key_lock:
            hit, cached = self.get(key)
            if hit:
                return cached, True
            result = fn()
            if should_cache is None or should_cache(result):
                self.put(key, result, ttl_s=ttl_s)
            return result, False

    def delete(self, key: str) -> bool:
        with self._lock:
            return self._entries.pop(key, None) is not None

    def purge_expired(self) -> int:
        now = float(self._clock())
        with self._lock:
            expired = [k for k, v in self._entries.items() if self._is_expired(v, now)]
            for k in expired:
                del self._entries[k]
            return len(expired)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


def _default_is_failure(result: Any) -> bool:
    """默认失败判定：契约 ToolResult(ok=False) 视为失败。"""
    return isinstance(result, ToolResult) and not result.ok


class CircuitBreaker:
    """滑动窗口失败率熔断器，支持 closed / open / half_open 三态流转。"""

    def __init__(
        self,
        *,
        failure_rate_threshold: float = 0.5,
        min_samples: int = 5,
        window_size: int = 10,
        recovery_timeout_s: float = 30.0,
        half_open_max_calls: int = 2,
        is_failure: Callable[[Any], bool] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not (0.0 < failure_rate_threshold <= 1.0):
            raise ValueError("failure_rate_threshold must be in (0, 1]")
        if min_samples <= 0 or window_size < min_samples:
            raise ValueError("require window_size >= min_samples >= 1")
        if recovery_timeout_s < 0:
            raise ValueError("recovery_timeout_s must be non-negative")
        if half_open_max_calls <= 0:
            raise ValueError("half_open_max_calls must be positive")

        self.failure_rate_threshold = float(failure_rate_threshold)
        self.min_samples = int(min_samples)
        self.window_size = int(window_size)
        self.recovery_timeout_s = float(recovery_timeout_s)
        self.half_open_max_calls = int(half_open_max_calls)
        self._is_failure = is_failure or _default_is_failure
        self._clock = clock

        self._state: str = "closed"
        self._window: deque[bool] = deque(maxlen=self.window_size)
        self._opened_at: float | None = None
        self._half_open_in_flight = 0
        self._half_open_successes = 0
        self._lock = threading.Lock()

    def _maybe_transition_to_half_open(self) -> None:
        if self._state == "open" and self._opened_at is not None:
            if float(self._clock()) - self._opened_at >= self.recovery_timeout_s:
                self._state = "half_open"
                self._half_open_in_flight = 0
                self._half_open_successes = 0

    @property
    def state(self) -> str:
        with self._lock:
            self._maybe_transition_to_half_open()
            return self._state

    @property
    def failure_rate(self) -> float:
        with self._lock:
            if not self._window:
                return 0.0
            failures = sum(1 for ok in self._window if not ok)
            return failures / len(self._window)

    def allow_request(self) -> bool:
        """检查当前是否放行请求；半开态按 half_open_max_calls 限量放行试探。"""
        with self._lock:
            self._maybe_transition_to_half_open()
            if self._state == "closed":
                return True
            if self._state == "open":
                return False
            if self._half_open_in_flight + self._half_open_successes < self.half_open_max_calls:
                self._half_open_in_flight += 1
                return True
            return False

    def record_success(self) -> None:
        """记录一次成功调用；半开态连续试探达标则恢复为 closed。"""
        with self._lock:
            self._maybe_transition_to_half_open()
            if self._state == "half_open":
                if self._half_open_in_flight > 0:
                    self._half_open_in_flight -= 1
                self._half_open_successes += 1
                if self._half_open_successes >= self.half_open_max_calls:
                    self._state = "closed"
                    self._opened_at = None
                    self._half_open_in_flight = 0
                    self._half_open_successes = 0
                    self._window.clear()
            elif self._state == "closed":
                self._window.append(True)

    def record_failure(self) -> None:
        """记录一次失败调用；达到失败率阈值或半开试探失败时熔断为 open。"""
        with self._lock:
            self._maybe_transition_to_half_open()
            if self._state == "half_open":
                if self._half_open_in_flight > 0:
                    self._half_open_in_flight -= 1
                self._state = "open"
                self._opened_at = float(self._clock())
                self._half_open_successes = 0
                return
            if self._state == "open":
                return

            self._window.append(False)
            if len(self._window) >= self.min_samples:
                failures = sum(1 for ok in self._window if not ok)
                if (failures / len(self._window)) >= self.failure_rate_threshold:
                    self._state = "open"
                    self._opened_at = float(self._clock())

    def call(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        """受断路器保护地执行 fn；熔断态直接抛 CircuitOpenError。"""
        if not self.allow_request():
            raise CircuitOpenError(f"circuit breaker is {self.state}")
        try:
            result = fn(*args, **kwargs)
        except Exception:
            self.record_failure()
            raise
        if self._is_failure(result):
            self.record_failure()
        else:
            self.record_success()
        return result

    def reset(self) -> None:
        with self._lock:
            self._state = "closed"
            self._window.clear()
            self._opened_at = None
            self._half_open_in_flight = 0
            self._half_open_successes = 0

    def stats(self) -> dict[str, Any]:
        with self._lock:
            self._maybe_transition_to_half_open()
            samples = len(self._window)
            failures = sum(1 for ok in self._window if not ok)
            return {
                "state": self._state,
                "samples": samples,
                "failures": failures,
                "failure_rate": (failures / samples) if samples else 0.0,
                "half_open_successes": self._half_open_successes,
            }
