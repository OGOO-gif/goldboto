import logging
import sqlite3
import pandas as pd
import yfinance as yf
import requests
import time
import asyncio
from telegram import Bot
from telegram.ext import Application, CommandHandler
from telegram.request import HTTPXRequest
from telegram.error import NetworkError, TimedOut

# --- الإعدادات (نظيفة من البروكسي) ---
TELEGRAM_TOKEN = "8792342471:AAHm8acuRrmZ0PD-LV8ks1xagpHUgYJJMl4"
CHAT_ID = "8376142418"
FINNHUB_KEY = "D825s71r01qtiq8unupgd825s71r01qtiq8unuq0"
DB_NAME = "gold_data.db"

logging.basicConfig(format='%(asctime)s - %(message)s', level=logging.INFO)

# --- 1. قاعدة البيانات ---
class Database:
    def __init__(self):
        self.conn = sqlite3.connect(DB_NAME, check_same_thread=False)
        self.cursor = self.conn.cursor()
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS trades 
            (id INTEGER PRIMARY KEY AUTOINCREMENT, t_num TEXT, type TEXT, entry REAL, exit REAL, strategy TEXT, time TEXT)''')
        self.conn.commit()

    def check_connection(self):
        try:
            self.cursor.execute("SELECT 1")
            return True
        except:
            return False

    def save_trade(self, t_num, t_type, entry, exit_p, strategy):
        try:
            self.cursor.execute("INSERT INTO trades (t_num, type, entry, exit, strategy, time) VALUES (?,?,?,?,?,?)",
                               (str(t_num), t_type, entry, exit_p, strategy, time.ctime()))
            self.conn.commit()
        except Exception as e:
            logging.error(f"DB Error: {e}")

# --- 2. محرك التحليل (اتصال مباشر) ---
class TradingEngine:
    def fetch_gold_price(self):
        try:
            gold = yf.Ticker("GC=F")
            # تم حذف البروكسي هنا للعمل مباشرة
            df = gold.history(period="1d", interval="1m")
            return df
        except Exception as e:
            logging.error(f"Price Fetch Error: {e}")
            return pd.DataFrame()

    def get_news_sentiment(self):
        try:
            url = f"https://finnhub.io/api/v1/news?category=general&token={FINNHUB_KEY}"
            # اتصال مباشر بمهلة زمنية ذكية
            r = requests.get(url, timeout=10)
            news_data = r.json()
            score = 0
            keywords = ['gold', 'fed', 'inflation', 'xau', 'usd']
            for item in news_data[:10]:
                if any(key in item['headline'].lower() for key in keywords):
                    score += 10
            return min(score, 40)
        except Exception as e:
            logging.error(f"News Sentiment Error: {e}")
            return -1

# --- 3. مدير البوت ---
class GoldScalper:
    def __init__(self):
        self.db = Database()
        self.engine = TradingEngine()
        self.trade_num = 101
        self.pinned_msg_id = None
        
        # اتصال مباشر بدون بروكسي لضمان السرعة القصوى
        self.request_util = HTTPXRequest(connect_timeout=20, read_timeout=20)
        self.bot = Bot(token=TELEGRAM_TOKEN, request=self.request_util)

    async def run_startup_checks(self):
        report = "🛠 **فحص استعداد النظام (Render Server)**\n━━━━━━━━━━━━━━━\n"
        
        if self.db.check_connection():
            report += "✅ قاعدة البيانات: جاهزة\n"
        
        df = self.engine.fetch_gold_price()
        if not df.empty:
            report += "✅ اتصال البورصة: مباشر ومستقر\n"
        
        news_score = self.engine.get_news_sentiment()
        if news_score != -1:
            report += "✅ واجهة الأخبار: متصلة\n"

        report += "━━━━━━━━━━━━━━━\n🚀 **البوت بدأ العمل على Render بنجاح!**"

        try:
            await self.bot.send_message(chat_id=CHAT_ID, text=report, parse_mode='Markdown')
        except Exception as e:
            logging.error(f"Initial message failed: {e}")

    async def update_ui(self, data):
        status_icon = "🔥" if data['conviction'] >= 70 else "📡"
        msg = (
            f"💠 **مراقب الذهب | GoldScalperPro**\n"
            f"━━━━━━━━━━━━━━━\n"
            f"🔢 رقم الصفقة: #{self.trade_num}\n"
            f"📈 الاتجاه: {data['trend']}\n"
            f"💡 الاستراتيجية: {data['strat']}\n"
            f"🎯 النوع الحالي: {data['type']}\n"
            f"💵 الدخول: {data['entry']}\n"
            f"🛑 الوقف: {data['sl']}\n"
            f"🔄 الانعكاس: {data['rev']}%\n"
            f"{status_icon} **الجدية: {data['conviction']}%**\n"
            f"━━━━━━━━━━━━━━━\n"
            f"📍 الحالة: {'دخول فوري' if data['conviction'] >= 70 else 'انتظار سيولة'}\n"
            f"⏰ تحديث: {time.strftime('%H:%M:%S')}"
        )
        
        try:
            if self.pinned_msg_id:
                await self.bot.edit_message_text(chat_id=CHAT_ID, message_id=self.pinned_msg_id, text=msg, parse_mode='Markdown')
            else:
                sent_msg = await self.bot.send_message(chat_id=CHAT_ID, text=msg, parse_mode='Markdown')
                self.pinned_msg_id = sent_msg.message_id
                await self.bot.pin_chat_message(chat_id=CHAT_ID, message_id=self.pinned_msg_id)
        except Exception as e:
            logging.warning(f"UI Update skip: {e}")

    async def main_loop(self):
        await self.run_startup_checks()
        while True:
            try:
                df = self.engine.fetch_gold_price()
                if not df.empty:
                    current_price = round(df['Close'].iloc[-1], 2)
                    news_score = self.engine.get_news_sentiment()
                    news_score = 0 if news_score == -1 else news_score
                    
                    high_20 = df['High'].tail(20).max()
                    low_20 = df['Low'].tail(20).min()
                    
                    tech_type = "WAIT"
                    tech_score = 0
                    if current_price >= high_20 * 0.9995:
                        tech_type = "SELL"
                        tech_score = 35
                    elif current_price <= low_20 * 1.0005:
                        tech_type = "BUY"
                        tech_score = 35

                    conviction = tech_score + news_score + 20
                    conviction = min(conviction, 100)

                    data = {
                        "trend": "صاعد" if current_price > df['Close'].iloc[-10] else "هابط",
                        "strat": "Supply/Demand + News",
                        "type": tech_type,
                        "entry": current_price,
                        "sl": round(current_price - 4.5, 2) if tech_type == "BUY" else round(current_price + 4.5, 2),
                        "rev": 100 - conviction,
                        "conviction": conviction
                    }

                    await self.update_ui(data)

                    if conviction >= 80:
                        self.db.save_trade(self.trade_num, tech_type, current_price, current_price + 1.2, data['strat'])
                
                await asyncio.sleep(60)
            except Exception as e:
                logging.error(f"Loop Error: {e}")
                await asyncio.sleep(30)

async def main():
    # استخدام HTTPXRequest الافتراضي بدون بروكسي
    request_util = HTTPXRequest(connect_timeout=20)
    app = Application.builder().token(TELEGRAM_TOKEN).request(request_util).build()
    
    scalper = GoldScalper()
    await app.initialize()
    await app.start()
    
    await asyncio.gather(
        app.updater.start_polling(drop_pending_updates=True),
        scalper.main_loop()
    )

if __name__ == "__main__":
    asyncio.run(main())
      
