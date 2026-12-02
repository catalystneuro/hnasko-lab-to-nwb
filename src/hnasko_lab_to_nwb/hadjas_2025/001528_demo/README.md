# DANDI:001528 notebooks

These notebooks show how to read and analyze [DANDI:001528](https://dandiarchive.org/dandiset/001528/draft), the
fiber photometry recordings of Hadjas et al.,
[Parkinson's disease-vulnerable and -resilient dopamine neurons display opposite responses to excitatory input](https://doi.org/10.1101/2025.06.03.657460)
(bioRxiv preprint, version 1, 2025; Lotfi C. Hadjas, Grace J. Kollman, Lexe Linderhof, Mingxuan Xia, Syon Mansur,
Martine Saint-Pierre, Byung Kook Lim, Edward B. Lee, Francesca Cicchetti, Rajeshwar Awatramani, Nick G. Hollon,
Thomas S. Hnasko).

Each NWB file holds one session of one mouse: the fluorescence of a calcium or dopamine sensor recorded through one
fiber while glutamatergic inputs from the subthalamic nucleus (STN) or the pedunculopontine nucleus (PPN) to the
substantia nigra (SN) are stimulated optogenetically with trains of light pulses. Two cohorts were added for the
revised manuscript and are not in the preprint: mCherry controls for the STN stimulation, and mice in which SNr GABA
neurons are stimulated (SNr input).

## Notebooks

- `read_a_session.ipynb`: opens one session and goes through each data stream (the raw photodetector signal, the
  signals computed from it, dF/F, the stimulation trains) with the metadata that describes it (subject, indicator,
  fiber, LEDs, filters, photodetector, opsin, virus injections), and the ontology terms (HERD) and event annotations
  (HED) stored in the file.
- `dandiset_structure.ipynb`: lists the sessions of the dandiset and tells the cohorts apart from what each file
  holds.
- `trial_aligned_responses.ipynb`: aligns dF/F on the stimulation trains of one session, as the lab's code does, and
  plots every trial, the mean response to each train duration and pulse frequency, and the mean dF/F during the
  train.
- `snr_gaba_neurons.ipynb`: reproduces Figure 2B, C, E and F of the preprint, the responses of SNr GABA neurons to
  STN and PPN stimulation, from the NWB files of all mice of the cohort.

## Cohorts

The cohort of a session is not in its file name. It follows from the subject's genotype, the indicator and recording
site in the fiber photometry table, and the stimulated input in the optogenetic sites table (see
`dandiset_structure.ipynb`).

| Cohort | Genotype | Indicator | Recording site | Stimulated input (mice) |
|---|---|---|---|---|
| SNr GABA neurons | VGLUT2-Cre x VGAT-Flp | GCaMP6f | SNr | STN (7), PPN (8) |
| SNc dopamine neurons | VGLUT2-Cre x DAT-Flp | GCaMP6f | SNc | STN (11), PPN (9) |
| Striatal dopamine release | VGLUT2-Cre | GRABDA2m | DLS or TS | STN (20), PPN (18) |
| Striatal dopamine release, mCherry controls | VGLUT2-Cre | GRABDA2m | DLS or TS | STN, mCherry only (7) |
| Striatal dopamine release, SNr input | VGAT-Cre | GRABDA2m | DLS or TS | SNr GABA neurons (19) |
| Dopamine axon terminals | VGLUT2-Cre x DAT-Flp | GCaMP6f | DLS or TS | STN (17) |
| Vglut2+ dopamine neurons | VGLUT2-Cre x DAT-Flp | GCaMP6f | SNc | STN (9), PPN (10) |
| Anxa1+ dopamine neurons | VGLUT2-PhiC31 x Anxa1-Cre | GCaMP8f | SNc and DLS | STN (8), PPN (10) |

Every mouse has two sessions, one per protocol: varying durations (40 Hz trains of 250 ms, 1 s and 4 s) and varying
frequencies (trains of 250 ms, 1 s and 4 s at 5, 10, 20 and 40 Hz).

## Names

Files are named `sub-<subject>/sub-<subject>_ses-<session>.nwb`, with the session `varying-durations` or
`varying-frequencies`. Anxa1+ mice recorded at both sites have one session per site, with the site at the end:
`ses-varying-durations-DLS` and `ses-varying-durations-SNc`.

Inside a file, `<site>` is the recording site:

| Path in the file | Content |
|---|---|
| `acquisition/raw_signal_<site>` | raw photodetector signal |
| `processing/ophys/demodulated_calcium_signal_<site>`, `demodulated_isosbestic_control_<site>` | the sensor signal and the isosbestic control, demodulated from the raw signal |
| `processing/ophys/downsampled_calcium_signal_<site>`, `downsampled_isosbestic_control_<site>` | the same at 100 Hz |
| `processing/ophys/deltaF_over_F_<site>` | dF/F in percent, at 100 Hz |
| `intervals/optogenetic_epochs_table` | one row per stimulation train, with its HED annotation |
| `general/fiber_photometry` | fiber photometry table: indicator, fiber, LEDs, filters and photodetector of each signal |
| `general/optogenetic_experiment_metadata` | optogenetic sites table: opsin, virus injection and fiber of the stimulated input |
| `general/hed_schema` | HED schema version and definitions |

## Running the notebooks

The notebooks stream the files from the DANDI Archive, so nothing needs to be downloaded first. In a Python 3.12 or
3.13 environment, install the packages with `pip install -r requirements.in` and open the notebooks with Jupyter.

To read files converted locally instead, set `NWB_FOLDER` in the first code cell of a notebook to the folder of the
NWB files. The notebook then opens `<NWB_FOLDER>/sub-<subject>_ses-<session>.nwb`, as the conversion names them.
