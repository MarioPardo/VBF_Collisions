#!/usr/bin/env python3
"""Forward-fill the parameter-space CSV (Excel merged-cell export).

Equivalent to pandas:  df = pd.read_csv(...).ffill()
but with no dependencies, and it normalises European decimals ("0,5" -> 0.5).

NOTE on this file's format:
  * First column is an empty index column  -> dropped.
  * The header "g_Y0_(W,Z,g)" contains commas but is NOT quoted, so a normal
    CSV reader splits it. We therefore hardcode the header.
  * "0,5" values ARE quoted, so they parse correctly as a single field.
"""
import csv
import sys

SRC = "../EspacioDeParametros.csv"
DST = "../EspacioDeParametros_filled.csv"

HEADER = ["g_Y0_(W,Z,g)", "g_Y0_X", "MY0 [GeV]", "MX [GeV]", "XS [pb]"]


def to_float(s):
    if s is None:
        return None
    s = str(s).strip()
    if s == "":
        return None
    return float(s.replace(",", "."))  # "0,5" -> 0.5


def main():
    with open(SRC, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    data = rows[1:]  # skip (broken) header row

    filled = []
    last = [None] * len(HEADER)
    for raw in data:
        cells = raw[1:]                        # drop empty index column
        cells = (cells + [""] * len(HEADER))[: len(HEADER)]  # pad to 5 cols
        row = []
        for i, c in enumerate(cells):
            c = c.strip()
            if c == "":
                row.append(last[i])            # forward-fill
            else:
                last[i] = c
                row.append(c)
        filled.append(row)

    with open(DST, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        for row in filled:
            w.writerow(["" if to_float(v) is None else str(to_float(v)) for v in row])

    n = len(filled)
    print(f"Total points (rows): {n}")
    print(f"Written -> {DST}")
    print()
    combos = sorted({(to_float(r[0]), to_float(r[1])) for r in filled})
    my0s = sorted({to_float(r[2]) for r in filled})
    mxs = sorted({to_float(r[3]) for r in filled})
    print("g_Y0_(W,Z,g) x g_Y0_X combos:", combos)
    print(f"MY0 values ({len(my0s)}): {[int(x) for x in my0s]}")
    print(f"MX  values ({len(mxs)}): {[int(x) for x in mxs]}")
    print()
    print("First 10 filled rows  [g_WZg, g_X, MY0, MX, XS]:")
    for row in filled[:10]:
        print("  ", [to_float(v) for v in row])
    print("...")
    print("Last 3 filled rows:")
    for row in filled[-3:]:
        print("  ", [to_float(v) for v in row])


if __name__ == "__main__":
    sys.exit(main())
