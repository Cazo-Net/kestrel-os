#!/usr/bin/env python3
"""Wrap a PNG in the escape codes of the kitty graphics protocol, which Konsole can draw."""
import base64
import sys

data = base64.standard_b64encode(open(sys.argv[1], "rb").read()).decode()
chunks = [data[i:i + 4096] for i in range(0, len(data), 4096)]
for i, chunk in enumerate(chunks):
    first = "a=T,f=100,q=2," if i == 0 else ""
    sys.stdout.write(f"\033_G{first}m={int(i < len(chunks) - 1)};{chunk}\033\\")
