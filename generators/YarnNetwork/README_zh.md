# YarnNetwork · 多订单纱线网络生成器

[English](README.md) · [项目首页](../../README_zh.md) · [使用指南](../../docs/第三轮使用说明.md) · [训练样例](../../reports/training_examples/YarnNetwork-中文样例.html) · [甘特图](../../reports/schedule_charts/YarnNetwork-two-orders.svg)

在无环、只有一个成品终点的网络上安排多张纱线订单。订单共享设备、缓冲和运输容量，但物料逐单记账，不能相互挪用。若需要单批纱线的首次加工间隔（ITI）、强制并行和设备 5 启动库存门槛，请用 [YarnFlow](../YarnFlow/README_zh.md)。本模型不自带这些约束。

## 求解两张订单

在项目根目录运行。下例中，每张订单都经过 `S1 → S2 → S4` 和 `S1 → S3 → S4` 两条支路。两单的纱种和颜色都不同，每台设备换单时共需两个工作分钟。

```python
from generators.YarnNetwork.Generator import Generator
from fjsp_forge.network import physical_ir, solve_checked, validate_solution

params = {
    "topology": "parallel",
    "branch_lengths": [1, 1],
    "rate_choices_kg_per_hour": [12],
    "orders": [
        {"id": "A", "quantity_kg": 0.4, "yarn": "Y1", "color": "blue", "due": 5, "weight": 3},
        {"id": "B", "quantity_kg": 0.4, "yarn": "Y2", "color": "red", "due": 7, "weight": 1},
    ],
    "shift_calendar": [[2, 4]],
    "objective": "weighted_tardiness",
}
x = Generator(params, seed=42).generate_instance()
result = solve_checked(physical_ir(x), time_limit=30)
print(result["status"], result["objective"])
if result["status"] == "OPTIMAL":
    assert validate_solution(x, result) == (True, [])
    print(result["completion_by_order"])
```

最优加权总拖期为 **6**：A 在第 6 分钟完工，B 在第 10 分钟完工，故 `3 × (6 − 5) + 1 × (10 − 7) = 6`。最大完工时间是 10 分钟，不是 6 分钟。

## 选择拓扑

省略 `topology` 时，重复调用同一[生成器](Generator.py) 会依次轮换下表六种拓扑。使用相同配置和 `generator.seed` 可复现抽样序列。设备按创建顺序编号为 `S1`、`S2` 等。

| `topology` | 路由与规模 |
|---|---|
| `serial` | 串行，`num_stages` 指含首尾的设备数，默认 3 台。 |
| `parallel` | 每单向所有支路分配正质量，不要求各路同时加工。 |
| `asymmetric` | 同上，默认最后一条支路多一台设备。 |
| `optional` | 每单在分流处只选一条完整路径，未使用的设备不为该单准备。 |
| `cascade` | 先后两次分流汇合，用 `second_branch_lengths` 指定第二组支路长度。 |
| `multi_raw` | 多个独立原料源汇入同一终点。`raw_kg` 指定各源的正供料量，不要求逐分钟配比。 |

有支路时，`branch_lengths` 表示每条支路内部的设备数，不计分流、汇流设备。至少给出两个正整数。若还指定 `num_branches`，须与支路数一致。要求全支路分流时，每单每条支路至少分到一个 0.1 kg 量子。

## 订单、产能与日历

- **订单**：默认抽取两单。可设 `num_orders`，也可手工给出 `orders`，每单必填 `quantity_kg`。手工订单不能再搭配全局 `quantity_kg`。每单的 `raw_kg` 之和必须等于订单批量；省略时，生成器按量子尽量均分给各源。
- **物料流**：采用 1 分钟、0.1 kg 网格。`stage_rates_kg_per_hour` 与 `transport_rate_kg_per_hour` 表示最大吞吐量和最大发料速率，不要求满速，取 6 kg/h 的正整数倍。`buffer_capacity_kg` 指定缓冲容量。用 `edge_overrides` 按 `S1->S2` 等边单独覆盖 `transfer_delay_minutes`、`transport_rate_kg_per_hour` 和 `transit_capacity_kg`。
- **时序**：本槽产出下槽起才能发运，先到料入库再消费。运输不因全车间休息（`shift_calendar`）或单机停机（`downtimes`）暂停。两类窗口均为 `[开始, 结束)`。`shift_calendar=[]` 禁用随机休息。`without_breaks(x)` 返回仅删除全车间休息的副本，保留单机停机。
- **占机**：每单在所用设备上只加工一段，独占设备。准备与加工仅因停工暂停，在下一个可用分钟续作。准备可早于到料，但不能早于 `release`。每台设备首单准备耗时 `initial_minutes`，之后相邻订单换纱种加 `yarn_minutes`，换色加 `color_minutes`，两项累加。
- **目标**：`makespan` 最小化最大完工时间；`total_tardiness` 和 `weighted_tardiness` 分别最小化总拖期与加权总拖期，均要求每单有 `due`，后者使用正整数权重 `weight`。每单的 `deadline` 对所有目标均为硬截止。

## 时域与校验

省略 `horizon_slots` 时，求解器自动估算并按需扩大搜索时域。若延后部分订单完工可能降低拖期，即使当前时域已有可行解，也可能继续扩大。显式设置正整数 `horizon_slots` 则是所有订单必须遵守的硬期限。`physical_ir()` 保留生产约束，去掉种子、样本 ID 和拓扑标签。

[solve_checked()](../../fjsp_forge/network/execution.py) 比对库存递推模型与独立累计流程序，并逐单回放两份最优排程。返回状态为 `OPTIMAL` 或 `INFEASIBLE`；超时或模型规模超限等未获证明的情况会触发 `RuntimeError`，不能算作无解。建议先用少量小订单试算。

`processing` 和 `departures` 分别按订单与设备、订单与连接记录 `[起始槽, 量子数组]`。例如 `[4, [2, 0, 1]]` 表示第 4 至 6 槽依次为 0.2、0、0.1 kg。不要删除中间的零；`[0, []]` 表示未使用。
