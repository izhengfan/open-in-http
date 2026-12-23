# Open in http

> **English reader?** Jump to the [English README](#english) at the end of this page.

在 Windows 资源管理器右键菜单中打开文件夹，用 Python 自带的 HTTP 服务在浏览器里浏览目录、排序和下载文件。也可以显式开启上传。

- 只用 Python 标准库，没有第三方依赖。
- 左侧文件夹树可以逐级展开、点击跳转，也可以一键收起。
- 目录页可以按名称、类型、大小、修改时间排序（文件夹始终在前）。
- **Open in http** 和 **open in http shared** 分别提供本机和局域网只读访问。**Open in http shared + upload** 提供局域网访问和口令保护的上传。
- 自动跟随系统语言：中文系统显示中文界面与控制台提示，其它语言系统显示英文。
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

表中四个位置都有 **Open in http**、**open in http shared** 和 **Open in http shared + upload** 三个菜单项。

Windows 11：如果第一层菜单里没有，点 **显示更多选项**，或按 `Shift + F10`。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `open_in_http.py` | HTTP 服务本体，提供目录列表、排序、下载、可选上传和自动打开浏览器 |
| `install.cmd` | 安装入口（双击即可，内部调用 `install.ps1`） |
| `install.ps1` | 查找 Python 并为当前用户安装三个右键菜单 |
| `uninstall.cmd` | 卸载入口（双击即可） |
| `uninstall.ps1` | 删除三个右键菜单的注册表项 |

## 安装

要求：Windows + Python 3.7 及以上。

1. 双击 **`install.cmd`**。
2. 脚本会自动在 `PATH`、`py` 启动器、Python 官方安装器注册表、常见安装目录里寻找可用的 `python.exe`。
3. 看到“安装完成”后即可使用三个菜单入口。安装只写入 `HKCU`，无需管理员权限。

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

在资源管理器里对文件夹（或文件夹空白处/驱动器/桌面）点右键，选择 **Open in http**；需要局域网共享时选 **open in http shared**（见下文）。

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

### 分享给局域网：open in http shared

右键选 **open in http shared**，打开的页面和普通入口完全一样，区别是服务绑定在 `0.0.0.0`，同一局域网内的其他设备也能访问。

控制台里 `地址` 的下面会多出一行 `共享地址`：

```text
============================================================
  Open in http
  文件夹: D:\some\folder
  地址:   http://127.0.0.1:8000/
  共享地址: http://192.168.1.10:8000/
------------------------------------------------------------
  浏览器会自动打开；关闭本窗口即可停止服务。
  按 Ctrl+C 也可以停止。
============================================================
```

- 把 `共享地址` 复制给同一局域网内的人，对方在浏览器里粘贴就能访问。

> 共享模式没有登录验证，同一网络里的人都能浏览和下载这几个目录，请只在可信网络里使用；不分享时关闭控制台窗口即可停止服务。

### 上传文件

选择 **Open in http shared + upload**，将控制台显示的共享地址在电脑或手机浏览器中打开。仅在本机使用时，可以运行：

```bat
python open_in_http.py "D:\shared" --upload
```

在浏览器中进入目标目录，点击 **上传文件** 并选择一个或多个文件，也可将文件拖到页面。首次上传时输入控制台显示的上传口令。文件会依次传输，每个文件都显示进度和速度，可取消当前传输。批次结束后目录会自动刷新，失败原因会留在页面。

单个文件上限为 10 GiB，支持空文件。重名文件会被拒绝。上传模式始终显示目录页，HTML、SVG 等主动内容会作为附件下载。口令每次启动时重新生成，刷新页面后需重新输入。

> 浏览和下载无需口令，成功上传的文件也可被其他访问者下载。HTTP 明文传输口令和文件，请仅在可信网络临时使用，结束后关闭控制台。

## 端口与局域网

默认端口是 `8000`，如果被占用会自动顺延（8001、8002……），无需手动处理。

也可以直接在命令行运行，便于自定义：

```bat
python open_in_http.py "D:\some\folder" --port 9000
python open_in_http.py "D:\some\folder" --host 0.0.0.0
```

- `--host 0.0.0.0`：允许同一局域网内的其他设备访问 `http://本机IP:端口/`，效果等同右键菜单里的 **open in http shared**。首次运行时 Windows 防火墙可能会询问，请按需放行。
- 环境变量 `OPEN_IN_HTTP_PORT`、`OPEN_IN_HTTP_HOST` 也可以设置默认值。
- `--no-browser`：只启动服务，不自动开浏览器。

> 安全提示：服务没有登录验证。默认的 `127.0.0.1` 只有本机能访问；**open in http shared** 和 `--host 0.0.0.0` 会让同一网络里的其他人也能访问，除非你清楚风险，不要长期暴露在不可信网络中。

## 卸载

双击 **`uninstall.cmd`**，或运行：

```bat
powershell -NoProfile -ExecutionPolicy Bypass -File uninstall.ps1
```

它会删除当前用户的以下 12 个注册表项：

```text
HKCU\Software\Classes\Directory\shell\OpenInHttp
HKCU\Software\Classes\Directory\Background\shell\OpenInHttp
HKCU\Software\Classes\Drive\shell\OpenInHttp
HKCU\Software\Classes\DesktopBackground\Shell\OpenInHttp
HKCU\Software\Classes\Directory\shell\OpenInHttpShared
HKCU\Software\Classes\Directory\Background\shell\OpenInHttpShared
HKCU\Software\Classes\Drive\shell\OpenInHttpShared
HKCU\Software\Classes\DesktopBackground\Shell\OpenInHttpShared
HKCU\Software\Classes\Directory\shell\OpenInHttpSharedUpload
HKCU\Software\Classes\Directory\Background\shell\OpenInHttpSharedUpload
HKCU\Software\Classes\Drive\shell\OpenInHttpSharedUpload
HKCU\Software\Classes\DesktopBackground\Shell\OpenInHttpSharedUpload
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

**共享地址别人打不开 / 手机连不上**

先确认两台设备在同一个局域网。如果第一次启动时防火墙弹窗点了“取消”，需要到 Windows 防火墙设置里允许 Python。多网卡或 VPN 场景下自动检测的地址可能不对，用 `ipconfig` 确认局域网 IPv4，端口和 `地址` 行保持一致。

**下载按钮和直接点文件名有什么区别？**

直接点文件名由浏览器决定“预览还是下载”；右侧“下载”按钮强制使用 `Content-Disposition: attachment`，一定会下载。

**只能浏览和下载吗？**

**Open in http** 和 **open in http shared** 都是只读入口。选择 **Open in http shared + upload** 或加上 `--upload` 可以上传文件。

## 实现简述

`open_in_http.py` 基于标准库 `http.server.ThreadingHTTPServer` + `SimpleHTTPRequestHandler`：

- 重写 `list_directory()` 生成目录页（按系统语言自动输出中文或英文，包含目录优先、大小、修改时间、面包屑、筛选框）；
- 表头排序在浏览器端完成：行上带原始文件名/类型/字节数/时间戳，点击表头即时重排并保存到 `localStorage`，不重新请求页面；
- 左侧文件树只列文件夹，按需通过 `?tree=1&path=...` 拉取子目录 JSON，避免一次扫描整棵目录树；
- 通过 `?download=1` 和 `Content-Disposition` 提供强制下载；
- 端口从 `--port` 开始依次尝试，被占用就顺延；
- `0.0.0.0` 模式下用一次 UDP 路由探测取出本机局域网 IPv4，打印可直接分享的 `共享地址`（探测失败就不打这一行）；
- 启动后延迟 0.4 秒再调用 `webbrowser.open()`，避免浏览器早于服务就绪；
- Windows 下关闭 `SO_REUSEADDR`，防止第二个实例静默抢占同一端口。

## 致谢

于 DeepSeek Harness 使用 DeepSeek-V4.1-Flash 开发。

---

## English

### Open in http

Open a folder from the Windows Explorer context menu to browse, sort and download files using Python's built-in HTTP server. Enable uploads when you need to receive files.

- Standard library only — no third-party dependencies.
- A folder tree in the left sidebar that expands level by level, jumps on click and collapses with a single button.
- Directory pages sortable by name, type, size and modified time (folders always come first).
- **Open in http** and **open in http shared** provide local and LAN read-only access, respectively. **Open in http shared + upload** enables LAN access and token-protected uploads.
- Automatic language detection: uses Chinese on Chinese systems and English on all other systems.
- The console window is the server: **closing it stops the service**.
- Uninstall by deleting registry keys; no system files are touched.

![right-click menu](screenshot/right-click.png)

![result](screenshot/result.png)

### Where the menu appears

| Right-click target | Opens |
| --- | --- |
| Empty space inside a folder | That folder |
| A folder | That folder |
| A drive | The drive's root |
| Empty desktop | The Desktop folder |

**Open in http**, **open in http shared**, and **Open in http shared + upload** appear in all four places.

Windows 11: if the entry is not in the first-level menu, click **Show more options** or press `Shift + F10`.

### Files

| File | Purpose |
| --- | --- |
| `open_in_http.py` | HTTP server with directory listing, sorting, downloads, optional uploads and automatic browser launch |
| `install.cmd` | Install entry point (double-click; calls `install.ps1`) |
| `install.ps1` | Finds Python and installs the three context-menu entries for the current user |
| `uninstall.cmd` | Uninstall entry point (double-click) |
| `uninstall.ps1` | Removes the registry keys for all three context-menu entries |

### Install

Requires Windows and Python 3.7+.

1. Double-click **`install.cmd`**.
2. The script looks for a usable `python.exe` on `PATH`, through the `py` launcher, in the official installer's registry keys and in common installation folders.
3. When the script reports completion, all three entries are ready. The installer writes to `HKCU` and needs no administrator rights.

If Python cannot be found automatically, or you want to pin a specific interpreter:

```bat
install.cmd -PythonPath "C:\path\to\python.exe"
```

Preview only, without writing to the registry:

```bat
install.cmd -DryRun
```

> If the menu entry stops working after moving or upgrading Python, run `install.cmd` again to refresh the stored path.

### Usage

Right-click a folder (or empty space in a folder, a drive, or the desktop) in Explorer and choose **Open in http** — or **open in http shared** to share it on the LAN (see below).

A console window opens and shows something like:

```text
============================================================
  Open in http
  Folder: D:\some\folder
  URL:    http://127.0.0.1:8000/
------------------------------------------------------------
  The browser will open automatically; close this window to stop.
  You can also press Ctrl+C to stop.
============================================================
```

The browser opens that address automatically:

- Click a folder to go one level deeper;
- The **folder tree** on the left lists folders only (files stay in the table on the right); it expands subfolders, jumps on click, auto-expands and highlights the current directory, and the "☰ Folder Tree" button at the top collapses or expands the sidebar;
- Click a file name to view it straight in the browser (images, PDFs, text, ...);
- Click **Download** on the right of a row to download it as an attachment;
- Click the **Name / Type / Size / Modified** headers to sort, click again to flip the order; folders always come before files, the choice is remembered by the browser, and type groups by extension (TXT, PDF, JPG, ...);
- The filter box at the top narrows the current directory; press `/` to focus it and `Esc` to clear it. Filtering survives sorting.

**Close that console window and the server stops.**

### Share on the LAN: open in http shared

Choosing **open in http shared** opens exactly the same page, but the server binds to `0.0.0.0` so other devices on the same LAN can reach it too.

The console then prints an extra `Shared URL` line under `URL`:

```text
============================================================
  Open in http
  Folder: D:\some\folder
  URL:    http://127.0.0.1:8000/
  Shared URL: http://192.168.1.10:8000/
------------------------------------------------------------
  The browser will open automatically; close this window to stop.
  You can also press Ctrl+C to stop.
============================================================
```

- Copy the `Shared URL` line to anyone on the same LAN; they paste it into a browser. You can also open it on a phone or tablet.

> Shared mode has no authentication: anyone on the network can browse and download these folders, so use it on trusted networks only. Close the console window to stop sharing.

### Upload files

Choose **Open in http shared + upload** and open the shared URL shown in the console on your computer or phone. For local access, run:

```bat
python open_in_http.py "D:\shared" --upload
```

Navigate to the destination folder. Click **Upload Files** to select one or more files, or drop files onto the page. Enter the upload token shown in the console when prompted. Files upload one at a time with a progress bar and speed for each transfer. You can cancel the current transfer. The directory refreshes after the batch and any errors stay visible.

Each file can be up to 10 GiB, including empty files. Duplicate names are rejected. Upload mode always shows directory listings and serves active content such as HTML and SVG as attachments. The token changes at each server start and must be reentered after a page reload.

> All visitors can browse and download, including newly uploaded files. HTTP sends the token and files in plaintext. Use temporarily on a trusted network and close the console when finished.

### Port and LAN access

The default port is `8000`; if it is taken, the server tries 8001, 8002, ... automatically — no manual handling needed.

You can also launch it from a terminal for more control:

```bat
python open_in_http.py "D:\some\folder" --port 9000
python open_in_http.py "D:\some\folder" --host 0.0.0.0
```

- `--host 0.0.0.0` lets other devices on the same LAN reach `http://<this-pc-ip>:<port>/` — the same as the **open in http shared** menu entry. Windows Firewall may ask for permission on first run; allow it as needed.
- The `OPEN_IN_HTTP_PORT` and `OPEN_IN_HTTP_HOST` environment variables set defaults.
- `--no-browser` starts the server without opening a browser.

> Security: the server has no authentication. The default `127.0.0.1` is reachable from this machine only; **open in http shared** and `--host 0.0.0.0` expose it to everyone on your network, so do not leave that exposed on an untrusted network unless you understand the risk.

### Uninstall

Double-click **`uninstall.cmd`**, or run:

```bat
powershell -NoProfile -ExecutionPolicy Bypass -File uninstall.ps1
```

It removes the following 12 registry keys for the current user:

```text
HKCU\Software\Classes\Directory\shell\OpenInHttp
HKCU\Software\Classes\Directory\Background\shell\OpenInHttp
HKCU\Software\Classes\Drive\shell\OpenInHttp
HKCU\Software\Classes\DesktopBackground\Shell\OpenInHttp
HKCU\Software\Classes\Directory\shell\OpenInHttpShared
HKCU\Software\Classes\Directory\Background\shell\OpenInHttpShared
HKCU\Software\Classes\Drive\shell\OpenInHttpShared
HKCU\Software\Classes\DesktopBackground\Shell\OpenInHttpShared
HKCU\Software\Classes\Directory\shell\OpenInHttpSharedUpload
HKCU\Software\Classes\Directory\Background\shell\OpenInHttpSharedUpload
HKCU\Software\Classes\Drive\shell\OpenInHttpSharedUpload
HKCU\Software\Classes\DesktopBackground\Shell\OpenInHttpSharedUpload
```

### FAQ

**The menu entry does nothing / the window flashes and disappears**

Run it once by hand in `cmd` to see the actual error:

```bat
python open_in_http.py .
```

The most common cause is Python being moved or uninstalled after installation; run `install.cmd` again.

**Not in the Windows 11 first-level menu**

Windows 11 tucks legacy registry menus under **Show more options**; click it or press `Shift + F10`. This project does not use the signed MSIX/IExplorerCommand approach, so it cannot appear in the first level.

**The browser did not open**

The console prints the address; copy it into the browser manually.

**The shared address does not open / other devices cannot connect**

Make sure both devices are on the same LAN. If you dismissed the Windows Firewall prompt on first run, allow Python in the firewall settings. With multiple adapters or a VPN the detected address may be wrong; check `ipconfig` for the LAN IPv4 address and use the same port as the `URL` line.

**What is the difference between Download and clicking the file name?**

Clicking the file name lets the browser decide whether to preview or download; the **Download** button forces `Content-Disposition: attachment`, so it always downloads.

**Can it do anything besides browsing and downloading?**

**Open in http** and **open in http shared** are read-only. To upload files, choose **Open in http shared + upload** or start the server with `--upload`.

### Implementation notes

`open_in_http.py` builds on the standard library's `http.server.ThreadingHTTPServer` + `SimpleHTTPRequestHandler`:

- overrides `list_directory()` to render the directory page (Chinese on Chinese OSes, English otherwise; folders first, sizes, modified times, breadcrumbs, filter box);
- header sorting happens in the browser: each row carries the raw file name / type / byte size / timestamp, so clicking a header reorders instantly and stores the choice in `localStorage` without reloading the page;
- the left tree lists folders only and fetches children as JSON on demand via `?tree=1&path=...`, so the whole tree is never scanned at once;
- forced downloads come from `?download=1` and `Content-Disposition`;
- the port is tried from `--port` upward, skipping occupied ones;
- in `0.0.0.0` mode a one-shot UDP route probe finds the LAN IPv4 address for the copyable `Shared URL` line (omitted when detection fails);
- the browser is opened 0.4 s after startup so it does not race the server;
- `SO_REUSEADDR` is disabled on Windows so a second instance cannot silently grab the same port.

### Credits

Built with DeepSeek-V4.1-Flash in DeepSeek Harness.
