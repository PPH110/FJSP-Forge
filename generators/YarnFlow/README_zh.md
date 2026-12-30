# YarnFlow · 连续纱线物料流生成器

[English](README.md) · [项目首页](../../README_zh.md) · [使用指南](../../docs/第三轮使用说明.md) · [数学模型](../../docs/CONTINUOUS_FLOW_MODEL_zh.md) · [训练样例](../../reports/training_examples/YarnFlow-中文样例.html) · [甘特图](../../reports/schedule_charts/YarnFlow-20kg.svg)

七台设备加工一批可分割、无损耗的纱线。设备 2 可以在设备 1 尚未完成整批时取料。两条支线分别加工，不能交叉转运，最后在设备 5 汇合。目标是最小化整批完工时间。多订单、换纱换色或可变支路请用 [YarnNetwork](../YarnNetwork/README_zh.md)。

```text
stage1 → stage2 ┬→ branch_a_stage3 → branch_a_stage4 ┬→ stage5
                └→ branch_b_stage3 → branch_b_stage4 ┘
```

## 单个实例与批量抽样

从项目根目录导入[生成器](Generator.py)。`generate_instance()` 返回字典并更新 `generator.instance`，重复调用会推进随机序列；这一步不求解、不写文件、不调用外部服务。

```python
from generators.YarnFlow.Generator import Generator, generate_instances
from fjsp_forge.yarn_flow.modeling import solve_flow_instance, validate_flow_solution
from fjsp_forge.yarn_flow.texts import physical_ir

params = {"tier": "basic", "quantity_kg": 20, "iti_minutes": 10,
          "shift_calendar": [[20, 25]]}
generator = Generator(params, seed=20261217)
x = generator.generate_instance()
assert physical_ir(x)["horizon_slots"] is None
result = solve_flow_instance(x, time_limit_seconds=30)
print(result["status"])
if result["status"] == "OPTIMAL":
    assert validate_flow_solution(x, result) == (True, [])
    print(result["completion_time_minutes"])

batch = list(generate_instances(5, seed=42, parameters={"profile": "iid"}))
```

这批纱线最早在**第 60 分钟**完工。保持种子不变，去掉休息后为 55 分钟；保留休息、改用 `pause_policy="non_interruptible"` 则为 80 分钟。

省略 `seed` 时自动生成批次种子，可读取 `generator.seed` 复现。`default_flow_instance(instance_id, seed, ...)` 接受的是单个实例的 `x["seed"]`；复现时同时传入原层级、批量、分布和参数覆盖值。

## 参数与物理含义

采用 **1 分钟、0.1 kg** 网格。设备速率是**最大吞吐量**，不是必须达到的固定速度。例如 30 kg/h 表示每个加工槽可加工 0.1 至 0.5 kg，步长为 0.1 kg。设备和运输限速必须为 6 kg/h 的正整数倍。槽内产出最早下一槽才能发出；即使转运时间为零，也不能在本槽消费刚加工出的物料。输入容量在到料后、消费前检查。

