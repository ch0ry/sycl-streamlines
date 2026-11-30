import matplotlib.pyplot as plt
import pandas as pd
import numpy as np
import plotly.graph_objects as go

sycl = pd.read_csv("sycl/results/valgrindCUDA.csv")
syclIds = pd.read_csv("sycl/results/resultsCUDA.csv")
cuda = pd.read_csv("cuda/results/valgrind.csv")
cudaIds = pd.read_csv("cuda/results/results.csv")

syclProcessed = pd.DataFrame()
cudaProcessed = pd.DataFrame()


# Constant nseeds, variable nsteps
for i in range(1000, 11000, 1000):
    stepSycl = syclIds.query(f"nseeds == 10000 and nsteps == {i}")["id"]
    stepSycl = sycl.query("id in @stepSycl")
    stepSycl = stepSycl.groupby("stat").mean(numeric_only=True).reset_index()
    stepSycl["nseeds"] = 10000
    stepSycl["nsteps"] = i

    syclProcessed = pd.concat([syclProcessed, stepSycl], ignore_index=True)

    stepcuda = cudaIds.query(f"nseeds == 10000 and nsteps == {i}")["id"]
    stepcuda = cuda.query("id in @stepcuda")
    stepcuda = stepcuda.groupby("stat").mean(numeric_only=True).reset_index()
    stepcuda["nseeds"] = 10000
    stepcuda["nsteps"] = i

    cudaProcessed = pd.concat([cudaProcessed, stepcuda], ignore_index=True)

for i in range(10000, 110000, 10000):
    stepSycl = syclIds.query(f"nseeds == {i} and nsteps == 1000")["id"]
    stepSycl = sycl.query("id in @stepSycl")
    stepSycl = stepSycl.groupby("stat").mean(numeric_only=True).reset_index()
    stepSycl["nsteps"] = 1000
    stepSycl["nseeds"] = i

    syclProcessed = pd.concat([syclProcessed, stepSycl], ignore_index=True)

    stepcuda = cudaIds.query(f"nseeds == {i} and nsteps == 1000")["id"]
    stepcuda = cuda.query("id in @stepcuda")
    stepcuda = stepcuda.groupby("stat").mean(numeric_only=True).reset_index()
    stepcuda["nsteps"] = 1000
    stepcuda["nseeds"] = i

    cudaProcessed = pd.concat([cudaProcessed, stepcuda], ignore_index=True)

cudaProcessed = cudaProcessed.drop(columns=["id"])
steps = cudaProcessed.pop("nsteps")
seeds = cudaProcessed.pop("nseeds")
cudaProcessed.insert(0, "nsteps", steps)
cudaProcessed.insert(1, "nseeds", seeds)

syclProcessed = syclProcessed.drop(columns=["id"])
steps = syclProcessed.pop("nsteps")
seeds = syclProcessed.pop("nseeds")
syclProcessed.insert(0, "nsteps", steps)
syclProcessed.insert(1, "nseeds", seeds)

syclProcessed.to_csv("valgrindSYCL.csv")
cudaProcessed.to_csv("valgrindcuda.csv")

syclHeapUsageSteps = syclProcessed.query(
    f"nseeds == 10000 and stat == 'total_heap_usage'"
).drop_duplicates()

syclHeapUsageSeeds = syclProcessed.query(
    f"nsteps == 1000 and stat == 'total_heap_usage'"
).drop_duplicates()

cudaHeapUsageSteps = cudaProcessed.query(
    f"nseeds == 10000 and stat == 'total_heap_usage'"
).drop_duplicates()

cudaHeapUsageSeeds = cudaProcessed.query(
    f"nsteps == 1000 and stat == 'total_heap_usage'"
).drop_duplicates()

# Total Heap Usage by Seeds

plt.plot(
    syclHeapUsageSeeds["nseeds"],
    syclHeapUsageSeeds["bytes"],
    label="SYCL",
)
plt.plot(
    cudaHeapUsageSeeds["nseeds"],
    cudaHeapUsageSeeds["bytes"],
    label="CUDA",
)

plt.xlabel("nseeds")
plt.ylabel("bytes")
plt.title("Total Heap Usage by nseeds")
plt.legend()
plt.grid(True)

plt.savefig("syclvcudaheapbyseeds.png", dpi=300, bbox_inches="tight")

plt.clf()

# Total Heap Usage (frees) by Seeds

plt.plot(
    syclHeapUsageSeeds["nseeds"],
    syclHeapUsageSeeds["frees"] + syclHeapUsageSeeds["allocs"],
    label="SYCL",
)
plt.plot(
    cudaHeapUsageSeeds["nseeds"],
    cudaHeapUsageSeeds["frees"] + cudaHeapUsageSeeds["allocs"],
    label="CUDA",
)

plt.xlabel("nseeds")
plt.ylabel("frees+allocs")
plt.title("Total Heap Usage (frees+allocs) by nseeds")
plt.legend()
plt.grid(True)

plt.savefig("syclvcudaheapfreesbyseeds.png", dpi=300, bbox_inches="tight")

plt.clf()

# Total Heap usage by steps

