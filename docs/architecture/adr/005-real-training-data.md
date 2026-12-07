# ADR 005 — Train the sleep-stage model on real recordings (Walch et al. 2019)

- **Status:** accepted (amends ADR 003)
- **Date:** 2026-12-07
- **Deciders:** Charlie (solo project)

## Context

ADR 002 and ADR 003 accepted that the staging model was trained and evaluated on the project's
own simulator, and named this the largest limitation: its 0.90 accuracy measured how well the
model learned the generator. ADR 002 ruled out EEG-only polysomnography datasets because they
lack wrist signals. The Walch et al. (2019) dataset does not have that problem: it pairs Apple
Watch heart rate and acceleration with sleep-lab staging, for 31 adults, under an open licence.

## Decision

1. Convert the dataset into the app's own CSV format (`services/walch.py`,
   `scripts/prepare_walch.py`) and read it through the app's own parser, so the model sees
   data exactly as a user's import would arrive.
2. Train a RandomForest with the same settings as before on **heart rate and movement only**
   (the watch did not record HRV), evaluate it with 5-fold cross-validation grouped by person,
   and report it next to three baselines (`services/real_training.py`).
3. Commit the trained model (3.8 MB) and its metrics to `backend/app/model_files/`; keep the
   raw data out of git. Pin `scikit-learn` to the version it was saved with.
4. Use it for imported nights. Keep the simulator-trained model for demo nights.

## Consequences

**Good**

- The reported number is now a measurement on real people the model has not seen:
  accuracy 59%, κ 0.39 (29 people, 12,455 minutes) — see `docs/data/walch.md`.
- The comparison proves the old concern was justified: the simulator-trained model reaches
  κ 0.08 on the same real minutes.
- Files with heart rate and movement but no HRV now get the model instead of the rules.

**Bad**

- 59% looks worse than 90%. It is the honest number, and in the range published for this
  kind of data; the README and the interface say so.
- Two models exist, chosen by where a night came from. That is one more thing to explain, and
  the demo still runs on the simulator's model because the simulator's movement signal is
  unrealistic (the real model reads 35% of simulated minutes as wake).
- 29 healthy adults, one watch model: no evidence about other devices, older people, or
  people with sleep disorders.
- The movement index of a user's file must be computed the same way (documented in the
  README) for the model to read it correctly; most exports today have no movement column at all.

## Revisit when

The simulator is recalibrated against these data (then the demo can use the real model too),
or a second labelled dataset with other devices becomes available (DREAMT, multi-night Apple
Watch + Dreem 2) to test whether the model transfers.
