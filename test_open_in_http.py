import errno
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time
import tracemalloc
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, redirect_stdout
from functools import partial
from unittest.mock import patch
from urllib.parse import quote, urlencode
from zipfile import ZipFile

import open_in_http as app


TOKEN = "test-upload-token"


class QuietHandler(app.FolderRequestHandler):
    def log_message(self, format, *args):
        pass


class ServerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name)
        self.root = self.workspace / "shared"
        self.root.mkdir()

    @contextmanager
    def serve(self, token=TOKEN, host="127.0.0.1"):
        handler = partial(QuietHandler, directory=str(self.root), upload_token=token)
        with app.create_server(host, 0, handler) as server:
            self.port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
            thread.start()
            try:
                yield
            finally:
                server.shutdown()
                thread.join()

    def request(self, method, url, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, url, body, headers or {})
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    @staticmethod
    def upload_url(name, path=""):
        return "/?" + urlencode({"upload": "1", "path": path, "name": name})

    def upload(self, name, body=b"", path="", token=TOKEN):
        headers = {"Content-Type": "application/octet-stream"}
        if token is not None:
            headers["X-Upload-Token"] = token
        status, _, payload = self.request("POST", self.upload_url(name, path), body, headers)
        return status, json.loads(payload)

    def raw_post(self, headers, url=None):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        request = [
            "POST " + (url or self.upload_url("raw.bin")) + " HTTP/1.1",
            "Host: localhost",
            "X-Upload-Token: " + TOKEN,
            "Content-Type: application/octet-stream",
        ] + headers
        sock.sendall(("\r\n".join(request) + "\r\n\r\n").encode("ascii"))
        return sock

    @staticmethod
    def raw_result(sock):
        response = http.client.HTTPResponse(sock)
        try:
            response.begin()
            return response.status, json.loads(response.read())
        finally:
            response.close()

    def archive(self, path=""):
        status, headers, content = self.request("GET", "/?" + urlencode({"zip": 1, "path": path}))
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/zip")
        with ZipFile(io.BytesIO(content)) as archive:
            return {name: archive.read(name) for name in archive.namelist() if not name.endswith("/")}

    def test_read_only_local_and_shared(self):
        (self.root / "dir").mkdir()
        (self.root / "file.txt").write_bytes(b"read-only")
        for host in ("127.0.0.1", "0.0.0.0"):
            with self.subTest(host=host), self.serve(token=None, host=host):
                self.assertEqual(self.upload("new.txt"), (403, {"error": "upload_disabled"}))
                self.assertFalse((self.root / "new.txt").exists())
                status, _, listing = self.request("GET", "/")
                self.assertEqual(status, 200)
                self.assertIn(b"data-sort=", listing)
                self.assertIn(b"open-in-http.sort.v1", listing)
                self.assertNotIn(b'id="upload-button"', listing)
                self.assertIn(b'name="viewport"', listing)
                _, headers, body = self.request("GET", "/file.txt")
                self.assertEqual(headers.get_content_type(), "text/plain")
                self.assertIsNone(headers["Content-Disposition"])
                self.assertEqual(body, b"read-only")
                _, headers, _ = self.request("GET", "/file.txt?download=1")
                self.assertTrue(headers["Content-Disposition"].startswith("attachment"))
                _, _, payload = self.request("GET", "/?tree=1")
                self.assertEqual(json.loads(payload)["dirs"][0]["name"], "dir")
                self.assertEqual(self.archive(), {"shared/file.txt": b"read-only"})
        (self.root / "index.html").write_bytes(b"<title>Original index</title>")
        with self.serve(token=None):
            self.assertEqual(self.request("GET", "/")[2], b"<title>Original index</title>")

    def test_authentication_and_translations(self):
        for language, label in (("en", "Upload Files"), ("zh", "上传文件")):
            with self.subTest(language=language), patch.object(app, "TEXT", app.TRANSLATIONS[language]):
                with self.serve():
                    for token in (None, "wrong", "é"):
                        self.assertEqual(
                            self.upload("blocked", token=token), (403, {"error": "invalid_token"})
                        )
                    page = self.request("GET", "/")[2].decode()
                    self.assertIn(label, page)
                    self.assertIn("invalid_token", page)
                    self.assertNotIn(TOKEN, page)
                    self.assertEqual(list(self.root.iterdir()), [])

    def test_four_digit_upload_token_keeps_leading_zeroes(self):
        output = io.StringIO()
        with patch.object(app.secrets, "randbelow", return_value=7) as pick, \
                patch.object(app, "create_server") as create_server, \
                patch.object(app, "_set_console_title"), redirect_stdout(output):
            create_server.return_value.server_address = ("127.0.0.1", 8000)
            self.assertEqual(app.main([str(self.root), "--no-browser", "--upload"]), 0)
        pick.assert_called_once_with(10_000)
        handler = create_server.call_args[0][2]
        token = handler.keywords["upload_token"]
        self.assertEqual(token, "0007")
        self.assertIn(app.TEXT["banner_upload_token"].format(token=token), output.getvalue())

        with self.serve(token=token):
            page = self.request("GET", "/")[2].decode()
            self.assertIn('<input id="upload-token" type="password" autocomplete="off" required>', page)
            self.assertEqual(self.upload("blocked.txt", token="7"), (403, {"error": "invalid_token"}))
            self.assertEqual(self.upload("allowed.txt", token=token), (201, {"name": "allowed.txt", "size": 0}))

    def test_upload_download_and_zip(self):
        child = "子目录 +#"
        (self.root / child).mkdir()
        (self.root / "%2e%2e").mkdir()
        cases = [
            ("", "empty.txt", b""),
            ("", "space +#.zip", bytes(range(256)) * 300),
            (child, "空文件", b""),
            (child, "报告 +#.bin", b"\x00\xffcontent" * 10000),
            ("%2e%2e", "%2F.txt", b"decode once"),
        ]
        expected = {}
        with self.serve():
            for path, name, data in cases:
                with self.subTest(path=path, name=name):
                    self.assertEqual(self.upload(name, data, path), (201, {"name": name, "size": len(data)}))
                    relative = "/".join(filter(None, [path, name]))
                    status, headers, downloaded = self.request("GET", "/" + quote(relative) + "?download=1")
                    self.assertEqual(status, 200)
                    self.assertIn("attachment", headers["Content-Disposition"])
                    self.assertEqual(downloaded, data)
                    expected["shared/" + relative] = data
            self.assertEqual(self.archive(), expected)

    def test_rejects_invalid_paths_and_names(self):
        with self.serve():
            for path in ("..", "../shared", "a/../b", "/outside", "C:/", r"\host", "a//b", "a/.. "):
                with self.subTest(path=path):
                    self.assertEqual(self.upload("file", path=path), (400, {"error": "invalid_path"}))
            for name in (
                "", ".", "..", "a/b", "a\\b", "C:stream", "a\n", "b\x7f", "\x00",
                "NUL.txt", "con .txt", "COM¹.log", "lpt9", "CONIN$", "file.", "file ",
                "a?b", "a<b", 'a"b', "a|b", "AABB1122.OIH", "a" * 256,
            ):
                with self.subTest(name=name):
                    self.assertEqual(self.upload(name), (400, {"error": "invalid_name"}))
            self.assertEqual(self.upload("file", path="missing"), (404, {"error": "directory_not_found"}))
            self.assertEqual(list(self.root.iterdir()), [])

    def test_rejects_symlink_escape(self):
        outside = self.workspace / "shared-sibling"
        outside.mkdir()
        try:
            (self.root / "alias").symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest("Directory symlinks unavailable: {}".format(exc))
        with self.serve():
            self.assertEqual(self.upload("escape", path="alias"), (400, {"error": "invalid_path"}))
            self.assertEqual(list(outside.iterdir()), [])

    @unittest.skipUnless(os.name == "nt", "Windows junction test")
    def test_windows_junction_escape(self):
        outside = self.workspace / "shared-sibling"
        outside.mkdir()
        alias = self.root / "alias"
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(alias), str(outside)], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(alias.rmdir)
        with self.serve():
            self.assertEqual(self.upload("escape", path="alias"), (400, {"error": "invalid_path"}))
            self.assertEqual(list(outside.iterdir()), [])

    def test_invalid_requests_and_length_limits(self):
        with self.serve():
            for headers, status, error in [
                ([], 411, "length_required"),
                (["Content-Length: -1"], 400, "invalid_request"),
                (["Content-Length: +1"], 400, "invalid_request"),
                (["Content-Length: 0, 0"], 400, "invalid_request"),
                (["Content-Length: 0", "Content-Length: 0"], 400, "invalid_request"),
                (["Transfer-Encoding: chunked"], 400, "invalid_request"),
                (["Content-Length: 0", "Transfer-Encoding: identity"], 400, "invalid_request"),
                (["Content-Length: " + str(app.UPLOAD_LIMIT + 1)], 413, "file_too_large"),
                (["Content-Length: " + "9" * 5000], 413, "file_too_large"),
            ]:
                with self.subTest(headers=str(headers)[:100]), self.raw_post(headers) as sock:
                    self.assertEqual(self.raw_result(sock), (status, {"error": error}))
            for url in ("/?upload=1&name=raw", "/?upload=2&path=&name=raw",
                        "/?upload=1&path=&path=&name=raw", "/?upload=1&path=&name=%FF",
                        "/?upload=1&path=&name=%QZ"):
                with self.subTest(url=url), self.raw_post(["Content-Length: 0"], url) as sock:
                    self.assertEqual(self.raw_result(sock), (400, {"error": "invalid_request"}))
            self.assertEqual(list(self.root.iterdir()), [])

    def test_concurrent_uploads_do_not_overwrite(self):
        with self.serve():
            with self.raw_post(["Content-Length: 1"], self.upload_url("same.bin")) as first:
                with self.raw_post(["Content-Length: 1"], self.upload_url("same.bin")) as second:
                    self.wait_for_temporaries(2)
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        futures = [pool.submit(self.finish, sock, data) for sock, data in
                                   ((first, b"A"), (second, b"B"))]
                        statuses = [future.result()[0] for future in futures]
            self.assertCountEqual(statuses, [201, 409])
            self.assertEqual((self.root / "same.bin").read_bytes(), b"A" if statuses[0] == 201 else b"B")
            self.assertEqual(self.upload("same.bin", b"changed"), (409, {"error": "file_exists"}))
            self.wait_for_temporaries(0)

    def wait_for_temporaries(self, count):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            files = list(self.root.glob("*.oih"))
            if len(files) == count:
                return files
            time.sleep(0.01)
        self.fail("Expected {} temporary files, found {}".format(count, files))

    def finish(self, sock, data):
        sock.sendall(data)
        return self.raw_result(sock)

    def test_incomplete_uploads_are_hidden_and_cleaned_up(self):
        with self.serve(), self.raw_post(["Content-Length: 100000"]) as sock:
            sock.sendall(b"partial")
            temp = self.wait_for_temporaries(1)[0].name
            self.assertNotIn(temp.encode(), self.request("GET", "/")[2])
            self.assertEqual(self.archive(), {})
            for method, suffix in (("GET", ""), ("GET", "?download=1"), ("HEAD", "")):
                self.assertEqual(self.request(method, "/" + temp.upper() + suffix)[0], 404)
            self.assertEqual(self.request("GET", "/" + temp)[0], 404)
            sock.shutdown(socket.SHUT_WR)
            self.assertEqual(self.raw_result(sock), (400, {"error": "upload_interrupted"}))
            self.assertEqual(list(self.root.iterdir()), [])
        with patch.object(app, "UPLOAD_TIMEOUT", 0.25), self.serve():
            with self.raw_post(["Content-Length: 1"]) as sock:
                self.assertEqual(self.raw_result(sock), (400, {"error": "upload_interrupted"}))
                self.assertEqual(list(self.root.iterdir()), [])
            with self.raw_post(["Content-Length: 1"]) as sock:
                self.wait_for_temporaries(1)
            self.wait_for_temporaries(0)

    def test_space_and_write_errors(self):
        with self.serve():
            with patch.object(app.shutil, "disk_usage") as disk_usage:
                disk_usage.return_value.free = 0
                self.assertEqual(self.upload("full", b"x"), (507, {"error": "insufficient_space"}))
            commit = "rename" if os.name == "nt" else "link"
            for code, result in (
                (errno.ENOSPC, (507, {"error": "insufficient_space"})),
                (errno.EIO, (500, {"error": "write_failed"})),
            ):
                with patch.object(app.os, commit, side_effect=OSError(code, "test error")):
                    self.assertEqual(self.upload("file.bin", b"test"), result)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_active_content_is_downloaded_and_index_is_ignored(self):
        (self.root / "sub").mkdir()
        with self.serve():
            for name in ("index.html", "index.htm", "active.svg", "active.xhtml", "active.xml", "active.js"):
                content = b"<script>active</script>"
                self.assertEqual(self.upload(name, content, "sub")[0], 201)
                for method in ("GET", "HEAD"):
                    status, headers, data = self.request(method, "/sub/" + name)
                    self.assertEqual(status, 200)
                    self.assertEqual(headers.get_content_type(), "application/octet-stream")
                    self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
                    self.assertIn("attachment", headers["Content-Disposition"])
                    self.assertEqual(data, content if method == "GET" else b"")
            self.assertEqual(self.request("GET", "/sub")[0], 301)
            self.assertIn(b'id="upload-button"', self.request("GET", "/sub/")[2])
            self.assertEqual(self.upload("notes.txt", b"Preview")[0], 201)
            _, headers, data = self.request("GET", "/notes.txt")
            self.assertEqual(headers.get_content_type(), "text/plain")
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertIsNone(headers["Content-Disposition"])
            self.assertEqual(data, b"Preview")

    def test_streaming_upload(self):
        mib = int(os.environ.get("OPEN_IN_HTTP_TEST_MIB", "16"))
        chunk = bytes(range(256)) * 4096
        expected = hashlib.sha256()
        with self.serve():
            tracemalloc.start()
            try:
                with self.raw_post(["Content-Length: " + str(len(chunk) * mib)]) as sock:
                    for _ in range(mib):
                        sock.sendall(chunk)
                        expected.update(chunk)
                    self.assertEqual(
                        self.raw_result(sock), (201, {"name": "raw.bin", "size": len(chunk) * mib})
                    )
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            self.assertLess(peak, 8 * 1024 ** 2)
        actual = hashlib.sha256()
        with (self.root / "raw.bin").open("rb") as uploaded:
            for data in iter(lambda: uploaded.read(len(chunk)), b""):
                actual.update(data)
        self.assertEqual(actual.digest(), expected.digest())


if __name__ == "__main__":
    unittest.main()
