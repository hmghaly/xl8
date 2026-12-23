"""Read the text to be aligned from uploaded files or web page addresses.

File Pair tab: .docx, .txt, .html and .htm.
Web Pages tab: public http/https pages.
Anything the visitor can fix is raised as InputError, with a message that can be shown as it is.
"""
import base64, binascii, io, ipaddress, os, re, socket, time, zipfile
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlsplit

import certifi
import urllib3
from bs4 import BeautifulSoup

FILE_TYPES=(".docx",".txt",".html",".htm")
MAX_FILE_BYTES=10*1024*1024
MAX_DOCX_XML_BYTES=50*1024*1024 #unzipped size
MAX_PAGE_BYTES=5*1024*1024
MAX_TEXT_CHARS=60000 #per side, about 10 seconds of alignment; the time grows with source length x target length
MAX_REDIRECTS=3
PAGE_TIMEOUT=10 #seconds for each connection or read
PAGE_TOTAL_TIMEOUT=30 #seconds for the whole page


class InputError(ValueError):
  pass


def get_text_pair(posted_data):
  """Return (source text, target text) from the file or web page fields, or None if they are empty."""
  for src_key,trg_key,read_fn,item_name in [
    ("src_file","trg_file",read_uploaded_file,"file"),
    ("src_web_page","trg_web_page",read_web_page,"web page")]:
    src_val,trg_val=posted_data.get(src_key),posted_data.get(trg_key)
    if isinstance(src_val,str): src_val=src_val.strip()
    if isinstance(trg_val,str): trg_val=trg_val.strip()
    if not src_val and not trg_val: continue
    if not src_val: raise InputError(f"Please add the source {item_name}.")
    if not trg_val: raise InputError(f"Please add the target {item_name}.")
    return check_text(read_fn(src_val),f"source {item_name}"),check_text(read_fn(trg_val),f"target {item_name}")
  return None


def check_text(text,label):
  if not text.strip(): raise InputError(f"No text was found in the {label}.")
  if len(text)>MAX_TEXT_CHARS:
    raise InputError(f"The {label} has {len(text):,} characters. The limit is {MAX_TEXT_CHARS:,}.")
  return text


#================== Files ==================
def read_uploaded_file(file_obj):
  """file_obj is what get_form_vals sends for a file input: name, size, and data as a data URL."""
  if not isinstance(file_obj,dict): raise InputError("The uploaded file could not be read.")
  name=os.path.basename(str(file_obj.get("name") or "file"))
  ext=os.path.splitext(name)[1].lower()
  if ext not in FILE_TYPES:
    raise InputError(f"{name} is not a supported file type. Please use {', '.join(FILE_TYPES)}.")
  encoded=str(file_obj.get("data") or "").partition(",")[2]
  if len(encoded)>MAX_FILE_BYTES*4/3+4:
    raise InputError(f"{name} is too large. The limit is {MAX_FILE_BYTES//(1024*1024)} MB.")
  try: content=base64.b64decode(encoded,validate=True)
  except (binascii.Error,ValueError): raise InputError(f"{name} could not be read.")
  if ext==".docx": return docx2text(content,name)
  if ext==".txt": return decode_text(content,name)
  return html2text(content)


def decode_text(content,name="The file"):
  if content.startswith((b"\xff\xfe",b"\xfe\xff")): encodings=["utf-16"]
  else: encodings=["utf-8-sig","cp1256"] #cp1256 is the usual Windows encoding for Arabic
  for encoding in encodings:
    try: return content.decode(encoding).replace("\r\n","\n")
    except UnicodeDecodeError: continue
  raise InputError(f"{name} is not a readable text file. Please save it as UTF-8.")


