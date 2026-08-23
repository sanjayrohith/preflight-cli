<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/demo-dark.gif">
  <source media="(prefers-color-scheme: light)" srcset="assets/demo-light.gif">
  <img src="assets/demo-dark.gif" alt="clearedforpush simulating a merge before a push: a clean branch clears for takeoff, a conflicting one is held back with exit code 1" width="760"/>
</picture>

# Cleared for Push

**Know before you push.** Catch merge conflicts locally in about a second,
instead of 20 minutes later in CI.

[![Crates.io](https://img.shields.io/crates/v/clearedforpush?style=flat-square&color=e0a458&logo=rust&logoColor=white)](https://crates.io/crates/clearedforpush)
[![CI](https://img.shields.io/github/actions/workflow/status/sanjayrohith/clearedforpush/ci.yml?branch=main&style=flat-square&label=ci)](https://github.com/sanjayrohith/clearedforpush/actions/workflows/ci.yml)
[![Downloads](https://img.shields.io/crates/d/clearedforpush?style=flat-square&color=8b949e)](https://crates.io/crates/clearedforpush)
[![License](https://img.shields.io/badge/license-MIT%20or%20Apache--2.0-8b949e?style=flat-square)](#license)

[Install](#install) &nbsp;·&nbsp;
[Usage](#usage) &nbsp;·&nbsp;
[Git hook](#git-hook) &nbsp;·&nbsp;
[Configuration](#configuration) &nbsp;·&nbsp;
[How it works](#how-it-works) &nbsp;·&nbsp;
[FAQ](#faq)

</div>

---

## Why

Conflicts almost never surface when you create them. They surface after the push,
in a CI log or a reviewer's comment, once the code has gone cold and a teammate is
already blocked. A two-minute fix turns into a thirty-minute detour.

`clearedforpush` simulates the merge before you push and tells you immediately.

<table>
<tr>
<td width="50%" valign="top">

**Clear**

```
╭──────────────────────────────╮
│      CLEAR FOR TAKEOFF       │
│                              │
│  No conflicts. Safe to push! │
╰──────────────────────────────╯
```

Exit code `0`. Push with confidence.

</td>
<td width="50%" valign="top">

**Conflicts ahead**

```
╭──────────────────────────────╮
│  HOLD FOR CLEARANCE          │
│                              │
│  Conflicts detected.         │
╰──────────────────────────────╯
  ✗ src/auth.rs
  ✗ src/main.rs
```

Exit code `1`. Fix it while it's fresh.

</td>
</tr>
</table>

It is strictly read-only. Your working directory, index, and branches are never touched.

## Install

**Linux and macOS**

```bash
curl -fsSL https://raw.githubusercontent.com/sanjayrohith/clearedforpush/main/scripts/install.sh | sh
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/sanjayrohith/clearedforpush/main/scripts/install.ps1 | iex
```

No Rust toolchain required. The installer detects your platform, installs to
`~/.local/bin` (or `%LOCALAPPDATA%\Programs\clearedforpush` on Windows), and tells
you if that directory is not on your `PATH`.

<details>
<summary><b>With Cargo, or from source</b></summary>

<br/>

```bash
cargo install clearedforpush
```

```bash
git clone https://github.com/sanjayrohith/clearedforpush
cd clearedforpush
cargo install --path .
```

`cargo install` places the binary in `~/.cargo/bin`. If `clearedforpush: command not found`
follows a successful install, that directory is not on your `PATH`:

```bash
echo 'export PATH="$HOME/.cargo/bin:$PATH"' >> ~/.bashrc   # bash
echo 'export PATH="$HOME/.cargo/bin:$PATH"' >> ~/.zshrc    # zsh
fish_add_path "$HOME/.cargo/bin"                           # fish
```

</details>

<details>
<summary><b>Installer options</b></summary>

<br/>

| Variable | Default | Purpose |
|:---|:---|:---|
| `CFP_VERSION` | latest release | Install a specific tag, e.g. `v0.1.1` |
| `CFP_INSTALL_DIR` | `~/.local/bin` | Install somewhere else |

```bash
curl -fsSL .../install.sh | CFP_INSTALL_DIR="$HOME/bin" sh
```

```powershell
$env:CFP_INSTALL_DIR = "D:\tools"; irm .../install.ps1 | iex
```

Prefer to read before you run? See [`install.sh`](scripts/install.sh) and
[`install.ps1`](scripts/install.ps1).

</details>

<details>
<summary><b>Manual download</b></summary>

<br/>

Grab an archive from [Releases](https://github.com/sanjayrohith/clearedforpush/releases),
extract it, and move the binary onto your `PATH`.

| Platform | Asset |
|:---|:---|
| Linux (x86_64) | `clearedforpush-vX.Y.Z-x86_64-unknown-linux-musl.tar.gz` |
| macOS (Apple Silicon) | `clearedforpush-vX.Y.Z-aarch64-apple-darwin.tar.gz` |
| macOS (Intel) | `clearedforpush-vX.Y.Z-x86_64-apple-darwin.tar.gz` |
| Windows (x86_64) | `clearedforpush-vX.Y.Z-x86_64-pc-windows-msvc.zip` |

On Linux prefer the **musl** archive. It is statically linked and runs on any distro
regardless of glibc version.

On macOS, a binary downloaded through a browser is quarantined by Gatekeeper and will
refuse to open. Clear the flag with `xattr -d com.apple.quarantine clearedforpush`, or
use the one-line installer, which handles it for you.

</details>

**Requires Git 2.38 or newer**, which introduced `git merge-tree --write-tree`.
Check with `git --version`.

## Usage

```bash
cd your-repo
clearedforpush check
```

That is the whole thing. If a conflict exists you get the exact file list and a
non-zero exit code.

| Command | What it does |
|:---|:---|
| `check` | Conflict detection against the auto-detected base, PR-aware |
| `check --base develop` | Check against a specific base branch |
| `check --stats` | Add ahead/behind counts, files changed, line diffs |
| `check --diff` | Print the conflicting diff hunks |
| `check --skip-prs` | Skip checking against open pull requests |
| `check --format <fmt>` | Emit `text`, `json`, or `compact` |
| `install-hook [--force]` | Install the pre-push hook |
| `uninstall-hook` | Remove the pre-push hook |
| `init` | Write a `.clearedforpush.toml` template |

### Statistics

```bash
clearedforpush check --stats
```

<div align="center">
<img src="assets/screenshot-clean.png" alt="clearedforpush check --stats" width="700"/>
</div>

| Symbol | Meaning |
|:---:|:---|
| ↑ | Commits you are ahead of base |
| ↓ | Commits base is ahead of you |
| ◫ | Files changed |
| ± | Insertions and deletions |

### In CI and scripts

Exit codes are stable: `0` when clean, `1` when conflicts exist.

```bash
clearedforpush check && git push
```

`--format json` emits a versioned schema suited to parsing:

```json
{
  "version": 1,
  "current_branch": "feature-x",
  "base_branch": "main",
  "has_conflicts": false,
  "exit_code": 0,
  "conflicted_files": [],
  "conflict_diffs": [],
  "stats": { "ahead": 3, "behind": 1, "files_changed": 5 },
  "pr_conflicts": []
}
```

`--format compact` reduces it to one line: `OK: no conflicts` or
`CONFLICT: file1.rs, file2.rs`.

## Git hook

```bash
clearedforpush install-hook
```

Every push now runs a conflict check first, and a push carrying conflicts is blocked.

```bash
git push --no-verify     # bypass when you need to
```

An existing pre-push hook is never clobbered. You get a warning, and `--force` chains
onto it rather than overwriting:

```bash
clearedforpush install-hook --force
clearedforpush uninstall-hook      # removes only our section
```

<div align="center">
<img src="assets/screenshot-hook.png" alt="clearedforpush install-hook" width="680"/>
</div>

## Configuration

```bash
clearedforpush init
```

```toml
# Base branch, auto-detected when unset
base = "develop"

# Check open PRs for conflicts (default: true)
check_prs = true

# Default output format: "text", "json", or "compact"
format = "text"

stats = true
diff = false

# Paths to ignore when reporting conflicts
ignore = ["*.lock", "docs/**", "*.generated.*"]

[github]
# Alternative to the GITHUB_TOKEN env var
token = "ghp_..."
```

CLI flags always override config-file values.

## How it works

`clearedforpush` shells out to Git's own `merge-tree --write-tree` plumbing to simulate
the merge in memory. Nothing on disk is modified.

```mermaid
sequenceDiagram
    autonumber
    participant You
    participant CFP as clearedforpush
    participant Git

    You->>CFP: clearedforpush check
    CFP->>Git: detect current and base branch
    CFP->>Git: fetch base branch (read-only)
    CFP->>Git: merge-tree --write-tree
    Git-->>CFP: simulated merge tree
    CFP->>CFP: parse conflicts, check open PRs
    CFP-->>You: CLEAR (exit 0) or HOLD (exit 1)
```

**Why not `git merge --no-commit`?** That mutates your index and can strand you in a
half-merged state. The lower-level plumbing leaves the repository provably untouched:
no working-directory changes, no index writes, no branch updates, no stashing.

## FAQ

<details>
<summary><b>Does it modify my repository?</b></summary>
<br/>
No. It only reads. Your working directory, index, HEAD, and branches are untouched.
</details>

<details>
<summary><b>What Git version do I need?</b></summary>
<br/>
Git 2.38.0 or later (October 2022), which introduced <code>--write-tree</code> for <code>merge-tree</code>.
</details>

<details>
<summary><b>Can I check against a branch other than main?</b></summary>
<br/>
Yes. <code>clearedforpush check --base develop</code> works with any branch, and you can set <code>base</code> in <code>.clearedforpush.toml</code> to make it the default.
</details>

<details>
<summary><b>Does it need network access?</b></summary>
<br/>
It fetches the base branch from <code>origin</code> so you compare against current remote state, so yes for <code>check</code>. Pull request awareness additionally needs either the <code>gh</code> CLI authenticated or a <code>GITHUB_TOKEN</code>; use <code>--skip-prs</code> to turn it off.
</details>

<details>
<summary><b>Is it fast enough to run on every push?</b></summary>
<br/>
Yes. It is designed to finish in under two seconds on typical repositories, which is why the pre-push hook is practical.
</details>

<details>
<summary><b>Can I use it in CI?</b></summary>
<br/>
Yes. Use <code>--format json</code> for a stable, versioned schema, or rely on the exit codes in a shell script.
</details>

## Roadmap

- [x] Core conflict detection
- [x] Branch statistics
- [x] Pre-push hook integration
- [x] GitHub pull request awareness
- [x] Diff hunks, JSON and compact output
- [x] `.clearedforpush.toml` configuration
- [x] Prebuilt binaries and one-line installers
- [ ] GitHub Actions and GitLab CI templates

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) to get started.

## License

Licensed under either of [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE), at your option.

<div align="center">
<br/>

[Report a bug](https://github.com/sanjayrohith/clearedforpush/issues) &nbsp;·&nbsp;
[Request a feature](https://github.com/sanjayrohith/clearedforpush/issues)

<br/>

<sub>Clear skies and clean merges.</sub>

</div>
