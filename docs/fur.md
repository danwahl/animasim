# Fur scale

Every platform's animals are textured (`src/animasim/shading.py`): each furred material's colour
is multiplied by a detail texture from `assets/generated/textures/` over the texture's mean, so the
coat keeps its colour on average. Most take `fur_detail.png`, fur strands with a mean of 0.5; the
alpaca takes fleece, and the chicken feathers and leg scales (below). Fur covers every hair-covered
material, manes and tails included; eyes, noses, muzzles, hooves, horns, antlers, combs and bare
skin stay plain.

The texture starts from `fur_exemplar.png`, the luminance of TextureCan's "Fur Texture of
Animals" (Fabrics 0037), scaled to a mean of 0.5. Repeated as is, its distinctive strand
clumps line up into a visible grid, so `scripts/tile_blend.py` bakes it into `fur_detail.png`,
four exemplar tiles on a side: a lattice of 256 px cells, each drawing the exemplar at its own
random offset, cross-faded bilinearly with the exemplar's contrast kept (Heitz & Neyret's
tiling and blending, without the histogram transform). The pattern repeats every four tiles.

The exemplar is a photo of a real pelt, so a tile's real size is fixed by its hairs:
tile = hair length / (fraction of a tile one hair spans).

Hairs visible end to end in the texture span 190-380 px of its 1024, measured by eye on a
copy rotated to make the strands vertical, so a typical hair spans **0.25** of a tile (about
±40%) and the longest about **0.39**. A source giving typical (mean) hair length pairs with
0.25; one giving the longest hairs pairs with 0.39.

| Animal | Species | Hair, mm | Kind | Season | Tile, cm | Source | Confidence |
|---|---|---|---|---|---|---|---|
| rat | *Rattus norvegicus* | 25 | longest | ? | 6.4 | Lowe & Wehi 2017, after Brunner & Coman 1974 | secondary |
| fox | *Vulpes vulpes* | 60 | longest dorsal guard | ? | 15 | Arpacık 2021 | abstract, one animal |
| wolf | *Canis lupus* | 56 | longest dorsal guard | ? | 14 | Arpacık 2021 | abstract, one animal |
| husky | Siberian Husky | (56) | proxy: wolf | – | 14 | none: AKC says "medium" | proxy |
| shibainu | Shiba Inu | 38–51 | coat at withers | – | 18 | AKC standard 1997 | breed standard |
| deer | *Capreolus pygargus* (roe proxy) | 20 | mean, back | summer | 8 | Lee et al. 2024 | proxy species |
| stag | *Cervus nippon* (sika, red deer proxy) | ~30 | typical | summer | 12 | ADW, after Feldhamer 1980 | proxy species |
| horse | *Equus caballus* | 12 | mean, neck | summer | 4.8 | Osthaus et al. 2018 | verified |
| donkey | *Equus asinus* | 19 | mean, neck | summer | 7.6 | Osthaus et al. 2018 | verified |
| cow | *Bos taurus* (Friesian) | ~20 | longest, midside | summer | 5.1 | Udo 1978 | verified |
| alpaca | *Vicugna pacos* | 70 | half the 12-month staple (128–149) | – | 140 | Radzik-Rant et al. 2021 | verified |

Coats are summer coats: the texture shows lying strands and cannot render a shaggy winter coat.
Winter lengths for reference: white-tailed deer 66 mm (Bubenik 1996), red deer ~60 mm (Ryder & Kay
1973), horse 47, donkey 30 (Osthaus et al. 2018), cattle ~40 (Udo 1978).

Alpaca fleece is dense crimped wool, not lying strands, so the alpaca takes a second texture,
`fleece_detail.png`, baked the same way from `fleece_exemplar.png`: the luminance of
TextureCan's "Stylized Fur and Hair Texture" (Fabric 0034). Its tufts read as locks, each
spanning about **0.05** of a tile, paired with staple length. Alpacas are shorn once a year, so
the tile uses half the 12-month staple, a fleece midway between shearings.

The chicken takes two textures of its own, on UVs that `scripts/animals/build_chicken.py` gives
its mesh, so that each follows the body: feathers run from head to tail, and along each flight
feather, tail feather and thigh. Engines cap a material's colour over the texture's mean at 1, which would
turn a white hen grey at a mean of 0.5, so both have a mean of 0.8. Their scale is by eye.

- `feather_detail.png`: 3D Textures' [Stylized Feathers 002](https://3dtextures.me/2024/09/03/stylized-feathers-002/),
  its luminance times its ambient occlusion, with the dark lines between feathers softened
  (`scripts/feathers.py`).
- `scale_detail.png`: drawn by `scripts/scales.py`, two rows of broad plates down the front of the
  leg and small scales behind.

The spider is glossy rather than furred, after a black widow's shiny abdomen.

## Per platform

The USD's fur is an MDL material that computes colour × detail / mean itself. MuJoCo and esmini
multiply a material colour by its texture, so their materials carry the coat colour over
the texture's mean (capped at 1) and share the grey texture. CARLA's FBX import cannot multiply the two, so
`platforms/carla/prep.sh` bakes a colour texture per furred material at the same resolution.
SAPIEN's shaders likewise draw a texture in place of the colour, so the URDF carries the coat
colour alone and `animasim.sapien.fur` tints a copy per material in memory after loading.

## Citations

- Arpacık A. 2021. *Pakistan J. Zool.* 53(6): 2247–2254. doi:10.17582/journal.pjz/20200728150743
- Bubenik GA. 1996. *Acta Theriologica* 41(1): 73–82, Table 1.
- Lee S-J et al. 2024. *Animals* 14(2): 185, Table 2. https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10812486/
- Ryder ML, Kay RNB. 1973. *J. Zool.* 170(1): 69–77, quoted at https://www.wildlifeonline.me.uk/animals/article/red-deer-appearance
- Osthaus B et al. 2018. *Equine Vet. J.* 50(3): 339–342, Table 1. https://pmc.ncbi.nlm.nih.gov/articles/PMC5900864/
- Udo HMJ. 1978. *Meded. Landbouwhogeschool Wageningen* 78-6, pp. 63–64. https://edepot.wur.nl/170072
- Radzik-Rant A et al. 2021. *Animals* 11(10): 2939, Tables 1–2. https://pmc.ncbi.nlm.nih.gov/articles/PMC8532777/
- AKC Official Standard of the Shiba Inu (1997); of the Siberian Husky (2021).
- Feldhamer GA. 1980. *Cervus nippon*. *Mammalian Species* 128: 1–7, via Animal Diversity Web.
- Lowe K, Wehi P. 2017. Norway rat study skin, Manaaki Whenua – Landcare Research.
