---
name: setup
description: Set up or repair couch-oncall, the PS5 notifier for coding agents (Claude Code, Codex, Grok Build, Cursor). Use when the user runs /couch-oncall:setup, wants PS5 notifications working, sees "PSN token expired", or wants to change what the PS5 message says.
---

# couch-oncall setup

Walk the user through setup one step at a time. Give one step, wait for them
to say it is done, verify it where a check exists, then give the next. Use
plain language; assume they have never seen a login token.

The script is `${CLAUDE_PLUGIN_ROOT}/scripts/couch_oncall.py`, called `SCRIPT`
below. Run it as `uv run --quiet "SCRIPT" <arguments>`.
If that path still shows a `${...}` placeholder (agents other than Claude Code
do not fill it in), the script is `../../scripts/couch_oncall.py` relative to
this file. The steps are the same for every agent.

**Never ask the user to paste the token into the chat, and never read or print
`~/.psn_npsso`.** It is a password for the helper account. They save it
themselves in step 4.

## Steps

1. **Check `uv`.** Run `uv --version`. If it is missing, tell them to install
   it (`brew install uv`, or see https://docs.astral.sh/uv/) and stop here.

2. **Already set up?** If `~/.psn_npsso` exists, run `SCRIPT --check`. If it
   prints a helper account and a recipient, skip to step 6. If it says the
   token is missing or expired, go to step 4. Any other problem: step 5's
   table.

3. **Helper account.** Explain why first: a PS5 only shows pop-ups for
   messages from someone else, so a second account does the sending. Then:
   - Create a free second PSN account at playstation.com.
   - On the PS5, sign in with it once: PS button, profile picture,
     Switch User, Add User. Sony does not let a new account send messages
     until it has signed in on a console. Then switch back to the main user.
   - Make the two accounts friends, and accept the request.
   - The helper account must have the main account as its **only** friend.
   - Ask for both PSN IDs (the names friends see; they are not secret) and
     remember which is the helper and which is the main account. You need them
     in step 5.

4. **Token.** Have them:
   - Open a private browser window and sign in at playstation.com as the
     **helper** account.
   - In the same window, open `https://ca.account.sony.com/api/v1/ssocookie`.
   - Copy only the 64-character value between the quotes after `npsso`.
   - Save it by typing this in the Claude Code prompt (the `!` runs it as a
     shell command; the token comes from the clipboard, not the chat). In
     any other agent, have them run the same command without the `!` in
     their own terminal:
     - macOS: `! pbpaste > ~/.psn_npsso && chmod 600 ~/.psn_npsso`
     - Linux: `! xclip -o -selection clipboard > ~/.psn_npsso && chmod 600 ~/.psn_npsso`

5. **Verify.** Run `SCRIPT --check`. Read the `helper account:` line **first**
   and compare it with the IDs from step 3.

   - If it shows their **main** account, they signed in to the wrong account
     in step 4. Redo step 4 in a private window. Stop here: do **not** act on
     the friend count, and never suggest removing friends from the main
     account.
   - If it shows the helper account and `recipient:` shows the main account,
     it works. Go to step 6.

   Otherwise, with the helper account confirmed:

   | Output | What to tell them |
   |---|---|
   | token missing or expired | The copy went wrong or they were signed out. Redo step 4. |
   | exactly one friend ... it has 0 | The friend request was not sent or accepted. |
   | exactly one friend ... it has 2 or more | The helper account has extra friends; remove those from the **helper** account. |
   | any other problem | Often the console sign-in from step 3 is still missing. |

   If they skipped step 3 because the token already existed, ask for the two
   IDs now before judging the output.

6. **Test.** Ask them to start a game on the PS5 as their main account, then
   run `SCRIPT --test "couch-oncall is set up"`. Ask whether the pop-up
   appeared. If it printed `sent` but nothing showed, point them to PS5
   Settings, Notifications: allow pop-ups while playing and turn on Messages.

7. **Message mode.** Ask which they want, and be plain about the trade-off:
   - **Generic (default, private):** the message is only "Claude finished" or
     "Claude needs you", with the name of the agent that sent it.
   - **Summary:** the folder name plus a one-line summary of what the agent did.
     This text is stored by Sony, shows in the PS App, and applies to every
     project, including work repositories.

   For summary run `echo summary > ~/.couch-oncall-mode`; for generic run
   `rm -f ~/.couch-oncall-mode`.

8. **Approvals from the PS5 (optional).** Explain it and ask whether they want
   it; the default is off. Do not switch it on without a clear yes.
   - With it on, a permission prompt for a short shell command is sent to the
     PS5 as a question such as `Bash: git push origin main - reply yes or no`.
     Replying `yes` or `no` from the console answers it. The dialog on the
     computer stays open; the first answer wins.
   - Only short, single-line, plain commands are offered (100 characters for
     the whole question). Everything else gets the normal pop-up.
   - Say the trade-offs plainly:
     - The command text goes through Sony even when the message mode is
       `generic`, and a short command can contain a secret.
     - Anyone who can send messages from their main PSN account could approve
       commands on this computer. Recommend two-step verification on both the
       main and the helper account.
   - File edits are a separate, riskier choice: the pop-up shows only the
     path, so approving one is a blind yes. Offer it only if they ask.

   Commands only: `echo on > ~/.couch-oncall-approvals`. Commands and file
   edits: `echo on+files > ~/.couch-oncall-approvals`. Off:
   `rm -f ~/.couch-oncall-approvals`. `SCRIPT --check` shows the state on its
   `approve from the PS5:` line.

   The account allowed to answer is remembered at the first question, in
   `~/.couch-oncall-recipient`. If they later change their main account,
   delete that file.

9. **Wrap up.** Tell them:
   - Messages arrive only while their main account is online on a PS5.
   - The token lasts about two months. A Mac notification will say when it
     has expired; rerunning this setup fixes it.
   - Errors from the hook are in `~/.couch-oncall.log`.
