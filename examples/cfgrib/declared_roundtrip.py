"""Declared output for the cfgrib case: write a two-step time series to GRIB and read it back.

Prints one JSON document: the times read back and the number of fields. Based on the
reproduction in ecmwf/cfgrib issue #459.

Usage: python -I declared_roundtrip.py <workdir> <unit>   (unit: default | ns | us | ms | s)
"""
import json
import pathlib
import sys

import numpy as np
import pandas as pd
import xarray as xr
from cfgrib.xarray_to_grib import to_grib

workdir = pathlib.Path(sys.argv[1])
unit = sys.argv[2]

time = pd.date_range("2018-01-02", periods=2, freq="12h")
if unit != "default":
    time = time.as_unit(unit)
ds = xr.Dataset(
    {"t": (("time", "latitude", "longitude"), np.full((2, 5, 6), 280.0), {"GRIB_shortName": "t"})},
    coords={
        "time": time,
        "latitude": np.linspace(90.0, -90.0, 5),
        "longitude": np.linspace(0.0, 360.0, 6, endpoint=False),
    },
)
path = workdir / "out.grib"
for stale in workdir.glob("out.grib*"):
    stale.unlink()
to_grib(ds, str(path))
with xr.open_dataset(str(path), engine="cfgrib") as back:
    times = np.atleast_1d(back.time.values).astype("datetime64[s]").astype(str).tolist()
    mean_t = float(back["t"].mean())
print(json.dumps({"times": times, "n_fields": len(times), "mean_t": mean_t}))
