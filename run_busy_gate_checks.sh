#!/usr/bin/env bash
# 忙机入列闸 · 全量验收 runner
# 顺序执行任务书点名的全部夹具；任一缺失先停（exit 2），任一夹具非零退出即整体非零。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${INKRUN_PYTHON:-$ROOT/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  PY="$(command -v python3 || true)"
fi
if [ -z "$PY" ]; then
  echo "找不到 python 解释器" >&2
  exit 127
fi
echo "使用解释器：$PY"

REQUIRED=(
  "$ROOT/fixtures/busy_in_gate/queue_while_owner_busy.py"
  "$ROOT/fixtures/busy_in_gate/reject_busy_submit.py"
  "$ROOT/fixtures/busy_in_gate/idle_head_accept.py"
  "$ROOT/fixtures/busy_in_gate/peer_spool_intact.py"
  "$ROOT/fixtures/splat_api_mid_busy_in.py"
  "$ROOT/fixtures/twin_busy_in_during_hold.py"
  "$ROOT/twin_busy_in_during_hold.py"
)

echo "== 缺一先停：核对必备夹具 =="
for f in "${REQUIRED[@]}"; do
  if [ ! -f "$f" ]; then
    echo "MISSING 必备夹具：$f" >&2
    exit 2
  fi
  echo "  present  ${f#$ROOT/}"
done

echo
echo "== 接线静态核对：路由 -> busy_gate 调度 -> 两个策略包 =="
PYTHONPATH="$ROOT/backend" "$PY" - <<'PY'
import inspect
from app.services import busy_gate
from app.routers import api

q = busy_gate.STRATEGIES["queue"]
r = busy_gate.STRATEGIES["reject"]
assert q.__module__ == "app.services.busy_gate_queue", q.__module__
assert r.__module__ == "app.services.busy_gate_reject", r.__module__
assert inspect.getsource(api.api_enqueue).count("busy_gate.submit_enqueue") == 1
qmod = inspect.getmodule(q)
rmod = inspect.getmodule(r)
assert hasattr(qmod, "adjudicate") and hasattr(rmod, "adjudicate")
print("  wiring ok: POST /api/作业 -> busy_gate.submit_enqueue")
print("             queue -> app.services.busy_gate_queue.adjudicate")
print("             reject -> app.services.busy_gate_reject.adjudicate")
PY
if [ $? -ne 0 ]; then
  echo "接线核对失败：忙机裁决没有接到 busy_gate_queue / busy_gate_reject" >&2
  exit 3
fi

FAIL=0
for f in "${REQUIRED[@]}"; do
  echo
  echo "########## RUN ${f#$ROOT/} ##########"
  "$PY" "$f" --spawn
  rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "FAILED(rc=$rc)：${f#$ROOT/} —— 按规矩先停" >&2
    exit "$rc"
  fi
done

echo
echo "============================================================"
echo "ALL BUSY-GATE FIXTURES PASSED（4 个 gate 夹具 + splat + twin + 根入口）"
echo "============================================================"
