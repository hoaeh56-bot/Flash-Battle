#!/data/data/com.termux/files/usr/bin/bash
# Запуск для работы СО ВКЛЮЧЁННЫМ VPN: туннель через ssh (localhost.run / pinggy / serveo), без cloudflared
cd "$(dirname "$0")"
termux-wake-lock 2>/dev/null
pkg list-installed 2>/dev/null | grep -q '^openssh/' || pkg install -y openssh
pkill -f "python bot.py" 2>/dev/null
pkill cloudflared 2>/dev/null
pkill -f "ssh .*-R" 2>/dev/null
sleep 1
export TUNNEL_MODE=ssh
chmod +x askpass.sh
trap 'pkill -f "ssh .*-R" 2>/dev/null; pkill -f "python bot.py" 2>/dev/null; exit 0' INT TERM
while true; do
  python bot.py
  pkill -f "ssh .*-R" 2>/dev/null
  echo "Бот остановился, перезапуск через 5 секунд (Ctrl+C чтобы выйти)..."
  sleep 5
done
