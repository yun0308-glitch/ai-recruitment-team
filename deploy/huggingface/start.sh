#!/bin/sh
# 免費方案沒有持久硬碟：每次啟動都從 seed/ 還原事先準備好的示範案件
set -e
mkdir -p "$VAR_DIR"
if [ -d seed ] && [ ! -f "$VAR_DIR/checkpoints.sqlite" ]; then
  cp -R seed/. "$VAR_DIR"/
  echo "已還原示範案件"
fi
exec python main.py web --port 7860
