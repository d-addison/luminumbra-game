# Packaged acceptance runbook for v0.3 (game issue #4)

This runbook covers the packaged content, saved-world, and startup audio
acceptance for the v0.3 release. No audible-quality criterion applies to this
release; audible quality and complete event coverage remain separate device
qualification.

Engine baseline: `b56cdba12e425ed2786778d5b02c98ba61466584`.

Audio policy: the engine document `docs/audio-release-policy.md`, as amended in
engine commit `d4891296428287fdef9a780d2e69eab0433d7c20`. Ordinary packaged
startup has audio on. `--no-audio` selects the null backend and wins over
`--enable-audio` in either order, with nonzero saved volumes left unchanged. The
preview launcher passes `--no-audio` explicitly. The earlier default-off criteria,
in which normal startup selected null audio, are superseded: evidence recorded
under them (bundle schema v2) cannot qualify acceptance.

The controlling verdict is the engine document `docs/v0.3-acceptance.md`. This
runbook does not override it. The evidence bundle records what that verdict
rests on: hashes and counts of the native runs.

**NEEDS-NATIVE-RUN**: the packaged acceptance has not been executed on the
qualified machine. No session, scene, forest, or launcher evidence exists yet.
This marker stays until actual native acceptance executes for the candidate on
the qualified machine, both Step 0 repository gates pass, artifact validation
with `--release` passes, and the owner explicitly accepts the retained,
candidate-bound native qualification and closure records through human review.
No candidate hang recurrence may remain open, and `unresolved_diagnostics` must
be empty. Validator success alone cannot clear this marker.

## Step 0: repository gates before native acceptance

Run both commands from the game repository root before any native run starts.
Both must exit 0 before the native acceptance begins, and both are repeated as
completion conditions in the Native handoff table.

```
python -I -B tools/validate_content.py --root . --release
python -I -B tools/validate_public_tree.py --worktree
```

The first command runs in release mode: pending workloads, scenes, and identities
must be resolved. Pending entries are refused, so a content tree that still has
them is not ready for native acceptance.

## Two validation modes

The validator is `tools/validate_acceptance_evidence.py`. It takes exactly one
of two modes.

- `--structure-only` checks the bundle shape and its cross-field rules: session
  kinds and exit codes (an integer from -2147483648 to 4294967295), audio
  consistency (`audio_mode` is `device` without the flag or `null` with it, and a
  preview session is `null`), the three startup checks, ordered save flow and matching
  save/load hashes, distinct session artifact roles, refusal and save rules,
  scene and defect rules, forest hash formats and the producer's `agree` flag, limitations
  with their closure evidence, explicit candidate recurrence status and closure
  evidence in historical records, diagnostics types, and private material. It
  does not open any artifact. On success its last line is
  `structure-only: artifacts NOT verified`. It refuses
  `--audio-off-marker`.
- `--artifact-root DIR --audio-off-marker TEXT` also verifies the artifacts.
  Every hash the bundle names must exist under the artifact root and hash to its
  name. Each null-audio session journal must contain the marker `TEXT` as UTF-8
  bytes. Each session command is a small text artifact, parsed as an argument
  list: at most 65536 bytes (a larger command artifact is refused), valid UTF-8,
  with NUL and CR/LF replaced by spaces, then split with `shlex.split` in POSIX
  mode (unbalanced quotes are refused). A flag is present only when an argument
  equals it exactly. So `"--no-audio"` and `'--no-audio'` count, while
  `--no-audio=1`, `x--no-audio`, `--no-audio.exe` and the quoted fragment
  `client "--enable-audio --no-audio"` (one argument) do not. Each null-audio
  session command must contain `--no-audio`, and every session's command must
  agree with its declared `no_audio_flag`: `--no-audio` is required when the flag
  is true and refused when it is false. `--enable-audio` stays accepted on any
  session for compatibility. The command of `startup_checks.ordinary_session`
  must contain neither audio argument. The command of
  `startup_checks.no_audio_session` must contain `--enable-audio` before
  `--no-audio`, and the command of `startup_checks.no_audio_reversed_session`
  must contain `--no-audio` before `--enable-audio`; order is taken from the first
  occurrence of each argument. Commands
  and journals are checked only when their hash verified. A command is read a
  second time only after its hash verified; those bytes are hashed again and must
  equal the digest, so the parsed argument list is the verified content. Other
  artifacts are streamed once. The marker is an operator input, not a bundle field: the bundle cannot
  supply its own audio-off proof. `TEXT` must be at least 8 characters, not only
  whitespace, with no control characters. `--artifact-root` without
  `--audio-off-marker` is a usage error. On success it prints
  `artifacts verified: <n>`, where `<n>` is the count of distinct artifacts.

