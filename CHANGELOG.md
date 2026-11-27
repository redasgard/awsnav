# Changelog

All notable changes to awsnav are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Lake Formation permission lists (`ListPermissions` and similar) show the
  principal, database and table as columns, plus a resource column for
  column-level, data location and LF-tag grants. "Last updated by" stays on
  the detail screen.
- Amazon DataZone browser: a domain's detail screen offers "Browse projects",
  and opening a project lists its environments and members (with user and
  group names resolved) in one filterable table.
- Vim-style navigation: `j`/`k` move down/up, `l` opens the selection and `h`
  goes back. Text fields still take these letters as typed input.
- Resource details and raw responses show the JSON as a tree you can move
  through and fold. Press `Tab` to move into it, then `y` copies the value
  under the cursor (the whole JSON on the root), `Y` its key and `p` its path
  (`.Tags[0].Value`). `Enter` on a long or multi-line string shows it in full.
- The "Actions & related operations" list on a resource's detail screen has a
  search box: press `/` and type (all words must match, against the operation
  name and its arguments), `Enter` runs the top match, `Esc` clears.
- Copying now also goes to the system clipboard, not only through the
  terminal's OSC 52 support: `clip.exe` under WSL (so values paste into
  Windows apps), `pbcopy` on macOS, and `wl-copy`, `xclip` or `xsel` on Linux.

### Changed

- The default region is now `ca-central-1` (still overridden by `--region`,
  `$AWS_REGION` or `$AWS_DEFAULT_REGION`).
- `F2` (scan regions) no longer appears in the footer; the key still works
  and is listed in `F1` help.

### Fixed

- Drill-down now fills bare `identifier` parameters from their shape name, so
  DataZone items offer `GetEnvironment`, `GetProject` and `GetDomain`.
- `Tab` now switches between the JSON and the actions on the details screen;
  before, the key did nothing there.

## [0.1.0] - first release

### Added

- Terminal UI covering every service in the installed botocore (436 today),
  discovered from the bundled API models with no per-service code.
- Resource tables with filtering, sensible columns, pagination limits and full
  JSON details.
- Drill-down: related read-only operations prefilled from each resource's
  fields.
- Operation runner for any API call, with JSON parameters and inline
  documentation. Write operations need `--allow-write` and a confirmation.
- Multi-region scan for active resources (F2): curated inventory of about 120
  resource types, a Resource Groups Tagging API pass, an optional deep mode,
  summary, failed-call report and JSON/CSV export. Also available headless via
  `awsnav --scan`.
- S3 folder browser with preview and download.
- Bedrock chat playground using the Converse API.
- Region switching, command-palette service jump, help screen.
- Login form for access key, secret and session token; also environment
  variables, profiles and custom endpoints (LocalStack).
- Published on PyPI as `awsnav` (`pipx install awsnav`), uploaded by a
  trusted-publishing workflow from the signed release packages.
