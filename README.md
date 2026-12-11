<div align="center">

# AI Workspace

**Put Claude Code, Codex and Antigravity side by side and let them build, check and fix each other's work.**

Free and open source. Runs on the AI subscriptions you already have. No API keys and no per-use fees.

[![License: MIT](https://img.shields.io/badge/license-MIT-2563EB.svg)](LICENSE)
![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB)
![No API keys](https://img.shields.io/badge/API%20keys-not%20needed-16A34A)

[**Download**](https://github.com/kishmath-sys/ai-lab/releases/latest) &nbsp;·&nbsp; [Quick start](#quick-start) &nbsp;·&nbsp; [How it works](#how-it-works) &nbsp;·&nbsp; [Privacy](#privacy-and-safety) &nbsp;·&nbsp; [FAQ](#faq)

<img src="docs/screenshots/workspace.png" alt="AI Workspace showing Codex, Claude Code and Antigravity panels side by side after a finished run, with the relay flow and the app's own checks" width="900">

</div>

## What it does

You type one request. One AI researches, another builds the files, and a third checks the work and sends it back if something is wrong. Each AI gets its own panel, so you can watch it work, send it a message, pause it or stop it. Finished files land in your project folder along with a record of what the app checked.

It works for almost anything: course materials, research reports, coding projects, email drafts, pages for a course site, or just asking several AIs the same question and comparing answers.

## Features

| | |
|---|---|
| **Panels or canvas** | Claude Code, Codex and Antigravity (plus optional GitHub Copilot) side by side, or as movable cards on a canvas with arrows showing how work flows |
| **Flows you choose** | Relay (research, build, check), discussion, draft and merge, team, or open chat. Rearrange steps in the flow builder |
| **Team mode** | A leader AI splits a big job into tasks, the others work on them at the same time, and the leader combines the parts |
| **They check each other** | The checker approves or sends work back, and a reviewer that fails or won't decide stops and asks you. The app also runs its own checks (files made, accessibility scan, tests), keeps the proof, and says plainly when a check couldn't run |
| **Templates** | Course materials, research, vibe coding, team project, open chat, email drafting, course site content (D2L Brightspace, Canvas, Moodle, Blackboard), blank |
| **Privacy check** | Before every prompt, finds names near grades, emails, phone numbers and ID numbers so you can remove or replace them. Runs only on your computer |
| **Drag and drop** | Drop files or images onto the request box, paste a screenshot with Ctrl+V, or drop a folder to link it |
| **Open chat discussions** | The AIs discuss a question for the number of rounds you pick, then one of them writes a summary that's saved as a file |
| **Project recaps** | A one-page recap of each project, updated after every run, that you can bring into new projects |
| **Batch runs** | One run for each file in a folder or each line of a list, each saved in its own folder |
| **Linked folders and notes** | Give a project read-only access to a folder, and standing instructions every AI follows |
| **Usage awareness** | Usage left for each AI, usage per run, a lighter-model switch, and automatic handoff to a backup AI when one runs low |
| **Undo points** | A snapshot before every run, so you can roll back with one click |
| **Windows notifications** | A pop-up when a run finishes or an AI needs you, so you can work in other windows |
| **Accessible** | Checked against WCAG 2.1 AA on every screen: keyboard use throughout, screen reader announcements, high contrast mode |
| **Extras** | Simple Word copies of HTML pages (text, headings, lists and tables), email drafts that open in Outlook unsent, and Remove project with a Recycle Bin option |
| **Practice mode** | Stand-in AIs let you learn the app without spending any usage |
| **One-click updates** | Download a newer release and press Install update |

## Screenshots

<table>
<tr>
<td width="50%"><img src="docs/screenshots/privacy-check.png" alt="Privacy check dialog listing a student name, an email address and a grade, each with Remove, Replace or Keep choices, and a preview of what the AIs will see"><br><sub><b>Privacy check</b> before anything is sent</sub></td>
<td width="50%"><img src="docs/screenshots/batch.png" alt="A batch run over three files in a linked folder, two verified and one in progress, with the Codex panel working"><br><sub><b>Batch run</b> over a linked folder</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/new-project.png" alt="New project screen with seven templates, add-ons such as accessibility scan and privacy check, and the AIs to include"><br><sub><b>Templates</b> and add-ons for each project</sub></td>
<td width="50%"><img src="docs/screenshots/flow-builder.png" alt="Flow builder showing the steps of a relay flow and which AI does each step"><br><sub><b>Flow builder</b> to choose who does what</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/files.png" alt="Files view listing the project files, a preview of the finished lesson page and undo points"><br><sub><b>Files, proof and undo points</b></sub></td>
<td width="50%"><img src="docs/screenshots/usage.png" alt="Usage view with the usage left for each AI and backup settings"><br><sub><b>Usage left</b> and backups</sub></td>
</tr>
</table>

<sub>Screenshots were taken in practice mode with stand-in AIs and a made-up project.</sub>

## Quick start

### What you need

- Windows 10 or 11, with Google Chrome or Microsoft Edge
- [Python](https://www.python.org/downloads/) 3.10 or newer (from python.org or the Microsoft Store)
- At least one AI subscription you already use:
  - **Claude Code** with a Claude Pro or Max plan
  - **Codex** with a ChatGPT plan that includes it
  - **Antigravity** with a Google account
  - **GitHub Copilot** (optional, Copilot Free works)

The installer gets Node.js, Claude Code and Codex for you if they are missing. Install Antigravity from [antigravity.google](https://antigravity.google/cli) first. Copilot can be added later from Settings.

### Install

1. Download the **AI-Workspace** zip from the [latest release](https://github.com/kishmath-sys/ai-lab/releases/latest). You can also use the green **Code** button on this page, then **Download ZIP**.
2. Unzip it and open the folder. Click the address bar, type `cmd` and press Enter.
3. Type `py -3 install.py` and press Enter. If Windows says `'py' is not recognized`, type `python install.py` instead.

The installer copies AI Workspace to `C:\ai-workspace`, adds anything missing, makes a desktop shortcut and runs a self test. It works with Smart App Control turned on, because there is no unsigned .exe or PowerShell script.

### Sign in once

Open a command window and sign in to each AI you plan to use:

| AI | Type this | Sign in with |
|---|---|---|
| Claude Code | `claude` | Your Claude Pro or Max account |
| Codex | `codex login` | Your ChatGPT account |
| Antigravity | `agy` | Your Google account |
| Copilot (optional) | `copilot login`, or Settings then Sign in to Copilot | Your GitHub account |

Then open **AI Workspace** from your desktop and press **Settings, Check sign-ins**.

New to it? Turn on **Practice mode** in Settings first. Stand-in AIs answer, so you can try every feature without using any of your plan.

### Updating

Download the newer AI-Workspace zip into your Downloads folder. AI Workspace notices it and shows an **Install update** button. Press it and the app reopens on the new version with your projects and settings kept.

## How it works

```mermaid
flowchart LR
    A[Your request] --> B[Privacy check<br/>on your computer]
    B --> C[Codex<br/>researches]
    C --> D[Claude Code<br/>builds the files]
    D --> E[Antigravity<br/>checks the work]
    E -- changes needed --> D
    E -- approved --> F[App's own checks<br/>files, accessibility, tests]
    F --> G[Files and proof<br/>in your project folder]
```

AI Workspace is a small app that runs on your computer. A Python server listens only on your own machine (127.0.0.1, with a private token), and the window opens as its own app window in Chrome, or Edge if Chrome isn't installed. That window uses a private browser profile that is never signed in to any account. It starts each AI's official command-line tool and talks to it through the open [Agent Client Protocol](https://agentclientprotocol.com) (Codex through codex-acp, Antigravity through `agy acp`, Copilot through `copilot --acp`) or through Claude Code's own streaming mode.

Because those official tools sign in with your own subscriptions, there are no API keys and nothing is billed per use. AI Workspace removes API key settings from each tool's environment before starting it, so a stray key cannot cause charges. You can pick any order of AIs and steps; the diagram shows the default relay.

## Privacy and safety

- **Nothing goes to us.** There is no AI Workspace server, account, analytics or tracking. Your prompts and files go only to the AI tools you turn on, under those companies' own terms.
- **Privacy check.** Every prompt and attachment is scanned on your computer before it is sent. It is a pattern check, not a guarantee, so read what it shows you.
- **What the AIs may do.** Choose *On their own*, *Ask me first* or *Plan only* for each project in the flow builder, and roll back any run with an undo point. Plan only saves nothing, and Ask me first asks before changes.
- **What is enforced and what isn't.** Codex, Antigravity and Copilot are blocked from writing outside the project folder and from changing linked folders. Claude Code is limited to the project folder and linked folders by its own settings, and is told not to change linked folders. Commands an AI runs aren't fenced in by AI Workspace, so turn on **Ask before an AI runs a command** for a project if that matters, and link copies of anything important.
- **Batch runs with private details.** When a batch item's file has private details, the AIs get a copy with them replaced and can't read the linked originals during that item.
- **What "Checks passed" means.** The app's own checks catch common problems, such as no files made, accessibility errors or failing tests. Passing them doesn't prove the work is right, so look it over.
- **Your settings stay local** in `%APPDATA%\AI Workspace`. No passwords or keys are stored.

## Status

Version 1.1 is new. It passes its automated tests and click-through tests with stand-in AIs, and real-world use with each AI tool is just beginning. These command-line tools change often, so please [open an issue](https://github.com/kishmath-sys/ai-lab/issues) if something does not work.

## FAQ

**Is it really free?**
Yes. AI Workspace is free and open source under the MIT license. Each run uses part of the usage already included in your AI subscriptions, and the app shows how much.

**Do I need all three AIs?**
No. Choose the AIs for each project. One AI can build on its own, and two or more let them check each other.

**Why is there no .exe?**
Windows Smart App Control blocks programs that are not code signed. Python is signed, so running AI Workspace as a Python app works with that protection left on.

**Does it work on Mac or Linux?**
Not yet. The core is plain Python with no outside packages, so ports are welcome.

**What happened to AI Lab?**
AI Workspace replaces it. The last version of AI Lab is saved on the [`ai-lab-classic`](https://github.com/kishmath-sys/ai-lab/tree/ai-lab-classic) branch.

**Is this made by Anthropic, OpenAI, Google or GitHub?**
No. It is an independent project that uses their official tools.

## For developers

```
python -m pytest tests            # engine tests with stand-in AIs
python "AI Workspace.pyw"         # start the app
```

```
aiw/        Python server, AI connections, flows, batch runs, privacy check, updater
web/        The window: plain HTML, CSS and JavaScript
mock/       Stand-in AIs for practice mode and tests
tests/      Engine tests and click-through tests (Playwright)
install.py  Windows installer
```

No outside Python packages are needed to run it. python-docx adds Word copies, pypdf lets the privacy check read PDFs, and pytest runs the tests.

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Free to use, change and share.

Claude Code, Codex, Antigravity, GitHub Copilot and other product names belong to their owners. AI Workspace is not affiliated with or endorsed by them.
