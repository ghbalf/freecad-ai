# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **Trace Engine provider with a Connect Trace button.** Trace Engine is a free,
  open source app that runs models on the computers you own. Choose it in the
  Settings dialog or in Edit → Preferences, click **Connect Trace**, and approve
  the same code in Trace Engine: the base URL and key are filled in, and Save
  keeps them. The default model is `default`, the one chosen in Trace Engine.
  Proposed by the person who makes Trace Engine, who disclosed the affiliation.

## [0.37.0-alpha] - 2026-12-27

Sketches learn polygons and smooth B-splines and say where they lie in space;
`offset` on XZ/YZ sketches works as documented. Two new provider presets
(Atlara, TrustedRouter), Mistral reasoning models work, and two macOS fixes.

### Added

- **Sketches can hold polygons and smooth B-splines** (#215). `create_sketch` now
  accepts `polygon` (closed straight segments through `points`), which only
  `edit_sketch` knew, and both tools accept `bspline`: a smooth curve through
  `points`, closed when `closed` is true. A closed B-spline pads directly, so free
  profiles such as cams no longer need Python.
- **Sketches say where they are** (#214). For anything but a plain XY sketch,
  `create_sketch` reports the sketch's origin and its local X/Y axes in global
  coordinates, so geometry on a face can be placed where it is meant to go.
- **Atlara provider preset.** An OpenAI-compatible API at
  `https://api.atlara.ai/v1` serving open-weight models plus Claude, GPT and
  Gemini on prepaid credits, listed after Synap in the Settings dialog. The
  default model is `DeepSeek-V4.1-Flash`. Keys come from
  https://cloud.atlara.ai; model ids and capabilities are public at
  https://api.atlara.ai/v1/model-catalogue. By default a request may be served
  by another Atlara user's computer, unless "Other people's machines" is
  switched off in the Atlara dashboard. Proposed by someone who works on
  Atlara, who disclosed the affiliation; no revenue share, referral or
  tracking is involved.
- **TrustedRouter provider preset.** An OpenAI-compatible multi-provider
  gateway at `https://api.trustedrouter.com/v1`, listed after Atlara in the
  Settings dialog. The default model is `deepseek/deepseek-v4-flash`; any chat
  model id from https://api.trustedrouter.com/v1/models can be entered instead.
  Keys come from https://trustedrouter.com/console/api-keys. Proposed by
  someone who works on TrustedRouter, who disclosed the affiliation.

### Fixed

- **`offset` moves XZ and YZ sketches along their normal** (#213). In a body,
  `create_sketch(plane="XZ", offset=40)` moved the sketch 40 mm up in Z, and on YZ
  40 mm along Y, instead of away from the plane. Offsets now follow each plane's
  normal (XY +Z, XZ −Y, YZ +X). A sketch without a body ignored `plane` and `offset`
  completely and always lay in XY; it now lies on the requested plane too.
- **Sketch tool descriptions no longer claim that circles get constraints.** Only
  rectangles do; circles and arcs are placed without any.
- **Sketch tools say why a sketch doesn't solve** (#211). `create_sketch` and
  `edit_sketch` reported "Over-constrained" for every failed solve. They now name
  the cause FreeCAD reports (malformed, conflicting or redundant constraints, or a
  failed solve) and list the constraints concerned, numbered from 0 like
  `remove_constraints`. In a test, a model spent seven rounds chasing a malformed
  constraint that had been reported as over-constrained.
- **Sketch tools document the point numbers** (#210): `3` is the centre of a
  circle, arc or ellipse, geometry `-1`/`-2` are the X/Y axes, and `-1` point `1`
  is the sketch origin, with an example that centres a circle.
- **A profile can leave `temperature` out of its requests (#199).** Set a
  `temperature` row in the profile's Model Parameters to `none` (or leave its
  value empty). Mistral's reasoning models, such as `mistral-5-0-nano`, reject
  every temperature but 1.0 with an HTTP 400, and the plugin always sent one.
- **Mistral reasoning models: answers arrive as chunk lists (#201).** Their
  `content` is a list of thinking and text chunks instead of a string, which
  crashed the chat with `TypeError: can only concatenate str (not "list") to
  str`. The answer and the reasoning are now read apart in streamed, plain and
  tool-call responses, and unknown chunk types are never shown as the answer.
- **Mistral reasoning models: the second message no longer fails with
  HTTP 422 (#202).** Stored reasoning went back as `reasoning_content`, which
  Mistral's API refuses. A new per-profile setting, **Reasoning in history**,
  chooses the form: *Auto* (the default) sends a thinking chunk in the message
  content for the Mistral preset and any profile pointed at `api.mistral.ai`,
  and the `reasoning_content` field for everyone else, so existing profiles
  are unchanged. *reasoning_content field* and *Thinking chunk in content*
  force one form for a profile. Skill evaluation keeps the reasoning of
  non-streamed replies too. Both fixes are based on patches by kalbfuss.
- **Code in the chat is monospaced on macOS.** The chat asked only for a font
  family called `monospace`, which macOS does not have, so Qt drew code
  blocks, inline code and tool output in the proportional system font. It now
  names Menlo and Consolas as fallbacks. Linux is unchanged. (#205, thanks
  @Alvaroleal)
- **`translations/update_translations.sh` runs on macOS.** It used `mapfile`,
  which the bash 3.2 that macOS ships doesn't have; a read loop now collects the
  source files. Only matters to translators and developers. (#206, thanks
  @Alvaroleal)

## [0.36.1-alpha] - 2026-12-19

A patch release for the built-in MCP server and for running FreeCAD 1.0.x
next to 1.1 or later.

**Behaviour change:** a filled-in **Allowed Host headers** list now adds to the
loopback names and the Server host instead of replacing them. A setup that
works today keeps working; it can only accept more of this machine's own names.

### Fixed

- **Allowed Host headers add to the defaults instead of replacing them (#189).**
  Filling in the list used to drop the loopback names and the **Server host**
  itself from what the server accepts: bound to `192.168.1.50` with only a
  hostname listed, an agent dialling `192.168.1.50` got `403`. Both are now
  always accepted, and the list adds the other names agents dial. With
  `0.0.0.0` the list still has to name every address agents use.
- **A refused request now says why in the Report view (#189).** A `403` for an
  unknown `Host` header was silent in FreeCAD. The first one per value now logs
  the `Host` that arrived and the list it was compared with, so a typo such as
  a dot instead of a comma between two addresses shows at once.
- **Settings warn about allowed-host entries that can never match (#189).** A
  red line under the field names entries like `192.168.1.75.192.168.1.50` or
  `*`; its tooltip says to list this machine's addresses, not the agents'.
- **The connect box shows an address other machines can dial (#190).** With
  **Server host** `0.0.0.0`, AI Settings → MCP Servers → Connect an external
  agent showed `http://127.0.0.1:PORT/mcp`, which works only on the FreeCAD
  machine itself, while `0.0.0.0` exists for agents on other machines. The URL,
  and every snippet built from it, now uses the first **Allowed Host headers**
  entry that isn't a loopback name. With only loopback names or an empty list,
  it still shows `127.0.0.1` (`[::1]` for `::`). A concrete Server host such
  as a LAN IP is shown as before.
- **FreeCAD 1.0.x keeps its settings when you also run 1.1 or later (#191).**
  FreeCAD 1.0.x keeps the workbench's settings in `~/.config/FreeCAD/FreeCADAI/`,
  the folder that FreeCAD AI before v0.13 used. Every start of FreeCAD 1.1 or
  later took that folder for an old leftover: the first one moved it into its
  own settings folder, later ones renamed it to
  `FreeCADAI.duplicate-cleanup-<number>`, so 1.0.x started with empty
  settings each time and the renamed folders piled up. A folder that a FreeCAD
  version is using is now left alone; a first start of 1.1 or later copies its
  settings instead of moving them. Nothing was deleted before: earlier
  settings are in the `.duplicate-cleanup` folders next to it.

## [0.36.0-alpha] - 2026-12-19

### Added

- **`create_hole`: holes with countersink or counterbore (#184).** Drills a
  PartDesign Hole at the centre of every circle in a sketch: through all or
  to a depth, flat or angled end, with an optional countersink (diameter,
  angle) or counterbore (diameter, depth) for screw heads. The drilling
  direction is detected, like `pocket_sketch`. Until now an agent had to
  subtract cylinders and cones, which leaves no editable hole feature. The
  hole rule in the Act prompt names it.
- **`import_file`: STEP, IGES, BREP, STL, OBJ, DXF and SVG in (#184).** The
  counterpart of `export_model`; the importer is picked by extension. STEP
  keeps the file's names and assembly structure; STL/OBJ arrive as meshes,
  and the result says a mesh is not a solid. A DXF or SVG drawing can become
  one sketch (`mode: "sketch"`), placed in a Body on its XY/XZ/YZ plane when
  `body_name` is given. In the GUI, FreeCAD's DXF importer opens an options
  dialog that would block the call until someone clicks it: it is switched
  off for the import and the user's setting restored. The active document
  stays the same, and the result lists what arrived and its size
  (`2 solids, 1125.66 mm³ (42 x 12 x 10 mm)`, `4 lines, 1 circle (60 x 30 mm)`).
- **Angles in degrees or radians, in every tool** (`freecad_ai/tools/angles.py`).
  A plain number is in degrees. The tools that take angles
  (`create_sketch`, `edit_sketch`, `revolve_sketch`, `transform_object`,
  `duplicate_object`, `polar_pattern`, `multi_transform`, `create_hole`) accept
  `angle_unit: "rad"` to switch the whole call to radians, and an angle given
  as a string with its own unit (`"90 deg"`, `"90°"`, `"1.5708 rad"`) always
  uses that unit. An angle that can't be read fails the call with a message
  instead of building something else.
- **New skill `partdesign-modeling`** (`skills/partdesign-modeling/SKILL.md`).
  Modeling practice for parametric PartDesign models: a meaningful origin, named
  parameters in a VarSet, fully constrained sketches. The model loads it when the
  user asks for an editable model, or call it with `/partdesign-modeling`.
  `create_primitive` and `create_body` now tell the model to keep one connected
  solid per Body: FreeCAD 1.0.x silently drops a disconnected solid at the next
  feature, 1.1+ keeps a multi-solid Body, and neither flags it.
  ([#163](https://github.com/ghbalf/freecad-ai/pull/163); thanks @s-light)
- **`list_documents` shows which document links to which** (`freecad_ai/tools/freecad_tools.py`).
  Each document lists the open documents that link into it directly
  ("linked from A, B"), and a document FreeCAD loaded only partially, because it
  was reached through a link, is marked as partial. Direct links are read from each
  object's `OutList`, because `getDependentDocuments()` also lists indirect ones.
  ([#167](https://github.com/ghbalf/freecad-ai/pull/167); thanks @s-light)
- **The chat names the context your local server actually loaded (#158).**
  Ollama, llama.cpp, LM Studio and vLLM report the context they run a model
  with, which is often much smaller than the model can do (Ollama's default
  is a few thousand tokens). When that is less than the system prompt and
  tool definitions need, or less than the profile's "Compact above"
  setting, a note in the chat says so and how to raise it on each server.
  Asked only for the Ollama and Custom providers, never for cloud
  providers; a model the server hasn't loaded yet is asked about again
  before the next request. Informational only: nothing is blocked or
  changed. Tested against Ollama 0.40, llama.cpp b13119, LM Studio
  (llmster 0.1.5) and vLLM 0.35.0 on Linux.
- **External agents read a keyring or file token from an environment variable
  (#146).** When the MCP server's bearer token is a `cmd:` or `file:` source,
  the Claude Code command in "Connect an external agent" now stores
  `Authorization: Bearer ${FREECAD_MCP_TOKEN}` instead of the token itself,
  so `~/.claude.json` holds no plain-text copy. A new Launch line, e.g.
  `FREECAD_MCP_TOKEN="$(secret-tool lookup …)" claude`, sets the variable
  when you start the agent; use it in a POSIX shell such as bash or zsh, as
  an alias, a function or a wrapper script (tested on Linux only). Commands
  the agent runs can read the variable too. Gemini CLI and
  Qwen Code still get the literal token, and the box says so. For Codex, add
  `bearer_token_env_var = "FREECAD_MCP_TOKEN"` to the server's entry in
  `~/.codex/config.toml`. An unedited Claude Code entry is updated
  automatically; an edited one gets the new form from "Reset to defaults".
  A literal token works exactly as before.
- **Warning when the prompt and tools alone don't fit (#158).** The system
  prompt and tool definitions go out with every request (about 16,600
  tokens in Act mode with all built-in tools). When they exceed the
  profile's "Compact above" value, the chat shows their sizes and what to
  change, once per chat and model. Compaction itself is unchanged, and the
  model's real limit is not detected: the check only knows the setting.
- **German strings for the Settings pages, chat, code review, and the skill
  optimizer and restore dialogs.** 307 strings, most of the Settings dialog
  among them, were still shown in English.

### Changed

- **Arc angles and sketch `Angle` constraints are now in degrees.** Until now
  `start_angle`/`end_angle` of an arc and the `value` of an `Angle` constraint
  in `create_sketch` and `edit_sketch` went to FreeCAD unconverted, which
  means radians, while every other angle in the tools was in degrees and the
  descriptions named no unit. A caller that sends radians gets a different
  shape now, not an error: pass `angle_unit: "rad"` to keep radians. The
  sketch report also shows `Angle` constraints in degrees.
- **Shorter Act prompt (#159).** 26 lines that largely repeated the tools' own
  descriptions are gone; the rules and the enclosure recipe are
  unchanged. In tests with kimi-k2.6 and a local qwen3.8 27B, tool choice
  was about the same (qwen3.8: 106 vs 108 of 114 before); smaller models
  were not tested. The instructions sent to external MCP agents share the text.
  Saved custom prompts are not touched.

### Fixed

- **The `execute_code` dry run sees the document as it is (#165, #166, by
  @s-light).** The sandbox pre-check worked on the last *saved* file, so code
  that used unsaved objects failed there although it was valid, and documents
  linked from another file were missing. It now snapshots the open document
  and the documents it links to, unsaved edits included. Tracebacks no longer
  repeat the whole script, and multi-line strings in the code stay as written.
- **An MCP client that hangs up no longer ends FreeCAD (#182).** When a
  client gave up on a long tool call (a timeout, a crash) the call still
  finished, and writing its reply to the closed connection terminated
  FreeCAD, unsaved documents and all: FreeCAD embeds Python without Python's
  usual `SIGPIPE` setting. The MCP server now ignores `SIGPIPE` when it
  starts, so the failed write is just an error.
- **MCP tool calls that overlap get their own results, and a busy FreeCAD
  says so (#182).** Tool calls run one at a time on FreeCAD's main thread.
  When calls overlapped, the second one could return an error as soon as the
  first finished and still run afterwards, changing the document behind the
  client's back. Each call now waits for its own result. A call that waits
  more than 30 s for the main thread is answered at once with an error naming
  the call that is still running (`FreeCAD is still running 'execute_code'
  (started 95 s ago); this call ('list_documents') was not run`) and is
  dropped, not run later. The chat still waits as long as a call takes.
- **Code that fails no longer leaves another document active (#183).** When
  `execute_code` ran code that opened or created a document and then raised
  an error, the new document stayed active and the next tools silently
  worked in it. It now returns to the document the code ran in, as it
  already did when the code succeeded. If that isn't possible (the code
  closed it), the result says `Active document changed: 'A' → 'B'`.
- **The viewport tools say which document they act on (#183).** `set_view`,
  `capture_viewport` and `zoom_object` name the document in their result
  (`Set view to front in 'rechenschieber'`). `zoom_object` also looked in
  FreeCAD's active document instead of the visible one, unlike every other
  tool; it now follows the visible one too.
- **A sketch without constraints is no longer reported as fully constrained.**
  `create_sketch` and `edit_sketch` read the result of `sketch.solve()`, a
  status code where 0 means solved, as the remaining degrees of freedom, so
  every sketch that solved was "Fully constrained". They now report
  FreeCAD's own count (`Under-constrained (4 DOF remaining)` for one free
  line). Checked on FreeCAD 1.0.1, 1.1.4 and 26.3. The `create_sketch`
  constraint example also used keys the tool ignores (`object1:'Edge1'`); it
  now shows `first`/`value`.
- **A modeling step that breaks the document is undone and reported (#174).**
  FreeCAD logs most recompute failures instead of raising them, so a tool
  that created a broken feature (a sketch attached to its own Body as in
  #168, or a Pad with no profile) reported success, and the next step failed
  with no visible cause. Now the step is undone and the tool returns
  FreeCAD's own reason, for example `Pad is invalid: No object linked`. The
  same happens when a tool reports a failure after creating part of its
  result, and the undo now works on documents with undo switched off too.
  Steps that break an *existing* object (a dimension change that costs a
  Fillet its edge, a forced `delete_object`) are kept, with a warning naming
  what broke. Over-constrained new sketches are kept as before; the sketch
  tools report them. Objects that were already broken or waiting for a
  recompute, and everything that depends on them, are never blamed on the step.
- **MCP tool calls no longer run on the GUI thread.** The handler only
  writes a request to the server's pipe and waits for the reply, but it ran
  on the GUI thread like a FreeCAD tool, so a slow MCP server froze the UI
  for as long as the call took, and a server that itself needs the GUI
  thread (one that drives FreeCAD through an RPC addon) deadlocked it: the
  call waited out the 300 s backstop, and FreeCAD stayed frozen for about
  ten minutes. MCP tools are now registered with `main_thread=False`, like
  `execute_code_headless`. An MCP server that does need the main thread
  would have to opt back in per tool.
- **A stdio MCP server that dies fails its pending requests at once.** The
  reader thread exited on EOF without telling the callers, which then sat
  out their full timeout (600 s by default). They now get an error response,
  "MCP server closed the connection", as soon as the pipe closes.
- **Skill reset prompt can be translated.** Its text was built before the
  lookup, so no translation could match.
- **`update_translations.sh` skipped the settings pages.** It now finds every
  file with translatable strings.
- **A custom system prompt no longer breaks Plan mode (#161).** It replaced
  the instructions of every mode, so Plan mode (and Act mode without tools)
  told the model to call tools it doesn't have. Now its `## Mode: …`
  section is swapped for the current mode's there, and the API reference
  and conventions are added if missing. In Act mode with tools the text is
  sent unchanged. Rules written inside the Act section don't apply in other
  modes; put them before it or under another heading. A `## Mode: Plan`
  section you already wrote is kept in Plan mode, and still sent in Act mode
  as well. Short custom prompts get about 10,000 characters longer outside
  Act mode with tools.
- **The retry after a code error keeps your custom system prompt.** It was
  sent with the default instructions instead.

## [0.35.0-alpha] - 2026-11-22

### Added

- **Use FreeCAD AI from an external agent (#139).** Claude Code, Gemini
  CLI, Qwen Code or any other MCP client can drive FreeCAD through the
  built-in MCP server, signed in to that agent's own subscription, free
  tier or local model. AI Settings → MCP Servers has a new box, "Connect
  an external agent". It shows the endpoint URL, the
  `Authorization: Bearer …` header (only when a token is set) and a
  generic JSON config block, each with a Copy button. A dropdown gives a
  ready-made command per agent. Values follow the host, port and token
  fields as you edit them. Only the Claude Code command was tested by
  the maintainer; the others are copied from each tool's docs and say so.

- **The agent commands live in `config.json` (`mcp_agent_recipes`).**
  They are added once and never overwritten by a release, so you can fix
  an entry when an agent CLI changes its syntax. Edit the file while
  FreeCAD is closed; it writes its in-memory copy back on the next save.
  An empty list stays empty. "Reset to defaults" restores the shipped
  entries after writing the old list to
  `mcp_agent_recipes.<YYYYMMDD-HHMMSS>.json` in the config directory; if
  that backup can't be written, nothing changes. When a default command
  changes in a later release, this CHANGELOG will say so; click Reset to
  pick it up.

- **Start the MCP server when FreeCAD starts.** A new checkbox under
  Built-in MCP Server, off by default. A failed start (port taken, a
  token with non-ASCII characters) goes to the Report view as a warning,
  never a dialog. The toolbar button reflects the running server.

- **FreeCAD tool guidance as MCP server instructions.** Every client now
  receives, in its `initialize` result, the same tool-strategy rules our
  own chat gives the model: which tool for what, keep the parametric
  history, first-class tools before `execute_code`, `create_body` before
  sketch workflows. Both share one source, so they can't drift apart.

- **The MCP server token can come from a keyring or a file.** Like
  provider API keys, the Settings field and `MCP_AUTH_TOKEN` now accept
  `file:/path` and `cmd:command`, for example
  `cmd:secret-tool lookup service freecad-ai-mcp`, so the token need
  not sit in `config.json`. It is read when the server starts. If the
  source fails, times out or is empty, the server does not start and the
  Report view says why; it never runs without the token. A locked keyring
  can hold FreeCAD for up to 10 seconds at autostart while its unlock
  prompt is open. The "Connect an external agent" box still copies the
  real token into the agent's config (#141; agent-side helpers: #146).

- **`create_document` and `open_document` tools.** An agent can now
  start a new document or open a saved `.FCStd` itself. When the file is
  already open, `open_document` switches to it. Modelling tools that need a
  document now name these two in their error (#149).

- **`save_document` and `close_document` tools; `get_document_state` takes
  a `document`.** `save_document` saves in place or to a new `.FCStd` path.
  It won't replace another existing file unless `overwrite` is true, and it
  never writes over a file another open document has loaded. `close_document`
  refuses to drop unsaved changes unless `discard_changes` is true. FreeCAD's
  own close would discard them without asking. Without a GUI there is no way
  to tell, so it refuses there too. `get_document_state` can inspect another
  open document without switching to it (#152).

- **Opper provider preset.** A European AI gateway with an OpenAI-compatible
  API, listed next to Requesty. Base URL `https://api.opper.ai/v3/compat`,
  default model `anthropic/claude-sonnet-5-5`. Opper stores no prompts or
  responses by default; requests go to the model provider that serves them;
  each model's provider, region and retention are listed at
  https://opper.ai/models. Keys come from
  https://platform.opper.ai.
  Contributed by @Felixkw12 (#138), who disclosed the affiliation; no revenue
  share, referral or tracking is involved.

- **Synap provider preset.** An OpenAI-compatible API for open-weight
  models at `https://synap402.com/v1`, listed after DemonRoute and
  Runcrate in the Settings dialog. The default model is `synap-v1`
  (an auto-routing alias). Keys and a free tier come from
  https://synap402.com/account. Model catalog and live prices are public
  at https://synap402.com/v1/models. Contributed by @weare-linkrra (#148), who
  works on Synap/Linkrra and disclosed the affiliation; no revenue share,
  referral or tracking is involved. Tool calling with `synap-v1` was tested
  live through the add-on's own `LLMClient`, streaming and non-streaming.

- **Retention limits in the Settings dialog.** A new *Saved Files* group
  under Behavior (also on Edit → Preferences → FreeCAD AI → Behavior) sets how
  many saved conversations, session logs and document backups to keep, and
  an age limit in days for all three. Until now these were `config.json`
  only. Every box defaults to **keep all**, so nothing changes until you set
  a limit; older files go the next time one of that kind is saved.
- **The Settings dialog remembers its size.** It reopens at the size you
  last closed it at, whether with Save or Cancel (`settings_dialog_size`).
  It never opens narrower than its layout needs (#78) or larger than the
  screen.

### Changed

- **The legacy-era `initialize` result now carries `instructions`.** All
  three legacy protocol revisions (2025-03-26, 2025-06-18, 2025-11-25)
  define the field. This is a deliberate change to those bytes, covered
  by its own test; clients that ignore unknown or optional fields see no
  difference.

### Fixed

- **`config.json` is now private to its owner (mode 600).** It can hold
  API keys and the MCP bearer token, but it was written with the default
  umask: mode 664 on a typical Linux desktop, which every local user can
  read. An existing file is tightened the next time settings are saved.
  On Windows the mode has no effect (#140).

- **External agents now get the key tool rules even when they cap the
  server instructions.** Claude Code cuts them at about 4 KB, which lost
  the "first-class tools over raw code" rule and the enclosure pattern
  from our 5.3 KB text. The MCP server now sends the four **Important**
  rules first, then the tool list and the enclosure pattern; nothing is
  dropped, and the chat prompt is unchanged (#144).

- **An external agent can now work in an empty FreeCAD.** With the MCP
  server started at FreeCAD startup and no file open, every tool refused
  with "No active document", including `execute_code` running
  `App.newDocument()`, which our own prompt recommends. `execute_code` now
  runs without an active document (no undo step is recorded, since there
  is no document to record it in), and a document the code creates becomes
  the active one (#149).

- **`create_primitive` and `create_wedge` no longer name the feature
  `…001`.** When they auto-created a Body, both objects got the same label,
  and FreeCAD's label uniqueness renamed the feature: "a box labelled
  Plate" came out as Body `Plate` with feature `Plate001`, and even an
  unlabelled box was `Box001`. `label` now names only the feature, as its
  description always said. A new `body_label` parameter names the Body,
  which otherwise gets the default `Body`. Behaviour change: an
  auto-created Body is no longer labelled after the shape (`Box`, `Wedge`)
  or after `label` (#154).

## [0.34.0-alpha] - 2026-11-15

### Added

- **Runcrate provider preset.** An OpenAI-compatible API for open-weight
  models at `https://api.runcrate.ai/v1`, listed after DemonRoute in the
  Settings dialog. The default model is `deepseek-ai/DeepSeek-V4.1-Flash`.
  Keys come from https://www.runcrate.ai/dashboard/api-keys. Proposed by
  someone who works on Runcrate, who disclosed the affiliation; no revenue
  share, referral or tracking is involved. Tool calling on the default
  model was tested live through the add-on's own `LLMClient`.

- **DemonRoute is now a provider preset (#128).** It's a prepaid gateway
  to open-weight models at `https://api.demonroute.com/v1`, using
  OpenAI-style requests. The default model is
  `huihui-ai/Huihui-Qwen3.5-27B-abliterated`. Proposed by DemonRoute's
  founder, who disclosed the affiliation; no revenue share, referral or
  tracking is involved. DemonRoute says it doesn't store prompts, but it
  forwards them to third-party upstream hosts (mainly Featherless, per
  the operator) that have their own retention policies. We accepted the
  operator's tool-call test of the default model and haven't run one
  ourselves, so please report any Act-mode failures. If users report
  problems with the service, the preset will be removed.

- **Requesty provider preset.** An OpenAI-compatible gateway, listed next to
  OpenRouter in the Settings dialog and the preferences page. Base URL
  `https://router.requesty.ai/v1` (EU: `https://router.eu.requesty.ai/v1`),
  default model `anthropic/claude-sonnet-4-6`. Keys come from
  https://app.requesty.ai/api-keys. Contributed by @Thibaultjaigu (#96),
  who disclosed the affiliation; no revenue share, referral or tracking
  is involved.

### Fixed

- **Newer OpenAI models no longer get `max_tokens` (#131).** Only names
  starting with `gpt-5` used to switch to `max_completion_tokens` and drop
  `temperature`. Now o-series models (`o1`, `o3-mini`, `o4-mini`), GPT-5 and
  later, and fine-tuned `ft:` IDs of those all switch on the OpenAI
  provider, so OpenAI no longer rejects them. Older GPT models keep
  `max_tokens` and your temperature, and other OpenAI-compatible providers
  are unchanged. A
  `max_completion_tokens` row in Model Parameters now works on any provider:
  it is sent as the only token limit. Before, it was overwritten on
  `gpt-5`, or sent alongside `max_tokens` elsewhere. Contributed by @vdtdg.

- **VarSet and spreadsheet edge cases from the #121 review (#126).**
  - A new variable with a compound unit (`"5 kg*mm"`) used to be stored
    as a bare `5.0`, silently dropping the unit. It is now refused with
    an explanation.
  - Text that is only a unit symbol (`"in"`, `"h"`) used to become a
    quantity (`25.4 mm`). It is now stored as text.
  - `edit_variable_set` and `create_variable_set` refuse variable names
    that are units or constants (`mm`, `in`, `pi`). FreeCAD can't parse
    `Vars.mm` in an expression, so such a variable could never be used.
  - Removing an existing unit-named variable is no longer blocked by an
    expression like `10 mm` on the same VarSet.
  - `edit_spreadsheet` reports a formula FreeCAD can't evaluate as an
    error and changes nothing. This covers an unparsable formula
    (`"=width*"`), which FreeCAD stores as text, and a bad reference,
    which evaluates to `ERR: …`. Both used to be reported as success.
  - `edit_spreadsheet` refuses to remove an alias that a formula written
    in the same call uses. The use check only looked at the formulas
    already in the sheet.
  - `set` arguments written as a Python-style dict (`{'width': 60}`) are
    now accepted, as JSON already was.

## [0.33.0-alpha] - 2026-10-10

### Added

- **Reference button: attach the current selection to a chat message.**
  Select an object, face, edge, or vertex, click **Reference**, and an
  `@Name` token (e.g. `@Pad.Face3`) drops into the input with a chip in
  the attachment strip. Sending the message attaches a short text
  snapshot per reference — object type, placement, and bounding box, or
  for sub-elements their classification, area/length, center, and normal
  — so the LLM knows which geometry each `@token` means without
  re-inspecting the model. Chips deduplicate on object + sub-element;
  `@` tokens use the object's immutable internal name, so renaming an
  object never desyncs chip, token, or snapshot (the label still
  appears in the description text).
- **Maintain VarSets and Spreadsheets, delete objects** (#121).
  `read_variable_set` / `edit_variable_set` and `read_spreadsheet` /
  `edit_spreadsheet` read and change parameters after creation: set
  changes or adds, remove deletes, and one bad entry changes nothing.
  Spreadsheet keys take an alias or a cell address. Removing anything an
  expression or formula still uses (other sheets, `$B$1`, ranges like
  `B1:B3` included) is refused and names the user. `delete_object`
  refuses while dependents exist unless `force=true`; the Body, Part or
  folder holding an object doesn't count. Deleting a Body deletes its
  features, as in the GUI, and deleting a feature moves the Body's Tip back.

- **Perplexity is now a provider preset.** Pick it from the provider
  dropdown in Settings instead of configuring a Custom endpoint by hand.
  It routes through Perplexity's Orchestrator API
  (`https://api.perplexity.ai/router/v1`), which accepts OpenAI-style
  chat-completions requests. The default model is `perplexity/kimi-k3`.
  Contributed by @Safwatsohail. `kimi-k3` handles tool calls (the
  maintainer has used it in another agent), but this preset has not been
  tested inside FreeCAD AI yet; please report any Act-mode failures.

### Changed

- **Compact above now defaults to 64,000 tokens on new installs** (was 20,000). Tool schemas and the system prompt alone take about 16,500 tokens per request, so the old default compacted after a handful of turns. Existing configurations keep their saved value; raise it on Behavior → Limits if you want the new default. Ollama users: make sure the server's context is at least as large (`OLLAMA_CONTEXT_LENGTH=65536`), see the README.

### Fixed

- **`modify_property` on a spreadsheet alias reported success, then lost
  the change on reload** (#121) — it now refuses and points to
  `edit_spreadsheet`, which writes the cell contents. It also converts
  `"60"` for Float/Integer/Bool properties instead of failing.
- **`create_variable_set` ignored units** (#121) — `"50 mm"` now becomes
  a Length, `"30 deg"` an Angle, and a failed create no longer leaves a
  half-built VarSet. `create_spreadsheet` writes the name before the value.
- **Windows: every headless child opened an empty console window** (#124).
  FreeCAD is a GUI process, so Windows gave each console child its own
  window: the sandbox dry-run on every `execute_code`, `execute_code_headless`
  and FEM runs, the `cmd:` API-key command on every request, and stdio MCP
  servers. They now start with `CREATE_NO_WINDOW`; Linux and macOS get
  exactly the arguments they got before. The sample file-attach hook does the
  same. Contributed by @Misaka0x26FE (#125). **Untested on Windows:** neither
  the contributor nor the maintainer has a Windows machine, so the fix is
  covered only by simulated tests. Please report whether the windows are gone.

## [0.32.0-alpha] - 2026-10-04

### Added

- **Skills written for other agents now work here (Agent Skills format).**
  A skill folder from Claude Code, Codex, Gemini CLI and others loads
  unchanged: the full frontmatter `description` is kept (up to 1024
  characters; the skill list in the prompt shows 300), and every file in the
  folder is reachable by the relative path its `SKILL.md` links to
  (`references/tables/m3.md`, `forms.md`) through `use_skill(name,
  resource=...)`, at most 100 KB per file and 500 files per skill. Binary
  files are refused. Old `resource='m3'` keys keep working, and the manifest
  groups the files into Documents / Scripts / Assets.
- **`run_skill_script(skill, script, args)`** runs a skill's Python (`.py`)
  scripts inside FreeCAD, as `__main__` with `sys.argv` and `__file__` set;
  `sys.exit(n)` with `n != 0` is reported as an error. Outside Dangerous mode
  every `.py` in the script's own folder (including subfolders such as
  `node_modules`) is validated first, and a script whose folder holds code the
  validator cannot see (`.so`/`.pyd`, a `.pyc` outside `__pycache__`, a `.py`
  file or directory symlinked outside the skill, or 500 or more files) is
  refused. `args` may be a string or a list. Non-Python scripts can be read but not run.
- **Extra skill folders** (Settings → Tools → Skills, one path per line with
  a *Browse…* button, or Edit → Preferences; `extra_skill_dirs` in
  `config.json`). Empty by default, so nothing changes until you add one. `~`
  is expanded; missing or unreadable folders are skipped. Precedence is
  built-in < extra folders < your user skills folder. Skills from these
  folders are tagged ↗ in the list, with their compatibility in a tooltip.
  Skills there can run Python inside FreeCAD; only add folders you trust.
- The built-in skills are valid Agent Skills (enforced by
  `tests/unit/test_skill_conformance.py`), so they also load in other
  harnesses, most usefully there together with our MCP server.
- Not included: `allowed-tools` in frontmatter is not enforced, and
  other harnesses' skill folders are not discovered automatically or
  installed from URLs; add them by hand as extra skill folders.
- **`execute_code_headless` runs long Python jobs in a separate FreeCAD
  process** (#114). Heavy booleans, batch exports or analyses no longer
  freeze the GUI, and a crash in the code cannot take FreeCAD down. The
  process works on a copy of the active document (unsaved edits included)
  and never changes the open one; results come back as printed output plus
  any files written under `WORK_DIR`, kept in the last 20 run folders under
  the config directory's `headless/`. Default timeout 600 s; the chat's Stop
  button ends a run. Verified on Linux only: the macOS and Windows code paths
  exist but are untested.
- **`run_fem_analysis`** (#113): solves an existing FEM analysis with
  CalculiX in a separate FreeCAD process (FreeCAD stays responsive) and
  returns max von Mises stress, max displacement and mesh size. A Gmsh mesh
  is regenerated on every run (or created if the analysis has none, size
  via `mesh_size`); a missing CalculiX solver is added for the run. Results
  are imported into the open analysis, replacing earlier ones, so they can
  be colour-plotted. Setting up the analysis (material, constraints, loads)
  stays with `execute_code`. Tested on Linux only; the macOS/Windows paths
  to `ccx` and `gmsh` are untested.
- **MCP clients now see `capture_viewport` screenshots** (#112). Over MCP
  the result carries the PNG as an `image` content block after the text, in
  both protocol eras, so Claude Desktop, Claude Code and other clients can
  check what they just built. The file is still written to `filepath`, and
  clients that cannot show images still get the path as text. The chat
  panel is unchanged.

### Changed

- **A skill's frontmatter is no longer sent to the model** when it is
  invoked; only the instructions below it are, as in other harnesses. The
  model already sees the name and description in the skill list.

### Fixed

- **A `/skill` command that failed now says so in the chat.** When a skill's
  `handler.py` raised, or returned `{"error": ...}` (e.g. `/optimize-skill`
  with no skills to optimize), the chat showed your command and then nothing
  at all: the error result matched neither the "send to the model" nor the
  "show output" branch and was dropped. It is now shown as `Error: ...`. The
  `use_skill` tool path already reported these errors correctly.

## [0.31.0-alpha] - 2026-09-28

### Added

- **A project `AGENTS.md` can now add to your global one instead of replacing
  it (#94).** The loader searches the active document's directory, up to three
  parents, and then the user config directory — and has always returned the
  *first* file it found. So the moment a project grew an `AGENTS.md` next to
  its `.FCStd`, the global `<FreeCADAI dir>/AGENTS.md` silently stopped being
  sent: no warning, nothing in the Report view, the prompt just got smaller.
  The two files are different scopes, not alternatives — the global one holds
  facts about you, the project one holds facts about the project.

  Set `"merge_agents_md": true` in `config.json` and every instruction file in
  the chain is concatenated, **least specific first**: user config, then the
  root-most parent, down to the document's own directory. Later text in a
  prompt carries more weight, so a project file still overrides a global
  default — the ordering preserves the precedence that first-wins gave, rather
  than inverting it.

  Defaults to `false`, so an existing install behaves exactly as it did before.
  Include directives are now resolved per file, against the directory that
  file was found in; previously a single base directory was computed for the
  whole load, which in merge mode would hand every file the same neighbour.

- **Per-profile output cap and compaction threshold (#103).** A profile can
  now carry its own limits, so switching from a cloud model with a 200k window
  to a local 8k model no longer keeps the cloud model's numbers. Put a
  `max_tokens` row in a profile's Model Parameters table to set its output
  cap — it beats Max Output Tokens but never a job's own cap (the reranker
  keeps its 1024). A row that is not a positive integer is ignored with a
  warning in the Report view. The new **Compact above** field under Vision
  sets the profile's compaction threshold; **Use global** takes the Behavior
  page's value. The threshold always comes from the chat profile, even when
  compaction runs on another one. Existing configs are unchanged: no profile
  has either value until you set one.

- **Fallback profiles when the chat model can't be reached (#104).** A new
  *Fallback when the chat model can't be reached* list in the provider
  section names connection profiles to try, in order and once each. A
  connection error, a timeout, HTTP 5xx/429, or an error sent inside a 200
  stream (Anthropic's "Overloaded") before the first stream event moves the
  turn to the next profile; an error after the first event ends the turn as
  before. The request is rebuilt for each profile, so switching vendor
  mid-turn works; a profile without the vision or tool support the turn needs
  is skipped and the skip logged. Only the last profile keeps the 429
  backoff. A short note above the reply names the profile that answered —
  display only, never sent to a model — and Save Log includes every attempt.
  Stop now returns the input within about 2 s even while a request hangs.
  The list is empty by default, so nothing changes until you fill it.
- **Per-profile thinking (#108).** Each connection profile has a *Thinking*
  combo. *Global* (the default) keeps using the Behavior page's value, which
  is now labelled "Thinking (default for profiles)". The combo is editable:
  pick *off*, *on* or *extended*, or type what your model accepts — a level
  such as `low`/`high`/`max`, or a number as an Anthropic token budget.
  *default* sends nothing and leaves it to the vendor. OpenAI-compatible
  providers, Ollama included, receive the value as `reasoning_effort`
  verbatim (`off` → `none`). Test Connection sends the profile's value. The
  wiki's Configuration page has a new section, "Setting up thinking for a
  model". Existing configs are unchanged: no profile has a value until you
  set one.

### Changed

- **Edit → Preferences → FreeCAD AI now shows profiles and utility models**,
  the same *LLM Provider* and *Utility models* sections as the Settings
  dialog, built from one shared widget so the two can no longer differ.
  An OK in Preferences that changed nothing on this page writes nothing
  (#99). The chat panel now refreshes from a config-changed notification, so
  a save from Preferences updates it too, the same as the Settings dialog
  always did.
- **FreeCAD's `user.cfg` no longer holds FreeCAD AI settings.** They used
  to be mirrored under `BaseApp/Preferences/Mod/FreeCADAI`; `config.json`
  is now the only store. A value changed in Preferences under an older
  version is carried over once at the first start, and the group — API
  key included — is then removed. If `config.json` exists but can't be
  parsed, the migration is skipped and retried once the file is fixed, so
  it never overwrites a broken `config.json`. Scripts reading
  `ParamGet(".../Mod/FreeCADAI")` stop seeing values (#99).
- **Edit → Preferences → FreeCAD AI now shows every setting**, in four pages
  (Provider, Behavior, Tools, MCP) built from the same widgets as the
  Settings dialog, so the two windows can no longer disagree (#101).
- The Settings dialog writes only the fields you changed, so a hand-edited
  value a dropdown cannot show is no longer overwritten by an unrelated OK.
- Fields regrouped: a new *Limits* group (max output tokens, context
  window, max tool-loop turns, code execution timeout); viewport capture
  moved into *Behavior*; the MCP group split into *MCP Servers* and
  *Built-in MCP Server*. "Model supports tool calling" is now "Use tool
  calling", which is what the switch does.
- *Default mode* is gone from Preferences: the chat panel's Plan/Act
  dropdown is the control, and it overwrote the Preferences value anyway.
- *Test Reranker* moved next to the Reranker utility dropdown. A provider's
  recommended reranker settings (#10) now apply when you save rather than
  flipping the fields on screen.
- Test Connection uses the saved max output tokens, and the profile's thinking
  value (or the global one when the profile says *Global*, #108).
- Test Connection now sits with the provider fields inside the scrolling
  page, no longer beside OK/Cancel.

- **"Context Window" is now labelled "Compact above" (#103).** It always was
  a compaction threshold, not the model's window; the config key is still
  `context_window` and existing values keep their meaning.
- **The truncation warning names the cap that actually applied (#103)** and
  points at Settings → Behavior or the profile's `max_tokens` row, instead of
  the Model Parameters group the field left in #101.

### Fixed

- **Requests to current Claude models no longer fail with HTTP 400 (#107).**
  Every Anthropic request to Opus 4.7 and later, Sonnet 5, Opus 5/5.5 and
  Fable 5.1 was rejected: the workbench always sent `temperature`, which
  these models no longer accept, and thinking *on*/*extended* sent
  `type: enabled`, which they reject too. Older models (Claude 3.x and 4.0
  to 4.6) get exactly the request they got before. For the current ones the
  global temperature is no longer sent (a `temperature` row in the profile's
  Model Parameters still is), *on*/*extended* become adaptive thinking with
  medium/high effort, and *off* sends no thinking key at all.
- **Quitting FreeCAD during a request no longer crashes it** with
  `QThread: Destroyed while thread is still running`. Running workers are
  kept alive until they end (#104).
- **`prompt_cache_key` is now sent on every turn.** Since v0.27.0 it only
  reached the client when a describe function was set, so the feature did
  nothing on normal turns (#104).
- **Plan mode formats messages for Anthropic correctly.** It used the
  OpenAI style for Anthropic profiles and sent them `reasoning_content`
  keys (#104).
- **Clicking OK in Edit → Preferences no longer switches your connection
  profile to Anthropic (#97).** The provider combo on the preferences page
  listed 12 of the 22 providers the Settings dialog offers. With a profile on
  one of the other ten — Fireworks, xAI, Cohere, SambaNova, MiniMax, Llama,
  GitHub Models, HuggingFace, Zhipu or Custom — the combo fell back to its
  first entry, and FreeCAD writes every preferences page back on OK, including
  pages you never opened. The profile came back as `anthropic` with its own
  model, Base URL and key still attached: #12's symptom, by a path #12's fix
  did not cover. Both lists now hold every provider, in the same order.
  Existing preference values keep their meaning; the ten providers were
  appended, and Cloudflare Workers AI moved down in the Settings dialog to
  match. Since #99 the page shares the Settings dialog's provider list, so
  the lists cannot diverge again.
- A profile whose provider this version does not know is shown as
  "<name> (unknown provider)" instead of as Anthropic, and picking
  Anthropic for it actually switches (#101).
- An untouched profile's Model Parameters table no longer becomes a
  profile override on Save. The table previews what `resolve_params()`
  would actually send — a provider default, or the global temperature —
  for a profile with no params of its own, so you can see it; committing
  that unedited preview silently pinned it onto the profile as an explicit
  override. The Settings dialog and the Preferences Provider page now write
  the table back only when it has actually changed (#101).

### Maintenance

- The unit test suite no longer writes into `~/.config/FreeCAD/FreeCADAI`.
  Each run left folders there, which the workbench's launch-time cleanup
  then renamed to `FreeCADAI.duplicate-cleanup-<number>`. If you ran the
  tests, those folders hold only test output and can be deleted; keep the
  one without a number, which is the real pre-v0.13 migration backup.

## [0.30.0-alpha] - 2026-09-23

### Fixed

- **Switching to the FreeCAD AI workbench no longer recurses until the
  interpreter runs out of stack, and a failed save can no longer destroy the
  configuration (#88).** Reported as `RecursionError` out of `save_config`
  leaving `config.json` **zero bytes** — every setting, every connection
  profile and every stored API key gone. Three defects had to line up:

  The root cause was in the toolbar ticks, not in the config. FreeCAD 1.1.x
  never calls a Python command's `IsChecked()`, so each checkable command
  pushes its own tick with `QAction.setChecked()` at the end of `Activated()`
  — and Qt hands that state change to everything connected *before*
  `setChecked` returns, which FreeCAD routes straight back into `Activated()`.
  Every push therefore synthesised another activation. Selecting the
  workbench, or toggling **Keep Chat Panel Open**, ran that loop hundreds of
  levels deep, inverting `keep_dock_on_workbench_switch` and rewriting
  `config.json` at every level until the stack ran out. The tick is now set
  with the action's signals blocked, the way FreeCAD's own
  `Gui::Action::setChecked` does it.

  The resulting `RecursionError` surfaced at whatever unrelated code happened
  to be running when the limit tripped, which is why it looked like a
  serialisation bug. It landed in `json.dump(config.to_dict(), f)` inside
  `with open(CONFIG_FILE, "w")`, and Python evaluates that argument *after*
  the open has already truncated the file — so the failure took the existing
  config with it. The config is now built first, written to a temp file, and
  moved into place with `os.replace`: either a complete file appears, or the
  previous one is untouched.

  And `to_dict` used `dataclasses.asdict`, which has no cycle detection and
  falls back to `copy.deepcopy` for anything it does not recognise, so it
  could exhaust the stack on its own. Serialisation is now JSON-oriented: a
  value that cannot be written is dropped and its **path is logged**
  (`profiles.<name>.params.<key>`), the rest of the configuration saves
  normally, and any future occurrence names its own culprit instead of
  arriving as a bare traceback.

- **Unticking "Keep Chat Panel Open" no longer closes the chat panel on the
  spot.** The menu entry hid the panel the moment it was unticked — while
  still inside the FreeCAD AI workbench, the one workbench the panel belongs
  to. The setting governs what happens when you *leave* the workbench and
  nothing else, so it no longer moves the panel in either direction; the
  Settings dialog, which changes the same flag, never did. Opening and
  closing the panel remains **Open AI Chat**'s job.

- **A response with an explicit `null` where a list or object was promised no
  longer kills the turn (#89).** Reported against Xiaomi MiMo, where every
  chat ended in `Error: 'NoneType' object is not iterable` before a single
  token was shown, with the tokens billed at the provider. The parser asked
  for `tool_calls` with a `[]` fallback, but a fallback is only reached when
  the key is *absent* — a gateway that spells "no tool calls" as
  `"tool_calls": null` handed back `None`, and iterating it raised. The same
  trap sat on the streaming `delta` and on each tool call's `function`.

  Not MiMo-specific: any OpenAI-compatible endpoint that sends explicit nulls
  hit this, in both the streaming and non-streaming paths. A body that still
  cannot be parsed now reports `Unexpected response format` with the offending
  JSON attached, instead of a bare `TypeError` with nothing to go on.

- **The same null-handling applied to the Anthropic-style parser.** Nothing
  was reported against it, but `api_style` is selectable for any custom base
  URL, so that parser faces third-party gateways too. Two of its traps were
  quieter than #89's: a `tool_use` block with `"input": null` put
  `arguments=None` on the tool call and let the executor discover it, and a
  null `name` announced a call to `None` in the chat. Its streaming generator
  has no exception handler at all, so a null `delta` there ended the turn
  outright rather than costing a single chunk.

- **A chat turn that dies now leaves a traceback in the Report view.** The
  worker caught everything and emitted `str(e)`, so the chat showed one line
  with no file, no line number and no stack — which is how #89 arrived, as a
  bare `'NoneType' object is not iterable` from a codebase with three lines
  that could have produced it. The bubble keeps the short form; the log
  channel now carries the stack the next report can quote.

### Changed

- **The MCP client now acts on the `tools/list` freshness hints it collects.**
  A modern server's `ttlMs` says how long its tool list may be reused. Until
  now the client stored that number and then cached the list for the whole
  session regardless, so a server that added or removed a tool mid-session
  stayed invisible, and `ttlMs: 0` — "do not cache" — was ignored outright.
  Reading the tool list, which happens once per chat turn and on every tool
  search, now re-lists from the server once the TTL has elapsed.

  A server that sends no hints is never re-listed, so nothing changes for a
  legacy server. A re-listing that fails keeps the tools already in hand
  instead of emptying the list, and a server that is down is left alone for
  30 seconds rather than re-probed on every read.

## [0.29.0-alpha] - 2026-09-20

### Added

- **Dual-era MCP server (#64).** The MCP server now answers the stateless
  `2026-07-28` revision alongside the `initialize` handshake it has always
  spoken, from the same `POST /mcp` endpoint. A client says which era it
  speaks per request, by carrying `io.modelcontextprotocol/protocolVersion`
  in `params._meta`; a request without it is served exactly as before.

  `server/discover` is implemented — the bootstrap a stateless client uses in
  place of the handshake. Modern results carry `resultType` and the server's
  identity in per-result `_meta`, and `tools/list` carries the `ttlMs` and
  `cacheScope` freshness hints the revision requires.

  A modern request also mirrors its `method` into an `Mcp-Method` header, and
  its tool name into `Mcp-Name` on `tools/call`, so a proxy or gateway in
  front of the server can allow or deny a call without parsing the body. The
  server refuses a request whose headers disagree with its body, or that
  repeats one of those headers, with `-32020` and HTTP 400 — headers are only
  worth routing on while what they say is what runs.

- **Configurable `tools/list` cache hints.** `mcp_server_tools_ttl_ms`
  (default `300000`) and `mcp_server_tools_cache_scope` (default `private`),
  overridable with `MCP_TOOLS_TTL_MS` and `MCP_TOOLS_CACHE_SCOPE`. Set the
  TTL to `0` to tell clients not to cache the tool list at all.

- **MCP client: protocol era negotiation.** The client announced `2025-03-26`
  on every connection and never asked whether the server spoke anything newer,
  so a stateless `2026-07-28` server — which has no `initialize` at all — could
  not be used. It now opens with the newest legacy revision it understands, and
  treats a `-32601` refusal as the signal to probe `server/discover` and switch
  to the modern era, carrying `_meta` and mirrored headers on every later
  request. A modern `tools/list`'s `ttlMs`/`cacheScope` freshness hints are
  captured on the client but not yet acted on — nothing re-lists tools today.
  Servers that answer `initialize` see exactly the bytes they saw before,
  apart from the requested version string and, for a non-conformant server
  whose `initialize` result omits the required `protocolVersion`, the
  `MCP-Protocol-Version` header that now falls back to it. (#86)

### Fixed

- **An HTTP error status no longer hides the error.** Both HTTP client
  transports treated any non-2xx response as a failed POST, so a JSON-RPC error
  a server reported with a 400 or 404 reached callers as a generic internal
  error with the text `HTTP Error 404: Not Found`. The body is now read and
  returned — on a request. A notification has no legitimate reply, so an
  error status on one still fails loudly, as it always did. (#86)

### Changed

- **`initialize` echoes the client's protocol revision** when it is one we
  speak, instead of always replying `2025-03-26`. A `2025-11-25` client used
  to be told to negotiate down for no reason. A client that names no version
  still gets `2025-03-26`, because it asked for nothing to echo; one that
  names a version we do not speak is answered `2025-11-25`, the newest
  revision this handshake has to offer.

- **`tools/list` is sorted by name.** It followed registration order, which
  is import order, so it moved when nothing about the tools had.

- **An unsupported protocol version is now `-32022`**, the revision's
  `UnsupportedProtocolVersion`, rather than the generic `-32600`, and the
  rejection carries the request's id instead of a null one.

## [0.28.0-alpha] - 2026-09-18

### Added

- **Restore from Backup (#49).** The workbench has written a recovery snapshot
  before every `execute_code` since #48, but nothing could read one back, so a
  bad script still cost you the work the snapshot was taken to protect. The
  **FreeCAD AI → Restore from Backup...** menu entry now lists the snapshots
  with the document each came from and when it was taken, and opens the one
  you pick.

  It restores by **copying**: the snapshot is copied to a path you choose and
  that copy is opened, labelled `<document> (recovered)`. Your current
  document and the snapshot itself are both left untouched, so a restore can
  never be the thing that loses work, and you can open a snapshot purely to
  compare it against what you have now. Restoring on top of the document the
  snapshot came from is refused outright; every other destination is yours to
  pick.

  A snapshot cannot say where it came from — FreeCAD stores `Document.FileName`
  as a transient property, so an opened snapshot reports only its own path in
  the backups folder, and the tag in the filename is a one-way hash. The
  mapping is therefore recorded in an `index.json` beside the snapshots as
  each one is taken. Snapshots written by earlier versions have no entry and
  are still listed, named from their own filename; retention prunes snapshots
  without consulting the index, so the folder — not the index — decides what
  exists.

### Fixed

- **A recovery snapshot no longer renames your document.** `saveAs` repoints
  two things at the file it writes, not one: `FileName` and `Label`. The
  snapshot path was being restored (#45) but the label was not, so every
  `execute_code` on a saved document silently relabelled it
  `part.4e8d53db.ai-backup` in the model tree — and the next ordinary save
  wrote that name into the user's file. Both are now restored. Found while
  probing FreeCAD's `saveAs` for #49; the existing tests missed it because
  their fake document modelled only the `FileName` half of the rename.

- **Reasoning is now kept on every turn, not only the ones that called a tool
  (#84).** v0.27.0-alpha shipped **Keep model reasoning in conversation
  history** switched on, then reached only assistant turns carrying
  `tool_calls`. The two text-only turns stored nothing whatever the switch
  said: the final answer that closes an Act run, and every Plan-mode reply —
  which is the whole of Plan mode. Since the reason for keeping reasoning is
  reply quality rather than caching, and Moonshot's measurement covers
  ordinary multi-turn chat, the setting was not doing what its label said for
  anyone working in Plan mode.

  Two unrelated causes, one per exit. The non-tool path consumed a text-only
  stream with nowhere to put a second kind of content, so reasoning was
  parsed and discarded before it could be stored; it now reads the same event
  stream Act mode uses, which separates reasoning from the reply. The tool
  loop accumulated each turn's reasoning but returned out of its exit paths
  without carrying the last turn's copy anywhere the conversation writer
  could see it.

  The request sent to the provider is unchanged — Plan mode still sends no
  tools, and a reasoning model still gets its `reasoning_effort`. Precedence
  is unchanged and still resolved in one place: **Strip thinking from
  conversation history** wins, Anthropic is excluded, **Optimize prompt for
  caching** forces preservation on, and the switch decides the rest.

  One visible change: Plan mode now renders the thinking bubble as the
  reasoning arrives, the way Act mode always has. Previously those deltas
  were parsed and dropped, so a thinking model looked idle until its answer
  began.

### Removed

- **`LLMClient.stream()` and its two text-only SSE parsers.** Moving Plan mode
  onto the event stream (#84 above) left them with no caller in the workbench;
  the only code still reaching them was the test that had been guarding Plan
  mode's truncation warning, which was therefore no longer guarding anything a
  user can reach. That coverage now runs against the path Plan mode actually
  takes. Anyone who was calling `stream()` from a hook or a fork can get the
  same sequence from `stream_with_tools(messages, system, tools=None)` by
  keeping the events whose `type` is `text_delta`.

## [0.27.0-alpha] - 2026-09-14

### Changed

- **A model's reasoning now stays in the conversation history by default, and
  has its own switch.** It used to be kept only when **Optimize prompt for
  caching** was ticked, on the theory that this was a cache optimisation. It
  is not. Moonshot's engineers report that their benchmarks show *"a clear,
  measurable drop in response quality"* on turns whose `reasoning_content` is
  missing — in ordinary multi-turn conversation, not merely in tool-calling
  chains — and recommend preserving every turn's reasoning whether or not you
  care about caching ([forum thread
  602](https://forum.moonshot.ai/t/does-thinking-keep-decide-whether-historical-reasoning-content-counts-toward-the-prefix-cache-on-kimi-k2-6-and-later/602)).

  A default that quietly degrades replies is not a conservative default, so
  **Settings → Behavior → Keep model reasoning in conversation history** ships
  **on** — the only switch in this project to do so on arrival. Untick it and
  the history goes back to exactly what it held before. This is a deliberate
  departure from the rule that a new setting defaults to prior behaviour: the
  prior behaviour is the one the vendor measures as worse.

  What you will notice: the reasoning is written to your saved session and
  session log alongside the rest of the turn, and it is re-sent to the
  provider, so it counts against your token quota where the provider bills
  for it. What does not change: models that reject reasoning in history are
  unaffected — **Strip thinking from conversation history** still wins and
  still auto-detects them — and Anthropic is untouched, since it carries
  thinking as its own signed content block that this field cannot represent.

  **Scope, stated plainly: this covers assistant turns that called a tool** —
  the Act-mode loop, which is where a FreeCAD session spends its requests and
  what the vendor thread was about. A turn that produced only text still
  stores no reasoning: the final answer that closes an Act run, and every
  Plan-mode reply. Moonshot's advice covers those too, so this is a gap and
  not a boundary; closing it means capturing reasoning separately in the
  non-tool streaming path, which is a change to the main streaming code and
  is tracked as [#84](https://github.com/ghbalf/freecad-ai/issues/84) rather
  than folded in here.

### Added

- **Requests now ask to be routed back to the cache they filled (#47).** A
  byte-perfect prefix is necessary but not sufficient. Moonshot's engineers
  describe a backend of many clusters, each holding its own cache blocks: a
  follow-up balanced onto a cluster that never saw your conversation pays full
  price however careful the client was with its bytes. Both Moonshot and OpenAI
  document a `prompt_cache_key` field for this, and both recommend one value
  per conversation, so the workbench now sends the conversation's own id -- the
  same one that names the saved session, so resuming a conversation asks for
  the cluster it was using before.

  It goes out only with **Optimize prompt for caching** ticked, and only to
  Moonshot and OpenAI: the other OpenAI-*compatible* endpoints are proxies of
  varying strictness, and an unfamiliar field is a plausible way to earn a 400
  on someone's chat. If you set `prompt_cache_key` yourself in Model
  Parameters, your value is left alone.

  Whether this is worth anything depends on how your provider load-balances,
  which is not something the workbench can see. Nothing here changes what the
  model is shown.

### Fixed

- **Two conversations created in the same millisecond got the same id.** The id
  is a millisecond timestamp; it names the saved session file, so the collision
  could already have one conversation overwrite another, and it is now also the
  cache-routing key above. It now carries six random hex characters as well.
  Existing saved conversations keep the ids they have.

## [0.26.0-alpha] - 2026-09-14

### Fixed

- **The prompt was arranged so that providers could not cache it, which cost
  you money on every turn (#47).** Providers discount a prompt whose opening
  they have seen before, but the match is a *prefix* — it compares from the
  first token and stops at the first byte that differs. The live document
  state (your object tree, active Body and selection) sat inside the system
  prompt, ahead of the skill list, your AGENTS.md and the whole conversation
  history. Adding a single feature changed it, and nothing behind it matched
  any more.

  Measured on moonshot/kimi-k2.6 across three Act sessions of 14-19 requests:
  the cached portion only ever took two values, 12,288 and 14,336, while the
  prompt climbed to 15,620. Both are multiples of 2,048, and `cache read`
  matches `floor(previous request's prompt / 2048) x 2048` on 24 of 28
  consecutive request pairs. Every exception is a turn boundary.

  Three honest caveats on those numbers, two of them corrected after release
  by Moonshot's engineers ([forum thread
  602](https://forum.moonshot.ai/t/does-thinking-keep-decide-whether-historical-reasoning-content-counts-toward-the-prefix-cache-on-kimi-k2-6-and-later/602)).
  A session that small cannot show this fix working: the whole message
  history fits inside one 2,048-token block, so the billed remainder is
  essentially the prompt's remainder past the last block boundary whatever we
  do. The 2,048 figure is a fit to one session and nothing more -- block
  granularity is configured per cluster and per model, some of Moonshot's
  configurations use 256 tokens, and a stable prefix size plus whichever
  cluster happened to serve the request explains the same numbers equally
  well. And the turn-boundary misses were not all ours to fix: the k2.x
  series runs *interleaved thinking*, in which some reasoning from earlier
  turns never enters the model at all -- and what never enters the model is
  never tokenized, so it cannot reach the prefix cache however faithfully the
  client replays it. The sessions that gain are the long ones, and the gain
  is that the history *can* be cached at all -- which it could not be before,
  at any length.

  On providers that cache automatically and for free — OpenAI, DeepSeek and
  most OpenAI-compatible endpoints — this silently gave up a discount the
  workbench already qualified for, and because nothing read the `usage`
  figures, it did so invisibly.

  The fix is opt-in, under **Settings → Behavior**, and both switches are
  **off by default** so nothing changes until you choose it:

  - **Optimize prompt for caching.** Moves the document state from the top of
    the system prompt to the end of your most recent message, and on Anthropic
    marks a cache point covering the tool list. What this recovers is the
    system prompt and the conversation history, which grow with the session;
    the tool list was already cached on providers that cache implicitly.

    Each turn keeps the document snapshot it was actually sent with, so the
    conversation reproduces byte-for-byte every time it is re-sent — which is
    the property the cache match depends on. On models that echo their reasoning
    back into the history — Kimi and the other thinking models — the thinking
    sent for a turn used to be dropped when that turn was stored, so the next
    request re-rendered the turn differently and the prefix diverged there;
    it is now kept, which also means it is written to the saved session and
    the session log alongside the rest of the turn. Whether that recovers
    any *money* is up to the provider, and on Kimi it does not: the
    interleaved thinking described above means earlier reasoning may never
    reach the cache at all. (An earlier version of this entry said `kimi-k2.6`
    ignores historical reasoning unless asked not to; its engineers have since
    confirmed the opposite — the unset default already keeps it.) Keeping it
    is still the right thing to do, for a reason that has nothing to do with
    caching; see the Unreleased section. A side effect you will see in a
    long session is that the transcript carries one snapshot per turn rather
    than a single live one; they are labelled as the state at the time of that
    message, and the newest is always the one nearest the model's answer.

    > ⚠️ **This may change the assistant's replies.** The model is shown the
    > same information, but in a different position, and models are sensitive
    > to where information sits in a prompt. It is off by default for exactly
    > this reason. If answers get worse after you enable it, turn it back off
    > and please open an issue — that outcome is worth knowing about.

  - **Log token usage to the Report view.** Prints one line per reply with the
    prompt and completion token counts and how much of the prompt was served
    from cache. Turn this on *first* to see what you are paying now, then turn
    on the caching option and compare. On OpenAI-style providers this adds a
    field to the request asking for the counts, which a small number of unusual
    endpoints may reject; if yours does, turn it back off. If a provider
    ignores that field and reports nothing, the Report view says so once,
    rather than leaving you unable to tell a silent provider from a broken
    setting.

  Notes on scope: the Anthropic cache point is only emitted in Act mode, where
  the same prefix is re-sent on every tool turn and so pays for itself. Plan
  mode sends no tools and often only one request, and an Anthropic cache
  *write* costs more than a normal read, so marking it there would have made
  Plan mode more expensive rather than less. Providers with an explicit
  cache-creation API rather than an inline marker — Moonshot and Google among
  them — are unaffected by the second half and would need separate work.
  Tool reranking, if you have enabled it, varies the tool list per message and
  will limit how much of the prompt can be cached whatever these settings say.
- **Test Connection no longer writes your in-progress Settings edits into the
  live config, where Cancel could not undo them (#76).** Max Output Tokens,
  Context Window, Max tool-loop turns, Thinking and the System Prompt were
  staged in the global config so the probe thread could read two of them back
  off it; nothing restored them on Cancel, and an unrelated save elsewhere in
  the session then flushed the cancelled edits to disk. The probe is handed
  its settings directly now, so there is nothing left to roll back. No API key
  or connection field was ever involved.
- **The sandbox pre-check no longer blames your code for a document that was
  already broken (#82).** An object that fails to recompute stays `Touched`, so
  FreeCAD re-logs its error on *every* later recompute — including the one your
  code triggers. The pre-check now records which errors the document emits
  before your code runs and suppresses exactly those, the same way it already
  suppressed objects that were invalid to begin with.

### Added

- **The sandbox can see C++ console errors again (#83).** It now reads the
  headless process's stderr, bracketed by markers around your code, instead of
  an `App.Console.AddObserver` hook that never installed. FreeCAD's own console
  warning level is turned off for the run, so the stream carries errors only —
  a redundant-constraint warning no longer reads like a failure. Failures now
  name the reason ("NoProfilePad: No object linked") rather than only the
  symptom ("has null shape").

### Changed

- **The sandbox now says when its console-error channel is unavailable.** The
  pre-execution sandbox has two ways of noticing a problem: it inspects every
  object's shape, and it hooks `App.Console.AddObserver` to catch errors the
  C++ layer prints without raising a Python exception. On FreeCAD 1.1.1 in
  console mode that method does not exist, so the hook raised `AttributeError`
  into a bare `except: pass` and the second channel collected nothing on every
  run — while the sandbox went on reporting success as though it had checked
  both. The failure is now recorded and logged once per session with the
  reason. (The channel itself is revived above.)

## [0.25.0-alpha] - 2026-09-13

### Added

- **Cloudflare Workers AI is now a provider preset.** Pick it from the
  provider dropdown in Settings instead of configuring a Custom endpoint
  by hand. Its chat-completions endpoint is per-account, so the preset's
  Base URL ships with an `{ACCOUNT_ID}` placeholder that **you must
  replace with your own Cloudflare account ID** before the profile will
  work; supply a Workers AI API token as the API key. The default model
  is `@cf/moonshotai/kimi-k2.7-code`, which is the model tool calling was
  verified against. Thanks to @Syeed-MD-Talha.
- **Settings warns about a Base URL you still have to fill in.** Saving a
  profile whose Base URL contains an unreplaced `{...}` placeholder now
  asks first, naming the profile. Previously the literal braces were sent
  in the request path and came back as a bare 404 that pointed at neither
  the field nor the fix. This extends the existing blank-Base-URL check,
  so both problems are reported in one message.

### Fixed

- **Arch/BIM code no longer fails the sandbox pre-check.** Creating an
  Arch Site, Building or Floor was rejected as "has null shape". These
  containers are organizational groups that hold no geometry of their
  own, so a null `Shape` is their normal, valid state for their whole
  lifetime — the check now recognises them by `Proxy.Type` rather than by
  a `TypeId` they share with unrelated scripted objects. Thanks to
  @s-light for finding and fixing this.
- **An unrelated call no longer gets blamed for a pre-existing problem.**
  The sandbox snapshots which objects are already broken before running
  your code, so it can tell what your code actually changed. That
  snapshot was taken without recomputing the document first, while the
  post-run check always recomputes — so an object that recomputes
  differently in the headless sandbox than it did live was missing from
  the snapshot, and every later call, even a read-only one, was reported
  as having put it in an Invalid state. Thanks to @s-light.

## [0.24.0-alpha] - 2026-09-07

### Added

- **Connection profiles.** LLM connection settings are now named profiles.
  Define as many as you like — `ollama-local` and `ollama-remote` can
  coexist with different URLs and keys — and switch between them from the
  Settings dialog without losing anything.
- Saving a profile with an empty **Base URL** now asks first, naming the
  profiles concerned. Such a profile fails with a bare connection error at
  request time, and profile resolution deliberately does not substitute the
  provider's preset URL behind your back — so the dialog says so instead.
- **Per-utility models.** Context compaction, skill evaluation, tool
  optimisation and tool reranking each choose a profile, or inherit the
  active one. Run chat on a large cloud model and the throwaway work on a
  cheap or local one.
- A **Use this profile for chat** checkbox in the Settings dialog says
  which profile chat runs on, and the profile dropdown marks it
  `(active)`. Selecting a profile in the dropdown only opens it for
  editing — browsing what your profiles hold never re-points chat.

- **Optional bearer token for the MCP server** — a new
  **AI Settings → MCP Servers → Bearer token** field, with a **Generate**
  button, and an `MCP_AUTH_TOKEN` environment variable (env wins). When set,
  every request to the server must carry `Authorization: Bearer <token>`;
  a missing or wrong one is answered `401` with a `WWW-Authenticate: Bearer`
  challenge, so a client knows to present a credential rather than that it is
  barred outright. Empty (the default) leaves the server unauthenticated,
  exactly as before, so nothing changes for an existing setup. Until now the
  `Host`-header allowlist was the only thing limiting who could reach a
  non-loopback server, and it cannot tell one client on that host from
  another. Both start-up routes read the token — the toolbar toggle and
  `mcp_server_http.py`. The token must be ASCII: it is compared with
  `hmac.compare_digest()`, which raises on a non-ASCII operand, so a
  non-ASCII token is refused when the server starts rather than crashing the
  handler thread on every request. Contributed by @AmirF194 in
  [#73](https://github.com/ghbalf/freecad-ai/pull/73), closing
  [#59](https://github.com/ghbalf/freecad-ai/issues/59).

  Host, port, allowed hosts and the token are all read when the server
  starts, so changing any of them does not reconfigure a server that is
  already running — stop and restart it.

### Changed

- The reranker's four-field provider override is replaced by a profile.
  Existing overrides migrate automatically into a profile named `rerank`.
- The reranker's **Test reranker** button now probes whichever profile
  reranking is set to (or the active profile, if left on inherit), instead
  of its own four fields.
- **Test Connection** and **Test Reranker** now name the profile they
  probed. Both deliberately test a profile that need not be the active one
  — Test Connection tests whichever profile is open in the dialog, so you
  can verify a new one before switching chat to it, and Test Reranker
  follows the tool-reranking dropdown — and the status line previously gave
  no way to tell that apart from a failure of the profile you chat with.
  It now reads `Testing "ollama-local"...`, then
  `"ollama-local": Connected! ...` or `"ollama-local": Failed: ...`. The
  name is captured when the probe starts, so switching profiles while one
  is in flight cannot mislabel the result.
- The **Model supports vision** checkbox moved out of **Behavior** and into
  the **LLM Provider** group, directly under the model it describes. It is
  a property of one profile's model, not a global setting, and now reads
  and writes the profile currently open in the dialog.

### Fixed

- Detected model capabilities now belong to the profile they were detected
  on. Test Connection probes whichever profile is open in the dialog, but
  vision, tool-calling and thinking support were recorded once for the
  whole configuration — so testing a reranking or utility profile
  overwrote the chat model's capabilities, and saved them to disk
  immediately. The sharpest edge was tool support: probe an embedding
  model on any profile and the answer "no tools" applied to chat, which
  then stopped sending tools altogether. Each profile now carries its own
  detection, retyping a profile's provider or model clears only that
  profile's now-stale results, and a probe result lands in the dialog's
  working copy like every other profile field — reaching `config.json` on
  OK rather than the moment the probe returns. Existing settings migrate
  onto the active profile on first load, and are still written to the top
  level of `config.json` so an older version reads them.

- Switching between profiles in the Settings dialog is lossless (#75).
  Each profile keeps its own base URL, key, model and parameters, so
  browsing to another profile and back leaves your edits intact and no
  profile can overwrite another's settings. Pointing a profile at a
  *different vendor* still loads that vendor's preset URL and model, as it
  always has — that is an explicit "point this profile elsewhere".
- Cancelling the Settings dialog now discards profile changes. Adding,
  renaming, deleting or editing a profile previously took effect
  immediately, and Test Connection could flush the change to disk before
  you ever pressed OK.
- Sampling parameters edited in Settings now take effect, including
  **Remove**. For a configuration carried over from an earlier version,
  edits were silently discarded and removed rows came back: parameters
  lived in two places at once, a per-model dict in `config.json` and the
  profile, and the dialog could only reach one of them. The profile is now
  the only source; the per-model dict is left in `config.json`, unread.
- Clearing a profile's API key now actually clears it. Upgrading copied
  the key into a second, per-vendor slot that no part of the dialog could
  edit, so a key cleared to rotate a leaked credential stayed on disk and
  kept being sent — with Test Connection reporting OK. That slot is no
  longer written on upgrade; it remains available as a hand-written
  per-vendor default in `config.json`.
- Test Connection now succeeds for a profile that leaves its API key blank
  to inherit the vendor-wide default, matching what normal chat use
  already did.

## [0.23.1-alpha] - 2026-08-31

### Fixed

- **The legacy `POST /messages` endpoint no longer answers `500` to malformed
  input** — it parsed `Content-Length` and decoded the body without guarding
  either, so a non-integer header or a body that was not valid UTF-8 escaped as
  an uncaught exception: the client got a `500` and the user got a traceback in
  the FreeCAD console. A negative `Content-Length` was worse — it made the read
  block to end-of-stream, pinning a worker thread until the socket timed out
  without answering at all. All three now return `400` with JSON-RPC `-32700`,
  matching what the `/mcp` route has done since v0.23.0-alpha. The success path
  is unchanged.
  ([#69](https://github.com/ghbalf/freecad-ai/issues/69))

- **The MCP client now sends `MCP-Protocol-Version` on every request after the
  handshake** — required of clients since the `2025-06-18` protocol revision and
  omitted since the client was written. It worked only by coincidence: a server
  seeing no header is told to assume `2025-03-26`, which is what we speak. A
  server that has dropped that revision was entitled to reject every call after
  `initialize`. The header carries the version the *server* chose during the
  handshake, not the one we asked with, so a server negotiating a newer revision
  is now answered correctly. Affects both HTTP client transports; STDIO has no
  headers and is unchanged.
  ([#64](https://github.com/ghbalf/freecad-ai/issues/64))

## [0.23.0-alpha] - 2026-08-31

### Added

- **Streamable HTTP transport for the MCP server** — the server now answers
  `POST /mcp` with the JSON-RPC reply inline, alongside the existing
  `GET /sse` + `POST /messages` pair, on the same address and port. Clients
  connect with whichever transport they speak and nothing needs reconfiguring.
  HTTP+SSE was deprecated in the `2026-07-28` protocol revision with a
  twelve-month removal window, so the URL the toolbar and
  `mcp_server_http.py` report is now `http://host:port/mcp`; existing `/sse`
  configurations keep working. No session ids are issued and `GET /mcp`
  answers `405`, which is what the newer revisions expect anyway.
  ([#65](https://github.com/ghbalf/freecad-ai/issues/65))

- **Allowed `Host` headers are configurable** — a new
  **AI Settings → MCP Servers → Allowed Host headers** field and a
  `MCP_ALLOWED_HOSTS` environment variable (comma-separated, env wins) name the
  hosts the MCP server answers to. This is what makes a non-loopback bind
  usable: clients send the address they dialled, so it has to be named here.
  Empty (the default) keeps today's behaviour exactly — loopback only, and a
  wildcard bind still refused.
  `*` is not accepted: the server has **no authentication**
  ([#59](https://github.com/ghbalf/freecad-ai/issues/59)), so this allowlist is
  the only thing limiting who can reach it.

### Fixed

- **`MCP_HOST=0.0.0.0` locked out every client it appeared to let in** — the
  server's `Host`-header allowlist was seeded from the bind address, so a
  wildcard bind added the literal string `0.0.0.0` to it. No client's `Host`
  header ever names a wildcard address, so the socket listened on every
  interface while returning 403 to every non-loopback client — with no error
  and no log line to say why. A wildcard bind is now refused at startup with a
  message naming the fix, instead of failing silently later. Reported and fixed
  by @AmirF194 in [#66](https://github.com/ghbalf/freecad-ai/pull/66),
  closing [#60](https://github.com/ghbalf/freecad-ai/issues/60).

## [0.22.0-alpha] - 2026-08-23

### Added

- **Start and stop the MCP server from the toolbar** — a checkable **MCP Server**
  command in the FreeCAD AI toolbar and menu starts the HTTP/SSE server in the
  running FreeCAD, so external clients no longer need a command-line launch or a
  pasted `exec(open(...))` snippet. Suggested by @s-light on
  [#55](https://github.com/ghbalf/freecad-ai/issues/55).
  The button reports the true state: a server started via
  `FreeCAD.AppImage mcp_server_http.py` or from the Python console shows as
  running and can be stopped from the button, because all three routes now share
  one controller.
  Host and port are configurable under **AI Settings → MCP Servers**, with
  `MCP_HOST`/`MCP_PORT` still taking precedence. Note the server has **no
  authentication** — see [#59](https://github.com/ghbalf/freecad-ai/issues/59).

### Fixed

- **A failed MCP server start was silent** — the listening socket was created
  inside the server thread, so a port conflict raised `OSError` in a daemon
  thread and vanished: no dialog, no log the user would see, FreeCAD carrying on
  as though the server were up. `mcp_server_http.py` compounded it by printing
  `MCP SSE server running on ...` *before* attempting the bind. The bind now
  happens before anything is announced, and failures reach the caller.
- **The MCP server could not be stopped** — `SSEServerTransport` never kept a
  handle on its HTTP server, so the only way to stop it was to quit FreeCAD. It
  now has a `stop()` that shuts down and releases the port.
- **MCP server reported a stale version to every client** — `SERVER_INFO` in
  `freecad_ai/mcp/server.py` hardcoded `"0.1.0"`, so `claude mcp list`, Claude
  Desktop and any other client displayed "FreeCAD AI 0.1.0" no matter which
  release was installed. It now derives from `freecad_ai.__version__`. Cosmetic,
  but actively misleading when diagnosing someone else's setup — and the value
  had been wrong for twenty releases. Found while verifying the external-client
  docs for #55; `MCPServer` had no test coverage at all, which is why nobody
  caught it.
- **"Keep Chat Panel Open" always showed a checkmark** — the menu entry's tick
  was pinned on from the moment the workbench loaded and never moved, whatever
  the setting actually was. FreeCAD 1.1.x reads a command's `Checkable`
  resource as the action's *initial* state rather than as "this action may be
  checked", and never calls a Python command's `IsChecked()`, so the tick has
  to be pushed by hand. It now is — from the command itself, from workbench
  activation, and from the Settings dialog.
  [#62](https://github.com/ghbalf/freecad-ai/issues/62)
- **A stuck MCP client could freeze FreeCAD** — SSE writes are serialized under
  a lock that `stop()` also needs, and the connection had no timeout, so a
  client that stopped reading could block the write indefinitely and hang the
  Stop button on the Qt main thread. The connection now times out, which drops
  the wedged client instead of freezing the GUI.
  [#63](https://github.com/ghbalf/freecad-ai/issues/63)

## [0.21.2-alpha] - 2026-08-15

### Fixed

- **`list_documents` raised AttributeError on every FreeCAD 1.1.x session**
  (#57, reported and fixed by @s-light in #56) — the handler read
  `doc.Modified`, but `App.Document` has no such property; the dirty flag lives
  on the *Gui* document. The tool failed for all users on 1.1.x, not just the
  Flatpak build it was reported against — confirmed locally against 1.1.1
  (AppImage). The flag now comes from `Gui.getDocument(name).Modified`, falling
  back to `False` when there is no GUI (the STDIO MCP server entry point runs
  headless) or when the document is unknown to the Gui layer.
- **Sandbox pre-check picked the wrong FreeCAD install** (#58, by @s-light) —
  `_find_freecad_cmd()` guessed from `~/bin` AppImages and `PATH`, which could
  resolve to a completely unrelated install (a Snap package on `PATH` while the
  live session runs from a Flatpak). That foreign binary loads its own
  incompatible Draft/Arch/PySide stack and segfaults. The console binary is now
  resolved from the running session's own `FreeCAD.getHomePath()` first, which
  is guaranteed to match; the existing AppImage/`PATH` chain remains as a
  fallback for builds that ship no `freecadcmd`.
- **Sandbox segfaulted on any code importing Arch/BIM** (#58, by @s-light) —
  the harness imported the real `FreeCADGui` and then patched `ActiveDocument`
  to a no-op. But the crash happens *during* the import: the real module pulls
  in PySide/Qt, and anything that later touches Arch dies in C++ where no
  Python handler can catch it — there is no display and no `QApplication` event
  loop. The harness now installs a fake `FreeCADGui` module into `sys.modules`
  instead, so the real one is never imported. Same view-cosmetics
  neutralisation as before (#14), without the crash. Note that the fake module
  defines only `ActiveDocument`, `SendMsgToActiveView` and `updateGui`; the
  no-op absorption applies *below* `Gui.ActiveDocument`, not to the module
  itself. Any other `Gui` attribute — notably `Gui.Selection` and
  `Gui.getDocument`, which the real module provides — now raises
  `AttributeError` in the pre-check, so code that reads the selection fails the
  pre-check while running fine live.

## [0.21.1-alpha] - 2026-08-05

### Fixed

- **Plan-mode Execute button missing on long plans** (#50, reported by
  @MusaAkyuz) — a plan that hit the `max_tokens` output limit was cut off
  mid-code-block, so the closing ``` fence never arrived. Both fence regexes
  require it, so the script rendered as unformatted prose and no Execute/Copy
  buttons were emitted. The button was never generated — nothing was scrolled
  off-screen. A truncated block now renders as a proper code block and gets a
  **Copy** button; **Execute is withheld**, since running a script cut off
  mid-expression raises a `SyntaxError` or leaves half-built geometry.
- **Truncated responses are now flagged** (#50) — `finish_reason="length"`
  (OpenAI-style) and `stop_reason="max_tokens"` (Anthropic) were both discarded,
  so a plan simply stopped mid-line with no explanation. The chat now shows a
  warning naming the current Max Output Tokens value and pointing at Settings.
- **`` ```py `` and untagged code blocks now get an Execute button** (#50) — the
  executor matched only `` ```python `` while the renderer styled any fence, so
  models that tag fences differently produced a code block with no way to run it.
  Non-Python fences (`` ```bash ``, `` ```json ``) remain non-executable.
- **Act mode no longer acts on a truncated turn** (#52) — the tool-carrying
  request paths discarded the same truncation signal #50 fixed for Plan mode,
  collapsing `finish_reason="length"` into a normal finish. The agentic loop
  could not tell a cut-off turn from a completed one, so it executed tool calls
  parsed from a half-formed payload and let the model build on its own
  mid-sentence output. The loop now **halts** on truncation without running that
  turn's tool calls, and shows the truncation warning. A truncated turn still
  counts against the max tool-call iteration budget — it consumed a real
  request, and refunding it would let repeated truncations run past the limit.
- **Streaming tool calls are no longer silently dropped on truncation** (#52) —
  when an OpenAI-style stream ended with `finish_reason="length"`, the handler
  matched only `"tool_calls"`/`"stop"`, so it never emitted the pending tool
  calls *or* a `done` event. Those calls are now deliberately discarded (their
  arguments JSON stops mid-object) and the turn ends cleanly.

## [0.21.0-alpha] - 2026-07-27

A fix-and-cleanup release for the pre-execution recovery snapshots that
`execute_code` writes before running generated code. Prompted by a contributor
bug report (@FairlyInconspicuous) and a design proposal (@3dyuval).
([#44](https://github.com/ghbalf/freecad-ai/pull/44), [#46](https://github.com/ghbalf/freecad-ai/issues/46), [#48](https://github.com/ghbalf/freecad-ai/pull/48))

### Changed

- **Recovery snapshots now live in a managed backups dir** (#46) — before each
  `execute_code`, `_auto_save` writes the pre-execution snapshot to
  `CONFIG_DIR/backups/<name>.<hash>.ai-backup.FCStd` instead of dropping an
  `.ai-backup.FCStd` file beside the user's document. The project folder stays
  clean; each source path maps to one stable, hash-tagged file that is
  overwritten in place (collision-safe across same-named documents in different
  folders). Builds on the #44 filename-accretion fix.

### Added

- **`max_backups` config knob** (#46, JSON-only) — count cap for the recovery
  snapshots in `CONFIG_DIR/backups`, pruned via the shared `prune_oldest_files`
  helper (also honours the existing `max_retention_age_days`). Defaults to `0`
  (keep all) to preserve prior behavior on upgrade; growth is naturally bounded
  since each document reuses one file. Recommended value if you want a hard cap:
  `50`.

### Fixed

- **Auto-save no longer compounds `.FCStd` onto the document filename** (#44,
  thanks @FairlyInconspicuous) — `_auto_save` rebuilt the document path by
  string-editing the name FreeCAD's `saveAs` had already mutated, leaving a
  trailing `.FCStd` and growing the filename by one extension on every
  `execute_code` call (and littering the folder with never-reused snapshots).
  It now captures and restores the original path verbatim. Ships with unit-lane
  regression coverage.

## [0.20.0-alpha] - 2026-07-22

A feature release: the workbench can now connect *to* MCP servers by URL — the
client-side counterpart to the v0.17.0-alpha HTTP/SSE server transport. Prompted
by a forum question from hardeeprai. ([#41](https://github.com/ghbalf/freecad-ai/issues/41), [#42](https://github.com/ghbalf/freecad-ai/pull/42))

### Added

- **Connect to MCP servers by URL** (#41) — new HTTP/SSE **client** transports
  alongside STDIO: a legacy HTTP+SSE client and a Streamable HTTP client,
  selectable per server in Add MCP Server. Supports remote `https://`, custom
  auth headers, and optional custom CA bundle / client certificate (mTLS).
  Plain `http://` is allowed only to localhost. Still zero external
  dependencies. This is the client counterpart to the v0.17.0-alpha HTTP/SSE
  server transport.

## [0.19.0-alpha] - 2026-07-22

A feature-and-fix release bundling a new skills capability with two fixes from
issues filed by @3dyuval.

### Added

- **Skill `references/` — on-demand reference files (tier-3 progressive disclosure)** (`freecad_ai/extensions/skills.py`, `freecad_ai/tools/freecad_tools.py`). A skill can now ship a `references/` subdirectory of markdown files that the model loads only when a task needs them, keeping `SKILL.md` lean. The loader scans `references/` into a per-skill `{key → path}` allowlist; `use_skill` gains an optional `resource` argument (`use_skill(name, resource="freecad-gotchas")`) that returns a reference file's contents; and a skill with references gets an auto-generated "Available references" manifest appended to its `SKILL.md` result, advertising each key and the exact call to load it. The model passes a **key**, never a path — it is looked up in the pre-scanned allowlist, so directory traversal is impossible by construction. Fully additive: skills without a `references/` directory are unchanged. `scripts/`/`assets/` remain out of scope (an execute surface is a separate proposal). ([#37](https://github.com/ghbalf/freecad-ai/issues/37); thanks @3dyuval)

### Fixed

- **Custom OpenAI-compatible providers no longer silently drop the tools array** (`freecad_ai/llm/providers.py`). The `custom` provider preset defaulted to `supports_tools: False`, and since the per-model tool-capability probe is Ollama-only, that static flag was the sole source of truth for custom endpoints — so tool calling was silently disabled on every request. Most custom servers (vLLM, llama.cpp `--jinja`, SGLang) support tool calling, so the default is now `True`; a genuinely tool-less endpoint opts out with `tools_detected: false` in `config.json`. ([#38](https://github.com/ghbalf/freecad-ai/issues/38); thanks @3dyuval)

### Changed

- **`execute_code` now tells the model its state does not persist between calls** (`freecad_ai/tools/freecad_tools.py`). Each `execute_code` call runs in a fresh namespace, but nothing signalled that, so models chained variables and imports across calls, hit a `NameError`, and looped to the tool-turn limit. The tool description now states that each call is self-contained (re-fetch objects every call; a `NameError` means a reference to an earlier call's name, not a wrong query). ([#39](https://github.com/ghbalf/freecad-ai/issues/39); thanks @3dyuval)

## [0.18.0-alpha] - 2026-07-04

A small feature-and-fix release bundling two community contributions from
@3dyuval with a tool-routing steering improvement.

### Added

- **Keep the chat panel open across workbench switches** (`InitGui.py`, `freecad_ai/config.py`, `freecad_ai/ui/settings_dialog.py`). A new opt-in `keep_dock_on_workbench_switch` setting (off by default) stops the FreeCAD AI dock from hiding when you leave the workbench, so the panel stays usable everywhere. Exposed both as a Settings checkbox and a keybindable "Keep Chat Panel Open" menu command. ([#34](https://github.com/ghbalf/freecad-ai/issues/34), [#35](https://github.com/ghbalf/freecad-ai/pull/35); thanks @3dyuval)

### Fixed

- **Custom OpenAI-compatible endpoints no longer 403 on a missing User-Agent** (`freecad_ai/llm/client.py`). `urllib` defaults to a `Python-urllib/x.y` User-Agent that some WAFs and reverse proxies in front of self-hosted gateways reject; requests now send an explicit `User-Agent: FreeCAD-AI`. Applied to both the OpenAI and Anthropic header builders. ([#33](https://github.com/ghbalf/freecad-ai/pull/33); thanks @3dyuval)

### Changed

- **Improved Act-mode steering toward `create_sketch` for face attachment** (`freecad_ai/core/system_prompt.py`, `freecad_ai/tools/freecad_tools.py`). When asked to "sketch on the selected face", the model was hand-rolling a raw `AttachmentSupport`/`MapMode` macro via `execute_code` instead of calling `create_sketch(support=…, face=…)` — which already handles attachment, planar-face validation, and offset. The Act-mode strategy now calls out the face-sketch route explicitly, `create_sketch`'s face capability is lifted to the front of its description, and `execute_code`/`run_macro` are framed as last resorts. Steering-only (prompt + tool descriptions); guarded by text-assertion regression tests. ([#28](https://github.com/ghbalf/freecad-ai/issues/28))

## [0.17.0-alpha] - 2026-06-22

A feature release adding the first non-STDIO MCP transport: the bundled MCP server can now be reached over HTTP with Server-Sent Events, alongside the existing newline-delimited STDIO transport. Contributed by @Shuenhoy ([#29](https://github.com/ghbalf/freecad-ai/pull/29)).

### Added

- **HTTP/SSE MCP server transport** (`freecad_ai/mcp/transport.py`, `freecad_ai/mcp/server.py`, `mcp_server_http.py`). `SSEServerTransport` serves the same `ToolRegistry` over HTTP: clients open an SSE stream on `GET /sse` and post JSON-RPC requests to `POST /messages`, while STDIO remains the default. Still zero external dependencies — built on the standard library's `http.server`/`socketserver`. A new `mcp_server_http.py` entry point launches it from a FreeCAD AppImage. ([#29](https://github.com/ghbalf/freecad-ai/pull/29); thanks @Shuenhoy)

### Security

- **Cross-origin tool invocation is blocked on the HTTP/SSE server** (`freecad_ai/mcp/transport.py`). `POST /messages` executes arbitrary tools (including `run_macro`), and the initial implementation replied with `Access-Control-Allow-Origin: *` and a permissive preflight. Even bound to loopback, any web page the user had open could drive FreeCAD via a cross-origin `fetch()` — a drive-by RCE / DNS-rebinding vector. Every request is now gated: the `Host` header must be loopback and any cross-origin `Origin` is rejected with 403; the wildcard CORS headers are gone. Native MCP clients send no `Origin` and are unaffected; the `allowed_hosts`/`allowed_origins` constructor params can deliberately widen this for LAN exposure.

### Fixed

- **SSE socket writes are serialized** (`freecad_ai/mcp/transport.py`). Under `ThreadingMixIn`, the keepalive loop (GET `/sse` thread) and a tool response (POST `/messages` thread) could write to the same socket concurrently and interleave bytes, corrupting the event stream. All writes now go through a single lock-held `write`+`flush`.
- **`__file__` guarded in the HTTP entry point** (`mcp_server_http.py`). The module referenced `__file__` at module scope, which raises `NameError` under the documented `exec(open(...).read())` launch mode; it now falls back via `globals().get("__file__")`.

### Tests

- Unit: `tests/unit/test_mcp_sse_transport.py` (13 tests) — covers the SSE/`/messages` round trip, write serialization under concurrency, the `__file__` exec-mode guard, and a live-server check that a cross-origin `POST` is rejected with 403 and carries no `Access-Control-Allow-Origin` header.

## [0.16.5-alpha] - 2026-06-17

A bug-fix for the temperature-persistence half of [issue #30](https://github.com/ghbalf/freecad-ai/issues/30) (@AVAVAVA1): a per-model sampling parameter set in Settings reverted to its default after Save.

### Fixed

- **Reranker params could overwrite the main model's params on save** (`freecad_ai/config.py`, `freecad_ai/ui/settings_dialog.py`, `freecad_ai/ui/chat_widget.py`). The reranker stored its sampling parameters in the *shared* `model_params` dict, keyed by model name. When the reranker inherited the main model (override field empty — including whenever reranking is off), its "effective model" *was* the main model, so the Save handler wrote the reranker's table — a stale snapshot taken when the dialog opened, before any edit — into the main model's slot, clobbering the value the user had just changed (e.g. `temperature` reverting to `0.3`). The reranker now keeps its parameters in a dedicated `rerank_params` field that can never collide with `model_params`: in override mode the reranker reads/writes its own slot; in inherit mode it reads the main model's params and persists nothing of its own. Existing configs are migrated on load (the legacy reranker-override slot seeds `rerank_params` once). ([issue #30](https://github.com/ghbalf/freecad-ai/issues/30); thanks @AVAVAVA1) ([#32](https://github.com/ghbalf/freecad-ai/pull/32))

### Tests

- Unit: `tests/unit/test_reranker_namespace.py` — the runtime read path (`_build_rerank_llm_client`) sources params from `rerank_params` when overriding and from the main model when inheriting, and the persistence rule (`SettingsDialog._resolve_rerank_params`) writes the table only in override mode. `tests/unit/test_config.py` gains the `rerank_params` default/round-trip and the migration-seed cases (override seeds, inherit no-ops, idempotent when already present).

## [0.16.4-alpha] - 2026-06-16

A bug-fix patch for the vision half of [issue #30](https://github.com/ghbalf/freecad-ai/issues/30) (@AVAVAVA1): a model without vision support errored out on every follow-up turn once an image was anywhere in the conversation history.

### Fixed

- **Images in history were sent to non-vision models** (`freecad_ai/core/conversation.py`, `freecad_ai/ui/chat_widget.py`). Once an image entered the conversation — a manual attachment, or a viewport snapshot the assistant attaches automatically — it stayed in the history and was re-sent on every later turn. With a text-only model selected (and no `describe_image` vision-fallback tool configured), the provider rejected the image block and the conversation stayed broken until it was cleared. `get_messages_for_api()` gains a `strip_images` option that replaces history image blocks with a `[Image omitted — the current model has no vision support]` placeholder; the chat send path, the auto-retry-on-error path (which attaches a viewport snapshot before resending), and the headless skill evaluator all apply it when the active model lacks vision and no describe-image fallback is available. When that fallback *is* configured, the existing describe-and-substitute behavior is unchanged. ([issue #30](https://github.com/ghbalf/freecad-ai/issues/30); thanks @AVAVAVA1)

### Tests

- Unit: `tests/unit/test_conversation.py::TestStripImagesForNonVisionModels` — image blocks are stripped to a placeholder for both OpenAI and Anthropic formats, surrounding text is preserved, images are kept when stripping isn't requested, a `describe_fn` still takes precedence, and a system message carrying a viewport snapshot (the retry path's shape) is covered.

## [0.16.3-alpha] - 2026-06-07

A bug-fix patch for two headless-sandbox false positives: the pre-check rejected valid code that runs fine in the real FreeCAD GUI, blocking common workflows. Reported on [issue #18](https://github.com/ghbalf/freecad-ai/issues/18) (@0xrushi) and [issue #14](https://github.com/ghbalf/freecad-ai/issues/14) (@JohnMcLear).

### Fixed

- **Empty sketches were flagged as broken** (`freecad_ai/core/executor.py`). "Create a sketch on the selected face" produces an empty sketch (geometry is drawn later in the editor). On FreeCAD 1.1 an empty `Sketcher::SketchObject` reports `Shape.isNull() == True` while its `State` stays `Up-to-date` — a valid intermediate state, not a defect — but the post-execution validator reported `has null shape` and failed every retry, after which the model injected a placeholder circle to satisfy the check (the stray sketch users saw instead of one on the selected face). The validator now skips the null-shape report for object types whose empty shape is valid (`Sketcher::SketchObject`, `PartDesign::Body`); the separate Invalid-state check still catches a sketch whose attachment genuinely fails. ([issue #18](https://github.com/ghbalf/freecad-ai/issues/18); thanks @0xrushi)
- **Headless view-framing calls failed the pre-check** (`freecad_ai/core/executor.py`). LLM-generated code routinely ends with view cosmetics — `Gui.ActiveDocument.ActiveView.viewIsometric()`, `fitAll()`, `SendMsgToActiveView("ViewFit")`. Headlessly `FreeCADGui` has no `ActiveDocument`, so these raised `AttributeError: module 'FreeCADGui' has no attribute 'ActiveDocument'` and the sandbox rejected otherwise-valid geometry — e.g. "generate a cube", which surfaced once the v0.16.2-alpha hang fix removed the timeout that had been masking it. The sandbox harness now stubs the whole `Gui.ActiveDocument.*` surface with a recursive no-op, so view chains are harmless while the geometry is still validated. ([issue #14](https://github.com/ghbalf/freecad-ai/issues/14); thanks @JohnMcLear)

### Tests

- Integration: `tests/integration/test_sandbox_validation.py::TestEmptySketchNullShapeNotReported` (empty sketch on a real face, and empty body, pass) and `::TestHeadlessGuiCallsAreStubbed` (verbatim "generate a cube" with view framing passes). Unit: `tests/unit/test_executor.py::TestCollectObjectIssues` gains empty-sketch/empty-body exemption and the matching safety-net cases. Existing bad-attachment and newly-invalid negative controls remain green.

## [0.16.2-alpha] - 2026-06-06

A bug-fix patch for [issue #14](https://github.com/ghbalf/freecad-ai/issues/14): the headless sandbox pre-check could time out on *any* operation — even a trivial one — whenever a saved document was open, making Act mode unusable on affected setups. This supersedes the v0.16.1-alpha timeout change, which addressed the wrong cause.

### Fixed

- **Sandbox dry-run hung against an open document** (`freecad_ai/core/executor.py`). The harness script wrote its result file but never forced the interpreter to exit. On FreeCAD builds where running a script via `-c` against an opened document leaves the process in interactive mode (the Qt/console event loop never returns), the subprocess never terminated, so the pre-check blocked until its timeout and reported a spurious "code timed out after N seconds" — regardless of what the code did (even, e.g., "render a cube"). The harness now calls `os._exit(0)` after writing its result, so the subprocess always terminates promptly. Diagnosed and first patched by @galberding; also reported by @JohnMcLear and @trougnouf. ([issue #14](https://github.com/ghbalf/freecad-ai/issues/14))

### Changed

- **`execution_timeout` default reverted to 30s** (from the 60s introduced in v0.16.1-alpha). With the hang fixed, the higher default only lengthened the wait before a genuinely-stuck operation was cancelled; the setting remains user-tunable (range 5--600s) for heavy operations on large models.

### Tests

- Unit: `tests/unit/test_executor.py::TestSandboxHarnessForcesExit` (the generated harness must force a process exit). Integration: `tests/integration/test_sandbox_validation.py::TestSandboxExitsAgainstOpenedDocument` (trivial code on an opened document returns instead of timing out).

## [0.16.1-alpha] - 2026-06-06

A bug-fix patch for [issue #14](https://github.com/ghbalf/freecad-ai/issues/14): generated code could time out on large or detailed models regardless of the operation, with no way to extend the limit.

### Fixed

- **Code-execution timeout is now configurable, and the default was raised 30 → 60s** (`freecad_ai/core/executor.py`, `freecad_ai/config.py`, `freecad_ai/ui/settings_dialog.py`). The budget applied to **both** the headless sandbox pre-check and live execution was hardcoded at 30s. Heavy-but-valid geometry operations — most notably scaling a detailed or imported model via `Shape.transformGeometry`, whose cost grows with the model's face count — genuinely exceed 30s and were killed on both paths with no recourse. The previous patch ([0.15.1-alpha](https://github.com/ghbalf/freecad-ai/releases/tag/v0.15.1-alpha)) only moved the wall from 15s to 30s. A new **"Code execution timeout"** setting (Settings, range 5–600s) now controls this budget; `execute_code` reads it when no explicit timeout is given, so large-model users can raise it as needed. ([issue #14](https://github.com/ghbalf/freecad-ai/issues/14), reported by trougnouf; still-broken reports by JohnMcLear and galberding) ([#24](https://github.com/ghbalf/freecad-ai/pull/24))

### Tests

- Unit: `tests/unit/test_config.py` (`execution_timeout` default and round-trip) and `tests/unit/test_executor.py::TestConfigurableExecutionTimeout` (`execute_code` honors the configured value and the new 60s default when no explicit timeout is passed).

## [0.16.0-alpha] - 2026-06-03

A feature release adding a datum-geometry and transform/duplicate toolset — sketching on faces and named planes, parametric datum planes and lines, relative transforms, and independent parametric copies — together with a sandbox fix that unblocks editing imported (mesh→solid) parts. This work grew out of [issue #18](https://github.com/ghbalf/freecad-ai/issues/18) (reported by 0xrushi): a snap-fit workflow on an imported solid that fell out of the parametric toolchain.

### Added

- **Sketch on a planar face or a named plane** (`freecad_ai/tools/freecad_tools.py:_handle_create_sketch`). `create_sketch` gained `support`/`face` parameters and a GUI-selection fallback: it can now attach to a planar face of an existing object — including a standalone imported mesh→solid, where it creates a standalone sketch — or to a datum/origin plane by name, not just the XY/XZ/YZ origin planes. Planar-face validation; offset along the face normal. ([#20](https://github.com/ghbalf/freecad-ai/pull/20))
- **`create_datum_plane` tool** — a parametric datum plane offset (parallel) from an origin plane, a planar face, an existing plane, or the current selection. Creates a `PartDesign::Plane` (inside a Body, or standalone), referenceable as `create_sketch(support=...)`. ([#21](https://github.com/ghbalf/freecad-ai/pull/21))
- **`create_datum_line` tool** — a datum line (axis) defined by two points, a straight edge of an object, or an origin axis (X/Y/Z). Usable as a `revolve_sketch` rotation axis or a mirror reference. ([#22](https://github.com/ghbalf/freecad-ai/pull/22))
- **`duplicate_object` tool** — an independent, history-preserving copy of an object's whole feature tree (e.g. a Body with its sketches and pads), leaving the original unchanged, with an optional relative translate/rotate to offset the copy in one call. ([#23](https://github.com/ghbalf/freecad-ai/pull/23))

### Changed

- **`transform_object` is now relative by default** (`freecad_ai/tools/freecad_tools.py:_handle_transform_object`). Translation adds to the object's current position and rotation spins it in place about its own origin; `0` means no change. Previously the tool overwrote the placement absolutely, which silently reset an object to the world origin when asked only to rotate it. Pass `relative=False` to restore the absolute-overwrite behavior. ([#23](https://github.com/ghbalf/freecad-ai/pull/23))

### Fixed

- **Sandbox validator blamed candidate code for pre-existing invalid shapes** (`freecad_ai/core/executor.py`). The headless dry-run walked every object in the document and reported any with an invalid/null shape, with no baseline — so a document already containing an OCC-invalid object (very common with imported mesh→solid conversions) made every subsequent edit fail the post-execution check, naming objects the code never touched. The validator now snapshots each object's problem state before running the candidate code and reports only objects that are **new** or **newly broken**. ([#18](https://github.com/ghbalf/freecad-ai/issues/18)/[#19](https://github.com/ghbalf/freecad-ai/pull/19), reported by 0xrushi)

### Tests

- Unit: `tests/unit/test_sketch_attachment.py`, `test_datum_plane.py`, `test_datum_line.py`, `test_transform_duplicate.py`, and `test_executor.py::TestCollectObjectIssues`.
- Integration (real FreeCAD): `tests/integration/test_sketch_attachment_integration.py`, `test_datum_plane_integration.py`, `test_datum_line_integration.py`, `test_transform_duplicate_integration.py`, and `test_sandbox_validation.py::TestSandboxIgnoresPreexistingInvalidity` — covering face/plane/line attachment, the relative-transform footgun fix, full-tree duplication, and the end-to-end "datum line + duplicate → parallel line" workflow.

## [0.15.2-alpha] - 2026-05-30

A bug-fix patch for [issue #17](https://github.com/ghbalf/freecad-ai/issues/17): cutting or fusing into an existing model could collapse its parametric feature tree, leaving the original sketches and features buried and uneditable.

### Fixed

- **Boolean operations collapsed the parametric feature tree** (`freecad_ai/tools/freecad_tools.py:_handle_boolean_operation`). Asking the AI to cut or fuse into an existing model could leave the original sketches and features buried and uneditable: a `Part::Cut`/`Fuse`/`Common` claims its operands as tree children, so the base Body was reparented underneath the boolean node and stopped being a top-level, editable object. `boolean_operation` now detects when **both** operands are PartDesign Bodies and routes through a parametric `PartDesign::Boolean` appended inside the base Body — the Body stays top-level with its full feature history intact and the result is identical geometry. Operations involving a plain Part shape still use a `Part::` boolean. ([issue #17](https://github.com/ghbalf/freecad-ai/issues/17), reported by 0xrushi)

### Changed

- **Tool-selection guidance now favors history-preserving edits** (`freecad_ai/core/system_prompt.py`). The Act-mode prompt steers the AI to modify an existing solid by appending a feature inside its Body (`create_primitive(operation="subtractive", body_name=...)`, `pocket_sketch`, etc.) rather than reaching for a Part-workbench boolean, and the `boolean_operation` tool description spells out that it is for two separate objects and auto-uses `PartDesign::Boolean` between Bodies.

### Tests

- `tests/integration/test_boolean_transform.py::TestBooleanHistoryPreservation` — cutting and fusing two PartDesign Bodies keeps the base Body top-level, produces a `PartDesign::Boolean` (never a `Part::Cut`), and yields a valid shape.

## [0.15.1-alpha] - 2026-05-29

A bug-fix patch driven by three GitHub issues: spurious sandbox timeouts on valid-but-slow code ([#14](https://github.com/ghbalf/freecad-ai/issues/14)), a stale default Anthropic model ([#15](https://github.com/ghbalf/freecad-ai/issues/15)), and a dark UI rendered with unreadable light-on-dark text when set via a StyleSheet alone ([#16](https://github.com/ghbalf/freecad-ai/issues/16)).

### Fixed

- **Spurious "Sandbox: code timed out after 15 seconds"** (`freecad_ai/core/executor.py`). The headless sandbox pre-check was hard-capped at `min(timeout, 15)`s while the live execution armed a SIGALRM for the full `timeout` (default 30s). Valid-but-slow operations — e.g. scaling a complex shape with `Shape.transformGeometry` — failed the dry-run at 15s and never ran. The sandbox now gets the same time budget as execution, matching `validate_code()`. ([issue #14](https://github.com/ghbalf/freecad-ai/issues/14), reported by trougnouf)
- **Dark UI rendered unreadable when set via StyleSheet alone** (`freecad_ai/ui/message_view.py:_read_freecad_mode_name`). A user running a dark `.qss` (e.g. `OpenDark.qss`) without selecting a PreferencePack left the `Theme` preference empty, so detection fell through to the unreliable QPalette probe and painted light-on-dark text. The detector now consults the `StyleSheet` preference as a secondary signal after `Theme`. ([issue #16](https://github.com/ghbalf/freecad-ai/issues/16), reported by JohnMcLear)

### Changed

- **Default Anthropic model bumped to `claude-sonnet-4-6`** (was the stale dated alias `claude-sonnet-4-20250514`), across the `anthropic` and `openrouter` provider presets and the `ProviderConfig` default. ([issue #15](https://github.com/ghbalf/freecad-ai/issues/15), reported by JohnMcLear)

### Docs

- **Installation path updated for FreeCAD 1.1+** version-scoped user dirs (`~/.local/share/FreeCAD/v1.1/Mod/`), with a troubleshooting note for the "installed but doesn't appear" case. ([issue #14](https://github.com/ghbalf/freecad-ai/issues/14), reported by trougnouf)

### Tests

- `tests/unit/test_executor.py::TestSandboxTimeout` — parametrized check that the sandbox dry-run receives the full configured timeout, not a value capped at 15s.
- `tests/unit/test_theme_detection.py::TestStyleSheetFallback` — StyleSheet consulted when Theme is empty, Theme takes precedence over StyleSheet, both-empty falls back to `Custom/Unknown`.

## [0.15.0-alpha] - 2026-05-23

Adds a `run_macro` tool, a configurable agentic loop count with a Stop button, an opt-in **Dangerous mode** that trades the workbench's code-safety checks for power-user reach, and shell-style Up/Down history in the chat input. The first three are driven by [issue #13](https://github.com/ghbalf/freecad-ai/issues/13).

### Added

- **`run_macro` tool** — runs an existing FreeCAD macro file and feeds its console output back to the AI. In normal mode it accepts a bare macro name resolved from FreeCAD's macro directory; file paths require Dangerous mode. ([issue #13](https://github.com/ghbalf/freecad-ai/issues/13))
- **Configurable agentic loop count** (Settings → "Max tool-loop turns"). `0` means endless; previously hardcoded at 30. Default remains 30.
- **Stop button** — the Send button becomes "Stop" while the AI is working and interrupts the loop (the only brake when the loop is set to endless).
- **Dangerous mode** — a session-scoped toggle that disables the code safety checks (static pattern blocking, headless sandbox pre-check, execution timeout) and lets `run_macro` run files from any path. Off at every launch; a red banner shows whenever it is active. **Use at your own risk** — see README.
- **Input history in the chat input** — Up/Down navigates through the current conversation's prior user messages, shell-style: first Up saves whatever you'd typed as a draft, walks newest→oldest with no wrap; Down walks back, returning the saved draft past the newest entry. Caret-position gated so multi-line editing still works. Scope follows the conversation — switching conversations gives you that conversation's history with no new storage on disk.

## [0.14.3-alpha] - 2026-05-15

A small but data-preserving patch driven by [issue #12](https://github.com/ghbalf/freecad-ai/issues/12): users on the **Custom** LLM provider lost their gateway URL and model on every FreeCAD restart, with the provider selector reverting to "anthropic" while the custom-provider field values stayed visible.

### Fixed

- **Custom-provider persistence across restart** (`freecad_ai/config.py:_write_to_param_store`). The FreeCAD `ParamGet` mirror only encodes the 11 providers that appear in the Edit → Preferences dropdown — `custom`, `github`, `huggingface`, and `zhipu` are not in that list. Previously, saving a non-prefs provider left the previous `ProviderIndex` (typically `0` = anthropic) in the param store, which then shadowed the JSON's correct `provider.name` on the next `load_config()`. The fix clears the stale index via `group.RemInt("ProviderIndex")` when the current provider isn't representable in the combo, so the load path falls back to the JSON value. Round-trip is now symmetric.
- **Settings dialog wiped custom-provider fields on switch** (`freecad_ai/ui/settings_dialog.py:_on_provider_changed`). The "custom" preset ships empty `base_url` and `default_model`, and the dialog was applying them unconditionally — switching the combo to "custom" instantly cleared any gateway URL or model name the user had typed. Now `setText` is skipped when the preset value is empty, so switching to "custom" preserves whatever's in the form. Real providers always have non-empty preset values, so their behavior is unchanged.

### Tests

- 3 new tests in `tests/unit/test_config.py::TestParamStoreBridge` covering (a) save-then-reload of a non-prefs provider with a stale `ProviderIndex` in the param store, (b) the same guarantee parametrized across every provider in `PROVIDERS` but absent from `_PARAM_PROVIDERS`, and (c) a drift guard that fails if `_PARAM_PROVIDERS` ever names a provider not registered in `providers.py`. The `FakeGroup` fixture gained `RemInt`/`RemString`/`RemBool` to mirror real `ParamGet` semantics.
- 3 new tests in `tests/unit/test_settings_dialog_provider_change.py` exercising `_on_provider_changed` via the unbound-method-with-fake-self pattern: switching to "custom" preserves fields, switching to a real provider applies preset values, out-of-range index is a no-op.

## [0.14.2-alpha] - 2026-05-09

A small UI patch: the chat panel painted dark even with FreeCAD set to a light theme.

### Fixed

- **Theme detector at `freecad_ai/ui/message_view.py:_is_dark_mode`** read `QTreeView.palette().color(Base)` before consulting FreeCAD's `Theme` preference. On Linux when the host Qt theme is dark, the palette reports dark Base even though FreeCAD's QSS stylesheet renders the workbench as light — so the chat input, MCP status banner, and message view painted dark while the rest of the FreeCAD window painted light. Reordered to name-first: trust the user's selected `Theme` ("light"/"classic"/"default" → light, "dark" → dark) and only fall back to palette introspection when the name is empty/custom. Adds 13 parametrized regression tests in `tests/unit/test_theme_detection.py`.

## [0.14.1-alpha] - 2026-05-09

A targeted patch driven by [issue #10](https://github.com/ghbalf/freecad-ai/issues/10): users picking the GitHub provider hit a confusing 400 in Act mode because (a) GitHub Models' per-request input cap is much smaller than the model's native context, and (b) two built-in tool schemas were rejected by GitHub's strict JSON Schema validation. Both are now fixed, and the github provider preset ships a sensible reranker default so first-time users don't have to debug their way to it.

### Added

- **GitHub provider preset now ships a recommended reranker default** (`{"method": "keyword", "top_n": 8}`). GitHub Models enforces a small per-request input cap independent of the underlying model's native context window — with ~50 built-in tool schemas attached, a fresh Act-mode turn overshoots it before the user types anything. The Settings dialog applies this on provider switch only when the reranker UI is still at its factory default (off + top_n=15), so an explicit user choice — even "off" — is never silently overwritten. Done via a new `default_rerank` field on the provider preset that mirrors the existing `default_params` pattern; other providers don't ship a recommendation today (anthropic and openai-direct have generous per-request budgets, and the right `top_n` is workload-dependent elsewhere).

### Fixed

- **`create_assembly` and `add_part_to_assembly` tool schemas** declared `array`-typed parameters (`part_names`, `position`) without an `items` keyword. Anthropic and Ollama silently accept this; OpenAI's marketplace API (GitHub Models) enforces the JSON Schema spec and rejects the request with `invalid_function_parameters`. Surfaced by issue #10 once the keyword reranker reduced the prompt enough to clear the input-size cap. Added a regression test in `tests/unit/test_registry.py` that walks every built-in tool and asserts no array property is missing `items`, so future tool additions can't reintroduce the same class of bug.

## [0.14.0-alpha] - 2026-05-06

Authoring hooks and user tools is now a first-class flow inside Settings: **New…** writes a starter template and opens it for editing, **Edit…** opens the selected file. A new "Editor" preference routes file edits through either FreeCAD's docked Python editor (default) or the user's OS-default editor — keeping with the workbench's principle of not constraining users to its choice of tools.

### Added

- **New… button on Hooks and User Tools panels** in `freecad_ai/ui/settings_dialog.py`. Prompts for a name (kebab-case dir for hooks, snake_case identifier for user tools), writes a starter template, opens the file in the configured editor. Templates live in `freecad_ai/extensions/file_templates.py`:
  - **Hook template** is registry-sourced from `freecad_ai/hooks/registry.VALID_EVENTS` — one `on_<event>(context)` stub per valid event, so adding a new event in the registry automatically extends the template with no manual sync.
  - **User-tool template** ships a typed example function with a docstring — passes `validate_file()` clean (no warnings) the moment the user saves it.
- **Edit… button on both panels** — opens the selected hook's `hook.py` or the selected user-tool file in the configured editor.
- **Editor preference** — `AppConfig.use_external_editor: bool = False`. New "Editor" group in Settings with a single checkbox: *"Open hooks and user tools in the OS-default editor (instead of FreeCAD's docked script editor)"*. Defaults off (FreeCAD editor); opt in for vim/VS Code/etc. workflows. Read live from the checkbox at routing time, so toggling and clicking New/Edit applies immediately even if the dialog is later cancelled (no save required for the toggle to take effect for the current action).

### Behavior

- **FreeCAD editor path** (default): clicking New/Edit prompts **Save / Discard / Cancel** because `Gui::PythonEditor` is an MDI sub-window of `MainWindow` and is unreachable while a modal dialog is up. Save and Discard both close the Settings dialog before opening the file; Cancel keeps the dialog open and aborts the action (no debris — for New, the file isn't written until after the prompt is confirmed).
- **External editor path**: opens via `QtGui.QDesktopServices.openUrl()` — no prompt, Settings dialog stays open, the list refreshes to show the new entry.

### Tests

- 10 new tests in `tests/unit/test_file_templates.py`: hook template parses, contains exactly one handler per `VALID_EVENTS` entry (in both directions — no missing, no extras), includes the hook name in its docstring; user-tool template parses, passes `validate_file()` with zero warnings, the function name matches the input. Plus `AppConfig.use_external_editor` default-is-False, JSON save/load roundtrip, and a backwards-compat assertion that older configs without the field load with the default.

## [0.13.1-alpha] - 2026-05-01

Patch release. Fixes a v0.13.0-alpha follow-up: session logs were still writing to the legacy hardcoded path after the migration. Adds bounded retention so `<FreeCADAI dir>/conversations/` and `<FreeCADAI dir>/logs/` no longer grow without limit.

### Fixed

- **Session logs now follow `CONFIG_DIR`** — `_save_session_log` and `_auto_save_log` in `freecad_ai/ui/chat_widget.py` had a hardcoded `~/.config/FreeCAD/FreeCADAI/logs` path that escaped the v0.13.0-alpha config-dir migration. After upgrade the rest of the workbench config moved to `<FreeCAD user config dir>/FreeCADAI/` but new session logs continued landing in the legacy unversioned location. Both methods now use the new `LOGS_DIR` constant from `freecad_ai/config.py`, which is computed as `os.path.join(CONFIG_DIR, "logs")` and so picks up any future config-dir change automatically.

### Added

- **Opt-in retention, configurable via `config.json`** — `Conversation.save()` and `_save_session_log()` can now prune the oldest files in their respective directories, but **disabled by default** to preserve v0.13.0-alpha behavior on upgrade. Three new `AppConfig` fields, all defaulting to `0` (= dimension disabled):
  - `max_saved_conversations` — count cap on `<FreeCADAI dir>/conversations/conv_*.json`. Suggested opt-in: `100` (the Load dialog already only shows the newest 20).
  - `max_session_logs` — count cap on `<FreeCADAI dir>/logs/session_*.json`. The auto-saved `latest_session.json` is a single file and exempt. Suggested opt-in: `50`.
  - `max_retention_age_days` — age cap applied to both directories. Files older than this are deleted regardless of count.
  - Both dimensions combine: a file is kept only if it's both within the newest-N AND younger than the age cap. Setting all three to `0` (the default) disables retention entirely — nothing is ever auto-deleted.
- **`prune_oldest_files(directory, pattern_fn, keep, max_age_days=0)`** in `freecad_ai/config.py` — generic helper used by both call sites. Files ranked by mtime (newest preserved). Best-effort: missing directories and individual `unlink` failures don't disrupt save paths.

### Tests

- 12 new tests in `TestPruneOldestFiles`, `TestLogsDir`, and `TestRetention`: mtime-ordered pruning, pattern filter, below-cap short-circuit, missing-directory no-op, age-cap-only pruning, count-and-age combined (union semantics), zero-zero disables pruning, `LOGS_DIR` invariant under `CONFIG_DIR`, `_ensure_dirs` creates `LOGS_DIR`, save-prunes-by-count, save-below-cap-keeps-everything, save-prunes-by-age, and a backwards-compat assertion that a default `AppConfig` leaves 201 pre-existing files untouched on save. Full unit suite: 763 passed, 11 skipped.

## [0.13.0-alpha] - 2026-05-01

Aligns the workbench's config dir with FreeCAD 1.1's version-scoped user dirs. Reported by @egandro on issue #9 — users on FreeCAD 1.1+ saw two `FreeCADAI/` trees side-by-side: the live unversioned one at `~/.config/FreeCAD/FreeCADAI/`, plus a stale snapshot inside `~/.config/FreeCAD/v1-1/` that FreeCAD 1.1's own first-launch migration of the legacy `~/.config/FreeCAD/` tree created. Documentation referenced the unversioned path throughout, but FreeCAD's actual version-scoped config layout drifted from where the workbench was writing.

### Changed

- **Config dir now resolves to `<FreeCAD user config dir>/FreeCADAI/`** — `freecad_ai/config.py` no longer hardcodes `~/.config/FreeCAD/FreeCADAI/`. New resolution order (highest to lowest precedence): `$FREECAD_AI_CONFIG_DIR` env var → `<user-config-dir>/FreeCADAI/` (on FreeCAD 1.1+ Linux: `~/.config/FreeCAD/v1-1/FreeCADAI/`) → `~/.config/FreeCAD/FreeCADAI/` (legacy fallback for pytest, console scripts, plain Python REPL). The user-config-dir is obtained via `FreeCAD.getUserConfigDir()` if the API exposes it, otherwise derived from `FreeCAD.Version()` plus `$XDG_CONFIG_HOME`. Constants `CONFIG_DIR`, `CONFIG_FILE`, `CONVERSATIONS_DIR`, `SKILLS_DIR`, `USER_TOOLS_DIR`, `HOOKS_DIR` are still importable module attributes — value is computed once at import time, so all 30+ consumers keep working without code changes.
- **Path lives under `XDG_CONFIG_HOME`, not `XDG_DATA_HOME`** — workbench data is config-shaped (settings, secrets, conversation logs) so it belongs alongside FreeCAD's own `FreeCAD.conf` / `user.cfg` / `system.cfg`. `Mod/` and `Macro/` (under `XDG_DATA_HOME`) are for code, not config; the FreeCAD AI workbench code itself is still installed under `Mod/freecad-ai/`.

### Migration

- **One-shot config migration on first launch of v0.13.0-alpha+** — runs lazily on first import of `freecad_ai.config` inside FreeCAD. Rename-then-move with a two-stage candidate search:
  1. If `<target>` already exists *without* a marker (e.g. a stale `FreeCADAI/` left by FreeCAD's own first-launch migration), rename it to `<target>.pre-v0.13-snapshot/` — frees the name without overwriting.
  2. Pick the first **historical candidate** with user content as migration source. Order: (a) `<FreeCAD user data dir>/FreeCADAI/` (the v0.13.0-alpha pre-release wrote here briefly under XDG_DATA_HOME, only relevant on the maintainer's machine), (b) `~/.config/FreeCAD/FreeCADAI/` (every released build before v0.13.0-alpha).
  3. `shutil.move` the source → target. Atomic same-filesystem rename when possible, copy-then-remove fallback for cross-device moves. Source ceases to exist.
  4. **Sweep**: any remaining historical candidates that still have content get renamed to `<candidate>.duplicate-cleanup/` (timestamped if name collision). Catches duplicates left by an aborted prior migration. Sweep runs on every launch, not just first migration.
  5. Drop `.freecad_ai_active_marker` in target.
- **Idempotent on subsequent runs** — marker file blocks re-migration; the sweep still runs (cheap if no candidates exist).
- **Best-effort fallback on migration failure** — if `_migrate_to_target` raises, log to stderr and fall back to a candidate path that still exists so the workbench loads. Does not crash.
- **Collision-safe** — pre-existing `*.pre-v0.13-snapshot/` or `*.duplicate-cleanup/` from a prior aborted migration is preserved with a Unix-timestamp suffix appended to the new backup name.
- **`FREECAD_AI_CONFIG_DIR` env var override** — bypasses FreeCAD-based resolution entirely. Useful for isolated profiles, sync-friendly locations, or pinning a fixed path during testing.

### Docs

- **Canonical "Configuration paths" section** in README and wiki `Configuration.md` documents the resolution order, the five-step migration, backup-dir semantics, and the env-var override. Path references throughout README + wiki use the `<FreeCADAI dir>` placeholder consistently, with the canonical section as the source of truth — no more literal `~/.config/FreeCAD/FreeCADAI/` paths that drift from the actual location on FreeCAD 1.1+.
- **Wiki**: `Configuration.md`, `Architecture.md`, `Skills.md`, `Skills-Reference.md`, `Creating-Skills.md`, `Creating-Custom-Tools.md`, `Tool-Reranking.md`, `MCP-Integration.md`, `AGENTS-md.md`, `Getting-Started.md`, `FAQ.md` updated.

## [0.12.1-alpha] - 2026-04-28

Patch release fixing the Edit → Preferences page showing blank fields after a v0.12.0 install.

### Fixed

- **Edit → Preferences → FreeCAD AI page showed empty fields when JSON config was already populated** — `Gui::Pref*` widgets read directly from FreeCAD's parameter store at `BaseApp/Preferences/Mod/FreeCADAI`, but `_write_to_param_store` only fired when the user clicked Save in the AI Settings dialog. Users who upgraded from v0.11.x or earlier (where the bridge didn't exist) saw blanks on the preferences page until they re-saved through the dialog. `load_config` now mirrors the merged JSON+ParamGet result back to the param store on every load, so both UIs stay coherent on first activation. `InitGui.py` also calls `get_config()` after registering the preferences page so the seeding happens even when the user opens Edit → Preferences before activating the workbench.

## [0.12.0-alpha] - 2026-04-28

FreeCAD addon-index conformance — preparation for Addon Manager submission. Adds a FreeCAD-native preferences page (the convention every indexed workbench follows), promotes the existing `file:` / `cmd:` API-key indirection through documentation and tooltips, and fixes a silently-degrading PySide2 hard import that broke vision detection on FreeCAD 1.1.0 for non-Ollama providers.

### Added

- **Edit → Preferences → FreeCAD AI page** — a FreeCAD-native preferences entry point with 8 fields (provider, base URL, model, API key, max tokens, mode, thinking, enable tools), registered via `Gui.addPreferencePage` and backed by `Gui::Pref*` widgets that auto-save into FreeCAD's `BaseApp/Preferences/Mod/FreeCADAI` parameter store. Coexists with the existing AI Settings dialog: the dialog remains primary and exposes the full surface (MCP, skills, hooks, system prompt, model parameters, etc.); the preferences page exposes only the basics that map naturally to FreeCAD's flat parameter store.
- **ParamGet ↔ JSON config bridge** — `_apply_param_store_overrides` on load and `_write_to_param_store` on save keep both UIs in sync without restructuring the config layer. JSON stays primary (nested `mcp_servers`, `model_params`, dock state base64 don't flatten cleanly to ParamGet). Out-of-range enum indices in ParamGet are ignored defensively in case a user hand-edited the param file.
- **Cross-OS environment-variable expansion in `file:` API key prefix** — `os.path.expandvars` runs alongside `os.path.expanduser`, so `file:%APPDATA%\\freecad-ai\\token` works on Windows in addition to the existing `file:~/...` and `file:$HOME/...` syntaxes.
- **Secure API key storage UX** — README and the new preferences page both promote the existing `file:` / `cmd:` prefixes with per-OS examples (Linux `secret-tool`, macOS `security`, Windows CredentialManager / GPG-symmetric / DPAPI). Settings dialog API-key field gets a rich tooltip with the same examples. The maintainer is Linux-only — macOS and Windows examples ship with an explicit "untested" disclaimer.

### Fixed

- **PySide2 hard import in `_generate_probe_image` silently downgraded vision detection on FreeCAD 1.1.0** — the function had `from PySide2.QtGui import QImage, ...` inside a try/except. On FreeCAD 1.1.0 (PySide6 only) the ImportError fell through to a 1×1 white-pixel fallback meant for headless unit tests, and every non-Ollama provider's vision probe ran against that pixel — getting `vision_detected = False` regardless of actual model capability. Now routes through `freecad_ai/ui/compat.py`. The 1×1 fallback still exists for genuinely Qt-less environments but now logs a warning when it activates.

### Changed

- **License SPDX identifier normalized to `LGPL-2.1-or-later`** — the bare `LGPL-2.1` form normalizes to a non-FSF-Libre identifier per the FreeCAD addon Qualities checklist. License text in `LICENSE-CODE` is unchanged; only the `package.xml` `<license>` element was updated.

### Docs

- **Install instructions corrected** — `Resources/Documents/Overview.md` previously claimed Addon Manager install was available. It is not: the workbench is not in any FreeCAD addon registry yet. Submission is in progress (this release is part of that work). Direct clone / symlink remain the only install methods.

## [0.11.1-alpha] - 2026-04-28

Patch release fixing Ollama vision detection and extending the same `/api/show` capability check to tool calling and thinking. Reported by @MuhvICo on issue #8.

### Fixed

- **Ollama vision falsely reported as unsupported** — the previous `vision_probe()` rendered a 64×32 PNG with a 3-digit number and asked the model to OCR it. Many vision-capable models (qwen2.5vl, qwen3-vl, gemma4) handle real photos fine but choke on tiny low-resolution text, producing false negatives. The probe now consults Ollama's native `/api/show` endpoint for the model's `capabilities` array — authoritative for that provider — and only falls back to the OCR probe when `/api/show` is unavailable (older Ollama, transient errors).

### Added

- **Per-model tool-calling and thinking detection** — `/api/show` capabilities also surface `"tools"` and `"thinking"` per model. `AppConfig.supports_tools` now consults `tools_detected` before the provider-wide static flag, so accidentally selecting an Ollama embedding/reranker model (`nomic-embed-text`, `*reranker*`) as the main chat model no longer ships a tools array to a model that can't use it.
- **Capabilities summary in Settings dialog** — Test Connection now appends a one-liner like "Capabilities: tools: yes, thinking: no" to the status label and persists `tools_detected` / `thinking_detected` alongside `vision_detected`. All three reset when the user changes provider or model.

### Changed

- **Behavioral OCR probe enlarged from 64×32 / 16pt to 128×64 / 32pt** — empirical sweep against `qwen3-vl:32b` and `gemma3:4b` showed 64×32 sat right at qwen3-vl's image-preprocessing cliff (smaller inputs returned empty content in 0.1s — image rejected before inference). 128×64 gives 4× area headroom, both tested models hit 100%, PNG stays under 1KB. Only matters for non-Ollama providers and older Ollama without `/api/show`.

## [0.11.0-alpha] - 2026-04-23

Plan-mode feedback loop for local-LLM users: sandbox validation that catches FreeCAD's C++ console errors, Check and Fix-with-AI buttons in the Review Code dialog, and viewport screenshots attached to error-retry messages. Plus dock layout persistence — the chat widget now remembers its area, tab siblings, and floating geometry across sessions.

### Added

- **Check button in Review Code dialog** — runs the generated Python in the existing subprocess sandbox, hooks `App.Console.AddObserver` to catch FreeCAD's C++-logged errors (topological naming, attachment, recompute failures) that never raise Python exceptions, and walks `doc.Objects` to flag invalid or null shapes. Reports issues without touching the live document.
- **Fix with AI button in Review Code dialog** — always enabled. Opens a prompt composer pre-filled with a context-aware template (error, succeeded-but-wrong-output, or blank), which the user can edit before sending. Loops the generated code + feedback back to the LLM through the existing `_handle_execution_error` retry path.
- **Viewport capture on error retries** — when `_handle_execution_error` hands code back to the LLM (either from the Act-mode agentic loop or the new Fix button), the current viewport is attached to the retry message. Vision-capable models can now see the visual effect of broken code, not just the traceback. Respects the existing `capture_mode` setting (off / every_message / after_changes).
- **Chat dock layout persistence** — the FreeCAD AI dock now remembers its last area, tab siblings (e.g. tabified with Tasks), floating state, and geometry across FreeCAD sessions. Saves via `QMainWindow.saveState()` into AppConfig on dock signals, debounced move/resize, and a 3s safety-net poll. Save-enabled and shutdown guards prevent startup/teardown transients from overwriting the last good state.

### Fixed

- **Sandbox false-positive for FreeCAD console errors** — `_sandbox_test` previously wrapped `doc.recompute()` in `try/except` and reported success when no Python exception fired, even though the C++ layer had logged multiple `subshape not found` errors to the Report View. The validation now installs a Console observer before running user code and scans `doc.Objects` for invalid/null shapes after recompute, so C++-only failures surface as sandbox errors.

## [0.10.0-alpha] - 2026-04-21

Tool reranking — keyword and LLM-based filtering to keep the tool-schema token footprint small when many tools are registered.

### Added

- **Tool reranking** — opt-in per-turn filter that sends only the top-N most relevant tools to the LLM, plus a user-configured pinned set. Two methods available in Settings:
  - **Keyword** — pure-Python IDF-weighted token match. Zero extra LLM call, zero latency, lexical-only filtering.
  - **LLM** — semantic ranking via a small/fast LLM (same provider as main by default, or a full provider override for e.g. running reranking on a local Ollama model while the main chat uses a cloud provider). Hallucinated tool names are dropped; slots not filled by the LLM are topped up from the keyword reranker so the filter set is never under-sized.
- **Test Reranker button** in Settings — sends a canonical probe to the reranker LLM with current dialog values (no save needed) and displays success (with LLM-vs-top-up breakdown) or the exact provider error.
- **Diagnostic logging for reranking** — each LLM-reranker call prints its decision points (candidates sent, raw response preview, parsed count, top-up fired) to FreeCAD's Report View.
- **Registry filter plumbing** — `to_openai_schema`/`to_anthropic_schema`/`to_mcp_schema` accept `filter_names=...`; excluded tools skip `resolve_params()`, avoiding MCP schema-fetch round-trips when the reranker filters them out.

### Fixed

- **Ollama Base URL documentation** — clarified that Ollama's OpenAI-compatible endpoints live under `/v1/*`, not `/api/*`. A `/api/` base URL previously produced silent HTTP 404s.

## [0.9.0-alpha] - 2026-04-17

Sketch editing, image-to-sketch, file attachments.

### Added

- **`edit_sketch` tool** — unified tool for modifying existing sketches: add/remove geometry and constraints, or wipe everything with `clear_all=true` and provide fresh geometry. Makes iterative sketch refinement reliable without recreating from scratch.
- **`sketch-from-image` skill** (`/sketch-from-image`) — attach an image (PNG, JPG, SVG) and convert it to a constrained FreeCAD sketch at a specified real-world size. SVG inputs are read as text so the LLM parses coordinates directly. Works with vision-capable models or via a vision-fallback MCP. Handles rectangles, circles, polygons, and lines; curves are approximated.
- **Document attachments** — chat now accepts non-image files. Text files are read and included in the message; binary files (PDF, DOCX, etc.) fire a `file_attach` hook for user-defined processing. Drag-and-drop, paste, and the attach button all work.
- **MCP timeout configuration** — per-server tool call timeout in the Add/Edit MCP server dialog (default 600s).
- **Auto-generated sketch constraints** — `create_sketch` and `edit_sketch` now automatically add `DistanceX`, `DistanceY` for rectangles and `Radius` for circles. LLMs no longer need to specify dimensional constraints by hand.

### Fixed

- **Duplicate constraints in sketches** — explicit constraints now overwrite auto-generated ones instead of creating duplicates (matched by Type + First + Second geometry indices).

### Changed

- **Tool descriptions carry Y-axis warning** — SVG/image coordinates use Y-down while FreeCAD uses Y-up. Tool descriptions now remind LLMs to negate Y values when converting.
- **50 tools total** (was 48).
- **648 unit tests** (was 626).

## [0.8.0-alpha] - 2026-04-05

Parametric modeling, per-model parameters, batch operations, and multi-document support.

### Added

- **Parametric modeling with variable sets** — `create_variable_set` creates an `App::VarSet` with typed, named variables (length, width, height, etc.) editable in the Data panel. `create_spreadsheet` creates a `Spreadsheet::Sheet` with cell aliases as an alternative. Both work the same way with expression bindings.
- **`set_expression` tool** — bind any object property to an expression (`"Variables.length"`, `"Variables.wall * 2"`). Supports indexed properties (`Constraints[N]`) and nested properties (`Placement.Base.x`).
- **Expression support in `create_sketch`** — rectangle dimensions accept expression strings directly: `width="Variables.length"`. Adds DistanceX/DistanceY constraints and binds them automatically.
- **Expression support in `pad_sketch`** — length accepts expression strings: `length="Variables.height"`.
- **Per-model parameters** — freeform key-value parameter table in Settings (temperature, top_p, top_k, etc.), saved per model name. Providers can ship default parameter presets. Replaces the single global temperature field.
- **Strip thinking history** — tristate checkbox in Settings to remove thinking/reasoning content from conversation history. Auto-enabled for Gemma models, required by models that reject thinking content in multi-turn conversations.
- **Tool call summary** — compact visualization after tool loop: tool count, elapsed time, flow diagram (tool1 → tool2 → ...), and per-tool timing with success/failure indicators.
- **Batch edge/face operations** — `fillet_edges`, `chamfer_edges`, and `shell_object` now accept filter keywords: `"all"`, `"vertical"`, `"horizontal"`, `"top"`, `"bottom"`, `"front"`, `"back"`, `"left"`, `"right"`, `"circular"`. Filters can be combined: `["top", "vertical"]`.
- **Filtered queries** — `list_edges` and `list_faces` accept an optional `filter` parameter to show only matching edges/faces.
- **Constraint solver feedback** — `create_sketch` now reports constraint status (fully constrained, under-constrained with DOF count, over-constrained) and lists all constraints with dimension ones marked `← bindable`.
- **Multi-document support** — `list_documents` shows all open documents with object counts and active indicator. `switch_document` changes the active document by name or label.
- **Relative expressions in `modify_property`** — values can be `"+10%"`, `"-20%"`, `"*1.5"`, `"+5"`, `"-3"` for relative modifications instead of requiring absolute values.

### Fixed

- **Fillet/chamfer/shell on Bodies** — when called with a `PartDesign::Body` as `object_name`, now correctly uses `Body.Tip` as the feature base. Previously `_find_body_for` returned `None` (Body doesn't contain itself), causing silent failure.
- **Moonshot temperature** — removed hardcoded temperature overrides. Moonshot's parameters are now user-editable defaults via the Model Parameters table.

### Changed

- **Settings UI** — merged "Parameters" and "Model Parameters" into a single "Model Parameters" section with fixed fields (Max Output Tokens, Context Window) above the freeform key-value table.
- **48 tools total** (was 42).
- **626 unit tests** (was 577).

## [0.7.0-alpha] - 2026-04-03

Assembly tools, geometry query tools, rate limiting, and community contributions.

### Added

- **Assembly tools** — `create_assembly`, `add_assembly_joint`, `add_part_to_assembly` using FreeCAD's native Assembly workbench solver. Supports Fixed, Revolute, Cylindrical, Slider, and Ball joint types. Includes face selection guide in tool descriptions for correct joint setup.
- **`list_faces` tool** — list all faces of an object with names, descriptive labels (top, bottom, front, etc.), normals, center positions, and areas.
- **`list_edges` tool** — list all edges with names, descriptive labels (top-front horizontal, etc.), and lengths.
- **HTTP retry with exponential backoff** — `_http_post()` and `_http_stream()` now retry on 429 rate-limit errors with configurable max retries, Retry-After header support, and jittered exponential backoff.
- **Enhanced context extraction** — Pad/Pocket features now include sketch plane, offset, and geometry count. Revolution features include axis reference and angle.
- **Dark mode** — chat widget automatically adapts to FreeCAD's light/dark theme. Color palette cached for performance with `refresh_theme_cache()` available for runtime switching. (PR #5, @yas1nsyed)
- **GUI active document resolution** — tools and `execute_code` now prefer `FreeCADGui.ActiveDocument.Document` over `App.ActiveDocument`, fixing desync when multiple documents are open. New `active_document.py` module with `resolve_active_document()` / `get_synced_active_document()`. (PR #3, @dpappo)
- **OpenAI GPT-5 support** — `max_completion_tokens` instead of `max_tokens`, temperature omitted (GPT-5 rejects non-default values). Handled via `_apply_provider_overrides()`. (PR #3, @dpappo)
- **Sandbox document copy** — `execute_code` subprocess sandbox now opens a temp copy of the saved `.FCStd` file so `getObject()`-style code validates against real document state instead of an empty `SandboxTest` doc. (PR #3, @dpappo)

### Fixed

- **Assembly ViewProvider** — joints and grounded joints now get proper ViewProvider setup for GUI integration (icons, Simulation support).
- **OpenAI reasoning_content** — preserve `reasoning_content` field in message format for models that return chain-of-thought.
- **Dark mode for all widgets** — extended theme support to all UI widgets, not just chat. Added sandbox GUI stub for headless environments.

## [0.6.0-alpha] - 2026-03-28

New tools, Skills management, skill optimizer, hooks, and snap packaging fix.

### Added

- **Skill optimizer** — `/optimize-skill` command that iteratively improves SKILL.md files by running test cases, scoring results (completion, errors, geometric correctness, efficiency, visual similarity), and using the LLM to modify instructions. Includes PySide2 configuration dialog, version history with original backup, three optimization strategies (conservative, balanced, aggressive), and configurable network retry with exponential backoff. Inspired by [autoresearch](https://github.com/karpathy/autoresearch).
- **Built-in skills auto-discovery** — SkillsRegistry now scans both the repo's `skills/` directory and the user's `~/.config/FreeCAD/FreeCADAI/skills/`. User skills override built-in skills with the same name. No more manual copying of built-in skills.
- **Hooks system** — user-defined Python hooks that fire on lifecycle events (`pre_tool_use`, `post_tool_use`, `user_prompt_submit`, `post_response`). Hooks can block actions, modify input, or log activity. Directory-based discovery at `~/.config/FreeCAD/FreeCADAI/hooks/`. Includes built-in `log-tool-calls` hook and Settings UI for managing hooks.
- **Configurable context window** — new "Context Window" setting controls when automatic conversation compaction triggers. Set to your model's context limit or lower to control API costs.
- **`describe_model` tool** — comprehensive geometry summary of an object in one call: bounding box, volume, face/edge counts, hollow/solid detection, estimated wall thickness, and PartDesign feature list.
- **`redo` tool** — redo previously undone operations.
- **`undo_history` tool** — show the undo/redo stack with named transactions, so the model can see what's available before deciding what to undo.
- **`undo` enhanced** — new `until` parameter to undo back to a named transaction (e.g., `until="Pocket"`). Returns what was undone and remaining undo/redo counts.
- **Fuzzy skill matching** — `use_skill` now does substring search on skill names and descriptions when the exact name isn't found.
- **Skills management in Settings** — new "Skills" section showing all installed skills with status indicators (built-in, modified, user). "Reset to Built-in" button reverts stale user copies to the repo version.
- **"Model supports tool calling" checkbox** — `enable_tools` config exposed in Settings UI. Uncheck for models that don't support tool calling.
- **CONTRIBUTING.md** — contributor guide with fork/clone setup, commit conventions, and how to add skills/providers/tools.

### Fixed

- **Snap-packaged FreeCAD SSL** — handle missing `_ssl` module gracefully. HTTP connections (Ollama) work without SSL; HTTPS gives a clear error suggesting Ollama.
- **Snap tabs default clearance** — changed from 0.2mm to 1.0mm so tabs have proper protrusion even when the model omits the parameter.
- **`describe_model` FreeCAD Quantity** — cast `Base.Quantity` to `float` before formatting.
- **Settings Test Connection crash** — removed leftover `prompt_style_combo` reference.

### Changed

- **`create_inner_ridge` simplified** — extracted `_add_rect` helper, 28 lines → 18 lines.
- **37 tools total** (was 34).

## [0.5.0-alpha] - 2026-03-27

Autonomous skill invocation and editable system prompt.

### Added

- **`use_skill` tool** — the model can now autonomously invoke skills when the user's request matches one. Instead of redirecting users to type `/enclosure`, the model calls `use_skill("enclosure", "120x80x60mm, screw lid")`, gets the step-by-step instructions, and executes them with tools. Natural language "create an enclosure" now works end-to-end.
- **Editable system prompt** — the full system prompt is now visible and editable in Settings, with a "Reset to Default" button. Users can customize the instructions sent to the LLM.

### Fixed

- **Enclosure skill screw geometry** — screw posts now start from the floor surface (offset=T) instead of z=0, and screw holes use fixed depth (H-T) instead of through_all so they don't exit through the bottom wall.
- **PROVIDER_PRESETS consolidation** — eliminated duplicated provider config between `config.py` and `providers.py`. Adding a new provider is now a single-file change.

### Changed

- **Skills no longer redirect** — the system prompt no longer tells the model to ask users to type slash commands. The model uses `use_skill` to load instructions and executes them directly.

## [0.4.0-alpha] - 2026-03-26

Multi-provider support and tool calling reliability.

### Added

- **16 new LLM providers** — DeepSeek, Qwen (DashScope), Groq, Mistral, Together AI, Fireworks AI, xAI (Grok), Cohere, SambaNova, MiniMax, Llama (Meta), GitHub Models, HuggingFace, Zhipu (GLM), Moonshot (Kimi). All OpenAI-compatible with tool calling support. Total: 22 providers + custom.
- **Dynamic API key resolution** — API keys support `file:/path/to/token` (re-read each call) and `cmd:command` (run command, use stdout) prefixes to avoid storing keys in plaintext.
- **Smart object name resolution** — `_get_object()` auto-resolves common LLM naming mistakes (`Sketch0`→`Sketch`, `Sketch1`→`Sketch001`, `Body1`→`Body001`). Error messages now list available objects via `_suggest_similar()` for LLM self-correction.

### Fixed

- **Streaming `finish_reason` handling** — tool calls no longer silently dropped when providers return `"stop"` instead of `"tool_calls"` as the finish reason.
- **`tool_choice="auto"` now explicit** — some providers (e.g. Moonshot/Kimi-K2.5) require this to be set explicitly or they ignore tools entirely. Now sent with every OpenAI-compatible tool-calling request.
- **`reasoning_content` preservation** — thinking models (e.g. Kimi-K2.5) that return `reasoning_content` in assistant messages now have it preserved across agentic loop turns. Without this, multi-turn tool chaining broke after the first turn.
- **Moonshot parameter constraints** — temperature, top_p, and penalty values are automatically overridden to Kimi-K2.5's required fixed values. Temperature field is greyed out in Settings when Moonshot is selected.
- **Non-streaming `stop_reason` detection** — now correctly sets `stop_reason="tool_use"` when tool calls are present regardless of the provider's `finish_reason` value.

### Changed

- **Snap tabs as PartDesign features** — `create_snap_tabs` now creates `PartDesign::AdditiveBox` features inside the lid body instead of a standalone `Part::Feature`. Tabs are individually editable and compatible with fillet, chamfer, pattern, and other PartDesign tools.
- **Better tool success messages** — `create_sketch`, `create_body`, `pad_sketch`, and `pocket_sketch` now include explicit naming hints (e.g., "Use sketch_name='Sketch001' in pad_sketch/pocket_sketch").

## [0.3.0-alpha] - 2026-03-14

Vision routing, image support, user extension tools, and deferred MCP tool loading.

### Added

- **Vision routing** — automatically detect whether the LLM supports vision via a probe image during Test Connection. Vision-capable models receive images inline; non-vision models get images auto-described via an MCP `describe_image` tool (e.g., [llm-vision-mcp](https://github.com/ghbalf/llm-vision-mcp)). When no vision path exists, image controls (Capture, Attach, drag-drop, paste) are disabled. Includes a manual override checkbox in Settings.
- **Image support** — attach viewport screenshots and images to chat messages (Capture button, Attach button, drag-drop, paste)
- **User extension tools** — register custom Python functions (`.py` / `.FCMacro`) as LLM-callable tools. Functions with type hints are auto-discovered from `~/.config/FreeCAD/FreeCADAI/tools/`, validated via AST, and registered into the tool registry. Includes Settings UI for managing tools and optional FreeCAD macro directory scanning.
- **Deferred MCP tool loading** — tool schemas are loaded lazily on first use instead of eagerly on connect, configurable per-server via the `deferred` setting (default: `true`)
- **Tool search** — `MCPClient.search_tools()`, `MCPManager.search_tools()`, and `ToolRegistry.search_tools()` for keyword-based tool discovery across all registered tools
- **Lazy parameter resolution** — `ToolDefinition.lazy_params` callable and `resolve_params()` method for on-demand schema loading
- **Settings UI** — "Deferred tool loading" checkbox in the Add MCP Server dialog; server list shows `(deferred)` / `(disabled)` tags
- **24 new unit tests** for deferred loading, lazy params, tool search, and MCP manager integration

## [0.2.0-alpha] - 2026-02-24

PartDesign-native primitives, patterns, and multi-transform.

### Changed

- **`create_primitive` converted to PartDesign** — creates AdditiveBox, SubtractiveCylinder, etc. inside a Body instead of Part::Box/Part::Cylinder. Supports `operation="additive"|"subtractive"` and `body_name` for adding to existing bodies.
- **`create_wedge` converted to PartDesign** — now uses a loft-based approach instead of Part::Wedge
- **`shell_object` defaults to `reversed=True`** — inward shelling preserves outer dimensions (more intuitive default)
- **`multi_transform` accepts multiple features** — can chain linear pattern + polar pattern + mirror in one operation

### Added

- **`mirror_feature` tool** — mirror a PartDesign feature across XY, XZ, or YZ plane (`PartDesign::Mirrored`)
- **`multi_transform` tool** — chain multiple transformation patterns (linear, polar, mirror) in a single PartDesign::MultiTransform feature
- Integration tests for PartDesign `create_primitive` and `create_wedge`

### Fixed

- LLM stringified-list bug in `shell_object`, `fillet_edges`, `chamfer_edges` — handle `"['Face1']"` strings from some LLMs
- `multi_transform` visibility — ensure intermediate features are hidden after transform
- Added missing tools to system prompt strategy list and stop-when-done instruction

## [0.1.0] - 2026-02-23

Initial alpha release.

### Added

- **Chat interface** with streaming LLM responses in a FreeCAD dock widget
- **Plan / Act modes** — review code before execution or auto-execute
- **Tool calling system** with 21 structured tools:
  - Primitives: `create_primitive`, `create_body`, `create_wedge`
  - Sketching: `create_sketch` (lines, circles, arcs, rectangles, constraints, plane offset)
  - PartDesign: `pad_sketch`, `pocket_sketch`, `revolve_sketch`, `loft_sketches`, `sweep_sketch`
  - Booleans: `boolean_operation` (fuse, cut, common)
  - Transforms: `transform_object`, `scale_object`
  - Edge ops: `fillet_edges`, `chamfer_edges`, `shell_object`
  - Patterns: `linear_pattern`, `polar_pattern`
  - Enclosure helpers: `create_inner_ridge`, `create_snap_tabs`, `create_enclosure_lid`
  - Cross-sections: `section_object`
  - Query: `measure`, `get_document_state`
  - Utility: `modify_property`, `export_model`, `execute_code`, `undo`
  - Interactive: `select_geometry` (viewport picking)
  - View: `capture_viewport`, `set_view`, `zoom_object`
- **Skills system** — reusable instruction sets invoked via `/command`:
  - `/enclosure` — parametric electronics enclosure with snap-fit lid
  - `/gear` — involute spur gear from module and tooth count
  - `/fastener-hole` — clearance, counterbore, countersink holes (ISO dims)
  - `/thread-insert` — heat-set thread insert holes (M2-M5)
  - `/lattice` — grid, honeycomb, diagonal infill patterns
  - `/skill-creator` — create new skills interactively
- **Multiple LLM providers** — Anthropic, OpenAI, Ollama, Gemini, OpenRouter, custom endpoints
- **Thinking mode** — Off / On / Extended reasoning for complex tasks
- **Context compacting** — auto-summarize older messages near context limits
- **Session resume** — auto-save conversations, load from last 20 sessions
- **AGENTS.md support** — project-level instructions with includes and variable substitution
- **MCP support** — STDIO transport, JSON-RPC 2.0, client + server, tool namespacing
- **German translation** (i18n via Qt .ts/.qm)
- **Safety features:**
  - Undo transactions wrapping all tool operations
  - Subprocess sandbox for code execution
  - Sketcher constraint validation to prevent segfaults
  - Pocket auto-direction detection
  - Auto-hide sketches after pad/pocket
- **Test suite** — 243 unit tests
- **Dual licensing** — LGPL-2.1 (code) + CC0-1.0 (icons)
- **Zero external dependencies** — uses only Python stdlib

[0.37.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.37.0-alpha
[0.36.1-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.36.1-alpha
[0.36.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.36.0-alpha
[0.35.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.35.0-alpha
[0.34.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.34.0-alpha
[0.33.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.33.0-alpha
[0.32.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.32.0-alpha
[0.31.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.31.0-alpha
[0.30.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.30.0-alpha
[0.29.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.29.0-alpha
[0.28.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.28.0-alpha
[0.27.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.27.0-alpha
[0.26.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.26.0-alpha
[0.25.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.25.0-alpha
[0.24.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.24.0-alpha
[0.23.1-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.23.1-alpha
[0.23.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.23.0-alpha
[0.22.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.22.0-alpha
[0.21.2-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.21.2-alpha
[0.21.1-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.21.1-alpha
[0.21.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.21.0-alpha
[0.20.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.20.0-alpha
[0.19.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.19.0-alpha
[0.18.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.18.0-alpha
[0.17.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.17.0-alpha
[0.16.5-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.16.5-alpha
[0.16.4-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.16.4-alpha
[0.16.3-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.16.3-alpha
[0.16.2-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.16.2-alpha
[0.16.1-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.16.1-alpha
[0.16.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.16.0-alpha
[0.15.2-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.15.2-alpha
[0.15.1-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.15.1-alpha
[0.15.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.15.0-alpha
[0.14.3-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.14.3-alpha
[0.14.2-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.14.2-alpha
[0.14.1-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.14.1-alpha
[0.14.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.14.0-alpha
[0.13.1-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.13.1-alpha
[0.13.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.13.0-alpha
[0.12.1-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.12.1-alpha
[0.12.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.12.0-alpha
[0.11.1-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.11.1-alpha
[0.11.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.11.0-alpha
[0.10.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.10.0-alpha
[0.9.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.9.0-alpha
[0.8.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.8.0-alpha
[0.7.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.7.0-alpha
[0.6.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.6.0-alpha
[0.5.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.5.0-alpha
[0.4.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.4.0-alpha
[0.3.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.3.0-alpha
[0.2.0-alpha]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.2.0-alpha
[0.1.0]: https://github.com/ghbalf/freecad-ai/releases/tag/v0.1.0
