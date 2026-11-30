# VyaparExplorer package validation (development PC, 2026-11-24)

Package: `E:\vyaparDOC\scripts\VyaparExplorer\` (v1.0.0). Nothing was changed in the package.
Nothing ran against Vyapar. The explorer and its safety self-check script were **not executed**.

## 1. Shells available
| Command | Result |
|---|---|
| `powershell.exe` | Available and working: Windows PowerShell 5.1.26100.9168 |
| `pwsh` | Not installed |
| `cmd.exe` | Available and working (Windows 10.0.26200) |
| `python` / `python3` | Microsoft Store aliases only. Running them prints "Python was not found" (exit 49) |
| `py` (launcher, extra) | Available: Python 3.13.15 (not needed) |

## 2. PowerShell parser check (parse only, no execution)
`[System.Management.Automation.Language.Parser]::ParseFile` was run on every `.ps1` file:

| File | Result |
|---|---|
| Run-Explorer.ps1 | PASS, 0 errors |
| scripts\Common.ps1 | PASS |
| scripts\Environment.ps1 | PASS |
| scripts\Native.ps1 | PASS |
| scripts\Report.ps1 | PASS |
| scripts\Snapshot.ps1 | PASS |
| scripts\Test-ReadOnlySafety.ps1 | PASS |

The first try used `-File` with `-ExecutionPolicy Bypass` and was denied by the sandbox. It was not retried that way.
The successful parse used an inline command with no policy override.

## 3. Static checks
- **Encoding:** all files are pure ASCII, with no BOM, no NUL bytes, CRLF line endings and no bare LF.
- **HTML entities / smart quotes / non-breaking spaces:** none.
- **Escaped Markdown:** 4 hits in Environment.ps1, all legitimate. One is a regex escape (`'^HwndWrapper\['`); the other three are registry `Uninstall\*` wildcard paths.
- **Here-strings:** one, in Native.ps1. It opens with `@'` on line 6 and closes with `'@` at column 0 on line 101. Correct.
- **Embedded C# (VyNative):** compiled with the .NET Framework `csc.exe` (the compiler `Add-Type` uses in PS 5.1): exit 0, no warnings. It was only compiled into a scratch DLL, which was then deleted. Nothing was loaded or run.
- **Forbidden-pattern scan:** the same logic as `Test-ReadOnlySafety.ps1` was reimplemented inline and run against the package files. It checked 48 patterns across 7 files and found **0 hits**. So the built-in safety gate should pass on the billing PC, not block a legitimate run with a false positive.
- **No Mark-of-the-Web** (Zone.Identifier) on the files here. The pen-drive copy may gain one; the README covers `Unblock-File`, and the `.cmd` uses a process-only Bypass.
- **Code review:** only property reads are used: UIA `Current.*`, the pattern `.Current` properties and user32 query functions. There are no action methods, no input synthesis and no file deletion. Writes go only to the `output` folder.

## 4. Path resolution
- `Run-Explorer.ps1` uses `$PSScriptRoot` → `scripts\`. Each referenced file exists: Test-ReadOnlySafety.ps1, Common.ps1, Native.ps1, Environment.ps1, Snapshot.ps1 and Report.ps1. The default output goes to `<package>\output`.
- `Test-ReadOnlySafety.ps1` loads `forbidden-patterns.txt` from its own folder (`scripts\`), where the file exists. Its default PackageRoot is the parent folder, and Run-Explorer passes it explicitly.
- `Run-Explorer.cmd` runs `powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Run-Explorer.ps1" %*`. `%~dp0` ends in `\`, so the path resolves to the sibling `Run-Explorer.ps1`. It is quoted, so it works with spaces and from a pen drive. It does not use `-NonInteractive`, so the `Read-Host` prompts will work.

## 5. Problems found
No real defects. No files changed.

Still unverified here (this needs the billing PC): runtime behaviour against the real Vyapar UIA tree, and whether
the safety self-check passes when it runs under PowerShell on that machine.

## 6. Next step on the Windows 11 billing PC
1. Copy the whole `VyaparExplorer` folder (with `scripts\` and `output\`) to e.g. `C:\VyaparExplorer`.
2. If needed, run `Get-ChildItem -Recurse | Unblock-File` in that folder.
3. Start Vyapar, open the company and show HOME. Use the same Windows user, and match admin/non-admin with Vyapar.
4. Optional first pass: `powershell -NoProfile -ExecutionPolicy Bypass -File .\Run-Explorer.ps1 -Mode Environment`
5. Then double-click `Run-Explorer.cmd` and follow the prompts. Never press Save/Print/Delete.
6. Bring back `output\VyaparExplorer-<timestamp>.zip` and store it under `E:\vyaparDOC`.
