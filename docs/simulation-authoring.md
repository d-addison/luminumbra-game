# H1 simulation authoring, slice 2

H1 authoring supplies validated policy/population data, a public engine inventory,
species identities and exact-byte export receipts. Runtime is **UNQUALIFIED**:
there is no engine adoption, population callback, persistent creature consumer or
native evidence in this slice. Source integration requires a named DS revision;
packaged population, restart, Frozen and promotion/demotion remain
`NEEDS-NATIVE-RUN`. Fixtures demonstrate authoring contracts only.

H2 now extends the same exporter with a third mapping for the item catalogue.
See [item authoring](items-authoring.md) for slice 3's schema, identities and Q25
matrix. The H1-specific gates and history below remain applicable.

The declared stack is the game acceptance harness at
`7a54e52e34dd0c29504907ca7da9c4c45a5a1835`, then this slice. Distant-scene
authoring is deferred to v0.3.1. This slice uses no distant-scene file and introduces
the minimal independent `tools/export_game_data.py` and captured-byte loader support.
There is no cave copy, scene mapping or engine modification here. This declared
order change supersedes Q2's original distant-scene prerequisite.

The engine authoring pin is `fe22e6bb8eb7a5acbb05586103d85502755e56c9` (engine
devel, refreshed on 2026-12-18 for game issue #31). Its DistantPolicy v1 reader
defines the policy fields; the shipped values are a first-pass game authoring (see
"Shipping policy (#31)" below). The H1 pin is independent of the historical
terrain/workload baseline documented in `content-layout.md`.

## Runtime documents

| Source | Engine destination | Schema |
|---|---|---|
| `content/sim/distant_policy.json` | `data/common/sim/distant_policy.json` | `luminumbra.distant_policy.v1` |
| `content/sim/region_population.json` | `data/common/sim/region_population.json` | `luminumbra.game.region-population.v1` |

Policy root keys mirror the engine `DistantPolicy` v1 reader on devel:
`schema`, `creature_species` and `population` are required, `plant_species` is
optional, and nothing else is allowed. Species collections are objects keyed by
exact names from the pinned inventory, including underscores; a present block
requires every field. An authored `creature_species` table is an **allowlist**:
the engine admits only the listed species, so an authored empty table admits no
distant creatures at all. Only an absent document selects the engine's compiled
defaults (every species, every cap 16,384). The shipping policy is **authored and
delivered** (owner ruling on #31): it lists every pinned creature and plant with
first-pass rates. Because a creature table is an allowlist, validators and export
refuse a shipping policy that leaves out any pinned creature, and they refuse an
unauthored shipping policy (empty tables with default caps), which would no
longer be delivered. Other examples in `tests/fixtures/simulation/` are contract
fixtures, not tuning.

| Block | Required integer field | Inclusive range |
|---|---|---|
| Creature | `coarse_need_rate_ppm` | 0..1000000 |
| Creature | `coarse_travel_m_per_cadence` | 0..512 |
| Creature | `promote_distance_m` | 0..65535 |
| Creature | `lifespan_cadences` | 0..4294967295 |
| Creature | `reproduce_cadences` | 0..4294967295 |
| Plant | `max_cadence_shift` | 1..8 |
| Plant | `resume_cap_ticks` | 0..36000 |
| Population | `max_creatures` | 1..16384 |
| Population | `max_per_species` | 1..`max_creatures` |
| Population | `max_per_region` | 1..`max_creatures` |

The policy without `population` (the pre-parity shape) is refused: the engine
reader would reject it as `Invalid distant policy` and fail the preset load.

Population root keys are exactly `schema`, `rules`; each rule requires exactly
`id`, `species`, `biomes`, `count`, `max_attempts`. IDs are unique lowercase
kebab-case, 1..64 ASCII bytes, sorted by ID. Species resolve to creatures only;
nonempty, unique biome lists resolve against the pinned atlas biome table. The
shipping population has one rule per pinned creature (23 creatures in total),
each limited to biomes that the engine species file declares as habitat.
Plant and item population rules are excluded from v1, preserving H1 independence
from H2. Empty rule arrays are legal.

Named authoring limits in `validators/simulation.py` are `MAX_POPULATION_RULES=32`,
`MAX_POPULATION_COUNT=8`, `MAX_POPULATION_ATTEMPTS=128`,
`MAX_POPULATION_TOTAL=64`, and `MAX_RULE_ID_BYTES=64`. Count is 1..8;
max_attempts is count..128; total requested count is at most 64 per region.
DS must mirror these constants in its loader. These are population request/staging
bounds, independent of the S5 ground-object store cap (65,536 objects / 4 MiB).

Both documents are at most 1,048,576 bytes. Policy entries cannot exceed the whole
pin (10 creatures, 2 plants). Integer fields require `type(value) is int`:
booleans, fractions, exponent tokens, strings, null and out-of-range numbers
refuse. The shared strict loader rejects duplicate keys; validators reject missing
and unknown keys, unknown/future schemas and references. Files must be UTF-8,
LF only, no BOM, with a final LF. No runtime provenance or qualification keys are
added to these exact schemas.

`load_policy` is an author-side candidate loader: only clean leaf absence in an
existing directory produces empty overrides. Read failures, nonregular files,
symlinks, oversize and malformed present content refuse. Parsing does not mutate
previous objects. Committed/exported sources are required; export never synthesizes
an absent file. These helpers do not prove engine loader/admission parity.

## Inventory and identities

`tools/lumlib/engine_inventory.json` records the engine SHA, all shipped creature
and plant source paths, raw-byte SHA-256 and expected u16 species IDs, plus the
biome table path/hash and name/ID pairs. Inventory resolution runs before policy
or population validation, even with empty overrides/rules, and checks collisions
across each complete engine registry. It does not merely hash referenced rows.
Names and their source paths must agree; no kebab-case conversion is applied.

The dedicated `species_identity.py` uses offset **1469598103934665603**, prime
**1099511628211**, wrapping u64 at every byte, folding `(h ^ (h >> 32)) & 65535`,
then replacing zero with one. Empty names and NUL refuse. `grovestrider=56165`,
`wheat=7403`. Independent fixtures `vector_7999` (folded zero) and `vector_67098`
(folded one) both resolve to one and must collide. Existing preset identity uses
its unchanged offset **14695981039346656037**.

Refresh the inventory against the named integration revision before adoption:
verify the exact complete species file sets, hashes, names, computed IDs and biome
entries with `verify_engine_sources`, then review the regenerated pin. A renamed,
removed, added or newly colliding species requires review. CI needs no sibling
engine checkout; source verification is an explicit read-only integration check.

Receipt semantic identities use canonical integer JSON (sorted object keys,
compact separators, raw UTF-8) with standard FNV-1a-64 and a versioned authoring
encoding label `canonical-integer-json-fnv1a64.v1`. Rule arrays have already been
validated in stable ID order. Missing policy and explicit empty overrides have
the same effective author checksum. These tokens are **not** qualified ARL5 or
snapshot identities. DS owns TLV type 5, species-content framing and the versioned
compiled-fallback contract, matching vectors and compatibility refusal. There is
no competing persisted sidecar or fallback identity in this slice.

## Export and refusal examples

Run the exporter with independently supplied exact game and engine revision pins;
it never discovers them from a working tree or claims that a pin makes dirty
content committed. A caller must retain the source revision provenance. The engine
pin must equal the inventory pin; refreshing that pin requires review.

```sh
python3 -I -B tools/export_game_data.py --root . --output staging/h1-candidate \
  --engine-revision fe22e6bb8eb7a5acbb05586103d85502755e56c9 \
  --game-revision 7a54e52e34dd0c29504907ca7da9c4c45a5a1835
```

The shown game SHA identifies this slice's parent, for an illustrative test export;
a reviewed delivery must supply its actual H1 source revision. The output's parent
must already exist. The output must be fresh, including no dangling symlink.
The bundle layout is:

```text
h1-candidate/
  bundle/
    export-receipt.json
    runtime/
      data/common/sim/distant_policy.json
      data/common/sim/region_population.json
      data/common/items/items.json
```

Only
`bundle/runtime/` is a runtime copy root. Inventory, receipt, identity
sidecars and acceptance evidence are excluded from it. Engine copies are a later,
separate reviewed operation. Each receipt row records source/destination path,
byte count, raw SHA-256 and semantic identity; the receipt also records independent
pins, inventory raw SHA-256 and semantic encoding version.

The exporter captures each source once and validates those exact bytes, including
all inventory/species/biome references, before output mutation. It stages the
entire bundle in a temporary sibling directory on the destination filesystem,
claims the fresh output by exclusive mkdir, verifies the reservation and renames
one complete bundle into it. Runtime bytes are never canonicalized or re-rendered.
Competing exporters refuse at the claim. There is no output merge/replace mode.
Readers must require the complete `bundle/`, which appears in one directory rename;
an empty outer reservation is not a successful export. This stdlib transaction
uses a reserved outer directory to provide portable exclusive publication.

On publication failure, rollback removes only the same owned, still-empty outer
directory by device/inode check and rmdir. Foreign files, replaced directories
and existing outputs are preserved. Staging is cleaned independently. A concurrent
writer who modifies the reservation can leave a refused outer directory for human
inspection, without a successful receipt. As with the rest of these filesystem
tools, arbitrary adversarial filesystem mutation is outside the cooperative
exclusive-reservation contract; rollback never recursively deletes the output.

| Input/refusal | Result |
|---|---|
| Policy key `grove-strider` instead of `grovestrider` | Unknown species; no fallback for a rejected present document |
| `resume_cap_ticks: true` or population `count: true` | Integer refusal |
| Unknown biome or plant/item population species | Reference refusal before publication |
| Partial valid policy fixture copied into shipping path | Refused: the shipping allowlist must name every pinned creature |
| Unauthored (empty) shipping policy | Refused: the shipping policy must be authored |
| Shipping policy without `population` | Missing-key refusal (the engine would refuse the preset) |
| Existing output directory/file/symlink | Refusal; existing bytes unchanged |
| Item names `costarring` and `liquid` (H2) | Both FNV32 1582148253; the H2 validator/export extension refuses this collision |

## Shipping policy (#31)

The owner ruled on 2026-12-18 to ship the authored distant-simulation policy now.
The game supplies the rates, the activation data and the region populator rules.
Delivering the policy appends `:distant-v1:<identity>` to the preset content hash,
so it changes world content identity; that change is accepted. The identity value
itself comes from the engine (canonical document, creature manifest and population
block) and is recorded by the first native run.

All values below are **first-pass and tunable**. They were set from the engine
full-AI references (hunger 0.02/s, about 667 ppm per tick; lifespan 108,000 ticks)
and the coarse kernel contract in the engine `docs/creature-entities.md`:

- Each due owner steps once per window `tick >> cadence_shift`. Counts in
  cadences are coarse steps, not ticks. An owner that steps every tick ages at the
  full-AI rate; a reduced owner lives longer in wall-clock time.
- Coarse pressures only grow, so need rates are small (8..16 ppm per cadence).
- Coarse travel is whole metres per cadence. Active regions step every tick, so
  1 m per step at 30 ticks/s is 30 m/s. No species moves more than 2 m per cadence.
- Full simulation runs within `promote_distance_m` of an anchor, plus 64 m of
  hysteresis.
- The coarse kernel never mates predators, so predators author
  `reproduce_cadences` 0 (disabled).

| Creatures | Need ppm | Travel m | Promote m | Lifespan cadences | Reproduce cadences |
|---|---|---|---|---|---|
| `ashen_corvid`, `dusk_heron` | 12 | 2 | 320 | 108000 | 18000 |
| `glimmer_finch` | 16 | 2 | 192 | 72000 | 9000 |
| `ember_skink`, `lumen_moth` | 16 | 1 | 192 | 72000 | 9000 |
| `grovestrider`, `tide_grazer` | 10 | 1 | 512 | 108000 | 18000 |
| `gloomstalker`, `mire_lurker`, `ridgeback_stalker` | 8 | 1 | 512 | 162000 | 0 |

| Plant | `max_cadence_shift` | `resume_cap_ticks` |
|---|---|---|
| `annual` (engine lifespan 1000 ticks) | 3 | 900 |
| `perennial` (engine lifespan 3000 ticks) | 5 | 2700 |

The resume caps are 90% of each engine plant lifespan. Population caps stay at the
engine compiled defaults (16,384 each). `tests/test_simulation.py` pins every value,
so a retune is a reviewed test change.

Engine state checked against devel on 2026-12-18:

- **Activation.** `sim.active_regions` is already on by default in the engine, so
  the game ships no activation override. Region activation, Active versus Coarse
  stepping and the five distance tiers follow the engine `docs/active-regions.md`
  and `docs/distant-world.md` contracts.
- **Region populator.** `content/sim/region_population.json` is validated and
  exported, but nothing in the engine consumes it yet. The `RegionPopulator`,
  promotion and demotion are engine issue #137 slice D, which is not built.
  Runtime consumption, packaged population, restart and Frozen behaviour stay
  `BLOCKED` on that slice and then `NEEDS-NATIVE-RUN`.
- **Inventory.** The pin now matches engine devel: plants are `annual` and
  `perennial`, and biomes resolve against `data/common/atlas_biomes.json`, the
  table that shipping presets name. That table adds badlands, highlands, woodland
  and strand. No engine creature declares those biomes yet, so no population rule
  uses them. The game's own crop species (wheat, maize and others) ship through the
  foliage pack and are not in the engine inventory, so the policy has no rates for
  them until the inventory admits pack species.

## CI coverage and later runtime checks

The unchanged `.github/workflows/ci.yml` discovers `test_simulation.py` and
`test_simulation_export.py` using stdlib unittest on Linux and Windows. Dynamic
`SCHEMAS` discovery registers both validators. The shared content dispatcher parses
the captured bytes once and supplies `ctx.raw` for encoding/limit validation;
no family-specific registration list is introduced. Public-tree/content checks
remain required. This task permits local stdlib unittest with a clone-local TMPDIR,
removed afterwards; no engine/native/Blender/GPU or network execution is needed.

| Q25 Game policy / population requirement | Authoring coverage | Subsequent engine proof |
|---|---|---|
| Exact policy shape, duplicate/missing/unknown keys, future schema | Dedicated fixtures and all root/block key tests | Strict candidate parse/admission, previous policy unchanged |
| Absent versus malformed file | Candidate loader absence/read/nonregular/oversize/malformed tests | Enabled world open refuses rejected present file; flag-off consumers inert |
| Every numeric boundary | Every creature/plant minimum/maximum and adjacent refusal; population count/attempt endpoints | Matching strict engine fields/constants |
| Booleans/decimals/exponents, UTF-8/LF/BOM/final-LF/byte cap | Parsed-type and token tests; exact byte cap and oversize; dynamic content path | Engine strict loader encoding/resource parity |
| Unknown species/full-inventory collisions | All pinned names/IDs; collision after zero remap outside overrides; unresolved references | Strict resolved engine registry before session adoption |
| Deterministic rule/RNG order | Sorted unique IDs required, order preserved, shuffled order refused | Region-key order, ascending attempts, supplied region RNG mapping/rejection order and public vectors: **UNQUALIFIED** |
| Biome refusal | Nonempty unique pinned biome names; unknown/duplicate/invalid refusal | Authoritative biome/terrain/water/density query validation |
| Attempt/staging caps | count..128 attempts, 32 rules, per-rule 1..8 and total 64, exact/over limits | Bounded attempts and validated staging; reserve/prevalidate before commit |
| No callback before required terrain available | No runtime callback implemented; no fake terrain/store evidence | DS residency gating test; unavailable terrain must not mean successful empty population: **UNQUALIFIED** |
| Export exact bytes, one capture, references, fresh output, unchanged refusal, qualified rollback | Dedicated transaction tests, source mutation after capture, injected stage/publish failures and races | Review exact engine copies at named revision |
| Existing preset/species identity vectors and zero-remap collision | Existing preset suite unchanged; species byte-loop/golden/collision tests | Cross-language species/ARL5 vectors; item vectors remain H2 |

DS's later G2 consumer must run on the first eligible Active tick of an unpopulated
region, after required residency; process region keys, rule IDs and attempts in
order using the supplied RNG; sample inside the owning 512 m region; and stage
validated commands. Only successful callback and capacity/admission validation
may commit entities and allocate persistent IDs in staged order. Callback failure
must consume no IDs, discard staging, leave `populated` clear and latch the fault.
Repeated public `SpawnGroundObject` calls cannot implement this rollback seam.
Once-only population across restart/thaw and persistent evolution references need
real engine host/store tests, not an authoring simulator.

Enabled adoption retires only legacy wildlife and duplicate entities; trees,
rocks, bushes and their shared dressing RNG sequence remain intact. Local host
and headless server need common authoritative composition, including drinking
spots and every evolution-relevant reference. Default-off hashes, save trees,
artifacts and net/LREC1 bytes must remain unchanged. Shared integer activation
configuration and ARL5 integration remain DS prerequisites; no new ignored terrain
keys or float-backed u64 settings are authored here.

## Binding Q&A coverage and deviations

| Q&A | Slice 2 handling |
|---|---|
| Q1 | Authoring, source integration and native milestones separated; runtime unqualified |
| Q2 | Explicit authorized order change: acceptance harness parent; distant scenes deferred; independent exporter and portable reserved-output bundle transaction |
| Q3 | Exact two H1 mappings/schemas; author provenance excluded from runtime |
| Q4 | Exact policy root/block fields, domains, candidate-only parsing |
| Q5 | Superseded by the #31 ruling: the authored shipping policy is delivered; contract examples stay in fixtures |
| Q6 | Author-side absence/error/refusal tests; runtime admission/flag-off behavior remains DS work |
| Q7 | Full ds-fields engine pin, paths/hashes/expected IDs and biome pin; strict resolution and explicit source verification |
| Q8 | Dedicated exact engine species hash, UTF-8/NUL checks, required/zero-remap vectors; preset helper unchanged |
| Q9 | New bounded, sorted creature-only rules and starter population |
| Q10 | Author request/attempt/staging caps; residency, RNG and transaction acceptance documented as unqualified DS work |
| Q11 | Wildlife-only retirement/common-host composition/persistent references recorded for adoption; no engine files edited |
| Q12 | Dynamic SCHEMAS, strict shared byte loader, named limits and encoding; items deferred to slice 3 |
| Q13–Q20 | H2 catalogue/drop/seed persistence/ageing/presentation outside this slice; no H2 consumer or runtime claim |
| Q21 | Versioned canonical authoring checksums in transport receipt; ARL5 and complete species/fallback identity remain DS-owned |
| Q22 | Shared activation loader/host settings deferred to engine slice; no systems.json or preset changes |
| Q23 | Exact captured export, references, independent pins and receipts; documented refusals/qualified rollback |
| Q24 | Authoring may precede S8; nonempty policy and durable creature population require real adoption |
| Q25 | Every Game policy/population row above mapped to author tests or explicit subsequent runtime proof; export/species identity suites added |
| Q26 | Python author checks only; native/GPU acceptance stays NEEDS-NATIVE-RUN |

The independent exporter and its outer reservation/bundle layout replace the
unavailable distant-scene transaction under the declared order change. Population RNG
vectors and terrain callback tests are not invented: no engine contract/consumer
exists in this author slice, so those Q25 clauses remain adoption gates. No other
schema/identity/limit deviation is intended.