`--release` adds the release gate. It refuses any scene defect with disposition
`open`, any limitation with status `open` and `blocks_release` true, and any
bundle whose `launcher.preview_audio_off` or `disabled_backend.settings_preserved`
is not true. It also refuses any historical record with candidate
`recurrence_status` `open` and every nonempty `unresolved_diagnostics` list,
including `[""]`. Nonrelease validation preserves that string inventory without
interpreting its prose. It requires `--artifact-root`. Using `--release` without
`--artifact-root` is a usage error (exit 2). Giving both modes, or neither, is
also a usage error.

Exit codes: 0 ok, 1 invalid, 2 usage error. Problems print one per line as
`PATH: reason`, where PATH is a json-path such as `sessions[2].exit_code`, and at
most 50 lines are printed.

## Content-addressed artifact root

The artifact root is a directory with one file per distinct hash:

```
DIR/
  sha256/
    <64 lowercase hex characters>   one file per hash, content = the artifact
```

A file's name is the sha256 of its content. The hashes the bundle names are the
package archive, each content pack, each session's command and journal, each save
file's before and after hash and each `save_flow.loaded_sha256` hash, each scene
capture, the forest submission and report, the launcher identity, the
disabled-backend proof, and the closure
evidence of each closed limitation (`limitations[].closure_sha256`) and each
closed candidate recurrence (`historical[].closure_sha256`). Null closures add
no artifact. The count is of distinct digests, even when another artifact is
reused; verification reports a missing or mismatched digest at its first JSON
reference path, such as `historical[0].closure_sha256`.

Session evidence roles must use distinct digests: a command cannot also be a
journal or a save file, and a journal cannot also be a save file. This applies
across sessions as well as within one session, and both validation modes reject
collisions before artifact verification with an `artifact digest collision
between distinct roles` problem naming both roles and the conflicting field.
Save-file hashes may repeat across save, load, and refusal observations, and
references within the same role may reuse a digest.

The closure evidence of a closed limitation or candidate recurrence is its
retained completion record. Each closed entry's closure hash must differ from
the package archive hash and
from every other closure hash across both `limitations[]` and `historical[]`,
so one artifact cannot close two records or stand in for the archive. Reuse of a
journal or another nonclosure artifact is allowed by the hash schema; human
review decides whether that artifact also qualifies as closure evidence.
The validator checks only that the record is stored and hashes to its name. It
does not decide whether the record proves completion. That
judgement is the human review of the release, and the release mode check does not
replace it.

## Candidate recurrence records

Every historical record requires `id`, `kind`, `disposition`,
`recurrence_status`, and `closure_sha256`; unknown keys are refused. The original
hang remains owner-closed after accepted non-reproduction. Its explanatory
`disposition` is retained separately from the candidate's recurrence status and
cannot waive an open recurrence. The candidate status must be exactly one of:

- `not-observed`: no recurrence was observed during the candidate's actual
  qualified native acceptance executions, whose retained records the owner has
  reviewed. `closure_sha256` must be explicitly null.
- `open`: a candidate recurrence awaits investigation or closure.
  `closure_sha256` must be explicitly null; `--release` refuses this status.
- `closed`: the candidate recurrence has a retained closure record.
  `closure_sha256` must be a 64-character lowercase SHA-256 digest, distinct
  from the archive and every other closure digest. Artifact validation requires
  its actual retained bytes; the owner must review the actual hang report and
  dump and accept the closure before publication.

Missing fields have no defaults. Synthetic fixtures declaring `not-observed`
or `closed` exercise schema and artifact consistency only; they establish no
qualified native execution. Closing a recurrence never permits the hang exit
signature in any session: `0xCFFFFFFF`, 3489660927 unsigned and -805306369 signed
remain unconditionally refused after signed/unsigned normalization.

