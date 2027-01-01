# Set up Preflight and connect your GitHub

Follow these steps from top to bottom. It takes about 10 minutes. At the end, the agent checks a real project and can post what it found as an issue on GitHub. It only posts after you press yes.

Every step has the command for **Windows** (PowerShell) and for a **Mac or Linux** (Terminal). Copy one block at a time.

## 1. Check that you have Python and Git

You need Python 3.12 or newer.

Windows:

```powershell
python --version
git --version
```

Mac or Linux:

```bash
python3 --version
git --version
```

If one is missing, get it from [python.org](https://www.python.org/downloads/) or [git-scm.com](https://git-scm.com/downloads), then open a new terminal.

## 2. Get the code

Windows:

```powershell
git clone https://github.com/panshularora/preflight
cd preflight
python -m venv .venv
.venv\Scripts\python -m pip install -e .
```

Mac or Linux:

```bash
git clone https://github.com/panshularora/preflight
cd preflight
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

Stay in this folder and in this window for the rest of the steps.

## 3. Get a Produck key and save it

1. Open the [Quackathon page](https://agentic.tryproduck.com/hackathon/quack) and sign in with GitHub.
2. Open [API keys](https://agentic.tryproduck.com/dashboard/api-keys), make a new key and copy it.
3. Run the command below and paste the key when it asks. Nothing shows while you paste. That is normal.

Windows:

```powershell
$env:PRODUCK_API_KEY = [Net.NetworkCredential]::new('', (Read-Host 'Paste your Produck key' -AsSecureString)).Password
[Environment]::SetEnvironmentVariable('PRODUCK_API_KEY', $env:PRODUCK_API_KEY, 'User')
```

Mac or Linux (only this window remembers it, so do it again in a new one):

```bash
read -rs PRODUCK_API_KEY && export PRODUCK_API_KEY
```

Never put the key in a chat, a screenshot or a file in this folder.

## 4. Connect your GitHub

**Read this first.** GitHub will ask you to authorize **Composio**. That is the company that keeps these logins for Produck. The login can cover everything in your account: it can read and change all your repos, private ones included. GitHub shows you the exact list before you agree. Composio also had a [break-in in May 2026](https://composio.dev/blog/composio-may-2026-security-incident), and says it has rebuilt its security since.

So use a GitHub account that has **nothing private in it**. Any account will do, because anyone can open an issue on a public project. And disconnect it when you are done (step 8).

1. Open your [Produck dashboard](https://agentic.tryproduck.com/dashboard) and go to **Connections**. It has to be the same Produck account that your key is from.
2. Find **GitHub** and press connect.
3. On GitHub's page, look at the account name first. If it's the wrong one, choose "Use a different account".
4. Read the list. Press **Authorize** if you agree.

## 5. Check that it worked

Windows:

```powershell
.venv\Scripts\python -m preflight.connect
```

Mac or Linux:

```bash
.venv/bin/python -m preflight.connect
```

This only asks. It changes nothing. You want to see this, with your own name:

```
  GitHub     connected as your-name        reads projects, and posts the issue after your yes
```

If it says "not connected", go back to step 4. If it says the key isn't accepted, go back to step 3.

## 6. Start it and check a project

Windows:

```powershell
.venv\Scripts\python -m preflight.app
```

Mac or Linux:

```bash
.venv/bin/python -m preflight.app
```

1. Open http://localhost:8430 in your browser and click **Your repo** in the menu.
2. Type `panshularora/preflight` and press **Check it**. Its `demo` folder names old versions on purpose, so there is something to find.
3. Watch it work. The first check takes up to a minute or two, because it opens real model files.

Want to see it ask an AI for help? Click **Try it** in the menu and press **Make it hard**.

## 7. Post the issue

1. Scroll down to **The issue it wrote** and read it.
2. Press **Yes, post it**. Nothing is posted before that.
3. Open the link it shows you. The issue is on GitHub now, under your name.

Check the same project again and it remembers that issue, so it never posts the same thing twice.

## 8. Disconnect when you are done

Do all three, because the first one alone may not cancel the access:

1. Produck, **Connections**: disconnect GitHub.
2. GitHub, [Authorized OAuth Apps](https://github.com/settings/applications): revoke Composio.
3. Produck, [API keys](https://agentic.tryproduck.com/dashboard/api-keys): delete the key.

To stop Preflight, press Ctrl+C in the terminal.

## For the team: hand it in

1. Open the [Quackathon page](https://agentic.tryproduck.com/hackathon/quack) and sign in. Make a team or join it there.
2. One of you fills in the form and presses submit. The deadline is **1 January 2027, 8 PM IST**.

| If the form asks for | Paste this |
|---|---|
| Name | Preflight |
| In one line | An agent that checks the AI in a project before you run it, and tells you in plain words what to fix. |
| Code | https://github.com/panshularora/preflight |
| Live page | https://panshularora.github.io/preflight/ |
| Video | https://panshularora.github.io/preflight/demo.mp4 |

## If something goes wrong

| You see | Do this |
|---|---|
| `There is no Produck key` | Do step 3 again, in this window. |
| `Produck doesn't accept this key` | Make a new key and do step 3 again. |
| `GitHub: not connected` after you connected it | The key is from another Produck account. Use one from the account where you connected GitHub. |
| `address already in use` | Preflight is already running. Open http://localhost:8430, or add `--port 8431` to the command. |
| `Produck isn't answering right now` | Wait a minute and try again. Preflight has already tried four times by itself. |
| Everything else | Run the same check in the terminal to see each step: `python -m preflight.check panshularora/preflight`, with the same Python as above. |
