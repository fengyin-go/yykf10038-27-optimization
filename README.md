# 生态巡护协同台

保护站、巡护员和管理局协同记录巡护路线、上报动植物观测、跟踪违法线索、评估栖息地变化并进行年度统计归档。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 巡护路线 | `patrol_route` | 路线 | 路线名称、覆盖区域、路线长度 |
| 物种观测 | `observation` | 观测记录 | 观测物种、观测数量、发现位置 |
| 违法线索 | `illegal_clue` | 线索 | 线索编号、违法类型、发现地点 |
| 栖息地评估 | `habitat` | 评估记录 | 评估区域、植被覆盖率、水源情况 |
| 红外相机 | `camera_trap` | 相机 | 相机编号、安装位置、安装日期 |
| 样本采集 | `sample` | 样本 | 样本编号、样本类型、采集地点 |
| 突发事件 | `incident` | 事件 | 事件类型、发生地点、发生时间 |
| 社区共管 | `community` | 共管记录 | 社区名称、共管区域、共管事项 |
| 装备管理 | `equipment` | 装备 | 装备名称、型号规格、配备人员 |
| 培训管理 | `training` | 培训记录 | 培训主题、培训对象、培训日期 |
| 气象记录 | `meteorology` | 气象数据 | 记录站点、气温、降水量 |
| 防火监测 | `fire_prevention` | 监测记录 | 监测区域、监测方式、火险等级 |
| 访客管理 | `tourism` | 访客 | 访客姓名、到访日期、到访区域 |
| 科研合作 | `research` | 合作项目 | 项目名称、合作单位、研究方向 |
| 种质保存 | `seed_bank` | 保存记录 | 物种名称、采集地点、采集数量 |
| 资金使用 | `funding` | 资金单 | 资金编号、资金来源、拨付金额 |
| 年度报告 | `report` | 报告 | 报告年份、报告类型、报告内容 |
| 志愿者管理 | `volunteer` | 志愿者 | 姓名、专业背景、服务领域 |
| 疫病监测 | `disease` | 监测记录 | 监测物种、疑似症状、样本送检 |
| 植被恢复 | `restoration` | 恢复记录 | 恢复区域、恢复面积、种植物种 |

## 社区共管执行交接

社区共管的“完成执行”不再是无条件改状态，而是先核清现场、再一次性办结。
现场回执、缺岗续办联和办结台账放在内部表 `_field_receipts` /
`_departure_handovers` / `_execution_completions`，不计入 20 个业务模块。

| 接口 | 说明 |
| --- | --- |
| `GET /api/handover/{module}/{task_id}` | 核清原共管事项：已收材料、未完现场动作、回执、续办联、办结结果 |
| `GET /api/handover/{module}/{task_id}/receipts` | 查回执；带 `viewer_id`+`viewer_role`，未授权队员只看本人实地回执 |
| `POST /api/handover/{module}/{task_id}/receipts` | 提交现场回执（可断网先存；按 `receipt_no`/`client_token`/内容指纹幂等） |
| `POST /api/handover/{module}/{task_id}/receipts/deliver` | 联网后把多张回执一起送达 |
| `POST /api/handover/{module}/{task_id}/receipts/accept` | 受理：采用一张覆盖未完动作的完整回执，其余留档 |
| `GET /api/handover/departures` | 缺岗续办联列表 |
| `POST /api/handover/departures/{slip_id}/claim` | 负责人领取续办联并指定接手人 |
| `GET /api/handover/volunteers/{id}/receipts` | 队员断线/离岗重试时找回本人回执与原事项 |

规则要点：

- 志愿者“办理离岗”会扫描其执行中（已共识/执行中）的共管事项，生成缺岗续办联，
  固定已收材料、未完动作和待指定接手人；`POST /api/community/{id}/actions`
  的 `续办交接` 用领取后的续办联确认续办。
- `完成执行` 必须同时满足：无未完现场动作、有可覆盖全部动作的完整回执已受理；
  经办人已离岗时还必须先领取缺岗续办联。否则返回 `ok: false` 并列出阻塞原因。
- 同一事项只写一条 `_execution_completions`；并发提交、重送原回执、办结后补交
  回执都不会产生第二次办结，新到回执只标为“办结后到达，留档”。
- 办结结果交给实际接手人：优先续办联指定的接手人，其次到场提交获采用回执的班组；
  获采用回执的经办人单独记录在 `经办人`。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个业务模块的领域逻辑位于 `backend/app/services/`。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
