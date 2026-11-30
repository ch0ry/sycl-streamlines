#!/bin/bash
cd code

export PATH=/opt/rocm/llvm/bin:$PATH
export ROCM_PATH=/opt/rocm

nvcc streamlines.cu hdf5_field.cu \
  -arch=sm_52 --extended-lambda\
  -O3 -std=c++17 \
  -I/usr/include/hdf5/serial \
  -L/usr/lib/x86_64-linux-gnu/hdf5/serial \
  -lhdf5_hl_cpp -lhdf5_cpp -lhdf5_hl -lhdf5 \
  -lpthread -lz -ldl -lm \
  -o ../streamlines
cd ..
# echo "Testing number of steps"
# echo "id,nsteps,nseeds,rk4,field" >results.csv

# touch valgrind.out

id=1
for ((j = 0; j < 3; j += 1)); do

  for ((i = 1000; i <= 10000; i = i + 1000)); do

    # start_ns=$(date +%s%N)
    # echo "Streamlines for $i steps"

    #./streamlines --nsteps $i --dt 0.002 --id $id >>results.csv

    nvprof --csv --log-file results/summary-$i-steps-$id.csv ./streamlines --nsteps $i --dt 0.002 --id $id
    nvprof --csv --log-file results/profile-$i-steps-$id.csv --print-gpu-trace ./streamlines --nsteps $i --dt 0.002 --id $id
    nvprof --csv --log-file results/metrics$i-steps-$id.csv --metrics flop_count_sp,flop_count_dp,dram_read_bytes,dram_write_bytes ./streamlines --nsteps $i --dt 0.002 --id $id
    # end_ns=$(date +%s%N)
    # duration_ms=$(((end_ns - start_ns) / 1000000))

    # echo "Execution time in ms: $duration_ms"
    # echo "$id,nsteps,$i,$duration_ms" >>results.csv

    #valgrind --log-file="valgrind.out" ./streamlines --nsteps $i --dt 0.002 >>/dev/null
    #python3 parse-valgrind.py $id
    #echo "$id of 200"

    id=$((id + 1))

  done

  for ((i = 10000; i <= 100000; i = i + 10000)); do

    # start_ns=$(date +%s%N)
    # echo "Streamlines for $i seeds"

    # ./streamlines --nseeds $i --dt 0.002 --id $id >>results.csv

    nvprof --csv --log-file results/summary-$i-steps-$id.csv ./streamlines --nseeds $i --dt 0.002 --id $id
    nvprof --csv --log-file results/profile-$i-steps-$id.csv --print-gpu-trace ./streamlines --nseeds $i --dt 0.002 --id $id
    nvprof --csv --log-file results/metrics$i-steps-$id.csv --metrics flop_count_sp,flop_count_dp,dram_read_bytes,dram_write_bytes ./streamlines --nseeds $i --dt 0.002 --id $id

    # end_ns=$(date +%s%N)
    # duration_ms=$(((end_ns - start_ns) / 1000000))
    #
    # echo "Execution time in ms: $duration_ms"
    # echo "$id,nseeds,$i,$duration_ms" >>results.csv

    # valgrind --log-file="valgrind.out" ./streamlines --nseeds $i --dt 0.002 >>/dev/null
    # python3 parse-valgrind.py $id
    # echo "$id of 200"

    id=$((id + 1))
  done

done

echo "Done!"

tail -f /dev/null
