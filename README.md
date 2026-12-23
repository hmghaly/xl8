# ARBSQ XL8

AI-assisted translation and multilingual content QA. The backend is a Flask app
served by Waitress.

## Requirements

- Python 3.12 or newer
- Git

## Setup

```bash
git clone https://github.com/hmghaly/xl8
cd xl8

# The shared library. The folder must be named code_utils.
git clone https://github.com/hmghaly/word_align code_utils

python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

`code_utils` is the [word_align](https://github.com/hmghaly/word_align)
repository checked out under another name. It is not part of this repository and
Git ignores the folder. These steps were tested with word_align commit `8a1b1ed`.
If a later version breaks something, return to that one with
`git -C code_utils checkout 8a1b1ed`.

## Configuration

`xl8.py` reads these environment variables. All are optional: the app starts
without them, and no current route uses them.

| Variable | Purpose |
| --- | --- |
| `chatgpt_api_key` | OpenAI API key |
| `chatgpt_api_key2` | Second OpenAI API key |
| `deepseek_api_key` | DeepSeek API key |

Set them in your shell before starting the app, for example
`export chatgpt_api_key=...`. The app does not load a `.env` file. Never commit
key values.

The app listens on port 4000 on this machine only, for use behind a reverse
proxy. Set `XL8_HOST=0.0.0.0` to listen on all network interfaces.

## Run

Run from the repository folder with the virtual environment active:

```bash
python xl8.py
```

Startup takes a few seconds and prints `serving app`. In another terminal:

```bash
curl http://localhost:4000/client-ip
# {"ip": "127.0.0.1"}
```

| Route | Returns |
| --- | --- |
| `/` | The web page (`index.html`) |
| `/align_api` | The aligned segments, for the fields the page posts |
| `/client-ip` | The caller's IP address |
| `/assets/<path>` | Files from `assets/` |

The page accepts pasted source and target text, pasted bitext, a pair of public
web pages, or a pair of files (`.docx`, `.txt`, `.html`). The limits are at the
top of `input_utils.py`.

### The previous version

```bash
python xl8-old.py
```

It uses the same port, so stop `xl8.py` first. It downloads its term list from
Google Sheets at startup and does not start without access to
`docs.google.com`.

### Restarting on a Linux server

`python restart.py` force-kills every process whose command line contains
`xl8.py`, then starts the app again in the background.

## Other scripts

`align_test.py` is an experiment that these steps do not cover. It also needs
`torch`, `transformers`, `spacy`, downloaded models, and `data/ar_count.txt`,
which is not in this repository.
