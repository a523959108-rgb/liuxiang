# 流向 Liuxiang

**看清代理流量花在哪个应用、哪个域名、哪个节点上。**

流向是一款 macOS 菜单栏工具。点击菜单栏即可查看今日用量、实时速率和用量最多的应用；打开完整面板，进一步查看历史排行、趋势和连接详情。数据保存在本机，不需要账号。

[下载安装包](https://github.com/a523959108-rgb/liuxiang/releases/latest) · [MIT License](LICENSE) · [统计口径](docs/ACCOUNTING.md)

## 界面预览

截图使用示例流量数据，不包含真实浏览记录。界面会跟随系统切换浅色与深色。

<p><img src="docs/images/menu-light.png" alt="浅色菜单栏概览" width="320"> <img src="docs/images/menu-dark.png" alt="深色菜单栏概览" width="320"></p>

![完整面板](docs/images/dashboard-light.png)

<details><summary>查看深色面板</summary>

![深色完整面板](docs/images/dashboard-dark.png)

</details>

## 安装

需要 **Apple Silicon Mac、macOS 14 或更新版本**，以及正在运行的 **Clash Verge Rev / Mihomo**。其他基于 Mihomo 的客户端需要手动配置本机控制接口；不支持任意 VPN 或其他代理内核。当前 DMG 不支持 Intel Mac。

1. 从 Releases 下载 `Liuxiang-1.0.0-macOS-arm64.dmg`。
2. 打开 DMG，把「流向.app」拖入 `Applications`。
3. 在应用程序中打开流向，点击菜单栏的双箭头图标。

安装包已包含运行时，无需安装 Python、Node.js 或 Xcode。当前版本使用本地 ad-hoc 签名，**尚未取得 Apple Developer ID 签名及公证**。若 macOS 拦截，请核对下载来源后，在「系统设置 → 隐私与安全性」选择「仍要打开」。MIT 是代码的开源许可证，与 Apple 签名证书是两回事。

## 使用

- **菜单栏概览**：今日已归因代理用量、上传/下载速率、活跃连接、应用用量前三名。
- **完整面板**：按域名、应用、代理节点排行，切换代理/直连，查看今天、24 小时、7 天、30 天或全部保留记录。
- **查看去向**：点击排行项目交叉查看应用与域名；搜索关键词；点击实时连接查看规则、进程和链路。
- **导出 CSV**：遵循当前时间范围、出口、搜索及排行维度，最多导出前 500 项。摘要包含全部匹配记录。
- **暂停与恢复**：仅暂停流向的采集，不会关闭代理；暂停期间的流量不补计。
- **齿轮菜单**：登录时启动、菜单栏显示下载速率、打开数据目录、重新连接和退出。登录启动默认关闭。

关闭面板仍会采集；选择「退出流向并停止采集」才会停止。重开后保留历史，重新建立计数基线。

## 数据与统计边界

应用版数据位于 `~/Library/Application Support/FlowMeter/`。SQLite 保存最近 90 天的流量元数据，不保存网页内容，不解密 HTTPS。没有遥测、分析 SDK 或云同步。界面和采集接口仅监听 `127.0.0.1:18797`，所有界面资源随应用提供。

流向只读访问 Mihomo，不修改代理设置。首次启动前、暂停、退出、休眠或断连期间的用量无法追溯。每 0.5 秒采样仍可能遗漏短连接及连接尾部：这些流量在完整面板中单列为「未归因」，不会冒充代理用量。因此，**排行是已观测到的用量，不是机场计费账单**。日界线按日本时间 `Asia/Tokyo`，时间筛选精确到分钟。详细算法见 [统计口径](docs/ACCOUNTING.md)。

备份前先退出流向，再复制数据目录。卸载应用不会删除历史数据；需要彻底清除时可手动删除该目录。

## 从源码运行

Python 3.9+，采集器只使用标准库。系统需要提供 IANA 时区数据库；缺少时可安装 `tzdata`。macOS 菜单栏外壳不影响源码版使用。

```sh
git clone https://github.com/a523959108-rgb/liuxiang.git
cd liuxiang
python3 launcher.py
# 仅启动后台，不打开浏览器
python3 launcher.py --no-open
# 停止源码版采集器
python3 launcher.py --stop
```

也可双击「启动流向.command」和「停止采集.command」。源码版数据保存在项目的 `data/`，不会提交到 Git。应用版与源码版使用同一端口，运行应用版前请先停止源码版。

默认自动发现 Clash Verge Rev 服务模式的用户 Unix Socket，再尝试运行配置里的本机控制接口。其他 Mihomo 配置可使用环境变量 `MIHOMO_SOCKET`、`MIHOMO_CONFIG`，或 `MIHOMO_CONTROLLER` 与 `MIHOMO_SECRET`。HTTP 控制接口仅接受本机地址。密钥不会提供给网页，也不应写入仓库。

## 构建 DMG

在 Apple Silicon Mac 上安装 Xcode Command Line Tools 和 uv。使用 uv 提供的兼容运行时，避免将仅支持当前系统的 Homebrew 动态库打入安装包：

```sh
uv python install 3.14
uv venv --python 3.14 --managed-python .venv
source .venv/bin/activate
uv pip install -r requirements-build.txt
python scripts/build_macos.py
```

输出为 `dist/流向.app`、`dist/Liuxiang-1.0.0-macOS-arm64.dmg` 和 `dist/SHA256SUMS.txt`。脚本打包 Python、静态资源和第三方许可，编译原生 AppKit 外壳，逐一检查 Mach-O 最低系统版本并验证本地签名后生成拖拽安装镜像。它不会读取或打包 `data/`。可以用 `--work-dir`、`--output-dir` 指定构建及输出目录。最低系统检查不能替代在对应版本 macOS 上的实际运行测试。

## 开发与验证

```sh
python3 -m unittest discover -s tests -v
```

测试覆盖计数差分、首次基线、重置与重连、休眠、跨日、直连分类、短连接残差、持久化、暂停恢复、控制接口鉴权、筛选与 CSV 导出。GitHub Actions 运行测试并构建 macOS 安装包。

```text
macos/          AppKit 菜单栏、概览、WebKit 面板及进程管理
static/         完整面板，原生 HTML / CSS / JavaScript
meter.py        Mihomo 只读采集、SQLite 聚合、回环 HTTP 接口
launcher.py     源码版启动器
scripts/        应用图标与 DMG 构建
tests/          计数与 HTTP 回归测试
```

欢迎通过 Issue 或 Pull Request 反馈。提交截图或日志前，请移除域名、节点名称、进程路径和控制密钥等私人信息。

## 许可

项目源码使用 [MIT License](LICENSE)。随安装包分发的 Python 等运行时遵循各自许可，见 [第三方说明](THIRD_PARTY_NOTICES.md) 及应用包内 `Contents/Resources/Licenses/`。本项目不分发 Mihomo 内核或代理订阅。
