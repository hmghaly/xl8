import logging
from logging.handlers import RotatingFileHandler
#logging.basicConfig(filename='app.log', encoding='utf-8', level=logging.DEBUG)

import os, sys, json, time, re, copy, base64, io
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

from input_utils import InputError, get_text_pair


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
  return send_from_directory(app.root_path, "index.html")


#QA lists: Arabic warnings and normative terminology, maintained in a published Google Sheet
normative_wb_path="https://docs.google.com/spreadsheets/d/e/2PACX-1vSpf4wpYxSkFFC84xMNFFVM_LKWtQo8wIchL8sksiNSQLZktwPTnLW9jmF2jVpv4gORd9gD9QtcrTGZ/pub?output=xlsx"
qa_param_list=[]


def load_qa_params(wb_path=normative_wb_path):
  response=requests.get(wb_path,timeout=15)
  response.raise_for_status()
  normative_wb=get_wb_data_dict(io.BytesIO(response.content))

  ar_warning_list=[(it0["note"],it0["word"]) for it0 in normative_wb["arabic_warnings"]]
  normative_list=[(it0["en"],it0["ar"]) for it0 in normative_wb["normative"]]

  warning_src_inv_dict0,warning_trg_inv_dict0=qa_list_inv(ar_warning_list)
  normative_src_inv_dict0,normative_trg_inv_dict0=qa_list_inv(normative_list,include_self=True)

  return [
    {"src_inv_dict":{},"trg_inv_dict":warning_trg_inv_dict0,"qa_type":"warning"},
    {"src_inv_dict":normative_src_inv_dict0,"trg_inv_dict":normative_trg_inv_dict0,"qa_type":"matching"}
  ]


#Load the QA lists once. If the sheet can't be read, the app keeps running and the next call tries again
def get_qa_params():
  global qa_param_list
  if not qa_param_list:
    try: qa_param_list=load_qa_params()
    except Exception: app.logger.exception("Could not load the QA lists")
  return qa_param_list


@app.route('/align_api', methods = ['POST',"GET"])
def align_api():
  out_dict={}
  out_dict["message"]="success"
  if request.method == 'POST':
      posted_data=request.data.decode("utf-8")
      posted_data_dict=json.loads(posted_data)
      out_dict["data"]={k:v for k,v in posted_data_dict.items() if k not in ("src_file","trg_file")} #don't send the files back
      src_text_input=posted_data_dict.get("src_text_input","")
      trg_text_input=posted_data_dict.get("trg_text_input","")
      bitext_input=posted_data_dict.get("bitext_input","")
      try: text_pair=get_text_pair(posted_data_dict) #from the file or web page fields
      except InputError as ex:
        out_dict["input_error"]=str(ex)
        return json.dumps(out_dict)
      if text_pair: src_text_input,trg_text_input=text_pair
      if src_text_input and trg_text_input: out_dict["align_output"]=content_align(src_text_input,trg_text_input)
      elif bitext_input:
        cur_qa_params=get_qa_params()
        if not cur_qa_params: out_dict["notice"]="Terminology and Arabic warning checks were not applied: the QA lists could not be loaded."
        out_dict["align_output"]=bitext_process(bitext_input,cur_qa_params)

  return json.dumps(out_dict)


#Sentence Alignment Code
def trg_tokenize(txt):
  txt=clean_ar(txt)
  return general.tok_uc(txt)

def content_align(src_content,trg_content):
  align_params={}
  align_params["default_len_ratio"]=0.85
  align_params["src_tok_function"]=general.tok_uc
  align_params["trg_tok_function"]=trg_tokenize
  src_sents=ssplit(src_content,add_br=True)
  trg_sents=ssplit(trg_content,add_br=True)
  s_align=sent_align(src_sents, trg_sents,align_params)
  out_dict={"src":src_sents,"trg":trg_sents,"alignment":s_align.aligned_pairs}
  return out_dict


def bitext_process(bitext_str_input,qa_params):
  bitext_pairs=split_bitext_str(bitext_str_input,exclude_single=True)
  src_sents,trg_sents,aligned_pairs=[],[],[]
  for i0, a0 in enumerate(bitext_pairs):
    src_seg0,trg_seg0=a0
    src_sents.append(src_seg0)
    trg_sents.append(trg_seg0)
    cur_dict={}
    src_toks0,trg_toks0=tok(src_seg0),tok(trg_seg0)
    cur_qa_matches=qa_get_matching_list_from_params(qa_params,src_toks0,trg_toks0)
    prefix0=f'sent{i0}'
    qa_src_text,qa_trg_text=qa_matches2tags(cur_qa_matches,src_toks0,trg_toks0,prefix0)
    cur_dict["src"]={"text":qa_src_text,"ids":[i0]}
    cur_dict["trg"]={"text":qa_trg_text,"ids":[i0]}
    aligned_pairs.append(cur_dict)
  out_dict={"src":src_sents,"trg":trg_sents,"alignment":aligned_pairs}
  return out_dict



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