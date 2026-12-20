# Sharp edges

Traps and non-obvious constraints, one bullet each.

- **Build flags.** Plain `swift build` works again (Swift 6.4.2, checked
  2026-11-28); the macOS 26.5 SDK pin is gone. `swift test` still needs the
  Testing framework path from `Scripts/swift-build-flags.sh`, so run tests
  through `Scripts/test.sh`. There is no XCTest in the Command Line Tools;
  tests are Swift Testing.
- **A bare `swift test` once wiped the real `briefings/`** (2026-12-12): without
  `CONCIERGE_DIR` the tests point at this folder and the fixture deletes it.
  Past pages, `runs.jsonl` and `dismissed.json` were lost, with no backup.
  The fixture now refuses to run unless `Scripts/test.sh` set a throwaway folder.
- **The CLI must be logged in.** The app runs the standalone `~/.local/bin/claude`.
  Logged out, both Refresh and the follow-up fail with an authentication line
  in red; `claude auth login` in a terminal fixes it. Logged in, the CLI also
  sees the claude.ai Gmail and Google Calendar connectors (as
  `mcp__claude_ai_Gmail__…` and `mcp__claude_ai_Google_Calendar__…`); logged
  out, `claude mcp list` does not show them at all.
- **Permissions need a trusted folder.** `.claude/settings.json` is ignored,
  with a stderr warning, until the folder is trusted in `~/.claude.json`. In
  print mode a refused tool is a silent denial: the run "succeeds" with no
  page. The app now lists refused tools from the JSON `permission_denials`.
- **`--continue` reports the conversation's running total.** `total_cost_usd`
  of a continued run includes every earlier turn of that session (a $0.22
  Haiku reply came back as $3.46 after a $3.24 Refresh). The log subtracts the
  last total of the same `session_id`; anything that reads the CLI's JSON
  directly must do the same.
- **Menu views get no environment.** A view inside `.commands { }` that uses
  `@Environment(AppModel.self)` crashes at launch with an assertion in
  `EnvironmentValues`; pass the model in as a property instead.
- **agy's model list is long and changes.** `AntigravityBackend.models` holds
  five of them, copied from `agy models` on 2026-11-24; the CLI, not the app,
  is the reference. A model it no longer lists falls back to Default.
- **agy's `status` is upper-case** (`"SUCCESS"`); compare it case-insensitively.
  Its duration is `duration_seconds`, not milliseconds, and it reports no price.
- **Refresh overwrites today's page.** The skill writes the same date's file
  again. If the scheduled run produced a good page and the headless run has
  fewer sources, Refresh replaces the better page with the poorer one. Copy the
  page to a non-date name first if it matters (the locator ignores such files).
- **No scripting without Accessibility.** `osascript` System Events calls fail
  with "not allowed assistive access" from Claude's shell. To photograph the
  app, find the window id with CoreGraphics and use `screencapture -x -l <id>`;
  that needs only Screen Recording, which is granted.
- **Test suites share one folder.** Swift Testing runs suites in parallel; two
  suites resetting the same fixture folder corrupt each other. Every suite nests
  under `SerialTests`, which carries `.serialized`.
- **`open … --args` reaches only a fresh launch.** If the app is already running,
  `open` brings it forward and drops the arguments and environment. Quit first.
- **WhatsApp needs Full Disk Access for the app.** The chat database is under
  `~/Library/Group Containers`. On this macOS that is the "App Data" privacy
  category (`kTCCServiceSystemPolicyAppDataDetailed`), which never prompts: the
  log shows "does not allow prompting; recording denied" for the app at the
  moment the WhatsApp server opened the database (2026-11-24 09:30). macOS
  charges the whole process tree to the app that started it, so granting `uv`
  or `claude` does nothing for in-app runs. Full Disk Access covers App Data
  and is the grant to give `~/Applications/Concierge.app`. A run from
  the Terminal works because the Terminal already has it.
