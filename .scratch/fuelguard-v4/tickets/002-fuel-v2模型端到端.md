# 002 · fuel-v2 计费模型端到端

**Blocked by**: 001

**状态**为完成，见 [S31 证据](../../../docs/evidence/S31.md)。

## 目标
在 F0（hello）上 fuel-v2 全链可用：预算充足时插桩前后输出一致；预算不足时在触发预扣的 span 首条源指令报 code 1；产物通过逐 pass 校验、编码前校验与编码后独立校验，并在 wasmoon 与 Wasmtime 实际执行。

## 涉及层
- [x] 分析层：`join_fuel.mbt` 分段规则改为仅控制流切分（函数入口、分支臂/汇合、循环回边、出口）；删除 19 条长度上限与 profile（57 位权重 + 7 位 W）编码
- [x] 生成层：热路径维持内联 debit-first + 函数内余额缓存（沿用 compact v2 现有行为，含调用前发布/返回后重载/可陷阱操作/出口同步）；冷路径收敛为共享失败 helper，仅传 site 常量；删除 span 内逐指令回放
- [x] 产物层：`cost_model.mbt` 的 fuel-v2 模型标识与指纹（含 fuel-v2 边界表）；marker/manifest 记录 `fuel-v2`
- [x] 执行层：F0 在 wasmoon 与 Wasmtime 实际执行（预算充足/不足两路径）
- [x] 测试：相关白盒/黑盒单测的 site 预期改为 span 首指令；`moon test --target wasm` 全绿

## 验收标准
- F0 预算充足：原/插桩返回值与输出一致（双引擎）
- F0 预算不足：受控 trap code=1，site 为触发预扣的 span 首条源指令；与程序自身 trap 可区分
- 产物不含 profile 编码，guard 序列仅"热路径检查 + 冷路径 site 调用"
- 逐 pass 校验、编码前校验、编码后独立校验全部通过
- `moon check --target wasm --deny-warn` 与 `moon test --target wasm` 全绿；`.mbti` 差异符合预期
- 在 `docs/evidence/S31.md` 记录本票结果（沿用 [S30 的分片证据约定](../../../docs/evidence/S30.md)）
