"""Declared outputs for the SciTools Iris replays: each prints one JSON document.

Usage: python -I declared_iris.py WORKDIR NAME

The outputs are ordinary Iris operations a maintainer might declare (regridding, area means,
statistics, interpolation, pole rotation, units and calendars, netCDF save and load), plus three
that mirror the Iris tests changed in the replayed pull requests (shape masks, trajectory plots,
barbs on a polar map). Inputs are built here from closed-form expressions (no random numbers and no
test data), so base and head see identical inputs. Where the Iris API changed between the replayed
commits, the script picks the call that exists; base and head always run the same Iris code, so
both take the same branch.
"""

import json
import math
import sys
import warnings

warnings.simplefilter("ignore")

import matplotlib  # noqa: E402

matplotlib.use("Agg")

import cartopy.crs as ccrs  # noqa: E402
import dask  # noqa: E402
import numpy as np  # noqa: E402

import iris  # noqa: E402
import iris.analysis  # noqa: E402
import iris.analysis.cartography as icart  # noqa: E402
import iris.coord_systems as ics  # noqa: E402
from iris.coords import AuxCoord, DimCoord  # noqa: E402
from iris.cube import Cube  # noqa: E402

dask.config.set(scheduler="synchronous")

EARTH = 6371229.0


def plain(value):
    """Turn numpy values into JSON-ready Python values (floats keep full precision)."""
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, np.ma.MaskedArray):
        return {"data": plain(np.ma.getdata(value)), "mask": plain(np.ma.getmaskarray(value))}
    if isinstance(value, np.ndarray):
        return plain(value.tolist())
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def stats(array):
    a = np.ma.asarray(array, dtype=np.float64)
    return {
        "count": int(a.count()),
        "sum": float(a.sum()),
        "mean": float(a.mean()),
        "min": float(a.min()),
        "max": float(a.max()),
    }


def global_cube(nlat=19, nlon=36, ntime=0, dtype=np.float64):
    """A smooth global field on a regular grid with bounds and a spherical coordinate system."""
    cs = ics.GeogCS(EARTH)
    lats = np.linspace(-90.0, 90.0, nlat)
    lons = np.arange(nlon) * (360.0 / nlon)
    lat = DimCoord(lats, standard_name="latitude", units="degrees", coord_system=cs)
    lon = DimCoord(lons, standard_name="longitude", units="degrees", coord_system=cs,
                   circular=True)
    lat.guess_bounds()
    lon.guess_bounds()
    la = np.radians(lats)[:, None]
    lo = np.radians(lons)[None, :]
    field = 280.0 + 20.0 * np.cos(la) + 5.0 * np.sin(2.0 * lo) * np.cos(la) + 3.0 * np.sin(3.0 * la)
    if not ntime:
        cube = Cube(field.astype(dtype), standard_name="air_temperature", units="K",
                    dim_coords_and_dims=[(lat, 0), (lon, 1)])
        return cube
    steps = np.arange(ntime)
    data = np.stack([field + 2.0 * math.sin(0.7 * t) + 0.1 * t for t in steps]).astype(dtype)
    time = DimCoord(steps * 24.0, standard_name="time",
                    units="hours since 1970-01-01 00:00:00")
    return Cube(data, standard_name="air_temperature", units="K",
                dim_coords_and_dims=[(time, 0), (lat, 1), (lon, 2)])


def out_regrid(workdir):
    src = global_cube()
    cs = src.coord("latitude").coord_system
    lat = DimCoord(np.linspace(-87.5, 87.5, 15), standard_name="latitude", units="degrees",
                   coord_system=cs)
    lon = DimCoord(np.arange(24) * 15.0 + 7.5, standard_name="longitude", units="degrees",
                   coord_system=cs, circular=True)
    lat.guess_bounds()
    lon.guess_bounds()
    target = Cube(np.zeros((15, 24)), dim_coords_and_dims=[(lat, 0), (lon, 1)])
    result = {}
    for name, scheme in [("linear", iris.analysis.Linear()),
                         ("nearest", iris.analysis.Nearest()),
                         ("area_weighted", iris.analysis.AreaWeighted())]:
        out = src.regrid(target, scheme)
        result[name] = {"stats": stats(out.data), "values": plain(out.data[::3, ::4])}
    return result


def out_area_mean(workdir):
    cube = global_cube(ntime=6)
    weights = icart.area_weights(cube)
    mean = cube.collapsed(["latitude", "longitude"], iris.analysis.MEAN, weights=weights)
    return {"weights_sum": float(weights.sum()), "global_mean": plain(mean.data),
            "units": str(mean.units)}


