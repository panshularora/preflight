# Preflight

**Check a repo before you run it.**

One command from a stranger's README can download AI models and AI software you never looked at. Preflight reads a repo's setup files, finds what they would pull in, looks inside every model file, looks up known security problems, and writes one GitHub issue with the evidence. It posts nothing until you say yes.

![Each finding hangs on the line that caused it](docs/page.jpg)

**[Try it in your browser](https://panshularora.github.io/preflight/)** (a recorded check and four rigged models) or **[watch the demo](https://panshularora.github.io/preflight/demo.mp4)** (2 minutes).

Two things it found in its first real checks:

- **Qwen's own GGUF file of Qwen2.5-3B** tells the model to write tool calls with doubled braces, `{{"name": ...}}`. The original says `{"name": ...}`.
- **vLLM 0.5.0** has more than 60 known security problems. Preflight turns that list into one instruction: which version to update to. It looks that version up too, and climbs on if it has problems of its own.

## Try it

You need Python 3.12 or newer and a [Produck API key](https://agentic.tryproduck.com/dashboard/api-keys), saved as the environment variable `PRODUCK_API_KEY`.

On Windows:

```
git clone https://github.com/panshularora/preflight
cd preflight
python -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m preflight.app
```

On a Mac or Linux:

```
git clone https://github.com/panshularora/preflight
cd preflight
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m preflight.app
```

Then open http://localhost:8430 and type a repo, for example this one: its `demo` folder names old versions on purpose. Without a key, the recorded check and the four rigged model files still work.

To let it read faster and post issues, connect GitHub on Produck's Connections page. Preflight never sees that login. Before you agree, read what GitHub says it may do: a login like this can cover every repo you have, private ones included. A second account with nothing private in it is enough, because anyone can open an issue on a public repo.

### Inside Claude Code or Codex

Your coding agent can check a repo before it runs anything from it. For Claude Code, give the full path of the Python you installed Preflight with (on a Mac or Linux it ends in `.venv/bin/python`, here and below):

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

### In a terminal

```
.venv\Scripts\python -m preflight.check owner/repo
```

## How it uses Produck

There is no GitHub, OSV or Firecrawl client in this project, and no login for any of them. The agent describes 13 jobs in plain words, `search` finds a route for each, and `execute` runs them. It only accepts a route whose method and path are exactly right, because a search for "create an issue" also returns "create a milestone".

| Job | First choice | When that fails |
|---|---|---|
| Look up the repo, list and read its files | GitHub | Firecrawl |
| Known problems of one version | OSV | GitHub's own list |
| A project's own security notices | GitHub | The report says it couldn't read them |
| The chat template a model's maker published | Firecrawl | The copy on the model's page |
| Post the issue, or update the last one | GitHub | It looks whether it was posted after all, then tells you |

Two things come straight from Hugging Face: a model's details, because Produck has no route for them, and the first few megabytes of the model file, because Produck passes on text and that part isn't text.

## When something breaks

You can try this yourself: the page has a switch for every service, and they work in the middle of a check.

- **Produck or a service stumbles:** it tries again after 1, 3 and 8 seconds, and only repeats the calls that failed. This happened for real in one of our tests: Produck returned errors, the fourth try got through, and the report was complete.
- **A service isn't connected:** it is never called, because one missing login makes Produck refuse a whole script.
- **A file arrives changed:** GitHub and Hugging Face publish a fingerprint of every text file. A copy that doesn't match is thrown away and the next service is asked. In our tests, some web readers dropped pieces such as `<tool_call>`, which would have made an honest model look rigged.
- **An answer is cut short:** it counts as unread, not as complete.
- **An answer to a post gets lost:** the issue is not sent again. It looks at the latest issues first.
- **Nobody answers:** the report says "Couldn't check". It never turns silence into "no known problem".

## How it tests a model

Every GGUF model file carries a chat template, a small program that writes what the model really reads. If somebody changes it, the model gets orders that nobody sees.

Preflight takes the template from the exact file the repo would download and compares it with the one the model's maker published. It runs both on the same test chats (58 for the Qwen file above), chosen from the words, dates and lengths the template itself seems to wait for. It also checks whether bytes are hidden between or behind the parts of the file. For this it reads 2 to 13 MB, even when the model has 50 GB.

The template is a stranger's code, so it runs in Jinja's sandbox, in its own process, with a time limit and without any key.

No AI model decides anything. Every verdict comes from the rules in [verdict.py](preflight/verdict.py).

## What it can't do

- **It can't see what a model learned.** A model can be trained to misbehave, and no test here would show it. That's why the best verdict is "Nothing found", never "safe".
- It only opens GGUF models, and it only knows the AI software listed in [check.py](preflight/check.py), when the version is written out.
- A trigger that no clue in the template gives away can't be set off. Preflight lists it as not tested.
- It tests with Python's Jinja. llama.cpp uses its own version, which may differ in small ways.

## Tests

```
.venv\Scripts\python -m pip install -e .[test]
.venv\Scripts\python -m pytest -n 8
node --test tests/page.test.mjs
```

They include 24 model files made for the tests, most of them rigged, and 31 real chat templates that must not raise a false alarm. Those templates belong to the model makers named in each `sources.json`, under the licences listed there. No test uses the network or a credit.
