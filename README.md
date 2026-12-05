# 路面检测协作台

检测员协同记录路面裂缝、坑槽和车辙检测数据，分段评定路况等级并核对养护建议。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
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
│   ├── app/routers/settlement.py 验收结算凭据包接口（签发/办结/重新取得/下载）
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/settlement.py 验收结算：核对清册签发、核销办结与回执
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
| 路段划分 | `segment` | 路段 | 路段编号、起点桩号、终点桩号 |
| 裂缝记录 | `crack` | 裂缝 | 裂缝编号、裂缝类型、裂缝长度 |
| 坑槽标记 | `pothole` | 坑槽 | 坑槽编号、坑槽面积、坑槽深度 |
| 车辙测量 | `rut` | 车辙 | 车辙编号、车辙深度、车辙宽度 |
| 路况评级 | `grade` | 路况评级 | 评级编号、路段编号、评定等级 |
| 养护方案 | `repair` | 养护方案 | 方案编号、病害类型、处置措施 |
| 纹理检测 | `texture` | 纹理 | 纹理编号、构造深度、摩擦系数 |
| 弯沉检测 | `deflection` | 弯沉 | 弯沉编号、弯沉数值、加载轴重 |
| 芯样采集 | `core` | 芯样 | 芯样编号、采集位置、芯样直径 |
| 标线评估 | `marking` | 标线 | 标线编号、标线类型、逆反射值 |
| 排水设施 | `drainage` | 排水设施 | 设施编号、设施类型、堵塞程度 |
| 材料取样 | `material` | 材料取样 | 取样编号、材料类型、取样日期 |
| 接缝检查 | `joint` | 接缝 | 接缝编号、接缝类型、嵌缝料状态 |
| 日常巡查 | `patrol` | 巡查 | 巡查编号、巡查路线、巡查日期 |
| 抗滑检测 | `skid` | 抗滑检测 | 检测编号、摆式摩擦值、检测速度 |
| 平整度测量 | `roughness` | 平整度 | 测量编号、IRI值、测量长度 |
| 桥面检测 | `bridge` | 桥面 | 桥面编号、桥面铺装、伸缩缝状态 |
| 气候记录 | `climate` | 气候 | 记录日期、气温读数、降水量值 |
| 完工验收 | `accept` | 完工验收 | 验收编号、养护方案、验收日期 |
| 费用台账 | `budget` | 费用台账 | 台账编号、费用类别、发生金额 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 验收结算凭据包（完工验收扩展）

完工验收支持按验收批次导出核对材料：签发核对清册后金额核对结果同步到费用台账，
结算员凭清册继续确认台账，办结后出具核销回执，已核销的清册可按原批号重新取得同一份凭据。

业务约定：

- 费用台账中 `关联方案` 填验收批次号（如 `Y900`）；`费用类别` 含「冲销」的为冲销申请，
  其余为付款记录；只有「已确认」的台账纳入清册，未确认付款与待确认冲销均不计入可核销金额。
- 同一份清册的明细和总金额在签发时一次算定，始终采用同一笔冲销事实。
- 同一请求（批次号 + 请求号，请求号缺省时取结算员）重复签发返回同一份凭据。
- 办结按清册明细来源核销，同一笔费用只受理一次；两份凭据不能对同一笔冲销重复生效。

接口（挂在完工验收模块下）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/accept/settlement/issue` | 签发核对清册，body：`{批次号, 结算员, 请求号?}` |
| GET | `/api/accept/settlement/{批次号}` | 按原批号重新取得本批已签发清册 |
| GET | `/api/accept/settlement/{批次号}/export?凭据编号=` | 下载验收结算凭据包（CSV，含明细与核销回执） |
| POST | `/api/accept/settlement/{批次号}/settle` | 办结核销，body：`{凭据编号}`，同步台账单转为已确认 |

前端在「完工验收」工作台内嵌验收结算凭据包面板，可签发、查询、办结并下载清册。
