# Changelog

## 1.4

Stabilization, following an outside review:
- Plan only never saves files an AI pastes into its reply; Ask me first asks first (runs and open chat)
- A check with no verdict is asked once more, then you decide; a reviewer that fails in draft and merge is never counted as approval
- "Checks passed" only when every check the project needs ran; otherwise "Not fully checked" with what didn't run
- Ask before an AI runs a command option; commands that run on their own are shown; permissions and add-ons editable in the flow builder
- Privacy check reads PDFs (pypdf); batch items with private details can't reach the linked originals
- Word copy renamed Simple Word copy; README and how-to say plainly what is enforced and what isn't
- Windows: undo copies take turns, writes retry on brief file locks, the update test honors its Downloads folder

New:
- Open chat discussion for a set number of rounds, with an automatic summary saved as a file
- Project recaps in a Recaps folder, which you can bring into other projects
- Remove project, with an option to send the folder to the Recycle Bin
- Clear also starts that AI fresh; the left menu stays in view while scrolling

## 1.3

- Canvas layout: movable AI cards with arrows that follow the flow, keyboard moving, saved per project
- Team mode and a Team project template: a leader splits the job, the team works at the same time, the leader combines
- Windows notifications when a run or batch finishes or an AI needs you
- Gmail notice removed, and any saved Gmail app password deleted from settings
- Accessibility pass: WCAG 2.1 AA scan clean on every view, skip link, screen reader announcements, keyboard scrollable transcripts, high contrast support
- After a run, the flow strip shows the project's current flow

## 1.2

- Drag and drop files or images onto the request box to attach them
- Paste a screenshot with Ctrl+V to attach it
- Drop a folder to link it to the project
- Open chat can now take attachments: they go with your next message
- Image previews in the attachment list, and the privacy check reminds you to look over images, since it can't read them
- The window now opens in Chrome when it is installed, and Edge otherwise
- New setting: choose Chrome, Edge or your default browser (Settings, Defaults)
- The window's browser profile has sync turned off and is never signed in to an account
- Installer is safe to run from its own folder, and mentions `python install.py` when `py` is missing

## 1.1

- Batch runs: one run for each file in a linked folder or each line of a list
- Linked folders (read only) and project notes
- Usage per run and per batch
- GitHub Copilot as an optional fourth AI
- One-click updates from a downloaded release zip
- Sign-in buttons for each AI in Settings
- Course site content template now covers D2L Brightspace, Canvas, Moodle and Blackboard
- Top bar fits laptop-width windows

## 1.0

- First release of AI Workspace, replacing AI Lab
- Side-by-side panels for Claude Code, Codex and Antigravity
- Relay, discussion, draft and merge, and open chat flows with a flow builder
- Privacy check before every prompt, undo points, app checks with proof
- Usage left for each AI, lighter-model switch and automatic handoff
- Templates, Word copies, Gmail notice, Outlook email drafts and practice mode
- Python installer that works with Smart App Control on
