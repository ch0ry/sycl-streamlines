import matplotlib.pyplot as plt
import pandas as pd
import sys

results = pd.read_csv("profiler-results/summary-1000-steps-1.csv")

# For CUDA, remove all lines that start on ==
# Pre-process all files to make them clean csv
# Then Need to filter out seed generator calls
# What's remaining works, need to check what do I have to do to get Roofline

if sys.argv[1] != None:
    f


print(resultsL)
