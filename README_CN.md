# MacPilot

[English](README.md) | 简体中文

一个只在本机运行的 macOS 系统监控面板与操作控制台。后端是 Python + FastAPI，前端是原生 HTML/CSS/JS，Chart.js 和字体全部本地打包。服务只监听 `127.0.0.1`，不发起任何外部网络请求，全程以普通用户身份运行。

它在同一个小应用里整合了三件事：实时系统监控（CPU、内存、Swap、磁盘、网络吞吐）、本地 LLM 模型管理（扫描 `.gguf` 文件，启动和停止 `llama-server`），以及基础网络诊断（DNS 和 Ping）。整个项目约 3,400 行源码，只有三个运行时依赖（`fastapi`、`uvicorn`、`psutil`），附带 83 个测试。

<img src="docs/screenshot.zh-CN.png" width="720" alt="MacPilot 控制台：CPU、内存、磁盘、Swap 与实时曲线">

## 功能

**系统总览**
- 实时 CPU、内存、Swap 和磁盘使用率，每 2 秒刷新
- 内存压力徽标直接读取 macOS 的 `kern.memorystatus_vm_pressure_level`
- 最近 60 次采样的网络吞吐曲线
- 系统运行时间、平均负载、进程数，以及设备型号 / macOS 版本

**AI Lab**
- 扫描用户指定的文件夹，查找 `.gguf` 模型
- 选择上下文长度和端口，启动 / 停止本机 `llama-server` 进程
- 不用离开页面即可查看服务日志尾部

**网络诊断**
- 对域名或 IP 地址做 DNS 查询
- Ping 连通性测试（4 个 ICMP 包）

**界面语言**
- 程序本体（终端脚本、后端报错、默认界面与文档）全部使用英文；顶栏另提供中文切换按钮，默认英文，并记住你的选择
- 切换到中文后，静态文案、动态提示、确认框以及常见的后端错误信息也会翻译为中文

**隐私与资源占用**
- 只监听 `127.0.0.1`，拒绝在任何其他地址上启动
- 字体和图表库全部本地打包，页面不会向外部发请求
- 以普通用户身份运行：不需要 `sudo`，不修改 SIP，不改动系统文件

## 设计说明

- **固定节奏采样。** 网络速率来自 1 Hz 的后台线程和 60 个样本的环形缓冲区，而不是由前端请求触发。因此无论浏览器轮询快慢，速率都保持稳定；`psutil.cpu_percent` 也固定在同一个线程里读取，避免每个线程各自维护基线导致数值漂移。
- **针对 macOS 的测量方式。** Swap 通过解析 `sysctl vm.swapusage` 获得（当前 macOS 上 psutil 返回 0），内存压力读取 `kern.memorystatus_vm_pressure_level`，磁盘使用量按 `total - free` 计算以符合 APFS 容器语义，吞吐统计会排除 `lo`、`utun`、`bridge` 等虚拟网卡。
- **本地优先的安全加固。** 除非显式覆盖，进程拒绝绑定到非回环地址；模型目录扫描会拒绝系统目录和过宽路径（`/`、`/Volumes`、`~/Library` 等）；配置写入是原子的（`mkstemp` + `fsync` + `os.replace`）；MacPilot 退出时会终止它启动的 `llama-server` 子进程。
- **前端零安装依赖。** Chart.js 和可变字体都已放入 `app/static/vendor/`，页面离线即可渲染，也不会产生第三方请求。

## 环境要求

- macOS，Apple Silicon 或 Intel 均可
- Python 3.10 或更高版本（`python3 --version`）
- 只有在安装 Python 依赖时才需要联网

## 快速开始

1. 下载或克隆本文件夹。
2. 在 Finder 里双击 `start.command`。
3. 打开 <http://127.0.0.1:8765>。

脚本会自动创建 `.venv`（如不存在）、检查 Python 版本、安装依赖、验证应用能否导入，然后启动服务。

## 手动启动

