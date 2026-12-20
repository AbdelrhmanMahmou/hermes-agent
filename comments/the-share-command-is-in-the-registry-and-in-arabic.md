# /share مسجّل ومتوصّل ومكتوب بالعربي

**المشكلة:** الأمر كان بيشتغل لو اتبعت، بس مكنش موجود في سجل الأوامر، ولا في جدول التوافق اللي بيتولّد من الكود، ولا ليه وصف بالعربي — يعني مكنش بيتعرّف عليه في الشات ولا في /help.

**اللي اتغير:**

1. **`hermes_cli/commands.py`** — `share` مسجّل (و`unshare` كاسم بديل)، `gateway_only` لأنه أمر شات، ومعاه تلميح الاستخدام.
2. **`gateway/run_busy.py`** — داخل قائمة أوامر المسار الهادي، فبيتوزّع فعلاً.
3. **الجداول المتولّدة من الكود** — `apps/docs/.../gateway-command-parity.md` و`apps/shared/src/slash-exec-verdicts.json` اتعملوا من جديد بالسكربتات بتاعتهم، فالأمر بقى ليه صف (92 أمر بدل 91).
4. **`locales/ar.yaml`** — وصف عربي: «شارك نوتة أو ملف أو فولدر أو أداة مع أي حد أو ناس بالاسم أو جروب، أو ارجّعها خاصة».

**الملفات:** `hermes_cli/commands.py`، `gateway/run_busy.py`، `apps/docs/content/en/developer-guide/gateway-command-parity.md`، `apps/shared/src/slash-exec-verdicts.json`، `locales/ar.yaml`، `tests/gateway/test_share_command_is_listed.py` (جديد).

**اللي اتشغّل فعلاً:**

- `python scripts/gen_gateway_command_parity.py` و`python scripts/dump_slash_exec_verdicts.py` — الجدولين اتولّدوا من الكود (الفرق: سطر واحد في كل ملف).
- `pytest tests/hermes_cli/test_gateway_command_parity.py tests/hermes_cli/test_slash_exec_verdicts.py` — كانوا **فاشلين** قبل التوليد (الأمر مش موجود في الجدولين) وناجحين بعده.
- `pytest tests/gateway/test_share_command_is_listed.py` — 5 اختبارات: الأمر مسجّل كأمر شات، `unshare` بيتحوّل له، موجود في قائمة التوزيع، المعالج موجود، والوصف العربي موجود في كتالوج `ar`.
- إجمالي الصلاحيات: 97 اختبار ناجح.

**غير متحقق:** إن `/help` يعرضه في تيليجرام/سلاك فعلياً (محتاج توكن)؛ اللي اتأكد هو السجل والتوزيع والكتالوج.
