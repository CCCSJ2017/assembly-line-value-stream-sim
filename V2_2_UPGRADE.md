# v2.2.0 升级说明：从仿真结果到可导入 IE 数据闭环

v2.2.0 在 v2.1 的 ECRS 回灌仿真基础上，补齐真实 IE 数据接入、坐标物流、ECRS 假设敏感性和配对统计输出。默认主场景仍是**自建合成数据**，不代表真实工厂测时、布局或质量记录。

## 1. 新增能力

### 1.1 测时记录导入与标准时间计算

新增 `src/assembly_line_sim/v2_2.py`：

- 读取任务级测时明细：`task_id`、`observation_id`、`observed_time_min`、`rating_factor`、`allowance_rate`。
- 校验观测 ID 唯一、观测时间为正、评比系数和宽放率在合理范围。
- 使用 IQR 规则标记异常观测值。
- 计算：
  - normal time = 平均观测时间 × 评比系数；
  - standard time = normal time × (1 + allowance_rate)；
  - 样本标准差、有效样本数和排除异常数。

运行器生成可替换的原始样例：

- `outputs_v2_2/ie_lean/time_study_observations.csv`
- `outputs_v2_2/ie_lean/time_study_imported_summary.csv`

当前 600 条记录、20 个任务、IQR 标记 7 个异常值。该文件是**合成测时样例**，不是企业现场秒表记录。

### 1.2 坐标驱动物流分析

v2.1 只能按工位编号差估算物流距离。v2.2 支持显式布局坐标：

- 输入字段：`from_station`、`to_station`、`x_m`、`y_m`、`flow_frequency`。
- 使用曼哈顿距离计算前后工序搬运距离。
- 按班产量生成加权物流距离：`distance × flow_frequency × demand_per_shift`。

输出：

- `outputs_v2_2/ie_lean/layout_coordinates.csv`
- `outputs_v2_2/ie_lean/coordinate_flow_edges.csv`
- `outputs_v2_2/ie_lean/coordinate_flow_summary.csv`

当前合成一维布局共有 23 条工序流连接、7 条跨工位连接，总相邻路径长度 16 m，按 48 件/班计算为 768 m/班加权距离。接入真实 CAD 或布局坐标后可直接替换输入表。

### 1.3 ECRS 节省率敏感性

新增 conservative/base/aggressive 三档 ECRS 时间节省假设，单动作节省率上限设为 20%，避免把未经验证的大幅改善直接写成确定收益。

输出：

- `outputs_v2_2/ie_lean/ecrs_sensitivity_assumptions.csv`
- `outputs_v2_2/ecrs_sensitivity_simulation.csv`

30 次重复的均值：

| 情景 | WIP | 平均周期时间(min) | 班产量 | FPY |
|---|---:|---:|---:|---:|
| conservative | 3.2591 | 30.5789 | 48 | 0.9146 |
| base | 3.2169 | 30.1666 | 48 | 0.9187 |
| aggressive | 3.1842 | 29.8563 | 48 | 0.9194 |

FPY 的小幅变化来自离散事件仿真中的随机返工/路径波动；项目没有质量因果模型，**不能表述为 ECRS 提升良率**。

### 1.4 配对重复统计

`ecrs_paired_statistics.csv` 对同一随机种子下的 baseline 与 ECRS 场景进行 30 次配对比较，并输出均值差、标准差和 percentile bootstrap 区间。

base 假设下的关键差值（ECRS − baseline）：

- 平均 WIP：**−0.0877**，95% CI `[-0.1035, -0.0729]`。
- 平均周期时间：**−0.8428 min**，95% CI `[-1.0032, -0.6832]`。
- P95 周期时间：**−1.3448 min**，95% CI `[-1.7756, -0.9065]`。
- 平均等待时间：**−0.3327 min**，CI 不跨 0。
- FPY：**−0.00069**，95% CI `[-0.0118, 0.0097]`，区间跨 0，不能归因于质量改善。
- 班产量、需求服务水平和完成数没有差异，因为当前需求/产能设置下原本已达到产出上限。

## 2. 工程化与复现

新增：

- `run_v22_upgrade.py`：一键生成 v2.2 产物。
- `tests/test_v22_ie.py`：覆盖测时校验、标准时间、坐标距离和敏感性边界。
- `Dockerfile`、`.dockerignore`：Python 3.11 轻量运行环境。
- GitHub Actions 在 v2.1 quick runner 后执行 `python run_v22_upgrade.py --quick`。

本地验证：

```text
22 passed
```

完整运行：

```powershell
$env:PYTHONPATH = "src;C:\Users\寄晴\AppData\Roaming\Python\Python311\site-packages"
python run_v22_upgrade.py
```

快速运行：

```powershell
python run_v22_upgrade.py --quick
```

## 3. 仍存在的限制

1. 测时、评比、宽放、坐标和需求均为合成或参数化样例，不是企业真实 MES/IE 数据。
2. ECRS 节省率是显式假设，不是现场改善前后测时的因果估计。
3. 坐标物流只计算曼哈顿距离和频次，没有通道宽度、搬运批量、AGV/人工搬运能力、拥堵和安全距离。
4. Kanban/SMED 目前主要是计算器；尚未作为独立事件闭环接入仿真。
5. 没有真实质量缺陷生成模型，因此 FPY 不能作为 ECRS 收益。
6. 30 次重复可支持模型内随机波动描述，但不能替代真实产线 A/B 验证或假设检验的业务外推。

## 4. 面试可讲法

> “我在 v2.2 里把 IE 分析从固定内置参数推进到可替换的测时明细和布局坐标：自动做 IQR 异常值、评比和宽放后标准时间，按真实 x/y 坐标计算加权物流距离，并对 ECRS 节省率做保守/基准/激进敏感性。30 次配对仿真显示 WIP 和周期时间有小幅下降，但 FPY 置信区间跨 0，所以我不会把它包装成良率改善。”
