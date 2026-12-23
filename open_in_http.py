#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Open a folder in the default browser through a small local HTTP server.

Typical use (this is what the Explorer context menu does):

    python open_in_http.py "D:\\some\\folder"

The console window is the server itself: closing that window stops the
server.  The page lets you browse the folder and download any file.
"""

from __future__ import annotations

import argparse
import errno
import html
import json
import locale
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
import zipfile
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

APP_NAME = "Open in http"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
PORT_ATTEMPTS = 50
UPLOAD_LIMIT = 10 * 1024 ** 3
UPLOAD_CHUNK_SIZE = 64 * 1024
UPLOAD_TIMEOUT = 30
UPLOAD_TEMP_NAME = re.compile(r"[0-9a-f]{8}\.oih", re.IGNORECASE | re.ASCII)
WINDOWS_DEVICE_NAME = re.compile(
    r"CON|PRN|AUX|NUL|CLOCK\$|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.IGNORECASE
)
INLINE_UPLOAD_MODE_TYPES = {
    "text/plain", "application/pdf", "image/png", "image/jpeg",
    "image/gif", "image/webp", "image/avif", "image/bmp", "image/x-icon",
}


def _locale_base(raw: str) -> str:
    """Return the normalized locale prefix before any '.' or '@'."""
    return raw.split(".", 1)[0].split("@", 1)[0].strip().lower()


def _detect_language() -> str:
    """Return 'zh' when the OS UI language is Chinese, otherwise 'en'."""
    if os.name == "nt":
        try:
            import ctypes

            get_ui_lang = ctypes.windll.kernel32.GetUserDefaultUILanguage
            get_ui_lang.restype = ctypes.c_uint16
            lang_id = get_ui_lang()
            if lang_id:
                return "zh" if (lang_id & 0x3FF) == 0x04 else "en"
        except Exception:
            pass

    effective = ""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(var, "").strip()
        if val:
            effective = val
            break

    if effective:
        base = _locale_base(effective)
        if not base or base in ("c", "posix"):
            return "en"
        for segment in os.environ.get("LANGUAGE", "").split(":"):
            seg_base = _locale_base(segment)
            if not seg_base:
                continue
            if seg_base in ("c", "posix"):
                return "en"
            return "zh" if seg_base.startswith("zh") else "en"
        return "zh" if base.startswith("zh") else "en"

    try:
        loc = locale.getlocale()[0]
    except Exception:
        loc = None
    if loc and (loc.lower().startswith("zh") or "chinese" in loc.lower()):
        return "zh"
    return "en"


TRANSLATIONS = {
    "zh": {
        "html_lang": "zh-CN",
        "zip_current_title": "把当前目录打包为 zip 下载",
        "zip_current_label": "下载当前目录 ZIP",
        "tree_toggle_title": "显示或隐藏左侧文件树",
        "tree_toggle_label": "☰ 文件树",
        "filter_placeholder": "筛选当前目录…",
        "toolbar_hint": "按 / 聚焦 · Esc 清空 · 点击表头排序",
        "sidebar_head": "文件夹",
        "tree_aria_label": "文件夹树",
        "sort_title": "点击切换排序",
        "col_name": "名称",
        "col_type": "类型",
        "col_size": "大小",
        "col_mtime": "修改时间",
        "col_dl": "下载",
        "parent_dir": "上一级",
        "zip_btn_title": "打包下载为 zip",
        "type_folder": "文件夹",
        "dl_btn_title": "下载",
        "dl_btn_label": "下载",
        "type_ext_file": "{ext} 文件",
        "type_file": "文件",
        "empty_folder": "此文件夹为空",
        "footer_one": "共 {count} 个项目 · 关闭服务器窗口即可停止服务",
        "footer_many": "共 {count} 个项目 · 关闭服务器窗口即可停止服务",
        "js_hide_tree": "隐藏文件树",
        "js_show_tree": "显示文件树",
        "js_expand_dir": "展开子文件夹",
        "js_collapse_dir": "折叠子文件夹",
        "js_loading": "加载中…",
        "js_no_subdirs": "（无子文件夹）",
        "js_load_failed": "加载失败",
        "browser_open_failed": "未能自动打开浏览器，请手动访问：{url}",
        "err_prefix": "[错误]",
        "press_enter_exit": "按回车键退出…",
        "cli_desc": "用本地 HTTP 服务在浏览器里浏览和下载文件夹内容。",
        "cli_folder_help": "要打开的文件夹（默认：当前目录）",
        "cli_host_help": "监听地址，默认 127.0.0.1；设为 0.0.0.0 可供局域网访问",
        "cli_port_help": "监听端口，默认 8000；被占用时会自动顺延",
        "cli_no_browser_help": "不自动打开浏览器",
        "cli_upload_help": "启用口令保护的上传（单文件上限 10 GiB）",
        "banner_upload_token": "  上传口令: {token}",
        "banner_upload_warning": "  HTTP 明文传输口令和文件，请仅在可信网络临时使用。",
        "upload_label": "上传文件",
        "upload_hint": "可选择多个文件，或将文件拖到页面。",
        "upload_token_label": "输入控制台显示的上传口令",
        "upload_start": "开始上传",
        "upload_cancel": "取消",
        "upload_messages": {
            "waiting": "等待上传",
            "sending": "正在上传",
            "saving": "等待服务器确认",
            "cancelled": "已取消",
            "done": "上传完成",
            "network": "连接中断或请求失败",
            "refresh": "目录刷新失败，请手动刷新页面。",
            "files_only": "请选择文件。暂不支持上传文件夹。",
            "invalid_request": "上传请求无效",
            "invalid_path": "目标路径无效",
            "invalid_name": "文件名无效",
            "upload_disabled": "服务器未启用上传",
            "invalid_token": "口令无效，请核对控制台后重试",
            "directory_not_found": "目标目录不存在",
            "file_exists": "已有同名文件",
            "length_required": "请求缺少文件长度",
            "file_too_large": "文件超过 10 GiB",
            "insufficient_space": "磁盘空间不足",
            "upload_interrupted": "文件传输中断",
            "write_failed": "无法保存文件",
        },
        "err_port_range": "端口必须在 0-65535 之间",
        "err_folder_missing": "文件夹不存在或不可访问：{folder}",
        "err_server_start": "无法启动 HTTP 服务（{host}:{port}）：{exc}",
        "banner_folder": "  文件夹: {folder}",
        "banner_url": "  地址:   {url}",
        "banner_shared_url": "  共享地址: {shared_url}",
        "banner_hint_1": "  浏览器会自动打开；关闭本窗口即可停止服务。",
        "banner_hint_2": "  按 Ctrl+C 也可以停止。",
        "stopping_server": "\n正在停止服务…",
    },
    "en": {
        "html_lang": "en",
        "zip_current_title": "Download current folder as a ZIP archive",
        "zip_current_label": "Download Folder ZIP",
        "tree_toggle_title": "Show or hide the folder tree sidebar",
        "tree_toggle_label": "☰ Folder Tree",
        "filter_placeholder": "Filter current folder…",
        "toolbar_hint": "Press / to focus · Esc to clear · Click headers to sort",
        "sidebar_head": "Folders",
        "tree_aria_label": "Folder tree",
        "sort_title": "Click to sort",
        "col_name": "Name",
        "col_type": "Type",
        "col_size": "Size",
        "col_mtime": "Modified",
        "col_dl": "Download",
        "parent_dir": "Parent directory",
        "zip_btn_title": "Download as ZIP",
        "type_folder": "Folder",
        "dl_btn_title": "Download",
        "dl_btn_label": "Download",
        "type_ext_file": "{ext} file",
        "type_file": "File",
        "empty_folder": "This folder is empty",
        "footer_one": "{count} item · Close the server window to stop",
        "footer_many": "{count} items · Close the server window to stop",
        "js_hide_tree": "Hide folder tree",
        "js_show_tree": "Show folder tree",
        "js_expand_dir": "Expand subfolder",
        "js_collapse_dir": "Collapse subfolder",
        "js_loading": "Loading…",
        "js_no_subdirs": "(No subfolders)",
        "js_load_failed": "Failed to load",
        "browser_open_failed": "Could not open browser automatically. Open manually: {url}",
        "err_prefix": "[Error]",
        "press_enter_exit": "Press Enter to exit…",
        "cli_desc": "Browse and download a folder in your browser via a local HTTP server.",
        "cli_folder_help": "Folder to serve (default: current directory)",
        "cli_host_help": "Host to bind (default: 127.0.0.1; use 0.0.0.0 for LAN access)",
        "cli_port_help": "Port to listen on (default: 8000; increments automatically if busy)",
        "cli_no_browser_help": "Do not open the browser automatically",
        "cli_upload_help": "Enable token-protected uploads (10 GiB per file)",
        "banner_upload_token": "  Upload token: {token}",
        "banner_upload_warning": "  HTTP sends the token and files in plaintext. Use temporarily on trusted networks only.",
        "upload_label": "Upload Files",
        "upload_hint": "Select multiple files or drop files onto the page.",
        "upload_token_label": "Enter the upload token shown in the console",
        "upload_start": "Start Upload",
        "upload_cancel": "Cancel",
        "upload_messages": {
            "waiting": "Waiting to upload",
            "sending": "Uploading",
            "saving": "Waiting for the server",
            "cancelled": "Cancelled",
            "done": "Uploaded",
            "network": "Connection lost or request failed",
            "refresh": "Could not refresh the directory. Reload the page to try again.",
            "files_only": "Select files. Folder uploads are unavailable.",
            "invalid_request": "Invalid upload request",
            "invalid_path": "Invalid destination path",
            "invalid_name": "Invalid file name",
            "upload_disabled": "Uploads are disabled",
            "invalid_token": "Invalid token. Check the console and try again",
            "directory_not_found": "Destination directory does not exist",
            "file_exists": "A file with that name already exists",
            "length_required": "Request is missing the file size",
            "file_too_large": "File exceeds 10 GiB",
            "insufficient_space": "Not enough disk space",
            "upload_interrupted": "File transfer interrupted",
            "write_failed": "Could not save the file",
        },
        "err_port_range": "Port must be between 0 and 65535",
        "err_folder_missing": "Folder does not exist or is not accessible: {folder}",
        "err_server_start": "Failed to start HTTP server ({host}:{port}): {exc}",
        "banner_folder": "  Folder: {folder}",
        "banner_url": "  URL:    {url}",
        "banner_shared_url": "  Shared URL: {shared_url}",
        "banner_hint_1": "  The browser will open automatically; close this window to stop.",
        "banner_hint_2": "  You can also press Ctrl+C to stop.",
        "stopping_server": "\nStopping server…",
    },
}

LANG = _detect_language()
TEXT = TRANSLATIONS[LANG]

# ZIP speed trade-off: compress small, compressible files at the fastest
# deflate level; store large files and already-compressed formats as-is.
ZIP_STORE_THRESHOLD = 8 * 1024 * 1024
ZIP_STORE_EXTENSIONS = frozenset(
    {
        ".7z", ".aac", ".apk", ".avi", ".avif", ".bz2", ".cab", ".docx",
        ".epub", ".flac", ".gif", ".gz", ".heic", ".iso", ".jar", ".jpeg",
        ".jpg", ".lz4", ".m4a", ".m4v", ".mkv", ".mov", ".mp3", ".mp4",
        ".msi", ".ogg", ".opus", ".pdf", ".png", ".pptx", ".rar", ".tif",
        ".tiff", ".webm", ".webp", ".wmv", ".woff", ".woff2", ".xlsx", ".xz",
        ".zip", ".zst",
    }
)

STYLE = """
:root {
  color-scheme: light dark;
  --bg: #f4f6f9;
  --panel: #ffffff;
  --text: #1f2328;
  --muted: #667085;
  --line: #e4e7ec;
  --accent: #2563eb;
  --hover: #f0f5ff;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0f1218;
    --panel: #161b22;
    --text: #e6edf3;
    --muted: #8b949e;
    --line: #262d38;
    --accent: #58a6ff;
    --hover: #1a2230;
  }
}
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  background: var(--bg);
  color: var(--text);
  font: 14px/1.5 "Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", system-ui, sans-serif;
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}
header { padding: 24px 32px 8px; }
.header-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.zip-current { flex: none; margin-top: 2px; }
.header-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.upload-panel {
  margin: 0 0 12px;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel);
  overflow-wrap: anywhere;
}
.upload-panel form:not([hidden]) {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.upload-panel input { font: inherit; max-width: 100%; }
.upload-panel ul { padding-inline-start: 22px; margin: 8px 0 0; }
.upload-panel progress { width: min(240px, 100%); }
body.upload-drag main {
  outline: 2px dashed var(--accent);
  outline-offset: 4px;
}
.crumbs { font-size: 16px; font-weight: 600; overflow-wrap: anywhere; }
.crumbs a { color: var(--accent); text-decoration: none; }
.crumbs a:hover { text-decoration: underline; }
.crumbs .sep { color: var(--muted); margin: 0 6px; font-weight: 400; }
.meta { color: var(--muted); font-size: 12px; margin-top: 6px; overflow-wrap: anywhere; }
.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 32px 16px;
  flex-wrap: wrap;
}
#filter {
  width: min(420px, 100%);
  padding: 8px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel);
  color: var(--text);
  font: inherit;
  outline: none;
}
#filter:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(37, 99, 235, .18); }
.hint { color: var(--muted); font-size: 12px; }
.tree-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel);
  color: var(--text);
  font: inherit;
  cursor: pointer;
  white-space: nowrap;
}
.tree-toggle-btn:hover { border-color: var(--accent); color: var(--accent); }
.tree-toggle-btn.is-active { background: var(--hover); }
.layout {
  display: flex;
  align-items: flex-start;
  gap: 20px;
  flex: 1;
  min-height: 0;
  padding: 0 32px 24px;
}
main { flex: 1; min-width: 0; }
.sidebar {
  flex: 0 0 250px;
  position: sticky;
  top: 16px;
  max-height: calc(100vh - 32px);
  overflow: auto;
  padding: 8px 6px 10px;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 12px;
}
.sidebar-head {
  padding: 4px 8px 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
}
.tree { font-size: 13px; }
.tree-row {
  display: flex;
  align-items: center;
  min-width: 0;
  border-radius: 6px;
}
.tree-row:hover { background: var(--hover); }
.tree-toggle {
  flex: 0 0 18px;
  width: 18px;
  height: 26px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--muted);
  font-size: 11px;
  line-height: 1;
  cursor: pointer;
  transition: transform .12s ease;
}
.tree-node.expanded > .tree-row .tree-toggle { transform: rotate(90deg); }
.tree-node.leaf .tree-toggle { visibility: hidden; }
.tree-label {
  flex: 1;
  min-width: 0;
  padding: 4px 6px 4px 0;
  color: var(--text);
  text-decoration: none;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tree-label:hover { color: var(--accent); }
.tree-node.active > .tree-row { background: var(--hover); }
.tree-node.active > .tree-row .tree-label { color: var(--accent); font-weight: 600; }
.tree-children {
  margin-left: 12px;
  padding-left: 4px;
  border-left: 1px solid var(--line);
}
.tree-note { padding: 4px 6px 4px 20px; color: var(--muted); font-size: 12px; }
.tree-note.error { color: #dc2626; }
.tree-label:focus-visible, .tree-toggle:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: -2px;
  border-radius: 4px;
}
.layout.tree-hidden .sidebar { display: none; }
table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 12px;
  overflow: hidden;
}
thead th {
  background: var(--panel);
  text-align: left;
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
  padding: 0;
  border-bottom: 1px solid var(--line);
}
thead th.dl { padding: 10px 16px; text-align: center; }
th .sort {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  margin: 0;
  padding: 10px 16px;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  font-weight: inherit;
  text-align: left;
  cursor: pointer;
}
th.size .sort { justify-content: flex-end; text-align: right; }
th .sort:hover { color: var(--accent); }
th .sort:focus-visible { outline: 2px solid var(--accent); outline-offset: -3px; border-radius: 6px; }
th .arrow { font-size: 9px; line-height: 1; color: var(--muted); }
th[aria-sort="ascending"] .arrow::after { content: "▲"; }
th[aria-sort="descending"] .arrow::after { content: "▼"; }
th[aria-sort="ascending"], th[aria-sort="descending"] { color: var(--text); }
tbody td { padding: 9px 16px; border-bottom: 1px solid var(--line); vertical-align: middle; }
tbody tr:last-child td { border-bottom: none; }
tbody tr:hover { background: var(--hover); }
td.size, th.size {
  width: 110px;
  text-align: right;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
  color: var(--muted);
}
td.type, th.type {
  width: 120px;
  white-space: nowrap;
  color: var(--muted);
}
td.mtime, th.mtime {
  width: 160px;
  white-space: nowrap;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
td.dl, th.dl { width: 88px; text-align: center; white-space: nowrap; }
td.name { overflow-wrap: anywhere; }
td.name .ico { display: inline-block; width: 24px; color: var(--muted); }
td.name a { color: var(--text); text-decoration: none; }
td.name a:hover { color: var(--accent); text-decoration: underline; }
.btn {
  display: inline-block;
  padding: 2px 10px;
  border: 1px solid var(--line);
  border-radius: 999px;
  font-size: 12px;
  color: var(--accent);
  text-decoration: none;
  white-space: nowrap;
}
.btn:hover { border-color: var(--accent); background: var(--hover); }
tr.parent td.name a { color: var(--muted); }
tr.parent:hover td.name a { color: var(--accent); }
.empty { padding: 32px; text-align: center; color: var(--muted); }
[hidden] { display: none !important; }
footer { padding: 0 32px 24px; color: var(--muted); font-size: 12px; }
@media (max-width: 820px) {
  .layout { padding-left: 16px; padding-right: 16px; }
  .layout:not(.tree-open) .sidebar { display: none; }
  .layout.tree-open { flex-direction: column; }
  .layout.tree-open .sidebar {
    position: static;
    flex: none;
    width: 100%;
    max-height: 45vh;
  }
}
@media (max-width: 640px) {
  header, .toolbar, footer { padding-left: 16px; padding-right: 16px; }
  td.mtime, th.mtime { display: none; }
  td.type, th.type { display: none; }
  td.size, th.size { width: 80px; }
}
"""

PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="__HTML_LANG__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:,">
<title>__TITLE__</title>
<style>
__STYLE__
</style>
</head>
<body>
<header>
  <div class="header-row">
    <div class="crumbs">__CRUMBS__</div>
    <div class="header-actions">
      <a class="btn zip-current" href="__CURRENT_ZIP__" title="__ZIP_CURRENT_TITLE__">__ZIP_CURRENT_LABEL__</a>
      __UPLOAD_BUTTON__
    </div>
  </div>
  <div class="meta">__META__</div>
</header>
<div class="toolbar">
  <button id="tree-toggle" class="tree-toggle-btn" type="button" aria-expanded="true" title="__TREE_TOGGLE_TITLE__">__TREE_TOGGLE_LABEL__</button>
  <input id="filter" type="search" placeholder="__FILTER_PLACEHOLDER__" autocomplete="off" spellcheck="false">
  <span class="hint">__TOOLBAR_HINT__</span>
</div>
<div class="layout" id="layout">
<aside class="sidebar" id="sidebar" data-root-label="__ROOT_LABEL__" data-current-path="__CURRENT_PATH__">
  <div class="sidebar-head">__SIDEBAR_HEAD__</div>
  <div class="tree" id="tree" role="tree" aria-label="__TREE_ARIA_LABEL__"></div>
</aside>
<main>
__UPLOAD_PANEL__
<table>
<thead>
<tr>
  <th class="name" data-sort="name" aria-sort="ascending"><button type="button" class="sort" title="__SORT_TITLE__">__COL_NAME__<span class="arrow" aria-hidden="true"></span></button></th>
  <th class="type" data-sort="type" aria-sort="none"><button type="button" class="sort" title="__SORT_TITLE__">__COL_TYPE__<span class="arrow" aria-hidden="true"></span></button></th>
  <th class="size" data-sort="size" aria-sort="none"><button type="button" class="sort" title="__SORT_TITLE__">__COL_SIZE__<span class="arrow" aria-hidden="true"></span></button></th>
  <th class="mtime" data-sort="mtime" aria-sort="none"><button type="button" class="sort" title="__SORT_TITLE__">__COL_MTIME__<span class="arrow" aria-hidden="true"></span></button></th>
  <th class="dl">__COL_DL__</th>
</tr>
</thead>
<tbody>
__ROWS__
</tbody>
</table>
</main>
</div>
<footer>__FOOTER__</footer>
<script>
(() => {
  const STORAGE_KEY = 'open-in-http.sort.v1';
  const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
  const tbody = document.querySelector('tbody');
  const input = document.getElementById('filter');
  const headers = Array.from(document.querySelectorAll('th[data-sort]'));
  const state = { key: 'name', dir: 'asc' };

  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
    const validKey = saved && headers.some((th) => th.dataset.sort === saved.key);
    if (validKey && (saved.dir === 'asc' || saved.dir === 'desc')) {
      state.key = saved.key;
      state.dir = saved.dir;
    }
  } catch (error) {
    /* localStorage 不可用时忽略 */
  }

  const number = (row, name) => Number(row.dataset[name] || 0);

  function compare(a, b) {
    const aDir = a.dataset.dir === '1';
    const bDir = b.dataset.dir === '1';
    if (aDir !== bDir) return aDir ? -1 : 1;

    let result = 0;
    if (state.key === 'name') {
      result = collator.compare(a.dataset.name || '', b.dataset.name || '');
    } else if (state.key === 'type') {
      result = collator.compare(a.dataset.type || '', b.dataset.type || '');
    } else if (state.key === 'size') {
      result = number(a, 'size') - number(b, 'size');
    } else {
      result = number(a, 'mtime') - number(b, 'mtime');
    }
    if (result === 0) {
      return collator.compare(a.dataset.name || '', b.dataset.name || '');
    }
    return state.dir === 'desc' ? -result : result;
  }

  function applySort() {
    const sorted = Array.from(tbody.querySelectorAll('tr[data-name]')).sort(compare);
    const fixedRows = tbody.querySelectorAll('tr:not([data-name])');
    const fragment = document.createDocumentFragment();
    for (const row of fixedRows) fragment.appendChild(row);
    for (const row of sorted) fragment.appendChild(row);
    tbody.appendChild(fragment);

    for (const th of headers) {
      if (th.dataset.sort === state.key) {
        th.setAttribute('aria-sort', state.dir === 'asc' ? 'ascending' : 'descending');
      } else {
        th.setAttribute('aria-sort', 'none');
      }
    }
  }

  function saveSort() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch (error) {
      /* 忽略隐私模式等写入失败 */
    }
  }

  for (const th of headers) {
    const button = th.querySelector('button.sort');
    if (!button) continue;
    button.addEventListener('click', () => {
      const key = th.dataset.sort;
      if (state.key === key) {
        state.dir = state.dir === 'asc' ? 'desc' : 'asc';
      } else {
        state.key = key;
        state.dir = 'asc';
      }
      applySort();
      saveSort();
    });
  }

  function applyFilter() {
    const q = input.value.trim().toLowerCase();
    for (const row of tbody.querySelectorAll('tr[data-name]')) {
      row.hidden = Boolean(q) && !(row.dataset.name || '').includes(q);
    }
  }

  input.addEventListener('input', applyFilter);
  document.addEventListener('keydown', (event) => {
    if (event.target instanceof Element && event.target.closest('#upload-panel')) return;
    if (event.key === '/' && document.activeElement !== input) {
      event.preventDefault();
      input.focus();
    } else if (event.key === 'Escape') {
      input.value = '';
      applyFilter();
    }
  });
  tbody.addEventListener('listing-refreshed', () => {
    applySort();
    applyFilter();
  });

  applySort();
})();
</script>
<script>
(() => {
  const I18N = __JS_I18N__;
  const layout = document.getElementById('layout');
  const sidebar = document.getElementById('sidebar');
  const tree = document.getElementById('tree');
  const treeToggle = document.getElementById('tree-toggle');
  const treeStorageKey = 'open-in-http.tree.v1';
  const rootLabel = sidebar.dataset.rootLabel || '/';
  const currentPath = (sidebar.dataset.currentPath || '').split('/').filter(Boolean).join('/');
  const nodesByPath = new Map();

  function setTreeVisible(visible, persist) {
    layout.classList.toggle('tree-hidden', !visible);
    layout.classList.toggle('tree-open', visible);
    treeToggle.classList.toggle('is-active', visible);
    treeToggle.setAttribute('aria-expanded', String(visible));
    treeToggle.setAttribute('aria-label', visible ? I18N.hideTree : I18N.showTree);
    if (persist) {
      try {
        localStorage.setItem(treeStorageKey, visible ? '1' : '0');
      } catch (error) {
        /* 忽略隐私模式等写入失败 */
      }
    }
  }

  let treeVisible;
  try {
    const saved = localStorage.getItem(treeStorageKey);
    treeVisible = saved === '1' ? true : saved === '0' ? false : window.matchMedia('(min-width: 821px)').matches;
  } catch (error) {
    treeVisible = window.matchMedia('(min-width: 821px)').matches;
  }
  setTreeVisible(treeVisible, false);
  treeToggle.addEventListener('click', () => {
    treeVisible = !treeVisible;
    setTreeVisible(treeVisible, true);
  });

  function makeNode(name, path, url) {
    const node = document.createElement('div');
    node.className = 'tree-node';
    node.dataset.path = path;
    node.setAttribute('role', 'treeitem');
    node.setAttribute('aria-expanded', 'false');

    const row = document.createElement('div');
    row.className = 'tree-row';

    const toggleButton = document.createElement('button');
    toggleButton.type = 'button';
    toggleButton.className = 'tree-toggle';
    toggleButton.textContent = '▸';
    toggleButton.setAttribute('aria-label', I18N.expandDir);
    toggleButton.addEventListener('click', (event) => {
      event.preventDefault();
      event.stopPropagation();
      toggleNode(node);
    });

    const label = document.createElement('a');
    label.className = 'tree-label';
    label.href = url;
    label.textContent = name;
    label.title = name;
    if (path === currentPath) {
      node.classList.add('active');
      label.setAttribute('aria-current', 'page');
    }

    const children = document.createElement('div');
    children.className = 'tree-children';
    children.setAttribute('role', 'group');
    children.hidden = true;

    row.append(toggleButton, label);
    node.append(row, children);
    nodesByPath.set(path, node);
    return node;
  }

  async function fetchDirectories(path) {
    const response = await fetch('/?tree=1&path=' + encodeURIComponent(path), { cache: 'no-store' });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    return response.json();
  }

  function ensureLoaded(node) {
    if (node.dataset.loaded === '1') return Promise.resolve();
    if (node._loadPromise) return node._loadPromise;

    const path = node.dataset.path;
    const children = node.querySelector('.tree-children');
    const loadingNote = document.createElement('div');
    loadingNote.className = 'tree-note';
    loadingNote.textContent = I18N.loading;
    children.replaceChildren(loadingNote);

    node._loadPromise = (async () => {
      try {
        const data = await fetchDirectories(path);
        loadingNote.remove();
        children.replaceChildren();
        if (!data.dirs.length) {
          node.classList.add('leaf');
          const emptyNote = document.createElement('div');
          emptyNote.className = 'tree-note';
          emptyNote.textContent = I18N.noSubdirs;
          children.appendChild(emptyNote);
        } else {
          for (const item of data.dirs) {
            children.appendChild(makeNode(item.name, item.path, item.url));
          }
        }
        node.dataset.loaded = '1';
      } catch (error) {
        loadingNote.remove();
        const errorNote = document.createElement('div');
        errorNote.className = 'tree-note error';
        errorNote.textContent = I18N.loadFailed;
        children.appendChild(errorNote);
      } finally {
        delete node._loadPromise;
      }
    })();

    return node._loadPromise;
  }

  function setExpanded(node, expanded) {
    node.classList.toggle('expanded', expanded);
    node.setAttribute('aria-expanded', String(expanded));
    const children = node.querySelector('.tree-children');
    if (children) children.hidden = !expanded;
    const toggleButton = node.querySelector('.tree-toggle');
    if (toggleButton) {
      toggleButton.setAttribute('aria-label', expanded ? I18N.collapseDir : I18N.expandDir);
    }
  }

  async function toggleNode(node) {
    const expanded = node.classList.contains('expanded');
    if (!expanded) await ensureLoaded(node);
    setExpanded(node, !expanded);
  }

  async function expandNode(node) {
    await ensureLoaded(node);
    setExpanded(node, true);
  }

  async function reveal(path) {
    let node = rootNode;
    let accumulated = '';
    for (const segment of path.split('/').filter(Boolean)) {
      await expandNode(node);
      accumulated = accumulated ? accumulated + '/' + segment : segment;
      const child = nodesByPath.get(accumulated);
      if (!child) return;
      node = child;
    }
    await expandNode(node);
    const active = nodesByPath.get(path);
    if (active) {
      requestAnimationFrame(() => active.scrollIntoView({ block: 'nearest' }));
    }
  }

  const rootNode = makeNode(rootLabel, '', '/');
  tree.appendChild(rootNode);
  reveal(currentPath).catch(() => {});
})();
</script>
__UPLOAD_SCRIPT__
</body>
</html>
"""

UPLOAD_BUTTON = """
<button class="btn zip-current" id="upload-button" type="button" title="__HINT__">__LABEL__</button>
<input id="upload-files" type="file" multiple hidden>
"""

UPLOAD_PANEL = """
<section class="upload-panel" id="upload-panel" aria-label="__LABEL__" hidden>
  <form id="upload-auth" autocomplete="off" hidden>
    <label for="upload-token">__TOKEN_LABEL__</label>
    <input id="upload-token" type="password" autocomplete="off" required>
    <button class="btn" type="submit">__START__</button>
    <button class="btn" id="upload-auth-cancel" type="button">__CANCEL__</button>
  </form>
  <div id="upload-progress" hidden>
    <progress id="upload-meter" max="100" aria-label="__LABEL__"></progress>
    <span id="upload-speed"></span>
    <button class="btn" id="upload-cancel" type="button">__CANCEL__</button>
  </div>
  <div id="upload-notice" role="status"></div>
  <ul id="upload-results" aria-live="polite"></ul>
</section>
"""

UPLOAD_SCRIPT = """
<script>
(() => {
  const messages = __MESSAGES__;
  const currentPath = document.getElementById('sidebar').dataset.currentPath;
  const picker = document.getElementById('upload-files');
  const panel = document.getElementById('upload-panel');
  const auth = document.getElementById('upload-auth');
  const tokenInput = document.getElementById('upload-token');
  const progress = document.getElementById('upload-progress');
  const meter = document.getElementById('upload-meter');
  const speed = document.getElementById('upload-speed');
  const notice = document.getElementById('upload-notice');
  const results = document.getElementById('upload-results');
  const queue = [];
  let token = '';
  let running = false;
  let activeRequest = null;

  document.getElementById('upload-button').addEventListener('click', () => picker.click());
  picker.addEventListener('change', () => {
    enqueue(picker.files);
    picker.value = '';
  });
  auth.addEventListener('submit', (event) => {
    event.preventDefault();
    token = tokenInput.value.trim();
    tokenInput.value = '';
    if (token) runQueue();
    else tokenInput.focus();
  });
  document.getElementById('upload-auth-cancel').addEventListener('click', () => {
    tokenInput.value = '';
    auth.hidden = true;
    for (const item of queue.splice(0)) report(item, 'cancelled');
  });
  document.getElementById('upload-cancel').addEventListener('click', () => {
    if (activeRequest) activeRequest.abort();
  });

  const isFileDrag = (event) => Array.from(event.dataTransfer.types).includes('Files');
  document.addEventListener('dragover', (event) => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
    document.body.classList.add('upload-drag');
  });
  document.addEventListener('dragleave', (event) => {
    if (!event.relatedTarget) document.body.classList.remove('upload-drag');
  });
  document.addEventListener('drop', (event) => {
    if (!isFileDrag(event)) return;
    event.preventDefault();
    document.body.classList.remove('upload-drag');
    const items = Array.from(event.dataTransfer.items || []);
    const hasDirectory = items.some((item) => {
      const entry = item.webkitGetAsEntry && item.webkitGetAsEntry();
      return entry && entry.isDirectory;
    });
    if (hasDirectory || !event.dataTransfer.files.length) {
      panel.hidden = false;
      notice.textContent = messages.files_only;
      return;
    }
    enqueue(event.dataTransfer.files);
  });

  function report(item, state) {
    item.row.textContent = item.file.name + ' · ' + (messages[state] || messages.network);
  }

  function enqueue(files) {
    if (!files.length) return;
    if (!running && !queue.length) results.replaceChildren();
    notice.textContent = '';
    panel.hidden = false;
    for (const file of files) {
      const row = document.createElement('li');
      const item = {file, row};
      report(item, 'waiting');
      queue.push(item);
      results.appendChild(row);
    }
    runQueue();
  }

  function upload(file) {
    return new Promise((resolve) => {
      const query = new URLSearchParams({upload: '1', path: currentPath, name: file.name});
      const request = new XMLHttpRequest();
      activeRequest = request;
      const started = performance.now();
      meter.value = 0;
      speed.textContent = '';
      request.upload.onprogress = (event) => {
        const elapsed = Math.max((performance.now() - started) / 1000, 0.001);
        const rate = event.loaded / elapsed / 1024 ** 2;
        meter.value = file.size ? 100 * event.loaded / file.size : 100;
        speed.textContent = meter.value.toFixed(0) + '% · ' + rate.toFixed(1) + ' MiB/s';
      };
      request.upload.onload = () => {
        meter.value = 100;
        speed.textContent = messages.saving;
      };
      request.onload = () => {
        if (request.status === 201) resolve('done');
        else resolve(request.response && request.response.error || 'network');
      };
      request.onerror = () => resolve('network');
      request.onabort = () => resolve('cancelled');
      request.open('POST', '/?' + query);
      request.responseType = 'json';
      request.setRequestHeader('X-Upload-Token', token);
      request.setRequestHeader('Content-Type', 'application/octet-stream');
      request.send(file);
    });
  }

  async function refreshListing() {
    const response = await fetch(location.pathname, {cache: 'no-store'});
    if (!response.ok) throw new Error();
    const updated = new DOMParser().parseFromString(await response.text(), 'text/html');
    const tbody = document.querySelector('main tbody');
    tbody.replaceChildren(...updated.querySelector('main tbody').children);
    document.querySelector('footer').textContent = updated.querySelector('footer').textContent;
    tbody.dispatchEvent(new Event('listing-refreshed'));
  }

  async function runQueue() {
    if (running || !queue.length) return;
    if (!token) {
      auth.hidden = false;
      tokenInput.focus();
      return;
    }
    running = true;
    auth.hidden = true;
    progress.hidden = false;
    while (queue.length && token) {
      const item = queue.shift();
      report(item, 'sending');
      const outcome = await upload(item.file).catch(() => 'network');
      activeRequest = null;
      if (outcome === 'invalid_token') token = '';
      report(item, outcome);
    }
    progress.hidden = true;
    try {
      await refreshListing();
    } catch {
      notice.textContent = messages.refresh;
    }
    running = false;
    if (queue.length) runQueue();
  }
})();
</script>
"""


def human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    value = float(size)
    for unit in ("KB", "MB", "GB", "TB", "PB"):
        value /= 1024.0
        if value < 1024 or unit == "PB":
            return f"{value:.1f} {unit}"
    return f"{size} B"


def format_time(timestamp: float | None) -> str:
    if timestamp is None:
        return "—"
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(timestamp))
    except (OSError, OverflowError, ValueError):
        return "—"


