import json
import time
import logging
import threading
import traceback
import socket
import os
from datetime import datetime
import requests
import telebot
from telebot import TeleBot

class ProxyMonitor:
    def __init__(self):
        self.config = self.load_config()
        self.session = self.setup_session()
        self.bot = TeleBot(self.config['bot_token'])
        self.current_ip = None
        self.last_check_time = None
        self.check_count = 0
        self.success_count = 0
        self.error_count = 0
        self.total_checks = 0
        self.total_success = 0
        self.total_errors = 0
        self.ip_changes = 0
        self.start_time = datetime.now()
        self.is_proxy_down = False
        self.ip_history = self.load_ip_history()
        self.hourly_start_time = datetime.now()
        self.setup_logging()
        self.setup_telegram_commands()

    def load_config(self):
        try:
            with open('config.json', 'r', encoding='utf-8') as f:
                config = json.load(f)
            required = ['proxy', 'bot_token', 'chat_id']
            for req in required:
                if req not in config:
                    raise ValueError(f"Missing required config: {req}")
            return config
        except FileNotFoundError:
            print("config.json not found. Creating default...")
            default_config = {
                "proxy": "socks5://login:password@ip:port",
                "bot_token": "YOUR_BOT_TOKEN",
                "chat_id": "YOUR_CHAT_ID",
                "check_interval": 300,
                "timeout": 10
            }
            with open('config.json', 'w', encoding='utf-8') as f:
                json.dump(default_config, f, indent=2)
            raise SystemExit("Please fill in config.json and restart.")

    def setup_session(self):
        session = requests.Session()
        proxy_url = self.config['proxy']
        if proxy_url.startswith('socks5://') or proxy_url.startswith(('http://', 'https://')):
            proxies = {'http': proxy_url, 'https': proxy_url}
            session.proxies.update(proxies)
        else:
            print("Unsupported proxy format.")
        return session

    def setup_logging(self):
        logging.basicConfig(
            filename='logs.txt',
            level=logging.INFO,
            format='[%(asctime)s] %(message)s',
            datefmt='%d.%m.%Y %H:%M:%S'
        )
        logging.info("Программа запущена")

    def load_ip_history(self):
        try:
            with open('ip_history.txt', 'r', encoding='utf-8') as f:
                lines = f.readlines()
            return [line.strip() for line in lines[-20:] if line.strip()]
        except FileNotFoundError:
            return []

    def save_ip_history(self, old_ip, new_ip):
        timestamp = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
        entry = f"{timestamp} {old_ip} ↓ {new_ip}"
        self.ip_history.append(entry)
        if len(self.ip_history) > 20:
            self.ip_history = self.ip_history[-20:]
        with open('ip_history.txt', 'a', encoding='utf-8') as f:
            f.write(entry + "\n")
        logging.info(f"IP changed: {old_ip} -> {new_ip}")

    def is_valid_ip(self, ip):
        try:
            socket.inet_pton(socket.AF_INET, ip)
            return True
        except socket.error:
            try:
                socket.inet_pton(socket.AF_INET6, ip)
                return True
            except socket.error:
                return False

    def get_external_ip(self):
        services = [
            "https://api.ipify.org",
            "https://ifconfig.me/ip",
            "https://icanhazip.com",
            "https://checkip.amazonaws.com",
            "https://ipinfo.io/ip"
        ]
        for service in services:
            try:
                response = self.session.get(service, timeout=self.config.get('timeout', 10))
                if response.status_code == 200:
                    ip = response.text.strip()
                    if self.is_valid_ip(ip):
                        return ip
            except Exception as e:
                logging.warning(f"Failed {service}: {str(e)}")
                continue
        raise Exception("All IP services failed")

    def check_ip(self):
        self.check_count += 1
        self.total_checks += 1
        self.last_check_time = datetime.now()
        try:
            new_ip = self.get_external_ip()
            self.success_count += 1
            self.total_success += 1

            if self.current_ip is None:
                self.current_ip = new_ip
                self.send_startup_message()
                return

            if new_ip != self.current_ip:
                self.ip_changes += 1
                old_ip = self.current_ip
                self.current_ip = new_ip
                self.save_ip_history(old_ip, new_ip)
                self.send_ip_change_notification(old_ip, new_ip)
                self.is_proxy_down = False
            elif self.is_proxy_down:
                self.send_proxy_up_notification(new_ip)
                self.is_proxy_down = False

        except Exception as e:
            self.error_count += 1
            self.total_errors += 1
            if not self.is_proxy_down:
                self.send_proxy_down_notification(str(e))
                self.is_proxy_down = True
            logging.error(f"IP check error: {str(e)}")

    def send_startup_message(self):
        msg = f"🚀 Мониторинг запущен\nIP: <code>{self.current_ip}</code>\nИнтервал: {self.config.get('check_interval', 300)//60} мин"
        self.send_telegram_message(msg)

    def send_ip_change_notification(self, old_ip, new_ip):
        msg = f"🔴 <b>IP изменился</b>\n<b>Старый:</b> <code>{old_ip}</code>\n<b>Новый:</b> <code>{new_ip}</code>\n🕒 {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        self.send_telegram_message(msg)

    def send_proxy_down_notification(self, reason):
        msg = f"⚠️ <b>Прокси недоступен</b>\nПричина: {reason}\n🕒 {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        self.send_telegram_message(msg)

    def send_proxy_up_notification(self, ip):
        msg = f"🟢 <b>Прокси снова доступен</b>\nIP: <code>{ip}</code>\n🕒 {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        self.send_telegram_message(msg)

    def send_hourly_report(self):
        now = datetime.now()
        msg = f"🟢 <b>Почасовой отчет</b>\nПроверок: {self.check_count}\nУспешных: {self.success_count}\nОшибок: {self.error_count}\nIP: <code>{self.current_ip}</code>"
        self.send_telegram_message(msg)
        self.check_count = self.success_count = self.error_count = 0
        self.hourly_start_time = now

    def send_telegram_message(self, message, parse_mode='HTML'):
        try:
            self.bot.send_message(self.config['chat_id'], message, parse_mode=parse_mode)
        except Exception as e:
            logging.error(f"Telegram send error: {e}")

    def setup_telegram_commands(self):
        @self.bot.message_handler(commands=['start', 'help'])
        def handle_help(message):
            self.bot.reply_to(message, "Команды: /status /ip /uptime /history /ping /stats /config")

        @self.bot.message_handler(commands=['status'])
        def handle_status(message):
            uptime = self.get_uptime()
            status = "Работает" if not self.is_proxy_down else "Прокси недоступен"
            text = f"🟢 Статус: {status}\nIP: {self.current_ip}\nВремя работы: {uptime}"
            self.bot.reply_to(message, text)

        @self.bot.message_handler(commands=['ip'])
        def handle_ip(message):
            self.bot.reply_to(message, f"🌐 Текущий IP: {self.current_ip or 'N/A'}")

        @self.bot.message_handler(commands=['history'])
        def handle_history(message):
            if not self.ip_history:
                self.bot.reply_to(message, "История пуста")
                return
            self.bot.reply_to(message, "📜 Последние изменения:\n" + "\n".join(self.ip_history[-10:]))

        @self.bot.message_handler(commands=['ping'])
        def handle_ping(message):
            self.bot.reply_to(message, "🏓 Pong - Монитор работает")

        @self.bot.message_handler(commands=['stats'])
        def handle_stats(message):
            uptime = self.get_uptime()
            text = f"📊 Статистика\nВсего проверок: {self.total_checks}\nИзменений IP: {self.ip_changes}\nВремя: {uptime}"
            self.bot.reply_to(message, text)

    def get_uptime(self):
        delta = datetime.now() - self.start_time
        days = delta.days
        hours = delta.seconds // 3600
        return f"{days}д {hours}ч"

    def monitoring_loop(self):
        while True:
            try:
                self.check_ip()
                if (datetime.now() - self.hourly_start_time).total_seconds() >= 3600:
                    self.send_hourly_report()
                time.sleep(self.config.get('check_interval', 300))
            except Exception:
                time.sleep(10)

    def telegram_polling(self):
        while True:
            try:
                self.bot.polling(none_stop=True)
            except Exception:
                time.sleep(10)

    def run(self):
        try:
            self.bot.get_me()
        except Exception as e:
            print("Ошибка Telegram:", e)
            return

        threading.Thread(target=self.monitoring_loop, daemon=True).start()
        self.telegram_polling()

if __name__ == "__main__":
    for fname in ['logs.txt', 'ip_history.txt']:
        if not os.path.exists(fname):
            open(fname, 'a', encoding='utf-8').close()
    monitor = ProxyMonitor()
    monitor.run()
