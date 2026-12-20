# CATs cats-mock 回归报告 Sprint 4 v1.0

> 日期: 2026-12-20 · T-34 收口实证 · QA Lead: Hermes 代签 per DEC-008（Sponsor 指令「推进到所有设计实施完毕后 release」）
> 执行窗口: 2026-12-20 03:32–03:38 +08:00 · 分支 dev · 基线 HEAD 43fc995（PR #26 合入点）
> 原始日志: `F:\hermes\cache\scratch\cats-mock-test.log`（21,882 字节，test result 行逐条可核）
> 报告重建说明: 子代理首版报告文件写入丢失（自报路径核验不存在），本报告由父代理**从原始执行日志逐行重建**，数字与日志 test result 行一一对应，非转述。

## 1. 命令与环境

```
cargo test -p cats-mock --locked
```

- rustc / cargo 1.98.0（E:\DevCache\rustup toolchain，RUSTC 显式钉住防 E0514 混版）
- CARGO_HOME=E:\DevCache\cargo-cats · CARGO_TARGET_DIR=D:\DevCache\cats-target-t14b（共享目录 flock 正常）
- 弹出 OPENSSL_CONF / CARGO_NET_OFFLINE；构建 6m33s，全程 6m53s

## 2. 结果：全绿

| Target | passed | failed | ignored | 耗时 |
|---|---|---|---|---|
| lib（src/lib.rs unittests） | 98 | 0 | 0 | 1.11s |
| tests/aci_integration.rs | 3 | 0 | 0 | 0.05s |
| tests/cats_mock_module_switch.rs | 9 | 0 | 0 | 0.50s |
| tests/it_e2e_compose.rs | 25 | 0 | 0 | 0.33s |
| tests/st_regression.rs | 28 | 0 | 0 | 0.44s |
| tests/ut_mock_basics.rs | 43 | 0 | 0 | 0.00s |
| doc-tests cats_mock | 1 | 0 | 5 | 3.33s |
| **合计** | **207** | **0** | **5** | — |

- 执行 212 条（207 过 + 5 条 doc-test ignored，均为文档示例占位，非测试缺口）。
- 任务书预期 5 target，实际 6 个测试二进制 + doc-tests（集成测试文件实为 5 个），差异如实记录。
- cats-mock 仅依赖 cats-common / aci-emitter，与 T-14（cats-rbac/user-service）改动无耦合；全程无 E0514。

## 3. 结论

cats-mock 在 Sprint 4 合流基线上**回归全绿**，module_switch（13 module）/ plugin_switch / aci-emitter 集成无回归。
后续 CI（PR #27 三轮）test ×3 平台亦全绿，与本地结果一致。
