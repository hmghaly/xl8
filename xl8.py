import logging
from logging.handlers import RotatingFileHandler
#logging.basicConfig(filename='app.log', encoding='utf-8', level=logging.DEBUG)

import os, sys, json, time, re, copy, base64
import requests
from itertools import groupby
import pandas as pd


from code_utils.general import *
from code_utils.web_lib import *
from code_utils.backend_utils import *
from code_utils.pandas_utils import *
from code_utils.align_utils import *
from code_utils.arabic_lib import *
from code_utils.qa_utils import *
from code_utils.classification_utils import *
from code_utils.ai_utils import *


chatgpt_api_key=os.environ.get('chatgpt_api_key')
chatgpt_api_key2=os.environ.get('chatgpt_api_key2')
deepseek_api_key=os.environ.get('deepseek_api_key')


from flask import Flask, redirect, url_for, request,render_template, send_file, send_from_directory
#from werkzeug.middleware.proxy_fix import ProxyFix
from flask import jsonify
from werkzeug.exceptions import HTTPException


app = Flask(__name__)


#Errors are logged on the server only, never sent to visitors.
#The file is outside the web folder so it can't be downloaded, and it is needed
#because stderr is lost when the app is started by restart.py
def setup_error_log():
  log_fpath=os.environ.get("XL8_LOG_FILE") or os.path.expanduser("~/.xl8/error.log")
  logger=app.logger #accessing it first keeps Flask's own stderr handler
  try:
    log_dir=os.path.dirname(os.path.abspath(log_fpath))
    os.makedirs(log_dir,mode=0o700,exist_ok=True)
    file_handler=RotatingFileHandler(log_fpath,maxBytes=5_000_000,backupCount=3,encoding="utf-8")
  except OSError:
    logger.exception("Cannot open the error log %s, logging to stderr only",log_fpath)
    return
  file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
  logger.addHandler(file_handler)

setup_error_log()

from werkzeug.middleware.proxy_fix import ProxyFix

app.wsgi_app = ProxyFix(
    app.wsgi_app,
    x_for=1,
    x_proto=1,
    x_host=1
)


@app.route("/client-ip")
def client_ip():
    return {"ip": request.remote_addr}  


# @app.route("/debug-ip")
# def debug_ip():
#     return {
#         "remote_addr": request.remote_addr,
#         "x_forwarded_for": request.headers.get("X-Forwarded-For"),
#         "x_real_ip": request.headers.get("X-Real-IP"),
#         "access_route": request.access_route
#     }


# @app.route("/debug-headers")
# def debug_headers():
#     return {
#         "all_headers": dict(request.headers),
#         "remote_addr": request.remote_addr,
#         "environ_x_forwarded_for": request.environ.get("HTTP_X_FORWARDED_FOR")
#     }


@app.route('/assets/<path:path>')
def serve_file(path):
    return send_from_directory('assets', path)  


@app.errorhandler(Exception)
def exception_handler(error):
  out={}
  if isinstance(error,HTTPException) and (error.code or 500)<500: #e.g. 404, nothing to investigate
    out["error_code"]=error.code
    out["error_string"]=error.name
  else:
    app.logger.error("Error on %s %r",request.method,request.path,exc_info=error)
    out["error_code"]=500
    out["error_string"]="Internal Server Error"
  return json.dumps(out)


@app.route('/')
def home_page():
  out_dict={}
  out_dict["message"]="success"
  #with open("index.html") as fopen: content0=fopen.read()
  return json.dumps(out_dict)

  #index_file_dom=DOM(read_file("index.html"))
  #home_repl_dict={".page":""}
  #return content0

  #return read_file("index.html") #json.dumps(out_dict)



if __name__ == '__main__':
  from waitress import serve
  #Only reachable from this machine (e.g. through Apache) unless XL8_HOST says otherwise
  host=os.environ.get("XL8_HOST") or "127.0.0.1"
  print(f"serving app on {host}:4000")
  serve(
      app,
      host=host,
      port=4000,
      trusted_proxy="127.0.0.1",
      trusted_proxy_headers={
          "x-forwarded-for",
          "x-forwarded-proto",
          "x-forwarded-host"
      }
  )
  #app.run()

# from flask import Flask, request
# from werkzeug.middleware.proxy_fix import ProxyFix

# app = Flask(__name__)

# # Trust exactly one proxy: Apache on localhost
# app.wsgi_app = ProxyFix(
#     app.wsgi_app,
#     x_for=1,
#     x_proto=1,
#     x_host=1
# )

# @app.route("/client-ip")
# def client_ip():
#     return {"ip": request.remote_addr}  