def out_collapse_stats(workdir):
    cube = global_cube(ntime=12)
    result = {}
    for name, agg, kw in [("mean", iris.analysis.MEAN, {}),
                          ("std_dev", iris.analysis.STD_DEV, {}),
                          ("median", iris.analysis.MEDIAN, {}),
                          ("percentile", iris.analysis.PERCENTILE, {"percent": [10, 50, 90]}),
                          ("max", iris.analysis.MAX, {})]:
        out = cube.collapsed("time", agg, **kw)
        result[name] = {"stats": stats(out.data), "values": plain(out.data[..., ::6, ::9])}
    return result


def out_interpolate(workdir):
    cube = global_cube()
    points = [("latitude", [10.5, -33.3, 71.25]), ("longitude", [100.1, 250.7, 359.5])]
    return {
        "linear": plain(cube.interpolate(points, iris.analysis.Linear()).data),
        "nearest": plain(cube.interpolate(points, iris.analysis.Nearest()).data),
    }


def out_cartography(workdir):
    lons = np.array([-170.0, -45.5, 0.0, 12.25, 100.0, 179.9])
    lats = np.array([-80.0, -20.0, 0.0, 45.0, 60.5, 89.0])
    rlon, rlat = icart.rotate_pole(lons, lats, 177.5, 37.5)
    ulon, ulat = icart.unrotate_pole(rlon, rlat, 177.5, 37.5)
    crs = ccrs.Mollweide()
    xyz = crs.transform_points(ccrs.Geodetic(), lons, lats)
    return {"rotated": {"lon": plain(rlon), "lat": plain(rlat)},
            "unrotated": {"lon": plain(ulon), "lat": plain(ulat)},
            "mollweide_xy": plain(xyz[:, :2])}


def out_units_time(workdir):
    import cf_units

    standard = cf_units.Unit("hours since 1970-01-01 00:00:00", calendar="standard")
    day360 = cf_units.Unit("days since 2000-01-01", calendar="360_day")
    hours = [0.0, 25.5, 8760.0, 438300.25]
    days = [0.0, 29.0, 30.0, 359.5, 720.0]
    return {
        "standard_dates": [str(d) for d in standard.num2date(hours)],
        "day360_dates": [str(d) for d in day360.num2date(days)],
        "standard_back": plain(standard.date2num(standard.num2date(hours))),
        "k_to_degc": plain(cf_units.Unit("K").convert(np.array([0.0, 273.15, 300.0]),
                                                      cf_units.Unit("degC"))),
        "ms_to_kmh": plain(cf_units.Unit("m s-1").convert(np.array([1.0, 12.5]),
                                                          cf_units.Unit("km h-1"))),
    }


def out_netcdf_roundtrip(workdir):
    import netCDF4

    cube = global_cube(ntime=3, dtype=np.float32)
    cube.attributes["source"] = "SameScience Iris replay"
    rotated = global_cube(nlat=7, nlon=12, dtype=np.float32)
    rcs = ics.RotatedGeogCS(37.5, 177.5, ellipsoid=ics.GeogCS(EARTH))
    for name in ("latitude", "longitude"):
        coord = rotated.coord(name)
        coord.rename("grid_" + name)
        coord.coord_system = rcs
    rotated.rename("rotated_field")
    rotated.attributes["iris_extended_grid_mapping"] = True
    path = f"{workdir}/roundtrip.nc"
    iris.save([cube, rotated], path)
    result = {"variables": {}}
    with netCDF4.Dataset(path) as ds:
        result["global"] = {k: plain(ds.getncattr(k)) for k in sorted(ds.ncattrs())}
        for name in sorted(ds.variables):
            var = ds.variables[name]
            entry = {"dims": list(var.dimensions), "dtype": str(var.dtype),
                     "attrs": {k: plain(var.getncattr(k)) for k in sorted(var.ncattrs())}}
            if var.ndim and var.size <= 64:
                entry["values"] = plain(var[:])
            elif var.ndim:
                entry["stats"] = stats(var[:])
            result["variables"][name] = entry
    loaded = iris.load(path)
    result["loaded"] = sorted(
        [{"name": c.name(), "shape": list(c.shape), "stats": stats(c.data),
          "coord_system": str(c.coord_system())} for c in loaded],
        key=lambda d: d["name"])
    return result