- **Grants on bare CLI binaries do not last.** The owner added `uv` to the
  privacy settings a few days ago and the entry vanished, with no macOS
  update and no change to `uv` in between. The App Data category keys entries
  to the accessing app and its code identity; a CLI tool with an ad-hoc
  signature is a poor subject for it. Grant the app bundle, signed with the
  stable identity, rather than the tools it runs. To watch what macOS decides:
  `log show --last 1d --predicate 'subsystem == "com.apple.TCC"' | grep AppData`.
- **Rebuilds and privacy grants.** Full Disk Access is keyed to the code
  identity. `make_app.sh` signs with the stable local identity "Finance
  Advisor Dev" (shared with the sibling apps) so a grant survives rebuilds; an
  ad-hoc build is a new app to macOS every time. `Scripts/make_signing_cert.sh`
  creates the identity if it is ever missing.
- **Anthropic's safety filter stops briefing writes.** Chemistry and toxicology
  wording from the paper digest trips it. A stopped reply saves nothing, so the
  briefing skill writes the page in parts. Count stops with
  `grep -l -- "stopped by a safety classifier" ~/.claude/projects/./-Users-jeffdekerj-code-swift-concierge/*.jsonl`.
- **The Mac wakes for a few seconds every quarter hour at night.** launchd runs
  the tick then too. A job started in such a dark wake crawls along for hours,
  and Python's subprocess timeout counts no time asleep, so on 2026-11-29 one
  morning build held the tick lock all Sunday. The tick now skips a dark wake
  (no Graphics in `pmset -g systemstate`) and kills a job after 20 minutes of
  clock time.
- **A stopped papers section is filled by the job runner.** It asks Gemini 4
  Hydrogen (high) through Antigravity's `agy`, on the owner's sign-in, so no API
  cost (`papersModel` in settings; 27 s on 2026-11-30). If that fails it lists the
  digest's first three new papers, titles and links only. Gemini 4 Neon and
  Carbon fail in `agy` with "enum[0]: cannot be empty", a bug in its tool list.
- **A stopped MIT group section is written by Gemini too.** Antigravity has the
  WhatsApp tool (`agy mcp add whatsapp …`, added 2026-12-01; the owner is fine with
  the chat going to Google). The job runner keeps only headings, lists, paragraphs
  and tables from its answer. 74 s on 2026-12-01. Don't read the MIT chat or that
  section in a Claude Code session: the filter stops the reply.
- **Voice processing needs the output side first.** `VoiceIO.start` touches
  `outputNode` and `mainMixerNode` before `setVoiceProcessingEnabled(true)`,
  or `engine.start()` fails with avfaudio error -10875. With voice processing
  on, the input has several channels and only the first is the cleaned voice.
- **`AVSpeechSynthesizer.write` can signal its end twice.** Resuming a
  continuation on each empty buffer crashed the app; resume once.
- **A cancelled recognition task reports its error late**, after the next turn
  began. Tag callbacks with the turn and ignore stale ones, or a new turn ends
  at once.
- **`log show` keeps no debug lines.** Use `.info` for anything you need to
  read back; `log show --last 5m --info --predicate 'subsystem == "local.jeffdekerj.concierge"'`.
- **A briefing run started by hand is not in `runs.jsonl`.** The next question
  that continues it is charged the whole conversation.
- **The recogniser gives up when another recognition task ends.** As the wake
  listener cancels its request, a conversation's first turn ends at once with
  "No speech detected". `VoiceIO.listen` starts a fresh turn until its own
  wait is over.
- **Starting or stopping the voice-processing engine rewrites the output
  volume** for a moment, and the owner's Shokz headset beeps at that. So the
  engine runs once for the wake word and the conversation together
  (`VoiceIO.hold`). Voice processing left working all day costs a quarter of
  a core; it is bypassed outside a conversation.
- **A face drawn by SwiftUI in the top bar is expensive.** Every new picture
  makes the toolbar work out its layout again: 9% CPU at rest. The resting
  face is an AppKit view that sets its layer's picture (`FacePicture`). Only
  the face that glides is drawn by SwiftUI, because an AppKit view inside
  SwiftUI jumps to its new place where a plain SwiftUI view travels.
