# Create two Julia environments that differ only in OrdinaryDiffEqCore (3.10.0 vs 3.9.0).
#
# 1. EnvNew: resolve Trixi 0.15.6 + the elixir's packages with OrdinaryDiffEqCore pinned to 3.10.0.
# 2. EnvOld: copy EnvNew's Project/Manifest, then switch OrdinaryDiffEqCore to 3.9.0 with every
#    other package version preserved.
# Run with JULIA_DEPOT_PATH pointing inside Build/.
#
# Usage: julia setup_envs.jl <cases_dir>   (cases_dir = Build/Cases/Trixi)

using Pkg

cases = abspath(ARGS[1])
new_env = joinpath(cases, "EnvNew")
old_env = joinpath(cases, "EnvOld")
mkpath(new_env)

Pkg.activate(new_env)
Pkg.add([
    PackageSpec(name = "Trixi", version = "0.15.6"),
    PackageSpec(name = "OrdinaryDiffEqCore", version = "3.10.0"),
    PackageSpec(name = "OrdinaryDiffEqSDIRK"),
    PackageSpec(name = "ADTypes"),
    PackageSpec(name = "SparseConnectivityTracer"),
    PackageSpec(name = "SparseMatrixColorings"),
])
Pkg.pin("Trixi")
Pkg.pin("OrdinaryDiffEqCore")
Pkg.status()

mkpath(old_env)
for f in ("Project.toml", "Manifest.toml")
    cp(joinpath(new_env, f), joinpath(old_env, f); force = true)
end
Pkg.activate(old_env)
Pkg.free("OrdinaryDiffEqCore")
Pkg.add(PackageSpec(name = "OrdinaryDiffEqCore", version = "3.9.0"); preserve = Pkg.PRESERVE_ALL)
Pkg.pin("OrdinaryDiffEqCore")
Pkg.status()
println("SETUP DONE")
