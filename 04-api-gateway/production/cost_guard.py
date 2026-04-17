"""
Cost Guard — Bảo Vệ Budget LLM

Mục tiêu: Tránh bill bất ngờ từ LLM API.
- Đếm tokens đã dùng mỗi ngày
- Cảnh báo khi gần hết budget
- Block khi vượt budget

Trong production: lưu trong Redis/DB, không phải in-memory.
"""
import os
import time
import logging
from dataclasses import dataclass, field
from threading import Lock
from fastapi import HTTPException

logger = logging.getLogger(__name__)


# Giá token (tham khảo, thay đổi theo model)
PRICE_PER_1K_INPUT_TOKENS = 0.00015   # GPT-4o-mini: $0.15/1M input
PRICE_PER_1K_OUTPUT_TOKENS = 0.0006   # GPT-4o-mini: $0.60/1M output


def _today_utc() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _calculate_cost(input_tokens: int, output_tokens: int) -> float:
    input_cost = (input_tokens / 1000) * PRICE_PER_1K_INPUT_TOKENS
    output_cost = (output_tokens / 1000) * PRICE_PER_1K_OUTPUT_TOKENS
    return round(input_cost + output_cost, 6)


@dataclass
class UsageRecord:
    user_id: str
    input_tokens: int = 0
    output_tokens: int = 0
    request_count: int = 0
    day: str = field(default_factory=_today_utc)

    @property
    def total_cost_usd(self) -> float:
        return _calculate_cost(self.input_tokens, self.output_tokens)


class CostGuard:
    def __init__(
        self,
        daily_budget_usd: float = 1.0,       # $1/ngày per user
        global_daily_budget_usd: float = 10.0, # $10/ngày tổng cộng
        warn_at_pct: float = 0.8,              # Cảnh báo khi dùng 80%
    ):
        if daily_budget_usd < 0 or global_daily_budget_usd < 0:
            raise ValueError("Budgets must be >= 0.")
        if not 0 <= warn_at_pct <= 1:
            raise ValueError("warn_at_pct must be between 0 and 1.")

        self.daily_budget_usd = daily_budget_usd
        self.global_daily_budget_usd = global_daily_budget_usd
        self.warn_at_pct = warn_at_pct
        self._records: dict[str, UsageRecord] = {}
        self._global_today = _today_utc()
        self._global_cost = 0.0
        self._lock = Lock()

    def _reset_global_if_needed(self) -> None:
        today = _today_utc()
        if self._global_today != today:
            self._global_today = today
            self._global_cost = 0.0

    def _budget_used_pct(self, used_usd: float, budget_usd: float) -> float:
        if budget_usd <= 0:
            return 100.0 if used_usd > 0 else 0.0
        return round((used_usd / budget_usd) * 100, 1)

    def _get_record(self, user_id: str) -> UsageRecord:
        today = _today_utc()
        record = self._records.get(user_id)
        if not record or record.day != today:
            self._records[user_id] = UsageRecord(user_id=user_id, day=today)
        return self._records[user_id]

    def check_budget(self, user_id: str) -> None:
        """
        Kiểm tra budget trước khi gọi LLM.
        Raise 402 nếu vượt budget.
        """
        with self._lock:
            self._reset_global_if_needed()
            record = self._get_record(user_id)

            # Global budget check
            if self._global_cost >= self.global_daily_budget_usd:
                logger.critical(f"GLOBAL BUDGET EXCEEDED: ${self._global_cost:.4f}")
                raise HTTPException(
                    status_code=503,
                    detail="Service temporarily unavailable due to budget limits. Try again tomorrow.",
                )

            # Per-user budget check
            if record.total_cost_usd >= self.daily_budget_usd:
                raise HTTPException(
                    status_code=402,  # Payment Required
                    detail={
                        "error": "Daily budget exceeded",
                        "used_usd": record.total_cost_usd,
                        "budget_usd": self.daily_budget_usd,
                        "resets_at": "midnight UTC",
                    },
                )

            # Warning khi gần hết budget
            if self.daily_budget_usd > 0 and record.total_cost_usd >= self.daily_budget_usd * self.warn_at_pct:
                logger.warning(
                    f"User {user_id} at {record.total_cost_usd/self.daily_budget_usd*100:.0f}% budget"
                )

    def record_usage(
        self, user_id: str, input_tokens: int, output_tokens: int
    ) -> UsageRecord:
        """Ghi nhận usage sau khi gọi LLM xong."""
        if input_tokens < 0 or output_tokens < 0:
            raise ValueError("Token counts must be >= 0.")

        with self._lock:
            self._reset_global_if_needed()
            record = self._get_record(user_id)
            record.input_tokens += input_tokens
            record.output_tokens += output_tokens
            record.request_count += 1

            self._global_cost = round(
                self._global_cost + _calculate_cost(input_tokens, output_tokens),
                6,
            )

            logger.info(
                f"Usage: user={user_id} req={record.request_count} "
                f"cost=${record.total_cost_usd:.4f}/{self.daily_budget_usd}"
            )
            return record

    def get_usage(self, user_id: str) -> dict:
        with self._lock:
            self._reset_global_if_needed()
            record = self._get_record(user_id)
            return {
                "user_id": user_id,
                "date": record.day,
                "requests": record.request_count,
                "input_tokens": record.input_tokens,
                "output_tokens": record.output_tokens,
                "cost_usd": record.total_cost_usd,
                "budget_usd": self.daily_budget_usd,
                "budget_remaining_usd": max(0.0, round(self.daily_budget_usd - record.total_cost_usd, 6)),
                "budget_used_pct": self._budget_used_pct(record.total_cost_usd, self.daily_budget_usd),
            }

    def get_global_usage(self) -> dict:
        with self._lock:
            self._reset_global_if_needed()
            return {
                "date": self._global_today,
                "cost_usd": round(self._global_cost, 6),
                "budget_usd": self.global_daily_budget_usd,
                "budget_remaining_usd": max(
                    0.0,
                    round(self.global_daily_budget_usd - self._global_cost, 6),
                ),
                "budget_used_pct": self._budget_used_pct(
                    self._global_cost,
                    self.global_daily_budget_usd,
                ),
            }


# Singleton
cost_guard = CostGuard(
    daily_budget_usd=float(os.getenv("DAILY_BUDGET_USD", "1.0")),
    global_daily_budget_usd=float(os.getenv("GLOBAL_DAILY_BUDGET_USD", "10.0")),
    warn_at_pct=float(os.getenv("BUDGET_WARN_AT_PCT", "0.8")),
)
