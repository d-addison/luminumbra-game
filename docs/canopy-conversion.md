# Tree Small 02 canopy conversion

This page describes the Tree Small 02 runtime pack: what it contains, how it is
converted, how its leaf geometry was fitted, and how its resource figures are
derived and checked. The conversion steps themselves are in
[`assets/tree-small-02/CONVERSION.md`](../assets/tree-small-02/CONVERSION.md),
which this page links rather than repeats.

## What ships

- Pack: Tree Small 02 runtime, release tag `tree-small-02-runtime-v1.0.0`.
- Archive: `tree-small-02-runtime-v1.0.0.tar.gz`, sha256
  `d443c9873a6e0f1e00927a2550b6bdb9240f76c3d8508b96fde4685f7989c20d`.
- Contents: 9 `.lmesh` meshes (branches, leaves and trunk, each at LOD 0, 1 and 2),
  9 `.ltex` textures (albedo, ARM and normal maps for branch, leaves and trunk),
  plus `CONVERSION.md`, `LICENSE.txt`, `conversion-receipt.json` and
  `source-manifest.json`. The runtime manifest lists 22 archive members in total.
- Attribution: Tree Small 02 by Rico Cilliers, Poly Haven, CC0. The license text
  ships in the pack as `LICENSE.txt`.

## Conversion pipeline

The pipeline has three stages. The full procedure, including the native fitter
build, is in `assets/tree-small-02/CONVERSION.md`.

1. Verify the source release (`tree-small-02-source-v1.0.0`) before conversion.
2. Convert with `tools/convert_tree_small_02.py`, which calls the engine's
   asset processor and the leaf-card fitter (`tools/fit_leaf_cards.cpp`) and writes
   `conversion-receipt.json`.
3. Package with `tools/package_tree_small_02.py`, which writes the archive and
   the manifest.

## Leaf-card fitting

- The source has 30,250 disconnected curved leaf surfaces. Each surface is kept
  as a UV-aligned textured card. No leaves are removed.
- Every mesh LOD keeps the same 60,500 leaf triangles, with 121,000 vertices per
  leaf LOD file.
- The largest residual, the maximum relative fit error, is 15.414% of an individual
  leaf's bounding-box diagonal. The fitter refuses any residual above 20%.
- LOD policy: LOD 1 and LOD 2 of the leaves copy the LOD 0 cards. Branch and trunk
  LODs are separately simplified meshes.

## Rejected geometry

- Whole-tree positional simplification was rejected because it collapsed canopy
  area. See `assets/tree-small-02/CONVERSION.md`.
- Lower-canopy simplification candidates are mentioned only as a historical
  assertion in the text of issue #3. No candidate mesh, log or other artifact
  was retained in this repository or in the pack, so they cannot be re-checked.

## Materials

The material rules are specified in
[`assets/tree-small-02/CONVERSION.md`](../assets/tree-small-02/CONVERSION.md),
which this page links rather than repeats.

- Material maps: 512-square textures with ten mips for each of branch, leaves and
  trunk. Albedo is sRGB; normal maps are linear OpenGL; ambient-occlusion,
  roughness and metallic maps are linear.
- Leaf opacity comes from the source alpha PNG and uses a 0.5 cutout threshold.
- Mip rules: color mips filter in linear light, normal mips are renormalized, and
  opacity mips preserve texture-space cutout coverage.

## Conversion outputs

The 18 conversion outputs listed in `conversion-receipt.json`, with the size and
sha256 of each file. These rows are outside the generated accounting block.

