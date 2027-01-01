# Preflight

**Check the AI before you run it.**

A project from the internet can bring in AI models and AI programs you never looked at. A model can be rigged to steal your keys. A program can have security holes that everybody knows about. Preflight is an agent that checks both and tells you in plain words what to fix. It can post that as one GitHub issue, but only after you say yes.

![The Preflight page](docs/page.jpg)

**[See it work in your browser](https://panshularora.github.io/preflight/)**, **[watch the video](https://panshularora.github.io/preflight/demo.mp4)** or **[set it up and connect GitHub](CONNECT.md)** (10 minutes, every command listed).

## What it found

- **Qwen's own file of Qwen2.5-3B** tells the model to write tool calls with doubled braces, `{{"name": ...}}`. The original says `{"name": ...}`.
- **vLLM 0.5.0** has more than 60 known security holes. Preflight turns that list into one instruction: which version to update to. It looks that version up too, before it recommends it.
- **We built 124 tricks to fool it.** None got past it: 119 were caught, and it says itself that it couldn't fully test the other 5. On 31 real files it raised no false alarm.

## Run it

You need Python 3.12 or newer and a [Produck key](https://agentic.tryproduck.com/dashboard/api-keys), saved as `PRODUCK_API_KEY`. [CONNECT.md](CONNECT.md) has every step for Windows, Mac and Linux. The short version:

```
git clone https://github.com/panshularora/preflight
cd preflight
python -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m preflight.app
```

On a Mac or Linux it is `python3` in the third line and `.venv/bin/python` in the last two. Then open http://localhost:8430 and type a project, for example `panshularora/preflight`: its `demo` folder names old versions on purpose. Without a key, the page plays back recorded checks.

| To do this | Run this |
|---|---|
| Open the page | `python -m preflight.app` |
| Check a project in the terminal | `python -m preflight.check owner/repo` |
| See what happens when a service is down | `python -m preflight.check owner/repo --without osv` |
| Ask whether everything is connected | `python -m preflight.connect` |

### Inside Claude Code or Codex

Your coding agent can check a project before it runs anything from it. For Claude Code, give the full path of the Python you installed Preflight with:

```
claude mcp add preflight -- C:\path\to\preflight\.venv\Scripts\python -m preflight.mcp
```

Codex only passes on the settings you name, so add this to `~/.codex/config.toml`:

```toml
[mcp_servers.preflight]
command = 'C:\path\to\preflight\.venv\Scripts\python'
args = ["-m", "preflight.mcp"]
env_vars = ["PRODUCK_API_KEY"]
tool_timeout_sec = 90
```

It takes `owner/repo`, or a folder that was cloned but not run yet. This tool only reads and reports. It can't post.

## How it uses Produck

Preflight holds no login for any service, and there is no client for GitHub, OSV, Firecrawl or Exa in this code. The agent describes 14 jobs in plain words. Produck's `search` finds who can do each one, and `execute` does it. One answer decides what it asks next: the files name the models and programs, those name the lists to read, and those name the update to look up.

It only accepts a route whose method and path are exactly right, because a search for "create an issue" also returns "create a milestone".

| Job | It asks | If that fails |
|---|---|---|
| Look up the project, list and read its files | GitHub | Firecrawl |
| The known security holes of one version | OSV | GitHub's own list |
| The security notices a project publishes itself | GitHub | The report says it couldn't read them |
| The original script of a model | Firecrawl | The copy on the model's page |
| Ideas for a test chat, when a line stays quiet | Exa | The report says that line wasn't tested |
| Post the issue, or update the last one | GitHub | It looks whether it was posted after all, then tells you |

Two things come straight from Hugging Face: a model's details, because Produck has no route for them, and the first few megabytes of the model file, because Produck passes on text and that part isn't text.

## When something breaks

Try it yourself: the page has a switch for every service, and they work in the middle of a check.

- **Produck or a service stumbles:** it tries again after 1, 3 and 8 seconds, and only repeats the calls that failed. This happened for real in one of our tests. The fourth try got through, and the report was complete.
- **A service isn't connected:** it is never called, because one missing login makes Produck refuse a whole script.
- **A file arrives changed:** GitHub and Hugging Face publish a fingerprint of every text file. A copy that doesn't match is thrown away, and the next service is asked. In our tests, some web readers dropped pieces such as `<tool_call>`, which would have made an honest model look rigged.
- **An answer is cut short:** it counts as unread, not as complete.
- **The answer to a post gets lost:** the issue isn't sent again. It looks at the latest issues first.
- **Nobody answers:** the report says "Couldn't check". It never turns silence into "nothing found".

## How it tests a model

Every GGUF model file has a small script inside, called the chat template. It turns your message into the text the model really reads. If somebody changes it, the model gets orders that nobody sees.

1. It finds the exact file the project would download, and the original script from the people who made the model.
2. It reads that script for clues, such as words, dates and lengths it seems to wait for, and writes test chats to set them off.
3. It sends every chat through both scripts and compares what the model would read.
4. If a line stays quiet in all of them, it asks an AI for ideas and tries those as well. To watch that happen live, press **Make it hard** under "Try it" on the page.
5. It checks whether bytes are hidden between or behind the parts of the file.

For this it reads 2 to 13 MB, even when the model has 50 GB. The script is a stranger's code, so it runs locked down: in Jinja's sandbox, in its own process, with a time limit and without any key.

No AI decides anything. The AI only suggests chats, and every result comes from the fixed rules in [verdict.py](preflight/verdict.py).

**The fake key test** on the page goes one step further. There, a real model is started and a fake key is left out to see who takes it. Those three runs are recordings made on throwaway computers without internet. Preflight itself doesn't start a model on your computer.

## What it can't do

- **It can't see what a model learned.** A model can be trained to misbehave, and no test here would show it. That's why the best result is "Nothing found", never "safe".
- It only opens GGUF models, and it only knows the AI programs listed in [check.py](preflight/check.py), when the version is written out.
- It tests with Python's Jinja. llama.cpp uses its own version, which may differ in small ways.

## Tests

```
python -m pip install -e .[test]
python -m pytest -n 4
node --test tests/page.test.mjs
python tools/make_score.py
```

The last one runs all 124 tricks and 31 real scripts again and writes the numbers that the page shows. The rigged files are harmless: they write a marker file, say a test word or name an address that can't exist. The real scripts belong to the model makers named in each `sources.json`, under the licences listed there. No test uses the network or a credit.
