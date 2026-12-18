# v0.4 multiplayer authoring

This is game-side groundwork for the v0.4.0 continuing-world multiplayer issues
(#12 to #16). It defines the data the game will show and exercise once the engine
provides admission, reconnect, discovery and physical player avatars. It adds
nothing to the runtime. No flow, browser, avatar, bot or preview here has run
natively. Every shipped document is `status: "pending-engine"` and lists its
blockers, so `--release` refuses it.

## Documents

| File | Schema | Issue | Contents |
|---|---|---|---|
| `content/multiplayer/session_flows.json` | `luminumbra.game.mp-session-flows.v1` | #12 | Session models, the host, first-time join and returning reconnect steps, identity storage, player-facing refusals, and the mapping from engine `BodyRejectReason` to refusals |
| `content/multiplayer/browser.json` | `luminumbra.game.mp-browser.v1` | #13 | Browser sources, columns, row states, the compatibility rule, filters, list limits and the directory-down fallback |
| user profile (not shipped) | `luminumbra.game.mp-connections.v1` | #13 | Favourites and recent connections. There is an example in `tests/fixtures/multiplayer/` |
| `content/players/avatar_appearance.json` | `luminumbra.game.avatar-appearance.v1` | #14 | Biped body profile, core and procedural clips, camera rules, tint variants and avatar count limits |
| `content/multiplayer/ai_players.json` | `luminumbra.game.ai-players.v1` | #15 | Bot client contract, goals, stuck recovery and seeded scenarios |
| `content/multiplayer/previews.json` | `luminumbra.game.mp-previews.v1` | #16 | Five preview slices, required evidence, the fault matrix, load scenarios and load report counters |

All six schemas are in `tools/validators/multiplayer.py`. The tests are in
`tests/test_multiplayer.py`.

## Rules the validators enforce

- **Session models.** `authoritative` is the engine replication session. It is
  capped at 64 peers, the body controller's budget of covered character owners,
  and admits first-time and returning players at any tick. `lockstep` is the
  engine's two-peer `LockstepSession`: first-time players are admitted only before
  the session starts, and only established peers may return. Bots count against
  the normal capacity in both models. Each session model also declares
  `max_bot_peers`, the number of its peers that may be bots. In `lockstep` it is
  exactly 1. By owner ruling, a seeded network bot may take one of the two
  lockstep slots, so one human and one bot is a valid lockstep session (the
  `lockstep-bot-peer` scenario and the `lockstep-pair` load row). Two humans
  are also valid, but two bots are refused. In `authoritative` the bot slots
  are bounded by the per-host bot cap of 16.
- **Flows.** Steps have a fixed order. Every step before `spawn` can be cancelled;
  `spawn` and `active` cannot. Checkpoint transfer reports progress in bytes and
  catch-up reports it in ticks. Only the returning flow has `credential-check`.
- **Identity.** Credentials live in a per-world credential store. They never go
  into favourites, recent connections or browser rows. The connection store
  schema has no field that could hold one.
- **Refusals.** The list of codes is fixed. Each code has actions, at most 160
  characters of text, and an engine source. `full`, `returning-only`,
  `unknown-identity` and `history-expired` must name their blocking engine issue,
  because the engine cannot produce them yet. Each of the 14 non-`None`
  `BodyRejectReason` values maps to a refusal code.
- **Browser.** Only the public list depends on a directory. If the directory is
  down, every other source stays usable. Compatibility is the owner's network
  rule: the same game minor version, the exact protocol and the exact content.
- **Owner limits.** At most 16 bots per host (`limits.max_bots_per_host` in the
  AI players document cannot exceed 16). The browser list holds at most 256
  entries, and the connection store at most 64 favourites and 16 recent
  entries. The lockstep bot ruling does not change any of these limits.
- **Connection store.** It holds up to 64 favourites and 16 recent entries. Recent
  entries are newest first with strictly decreasing sequence numbers. Endpoints
  are unique, and a host is either a canonical IP address or a lowercase DNS name.
  A returning entry needs its world fingerprint. `record_connection` and
  `set_favorite` are the pure update helpers. Adding a favourite past the cap is
  refused instead of silently dropping one.
- **Avatars.** The core clips match the engine biped core set (`idle`, `run`,
  `stance`, `walk`). Jump, land and fall are procedural. The camera defaults to
  first person, hides only the interior head faces, and allows third person only
  with server permission. A generated proxy kit has no manifest digest; a body kit
  needs its reviewed digest. `select_variant` picks a stable default tint variant
  from the SHA-256 of the player identity. Appearance is presentation only and
  never enters authority digests.
- **AI players.** A bot is a separate headless client. It uses ordinary admission
  and body-intent input, uses the player avatar profile, and is reported as a
  bot. Stuck recovery never teleports; it ends with disconnect and reconnect.
  `expand_roster` gives each bot a stable identity (`bot-<scenario>-<index>`) and
  a per-bot seed, so a reconnecting bot keeps its identity. A bot in a lockstep
  slot is an established peer, so it may reconnect like a human peer.
- **Previews.** The slices run in a fixed order: avatar, admission, rejoin,
  browser, bots. Each later slice keeps the earlier flows, and the bots slice
  covers both session models. The fault matrix must cover every committed fault,
  and each fault must expect its fixed outcome. Network faults use the engine's
  `NetworkConditions` fields (ticks and 1-in-N drops).
- **No timing gates.** Load scenarios hold only counts, seeds and tick positions.
  The validators refuse any key that looks like a duration, rate or budget in
  these documents. Timing and comparative evidence belong to engine milestone
  v0.8.0.

## What blocks each issue

| Issue | Game groundwork here | Engine work it waits for |
|---|---|---|
| #12 host, first-time join and reconnect flows | Flows, refusals, identity rules | luminumbra#81 (first-time admission, capacity and returning-only refusals), luminumbra#82 (player identities, credentials, history expiry), luminumbra#80 (live checkpoint transfer), luminumbra#2232 (single advertised endpoint instead of per-client ports). Screens wait for game #10 (UI port); no multiplayer RmlUi screen exists yet |
| #13 browser, favourites and recent | Browser contract and connection store | luminumbra#83 (LAN discovery, directory and probe protocol), luminumbra#2232, plus game #12 for the join flow |
| #14 visible animated avatars and physical movement | Appearance data | luminumbra#84 (replicated visible avatars), Body A8 luminumbra#2391 (saves and PlayerController replacement), a licence-cleared producer body kit (the shipped kit stays a generated proxy until then), and game #8 |
| #15 seeded AI-player clients | Bot contract, goals and scenarios | luminumbra#81, luminumbra#82, luminumbra#83, luminumbra#84 and luminumbra#2391. No engine bot client exists; the engine net soak client only sends scripted inputs |
| #16 composed slices and fault/load previews | Preview, fault and load matrix | Everything above, plus luminumbra#85 and luminumbra#2233 (matched engine and game acceptance per private preview) |

## Still to do after the engine lands

- Implement the screens and the runtime that reads these documents, then switch
  each document to `status: "ready"` with an empty `blocked_by`.
- Produce native evidence for each preview: separate-process logs, state hashes,
  count reports and native captures on Linux and Windows. This is owner-window
  work. Nothing in this repository claims it.
- Packaged acceptance for the private preview (luminumbra#2233).