## Evidence is hash-only

The bundle stores hashes and counts, never the material. Do not commit private
audio, Steam SDK payloads, saves, journals, captures, or reports to this
repository. The validator refuses private file extensions (audio, archives,
binaries, libraries, SDK and key material; the list is in
`tools/validators/acceptance.py`, matched case-insensitively). A private extension is refused
wherever it appears in a string unless an ASCII letter or digit follows it, so a bare `.wav` and
`recording (1).wav` are refused while `capture.wavelength` is accepted. Within one save, a repeated
file path is refused, comparing paths with Windows case folding (`world/A.txt` and `world/a.txt`
collide). The validator also refuses local or
network path shapes (drive paths, user home directories on Linux and macOS,
UNC server shares, extended device paths, and `//` network shares) in every string of a bundle, so a
bundle that names such material is rejected. A UNC or device path is recognised at the start of a string
or after whitespace, a quote, a parenthesis, a bracket, a brace, a comma, a semicolon, an equals sign, or
`<`, or a colon (backslash forms only, so `see:\\server\share` is refused). URLs are allowed, and so is
`see://server/share`, because a colon before `//` is not a boundary. A save path component may not contain a control character
(U+0000 through U+001F or U+007F). Every problem the validator reports escapes control
characters as `\n`, `\r`, `\t` or `\xNN`, so each diagnostic stays on one line.

Artifact hashes, the operator's audio-off marker, and the declared status do not
authenticate native provenance. Even a successful artifact release check proves
only consistency and integrity. The owner reviews the retained qualification
record identifying the qualified machine, configuration, actual commands and
execution results, together with session journals, captures, reports, and any
closure records. That review explicitly binds them to the source candidate
(`package.git_sha`), package archive (`package.archive_sha256`), and pinned
engine/game revisions (`engine.rev`, `game.rev`) in the bundle, and records the
owner's acceptance. Keep these records with the private artifact store; do not
add private material or a native-authentication claim to the public bundle.

The current scoped checks have no expected artifact-size fields. Forest
validation checks the two digest formats and the producer's `forest.agree`
flag, then verifies retained bytes against their hashes in artifact mode; it
does not parse the submission/report to establish semantic agreement or producer
binding. Human review must assess that agreement. Stronger expected-size and
forest-format checks remain separate follow-up work outside this repair.

## Criteria

Each row names the criterion, the command or procedure that produces the
evidence, the artifact expected, and the bundle key that records the result.

