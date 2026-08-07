# Import gmqfaktc results into GMNet

`tools/gmqfaktc_to_gmnet.py` reads the native `results.txt` one-liners produced
by gmqfaktc or compatible mfaktc builds.

It imports factor lines such as:

```text
2^15466109+2^7733055+1 has a factor : 585199592200239146873 [TF:67:69:mfaktc 0.24.1 barrett76_mul32_gs CUDA 12.9 arch 8.0]
```

Informational lines such as `no factor...` and `N factors found...` are ignored
without error.

Every factor is checked with modular arithmetic and classified as GM GQ or
BOTH. Generated files use the GMNet schema v2 format. A factor line does not
prove that the complete TF interval was tested so `coverage_complete` is always
false.

## Convert one file

```bash
python3 tools/gmqfaktc_to_gmnet.py /path/to/results.txt --output-dir /tmp/gmq-import
```

## Convert a directory

```bash
python3 tools/gmqfaktc_to_gmnet.py /path/to/run-directory
```

Directories are searched recursively for `results*.txt`.

## Submit through GMRelay

Use this only with a configured GMRelay installation:

```bash
python3 tools/gmqfaktc_to_gmnet.py /path/to/results.txt \
  --config "$HOME/.config/gmrelay/config.json" \
  --submit
```

The importer accepts TF bounds up to 96 bits. The active GMNet server must also
accept the submitted bit range.
