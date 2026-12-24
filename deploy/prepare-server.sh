#!/bin/bash
# Once, on a new Ubuntu server: 4 GB swap + Docker. Safe to run again.
set -euo pipefail

if [ ! -e /swapfile ]; then
  sudo fallocate -l 4G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab > /dev/null
  echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-swap.conf > /dev/null   # RAM first
  sudo sysctl -q --system
fi
grep -q "^/swapfile " /proc/swaps || sudo swapon /swapfile

# Docker from Docker's own apt repository (Ubuntu's version is older)
if ! command -v docker > /dev/null; then
  sudo apt-get update -q
  sudo apt-get install -y -q ca-certificates curl unzip git
  sudo install -m 0755 -d /etc/apt/keyrings
  sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  sudo chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" \
    | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
  sudo apt-get update -q
  sudo apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-compose-plugin
fi
sudo usermod -aG docker "$USER"

free -h
sudo docker --version
echo "DONE. Now log out (exit) and log in again."
