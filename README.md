# Workbench for Claude Code

**English** | [한국어](README.ko.md)

Six buttons above the prompt that set Claude up for the kind of work you are about to do. Press **Data**, **Document**, **Design**, **Research** or **Coding**: Claude puts away the tools you do not need, suggests a few that fit, and remembers how you like to work. Press **Default** to put your own setup back to a clean start.

It works in the Claude desktop app, the terminal and VS Code. You do not need to know how to code. The buttons and questions appear in your language.

## What you get

| | |
|---|---|
| **One button per kind of work** | Skills, plugins and connectors that do not fit are switched off or hidden. At most 8 checked tools are suggested. You approve once. |
| **A second brain for each mode** | Your style, the steps that worked, your decisions and a daily log, as plain text files in a folder you choose. Say "from now on, put units in tables" once and it is remembered. |
| **Your original files stay safe** | In every mode except Coding and Default, Claude may not overwrite or delete a data or office file that was there before, unless you say so. |
| **A warning before risky commands** | Before something hard to undo runs, you see what it does in plain words. |
| **The right amount of help** | Small jobs are done directly. Large or risky ones get a plan first, then a small team of agents with a check at the end. |
| **Less waste** | Long output is kept in files instead of the chat. Ask "show my token usage" to see where your limit goes. |

## Install

You need [Claude](https://claude.com/download) with Claude Code, and Python 3.9 or newer ([download](https://www.python.org/downloads/)). On Windows also [Git for Windows](https://git-scm.com/download/win).

**1.** Open a terminal (Mac: *Terminal*, Windows: *PowerShell*) and paste this line. It adds the workbench and its buttons.
```bash
claude plugin install workbench --marketplace nkangmin/claude-code-workbench
```
**2.** Open the Claude app, go to the **Code** tab and start a new session. The six buttons are above the prompt box.

The app and the terminal share the same plugins, so you only do this once. If your terminal does not know `claude`, [install the command](https://code.claude.com/docs/en/setup) first. Already inside a Claude Code session? Type `/plugin install workbench --marketplace nkangmin/claude-code-workbench` there instead.

**Had `workbench-modebar` before?** It is part of `workbench` now. Run `claude plugin marketplace update claude-code-workbench` and `claude plugin update workbench@claude-code-workbench`, then start a new session.

**To remove it:** in the app, **+** next to the prompt box > **Plugins** > **Manage plugins**. Press **Default** first, so that everything a mode changed is put back.

## Your first five minutes

1. Press a button, for example **Data**.
2. Pick what you want to do from the list, or type it in your own words.
3. Choose where your second brain should live: your Documents folder, a cloud folder, or any folder you type. You are asked only once.
4. Tick the suggested tools you want, or none. That is your approval; the switch happens now.
5. Describe the job. "Clean up this sales file and show me what changed" is enough.

New to all this? Type `/workbench:start` for a short tour of your project.

## The six modes

| Mode | Good for | Claude takes special care to |
|---|---|---|
| **Default** | A clean start | Set aside what you added, without deleting it. The next mode brings back what it needs |
| **Coding** | Building and fixing software | Reproduce a problem before fixing it and run the tests after |
| **Document** | Reports, proposals, manuals | Put the conclusion first and check every fact and link |
| **Data** | Spreadsheets, statistics, charts | Work on a copy and compare rows, blanks and totals before and after |
| **Research** | Market, paper and fact research | Give a source and a date for each claim, and say what is unsure |
| **Design** | Screens, slides, brand work | Look at the result on phone and computer widths, and check contrast |

## Your language

Everything is written in English and shown in yours. The first time, the workbench looks at Claude's language setting, then at your computer's, then at the first message you type.

- **Buttons:** English, 한국어, 日本語, 简体中文, 繁體中文, Español, Français, Deutsch, Português, Русский, Tiếng Việt, Bahasa Indonesia. Other languages get English buttons.
- **Questions and answers:** any language Claude speaks.
- **Only in English and Korean for now:** the short warnings before risky commands, and shortcuts typed as plain sentences, such as "switch to data mode". The buttons always work.

To change it, say "set the workbench language to Spanish".

## The second brain

It is a normal folder with normal text files (Markdown). You can open, edit or delete them with any program. Obsidian and VS Code work with it but are not needed.

```text
My brain/
  default/     how you work in general, used in every mode
  coding/  document/  research/  data/  design/
      style.md     how you like things done
      flows/       steps that worked well
      memory/      decisions and lessons
      log/         what was done, one file per day
```

Only the part for the current mode is read, at most 1.9 KB at the start, however large the folder grows. Text that looks like a password or key is not saved. That check can miss something, and a cloud folder uploads your notes to that cloud, so choose the place with that in mind.

## Good to know

- **Nothing is sent anywhere by the workbench itself.** It runs on your computer and uses only what comes with Python. Claude works as usual.
- **Connectors** such as Notion or Gmail are hidden from Claude, not disconnected. Only you can disconnect one, and you get the link.
- **It prevents mistakes; it is not a security wall.** Keep Claude's own permission prompts on.
- **What was measured:** version 2.0.0 passed 42 of 42 test tasks against 41 of 42 without it, and used 7% more tokens. Version 1.x used 24% fewer. The parts added since have not been measured, so no saving is promised here ([method](evals/README.md)).
- **What was not tested:** the switch has been tested with a stand-in for the `claude` command, not yet by pressing the buttons inside the desktop app. If something looks wrong, please [open an issue](https://github.com/nkangmin/claude-code-workbench/issues).

## Questions

**The buttons do not appear.** Start a new session: they show up once a session is open. Check that both plugins are on under **Manage plugins**.

**A tool I need is gone.** Say "turn NAME back on", or press **Default**.

**Claude refuses to change my file.** It is protecting an original. Say "edit the original" and it is allowed for that request.

**It is too careful for me.** Every part can be switched off on its own; see the [reference](docs/en/23-reference.md#what-the-plugin-runs-and-its-limits).

## Going deeper

- [Start in five minutes](docs/en/21-beginner-start.md), the same in more detail
- [Full reference](docs/en/23-reference.md): every command, hook, tool and limit, and installing with `install.py`
- [Guides](docs/en): daily workflow, saving tokens, permissions, agent teams and more
- [What changed](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Included open-source work and licenses](THIRD_PARTY_NOTICES.md)

[MIT license](LICENSE)
