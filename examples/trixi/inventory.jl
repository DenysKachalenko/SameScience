# Inventory for a Julia environment: one "name==version" line per package in the manifest,
# plus the Julia version.
using Pkg

println("julia==", VERSION)
for (_, info) in Pkg.dependencies()
    info.version === nothing || println(info.name, "==", info.version)
end
