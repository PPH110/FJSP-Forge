<p align="center">
  <img src="docs/assets/fjsp-forge.svg" width="500" alt="FJSP-Forge">
</p>
<h3 align="center">用真实求解结果，生成中英文排产训练数据</h3>
<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong> · <a href="docs/第三轮使用说明.md">使用指南</a> · <a href="LICENSE">MIT 许可</a>
</p>

FJSP-Forge 根据生产条件生成排产问题、可独立运行的 Python 程序和经过检查的答案，供大语言模型进行**纯文本微调与评测**。默认离线运行，不需要下载模型权重或配置 API 密钥。

例如，20 kg 纱线原本最早在第 **55** 分钟完成。如果第 20 至 25 分钟全线休息，允许暂停恢复时最早第 **60** 分钟完成；若规定每台设备开工后必须连续加工，则要到第 **80** 分钟。三个结果来自[同一批物料的对照实验](docs/第三轮使用说明.md)，不是所有停工都固定增加 5 分钟。

## 快速开始

在项目根目录使用 Python 3.12 和独立的虚拟环境，运行以下命令。示例生成四组车间问题，复算主任务，预览中文样例并导出训练对话。

```bash
python -m pip install -r requirements.txt
python scripts/generate.py FJSP --preset basic --num 4 --seed 313 --examples reports/shop
python scripts/validate_dataset.py --family FJSP --execute
python scripts/preview.py --input generated_data/FJSP/modeling --lang zh --limit 1 --output reports/example.html
python scripts/mix_training.py --family FJSP --output reports/sft.jsonl
```

`--num` 指源题抽样次数，不是训练记录数。默认不覆盖已有题库；重复试验可另选 `--output-dir`，并给校验、混合脚本传入同一 `--data-dir`。预览和样例输出也请使用新路径。`--dry-run` 只试运行，不要同时指定 `--examples`。查看[生成入口](scripts/generate.py)或执行 `python scripts/generate.py --help` 获取完整选项。

## 选择生产模型

| 生成器与配置说明 | 适用场景 | 关键决策 |
|---|---|---|
| [FJSP](generators/FJSP/README.zh-CN.md) | 工件依次经过多道工序 | 从候选机器中选一台，协调准备、夹具、停机和交期 |
| [YarnFlow](generators/YarnFlow/README.zh-CN.md) | 单批纱线在七台设备间连续流转 | 逐分钟安排加工、转运、分流和汇流，核对库存与在途量 |
| [YarnNetwork](generators/YarnNetwork/README.zh-CN.md) | 多订单共用产线，可变支路或多原料 | 决定各单路径和先后次序，计算换纱、换色与拖期 |

```bash
python scripts/generate.py YarnFlow --num 1 --seed 20261217 --examples reports/yarn
python scripts/generate.py YarnNetwork --topology asymmetric --num-orders 2 --num 3 --seed 41
```

生产参数由各生成器维护。用 `--config` 提供 UTF-8 JSON 覆盖项，或用 `--generator-params` 传 JSON 对象。新生成的问题默认遇休息暂停、保留进度，在可用时恢复；七设备模型还可指定重启时长。全车间休息和单机停机按区间并集处理。纱线模型按 1 分钟和 0.1 kg 计算，详见[连续物料流模型与算例](docs/CONTINUOUS_FLOW_MODEL.zh-CN.md)。

## 训练数据与求解流程

完整回答包括**数学模型、求解程序、排产结果和简要说明**。大模型提交程序后，应用核对输入与程序结构，按可信模板重建程序并交给 OR-Tools CP-SAT 实际求解。模型只在收到校验后的结果后作答。[对话接口](fjsp_forge/common/dialogue.py)不直接执行模型任意生成的 Python；不符合模板的等价程序也可能被拒绝。

| 训练任务 | 模型学习什么 |
|---|---|
| `modeling`、`schedule` | 提交求解程序，读取工具结果，给出完整回答或仅给排程 JSON |
| `physical_ir`、`clarification` | 提取生产条件，或针对缺失和矛盾之处提问 |
| `data_repair`、`code_repair`、`schedule_repair` | 检查参数、程序或排程，给出完整或局部修复；正确时不误改 |
| `infeasibility` | 判断是否可行，说明冲突和有依据的放宽方法 |

另有[四种分析任务](scripts/generate_analysis.py)：反事实排产、瓶颈分析、改造建议和动态重排。它们从已校验的 FJSP 或 YarnFlow 样例生成，继承源题划分。动态重排保留已执行的工作和物料流。

**正常排程必须经两套求解实现证明最优且目标值一致**，再独立检查工序、资源和物料。允许多份等价最优排程。已证明无解的源题只进入诊断；超时、仅找到可行解或模型错误都不当作无解。

## 划分、导出和评测

- `generated_data/` 按生产模型、任务、语言和划分存放题库。中英文、纠错变体和休息对照始终同组。用 `--write-mode append` 追加并跳过重复题，`overwrite` 只替换所选数据族。旧版单轮题库请另行保留，不要与新版混写。
- [混合脚本](scripts/mix_training.py)只从训练集抽取对话，可设置任务、模型、语言、难度权重及助手 Token 预算。只训练导出的 `messages`，不要把验证、测试或分布外留出题混入训练。
- `modeling` 与 `schedule` 的消息顺序为 `user → assistant → tool → assistant`。微调 Qwen3.5-9B 等模型时，[按实际聊天模板测量长度](scripts/measure_tokens.py)，保留两次助手回答的监督，屏蔽用户及工具内容；超长对话整条排除。
- [泛化测试](scripts/build_generalization_suite.py)覆盖数值、规模、约束组合、日历、语言表达、编号、故障、截止边界和拓扑。[评分工具](scripts/evaluate_flow_predictions.py)分别检查模型、代码和排程；`--self-check` 只检查参考答案，不代表模型准确率。
- HTML 预览和甘特图供人工核查，不进入训练。`reports/`、`.tmp/`、生成数据及个人配置不随仓库发布。

## 可选题面改写

默认用离线模板生成中英文题面。FJSP 和 YarnFlow 可按 [.env.example](.env.example) 配置 DeepSeek，并用 `--nl-mode auto` 或 `--nl-mode deepseek` 显式启用。此时会向外部服务发送生产条件和题面，可能产生费用。改写后会复核事实；自动模式失败时退回已核验模板，严格模式失败时拒绝生成。YarnNetwork 仅支持模板。

## 参与贡献与许可

欢迎提交问题和改进建议。请附可复现的最小配置、随机种子和预期行为，不要附密钥或敏感生产信息。运行回归测试：

```bash
python -B -m unittest discover -s tests -q
```

原创部分采用 [MIT 许可](LICENSE)。第三方材料按各自许可使用：

- [OptMATH](https://github.com/OptSuite/OptMATH)：生成器接口、提示模板与加载器参考，采用 [Apache 2.0](third_party/optmath/LICENSE)。
- [Google OR-Tools](https://github.com/google/or-tools)：车间求解器改编自官方柔性作业车间示例。Copyright 2010–2025 Google LLC，采用 [Apache 2.0](third_party/or_tools/LICENSE)。

格式及方法参考：[ORLM / OR-Instruct](https://github.com/Cardinal-Operations/ORLM)、[Learn2Zinc](https://huggingface.co/datasets/skadio/learn2zinc-base)、[Text2Zinc](https://huggingface.co/datasets/skadio/text2zinc)、[llm_on_jssp](https://github.com/MLCS-Yonsei/llm_on_jssp)。
