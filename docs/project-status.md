# FuelGuard v4 项目现状

更新于 2026-11-28。实现与验收以 [FuelGuard v4](14_FuelGuard生产规格_v4.md) 为准。

S62 已在 Docker Ubuntu 24.04 使用固定 MoonBit 1.0 RC 完成 Linux 复跑。依赖准备、根模块严格检查、127 项 Wasm 测试、Wasm CLI 构建、
wasmoon 安装、runner 严格检查、130 项 native 测试、真实 demo E2E、完整 correctness/generated/rejections 语料、双引擎 workloads、
交付检查和特权容器 file-faults 均退出 0。[S62](evidence/S62.md)

公开 `main` 已整合 `feat/v4-fuel-v2` 的 `60100c21` 与本地候选改动。0.2.2 验收提交为 `ce1db0ba1f8910fb6e99fb9ca384968178ab04b8`，直接接续公开 0.2.1 历史。同一提交的 GitHub Actions、源码 ZIP 和 Linux 干净安装已有证据。0.2.2 固定使用带兼容补丁的 starshine 0.3.0，已发布的 0.2.1 使用 fuelguard-codec 0.1.0。[验收提交](https://github.com/Atman-Angle/moonwasm-fuelguard/commit/ce1db0ba1f8910fb6e99fb9ca384968178ab04b8) · [Actions](https://github.com/Atman-Angle/moonwasm-fuelguard/actions/runs/46122793446) · [S73](evidence/S73.md)

已读取飞书章程正文、核对第 5.1 节的九项验收要求，并确认十一月赛表单的项目字段。赛事补件底稿包含 AI 使用、技术决策和质量验证说明。此前 v4 独立复审范围见 [S67](evidence/S67.md) · [S70 章程逐项判定](evidence/S70.md) · [赛事材料底稿](acceptance-submission-notes.md)。

申报书上一轮复审及复现命令见 [S59](evidence/S59.md) 与[逐项清单](audit-2026-11-27.md)。本轮独立小模块由 441 B 增至 1355 B，另有 574 B 的 sidecar。[S63](evidence/S63.md)

| 项目 | 当前状态 | 证据 |
| --- | --- | --- |
| 正确性与交付检查 | **本轮 PASS**。正式提交的 Linux ext4 报告覆盖 A01–A16、A21、A23。16 项检查通过，生成语料 10000/10000 双引擎，变异拒绝 23/23，file-faults 通过 | [S73](evidence/S73.md) |
| A17 性能、A19 体积 | **沿用 S63 正式保留集 PASS，产物逐字节复核**。5 个保留集用例的 15 份 Wasm 及固定计时工具逐字节匹配 S63。若要求独占主机，仍需重跑完整 360 进程 | [S63](evidence/S63.md) · [S73](evidence/S73.md) |
| A18 布局比较 | **历史记录**。v4 采用 ADR-0002 的冻结比较；本轮未重跑 | [ADR-0002](adr/0002-single-default-layout.md) |
| A20 构建资源 | **正式提交复测 PASS**。4 MiB 最大 5.310300 秒，峰值 RSS 409,692 KiB | [S73](evidence/S73.md) |
| A22 发布前打包 | **本地通过，公开安装 BLOCKED**。最终 ZIP 310 个文件与正式提交逐字一致，许可证已验包。新建 ext4 目录安装和双引擎 demo 通过。0.2.2 的 Mooncakes CLI 空缓存探针未取得 Wasm 资产 | [S73](evidence/S73.md) |
| A24 独立复核 | **BLOCKED**。独立复核已核实正式提交、源码 ZIP、CLI、CI 与本地安装。仍缺同候选的 Mooncakes 公开包及空缓存安装证据 | [S73](evidence/S73.md) |

S55 使用 MoonBit `0.1.20261126`、WSL `FuelGuard-S26`、Wasmoon 0.18.0、Wasmtime 50.0.0 和 wasm-tools 1.263.0。构建使用 starshine 0.3.0 的显式 trait 兼容补丁。验收结果绑定已记录的源码、二进制和语料。原始归档在本机 `_build/s55-archive` 和 `_build/s56-archive`，归档哈希见对应证据页。 [兼容补丁](evidence/starshine-0.3.0-moonbit-20261126.patch)

## 剩余任务与顺序

1. 在取得 Mooncakes 发布单独授权和可发布登录环境后发布 0.2.2，核对同一候选的公开源码与 Wasm CLI、随附许可和 SHA-256。
2. 从空缓存运行公开 `moonx` 版本探针和真实样例，独立验证插桩、sidecar 和双引擎运行，更新 A24。
3. 版本、源码或产物变化时复跑受影响的门禁。若验收方要求完全独占主机，重跑完整 360 进程保留集。现有保留集与宿主打包约有 36 秒重叠。
4. 参赛者核对赛事群的补件入口，按章程亲自撰写申报书，附正式提交和产物的证据链接。
