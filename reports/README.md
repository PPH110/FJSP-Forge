# Gantt charts and training examples

[简体中文](README_zh.md) · [Project home](../README.md) · [Usage guide](../docs/usage.md)

View the Gantt charts directly on GitHub. To read the examples, download an HTML file and open it in a browser. Each task includes a prompt and a reference answer. Expand the details to inspect the original conditions or the full schedule.

| Production model | Training examples (per language) | Gantt charts in English |
|---|---|---|
| FJSP · Flexible job shop | [English](training_examples/FJSP-English.html) · [中文](training_examples/FJSP-中文样例.html) · 12 tasks | [Without a break](schedule_charts/FJSP-no-break.svg) · [With a break](schedule_charts/FJSP-with-break.svg) |
| YarnFlow · Continuous yarn flow | [English](training_examples/YarnFlow-English.html) · [中文](training_examples/YarnFlow-中文样例.html) · 12 tasks | [20 kg lot](schedule_charts/YarnFlow-20kg.svg) |
| YarnNetwork · Multi-order yarn network | [English](training_examples/YarnNetwork-English.html) · [中文](training_examples/YarnNetwork-中文样例.html) · 8 tasks | [Two orders with yarn and color changes](schedule_charts/YarnNetwork-two-orders.svg) |

All three models cover eight tasks: modeling, input extraction, schedule generation, input repair, code repair, schedule repair, feasibility diagnosis and clarification.

FJSP and YarnFlow also cover **counterfactual scheduling, bottleneck analysis, improvement recommendations and dynamic rescheduling**. Counterfactual scheduling assumes advance notice of an outage. Dynamic rescheduling keeps work already performed. YarnNetwork currently supports the eight base tasks only.

These files are for human review. For fine-tuning, use the mixed JSONL conversations instead.
