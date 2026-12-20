# تاريخ التحميل بقى لكل واحد لوحده

**المشكلة:** `record_download` / `read_history` كانوا بيكتبوا ويقروا ملف واحد `.media_download_history.json` في مجلد الهدف، فتاريخ أي حد يبان لأي حد.

**اللي اتغير:** `_history_path(target)` بيحل هوية التيرن من `HERMES_SESSION_PLATFORM` + `HERMES_SESSION_USER_ID` (اللي الruntime بيصدّرهم)، ويستخدم مساحة صاحب التيرن (`scope.probe("downloads")`). لو مفيش هوية، بيفضل على ملف المجلد — مش تاريخ حد تاني.

كمان `scope_from_env()` في `gateway/user_scope.py` بقى هو الطريقة اللي أي أداة بتعرف بيها السكوب بتاعها، والدور بييجي من `HERMES_SESSION_ROLE` أو مطابقة `HERMES_OWNER_ID`، وإلا `allowed`، وبدون هوية `guest`.

**الملفات:** `gateway/user_scope.py`، `tools/media_download_tool.py`، `tests/gateway/test_scope_from_env.py`، `tests/tools/test_download_history_scope.py`.

**غير متحقق:** إعدادات الصوت والتودوز لسه على المخزن المشترك.