class ChunkedWriter:
    """File-like sink that frames writes as HTTP/1.1 chunked transfer.

    Deliberately exposes no tell()/seek(): zipfile then treats the stream as
    non-seekable and emits entries with data descriptors, so the archive can
    be sent while it is being built instead of buffering it first.
    """

    def __init__(self, stream, chunk_size: int = 64 * 1024):
        self.stream = stream
        self.chunk_size = chunk_size
        self.buffer = bytearray()
        self.finished = False

    def write(self, data) -> int:
        if not data:
            return 0
        self.buffer.extend(data)
        while len(self.buffer) >= self.chunk_size:
            self._write_chunk(bytes(self.buffer[: self.chunk_size]))
            del self.buffer[: self.chunk_size]
        return len(data)

    def _write_chunk(self, chunk: bytes) -> None:
        self.stream.write(f"{len(chunk):X}\r\n".encode("ascii"))
        self.stream.write(chunk)
        self.stream.write(b"\r\n")

    def flush(self) -> None:
        if self.buffer:
            self._write_chunk(bytes(self.buffer))
            self.buffer.clear()
        self.stream.flush()

    def finish(self) -> None:
        if self.finished:
            return
        self.flush()
        self.stream.write(b"0\r\n\r\n")
        self.stream.flush()
        self.finished = True


