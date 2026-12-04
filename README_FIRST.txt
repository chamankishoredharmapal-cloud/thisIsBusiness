VYAPAR COMMANDS - READ THIS FIRST
=================================

1. Before double-clicking anything: UNBLOCK the files (they came from another computer).
   Otherwise Smart App Control says "blocked a file that may be unsafe" and Setup.cmd does not start.

   - Received a ZIP:    right-click the ZIP > Properties > tick "Unblock" > OK, then Extract All.
   - Received a folder: open Windows PowerShell and run (with YOUR folder path):

        Get-ChildItem -LiteralPath "C:\VyaparCommands" -Recurse | Unblock-File

   Keep Smart App Control ON - the program does not need it off.

2. Open Vyapar with your company.
3. Double-click Setup.cmd and follow it (Python, company, Wispr Flow, dictation test).
4. Double-click StartVoice.cmd.

Full guide: NEW_PC_SETUP.md      What to say: COMMANDS.md      First-day test: ACCEPTANCE_CHECKLIST.md
