#!/bin/bash
# run-qemu.sh — reference QEMU launch for a qnxbench image.
# The qnxbench host tool generates the same command line; this script is
# for running the image by hand (interactive console).
#
# Usage: ./run-qemu.sh <image-dir> [ram-MB]   (default RAM 512)
# Stop the VM with Ctrl-A then X.
set -euo pipefail

IMAGE_DIR="${1:?usage: run-qemu.sh <image-dir> [ram-MB]}"
RAM_MB="${2:-512}"

qemu-system-x86_64 -smp 1 --cpu max -m "${RAM_MB}M" \
  -drive "file=${IMAGE_DIR}/output/disk-qemu.vmdk,if=ide,id=drv0" \
  -pidfile "${IMAGE_DIR}/output/qemu.pid" \
  -nographic -kernel "${IMAGE_DIR}/output/ifs.bin" -serial mon:stdio \
  -monitor none -display none \
  -object rng-random,filename=/dev/urandom,id=rng0 \
  -device virtio-rng-pci,rng=rng0
