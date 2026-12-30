# 排程图与训练样例

[English](README.md) · [项目首页](../README_zh.md) · [使用指南](../docs/第三轮使用说明.md)

甘特图可直接在 GitHub 上查看。要阅读训练样例，请下载相应的 HTML 文件，用浏览器打开。每类任务展示一道输入问题及其参考答案，点击折叠栏可查看原题条件或完整排程。

| 生产模型 | 训练样例（每种语言） | 英文甘特图 |
|---|---|---|
| FJSP · 柔性作业车间 | [中文](training_examples/FJSP-中文样例.html) · [English](training_examples/FJSP-English.html) · 12 类 | [无休息](schedule_charts/FJSP-no-break.svg) · [有休息](schedule_charts/FJSP-with-break.svg) |
| YarnFlow · 连续纱线物料流 | [中文](training_examples/YarnFlow-中文样例.html) · [English](training_examples/YarnFlow-English.html) · 12 类 | [20 kg 纱线](schedule_charts/YarnFlow-20kg.svg) |
| YarnNetwork · 多订单纱线网络 | [中文](training_examples/YarnNetwork-中文样例.html) · [English](training_examples/YarnNetwork-English.html) · 8 类 | [双订单换纱换色](schedule_charts/YarnNetwork-two-orders.svg) |

三个模型都展示完整排产、生产参数提取、排产方案生成、参数纠错、程序纠错、方案纠错、可行性诊断和需求澄清。

FJSP 和 YarnFlow 的最后四项为**反事实排产、瓶颈分析、改造建议、动态重排**。反事实排产假设事先知道停机安排，动态重排则保留停机前已完成的工作。YarnNetwork 目前仅支持八类基础任务。

这些文件用于人工查看，不是微调输入。训练时请使用混合导出的 JSONL 对话。
