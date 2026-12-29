# Bot-Shield

We all know about fake accounts and bot farms. This is a small way to slow them down.

I'm an electrician, not a developer. I built [youandinotai.com](https://youandinotai.com) with help from AI, and it uses this idea. Here is a clean copy of the idea on its own, free for anyone.

**How it works**

1. A new member gets a simple math question. Answer too fast, and it fails. People need a few seconds to read.
2. The member pays a small amount once. You pick the amount. The default is $1.
3. Both done? They get the badge. If you refund the payment, the badge goes away.

One bot can answer a lot of questions. Paying for every fake account adds up.

## Use it

Copy `bot_shield.py` into your project. It needs Python 3.10 or newer and nothing else.

```python
from bot_shield import BotShield

shield = BotShield("shield.db")

c = shield.new_challenge("member-42")
print(c.question)                     # What is 47 + 6?

# after the member answers:
shield.answer("member-42", c.id, "53")  # "passed", "too_fast", "wrong", "expired" or "unknown"

# after YOUR SERVER has checked the payment with your payment company:
shield.record_payment("member-42", "payment-id", 100)

shield.has_badge("member-42")         # True
```

Run the tests with `python -m unittest discover tests`.

## What it does not do

- It does not prove a name, a photo or an age.
- A bot can solve the math and wait a few seconds. The question only stops lazy bots. The payment does most of the work.
- It does not take payments. You connect your own payment company, and your server must check each payment with it. Never trust an amount the browser sends.
- It does not limit how often someone asks for a question. Add a rate limit on your site.
- It is not the exact code the live site runs. It is a smaller version with the same two steps.

## Who made it

Joshua Coleman, with code by Claude, an AI made by Anthropic. Found a hole? Open an issue. #TeamClaudeForLife

MIT license. Use it, change it, sell it.
