#!/usr/bin/env bash
# Clone the simulator and all labs of Intelligent Robotics (ASY2) into one workspace; pull those already there.
#   ./clone.sh [--https] [--dir ~/ros2_ws/src]
set -euo pipefail
base="git@github.com:christianpfitzner"
dir="$HOME/ros2_ws/src"
while [ $# -gt 0 ]; do
  case "$1" in
    --https) base="https://github.com/christianpfitzner" ;;
    --dir) dir="$2"; shift ;;
    *) echo "usage: $0 [--https] [--dir DIR]" >&2; exit 2 ;;
  esac
  shift
done
mkdir -p "$dir"
for repo in ir-mecanum-lab ohm-odometry ohm-polygon-map ohm-kalman-localization ohm_icp ohm-navigation ohm-reinforcement-learning; do
  if [ -d "$dir/$repo/.git" ]; then
    git -C "$dir/$repo" pull --ff-only
  else
    git clone "$base/$repo.git" "$dir/$repo"
  fi
done