| Output | Bytes | sha256 |
| --- | ---: | --- |
| `data/models/trees/tree_small_02_branches.lmesh` | 1574460 | `a75313ee29bcaebb55d2c2f41f2cffc4c40d168eb14bc2f58003b5b34ed17534` |
| `data/models/trees/tree_small_02_branches.lod1.lmesh` | 994764 | `2f3708b7420fa7b92bf6ad701cedd31642abe235bbb8dfda701fbc71b87e2bf8` |
| `data/models/trees/tree_small_02_branches.lod2.lmesh` | 548060 | `1d9d7c400e95c70c86cc4b1738416d589da49cfc22faf937226b34e534599f34` |
| `data/models/trees/tree_small_02_leaves.lmesh` | 4598028 | `3581c046b685027e4cdf1125cba35bccbcdb3e6d9caf96bf5b64c51024a5aa4e` |
| `data/models/trees/tree_small_02_leaves.lod1.lmesh` | 4598028 | `3581c046b685027e4cdf1125cba35bccbcdb3e6d9caf96bf5b64c51024a5aa4e` |
| `data/models/trees/tree_small_02_leaves.lod2.lmesh` | 4598028 | `3581c046b685027e4cdf1125cba35bccbcdb3e6d9caf96bf5b64c51024a5aa4e` |
| `data/models/trees/tree_small_02_trunk.lmesh` | 317612 | `de9e2226f83e00d315e1b00fac20d6312ee4d637b1a0d7aaad8877c6a4d960b9` |
| `data/models/trees/tree_small_02_trunk.lod1.lmesh` | 92632 | `5b1a8c02ef1b464822020825d211d52c17b726d49305d1e8529d5dddd239e395` |
| `data/models/trees/tree_small_02_trunk.lod2.lmesh` | 40292 | `dac80d04502da379689c332525e531fdda6cb0962da5c6c5605c5361f4fbe567` |
| `data/textures/models/tree_branch_albedo_512.ltex` | 1398117 | `1193631ba5cac2d5ed589d54181bb0d451c9957d334a138b7bcab534e3c7b7f9` |
| `data/textures/models/tree_branch_arm_512.ltex` | 1398117 | `870a76a98d215b033ba54151f498539d25740edebdcef8a13973b8acd582870d` |
| `data/textures/models/tree_branch_normal_512.ltex` | 1398117 | `2ecfee044ef739a903e0ce4317114ac01e1ddec7dfc92c5dfd46589fe977e54f` |
| `data/textures/models/tree_leaves_albedo_512.ltex` | 1398117 | `12af70783d2d79e1f83151ed4819cce4f5ac3980f2bce37dacb793c7ecea164d` |
| `data/textures/models/tree_leaves_arm_512.ltex` | 1398117 | `4e99735963cdc9cb3aa9ccb31e7550ced3465c8188937495c0d8395110817e75` |
| `data/textures/models/tree_leaves_normal_512.ltex` | 1398117 | `772127f91359c94d88b855a146a5fb816c279f03984fa8bfb3370b8b2b87fb94` |
| `data/textures/models/tree_trunk_albedo_512.ltex` | 1398117 | `559d42d4364d4dd73dd5174688e81c736de3fe11bf9771c40fb47ceb0a676ca5` |
| `data/textures/models/tree_trunk_arm_512.ltex` | 1398117 | `d9f3d3f4b31adaf1234e2c10fce2483f6604b4c77b22f8b52b215d278f590038` |
| `data/textures/models/tree_trunk_normal_512.ltex` | 1398117 | `e2e0ae26a9bb3481bd9ea45c029d1f0272c6dfcf69d47485b728d492ebe0c4bb` |

## Resource accounting

The figures below are derived from `conversion-receipt.json` by
`tools/check_tree_small_02_receipts.py`. Every value is labelled `estimated` in
the accounting record. The table lists file sizes per mesh LOD.

- Mesh file size is `28 + 32 * vertices + 12 * triangles` bytes for each `.lmesh`.
- Texture file size is 17 header bytes plus a 1,398,100-byte mip-chain payload
  (ten mips of 512-square RGBA8). Each `.ltex` is 1,398,117 bytes, and the nine
  textures total 12,583,053 bytes (12,582,900 bytes of payload).
- Totals: 30,250 leaf surfaces; 60,500 leaf triangles at every LOD.

Exclusions. These are file and payload sizes only. They make no claim about GPU
allocation: texture-array padding, driver overhead and separate LOD buffers are
not modelled. Measured VRAM is a native item. Engine-side estimates for
static-model textures, impostor textures and forest resources are in the engine's
`docs/v0.3-acceptance.md` and are not duplicated here.

