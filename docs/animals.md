# The chicken

Quaternius's animated animals include no chicken, so `scripts/animals/` builds one in Blender:

```bash
blender -b --factory-startup --python scripts/animals/build_chicken.py -- \
    --dst assets/source/animasim/glb/Chicken.glb
uv run animasim convert chicken
bash platforms/isaacsim/run.sh convert chicken   # the USD (NVIDIA GPU)
bash platforms/carla/prep.sh chicken             # the CARLA FBX
```

`chicken_clips.py` holds the clips, and `pose.py` the posing and inverse kinematics they use.

A white laying hen, 42 cm tall to the top of its comb and 2 kg, with 22 bones and 12 clips: Attack,
Death, Eating, Flap, Idle, Idle_2, Jump, Preen, Run, Scratch, Sit and Walk. Each wing has separate
flight feathers over three bones, which fan as it opens to a span of about 70 cm, set by eye.

| Quantity | Value | Source |
|---|---|---|
| Walk | 0.49 m/s, stride 0.36 m, feet down 71% of it | Rose et al. 2016 |
| Foot angles in the walk | metatarsus 48° back at touchdown to 18° forward at toe-off | Grossi et al. 2014 |
| Run | 1.75 m/s, stride 0.64 m, feet down 48% of it | stride: Rose et al. 2016, extrapolated past its 0.83 m/s; feet down: set under its 53% so both leave the ground |
| Walk to run | at 0.98 m/s, a Froude number of 0.44 | Hancock et al. 2007: 0.4 to 0.6 in a tinamou, whose slow runs keep a foot down; this one does not |
| Head bob | head still in the world for 60% of each step | estimate; no figure for chickens found |
| Flap | 7.5 Hz over 120° | estimate for a standing hen, four frames a beat; hens descending beat at 9.9 Hz over 141° (León et al. 2021) |
| Jump | body rises 0.20 m, falling at 7.3 m/s² | estimate: the beating wings carry a quarter of the weight |
| Impact threshold | 3.6 J | Toscano et al. 2018: breaks the keel of half of hens at 44 to 48 weeks, near their most fragile, by a model fitted to drop tests on carcasses |

The other clips are posed by eye. No crush limit for hens was found, so theirs is the rat's, scaled
to their mass.

## Citations

- Grossi B et al. 2014. Walking like dinosaurs: chickens with artificial tails provide clues about
  non-avian theropod locomotion. https://pmc.ncbi.nlm.nih.gov/articles/PMC3915051/
- Hancock JA et al. 2007. Whole-body mechanics and kinematics of terrestrial locomotion in the
  Elegant-crested Tinamou *Eudromia elegans*. https://doi.org/10.1111/j.1474-919x.2007.00688.x
- León et al. 2021. Domestic egg-laying hens, *Gallus gallus domesticus*, do not modulate
  flapping flight performance in response to wing condition. https://pmc.ncbi.nlm.nih.gov/articles/PMC8316787/
- Rose KA et al. 2016. Ontogeny of sex differences in the energetics and kinematics of terrestrial
  locomotion in leghorn chickens (*Gallus gallus domesticus*). https://pmc.ncbi.nlm.nih.gov/articles/PMC4828670/
- Toscano MJ et al. 2018. Modeling collisions in laying hens as a tool to identify causative factors
  for keel bone fractures and means to reduce their occurrence and severity. https://doi.org/10.1371/journal.pone.0200025
