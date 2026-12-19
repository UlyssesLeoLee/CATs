# CATs cats-mock 回归报告（Sprint4 · T-34）

- 文档编号：CATs_cats-mock_回归报告_Sprint4_v1.0
- 版本：v1.0
- 日期：2026-12-20（Asia/Shanghai，UTC+08:00）
- 任务：T-34 —— `cargo test -p cats-mock` 全 target 回归
- 仓库/分支：`D:\orcaWork\CATs\dev-2` @ `dev`（HEAD `43fc995`；工作区含父代理 T-14 等未提交改动，`crates/cats-mock` 本身无未提交改动）
- 执行窗口：2026-12-20 03:32:02 – 03:38:56（+08:00），总墙钟 6m53s（其中编译 6m33s）
- **结论：✅ 全绿 —— 207 passed / 0 failed / 5 ignored（均为 doc-test 标记 ignore），无阻塞**

## 1. 测试命令与环境

命令（直调工具链 cargo，逐项按已验证配方执行）：

```text
E:\DevCache\rustup\toolchains\1.98.0-x86_64-pc-windows-msvc\bin\cargo.exe test -p cats-mock --locked
```

| 项 | 值 |
|---|---|
| RUSTUP_HOME | `E:\DevCache\rustup` |
| CARGO_HOME | `E:\DevCache\cargo-cats` |
| CARGO_TARGET_DIR | `D:\DevCache\cats-target-t14b`（与父代理 T-14b 共享缓存） |
| RUSTC | `E:\DevCache\rustup\toolchains\1.98.0-x86_64-pc-windows-msvc\bin\rustc.exe` |
| PATH | 前置上述工具链 `bin` 目录 |
| 移除变量 | `OPENSSL_CONF`、`CARGO_NET_OFFLINE`（pop） |
| rustc 版本 | rustc 1.98.0 (88d9e12ae 2026-08-18) |
| cargo 版本 | cargo 1.98.0 (797e8a9bc 2026-08-05) |
| 工作目录 | `D:\orcaWork\CATs\dev-2` |

执行方式：`subprocess.Popen` 分离进程 + 日志 `F:\hermes\cache\scratch\cats-mock-test.log`，每 60–90s 轮询日志尾部直至进程退出。启动时出现 `Blocking waiting for file lock on package cache`（与父代理共享缓存的 flock 等待，属预期，随后正常编译）。全程未出现 E0514 混版错误，未启用备用目录 `cats-target-t34`。

## 2. 逐 target 结果

| # | Target | 类型 | 用例数 | 通过 | 失败 | 忽略 | 耗时 |
|---|--------|------|-------:|-----:|-----:|-----:|------|
| 1 | `src/lib.rs`（cats_mock unittests） | 单元 | 98 | 98 | 0 | 0 | 1.11s |
| 2 | `tests/aci_integration.rs` | 集成 | 3 | 3 | 0 | 0 | 0.05s |
| 3 | `tests/cats_mock_module_switch.rs` | 集成 | 9 | 9 | 0 | 0 | 0.50s |
| 4 | `tests/it_e2e_compose.rs` | 集成 | 25 | 25 | 0 | 0 | 0.33s |
| 5 | `tests/st_regression.rs` | 集成 | 28 | 28 | 0 | 0 | 0.44s |
| 6 | `tests/ut_mock_basics.rs` | 集成 | 43 | 43 | 0 | 0 | 0.00s |
| 7 | Doc-tests cats_mock | 文档 | 6 | 1 | 0 | 5 | 3.33s |
| — | **合计** | — | **212** | **207** | **0** | **5** | 测试执行合计 ≈5.76s |

编译：`Finished `test` profile [unoptimized + debuginfo] target(s) in 6m 33s`。

## 3. target 数量说明（与任务预期的差异）

任务简报预期「5 个 target：lib + 4 个集成测试文件」。实际 `ls crates/cats-mock/tests` 确认存在 **5 个集成测试文件**（`aci_integration.rs`、`cats_mock_module_switch.rs`、`it_e2e_compose.rs`、`st_regression.rs`、`ut_mock_basics.rs`），故本次回归实际覆盖 **6 个测试二进制（lib + 5 集成）+ doc-tests**，全部执行且全绿。差异如实记录，不影响结论。

## 4. 与并行任务（T-14）的关系

- `cats-mock` 的 workspace 依赖仅 `cats-common` 与 `aci-emitter`（其余为第三方 crate），**不依赖 `cats-rbac` / `user-service`**，父代理 T-14 对上述两 crate 的未提交改动不影响本次回归。
- 编译与测试全程无错误输出，未出现来自 `cats-rbac` / `user-service` 的编译错。
- 共享 target 目录 `D:\DevCache\cats-target-t14b` 的 flock 等待正常，未发生混版（E0514）问题。

## 5. 结论与签署

`cargo test -p cats-mock --locked` 全部 target 通过（207 passed / 0 failed），cats-mock Sprint4 回归门槛通过，无阻塞项。依据 Sponsor 指令「推进到所有设计实施完毕后 release」，本报告作为 T-34 验收证据归档。

- QA Lead：Hermes（代签 per DEC-008）
- 日期：2026-12-20

## 附录：原始日志关键行

日志全文：`F:\hermes\cache\scratch\cats-mock-test.log`（PID 67660，启动元数据 `F:\hermes\cache\scratch\cats-mock-test.meta.json`）

```text
Finished `test` profile [unoptimized + debuginfo] target(s) in 6m 33s
Running unittests src\lib.rs (D:\DevCache\cats-target-t14b\debug\deps\cats_mock-cb2b7a613c575b72.exe)
test result: ok. 98 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 1.11s
Running tests\aci_integration.rs (D:\DevCache\cats-target-t14b\debug\deps\aci_integration-f6b0816c85254e73.exe)
test result: ok. 3 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.05s
Running tests\cats_mock_module_switch.rs (D:\DevCache\cats-target-t14b\debug\deps\cats_mock_module_switch-9043874968a32db8.exe)
test result: ok. 9 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.50s
Running tests\it_e2e_compose.rs (D:\DevCache\cats-target-t14b\debug\deps\it_e2e_compose-652c951440c7ac04.exe)
test result: ok. 25 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.33s
Running tests\st_regression.rs (D:\DevCache\cats-target-t14b\debug\deps\st_regression-99a28bfc8c8b944f.exe)
test result: ok. 28 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.44s
Running tests\ut_mock_basics.rs (D:\DevCache\cats-target-t14b\debug\deps\ut_mock_basics-a367f37df7018a6f.exe)
test result: ok. 43 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s
Doc-tests cats_mock
test result: ok. 1 passed; 0 failed; 5 ignored; 0 measured; 0 filtered out; finished in 3.33s
```