def out_shape_mask(workdir):
    from shapely.geometry import Point, Polygon
    import iris._shapefiles as shp

    cs = ics.GeogCS(EARTH)
    x = DimCoord(np.linspace(1, 9, 9) - 0.5, standard_name="longitude", units="degrees",
                 coord_system=cs)
    y = DimCoord(np.linspace(1, 9, 9) - 0.5, standard_name="latitude", units="degrees",
                 coord_system=cs)
    cube = Cube(np.ones((9, 9)), dim_coords_and_dims=[(y, 0), (x, 1)])
    shapes = {"square": Polygon([(3, 3), (6, 3), (6, 6), (3, 6)]),
              "circle_r2": Point(5, 5).buffer(2),
              "circle_r2_1": Point(5, 5).buffer(2.1)}
    result = {}
    if hasattr(shp, "create_shape_mask"):
        from pyproj import CRS

        wgs84 = CRS.from_epsg(4326)
        result["api"] = "create_shape_mask"
        for name, geom in shapes.items():
            for touched in (False, True):
                mask = shp.create_shape_mask(geometry=geom, geometry_crs=wgs84, cube=cube,
                                             all_touched=touched)
                result[f"{name}_all_touched_{touched}"] = np.asarray(mask, dtype=int).tolist()
    else:
        result["api"] = "create_shapefile_mask"
        for name, geom in shapes.items():
            mask = shp.create_shapefile_mask(geom, cube)
            result[name] = np.asarray(mask, dtype=int).tolist()
    return result


def out_trajectory_paths(workdir):
    import matplotlib.pyplot as plt
    import iris.plot as iplt

    cs = ics.GeogCS(EARTH)
    cases = {"simple": ([359, 1], [0, 0], None), "reverse": ([1, 359], [0, 0], None),
             "multi": ([1, 359, 2, 358], [0, 0, 0, 0], None),
             "many_wraps": ([350, 10, 180, 350, 10, 180, 10, 350], [0] * 8, None),
             "at_180": ([179, -179], [0, 0], None), "long": ([271, 89], [0, 0], None),
             "shifted": ([359, 1], [0, 0], ccrs.PlateCarree(180)),
             "shifted_180": ([179, -179], [0, 0], ccrs.PlateCarree(180)),
             "diagonal": ([300, 20, 120], [-30, 10, 50], None)}
    result = {}
    for name, (lons, lats, proj) in cases.items():
        plt.figure(figsize=(6, 3), dpi=100)
        if proj is not None:
            plt.axes(projection=proj)
        lon = AuxCoord(lons, "longitude", units="degrees", coord_system=cs)
        lat = AuxCoord(lats, "latitude", units="degrees", coord_system=cs)
        lines = iplt.plot(lon, lat)
        line = lines[0]
        path = line.get_transform().transform_path(line.get_path())
        result[name] = {"lines": len(lines), "data": plain(line.get_xydata()),
                        "display": plain(path.vertices), "codes": plain(path.codes)}
        plt.close("all")
    return result


def out_barbs_polar(workdir):
    import matplotlib.pyplot as plt
    import iris.plot as iplt

    cs = ics.GeogCS(EARTH)
    lat2d, lon2d = np.meshgrid(np.linspace(40.0, 85.0, 6), np.linspace(-170.0, 160.0, 12),
                               indexing="ij")
    ny, nx = lat2d.shape
    nn = nx * ny
    angles = np.radians((np.arange(nn).reshape((ny, nx)) * 360.0 / 5.5) % 360.0)
    scale = ((np.arange(nn) % 5) + 4) / 4
    scale = scale.reshape((ny, nx)) * 30.0
    u = scale * np.cos(angles)
    v = scale * np.sin(angles)
    aux = [(AuxCoord(lat2d, "latitude", units="degrees", coord_system=cs), (0, 1)),
           (AuxCoord(lon2d, "longitude", units="degrees", coord_system=cs), (0, 1))]
    u_cube = Cube(u, long_name="dx", units="m s-1", aux_coords_and_dims=aux)
    v_cube = Cube(v, long_name="dy", units="m s-1", aux_coords_and_dims=aux)
    plt.figure(figsize=(6, 6), dpi=100)
    plt.axes(projection=ccrs.NorthPolarStereo())
    barbs = iplt.barbs(u_cube, v_cube, coords=("longitude", "latitude"))
    result = {"u": plain(np.asarray(barbs.u)), "v": plain(np.asarray(barbs.v)),
              "vertices_per_barb": [len(p.vertices) for p in barbs.get_paths()]}
    plt.close("all")
    return result


OUTPUTS = {
    "regrid": out_regrid,
    "area_mean": out_area_mean,
    "collapse_stats": out_collapse_stats,
    "interpolate": out_interpolate,
    "cartography": out_cartography,
    "units_time": out_units_time,
    "netcdf_roundtrip": out_netcdf_roundtrip,
    "shape_mask": out_shape_mask,
    "trajectory_paths": out_trajectory_paths,
    "barbs_polar": out_barbs_polar,
}


def main(argv):
    if len(argv) != 3 or argv[2] not in OUTPUTS:
        sys.exit(f"usage: declared_iris.py WORKDIR {{{','.join(OUTPUTS)}}}")
    print(json.dumps(plain(OUTPUTS[argv[2]](argv[1])), sort_keys=True))


if __name__ == "__main__":
    main(sys.argv)
