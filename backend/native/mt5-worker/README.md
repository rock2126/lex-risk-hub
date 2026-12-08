# MT5 认证计算组件

风控后端在 MT5 认证过程中收到扩展 28 的挑战数据时，会启动本地 worker，传入终端映像路径，通过标准输入发送挑战数据，再从标准输出读取计算结果。worker 由后端按需启动，无需单独部署服务。调用逻辑见 [TerminalChallengeWorker.java](../../src/main/java/org/trade/market/mt5/TerminalChallengeWorker.java)。

| 文件 | 用途 |
| --- | --- |
| `compute` | Linux x86-64（amd64）可执行文件 |
| `compute-linux-arm64` | Linux ARM64（aarch64）可执行文件 |
| `terminal-image` | 两种架构的 worker 共用的终端映像，作为参数传给 worker |
| [LICENSE](./LICENSE) | 随附的 MIT 许可证 |

## 运行配置

使用后端 Docker 镜像时无需额外配置。构建时会根据目标架构，将 `/opt/mt5/compute` 链接到对应的可执行文件，并将终端映像路径设为 `/app/native/mt5-worker/terminal-image`。详见 [后端 Dockerfile](../../Dockerfile)。

在 Linux 上直接运行后端时，可通过环境变量指定这两个文件。以下示例在仓库根目录执行，适用于 ARM64。x86-64 环境将第一行末尾的 `compute-linux-arm64` 改为 `compute` 即可。

```bash
export MT5_COMPUTE_WORKER="$PWD/backend/native/mt5-worker/compute-linux-arm64"
export MT5_TERMINAL_IMAGE="$PWD/backend/native/mt5-worker/terminal-image"
```

设置后，在同一终端启动后端。运行后端的用户需要对 worker 有执行权限，并能读取终端映像。