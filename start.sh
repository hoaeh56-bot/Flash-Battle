#!/data/data/com.termux/files/usr/bin/bash
# Запуск с авто-перезапуском. Остановить: Ctrl+C
cd "$(dirname "$0")"
termux-wake-lock 2>/dev/null
# убить старые копии бота и туннеля, чтобы порт не был занят
pkill -f "start.sh" -o 2>/dev/null
pkill -f "python bot.py" 2>/dev/null
pkill cloudflared 2>/dev/null
sleep 1
trap 'pkill cloudflared 2>/dev/null; pkill -f "python bot.py" 2>/dev/null; exit 0' INT TERM
while true; do
  python bot.py
  pkill cloudflared 2>/dev/null
  echo "Бот остановился, перезапуск через 5 секунд (Ctrl+C чтобы выйти)..."
  sleep 5
done