class FolderRequestHandler(SimpleHTTPRequestHandler):
    """Directory listing + forced-download support for one folder tree."""

    server_version = "OpenInHttp/1.0"
    sys_version = ""
    _inline_upload_preview = False

    def __init__(self, *args, directory=None, upload_token=None, **kwargs):
        self.root = os.path.abspath(directory or os.getcwd())
        self.upload_token = upload_token
        super().__init__(*args, directory=self.root, **kwargs)

    @staticmethod
    def _is_upload_temp(name: str) -> bool:
        return UPLOAD_TEMP_NAME.fullmatch(name.split(":", 1)[0].rstrip(" .")) is not None

    @staticmethod
    def _valid_upload_component(name: str) -> bool:
        return (
            bool(name)
            and not name.endswith((" ", "."))
            and len(name.encode("utf-16-le")) <= 510
            and not re.search(r'[<>:"/\\|?*\x00-\x1f\x7f-\x9f]', name)
            and not WINDOWS_DEVICE_NAME.fullmatch(name.split(".", 1)[0].rstrip(" "))
        )

    @staticmethod
    def _real_upload_path(path: str) -> str:
        if os.name == "nt" and sys.version_info < (3, 8):
            # realpath did not resolve junctions on Windows before Python 3.8.
            return os._getfinalpathname(path)
        return os.path.realpath(path)

    def _upload_target(self, raw_path: str):
        resolved = self._resolve_relative(raw_path)
        if resolved is None or (raw_path and raw_path != resolved[0]):
            return None
        _, parts, target = resolved
        if any(not self._valid_upload_component(part) for part in parts):
            return None
        if not os.path.isdir(target):
            raise FileNotFoundError
        root = self._real_upload_path(self.root).rstrip(os.sep) + os.sep
        target = self._real_upload_path(target)
        # Compare the canonical names, including case on case-sensitive NTFS directories.
        return target if (target.rstrip(os.sep) + os.sep).startswith(root) else None

    def _send_json(self, status, payload) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8", "replace")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        status, payload = self._receive_upload()
        self.close_connection = True  # Rejected requests may still have an unread body.
        self._send_json(status, payload)

    def log_message(self, format, *args):
        if self.upload_token is not None:
            message = (format % args).replace(self.upload_token, "[redacted]")
            super().log_message("%s", message)
        else:
            super().log_message(format, *args)

    def _receive_upload(self):
        if self.upload_token is None:
            return 403, {"error": "upload_disabled"}
        tokens = self.headers.get_all("X-Upload-Token", [])
        if len(tokens) != 1 or not secrets.compare_digest(
            tokens[0].encode("latin-1"), self.upload_token.encode("ascii")
        ):
            return 403, {"error": "invalid_token"}

        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers:
            return 400, {"error": "invalid_request"}
        if not lengths:
            return 411, {"error": "length_required"}
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]+", lengths[0]):
            return 400, {"error": "invalid_request"}
        digits = lengths[0].lstrip("0") or "0"
        if len(digits) > len(str(UPLOAD_LIMIT)) or int(digits) > UPLOAD_LIMIT:
            return 413, {"error": "file_too_large"}
        size = int(digits)

        try:
            url = urllib.parse.urlsplit(self.path)
            if re.search(r"%(?![0-9a-fA-F]{2})", url.query):
                return 400, {"error": "invalid_request"}
            query = urllib.parse.parse_qs(
                url.query, keep_blank_values=True, strict_parsing=True, errors="strict"
            )
        except ValueError:
            return 400, {"error": "invalid_request"}
        if (
            url.scheme or url.netloc or url.path != "/" or url.fragment
            or set(query) != {"upload", "path", "name"} or query["upload"] != ["1"]
            or len(query["path"]) != 1 or len(query["name"]) != 1
            or self.headers.get_all("Content-Type", []) != ["application/octet-stream"]
        ):
            return 400, {"error": "invalid_request"}
        raw_path, name = query["path"][0], query["name"][0]
        if not self._valid_upload_component(name) or self._is_upload_temp(name):
            return 400, {"error": "invalid_name"}

        try:
            target = self._upload_target(raw_path)
        except OSError:
            return 404, {"error": "directory_not_found"}
        if target is None:
            return 400, {"error": "invalid_path"}

        destination = os.path.join(target, name)
        temp_path = None
        try:
            if os.path.lexists(destination):
                return 409, {"error": "file_exists"}
            if size > shutil.disk_usage(target).free:
                return 507, {"error": "insufficient_space"}

            # Use an 8.3-compatible name so Windows does not give it a separate
            # short alias that could bypass the download filter.
            while temp_path is None:
                candidate = os.path.join(target, secrets.token_hex(4) + ".oih")
                try:
                    file_obj = open(candidate, "xb")
                except FileExistsError:
                    continue
                temp_path = candidate

            received = 0
            with file_obj:
                self.connection.settimeout(UPLOAD_TIMEOUT)
                while received < size:
                    try:
                        data = self.rfile.read(min(UPLOAD_CHUNK_SIZE, size - received))
                    except OSError:
                        return 400, {"error": "upload_interrupted"}
                    if not data:
                        return 400, {"error": "upload_interrupted"}
                    file_obj.write(data)
                    received += len(data)

            if self._upload_target(raw_path) != target:
                return 400, {"error": "invalid_path"}
            if os.name == "nt":
                os.rename(temp_path, destination)
                temp_path = None
            else:
                # POSIX rename replaces an existing file. Linking commits atomically
                # with no replacement and the temporary name is removed below.
                os.link(temp_path, destination)
            return 201, {"name": name, "size": received}
        except FileExistsError:
            return 409, {"error": "file_exists"}
        except OSError as exc:
            if exc.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)) or getattr(
                exc, "winerror", None
            ) in (39, 112):
                return 507, {"error": "insufficient_space"}
            return 500, {"error": "write_failed"}
        finally:
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except FileNotFoundError:
                    pass
                except OSError:
                    self.log_error("could not remove an incomplete upload")

    # -- browsing ---------------------------------------------------------
    def list_directory(self, path):
        try:
            with os.scandir(path) as iterator:
                entries = [entry for entry in iterator if not self._is_upload_temp(entry.name)]
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND, "Directory not found or not readable")
            return None

        entries.sort(key=lambda entry: (not entry.is_dir(), entry.name.casefold()))

        rel = os.path.relpath(os.path.abspath(path), self.root)
        current_path = "" if rel == "." else rel.replace(os.sep, "/")

        rows = []
        if os.path.abspath(path) != self.root:
            rows.append(
                '<tr class="parent" data-parent="1"><td class="name"><span class="ico">⬆</span>'
                f'<a href="../">{html.escape(TEXT["parent_dir"])}</a></td>'
                '<td class="type">—</td>'
                '<td class="size">—</td><td class="mtime">—</td><td class="dl"></td></tr>'
            )

        for entry in entries:
            is_dir = entry.is_dir()
            is_link = entry.is_symlink()
            try:
                stat = entry.stat()
                size = 0 if is_dir else stat.st_size
                mtime = stat.st_mtime
            except OSError:
                size, mtime = 0, None

            quoted = urllib.parse.quote(entry.name, safe="", errors="surrogatepass")
            href = quoted + "/" if is_dir else quoted
            label = html.escape(entry.name)
            ext = os.path.splitext(entry.name)[1].lower().lstrip(".")
            if is_dir:
                icon = "📁"
                size_text = "—"
                child_rel = f"{current_path}/{entry.name}" if current_path else entry.name
                download = (
                    '<a class="btn" href="%s" title="%s">ZIP</a>'
                    % (
                        html.escape(self._zip_url(child_rel), quote=True),
                        html.escape(TEXT["zip_btn_title"], quote=True),
                    )
                )
                type_key, type_text = "", TEXT["type_folder"]
            else:
                icon = "🔗" if is_link else "📄"
                size_text = human_size(size)
                download = (
                    '<a class="btn" href="%s?download=1" title="%s">%s</a>'
                    % (
                        html.escape(href, quote=True),
                        html.escape(TEXT["dl_btn_title"], quote=True),
                        html.escape(TEXT["dl_btn_label"]),
                    )
                )
                if ext:
                    type_key, type_text = ext.casefold(), TEXT["type_ext_file"].format(
                        ext=ext.upper()
                    )
                else:
                    type_key, type_text = "", TEXT["type_file"]

            rows.append(
                '<tr data-name="{name}" data-dir="{is_dir}" data-type="{type_key}" '
                'data-size="{raw_size}" data-mtime="{raw_mtime}">'
                '<td class="name"><span class="ico">{icon}</span>'
                '<a href="{href}">{label}</a></td>'
                '<td class="type">{type_text}</td>'
                '<td class="size">{size}</td>'
                '<td class="mtime">{mtime}</td>'
                '<td class="dl">{download}</td>'
                "</tr>".format(
                    name=html.escape(entry.name.casefold(), quote=True),
                    is_dir="1" if is_dir else "0",
                    type_key=html.escape(type_key, quote=True),
                    raw_size=size,
                    raw_mtime=f"{mtime:.6f}" if mtime is not None else "0",
                    icon=icon,
                    href=html.escape(href, quote=True),
                    label=label,
                    type_text=html.escape(type_text),
                    size=size_text,
                    mtime=format_time(mtime),
                    download=download,
                )
            )

        if not entries:
            rows.append(
                f'<tr><td class="empty" colspan="5">{html.escape(TEXT["empty_folder"])}</td></tr>'
            )

        root_name = os.path.basename(self.root.rstrip("\\/")) or self.root
        title = f"{root_name} - {APP_NAME}"
        crumbs = self._breadcrumbs(path)
        meta = html.escape(os.path.abspath(path))
        footer_key = "footer_one" if len(entries) == 1 else "footer_many"
        footer = html.escape(TEXT[footer_key].format(count=len(entries)))
        js_i18n = json.dumps(
            {
                "hideTree": TEXT["js_hide_tree"],
                "showTree": TEXT["js_show_tree"],
                "expandDir": TEXT["js_expand_dir"],
                "collapseDir": TEXT["js_collapse_dir"],
                "loading": TEXT["js_loading"],
                "noSubdirs": TEXT["js_no_subdirs"],
                "loadFailed": TEXT["js_load_failed"],
            },
            ensure_ascii=False,
        ).replace("</", "<\\/")

        upload_button = upload_panel = upload_script = ""
        if self.upload_token is not None:
            label = html.escape(TEXT["upload_label"], quote=True)
            upload_button = (
                UPLOAD_BUTTON.replace("__LABEL__", label)
                .replace("__HINT__", html.escape(TEXT["upload_hint"], quote=True))
            )
            upload_panel = (
                UPLOAD_PANEL.replace("__LABEL__", label)
                .replace("__TOKEN_LABEL__", html.escape(TEXT["upload_token_label"]))
                .replace("__START__", html.escape(TEXT["upload_start"]))
                .replace("__CANCEL__", html.escape(TEXT["upload_cancel"]))
            )
            messages = json.dumps(TEXT["upload_messages"], ensure_ascii=False).replace("</", "<\\/")
            upload_script = UPLOAD_SCRIPT.replace("__MESSAGES__", messages)

        replacements = {
            "__HTML_LANG__": html.escape(TEXT["html_lang"], quote=True),
            "__TITLE__": html.escape(title),
            "__STYLE__": STYLE,
            "__CRUMBS__": crumbs,
            "__CURRENT_ZIP__": html.escape(self._zip_url(current_path), quote=True),
            "__ZIP_CURRENT_TITLE__": html.escape(TEXT["zip_current_title"], quote=True),
            "__ZIP_CURRENT_LABEL__": html.escape(TEXT["zip_current_label"]),
            "__META__": meta,
            "__TREE_TOGGLE_TITLE__": html.escape(TEXT["tree_toggle_title"], quote=True),
            "__TREE_TOGGLE_LABEL__": html.escape(TEXT["tree_toggle_label"]),
            "__FILTER_PLACEHOLDER__": html.escape(TEXT["filter_placeholder"], quote=True),
            "__TOOLBAR_HINT__": html.escape(TEXT["toolbar_hint"]),
            "__ROOT_LABEL__": html.escape(root_name, quote=True),
            "__CURRENT_PATH__": html.escape(current_path, quote=True),
            "__SIDEBAR_HEAD__": html.escape(TEXT["sidebar_head"]),
            "__TREE_ARIA_LABEL__": html.escape(TEXT["tree_aria_label"], quote=True),
            "__SORT_TITLE__": html.escape(TEXT["sort_title"], quote=True),
            "__COL_NAME__": html.escape(TEXT["col_name"]),
            "__COL_TYPE__": html.escape(TEXT["col_type"]),
            "__COL_SIZE__": html.escape(TEXT["col_size"]),
            "__COL_MTIME__": html.escape(TEXT["col_mtime"]),
            "__COL_DL__": html.escape(TEXT["col_dl"]),
            "__ROWS__": "\n".join(rows),
            "__FOOTER__": footer,
            "__JS_I18N__": js_i18n,
            "__UPLOAD_BUTTON__": upload_button,
            "__UPLOAD_PANEL__": upload_panel,
            "__UPLOAD_SCRIPT__": upload_script,
        }
        pattern = re.compile("|".join(re.escape(key) for key in replacements))
        page = pattern.sub(lambda match: replacements[match.group(0)], PAGE_TEMPLATE)

        body = page.encode("utf-8", "replace")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        return None

    def _breadcrumbs(self, path: str) -> str:
        rel = os.path.relpath(os.path.abspath(path), self.root)
        parts = [] if rel == "." else rel.split(os.sep)

        root_name = os.path.basename(self.root.rstrip("\\/")) or self.root
        pieces = ['<a href="/">%s</a>' % html.escape(root_name)]
        href = "/"
        for part in parts:
            href += urllib.parse.quote(part, safe="", errors="surrogatepass") + "/"
            pieces.append(
                '<a href="%s">%s</a>'
                % (html.escape(href, quote=True), html.escape(part))
            )
        return '<span class="sep">/</span>'.join(pieces)

    @staticmethod
    def _dir_url(relative: str) -> str:
        if not relative:
            return "/"
        quoted = "/".join(
            urllib.parse.quote(part, safe="", errors="surrogatepass")
            for part in relative.split("/")
        )
        return f"/{quoted}/"

    @staticmethod
    def _zip_url(relative: str) -> str:
        return "/?zip=1&path=" + urllib.parse.quote(
            relative, safe="", errors="surrogatepass"
        )

    @staticmethod
    def _archive_stem(folder: str) -> str:
        name = os.path.basename(folder.rstrip("\\/"))
        if not name:
            drive, _ = os.path.splitdrive(folder)
            name = f"{drive.rstrip(':')}_drive" if drive else "root"
        return name or "root"

    @staticmethod
    def _zip_compression(name: str, size: int) -> int:
        ext = os.path.splitext(name)[1].lower()
        if size >= ZIP_STORE_THRESHOLD or ext in ZIP_STORE_EXTENSIONS:
            return zipfile.ZIP_STORED
        return zipfile.ZIP_DEFLATED

    @staticmethod
    def _attachment_header(name: str) -> str:
        name = name.replace("\r", "_").replace("\n", "_")
        quoted = urllib.parse.quote(name, safe="", errors="surrogatepass")
        fallback = name.encode("ascii", "replace").decode("ascii").replace('"', "_")
        return 'attachment; filename="%s"; filename*=UTF-8\'\'%s' % (fallback, quoted)

    def _resolve_relative(self, raw_path: str):
        relative = raw_path.replace("\\", "/").strip("/")
        parts = relative.split("/") if relative else []
        if "\x00" in raw_path or any(
            part in ("", ".", "..") or ":" in part for part in parts
        ):
            return None
        target = os.path.join(self.root, *parts) if parts else self.root
        return relative, parts, target

    def _send_tree(self, raw_path: str) -> None:
        resolved = self._resolve_relative(raw_path)
        if resolved is None:
            self.send_error(HTTPStatus.BAD_REQUEST, "Invalid tree path")
            return
        relative, parts, target = resolved
        if not os.path.isdir(target):
            self.send_error(HTTPStatus.NOT_FOUND, "Directory not found")
            return

        dirs = []
        try:
            with os.scandir(target) as iterator:
                for entry in iterator:
                    if not entry.is_dir():
                        continue
                    child = "/".join(parts + [entry.name])
                    dirs.append(
                        {
                            "name": entry.name,
                            "path": child,
                            "url": self._dir_url(child),
                        }
                    )
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND, "Directory not readable")
            return

        dirs.sort(key=lambda item: item["name"].casefold())
        payload = {
            "path": relative,
            "name": os.path.basename(target.rstrip("\\/")) or target,
            "dirs": dirs,
        }
        self._send_json(HTTPStatus.OK, payload)

    def _send_zip(self, raw_path: str) -> None:
        resolved = self._resolve_relative(raw_path)
        if resolved is None:
            self.send_error(HTTPStatus.BAD_REQUEST, "Invalid zip path")
            return
        _, _, target = resolved
        if not os.path.isdir(target):
            self.send_error(HTTPStatus.NOT_FOUND, "Directory not found")
            return

        stem = self._archive_stem(target)
        filename = f"{stem}.zip"

        # Stream the archive while it is built: the browser starts saving
        # immediately, and no temporary copy of the whole ZIP is written.
        self.protocol_version = "HTTP/1.1"
        self.close_connection = True
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", self._attachment_header(filename))
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()

        writer = ChunkedWriter(self.wfile)
        try:
            with zipfile.ZipFile(
                writer,
                "w",
                compression=zipfile.ZIP_STORED,
                allowZip64=True,
            ) as archive:
                for dirpath, dirnames, filenames in os.walk(
                    target, followlinks=False, onerror=lambda error: None
                ):
                    dirnames[:] = sorted(
                        (name for name in dirnames if not self._is_upload_temp(name)),
                        key=str.casefold,
                    )
                    filenames.sort(key=str.casefold)

                    rel_dir = os.path.relpath(dirpath, target)
                    if rel_dir == ".":
                        arc_dir = stem
                    else:
                        arc_dir = stem + "/" + rel_dir.replace(os.sep, "/")

                    try:
                        archive.write(dirpath, arc_dir)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                        raise
                    except (OSError, ValueError):
                        pass

                    for name in filenames:
                        full = os.path.join(dirpath, name)
                        if self._is_upload_temp(name) or os.path.islink(full):
                            continue
                        try:
                            size = os.path.getsize(full)
                        except OSError:
                            continue

                        compress = self._zip_compression(name, size)
                        arcname = arc_dir + "/" + name
                        try:
                            if compress == zipfile.ZIP_DEFLATED:
                                archive.write(
                                    full,
                                    arcname,
                                    compress_type=compress,
                                    compresslevel=1,
                                )
                            else:
                                archive.write(full, arcname, compress_type=compress)
                        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                            raise
                        except (OSError, ValueError):
                            continue

            writer.finish()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as exc:
            self.log_error("zip streaming failed: %r", exc)

    # -- downloads --------------------------------------------------------
    def send_head(self):
        url = urllib.parse.urlsplit(self.path)
        target = self.translate_path(url.path)
        if self._is_upload_temp(os.path.basename(os.path.normpath(target))):
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return None
        if self.upload_token is not None:
            if os.path.isdir(target) and url.path.endswith("/"):
                return self.list_directory(target)
            if os.path.isfile(target):
                content_type = self.guess_type(target)
                if content_type not in INLINE_UPLOAD_MODE_TYPES and not content_type.startswith(
                    ("audio/", "video/")
                ):
                    return self._send_download(target)
                self._inline_upload_preview = True
        return super().send_head()

    def end_headers(self):
        if self._inline_upload_preview:
            self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        if "zip" in query:
            self._send_zip(query.get("path", [""])[0])
            return
        if "tree" in query:
            self._send_tree(query.get("path", [""])[0])
            return
        if "download" in query:
            target = self.translate_path(url.path)
            if os.path.isfile(target):
                self._send_download(target)
                return
        super().do_GET()

    def _send_download(self, path: str) -> None:
        if self._is_upload_temp(os.path.basename(path)):
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        try:
            file_obj = open(path, "rb")
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return

        try:
            size = os.fstat(file_obj.fileno()).st_size
            name = os.path.basename(path)

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", self._attachment_header(name))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                shutil.copyfileobj(file_obj, self.wfile)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            file_obj.close()

    def copyfile(self, source, outputfile):
        try:
            shutil.copyfileobj(source, outputfile)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


class FolderHTTPServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second process bind an already used port
    # (and steal its connections), so let bind() fail with WSAEADDRINUSE and
    # fall through to the next port instead.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


def create_server(host: str, preferred_port: int, handler):
    if preferred_port == 0:
        candidates = [0]
    else:
        last = min(preferred_port + PORT_ATTEMPTS, 65536)
        candidates = list(range(preferred_port, last))

    last_error = None
    for port in candidates:
        try:
            return FolderHTTPServer((host, port), handler)
        except OSError as exc:
            last_error = exc

    if candidates != [0]:
        try:
            return FolderHTTPServer((host, 0), handler)
        except OSError as exc:
            last_error = exc

    raise last_error or OSError("cannot bind to any port")


def _default_port() -> int:
    raw = os.environ.get("OPEN_IN_HTTP_PORT", "").strip()
    try:
        port = int(raw)
    except ValueError:
        return DEFAULT_PORT
    return port if 0 <= port <= 65535 else DEFAULT_PORT


def _lan_ip() -> str | None:
    """Best-effort IPv4 address that other LAN devices can reach."""
    try:
        # A UDP connect only asks the OS for a route, so nothing is sent.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return None


def _set_console_title(title: str) -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleTitleW(title)
    except Exception:
        pass


def _open_browser_soon(url: str) -> None:
    def worker() -> None:
        time.sleep(0.4)
        try:
            opened = webbrowser.open(url, new=2)
        except Exception:
            opened = False
        if not opened:
            print(TEXT["browser_open_failed"].format(url=url), flush=True)

    threading.Thread(target=worker, name="open-browser", daemon=True).start()


