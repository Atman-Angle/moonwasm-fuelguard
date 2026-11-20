# 计费预言机版本

`oracle.py::evaluate` 继续独立解释 `fuel-v1` 的逐站点追踪，供既有差分
和 `p2-prefix` 基线使用。

`join.py` 依据 [v1.2 边界表](../../docs/implementation/fuel-v1.2.md) 对
测试提供的结构化源指令编号并构建控制流图。只有前序相邻且边唯一的
指令可以同段，显式边界和 19 条上限另外约束分段。测试提供具体分支选择、
目标调用和观察值。预言机计算整段静态预扣与首个不可支付站点，再解释选中
路径的调用、资源检查、动态费用、原生陷阱和可见副作用。

从仓库根目录运行 `python -B -m unittest discover -s integration/fuel_oracle -v`。
在固定 Linux 环境运行 `python3 -B integration/fuel_cache/check.py --out <新目录>`，
用源计划核对两种 v1.2 布局的 span 清单，并在两个引擎上比较执行结果、
诊断、前缀副作用与测试副本暴露的 Fuel 余额。
