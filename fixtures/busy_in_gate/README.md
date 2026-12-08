# 忙机入列闸 · 验收夹具

任务书点名的验收夹具，全部**仅用 Python 标准库**编写（HTTP 客户端为 `urllib`，
共用工具在 `../_harness.py`），每个脚本自带 `Checker`：任一断言失败即打印
`FAIL` 清单并以退出码 1 结束；前置条件不成立会“先停”。

## 一键全量

仓库根目录的 `run_busy_gate_checks.sh` 会先核对本目录四个必备夹具与两个混沌/并发
脚本是否齐全（缺一 exit 2），再做接线静态核对（`POST /api/作业` →
`app.services.busy_gate.submit_enqueue` → `busy_gate_queue` / `busy_gate_reject`
两个策略包），然后依次执行全部夹具；任一非零即整体非零。

```bash
./run_busy_gate_checks.sh
# 或指定解释器：
INKRUN_PYTHON=/usr/bin/python3 ./run_busy_gate_checks.sh
```

最近一次干净全量结果（隔离临时库、每个夹具自拉真实 uvicorn 子进程）：

| 夹具 | 断言数 | 退出码 |
| --- | ---: | ---: |
| `busy_in_gate/queue_while_owner_busy.py` | 56 | 0 |
| `busy_in_gate/reject_busy_submit.py` | 44 | 0 |
| `busy_in_gate/idle_head_accept.py` | 48 | 0 |
| `busy_in_gate/peer_spool_intact.py` | 39 | 0 |
| `../splat_api_mid_busy_in.py` | 27 | 0 |
| `../twin_busy_in_during_hold.py`（及根目录同名入口） | 52 | 0 |

合计 318 条断言、0 失败。

## 单独运行

```bash
# 默认：先探测 http://127.0.0.1:14000/api（健康则对接并先调 /api/验收/重置）；
# 探测不到则自动用 /workspace/.venv 的 uvicorn 拉起隔离实例（临时 DB + 随机端口）。
/usr/bin/python3 fixtures/busy_in_gate/queue_while_owner_busy.py

# 强制自拉隔离实例（不碰 14000）：
/workspace/.venv/bin/python fixtures/busy_in_gate/queue_while_owner_busy.py --spawn

# 对接已在运行的 API（会先开验收重置窗）：
INKRUN_BASE_URL=http://127.0.0.1:14000/api \
  python3 fixtures/busy_in_gate/reject_busy_submit.py
# 或：python3 fixtures/.../x.py --base-url http://127.0.0.1:14000/api
```

## 四个主袋的验收契约

- `queue_while_owner_busy.py` — **排队档主路径**：hold-owner 占机头甲
  （`head-a`，独占闩 `locks.held=1 AND job_id IS NOT NULL` 为忙的唯一权威），
  提交 `busy-in-jia` 必须 200 且写入可核排队（jobs 状态 `排队`、闸痕
  `忙机入列`、口档 `queued` 关联作业、事记 kind=`忙机入列`）；owner 收口释闩后，
  第二稿必须能 `开打`（落闩赢家）并 `收口` 完成；六面（提交册/开打手/独占闩/
  假脱机列/事记/合缝）同窗对齐；含冷重启读回。随后拨到拒入档、另占机头乙
  提交 `busy-in-yi`，裁决必须反转为 409、列册无稿。
- `reject_busy_submit.py` — **拒入档主路径 + 拨档反转**：忙机提交立即 409，
  文案点名稿件与机头并说明拒入；jobs 作业 id 集合不变、口档仅 `rejected` 且
  `job_id IS NULL`、事记恰有一笔 `忙机拒入`（与既有 `入队` 分开）；owner 收口后
  该稿仍不得冒列。再拨回排队档、占乙交 `busy-in-yi` → 200 排队 → 收口后能开打完成。
- `idle_head_accept.py` — **对照袋**：`queue/reject` × `head-a/head-b` 四组合
  对空闲机头提交全部 200、裁决 `idle_accepted`、口档 `idle_accepted/busy=0`、
  事记 kind=`入队`；其中一笔真实开打收口；冷重启后闸档与四稿仍可读回。
  守住“拒入只是忙机局部裁决，不是全局禁提交”。
- `peer_spool_intact.py` — **乙机对照实验不串签、不清甲闩**：head-b 的
  `peer-before-yi` / `peer-during-hold-yi` / `peer-after-close-yi` 三笔在甲主袋
  前后抄录，所有 jobs/口档/事记签面只许是 `head-b`，事记明细不得串到甲；
  甲的 hold-owner 闩在乙全部试验期间保持不变；甲收口后，拒入档下向空闲甲、
  空闲乙各交一笔仍 200 空闲直入。

## 混沌与并发

- `../splat_api_mid_busy_in.py` — 以 `INKRUN_BUSY_GATE_DELAY_MS=3000` 在裁决
  落账后、提交前驻留，1.2s 时 SIGKILL 整个 API 进程组，同库重启；jobs/口档/
  事记/闩/机头五张签名快照必须与提交前全等，直连库核对 `busy-in-jia` 三表零行、
  `integrity_check=ok`、owner 闩完好；恢复写入后热回滚日志收尾，重提走通主路径。
- `../twin_busy_in_during_hold.py`（根目录 `twin_busy_in_during_hold.py` 为
  同内容入口包装）— 两条线程 Barrier 齐发同一 `busy-in-jia`：排队档必须双双
  200 且恰有两条不同 id 的排队账（不得一进列一拒入）；拒入档必须双双 409 且
  列册零稿、口档两条 rejected；随后两个不同排队稿并发开打同一机头，条件
  `UPDATE locks ... WHERE held=0 OR job_id=?` 保证恰一个 200、一个 400；
  同号连击第二次开打被既有开打手路径拒绝且不写口档；全程无 `database is locked`。

## 设计要点

- 闸档持久化在 SQLite `gate_state` 单行表（非配置文件），运行期 `PUT /api/忙机闸`
  切换、冷加载可读；默认档由 `INKRUN_GATE_DEFAULT_MODE` 决定（默认 queue）。
- 每次提交在**一个事务**内写 jobs / `gate_ledger` / events；排队与拒入分别由
  `backend/app/services/busy_gate_queue/`、`busy_gate_reject/` 的 `adjudicate()`
  实现，调度器 `backend/app/services/busy_gate.py` 按落库档位注册表派发。
- 已排队稿的开打/同号连击只走 `spool.start_print` 的独占闩条件更新，**不经过**
  入列闸；前端按钮灰显不参与裁决。
