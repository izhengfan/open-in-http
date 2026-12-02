# Open in http

在 Windows 资源管理器右键菜单里加一个 **Open in http**：点一下，就用 Python 自带的 HTTP 服务把当前文件夹发布到浏览器，可以浏览目录、排序、下载文件。

- 只用 Python 标准库，没有第三方依赖。
- 左侧文件夹树可以逐级展开、点击跳转，也可以一键收起。
- 目录页可以按名称、类型、大小、修改时间排序（文件夹始终在前）。
- 服务默认只监听 `127.0.0.1`，仅本机可访问。
- 控制台窗口就是服务本身：**关闭窗口即停止服务**。
- 删除注册表项即可卸载，不改系统文件。

![rightclick-memu](screenshot/right-click.png)

![result](screenshot/result.png)

## 右键菜单出现的位置

| 右键位置 | 打开的内容 |
| --- | --- |
| 文件夹空白处 | 当前文件夹 |
| 文件夹上 | 该文件夹 |
| 驱动器上 | 驱动器根目录 |
| 桌面空白处 | 桌面文件夹 |

Windows 11：如果第一层菜单里没有，点 **显示更多选项**，或按 `Shift + F10`。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `open_in_http.py` | HTTP 服务本体：目录列表、排序、文件下载、自动打开浏览器 |
| `install.cmd` | 安装入口（双击即可，内部调用 `install.ps1`） |
| `install.ps1` | 查找 Python、写入当前用户的右键菜单注册表项 |
| `uninstall.cmd` | 卸载入口（双击即可） |
| `uninstall.ps1` | 删除右键菜单注册表项 |

## 安装

要求：Windows + Python 3.7 及以上。

1. 双击 **`install.cmd`**。
2. 脚本会自动在 `PATH`、`py` 启动器、Python 官方安装器注册表、常见安装目录里寻找可用的 `python.exe`。
3. 看到“安装完成”即可使用，不需要管理员权限（只写 `HKCU`）。

如果自动找不到 Python，或想指定某个解释器：

```bat
install.cmd -PythonPath "C:\path\to\python.exe"
```

只预览、不写入注册表：

```bat
install.cmd -DryRun
```

> 如果以后升级/移动了 Python，导致菜单点了没反应，重新运行一次 `install.cmd` 即可刷新路径。

## 使用

在资源管理器里对文件夹（或文件夹空白处/驱动器/桌面）点右键，选择 **Open in http**。

会弹出一个控制台窗口，显示类似：

```text
============================================================
  Open in http
  文件夹: D:\some\folder
  地址:   http://127.0.0.1:8000/
------------------------------------------------------------
  浏览器会自动打开；关闭本窗口即可停止服务。
  按 Ctrl+C 也可以停止。
============================================================
```

浏览器会自动打开该地址：

- 点击文件夹进入下一级；
- 左侧 **文件树**（列出文件夹，文件仍在右侧表格）可以展开子文件夹、点击跳转；当前目录会自动展开并高亮，顶部“☰ 文件树”按钮可以收起/展开侧边栏；
- 点击文件名直接在浏览器里查看（图片、PDF、文本等）；
- 点每行右侧的 **下载** 按钮，以附件方式下载；
- 点击 **名称 / 类型 / 大小 / 修改时间** 表头排序，再点一次切换升序/降序；文件夹始终排在文件前面，排序选择会被浏览器记住；类型按扩展名分组（如 TXT、PDF、JPG）；
- 页面顶部有筛选框，输入关键字可过滤当前目录；按 `/` 聚焦，按 `Esc` 清空。排序时筛选结果会保留。

**关闭那个控制台窗口，服务就停止了。**

## 端口与局域网

默认端口是 `8000`，如果被占用会自动顺延（8001、8002……），无需手动处理。

也可以直接在命令行运行，便于自定义：

```bat
python open_in_http.py "D:\some\folder" --port 9000
python open_in_http.py "D:\some\folder" --host 0.0.0.0
```

- `--host 0.0.0.0`：允许同一局域网内的其他设备访问 `http://本机IP:端口/`。首次运行时 Windows 防火墙可能会询问，请按需放行。
- 环境变量 `OPEN_IN_HTTP_PORT`、`OPEN_IN_HTTP_HOST` 也可以设置默认值。
- `--no-browser`：只启动服务，不自动开浏览器。

> 安全提示：服务没有登录验证。默认的 `127.0.0.1` 只有本机能访问；除非你清楚风险，不要长期用 `0.0.0.0` 暴露在不可信网络中。

## 卸载

双击 **`uninstall.cmd`**，或运行：

```bat
powershell -NoProfile -ExecutionPolicy Bypass -File uninstall.ps1
```

它会删除以下注册表项（都在当前用户下，不影响其他用户）：

```text
HKCU\Software\Classes\Directory\shell\OpenInHttp
HKCU\Software\Classes\Directory\Background\shell\OpenInHttp
HKCU\Software\Classes\Drive\shell\OpenInHttp
HKCU\Software\Classes\DesktopBackground\Shell\OpenInHttp
```

## 常见问题

**点了菜单没反应 / 窗口一闪而过**

在 `cmd` 里手动运行一次，看具体报错：

```bat
python open_in_http.py .
```

最常见原因是安装后 Python 被移动或卸载，重新运行 `install.cmd` 即可。

**Windows 11 第一层右键菜单里没有**

Windows 11 的传统注册表菜单默认收在 **显示更多选项** 里，点它或按 `Shift + F10` 就能看到。本项目没有使用需要签名的 MSIX/IExplorerCommand 方案，因此不会出现在第一层。

**浏览器没有自动打开**

控制台里会打印访问地址，手动复制到浏览器即可。

**下载按钮和直接点文件名有什么区别？**

直接点文件名由浏览器决定“预览还是下载”；右侧“下载”按钮强制使用 `Content-Disposition: attachment`，一定会下载。

**只能浏览和下载吗？**

是的，服务是只读的，没有上传、删除、重命名功能。

## 实现简述

`open_in_http.py` 基于标准库 `http.server.ThreadingHTTPServer` + `SimpleHTTPRequestHandler`：

- 重写 `list_directory()` 生成中文目录页（目录优先、大小、修改时间、面包屑、筛选框）；
- 表头排序在浏览器端完成：行上带原始文件名/类型/字节数/时间戳，点击表头即时重排并保存到 `localStorage`，不重新请求页面；
- 左侧文件树只列文件夹，按需通过 `?tree=1&path=...` 拉取子目录 JSON，避免一次扫描整棵目录树；
- 通过 `?download=1` 和 `Content-Disposition` 提供强制下载；
- 端口从 `--port` 开始依次尝试，被占用就顺延；
- 启动后延迟 0.4 秒再调用 `webbrowser.open()`，避免浏览器早于服务就绪；
- Windows 下关闭 `SO_REUSEADDR`，防止第二个实例静默抢占同一端口。

## 致谢

于 DeepSeek Harness 使用 DeepSeek-V4.1-Flash 开发。
