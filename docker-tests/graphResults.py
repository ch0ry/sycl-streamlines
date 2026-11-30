import matplotlib.pyplot as plt
import pandas as pd
import numpy as np
import plotly.graph_objects as go

sycl = pd.read_csv("sycl/results/resultsCUDA.csv")
hip = pd.read_csv("cuda/results/results.csv")

print(sycl.groupby(["nsteps", "nseeds"]))

sycl = sycl.groupby(["nsteps", "nseeds"])["rk4"].mean().reset_index()
hip = hip.groupby(["nsteps", "nseeds"])["rk4"].mean().reset_index()

syclSteps = sycl[sycl["nsteps"] == 1000]
syclSeeds = sycl[sycl["nseeds"] == 10000]

hipSteps = hip[hip["nsteps"] == 1000]
hipSeeds = hip[hip["nseeds"] == 10000]

plt.plot(syclSteps["nseeds"], syclSteps["rk4"], label="SYCL")
plt.plot(hipSteps["nseeds"], hipSteps["rk4"], label="CUDA")

plt.xlabel("nseeds")
plt.ylabel("time elapsed (ms)")
plt.title("CUDA vs SYCL (RK4 only)")
plt.legend()
plt.grid(True)

plt.savefig(
    "cudavsyclseeds.png", dpi=300, bbox_inches="tight"
)  # Saves as a high-resolution PNG file

plt.clf()


plt.plot(syclSeeds["nsteps"], syclSeeds["rk4"], label="SYCL")
plt.plot(hipSeeds["nsteps"], hipSeeds["rk4"], label="CUDA")

plt.xlabel("nsteps")
plt.ylabel("time elapsed (ms)")
plt.title("CUDA vs SYCL (RK4 only)")
plt.legend()
plt.grid(True)

plt.savefig(
    "cudavsyclsteps.png", dpi=300, bbox_inches="tight"
)  # Saves as a high-resolution PNG file
