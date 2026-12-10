# Contributing to AI Workspace

Thanks for helping. Bug reports, fixes and ideas are all welcome.

## Reporting a problem

Open an issue and include:

- Your Windows version and AI Workspace version (Settings, Version and updates)
- Which AI tools you use and whether practice mode was on
- What you did, what you expected and what happened
- Anything in `last-error.txt` in `%APPDATA%\AI Workspace`, if the app would not start

Please remove names, emails and other private details from anything you paste.

## Making a change

1. Fork the repository and make a branch.
2. Run the tests with `python -m pytest tests`. They use stand-in AIs, so they cost nothing.
3. For window changes, try them in practice mode and check that the page has no console errors.
4. Open a pull request that says what changed and why.

## Ground rules

- **No API keys or paid services.** The app must keep working on people's existing subscriptions through each vendor's official command-line tool.
- **No outside Python packages to run the app.** Optional extras (like python-docx) must fail gracefully when missing.
- **Nothing private in the code.** No names, emails, school or company details, or personal file paths in code, tests, screenshots or examples.
- **Accessible by default.** Keyboard access, visible focus, labels on every control and enough color contrast.
- **Plain language** in everything the user sees.

By contributing you agree that your work is shared under the [MIT license](LICENSE).
