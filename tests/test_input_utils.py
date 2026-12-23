"""Run with: pytest tests/test_input_utils.py (needs beautifulsoup4 and requests)"""
import base64, http.server, io, os, sys, threading, zipfile
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import input_utils as iu


def upload(name, content):
    return {"name": name, "size": len(content), "data": "data:;base64," + base64.b64encode(content).decode()}


def make_docx(body):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body>{body}</w:body></w:document>")
    return out.getvalue()


def test_docx_reads_tables_and_accepts_tracked_changes():
    run = "<w:r><w:t>{}</w:t></w:r>"
    body = ("<w:p>" + run.format("Keep ") + "<w:ins>" + run.format("added") + "</w:ins>"
            "<w:del><w:r><w:delText>gone</w:delText></w:r></w:del></w:p>"
            "<w:tbl><w:tr><w:tc><w:p>" + run.format("cell") + "</w:p></w:tc></w:tr></w:tbl><w:p/>"
            "<w:p>" + run.format("نص عربي") + "</w:p>")
    assert iu.read_uploaded_file(upload("a.docx", make_docx(body))) == "Keep added\ncell\nنص عربي"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1256"])
def test_text_encodings(encoding):
    assert iu.read_uploaded_file(upload("A.TXT", "مرحبا\r\nبكم".encode(encoding))) == "مرحبا\nبكم"


def test_html_keeps_main_text_only():
    page = """<html><head><title>T</title></head><body><nav>Menu</nav><header>Site</header><article><header><h1>Title</h1></header>
      <!-- note --><p>One <b>bold</b>\n word.<br>Next</p><script>evil()</script></article><footer>Foot</footer></body></html>"""
    assert iu.html2text(page.encode()) == "Title\nOne bold word.\nNext"


@pytest.mark.parametrize("fields", [
    {"src_file": upload("a.pdf", b"x"), "trg_file": upload("b.txt", b"x")},
    {"src_file": upload("a.docx", b"x"), "trg_file": upload("b.txt", b"x")},
    {"src_file": upload("a.txt", b" "), "trg_file": upload("b.txt", b"x")},
    {"src_file": upload("a.txt", b"x" * (iu.MAX_TEXT_CHARS + 1)), "trg_file": upload("b.txt", b"x")},
    {"src_file": upload("a.txt", b"x")},
    {"src_web_page": "", "trg_web_page": "example.com"},
])
def test_bad_input_is_explained(fields):
    with pytest.raises(iu.InputError):
        iu.get_text_pair(fields)


def test_other_fields_are_left_alone():
    assert iu.get_text_pair({"src_text_input": "a", "trg_text_input": "b", "src_web_page": ""}) is None


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:4000", "http://169.254.169.254/latest", "http://10.0.0.1",
                                 "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://2130706433/", "file:///etc/passwd", "http://a:b:c/"])
def test_private_and_invalid_addresses_are_refused(url):
    with pytest.raises(iu.InputError):
        iu.read_web_page(url)


@pytest.fixture
def site(monkeypatch):
    redirects = {"/moved": "/page", "/loop": "/loop", "/inside": "http://169.254.169.254/"}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args): pass

        def do_GET(self):
            assert self.headers["Host"].startswith("site.test")
            self.send_response(302 if self.path in redirects else 404 if self.path == "/404" else 200)
            if self.path in redirects: self.send_header("Location", redirects[self.path])
            self.send_header("Content-Type", "application/pdf" if self.path == "/pdf" else "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"x" * (iu.MAX_PAGE_BYTES + 1) if self.path == "/big" else "<p>مرحبا</p>".encode())

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real = iu.get_public_ip
    monkeypatch.setattr(iu, "get_public_ip", lambda host, port: "127.0.0.1" if host == "site.test" else real(host, port))
    yield f"http://site.test:{server.server_port}"
    server.shutdown()


def test_page_is_read_through_a_redirect(site):
    assert iu.read_web_page(site + "/moved") == "مرحبا"


@pytest.mark.parametrize("path", ["/loop", "/inside", "/404", "/pdf", "/big"])
def test_bad_pages_are_explained(site, path):
    with pytest.raises(iu.InputError):
        iu.read_web_page(site + path)
