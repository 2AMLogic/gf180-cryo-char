# v1 block routing replay

All ten exported files and the uncompressed GDS are byte-identical between base `c584fb1ca2f11abb20080db8181eab091310b79e` and reviewed head `fedf88e0bf73a23294bf063acb0e7ade34c82f2e`. Six of the ten files differ from the committed v1 bundle on both revisions.

I ran `python -m layout.block.build_v1` from clean source archives with the shipped bundle moved aside. Each builder ran both OpenROAD passes from scratch with its configured eight threads. Each pass reported a routed design and wrote an empty router DRC report. Base and head produced identical routed DEFs in pass one (`9c016e5ce25d6a49b0b1c6634341c1b0a0a77eacf2238b1e11b6073c03e86710`) and pass two (`7b0cf31717b3ed5b46c2e84a0c0a98418e0bc8d16c24eb056e23843fb4e8a395`).

The committed-versus-rebuilt GDS comparison with `klt diff --top cryo_char_block` found one differing cell out of 223, the block top. The DEF and LEF move the `RO_READ` entry. The contract also differs, and the changed hashes appear in `pins.json` and `manifest.json`. SPICE, Verilog, Liberty and the LVS request reproduce the shipped bytes.

The two builds used the same OpenROAD `26Q3-1510-g6cb3f2b704` (binary SHA-256 `668caf253e5fa1cabe8dd4b4a642f4ae054377eb06269a0922b37dc4838568a1`), Python 3.12.3, KLayout 0.30.14, gf180mcuD at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, and `PYTHONHASHSEED=0`.

## Per-file SHA-256 values

| File | Committed | Base rebuild | Head rebuild |
| --- | --- | --- | --- |
| `contract.json` | `fc366685a5e3777ba052df831bea92e89b27ba52aca9f91cd081142011ded221` | `93767ef162e392945594b02219a4293a4efc8df52a6c54c519710d97b50ea7b4` | `93767ef162e392945594b02219a4293a4efc8df52a6c54c519710d97b50ea7b4` |
| `cryo_char_block.def` | `84c8f5360c2ad0a9c866603663d94bad0f9137bc2111271a1cb27dc768450c3b` | `86c3f22346d0d5d503c6b6d82310864ca993bc194a33709677a832c21d4f1583` | `86c3f22346d0d5d503c6b6d82310864ca993bc194a33709677a832c21d4f1583` |
| `cryo_char_block.gds.gz` | `4c013e7d2493c8689e06c5e8648036e8e8c3691fec451f057eb921ed1b8dadb0` | `6a59d8d2dc4220930fd01172aea3a753aa7991aaee00ae81332814f2f2f78c06` | `6a59d8d2dc4220930fd01172aea3a753aa7991aaee00ae81332814f2f2f78c06` |
| `cryo_char_block.lef` | `3e640bafbd63d5392d57de29a3ed98bf56f92e31fa2dbefeda4ef2c46e088e9e` | `a2d8448de92592d4b9dfc98e796844a07388cf590c6d1c3b794a67e4f6537e6d` | `a2d8448de92592d4b9dfc98e796844a07388cf590c6d1c3b794a67e4f6537e6d` |
| `cryo_char_block.lib` | `abfd3b7cd729ee4035bcd8eb67cf249f836d91c338484e3cfecdbb74df5e929b` | `abfd3b7cd729ee4035bcd8eb67cf249f836d91c338484e3cfecdbb74df5e929b` | `abfd3b7cd729ee4035bcd8eb67cf249f836d91c338484e3cfecdbb74df5e929b` |
| `cryo_char_block.spice` | `19420861c309b773395730ad9b472ed804f31c8d203abc1c08ba9931a41fb94d` | `19420861c309b773395730ad9b472ed804f31c8d203abc1c08ba9931a41fb94d` | `19420861c309b773395730ad9b472ed804f31c8d203abc1c08ba9931a41fb94d` |
| `cryo_char_block.v` | `36a9d9b8ac7094b8d2448506d53cb56ef846b9b46ee99c7c65b79a34c0ff946b` | `36a9d9b8ac7094b8d2448506d53cb56ef846b9b46ee99c7c65b79a34c0ff946b` | `36a9d9b8ac7094b8d2448506d53cb56ef846b9b46ee99c7c65b79a34c0ff946b` |
| `lvs.req.json` | `ae54b9843e0c6b7919d225ada6a960ee89b6aee0109c05e9e06347eb42e254f7` | `ae54b9843e0c6b7919d225ada6a960ee89b6aee0109c05e9e06347eb42e254f7` | `ae54b9843e0c6b7919d225ada6a960ee89b6aee0109c05e9e06347eb42e254f7` |
| `manifest.json` | `fceb87d1c21ed10b73151a7cf966000092f00f70381dadc2028d1380e67d1b5d` | `d8339846eed78216d1a563a4e3e7cbea2d20e0449582a3d16ed46d4683c213a0` | `d8339846eed78216d1a563a4e3e7cbea2d20e0449582a3d16ed46d4683c213a0` |
| `pins.json` | `40188e0449bf39ecb518d5ff10e51c5cfc218be2ba6b30a8d6a84f374c2844b1` | `81386150c2792de8f61a294a65e7e6412bed5a9c797a69fa93e8f9efc3628522` | `81386150c2792de8f61a294a65e7e6412bed5a9c797a69fa93e8f9efc3628522` |
| `cryo_char_block.gds (uncompressed)` | `f1709825e65f17763143af12c5466fc277c29f416ef2626bbf073dbb9820043a` | `8d0a8f17fcd29502db37eb0d9a9ced5bc84b28c9e753eabf010f9e9089062365` | `8d0a8f17fcd29502db37eb0d9a9ced5bc84b28c9e753eabf010f9e9089062365` |
