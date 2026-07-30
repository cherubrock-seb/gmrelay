# GMRelay 1.7.0 — complete Gaussian pair pipeline

GMRelay 1.7.0 understands the GM, GQ and BOTH suffix on every native PrMers
Gaussian work type: TF, P-1, ECM, PRP, Proth and GMCHAIN.

Main changes:

- requests default to BOTH unless another family is selected;
- legacy worktodo lines without a suffix remain GM;
- both `gm_*_result.json` and `gq_*_result.json` are discovered;
- a BOTH assignment remains active after the first family result;
- intermediate GMCHAIN P-1 and ECM no-factor files do not prematurely remove
  the worktodo line;
- bounds, family, curve count, sigma and TF range are checked before attaching
  a result to an assignment.
