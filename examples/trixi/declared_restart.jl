# Declared output for the Trixi.jl case: run the restart elixir and report its errors.
#
# The elixir and the reference values come from Trixi.jl v0.15.6
# (test/test_tree_2d_advection.jl: l2 = [0.007964280656552015], linf = [0.011267546271397588]).
# Simulation output goes to <workdir>; only one JSON document is printed to stdout.
#
# Usage: julia --project=<env> declared_restart.jl <workdir>

using Trixi

workdir = abspath(ARGS[1])
mkpath(workdir)
cd(workdir)

elixir = joinpath(examples_dir(), "tree_2d_dgsem",
                  "elixir_advection_implicit_sparse_jacobian_restart.jl")
redirect_stdout(devnull) do
    trixi_include(Main, elixir)
end

errs = Main.analysis_callback(Main.sol)
stats = Main.sol.stats
# Non-finite values use the tokens Python's json module reads (Infinity, -Infinity, NaN), so a
# diverging run is reported as a changed number, not as unreadable output.
fmt(x) = isnan(x) ? "NaN" : isinf(x) ? (x > 0 ? "Infinity" : "-Infinity") : repr(Float64(x))
println("{\"l2\": [", join(fmt.(errs.l2), ", "), "], \"linf\": [", join(fmt.(errs.linf), ", "),
        "], \"final_time\": ", fmt(Main.sol.t[end]),
        ", \"naccept\": ", stats.naccept, ", \"nreject\": ", stats.nreject, "}")