| 参数 | 取值与作用 |
|---|---|
| `tier` | 默认轮换 `basic`（对半分流）、`transfer`（转运时延）、`buffered`（较小缓冲）、`transport`（另设运输限速）、`blend`（累计 1:1 配比）。指定后只生成该层级。 |
| `profile` | `iid` 默认轮换 20、30、40 kg；留出测试用的 `ood` 默认轮换 60、80 kg，抽样设备速率提高 42 kg/h，默认转运时延为 20 分钟。 |
| `quantity_kg` | 指定批量，也可用 `quantity_kg_choices` 轮换或用 `quantity_kg_range` 在闭区间内抽样。对半分流和 1:1 配比均要求质量量子数为偶数。 |
| `stage_rates_kg_per_hour` | 按图中设备键覆盖速率上限，可用定值或闭区间，如 `{"stage1": 30, "branch_a_stage3": [24, 36]}`。 |
| `iti_minutes` | 设备 1 与设备 2 首次正加工槽之间的最小时间差，不能替代转运或到料约束。 |
| `transfer_delay_minutes`、`transport_rate_kg_per_hour`、`transit_capacity_kg` | 各边的转运时间（向上取整到分钟）、最大发料速率和在途容量。可用 `edge_overrides` 按 `stage1->stage2` 等边单独覆盖。 |
| `buffer_capacity_kg` | 输入、输出缓冲容量。可用 `input_buffer_capacity_kg`、`output_buffer_capacity_kg` 按设备覆盖，设备 5 用 `merge_input_buffer_capacity_kg` 按支路覆盖。 |
| `split_mode`、`blend_ratio` | `fixed` 用 `branch_a_fixed_percent`；`bounded` 用 `branch_a_min_percent` 与 `branch_a_max_percent`。配比如 `[3, 2]` 按设备 5 全批累计消费量检查，不要求逐分钟配比。 |
| `startup_threshold_kg`、`minimum_branch_startup_kg` | 设备 5 首次消费前，须同时达到总库存门槛和各支路最低库存。重启时不重复检查。 |
| `require_pipeline_overlap` | 默认 `True`。设备 2 首次加工时，设备 1 也必须加工，允许恰好是设备 1 的末槽。 |
| `require_parallel_branches` | 默认 `True`。两台第 3 阶段设备须至少同时加工一分钟；两台第 4 阶段设备也须如此。 |

小批量且要求流水重叠时，默认抽取的 ITI 和转运时延可能缩短；显式指定的 `iti_minutes` 和 `transfer_delay_minutes` 不会因此改变。

## 日历与资源

- `shift_calendar` 是全线休息，`downtimes` 是单机停机。按 `[开始, 结束)` 取并集。默认不随机加入休息、停机或准备；可设对应概率或手工指定，`[]` 和 `{}` 分别禁用休息与停机。
- `pause_policy` 默认为 `calendar_only`：加工遇停工暂停，恢复可用时先执行规定的重启，再立即续作。`non_interruptible` 不允许加工跨停工；`flexible` 允许主动暂停。旧开关 `machines_can_pause_between_slots=True` 等价于 `flexible`。
- `release_time_minutes` 限制原料投入，`machine_available_from` 限制设备可用时刻。`setup_times` 与 `restart_times` 按设备指定准备和重启时长，二者均须占用紧邻加工前的连续可用分钟。`allow_anticipatory_setup=False` 要求准备前已有相应物料。
- `dispatch_during_downtime` 默认允许源设备停用时发出旧库存；关闭后在途物料仍按时到达。`shared_resources` 中的 `operators` 限制同时准备或重启的设备数，`transport_rate_kg_per_hour` 限制所有边的发料总速率。

## 求解、时域与训练

省略 `horizon_slots` 时，求解器估算初始搜索时域，在当前时域无解时按需扩大至安全上界。初始估计不是交期；`physical_ir(x)` 将自动时域写为 `None`。显式给定的正整数 `horizon_slots` 是不可延长的硬期限。`deadline_minutes` 也必须遵守，`due_date_minutes` 只用于报告拖期。`secondary_objective` 默认为 `none`；`restarts` 或 `inventory` 在完工时间最优的方案中再最小化复工次数或累计在制库存（含在途）。

参考求解器逐分钟递推库存，独立程序使用累计加工量和发料量。两者的最优值应相同，排程可以不同。[校验器](../../fjsp_forge/yarn_flow/validation.py) 独立重算物料守恒、库存、在途量、速率、分流汇流和日历。初始排程仅作可选提示；构造失败或求解超时不代表无解。训练流程只将确认的 `INFEASIBLE` 用于无解诊断。

`flow_prompt()` 只描述工艺事实，任务指令由训练入口追加。`physical_ir()` 提取可复算的输入，不含随机种子、样本 ID 或答案。中英文求解程序仅注释不同；`parse_instance_from_code()` 校验输入字面量，默认比对程序结构，不执行传入代码。