| Criterion | Command or procedure | Expected artifact | Evidence key |
|---|---|---|---|
| Pinned composition (client, server, tree) | Build the package from the pinned engine and game revisions; run `python3 -I -B tools/validate_public_tree.py --root . --worktree` on the game tree | Package archive; clean tree guard | `package.git_sha`, `package.archive_sha256`, `engine.rev`, `game.rev`, `content.packs` |
| Save flow: create, edit, save, restart, load | Operator supplies the packaged launch command; its sha256 goes in `command_sha256`. Run each step and keep its journal. Hash every save file immediately after save and again at load after restart | Command and journal per session; baseline, saved, and loaded file hashes | `sessions[]` in execution order; required `save_flow` session links and `save_name`; `saves[].files`; `save_flow.loaded_sha256` |
| Repeated switching | Same as above, switching between two saved worlds at least twice | Command and journal per switch | `sessions[]` kind `switch`, at least two |
| Refusals with refusal code and unchanged saves | Trigger each refusal path; record the exit code and refusal code. List in `saves` the saves the refusal leaves in place | Command and journal per refusal; refusal exit codes listed in policy | `sessions[]` kind `refusal` with `refusal_code`, `saves` (non-empty; each name must exist in `saves[]`), and `saves_unchanged`; every file of each referenced save has equal before and after hashes |
| Six settled scenes, each with a defect disposition | Capture each of six scenes; record each defect as `accepted`, `fixed`, or `waived` (release refuses `open`) | Capture per scene | `scenes[]` (at least six), `settled`, `defects[].disposition` |
| Forest submission and report agreement | Run the forest check described in the engine document; record both documents | Forest submission and report documents | `forest.agree`, `forest.submission_sha256`, `forest.report_sha256` |
| Ordinary startup has audio on with nonzero saved volumes | Launch the packaged client without an audio flag, with nonzero saved master, music and SFX levels; open Settings, leave the three audio controls unchanged, then quit | Journal | `startup_checks.ordinary_session` names a `restart` or `load` session with `audio_mode` `device`, `no_audio_flag` false, and `saved_master` above zero; its command must contain neither `--enable-audio` nor `--no-audio` |
| `--no-audio` wins over `--enable-audio` in either order | Launch twice with the same saved levels: once with `--enable-audio --no-audio` and once with `--no-audio --enable-audio`. In each, open Settings, confirm the audio controls report unavailable playback, leave the levels unchanged, then quit | Journal per launch, each containing the audio-off marker | `startup_checks.no_audio_session` and `startup_checks.no_audio_reversed_session` each name a distinct `restart` or `load` session with `audio_mode` `null`, `no_audio_flag` true, and the ordinary session's `saved_master`; the first command gives `--enable-audio` before `--no-audio`, the second gives `--no-audio` first |
| Disabled settings controls preserve settings | In a `--no-audio` session, the operator checks each disabled settings control and confirms the stored settings are unchanged | Proof record | `disabled_backend.proof_sha256`, `disabled_backend.settings_preserved` (release requires true) |
| Preview launcher passes `--no-audio` and its guard holds | Run the preview launcher; record its identity and the preview session, whose command must contain `--no-audio` | Launcher identity; preview journal with the audio-off marker | `launcher.identity_sha256`, `launcher.preview_audio_off` (release requires true); `sessions[]` kind `preview` |
| Finite residency and distant cave/edit omissions | Not accepted for v0.3. Each gap is recorded as a `limitations[]` entry with status `open`, `blocks_release` true, and `closure_sha256` null. It stays open until the final requirement is met: an unbounded world with 16 km distant coverage, with edits and caves in distant tiers (the expanded v0.3 contract). Only then may the entry become `closed`, with `closure_sha256` set to the sha256 of its closure evidence (a 64-character lowercase hex value that differs from the package archive hash and from every other limitation or historical closure hash; the artifact must be in the artifact root). An open entry must have a null `closure_sha256`. | Closure evidence, once closed | `limitations[]` ids `finite-residency`, `distant-cave-edit-omitted`, with `status`, `blocks_release` and `closure_sha256`; both entries are mandatory in every bundle with `blocks_release` true; `--release` refuses either while open |
| Historical application hang and candidate recurrence | Retain the original owner-accepted closure after non-reproduction (exit `0xCFFFFFFF`, 3489660927 unsigned, -805306369 signed; see the engine document section "Native client hang (PID 66604)"). It is never counted as a session exit and is refused as an exit code in every session. Record candidate recurrence separately; an open recurrence blocks publication | Candidate native records; actual hang report, dump, and closure record for a closed recurrence | `historical[]` kind `application-hang`, explanatory `disposition`, explicit `recurrence_status` and `closure_sha256` |

The startup rows are checked by the bundle itself. The three `startup_checks`
sessions must be distinct `restart` or `load` sessions that share one nonzero
`saved_master`. `ordinary_session` must be `device` audio without the flag;
`no_audio_session` and `no_audio_reversed_session` must be `null` audio with the
flag. The `sessions[]` list must hold at least two `switch` sessions. The command
artifacts are checked only with `--artifact-root`: the ordinary startup command
must contain neither audio argument, the two no-audio startup commands must
contain both in their stated order, and every session's command must agree with
its declared `no_audio_flag`. The engine acceptance driver's runtime snapshots
(`ordinary`, `no_audio`, `no_audio_reversed`) remain the authority for backend,
control and telemetry observations; this bundle binds the matching sessions and
commands.

## Ordered save-flow evidence

The `sessions[]` array records execution order, from earliest to latest. Do not
sort it by ID or kind. The required `save_flow` object explicitly links one
world's create, edit, save, restart, and load stages to their session IDs:

```json
{
  "create_session": "create-world",
  "edit_session": "edit-world",
  "save_session": "save-world",
  "restart_session": "restart-world",
  "load_session": "load-world",
  "save_name": "edit-save",
  "loaded_sha256": ["<hash of first file at load>", "<hash of second file at load>"]
}
```

