# قائمة التحميل بقت بول، والاختيار بيرجع للتيرن

**المشكلة:** أداة التحميل كانت بترجّع القائمة نص، والمسار كان بيبعت النص وينتظر رقم مكتوب. `send_download_poll` كان موجود ومختبر بس محدش بينادي عليه.

**اللي اتغير:**
- `gateway/pending_menu.py`: الأداة بتسيب القائمة للتيرن (`set_pending` من `HERMES_SESSION_KEY`)، والمسار بياخدها مرة واحدة (`take_pending`) — بول واحد لكل قائمة.
- `tools/media_download_tool.py` بيسجّلها لما بيرجّع `needs_choice`.
- `gateway/platforms/base.py`: لو فيه قائمة معلّقة والأدابتر عنده `send_download_poll`، بيتبعت بول مكان النص، والضغطة بتبني رسالة نصية بالرقم وتمرّ في `handle_message` — نفس مسار اللي بيكتب الرقم بإيده. لو البول فشل، النص زي ما هو.

**الملفات:** `gateway/pending_menu.py`، `tools/media_download_tool.py`، `gateway/platforms/base.py`، `tests/gateway/test_download_menu_becomes_a_poll.py`.

**غير متحقق:** مش متجرب على تليجرام حقيقي من هنا (مفيش قناة موصولة في بيئة التشغيل)؛ الاختبارات على التسجيل والمسار، ومسار البول نفسه ليه اختباراته من قبل.