The engine's impostor atlas is a derived bake. The engine produces it at run time
from the pack's meshes and textures. It is not shipped content in this pack, is
not listed in the runtime manifest, and is not part of any figure above.

Measured VRAM status: NEEDS-NATIVE-RUN. The native method is:

1. Query driver memory use (NVML or NVAPI) on the qualified RTX 5070 Ti before and
   after loading the pack.
2. Record GL allocation accounting for the same load: `glGetTextureLevelParameter`
   for texture levels and buffer sizes for mesh buffers.

Each result is added to the accounting record as a `measured` entry carrying an
`evidence_sha256` that identifies the captured evidence. Until that run is
recorded, the `measured` list is empty and no GPU figure is claimed.

<!-- accounting:begin -->
| Part | LOD | Vertices | Triangles | File bytes |
| --- | ---: | ---: | ---: | ---: |
| branches | 0 | 31951 | 46000 | 1574460 |
| branches | 1 | 20773 | 27500 | 994764 |
| branches | 2 | 12251 | 13000 | 548060 |
| leaves | 0 | 121000 | 60500 | 4598028 |
| leaves | 1 | 121000 | 60500 | 4598028 |
| leaves | 2 | 121000 | 60500 | 4598028 |
| trunk | 0 | 6176 | 9996 | 317612 |
| trunk | 1 | 1920 | 2597 | 92632 |
| trunk | 2 | 884 | 998 | 40292 |
<!-- accounting:end -->

## Reproducing the figures

The receipt pins the inputs needed to reproduce the conversion:

- Engine revision: `f18098d72077a4682dae1df96915a4d0c95b6889`.
- Converter script: sha256 `4fc92b290d9808e62b46982824a10c85bff67b6a2946a04f7ede52ac4b83721f`,
  7,797 bytes.
- Leaf fitter source: sha256 `efd89d3bd03140912a2e20500887f23f0585959c1d598265ed3c329d1a4400aa`.
- Asset processor: sha256 `4f592137703dcd11cbbd609bbdecb4b86d2bcc1e1f628305907eed219f89c479`.

Float output can vary between toolchains. The archive hash is therefore the
identity of the pack; a rebuild that differs only in float bits is a different
pack and must be published under a new version.

Verify the figures with the checker, run from the repository root:

```sh
python3 -I tools/check_tree_small_02_receipts.py --receipt PATH/conversion-receipt.json --full
python3 -I tools/check_tree_small_02_receipts.py --receipt tests/fixtures/tree-small-02-receipt-counts.json --check-doc docs/canopy-conversion.md
python3 -I tools/check_tree_small_02_receipts.py --receipt tests/fixtures/tree-small-02-receipt-counts.json --check-json docs/evidence/tree-small-02-resource-accounting.json
python3 -I tools/check_tree_small_02_receipts.py --receipt tests/fixtures/tree-small-02-receipt-counts.json --emit-doc-table
```

`PATH/conversion-receipt.json` is the receipt inside an extracted pack. An untrimmed
receipt is always checked against its manifest entry (size and sha256); `--full`
is accepted as a no-op alias. The fixture is a
trimmed receipt that carries the same counts and sizes, so the committed
accounting record and this table are checked against it.

## Canopy v1 qualification

Trees that replace the default tree pack now follow the engine's
`luminumbra.canopy.v1` contract, described in the engine's
`docs/parts-library.md` under "Canopy qualification". A canopy document binds
one species, pinned by the SHA-256 of its exact bytes, to trunk, branches and
leaves meshes at levels 0 to 2 and one impostor quad at level 3. The engine
(`Canopy::CheckLevels`) refuses a binding unless:

- the full tree, summed over the three roles, has at most 12,000, 6,000 and
  2,000 triangles at levels 0, 1 and 2, and exactly 2 at level 3;
- triangle counts never increase and deviation never decreases from one level
  to the next;
- each level's deviation, plus the wind bound at level 3, projects to at most
  two pixels at its switch distance (1080 rows, 60° vertical field of view);
- the level-0 impostor bake matches every supplied reference silhouette in
  `views.alpha` at an IoU of 0.90 or higher.

The engine's forest gate holds a pinned stand of 16,000 trees to at most
60 million triangles and 24 draws per frame.

