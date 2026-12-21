#!/bin/bash
cd /home/user/seamstress
for i in 1 2 3; do
  s=$(date +%s)
  python -m pytest -q tests -p no:cacheprovider -rfE > /home/user/stress-out/reg-run$i.txt 2>&1
  echo "exit=$? secs=$(( $(date +%s)-s ))" >> /home/user/stress-out/reg-run$i.txt
done
