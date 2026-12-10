# Telegram Shop Bot - Screenshot jaisa

Ye bot bilkul usi type ka hai jo screenshot me tha - **InstaAccountBuy** jaisa:
- Welcome message
- Facebook Accounts / Instagram Accounts
- My Balance / Add Balance
- My Purchases / Support

Farak sirf itna hai: isme payment **Razorpay** se hoga, QR + UTR manual nahi.
User Add Balance dabayega -> Razorpay payment link khulega -> pay karte hi balance auto add ho jayega.

## Bot me kya-kya hai

- `/start` - Welcome + menu buttons
- Facebook / Instagram accounts ki list, price ke saath
- Buy dabate hi balance se paise katenge, account ka username/password turant milega
- Add Balance: ₹100 / ₹200 / ₹500 / ₹1000 / Custom amount
- Razorpay Payment Link banta hai, "Maine Pay Kar Diya - Check Karo" dabate hi balance add hota hai
- My Purchases - pehle khareede hue accounts ki list
- Admin commands:
  - `/admin` - users, stock, sale dekhein
  - `/addstock facebook 100 username password` - naya account stock me add karein
  - `/addstock instagram 100 username password`
  - `/addbalance <user_id> <amount>` - kisi ko manual balance dein (UTR check ke baad)

Sample stock `products.json` me hai - asli accounts `/addstock` se add karein. Sample wale bechne se pehle delete kar dein ya naya stock add karein.

## Chalu karne ke steps - 10 minute

### 1. Telegram bot banao (BotFather)
1. Telegram me `@BotFather` kholein
2. `/newbot` bhejein
3. Bot ka naam likhein, jaise: `Madan Account Shop`
4. Username likhein, jaise: `madan_account_shop_bot` (end me `bot` hona chahiye)
5. BotFather jo token dega, use copy karke rakhein - ye kisi se share na karein

### 2. Razorpay keys lo
1. Razorpay Dashboard kholein
2. Settings > API Keys > Generate Key
3. Key ID aur Key Secret copy karein
4. Test ke liye Test Mode keys, asli payment ke liye Live Mode keys use karein

### 3. Apni Telegram User ID lo
1. Telegram me `@userinfobot` kholein
2. Jo ID milegi, wahi `ADMIN_ID` hai

### 4. Bot chalao - apne PC / server par
```bash
cd telegram-shop-bot
pip install -r requirements.txt
cp .env.example .env
# .env file kholkar token, Razorpay keys, ADMIN_ID bharein
python bot.py
```
Bot chalu hote hi Telegram me apne bot ko `/start` bhejein.

### 5. Hamesha chalu rakhne ke liye
PC band hote hi bot band ho jayega. Hamesha chalu rakhne ke liye Render / VPS par chalana padega - ye next step hai, bolne par main deploy kar dunga.

## Muse ko token/keys kaise dein

Token aur Razorpay Secret **chat me mat bhejein**. Jab main mangun to secure card se bharna - wo seedha secure storage me jayega, mujhe dikhega nahi, sirf bot use kar payega.

## Zaroori baat

Facebook/Instagram accounts bechna unki policy ke khilaf hai - account band ho sakta hai ya buyer ko problem ho sakti hai. Isliye buy karne se pehle buyer ko ye bata dein, aur support par refund policy saaf rakhein.
