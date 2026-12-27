# Experiments

Preregistered main comparison uses January–April training, May validation and calibration, June testing. Choose on validation MAE. Report forward pickup count errors, interval quality, and simulated fleet outcomes separately.

Reference run command: `geomind train --profile full`. Model options frozen before scoring include 120 Poisson LightGBM rounds, 48 leaves, learning rate 0.085, row cap 400,000 per horizon, seed 42 and two CPU threads. The comparison set is previous available 15-minute rate, previous day, previous week, historical zone-time average, Poisson regression and LightGBM. Test results cannot change selection.
