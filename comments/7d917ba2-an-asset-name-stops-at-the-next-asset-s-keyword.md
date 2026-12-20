# video: an asset name stops at the next asset's keyword

- commit: `7d917ba24fd5852a3f62cbe9cc1eff01a4fb20cf`
- date: 2026-12-20

"اعمل فيديو عن نمو المبيعات بلوجو C2Z بصوت التعليق لمدة 26 ثانية" asks for a logo and
a voiceover in one sentence. The name reader took two tokens whatever they were, so the
logo came out as "C2Z بصوت" - and the render then refused, telling the user a logo he had
just given was missing. Found by rendering the real sentence through the registered tool,
not by any unit test; the new test pins it.

Names still take two tokens ("الشركة الكبيرة" keeps working); they now stop at a keyword,
a stop word, or a length.