- **Text in a `Canvas` at a new size for every picture is slow** (the sleeping
  face's letters took most of 30% CPU). Draw such things as lines.
- **A window that is covered shows a blank page in a screenshot**, and the
  face stops drawing by design. Bring the app forward before judging either.
- **System Settings does not fetch French dictation on this Mac** (macOS
  27.2.1, 2026-11-27). French (France) ticked under Keyboard › Dictation ›
  Languages stays an online language: the Mac asks Apple for English files
  only, and `Offline Dictation Status` keeps `fr-FR` at `Installed = 0`.
  One try also failed with "no Internet connection" though the Mac was
  online. Use the app's own download instead.
- **A `.task` on a view that draws nothing never runs.** A row whose first
  state was `EmptyView` never asked for its state, so the button never
  showed. Put the task on a parent that is on screen.
- **A conversation that hears nothing: read its record first.** Since
  2026-11-27 each conversation leaves a few lines in the system log, with
  numbers and kinds only, never the words: how it started, each thing said,
  each listening turn with its length and the loudest microphone level, the
  thinking time, the end. Read them with `log show --last 1h --style compact
  --predicate 'subsystem == "local.jeffdekerj.concierge"'`. A turn that ends
  "nothing heard" at about -55 dBFS was a silent room; one at -15 dBFS or
  louder had sound the recogniser made no words of. The wake word's own
  lines stay out of the stored log, as before.
- **A headset that is off still is the microphone, and sends silence.** On
  2026-11-27, with the owner away, the Mac's input was the Shokz USB
  adapter and every buffer was pure silence: -120 dBFS, where a quiet room
  on a live microphone is about -58. Nestor then hears nothing at all, by
  name or in a conversation. This is the likely cause of "Nestor did not
  respond" that morning. The wake listener now writes one kept line when
  the microphone has sent only silence for a minute ("has sent only
  silence for a minute; Nestor cannot hear") and one when sound returns.
  With the lid open the cure is Settings › Voice › Microphone › This Mac's
  own microphone.
- **A closed lid cuts the Mac's own microphone.** At the desk, lid closed on
  the external screen, the built-in microphone also reads -120 dBFS. So
  with the headset off there is no microphone at all, and no setting helps:
  Nestor is deaf until the headset is on or the lid is open.
- **Putting the engine on a named microphone is not reliable.** On
  2026-11-27, lid closed, the built-in microphone with voice processing
  started on a fresh launch and on the first switch, and failed on a later
  switch with avfaudio error -10875 (and -10851 without voice processing).
  An engine that was once put on a device also failed when put back on the
  headset. So every way of starting gets a fresh `AVAudioEngine`, and the
  last way is always the Mac's own choice. Not yet tried with the lid open.
- **Sound-system errors at the start of a conversation mean nothing.** "failed
  to run downlink DSP (state fault)" and "failed to write uplink microphone
  input signal" appear when echo cancellation is switched on or off, in
  conversations that work as in ones that do not.
- **Killing the app counts as a crash to macOS.** After `kill`, the next
  launch shows "unexpectedly quit while reopening windows" and opens no main
  window until it is answered. Quit through the app's menu when the owner is
  at the desk; answer Reopen with the computer-use tools otherwise.
- **Two runners at once.** The Mac is the runner by default. A Mac that comes
  back on during a spark takeover runs its jobs too, until its `.env` says
  `CONCIERGE_RUNNER=0`. Then every phone notice comes twice ([takeover.md](takeover.md)).
- **Skills run `Scripts/host.py` first.** Paths, WhatsApp on or off and the
  dates come from it, not from the skill text. A source a host lacks is left
  out quietly, never reported as down. The skills live in `~/.claude`, so a
  host needs both repos pulled.
- **The secrets guard refuses `cat > .env` and printing `.env`.** Write it with
  the editor tool and read names only (`cut -d= -f1 .env`).