```bash
cd ~/Downloads/MacPilot
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

说明：
- 如果使用 `uv`，`uv venv --python 3.12 .venv` 同样可用。uv 环境里没有 `pip`，请改用 `uv pip install -r requirements.txt` 安装依赖。
- 如果已有 `.venv` 是用旧版 Python 创建的，先执行 `rm -rf .venv`，再重新运行 `start.command`。

## 配置

- 配置文件：`~/Library/Application Support/MacPilot/config.json`
- 默认模型目录：`~/Documents/Models`、`~/Downloads`、`~/Models`
- 保存的配置项：`model_dirs`、`llama_server_path`
- 写入是原子操作，中途被打断也不会损坏文件

## 模型扫描

- 点击「浏览…」在系统原生对话框里选择文件夹，或手动输入路径后点击「添加」。
- 列表中的每个目录都有「×」按钮可以移除。移除目录不会删除磁盘文件；但至少要保留一个目录。
- 扫描结果缓存 10 秒；添加或移除目录会立即让缓存失效。
- 会自动跳过 `.git`、`node_modules`、`.Trash`、`.venv` 等目录。
- 其他隐藏目录仍然会扫描，所以 LM Studio 的 `~/.cache/lm-studio/models` 也能被找到。
- 模型目录的符号链接会被跟随，同时记录 inode 以防止循环。
- 会被拒绝的路径：`/`、`/Volumes`、`$HOME`、`~/Library`、`~/.Trash` 以及系统目录。请选择更具体的文件夹，例如 `/Volumes/External/Models`。

## llama-server

- `llama-server` 在 `PATH` 中即可使用；也可以在 AI Lab 里点击「浏览…」选择可执行文件，或直接填写完整路径。
- 进程以当前用户身份启动，只绑定到 `127.0.0.1`。
- MacPilot 退出时，会停止它启动的服务并释放端口。
- 日志写入 `~/Library/Application Support/MacPilot/llama-server.log`。

## 常见问题

- **页面打不开**：保持 Terminal 窗口打开，查看 `MacPilot is starting:` 上方输出的报错。
- **提示 `MacPilot requires Python 3.10 or newer`**：安装更新版本的 Python（`brew install python@3.12`），并删除旧的 `.venv`。
- **Swap 显示「未使用」**：macOS 会按需分配 Swap。总量为 0 说明当前没有 Swap 文件，在健康的机器上这很正常。MacPilot 读取 `sysctl vm.swapusage`，与活动监视器一致。
- **内存使用量与 `top` 不一致**：`top` 会把非活跃和缓存页也算作已用。MacPilot 遵循活动监视器的口径，把它们视为可用，因此也会算上压缩内存。百分比和「已用 / 总量」使用同一套公式。
- **内存使用率很高，但徽标显示「正常」**：徽标反映的是系统真实的压力等级，不是使用率百分比。macOS 会通过压缩内存让压力长时间维持在正常水平，所以两者不一致是正常的。
- **找不到 llama-server**：安装 llama.cpp（`brew install llama.cpp`），或在 AI Lab 里填写完整的可执行文件路径。
- **模型列表为空**：确认该文件夹里确实有 `.gguf` 文件，并且已经列入「模型目录」。

## 安全说明

- 请保持服务只绑定 `127.0.0.1`，不要对 8765 端口做端口转发。
- MacPilot 拒绝使用非本地 `--host` 启动。`MACPILOT_ALLOW_REMOTE=1` 可以强制放行，但正常情况下不需要。
- 所有接口都按设计不做身份验证，因为它面向的是本机单个用户。
- 界面无法执行任意 shell 命令。AI Lab 只会用扫描到的模型路径运行配置好的 `llama-server` 可执行文件。

## 停止

在 Terminal 里按 `Ctrl+C`。MacPilot 启动的模型服务会自动关闭。

## 开发

把测试依赖安装到现有的虚拟环境，然后运行测试：

```bash
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest
```

这 83 个测试覆盖配置归一化与原子写入、网络速率计算、sysctl 解析、网卡过滤、指标数据结构、GGUF 扫描与符号链接循环防护、目录校验、llama-server 参数校验、日志尾部读取，以及 HTTP 接口契约。每个测试都会把配置目录重定向到临时文件夹并重置模块缓存，因此测试套件绝不会读写 `~/Library/Application Support/MacPilot`，也不需要网络。会弹出系统对话框的接口刻意不做自动化调用。

开发时运行应用，可以使用 `./start.command`，或：

```bash
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

## 项目结构

- `start.command` — 启动脚本：版本检查、venv、依赖安装、预检
- `requirements.txt` — FastAPI、Uvicorn、psutil
- `requirements-dev.txt` — pytest、httpx（仅测试客户端使用）
- `pytest.ini` — pytest 配置
- `app/main.py` — FastAPI 应用、路由、本地访问守卫、退出钩子
- `app/services/config.py` — 原子写入、加锁的配置读写
- `app/services/monitor.py` — CPU / 内存 / Swap / 磁盘 / 网络采样
- `app/services/models.py` — GGUF 扫描与 llama-server 生命周期管理
- `app/static/index.html` — 单页界面
- `app/static/style.css` — 设计变量与布局
- `app/static/app.js` — 路由、轮询、图表渲染
- `app/static/i18n.js` — 中英文字符串表、语言切换与错误信息本地化
- `app/static/fonts.css` — 自托管 `@font-face` 规则
- `app/static/vendor/` — Chart.js 与打包字体（OFL 1.1）
- `tests/` — pytest 测试套件（config、monitor、models、API）
- `docs/screenshot.png` — 上方引用的控制台截图（英文界面）
- `docs/screenshot.zh-CN.png` — 同一页面的中文界面截图
- `README_CN.md` — 中文 README
