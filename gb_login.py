"""Один раз войти в аккаунт Gift Battle:  python tools/gb_login.py   (код придёт в Flashgram)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bot, nftacc
cfg = bot.load_env()
acc = nftacc.Account(cfg)
if not acc.configured():
    sys.exit("Впиши GB_API_ID и GB_API_HASH в .env")
acc.login_interactive()
