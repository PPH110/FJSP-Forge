# FJSP · 柔性作业车间生成器

[English](README.md) · [项目首页](../../README_zh.md) · [使用指南](../../docs/第三轮使用说明.md) · [训练样例](../../reports/training_examples/FJSP-中文样例.html) · [甘特图](../../reports/README_zh.md)

每个工件按顺序完成多道工序，每道工序从候选机器中选择一台。求解器在满足机器、夹具、日历和硬截止条件的前提下，最小化最大完工时间或总拖期。

[生成器](Generator.py) 中的 `DEFAULT_PARAMETERS` 是唯一一套默认参数。省略 `preset` 时使用完整默认配置；只有主动选择 `basic`、`intermediate` 或 `advanced` 才会应用难度预设。手动传入的字段优先级最高。可用 `resolve_parameters()` 或 `generator.parameters` 查看生效配置，未知字段直接报错。

## 生成与求解

在项目根目录使用以下 Python 接口。`generate_instance()` 返回 OR-Tools CP-SAT 模型，`generator.instance` 保存可直接序列化的实例，`physical_ir()` 只提取排产输入，不包含题面风格、求解结果和随机种子。

```python
from generators.FJSP.Generator import Generator, without_breaks
from fjsp_forge.fjsp.modeling import solve_cp_model
from fjsp_forge.fjsp.schema import physical_ir

params = {
    "num_jobs": 4,
    "num_machines": 4,
    "operations_per_job": 3,
    "time_unit": "minute",
    "pause_policy": "calendar_only",
    "setup_probability": 0.6,
    "setup_time_range": [1, 4],
    "fixture_config": {
        "F1": {"capacity": 3, "operations": ["J1-O1", "J2-O1", "J3-O1", "J4-O1"]},
        "F2": {"capacity": 1, "operations": ["J1-O2"]},
    },
    "downtimes": {"M1": [[0, 3], [12, 15]], "M3": [[2, 6]]},
    "shift_calendar": [[8, 10], [18, 20]],
    "deadlines": {"J1": 60},
}
generator = Generator(params, seed=42)
model = generator.generate_instance()
inputs = physical_ir(generator.instance)
for label, case in [("baseline", without_breaks(inputs)), ("with breaks", inputs)]:
    status, value, seconds = solve_cp_model(case, time_limit=10)
    print(label, status, value)
```

该种子抽到的目标为总拖期（`total_tardiness`）。最优值为**无全车间休息时 12 分钟，有休息时 24 分钟**。这里统计各工件的拖期之和，不是最后一个工件的完工时刻。

省略种子或传 `None` 时自动生成新种子，可读取 `generator.seed`。固定整数种子和配置可复现抽样序列。求解器的搜索种子独立于数据种子，多线程求解时可能出现同值但不同的排程。

## 停工时如何处理未完成的工序

窗口为左闭右开区间 `[开始, 结束)`。每台机器把自己的停机与全车间休息取并集，重叠时间只扣一次。`pause_policy` 同时作用于准备和加工：

| 策略 | 行为 |
|---|---|
| `calendar_only`（新生成器默认） | 仅遇停工时暂停，保留进度，恢复可用后立即在原机续作。 |
| `non_interruptible` | 准备和加工必须在一个连续可用时段内完成。缺少策略字段的旧实例按此处理。 |
| `flexible` | 允许主动暂停并让其他工件使用机器，但所有片段仍在原机完成；排程须提供 `segments`。 |

例如净工时为 10 分钟的工序在时刻 5 开始，遇到休息 `[8,13)`。默认策略下实际工作段为 `[5,8)` 与 `[13,20)`，完工时刻为 20。若需要夹具，暂停时也不释放。

## 参数与业务规则

- **范围与单位**：抽样数量和时长可写为整数或包含两端的整数区间。`time_unit` 可选 `second`、`minute`（默认）或 `hour`。改变单位不会自动换算数值。
- **规模**：`num_jobs`、`num_machines`、`operations_per_job` 分别控制工件数、机器数和每件的工序数。`eligible_machines_per_operation` 控制候选机器数，上限不超过机器总数。每道工序只选一台机器。`processing_time_range` 不含准备时间。
- **准备时间**：每个工序与候选机器组合按 `setup_probability` 独立决定是否准备。触发时从 `setup_time_range` 的正整数部分取值，否则为零。上限为零时禁用。允许整道题没有准备时间。
- **释放与交期**：`release_time_range` 决定每件最早可开始准备的时刻。按 `tardiness_probability` 选择最小化总拖期，否则最小化最大完工时间。软交期为释放时间、各道工序最快的准备与加工时间之和、`due_date_slack_range` 余量三者之和。`deadlines` 另设必须满足的硬截止，对两种目标均有效。
- **夹具**：`fixture_probability` 控制是否启用，`num_fixture_types` 控制种类，`fixture_capacity_range` 控制每种可同时使用的份数。`dedicated_fixture_probability` 控制每种夹具是否仅分配给一道工序；其他夹具优先分配给不同工件，再按 `fixture_assignment_probability` 分配剩余工序。单道工序至多需要一种夹具，从准备开始到加工结束均占用一份。容量不限制有资格竞争的机器数。
- **单机停机**：按 `downtime_probability` 启用，`downtime_machine_ratio_range` 为受影响的不同机器比例，向上取整。每台按 `downtime_windows_per_machine` 抽取次数，每段按 `downtime_duration_range` 抽取时长。`downtime_start_range` 可指定绝对开始时刻范围，需能容纳指定次数与时长，各段至少隔开一个工作时间单位。
- **全车间休息**：按 `shift_calendar_probability` 启用。`break_count_range` 为实际休息段数，`1` 就是一段，每段时长由 `break_duration_range` 独立决定。`working_period_range` 可指定每次休息前的工作时长，从时刻零或上次休息结束时算起。省略时依据最长工件路线、并行负荷及瓶颈资源估计生产周期，不直接使用串行加工总时长。
- **手工配置**：`fixture_config`、`downtimes`、`shift_calendar` 非 `None` 时各自完全取代对应随机策略；空字典或空列表表示明确禁用该项。手动引用工件、工序和机器时，确保最小生成规模中也存在这些编号。

## 状态与配对

`without_breaks(instance)` 返回副本，只删除全车间休息并更新标签，保留单机停机，不会重新抽样。两道题应放在同一个数据划分中。只在两边都为 `OPTIMAL` 时比较最优值；目标值不变也不表示约束可以随意删除。

`OPTIMAL` 表示已证明最优，`FEASIBLE` 表示已找到可行方案但未证明最优，`INFEASIBLE` 才表示已证明无解。`UNKNOWN` 和 `MODEL_INVALID` 不能作为无解标签。[独立校验器](../../fjsp_forge/fjsp/modeling.py) `validate_schedule()` 核对工序、工时、机器与夹具占用、日历、释放时间、截止条件和目标值，不证明最优性。