### Tree Small 02 v1.0.0 against the caps

`tools/canopy_v1_budget.py` sums each level's role meshes from the runtime
manifest. The block below is generated by the tool and checked by the unit
tests. Every count is deterministic; nothing in it is a timing or a GPU
measurement. The "16,000 trees at this level" column is the stand's triangle
load if every tree drew that level.

<!-- canopy-v1:begin -->
| Level | Trunk | Branches | Leaves | Full tree | Cap | Over cap | 16,000 trees at this level |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 9996 | 46000 | 60500 | 116496 | 12000 | 9.7x | 1863936000 |
| 1 | 2597 | 27500 | 60500 | 90597 | 6000 | 15.1x | 1449552000 |
| 2 | 998 | 13000 | 60500 | 74498 | 2000 | 37.2x | 1191968000 |
| 3 (impostor) | | | | 2 | 2 | no | 32000 |

- Qualifies under `luminumbra.canopy.v1`: no.
- Forest gate: 16000 trees, at most 60000000 triangles (3750 per tree on average) and 24 draws.
- At its cheapest mesh level (74498 triangles) the gate admits at most 805 mesh trees.
<!-- canopy-v1:end -->

The published pack does not qualify. Its leaves alone (60,500 triangles at every
level, from the 30,250 preserved leaf surfaces) are five times the level-0 cap.
It therefore stays the engine's default tree pack and is not bound through a
canopy document. A qualifying replacement is a new pack version with:

- leaf-preserving role meshes for levels 0 to 2 within the caps, with full-tree
  triangle counts and maximum deviation in metres for each level;
- switch distances, wind strength and a displacement bound that pass the
  two-pixel projection rule;
- `views.alpha` reference silhouettes and their digest;
- a tree rustle recording with its bank event and pinned part sound binding;
- the canopy document and its reviewed SHA-256.

The engine then repeats qualification with those production inputs before
enabling the replacement. Moving the authored canopy profiles into this
repository is tracked by engine issue d-addison/luminumbra#2545.

### Reproducing the canopy v1 counts

The counts are reproducible from the published archive. From the repository
root, with `curl` and Python 3:

```sh
mkdir -p build/canopy-v1
curl -fL -o build/canopy-v1/tree-small-02-runtime-v1.0.0.tar.gz \
  https://github.com/d-addison/luminumbra-game/releases/download/tree-small-02-runtime-v1.0.0/tree-small-02-runtime-v1.0.0.tar.gz
python3 -I tools/canopy_v1_budget.py \
  --archive build/canopy-v1/tree-small-02-runtime-v1.0.0.tar.gz \
  --check-doc docs/canopy-conversion.md --emit-doc-block
```

With `--archive`, the tool checks the archive's size and SHA-256 against the
runtime manifest pin, then each mesh member's size and SHA-256. It reads the
vertex and index counts from every `.lmesh` header without extracting files,
and refuses any count that differs from the manifest. Without `--archive` it
reports the manifest counts.

To confirm that the engine pins the same pack, pass the engine's packs file:

```sh
git -C path/to/luminumbra show origin/devel:config/game-asset-packs.json > build/canopy-v1/packs.json
python3 -I tools/canopy_v1_budget.py --manifest build/canopy-v1/packs.json \
  --pack tree-small-02-runtime --archive build/canopy-v1/tree-small-02-runtime-v1.0.0.tar.gz \
  --check-doc docs/canopy-conversion.md
```

`--require-qualified` makes the tool fail when any level exceeds its cap. Use it
for a replacement pack.

## Policy

- Archive members are hash-pinned in the runtime manifest. Any change to
  `CONVERSION.md`, `LICENSE.txt`, the receipt, the source manifest or an output
  file requires a new pack version and a new archive hash.
- Changes to meshes, leaf thresholds, mip filtering or bake resolution need
  appearance and performance acceptance. Matching hashes do not establish visual
  fidelity.
- A canopy v1 replacement is a new pack version with its own canopy document
  and pin. It must pass `tools/canopy_v1_budget.py --require-qualified` before
  the engine's qualification run.