plt.plot(
    syclHeapUsageSteps["nsteps"],
    syclHeapUsageSteps["bytes"],
    label="SYCL",
)
plt.plot(
    cudaHeapUsageSteps["nsteps"],
    cudaHeapUsageSteps["bytes"],
    label="CUDA",
)


plt.xlabel("nsteps")
plt.ylabel("bytes")
plt.title("Total Heap Usage by nsteps")
plt.legend()
plt.grid(True)


plt.savefig(
    "syclvcudaheapbysteps.png", dpi=300, bbox_inches="tight"
)  # Saves as a high-resolution PNG file


plt.clf()

# Total Heap usage (allocs) by steps

plt.plot(
    syclHeapUsageSteps["nsteps"],
    syclHeapUsageSteps["frees"] + syclHeapUsageSteps["allocs"],
    label="SYCL",
)
plt.plot(
    cudaHeapUsageSteps["nsteps"],
    cudaHeapUsageSteps["frees"] + cudaHeapUsageSteps["allocs"],
    label="CUDA",
)


plt.xlabel("nsteps")
plt.ylabel("frees+allocs")
plt.title("Total Heap Usage (frees+allocs) by nsteps")
plt.legend()
plt.grid(True)


plt.savefig(
    "syclvcudaheapfreesbysteps.png", dpi=300, bbox_inches="tight"
)  # Saves as a high-resolution PNG file


plt.clf()


syclIndirectlyLostSteps = syclProcessed.query(
    f"nseeds == 10000 and stat == 'indirectly_lost'"
).drop_duplicates()

syclIndirectlyLostSeeds = syclProcessed.query(
    f"nsteps == 1000 and stat == 'indirectly_lost'"
).drop_duplicates()

cudaIndirectlyLostSteps = cudaProcessed.query(
    f"nseeds == 10000 and stat == 'indirectly_lost'"
).drop_duplicates()

cudaIndirectlyLostSeeds = cudaProcessed.query(
    f"nsteps == 1000 and stat == 'indirectly_lost'"
).drop_duplicates()


syclDefLostSteps = syclProcessed.query(
    f"nseeds == 10000 and stat == 'definitely_lost'"
).drop_duplicates()

syclDefLostSeeds = syclProcessed.query(
    f"nsteps == 1000 and stat == 'definitely_lost'"
).drop_duplicates()

cudaDefLostSteps = cudaProcessed.query(
    f"nseeds == 10000 and stat == 'definitely_lost'"
).drop_duplicates()

cudaDefLostSeeds = cudaProcessed.query(
    f"nsteps == 1000 and stat == 'definitely_lost'"
).drop_duplicates()

print(cuda.query("stat == 'definitely_lost' or stat == 'indirectly_lost'"))

# Indirectly lost bytes by steps

plt.plot(
    syclIndirectlyLostSteps["nsteps"],
    syclIndirectlyLostSteps["bytes"],
    label="SYCL",
)
plt.plot(
    cudaIndirectlyLostSteps["nsteps"],
    cudaIndirectlyLostSteps["bytes"],
    label="CUDA",
)


plt.xlabel("nsteps")
plt.ylabel("bytes")
plt.title("Indirectly lost bytes by nsteps")
plt.legend()
plt.grid(True)


plt.savefig(
    "syclvcudaindirectlybysteps.png", dpi=300, bbox_inches="tight"
)  # Saves as a high-resolution PNG file


plt.clf()

# Indirectly lost bytes by steps

plt.plot(
    syclIndirectlyLostSeeds["nseeds"],
    syclIndirectlyLostSeeds["bytes"],
    label="SYCL",
)
plt.plot(
    cudaIndirectlyLostSeeds["nseeds"],
    cudaIndirectlyLostSeeds["bytes"],
    label="CUDA",
)


plt.xlabel("nseeds")
plt.ylabel("bytes")
plt.title("Indirectly lost bytes by nseeds")
plt.legend()
plt.grid(True)


plt.savefig(
    "syclvcudaindirectlybyseeds.png", dpi=300, bbox_inches="tight"
)  # Saves as a high-resolution PNG file


plt.clf()


# Definitely lost bytes by steps

plt.plot(
    syclDefLostSteps["nsteps"],
    syclDefLostSteps["bytes"],
    label="SYCL",
)
plt.plot(
    cudaDefLostSteps["nsteps"],
    cudaDefLostSteps["bytes"],
    label="CUDA",
)


plt.xlabel("nsteps")
plt.ylabel("bytes")
plt.title("Definitely lost bytes by nsteps")
plt.legend()
plt.grid(True)


plt.savefig(
    "syclvcudadeflostbysteps.png", dpi=300, bbox_inches="tight"
)  # Saves as a high-resolution PNG file


plt.clf()

# Indirectly lost bytes by steps

plt.plot(
    syclDefLostSeeds["nseeds"],
    syclDefLostSeeds["bytes"],
    label="SYCL",
)
plt.plot(
    cudaDefLostSeeds["nseeds"],
    cudaDefLostSeeds["bytes"],
    label="cuda",
)


plt.xlabel("nseeds")
plt.ylabel("bytes")
plt.title("Definitely lost bytes by nseeds")
plt.legend()
plt.grid(True)


plt.savefig(
    "syclvcudadeflostbyseeds.png", dpi=300, bbox_inches="tight"
)  # Saves as a high-resolution PNG file


plt.clf()
