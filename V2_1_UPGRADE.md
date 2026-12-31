# Assembly Line v2.1：IE/精益闭环增强

## 版本定位

v2.1 在 v2.0 的 RPW 线平衡、WIP、周期时间、FPY 和服务水平仿真基础上，补齐 IE 岗位常见的标准作业、ECRS 改善回灌、Layout/物流路径分析和测时数据导入接口。

本项目仍是**自建合成数据上的教学型离散事件仿真与 IE 分析原型**，不是真实工厂 MES、WMS 或 CAD 布局系统。

## 新增模块

- `src/assembly_line_sim/v2_ie.py`
  - `standard_work_load_table()`：按工位汇总标准作业时间、节拍、负荷率和空闲时间。
  - `apply_ecrs_time_savings()`：把 ECRS 改善表中的假设节省率转换为新的仿真场景，避免改善建议只停留在静态表格。
  - `layout_coordinate_table()`：生成线性布局坐标模板，为后续真实 CAD/距离矩阵扩展预留字段。
  - `time_study_template()`：生成秒表测时导入模板，字段包括观测次数、评比系数、宽放率和标准时间计算所需输入。
- `run_v21_upgrade.py`：一键生成 IE 表、ECRS 输入、原方案/改善方案重复实验和汇总 JSON。
- `tests/test_v21_ie.py`：覆盖 ECRS 工时下降、标准作业负荷和布局坐标表。

## 30 次重复实验结果

实验配置：`seed=2026`，30 次重复，工时波动 `sigma=0.08`，RPW 布局。

| 指标 | 原 RPW 均值 | ECRS 假设回灌后 | 变化 |
|---|---:|---:|---:|
| 班产量 | 48.000 | 48.000 | 0 |
| 平均 WIP | 3.261 | 3.203 | -1.77% |
| 平均周期时间（分钟） | 30.597 | 30.038 | -1.83% |
| 需求服务水平 | 100% | 100% | 0 |
| 一次合格率 FPY | 0.9167 | 0.9271 | +1.04 个百分点 |

**口径限制：**ECRS 模块只修改作业时间，没有建立质量缺陷因果模型。因此 FPY 的小幅差异只能解释为随机仿真路径波动，不能写成“ECRS 提升良率”。可量化的模型内变化主要是 WIP 和周期时间小幅下降；班产量和服务水平在该需求/产能设置下均达到上限，没有体现出差异。

## 与 IE/精益 JD 的对应关系

- **标准工时/标准作业**：输出工位节拍、负荷率、空闲时间和测时模板，可表述为“建立标准作业负荷表与测时数据结构”。
- **ECRS/程序分析**：改善动作不再只是 PPT 条目，而是通过节省率参数回灌仿真并比较 WIP、周期和产能。
- **Layout 与物流分析**：提供设备/工位坐标模板和物流距离分析的数据契约；当前为线性坐标示例，不是真实车间 CAD 测距。
- **线平衡与仿真验证**：保留多种子/重复实验、CSV 明细和 CI 冒烟，避免只给单次动画结果。

## 复现

```powershell
python run_v21_upgrade.py
python run_v21_upgrade.py --quick
pytest -q
```

主要输出位于 `outputs_v2_1/`：

- `ie_lean/standard_work_load.csv`
- `ie_lean/layout_coordinates.csv`
- `ie_lean/time_study_import_template.csv`
- `ecrs_simulation_inputs.csv`
- `ecrs_validation_summary.csv`
- `validation/original_rpw/`
- `validation/ecrs_assumption_rpw/`
- `v21_summary.json`

## 面试时不能过度表述的内容

- 不能说在真实企业完成了工时测定、布局搬迁或物流距离实测。
- 不能把 ECRS 假设节省率说成现场实测改善率。
- 不能把 FPY 随机波动说成质量改善。
- 不能说已经实现 CAD 自动布局优化；当前只提供坐标/距离分析模板和线性示例。

## 后续若继续增强

1. 接入真实测时记录，用评比系数和宽放率计算标准时间，而不是使用合成工时。
2. 建立从坐标、物流量到搬运距离/搬运成本的距离矩阵。
3. 增加 SMED、看板/拉动或在制品上限等可回灌参数，但不堆叠无法量化的精益名词。
4. 对 ECRS 节省率做敏感性分析和配对统计检验，而不是只比较均值。
