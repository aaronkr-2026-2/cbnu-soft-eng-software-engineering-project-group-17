# Walch et al. (2019) dataset: source, licence and how Sheepcounter uses it

The sleep-stage model that reads imported nights was trained and tested on this dataset
(decision: [ADR 005](../architecture/adr/005-real-training-data.md)). The data itself is
**not** in this repository (2.2 GB); this page says where it comes from, how to get it and
how the numbers in the README were produced.

## Source and licence

| | |
|---|---|
| Title | Motion and heart rate from a wrist-worn wearable and labeled sleep from polysomnography |
| Version | 1.0.0 (PhysioNet, published 2019-10-08) |
| Link | https://doi.org/10.13026/hmhs-py35 (opens https://physionet.org/content/sleep-accel/1.0.0/) |
| Licence | Open Data Commons Attribution License v1.0 (ODC-By 1.0): free to use, attribution required |
| Content | 31 adults, one night each in a sleep lab, wearing an Apple Watch; the sleep stages were scored by technicians from polysomnography |
| Size | 550 MB ZIP, 2.2 GB unpacked |

**Citation (dataset):** Walch, O. (2019). Motion and heart rate from a wrist-worn wearable and
labeled sleep from polysomnography (version 1.0.0). PhysioNet. RRID:SCR_007345.
https://doi.org/10.13026/hmhs-py35

**Citation (original study):** Walch, O., Huang, Y., Forger, D., & Goldstein, C. (2019). Sleep
stage prediction with raw acceleration and photoplethysmography heart rate data derived from a
consumer wearable device. *Sleep*. https://doi.org/10.1093/sleep/zsz180

The same attribution is stored next to the model in
`backend/app/model_files/stage_model_real.json` and listed in the README's third-party table.

## What is in the download

Per subject, all times in seconds since the start of the polysomnography:

| File | Columns | Rate |
|---|---|---|
| `heart_rate/<id>_heartrate.txt` | `t,bpm` | about one value every 5 s |
| `motion/<id>_acceleration.txt` | `t x y z` (in g) | 10–60 values per second |
| `labels/<id>_labeled_sleep.txt` | `t stage` | one label per 30-s epoch |

## How to reproduce the model

1. Download the ZIP from the PhysioNet page and unpack it **outside the repository**, or into
   the repository's root `data/` folder, which `.gitignore` keeps out of git.
2. Convert it to the app's CSV format (one file per person, plus a `stage_true` column):

   ```bash
   python scripts/prepare_walch.py <unpacked folder with heart_rate/, motion/, labels/> data/walch_csv
   ```

3. Train and evaluate:

   ```bash
   python scripts/train_real_model.py data/walch_csv
   ```

   This writes `backend/app/model_files/stage_model_real.joblib` (the model the app loads) and
   `stage_model_real.json` (its metrics). The model was saved with scikit-learn 1.9.1, which is
   why that version is pinned.

## How the conversion works

The rules are in `backend/app/services/walch.py`; the converted nights go through the app's own
parser (`parse_csv`), exactly like a user's file.

- **Stages:** polysomnography codes become the app's four classes: 0 → wake, 1 and 2 → light,
  3 and 4 → deep (4 is the old "N4"), 5 → REM. Unscored epochs (−1) are dropped. Two 30-s labels
  make one minute: *wake* if either half is wake, otherwise the first scored half.
- **Heart rate:** the mean bpm per minute; minutes with no reading stay empty and the parser
  decides what to do with the gap.
- **Movement index (0–100):** per minute, the standard deviation of the acceleration magnitude,
  minus a noise floor of 0.002 g, times 500, clipped to 0–100. The standard deviation is used
  rather than the mean because the mean is shifted by each watch's calibration offset. The two
  constants were chosen by looking at the data: a still wrist during sleep shows about
  0.0015–0.002 g (→ 0), typical awake minutes 0.01–0.05 g (→ 4–24), vigorous movement about
  0.2 g (→ 99). A user's own file must compute `movement` the same way for the model to read it
  correctly.

## Results

Two of the 31 people were left out because the parser rejected their files (a heart-rate gap
longer than 3 minutes). Evaluation: 5-fold cross-validation **grouped by person**, so every
number below is measured on people the model did not see in training. 29 people, 12,455 scored
minutes. Features (`backend/app/services/features.py`): heart rate minus the night's median,
how much the heart rate varies over 5 and 15 minutes, mean movement over 5 and 15 minutes,
and the position in the night.

| Model | Accuracy | Cohen's κ |
|---|---|---|
| **RandomForest trained on these nights** (used for imports) | **59.3%** | **0.39** |
| Always answer "light sleep" | 54.9% | 0.00 |
| The app's hand-written rules | 49.4% | 0.17 |
| Earlier model trained on simulated nights only | 31.7% | 0.08 |

Recall by stage for the real model: wake 53%, light 59%, deep 58%, REM 65%.

The last row is why this dataset was added: the simulator-trained model reported 0.90 accuracy
on simulated data, but on real minutes it is barely better than chance.

## Why demo nights still use the simulator model

The simulator's movement signal does not look like a real watch's: the real model reads about
35% of simulated minutes as wake. Until the simulator is recalibrated against this dataset,
demo nights are staged by the simulator-trained model, and they show the pipeline, not real
accuracy (see `backend/app/services/staging.py`).

## Limitations

- 29 healthy adults, one night each, one watch model (Apple Watch). There is no evidence yet
  about other devices, older people or people with sleep disorders.
- The dataset has no HRV column (beat-to-beat heart-rate variability), so the model uses heart
  rate and movement only.
- 59% (κ 0.39) is a modest result; it is the honest number for this kind of wrist data and is
  stated as such in the README and in the app.
