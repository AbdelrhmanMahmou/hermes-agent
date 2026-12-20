# طبقة الضيف بقت هي اللي بيتبني بيها التيرن، ومش فحص جوّه كل أداة

**المشكلة:** `guest_tier.py` كان فيه جدول الطبقات بس محدش بيقراه وقت بناء الأدوات. يعني الضيف كان بياخد نفس ليستة أدوات المالك، والفرق كان مكتوب على الورق بس. وكمان `ROLE_TOOLSETS` كان فيه `BLOCKED: ()` و`OWNER: ()` — نفس القيمة معناها "مفيش قيود" للمالك و"مفيش أدوات" للمحجوب، فأول ما حد يوصل الجدول بليستة أدوات حقيقية كان هيدّي الغريب كل حاجة.

**اللي اتغير في الكود:**

1. **`gateway/guest_tier.py`** — بقى فيه الحدّ الفاصل بين الحالتين: `None` = مفيش قيود (المالك بس)، `()` = مفيش أدوات خالص (المحجوب). و`ALLOWED` بقى بياخد طبقة الخدمات المشتركة، مش كل حاجة: اللي اتقبل عند الباب مش معناه إنه المالك.
2. **`role_for_source()`** — بيحدد الدور من ظرف القناة الموثّق بس: المالك = `HERMES_OWNER_ID` أو قناة الهوم بتاعته (`home_channel.user_id` / `chat_id` في الدايركت). أي حد تاني البوابة قبلته = ضيف. أي حد البوابة ما قبلتهوش = محجوب. مفيش نص رسالة يقدر يسمّي حد.
3. **`toolsets_for_turn()`** — دي نقطة التنفيذ: بترجّع (enabled, disabled) اللي التيرن بيتبني بيهم. الضيف بياخد أدوات الطبقة اللي المنصة أصلاً بتديها (أي toolset كل أدواته موجودة عند المالك)، والمحجوب بياخد ليستة فاضية، والمالك زي ما هو. مش بيوسّع إعدادات المنصة: toolset فيه أداة المنصة مش مفعّلاها ما بيتاخدش.
4. **`gateway/run_turn.py`** — `_resolve_turn_toolsets()` بقى بيستدعي الحسبة دي وقت التجميع، والدور بيتحسب مرة واحدة ويتشال على `TurnContext.session_role`.
5. **`gateway/session_execution.py`** — تيرن الضيف/المحجوب بيتبني بـ`skip_memory=True`، فـ`MEMORY.md` و`USER.md` بتوع المالك ما بيوصلوش برومبت حد تاني. والدور داخل في مفتاح كاش الـagent، فـthread مشترك ما يعيدش استخدام agent اتبنى للمالك.
6. **`gateway/turn_context.py` / `gateway/run.py`** — `session_role` على التيرن وعلى إعدادات العرض.

**الملفات:** `gateway/guest_tier.py`، `gateway/run_turn.py`، `gateway/session_execution.py`، `gateway/turn_context.py`، `gateway/run.py`، `tests/gateway/test_guest_tier.py`، `tests/gateway/test_guest_tier_wiring.py` (جديد).

**اللي اتشغّل فعلاً (مش قراءة كود):** `python -m pytest tests/gateway/test_guest_tier.py tests/gateway/test_guest_tier_wiring.py` — 18 اختبار ناجح. جواهم اختبارات بتشغّل `tools.schemas.get_tool_definitions()` الحقيقي لكل دور على منصة افتراضية:

- المالك: 18 أداة (`read_file`, `write_file`, `terminal`, `memory`, `session_search`, `delegate_task`, `execute_code`, …).
- الضيف: 5 أدوات بس (`web_search`, `web_extract`, `todo_list`, `text_to_speech`, `clarify`).
- المحجوب: صفر أدوات.

و`ruff check` نضيف على الملفات المتغيرة، و`py_compile` على الخمسة.

**غير متحقق:** تشغيل تيرن كامل من البوابة الحقيقية (Telegram/Slack) — محتاج توكن منصة و`pytest` بدependencies كاملة، وده مش متاح هنا. اللي اتشغّل هو مسار التجميع نفسه (اختيار الـtoolsets + بناء تعريفات الأدوات) على `SessionSource` حقيقي الشكل.

**قرار محتاج تأكيده:** المالك بيتعرف من `HERMES_OWNER_ID` أو من `home_channel` بتاع المنصة. لو الاتنين مش متظبطين، مفيش حد بيتعرف كمالك — يعني كل الناس هتاخد طبقة الضيف. لو عايز إن صاحب البوت يفضل مالك على طول، لازم `HERMES_OWNER_ID` يكون متظبط.