Each session ID must exist and have the corresponding kind. Their positions in
`sessions[]` must strictly increase in create -> edit -> save -> restart -> load
order. Other sessions may appear between stages. A later restart cannot stand
in for the restart that precedes this load.

`save_name` must name an entry in `saves[]` with an edited file. For that save,
`files[].sha256_before` records the baseline before editing, and
`files[].sha256_after` records the actual bytes immediately after the linked
`save_session`. After the linked restart, hash the same files at the linked
`load_session` and record those observations in `loaded_sha256`, in the same
order as the selected save's `files[]`. Supply exactly one 64-character lowercase
SHA-256 digest per file. Each load hash must equal that file's `sha256_after`,
including files that the edit left unchanged. Retain those bytes in the artifact
store; matching hashes reuse the same content address. Both validation modes
check the ordering, links, file coverage, and hash equality. The session journals
and human review establish that these observations came from the stated stages.

This tightened the v2 bundle contract, and v3 keeps it: bundles must have `save_flow`
and preserve execution order before they can pass validation. The positive
fixtures contain synthetic flow records and provide no native evidence.

## Native handoff

| Item | Value |
|---|---|
| Owner | Operator on the qualified machine |
| Candidate identity | `package.git_sha`, `package.archive_sha256`, `engine.rev`, and `game.rev` in the bundle; retained qualification and closure records are bound to these identities by explicit owner review |
| Launch conditions | Quoted from the engine document `docs/v0.3-acceptance.md`, section "Native client hang (PID 66604)": "every remaining native acceptance run launches with the watchdog armed and stdout on local disk, and a recurrence must be examined through its actual hang report and dump before any verdict; a recurrence blocks publication." The watchdog is armed with the documented opt-in `--hang-watchdog-seconds N`; N must exceed the longest legitimate stage (such as a large save). Stdout goes to a file on local disk, not over the WSL network redirector |
| Commands | Step 0 commands above; the criteria commands above; the packaged launch command is supplied by the operator and its sha256 goes in `command_sha256`; the audio-off marker text is supplied by the operator as `--audio-off-marker TEXT` |
| Completion | All of the following hold: actual native acceptance executes for this candidate on the qualified machine with the launch conditions above; `python -I -B tools/validate_content.py --root . --release` exits 0; `python -I -B tools/validate_public_tree.py --worktree` exits 0; `python3 -I -B tools/validate_acceptance_evidence.py BUNDLE.json --artifact-root DIR --audio-off-marker TEXT --release` exits 0 and prints `artifacts verified: <n>`; the owner explicitly accepts the retained, candidate-bound native qualification and closure records through human review; no candidate hang recurrence is open and `unresolved_diagnostics` is empty |

The status stays NEEDS-NATIVE-RUN until actual qualified-machine native
execution for this candidate, both repository gates, artifact release validation,
and explicit owner human review of the retained, candidate-bound native
qualification and closure records are complete, with no open candidate hang
recurrence and an empty diagnostics inventory. Artifact validation alone cannot
clear the status.

## Commands for the bundle

```
python3 -I -B tools/validate_acceptance_evidence.py BUNDLE.json --structure-only
python3 -I -B tools/validate_acceptance_evidence.py BUNDLE.json --artifact-root DIR --audio-off-marker TEXT
python3 -I -B tools/validate_acceptance_evidence.py BUNDLE.json --artifact-root DIR --audio-off-marker TEXT --release
```

The bundle schema is `luminumbra.game.acceptance-evidence.v3`, which records the
amended audio policy: `audio_mode` is `device` or `null`, and `startup_checks`
has the keys `ordinary_session`, `no_audio_session` and
`no_audio_reversed_session`. v2 recorded the superseded default-off policy (modes
`null` and `off`, keys `null_audio_nonzero_master_session` and
`no_audio_precedence_session`). The acceptance CLI refuses v2 bundles with one
problem that names the superseded default-off policy, and the content registry
does not accept them; re-record the sessions under the amended policy as a v3
bundle. v1 bundles are refused rather than
assigned a recurrence status; newer versions, including v4, are refused. The content registry applies the same
structural release rules without opening an artifact store. The acceptance CLI
requires the artifact store for `--release`. CI runs the unit tests and the
public tree guard. It does not run the packaged client.
