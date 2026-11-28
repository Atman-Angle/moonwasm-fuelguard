# FuelGuard v4 项目现状

更新于 2026-11-28。实现与验收以 [FuelGuard v4](14_FuelGuard生产规格_v4.md) 为准。

S62 已在 Docker Ubuntu 24.04 使用固定 MoonBit 1.0 RC 完成 Linux 复跑。依赖准备、根模块严格检查、127 项 Wasm 测试、Wasm CLI 构建、
wasmoon 安装、runner 严格检查、130 项 native 测试、真实 demo E2E、完整 correctness/generated/rejections 语料、双引擎 workloads、
交付检查和特权容器 file-faults 均退出 0。[S62](evidence/S62.md)

公开 `main` 已整合 `feat/v4-fuel-v2` 的 `60100c21` 与本地候选改动。0.2.2 产品源码提交为 `8c638cd900952cc41702b0932ebc6cc0b1c2e0b6`，直接接续公开 0.2.1 历史。该版本已发布到 Mooncakes，空缓存公开安装、真实样例、许可证核对及同提交 GitHub Actions 均通过。0.2.2 使用公开 `fuelguard-codec@0.1.1`，它是修复 Starshine 0.3.0 MoonBit RC 兼容问题后整理发布的兼容子集。 [产品提交](https://github.com/Atman-Angle/moonwasm-fuelguard/commit/8c638cd900952cc41702b0932ebc6cc0b1c2e0b6) · [Actions](https://github.com/Atman-Angle/moonwasm-fuelguard/actions/runs/46156207071) · [S74 验收补充](evidence/S74.md)

已读取飞书章程正文、核对第 5.1 节的九项验收要求，并确认十一月赛表单的项目字段。赛事补件底稿包含 AI 使用、技术决策和质量验证说明。此前 v4 独立复审范围见 [S67](evidence/S67.md) · [S70 章程逐项判定](evidence/S70.md) · [赛事材料底稿](acceptance-submission-notes.md)。

申报书上一轮复审及复现命令见 [S59](evidence/S59.md) 与[逐项清单](audit-2026-11-27.md)。本轮独立小模块由 441 B 增至 1355 B，另有 574 B 的 sidecar。[S63](evidence/S63.md)

| 项目 | 当前状态 | 证据 |
| --- | --- | --- |
| 正确性与交付检查 | **本轮 PASS**。正式提交的 Linux ext4 报告覆盖 A01–A16、A21、A23。16 项检查通过，生成语料 10000/10000 双引擎，变异拒绝 23/23，file-faults 通过 | [S73](evidence/S73.md) |
| A17 性能、A19 体积 | **沿用 S63 正式保留集 PASS，产物逐字节复核**。5 个保留集用例的 15 份 Wasm 及固定计时工具逐字节匹配 S63。若要求独占主机，仍需重跑完整 360 进程 | [S63](evidence/S63.md) · [S73](evidence/S73.md) |
| A18 布局比较 | **历史记录**。v4 采用 ADR-0002 的冻结比较；本轮未重跑 | [ADR-0002](adr/0002-single-default-layout.md) |
| A20 构建资源 | **正式提交复测 PASS**。4 MiB 最大 5.310300 秒，峰值 RSS 409,692 KiB | [S73](evidence/S73.md) |
| A22 发布与安装 | **PASS**。0.2.2 已发布，339 成员源码 ZIP、Wasm CLI 和 codec 依赖均核对 SHA-256。空缓存安装、插桩、sidecar 验证、wasm-tools 验证及 wasmoon/Wasmtime 样例运行通过 | [S74](evidence/S74.md) |
| A24 独立复核 | **技术证据 PASS**。同一产品提交的 Actions、公开源码包、CLI 资产、依赖许可及真实样例均已核对。赛事补件入口和提交由参赛者按通知完成；若赛事要求独占主机，仍需重跑完整性能保留集 | [S67](evidence/S67.md) · [S74](evidence/S74.md) |

S55 使用 MoonBit `0.1.20261126`、WSL `FuelGuard-S26`、Wasmoon 0.18.0、Wasmtime 50.0.0 和 wasm-tools 1.263.0。构建使用 starshine 0.3.0 的显式 trait 兼容补丁。验收结果绑定已记录的源码、二进制和语料。原始归档在本机 `_build/s55-archive` 和 `_build/s56-archive`，归档哈希见对应证据页。 [兼容补丁](evidence/starshine-0.3.0-moonbit-20261126.patch)

## 剩余任务与顺序

1. 参赛者核对赛事群的补件入口，按章程完成赛事要求的补件，并附正式提交、Mooncakes 版本和 Actions 证据。
2. 若验收方要求完全独占主机，按 S63 协议重跑完整 360 进程性能保留集。现有保留集与宿主打包约有 36 秒重叠。
3. 后续源码、版本或产物变化时，为新候选重新绑定 Git 提交、源码包、CLI、CI 和受影响的验收检查。
