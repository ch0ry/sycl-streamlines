import matplotlib.pyplot as plt
import pandas as pd
import numpy as np
import plotly.graph_objects as go

sycl = pd.read_csv("sycl/results/resultsCUDA.csv")
hip = pd.read_csv("cuda/results/results.csv")

sycl = sycl.groupby(["nsteps", "nseeds"])["rk4"].mean().reset_index()
hip = hip.groupby(["nsteps", "nseeds"])["rk4"].mean().reset_index()

syclSteps = sycl[sycl["nsteps"] == 1000]
syclSeeds = sycl[sycl["nseeds"] == 10000]

xa = syclSteps["nsteps"]
ya = syclSteps["nseeds"]
za = syclSteps["rk4"]

xb = syclSeeds["nsteps"]
yb = syclSeeds["nseeds"]
zb = syclSeeds["rk4"]


hipSteps = hip[hip["nsteps"] == 1000]
hipSeeds = hip[hip["nseeds"] == 10000]

x1a = hipSteps["nsteps"]
y1a = hipSteps["nseeds"]
z1a = hipSteps["rk4"]

x1b = hipSeeds["nsteps"]
y1b = hipSeeds["nseeds"]
z1b = hipSeeds["rk4"]

fig = go.Figure()

fig.add_trace(
    go.Scatter3d(
        x=x1a,
        y=y1a,
        z=z1a,
        marker=dict(
            size=4,
            color=z1a,
            colorscale="Viridis",
        ),
        line=dict(color="red", width=2),
        name="CUDA Steps",
    )
)

fig.add_trace(
    go.Scatter3d(
        x=x1b,
        y=y1b,
        z=z1b,
        marker=dict(
            size=4,
            color=z1b,
            colorscale="Viridis",
        ),
        line=dict(color="red", width=2),
        name="CUDA Seeds",
    )
)

fig.add_trace(
    go.Scatter3d(
        x=xa,
        y=ya,
        z=za,
        marker=dict(
            size=4,
            color=za,
            colorscale="Viridis",
        ),
        line=dict(color="darkblue", width=2),
        name="SYCL Steps",
    )
)

fig.add_trace(
    go.Scatter3d(
        x=xb,
        y=yb,
        z=zb,
        marker=dict(
            size=4,
            color=zb,
            colorscale="Viridis",
        ),
        line=dict(color="darkblue", width=2),
        name="SYCL Seeds",
    )
)

fig.update_layout(
    scene=dict(
        xaxis_title="Number of Steps",
        yaxis_title="Number of Seeds",
        zaxis_title="Execution Time (s)",
    ),
    title="RK4 Performance Comparison",
)

fig.write_html("rk4_cuda.html")
