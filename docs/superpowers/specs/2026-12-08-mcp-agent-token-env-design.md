# Agent snippets that read the MCP token from an environment variable (#146)

## Why

With #141 the MCP server can read its bearer token from a keyring
(`cmd:`) or a file (`file:`), so FreeCAD AI's `config.json` holds no
plain-text token. But the "Connect an external agent" box (#139) still
copies the literal token into the agent's own config (e.g.
`~/.claude.json`), so a plain-text copy remains on the agent side.

Goal: when the token comes from `cmd:`/`file:`, the agent's config holds
only a reference to an environment variable. The token reaches the agent
through that variable, which a launcher sets when the agent starts.

The protection is for the token at rest, as with #141. It does not protect
against other programs running as the same user. Because the agent's child
processes inherit the variable, shell commands the agent runs can read it
too, and the box says so.

## Roles

```
you start ──► FreeCAD + FreeCAD AI   (MCP server, checks the token)
                     ▲  Authorization: Bearer <token>
you start ──► external agent         (MCP client, sends the token)
```

FreeCAD AI doesn't start agents and doesn't set the variable. The box only
shows the user what to run. The variable matters only on the agent's side.

## Approaches considered

- **Environment variable (chosen).** The agent's config holds
  `${FREECAD_MCP_TOKEN}`, and a launcher wrapping the agent sets it from
  the keyring/file. No JSON wrapping, no shell-quoted helper, no path into
  FreeCAD's version-specific Mod dir. Codex supports this natively
  (`bearer_token_env_var`), and Claude Code expands `${VAR}` in headers.
- **Helper command in the agent's config** (`headersHelper`,
  `http_headers_helper`). The token never enters the environment. But the
  helper must print JSON, so the user's `cmd:` needs a shell wrapper, which
  is POSIX-only and fragile to quote. A possible later addition.
- **Helper script shipped with FreeCAD AI.** One place to change the
  source. But the agent's config would point into
  `~/.local/share/FreeCAD/v1-1/Mod/…`, which changes with FreeCAD
  upgrades. Dropped.

## Design

1. **Scope.** All of this applies only when the token field holds `cmd:`
   or `file:`. A literal token, or no token, behaves exactly as today.

2. **Variable name.** `FREECAD_MCP_TOKEN`, a fixed constant. It is not
   `MCP_AUTH_TOKEN`, which the server itself reads, so as not to collide
   with other tools.

3. **Recipe field.** Recipes get an optional boolean `env_token`, meaning
   "this agent expands `${VAR}` in the headers it stores". It is
   validated like the other fields; a missing field means `false`.
   - When `env_token` is true and the source is `cmd:`/`file:`, the
     command is rendered with the header `Authorization: Bearer
     ${FREECAD_MCP_TOKEN}`. The existing `shlex.quote` single-quotes it,
     so the user's shell stores the reference rather than expanding it.
     Copy then never reads the secret.
   - Otherwise, behaviour is as today: Copy reads the secret and puts the
     literal token in the command. The note adds: "This agent's config
     will contain the token in plain text."

4. **Defaults.**
   - **Claude Code:** `env_token: true`. This depends on the step 7 check.
   - **Gemini CLI and Qwen Code:** `env_token: false`. Their docs promise
     variable expansion only for `env`, not for headers, and they are
     untested here.
   - **Codex** is not added to the box in this change. `codex mcp add`
     cannot set a token or header, only `config.toml` can. The CHANGELOG
     entry and the wiki get the one-line `bearer_token_env_var =
     "FREECAD_MCP_TOKEN"` instead.

5. **Existing configs (my call).** Recipes are seeded into the user's
   config once. A one-time migration sets `env_token: true` only on an
   entry identical to the shipped Claude Code default, without the new
   field. Entries the user edited are left alone; "Reset to defaults"
   gives them the new form.

6. **Launcher line.** When the env form is shown, the box shows one more
   read-only line with a Copy button, built from the source:
   - `cmd:X` gives `FREECAD_MCP_TOKEN="$(X)" claude`
   - `file:P` gives `FREECAD_MCP_TOKEN="$(cat P)" claude`

   The program name is the first word of the recipe's template. The note
   below it says:
   - this is for a POSIX shell (Linux/macOS), e.g. as an alias or a
     `.desktop` `Exec=` line;
   - commands the agent runs can read the variable.

   Windows gets no launcher line, only the variable name. Windows and
   macOS are untested; that is stated per the maintainer-is-Linux-only
   rule.

7. **Check first.** Before building on it, check with the installed
   Claude Code (2.1.337) and a running FreeCAD MCP server that a header
   stored via `claude mcp add -H 'Authorization: Bearer
   ${FREECAD_MCP_TOKEN}'` (user scope, `~/.claude.json`) is expanded at
   connect time. The docs only describe expansion for `.mcp.json`. If it
   is not expanded, the Claude recipe uses `claude mcp add-json` with a
   JSON template instead, and this spec is amended.

   **Verified 2026-12-08** (Claude Code 2.1.337, stub server, local scope):
   `claude mcp add -H 'Authorization: Bearer ${FREECAD_MCP_TOKEN}'`
   stores the reference unexpanded in `~/.claude.json` and sends the
   variable's value on connect. With the variable unset it sends the
   literal text and warns "Missing environment variables:
   FREECAD_MCP_TOKEN", so the server refuses the connection.

## Non-goals

- Starting agents from FreeCAD AI, or setting any variable from FreeCAD.
- Helper commands (`headersHelper` / `http_headers_helper`); possible
  later.
- Changing the generic URL/header/JSON snippets. They keep today's
  behaviour.

## Left to the builder

Widget placement and wording of the launcher row (translatable strings,
German included), the migration's hook point (next to `seed_recipes`),
and the tests: unit tests for rendering/validation/migration, plus the
step 7 check recorded in the PR.
