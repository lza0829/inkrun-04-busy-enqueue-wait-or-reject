from __future__ import annotations
import os
from pathlib import Path

PROJECT_NAME = "印程"
DB_PATH = Path(os.environ.get("INKRUN_DB", "data/inkrun.db"))

# 忙机入列闸默认档：queue=排队档（忙机新稿仍写入可核排队）；reject=拒入档（当场拒入）。
# 运行期可经 PUT /api/忙机闸 切换并落库，冷加载后仍读回。
GATE_DEFAULT_MODE = os.environ.get("INKRUN_GATE_DEFAULT_MODE", "queue").strip().lower()
if GATE_DEFAULT_MODE not in ("queue", "reject"):
    GATE_DEFAULT_MODE = "queue"

# 验收用在“提交裁决已写事务、尚未提交确认”处注入的延迟（毫秒）。
# 仅 fixtures/splat_api_mid_busy_in.py 杀进程窗口需要；生产默认 0，不影响正常提交。
BUSY_GATE_DELAY_MS = int(os.environ.get("INKRUN_BUSY_GATE_DELAY_MS", "0") or "0")
