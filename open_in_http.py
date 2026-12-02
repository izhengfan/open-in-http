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
import html
import json
import os
import shutil
import sys
import threading
import time
import urllib.parse
import webbrowser
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

APP_NAME = "Open in http"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
PORT_ATTEMPTS = 50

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
td.dl, th.dl { width: 88px; text-align: center; }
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
<html lang="zh-CN">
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
  <div class="crumbs">__CRUMBS__</div>
  <div class="meta">__META__</div>
</header>
<div class="toolbar">
  <button id="tree-toggle" class="tree-toggle-btn" type="button" aria-expanded="true" title="显示或隐藏左侧文件树">☰ 文件树</button>
  <input id="filter" type="search" placeholder="筛选当前目录…" autocomplete="off" spellcheck="false">
  <span class="hint">按 / 聚焦 · Esc 清空 · 点击表头排序</span>
</div>
<div class="layout" id="layout">
<aside class="sidebar" id="sidebar" data-root-label="__ROOT_LABEL__" data-current-path="__CURRENT_PATH__">
  <div class="sidebar-head">文件夹</div>
  <div class="tree" id="tree" role="tree" aria-label="文件夹树"></div>
</aside>
<main>
<table>
<thead>
<tr>
  <th class="name" data-sort="name" aria-sort="ascending"><button type="button" class="sort" title="点击切换排序">名称<span class="arrow" aria-hidden="true"></span></button></th>
  <th class="type" data-sort="type" aria-sort="none"><button type="button" class="sort" title="点击切换排序">类型<span class="arrow" aria-hidden="true"></span></button></th>
  <th class="size" data-sort="size" aria-sort="none"><button type="button" class="sort" title="点击切换排序">大小<span class="arrow" aria-hidden="true"></span></button></th>
  <th class="mtime" data-sort="mtime" aria-sort="none"><button type="button" class="sort" title="点击切换排序">修改时间<span class="arrow" aria-hidden="true"></span></button></th>
  <th class="dl">下载</th>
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
  const rows = Array.from(tbody.querySelectorAll('tr[data-name]'));
  const fixedRows = Array.from(tbody.querySelectorAll('tr:not([data-name])'));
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
    const sorted = rows.slice().sort(compare);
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
    for (const row of rows) {
      row.hidden = Boolean(q) && !(row.dataset.name || '').includes(q);
    }
  }

  input.addEventListener('input', applyFilter);
  document.addEventListener('keydown', (event) => {
    if (event.key === '/' && document.activeElement !== input) {
      event.preventDefault();
      input.focus();
    } else if (event.key === 'Escape') {
      input.value = '';
      applyFilter();
    }
  });

  applySort();
})();
</script>
<script>
(() => {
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
    treeToggle.setAttribute('aria-label', visible ? '隐藏文件树' : '显示文件树');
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
    toggleButton.setAttribute('aria-label', '展开子文件夹');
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
    loadingNote.textContent = '加载中…';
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
          emptyNote.textContent = '（无子文件夹）';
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
        errorNote.textContent = '加载失败';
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
      toggleButton.setAttribute('aria-label', expanded ? '折叠子文件夹' : '展开子文件夹');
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
</body>
</html>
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


class FolderRequestHandler(SimpleHTTPRequestHandler):
    """Directory listing + forced-download support for one folder tree."""

    server_version = "OpenInHttp/1.0"
    sys_version = ""

    def __init__(self, *args, directory=None, **kwargs):
        self.root = os.path.abspath(directory or os.getcwd())
        super().__init__(*args, directory=self.root, **kwargs)

    # -- browsing ---------------------------------------------------------
    def list_directory(self, path):
        try:
            entries = list(os.scandir(path))
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND, "Directory not found or not readable")
            return None

        entries.sort(key=lambda entry: (not entry.is_dir(), entry.name.casefold()))

        rows = []
        if os.path.abspath(path) != self.root:
            rows.append(
                '<tr class="parent" data-parent="1"><td class="name"><span class="ico">⬆</span>'
                '<a href="../">上一级</a></td>'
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
                download = ""
                type_key, type_text = "", "文件夹"
            else:
                icon = "🔗" if is_link else "📄"
                size_text = human_size(size)
                download = (
                    '<a class="btn" href="%s?download=1" title="下载">下载</a>'
                    % html.escape(href, quote=True)
                )
                if ext:
                    type_key, type_text = ext.casefold(), f"{ext.upper()} 文件"
                else:
                    type_key, type_text = "", "文件"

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
            rows.append('<tr><td class="empty" colspan="5">此文件夹为空</td></tr>')

        root_name = os.path.basename(self.root.rstrip("\\/")) or self.root
        rel = os.path.relpath(os.path.abspath(path), self.root)
        current_path = "" if rel == "." else rel.replace(os.sep, "/")
        title = f"{root_name} - {APP_NAME}"
        crumbs = self._breadcrumbs(path)
        meta = html.escape(os.path.abspath(path))
        footer = f"共 {len(entries)} 个项目 · 关闭服务器窗口即可停止服务"

        page = (
            PAGE_TEMPLATE.replace("__TITLE__", html.escape(title))
            .replace("__STYLE__", STYLE)
            .replace("__CRUMBS__", crumbs)
            .replace("__META__", meta)
            .replace("__ROOT_LABEL__", html.escape(root_name, quote=True))
            .replace("__CURRENT_PATH__", html.escape(current_path, quote=True))
            .replace("__ROWS__", "\n".join(rows))
            .replace("__FOOTER__", footer)
        )

        body = page.encode("utf-8", "replace")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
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

    def _send_tree(self, raw_path: str) -> None:
        relative = raw_path.replace("\\", "/").strip("/")
        parts = relative.split("/") if relative else []
        if any(part in ("", ".", "..") or ":" in part for part in parts):
            self.send_error(HTTPStatus.BAD_REQUEST, "Invalid tree path")
            return

        target = os.path.join(self.root, *parts) if parts else self.root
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
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8", "replace")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    # -- downloads --------------------------------------------------------
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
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
        try:
            file_obj = open(path, "rb")
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return

        try:
            size = os.fstat(file_obj.fileno()).st_size
            name = os.path.basename(path)
            quoted = urllib.parse.quote(name, safe="", errors="surrogatepass")
            fallback = name.encode("ascii", "replace").decode("ascii").replace('"', "_")

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(size))
            self.send_header(
                "Content-Disposition",
                'attachment; filename="%s"; filename*=UTF-8\'\'%s' % (fallback, quoted),
            )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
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
            print(f"未能自动打开浏览器，请手动访问：{url}", flush=True)

    threading.Thread(target=worker, name="open-browser", daemon=True).start()


def fail(message: str) -> None:
    print(f"[错误] {message}", file=sys.stderr, flush=True)
    try:
        if sys.stdin and sys.stdin.isatty():
            input("按回车键退出…")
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
        description="用本地 HTTP 服务在浏览器里浏览和下载文件夹内容。",
    )
    parser.add_argument(
        "folder",
        nargs="?",
        default=os.getcwd(),
        help="要打开的文件夹（默认：当前目录）",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("OPEN_IN_HTTP_HOST", DEFAULT_HOST),
        help="监听地址，默认 127.0.0.1；设为 0.0.0.0 可供局域网访问",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=_default_port(),
        help="监听端口，默认 8000；被占用时会自动顺延",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="不自动打开浏览器",
    )
    args = parser.parse_args(argv)

    if not 0 <= args.port <= 65535:
        fail("端口必须在 0-65535 之间")

    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        fail(f"文件夹不存在或不可访问：{folder}")

    handler = partial(FolderRequestHandler, directory=folder)
    try:
        httpd = create_server(args.host, args.port, handler)
    except OSError as exc:
        fail(f"无法启动 HTTP 服务（{args.host}:{args.port}）：{exc}")

    host, port = httpd.server_address[:2]
    url_host = "127.0.0.1" if host in ("0.0.0.0", "", "::") else host
    url = f"http://{url_host}:{port}/"

    _set_console_title(f"{APP_NAME} - {folder}")
    print("=" * 60)
    print(f"  {APP_NAME}")
    print(f"  文件夹: {folder}")
    print(f"  地址:   {url}")
    print("-" * 60)
    print("  浏览器会自动打开；关闭本窗口即可停止服务。")
    print("  按 Ctrl+C 也可以停止。")
    print("=" * 60, flush=True)

    if not args.no_browser and os.environ.get("OPEN_IN_HTTP_NO_BROWSER") != "1":
        _open_browser_soon(url)

    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\n正在停止服务…", flush=True)
    finally:
        httpd.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
