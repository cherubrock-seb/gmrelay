# GMRelay 1.6.0 — Gaussian pair GPU TF

GMRelay 1.6.0 adds native `GMTF` assignments and schema-v2 result matching.

## New requests

    python3 gmrelay.py --request tf --range 15317251 16000000 \
      --tf-from-bits 40 --tf-to-bits 52 --target-family BOTH --count 4

    python3 gmrelay.py --campaign tf --range 15317251 16000000 \
      --tf-from-bits 40 --tf-to-bits 52 --target-family BOTH --loop

The generated line is:

    GMTF=p,40,52,BOTH,4194304,65536

Result reconciliation now compares exponent, target family, bit interval, raw
chunk span and sieve bound before a JSON is attached to an assignment.

Existing P-1, ECM, mixed, PRP and Proth campaigns remain compatible.