W="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC_FALLBACK="{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"

def docx2text(content,name="The file"):
  """Body text, one line per paragraph, table cells included. Tracked changes are read as accepted."""
  try:
    with zipfile.ZipFile(io.BytesIO(content)) as zip_obj:
      if zip_obj.getinfo("word/document.xml").file_size>MAX_DOCX_XML_BYTES: raise InputError(f"{name} is too large.")
      root=ET.fromstring(zip_obj.read("word/document.xml"))
  except (zipfile.BadZipFile,KeyError,ET.ParseError,RuntimeError,NotImplementedError):
    raise InputError(f"{name} is not a readable Word document.")
  paras=[]
  def walk(node,cur_para):
    for child in node:
      if child.tag==W+"p":
        new_para=[]
        paras.append(new_para)
        walk(child,new_para)
      elif child.tag in (W+"del",W+"moveFrom",MC_FALLBACK): continue
      elif cur_para is not None and child.tag==W+"t": cur_para.append(child.text or "")
      elif cur_para is not None and child.tag==W+"tab": cur_para.append(" ")
      elif cur_para is not None and child.tag in (W+"br",W+"cr"): cur_para.append("\n")
      elif cur_para is not None and child.tag==W+"noBreakHyphen": cur_para.append("-")
      else: walk(child,cur_para)
  walk(root,None)
  return "\n".join("".join(v) for v in paras if "".join(v).strip())


BLOCK_TAGS=["address","article","blockquote","caption","dd","div","dl","dt","figcaption","figure","h1","h2","h3","h4","h5","h6",
  "hr","li","main","ol","p","pre","section","table","td","th","title","tr","ul"]
NOISE_TAGS=["script","style","noscript","template","svg","head","nav","aside","form","button","select","iframe"]

def html2text(content,encoding=None):
  """Main text of a page, one line per block. Menus, sidebars, forms, page header and footer are left out."""
  soup=BeautifulSoup(content,"html.parser",from_encoding=encoding if isinstance(content,bytes) else None)
  root=soup.find("main") or soup.find(attrs={"role":"main"}) or soup.body or soup
  for tag in root.find_all(NOISE_TAGS): tag.decompose()
  for tag in root.find_all(["header","footer"]):
    if tag.find_parent(["article","main"]) is None: tag.decompose()
  for text_node in root.find_all(string=True):
    if type(text_node).__name__!="NavigableString": text_node.extract() #comments, doctype
    else: text_node.replace_with(re.sub(r"\s+"," ",text_node))
  for tag in root.find_all("br"): tag.replace_with("\n")
  for tag in root.find_all(BLOCK_TAGS):
    tag.insert_before("\n")
    tag.insert_after("\n")
  lines=[re.sub(r"\s+"," ",v).strip() for v in root.get_text().split("\n")]
  return "\n".join(v for v in lines if v)


#================== Web pages ==================
def get_public_ip(host,port):
  """Resolve the host, and refuse addresses inside the server's own network."""
  try: infos=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
  except (socket.gaierror,UnicodeError): raise InputError(f"The address {host} was not found.")
  ips=[info[4][0] for info in infos]
  for ip in ips:
    ip_obj=ipaddress.ip_address(ip.split("%")[0])
    ip_obj=getattr(ip_obj,"ipv4_mapped",None) or ip_obj
    if not ip_obj.is_global or ip_obj.is_multicast: raise InputError(f"{host} is not a public web address.")
  return ips[0]


def open_page(url):
  """Connect to the exact IP that was checked, so a second DNS answer can't point somewhere else."""
  try:
    parts=urlsplit(url)
    host,port=parts.hostname,parts.port
  except ValueError: raise InputError(f"{url} is not a valid web address.")
  if parts.scheme not in ("http","https") or not host: raise InputError(f"{url} is not a valid web address.")
  port=port or (443 if parts.scheme=="https" else 80)
  ip=get_public_ip(host,port)
  timeout=urllib3.Timeout(connect=PAGE_TIMEOUT,read=PAGE_TIMEOUT)
  if parts.scheme=="https":
    pool=urllib3.HTTPSConnectionPool(ip,port,timeout=timeout,cert_reqs="CERT_REQUIRED",ca_certs=certifi.where(),
      server_hostname=host,assert_hostname=host)
  else: pool=urllib3.HTTPConnectionPool(ip,port,timeout=timeout)
  target=(parts.path or "/")+("?"+parts.query if parts.query else "")
  headers={"Host":parts.netloc.rpartition("@")[2],"User-Agent":"Mozilla/5.0","Accept":"text/html,text/plain","Accept-Encoding":"gzip"}
  return pool.urlopen("GET",urllib3.util.parse_url(target).url,headers=headers,redirect=False,retries=False,
    preload_content=False,assert_same_host=False)


def read_web_page(url):
  if not isinstance(url,str): raise InputError("The web address could not be read.")
  if "://" not in url: url="https://"+url
  start_time=time.monotonic()
  try:
    for _ in range(MAX_REDIRECTS+1):
      response=open_page(url)
      location=response.headers.get("Location")
      if response.status in (301,302,303,307,308) and location:
        response.close()
        url=urljoin(url,location)
        continue
      break
    else: raise InputError(f"{url} redirects too many times.")
    try:
      if response.status!=200: raise InputError(f"{url} could not be opened (status {response.status}).")
      content_type=response.headers.get("Content-Type","text/html").lower()
      if not content_type.startswith(("text/html","application/xhtml","text/plain")):
        raise InputError(f"{url} is not a web page. To use a document, download it and use the File Pair tab.")
      content=b""
      for chunk in response.stream(65536,decode_content=True):
        content+=chunk
        if len(content)>MAX_PAGE_BYTES: raise InputError(f"{url} is too large.")
        if time.monotonic()-start_time>PAGE_TOTAL_TIMEOUT: raise InputError(f"{url} took too long to load.")
    finally: response.close()
  except urllib3.exceptions.HTTPError: raise InputError(f"{url} could not be opened.")
  if content_type.startswith("text/plain"): return decode_text(content,url)
  charset=re.search(r"charset=[\"']?([\w-]+)",content_type)
  return html2text(content,charset.group(1) if charset else None)
