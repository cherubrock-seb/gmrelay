# GMRelay

GMRelay is the official lightweight client for the GMNet Gaussian Mersenne search.

Public service:

```text
https://gmnet.gaussianmersenne.workers.dev/
```

PrMers performs the GPU calculations. GMRelay handles the network workflow:

- requests assignments from GMNet;
- adds native Gaussian Mersenne lines to `worktodo.txt`;
- renews active assignment leases;
- detects both `gm_*_result.json` and `gq_*_result.json` files written by PrMers;
- submits results automatically;
- removes completed lines from the local worktodo;
- keeps a selected campaign filled in continuous loop mode.

GMRelay uses only the Python standard library and supports Python 3.9 or newer on Linux, macOS, and Windows.

## Search concept

GMNet coordinates several complementary methods.

1. P-1 searches for factors whose `q-1` is smooth.
2. ECM searches for factors with several independent curves.
3. PRP screens candidates and requires an independent matching run.
4. Deterministic Proth testing proves a positive candidate exactly.

A verified factor stops later work for that exponent. GMNet records completed bounds and avoids generating the same campaign twice.

## Quick start

Place `gmrelay.py` in the PrMers directory and run:

```bash
python3 gmrelay.py --start YOUR_NICKNAME
```

The first start creates a contributor profile and stores the generated API key in the local private configuration file. Later starts use the existing configuration:

```bash
python3 gmrelay.py --loop
```

Run PrMers in another terminal:

```bash
./prmers \
  -worktodo ./worktodo.txt \
  -aevum \
  -d 0 \
  -t 300 \
  -f ./gmnet-results
```

## Deep P-1 Stage 1 screening

The `pm1-stage1` profile is intended for fast screening over large ranges, including prime exponents below the largest listed Gaussian Mersenne prime exponent.

It uses a larger P-1 `B1` and sets `B2` equal to `B1`. PrMers therefore runs Stage 1 and its final GCD, writes a normal JSON result, and skips Stage 2.

Request up to four assignments once:

```bash
python3 gmrelay.py --request p1s1 \
  --range 10000019 15317226 \
  --b1 250000 \
  --count 4
```

Keep the range filled continuously:

```bash
python3 gmrelay.py --campaign pm1-stage1 \
  --range 10000019 15317226 \
  --b1 250000 \
  --loop
```

Equivalent request aliases are `p1s1`, `pm1s1`, `p1-stage1`, and `stage1`.

The generated worktodo line has this form:

```text
GMPMINUS1=p,250000,250000,3,1000000000000,262144
```

## Mixed P-1 Stage 2 plus ECM

The `mixed` profile is a factoring-only chain:

1. P-1 Stage 1;
2. P-1 Stage 2 through the selected `B2`;
3. ECM only when P-1 found no factor;
4. stop after factoring, without PRP or Proth.

Run it continuously:

```bash
python3 gmrelay.py --campaign mixed \
  --range 15317251 16000000 \
  --b1 100000 \
  --b2 2000000 \
  --ecm-b1 5000 \
  --ecm-b2 250000 \
  --curves 5 \
  --loop
```

The generated native PrMers line uses `GMCHAIN` with the final `factor` field:

```text
GMCHAIN=p,100000,2000000,5000,250000,5,1000000000000,262144,factor
```

Old `GMCHAIN` lines without the final field keep their historical behavior and may continue to a deterministic Proth test. The explicit `factor` field stops after P-1 and ECM.

## Other targeted requests

Standard P-1:

```bash
python3 gmrelay.py --request p1 --exponent 15317251
```

ECM in a range:

```bash
python3 gmrelay.py --request ecm \
  --range 15317251 15400000 \
  --count 4
```

PRP:

```bash
python3 gmrelay.py --request prp --exponent 15317251
```

Exact Proth proof:

```bash
python3 gmrelay.py --request exact --exponent 15317251
```

## Useful commands

Show assignments:

```bash
python3 gmrelay.py --status
```

Synchronize once:

```bash
python3 gmrelay.py --once
```

Return an assignment that was not started:

```bash
python3 gmrelay.py --return-work asg_ASSIGNMENT_ID
```

Advanced interactive configuration:

```bash
python3 gmrelay.py --setup
```

## Security

- The API key is sent only in the HTTPS authorization header.
- GMNet stores only the SHA-256 hash of the key.
- The local configuration is written with private permissions on Unix systems.
- GMRelay does not download or execute PrMers binaries.
- Result files are limited in size before upload.
- The same contributor key shares the same active assignments across all machines. Do not run two workers with one key unless they intentionally share that queue.

## Project links

```text
GMNet:  https://gmnet.gaussianmersenne.workers.dev/
PrMers: https://github.com/cherubrock-seb/PrMers
GMRelay: https://github.com/cherubrock-seb/gmrelay
```

## GMRelay 1.7 full Gaussian-pair campaigns

Request one or several Gaussian-pair GPU trial-factoring assignments:

    python3 gmrelay.py --request tf --range 15317251 16000000 \
      --tf-from-bits 40 --tf-to-bits 52 --target-family BOTH --count 4

Keep a continuous TF queue:

    python3 gmrelay.py --campaign tf --range 15317251 16000000 \
      --tf-from-bits 40 --tf-to-bits 52 --target-family BOTH --loop

GMRelay writes native entries such as:

    GMTF=15317251,40,52,BOTH,4194304,65536

and matches schema-v2 `gm-tf` JSON by exponent, family, bit range, chunk span,
and sieve bound before submission.

## Full GM/GQ work in 1.7

Every request type accepts `--target-family GM`, `--target-family GQ`, or
`--target-family BOTH`. BOTH is the default for newly generated work.

Examples:

    python3 gmrelay.py --request p1 --exponent 15317251 --target-family BOTH
    python3 gmrelay.py --request ecm --exponent 15317251 --target-family BOTH
    python3 gmrelay.py --request prp --exponent 15317251 --target-family BOTH
    python3 gmrelay.py --request exact --exponent 15317251 --target-family BOTH

GMRelay waits for both family result files before treating a non-TF BOTH
assignment as locally complete. For GMCHAIN it also distinguishes intermediate
P-1/ECM results from the configured final phase.
