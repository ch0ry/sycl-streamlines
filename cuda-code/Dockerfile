FROM nvidia/cuda:12.6.1-devel-ubuntu24.04

WORKDIR /test-program/code

COPY src/ /test-program/code/

WORKDIR /test-program

COPY --chmod=555 ./run.sh /test-program/run.sh 
COPY data/jet_v4.h5 /test-program/data/jet_v4.h5
# COPY --chmod=555 ./parse-valgrind.py /test-program/parse-valgrind.py

RUN apt-get update &&\
  apt-get install -y --no-install-recommends libhdf5-dev\
  clang-20 libc++-dev libc++1 libc++abi-dev\
  libc++abi1 libclang-20-dev libclang1 liblldb-dev\
  libllvm-ocaml-dev libomp-20-dev libomp5-20 lld-20 lldb\
  llvm-20-dev llvm-20-runtime llvm-20 python3-clang-20 git \
  cmake valgrind ninja-build doxygen

ENTRYPOINT [ "./run.sh" ]