def fail(message: str) -> None:
    print(f"{TEXT['err_prefix']} {message}", file=sys.stderr, flush=True)
    try:
        if sys.stdin and sys.stdin.isatty():
            input(TEXT["press_enter_exit"])
    except (EOFError, OSError):
        pass
    raise SystemExit(1)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(
        prog="open_in_http.py",
        description=TEXT["cli_desc"],
    )
    parser.add_argument(
        "folder",
        nargs="?",
        default=os.getcwd(),
        help=TEXT["cli_folder_help"],
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("OPEN_IN_HTTP_HOST", DEFAULT_HOST),
        help=TEXT["cli_host_help"],
    )
    parser.add_argument(
        "--port",
        type=int,
        default=_default_port(),
        help=TEXT["cli_port_help"],
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help=TEXT["cli_no_browser_help"],
    )
    parser.add_argument("--upload", action="store_true", help=TEXT["cli_upload_help"])
    args = parser.parse_args(argv)

    if not 0 <= args.port <= 65535:
        fail(TEXT["err_port_range"])

    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        fail(TEXT["err_folder_missing"].format(folder=folder))

    upload_token = f"{secrets.randbelow(10_000):04d}" if args.upload else None
    handler = partial(FolderRequestHandler, directory=folder, upload_token=upload_token)
    try:
        httpd = create_server(args.host, args.port, handler)
    except OSError as exc:
        fail(TEXT["err_server_start"].format(host=args.host, port=args.port, exc=exc))

    host, port = httpd.server_address[:2]
    url_host = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host
    url = f"http://{url_host}:{port}/"

    _set_console_title(f"{APP_NAME} - {folder}")
    print("=" * 60)
    print(f"  {APP_NAME}")
    print(TEXT["banner_folder"].format(folder=folder))
    print(TEXT["banner_url"].format(url=url))
    if host in ("0.0.0.0", "", "::"):
        shared_ip = _lan_ip()
        if shared_ip:
            print(TEXT["banner_shared_url"].format(shared_url=f"http://{shared_ip}:{port}/"))
    if upload_token is not None:
        print(TEXT["banner_upload_token"].format(token=upload_token))
        print(TEXT["banner_upload_warning"])
    print("-" * 60)
    print(TEXT["banner_hint_1"])
    print(TEXT["banner_hint_2"])
    print("=" * 60, flush=True)

    if not args.no_browser and os.environ.get("OPEN_IN_HTTP_NO_BROWSER") != "1":
        _open_browser_soon(url)

    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print(TEXT["stopping_server"], flush=True)
    finally:
        httpd.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
