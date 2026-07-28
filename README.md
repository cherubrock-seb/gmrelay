# GMRelay

GMRelay is the official Python client for GMNet and PrMers Gaussian Mersenne work.

It can:

- request GMNet assignments
- update worktodo.txt
- submit PrMers JSON results
- renew active assignments
- return assignments
- run on Windows, macOS and Linux

Requirements:

- Python 3.9 or newer
- PrMers with Gaussian Mersenne support

Setup:

python3 gmrelay.py --setup
One synchronization:

python3 gmrelay.py --once

Continuous operation:

python3 gmrelay.py --loop

Verify the download:

shasum -a 256 -c gmrelay.py.sha256

