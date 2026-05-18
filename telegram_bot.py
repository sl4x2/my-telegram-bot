import os
import json
import re
from datetime import datetime
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes
import anthropic

# ============================================================
# ⚙️  الإعدادات - ضع مفاتيحك هنا
# ============================================================
TELEGRAM_TOKEN = "ضع_توكن_تلغرام_هنا"
ANTHROPIC_API_KEY = "ضع_مفتاح_كلود_هنا"

# ============================================================
# 💾  قاعدة بيانات بسيطة (ملف JSON)
# ============================================================
DB_FILE = "finance_data.json"

def load_data():
    if os.path.exists(DB_FILE):
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"transactions": [], "users": {}}

def save_data(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ============================================================
# 🤖  الاتصال بـ Claude API
# ============================================================
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

SYSTEM_PROMPT = """أنت مساعد ذكي متعدد المهام تعمل على تلغرام. مهامك:

1. **المساعد الذكي**: أجب على أي سؤال بشكل مفيد ومختصر.

2. **مدير المالية**: 
   - عند ذكر مصروف أو دفع، استخرج: النوع (مصروف/دخل)، المبلغ، والوصف
   - أعد JSON بهذا الشكل فقط إذا وجدت معاملة مالية:
     {"type": "transaction", "amount": 100, "category": "مصروف أو دخل", "description": "وصف قصير"}
   - إذا لم تكن هناك معاملة مالية، أجب بشكل طبيعي

أمثلة معاملات: "دفعت 50 ريال بنزين", "استلمت راتب 5000", "مصاريف غداء 30 ريال"
"""

async def ask_claude(user_message: str, history: list) -> str:
    messages = history[-10:] + [{"role": "user", "content": user_message}]
    response = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1000,
        system=SYSTEM_PROMPT,
        messages=messages
    )
    return response.content[0].text

# ============================================================
# 📊  وظائف المالية
# ============================================================
def add_transaction(user_id: str, amount: float, category: str, description: str):
    data = load_data()
    transaction = {
        "id": len(data["transactions"]) + 1,
        "user_id": user_id,
        "amount": amount,
        "category": category,
        "description": description,
        "date": datetime.now().strftime("%Y-%m-%d %H:%M")
    }
    data["transactions"].append(transaction)
    save_data(data)
    return transaction

def get_summary(user_id: str) -> str:
    data = load_data()
    user_transactions = [t for t in data["transactions"] if t["user_id"] == user_id]
    
    if not user_transactions:
        return "📭 لا توجد معاملات مسجلة بعد."
    
    income = sum(t["amount"] for t in user_transactions if "دخل" in t["category"] or "راتب" in t["category"])
    expenses = sum(t["amount"] for t in user_transactions if "مصروف" in t["category"] or "دخل" not in t["category"] and "راتب" not in t["category"])
    
    last_5 = user_transactions[-5:]
    history_text = "\n".join([f"  {'🟢' if 'دخل' in t['category'] or 'راتب' in t['category'] else '🔴'} {t['amount']} - {t['description']} ({t['date']})" for t in reversed(last_5)])
    
    return (
        f"📊 *ملخص حسابك*\n\n"
        f"💰 إجمالي الدخل: *{income:.2f}*\n"
        f"💸 إجمالي المصاريف: *{expenses:.2f}*\n"
        f"📈 الرصيد: *{income - expenses:.2f}*\n\n"
        f"🕐 *آخر 5 معاملات:*\n{history_text}"
    )

# ============================================================
# 🔧  أوامر البوت
# ============================================================
user_histories = {}

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 *أهلاً! أنا مساعدك الذكي*\n\n"
        "أقدر أساعدك في:\n"
        "• 🤖 الإجابة على أي سؤال\n"
        "• 💰 تسجيل مصاريفك ودخلك تلقائياً\n\n"
        "فقط اكتب لي! مثال:\n"
        "• _دفعت 100 ريال بنزين_\n"
        "• _استلمت راتب 5000_\n"
        "• _وش حال الطقس؟_\n\n"
        "📊 اكتب /summary لعرض ملخصك المالي",
        parse_mode="Markdown"
    )

async def summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    text = get_summary(user_id)
    await update.message.reply_text(text, parse_mode="Markdown")

async def clear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    data = load_data()
    data["transactions"] = [t for t in data["transactions"] if t["user_id"] != user_id]
    save_data(data)
    user_histories[user_id] = []
    await update.message.reply_text("🗑️ تم مسح جميع بياناتك.")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    user_message = update.message.text

    if user_id not in user_histories:
        user_histories[user_id] = []

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")

    response_text = await ask_claude(user_message, user_histories[user_id])

    # تحقق إذا فيه معاملة مالية
    json_match = re.search(r'\{[^}]+\}', response_text)
    if json_match:
        try:
            transaction_data = json.loads(json_match.group())
            if transaction_data.get("type") == "transaction":
                add_transaction(
                    user_id,
                    float(transaction_data["amount"]),
                    transaction_data["category"],
                    transaction_data["description"]
                )
                icon = "🟢" if "دخل" in transaction_data["category"] or "راتب" in transaction_data["category"] else "🔴"
                reply = (
                    f"{icon} *تم التسجيل!*\n"
                    f"المبلغ: *{transaction_data['amount']}*\n"
                    f"النوع: {transaction_data['category']}\n"
                    f"الوصف: {transaction_data['description']}\n\n"
                    f"اكتب /summary لعرض ملخصك 📊"
                )
                await update.message.reply_text(reply, parse_mode="Markdown")
                user_histories[user_id].append({"role": "user", "content": user_message})
                user_histories[user_id].append({"role": "assistant", "content": reply})
                return
        except:
            pass

    # رد عادي
    user_histories[user_id].append({"role": "user", "content": user_message})
    user_histories[user_id].append({"role": "assistant", "content": response_text})

    await update.message.reply_text(response_text)

# ============================================================
# 🚀  تشغيل البوت
# ============================================================
if __name__ == "__main__":
    print("✅ البوت شغال...")
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("summary", summary))
    app.add_handler(CommandHandler("clear", clear))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.run_polling()
